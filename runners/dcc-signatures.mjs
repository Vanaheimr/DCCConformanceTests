// Execute the public DCC.TS library in Node or in a real browser.
import { DCCXmlSignature, DigitalCalibrationCertificate, bytesToBase64, base64ToBytes } from '../libs/DCC.TS/dist/index.js';
import { DCCKey } from '../libs/DCC.TS/dist/crypto.js';

/** @typedef {import('../libs/DCC.TS/dist/index.js').DCCSignatureAlgorithm} DCCSignatureAlgorithm */
/** @typedef {import('../libs/DCC.TS/dist/index.js').DCCSignaturePolicy} DCCSignaturePolicy */

/**
 * @param {string} profile
 * @param {string} source
 */
export async function issue(profile, source) {
    const append = profile.startsWith('append:');
    const first = profile.startsWith('first:');
    const parts = /** @type {DCCSignatureAlgorithm[]} */ (profile.replace(/^(first|append):/, '').split('+'));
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
        const cert = DigitalCalibrationCertificate.parse(source);
        const xml = append ? await DCCXmlSignature.sign(source, { signingKey: keys[0], allowCoSigning: true })
            : keys.length === 2 ? await cert.signHybridDualToXmlString(keys[0], keys[1])
            : await cert.signToXmlString({ signingKey: keys[0], allowCoSigning: first });
        return {
            xml,
            keys: keys.map(key => bytesToBase64(key.exportSubjectPublicKeyInfo())),
            privateKeyRoundTrip: profile.startsWith('mldsa'),
        };
    } finally { keys.forEach(key => key.destroy()); }
}

/**
 * @param {{ xml: string, profile: string, keys: string[], policy: DCCSignaturePolicy }} request
 */
export async function check({ xml, profile, keys, policy }) {
    const parts = /** @type {DCCSignatureAlgorithm[]} */ (profile.split('+'));
    if (keys.length !== parts.length) return { valid: false, errors: ['Key count mismatch'] };
    const trustedKeys = await Promise.all(parts.map((id, i) =>
        DCCKey.importSubjectPublicKeyInfo(id, base64ToBytes(keys[i]))));
    const result = await DCCXmlSignature.verify(xml, { trustedKeys, policy });
    return { valid: result.allValid && result.signatures.join('+') === profile, errors: result.errors };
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
