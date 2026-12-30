import { readFileSync } from 'node:fs';
import { decision } from './decision.mts';
import { conformity } from './conformity.mts';
import { validation } from './validation.mts';
import { joint } from './joint.mts';
import { monteCarlo } from './monte-carlo.mts';
import { gum } from './gum.mts';
import { calibration } from './calibration.mts';
import {
    DCCSchema, DCCSchematron, DigitalCalibrationCertificate, DSIError, formatDSIDecimal, formatDSIProbability,
    parseXml, serializeXml,
    encodeDSIRealToMcbor, decodeDSIRealFromMcbor, encodeDccReading, decodeDccReading,
    tryToVolts, tryToAmperes, tryToWatts,
} from '../libs/DCC.TS/dist/index.js';
import { DCCDocument } from '../libs/dcc-js/lib/index.js';

/** @typedef {import('../libs/DCC.TS/dist/index.js').DSIReal} DSIReal */
/** @typedef {import('../libs/DCC.TS/dist/index.js').DSIUnivariateUncertainty} DSIUnivariateUncertainty */
/** @typedef {import('../libs/DCC.TS/dist/index.js').DCCQuantityValue} DCCQuantityValue */

/** @param {DSIReal} real */
const reading = real => [formatDSIDecimal(real.value), real.unit.text];

/**
 * @param {DSIUnivariateUncertainty | undefined} u
 * @returns {unknown}
 */
function projectUncertainty(u) {
    if (!u) return null;
    if (u.kind === 'standardMU') return { kind: 'standardMU', value: formatDSIDecimal(u.valueStandardMU) };
    if (u.kind === 'expandedMU') {
        return {
            kind: 'expandedMU',
            value: formatDSIDecimal(u.valueExpandedMU),
            k: formatDSIDecimal(u.coverageFactor),
            p: u.coverageProbability === undefined ? null : formatDSIProbability(u.coverageProbability),
        };
    }
    if (u.kind === 'coverageIntervalMU') {
        return {
            kind: 'coverageIntervalMU',
            value: formatDSIDecimal(u.valueStandardMU),
            min: formatDSIDecimal(u.intervalMin),
            max: formatDSIDecimal(u.intervalMax),
            p: u.coverageProbability === undefined ? null : formatDSIProbability(u.coverageProbability),
        };
    }
    return null;
}

/**
 * @param {unknown} node
 * @returns {unknown}
 */
function projectDsi(node) {
    if (!node || typeof node !== 'object' || !('kind' in node)) return null;
    const item = /** @type {any} */ (node);
    switch (item.kind) {
        case 'real':
            return {
                kind: 'real',
                value: formatDSIDecimal(item.value),
                unit: item.unit.text,
                label: item.label ?? null,
                significantDigit: item.significantDigit ?? null,
                uncertainty: projectUncertainty(item.uncertainty),
            };
        case 'realInterval':
            return {
                kind: 'realInterval',
                lower: formatDSIDecimal(item.lowerBound),
                lowerInclusive: item.lowerBoundInclusive,
                upper: formatDSIDecimal(item.upperBound),
                upperInclusive: item.upperBoundInclusive,
                unit: item.unit.text,
            };
        case 'complex':
            return {
                kind: 'complex',
                form: item.form,
                first: formatDSIDecimal(item.firstComponent),
                second: formatDSIDecimal(item.secondComponent),
                unit: item.unit.text,
                unitPhase: item.unitPhase?.text ?? null,
            };
        case 'constant':
            return { kind: 'constant', value: formatDSIDecimal(item.value), unit: item.unit.text };
        case 'realList':
            return {
                kind: 'realList',
                listUnit: item.listUnit?.text ?? null,
                items: item.items.map(projectDsi),
            };
        case 'realListXMLList':
            return {
                kind: 'realListXMLList',
                values: item.values.map(formatDSIDecimal),
                units: item.units.map(/** @param {{ text: string }} u */ u => u.text),
            };
        case 'list':
            return { kind: 'list', children: item.children.map(projectDsi) };
        case 'hybrid':
            return { kind: 'hybrid', representations: item.representations.map(projectDsi) };
        default:
            return { kind: item.kind };
    }
}

/** @param {DCCQuantityValue} value */
function projectQuantityValue(value) {
    if (value.kind === 'dsi') return projectDsi(value.quantity);
    if (value.kind === 'dsiList') return projectDsi(value.list);
    if (value.kind === 'noQuantity') {
        return {
            kind: 'noQuantity',
            content: value.content.items.filter(part => part.kind === 'content').map(part => part.content.value),
        };
    }
    if (value.kind === 'charsXMLList') return { kind: 'charsXMLList', values: [...value.values] };
    return null;
}

