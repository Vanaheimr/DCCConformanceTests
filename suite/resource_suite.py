"""Inclusive document and work budgets, independently measured before any reader runs."""
import json
from pathlib import Path
from xml.parsers import expat

import cbor2
from lxml import etree as ET

from suite.crypto.signatures import LIBRARY, NET, RUST
from vectors.schematron import scalar


def xml_cost(text):
    # Expat without namespace processing includes xmlns declarations in the attribute count.
    depth = elements = deepest = attributes = 0

    def start(_, attrs):
        nonlocal depth, elements, deepest, attributes
        depth += 1
        elements += 1
        deepest = max(deepest, depth)
        attributes = max(attributes, len(attrs))

    def end(_):
        nonlocal depth
        depth -= 1

    parser = expat.ParserCreate()
    parser.StartElementHandler, parser.EndElementHandler = start, end
    parser.Parse(text, True)
    return dict(maxInputLength=len(text.encode("utf-16-le")) // 2, maxXmlDepth=deepest,
                maxElements=elements, maxAttributesPerElement=attributes)


def cbor_cost(data):
    # Count the actual wire items, including semantic tags and map keys.
    counts = dict(maxInputBytes=len(data), maxCborDepth=0, maxItems=0, maxArrayItems=0,
                  maxStringBytes=0, maxMapPairs=0)

    def visit(pos, depth):
        counts["maxItems"] += 1
        counts["maxCborDepth"] = max(counts["maxCborDepth"], depth)
        major, info = divmod(data[pos], 32)
        pos += 1
        if info > 27:
            raise ValueError("Expected definite-length CBOR")
        width = 0 if info < 24 else 1 << (info - 24)
        size = info if not width else int.from_bytes(data[pos:pos + width], "big")
        pos += width
        if major in (2, 3):
            counts["maxStringBytes"] = max(counts["maxStringBytes"], size)
            return pos + size
        if major in (4, 5):
            field = "maxMapPairs" if major == 5 else "maxArrayItems"
            counts[field] = max(counts[field], size)
            for _ in range(size * (2 if major == 5 else 1)):
                pos = visit(pos, depth + 1)
        if major == 6:
            return visit(pos, depth + 1)
        return pos

    if visit(0, 0) != len(data):
        raise ValueError("Expected exactly one CBOR item")
    return counts


