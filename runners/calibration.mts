// Shared by Node and the three browser engines. All measured numbers cross JSON as strings.
import { isMetrologyInputError } from './metrology-errors.mts';
import {
    DCCCalibrationCurve, DSIError, DSIReal, DSIRealList, DSIRealListXmlList, parseXml, serializeXml,
    type DCCMpeConformityResult,
} from '../libs/DCC.TS/dist/index.js';
import {
    bytesToHex, decodeMetrologicalValue, encodeMetrologicalValue, formatDecimal, hexToBytes,
    parseMetrologicalValue, sameUnitQuantity, type MetrologicalValue,
} from '../libs/DCC.TS/node_modules/@vanaheimr/metrological-cbor/dist/index.js';

interface Transfer {
    referenceXml: string;
    indicatedXml: string;
    liveHex: string;
    correctedHex: string;
}

interface Request {
    correlations?: string[][];
    reference: string[];
    indicated: string[];
    live: string;
    standard?: string;
    format?: 'compact' | 'structured';
    transfer?: Transfer;
    extrapolate?: boolean;
    percent?: string;
    floor?: string;
    guarded?: boolean;
    factor?: string;
}

const parse = (s: string) => parseMetrologicalValue(s);
const decode = (hex: string) => decodeMetrologicalValue(hexToBytes(hex));
const encode = (value: MetrologicalValue) => bytesToHex(encodeMetrologicalValue(value));

function table(values: string[], format: Request['format']) {
    const readings = values.map(parse);
    const list = format === 'compact' ? DSIRealListXmlList.fromMetrologicalValues(readings)
        : new DSIRealList({ items: readings.map(v => DSIReal.fromMetrologicalValue(v)) });
    return serializeXml(list.toXml());
}

function readTable(xml: string) {
    const root = parseXml(xml).root;
    return DSIRealListXmlList.tryParse(root) ?? DSIRealList.parse(root);
}

function reading(v: MetrologicalValue) {
    return {
        value: formatDecimal(v.value), prefix: v.prefix,
        uncertainty: v.uncertainty ? formatDecimal(v.uncertainty.magnitude) : null,
        k: v.uncertainty?.coverageFactor ? formatDecimal(v.uncertainty.coverageFactor) : null,
    };
}

function mpe(result: DCCMpeConformityResult) {
    return {
        compliant: result.isCompliant, systematic: formatDecimal(result.measuredError),
        limit: formatDecimal(result.maximumPermissibleError), guard: formatDecimal(result.guardBandedLimit),
        uncertainty: formatDecimal(result.expandedUncertainty),
    };
}

export function calibration(input: string) {
    const data = JSON.parse(input) as Request;
    const wire = data.transfer;
    const live = wire ? decode(wire.liveHex) : parse(data.live);
    const options = {
        relativeMpePercent: data.percent ?? '0', minimumAbsoluteMpe: data.floor ?? '0',
        includeExpandedUncertainty: data.guarded ?? false, allowExtrapolation: data.extrapolate ?? false,
        coverageFactor: data.factor ?? '2',
    };
    try {
        if (data.standard !== undefined) {
            return { mpe: mpe(DCCCalibrationCurve.checkMaximumPermissibleError(live, parse(data.standard), options)) };
        }
        const curve = wire
            ? DCCCalibrationCurve.fromDSIRealLists(readTable(wire.referenceXml), readTable(wire.indicatedXml))
            : DCCCalibrationCurve.fromMetrologicalVectors(data.reference.map(parse), data.indicated.map(parse));
        const result = data.correlations
            ? curve.evaluateCorrelated(live, data.correlations, options.coverageFactor, data.extrapolate)
            : curve.evaluate(live, data.extrapolate);
        const corrected = result.correctedValue;
        const decoded = wire ? decode(wire.correctedHex) : undefined;
        if (decoded && !sameUnitQuantity(decoded.unit, corrected.unit)) throw Error('Corrected unit changed');
        return {
            corrected: reading(corrected), correction: formatDecimal(result.appliedCorrection),
            systematic: formatDecimal(result.estimatedSystematicError),
            calibration: formatDecimal(result.interpolatedExpandedUncertainty),
            uncertainty: formatDecimal(result.combinedExpandedUncertainty), k: formatDecimal(result.coverageFactor),
            extrapolated: result.isExtrapolated,
            mpe: data.percent !== undefined ? mpe(curve.checkConformityAtReading(live, options)) : null,
            transfer: data.format ? {
                referenceXml: table(data.reference, data.format), indicatedXml: table(data.indicated, data.format),
                liveHex: encode(live), correctedHex: encode(corrected),
            } : null,
            received: decoded ? reading(decoded) : null,
        };
    } catch (error) {
        if (isMetrologyInputError(error)) return { rejected: error.message.includes('outside') ? 'range' : 'limit' };
        if (error instanceof DSIError && error.code === 'ERR_DSI_UNIT_UNSUPPORTED') return { rejected: 'unit' };
        if (error instanceof DSIError && error.code === 'ERR_DSI_LIST_INVALID') return { rejected: 'points' };
        throw error;
    }
}
