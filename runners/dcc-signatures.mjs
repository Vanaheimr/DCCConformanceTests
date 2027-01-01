// Execute the public DCC.TS library in Node or in a real browser.
import {
    DCCXmlSignature, DCCMcborSignature, DigitalCalibrationCertificate,
    bytesToBase64, base64ToBytes,
} from '../libs/DCC.TS/dist/index.js';
import { DCCKey } from '../libs/DCC.TS/dist/crypto.js';

/** @typedef {import('../libs/DCC.TS/dist/index.js').DCCSignatureAlgorithm} DCCSignatureAlgorithm */
/** @typedef {import('../libs/DCC.TS/dist/index.js').DCCSignaturePolicy} DCCSignaturePolicy */

/**
 * @param {string} profile
 * @param {string} source
 */
export async function issue(profile, source) {
    const raw = profile.startsWith('raw:');
    const append = profile.startsWith('append:');
    const first = profile.startsWith('first:');
    const parts = /** @type {DCCSignatureAlgorithm[]} */ (profile.replace(/^(first|append|raw):/, '').split('#')[0].split('+'));
    /** @type {DCCKey[]} */
    const keys = [];
    try {
        for (const id of append ? parts.slice(1) : parts) {
            const key = await DCCKey.generateKey(id);
            try {
                if (id.startsWith('mldsa')) {
                    const encrypted = await key.exportEncryptedPkcs8PrivateKey('ephemeral-test', 1000);
                    const imported = await DCCKey.importEncryptedPkcs8PrivateKey(id, encrypted, 'ephemeral-test');
                    keys.push(imported);
                    if (bytesToBase64(key.exportSubjectPublicKeyInfo()) !== bytesToBase64(imported.exportSubjectPublicKeyInfo()))
                        throw Error('Composite SPKI changed during PKCS#8 round-trip');
                } else keys.push(key);
            } finally {
                if (!keys.includes(key)) key.destroy();
            }
        }
        let xml;
        if (raw) {
            xml = await DCCXmlSignature.sign(source, { signingKey: keys[0], allowCoSigning: first });
        } else if (append) {
            xml = await DCCXmlSignature.sign(source, { signingKey: keys[0], allowCoSigning: true });
        } else {
            const cert = DigitalCalibrationCertificate.parse(source);
            if (keys.length === 2 && parts[0].startsWith('ml-dsa-')) {
                const step1 = await cert.signToXmlString({ signingKey: keys[0], allowCoSigning: true });
                xml = await DCCXmlSignature.sign(step1, { signingKey: keys[1], allowCoSigning: true });
            } else if (keys.length === 2) {
                xml = await cert.signHybridDualToXmlString(keys[0], keys[1]);
            } else {
                xml = await cert.signToXmlString({ signingKey: keys[0], allowCoSigning: first });
            }
        }
        return {
            xml,
            keys: keys.map(key => bytesToBase64(key.exportSubjectPublicKeyInfo())),
            privateKeyRoundTrip: profile.startsWith('mldsa'),
        };
    } finally { keys.forEach(key => key.destroy()); }
}

/**
 * @param {{ xml: string, profile: string, keys: string[], policy: DCCSignaturePolicy, embedded?: boolean }} request
 */
export async function check({ xml, profile, keys, policy, embedded }) {
    const parts = /** @type {DCCSignatureAlgorithm[]} */ (profile.split('+'));
    if (embedded) {
        const result = await DCCXmlSignature.verify(xml, {
            importEmbeddedKey: (alg, spki) => DCCKey.importSubjectPublicKeyInfo(alg, spki),
            policy,
        });
        return { valid: result.allValid && result.signatures.join('+') === profile, errors: result.errors };
    }
    if (keys.length !== parts.length) return { valid: false, errors: ['Key count mismatch'] };
    const trustedKeys = await Promise.all(parts.map((id, i) =>
        DCCKey.importSubjectPublicKeyInfo(id, base64ToBytes(keys[i]))));
    const result = await DCCXmlSignature.verify(xml, { trustedKeys, policy });
    return { valid: result.allValid && result.signatures.join('+') === profile,
        authenticated: result.authenticated, errors: result.errors };
}

