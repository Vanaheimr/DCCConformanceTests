// Joint region and simulation fixtures shared between Node and browser engines.
import { isMetrologyInputError } from './metrology-errors.mts';
import {
    DCCJointConformity, DCCJointRegion, DSICovarianceMatrix, type DCCGlobalRisks,
    type DCCConformityLimits, type DCCJointAssessment,
} from '../libs/DCC.TS/dist/index.js';
import { formatDecimal as fmt } from '../libs/DCC.TS/node_modules/@vanaheimr/metrological-cbor/dist/index.js';

type Region = { box: DCCConformityLimits[] } | { center: string[], shape: string[][], radius?: string };
export interface Joint {
    kind: string;
    units: string[];
    tolerance: Region;
    acceptance?: Region;
    individual: DCCConformityLimits[];
    measured: string[];
    samples: string[][];
    pairs: string[][][];
    means: string[];
    covariance: string[][];
    errors: string[][];
    products: string[][];
    correlations: string[][];
    u: string[];
    bias?: string[];
    minimum: string;
    trials: number;
    seed: string;
}

function region(r: Region) {
    return 'box' in r ? DCCJointRegion.box(r.box) : DCCJointRegion.ellipsoid(r.center, r.shape, r.radius);
}

export function jointRule(j: Joint) {
    return new DCCJointConformity(j.units, region(j.tolerance), j.acceptance ? region(j.acceptance) : undefined);
}

function globalRisks(r: DCCGlobalRisks) {
    return { pc: fmt(r.conformanceProbability), pa: fmt(r.acceptanceProbability),
        consumer: fmt(r.consumerRisk), producer: fmt(r.producerRisk) };
}

export function assessJoint(j: Joint) {
    try {
        const rule = jointRule(j);
        const matrix = (values: string[][]) => new DSICovarianceMatrix(values.map((row, i) =>
            row.map((value, k) => ({ value, unit: j.products[i][k] }))));
        const options = { trials: j.trials, seed: BigInt(j.seed) };
        let a: DCCJointAssessment;
        switch (j.kind) {
            case 'pairs': return globalRisks(rule.globalSamples(j.pairs));
            case 'process': return globalRisks(rule.globalNormal(j.means, matrix(j.covariance), matrix(j.errors), options, j.bias));
            case 'normal': a = rule.assessNormal(j.measured, j.means, matrix(j.covariance), options); break;
            case 'correlated': a = rule.assessCorrelatedNormal(j.measured, j.means, j.u, j.correlations, options); break;
            case 'samples': a = rule.assessSamples(j.measured, j.samples); break;
            default: throw Error('Unknown joint model');
        }
        const r = a.result;
        return { accepted: r.accepted, hits: a.conformingTrials, trials: a.trials, pc: fmt(r.conformanceProbability),
            consumer: r.specificConsumerRisk ? fmt(r.specificConsumerRisk) : null,
            producer: r.specificProducerRisk ? fmt(r.specificProducerRisk) : null, meets: a.meetsProbability(j.minimum) };
    } catch (error) {
        if (isMetrologyInputError(error)) return { rejected: true };
        throw error;
    }
}
