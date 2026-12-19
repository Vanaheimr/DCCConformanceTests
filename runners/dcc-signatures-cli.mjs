import { readFileSync } from 'node:fs';
import { issue, check, knownAnswer } from './dcc-signatures.mjs';

const outputs = {};
for (const [name, input] of Object.entries(JSON.parse(readFileSync(0,'utf8')))) {
    try {
        outputs[name] = process.argv[2] === '--sign' ? await issue(name,input)
            : process.argv[2] === '--kat' ? await knownAnswer(name,JSON.parse(input))
            : await check(JSON.parse(input));
    } catch (error) {
        outputs[name] = {error:String(error)};
    }
}
process.stdout.write(JSON.stringify(outputs));