/** @param {Uint8Array} bytes */
function toHex(bytes) {
    return Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
}

/** @param {string} hex */
function fromHex(hex) {
    if (hex.length % 2 !== 0 || !/^[0-9a-fA-F]*$/.test(hex)) throw Error('Invalid hex input');
    const out = new Uint8Array(hex.length / 2);
    for (let i = 0; i < out.length; i++) out[i] = Number.parseInt(hex.slice(i * 2, i * 2 + 2), 16);
    return out;
}

/** Compare the library's own verdicts, including absent evidence and individual signer indexes.
 * @param {{format: string, data: string, keys: string[] | null, policy: DCCSignaturePolicy,
 *          schema: boolean, schematron: boolean, aad: string}} request */
export async function assess({ format, data, keys, policy, schema, schematron, aad }) {
    const options = {
        importEmbeddedKey: DCCKey.importSubjectPublicKeyInfo,
        ...(keys === null ? {} : { trustedKeys: await Promise.all(keys.map(spki =>
            DCCKey.importSubjectPublicKeyInfo('p256', base64ToBytes(spki)))) }),
        policy, validateSchema: schema, validateSchematron: schematron,
    };
    const result = format === 'xml'
        ? await DCCXmlSignature.verify(data, options)
        : await DCCMcborSignature.verify(fromHex(data), { ...options, externalAad: fromHex(aad) });
    const { integrity, keyTrust, authenticated, policyStatus, domainValidity, accepted, allValid } = result;
    return {
        integrity, keyTrust, authenticated, policyStatus, domainValidity, accepted, allValid,
        schema: result.schema, schematron: result.schematron,
        rules: result.validation?.findings.filter(f => f.source === 'Schematron' && f.severity === 'error')
            .map(f => f.code).sort() ?? [],
        warnings: result.validation?.findings.filter(f => f.source === 'Schematron' && f.severity === 'warning')
            .map(f => f.code).sort() ?? [],
        signers: result.signers.map(s => ({ integrity: s.integrity, key: s.trustedKeyIndex ?? null })),
    };
}

/** Reproduce the public test fixture only.
 * @param {{xml: string, pkcs8: string}} request */
export async function signGolden({ xml, pkcs8 }) {
    const key = await DCCKey.importPkcs8PrivateKey('ed25519', fromHex(pkcs8));
    try {
        const cert = DigitalCalibrationCertificate.parse(xml);
        return {
            hex: toHex(await cert.signToMcborBytes({ signingKey: key })),
            xml: await cert.signToXmlString({ signingKey: key }),
        };
    } finally { key.destroy(); }
}

/**
 * @param {string} profile
 * @param {string} source
 */
export async function issueMcbor(profile, source) {
    const append = profile.startsWith('append:');
    const first = profile.startsWith('first:');
    const parts = /** @type {DCCSignatureAlgorithm[]} */ (profile.replace(/^(first|append):/, '').split('#')[0].split('+'));
    /** @type {DCCKey[]} */
    const keys = [];
    try {
        for (const id of append ? parts.slice(1) : parts) {
            const key = await DCCKey.generateKey(id);
            try {
                if (id.startsWith('mldsa')) {
                    const encrypted = await key.exportEncryptedPkcs8PrivateKey('ephemeral-test', 1000);
                    const imported = await DCCKey.importEncryptedPkcs8PrivateKey(id, encrypted, 'ephemeral-test');
                    keys.push(imported);
                    if (bytesToBase64(key.exportSubjectPublicKeyInfo()) !== bytesToBase64(imported.exportSubjectPublicKeyInfo()))
                        throw Error('Composite SPKI changed during PKCS#8 round-trip');
                } else keys.push(key);
            } finally {
                if (!keys.includes(key)) key.destroy();
            }
        }
        let signedBytes;
        if (append) {
            signedBytes = await DCCMcborSignature.sign(fromHex(source), { signingKey: keys[0], allowCoSigning: true });
        } else {
            const cert = DigitalCalibrationCertificate.parse(source);
            if (keys.length === 2) {
                signedBytes = await DCCMcborSignature.signMulti(cert, keys);
            } else {
                signedBytes = await cert.signToMcborBytes({ signingKey: keys[0], allowCoSigning: first });
            }
        }
        return {
            hex: toHex(signedBytes),
            keys: keys.map(key => bytesToBase64(key.exportSubjectPublicKeyInfo())),
            privateKeyRoundTrip: profile.startsWith('mldsa'),
        };
    } finally { keys.forEach(key => key.destroy()); }
}

