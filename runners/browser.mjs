// Run after conformance.py --export. Only public keys and signed XML leave the page.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFileSync, writeFileSync } from 'node:fs';
import { build } from 'esbuild';
import { chromium, firefox, webkit } from 'playwright';
import { exchangeDocuments, exchangeQuantities, runner as rustRunner } from './browser-rust.mjs';
import { checkGenerated } from './browser-generated.mjs';
import { checkGolden } from './browser-golden.mjs';
import { checkSchematron } from './browser-schematron.mjs';

/** @typedef {import('playwright').BrowserType} BrowserType */
/** @typedef {import('./dcc-browser.mjs')} SuiteApi */
/** @typedef {import('../libs/DCC.TS/dist/index.js').DCCSignatureAlgorithm} DCCSignatureAlgorithm */
/** @typedef {import('../libs/DCC.TS/dist/index.js').DCCSignaturePolicy} DCCSignaturePolicy */
/** @typedef {{ version: string, rustQuantities?: number, rustDocuments?: number, rustXml?: number, rustCose?: number, generated?: number, uncertainty: number, verification: number, resources: number, golden: number, rfcVectors: number, hashVectors: number, hashXmlVerified: string[], hashMlXmlVerified: string[], node: string[], dotnet: string[], xml: number, schematron: number, units: number, calibration: number, gum: number, monteCarlo: number, joint: number, validation: number, conformity: number, decisions: number, jointDecisions: number, mcbor: number, mcborDcc: number, errors: string[] }} EngineResult */

/** @param {string} file */
const read = file => readFileSync(file, 'utf8');
/** @typedef {import('./dcc-signatures.mjs').HashVector} HashVector */
/** @type {{tests: Record<string, HashVector>}} */
const hashVectorsFile = JSON.parse(read('vectors/hash-slh-dsa.json'));
/** @type {{tests: Record<string, HashVector>}} */
const hashMlVectorsFile = JSON.parse(read('vectors/hash-ml-dsa.json'));
assert.equal(Object.keys(hashVectorsFile.tests).length, 12);
assert.equal(Object.keys(hashMlVectorsFile.tests).length, 3);
const prehashVectors = { ...hashVectorsFile.tests, ...hashMlVectorsFile.tests };
const source = read('vectors/certificate.xml');
/** @type {{ m: string, ctx: string, tests: Record<string, { pk: string, s: string, sWithContext: string }> }} */
const vectors = JSON.parse(read('vectors/rfc10073.json'));
/** @type {Record<string, [string, string]>} */
const readings = JSON.parse(read('vectors/readings.json'));
/** @type {Record<string, string>} */
const mcborGolden = JSON.parse(read('vectors/mcbor.json'));
/** @type {Record<string, string>} */
const quantityFragments = JSON.parse(read('vectors/quantities.json'));
/** @type {{ rust?: { readings: number, quantities: {documents:number}, documents: {documents:number} }, generated?: Parameters<typeof checkGenerated>[1], xsdConstraints?: { cases?: number, documents?: number }, xsdPaths?: { documents?: number, mutations?: number }, uncertaintyCases?: number, resourceCases?: number, verificationCases?: number, golden?: {documents: number, cose: number}, schematron?: {cases?: import('./browser-schematron.mjs').Cases}, calibrationCases?: number, gumCases?: number, monteCarloCases?: number, jointCases?: number, validationCases?: number, conformityCases?: number, decisionCases?: number, jointDecisionCases?: number, signaturePaths: Record<string, unknown>, mcborSignaturePaths?: Record<string, { passed: number, expected: number }>, signaturePeers: Record<string, string[]>, compositeProviders: Record<string, string[] | undefined>, hashMlProviders?: Record<string, string[] | undefined> }} */
const report = JSON.parse(read('results/report.json'));
const schematronOnly = process.argv.includes('--schematron');
const uncertaintyOnly = process.argv.includes('--uncertainty');
const resourcesOnly = process.argv.includes('--resources');
const verificationOnly = process.argv.includes('--verification');
const pathsOnly = process.argv.includes('--paths');
const readingsOnly = process.argv.includes('--readings');
const generatedOnly = process.argv.includes('--generated');
const constraintsOnly = process.argv.includes('--constraints');
const goldenOnly = process.argv.includes('--golden');
const metrologyOnly = process.argv.includes('--metrology');
const semanticCases = report.schematron?.cases;
// Verify every selected HashSLH-DSA profile. Limit expensive browser key generation to 128f.
const profiles = Object.keys(report.signaturePaths).filter(p => !p.startsWith('slh-dsa-') || p.endsWith('-128f'));
if (schematronOnly) assert.ok(semanticCases && Object.keys(semanticCases).length, 'Export the Schematron suite first');
else if (metrologyOnly) assert.ok(report.jointDecisionCases && report.decisionCases && report.conformityCases && report.validationCases && report.jointCases && report.monteCarloCases && report.gumCases && report.calibrationCases, 'Export the metrology suite first');
else if (uncertaintyOnly) assert.ok(report.uncertaintyCases, 'Export the uncertainty suite first');
else if (resourcesOnly) assert.ok(report.resourceCases, 'Export the resource suite first');
else if (verificationOnly) assert.ok(report.verificationCases, 'Export the verification suite first');
else if (pathsOnly) assert.ok(report.xsdPaths?.documents, 'Export the paths suite first');
else if (readingsOnly) assert.ok(report.rust?.readings, 'Export the rust suite first');
else if (generatedOnly) assert.ok(report.generated?.cases, 'Export the generated suite first');
else if (constraintsOnly) assert.ok(report.xsdConstraints?.documents, 'Export the constraints suite first');
else if (goldenOnly) assert.ok(report.golden?.documents && report.golden.cose, 'Export the golden suite first');
else assert.ok(profiles.includes('p256+ml-dsa-65'), 'Export the signatures suite first');
/** @type {Record<string, {input: string, expected: unknown}>} */
const calibrationCases = report.calibrationCases ? JSON.parse(read('results/calibration.json')) : {};
/** @type {Record<string, {input: string, expected: unknown}>} */
const gumCases = report.gumCases ? JSON.parse(read('results/gum.json')) : {};
for (const [group, count, cases] of /** @type {const} */ ([
    ['gum', report.gumCases, gumCases], ['calibration', report.calibrationCases, calibrationCases],
])) {
    if (!count) continue;
    assert.equal(Object.keys(cases).filter(k => k.startsWith(group + '/DCC.TS/')).length, count);
    const imports = Object.keys(cases).filter(k => k.startsWith(group + '/DCC.NET->DCC.TS/'));
    assert.ok(imports.length > 0);
    for (const key of imports) for (const peer of ['DCC.NET', 'DCC.RS']) {
        assert.ok(cases[key.replace('DCC.NET->DCC.TS', peer + '->DCC.TS')]);
        assert.ok(cases[key.replace('DCC.NET->DCC.TS', 'browser->' + peer)]);
    }
}
/** @type {Record<string, {input: string, expected: unknown}>} */
const mcCases = report.monteCarloCases ? JSON.parse(read('results/monte-carlo.json')) : {};
if (report.monteCarloCases) {
    assert.equal(Object.keys(mcCases).filter(k => k.startsWith('mc/DCC.TS/')).length, report.monteCarloCases);
    const imports = Object.keys(mcCases).filter(k => k.startsWith('mc/DCC.NET->DCC.TS/'));
    assert.ok(imports.length > 0);
    for (const key of imports) for (const peer of ['DCC.NET', 'DCC.RS']) {
        assert.ok(mcCases[key.replace('DCC.NET->DCC.TS', peer + '->DCC.TS')]);
        assert.ok(mcCases[key.replace('DCC.NET->DCC.TS', 'browser->' + peer)]);
    }
}
/** @type {Record<string, {input: string, expected: unknown}>} */
const jointCases = report.jointCases ? JSON.parse(read('results/joint.json')) : {};
if (report.jointCases) {
    assert.equal(Object.keys(jointCases).filter(k => k.startsWith('joint/DCC.TS/')).length, report.jointCases);
    const imports = Object.keys(jointCases).filter(k => k.startsWith('joint/DCC.NET->DCC.TS/'));
    const exports = Object.entries(jointCases).filter(([key, row]) =>
        key.startsWith('joint/DCC.TS/') && JSON.parse(row.input).units);
    assert.ok(exports.length > 0);
    assert.equal(imports.length, 2 * exports.length);
    for (const key of imports) for (const peer of ['DCC.NET', 'DCC.RS']) {
        assert.ok(jointCases[key.replace('DCC.NET->DCC.TS', peer + '->DCC.TS')]);
        assert.ok(jointCases[key.replace('DCC.NET->DCC.TS', 'browser->' + peer)]);
    }
}
/** @type {Record<string, {input: string, expected: unknown}>} */
const validationCases = report.validationCases ? JSON.parse(read('results/validation.json')) : {};
/** @type {Record<string, {input: string, expected: {rejected?: boolean}}>} */
const decisionCases = report.decisionCases ? JSON.parse(read('results/decisions.json')) : {};
if (report.decisionCases) {
    const direct = Object.keys(decisionCases).filter(k => k.startsWith('decision/DCC.TS/'));
    const joint = direct.filter(k => JSON.parse(decisionCases[k].input).joint);
    assert.equal(direct.length - joint.length, report.decisionCases);
    assert.equal(joint.length, report.jointDecisionCases);
    const issued = direct.filter(k => JSON.parse(decisionCases[k].input).capture && !decisionCases[k].expected.rejected);
    assert.ok(issued.length > 0);
    for (const key of issued) {
        for (const wire of ['xml', 'hex']) {
            assert.ok(decisionCases[key.replace('/DCC.TS/', '/DCC.NET->DCC.TS/' + wire + '/')]);
            assert.ok(decisionCases[key.replace('/DCC.TS/', '/browser->DCC.NET/' + wire + '/')]);
            assert.ok(decisionCases[key.replace('/DCC.TS/', '/DCC.RS->DCC.TS/' + wire + '/')]);
            assert.ok(decisionCases[key.replace('/DCC.TS/', '/browser->DCC.RS/' + wire + '/')]);
        }
    }
}
/** @type {Record<string, {input: string, expected: unknown}>} */
const conformityCases = report.conformityCases ? JSON.parse(read('results/conformity.json')) : {};
for (const [prefix, count, cases] of /** @type {const} */ ([
    ['validation', report.validationCases, validationCases],
    ['conformity', report.conformityCases, conformityCases],
])) {
    if (!count) continue;
    const direct = Object.keys(cases).filter(k => k.startsWith(prefix + '/DCC.TS/'));
    assert.equal(direct.length, count);
    const transfers = direct.filter(k => JSON.parse(cases[k].input).capture);
    assert.ok(transfers.length > 0);
    for (const key of transfers) for (const peer of ['DCC.NET', 'DCC.RS']) {
        assert.ok(cases[key.replace('/DCC.TS/', '/' + peer + '->DCC.TS/')]);
        assert.ok(cases[key.replace('/DCC.TS/', '/browser->' + peer + '/')]);
    }
}
const bundle = await build({
    entryPoints: ['runners/dcc-browser.mjs'], bundle: true, format: 'iife',
    globalName: 'suite', platform: 'browser', write: false, target: 'es2022',
});

