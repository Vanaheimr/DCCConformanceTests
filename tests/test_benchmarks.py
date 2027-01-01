"""Independent workload, measurement and report checks. No machine speed thresholds."""
import base64
import unittest
from decimal import Decimal
from unittest.mock import patch

import cbor2
from lxml import etree as ET

from tools import benchmarks as bench


class BenchmarkTests(unittest.TestCase):
    def test_long_series_preserves_count_values_and_scale(self):
        xml, canonical, binary = bench.fixture("series-3000")
        expected = [f"{i // 100}.{i % 100:02d}" for i in range(3000)]
        for document in (xml, canonical):
            values = ET.fromstring(document).find(".//{*}valueXMLList").text.split()
            self.assertEqual(values, expected)
        group, = cbor2.loads(binary)["measurementResults"]["measurementResults"]
        item, = group["results"][0]["data"]["items"]
        values = item["quantity"]["value"]["values"]
        self.assertEqual(list(values), list(map(Decimal, expected)))
        self.assertTrue(all(v.as_tuple().exponent == -2 for v in values))

    def test_attachment_has_identical_octets_in_all_formats(self):
        xml, canonical, binary = bench.fixture("attachment-256k")
        expected = bytes(range(256)) * 1024
        for document in (xml, canonical):
            text = ET.fromstring(document).find(".//{*}dataBase64").text
            self.assertEqual(base64.b64decode(text, validate=True), expected)
        group, = cbor2.loads(binary)["measurementResults"]["measurementResults"]
        item, = group["results"][0]["data"]["items"]
        self.assertEqual(item["byteData"]["data"], expected)
        for data in (b"nothing", b"xx"):
            with self.assertRaises(ValueError):
                bench.replace_once(data, b"x", b"y")

    def test_linux_rss_units(self):
        self.assertEqual(bench.linux_memory("Name:\tworker\nVmHWM:  30 kB\nVmRSS:  23 kB\n"), (23552, 30720))
        with self.assertRaises(ValueError):
            bench.linux_memory("VmRSS: 12 MB\nVmHWM: 25 MB")

    def test_samples_and_peak_are_aggregated_without_speed_limits(self):
        result = dict(output="eA==", samplesNs=list(range(20, 0, -1)))
        row = bench.summarize(result, [(100, 130), (90, 150)], 20, b"x")
        self.assertEqual(row["medianNs"], 10.5)
        self.assertEqual(row["p95Ns"], 19)
        self.assertAlmostEqual(row["documentsPerSecond"], 20e9 / 210)
        self.assertEqual(row["peakGrowthBytes"], 20)
        self.assertEqual(row["peakRssBytes"], 150)

    def test_reject_incomplete_or_incorrect_run(self):
        good = dict(output="eA==", samplesNs=[5000])
        memory = [(1, 2), (2, 3)]
        for bad in ([], [0], [-1], [True], [2.5], [5000, 5000]):
            with self.assertRaises(ValueError):
                bench.summarize(dict(good, samplesNs=bad), memory, 1, b"x")
        with self.assertRaises(ValueError):
            bench.summarize(good, memory, 1, b"wrong")
        with self.assertRaises(ValueError):
            bench.summarize(good, [(1, 3), (2, 2)], 1, b"x")

    def test_matrix_checks_every_conversion_against_the_frozen_target(self):
        source, canonical, binary = bench.fixture("voltage")
        seen = set()

        def run(command, request):
            op = request["operation"]
            self.assertEqual(base64.b64decode(request["input"]), source if op.startswith("xml-") else binary)
            target = canonical if op.endswith("-xml") else binary
            seen.add((tuple(command), op))
            return dict(output=base64.b64encode(target), samplesNs=[5000]), [(1, 2), (2, 3)]

        with patch.object(bench, "measure", run):
            rows = list(bench.benchmark(["voltage"], bench.OPERATIONS, 2, 1))
        self.assertEqual(len(seen), 12)
        report = dict(cases=["voltage"], operations=bench.OPERATIONS, warmup=2, samples=1, rows=rows)
        output = bench.markdown(report)
        for name in ("DCC.NET", "DCC.TS", "DCC.RS"):
            self.assertIn(name, output)
        with self.assertRaises(ValueError):
            bench.markdown(dict(report, rows=rows + rows[:1]))
        with self.assertRaises(KeyError):
            bench.markdown(dict(report, rows=rows[1:]))
