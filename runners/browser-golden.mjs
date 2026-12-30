// Replay frozen artifacts in Playwright. No Node or .NET writer supplies expected bytes.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

/** @typedef {import('./dcc-browser.mjs')} SuiteApi */
/** @typedef {Parameters<SuiteApi['checkMcbor']>[0]} Request */
/** @typedef {{ documents: Record<string, {input: string, xml: string, hex: string, signatureValid?: boolean}>,
 *  cose: Record<string, {document: string, request: Request}>,
 *  reproduce: {xml: string, pkcs8: string}, signed: string }} Fixtures */

/**
 * @param {import('playwright').Page} page
 * @param {{documents: number, cose: number}} expected
 */
export async function checkGolden(page, expected) {
    /** @type {Fixtures} */
    const data = JSON.parse(readFileSync('results/golden.json', 'utf8'));
    assert.equal(Object.keys(data.documents).length, expected.documents);
    assert.equal(Object.keys(data.cose).length, expected.cose);
    return page.evaluate(async ({ documents, cose, reproduce, signed }) => {
        const s = /** @type {{ suite: SuiteApi }} */ (/** @type {unknown} */ (globalThis)).suite;
        let passed = 0;
        /** @param {string} name @param {boolean} ok */
        function check(name, ok) {
            if (!ok) throw Error('Golden mismatch: ' + name);
            passed++;
        }
        for (const [id, row] of Object.entries(documents)) {
            for (const [mode, xml] of [['source', row.input], ['canonical', row.xml]]) {
                check(id + '/' + mode + '/xml', s.DigitalCalibrationCertificate.parse(xml).toCanonicalXmlString() === row.xml);
                check(id + '/' + mode + '/mcbor', s.encodeMcborDcc(xml) === row.hex);
            }
            const back = s.decodeMcborDcc(row.hex);
            check(id + '/decode/xml', back.valid && back.xml === row.xml);
            check(id + '/decode/mcbor', back.hex === row.hex);
            if (row.signatureValid !== undefined) {
                const verdict = await s.check({ ...cose.ed25519.request, xml: back.xml });
                check(id + '/XMLDSig', verdict.valid === row.signatureValid);
            }
        }
        for (const [id, { document, request }] of Object.entries(cose)) {
            const result = await s.checkMcbor(request);
            check(id + '/COSE', result.valid && result.xml === documents[document].xml);
            const last = Number.parseInt(request.hex.slice(-2), 16) ^ 1;
            const hex = request.hex.slice(0, -2) + last.toString(16).padStart(2, '0');
            check(id + '/changed', !(await s.checkMcbor({ ...request, hex })).valid);
        }
        const ed = cose.ed25519.request;
        const own = await s.signGolden(reproduce);
        check('ed25519/sign', own.hex === ed.hex);
        check('ed25519/signed XML', own.xml === documents[signed].xml);
        return passed;
    }, data);
}