/**
 * @param {{ hex: string, profile: string, keys: string[], policy: DCCSignaturePolicy, embedded?: boolean }} request
 */
export async function checkMcbor({ hex, profile, keys, policy, embedded }) {
    const parts = /** @type {DCCSignatureAlgorithm[]} */ (profile.split('+'));
    const bytes = fromHex(hex);
    if (embedded) {
        const result = await DCCMcborSignature.verify(bytes, {
            importEmbeddedKey: (alg, spki) => DCCKey.importSubjectPublicKeyInfo(alg, spki),
            policy,
        });
        return {
            valid: result.allValid && result.signatures.join('+') === profile,
            authenticated: result.authenticated,
            errors: result.errors,
            xml: result.certificate?.toCanonicalXmlString(),
            xmlSigCount: result.certificate?.signatures?.length ?? 0,
        };
    }
    if (keys.length !== parts.length) return { valid: false, errors: ['Key count mismatch'] };
    const trustedKeys = await Promise.all(parts.map((id, i) =>
        DCCKey.importSubjectPublicKeyInfo(id, base64ToBytes(keys[i]))));
    const result = await DCCMcborSignature.verify(bytes, { trustedKeys, policy });
    return {
        valid: result.allValid && result.signatures.join('+') === profile,
        authenticated: result.authenticated,
        errors: result.errors,
        xml: result.certificate?.toCanonicalXmlString(),
        xmlSigCount: result.certificate?.signatures?.length ?? 0,
    };
}

/** @param {number} len */
function derLen(len) {
    if (len < 0x80) return Uint8Array.of(len);
    if (len < 0x100) return Uint8Array.of(0x81, len);
    return Uint8Array.of(0x82, (len >> 8) & 0xff, len & 0xff);
}

/**
 * @param {number} tag
 * @param {...Uint8Array} parts
 */
function derTlv(tag, ...parts) {
    const total = parts.reduce((sum, p) => sum + p.length, 0);
    const lenBytes = derLen(total);
    const out = new Uint8Array(1 + lenBytes.length + total);
    out[0] = tag;
    out.set(lenBytes, 1);
    let offset = 1 + lenBytes.length;
    for (const part of parts) {
        out.set(part, offset);
        offset += part.length;
    }
    return out;
}

/** @param {Uint8Array} bytes */
function derPositiveInt(bytes) {
    let start = 0;
    while (start < bytes.length - 1 && bytes[start] === 0) start++;
    const slice = bytes.subarray(start);
    return (slice[0] & 0x80) !== 0 ? derTlv(0x02, Uint8Array.of(0), slice) : derTlv(0x02, slice);
}

/** @param {Uint8Array} raw */
function ecdsaP1363ToDer(raw) {
    const half = raw.length / 2;
    return derTlv(0x30, derPositiveInt(raw.subarray(0, half)), derPositiveInt(raw.subarray(half)));
}

