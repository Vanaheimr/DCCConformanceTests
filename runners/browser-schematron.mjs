// Compare the browser bundle, .NET and Rust readers with independent SaxonC diagnostics.
import { runner } from './browser-rust.mjs';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';

/** @typedef {import('../libs/DCC.TS/dist/index.js').DCCSchematronFinding} Finding */
/** @typedef {import('../libs/DCC.TS/dist/index.js').DCCSchematronResult} Verdict */
/** @typedef {import('./dcc-browser.mjs')} SuiteApi */
/** @typedef {Record<string, {model: boolean, tsRejectsInterval: boolean, 'dcc-3.4.0': { findings: Finding[] }}>} Cases */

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
    /** @type {Record<string, string>} */
    const fromRust = JSON.parse(readFileSync('results/schematron/rust-' + mode + '.json', 'utf8'));
    assert.deepEqual(Object.keys(fromRust).sort(), [...keys].sort(), 'Stale Rust Schematron export');
    const inputs = keys.map(key => ({
        key, xml: readFileSync('results/schematron/' + key + '.xml', 'utf8'), fromNet: fromNet[key],
        fromRust: fromRust[key], rejects: model && cases[key].tsRejectsInterval,
    }));
    const rows = await page.evaluate(({ batch, model }) => {
        const { DCCSchematron, DigitalCalibrationCertificate, DSIError, parseXml, serializeXml } =
            /** @type {{ suite: SuiteApi }} */ (/** @type {unknown} */ (globalThis)).suite;
        return batch.map(({ key, xml, fromNet, fromRust, rejects }) => {
            if (rejects) {
                for (const source of [xml, fromNet, fromRust]) {
                    try {
                        DigitalCalibrationCertificate.parse(source);
                    } catch (error) {
                        if (error instanceof DSIError && error.code === 'ERR_DSI_QUANTITY_INVALID' &&
                            error.message.includes('}realInterval')) continue;
                        throw error;
                    }
                    throw new Error(key + ' unexpectedly created a model for an invalid interval');
                }
                return { key };
            }
            if (model) {
                const certificate = DigitalCalibrationCertificate.parse(xml);
                return {
                    key, direct: certificate.validateSchematron(),
                    replay: DigitalCalibrationCertificate.parse(fromNet).validateSchematron(),
                    rust: DigitalCalibrationCertificate.parse(fromRust).validateSchematron(),
                    serialized: certificate.toXmlString(),
                };
            }
            const document = parseXml(xml, { preserveWhitespace: true });
            return {
                key, direct: DCCSchematron.validate(xml),
                replay: DCCSchematron.validate(parseXml(fromNet, { preserveWhitespace: true })),
                rust: DCCSchematron.validate(parseXml(fromRust, { preserveWhitespace: true })),
                serialized: serializeXml(document, { pretty: false, includeDeclaration: false }),
            };
        });
    }, { batch: inputs, model });
    const documents = Object.fromEntries(rows.filter(row => row.serialized).map(row => [row.key, row.serialized]));
    /** @type {Record<string, Verdict>} */
    const fromBrowser = Object.keys(documents).length === 0 ? {} : JSON.parse(execFileSync('dotnet', [dll, '--schematron', ...(model ? ['--model'] : [])], {
        input: JSON.stringify(documents), encoding: 'utf8', maxBuffer: 8 * 1024 * 1024,
    }));
    /** @type {Record<string, Verdict>} */
    const inRust = Object.keys(documents).length === 0 ? {} : JSON.parse(execFileSync(runner,
        ['--schematron', ...(model ? ['--model'] : [])], {
            input: JSON.stringify(documents), encoding: 'utf8', maxBuffer: 32 * 1024 * 1024,
        }));
    assert.equal(rows.length, keys.length);
    let passed = 0;
    for (const { key, direct, replay, rust } of rows) {
        if (model && cases[key].tsRejectsInterval) {
            passed += 3;
            continue;
        }
        assert.ok(direct && replay && rust);
        const expected = cases[key]['dcc-3.4.0'].findings;
        const isValid = !expected.some(f => f.role === 'error');
        const paths = { browser: direct, 'DCC.NET->browser': replay, 'browser->DCC.NET': fromBrowser[key],
            'DCC.RS->browser': rust, 'browser->DCC.RS': inRust[key] };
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
