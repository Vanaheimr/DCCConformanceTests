// Both implementations run in the same browser. The host supplies only
// fixtures, the actual Wasm module and independently checked expectations.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { checkGeneratedWasm } from './wasm-generated.mjs';
import { exchanges, replay } from './wasm-verification.mjs';
import { simulate } from './wasm-simulation.mjs';
import { readFileSync, writeFileSync } from 'node:fs';
import { build } from 'esbuild';
import { chromium, firefox, webkit } from 'playwright';

const read = (file) => readFileSync(file, 'utf8');
const json = (file) => JSON.parse(read('results/' + file + '.json'));
const report = json('report');
const full = !process.argv[2];
const documents = full || process.argv[2] === '--rust';
const semantic = full || process.argv[2] === '--schematron';
const metrology = full || process.argv[2] === '--metrology';
const generated = full || process.argv[2] === '--generated';
if (generated) assert.ok(report.generated?.cases, 'Export the generated suite first');
const matrices = {};
for (const [group, count] of [['verification', report.verificationCases], ['resources', report.resourceCases]]) {
    if (!full && process.argv[2] !== '--' + group) continue;
    assert.ok(count, 'Export the ' + group + ' suite first');
    matrices[group] = Object.entries(json(group));
    assert.equal(matrices[group].length, count);
}
assert.ok(documents || semantic || metrology || generated || Object.keys(matrices).length,
    'Choose --rust, --schematron, --metrology, --generated, --verification, --resources or the full export');
