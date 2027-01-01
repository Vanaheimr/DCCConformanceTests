// Each exchange runs entirely in this dedicated worker. No private material,
// exceptions from providers or passwords may enter a worker message.
import init, { Signer, assessXml, assessCose, encodeMcbor } from '../libs/DCC.RS/target/browser/dcc.js';
import { DCCKey } from '../libs/DCC.TS/dist/crypto.js';
import { DCCXmlSignature, DCCMcborSignature, DigitalCalibrationCertificate,
         type DCCSignatureAlgorithm as Algorithm, type DCCSignaturePolicy } from '../libs/DCC.TS/dist/index.js';

type Peer = 'DCC.RS' | 'DCC.TS';
type Key = Signer | DCCKey;
type Request = { profile: string; policy: DCCSignaturePolicy; xml: string; warmup: number; samples: number;
                 iterations: number; other: Algorithm[] };
type Timing = { ns: number; calls: number };
const rs = 'DCC.RS', ts = 'DCC.TS';
const aad = new Uint8Array();
const spki = (key: Key) => key instanceof Signer ? key.spki() : key.exportSubjectPublicKeyInfo();
const release = (key: Key) => key instanceof Signer ? key.free() : key.destroy();
function base64(bytes: Uint8Array) {
    let binary = '';
    for (let i = 0; i < bytes.length; i += 8192) binary += String.fromCharCode(...bytes.subarray(i, i + 8192));
    return btoa(binary);
}

function truncate(pem: string) {
    const lines = pem.trim().split(/\r?\n/);
    const der = atob(lines.slice(1, -1).join(''));
    return lines[0] + '\n' + btoa(der.slice(0, -1)).replace(/.{1,64}/g, '$&\n') + lines.at(-1);
}

async function restore(peer: Peer, id: Algorithm, pem: string, password: string) {
    return peer === rs ? Signer.importEncryptedPkcs8PrivateKeyPem(id, pem, password)
                       : DCCKey.importFromPem(id, pem, password);
}

async function mustReject(peer: Peer, id: Algorithm, pem: string, password: string) {
    let unexpected;
    try { unexpected = await restore(peer, id, pem, password); }
    catch { return; }
    release(unexpected);
    throw Error('Unexpected successful import');
}

