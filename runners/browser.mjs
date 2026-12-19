// Run after conformance.py --export. Only public keys and signed XML leave the page.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFileSync, writeFileSync } from 'node:fs';
import { build } from 'esbuild';
import { chromium, firefox, webkit } from 'playwright';

/** @typedef {import('playwright').BrowserType} BrowserType */
/** @typedef {import('./dcc-signatures.mjs')} SuiteApi */
/** @typedef {import('../libs/DCC.TS/dist/index.js').DCCSignatureAlgorithm} DCCSignatureAlgorithm */
/** @typedef {import('../libs/DCC.TS/dist/index.js').DCCSignaturePolicy} DCCSignaturePolicy */
/** @typedef {{ version: string, rfcVectors: number, node: string[], dotnet: string[], errors: string[] }} EngineResult */

/** @param {string} file */
const read = file => readFileSync(file, 'utf8');
const source = read('vectors/certificate.xml');
/** @type {{ m: string, ctx: string, tests: Record<string, { pk: string, s: string, sWithContext: string }> }} */
const vectors = JSON.parse(read('vectors/rfc10073.json'));
/** @type {{ signaturePaths: Record<string, unknown>, signaturePeers: Record<string, string[]>, compositeProviders: Record<string, string[] | undefined> }} */
const report = JSON.parse(read('results/report.json'));
// Sample both SLH-DSA hash families here. The Node matrix covers all twelve parameter sets.
const profiles = Object.keys(report.signaturePaths).filter(p => !p.startsWith('slh-dsa-') || p.endsWith('-128f'));
assert.ok(profiles.includes('p256+ml-dsa-65'), 'Export the signatures suite first');
const bundle = await build({
    entryPoints: ['runners/dcc-signatures.mjs'], bundle: true, format: 'iife',
    globalName: 'suite', platform: 'browser', write: false, target: 'es2022',
});

/**
 * @param {string} command
 * @param {string[]} args
 * @param {Record<string, string>} documents
 * @param {string} label
 * @param {string[]} errors
 * @returns {string[]}
 */
function verifyBatch(command, args, documents, label, errors) {
    const names = Object.keys(documents);
    if (!names.length) return [];
    /** @type {Record<string, { valid?: boolean, error?: string, errors?: string[] }>} */
    let results;
    try {
        results = JSON.parse(execFileSync(command, [...args, '--verify'], {
            input: JSON.stringify(documents), encoding: 'utf8', maxBuffer: 8 * 1024 * 1024,
        }));
    } catch (error) {
        errors.push(`${label} batch failed: ${String(error)}`);
        return [];
    }
    /** @type {string[]} */
    const verified = [];
    for (const profile of names) {
        if (results[profile]?.valid === true) verified.push(profile);
        else errors.push(`${label} rejected ${profile}: ${JSON.stringify(results[profile])}`);
    }
    return verified;
}

/**
 * @param {BrowserType} engine
 * @returns {Promise<EngineResult>}
 */