/** @type {Record<string, [string | null, string | null]>} */
const unitExpectations = {
    'dc-voltage': ['volts', '800'],
    'reverse-current': ['amperes', '-12.345'],
    'zero-current': ['amperes', '0'],
    'active-power': ['watts', '1456.7'],
    'kilowatt': ['watts', '22500'],
    'milli-volt': ['volts', '-0.000007'],
    'small-current': ['amperes', '0.0000000000000000000000000001'],
    'beyond-js-integer': ['volts', '9007199254740993'],
    'frequency': [null, null],
    'resistance': [null, null],
    'temperature': [null, null],
    'duration': [null, null],
    'length': [null, null],
};

/** @param {string} value */
function normalizeDecimal(value) {
    const trimmed = value.trim();
    const neg = trimmed.startsWith('-');
    const body = neg || trimmed.startsWith('+') ? trimmed.slice(1) : trimmed;
    const [whole, frac = ''] = body.split('.');
    const w = whole.replace(/^0+/, '') || '0';
    const f = frac.replace(/0+$/, '');
    const normalized = f ? `${w}.${f}` : w;
    return normalized === '0' ? '0' : neg ? `-${normalized}` : normalized;
}

/**
 * @param {string} value
 * @param {string} unit
 */
function readingXml(value, unit) {
    return source
        .replace('<si:value>800.00</si:value>', `<si:value>${value}</si:value>`)
        .replace('<si:unit>\\volt</si:unit>', `<si:unit>${unit}</si:unit>`);
}

function buildXmlCases() {
    /** @type {Array<{ name: string, xml: string, expectedValid: boolean }>} */
    const cases = [
        { name: 'certificate', xml: source, expectedValid: true },
        { name: 'prefix-default', xml: source.replace('xmlns:dcc=', 'xmlns=').replaceAll('dcc:', ''), expectedValid: true },
        {
            name: 'prefix-aliases',
            xml: source.replace('xmlns:dcc=', 'xmlns:cert=').replaceAll('dcc:', 'cert:')
                .replace('xmlns:si=', 'xmlns:unit=').replaceAll('si:', 'unit:'),
            expectedValid: true,
        },
        { name: 'missing-version', xml: source.replace(' schemaVersion="3.4.0-rc.4"', ''), expectedValid: false },
        { name: 'invalid-date', xml: source.replace('2024-02-29', '2026-02-30'), expectedValid: false },
        { name: 'decimal-comma', xml: source.replace('>800.00<', '>12,5<'), expectedValid: false },
        { name: 'wrong-namespace', xml: source.replace('https://ptb.de/dcc', 'urn:example:other'), expectedValid: false },
    ];
    for (const [name, fragment] of Object.entries(quantityFragments)) {
        cases.push({
            name: `quantity-${name}`,
            xml: source.replace('<si:real><si:value>800.00</si:value><si:unit>\\volt</si:unit></si:real>', fragment),
            expectedValid: true,
        });
    }
    return cases;
}

