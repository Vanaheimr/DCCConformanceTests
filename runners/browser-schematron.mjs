// Compare the actual browser bundle and the .NET reader with independent SaxonC diagnostics.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';

/** @typedef {import('../libs/DCC.TS/dist/index.js').DCCSchematronFinding} Finding */
/** @typedef {import('../libs/DCC.TS/dist/index.js').DCCSchematronResult} Verdict */
/** @typedef {import('./dcc-browser.mjs')} SuiteApi */
/** @typedef {Record<string, {model: boolean, 'dcc-3.4.0': { findings: Finding[] }}>} Cases */

/** @param {readonly Finding[]} findings */
function sorted(findings) {
    return findings.map(f => [f.id, f.role, f.location, f.message])
        .sort((a, b) => JSON.stringify(a).localeCompare(JSON.stringify(b)));
}

/**
 * @param {import('playwright').Page} page
 * @param {string} dll
 * @param {Cases} cases
 * @param {string[]} errors
 * @param {boolean} model
 */
export async function checkSchematron(page, dll, cases, errors, model = false) {
    const keys = Object.keys(cases).filter(key => !model || cases[key].model);
    if (keys.length === 0) return 0;
    const mode = model ? 'model' : 'xml';
    /** @type {Record<string, string>} */
    const fromNet = JSON.parse(readFileSync('results/schematron/dotnet-' + mode + '.json', 'utf8'));
    assert.deepEqual(Object.keys(fromNet).sort(), [...keys].sort(), 'Stale .NET Schematron export');
    const inputs = keys.map(key => ({
        key, xml: readFileSync('results/schematron/' + key + '.xml', 'utf8'), fromNet: fromNet[key],
    }));
    const rows = await page.evaluate(({ batch, model }) => {
        const { DCCSchematron, DigitalCalibrationCertificate, parseXml, serializeXml } =
            /** @type {{ suite: SuiteApi }} */ (/** @type {unknown} */ (globalThis)).suite;
        return batch.map(({ key, xml, fromNet }) => {
            if (model) {
                const certificate = DigitalCalibrationCertificate.parse(xml);
                return {
                    key, direct: certificate.validateSchematron(),
                    replay: DigitalCalibrationCertificate.parse(fromNet).validateSchematron(),
                    serialized: certificate.toXmlString(),
                };
            }
            const document = parseXml(xml, { preserveWhitespace: true });
            return {
                key, direct: DCCSchematron.validate(xml),
                replay: DCCSchematron.validate(parseXml(fromNet, { preserveWhitespace: true })),
                serialized: serializeXml(document, { pretty: false, includeDeclaration: false }),
            };
        });
    }, { batch: inputs, model });
    const documents = Object.fromEntries(rows.map(row => [row.key, row.serialized]));
    /** @type {Record<string, Verdict>} */
    const fromBrowser = JSON.parse(execFileSync('dotnet', [dll, '--schematron', ...(model ? ['--model'] : [])], {
        input: JSON.stringify(documents), encoding: 'utf8', maxBuffer: 8 * 1024 * 1024,
    }));
    assert.equal(rows.length, keys.length);
    let passed = 0;
    for (const { key, direct, replay } of rows) {
        const expected = cases[key]['dcc-3.4.0'].findings;
        const isValid = !expected.some(f => f.role === 'error');
        const paths = { browser: direct, 'DCC.NET->browser': replay, 'browser->DCC.NET': fromBrowser[key] };
        for (const [path, verdict] of Object.entries(paths)) {
            try {
                assert.equal(verdict.isValid, isValid);
                assert.deepEqual(sorted(verdict.findings), sorted(expected));
                passed++;
            } catch (error) {
                errors.push('schematron/' + mode + '/' + path + '/' + key + ' failed: ' + String(error));
            }
        }
    }
    return passed;
}
