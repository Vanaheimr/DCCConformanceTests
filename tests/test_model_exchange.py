"""Independent checks for hidden columns, calibrated readings and browser transfers."""
from copy import deepcopy
import unittest

from lxml import etree as ET

from suite.metrology.domain_checks import calibration_table_matches, matrix_matches
from suite.metrology.wasm_checks import verify_models
from vectors import SI, calibration, gum_budget


class ModelExchangeTests(unittest.TestCase):
    def test_inactive_knot_cannot_be_lost(self):
        source = ["1 V", "2000 mV", "3 V"]
        root = ET.fromstring(r"""<realListXMLList xmlns="https://ptb.de/si">
            <valueXMLList>1 2000 3</valueXMLList>
            <unitXMLList>\volt \milli\volt \volt</unitXMLList>
        </realListXMLList>""")
        self.assertTrue(calibration_table_matches(root, "compact", source))
        root.find(SI + "valueXMLList").text = "1 2000 4"
        self.assertFalse(calibration_table_matches(root, "compact", source))

    def test_column_order_and_units_are_significant(self):
        # The schema accepts both unit spellings. Only the original coordinates are correct.
        class Schema:
            def validate_tree(self, _):
                return type("Verdict", (), {"is_valid": True})()

        spec = dict(covariance=[["1", "0"], ["0", "2"]])
        matrix = ET.fromstring(r"""<covarianceMatrixXMLList xmlns="https://ptb.de/si">
          <columnXMLList><covarianceXMLList><valueXMLList>1 0</valueXMLList>
            <unitXMLList>\one</unitXMLList></covarianceXMLList></columnXMLList>
          <columnXMLList><covarianceXMLList><valueXMLList>0 2</valueXMLList>
            <unitXMLList>\one</unitXMLList></covarianceXMLList></columnXMLList>
        </covarianceMatrixXMLList>""")
        self.assertTrue(matrix_matches(matrix, "compact", spec, Schema()))
        for field, text in (("unitXMLList", r"\volt"), ("valueXMLList", "0 1")):
            copy = deepcopy(matrix)
            copy.find(".//" + SI + field).text = text
            self.assertFalse(matrix_matches(copy, "compact", spec, Schema()))

    def test_all_directions_and_corrected_cbor_are_required(self):
        for group, source, name in (("gum", gum_budget, "budget-negative-share"),
                                    ("calibration", calibration, "midpoint")):
            case = next(row[1:] for row in source.vectors() if row[0] == name)
            expected = case[1]
            wire = deepcopy(expected)
            if group == "calibration":
                wire["received"] = expected["corrected"]
            exchange = {direction + "/" + fmt: deepcopy(wire) for direction in ("Wasm->TS", "TS->Wasm", "NET->Wasm")
                        for fmt in ("compact", "structured")}
            record = dict(result=expected, peer=expected, exchange=exchange)

            def verify():
                return verify_models(group, {name: record}, {name: case})

            self.assertEqual(verify()["errors"], [])
            self.assertEqual(verify()["exchanges"], 6)
            if group == "calibration":
                exchange["Wasm->TS/compact"]["received"]["value"] = "0"
            else:
                exchange["Wasm->TS/compact"]["budget"]["inputs"][0]["fraction"] = "0"
            self.assertEqual(len(verify()["errors"]), 1)
            del exchange["TS->Wasm/structured"]
            self.assertEqual(len(verify()["errors"]), 2)
