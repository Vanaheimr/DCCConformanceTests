// Native canonical XML and mCBOR were checked against the generated source
// before export. Exercise both browser writers and both readers independently.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readGenerated } from './browser-generated.mjs';
import { issue, replay } from './wasm-verification.mjs';

function documents({ inputs, roundTrip }) {
    const { rs, ts } = globalThis;
    const hex = (bytes) => Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
    const bytes = (wire) => Uint8Array.from(wire.match(/../g), h => parseInt(h, 16));
    const rustValid = (xml) => {
        try {
            rs.validateXml(xml);
            return true;
        } catch (e) {
            // A trap or a resource error is not an XSD rejection.
            if (!/^(XSD:|Unsupported DCC schema version$)/.test(e.message)) throw e;
            return false;
        }
    };
    const failures = [];
    for (const [id, row] of inputs) {
        try {
            if (rustValid(row.xml) !== row.valid) failures.push(id + '/rs/validation');
            if (ts.validateXml(row.xml).valid !== row.valid) failures.push(id + '/ts/validation');
            if (!roundTrip || !row.valid) continue;
            if (!row.canonical || !row.hex) throw Error('Missing native reference');
            const writers = {
                rs: { xml: rs.canonicalXml(row.xml), hex: hex(rs.encodeMcbor(row.xml)) },
                ts: { xml: ts.canonicalXml(row.xml), hex: ts.encodeMcborDcc(row.xml) },
            };
            for (const [writer, data] of Object.entries(writers)) {
                if (data.xml !== row.canonical || data.hex !== row.hex)
                    failures.push(id + '/' + writer + '/canonical');
                if (!rustValid(data.xml) || rs.canonicalXml(data.xml) !== row.canonical)
                    failures.push(id + '/' + writer + '->rs/xml');
                if (!ts.validateXml(data.xml).valid || ts.canonicalXml(data.xml) !== row.canonical)
                    failures.push(id + '/' + writer + '->ts/xml');
                const rust = rs.decodeMcbor(bytes(data.hex));
                if (!rustValid(rust) || rust !== row.canonical || hex(rs.encodeMcbor(rust)) !== row.hex)
                    failures.push(id + '/' + writer + '->rs/mcbor');
                const js = ts.decodeMcborDcc(data.hex);
                if (!js.valid || js.xml !== row.canonical || js.hex !== row.hex)
                    failures.push(id + '/' + writer + '->ts/mcbor');
            }
        } catch (error) {
            failures.push(id + ': ' + String(error));
        }
    }
    return failures;
}

export async function checkGeneratedWasm(page, summary, errors) {
    const { source, extra } = readGenerated(summary);
    const prefix = 'generated/' + summary.seed + '/';
    const stats = { seed: summary.seed, cases: summary.cases, regressions: summary.regressions,
        mutations: summary.mutations, pathsPerFormat: 0, shared: 0, live: 0, nativeAssessments: 0 };
    for (const [cases, roundTrip] of [[source.cases, true], [extra.regressions, true], [extra.mutations, false]]) {
        const entries = Object.entries(cases);
        for (let i = 0; i < entries.length; i += 32) {
            const batch = entries.slice(i, i + 32);
            const failures = await page.evaluate(documents, { inputs: batch, roundTrip });
            for (const failure of failures) errors.push(prefix + failure);
            if (roundTrip) stats.pathsPerFormat += 4 * batch.filter(([, row]) => row.valid).length;
        }
    }

    // Only signed bytes and public keys leave the browser. Python reconstructs
    // the source, checks it, creates byte mutations and runs all native readers.
    const issued = {};
    for (const id of extra.signedIds) {
        try {
            issued[id] = await page.evaluate(issue, source.cases[id].xml);
        } catch (error) {
            throw Error(prefix + id + '/sign: ' + error);
        }
    }
    const live = JSON.parse(execFileSync('python', ['-m', 'suite.generated_browser'], {
        input: JSON.stringify(issued), encoding: 'utf8', maxBuffer: 128 * 1024 * 1024,
    }));
    errors.push(...live.errors);
    stats.nativeAssessments = live.nativeAssessments;
    assert.equal(Object.keys(live.cases).length, summary.signedCases * 2 * 7);
    for (const [group, cases] of [['shared', extra.assessments], ['live', live.cases]]) {
        const entries = Object.entries(cases);
        for (let i = 0; i < entries.length; i += 32) {
            const batch = entries.slice(i, i + 32);
            const requests = batch.map(([, row]) => row.request);
            const results = await page.evaluate(replay, { group: 'verification', requests });
            for (const [index, [id, { expected }]] of batch.entries()) {
                for (const peer of ['rs', 'ts']) {
                    const actual = results[index][peer];
                    for (const [field, value] of Object.entries(expected)) {
                        if (actual[field] !== value) errors.push(prefix + id + '/' + peer + '/' + field);
                    }
                }
                stats[group]++;
            }
        }
    }
    return stats;
}
