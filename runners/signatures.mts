// Fixture adapter for the exact DCC.NET profile. No general XPath or URI resolution.
import { constants, createHash, createPublicKey, generateKeyPairSync, sign, verify, type KeyObject, type SLHDSAKeyType } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { DOMParser, type Element } from '@xmldom/xmldom';
import { ExclusiveCanonicalization } from 'xml-crypto';
import { DCCSchema, DigitalCalibrationCertificate } from '../libs/DCC.TS/dist/index.js';
import { isComposite, knownAnswer, signComposite, verifyComposite, type Composite } from './composite.mts';

const ds = 'http://www.w3.org/2000/09/xmldsig#';
const ds11 = 'http://www.w3.org/2009/xmldsig11#';
const exc = 'http://www.w3.org/2001/10/xml-exc-c14n#';
const filter = 'http://www.w3.org/2002/06/xmldsig-filter2';
const curves = { p256: 'prime256v1', p384: 'secp384r1', p521: 'secp521r1' };
const classical = ['p256', 'p384', 'p521', 'ed25519', 'ed448'] as const;
const pq = ['ml-dsa-44', 'ml-dsa-65', 'ml-dsa-87'] as const;
const rsa = ['rsa-sha256', 'rsa-sha384', 'rsa-sha512', 'sha256-rsa-MGF1', 'sha384-rsa-MGF1', 'sha512-rsa-MGF1'] as const;
type RSA = typeof rsa[number];
type Algorithm = typeof classical[number] | typeof pq[number] | Composite | RSA | SLHDSAKeyType;
type Request = { profile: string; xml: string; keys: string[]; policy: string; embedded?: boolean };

function methods(profile: string): Algorithm[] {
    if (isComposite(profile)) return [profile];
    const parts = profile.split('+');
    if (/^slh-dsa-(sha2|shake)-(128|192|256)[sf]$/.test(profile)) return [profile as SLHDSAKeyType];
    if (parts.length === 1 && [...classical, ...pq, ...rsa].some(a => a === parts[0]) ||
        parts.length === 2 && (
            classical.some(a => a === parts[0]) && pq.some(a => a === parts[1]) ||
            pq.some(a => a === parts[0]) && classical.some(a => a === parts[1])))
        return parts as Algorithm[];
    throw Error('Unsupported profile');
}

function isEC(a: Algorithm): a is keyof typeof curves {
    return Object.hasOwn(curves, a);
}

function isRSA(a: Algorithm): a is RSA { return rsa.some(id => id === a); }

function rsaOptions(a: RSA, key: KeyObject) {
    return a.endsWith('MGF1') ? { key, padding: constants.RSA_PKCS1_PSS_PADDING,
        saltLength: constants.RSA_PSS_SALTLEN_DIGEST } : { key, padding: constants.RSA_PKCS1_PADDING };
}

function hashFor(a: Algorithm) {
    if (isRSA(a)) return a.startsWith('rsa-') ? a.slice(4) : a.slice(0, 6);
    if (a === 'p384') return 'sha384';
    return ['p256', 'ed25519', 'ml-dsa-44'].includes(a) ? 'sha256' : 'sha512';
}

function generate(a: Exclude<Algorithm, Composite>) {
    if (isRSA(a)) return generateKeyPairSync('rsa', { modulusLength: 3072 });
    if (isEC(a)) return generateKeyPairSync('ec', { namedCurve: curves[a] });
    if (a === 'ed25519') return generateKeyPairSync('ed25519');
    if (a === 'ed448') return generateKeyPairSync('ed448');
    if (a === 'ml-dsa-44' || a === 'ml-dsa-65' || a === 'ml-dsa-87') return generateKeyPairSync(a);
    return generateKeyPairSync(a);
}

function parse(xml: string) {
    return new DOMParser().parseFromString(xml, 'application/xml').documentElement!;
}

function canonical(element: Element) {
    // xml-crypto operates on xmldom, but declares the browser DOM interface.
    return new ExclusiveCanonicalization().process(element as unknown as globalThis.Element, {});
}

function signedInfo(algorithm: Algorithm, hybrid: boolean, payload: string) {
    const hash = hashFor(algorithm);
    const uri = isEC(algorithm) ? 'http://www.w3.org/2001/04/xmldsig-more#ecdsa-' + hash
        : isRSA(algorithm) ? (algorithm.endsWith('MGF1') ? 'http://www.w3.org/2007/05/' : 'http://www.w3.org/2001/04/') + 'xmldsig-more#' + algorithm
        : algorithm.startsWith('ed') ? 'http://www.w3.org/2021/04/xmldsig-more#eddsa-' + algorithm
        : 'http://www.w3.org/2026/08/xmldsig-more#' + algorithm;
    const digestUri = hash === 'sha384' ? 'http://www.w3.org/2001/04/xmldsig-more#sha384'
                                      : 'http://www.w3.org/2001/04/xmlenc#' + hash;
    const digest = createHash(hash).update(payload).digest('base64');
    const transform = hybrid
        ? `<Transform Algorithm="${filter}"><dsig-xpath:XPath xmlns:dsig-xpath="${filter}" xmlns:ds="${ds}" Filter="subtract">/*/ds:Signature</dsig-xpath:XPath></Transform>`
        : `<Transform Algorithm="${ds}enveloped-signature"/>`;
    return `<SignedInfo xmlns="${ds}"><CanonicalizationMethod Algorithm="${exc}"/>` +
        `<SignatureMethod Algorithm="${uri}"/><Reference URI=""><Transforms>${transform}` +
        `<Transform Algorithm="${exc}"/></Transforms><DigestMethod Algorithm="${digestUri}"/>` +
        `<DigestValue>${digest}</DigestValue></Reference></SignedInfo>`;
}

