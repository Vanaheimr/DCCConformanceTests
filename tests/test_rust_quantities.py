"""Independent checks for D-SI exchange cases, field resolution and coverage."""
from collections import Counter
import unittest

from suite.cli import NET, PTB, Schema, validator
from suite.rust_quantities import dsi_edges, effective_points, invalid, sources
from suite.schema.uncertainty_suite import invalid_lengths
from vectors.measurements import PIDS


class RustQuantityCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.docs = dict(sources(False, 340))
        cls.schema = Schema(PTB, NET)
        cls.xsd = validator()

    def test_inventory_and_seed_replay(self):
        for extended, count in ((False, 139), (True, 229)):
            cases = list(sources(extended, 61))
            self.assertEqual(len(cases), count)
            self.assertEqual(len(dict(cases)), count)
            for key, doc in cases:
                with self.subTest(key=key):
                    self.assertTrue(self.xsd.validate_tree(doc).is_valid)
                    self.assertTrue(list(effective_points(doc)))
        counts = Counter(p[0] for doc in self.docs.values() for p in effective_points(doc))
        self.assertEqual(counts, {"real": 178, "cartesian": 62, "polar": 49, "constant": 22, "interval": 10})
        for seed in (58, 59, 61):
            cases = dict(sources(False, seed))
            self.assertTrue(any(p[2] == "-0.00" for p in effective_points(cases["regression/58/419"])))
            self.assertTrue(any(p[1] == "-0.000" for p in effective_points(cases["regression/59/426"])))

    def test_all_dsi_transitions_are_in_measurement_results(self):
        required = {(state, edge) for state, fields in self.schema.nodes.items()
                    if state.startswith("si:") for edge in fields}
        self.assertEqual(len(required), 320)
        observed = set().union(*(dsi_edges(self.schema, doc) for doc in self.docs.values()))
        self.assertEqual(observed, required)
        # Method parameters are in the retained envelope. Their constants do not count.
        method = dsi_edges(self.schema, self.docs["measurement/method-quantities"])
        self.assertNotIn(("si:constantQuantityType", "si:value"), method)

    def test_distinguish_schema_and_model_rejections(self):
        structural = dict(invalid())
        cardinality = dict(invalid_lengths())
        self.assertEqual((len(structural), len(cardinality)), (46, 12))
        self.assertTrue(structural.keys().isdisjoint(cardinality))
        for key, doc in (structural | cardinality).items():
            with self.subTest(key=key):
                self.assertEqual(self.xsd.validate_tree(doc).is_valid, key in cardinality)

    def test_row_precedence_and_group_scope(self):
        def points(key):
            return list(effective_points(self.docs[key]))

        shared, local = points("measurement/real-local-overrides")
        self.assertEqual(shared[1:8], ["1.200", None, r"\volt", None, "4", *PIDS["QUDT"][:2]])
        self.assertEqual(local[1:8], ["2.3000", None, r"\volt", None, "5", *PIDS["SIDF"][:2]])
        self.assertEqual([p[-2:] for p in points("measurement/complex-local-override")],
                         [["ellipsoidalRegionMU", None], ["rectangularRegionMU", None]])
        self.assertEqual([p[-2:] for p in points("paths/legacy-joint-ellipsoidal")],
                         [[None, "ellipsoidalRegion"]] * 2)
        self.assertEqual([p[-2:] for p in points("paths/shared-expanded")], [["expandedMU", None]] * 2)
        self.assertEqual([p[-2:] for p in points("paths/empty-shared")], [[None, None]] * 2)
        self.assertEqual([p[-2] for p in points("paths/row-spellings")],
                         ["standardMU", "expandedMU", "expandedUnc", "coverageInterval"])
