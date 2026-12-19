// Run after conformance.py --export. Only public keys and signed XML leave the page.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFileSync, writeFileSync } from 'node:fs';
import { build } from 'esbuild';
import { chromium, firefox, webkit } from 'playwright';

const read = file => readFileSync(file, 'utf8');
const source = read('vectors/certificate.xml');
const vectors = JSON.parse(read('vectors/rfc10073.json'));
const report = JSON.parse(read('results/report.json'));
// Sample both SLH-DSA hash families here. The Node matrix covers all twelve parameter sets.
const profiles = Object.keys(report.signaturePaths).filter(p => !p.startsWith('slh-dsa-') || p.endsWith('-128f'));
assert.ok(profiles.includes('p256+ml-dsa-65'), 'Export the signatures suite first');
const bundle = await build({
    entryPoints: ['runners/dcc-signatures.mjs'], bundle: true, format: 'iife',
    globalName: 'suite', platform: 'browser', write: false, target: 'es2022',
});

function verifyBatch(command, args, documents) {
    if (!Object.keys(documents).length) return;
    const results = JSON.parse(execFileSync(command, [...args, '--verify'], {
        input: JSON.stringify(documents), encoding: 'utf8', maxBuffer: 8 * 1024 * 1024,
    }));
    for (const profile of Object.keys(documents))
        assert.equal(results[profile]?.valid, true, command + ' rejected ' + profile);
}

async function exercise(engine) {
    const browser = await engine.launch();
    try {
        const page = await browser.newPage();
        await page.route('**/*', route => route.fulfill({ contentType: 'text/html', body: '<!doctype html>' }));
        await page.goto('http://localhost/');
        await page.addScriptTag({ content: bundle.outputFiles[0].text });
        for (const [profile, row] of Object.entries(vectors.tests)) {
            const result = await page.evaluate(([id, input]) => suite.knownAnswer(id, input),
                [profile, { ...row, m: vectors.m, ctx: vectors.ctx }]);
            assert.deepEqual(result, { empty: true, context: true, mismatch: false }, profile);
        }
        const node = {}, dotnet = {}, portable = {};
        for (const profile of profiles) {
            const providers = report.compositeProviders[profile];
            const usePortable = providers?.includes('portable');
            const hasNet = usePortable || report.signaturePeers[profile].includes('DCC.NET');
            const peer = !hasNet ? 'DCC.TS+Node' : usePortable ? 'DCC.NET-Portable' : 'DCC.NET';
            const stem = 'results/signatures/' + peer + '-' + profile;
            const policy = profile.includes('+') || providers ? 'RequireHybrid' : 'RequireAllPresentValid';
            const incoming = { profile, policy, xml: read(stem + '.xml'), keys: JSON.parse(read(stem + '.spki.json')) };
            const signed = await page.evaluate(async ({ incoming, source }) => {
                const { profile, policy } = incoming;
                const received = await suite.check(incoming);
                if (!received.valid) throw Error(profile + ': ' + received.errors);
                const issued = await suite.issue(profile, source);
                const own = { ...issued, profile, policy };
                if (!(await suite.check(own)).valid) throw Error('Self-check failed for ' + profile);
                if ((await suite.check({ ...own, keys: incoming.keys })).valid ||
                    (await suite.check({ ...own, xml: own.xml.replace('>800.00<', '>800.01<') })).valid)
                    throw Error('Accepted invalid document for ' + profile);
                return own;
            }, { incoming, source });
            node[profile] = JSON.stringify(signed);
            if (hasNet) (usePortable ? portable : dotnet)[profile] = node[profile];
        }
        const dll = 'runners/net/bin/Debug/net11.0/Runner.dll';
        verifyBatch(process.execPath, ['runners/signatures.mts'], node);
        verifyBatch('dotnet', [dll], dotnet);
        verifyBatch('dotnet', [dll, '--portable'], portable);
        return { version: browser.version(), rfcVectors: Object.keys(vectors.tests).length,
            node: Object.keys(node), dotnet: [...Object.keys(dotnet), ...Object.keys(portable)] };
    } finally {
        await browser.close();
    }
}

const results = {};
for (const engine of [chromium, firefox, webkit]) {
    console.log('Testing ' + engine.name() + ' with ' + profiles.length + ' profiles');
    results[engine.name()] = await exercise(engine);
    writeFileSync('results/browser.json', JSON.stringify(results, null, 2));
}