function issue(profile: string, source: string) {
    const certificate = DigitalCalibrationCertificate.parse(source);
    const raw = profile.startsWith('raw:');
    const append = profile.startsWith('append:');
    const first = profile.startsWith('first:');
    const parts = methods(profile.replace(/^(first|append|raw):/, '').split('#')[0]);
    if ((certificate.signatures?.length ?? 0) !== Number(append)) throw Error('Unexpected signature count');
    const xml = (append || raw) ? source : certificate.toXmlString({ pretty: false });
    const root = parse(xml);
    if (append) root.removeChild(root.getElementsByTagNameNS(ds, 'Signature')[0]);
    const payload = canonical(root);
    const keys: string[] = [];
    const selected = append ? parts.slice(1) : parts;
    const blocks = selected.map(algorithm => {
        const info = signedInfo(algorithm, first || parts.length === 2, payload);
        const bytes = Buffer.from(canonical(parse(info)));
        let signature: Buffer;
        let key: string;
        if (isComposite(algorithm)) {
            ({ signature, key } = signComposite(algorithm, bytes));
        } else {
            const pair = generate(algorithm);
            signature = isEC(algorithm) ? sign(hashFor(algorithm), bytes, { key: pair.privateKey, dsaEncoding: 'ieee-p1363' })
                                        : isRSA(algorithm) ? sign(hashFor(algorithm), bytes, rsaOptions(algorithm, pair.privateKey))
                                        : sign(null, bytes, pair.privateKey);
            key = pair.publicKey.export({ type: 'spki', format: 'der' }).toString('base64');
        }
        keys.push(key);
        return `<Signature xmlns="${ds}">${info}<SignatureValue>${signature.toString('base64')}</SignatureValue>` +
            `<KeyInfo><dsig11:DEREncodedKeyValue xmlns:dsig11="${ds11}">${key}</dsig11:DEREncodedKeyValue></KeyInfo></Signature>`;
    });
    const signed = xml.replace(/<\/(?:[A-Za-z_][\w.-]*:)?digitalCalibrationCertificate>\s*$/, match => blocks.join('') + match);
    if (signed === xml || !DCCSchema.validate(signed).isValid ||
        DigitalCalibrationCertificate.parse(signed).signatures?.length !== keys.length + Number(append))
        throw Error('Invalid signed DCC');
    return { xml: signed, keys };
}

function check({ profile, xml, keys, policy, embedded }: Request) {
    if (!DCCSchema.validate(xml).isValid) return false;
    const expected = methods(profile);
    const certificate = DigitalCalibrationCertificate.parse(xml);
    if (certificate.signatures?.length !== expected.length || (!embedded && keys.length !== expected.length)) return false;
    if (policy === 'RequireHybrid' && expected.length !== 2 && !isComposite(profile)) return false;
    if (policy === 'RequirePostQuantum' && !expected.some(a => a.startsWith('ml-dsa-') || a.startsWith('slh-dsa-') || isComposite(a))) return false;

    // Preserve original whitespace for digest verification. Only direct root signatures
    // are in this fixture profile. A hybrid must contain both expected signatures.
    const root = parse(xml);
    const blocks = Array.from(root.getElementsByTagNameNS(ds, 'Signature'));
    if (blocks.length !== expected.length || blocks.some(b => b.parentNode !== root)) return false;
    for (const block of blocks) root.removeChild(block);
    const payload = canonical(root);
    return expected.every((algorithm, i) => {
        const info = blocks[i].getElementsByTagNameNS(ds, 'SignedInfo');
        const values = blocks[i].getElementsByTagNameNS(ds, 'SignatureValue');
        if (info.length !== 1 || values.length !== 1) return false;
        const actual = canonical(info[0]);
        if (actual !== canonical(parse(signedInfo(algorithm, expected.length === 2, payload)))) return false;
        if (expected.length === 2 && info[0].getElementsByTagNameNS(filter, 'XPath')[0]?.lookupNamespaceURI('ds') !== ds)
            return false;
        const signature = Buffer.from(values[0].textContent!, 'base64');
        const spki = embedded
            ? blocks[i].getElementsByTagNameNS(ds11, 'DEREncodedKeyValue')[0]?.textContent?.trim()
            : keys[i];
        if (!spki) return false;
        if (isComposite(algorithm)) return verifyComposite(algorithm, Buffer.from(actual), spki, signature);
        const key = createPublicKey({ key: Buffer.from(spki, 'base64'), format: 'der', type: 'spki' });
        if (isRSA(algorithm))
            return key.asymmetricKeyType === 'rsa' && verify(hashFor(algorithm), Buffer.from(actual), rsaOptions(algorithm, key), signature);
        if (isEC(algorithm))
            return key.asymmetricKeyType === 'ec' && key.asymmetricKeyDetails?.namedCurve === curves[algorithm] &&
                verify(hashFor(algorithm), Buffer.from(actual), { key, dsaEncoding: 'ieee-p1363' }, signature);
        return key.asymmetricKeyType === algorithm && verify(null, Buffer.from(actual), key, signature);
    });
}

const inputs: Record<string, string> = JSON.parse(readFileSync(0, 'utf8'));
const outputs: Record<string, unknown> = {};
for (const [name, input] of Object.entries(inputs)) {
    try {
        outputs[name] = process.argv[2] === '--kat' ? knownAnswer(name, input)
                      : process.argv[2] === '--sign' ? issue(name, input)
                                                     : { valid: check(JSON.parse(input)) };
    } catch (error) {
        outputs[name] = { error: String(error) };
    }
}
process.stdout.write(JSON.stringify(outputs));
