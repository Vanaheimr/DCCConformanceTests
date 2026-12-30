// Rust runs natively on the CI host. DCC.TS runs exclusively inside the browser.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';

/** @typedef {import('./dcc-browser.mjs')} SuiteApi */
/** @typedef {Record<string, string>} Documents */

/**
 * @param {import('playwright').Page} page
 * @param {number} count
 * @param {string[]} errors
 */
export async function exchangeQuantities(page, count, errors) {
    /** @type {{rust: Documents, hex: Documents, points: Record<string, unknown>}} */
    const data = JSON.parse(readFileSync('results/rust-quantities.json', 'utf8'));
    const ids = Object.keys(data.rust).sort();
    assert.equal(ids.length, count);
    assert.deepEqual(ids, Object.keys(data.hex).sort());
    assert.deepEqual(ids, Object.keys(data.points).sort());
    const runner = 'runners/rust/target/release/dcc-rust-runner' + (process.platform === 'win32' ? '.exe' : '');
    let passed = 0;
    for (let offset = 0; offset < ids.length; offset += 25) {
        const batch = ids.slice(offset, offset + 25).map(id => ({ id, xml: data.rust[id], hex: data.hex[id] }));
        const output = await page.evaluate(rows => {
            const api = /** @type {{suite: SuiteApi}} */ (/** @type {unknown} */ (globalThis)).suite;
            return rows.map(({ id, xml, hex }) => {
                try {
                    const written = api.roundTripXml(xml);
                    if (!written.valid) throw Error('Rejected D-SI XML');
                    if (api.encodeMcborDcc(written.xml) !== hex) throw Error('mCBOR-DCC differs from .NET');
                    const decoded = api.decodeMcborDcc(hex);
                    if (!decoded.valid || decoded.hex !== hex) throw Error('mCBOR-DCC re-encoding mismatch');
                    return { id, xml: written.xml };
                } catch (error) {
                    return { id, error: String(error) };
                }
            });
        }, batch);
        /** @type {Documents} */
        const xml = {};
        for (const row of output) {
            if (row.xml) xml[row.id] = row.xml;
            else errors.push('rust/dsi/' + row.id + ': ' + row.error);
        }
        /** @type {Record<string, {points?: unknown, error?: string}>} */
        const restored = JSON.parse(execFileSync(runner, ['--quantities'], {
            input: JSON.stringify(xml), encoding: 'utf8', maxBuffer: 32 * 1024 * 1024, timeout: 60000,
        }));
        for (const id of Object.keys(xml)) {
            try {
                assert.deepEqual(restored[id]?.points, data.points[id], restored[id]?.error);
                passed++;
            } catch (error) {
                errors.push('browser->rust/dsi/' + id + ': ' + String(error));
            }
        }
    }
    if (passed !== count) errors.push(`Rust D-SI exchange: ${passed}/${count}`);
    return passed;
}
