// Issue ephemeral credentials for the writers without exporting any private key.
import { spawn, execFileSync } from 'node:child_process';
import { createInterface } from 'node:readline';
import { readFileSync } from 'node:fs';
import { DCCKey } from '../libs/DCC.TS/dist/crypto.js';
import {
    DigitalCalibrationCertificate,
    DCCXmlSignature,
    DCCMcborSignature,
} from '../libs/DCC.TS/dist/index.js';
import init, * as wasm from '../libs/DCC.RS/target/browser/dcc.js';

const b64 = (b) => Buffer.from(b).toString('base64');
const der = (s) => new Uint8Array(Buffer.from(s, 'base64'));
if (process.argv[2] === 'issue') {
    const xml = readFileSync('libs/DCCValidator/src/sample.xml', 'utf8');
    const payload = DigitalCalibrationCertificate.parse(xml).toMcborBytes();
    const key = await DCCKey.generateKey('p256');
    const child = spawn(process.argv[3], ['--path-sign'], { stdio: ['pipe', 'pipe', 'inherit'] });
    const lines = createInterface({ input: child.stdout })[Symbol.asyncIterator]();
    try {
        const rs = (await lines.next()).value;
        const input = JSON.stringify({ xml, keys: { rs, ts: b64(key.exportSubjectPublicKeyInfo()) } });
        const v = JSON.parse(
            execFileSync('dotnet', [process.argv[4], '--path-vectors'], { input, encoding: 'utf8' }),
        );
        child.stdin.end(JSON.stringify({ xml, leaf: v.rs, issuer: v.issuer, payload: b64(payload) }));
        v.rust = JSON.parse((await lines.next()).value);
        const options = { signingKey: key, certificateDer: [der(v.ts), der(v.issuer)] };
        v.node = {
            xml: await DCCXmlSignature.sign(xml, options),
            cose: b64(await DCCMcborSignature.sign(payload, options)),
        };
        process.stdout.write(JSON.stringify(v));
    } finally {
        key.destroy();
        child.stdin.end();
    }
} else {
    await init({ module_or_path: readFileSync('libs/DCC.RS/target/browser/dcc_bg.wasm') });
    const ts = {},
        rs = {};
    for (const [name, r] of Object.entries(JSON.parse(readFileSync(0, 'utf8')))) {
        const cose = !!r.cose;
        const source = cose ? der(r.cose) : r.xml;
        const opts = {
            certificateTrust: { anchors: r.anchors.map(der), at: r.at },
            importEmbeddedKey: (alg, bytes) => DCCKey.importSubjectPublicKeyInfo(alg, bytes),
        };
        const result = await (cose ? DCCMcborSignature : DCCXmlSignature).verify(source, opts);
        ts[name] = {
            integrity: result.integrity === 'valid',
            authenticated: result.authenticated,
            errors: result.errors,
            signers: result.signers.map((s) => ({
                algorithm: s.algorithm,
                valid: s.integrity === 'valid',
                path: s.path,
            })),
        };
        rs[name] = JSON.parse(
            wasm.verifyCertificatePaths(
                cose ? source : new TextEncoder().encode(source),
                cose,
                new Uint8Array(),
                JSON.stringify(r.anchors),
                BigInt(r.at),
            ),
        );
    }
    process.stdout.write(JSON.stringify({ ts, wasm: rs }));
}
