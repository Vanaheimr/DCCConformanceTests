// One browser and one implementation per process. The controller reads
// resident memory at the two barriers, outside the browser's timed calls.
import { createInterface } from 'node:readline';
import { readFileSync } from 'node:fs';
import { chromium, firefox, webkit } from 'playwright';
import { build, stop } from 'esbuild';

const lines = createInterface({ input: process.stdin, crlfDelay: Infinity });
const input = lines[Symbol.asyncIterator]();
async function readLine() {
    const next = await input.next();
    if (next.done) throw Error('Benchmark controller disconnected');
    return next.value;
}

const request = JSON.parse(await readLine());
const engine = [chromium, firefox, webkit].find(e => e.name() === request.engine);
if (!engine) throw Error('Unknown browser');
const wasm = request.peer === 'DCC.RS';
const assets = new Map();
assets.set('/', ['text/html', '<!doctype html>']);
if (wasm) {
    const root = 'libs/DCC.RS/target/browser/';
    assets.set('/dcc.js', ['text/javascript', readFileSync(root + 'dcc.js')]);
    assets.set('/dcc_bg.wasm', ['application/wasm', readFileSync(root + 'dcc_bg.wasm')]);
} else {
    if (request.peer !== 'DCC.TS') throw Error('Unknown implementation');
    const bundle = await build({
        entryPoints: ['libs/DCC.TS/dist/index.js'], bundle: true, format: 'esm',
        platform: 'browser', write: false, target: 'es2022',
    });
    assets.set('/dcc.js', ['text/javascript', bundle.outputFiles[0].text]);
    await stop();
}

const browser = await engine.launch();
try {
    const page = await browser.newPage();
    const errors = /** @type {Error[]} */ ([]);
    page.on('pageerror', error => errors.push(error));
    await page.route('**/*', route => {
        const url = new URL(route.request().url());
        const asset = assets.get(url.pathname);
        if (url.origin !== 'http://localhost' || !asset) return route.abort();
        return route.fulfill({ contentType: asset[0], body: asset[1] });
    });
    await page.goto('http://localhost/');
    const run = await page.evaluateHandle(async ({ request, wasm }) => {
        const path = '/dcc.js';
        const lib = await import(path);
        const memory = wasm ? (await lib.default()).memory : undefined;
        if (wasm && (!(memory instanceof WebAssembly.Memory) || lib.schemaVersion() !== '3.4.0-rc.4'))
            throw Error('Wrong Wasm profile');
        const Certificate = lib.DigitalCalibrationCertificate;
        const raw = Uint8Array.from(atob(request.input), c => c.charCodeAt(0));
        const xml = request.operation.startsWith('xml-') ? new TextDecoder('utf-8', { fatal: true }).decode(raw) : '';
        const utf8 = new TextEncoder();
        const decode = () => wasm ? lib.decodeMcbor(raw) : Certificate.fromMcborBytes(raw).toCanonicalXmlString();
        /** @param {string} source */
        const encode = source => wasm ? lib.encodeMcbor(source) : Certificate.parseValidated(source).toMcborBytes();
        function convert() {
            switch (request.operation) {
                case 'xml-xml': return utf8.encode(wasm ? lib.canonicalXml(xml)
                    : Certificate.parseValidated(xml).toCanonicalXmlString());
                case 'xml-mcbor': return encode(xml);
                case 'mcbor-xml': return utf8.encode(decode());
                case 'mcbor-xml-mcbor': return encode(decode());
                default: throw Error('Unknown conversion');
            }
        }
        return () => {
            const wasmStartBytes = memory?.buffer.byteLength;
            const durationsNs = [];
            let reference;
            // Group short calls to accommodate reduced browser timer precision.
            const outputs = new Array(request.batch);
            for (let i = -request.warmup; i < request.samples; i++) {
                const start = performance.now();
                for (let j = 0; j < outputs.length; j++) outputs[j] = convert();
                const duration = Math.round((performance.now() - start) * 1e6);
                if (i >= 0) durationsNs.push(duration);
                for (const bytes of outputs) {
                    if (!(bytes instanceof Uint8Array)) throw Error('Expected bytes');
                    reference ??= bytes.slice();
                    if (bytes.length !== reference.length) throw Error('Output length changed');
                    for (let k = 0; k < bytes.length; k++)
                        if (bytes[k] !== reference[k]) throw Error('Inconsistent browser output');
                }
            }
            if (!reference) throw Error('Missing output');
            let binary = '';
            for (let i = 0; i < reference.length; i += 8192)
                binary += String.fromCharCode(...reference.subarray(i, i + 8192));
            return { durationsNs, output: btoa(binary), wasmStartBytes, wasmEndBytes: memory?.buffer.byteLength };
        };
    }, { request, wasm });
    console.log('ready');
    await readLine();
    const result = await run.evaluateHandle(fn => fn());
    console.log('done');
    await readLine();
    const response = await result.jsonValue();
    if (errors.length) throw errors[0];
    console.log(JSON.stringify({ ...response, version: browser.version() }));
} finally {
    lines.close();
    await browser.close();
}
