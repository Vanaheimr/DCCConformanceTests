"""Browser measurements must retain the shared conformance oracles."""
import base64
import unittest
from unittest.mock import patch

from tools import benchmarks as native, browser_benchmarks as browser


def result(data=b"x"):
    return dict(output=base64.b64encode(data), durationsNs=[8_000_000, 16_000_000],
                version="1.2", wasmStartBytes=65536, wasmEndBytes=131072)


MEMORY = [dict(processes=3, rssBytes=1234), dict(processes=2, rssBytes=1200)]


class BrowserBenchmarks(unittest.TestCase):
    def test_batch_times_and_tree_memory(self):
        row = browser.summarize(result(), MEMORY, 2, 8, b"x", "DCC.RS")
        self.assertEqual(row["samplesNs"], [1_000_000, 2_000_000])
        self.assertEqual(row["medianNs"], 1_500_000)
        self.assertEqual(row["p95Ns"], 2_000_000)
        self.assertAlmostEqual(row["documentsPerSecond"], 2000 / 3)
        self.assertEqual(row["wasmEndBytes"], 131072)
        self.assertEqual(row["endRssBytes"], 1200)
        self.assertNotIn("peakRssBytes", row)
        self.assertNotIn("wasmEndBytes", browser.summarize(result(), MEMORY, 2, 8, b"x", "DCC.TS"))

    def test_incomplete_or_unreliable_results(self):
        for bad in [dict(output="eQ=="), dict(version=""), dict(wasmEndBytes=1),
                    dict(durationsNs=[0, 3]), dict(durationsNs=[True, 4]), dict(durationsNs=[10])]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                browser.summarize(result() | bad, MEMORY, 2, 8, b"x", "DCC.RS")
        with self.assertRaises(ValueError):
            browser.summarize(result(), [MEMORY[0], dict(processes=0, rssBytes=0)], 2, 8, b"x", "DCC.TS")

    def test_both_libraries_all_engines_and_workloads(self):
        sources = {c: native.fixture(c) for c in native.EXTENDED}
        by_input = {source: (canonical, binary) for xml, canonical, binary in sources.values()
                    for source in (xml, binary)}
        seen = set()

        def run(command, request, **kwargs):
            self.assertIs(kwargs["read_memory"], browser.browser_memory)
            source = base64.b64decode(request["input"])
            canonical, binary = by_input[source]
            op = request["operation"]
            self.assertEqual(source == binary, op.startswith("mcbor-"))
            seen.add((request["engine"], request["peer"], op, source))
            return result(canonical if op.endswith("-xml") else binary), MEMORY

        with patch.object(native, "measure", run):
            rows = list(browser.benchmark(native.EXTENDED, browser.OPERATIONS, browser.ENGINES, 1, 2))
        self.assertEqual(len(seen), 120)
        report = dict(cases=native.EXTENDED, operations=browser.OPERATIONS, engines=browser.ENGINES,
                      warmup=1, samples=2, rows=rows)
        self.assertIn("mcbor → xml → mcbor", browser.markdown(report))
        with self.assertRaises(KeyError):
            browser.markdown(report | dict(rows=rows[1:]))
        with self.assertRaises(ValueError):
            browser.markdown(report | dict(rows=rows + rows[:1]))
        rows[0]["browserVersion"] = "2"
        with self.assertRaises(ValueError):
            browser.markdown(report)
