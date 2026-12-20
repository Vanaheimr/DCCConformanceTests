// Independent RFC 9052 COSE_Sign (Tag 98) interoperability oracle powered by @vanaheimr/cose.
import { readFileSync } from 'node:fs';
import { createPublicKey, generateKeyPairSync, randomBytes } from 'node:crypto';
import {
    CoseAlgorithms, CoseCurves, CoseHeaders, CoseKey, CoseSign, CoseSignature,
    HeaderLabel, cbor, label, signWith,
} from '@vanaheimr/cose';
import { DigitalCalibrationCertificate, MCBOR_DCC_MEDIA_TYPE } from '../libs/DCC.TS/dist/index.js';

/** @typedef {import('@vanaheimr/cose').CoseAlgorithm} CoseAlgorithm */

/** @type {Record<string, { prefix: Buffer, pubLen: number, seedLen: number }>} */
const AKP_FORMATS = {
    'ml-dsa-44': {
        prefix: Buffer.from('30820532300b06096086480165030403110382052100', 'hex'),
        pubLen: 1312,
        seedLen: 32,
    },
    'ml-dsa-65': {
        prefix: Buffer.from('308207b2300b0609608648016503040312038207a100', 'hex'),
        pubLen: 1952,
        seedLen: 32,
    },
    'ml-dsa-87': {
        prefix: Buffer.from('30820a32300b060960864801650304031303820a2100', 'hex'),
        pubLen: 2592,
        seedLen: 32,
    },
    'mldsa44-ed25519-sha512': {
        prefix: Buffer.from('30820551300a06082b060105050706270382054100', 'hex'),
        pubLen: 1344,
        seedLen: 64,
    },
};

/**
 * @param {string} alg
 * @returns {CoseAlgorithm}
 */
function resolveAlgorithm(alg) {
    switch (alg) {
        case 'p256': return CoseAlgorithms.ES256;
        case 'p384': return CoseAlgorithms.ES384;
        case 'p521': return CoseAlgorithms.ES512;
        case 'ed25519':
        case 'ed448': return CoseAlgorithms.EdDSA;
        case 'rsa-sha256': return CoseAlgorithms.RS256;
        case 'rsa-sha384': return CoseAlgorithms.RS384;
        case 'rsa-sha512': return CoseAlgorithms.RS512;
        case 'sha256-rsa-MGF1': return CoseAlgorithms.PS256;
        case 'sha384-rsa-MGF1': return CoseAlgorithms.PS384;
        case 'sha512-rsa-MGF1': return CoseAlgorithms.PS512;
        case 'ml-dsa-44': return CoseAlgorithms.MLDSA44;
        case 'ml-dsa-65': return CoseAlgorithms.MLDSA65;
        case 'ml-dsa-87': return CoseAlgorithms.MLDSA87;
        case 'mldsa44-ed25519-sha512': return CoseAlgorithms.MLDSA44_Ed25519;
        default: throw new Error(`Unsupported @vanaheimr/cose algorithm '${alg}'.`);
    }
}

/** @param {string | undefined} field */
function b64url(field) {
    if (!field) throw new Error('Missing JWK parameter.');
    return new Uint8Array(Buffer.from(field, 'base64url'));
}

/**
 * @param {string} alg
 * @returns {{ key: CoseKey, spki: Uint8Array, coseAlg: CoseAlgorithm }}
 */
function generateKey(alg) {
    const coseAlg = resolveAlgorithm(alg);
    const akp = AKP_FORMATS[alg];
    if (akp) {
        const key = CoseKey.fromAkpSeed(coseAlg, new Uint8Array(randomBytes(akp.seedLen)));
        if (!key.pub || key.pub.length !== akp.pubLen) {
            throw new Error(`Unexpected AKP public key size for '${alg}'.`);
        }
        const spki = new Uint8Array(Buffer.concat([akp.prefix, key.pub]));
        return { key, spki, coseAlg };
    }
    if (alg === 'ed25519' || alg === 'ed448') {
        const { publicKey, privateKey } = alg === 'ed25519'
            ? generateKeyPairSync('ed25519')
            : generateKeyPairSync('ed448');
        const jwk = privateKey.export({ format: 'jwk' });
        const curve = alg === 'ed25519' ? CoseCurves.Ed25519 : CoseCurves.Ed448;
        const key = CoseKey.fromOkpPrivateKey(curve, b64url(jwk.d), { algorithm: coseAlg });
        const spki = new Uint8Array(publicKey.export({ type: 'spki', format: 'der' }));
        return { key, spki, coseAlg };
    }
    if (alg.includes('rsa')) {
        const { publicKey, privateKey } = generateKeyPairSync('rsa', { modulusLength: 3072 });
        const jwk = privateKey.export({ format: 'jwk' });
        const key = CoseKey.fromRsaPrivateKey({
            n: b64url(jwk.n),
            e: b64url(jwk.e),
            d: b64url(jwk.d),
            p: b64url(jwk.p),
            q: b64url(jwk.q),
            dP: b64url(jwk.dp),
            dQ: b64url(jwk.dq),
            qInv: b64url(jwk.qi),
        }, { algorithm: coseAlg });
        const spki = new Uint8Array(publicKey.export({ type: 'spki', format: 'der' }));
        return { key, spki, coseAlg };
    }
    const namedCurve = alg === 'p256' ? 'P-256' : alg === 'p384' ? 'P-384' : alg === 'p521' ? 'P-521' : null;
    if (!namedCurve) throw new Error(`Unsupported EC curve '${alg}'.`);
    const curve = alg === 'p256' ? CoseCurves.P256 : alg === 'p384' ? CoseCurves.P384 : CoseCurves.P521;
    const { publicKey, privateKey } = generateKeyPairSync('ec', { namedCurve });
    const jwk = privateKey.export({ format: 'jwk' });
    const key = CoseKey.fromPrivateScalar(curve, b64url(jwk.d), { algorithm: coseAlg });
    const spki = new Uint8Array(publicKey.export({ type: 'spki', format: 'der' }));
    return { key, spki, coseAlg };
}

