// RFC 10073 fixture adapter. Node performs every component operation.
// Only the registered profiles and their fixed SPKI encodings are supported.
import { constants, createHash, createPublicKey, generateKeyPairSync, sign, verify } from 'node:crypto';
import { readFileSync } from 'node:fs';

const registry: Record<string, [number, string]> = JSON.parse(
    readFileSync(new URL('./composite.json', import.meta.url), 'utf8'));
export type Composite = `mldsa${string}`;
export function isComposite(name: string): name is Composite {
    return Object.hasOwn(registry, name);
}

const levels = {
    MLDSA44: { type: 'ml-dsa-44', pk: 1312, sig: 2420 },
    MLDSA65: { type: 'ml-dsa-65', pk: 1952, sig: 3309 },
    MLDSA87: { type: 'ml-dsa-87', pk: 2592, sig: 4627 },
} as const;
const curves: Record<string, string> = {
    P256: 'prime256v1', P384: 'secp384r1', P521: 'secp521r1',
    BP256: 'brainpoolP256r1', BP384: 'brainpoolP384r1',
};

function parameters(name: Composite) {
    const [oid, label] = registry[name];
    const fields = label.split('-');
    const pq = levels[fields[0] as keyof typeof levels];
    const context = Buffer.from('COMPSIG-' + label, 'ascii');
    const prehash = fields.at(-1)!.toLowerCase();
    const kind = fields[1];
    if (kind.startsWith('RSA')) {
        const bits = Number(kind.slice(3));
        const padding = fields[2] === 'PSS' ? constants.RSA_PKCS1_PSS_PADDING : constants.RSA_PKCS1_PADDING;
        const options = fields[2] === 'PSS' ? { padding, saltLength: constants.RSA_PSS_SALTLEN_DIGEST } : { padding };
        return { oid, pq, context, prehash, kind: 'rsa' as const, bits, options,
                 hash: bits === 4096 ? 'sha384' : 'sha256' };
    }
    if (kind === 'ECDSA') {
        const curve = fields[2];
        return { oid, pq, context, prehash, kind: 'ec' as const, curve: curves[curve],
                 hash: curve.endsWith('256') ? 'sha256' : curve.endsWith('384') ? 'sha384' : 'sha512' };
    }
    if (kind !== 'Ed25519' && kind !== 'Ed448') throw Error('Unsupported traditional algorithm');
    return { oid, pq, context, prehash, kind: kind === 'Ed25519' ? 'ed25519' as const : 'ed448' as const, hash: null };
}
type Parameters = ReturnType<typeof parameters>;

function representative(p: Parameters, data: Buffer, ctx: Buffer) {
    if (ctx.length > 255) throw Error('Invalid context length');
    const digest = p.prehash === 'shake256' ? createHash('shake256', { outputLength: 64 }) : createHash(p.prehash);
    return Buffer.concat([Buffer.from('CompositeAlgorithmSignatures2025'), p.context,
                          Buffer.of(ctx.length), ctx, digest.update(data).digest()]);
}

// All 18 profiles have a one-byte OID suffix and two-byte DER lengths.
// AlgorithmIdentifier has absent parameters. BIT STRING contains the raw keys.
function header(oid: number, size: number) {
    if (size < 256 || size > 65518) throw Error('Invalid composite public key size');
    const prefix = Buffer.from('30820000300a06082b060105050706000382000000', 'hex');
    prefix.writeUInt16BE(size + 17, 2);
    prefix[15] = oid;
    prefix.writeUInt16BE(size + 1, 18);
    return prefix;
}

function traditional(p: Parameters) {
    switch (p.kind) {
        case 'rsa': return generateKeyPairSync('rsa', { modulusLength: p.bits });
        case 'ec': return generateKeyPairSync('ec', { namedCurve: p.curve });
        case 'ed25519': return generateKeyPairSync('ed25519');
        case 'ed448': return generateKeyPairSync('ed448');
    }
}

export function signComposite(name: Composite, data: Buffer) {
    const p = parameters(name);
    const message = representative(p, data, Buffer.alloc(0));
    const pq = generateKeyPairSync(p.pq.type);
    const trad = traditional(p);
    const raw = Buffer.concat([pq.publicKey.export({ format: 'raw-public' }),
        p.kind === 'rsa' ? trad.publicKey.export({ type: 'pkcs1', format: 'der' })
                         : trad.publicKey.export({ format: 'raw-public' })]);
    const key = Buffer.concat([header(p.oid, raw.length), raw]).toString('base64');
    const signature = Buffer.concat([
        sign(null, message, { key: pq.privateKey, context: p.context }),
        sign(p.hash, message, { key: trad.privateKey, ...p.options }),
    ]);
    return { key, signature };
}

function verifyRaw(p: Parameters, data: Buffer, raw: Buffer, signature: Buffer, ctx: Buffer) {
    if (signature.length <= p.pq.sig || raw.length <= p.pq.pk) return false;
    const message = representative(p, data, ctx);
    const pq = createPublicKey({ format: 'raw-public', asymmetricKeyType: p.pq.type,
                                key: raw.subarray(0, p.pq.pk) });
    const tail = raw.subarray(p.pq.pk);
    const trad = p.kind === 'rsa' ? createPublicKey({ format: 'der', type: 'pkcs1', key: tail })
        : createPublicKey({ format: 'raw-public', asymmetricKeyType: p.kind, key: tail, namedCurve: p.curve });
    if (p.kind === 'rsa' && trad.asymmetricKeyDetails?.modulusLength !== p.bits) return false;
    if (p.kind === 'ec' && tail[0] !== 4) return false;
    return verify(null, message, { key: pq, context: p.context }, signature.subarray(0, p.pq.sig)) &&
           verify(p.hash, message, { key: trad, ...p.options }, signature.subarray(p.pq.sig));
}

export function verifyComposite(name: Composite, data: Buffer, key: string, signature: Buffer) {
    const p = parameters(name);
    const spki = Buffer.from(key, 'base64');
    const raw = spki.subarray(21);
    return raw.length > p.pq.pk && spki.subarray(0, 21).equals(header(p.oid, raw.length)) &&
           verifyRaw(p, data, raw, signature, Buffer.alloc(0));
}

export function knownAnswer(name: string, input: string) {
    if (!isComposite(name)) throw Error('Unknown composite');
    const { m, pk, s, ctx, sWithContext } = JSON.parse(input);
    const p = parameters(name);
    const data = Buffer.from(m, 'base64');
    const raw = Buffer.from(pk, 'base64');
    const signature = Buffer.from(sWithContext, 'base64');
    return {
        empty: verifyRaw(p, data, raw, Buffer.from(s, 'base64'), Buffer.alloc(0)),
        context: verifyRaw(p, data, raw, signature, Buffer.from(ctx, 'base64')),
        mismatch: verifyRaw(p, data, raw, signature, Buffer.alloc(0)),
    };
}
