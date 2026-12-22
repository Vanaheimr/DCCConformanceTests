// Public JCGM 106 API used by Node and the browser bundle.
import { isMetrologyInputError } from './metrology-errors.mts';
import {
    DCCCalibrationCurve, DCCConformity, DSICoverageIntervalMU, DSIExpandedMU, DSIReal, DSIRealListXmlList, DSIStandardMU,
    parseXml, serializeXml, type DCCConformityLimits, type DCCConformityResult, type DCCGlobalRisks,
} from '../libs/DCC.TS/dist/index.js';
import { formatDecimal as fmt, parseMetrologicalValue } from '../libs/DCC.TS/node_modules/@vanaheimr/metrological-cbor/dist/index.js';

interface Request {
    kind: string;
    tolerance: DCCConformityLimits;
    acceptance?: DCCConformityLimits;
    guard?: string;
    measured: string;
    estimate?: string;
    u: string;
    k: string;
    unit: string;
    distribution?: string;
    limitUnit?: string;
    p: string;
    minimum: string;
    maximum: string;
    samples: string[];
    pairs: [string, string][];
    mean: string;
    process: string;
    measurement: string;
    bias?: string;
    live: string;
    reference: string;
    guarded: boolean;
    capture?: boolean;
    xml?: string;
}

function item(result: DCCConformityResult) {
    return {
        accepted: result.accepted, pc: fmt(result.conformanceProbability), outside: fmt(result.nonconformanceProbability),
        consumer: result.specificConsumerRisk ? fmt(result.specificConsumerRisk) : null,
        producer: result.specificProducerRisk ? fmt(result.specificProducerRisk) : null,
    };
}

function globalResult(result: DCCGlobalRisks) {
    return {
        pc: fmt(result.conformanceProbability), pa: fmt(result.acceptanceProbability),
        consumer: fmt(result.consumerRisk), producer: fmt(result.producerRisk),
    };
}

export function conformity(input: string) {
    const data = JSON.parse(input) as Request;
    try {
        if (data.kind === 'mpe') {
            const result = DCCCalibrationCurve.checkMaximumPermissibleError(
                parseMetrologicalValue(data.live), parseMetrologicalValue(data.reference),
                { relativeMpePercent: 1, includeExpandedUncertainty: data.guarded, coverageFactor: data.k });
            return item(DCCConformity.assessMpeNormal(result, data.k));
        }
        const rule = data.guard === undefined ? new DCCConformity(data.tolerance, data.acceptance)
                                             : DCCConformity.guarded(data.tolerance, data.guard);
        const unit = data.limitUnit ?? data.unit;
        switch (data.kind) {
            case 'capability': return { cm: fmt(rule.measurementCapabilityIndex(data.u)) };
            case 'interval': {
                const reading = data.xml ? DSIReal.parse(parseXml(data.xml).root) : new DSIReal({
                    value: data.measured, unit: data.unit, uncertainty: new DSICoverageIntervalMU({
                        valueStandardMU: data.u, intervalMin: data.minimum, intervalMax: data.maximum,
                        coverageProbability: data.p,
                    }),
                });
                const r = rule.assessIntervalReading(reading, unit);
                return { accepted: r.accepted, low: fmt(r.minimumProbability), high: fmt(r.maximumProbability),
                    ...(data.capture ? { xml: serializeXml(reading.toXml()) } : {}) };
            }
            case 'normal': return item(rule.assessNormal(data.measured, data.u, data.estimate));
            case 'uniform': return item(rule.assessRectangular(data.measured, data.minimum, data.maximum));
            case 'samples': {
                if (data.xml) {
                    const list = DSIRealListXmlList.tryParse(parseXml(data.xml).root);
                    if (!list || list.units.length !== 1 || list.units[0].text !== unit) throw Error('Invalid sample list');
                    return item(rule.assessSamples(data.measured, list.values));
                }
                const result = item(rule.assessSamples(data.measured, data.samples));
                return data.capture ? { ...result, xml: serializeXml(new DSIRealListXmlList({
                    values: data.samples, units: [unit],
                }).toXml()) } : result;
            }
            case 'standard':
            case 'expanded': {
                const distribution = data.distribution ?? 'normal';
                const reading = data.xml ? DSIReal.parse(parseXml(data.xml).root) : new DSIReal({
                    value: data.measured, unit: data.unit, uncertainty: data.kind === 'standard'
                        ? new DSIStandardMU({ valueStandardMU: data.u, distribution })
                        : new DSIExpandedMU({ valueExpandedMU: data.u, coverageFactor: data.k, distribution }),
                });
                const result = item(rule.assessNormalReading(reading, unit));
                return data.capture ? { ...result, xml: serializeXml(reading.toXml()) } : result;
            }
            case 'global': return globalResult(rule.globalNormal(data.mean, data.process, data.measurement, data.bias));
            case 'pairs': return globalResult(rule.globalSamples(data.pairs));
            default: throw Error('Unknown conformity case');
        }
    } catch (error) {
        if (isMetrologyInputError(error)) return { rejected: true };
        throw error;
    }
}