const decisions = metrology ? json('decisions') : {};
const simulations = [];
if (metrology) {
    const cases = Object.entries(decisions).filter(([key]) => key.startsWith('decision/DCC.TS/'));
    assert.equal(cases.length, report.decisionCases + report.jointDecisionCases);
    assert.equal(cases.length, report.rustDecisionCases);
    assert.ok(report.decisionCases && report.jointDecisionCases, 'Export the metrology suite first');
    for (const [key, { input }] of cases) {
        const id = key.slice('decision/DCC.TS/'.length);
        const imports = {};
        for (const wire of ['xml', 'hex']) {
            const row = decisions['decision/DCC.NET->DCC.TS/' + wire + '/' + id];
            if (row) imports[wire] = JSON.parse(row.input)[wire];
        }
        simulations.push({ group: 'decisions', id, request: JSON.parse(input), imports });
    }
    for (const [group, file, count] of [
        ['gum', 'gum', report.gumCases], ['calibration', 'calibration', report.calibrationCases],
        ['mc', 'monte-carlo', report.monteCarloCases], ['joint', 'joint', report.jointCases],
        ['validation', 'validation', report.validationCases], ['conformity', 'conformity', report.conformityCases],
    ]) {
        const rows = json(file);
        const prefix = group + '/DCC.TS/';
        const inputs = Object.keys(rows).filter(k => k.startsWith(prefix));
        assert.ok(count && inputs.length === count, 'Export the metrology suite first');
        for (const key of inputs) {
            const id = key.slice(prefix.length);
            const request = JSON.parse(rows[key].input);
            const readPeer = (kind) => JSON.parse(rows[group + '/DCC.NET->DCC.TS/' + kind + id].input);
            if (group === 'gum' || group === 'calibration') {
                const imports = rows[group + '/DCC.NET->DCC.TS/compact/' + id]
                    ? { compact: readPeer('compact/'), structured: readPeer('structured/') } : {};
                simulations.push({ group, id, request, imports });
                continue;
            }
            const imports = request.capture && group !== 'mc' ? readPeer('')
                : request.capture ? { sample: readPeer(''), interval: readPeer('interval/') }
                : request.units ? { compact: readPeer('compact/'), structured: readPeer('structured/') } : {};
            simulations.push({ group, id, request, imports });
        }
    }
}
const files = documents ? json('rust-documents') : {};
const wire = documents ? json('rust-mcbor') : {};
const cases = semantic ? report.schematron.cases : {};
if (documents) {
    assert.equal(Object.keys(files).length, report.rust.documents.documents);
    assert.deepEqual(Object.keys(files).sort(), Object.keys(wire).sort());
    assert.ok(Object.keys(files).length);
}
if (semantic) assert.ok(Object.keys(cases).length);
const bundle = await build({
    entryPoints: ['runners/dcc-browser.mjs'],
    bundle: true,
    format: 'iife',
    globalName: 'ts',
    platform: 'browser',
    write: false,
    target: 'es2022',
});
const source = read('vectors/certificate.xml');
const moduleRoot = 'libs/DCC.RS/target/browser/';
const resources = new Map([
    ['/', ['text/html', '<!doctype html><script src="/ts.js"></script>']],
    ['/ts.js', ['text/javascript', bundle.outputFiles[0].text]],
    ['/dcc.js', ['text/javascript', read(moduleRoot + 'dcc.js')]],
    ['/dcc_bg.wasm', ['application/wasm', readFileSync(moduleRoot + 'dcc_bg.wasm')]],
]);
const profiles = ['p256', 'ed25519', 'ml-dsa-44', 'mldsa44-ed25519-sha512'];
const results = {};
for (const engine of [chromium, firefox, webkit]) {
    const browser = await engine.launch();
    const name = engine.name();
    const errors = [];
    const stats = (results[name] = {
        version: browser.version(),
        documents: 0,
        schematron: 0,
        signatures: 0,
        negative: 0,
        errors,
    });
    try {
        const page = await browser.newPage();
        page.on('pageerror', (e) => errors.push(String(e)));
        await page.route('**/*', (route) => {
            const url = new URL(route.request().url());
            const asset = resources.get(url.pathname);
            if (url.origin !== 'http://localhost' || !asset) return route.abort();
            return route.fulfill({ contentType: asset[0], body: asset[1] });
        });
        await page.goto('http://localhost/');
        await page.evaluate(async () => {
            const rs = await import('/dcc.js');
            const module = await rs.default();
            if (!(module.memory instanceof WebAssembly.Memory) || rs.schemaVersion() !== '3.4.0-rc.4')
                throw Error('Wrong Wasm profile');
            globalThis.rs = rs;
        });
        if (generated) {
            stats.generated = await checkGeneratedWasm(page, report.generated, errors);
            console.log(name, 'Generated', stats.generated);
        }
        for (const [group, exported] of Object.entries(matrices)) {
            const live = await exchanges(page, group, exported);
            assert.equal(live.length, 16);
            const cases = [...exported, ...live];
            stats[group] = 0;
            stats[group + 'Exchanges'] = 0;
            for (let i = 0; i < cases.length; i += 16) {
                const batch = cases.slice(i, i + 16);
                const requests = batch.map(([, { request }]) => request);
                const results = await page.evaluate(replay, { group, requests });
                for (const [index, [id, { expected }]] of batch.entries()) {
                    for (const peer of ['rs', 'ts']) {
                        const actual = results[index][peer];
                        assert.deepEqual(actual, expected, name + '/' + peer + '/' + group + '/' + id + ' ' + JSON.stringify(actual));
                    }
                    if (i + index < exported.length) stats[group]++;
                    else stats[group + 'Exchanges']++;
                }
            }
            console.log(name, group, stats[group], 'shared cases and', stats[group + 'Exchanges'], 'live cases per implementation');
        }
        if (metrology) {
            const output = { decisions: {}, gum: {}, calibration: {}, mc: {}, joint: {}, validation: {}, conformity: {} };
            for (const { group, id, request, imports } of simulations) {
                try {
                    output[group][id] = await page.evaluate(simulate, { request, group, imports });
                } catch (e) {
                    errors.push(group + '/' + id + ' ' + String(e));
                }
            }
            const summary = JSON.parse(execFileSync('python', ['-m', 'suite.metrology.wasm_checks'], {
                input: JSON.stringify(output), encoding: 'utf8', maxBuffer: 16 * 1024 * 1024,
            }));
            for (const [group, row] of Object.entries(summary)) {
                stats[group] = { cases: row.cases, exchanges: row.exchanges };
                errors.push(...row.errors);
                console.log(name, group, row.cases, 'cases,', row.exchanges,
                    group === 'decisions' ? 'DCC exchanges' : 'D-SI exchanges');
            }
        }
        const ids = Object.keys(files);
        for (let i = 0; i < ids.length; i += 20) {
            const batch = ids.slice(i, i + 20).map((id) => ({ id, xml: files[id], hex: wire[id] }));
            const passed = await page.evaluate((rows) => {
                const { ts, rs } = globalThis;
                const toHex = (b) => Array.from(b, (v) => v.toString(16).padStart(2, '0')).join('');
                return rows.map(({ id, xml, hex }) => {
                    try {
                        rs.validateXml(xml);
                        const rustXml = rs.canonicalXml(xml);
                        const rustHex = toHex(rs.encodeMcbor(xml));
                        const jsHex = ts.encodeMcborDcc(rustXml);
                        const js = ts.decodeMcborDcc(rustHex);
                        const round = rs.decodeMcbor(
                            Uint8Array.from(jsHex.match(/../g), (v) => parseInt(v, 16)),
                        );
                        if (
                            !js.valid ||
                            js.xml !== xml ||
                            js.hex !== hex ||
                            rustXml !== xml ||
                            jsHex !== hex ||
                            rustHex !== hex ||
                            round !== xml ||
                            ts.canonicalXml(round) !== xml
                        )
                            throw Error('XML or mCBOR differs from the checked source');
                        return null;
                    } catch (e) {
                        return id + ': ' + String(e);
                    }
                });
            }, batch);
            errors.push(...passed.filter(Boolean));
            stats.documents += passed.filter((v) => !v).length;
        }
        const keys = Object.keys(cases);
        for (let i = 0; i < keys.length; i += 32) {
            const rows = keys
                .slice(i, i + 32)
                .map((key) => ({
                    key,
                    xml: read('results/schematron/' + key + '.xml'),
                    expected: cases[key]['dcc-3.4.0'].findings,
                }));
            const failed = await page.evaluate((rows) => {
                const normalized = (fs) =>
                    JSON.stringify(fs.map((f) => [f.id, f.role, f.location, f.message]).sort());
                const failures = [];
                for (const { key, xml, expected } of rows) {
                    for (const [writer, verdict] of [
                        ['Rust', JSON.parse(globalThis.rs.validateSchematron(xml))],
                        ['TS', globalThis.ts.DCCSchematron.validate(xml)],
                    ]) {
                        if (
                            verdict.isValid !== !expected.some((f) => f.role === 'error') ||
                            normalized(verdict.findings) !== normalized(expected)
                        )
                            failures.push(key + ' ' + writer + ' differs from SaxonC');
                    }
                }
                return failures;
            }, rows);
            stats.schematron += 2 * rows.length - failed.length;
            errors.push(...failed);
        }
        stats.negative = await page.evaluate((xml) => {
            const { ts, rs } = globalThis;
            const rejects = (fn) => {
                try {
                    fn();
                    return false;
                } catch {
                    return true;
                }
            };
            const broken = [
                xml.replace('3.4.0-rc.4', '3.3.0'),
                xml.replace('800.00', '12,5'),
                xml.replace('2024-02-29', '2025-02-29'),
            ];
            for (const bad of broken)
                if (!rejects(() => rs.validateXml(bad)) || ts.validateXml(bad).valid)
                    throw Error('Invalid XML accepted');
            const bytes = rs.encodeMcbor(xml);
            for (const bad of [bytes.slice(0, -1), new Uint8Array([...bytes, 0])]) {
                if (
                    !rejects(() => rs.decodeMcbor(bad)) ||
                    !rejects(() => ts.DigitalCalibrationCertificate.parseAuto(bad))
                )
                    throw Error('Invalid payload accepted');
            }
            return broken.length + 2;
        }, source);
        for (const profile of profiles) {
            try {
                await page.evaluate(
                    async ({ profile, source }) => {
                        const { rs, ts } = globalThis;
                        const check = (v, why) => {
                            if (!v) throw Error(why);
                        };
                        const toHex = (b) => Array.from(b, (v) => v.toString(16).padStart(2, '0')).join('');
                        const decode = (s) => Uint8Array.from(atob(s), (x) => x.charCodeAt(0));
                        const key = new rs.Signer(profile);
                        const bytes = rs.encodeMcbor(source);
                        const policy = 'RequireAllPresentValid';
                        try {
                            const keys = [btoa(String.fromCharCode(...key.spki()))];
                            const xml = key.signXml(source);
                            const signed = key.signCose(bytes, []);
                            const checked = await ts.check({ xml, profile, keys, policy });
                            check(checked.valid, 'Rust XML rejected by TS ' + checked.errors.join(', '));
                            check(
                                !(
                                    await ts.check({
                                        xml: xml.replace('800.00', '801.00'),
                                        profile,
                                        keys,
                                        policy,
                                    })
                                ).valid,
                                'TS XML mutation',
                            );
                            const result = await ts.checkMcbor({ hex: toHex(signed), profile, keys, policy });
                            check(
                                result.valid && result.xml === rs.canonicalXml(source),
                                'Rust COSE rejected by TS',
                            );
                            signed[signed.length - 1] ^= 1;
                            check(
                                !(await ts.checkMcbor({ hex: toHex(signed), profile, keys, policy })).valid,
                                'TS COSE mutation',
                            );
                            const issued = await ts.issue(profile, source);
                            const envelope = await ts.issueMcbor(profile, source);
                            const cert = Uint8Array.from(envelope.hex.match(/../g), (v) => parseInt(v, 16));
                            const embedded = JSON.parse(rs.verifyXml(issued.xml));
                            const portable = JSON.parse(rs.verifyCose(cert, []));
                            check(
                                embedded.valid &&
                                    portable.valid &&
                                    !embedded.authenticated &&
                                    !portable.authenticated,
                                'embedded trust',
                            );
                            const pub = new rs.TrustedKey(profile, decode(issued.keys[0]));
                            const other = new rs.TrustedKey(profile, decode(envelope.keys[0]));
                            try {
                                check(JSON.parse(pub.verifyXml(issued.xml)).authenticated, 'XML pin');
                                check(!JSON.parse(other.verifyXml(issued.xml)).authenticated, 'wrong pin');
                                check(
                                    !JSON.parse(pub.verifyXml(issued.xml.replace('800.00', '801.00'))).valid,
                                    'Rust XML mutation',
                                );
                                check(JSON.parse(other.verifyCose(cert, [])).authenticated, 'COSE pin');
                                check(toHex(other.openCose(cert, [])) === toHex(bytes), 'COSE payload');
                                check(!JSON.parse(other.verifyCose(cert, [1])).valid, 'external AAD');
                                cert[cert.length - 1] ^= 1;
                                check(!JSON.parse(other.verifyCose(cert, [])).valid, 'Rust COSE mutation');
                            } finally {
                                pub.free();
                                other.free();
                            }
                        } finally {
                            key.free();
                        }
                    },
                    { profile, source },
                );
                stats.signatures++;
            } catch (e) {
                errors.push(profile + ' ' + String(e));
            }
        }
    } finally {
        await browser.close();
    }
    console.log(
        name,
        stats.documents,
        'documents,',
        stats.schematron,
        'diagnostics comparisons,',
        stats.negative,
        'negative cases,',
        stats.signatures,
        'signature profiles',
        errors.slice(0, 3),
    );
    writeFileSync('results/wasm.json', JSON.stringify(results, null, 2));
    if (errors.length) process.exitCode = 1;
}
