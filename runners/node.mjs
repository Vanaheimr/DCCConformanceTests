import { readFileSync } from 'node:fs';
import { DCCSchema, DigitalCalibrationCertificate } from '../libs/DCC.TS/dist/index.js';
import { DCCDocument } from '../libs/dcc-js/lib/index.js';

const inputs = JSON.parse(readFileSync(0, 'utf8'));
const outputs = {};
for (const [name, xml] of Object.entries(inputs)) {
    if (process.argv[2] === 'dcc-js') {
        // dcc-js is a model/serializer. It makes no XSD validity decision.
        outputs[name] = { xml: DCCDocument.fromXml(xml).toXML() };
    } else {
        const { isValid, errors } = DCCSchema.validate(xml);
        outputs[name] = {
            valid: isValid, errors,
            xml: isValid ? DigitalCalibrationCertificate.parse(xml).toXmlString() : null,
        };
    }
}
process.stdout.write(JSON.stringify(outputs));