/** @param {string} cn */
function derCnName(cn) {
    const enc = new TextEncoder();
    const oidCn = Uint8Array.of(0x06, 0x03, 0x55, 0x04, 0x03);
    const attr = derTlv(0x30, oidCn, derTlv(0x0c, enc.encode(cn)));
    return derTlv(0x30, derTlv(0x31, attr));
}

/** @param {string} alg */
function x509SigAlgId(alg) {
    switch (alg) {
        case 'p256': return fromHex('300a06082a8648ce3d040302');
        case 'p384': return fromHex('300a06082a8648ce3d040303');
        case 'p521': return fromHex('300a06082a8648ce3d040304');
        case 'ed25519': return fromHex('300506032b6570');
        case 'rsa-sha256':
        case 'sha256-rsa-MGF1': return fromHex('300d06092a864886f70d01010b0500');
        default: throw Error(`Unsupported X.509 test algorithm '${alg}'`);
    }
}

/**
 * Build an ephemeral DER X.509 v3 certificate signed by issuerKey without exporting private keys off-device.
 * @param {{ alg: string, issuerCn: string, subjectCn: string, subjectSpki: Uint8Array, issuerKey: DCCKey, isCa: boolean }} opts
 */
async function buildX509Cert({ alg, issuerCn, subjectCn, subjectSpki, issuerKey, isCa }) {
    const enc = new TextEncoder();
    const versionV3 = fromHex('a003020102');
    const serial = crypto.getRandomValues(new Uint8Array(12));
    serial[0] = (serial[0] & 0x7f) | 0x01;
    const sigAlg = x509SigAlgId(alg);
    const validity = derTlv(0x30, derTlv(0x17, enc.encode('250101000000Z')), derTlv(0x17, enc.encode('350101000000Z')));
    const basicConstraints = isCa
        ? fromHex('300f0603551d130101ff040530030101ff')
        : fromHex('30090603551d1304023000');
    const extensions = derTlv(0xa3, derTlv(0x30, basicConstraints));
    const tbs = derTlv(
        0x30,
        versionV3,
        derTlv(0x02, serial),
        sigAlg,
        derCnName(issuerCn),
        validity,
        derCnName(subjectCn),
        subjectSpki,
        extensions,
    );
    const rawSig = await issuerKey.sign(tbs);
    const certSig = (alg === 'p256' || alg === 'p384' || alg === 'p521') ? ecdsaP1363ToDer(rawSig) : rawSig;
    return derTlv(0x30, tbs, sigAlg, derTlv(0x03, Uint8Array.of(0x00), certSig));
}

/**
 * @param {string} spec
 * @param {string} source
 */
export async function issueMcborX509(spec, source) {
    const [algName, mode = 'single-with-spki', binding] = spec.split('#');
    const alg = /** @type {DCCSignatureAlgorithm} */ (algName);
    const certAlg = /** @type {DCCSignatureAlgorithm} */ (alg === 'sha256-rsa-MGF1' ? 'rsa-sha256' : alg);
    const includeSpki = mode.endsWith('-with-spki');
    const useChain = mode.startsWith('chain-');
    /** @type {DCCKey[]} */
    const allocated = [];
    try {
        const leafBaseKey = await DCCKey.generateKey(certAlg);
        allocated.push(leafBaseKey);
        let signingKey = leafBaseKey;
        if (alg === 'sha256-rsa-MGF1') {
            const pkcs8 = leafBaseKey.exportPkcs8PrivateKey();
            try {
                signingKey = await DCCKey.importPkcs8PrivateKey(alg, pkcs8);
                allocated.push(signingKey);
            } finally {
                pkcs8.fill(0);
            }
        }
        const leafSpki = signingKey.exportSubjectPublicKeyInfo();
        const subjectCn = `DCC.TS ${alg} Leaf`;
        /** @type {Uint8Array[]} */
        const certs = [];
        if (useChain) {
            const caKey = await DCCKey.generateKey(certAlg);
            allocated.push(caKey);
            const caCn = `DCC.TS ${alg} Test CA`;
            const caDer = await buildX509Cert({
                alg: certAlg, issuerCn: caCn, subjectCn: caCn,
                subjectSpki: caKey.exportSubjectPublicKeyInfo(), issuerKey: caKey, isCa: true,
            });
            const leafDer = await buildX509Cert({
                alg: certAlg, issuerCn: caCn, subjectCn,
                subjectSpki: leafSpki, issuerKey: caKey, isCa: false,
            });
            certs.push(leafDer, caDer);
        } else {
            const leafDer = await buildX509Cert({
                alg: certAlg, issuerCn: subjectCn, subjectCn,
                subjectSpki: leafSpki, issuerKey: leafBaseKey, isCa: false,
            });
            certs.push(leafDer);
        }
        const parsed = DigitalCalibrationCertificate.parse(source);
        const signedBytes = await DCCMcborSignature.sign(parsed, {
            signingKey,
            includeSpki,
            certificateDer: useChain ? certs : certs[0],
            ...(binding === 'x5t' ? { certificateBinding: 'x5t' } : {}),
        });
        return {
            hex: toHex(signedBytes),
            certs: certs.map(c => bytesToBase64(c)),
            spki: bytesToBase64(leafSpki),
            subject: `CN=${subjectCn}`,
        };
    } finally {
        allocated.forEach(k => k.destroy());
    }
}

