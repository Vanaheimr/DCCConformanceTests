"""Regression checks for the D-SI oracle, independent of both implementations."""
from copy import deepcopy
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from build import build_runner
from suite.schema.uncertainty_suite import fixtures, invalid_lengths, projection
from vectors import SI


class UncertaintyCases(TestCase):
    def test_restore_uses_the_source_project(self):
        with patch("build.subprocess.run") as run:
            build_runner()
        args = run.call_args.args[0]
        self.assertIn("build", args)
        project, = [arg.split("=", 1)[1] for arg in args if arg.startswith("-p:MetrologicalCBORProject=")]
        self.assertTrue(Path(project).is_absolute())
        self.assertEqual(Path(project).name, "MetrologicalCBOR.csproj")

    def test_required_regressions_and_unique_ids(self):
        docs = list(fixtures())
        invalid = list(invalid_lengths())
        self.assertEqual(len(dict(docs + invalid)), len(docs) + len(invalid))
        self.assertTrue({"legacy-scalar", "legacy-interval-scalar", "legacy-list", "legacy-interval-list",
                         "standard-params", "expanded-params", "interval-params", "interval-shared"} <= dict(docs).keys())
        self.assertEqual(len(invalid), 12)

    def test_equal_writers_can_both_lose_a_whole_choice(self):
        docs = dict(fixtures())
        expanded = docs["legacy-list"]
        interval = docs["legacy-interval-list"]
        self.assertNotEqual(projection(expanded), projection(interval))
        for doc, name in ((expanded, "expandedUncXMLList"), (interval, "coverageIntervalXMLList")):
            before = projection(doc)
            node = doc.find(".//" + SI + name)
            node.getparent().remove(node)
            self.assertNotEqual(before, projection(doc))
        self.assertEqual(projection(expanded), projection(interval))

    def test_shared_column_expansion_preserves_order_scale_and_optional_values(self):
        doc = dict(fixtures())["interval-mixed"]
        expected = projection(doc)
        doc.find(".//" + SI + "valueStandardMUXMLList").text = "0.100 0.100 0.100"
        self.assertEqual(projection(doc), expected)
        for field, altered in (("valueStandardMU", "0.1"), ("distrParameter1", "0.03 0.020 0.01"),
                               ("distrParameter2", None), ("degreesOfFreedom", None), ("unit", r"\ampere")):
            with self.subTest(field=field):
                changed = deepcopy(doc)
                node = changed.find(".//" + SI + field + "XMLList")
                if altered is None:
                    node.getparent().remove(node)
                else:
                    node.text = altered
                self.assertNotEqual(projection(changed), expected)
