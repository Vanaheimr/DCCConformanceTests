import {
    DCCConformity, DCCGum, DCCSchematron, DCCMcborSignature, DCCMonteCarlo, DCCXmlSignature, DigitalCalibrationCertificate as Certificate,
} from '../libs/DCC.TS/dist/index.js';
import { DCCKey } from '../libs/DCC.TS/dist/crypto.js';

/** @param {{op:string, data?:string, size?:number, maxTrials?:number, maxValues?:number,
 *  maxInputLength?:number, maxXmlDepth?:number, maxElements?:number, maxAttributesPerElement?:number,
 *  maxInputBytes?:number, maxCborDepth?:number, maxItems?:number, maxStringBytes?:number,
 *  maxMapPairs?:number, maxArrayItems?:number, maxSignatures?:number, maxKeyAttempts?:number}} request */
export async function resources(request) {
    const { op, data = '', size = 100 } = request;
    const xmlLimits = { maxDepth: request.maxXmlDepth, maxInputLength: request.maxInputLength,
        maxAttributesPerElement: request.maxAttributesPerElement, maxElements: request.maxElements };
    const limits = Object.fromEntries(Object.entries({ maxDepth: request.maxCborDepth, maxItems: request.maxItems,
        maxStringBytes: request.maxStringBytes, maxArrayItems: request.maxArrayItems,
        maxMapPairs: request.maxMapPairs }).filter(([, value]) => value !== undefined));
    const binary = { xmlLimits, limits, maxInputBytes: request.maxInputBytes, maxSignatures: request.maxSignatures };
    const bytes = () => Uint8Array.from(data.match(/../g) ?? [], h => parseInt(h, 16));
    let calls = 0;
    const scalar = () => ++calls;
    const vector = () => [++calls, calls * calls, calls % 3];
    const work = { maxTrials: request.maxTrials, maxValues: request.maxValues };
    const fixed = { trials: size, seed: 42n, limits: work };
    const rule = new DCCConformity({ upper: 1 });
    let status = 'ok';
    try {
        switch (op) {
            case 'profile': DCCSchematron.validate(data); break;
            case 'xml': Certificate.parse(data, { limits: xmlLimits }); break;
            case 'autoXml': Certificate.parseAuto(new TextEncoder().encode(data), binary); break;
            case 'binary': Certificate.fromMcborBytes(bytes(), binary); break;
            case 'auto': Certificate.parseAuto(bytes(), binary); break;
            case 'verifyXml':
            case 'verifyCose': {
                const options = { ...binary, validateSchema: false, maxKeyAttempts: request.maxKeyAttempts,
                    importEmbeddedKey: DCCKey.importSubjectPublicKeyInfo };
                const result = op === 'verifyXml' ? await DCCXmlSignature.verify(data, options)
                    : await DCCMcborSignature.verify(bytes(), options);
                if (result.accepted || result.authenticated) throw Error('Unexpected trust');
                if (!result.allValid) status = result.integrity === 'notChecked' ? result.errorCodes[0] ?? 'unchecked' : 'invalid';
                break;
            }
            case 'fixed': DCCMonteCarlo.propagate(scalar, fixed); break;
            case 'joint': DCCMonteCarlo.propagateMany(vector, fixed); break;
            case 'adaptive': DCCMonteCarlo.adaptive(scalar, { ...fixed, maxBatches: 2 }); break;
            case 'jointAdaptive': DCCMonteCarlo.adaptiveMany(vector, { ...fixed, maxBatches: 11 }); break;
            case 'samples': rule.assessSamples(0, [0, 1, 2].values(), work); break;
            case 'pairs': rule.globalSamples([[0, 0], [1, 2], [2, 1]], work); break;
            case 'gum': DCCGum.fromCorrelations(Array(size).fill(1), Array.from({ length: size },
                (_, i) => Array.from({ length: size }, (_, j) => Number(i === j)))); break;
            case 'jacobian': DCCGum.fromCorrelations([1], [[1]]).propagateMany(Array(size).fill([1])); break;
            default: throw Error('Unknown resource test');
        }
    } catch (error) {
        if (!(error instanceof Error && 'code' in error)) throw error;
        status = String(error.code);
    }
    return { status, calls };
}
