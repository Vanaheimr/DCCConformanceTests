import { readFileSync } from 'node:fs';
import { issue, check, knownAnswer, hashKnownAnswer } from './dcc-signatures.mjs';

/** @typedef {import('../libs/DCC.TS/dist/index.js').DCCSignatureAlgorithm} DCCSignatureAlgorithm */

/** @type {Record<string, unknown>} */
const outputs = {};
for (const [name, input] of Object.entries(/** @type {Record<string, string>} */ (JSON.parse(readFileSync(0, 'utf8'))))) {
    try {
        outputs[name] = process.argv[2] === '--sign' ? await issue(name, input)
            : process.argv[2] === '--kat' ? await (name.startsWith('hash-slh-dsa-') ? hashKnownAnswer : knownAnswer)(
                /** @type {DCCSignatureAlgorithm} */ (name), JSON.parse(input))
            : await check(JSON.parse(input));
    } catch (error) {
        outputs[name] = { error: String(error) };
    }
}
process.stdout.write(JSON.stringify(outputs));