/** @param {DigitalCalibrationCertificate} certificate */
function projectModel(certificate) {
    const admin = certificate.administrativeData;
    const core = admin.coreData;
    const groups = certificate.measurementResults.measurementResults;
    const dataItems = groups.flatMap(group => group.results).flatMap(result => result.data.items);
    const readings = dataItems
        .map(item => item.kind === 'quantity' && item.quantity.value.kind === 'dsi' ? item.quantity.value.quantity : undefined)
        .filter(/** @returns {value is DSIReal} */ value => value?.kind === 'real');
    const quantities = dataItems
        .filter(item => item.kind === 'quantity')
        .map(item => ({
            refId: item.quantity.refId ? [...item.quantity.refId] : [],
            value: projectQuantityValue(item.quantity.value),
        }));
    const attachments = dataItems
        .filter(item => item.kind === 'byteData')
        .map(item => ({
            fileName: item.byteData.fileName,
            mimeType: item.byteData.mimeType,
            base64: item.byteData.dataBase64.replace(/\s+/g, ''),
        }));
    return {
        id: core.uniqueIdentifier,
        counts: groups.map(group => group.results.length),
        readings: readings.map(reading),
        admin: {
            country: core.countryCodeISO3166_1,
            usedLangs: [...core.usedLangCodeISO639_1],
            mandatoryLangs: [...core.mandatoryLangCodeISO639_1],
            beginDate: core.beginPerformanceDate,
            endDate: core.endPerformanceDate,
            location: core.performanceLocation.value,
            software: admin.dccSoftware.map(s => [s.name.text(), s.release ?? null]),
            items: admin.items.items.map(item => ({
                id: item.id ?? null,
                name: item.name.text(),
                identifications: item.identifications.map(ident => [ident.issuer, ident.value]),
            })),
            respPersons: admin.respPersons.length,
        },
        quantities,
        attachments,
    };
}

/** @param {string} input */
function processInput(input) {
    if (process.argv.includes('--schematron-profile')) return DCCSchematron.getProfileSource();
    if (process.argv.includes('--schematron')) {
        if (process.argv.includes('--model')) {
            const model = DigitalCalibrationCertificate.parse(input);
            return { ...model.validateSchematron(), xml: model.toXmlString() };
        }
        const result = DCCSchematron.validate(input);
        if (!process.argv.includes('--exchange')) return result;
        const doc = parseXml(input, { preserveWhitespace: true });
        return { ...result, xml: serializeXml(doc, { pretty: false, includeDeclaration: false }) };
    }
    if (process.argv.includes('--decision')) return decision(input);
    if (process.argv.includes('--conformity')) return conformity(input);
    if (process.argv.includes('--validation')) return validation(input);
    if (process.argv.includes('--joint')) return joint(input);
    if (process.argv.includes('--mc')) return monteCarlo(input);
    if (process.argv.includes('--gum')) return gum(input);
    if (process.argv.includes('--curve')) return calibration(input);
    if (process.argv.includes('--mcbor-dcc-encode')) {
        const cert = DigitalCalibrationCertificate.parse(input);
        return { hex: Buffer.from(cert.toMcborBytes()).toString('hex'), xml: cert.toCanonicalXmlString() };
    }
    if (process.argv.includes('--mcbor-dcc-decode')) {
        const cert = DigitalCalibrationCertificate.parseAuto(Buffer.from(input, 'hex'));
        const xml = cert.toCanonicalXmlString();
        const { isValid, errors } = DCCSchema.validate(xml);
        return {
            valid: isValid,
            errors,
            xml,
            hex: Buffer.from(cert.toMcborBytes()).toString('hex'),
            model: projectModel(cert),
            xmlSigCount: cert.signatures?.length ?? 0,
        };
    }
    if (process.argv.includes('--decode-reading')) {
        const real = decodeDccReading(Buffer.from(input, 'hex'));
        return { reading: reading(real), hex: Buffer.from(encodeDccReading(real)).toString('hex') };
    }
    if (process.argv.includes('--decode')) {
        const real = decodeDSIRealFromMcbor(Buffer.from(input, 'hex'));
        return { reading: reading(real), hex: Buffer.from(encodeDSIRealToMcbor(real)).toString('hex') };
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
    if (process.argv.includes('--encode-reading')) {
        if (readings.length !== 1) throw new Error('Expected one scalar reading');
        return { hex: Buffer.from(encodeDccReading(readings[0])).toString('hex') };
    }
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
        model: projectModel(certificate),
    };
}

/** @type {Record<string, unknown>} */
const outputs = {};
for (const [name, input] of Object.entries(/** @type {Record<string, string>} */ (JSON.parse(readFileSync(0, 'utf8'))))) {
    try {
        outputs[name] = processInput(input);
    } catch (error) {
        outputs[name] = {
            error: String(error instanceof Error ? error.stack ?? error : error),
            ...(error instanceof DSIError ? { code: error.code } : {}),
        };
    }
}
process.stdout.write(JSON.stringify(outputs));
