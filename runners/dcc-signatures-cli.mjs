import { resources } from './resources.mjs';
import { readFileSync } from 'node:fs';
import { createHmac } from 'node:crypto';
import { DigitalCalibrationCertificate, bytesToBase64 } from '../libs/DCC.TS/dist/index.js';
import { DCCKey } from '../libs/DCC.TS/dist/crypto.js';
import {
    assess, issue, check, knownAnswer, hashKnownAnswer, signGolden,
    issueMcbor, checkMcbor, issueMcborX509, checkMcborX509,
} from './dcc-signatures.mjs';

/** @typedef {import('../libs/DCC.TS/dist/index.js').DCCSignatureAlgorithm} DCCSignatureAlgorithm */

/**
 * Keep encrypted test keys and comparison tags in the runner pipes only.
 * @param {DCCSignatureAlgorithm} profile
 * @param {{password: string, challenge: string, pem?: string, xml?: string, coSign?: boolean}} input
 * @param {boolean} importing
 */
async function exchangePrivateKey(profile, input, importing) {
    const key = importing
        ? await DCCKey.importFromPem(profile, input.pem ?? '', input.password)
        : await DCCKey.generateKey(profile);
    try {
        const der = key.exportPkcs8PrivateKey();
        let tag;
        try {
            tag = createHmac('sha256', Buffer.from(input.challenge, 'base64')).update(der).digest('base64');
        } finally { der.fill(0); }
        const cert = importing ? DigitalCalibrationCertificate.parse(input.xml ?? '') : undefined;
        const cose = await cert?.signToMcborBytes({ signingKey: key });
        return {
            spki: bytesToBase64(key.exportSubjectPublicKeyInfo()), tag,
            pem: importing ? undefined : await key.exportEncryptedPkcs8PrivateKeyPem(input.password, 1000),
            xml: await cert?.signToXmlString({ signingKey: key, allowCoSigning: input.coSign === true }),
            cose: cose && Buffer.from(cose).toString('hex'),
        };
    } finally { key.destroy(); }
}

const exchange = process.argv[2] === '--export-key' || process.argv[2] === '--import-key';
/** @type {Record<string, unknown>} */
const outputs = {};
for (const [name, input] of Object.entries(/** @type {Record<string, string>} */ (JSON.parse(readFileSync(0, 'utf8'))))) {
    try {
        outputs[name] = exchange ? await exchangePrivateKey(/** @type {DCCSignatureAlgorithm} */ (name), JSON.parse(input), process.argv[2] === '--import-key')
            : process.argv[2] === '--resources' ? await resources(JSON.parse(input))
            : process.argv[2] === '--assessment' ? await assess(JSON.parse(input))
            : process.argv[2] === '--sign' ? await issue(name, input)
            : process.argv[2] === '--golden-sign' ? await signGolden(JSON.parse(input))
            : process.argv[2] === '--mcbor-sign' ? await issueMcbor(name, input)
            : process.argv[2] === '--mcbor-verify' ? await checkMcbor(JSON.parse(input))
            : process.argv[2] === '--mcbor-x509-sign' ? await issueMcborX509(name, input)
            : process.argv[2] === '--mcbor-x509-verify' ? await checkMcborX509(JSON.parse(input))
            : process.argv[2] === '--kat' ? await (name.startsWith('hash-') ? hashKnownAnswer : knownAnswer)(
                /** @type {DCCSignatureAlgorithm} */ (name), JSON.parse(input))
            : await check(JSON.parse(input));
    } catch (error) {
        outputs[name] = { error: exchange ? 'Private key exchange failed' : String(error) };
    }
}
process.stdout.write(JSON.stringify(outputs));