/**
 * @param {string} command
 * @param {string[]} args
 * @param {Record<string, string>} documents
 * @param {string} label
 * @param {string[]} errors
 * @returns {string[]}
 */
function runBatch(command, args, documents, label, errors) {
    const names = Object.keys(documents);
    if (!names.length) return [];
    /** @type {Record<string, { valid?: boolean, error?: string, errors?: string[] }>} */
    let results;
    try {
        results = JSON.parse(execFileSync(command, args, {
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

/** @param {string} version @param {string[]} errors @returns {EngineResult} */
function emptyResult(version, errors) {
    return {
        version, errors, uncertainty: 0, verification: 0, resources: 0, golden: 0, rfcVectors: 0, hashVectors: 0, hashXmlVerified: [], hashMlXmlVerified: [],
        node: [], dotnet: [], xml: 0, schematron: 0, units: 0, calibration: 0, gum: 0, monteCarlo: 0, joint: 0, validation: 0, conformity: 0, decisions: 0, jointDecisions: 0, mcbor: 0, mcborDcc: 0,
    };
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
        const dll = 'runners/net/bin/Release/net11.0/Runner.dll';
        let readingCount = 0;
        let rustQuantities = 0;
        let rustDocuments = 0;
        if (report.rust && (readingsOnly || process.argv.length === 2)) {
            /** @type {{xml: Record<string, string>, hex: Record<string, string>}} */
            const data = JSON.parse(read('results/rust.json'));
            const ids = Object.keys(data.xml);
            assert.equal(ids.length, report.rust.readings);
            assert.deepEqual(ids.sort(), Object.keys(data.hex).sort());
            for (const id of ids) {
                try {
                    const result = await page.evaluate(([xml, hex]) =>
                        /** @type {{ suite: SuiteApi }} */ (/** @type {unknown} */ (globalThis)).suite.exchangeReading(xml, hex),
                        [data.xml[id], data.hex[id]]);
                    assert.equal(result.encoded, data.hex[id]);
                    assert.equal(result.reencoded, data.hex[id]);
                    assert.equal(result.negativeZero, id.startsWith('negative-zero-'));
                    readingCount++;
                } catch (error) {
                    errors.push(`reading/${id} failed: ${String(error)}`);
                }
            }
            console.log(engine.name(), 'Standalone mCBOR-DCC readings:', readingCount);
            rustQuantities = await exchangeQuantities(page, report.rust.quantities.documents, errors);
            console.log(engine.name(), 'D-SI documents exchanged with Rust:', rustQuantities);
            rustDocuments = await exchangeDocuments(page, report.rust.documents.documents, errors);
            console.log(engine.name(), 'Complete DCCs exchanged with Rust:', rustDocuments);
            if (readingsOnly) return { ...emptyResult(browser.version(), errors), mcbor: readingCount, rustQuantities, rustDocuments };
        }
        let generated = 0;
        if (report.generated && (generatedOnly || process.argv.length === 2)) {
            generated = await checkGenerated(page, report.generated, errors);
            console.log(engine.name(), 'Generated documents, mutations and signature assessments:', generated);
            if (generatedOnly) return { ...emptyResult(browser.version(), errors), generated };
        }
        if (report.xsdConstraints?.documents && (constraintsOnly || process.argv.length === 2)) {
            /** @type {Record<string, string>} */
            const docs = JSON.parse(read('results/constraint-inputs.json'));
            /** @type {{cases: Record<string, {input: string, expected: boolean}>}} */
            const matrix = JSON.parse(read('results/xsd-constraints.json'));
            const ids = Object.keys(docs);
            assert.equal(ids.length, report.xsdConstraints.documents);
            assert.equal(Object.keys(matrix.cases).length, report.xsdConstraints.cases);
            assert.deepEqual(new Set(ids), new Set(Object.values(matrix.cases).map(row => row.input)));
            for (let i = 0; i < ids.length; i += 100) {
                const batch = ids.slice(i, i + 100);
                const verdicts = await page.evaluate(xml => {
                    const s = /** @type {{ suite: SuiteApi }} */ (/** @type {unknown} */ (globalThis)).suite;
                    return xml.map(value => s.validateXml(value).valid);
                }, batch.map(key => docs[key]));
                for (const [j, key] of batch.entries()) {
                    if (verdicts[j] !== matrix.cases[key].expected) errors.push('constraints/' + key);
                }
            }
            console.log(engine.name(), 'XSD constraint documents:', ids.length);
            if (constraintsOnly) return emptyResult(browser.version(), errors);
        }
        if (report.xsdPaths?.documents && (pathsOnly || process.argv.length === 2)) {
            /** @type {Record<string, {input: string, xml: string, hex: string}>} */
            const docs = JSON.parse(read('results/path-browser.json'));
            /** @type {{cases: Record<string, Record<string, boolean>>}} */
            const matrix = JSON.parse(read('results/xsd-paths.json'));
            assert.equal(Object.keys(docs).length, report.xsdPaths.documents);
            assert.deepEqual(Object.keys(docs).sort(), Object.keys(matrix.cases).sort());
            /** @type {Record<string, string>} */
            const invalid = JSON.parse(read('results/path-invalid.json'));
            assert.equal(Object.keys(invalid).length, report.xsdPaths.mutations);
            const accepted = await page.evaluate(rows => {
                const s = /** @type {{ suite: SuiteApi }} */ (/** @type {unknown} */ (globalThis)).suite;
                return Object.keys(rows).filter(id => s.validateXml(rows[id]).valid);
            }, invalid);
            for (const id of accepted) errors.push('paths/invalid/' + id + ' accepted');
            const checks = await page.evaluate(rows => {
                const s = /** @type {{ suite: SuiteApi }} */ (/** @type {unknown} */ (globalThis)).suite;
                return Object.entries(rows).map(([id, row]) => {
                    try {
                        const xml = s.DigitalCalibrationCertificate.parse(row.input).toCanonicalXmlString();
                        const back = s.decodeMcborDcc(row.hex);
                        const ok = xml === row.xml && s.encodeMcborDcc(row.input) === row.hex &&
                                   back.valid && back.xml === row.xml && back.hex === row.hex;
                        return { id, error: ok ? '' : 'XML or mCBOR mismatch' };
                    } catch (error) {
                        return { id, error: String(error) };
                    }
                });
            }, docs);
            for (const { id, error } of checks) {
                matrix.cases[id][engine.name()] = !error;
                if (error) errors.push('paths/' + id + ' ' + error);
            }
            writeFileSync('results/xsd-paths.json', JSON.stringify(matrix, null, 2));
            console.log(engine.name(), 'XSD path documents:', checks.length);
            if (pathsOnly) return emptyResult(browser.version(), errors);
        }
        let uncertainty = 0;
        if (report.uncertaintyCases && !resourcesOnly && !verificationOnly && !goldenOnly && !metrologyOnly && !schematronOnly) {
            /** @type {Record<string, {xml: string, canonical: string | null, hex: string | null, valid: boolean}>} */
            const cases = JSON.parse(read('results/uncertainty.json'));
            assert.equal(Object.keys(cases).length, report.uncertaintyCases);
            for (const [name, request] of Object.entries(cases)) {
                const ok = await page.evaluate(input => {
                    const s = /** @type {{ suite: SuiteApi }} */ (/** @type {unknown} */ (globalThis)).suite;
                    if (!input.valid) {
                        try { s.DigitalCalibrationCertificate.parse(input.xml); }
                        catch (error) {
                            return error instanceof Error && 'code' in error && error.code === 'ERR_DSI_QUANTITY_INVALID';
                        }
                        return false;
                    }
                    if (!input.hex || !input.canonical) return false;
                    const decoded = s.decodeMcborDcc(input.hex);
                    return decoded.valid && decoded.xml === input.canonical && decoded.hex === input.hex &&
                        s.encodeMcborDcc(input.xml) === input.hex &&
                        s.DigitalCalibrationCertificate.parse(input.xml).toCanonicalXmlString() === input.canonical;
                }, request);
                if (ok) uncertainty++;
                else errors.push('uncertainty/' + name);
            }
            console.log(engine.name(), 'Uncertainty:', uncertainty);
        }
        if (uncertaintyOnly) return { ...emptyResult(browser.version(), errors), uncertainty };
        let resources = 0;
        if (report.resourceCases && !verificationOnly && !goldenOnly && !metrologyOnly && !schematronOnly) {
            /** @type {Record<string, {request: Parameters<SuiteApi['resources']>[0], expected: unknown}>} */
            const cases = JSON.parse(read('results/resources.json'));
            assert.equal(Object.keys(cases).length, report.resourceCases);
            for (const [name, { request, expected }] of Object.entries(cases)) {
                const actual = await page.evaluate(input =>
                    /** @type {{ suite: SuiteApi }} */ (/** @type {unknown} */ (globalThis)).suite.resources(input), request);
                assert.deepEqual(actual, expected, 'Resource mismatch ' + name + ': ' + JSON.stringify(actual));
                resources++;
            }
            console.log(engine.name(), 'Resources:', resources);
        }
        if (resourcesOnly) return { ...emptyResult(browser.version(), errors), resources };
        let verification = 0;
        if (report.verificationCases) {
            /** @type {Record<string, {request: Parameters<SuiteApi['assess']>[0], expected: unknown}>} */
            const cases = JSON.parse(read('results/verification.json'));
            assert.equal(Object.keys(cases).length, report.verificationCases);
            for (const [name, { request, expected }] of Object.entries(cases)) {
                const actual = await page.evaluate(input =>
                    /** @type {{ suite: SuiteApi }} */ (/** @type {unknown} */ (globalThis)).suite.assess(input), request);
                assert.deepEqual(actual, expected, 'Verification mismatch ' + name + ': ' + JSON.stringify(actual));
                verification++;
            }
            console.log(engine.name(), 'Verification:', verification);
        }
        if (verificationOnly) return { ...emptyResult(browser.version(), errors), verification };
        const golden = report.golden?.documents ? await checkGolden(page, report.golden) : 0;
        if (golden) console.log(engine.name(), 'Golden:', golden);
        if (goldenOnly) return { ...emptyResult(browser.version(), errors), golden };
        let schematron = 0;
        if (semanticCases) {
            schematron = await checkSchematron(page, dll, semanticCases, errors);
            schematron += await checkSchematron(page, dll, semanticCases, errors, true);
            const count = Object.values(semanticCases).reduce((n, c) => n + 5 + (c.model ? (c.tsRejectsInterval ? 3 : 5) : 0), 0);
            console.log(engine.name(), 'Schematron:', schematron, '/', count);
        }
        if (schematronOnly) return { ...emptyResult(browser.version(), errors), schematron };

        // Replay checked Node cases and exchange XML with the native readers.
        let calibrationPassed = 0;
        let gumPassed = 0;
        let mcPassed = 0;
        let jointPassed = 0;
        let validationPassed = 0;
        let decisionsPassed = 0;
        let jointDecisionsPassed = 0;
        /** @type {Record<string, string>} */
        const decisionExports = {};
        /** @type {Record<string, string>} */
        const rustDecisionExports = {};
        let conformityPassed = 0;
        /** @type {Record<string, string>} */
        const conformityExports = {};
        /** @type {Record<string, string>} */
        const intervalPairs = {};
        /** @type {Record<string, string>} */
        const rustPairs = {};
        /** @type {Record<string, string>} */
        const rustConformity = {};
        /** @type {Record<string, string>} */
        const regions = {};
        /** @type {Record<string, string>} */
        const samples = {};
        /** @type {Record<string, string>} */
        const rustSamples = {};
        /** @type {Record<string, string>} */
        const rustRegions = {};
        /** @type {Record<string, string>} */
        const matrices = {};
        /** @type {Record<string, string>} */
        const rustMatrices = {};
        /** @type {Record<string, string>} */
        const curves = {};
        /** @type {Record<string, string>} */
        const rustCurves = {};
        for (const [name, row] of Object.entries({ ...calibrationCases, ...gumCases, ...mcCases, ...jointCases, ...validationCases, ...conformityCases, ...decisionCases })) {
            if (name.startsWith('decision/browser->') || name.startsWith('mc/browser->DCC.RS/')
                || name.startsWith('joint/browser->DCC.RS/') || name.startsWith('validation/browser->DCC.RS/')
                || name.startsWith('gum/browser->DCC.RS/') || name.startsWith('calibration/browser->DCC.RS/')
                || name.startsWith('conformity/browser->DCC.RS/')) continue;
            try {
                const category = name.split('/')[0];
                const result = await page.evaluate(
                    /** @param {{input: string, category: string}} request */
                    request => {
                        const api = /** @type {{ suite: SuiteApi }} */ (/** @type {unknown} */ (globalThis)).suite;
                        switch (request.category) {
                            case 'decision': return api.decision(request.input);
                            case 'conformity': return api.conformity(request.input);
                            case 'validation': return api.validation(request.input);
                            case 'joint': return api.joint(request.input);
                            case 'mc': return api.monteCarlo(request.input);
                            case 'gum': return api.gum(request.input);
                            default: return api.calibration(request.input);
                        }
                    }, { input: row.input, category },
                );
                if (name.startsWith('conformity/browser->DCC.NET/')) {
                    assert.ok('xml' in result && result.xml);
                    const { kind, unit, tolerance, acceptance, guard, measured } = JSON.parse(row.input);
                    conformityExports[name] = JSON.stringify({
                        xml: result.xml, kind, unit, tolerance, acceptance, guard,
                        ...(kind === 'samples' ? { measured } : {}),
                    });
                    rustConformity[name.replace('->DCC.NET/', '->DCC.RS/')] = conformityExports[name];
                    continue;
                }
                if (name.startsWith('validation/browser->DCC.NET/')) {
                    assert.ok('xml' in result && result.xml && 'gumXml' in result && result.gumXml);
                    intervalPairs[name] = JSON.stringify({
                        xml: result.xml, gumXml: result.gumXml, digits: JSON.parse(row.input).digits,
                    });
                    rustPairs[name.replace('->DCC.NET/', '->DCC.RS/')] = intervalPairs[name];
                    continue;
                }
                if (name.startsWith('joint/browser->DCC.NET/')) {
                    assert.ok('xml' in result && result.xml);
                    regions[name] = JSON.stringify({ xml: result.xml });
                    rustRegions[name.replace('->DCC.NET/', '->DCC.RS/')] = regions[name];
                    continue;
                }
                if (name.startsWith('mc/browser->DCC.NET/')) {
                    assert.ok('xml' in result && result.xml);
                    const { probability, interval } = JSON.parse(row.input);
                    if (name.includes('/interval/')) {
                        assert.ok('resultXml' in result && result.resultXml);
                        samples[name] = JSON.stringify({ resultXml: result.resultXml });
                    } else samples[name] = JSON.stringify({ xml: result.xml, probability, interval });
                    rustSamples[name.replace('->DCC.NET/', '->DCC.RS/')] = samples[name];
                    continue;
                }
                if (name.startsWith('calibration/browser->DCC.NET/')) {
                    assert.ok('transfer' in result && result.transfer);
                    const { live, reference, indicated, format, ...options } = JSON.parse(row.input);
                    curves[name] = JSON.stringify({ ...options, transfer: result.transfer });
                    rustCurves[name.replace('->DCC.NET/', '->DCC.RS/')] = curves[name];
                    continue;
                }
                if (name.startsWith('gum/browser->DCC.NET/')) {
                    assert.ok('xml' in result && result.xml);
                    const { jacobian, k, format, budget } = JSON.parse(row.input);
                    matrices[name] = JSON.stringify({ xml: result.xml, jacobian, k, format, budget });
                    rustMatrices[name.replace('->DCC.NET/', '->DCC.RS/')] = matrices[name];
                    continue;
                }
                assert.deepEqual(result, row.expected);
                if (category === 'decision') {
                    if ('hex' in result && result.hex && 'xml' in result && result.xml) {
                        const { xml, capture, ...rule } = JSON.parse(row.input);
                        assert.ok(xml && capture);
                        for (const wire of /** @type {const} */ (['xml', 'hex'])) {
                            const key = name.replace('/DCC.TS/', '/browser->DCC.NET/' + wire + '/');
                            decisionExports[key] = JSON.stringify({ ...rule, [wire]: result[wire] });
                            rustDecisionExports[key.replace('->DCC.NET/', '->DCC.RS/')] = decisionExports[key];
                        }
                    }
                    if (JSON.parse(row.input).joint) jointDecisionsPassed++;
                    else decisionsPassed++;
                }
                else if (category === 'conformity') conformityPassed++;
                else if (category === 'validation') validationPassed++;
                else if (category === 'joint') jointPassed++;
                else if (category === 'mc') mcPassed++;
                else if (category === 'gum') gumPassed++;
                else calibrationPassed++;
            } catch (error) {
                errors.push(`${name} failed: ${String(error)}`);
            }
        }
        for (const [mode, docs, cases] of /** @type {const} */ ([
            ['--curve', curves, calibrationCases], ['--curve', rustCurves, calibrationCases],
            ['--gum', rustMatrices, gumCases], ['--gum', matrices, gumCases], ['--mc', samples, mcCases], ['--joint', regions, jointCases],
            ['--mc', rustSamples, mcCases], ['--joint', rustRegions, jointCases],
            ['--decision', decisionExports, decisionCases],
            ['--decision', rustDecisionExports, decisionCases],
            ['--validation', rustPairs, validationCases], ['--conformity', rustConformity, conformityCases],
            ['--validation', intervalPairs, validationCases], ['--conformity', conformityExports, conformityCases],
        ])) {
            if (!Object.keys(docs).length) continue;
            const rust = docs === rustDecisionExports || docs === rustSamples || docs === rustRegions
                || docs === rustMatrices || docs === rustCurves || docs === rustPairs || docs === rustConformity;
            const received = JSON.parse(execFileSync(rust ? rustRunner : 'dotnet', rust ? [mode] : [dll, mode], {
                input: JSON.stringify(docs), encoding: 'utf8', maxBuffer: 8 * 1024 * 1024,
            }));
            for (const name of Object.keys(docs)) {
                try {
                    assert.deepEqual(received[name], cases[name].expected);
                    if (mode === '--curve') calibrationPassed++;
                    else if (mode === '--gum') gumPassed++;
                    else if (mode === '--joint') jointPassed++;
                    else if (mode === '--validation') validationPassed++;
                    else if (mode === '--decision') {
                        if (JSON.parse(docs[name]).joint) jointDecisionsPassed++;
                        else decisionsPassed++;
                    }
                    else if (mode === '--conformity') conformityPassed++;
                    else mcPassed++;
                } catch (error) {
                    errors.push(`${name} failed: ${String(error)}`);
                }
            }
        }
        assert.equal(gumPassed, Object.keys(gumCases).length, 'Incomplete GUM exchanges: ' + errors.slice(-2));
        assert.equal(calibrationPassed, Object.keys(calibrationCases).length, 'Incomplete curve exchanges: ' + errors.slice(-2));
        assert.equal(mcPassed, Object.keys(mcCases).length, 'Incomplete scalar exchanges: ' + errors.slice(-2).join(', ').slice(0, 1000));
        assert.equal(validationPassed, Object.keys(validationCases).length, 'Incomplete validation exchanges: ' + errors.slice(-2));
        assert.equal(conformityPassed, Object.keys(conformityCases).length, 'Incomplete conformity exchanges: ' + errors.slice(-2));
        assert.equal(jointPassed, Object.keys(jointCases).length, 'Incomplete joint exchanges: ' + errors.slice(-2).join(', ').slice(0, 1000));
        assert.equal(decisionsPassed + jointDecisionsPassed, Object.keys(decisionCases).length, 'Incomplete decision exchanges: ' + errors.slice(-2).join(', ').slice(0, 1000));
        console.log(engine.name(), 'GUM:', gumPassed, 'Monte Carlo:', mcPassed, 'joint:', jointPassed, 'validation:', validationPassed, 'conformity:', conformityPassed, 'decisions:', decisionsPassed, 'joint decisions:', jointDecisionsPassed, 'calibration:', calibrationPassed);
        if (metrologyOnly) return { ...emptyResult(browser.version(), errors), calibration: calibrationPassed, gum: gumPassed, monteCarlo: mcPassed, joint: jointPassed, validation: validationPassed, conformity: conformityPassed, decisions: decisionsPassed, jointDecisions: jointDecisionsPassed };

        // 1. RFC 10073 Known-Answer Tests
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

        let hashVectors = 0;
        for (const [profile, row] of Object.entries(prehashVectors)) {
            try {
                const result = await page.evaluate(
                    /** @param {[DCCSignatureAlgorithm, HashVector]} args */
                    ([id, input]) => /** @type {{ suite: SuiteApi }} */ (/** @type {unknown} */ (globalThis)).suite.hashKnownAnswer(id, input),
                    /** @type {[DCCSignatureAlgorithm, HashVector]} */ ([profile, row]),
                );
                if (result.valid === true && result.mismatch === false) hashVectors++;
                else errors.push(`NIST KAT failed for ${profile}: ${JSON.stringify(result)}`);
            } catch (error) {
                errors.push(`NIST KAT threw for ${profile}: ${String(error)}`);
            }
        }

        // 2. XML Schema validation and round-trip (cross-checked by DCC.NET)
        let xmlPassed = 0;
        /** @type {Record<string, string>} */
        const serializedForNet = {};
        for (const testCase of buildXmlCases()) {
            try {
                if (testCase.expectedValid) {
                    const out = await page.evaluate(
                        /** @param {string} xml */
                        xml => /** @type {{ suite: SuiteApi }} */ (/** @type {unknown} */ (globalThis)).suite.roundTripXml(xml),
                        testCase.xml,
                    );
                    if (out.valid && out.xml) serializedForNet[testCase.name] = out.xml;
                    else errors.push(`xml/${testCase.name} failed in browser: ${JSON.stringify(out.errors)}`);
                } else {
                    const out = await page.evaluate(
                        /** @param {string} xml */
                        xml => /** @type {{ suite: SuiteApi }} */ (/** @type {unknown} */ (globalThis)).suite.validateXml(xml),
                        testCase.xml,
                    );
                    if (!out.valid) xmlPassed++;
                    else errors.push(`xml/${testCase.name} unexpectedly accepted invalid XML`);
                }
            } catch (error) {
                errors.push(`xml/${testCase.name} threw: ${String(error)}`);
            }
        }
        const netValidatedXml = runBatch('dotnet', [dll, '--validate'], serializedForNet, 'DCC.NET xml', errors);
        xmlPassed += netValidatedXml.length;

        // 3. Metrology unit conversions and Metrological CBOR Tag 44252
        let unitsPassed = 0;
        let mcborPassed = 0;
        for (const [key, [value, unit]] of Object.entries(readings)) {
            const docXml = readingXml(value, unit);
            try {
                const converted = await page.evaluate(
                    /** @param {string} xml */
                    xml => /** @type {{ suite: SuiteApi }} */ (/** @type {unknown} */ (globalThis)).suite.convertUnits(xml),
                    docXml,
                );
                const [dim, expectedVal] = unitExpectations[key];
                const ok = (['volts', 'amperes', 'watts']).every(field => {
                    const actual = converted[/** @type {'volts' | 'amperes' | 'watts'} */ (field)];
                    return dim === field
                        ? actual !== null && expectedVal !== null && normalizeDecimal(actual) === normalizeDecimal(expectedVal)
                        : actual === null;
                });
                if (ok) unitsPassed++;
                else errors.push(`units/${key} mismatch: ${JSON.stringify(converted)}`);
            } catch (error) {
                errors.push(`units/${key} threw: ${String(error)}`);
            }
            try {
                const cbor = await page.evaluate(
                    /** @param {[string, string]} args */
                    ([xml, golden]) => /** @type {{ suite: SuiteApi }} */ (/** @type {unknown} */ (globalThis)).suite.roundTripMcbor(xml, golden),
                    /** @type {[string, string]} */ ([docXml, mcborGolden[key]]),
                );
                if (cbor.matchesGolden && cbor.reading[0] === value && cbor.reading[1] === unit) mcborPassed++;
                else errors.push(`mcbor/${key} mismatch: ${JSON.stringify(cbor)}`);
            } catch (error) {
                errors.push(`mcbor/${key} threw: ${String(error)}`);
            }
        }

        // 4. XMLDSig interoperability
        /** @type {string[]} */
        const hashXmlVerified = [];
        /** @type {string[]} */
        const hashMlXmlVerified = [];
        /** @type {Record<string, string>} */
        const node = {};
        /** @type {Record<string, string>} */
        const dotnet = {};
        /** @type {Record<string, string>} */
        const portable = {};
        /** @type {Record<string, string>} */
        const rust = {};
        for (const profile of profiles) {
            try {
                const providers = report.compositeProviders[profile];
                const usePortable = report.signaturePeers[profile].includes('DCC.NET-Portable');
                const netPeer = usePortable ? 'DCC.NET-Portable'
                    : report.signaturePeers[profile].find(p => p === 'DCC.NET');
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
                const rustStem = 'results/signatures/DCC.RS-' + profile;
                const fromRust = { ...incoming, xml: read(rustStem + '.xml'),
                    keys: /** @type {string[]} */ (JSON.parse(read(rustStem + '.spki.json'))) };
                const signed = await page.evaluate(
                    /** @param {{ incoming: typeof fromRust, rustXml: typeof fromRust, source: string }} args */
                    async ({ incoming, rustXml, source }) => {
                        const suite = /** @type {{ suite: SuiteApi }} */ (/** @type {unknown} */ (globalThis)).suite;
                        const { profile, policy } = incoming;
                        const received = await suite.check(incoming);
                        if (!received.valid) throw Error(profile + ': ' + received.errors);
                        const checked = await suite.check(rustXml);
                        if (!checked.valid) throw Error(profile + ' from Rust: ' + checked.errors);
                        if (profile.startsWith('hash-slh-dsa-') && !profile.includes('-128f-')) {
                            const changed = incoming.xml.replace('>800.00<', '>800.01<');
                            if ((await suite.check({ ...incoming, xml: changed })).valid)
                                throw Error('Accepted changed measurement for ' + profile);
                            return null;
                        }
                        const issued = await suite.issue(profile, source);
                        const own = { ...issued, profile, policy };
                        if (!(await suite.check(own)).valid) throw Error('Self-check failed for ' + profile);
                        if ((await suite.check({ ...own, keys: incoming.keys })).valid ||
                            (await suite.check({ ...own, xml: own.xml.replace('>800.00<', '>800.01<') })).valid)
                            throw Error('Accepted invalid document for ' + profile);
                        return own;
                    },
                    { incoming, rustXml: fromRust, source },
                );
                if (profile.startsWith('hash-slh-dsa-')) hashXmlVerified.push(profile);
                if (profile.startsWith('hash-ml-dsa-')) hashMlXmlVerified.push(profile);
                if (!signed) continue;
                const serialized = JSON.stringify(signed);
                rust[profile] = serialized;
                if (report.signaturePeers[profile].includes('DCC.TS+Node')) node[profile] = serialized;
                if (netPeer === 'DCC.NET-Portable') portable[profile] = serialized;
                else if (netPeer === 'DCC.NET') dotnet[profile] = serialized;
            } catch (error) {
                errors.push(`${profile}: ${String(error)}`);
            }
        }
        const verifiedNode = runBatch(process.execPath, ['runners/signatures.mts', '--verify'], node, 'DCC.TS+Node', errors);
        const verifiedNet = runBatch('dotnet', [dll, '--verify'], dotnet, 'DCC.NET', errors);
        const verifiedPortable = runBatch('dotnet', [dll, '--portable', '--verify'], portable, 'DCC.NET-Portable', errors);
        const verifiedRust = runBatch(rustRunner, ['--verify'], rust, 'DCC.RS XMLDSig', errors);
        console.log(engine.name(), 'XML signatures verified by Rust:', verifiedRust.length);

        // 5. Lossless mCBOR-DCC (v1) wire identity, COSE_Sign (Tag 98) exchange, and XMLDSig bridge
        let mcborDccPassed = 0;
        let rustCose = 0;
        try {
            /** @type {Record<string, { hex?: string, error?: string }>} */
            const netEnc = JSON.parse(execFileSync('dotnet', [dll, '--mcbor-dcc-encode'], {
                input: JSON.stringify({ cert: source }), encoding: 'utf8', maxBuffer: 8 * 1024 * 1024,
            }));
            const netHex = netEnc.cert?.hex;
            if (!netHex) {
                errors.push(`mcbor-dcc/net-encode failed: ${JSON.stringify(netEnc.cert)}`);
            } else {
                const wireRes = await page.evaluate(
                    /** @param {{ xml: string, expectedHex: string }} args */
                    ({ xml, expectedHex }) => {
                        const s = /** @type {{ suite: SuiteApi }} */ (/** @type {unknown} */ (globalThis)).suite;
                        const browserHex = s.encodeMcborDcc(xml);
                        const dec = s.decodeMcborDcc(expectedHex);
                        return { matches: browserHex === expectedHex, valid: dec.valid, xmlSigCount: dec.xmlSigCount, errors: dec.errors };
                    },
                    { xml: source, expectedHex: netHex },
                );
                if (wireRes.matches && wireRes.valid && wireRes.xmlSigCount === 0) mcborDccPassed++;
                else errors.push(`mcbor-dcc/wire-identity failed: ${JSON.stringify(wireRes)}`);
            }

            /** @type {Array<{ profile: string, policy: DCCSignaturePolicy, peer: string, portableFlag: boolean }>} */
            const coseProfiles = [
                { profile: 'p256', policy: 'RequireAllPresentValid', peer: 'DCC.NET', portableFlag: false },
                { profile: 'ed25519', policy: 'RequireAllPresentValid', peer: 'DCC.NET', portableFlag: false },
                {
                    profile: 'hash-ml-dsa-65-with-sha512',
                    policy: 'RequirePostQuantum',
                    peer: report.hashMlProviders?.['hash-ml-dsa-65-with-sha512']?.includes('dotnet') ? 'DCC.NET' : 'DCC.NET-Portable',
                    portableFlag: !report.hashMlProviders?.['hash-ml-dsa-65-with-sha512']?.includes('dotnet'),
                },
                {
                    profile: 'mldsa65-ecdsa-p256-sha512',
                    policy: 'RequireHybrid',
                    peer: report.compositeProviders['mldsa65-ecdsa-p256-sha512']?.includes('dotnet') ? 'DCC.NET' : 'DCC.NET-Portable',
                    portableFlag: !report.compositeProviders['mldsa65-ecdsa-p256-sha512']?.includes('dotnet'),
                },
            ];
            if (report.mcborSignaturePaths?.['p256+ml-dsa-65'] && report.signaturePeers['p256+ml-dsa-65']?.includes('DCC.NET')) {
                coseProfiles.push({ profile: 'p256+ml-dsa-65', policy: 'RequireHybrid', peer: 'DCC.NET', portableFlag: false });
            }
            for (const profile of Object.keys(report.mcborSignaturePaths ?? {})) {
                if (report.signaturePeers[profile]?.includes('DCC.NET') && /^(?:rsa-sha\d+|sha\d+-rsa-MGF1)\+ml-dsa-/.test(profile)) {
                    coseProfiles.push({ profile, policy: 'RequireHybrid', peer: 'DCC.NET', portableFlag: false });
                }
            }

            /** @type {Record<string, string>} */
            const coseForNet = {};
            /** @type {Record<string, string>} */
            const coseForPortable = {};
            for (const item of coseProfiles) {
                const stem = `results/mcbor/${item.peer}-${item.profile}`;
                const incomingHex = readFileSync(`${stem}.mcbor`).toString('hex');
                const incomingKeys = /** @type {string[]} */ (JSON.parse(read(`${stem}.spki.json`)));
                const rustStem = 'results/mcbor/DCC.RS-' + item.profile;
                const fromRust = { profile: item.profile, policy: item.policy, embedded: false,
                    hex: readFileSync(rustStem + '.mcbor').toString('hex'),
                    keys: /** @type {string[]} */ (JSON.parse(read(rustStem + '.spki.json'))) };
                const issuedCose = await page.evaluate(
                    /** @param {{ profile: string, policy: DCCSignaturePolicy, hex: string, keys: string[], source: string, rustCose: typeof fromRust }} args */
                    async ({ profile, policy, hex, keys, source, rustCose }) => {
                        const s = /** @type {{ suite: SuiteApi }} */ (/** @type {unknown} */ (globalThis)).suite;
                        const ver = await s.checkMcbor({ hex, profile, keys, policy, embedded: false });
                        if (!ver.valid) throw Error(`${profile} incoming COSE rejected: ${ver.errors}`);
                        const checked = await s.checkMcbor(rustCose);
                        if (!checked.valid) throw Error(profile + ' COSE from Rust: ' + checked.errors);
                        const tamperedHex = hex.replace('1a00013880', '1a00013881');
                        if (tamperedHex === hex) throw Error('Expected Tag 44252 800.00 V mantissa in COSE payload');
                        if ((await s.checkMcbor({ hex: tamperedHex, profile, keys, policy, embedded: false })).valid) {
                            throw Error(`Accepted tampered COSE payload for ${profile}`);
                        }
                        const own = await s.issueMcbor(profile, source);
                        const selfVer = await s.checkMcbor({ hex: own.hex, profile, keys: own.keys, policy, embedded: false });
                        if (!selfVer.valid) throw Error(`Self-check COSE failed for ${profile}: ${selfVer.errors}`);
                        return JSON.stringify({ hex: own.hex, profile, keys: own.keys, policy, embedded: false });
                    },
                    { profile: item.profile, policy: item.policy, hex: incomingHex, keys: incomingKeys, source, rustCose: fromRust },
                );
                if (item.portableFlag) coseForPortable[item.profile] = issuedCose;
                else coseForNet[item.profile] = issuedCose;
            }
            mcborDccPassed += runBatch('dotnet', [dll, '--mcbor-verify'], coseForNet, 'DCC.NET COSE', errors).length;
            mcborDccPassed += runBatch('dotnet', [dll, '--portable', '--mcbor-verify'], coseForPortable, 'DCC.NET-Portable COSE', errors).length;
            rustCose += runBatch(rustRunner, ['--mcbor-verify'], { ...coseForNet, ...coseForPortable }, 'DCC.RS COSE', errors).length;

            // Signed Canonical XML (.NET) -> Browser COSE_Sign mCBOR -> .NET COSE verify + reconstruct XML -> .NET XMLDSig verify
            const netXmlSigned = read('results/signatures/DCC.NET-p256.xml');
            const netXmlKeys = /** @type {string[]} */ (JSON.parse(read('results/signatures/DCC.NET-p256.spki.json')));
            const bridged = await page.evaluate(
                /** @param {string} signedXml */
                async signedXml => {
                    const s = /** @type {{ suite: SuiteApi }} */ (/** @type {unknown} */ (globalThis)).suite;
                    return s.issueMcbor('p256', signedXml);
                },
                netXmlSigned,
            );
            /** @type {Record<string, { valid?: boolean, xml?: string, xmlSigCount?: number, error?: string }>} */
            const netCoseBridge = JSON.parse(execFileSync('dotnet', [dll, '--mcbor-verify'], {
                input: JSON.stringify({
                    bridge: JSON.stringify({ hex: bridged.hex, profile: 'p256', keys: bridged.keys, policy: 'RequireAllPresentValid', embedded: false }),
                }),
                encoding: 'utf8',
                maxBuffer: 8 * 1024 * 1024,
            }));
            const reconstructedXml = netCoseBridge.bridge?.xml;
            if (netCoseBridge.bridge?.valid !== true || netCoseBridge.bridge?.xmlSigCount !== 1 || !reconstructedXml) {
                errors.push(`mcbor-dcc/xml-bridge COSE verify failed: ${JSON.stringify(netCoseBridge.bridge)}`);
            } else {
                const xmlBridgeVer = runBatch('dotnet', [dll, '--verify'], {
                    'xml-bridge-p256': JSON.stringify({ xml: reconstructedXml, profile: 'p256', keys: netXmlKeys, policy: 'RequireAllPresentValid', embedded: false }),
                }, 'DCC.NET xml-bridge', errors);
                mcborDccPassed += xmlBridgeVer.length;
            }

            // RFC 9360 COSE x5chain (label 33) and x5t (label 34) X.509 certificate chain exchange (.NET <-> Browser, zero private keys off-page)
            /** @type {Record<string, { hex?: string, certs?: string[], error?: string }>} */
            const netX509 = JSON.parse(execFileSync('dotnet', [dll, '--mcbor-x509-sign'], {
                input: JSON.stringify({
                    'p256#chain-x5chain-only': source,
                    'p256#chain-x5chain-only#x5t': source,
                    'p256#single-with-spki': source,
                }),
                encoding: 'utf8',
                maxBuffer: 8 * 1024 * 1024,
            }));
            const netOther = netX509['p256#single-with-spki'];
            for (const spec of ['p256#chain-x5chain-only', 'p256#chain-x5chain-only#x5t']) {
                const label = spec.endsWith('#x5t') ? 'x5t' : 'x5chain';
                const netChain = netX509[spec];
                if (!netChain?.hex || !netChain.certs?.length || !netOther?.certs?.length) {
                    errors.push(`mcbor-dcc/${label} .NET sign failed: ${JSON.stringify(netX509)}`);
                } else {
                    const browserX509 = await page.evaluate(
                        /** @param {{ incomingHex: string, incomingCert: string, wrongCert: string, source: string, spec: string, label: string }} args */
                        async ({ incomingHex, incomingCert, wrongCert, source, spec, label }) => {
                            const s = /** @type {{ suite: SuiteApi }} */ (/** @type {unknown} */ (globalThis)).suite;
                            const trustedOk = await s.checkMcborX509({
                                hex: incomingHex, profile: 'p256', certs: [incomingCert], policy: 'RequireAllPresentValid', embedded: false,
                            });
                            if (!trustedOk.valid) throw Error(`Incoming .NET ${label} trusted verify failed: ${trustedOk.errors}`);
                            if (trustedOk.authenticated !== true) throw Error(`Trusted .NET ${label} signer was not authenticated`);
                            const embeddedOk = await s.checkMcborX509({
                                hex: incomingHex, profile: 'p256', certs: [], policy: 'RequireAllPresentValid', embedded: true,
                            });
                            if (!embeddedOk.valid) throw Error(`Incoming .NET ${label} embedded verify failed: ${embeddedOk.errors}`);
                            if (embeddedOk.authenticated !== false) throw Error(`Embedded .NET ${label} must not establish trust`);
                            const wrongRes = await s.checkMcborX509({
                                hex: incomingHex, profile: 'p256', certs: [wrongCert], policy: 'RequireAllPresentValid', embedded: false,
                            });
                            if (wrongRes.valid) throw Error('Accepted wrong trusted X.509 certificate in browser');
                            if (wrongRes.authenticated !== false) throw Error('Authenticated signer with the wrong trusted certificate');

                            const ownChain = await s.issueMcborX509(spec, source);
                            const ownSelf = await s.checkMcborX509({
                                hex: ownChain.hex, profile: 'p256', certs: [ownChain.certs[0]], policy: 'RequireAllPresentValid', embedded: false,
                            });
                            if (!ownSelf.valid) throw Error(`Browser ${label} self-verify failed: ${ownSelf.errors}`);
                            if (ownSelf.authenticated !== true) throw Error(`Trusted browser ${label} signer was not authenticated`);
                            return { hex: ownChain.hex, leafCert: ownChain.certs[0] };
                        },
                        { incomingHex: netChain.hex, incomingCert: netChain.certs[0], wrongCert: netOther.certs[0], source, spec, label },
                    );
                    const x509Requests = {
                        [`${label}-trusted`]: JSON.stringify({
                            hex: browserX509.hex, profile: 'p256', certs: [browserX509.leafCert], policy: 'RequireAllPresentValid', embedded: false,
                        }),
                        [`${label}-embedded`]: JSON.stringify({
                            hex: browserX509.hex, profile: 'p256', certs: [], policy: 'RequireAllPresentValid', embedded: true,
                        }),
                    };
                    mcborDccPassed += runBatch('dotnet', [dll, '--mcbor-x509-verify'], x509Requests, `DCC.NET ${label}`, errors).length;
                    rustCose += runBatch(rustRunner, ['--mcbor-x509-verify'], x509Requests, `DCC.RS ${label}`, errors).length;
                }
            }
        } catch (error) {
            errors.push(`mcbor-dcc threw: ${String(error)}`);
        }

        return {
            version: browser.version(),
            rustQuantities, rustDocuments, generated, uncertainty, verification, resources, golden, rfcVectors,
            hashVectors,
            hashXmlVerified,
            hashMlXmlVerified,
            rustXml: verifiedRust.length, rustCose,
            node: verifiedNode,
            dotnet: [...verifiedNet, ...verifiedPortable],
            xml: xmlPassed,
            schematron,
            units: unitsPassed,
            calibration: calibrationPassed, gum: gumPassed, monteCarlo: mcPassed, joint: jointPassed, validation: validationPassed, conformity: conformityPassed, decisions: decisionsPassed, jointDecisions: jointDecisionsPassed,
            mcbor: mcborPassed + readingCount,
            mcborDcc: mcborDccPassed + rustCose,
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
        results[engine.name()] = emptyResult('unavailable', [String(error)]);
    }
    writeFileSync('results/browser.json', JSON.stringify(results, null, 2));
}

const failures = Object.entries(results).flatMap(([engine, row]) => row.errors.map(err => `[${engine}] ${err}`));
if (failures.length) {
    for (const failure of failures) console.error('FAIL', failure);
    process.exitCode = 1;
}
