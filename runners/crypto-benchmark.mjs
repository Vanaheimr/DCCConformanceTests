// Fresh local keys for every sample. Only the last public proofs leave the process.
import { createInterface } from 'node:readline';
import { DCCXmlSignature, DCCMcborSignature, DigitalCalibrationCertificate } from '../libs/DCC.TS/dist/index.js';
import { DCCKey } from '../libs/DCC.TS/dist/crypto.js';

/** @typedef {import('../libs/DCC.TS/dist/index.js').DCCSignatureAlgorithm} Algorithm */
const lines = createInterface({ input: process.stdin, crlfDelay: Infinity });
const input = lines[Symbol.asyncIterator]();
async function readLine() {
    const line = await input.next();
    if (line.done) throw Error('Benchmark controller disconnected');
    return line.value;
}

const request = JSON.parse(await readLine());
const parts = /** @type {Algorithm[]} */ (request.profile.split('+'));
const cert = DigitalCalibrationCertificate.parseValidated(request.xml);
const policy = request.policy;
/** @type {Record<string, number[]>} */
const times = {};
let proof;
console.log('ready');
await readLine();
for (let i = -request.warmup; i < request.samples; i++) {
    /** @template T @param {string} name @param {() => Promise<T> | T} fn */
    async function measure(name, fn) {
        const start = process.hrtime.bigint();
        const value = await fn();
        const elapsed = process.hrtime.bigint() - start;
        if (i >= 0) (times[name] ??= []).push(Number(elapsed));
        return value;
    }
    /** @type {DCCKey[]} */
    const original = [];
    /** @type {DCCKey[]} */
    const imported = [];
    /** @type {DCCKey[]} */
    const trustedKeys = [];
    /** @type {Uint8Array[]} */
    const der = [];
    try {
        const keys = await measure('generate', async () => {
            for (const id of parts) original.push(await DCCKey.generateKey(id));
            return original.map(k => Buffer.from(k.exportSubjectPublicKeyInfo()));
        });
        await measure('export', () => {
            for (const key of original) der.push(key.exportPkcs8PrivateKey());
        });
        const restored = await measure('import', async () => {
            for (const [j, id] of parts.entries()) imported.push(await DCCKey.importPkcs8PrivateKey(id, der[j]));
            return imported.map(k => k.exportSubjectPublicKeyInfo());
        });
        for (const [j, id] of parts.entries()) {
            if (!keys[j].equals(restored[j])) throw Error('Imported SPKI mismatch');
            trustedKeys.push(await DCCKey.importSubjectPublicKeyInfo(id, keys[j]));
        }
        const xml = await measure('xmlSign', async () => {
            const first = await cert.signToXmlString({ signingKey: imported[0], allowCoSigning: parts.length === 2 });
            return parts.length === 1 ? first :
                DCCXmlSignature.sign(first, { signingKey: imported[1], allowCoSigning: true });
        });
        const x = await measure('xmlVerify', () => DCCXmlSignature.verify(xml, { trustedKeys, policy }));
        const cose = await measure('coseSign', () => parts.length === 1 ?
            cert.signToMcborBytes({ signingKey: imported[0] }) : DCCMcborSignature.signMulti(cert, imported));
        const c = await measure('coseVerify', () => DCCMcborSignature.verify(cose, { trustedKeys, policy }));
        for (const result of [x, c]) {
            if (!result.allValid || !result.authenticated || result.signatures.join('+') !== request.profile)
                throw Error('Unauthenticated benchmark output');
        }
        if (i + 1 === request.samples)
            proof = { keys: keys.map(k => k.toString('base64')), xml, cose: Buffer.from(cose).toString('base64') };
    } finally {
        for (const bytes of der) bytes.fill(0);
        for (const key of [...original, ...imported, ...trustedKeys]) key.destroy();
    }
}
console.log('done');
await readLine();
console.log(JSON.stringify({ times, ...proof }));
lines.close();
