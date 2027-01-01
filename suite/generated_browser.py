"""Check fresh browser signatures against the original seed and all native readers."""
import json
from pathlib import Path
import sys

from suite.generated_signatures import MODELS, assess, controls, selected
from suite.generated_suite import generate, xml


def exchange(run, xsd, source, issued):
    seed = source["seed"]
    documents = source["cases"]
    expected_ids = {k for k in documents if selected(int(k))}
    if set(issued) != expected_ids:
        raise ValueError("Incomplete browser signing sample")
    cases = {}
    outcomes = {key: {} for key in issued}
    for key, writers in issued.items():
        doc = generate(seed, int(key))
        if xml(doc) != documents[key]["xml"]:
            raise ValueError(f"Stale generated source {seed}/{key}")
        for writer in ("rs", "ts"):
            for fmt in ("xml", "cose"):
                path = f"{key}/signed/browser-{writer}/{fmt}"
                try:
                    rows = controls(fmt, writers[writer][fmt], doc, documents[key]["hex"], xsd)
                except Exception as error:
                    raise ValueError(f"generated/{seed}/{path}: {error}") from error
                for scenario, row in rows.items():
                    cases[f"{path}/{scenario}"] = row
    assess(run, cases, outcomes)
    errors = [f"generated/{seed}/{key}/{name}" for key, fields in outcomes.items()
              for name, ok in fields.items() if not ok]
    return dict(cases=cases, errors=errors, nativeAssessments=len(cases) * len(MODELS))


if __name__ == "__main__":
    from suite.cli import run, validator

    source = json.loads(Path("results/generated.json").read_text(encoding="utf8"))
    result = exchange(run, validator(), source, json.load(sys.stdin.buffer))
    print(json.dumps(result))
