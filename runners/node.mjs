import { readFileSync } from 'node:fs';
import {
    DCCSchema, DigitalCalibrationCertificate, formatDSIDecimal,
    encodeDSIRealToMcbor, decodeDSIRealFromMcbor,
    tryToVolts, tryToAmperes, tryToWatts,
} from '../libs/DCC.TS/dist/index.js';
import { DCCDocument } from '../libs/dcc-js/lib/index.js';

/** @typedef {import('../libs/DCC.TS/dist/index.js').DSIReal} DSIReal */

/** @param {DSIReal} real */
const reading = real => [formatDSIDecimal(real.value), real.unit.text];

/** @param {string} input */
function processInput(input) {
    if (process.argv.includes('--decode')) {
        return { reading: reading(decodeDSIRealFromMcbor(Buffer.from(input, 'hex'))) };
    }
    if (process.argv[2] === 'dcc-js') {
        return { xml: DCCDocument.fromXml(input).toXML() };
    }
    const { isValid, errors } = DCCSchema.validate(input);
    if (!isValid || process.argv.includes('--validate')) return { valid: isValid, errors };

    const certificate = DigitalCalibrationCertificate.parse(input);
    const groups = certificate.measurementResults.measurementResults;
    const readings = groups.flatMap(group => group.results)
        .flatMap(result => result.data.items)
        .map(item => item.kind === 'quantity' && item.quantity.value.kind === 'dsi' ? item.quantity.value.quantity : undefined)
        .filter(/** @returns {value is DSIReal} */ value => value?.kind === 'real');
    if (process.argv.includes('--encode')) {
        if (readings.length !== 1) throw new Error('Expected one scalar reading');
        return { hex: Buffer.from(encodeDSIRealToMcbor(readings[0])).toString('hex') };
    }
    if (process.argv.includes('--units')) {
        if (readings.length !== 1) throw new Error('Expected one scalar reading');
        /** @param {(real: DSIReal) => ReturnType<typeof tryToVolts>} fn */
        const scaled = fn => {
            const value = fn(readings[0]);
            return value === undefined ? null : formatDSIDecimal(value);
        };
        return { volts: scaled(tryToVolts), amperes: scaled(tryToAmperes), watts: scaled(tryToWatts) };
    }
    return {
        valid: true,
        xml: certificate.toXmlString(),
        model: {
            id: certificate.administrativeData.coreData.uniqueIdentifier,
            counts: groups.map(group => group.results.length),
            readings: readings.map(reading),
        },
    };
}

/** @type {Record<string, unknown>} */
const outputs = {};
for (const [name, input] of Object.entries(/** @type {Record<string, string>} */ (JSON.parse(readFileSync(0, 'utf8'))))) {
    try {
        outputs[name] = processInput(input);
    } catch (error) {
        outputs[name] = { error: String(error instanceof Error ? error.stack ?? error : error) };
    }
}
process.stdout.write(JSON.stringify(outputs));
