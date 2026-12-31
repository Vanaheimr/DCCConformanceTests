// Playwright serializes this function into the browser. The callback implements
// only the measurement model. Sampling, estimation and stopping run in Rust.
export function simulate({ request, group, imports }) {
    const joint = group === "joint";
    const { rs, ts } = globalThis;
    if (group === 'decisions') {
        const { xml, capture, ...rule } = request;
        const settings = JSON.stringify(rule);
        const peer = ts.decision(JSON.stringify(request));
        const check = (wire, value) => JSON.parse(wire === 'xml'
            ? rs.checkStatements(value, settings)
            : rs.checkMcborStatements(Uint8Array.fromHex(value), settings));
        let result, issued;
        try {
            if (!xml) {
                result = JSON.parse(rs.assessJoint(JSON.stringify(rule.joint)));
            } else {
                if (capture) issued = rs.issueStatements(xml, settings);
                result = check('xml', issued ?? xml);
            }
        } catch (e) {
            if (!/^(Invalid |Limit exceeded: )/.test(e.message)) throw e;
            result = { rejected: true };
        }
        const { xml: peerXml, hex: peerHex, ...peerResult } = peer;
        const row = { result, peer: peerResult, exchange: {} };
        if (issued) {
            const doc = new DOMParser().parseFromString(xml, 'application/xml');
            const readings = Array.from(doc.getElementsByTagNameNS('https://ptb.de/si', 'real'), real => {
                const read = tag => real.getElementsByTagNameNS('https://ptb.de/si', tag)[0]?.textContent;
                return [read('value'), read('unit'), read('valueExpandedMU')];
            });
            row.direct = rule.joint
                ? JSON.parse(rs.decideJoint(JSON.stringify(rule.joint), JSON.stringify(readings.map(r => r[0]))))
                : readings.map(([value, unit, u]) => rs.decide(settings, value, unit, u));
            row.exports = { xml: issued, hex: rs.encodeMcbor(issued).toHex() };
            row.peerExports = { xml: peerXml, hex: peerHex };
            row.netExports = imports;
            for (const wire of ['xml', 'hex']) {
                row.exchange['Wasm->TS/' + wire] = ts.decision(JSON.stringify({ ...rule, [wire]: row.exports[wire] }));
                row.exchange['TS->Wasm/' + wire] = check(wire, row.peerExports[wire]);
                row.exchange['NET->Wasm/' + wire] = check(wire, imports[wire]);
            }
        } else if (xml && !capture && result.valid && !result.errors.length) {
            // Canonicalization can normalize list spacing. Test lexical mutations on the original XML.
            row.binary = JSON.parse(rs.checkMcborStatements(rs.encodeMcbor(xml), settings));
        }
        return row;
    }
    if (group === 'gum' || group === 'calibration') {
        const gum = group === 'gum';
        const peer = (input) => ts[group](JSON.stringify(input));
        function rust(input) {
            try {
                const evaluate = gum ? rs.propagateGum : rs.calibrate;
                return JSON.parse(evaluate(JSON.stringify(input)));
            } catch (e) {
                if (gum && /^(Invalid |Limit exceeded: )/.test(e.message)) return { rejected: true };
                const reason = {
                    'Invalid calibration range': 'range', 'Invalid calibration unit': 'unit',
                    'Invalid calibration points': 'points', 'Invalid coverage factor': 'limit',
                    'Invalid MPE parameters': 'limit',
                }[e.message];
                if (!gum && reason) return { rejected: reason };
                throw e;
            }
        }
        const result = rust(request);
        const exchange = {}, exports = {};
        for (const [format, input] of Object.entries(imports)) {
            const source = { ...request, format };
            const { xml, transfer, ...parameters } = input;
            const wire = (v) => gum ? { ...parameters, xml: v.xml } : { ...parameters, transfer: v.transfer };
            exports[format] = wire(rust(source));
            exchange['Wasm->TS/' + format] = peer(exports[format]);
            exchange['TS->Wasm/' + format] = rust(wire(peer(source)));
            exchange['NET->Wasm/' + format] = rust(input);
        }
        return { result, peer: peer(request), exchange, exports };
    }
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
