// Public DCC.TS API shared by Node and the three browser engines.
import { isMetrologyInputError } from './metrology-errors.mts';
import {
    DCCMonteCarlo as mc, DSICovarianceMatrix, DSIReal, DSIRealListXmlList, multiplyDecimal,
    parseXml, serializeXml, subtractDecimal, toDecimalNumber, type DCCMonteCarloSampler,
    type DCCMonteCarloResult, type DCCMonteCarloAdaptiveResult,
} from '../libs/DCC.TS/dist/index.js';
import { formatDecimal, type DecimalNumber } from '../libs/DCC.TS/node_modules/@vanaheimr/metrological-cbor/dist/index.js';

interface Request {
    probability: string;
    interval: 'symmetric' | 'shortest';
    seed: string;
    trials: number;
    model: string;
    samples?: string[];
    maxBatches?: number;
    digits?: 1 | 2;
    means?: string[];
    covariance?: string[][];
    capture?: boolean;
    xml?: string;
    resultXml?: string;
}

export function monteCarlo(input: string) {
    const data = JSON.parse(input) as Request;
    const coverage = { probability: data.probability, interval: data.interval };
    const values: DecimalNumber[] = [];
    function run(): DCCMonteCarloResult | DCCMonteCarloAdaptiveResult {
        if (data.xml !== undefined) {
            const list = DSIRealListXmlList.tryParse(parseXml(data.xml).root);
            if (!list || list.units.length !== 1 || list.units[0].text !== '\\volt') throw Error('Invalid sample list');
            return mc.summarize(list.values, coverage);
        }
        if (data.samples) return mc.summarize(data.samples, coverage);
        const seed = BigInt(data.seed);
        const draw = data.covariance && mc.multivariateNormal(data.means ?? [],
            new DSICovarianceMatrix(data.covariance.map(col => col.map(value => ({ value, unit: '\\one' })))));
        function model(r: DCCMonteCarloSampler) {
            switch (data.model) {
                case 'normal': return r.normal();
                case 'rectangular': return r.rectangular(-1, 1);
                case 'triangular': return r.triangular(-1, 1);
                case 'constant': return toDecimalNumber('17.125');
                case 'square': {
                    const x = r.rectangular(-1, 1);
                    return multiplyDecimal(x, x);
                }
                case 'joint': {
                    if (!draw) throw Error('Missing covariance');
                    const x = draw(r);
                    return multiplyDecimal(x[0], x[1]);
                }
                case 'difference': {
                    if (!draw) throw Error('Missing covariance');
                    const x = draw(r);
                    return subtractDecimal(x[0], x[x.length - 1]);
                }
                case 'negative': return r.normal(0, -1);
                case 'reversed': return r.rectangular(2, 1);
                default: throw Error('Unknown model');
            }
        }
        if (data.maxBatches !== undefined) return mc.adaptive(model, {
            ...coverage, seed, maxBatches: data.maxBatches, significantDigits: data.digits ?? 2,
        });
        return mc.propagate(r => {
            const x = model(r);
            if (data.capture) values.push(x);
            return x;
        }, { ...coverage, seed, trials: data.trials });
    }
    try {
        if (data.resultXml) {
            const real = DSIReal.parse(parseXml(data.resultXml).root);
            const mu = real.uncertainty;
            if (real.unit.text !== '\\volt' || mu?.kind !== 'coverageIntervalMU' ||
                !mu.coverageProbability || mu.coverageProbability === 'NaN') throw Error('Invalid result interval');
            return {
                mean: formatDecimal(real.value), u: formatDecimal(mu.valueStandardMU),
                lower: formatDecimal(mu.intervalMin), upper: formatDecimal(mu.intervalMax),
                probability: formatDecimal(mu.coverageProbability),
            };
        }
        const result = run();
        return {
            trials: result.trials, interval: result.interval, probability: formatDecimal(result.probability),
            mean: formatDecimal(result.estimate), u: formatDecimal(result.standardUncertainty),
            lower: formatDecimal(result.lower), upper: formatDecimal(result.upper),
            ...('converged' in result ? {
                converged: result.converged, batches: result.batches, tolerance: formatDecimal(result.tolerance),
            } : {}),
            ...(data.capture ? { resultXml: serializeXml(mc.toDSIReal(result, '\\volt').toXml()), xml: serializeXml(new DSIRealListXmlList({ values, units: ['\\volt'] }).toXml()) } : {}),
        };
    } catch (error) {
        if (isMetrologyInputError(error)) return { rejected: true };
        throw error;
    }
}
