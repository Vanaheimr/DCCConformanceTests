// Browser bundle entry point for Playwright interoperability tests.
export { resources } from './resources.mjs';
export { decision } from './decision.mts';
export { conformity } from './conformity.mts';
export { validation } from './validation.mts';
export { joint } from './joint.mts';
export { monteCarlo } from './monte-carlo.mts';
export { gum } from './gum.mts';
export { calibration } from './calibration.mts';
export { DCCSchematron, DigitalCalibrationCertificate, DSIError, parseXml, serializeXml } from '../libs/DCC.TS/dist/index.js';
export { assess, issue, check, knownAnswer, hashKnownAnswer, issueMcbor, checkMcbor, issueMcborX509, checkMcborX509, signGolden } from './dcc-signatures.mjs';
import {
    DCCSchema, DigitalCalibrationCertificate, formatDSIDecimal,
    encodeDSIRealToMcbor, decodeDSIRealFromMcbor,
    encodeDccReading, decodeDccReading, isDSINegativeZero,
    tryToVolts, tryToAmperes, tryToWatts,
} from '../libs/DCC.TS/dist/index.js';

/** @typedef {import('../libs/DCC.TS/dist/index.js').DSIReal} DSIReal */

/** @param {Uint8Array} bytes */
function toHex(bytes) {
    return Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
}

/** @param {string} hex */
function fromHex(hex) {
    const out = new Uint8Array(hex.length / 2);
    for (let i = 0; i < out.length; i++) out[i] = Number.parseInt(hex.slice(i * 2, i * 2 + 2), 16);
    return out;
}

/** @param {DigitalCalibrationCertificate} certificate */
function firstReal(certificate) {
    const reals = certificate.measurementResults.measurementResults
        .flatMap(group => group.results)
        .flatMap(result => result.data.items)
        .map(item => item.kind === 'quantity' && item.quantity.value.kind === 'dsi' ? item.quantity.value.quantity : undefined)
        .filter(/** @returns {value is DSIReal} */ value => value?.kind === 'real');
    if (reals.length !== 1) throw Error('Expected one scalar reading');
    return reals[0];
}

/**
 * @param {string} xml
 * @param {string} hex
 */
export function exchangeReading(xml, hex) {
    const source = firstReal(DigitalCalibrationCertificate.parse(xml));
    const decoded = decodeDccReading(fromHex(hex));
    return {
        encoded: toHex(encodeDccReading(source)),
        reencoded: toHex(encodeDccReading(decoded)),
        negativeZero: isDSINegativeZero(decoded.value),
    };
}

/** @param {string} xml */
export function validateXml(xml) {
    const { isValid, errors } = DCCSchema.validate(xml);
    return { valid: isValid, errors };
}

/** @param {string} xml */
export function canonicalXml(xml) {
    return DigitalCalibrationCertificate.parse(xml).toCanonicalXmlString();
}

/** @param {string} xml */
export function roundTripXml(xml) {
    const first = DCCSchema.validate(xml);
    if (!first.isValid) return { valid: false, xml: '', errors: first.errors };
    const certificate = DigitalCalibrationCertificate.parse(xml);
    const out = certificate.toXmlString();
    const second = DCCSchema.validate(out);
    return { valid: second.isValid, xml: out, errors: second.errors };
}

/** @param {string} xml */
export function convertUnits(xml) {
    const real = firstReal(DigitalCalibrationCertificate.parse(xml));
    /** @param {(r: DSIReal) => ReturnType<typeof tryToVolts>} fn */
    const scaled = fn => {
        const value = fn(real);
        return value === undefined ? null : formatDSIDecimal(value);
    };
    return { volts: scaled(tryToVolts), amperes: scaled(tryToAmperes), watts: scaled(tryToWatts) };
}

/**
 * @param {string} xml
 * @param {string} expectedHex
 */
export function roundTripMcbor(xml, expectedHex) {
    const real = firstReal(DigitalCalibrationCertificate.parse(xml));
    const encoded = toHex(encodeDSIRealToMcbor(real));
    const decoded = decodeDSIRealFromMcbor(fromHex(encoded));
    return {
        hex: encoded,
        matchesGolden: encoded === expectedHex,
        reading: [formatDSIDecimal(decoded.value), decoded.unit.text],
    };
}

/** @param {string} xml */
export function encodeMcborDcc(xml) {
    return toHex(DigitalCalibrationCertificate.parse(xml).toMcborBytes());
}

/** @param {string} hex */
export function decodeMcborDcc(hex) {
    const cert = DigitalCalibrationCertificate.parseAuto(fromHex(hex));
    const xml = cert.toCanonicalXmlString();
    const { isValid, errors } = DCCSchema.validate(xml);
    return { valid: isValid, xml, hex: toHex(cert.toMcborBytes()), errors, xmlSigCount: cert.signatures?.length ?? 0 };
}
