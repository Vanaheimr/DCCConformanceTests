// Playwright serializes this function into the browser. The callback implements
// only the measurement model. Sampling, estimation and stopping run in Rust.
export function simulate({ request, group, imports }) {
    const joint = group === "joint";
    const { rs, ts } = globalThis;
    const random = new rs.MonteCarloSampler(BigInt(request.seed ?? "0"));
    let gaussian;
    let i = 0;
    // Exact products and sums for the nonlinear fixture functions.
    function decimal(x) {
        const [whole, fraction = ''] = x.split('.');
        return [BigInt(whole + fraction), fraction.length];
    }
    function combine(x, y, op) {
        const [a, m] = decimal(x);
        const [b, n] = decimal(y);
        const p = 10n ** BigInt(n);
        const q = 10n ** BigInt(m);
        const value = op === '*' ? a * b : a * p + (op === '+' ? b : -b) * q;
        return value + 'e-' + (m + n);
    }
    const uniform = () => random.rectangular('-1', '1');
    const model = () => {
        switch (request.model) {
            case 'normal': return random.normal('0', '1');
            case 'negative': return random.normal('0', '-1');
            case 'reversed': return random.rectangular('2', '1');
            case 'constant': return '17.125';
            case 'triangular': return random.triangular('-1', '1');
            case 'rectangular': return uniform();
            case 'shift': return combine(i >= 10000 ? request.shift : '0', i++ % 2 ? '1' : '-1', '+');
            case 'square': {
                const x = uniform();
                return combine(x, x, '*');
            }
            case 'difference':
            case 'joint': {
                const x = JSON.parse(gaussian.draw(random));
                return combine(x[0], x.at(-1), request.model === 'joint' ? '*' : '-');
            }
            case 'nonlinear': {
                const x = uniform(), y = uniform();
                return JSON.stringify([combine(x, y, '-'), combine(x, y, '*'), combine(x, x, '*')]);
            }
            case 'shared': {
                const x = random.normal('0', '.316227766016837933');
                const y = random.normal('0', '.316227766016837933');
                const z = random.rectangular('-2.3874672772626644', '2.3874672772626644');
                return JSON.stringify([combine(x, z, '+'), combine(y, z, '+')]);
            }
            case 'stable':
            case 'drift':
            case 'tails': {
                const odd = i % 20000 >= 10000;
                const x = i % 2 ? 1 : -1;
                const y = request.model === 'drift' && odd && i % 10000 < 8000 ? x : i % 4 < 2 ? -1 : 1;
                const scale = request.model === 'tails' && odd ? (i % 10000 < 2500 ? 2 : 0) : 1;
                i++;
                return JSON.stringify([String(x * scale), String(y * scale)]);
            }
            default: throw Error('Unknown sampling model');
        }
    };
    const encode = JSON.stringify;
    const unit = '\\volt';
    const { probability, interval } = request;
    try {
        if (group === 'validation' || group === 'conformity') {
            const validation = group === 'validation';
            function assess(input) {
                try {
                    const result = validation ? rs.validateGum(encode({ unit, ...input }), model)
                        : rs.assessConformity(encode(input.kind === 'mpe' ? { ...input, relativeMpePercent: '1' } : input));
                    return JSON.parse(result);
                } catch (e) {
                    if (/^(Invalid |Limit exceeded: )/.test(e.message)) return { rejected: true };
                    throw e;
                }
            }
            const { xml, gumXml, ...result } = assess(request);
            const { xml: peerXml, gumXml: peerGum, ...peer } = ts[group](encode(request));
            const exchange = {};
            if (request.capture) {
                const { xml: _xml, gumXml: _gum, ...rule } = imports;
                const wire = (xml, gumXml) => validation ? { ...rule, xml, gumXml } : { ...rule, xml };
                exchange['Wasm->TS'] = ts[group](encode(wire(xml, gumXml)));
                exchange['TS->Wasm'] = assess(wire(peerXml, peerGum));
                exchange['NET->Wasm'] = assess(imports);
            }
            return { result, peer, xml, gumXml, exchange };
        }
        let response;
        try {
            if (request.covariance) gaussian = new rs.MonteCarloGaussian(encode(request.means), encode(request.covariance));
            const run = joint ? rs.monteCarloMany : rs.monteCarlo;
            const settings = { ...request };
            if (request.capture) settings.unit = unit;
            if (request.samples || request.maxBatches !== undefined) delete settings.trials;
            response = run(encode(settings), model);
        } catch (e) {
            if (/^(Invalid |Limit exceeded: )/.test(e.message)) return { result: { rejected: true } };
            throw e;
        }
        const { xml, resultXml, compactXml, structuredXml, ...result } = JSON.parse(response);
        const exchange = {};
        if (request.capture) {
            exchange['Wasm->TS/sample'] = ts.monteCarlo(encode({ xml, probability, interval }));
            exchange['Wasm->TS/interval'] = ts.monteCarlo(encode({ resultXml }));
            const peer = ts.monteCarlo(encode(request));
            for (const [source, sampleXml, intervalXml] of [
                ['TS', peer.xml, peer.resultXml],
                ['NET', imports.sample.xml, imports.interval.resultXml],
            ]) {
                const incoming = JSON.parse(rs.monteCarlo(encode({ sampleXml, unit, probability, interval }), model));
                delete incoming.resultXml;
                exchange[source + '->Wasm/sample'] = incoming;
                exchange[source + '->Wasm/interval'] = ts.monteCarlo(encode({resultXml: rs.roundTripQuantity(intervalXml)}));
            }
        }
        if (joint && request.units) {
            for (const [format, xml] of [['compact', compactXml], ['structured', structuredXml]]) {
                exchange['Wasm->TS/' + format] = ts.joint(encode({ xml }));
                const peer = ts.joint(encode({ ...request, format }));
                for (const [source, quantity] of [['TS', peer.xml], ['NET', imports[format].xml]]) {
                    exchange[source + '->Wasm/' + format] = ts.joint(encode({ xml: rs.roundTripQuantity(quantity) }));
                }
            }
        }
        return { result, exchange, xml, resultXml, compactXml, structuredXml };
    } finally {
        gaussian?.free();
        random.free();
    }
}