def scenarios(run):
    cases = {}

    def add(name, op, category=None, calls=0, **params):
        request = dict(op=op, **params)
        expected = dict(status=f"ERR_{category}_LIMIT_EXCEEDED" if category else "ok", calls=calls)
        if name in cases:
            raise ValueError(name)
        cases[name] = dict(request=request, expected=expected)

    def boundary(name, op, field, cost, category, calls=0, rejected_calls=0, **params):
        if cost < 1:
            raise ValueError(f"No {field} in fixture {name}")
        for offset, label in ((-1, "short"), (0, "exact"), (1, "spare")):
            add(f"{name}/{field}/{label}", op, category if offset < 0 else None,
                rejected_calls if offset < 0 else calls, **params, **{field: cost + offset})

    source = ET.tostring(scalar("800.00"), encoding="unicode")
    # UTF-8 bytes and UTF-16 code units differ. Count raw whitespace before normalization.
    text = source.replace(">", ">\r\n<!-- µ ⚖ 🧪 -->", 1)
    for field, cost in xml_cost(text).items():
        for op in ("xml", "autoXml"):
            boundary(op, op, field, cost, "XML", data=text)
    boundary("autoXml", "autoXml", "maxInputBytes", len(text.encode()), "MCBOR", data=text)

    for n in (4095, 4096, 4097):
        dated = source.replace("2024-02-29", "1" * n + "-01-01")
        add(f"schematron/year/{n}", "profile", "METROLOGY" if n > 4096 else None, data=dated)
    for n in (127, 128, 129):
        nested = "<x>" * (n - 1) + "</x>" * (n - 1)
        attrs = "".join(f' a{i}="v"' for i in range(n))
        for field, fragment in (("depth", nested), ("attributes", f"<x{attrs}/>")):
            data = source.replace("</dcc:digitalCalibrationCertificate>", fragment + "</dcc:digitalCalibrationCertificate>")
            add(f"schematron/{field}/{n}", "profile", "XML" if n > 128 else None, data=data)
    for writer in (NET, LIBRARY, RUST):
        encoded = run(writer, {"dcc": source}, "--mcbor-dcc-encode")["dcc"]["hex"]
        costs = cbor_cost(bytes.fromhex(encoded))
        for field, cost in costs.items():
            for op in ("binary", "auto"):
                boundary(f"{writer}/{op}", op, field, cost, "MCBOR", data=encoded)

        for fmt, flag, field in (("verifyXml", "--sign", "xml"), ("verifyCose", "--mcbor-sign", "hex")):
            signed = run(writer, {"first:p256": source}, flag)["first:p256"]
            data = signed[field]
            prefix = f"{writer}/{fmt}"
            boundary(prefix, fmt, "maxSignatures", 1, "SIGNATURE", data=data)
            boundary(prefix, fmt, "maxKeyAttempts", 1, "SIGNATURE", data=data)
            cosigner = {NET: LIBRARY, LIBRARY: RUST, RUST: NET}[writer]
            append = "append:p256+p256"
            dual = run(cosigner, {append: data}, flag)[append][field]
            for budget in ("maxSignatures", "maxKeyAttempts"):
                boundary(f"{prefix}/cosigned/{cosigner}", fmt, budget, 2, "SIGNATURE", data=dual)
            if fmt == "verifyXml":
                # Preserve the exact XMLDSig block. A synthetic Object-only
                # fragment is not a schema-valid positive control.
                start = data.index("<Signature ")
                block = data[start:data.index("</Signature>", start) + len("</Signature>")]
                for key, size in xml_cost(data).items():
                    boundary(prefix, fmt, key, size, "XML", data=data)
            else:
                body, extra, payload, slots = cbor2.loads(bytes.fromhex(data)).value
                boundary(prefix, fmt, "maxInputBytes", len(data) // 2, "MCBOR", data=data)
                for op in (fmt, "auto"):
                    boundary(f"{prefix}/nested/{op}", op, "maxMapPairs", cbor_cost(payload)["maxMapPairs"],
                             "MCBOR", data=data)
                    boundary(f"{prefix}/nested/{op}", op, "maxSignatures", 1, "SIGNATURE", data=data)
                # A protected byte string has its own decoder budget. Exceed the
                # largest array in the envelope or payload only in the signer header.
                width = max(costs["maxArrayItems"], 4) + 1
                header = cbor2.dumps({1: -7, 42: [0] * width}, canonical=True)
                modified = cbor2.dumps(cbor2.CBORTag(98, [body, extra, payload, [[header, {}, b""]]]), canonical=True)
                boundary(f"{prefix}/header", "auto", "maxArrayItems", width, "MCBOR", data=modified.hex())

                for n in (31, 32, 33):
                    envelope = cbor2.dumps(cbor2.CBORTag(98, [body, extra, payload, list(slots) * n]), canonical=True)
                    add(f"{prefix}/slots/{n}", "auto", "SIGNATURE" if n > 32 else None, data=envelope.hex())
                add(f"{prefix}/header/verify", fmt, "MCBOR", data=modified.hex(), maxArrayItems=width - 1)

        root = dict(cbor2.loads(bytes.fromhex(encoded)))
        root["xmlSignatures"] = [block]
        nested = cbor2.dumps(cbor2.CBORTag(55799, root), canonical=True).hex()
        for op in ("binary", "auto"):
            for key, size in xml_cost(block).items():
                boundary(f"{writer}/embedded/{op}", op, key, size, "XML", data=nested)
            boundary(f"{writer}/embedded/{op}", op, "maxSignatures", 1, "SIGNATURE", data=nested)

    for op, width in (("fixed", 1), ("joint", 3)):
        boundary(op, op, "maxTrials", 100, "METROLOGY", calls=100)
        boundary(op, op, "maxValues", width * 100, "METROLOGY", calls=100, rejected_calls=int(width > 1))
    for op, size in (("samples", 3), ("pairs", 6)):
        boundary(op, op, "maxTrials", 3, "METROLOGY")
        boundary(op, op, "maxValues", size, "METROLOGY")
    for op in ("gum", "jacobian"):
        for n in (63, 64, 65):
            add(f"{op}/{n}", op, "METROLOGY" if n > 64 else None, size=n)
    for op, params in (("adaptive", dict(maxTrials=19999)), ("jointAdaptive", dict(maxTrials=109999)),
                       ("jointAdaptive", dict(maxValues=329999)), ("fixed", dict(maxTrials=-1)),
                       ("fixed", dict(size=1_000_001)), ("joint", dict(size=666_667))):
        add(f"{op}/{next(iter(params))}/reserve", op, "METROLOGY",
            int("maxValues" in params or (op == "joint" and "size" in params)), **params)
    return cases


def exercise(run, check, export):
    cases = scenarios(run)
    requests = {name: json.dumps(case["request"]) for name, case in cases.items()}
    for reader in (NET, LIBRARY, RUST):
        results = run(reader, requests, "--resources")
        for name, case in cases.items():
            actual = results[name]
            expected = case["expected"]
            check(f"resources/{name}/{reader}", actual == expected and type(actual.get("calls")) is int,
                  f"expected {expected}, got {actual}")
    if export:
        Path("results/resources.json").write_text(json.dumps(cases), encoding="utf8")
    return len(cases)
