// JCGM 101 section 8 through the public Node and browser entry point.
import { isMetrologyInputError } from './metrology-errors.mts';
import {
    DCCGum, DCCMonteCarlo, DSICoverageIntervalMU, DSIExpandedMU, DSIReal, multiplyDecimal,
    parseXml, serializeXml, subtractDecimal, toDecimalNumber, type DCCGumIntervalComparison,
    type DCCMonteCarloSampler,
} from '../libs/DCC.TS/dist/index.js';
import { formatDecimal as fmt } from '../libs/DCC.TS/node_modules/@vanaheimr/metrological-cbor/dist/index.js';

interface Request {
    estimate: string;
    inputU: string;
    sensitivity: string;
    k: string;
    probability: string;
    digits: 1 | 2;
    bounds?: [string, string];
    u: string;
    mcUnit?: string;
    mcP?: string;
    interval: 'symmetric' | 'shortest';
    seed: string;
    maxBatches: number;
    model: string;
    shift: string;
    capture?: boolean;
    gumXml?: string;
    xml?: string;
}

function report(c: DCCGumIntervalComparison) {
    return {
        gumLower: fmt(c.gumLower), gumUpper: fmt(c.gumUpper), dl: fmt(c.lowerEndpointDifference),
        dh: fmt(c.upperEndpointDifference), delta: fmt(c.numericalTolerance), agree: c.intervalsAgree,
    };
}

export function validation(input: string) {
    const data = JSON.parse(input) as Request;
    const { estimate, probability, digits } = data;
    const unit = '\\volt';
    function compare(gum: DSIReal, mc: DSIReal) {
        return { comparison: report(DCCGum.compareIntervals(gum, mc, digits)) };
    }
    function capture(gum: DSIReal, mc: DSIReal) {
        return { gumXml: serializeXml(gum.toXml()), xml: serializeXml(mc.toXml()) };
    }
    if (data.xml && data.gumXml) {
        return compare(DSIReal.parse(parseXml(data.gumXml).root), DSIReal.parse(parseXml(data.xml).root));
    }
    try {
        const gumResult = DCCGum.fromCorrelations([data.inputU], [[1]]).propagate([data.sensitivity], data.k);
        const expanded = () => new DSIReal({ value: estimate, unit, uncertainty: new DSIExpandedMU({
            valueExpandedMU: gumResult.expandedUncertainty, coverageFactor: data.k, coverageProbability: probability,
        }) });
        if (data.bounds) {
            const mc = new DSIReal({ value: estimate, unit: data.mcUnit ?? unit, uncertainty: new DSICoverageIntervalMU({
                intervalMin: data.bounds[0], intervalMax: data.bounds[1],
                valueStandardMU: data.u, coverageProbability: data.mcP ?? probability,
            }) });
            const gum = expanded();
            return { ...compare(gum, mc), ...(data.capture ? capture(gum, mc) : {}) };
        }
        let i = 0;
        function model(r: DCCMonteCarloSampler) {
            switch (data.model) {
                case 'constant': return '17.125';
                case 'normal': return r.normal();
                case 'rectangular': return r.rectangular(-1, 1);
                case 'square': {
                    const x = r.rectangular(-1, 1);
                    return multiplyDecimal(x, x);
                }
                case 'shift': {
                    const offset = toDecimalNumber(i >= 10000 ? data.shift : '0');
                    return subtractDecimal(offset, toDecimalNumber(i++ % 2 ? -1 : 1));
                }
                default: throw Error('Unknown validation model');
            }
        }
        const result = DCCGum.validateWithMonteCarlo({
            estimate, gumResult, model, probability, significantDigits: digits,
            interval: data.interval, maxBatches: data.maxBatches, seed: BigInt(data.seed),
        });
        const mc = result.monteCarloResult;
        return {
            status: result.status, validated: result.isValidated, comparison: report(result.comparison),
            mc: {
                mean: fmt(mc.estimate), u: fmt(mc.standardUncertainty), lower: fmt(mc.lower), upper: fmt(mc.upper),
                probability: fmt(mc.probability), interval: mc.interval, trials: mc.trials, batches: mc.batches,
                converged: mc.converged, tolerance: fmt(mc.tolerance),
            },
            ...(data.capture ? capture(expanded(), DCCMonteCarlo.toDSIReal(mc, unit)) : {}),
        };
    } catch (error) {
        if (isMetrologyInputError(error)) return { rejected: true };
        throw error;
    }
}
