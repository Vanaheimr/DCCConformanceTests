// Public GUM Supplement 2 API, shared by Node and the browser bundle.
import { isMetrologyInputError } from './metrology-errors.mts';
import {
    DCCMonteCarlo as mc, DSIRealList, DSIRealListXmlList, multiplyDecimal, subtractDecimal,
    parseXml, serializeXml, type DSIRegionKind, type DCCMonteCarloSampler, type DCCMonteCarloJointResult,
    type DCCMonteCarloJointAdaptiveResult,
} from '../libs/DCC.TS/dist/index.js';
import { formatDecimal as fmt, negate } from '../libs/DCC.TS/node_modules/@vanaheimr/metrological-cbor/dist/index.js';

interface Request {
    probability: string;
    region: DSIRegionKind;
    model?: string;
    samples: string[][];
    seed: string;
    trials: number;
    maxBatches?: number;
    bins?: number;
    units: string[];
    format?: 'compact' | 'structured';
    xml?: string;
}

function read(xml: string) {
    const root = parseXml(xml).root;
    const list = DSIRealListXmlList.tryParse(root) ?? DSIRealList.parse(root);
    const mu = list.multivariateUncertainty;
    if (mu?.kind !== 'regionMU' || !mu.coverageProbability || mu.coverageProbability === 'NaN') {
        throw Error('Missing D-SI region');
    }
    const columns = mu.covarianceMatrix.columns;
    return {
        estimates: list.kind === 'realList' ? list.items.map(x => fmt(x.value)) : list.values.map(fmt),
        units: list.kind === 'realList' ? list.items.map(x => x.unit.text) : list.units.map(x => x.text),
        covariance: columns.map(col => col.map(x => fmt(x.value))),
        products: columns.map(col => col.map(x => x.unit.text)),
        region: mu.regionKind, probability: fmt(mu.coverageProbability), k: fmt(mu.coverageFactor),
    };
}

export function joint(input: string) {
    const data = JSON.parse(input) as Request;
    if (data.xml !== undefined) return read(data.xml);
    const options = { probability: data.probability, region: data.region };
    let i = 0;
    function model(r: DCCMonteCarloSampler) {
        switch (data.model) {
            case 'shared': {
                // JCGM 102 section 7.7.2, equation (22).
                const a = r.normal(0, '.316227766016837933');
                const b = r.normal(0, '.316227766016837933');
                const c = r.rectangular('-2.3874672772626644', '2.3874672772626644');
                return [subtractDecimal(a, negate(c)), subtractDecimal(b, negate(c))];
            }
            case 'nonlinear': {
                const x = r.rectangular(-1, 1);
                const y = r.rectangular(-1, 1);
                return [subtractDecimal(x, y), multiplyDecimal(x, y), multiplyDecimal(x, x)];
            }
            case 'stable':
            case 'drift':
            case 'tails': {
                const flip = data.model === 'drift' && i % 20000 >= 10000;
                const x = i % 2 ? 1 : -1;
                const y = flip && i % 10000 < 8000 ? x : i % 4 < 2 ? -1 : 1;
                const tails = data.model === 'tails' && i % 20000 >= 10000;
                const scale = tails ? (i % 10000 < 2500 ? 2 : 0) : 1;
                i++;
                return [scale * x, scale * y];
            }
            default: throw Error('Unknown vector model');
        }
    }
    try {
        if (data.bins !== undefined) {
            const grid = mc.smallestRegion(data.samples, data.bins, data.probability);
            return { minimum: grid.minimum.map(fmt), maximum: grid.maximum.map(fmt),
                covered: grid.coveredTrials, cells: grid.cells };
        }
        let result: DCCMonteCarloJointResult | DCCMonteCarloJointAdaptiveResult;
        if (data.samples) result = mc.summarizeMany(data.samples, options);
        else if (data.maxBatches !== undefined) {
            result = mc.adaptiveMany(model, { ...options, seed: BigInt(data.seed), maxBatches: data.maxBatches });
        } else result = mc.propagateMany(model, { ...options, seed: BigInt(data.seed), trials: data.trials });
        return {
            trials: result.trials, estimates: result.estimates.map(fmt), u: result.standardUncertainties.map(fmt),
            covariance: result.covariance.map(row => row.map(fmt)),
            correlation: result.correlation.map(row => row.map(x => x ? fmt(x) : null)),
            rank: result.rank, covered: result.coveredTrials, probability: fmt(result.probability),
            region: result.region, k: fmt(result.coverageFactor),
            ...('converged' in result ? {
                converged: result.converged, batches: result.batches, rho: fmt(result.eigenvalueTolerance),
                kappa: fmt(result.factorTolerance), tolerances: result.tolerances.map(fmt),
            } : {}),
            ...(data.format ? { xml: serializeXml(data.format === 'compact'
                ? mc.toDSIRealListXmlList(result, data.units).toXml()
                : mc.toDSIRealList(result, data.units).toXml()) } : {}),
        };
    } catch (error) {
        if (isMetrologyInputError(error)) return { rejected: true };
        throw error;
    }
}
