import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

/** @typedef {import('./dcc-browser.mjs')} SuiteApi */
/** @typedef {{ seed: number, cases: number, mutations: number, assessments: number, regressions: number, signedCases: number, models: string[] }} Summary */
/** @typedef {{ xml: string, valid: boolean, canonical?: string, hex?: string }} Document */
/** @typedef {{ request: Parameters<SuiteApi['assess']>[0], expected: Record<string, unknown> }} Assessment */

/** @param {Summary} summary */
export function readGenerated(summary) {
    /** @type {{ seed: number, cases: Record<string, Document> }} */
    const source = JSON.parse(readFileSync('results/generated.json', 'utf8'));
    /** @type {{ seed: number, signedIds: string[], mutations: Record<string, Document>, assessments: Record<string, Assessment>, regressions: Record<string, Document> }} */
    const extra = JSON.parse(readFileSync('results/generated-checks.json', 'utf8'));
    assert.equal(source.seed, summary.seed);
    assert.equal(extra.seed, summary.seed);
    assert.equal(Object.keys(source.cases).length, summary.cases);
    assert.equal(Object.keys(extra.mutations).length, summary.mutations);
    assert.equal(Object.keys(extra.regressions).length, summary.regressions);
    assert.equal(Object.keys(extra.assessments).length, summary.assessments);
    assert.deepEqual(summary.models, ['DCC.NET', 'DCC.TS', 'DCC.RS']);
    assert.equal(new Set(extra.signedIds).size, summary.signedCases);
    assert.equal(extra.signedIds.length, summary.signedCases);
    assert.equal(summary.assessments, summary.signedCases * summary.models.length * 7);
    for (const id of extra.signedIds) {
        assert.ok(source.cases[id]?.valid);
        for (const writer of summary.models) {
            for (const format of ['xml', 'cose']) {
                const variants = ['trusted', 'embedded', 'changed-payload'];
                if (format === 'cose') variants.push('changed-signature');
                for (const variant of variants) {
                    const path = [id, 'signed', writer, format, variant].join('/');
                    assert.ok(extra.assessments[path], 'Missing ' + path);
                }
            }
        }
    }
    return { source, extra };
}

/**
 * @param {import('playwright').Page} page
 * @param {Summary} summary
 * @param {string[]} errors
 */
export async function checkGenerated(page, summary, errors) {
    const { source, extra } = readGenerated(summary);
    const prefix = 'generated/' + summary.seed + '/';
    for (const [cases, roundTrip] of /** @type {const} */ ([[source.cases, true], [extra.regressions, true], [extra.mutations, false]])) {
        const entries = Object.entries(cases);
        for (let i = 0; i < entries.length; i += 50) {
            const failed = await page.evaluate(({ batch, roundTrip }) => {
                const s = /** @type {{ suite: SuiteApi }} */ (/** @type {unknown} */ (globalThis)).suite;
                const failures = [];
                for (const [id, row] of batch) {
                    try {
                        if (s.validateXml(row.xml).valid !== row.valid) failures.push(id + '/validation');
                        if (!roundTrip || !row.valid) continue;
                        if (!row.hex || !row.canonical) throw Error('Missing reference');
                        const xml = s.DigitalCalibrationCertificate.parse(row.xml).toCanonicalXmlString();
                        const back = s.decodeMcborDcc(row.hex);
                        if (xml !== row.canonical || s.encodeMcborDcc(row.xml) !== row.hex ||
                            !back.valid || back.xml !== row.canonical || back.hex !== row.hex)
                            failures.push(id + '/round-trip');
                    } catch (error) {
                        failures.push(id + ': ' + String(error));
                    }
                }
                return failures;
            }, { batch: entries.slice(i, i + 50), roundTrip });
            for (const failure of failed) errors.push(prefix + failure);
        }
    }
    const signed = Object.entries(extra.assessments);
    for (let i = 0; i < signed.length; i += 50) {
        const failed = await page.evaluate(async batch => {
            const s = /** @type {{ suite: SuiteApi }} */ (/** @type {unknown} */ (globalThis)).suite;
            const failures = [];
            for (const [id, row] of batch) {
                try {
                    const actual = await s.assess(row.request);
                    for (const [field, expected] of Object.entries(row.expected))
                        if (Reflect.get(actual, field) !== expected) failures.push(id + '/' + field);
                } catch (error) {
                    failures.push(id + ': ' + String(error));
                }
            }
            return failures;
        }, signed.slice(i, i + 50));
        for (const failure of failed) errors.push(prefix + failure);
    }
    return summary.cases + summary.regressions + summary.mutations + summary.assessments;
}
