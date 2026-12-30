// Playwright serializes this function into the page. Only public keys and signed outputs leave it.
import type { DCCSignatureAlgorithm, DCCSignaturePolicy } from '../libs/DCC.TS/dist/index.js';

type Example = { xml: string; valid: boolean; canonical: string | null; hex: string | null };
type PublicKeys = { profile: string; keys: string[]; policy: DCCSignaturePolicy };
type Fixtures = {
    golden: {
        documents: Record<string, { input: string; xml: string; hex: string; signatureValid?: boolean }>;
        cose: Record<string, { document: string; request: PublicKeys & { hex: string } }>;
        reproduce: { xml: string; pkcs8: string };
        signed: string;
    };
    generated: { seed: number; cases: Record<string, Example> };
    uncertainty: Record<string, Example>;
    crypto: boolean;
    ptb: boolean;
};

export async function inspectPackage(input: Fixtures) {
    const { core, Key, PTB } = (globalThis as unknown as { consumer: {
        core: typeof import('../libs/DCC.TS/dist/index.js');
        Key?: typeof import('../libs/DCC.TS/dist/crypto.js').DCCKey;
        PTB?: typeof import('../libs/dcc-js/lib/index.js').DCCDocument;
    }}).consumer;
    const { DCCSchema, DigitalCalibrationCertificate: Cert, DCCXmlSignature, DCCMcborSignature } = core;
    const counts: Record<string, number> = {};
    const issued: (PublicKeys & { xml: string; hex: string })[] = [];
    function check(group: string, label: string, ok: boolean) {
        if (!ok) throw Error(group + '/' + label);
        counts[group] = (counts[group] ?? 0) + 1;
    }
    const hex = (bytes: Uint8Array) => Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
    const bytes = (value: string) => Uint8Array.from(value.match(/../g)!, b => Number.parseInt(b, 16));
    check('environment', 'secure WebCrypto', globalThis.isSecureContext && !!globalThis.crypto.subtle);
    check('environment', 'browser globals', !('process' in globalThis) && !('Buffer' in globalThis) && !('require' in globalThis));
    check('environment', 'optional entry', !('DCCKey' in core) && (Key !== undefined) === input.crypto);
    check('environment', 'schema', DCCSchema.SCHEMA_VERSION === '3.4.0-rc.4' && DCCSchema.SI_SCHEMA_VERSION === '2.3.0');
    const { documents, cose, reproduce, signed } = input.golden;
    const source = documents.voltage.input;
    const dtd = source.replace('<dcc:digitalCalibrationCertificate', '<!DOCTYPE dcc><dcc:digitalCalibrationCertificate');
    check('negative', 'DTD', DCCSchema.validate(dtd).findings[0]?.code === 'ERR_XML_DTD_PROHIBITED');
    check('negative', 'schema version', !DCCSchema.validate(source.replace('3.4.0-rc.4', '4.0.0')).isValid);
    const value = '12345678901234567890.1200';
    const reading = core.encodeDSIRealToMcbor(core.toDSIReal(core.kilowattHours(value)));
    check('metrology', 'Tag 44252 scale', core.formatDSIDecimal(core.decodeDSIRealFromMcbor(reading).value) === value);
    if (input.ptb) {
        if (!PTB) throw Error('Missing published dcc-js');
        for (const id of ['voltage', 'small-current', 'beyond-js-integer']) {
            const roundTrip = PTB.fromXml(documents[id].input).toXML();
            check('dcc-js', id, Cert.parseValidated(roundTrip).toCanonicalXmlString() === documents[id].xml);
        }
    }

    for (const [id, doc] of Object.entries(documents)) {
        const original = Cert.parseValidated(doc.input);
        check('golden', id + '/xml', original.toCanonicalXmlString() === doc.xml);
        check('golden', id + '/bytes', hex(original.toMcborBytes()) === doc.hex);
        const back = Cert.parseAuto(bytes(doc.hex));
        check('golden', id + '/decode', back.toCanonicalXmlString() === doc.xml && hex(back.toMcborBytes()) === doc.hex);
    }
    for (const [id, doc] of Object.entries(input.uncertainty)) {
        check('schematron', id, core.DCCSchematron.validate(doc.xml).isValid === doc.valid);
        compare('uncertainty', id, doc);
    }
    for (const [id, doc] of Object.entries(input.generated.cases)) {
        check('validation', id, DCCSchema.validate(doc.xml).isValid === doc.valid);
        if (doc.valid) compare('generated', input.generated.seed + '/' + id, doc);
    }

    function compare(group: string, id: string, doc: Example) {
        const label = group + '/' + id;
        let parsed;
        try {
            parsed = Cert.parse(doc.xml);
        } catch (error) {
            if (!(error instanceof Error && 'code' in error && error.code === 'ERR_DSI_QUANTITY_INVALID')) throw error;
            if (doc.valid) throw Error(label + '/rejected: ' + error.message);
            check(group, id + '/reject', true);
            return;
        }
        if (!doc.valid) throw Error(label + '/accepted');
        if (!doc.hex || !doc.canonical) throw Error('Missing reference ' + id);
        check(group, id + '/model', parsed.toCanonicalXmlString() === doc.canonical && hex(parsed.toMcborBytes()) === doc.hex);
        const decoded = Cert.parseAuto(bytes(doc.hex));
        check(group, id + '/binary', hex(decoded.toMcborBytes()) === doc.hex);
        check(group, id + '/decode', decoded.toCanonicalXmlString() === doc.canonical);
    }

    if (Key) {
        for (const [id, { request, document }] of Object.entries(cose)) {
            const algorithms = request.profile.split('+') as DCCSignatureAlgorithm[];
            const keys = await Promise.all(algorithms.map((alg, i) =>
                Key.importSubjectPublicKeyInfo(alg, core.base64ToBytes(request.keys[i]))));
            try {
                const payload = bytes(request.hex);
                const options = { trustedKeys: keys, policy: request.policy };
                const result = await DCCMcborSignature.verify(payload, options);
                check('cose', id, result.allValid && result.signatures.join('+') === request.profile &&
                    result.certificate?.toCanonicalXmlString() === documents[document].xml);
                payload[payload.length - 1] ^= 1;
                check('cose', id + '/changed', !(await DCCMcborSignature.verify(payload, options)).allValid);
            } finally { keys.forEach(k => k.destroy()); }
        }
        const fixture = await Key.importPkcs8PrivateKey('ed25519', bytes(reproduce.pkcs8));
        try {
            const cert = Cert.parse(reproduce.xml);
            check('ed25519', 'xml', await cert.signToXmlString({ signingKey: fixture }) === documents[signed].xml);
            check('ed25519', 'cose', hex(await cert.signToMcborBytes({ signingKey: fixture })) === cose.ed25519.request.hex);
            for (const [id, doc] of Object.entries(documents)) {
                if (doc.signatureValid === undefined) continue;
                const verdict = await DCCXmlSignature.verify(doc.input, {
                    trustedKeys: [fixture], policy: 'RequireAllPresentValid'
                });
                check('xmldsig', id, verdict.allValid === doc.signatureValid);
            }
        } finally { fixture.destroy(); }

        const cert = Cert.parseValidated(source);
        const ec = await Key.generateKey('p256', 'webcrypto');
        const pq = await Key.generateKey('ml-dsa-65', 'noble');
        const composite = await Key.generateKey('mldsa65-ecdsa-p256-sha512');
        try {
            for (const keys of [[ec], [pq], [ec, pq], [composite]]) {
                const profile = keys.map(k => k.algorithm).join('+');
                const policy = keys.length === 2 || keys[0] === composite ? 'RequireHybrid' : 'RequireAllPresentValid';
                const xml = keys.length === 2 ? await cert.signHybridDualToXmlString(ec, pq)
                    : await cert.signToXmlString({ signingKey: keys[0] });
                const wire = keys.length === 2 ? await cert.signHybridDualToMcborBytes(ec, pq)
                    : await cert.signToMcborBytes({ signingKey: keys[0] });
                const options = { trustedKeys: keys, policy } as const;
                check('fresh', profile + '/xml', (await DCCXmlSignature.verify(xml, options)).allValid);
                check('fresh', profile + '/cose', (await DCCMcborSignature.verify(wire, options)).allValid);
                const changed = xml.replace('>800.00<', '>800.01<');
                check('fresh', profile + '/changed', changed !== xml && !(await DCCXmlSignature.verify(changed, options)).allValid);
                issued.push({ profile, policy, xml, hex: hex(wire), keys: keys.map(k => core.bytesToBase64(k.exportSubjectPublicKeyInfo())) });
            }
        } finally { ec.destroy(); pq.destroy(); composite.destroy(); }
    }
    return { counts, issued };
}
