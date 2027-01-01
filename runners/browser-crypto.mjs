// No browser tracing or storage. The disposable worker returns only
// measurements and public evidence, or a fixed stage name on failure.
import { readFileSync } from 'node:fs';
import { build } from 'esbuild';
import { chromium, firefox, webkit } from 'playwright';

const request = JSON.parse(readFileSync(0, 'utf8'));
const engine = [chromium, firefox, webkit].find(e => e.name() === request.engine);
if (!engine) throw Error('Unknown browser');
const root = 'libs/DCC.RS/target/browser/';
const bundle = await build({
    entryPoints: ['runners/browser-crypto-worker.mts'], bundle: true, format: 'esm',
    external: ['../' + root + 'dcc.js'], platform: 'browser', write: false, target: 'es2022',
});
const assets = new Map([
    ['/', ['text/html', '<!doctype html>']],
    ['/worker.js', ['text/javascript', bundle.outputFiles[0].text]],
    ['/' + root + 'dcc.js', ['text/javascript', readFileSync(root + 'dcc.js')]],
    ['/' + root + 'dcc_bg.wasm', ['application/wasm', readFileSync(root + 'dcc_bg.wasm')]],
]);
const browser = await engine.launch();
try {
    const page = await browser.newPage();
    await page.context().route('**/*', route => {
        const url = new URL(route.request().url());
        const asset = assets.get(url.pathname);
        if (url.origin !== 'http://localhost' || !asset) return route.abort();
        return route.fulfill({ contentType: String(asset[0]), body: asset[1], headers: {
            'Cross-Origin-Opener-Policy': 'same-origin', 'Cross-Origin-Embedder-Policy': 'require-corp',
        } });
    });
    await page.goto('http://localhost/');
    // Load the two bundles once per browser. All handles are released at
    // cycle boundaries. Only one request can be outstanding at a time.
    const exchange = await page.evaluateHandle(() => {
        const worker = new Worker('/worker.js', { type: 'module' });
        let failed = false;
        worker.onerror = () => { failed = true; };
        /** @param {{ warmup: number, samples: number }} job */
        return job => new Promise(resolve => {
            if (failed) return resolve({ failed: 'worker' });
            const timer = setTimeout(() => { worker.terminate(); resolve({ failed: 'timeout' }); },
                600000 * (job.warmup + job.samples));
            worker.onerror = () => { clearTimeout(timer); resolve({ failed: 'worker' }); };
            worker.onmessage = ({ data }) => { clearTimeout(timer); resolve(data); };
            worker.postMessage(job);
        });
    });
    for (const job of request.jobs) {
        const response = await exchange.evaluate((fn, job) => fn(job), job).catch(() => ({ failed: 'browser' }));
        console.log(JSON.stringify({ version: browser.version(), profile: job.profile, ...response }));
        if (response.failed) break;
    }
} finally {
    await browser.close();
}