async function exercise(engine) {
    /** @type {string[]} */
    const errors = [];
    const browser = await engine.launch();
    try {
        const page = await browser.newPage();
        await page.route('**/*', route => route.fulfill({ contentType: 'text/html', body: '<!doctype html>' }));
        await page.goto('http://localhost/');
        await page.addScriptTag({ content: bundle.outputFiles[0].text });
        let rfcVectors = 0;
        for (const [profile, row] of Object.entries(vectors.tests)) {
            try {
                const result = await page.evaluate(
                    /** @param {[DCCSignatureAlgorithm, { m: string, ctx: string, pk: string, s: string, sWithContext: string }]} args */
                    ([id, input]) => /** @type {{ suite: SuiteApi }} */ (/** @type {unknown} */ (globalThis)).suite.knownAnswer(id, input),
                    /** @type {[DCCSignatureAlgorithm, { m: string, ctx: string, pk: string, s: string, sWithContext: string }]} */ ([profile, { ...row, m: vectors.m, ctx: vectors.ctx }]),
                );
                if (result.empty === true && result.context === true && result.mismatch === false) rfcVectors++;
                else errors.push(`RFC 10073 KAT failed for ${profile}: ${JSON.stringify(result)}`);
            } catch (error) {
                errors.push(`RFC 10073 KAT threw for ${profile}: ${String(error)}`);
            }
        }
        /** @type {Record<string, string>} */
        const node = {};
        /** @type {Record<string, string>} */
        const dotnet = {};
        /** @type {Record<string, string>} */
        const portable = {};
        /** @type {Record<string, string>} */
        const edAdapter = {};
        for (const profile of profiles) {
            try {
                const providers = report.compositeProviders[profile];
                const usePortable = providers?.includes('portable');
                const netPeer = usePortable ? 'DCC.NET-Portable'
                    : report.signaturePeers[profile].find(p => p === 'DCC.NET' || p === 'DCC.NET-EdAdapter');
                const peer = netPeer ?? 'DCC.TS+Node';
                const stem = 'results/signatures/' + peer + '-' + profile;
                /** @type {DCCSignaturePolicy} */
                const policy = profile.includes('+') || providers ? 'RequireHybrid' : 'RequireAllPresentValid';
                const incoming = {
                    profile,
                    policy,
                    xml: read(stem + '.xml'),
                    keys: /** @type {string[]} */ (JSON.parse(read(stem + '.spki.json'))),
                };
                const signed = await page.evaluate(
                    /** @param {{ incoming: { profile: string, policy: DCCSignaturePolicy, xml: string, keys: string[] }, source: string }} args */
                    async ({ incoming, source }) => {
                        const suite = /** @type {{ suite: SuiteApi }} */ (/** @type {unknown} */ (globalThis)).suite;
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
                    },
                    { incoming, source },
                );
                node[profile] = JSON.stringify(signed);
                if (netPeer === 'DCC.NET-Portable') portable[profile] = node[profile];
                else if (netPeer === 'DCC.NET-EdAdapter') edAdapter[profile] = node[profile];
                else if (netPeer === 'DCC.NET') dotnet[profile] = node[profile];
            } catch (error) {
                errors.push(`${profile}: ${String(error)}`);
            }
        }
        const dll = 'runners/net/bin/Release/net11.0/Runner.dll';
        const verifiedNode = verifyBatch(process.execPath, ['runners/signatures.mts'], node, 'DCC.TS+Node', errors);
        const verifiedNet = verifyBatch('dotnet', [dll], dotnet, 'DCC.NET', errors);
        const verifiedPortable = verifyBatch('dotnet', [dll, '--portable'], portable, 'DCC.NET-Portable', errors);
        const verifiedEd = verifyBatch('dotnet', [dll, '--ed-adapter'], edAdapter, 'DCC.NET-EdAdapter', errors);
        return {
            version: browser.version(),
            rfcVectors,
            node: verifiedNode,
            dotnet: [...verifiedNet, ...verifiedPortable, ...verifiedEd],
            errors,
        };
    } finally {
        await browser.close();
    }
}

/** @type {Record<string, EngineResult>} */
const results = {};
for (const engine of [chromium, firefox, webkit]) {
    console.log('Testing ' + engine.name() + ' with ' + profiles.length + ' profiles');
    try {
        results[engine.name()] = await exercise(engine);
    } catch (error) {
        results[engine.name()] = {
            version: 'unavailable',
            rfcVectors: 0,
            node: [],
            dotnet: [],
            errors: [String(error)],
        };
    }
    writeFileSync('results/browser.json', JSON.stringify(results, null, 2));
}

const failures = Object.entries(results).flatMap(([engine, row]) => row.errors.map(err => `[${engine}] ${err}`));
if (failures.length) {
    for (const failure of failures) console.error('FAIL', failure);
    process.exitCode = 1;
}