/**
 * @param {{ hex: string, profile: string, certs: string[], policy: DCCSignaturePolicy, embedded?: boolean }} request
 */
export async function checkMcborX509({ hex, profile, certs, policy, embedded }) {
    const alg = /** @type {DCCSignatureAlgorithm} */ (profile);
    const bytes = fromHex(hex);
    if (embedded) {
        const result = await DCCMcborSignature.verify(bytes, {
            importEmbeddedKey: (id, spki) => DCCKey.importSubjectPublicKeyInfo(id, spki),
            policy,
        });
        return { valid: result.allValid && result.signatures.join('+') === profile,
            authenticated: result.authenticated, errors: result.errors };
    }
    if (certs.length !== 1) return { valid: false, errors: ['Certificate count mismatch'] };
    const trustedKey = await DCCKey.fromTrustedCertificate(alg, base64ToBytes(certs[0]));
    const result = await DCCMcborSignature.verify(bytes, { trustedKeys: [trustedKey], policy });
    return { valid: result.allValid && result.signatures.join('+') === profile,
        authenticated: result.authenticated, errors: result.errors };
}

/**
 * @param {DCCSignatureAlgorithm} profile
 * @param {{ m: string, pk: string, spki?: string, s: string, ctx: string, sWithContext: string }} input
 */
export async function knownAnswer(profile, input) {
    const { m, spki, s, ctx, sWithContext } = input;
    const publicKey = spki ? await DCCKey.importSubjectPublicKeyInfo(profile, base64ToBytes(spki))
        : await DCCKey.importRawPublicKey(profile, base64ToBytes(input.pk));
    const message = base64ToBytes(m);
    return {
        empty: await publicKey.verify(message, base64ToBytes(s)),
        context: await publicKey.verify(message, base64ToBytes(sWithContext), base64ToBytes(ctx)),
        mismatch: await publicKey.verify(message, base64ToBytes(sWithContext)),
    };
}

/** @typedef {{ pk: string, spki?: string, signature: string, context: string, message: string }} HashVector */

/**
 * @param {DCCSignatureAlgorithm} profile
 * @param {HashVector} input
 */
export async function hashKnownAnswer(profile, input) {
    const key = input.spki ? await DCCKey.importSubjectPublicKeyInfo(profile, base64ToBytes(input.spki))
        : await DCCKey.importRawPublicKey(profile, base64ToBytes(input.pk));
    const message = base64ToBytes(input.message);
    const signature = base64ToBytes(input.signature);
    return {
        valid: await key.verify(message, signature, base64ToBytes(input.context)),
        mismatch: await key.verify(message, signature),
    };
}
