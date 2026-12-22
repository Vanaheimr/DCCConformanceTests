// The same public APIs issue and verify complete certificates in Node and browsers.
import { isMetrologyInputError } from './metrology-errors.mts';
import {
    DCCConformity, DCCDecisionRule, DCCSchematron, DigitalCalibrationCertificate, DCCSchema,
    type DCCConformityLimits, type DCCDecisionMode,
} from '../libs/DCC.TS/dist/index.js';

import { assessJoint, jointRule, type Joint } from './joint-conformity.mts';

interface Request {
    joint?: Joint;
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
    if (d.joint && d.joint.kind !== 'dcc') return assessJoint(d.joint);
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
        const rule = d.joint ? jointRule(d.joint) : new DCCDecisionRule(
            d.guard === undefined ? new DCCConformity(d.tolerance, d.acceptance) : DCCConformity.guarded(d.tolerance, d.guard),
            d.unit, d.mode, d.multiplier);
        const individual = d.joint?.individual.map((t, i) => new DCCDecisionRule(new DCCConformity(t), d.joint!.units[i])) ?? [];
        const statements = d.capture ? [rule.createStatement(quantities), ...individual.map((r, i) =>
            r.createStatement([quantities[i]]))] : source.administrativeData.statements;
        const statement = statements?.[0];
        if (!statements || !statement) throw Error('Missing statement');
        const cert = d.capture ? new DigitalCalibrationCertificate({
            ...source, administrativeData: { ...source.administrativeData, statements },
        }) : source;
        const xml = cert.toCanonicalXmlString();
        const semantic = DCCSchematron.validate(d.capture || d.hex ? xml : d.xml);
        return {
            statuses: statement.conformityXMLList ?? [statement.conformity],
            convention: statement.convention,
            consistent: statements.length === individual.length + 1 && rule.matches(statement, quantities) &&
                individual.every((r, i) => r.matches(statements[i + 1], [quantities[i]])),
            ...(d.joint ? { individual: statements.slice(1).map(s => s.conformity) } : {}),
            valid: DCCSchema.validate(xml).isValid,
            errors: semantic.findings.filter(f => f.role === 'error').map(f => f.id),
            ...(d.capture ? { xml, hex: Array.from(cert.toMcborBytes(), b => b.toString(16).padStart(2, '0')).join('') } : {}),
        };
    } catch (error) {
        if (isMetrologyInputError(error)) return { rejected: true };
        throw error;
    }
}
