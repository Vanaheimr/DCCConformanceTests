// Load each consumer in a clean browser context and verify signatures outside the page.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { readFileSync, realpathSync, writeFileSync } from 'node:fs';
import { isAbsolute, relative, resolve } from 'node:path';
import { build } from 'esbuild';
import { chromium, firefox, webkit, type Browser } from 'playwright';
import { inspectPackage } from './package-checks.mts';

type Target = { name: string; root: string; packages: Record<string, { version: string; integrity?: string }> };
type Fixtures = Parameters<typeof inspectPackage>[0];
type Output = Awaited<ReturnType<typeof inspectPackage>>;
const read = (file: string) => JSON.parse(readFileSync(file, 'utf8'));
const targets: Target[] = read(process.argv[2]);
const release = read('runners/npm-release/package-lock.json').packages['node_modules/@vanaheimr/dcc'];
const golden: Fixtures['golden'] = read('results/golden.json');
const generated: Fixtures['generated'] = read('results/generated.json');
const uncertainty: Fixtures['uncertainty'] = read('results/uncertainty.json');
assert.equal(Object.keys(golden.documents).length, 111);
assert.equal(Object.values(golden.documents).filter(doc => doc.signatureValid !== undefined).length, 12);
assert.equal(Object.keys(golden.cose).length, 5);
assert.equal(Object.keys(uncertainty).length, 35);
assert.ok(Object.keys(generated.cases).length);
assert.deepEqual(targets.slice(0, 3).map(t => t.name), ['checkout', 'packed', 'release']);

async function bundle(target: Target, crypto: boolean) {
    const checkout = target.name === 'checkout';
    const ptb = target.name === 'release';
    const root = realpathSync(target.root);
    const dcc = checkout ? root : resolve(root, 'node_modules/@vanaheimr/dcc');
    const manifest = read(resolve(dcc, 'package.json'));
    assert.equal(manifest.name, '@vanaheimr/dcc');
    assert.equal(manifest.version, target.packages[manifest.name].version);
    const core = checkout ? './dist/index.js' : '@vanaheimr/dcc';
    const optional = checkout ? './dist/crypto.js' : '@vanaheimr/dcc/crypto';
    const result = await build({
        absWorkingDir: root, platform: 'browser', format: 'esm', target: 'es2023',
        write: false, metafile: true, bundle: true,
        stdin: { resolveDir: root, contents: [
            'import * as core from "' + core + '";',
            crypto ? 'import {DCCKey as Key} from "' + optional + '";' : '',
            ptb ? 'import {DCCDocument as PTB} from "dcc-js";' : '',
            'globalThis.consumer = { core' + (crypto ? ', Key' : '') + (ptb ? ', PTB' : '') + ' };',
        ].join('\n') },
    });
    const files = Object.keys(result.metafile.inputs).filter(f => f !== '<stdin>').map(f => realpathSync(resolve(root, f)));
    for (const file of files) {
        const path = relative(root, file);
        assert.ok(!isAbsolute(path) && !path.startsWith('..'), 'Dependency escaped isolated consumer: ' + path);
    }
    assert.ok(files.includes(realpathSync(resolve(dcc, 'dist/index.js'))));
    assert.equal(files.includes(realpathSync(resolve(dcc, 'dist/crypto.js'))), crypto, 'Unexpected crypto dependency');
    for (const dependency of ['@vanaheimr/cose', '@vanaheimr/metrological-cbor']) {
        assert.ok(files.some(f => f.replaceAll('\\', '/').includes('/node_modules/' + dependency + '/')), dependency);
    }
    const output = result.outputFiles[0];
    return { target, crypto, ptb, code: output.text, bytes: output.contents.length,
        sha256: createHash('sha256').update(output.contents).digest('hex') };
}

async function exercise(browser: Browser, app: Awaited<ReturnType<typeof bundle>>) {
    const context = await browser.newContext({ serviceWorkers: 'block' });
    const errors: string[] = [];
    try {
        const page = await context.newPage();
        page.on('pageerror', error => errors.push(error.message));
        await context.route('**/*', route => {
            const url = route.request().url();
            if (url === 'https://dcc.test/') return route.fulfill({ contentType: 'text/html',
                body: '<!doctype html><script type="module" src="/consumer.js"></script>' });
            if (url === 'https://dcc.test/consumer.js') return route.fulfill({ contentType: 'text/javascript', body: app.code });
            errors.push('Unexpected request: ' + url);
            return route.abort();
        });
        await page.goto('https://dcc.test/');
        assert.deepEqual(errors, []);
        const output = await page.evaluate(inspectPackage, {
            golden, generated, uncertainty, crypto: app.crypto, ptb: app.ptb,
            published050: ['release', 'latest'].includes(app.target.name) && release.version === '0.5.0' &&
                app.target.packages['@vanaheimr/dcc'].integrity === release.integrity,
        });
        assert.deepEqual(errors, []);
        assert.equal(output.issued.length, app.crypto ? 4 : 0);
        return output;
    } finally { await context.close(); }
}

function verifyWithDotnet(issued: Output['issued']) {
    const dll = 'runners/net/bin/Release/net11.0/Runner.dll';
    const batch = Object.fromEntries(issued.map(({ profile, policy, keys, xml, hex }) =>
        [profile, JSON.stringify({ profile, policy, keys, xml, hex, embedded: false })]));
    assert.equal(Object.keys(batch).length, 4);
    for (const flag of ['--verify', '--mcbor-verify']) {
        const response = JSON.parse(execFileSync('dotnet', [dll, '--portable', flag], {
            input: JSON.stringify(batch), encoding: 'utf8', timeout: 60000,
        }));
        for (const profile of Object.keys(batch)) {
            assert.equal(response[profile]?.valid, true, flag + '/' + profile + ': ' + (response[profile]?.error ?? 'verification failed'));
        }
    }
    return issued.length * 2;
}

const rows: Record<string, unknown>[] = [];
const observed = new Map<string, string[]>();
function save() {
    writeFileSync('results/browser-packages.json', JSON.stringify({
        seed: generated.seed, generated: Object.keys(generated.cases).length,
        targets: targets.map(({ name, packages }) => ({ name, packages })), rows,
    }, null, 2));
}
const apps: Awaited<ReturnType<typeof bundle>>[] = [];
for (const target of targets) {
    for (const crypto of [false, true]) apps.push(await bundle(target, crypto));
}
for (const engine of [chromium, firefox, webkit]) {
    const browser = await engine.launch();
    try {
        for (const app of apps) {
            const row = { engine: engine.name(), version: browser.version(), target: app.target.name,
                crypto: app.crypto, bytes: app.bytes, sha256: app.sha256 };
            const id = [row.engine, row.target, row.crypto ? 'crypto' : 'core'].join('/');
            try {
                const { issued, counts, differences } = await exercise(browser, app);
                // Even known release differences must agree across all engines and both entry modes.
                const baseline = observed.get(app.target.name);
                if (baseline) assert.deepEqual(differences, baseline, id + ' differs from the first browser');
                else observed.set(app.target.name, differences);
                if (issued.length) counts.dotnet = verifyWithDotnet(issued);
                const checks = Object.values(counts).reduce((a, b) => a + b, 0);
                rows.push({ ...row, checks, counts, differences });
                console.log(id, checks, 'passed,', differences.length, 'published 0.5.0 differences');
            } catch (error) {
                rows.push({ ...row, error: String(error) });
                console.error(id, error);
                process.exitCode = 1;
            }
            save();
        }
    } finally { await browser.close(); }
}
