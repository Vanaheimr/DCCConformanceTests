// The same public APIs issue and verify complete certificates in Node and browsers.
import {
    DCCConformity, DCCDecisionRule, DCCSchematron, DigitalCalibrationCertificate, DCCSchema,
    type DCCConformityLimits, type DCCDecisionMode,
} from '../libs/DCC.TS/dist/index.js';

interface Request {
    tolerance: DCCConformityLimits;
    acceptance?: DCCConformityLimits;
    guard?: string;
    multiplier?: string;
    unit: string;
    mode: DCCDecisionMode;
    xml: string;
    hex?: string;
    capture?: boolean;
}

export function decision(input: string) {
    const d = JSON.parse(input) as Request;
    if (!d.hex && !DCCSchema.validate(d.xml).isValid) {
        return { rejected: true, errors: DCCSchematron.validate(d.xml).findings.filter(f => f.role === 'error').map(f => f.id) };
    }
    const source = d.hex ? DigitalCalibrationCertificate.parseAuto(Uint8Array.from(d.hex.match(/../g)!, x => parseInt(x, 16)))
                         : DigitalCalibrationCertificate.parse(d.xml);
    const quantities = source.measurementResults.measurementResults.flatMap(group => group.results)
        .flatMap(result => result.data.items).map(item => {
            if (item.kind !== 'quantity') throw Error('Expected quantity');
            return item.quantity;
        });
    try {
        const limits = d.guard === undefined ? new DCCConformity(d.tolerance, d.acceptance)
                                             : DCCConformity.guarded(d.tolerance, d.guard);
        const rule = new DCCDecisionRule(limits, d.unit, d.mode, d.multiplier);
        const statement = d.capture ? rule.createStatement(quantities) : source.administrativeData.statements?.[0];
        if (!statement) throw Error('Missing statement');
        const cert = d.capture ? new DigitalCalibrationCertificate({
            ...source, administrativeData: { ...source.administrativeData, statements: [statement] },
        }) : source;
        const xml = cert.toCanonicalXmlString();
        const semantic = DCCSchematron.validate(d.capture || d.hex ? xml : d.xml);
        return {
            statuses: statement.conformityXMLList ?? [statement.conformity],
            convention: statement.convention,
            consistent: rule.matches(statement, quantities),
            valid: DCCSchema.validate(xml).isValid,
            errors: semantic.findings.filter(f => f.role === 'error').map(f => f.id),
            ...(d.capture ? { xml, hex: Array.from(cert.toMcborBytes(), b => b.toString(16).padStart(2, '0')).join('') } : {}),
        };
    } catch (error) {
        if (error instanceof RangeError) return { rejected: true };
        throw error;
    }
}
