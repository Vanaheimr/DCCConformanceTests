// Generate both formats inside this engine. Only public SPKIs and the
// original signed documents cross the Playwright boundary.
export async function issue(xml) {
    const { ts, rs } = globalThis;
    const signer = new rs.Signer('p256');
    try {
        const keys = [btoa(String.fromCharCode(...signer.spki()))];
        const envelope = signer.signCose(rs.encodeMcbor(xml), []);
        const hex = Array.from(envelope, (v) => v.toString(16).padStart(2, '0')).join('');
        return {
            rs: { xml: { xml: signer.signXml(xml), keys }, cose: { hex, keys } },
            ts: { xml: await ts.issue('p256', xml), cose: await ts.issueMcbor('p256', xml) },
        };
    } finally {
        signer.free();
    }
}

// Apply the independent expectations to freshly signed browser documents.
export async function exchanges(page, group, exports) {
    const rows = Object.fromEntries(exports);
    const verification = group === 'verification';
    const source = rows[verification ? 'DCC.NET/xml/unsigned' : 'xml/maxElements/exact'].request.data;
    const issued = await page.evaluate(issue, source);
    const cases = [];
    for (const [writer, documents] of Object.entries(issued)) {
        for (const [format, doc] of Object.entries(documents)) {
            const data = format === 'xml' ? doc.xml : doc.hex;
            const op = format === 'xml' ? 'verifyXml' : 'verifyCose';
            const ids = verification
                ? ['trusted', 'embedded', 'empty', 'RequireHybrid']
                : ['maxSignatures/short', 'maxSignatures/exact', 'maxKeyAttempts/short', 'maxKeyAttempts/exact'];
            for (const id of ids) {
                const base = rows['DCC.NET/' + (verification ? format : op) + '/' + id];
                const request = { ...base.request, data };
                if (verification && request.keys?.length) request.keys = doc.keys;
                cases.push([writer + '/' + format + '/' + id, { request, expected: base.expected }]);
            }
        }
    }
    return cases;
}

// Executed inside Playwright. Expectations never enter the page.
export async function replay({ group, requests }) {
    const { ts, rs } = globalThis;
    const bytes = (hex) => Uint8Array.from(hex.match(/../g) ?? [], (h) => parseInt(h, 16));
    const encode = (xml) => new TextEncoder().encode(xml);

    function assess({ format, data, keys, aad, policy, schema, schematron, ...limits }) {
        const trust = keys === null ? { embedded: true } : { keys: keys.map((spki) => ({ algorithm: 'p256', spki })) };
        const options = JSON.stringify({ ...trust, policy, schema, schematron, ...limits });
        return JSON.parse(format === 'xml'
            ? rs.assessXml(data, options)
            : rs.assessCose(bytes(data), bytes(aad), options));
    }

    function resources({ op, data, size = 100, ...limits }) {
        let calls = 0;
        const settings = JSON.stringify(limits);
        const scalar = () => String(++calls);
        const vector = () => JSON.stringify([++calls, calls * calls, calls % 3].map(String));
        const trials = JSON.stringify({ ...limits, trials: size, region: 'rectangular' });
        const adaptive = JSON.stringify({ ...limits, maxBatches: op === 'adaptive' ? 2 : 11, region: 'rectangular' });
        try {
            switch (op) {
                case 'profile': rs.validateSchematron(data); break;
                case 'xml': rs.inspectDocument(encode(data), 'xml', settings); break;
                case 'autoXml': rs.inspectDocument(encode(data), 'auto', settings); break;
                case 'binary': rs.inspectDocument(bytes(data), 'mcbor', settings); break;
                case 'auto': rs.inspectDocument(bytes(data), 'auto', settings); break;
                case 'verifyXml':
                case 'verifyCose': {
                    const result = assess({ format: op === 'verifyXml' ? 'xml' : 'cose', data, keys: null,
                        aad: '', schema: false, schematron: false, ...limits });
                    if (!result.allValid || result.authenticated || result.accepted) throw Error(JSON.stringify(result));
                    break;
                }
                case 'fixed': rs.monteCarlo(trials, scalar); break;
                case 'joint': rs.monteCarloMany(trials, vector); break;
                case 'adaptive': rs.monteCarlo(adaptive, scalar); break;
                case 'jointAdaptive': rs.monteCarloMany(adaptive, vector); break;
                case 'samples':
                case 'pairs':
                    rs.assessConformity(JSON.stringify({ kind: op, tolerance: { upper: '1' }, measured: '0',
                        samples: ['0', '1', '2'], pairs: [['0', '0'], ['1', '2'], ['2', '1']], ...limits }));
                    break;
                case 'gum':
                case 'jacobian': {
                    const n = op === 'gum' ? size : 1;
                    const rows = op === 'gum' ? 1 : size;
                    rs.propagateGum(JSON.stringify({ uncertainties: Array(n).fill('1'),
                        correlations: Array.from({ length: n }, (_, i) =>
                            Array.from({ length: n }, (_, j) => i === j ? '1' : '0')),
                        jacobian: Array(rows).fill(Array(n).fill('1')) }));
                    break;
                }
                default: throw Error('Unknown resource operation');
            }
            return { status: 'ok', calls };
        } catch (e) {
            const code = /^(ERR_[A-Z]+_LIMIT_EXCEEDED):/.exec(e.message);
            if (!code) throw e;
            return { status: code[1], calls };
        }
    }

    const output = [];
    for (const request of requests) {
        const result = {};
        for (const [name, run] of Object.entries(group === 'resources'
            ? { rs: resources, ts: ts.resources } : { rs: assess, ts: ts.assess })) {
            try {
                result[name] = await run(request);
            } catch (e) {
                result[name] = { error: String(e) };
            }
        }
        output.push(result);
    }
    return output;
}