let phase = 'initialization';
async function exchange(request: Request) {
    const { xml, profile, policy, iterations, samples, warmup } = request;
    const ids = profile.split('+') as Algorithm[];
    const cert = DigitalCalibrationCertificate.parseValidated(xml);
    const payload = encodeMcbor(xml);
    const timings: Record<Peer, Record<string, Timing[]>> = { [rs]: {}, [ts]: {} };
    const proofs = [];
    for (let i = -warmup; i < samples; i++) {
        for (const exporter of [rs, ts] as const) {
            const importer = exporter === rs ? ts : rs;
            const handles: Key[] = [];
            const hold = <T extends Key>(key: T) => { handles.push(key); return key; };
            // Batch short operations to survive coarse browser clocks. Every
            // cycle gets a new set of keys. Only the last batch result continues.
            async function measure<T>(peer: Peer, stage: string, run: () => T | Promise<T>): Promise<T> {
                phase = peer + '/' + stage;
                let calls = 0, ns = 0, result: T;
                const start = performance.now();
                do {
                    result = await run();
                    ns = Math.round((performance.now() - start) * 1e6);
                    calls++;
                } while (ns < 2_000_000 && calls < 128);
                if (ns <= 0) throw Error('Unmeasurable operation');
                if (i >= 0) (timings[peer][stage] ??= []).push({ ns, calls });
                return result;
            }
            try {
                const passwords = ids.map(() => 'µ-🔐-' + base64(crypto.getRandomValues(new Uint8Array(32))));
                const original = await measure(exporter, 'generate', async () => {
                    const keys = [];
                    for (const id of ids) keys.push(hold(exporter === rs ? Signer.generateExportable(id)
                                                                         : await DCCKey.generateKey(id)));
                    return { keys, pins: keys.map(spki) };
                });
                const encrypted = await measure(exporter, 'export', async () => {
                    const out = [];
                    for (const [j, key] of original.keys.entries())
                        out.push(await key.exportEncryptedPkcs8PrivateKeyPem(passwords[j], iterations));
                    return out;
                });
                const keys = await measure(importer, 'import', async () => {
                    const keys = [];
                    for (const [j, id] of ids.entries()) keys.push(hold(await restore(importer, id, encrypted[j], passwords[j])));
                    return { keys, pins: keys.map(spki) };
                });
                phase = importer + '/spki';
                const pins = original.pins.map(base64);
                if (keys.pins.some((pin, j) => base64(pin) !== pins[j])) throw Error('SPKI changed');
                const trustedKeys: DCCKey[] = [];
                if (exporter === ts) for (const [j, id] of ids.entries())
                    trustedKeys.push(hold(await DCCKey.importSubjectPublicKeyInfo(id, original.pins[j])));
                const settings = JSON.stringify({ keys: ids.map((algorithm, j) => ({ algorithm, spki: pins[j] })),
                                                  policy, schematron: false });
                const signed = await measure(importer, 'xmlSign', async () => {
                    const [first, second] = keys.keys;
                    if (first instanceof Signer)
                        return second instanceof Signer ? second.coSignXml(first.coSignXml(xml)) : first.signXml(xml);
                    const once = await cert.signToXmlString({ signingKey: first, allowCoSigning: !!second });
                    return second instanceof DCCKey
                        ? DCCXmlSignature.sign(once, { signingKey: second, allowCoSigning: true }) : once;
                });
                const wire = await measure(importer, 'coseSign', async () => {
                    const [first, second] = keys.keys;
                    if (first instanceof Signer) {
                        const once = first.signCose(payload, aad);
                        return second instanceof Signer ? second.appendCose(once, aad) : once;
                    }
                    return second instanceof DCCKey ? DCCMcborSignature.signMulti(cert, [first, second])
                                                    : cert.signToMcborBytes({ signingKey: first });
                });
                async function verify(input: string | Uint8Array, mode: 'pinned' | 'embedded' | 'invalid' = 'pinned') {
                    const embedded = mode === 'embedded';
                    if (exporter === rs) {
                        const options = embedded ? JSON.stringify({ embedded, policy, schematron: false }) : settings;
                        const v = JSON.parse(typeof input === 'string' ? assessXml(input, options)
                                                                      : assessCose(input, aad, options));
                        if (mode === 'invalid') return !v.allValid && v.integrity === 'invalid';
                        return v.allValid && v.authenticated === !embedded && v.signers.length === ids.length &&
                            (embedded || v.signers.every((s: { key: number }, j: number) => s.key === j));
                    }
                    const opts = embedded ? { importEmbeddedKey: DCCKey.importSubjectPublicKeyInfo, policy }
                                          : { trustedKeys, policy };
                    const v = await (typeof input === 'string' ? DCCXmlSignature.verify(input, opts)
                                                               : DCCMcborSignature.verify(input, opts));
                    if (mode === 'invalid') return !v.allValid && v.integrity === 'invalid';
                    return v.allValid && v.authenticated === !embedded && v.signatures.join('+') === profile;
                }
                for (const [stage, input] of [['xmlVerify', signed], ['coseVerify', wire]] as const) {
                    await measure(exporter, stage, async () => {
                        if (!await verify(input)) throw Error('Unauthenticated proof');
                    });
                }
                if (i === samples - 1) {
                    for (const [j, id] of ids.entries()) {
                        phase = importer + '/wrong-password';
                        await mustReject(importer, id, encrypted[j], passwords[j] + '!');
                        phase = importer + '/truncated-der';
                        await mustReject(importer, id, truncate(encrypted[j]), passwords[j]);
                        phase = importer + '/wrong-profile';
                        await mustReject(importer, request.other[j], encrypted[j], passwords[j]);
                    }
                    phase = exporter + '/embedded';
                    if (!await verify(signed, 'embedded') || !await verify(wire, 'embedded'))
                        throw Error('Embedded trust mismatch');
                    phase = exporter + '/changed-xml';
                    if (!await verify(signed.replace('800.00', '800.01'), 'invalid')) throw Error('Modified XML accepted');
                    phase = exporter + '/changed-cose';
                    const changed = wire.slice();
                    changed[changed.length - 1] ^= 1;
                    if (!await verify(changed, 'invalid')) throw Error('Modified COSE accepted');
                    proofs.push({ exporter, importer, keys: pins, xml: signed, cose: base64(wire),
                                  rejected: 3 * ids.length + 2 });
                }
            } finally {
                for (const key of handles) release(key);
            }
        }
    }
    return { proofs, timings };
}

const ready = init();
self.onmessage = async ({ data }: MessageEvent<Request>) => {
    phase = 'initialization';
    try {
        await ready;
        self.postMessage(await exchange(data));
    } catch {
        self.postMessage({ failed: phase });
    }
};
