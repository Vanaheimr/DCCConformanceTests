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
    return { valid: result.allValid && result.signatures.join('+') === profile, errors: result.errors };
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
        errors: result.errors,
        xml: result.certificate?.toCanonicalXmlString(),
        xmlSigCount: result.certificate?.signatures?.length ?? 0,
    };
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
