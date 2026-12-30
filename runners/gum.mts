// Same public API and wire path in Node and in all three browser engines.
import { isMetrologyInputError } from './metrology-errors.mts';
import { DCCGum, DSICovarianceMatrix, DSIError, parseXml, serializeXml } from '../libs/DCC.TS/dist/index.js';
import { formatDecimal } from '../libs/DCC.TS/node_modules/@vanaheimr/metrological-cbor/dist/index.js';

interface Request {
    covariance?: string[][];
    units?: string[][];
    correlations?: string[][];
    uncertainties?: string[];
    jacobian: string[][];
    k: string;
    budget?: { degrees?: string[]; probability?: string };
    xml?: string;
    format?: 'structured' | 'compact';
}

function readMatrix(data: Request) {
    if (data.xml !== undefined) {
        const root = parseXml(data.xml).root;
        const matrix = data.format === 'compact'
            ? DSICovarianceMatrix.tryParseXmlList(root) : DSICovarianceMatrix.tryParse(root);
        if (!matrix) throw Error('Invalid covariance XML');
        return matrix;
    }
    return data.covariance && new DSICovarianceMatrix(data.covariance.map((column, i) =>
        column.map((value, j) => ({ value, unit: data.units?.[i]?.[j] ?? '\\one' }))));
}

export function gum(input: string) {
    const data = JSON.parse(input) as Request;
    try {
        const matrix = readMatrix(data);
        const model = matrix ? DCCGum.fromCovariance(matrix)
            : DCCGum.fromCorrelations(data.uncertainties ?? [], data.correlations ?? []);
        if (data.budget) {
            const c = data.jacobian[0];
            if (!c || data.jacobian.length !== 1) throw Error('Expected one budget output');
            const b = data.budget.degrees
                ? model.budgetForProbability(c, data.budget.degrees, data.budget.probability)
                : model.budget(c, data.k);
            const df = (x: typeof b.result.variance | 'INF') => x === 'INF' ? x : formatDecimal(x);
            const budget = {
                variance: formatDecimal(b.result.variance),
                standard: formatDecimal(b.result.standardUncertainty),
                expanded: formatDecimal(b.result.expandedUncertainty),
                k: formatDecimal(b.result.coverageFactor),
                coverage: b.coverage ? {
                    probability: formatDecimal(b.coverage.probability),
                    degrees: b.coverage.degreesOfFreedom.map(df),
                    effective: df(b.coverage.effectiveDegreesOfFreedom),
                    table: df(b.coverage.tableDegreesOfFreedom),
                } : null,
                inputs: b.inputs.map(x => ({
                    sensitivity: formatDecimal(x.sensitivity), standard: formatDecimal(x.standardUncertainty),
                    signed: formatDecimal(x.signedContribution), diagonal: formatDecimal(x.diagonalVariance),
                    allocated: formatDecimal(x.allocatedVariance), fraction: x.fraction ? formatDecimal(x.fraction) : null,
                })),
                pairs: b.pairs.map(x => ({
                    first: x.first, second: x.second, covariance: formatDecimal(x.covariance),
                    correlation: formatDecimal(x.correlation), cross: formatDecimal(x.crossTerm),
                })),
            };
            return matrix && data.format && !data.xml
                ? { budget, xml: serializeXml(data.format === 'compact' ? matrix.toXmlList() : matrix.toXml()) }
                : { budget };
        }
        const joint = model.propagateMany(data.jacobian, data.k);
        const result = {
            covariance: joint.covariance.map(row => row.map(formatDecimal)),
            outputs: data.jacobian.map((row, i) => {
                const scalar = model.propagate(row, data.k);
                const output = joint.outputs[i];
                if (!output) throw Error('Missing GUM output');
                return {
                    variance: formatDecimal(scalar.variance),
                    standard: formatDecimal(scalar.standardUncertainty),
                    expanded: formatDecimal(scalar.expandedUncertainty),
                    jointStandard: formatDecimal(output.standardUncertainty),
                    jointExpanded: formatDecimal(output.expandedUncertainty),
                    k: formatDecimal(output.coverageFactor),
                };
            }),
        };
        return matrix && data.format && !data.xml
            ? { ...result, xml: serializeXml(data.format === 'compact' ? matrix.toXmlList() : matrix.toXml()) }
            : result;
    } catch (error) {
        if (isMetrologyInputError(error) || (error instanceof DSIError && error.code === 'ERR_DSI_UNCERTAINTY_INVALID')) {
            return { rejected: true };
        }
        throw error;
    }
}