/**
 * @param {string} alg
 * @param {Buffer} spkiBuf
 * @returns {CoseKey}
 */
function importPublicKey(alg, spkiBuf) {
    const coseAlg = resolveAlgorithm(alg);
    const akp = AKP_FORMATS[alg];
    if (akp) {
        if (spkiBuf.length !== akp.prefix.length + akp.pubLen ||
            !spkiBuf.subarray(0, akp.prefix.length).equals(akp.prefix)) {
            throw new Error(`Invalid SubjectPublicKeyInfo header or length for '${alg}'.`);
        }
        return CoseKey.fromAkpPublicKey(coseAlg, new Uint8Array(spkiBuf.subarray(akp.prefix.length)));
    }
    const jwk = createPublicKey({ key: spkiBuf, format: 'der', type: 'spki' }).export({ format: 'jwk' });
    if (alg === 'ed25519' || alg === 'ed448') {
        const curve = alg === 'ed25519' ? CoseCurves.Ed25519 : CoseCurves.Ed448;
        return CoseKey.fromOkpPublicKey(curve, b64url(jwk.x), { algorithm: coseAlg });
    }
    if (alg.includes('rsa')) {
        return CoseKey.fromRsaPublicKey(b64url(jwk.n), b64url(jwk.e), { algorithm: coseAlg });
    }
    const curve = alg === 'p256' ? CoseCurves.P256 : alg === 'p384' ? CoseCurves.P384 : CoseCurves.P521;
    return CoseKey.fromCoordinates(curve, b64url(jwk.x), b64url(jwk.y), { algorithm: coseAlg });
}

/**
 * @param {string} profile
 * @param {string} xmlInput
 */
function signEnvelope(profile, xmlInput) {
    const payloadBytes = DigitalCalibrationCertificate.parse(xmlInput).toMcborBytes();
    const bodyProtectedBytes = new CoseHeaders([
        [label(HeaderLabel.contentType), cbor.text(MCBOR_DCC_MEDIA_TYPE)],
    ]).toProtectedBytes();
    const parts = profile.split('+');
    /** @type {string[]} */
    const keys = [];
    /** @type {CoseSignature[]} */
    const signatures = [];

    for (const part of parts) {
        const { key, spki, coseAlg } = generateKey(part);
        keys.push(Buffer.from(spki).toString('base64'));
        const sigProtectedBytes = CoseHeaders.create(coseAlg).toProtectedBytes();
        const sigUnprotected = new CoseHeaders([[cbor.text('spki'), cbor.bytes(spki)]]);
        const salt = coseAlg.family === 'rsapss'
            ? new Uint8Array(randomBytes(coseAlg.hash === 'sha384' ? 48 : coseAlg.hash === 'sha512' ? 64 : 32))
            : null;
        const toBeSigned = CoseSign.toBeSigned(bodyProtectedBytes, sigProtectedBytes, payloadBytes, null);
        const rawSignature = signWith(coseAlg, key.curve, toBeSigned, key.signingKey(coseAlg), salt);
        signatures.push(new CoseSignature(sigProtectedBytes, sigUnprotected, rawSignature));
    }

    const cose = new CoseSign(bodyProtectedBytes, CoseHeaders.empty, payloadBytes, signatures, true);
    return { hex: Buffer.from(cose.toBytes()).toString('hex'), keys };
}

/**
 * @param {{ profile: string, hex: string, keys: string[] }} req
 */
function verifyEnvelope(req) {
    const bytes = new Uint8Array(Buffer.from(req.hex, 'hex'));
    const parts = req.profile.split('+');
    const cose = CoseSign.parse(bytes);

    if (!cose.isTagged || cose.payload === null) {
        return { valid: false, error: 'Expected tagged COSE_Sign (Tag 98) with embedded payload.' };
    }
    const ct = cose.protectedHeader.contentType;
    if (!ct || ct.type !== 'text' || ct.value !== MCBOR_DCC_MEDIA_TYPE) {
        return { valid: false, error: 'Unexpected COSE_Sign content_type.' };
    }
    if (cose.signatures.length !== parts.length || req.keys.length !== parts.length) {
        return { valid: false, error: 'Mismatched signature or key count.' };
    }

    DigitalCalibrationCertificate.fromMcborBytes(cose.payload);

    for (let i = 0; i < parts.length; i++) {
        const pubKey = importPublicKey(parts[i], Buffer.from(req.keys[i], 'base64'));
        const res = cose.verify(cose.signatures[i], pubKey);
        if (!res.verified) {
            return { valid: false, error: res.reason };
        }
    }
    return { valid: true };
}

/** @type {Record<string, unknown>} */
const outputs = {};
const mode = process.argv[2];
for (const [name, input] of Object.entries(/** @type {Record<string, string>} */ (JSON.parse(readFileSync(0, 'utf8'))))) {
    try {
        outputs[name] = mode === '--cose-ts-sign'
            ? signEnvelope(name, input)
            : verifyEnvelope(JSON.parse(input));
    } catch (error) {
        outputs[name] = { valid: false, error: String(error) };
    }
}
process.stdout.write(JSON.stringify(outputs));
