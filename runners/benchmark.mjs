// No browser, crypto or reference adapter is loaded in the Node benchmark.
import { createInterface } from 'node:readline';
import { DigitalCalibrationCertificate as Certificate } from '../libs/DCC.TS/dist/index.js';

const lines = createInterface({ input: process.stdin, crlfDelay: Infinity });
const input = lines[Symbol.asyncIterator]();

async function readLine() {
    const line = await input.next();
    if (line.done) throw new Error('Benchmark controller disconnected');
    return line.value;
}

const request = JSON.parse(await readLine());
const raw = Buffer.from(request.input, 'base64');
const xml = request.operation.startsWith('xml-') ? raw.toString('utf8') : '';

function convert() {
    switch (request.operation) {
        case 'xml-xml': return Buffer.from(Certificate.parseValidated(xml).toCanonicalXmlString());
        case 'xml-mcbor': return Certificate.parseValidated(xml).toMcborBytes();
        case 'mcbor-xml': return Buffer.from(Certificate.fromMcborBytes(raw).toCanonicalXmlString());
        case 'mcbor-mcbor': return Certificate.fromMcborBytes(raw).toMcborBytes();
        default: throw new Error('Unknown benchmark');
    }
}

const samplesNs = [];
let reference;
console.log('ready');
await readLine();
for (let i = -request.warmup; i < request.samples; i++) {
    const start = process.hrtime.bigint();
    const bytes = convert();
    const ns = process.hrtime.bigint() - start;
    if (i >= 0) samplesNs.push(Number(ns));
    reference ??= Buffer.from(bytes);
    if (!reference.equals(bytes)) throw new Error('Inconsistent benchmark output');
}
console.log('done');
await readLine();
console.log(JSON.stringify({ samplesNs, output: reference?.toString('base64') }));
lines.close();
