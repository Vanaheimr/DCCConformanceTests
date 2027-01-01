"""Sign a stratified sample with ephemeral keys and assess the original wire in all three implementations."""
import json

import cbor2
from lxml import etree as ET

from suite.crypto.signatures import DS, LIBRARY, NET, RUST
from suite.crypto.verification_suite import ALL
from vectors.schematron import find
from suite.schema.xsd_paths import snapshot


MODELS = (NET, LIBRARY, RUST)


def selected(index):
    # Cover all ten measurement families once per block of eighty cases.
    return index >= 100 and (index - 100) // 10 % 8 == index % 10 % 8


def variants(fmt, data, doc, wire, xsd):
    """Change one identifier byte in the signed data without serializing the envelope."""
    identifier = find(doc, "uniqueIdentifier").text
    if not identifier or not identifier.startswith("DCC-"):
        raise ValueError("Missing generated identifier")
    marker = identifier.encode()
    changed = b"X" + marker[1:]
    if fmt == "xml":
        tree = ET.fromstring(data.encode())
        signatures = tree.findall(DS + "Signature")
        if len(signatures) != 1 or not xsd.validate_tree(tree).is_valid:
            raise ValueError("Expected one XSD-valid XML signature")
        tree.remove(signatures[0])
        if snapshot(tree) != snapshot(doc):
            raise ValueError("Signed XML differs from the original measurement")
        raw = data.encode()
        if raw.count(marker) != 1:
            raise ValueError("Missing or ambiguous XML identifier")
        altered = raw.replace(marker, changed)
        if not xsd.validate_tree(ET.fromstring(altered)).is_valid:
            raise ValueError("XML integrity control must stay XSD-valid")
        return {"changed-payload": altered.decode()}

    raw = bytes.fromhex(data)
    envelope = cbor2.loads(raw)
    if envelope.tag != 98 or len(envelope.value[3]) != 1:
        raise ValueError("Expected one COSE_Sign signature")
    payload = envelope.value[2]
    if payload.hex() != wire or marker not in payload or raw.count(marker) != 1:
        raise ValueError("Missing identifier or different signed mCBOR-DCC payload")
    if not raw.endswith(envelope.value[3][0][2]):
        raise ValueError("Expected signature at end of COSE_Sign")
    return {"changed-payload": raw.replace(marker, changed).hex(),
            "changed-signature": (raw[:-1] + bytes([raw[-1] ^ 1])).hex()}


def controls(fmt, row, doc, wire, xsd):
    """Build identical source-checked scenarios for native and browser writers."""
    data = row["xml" if fmt == "xml" else "hex"]
    [public] = row["keys"]
    if not public:
        raise ValueError("Missing signing key")
    edits = variants(fmt, data, doc, wire, xsd)
    cases = {}
    for scenario, value in {"trusted": data, "embedded": data, **edits}.items():
        trusted = scenario == "trusted"
        intact = scenario in ("trusted", "embedded")
        request = dict(format=fmt, data=value, keys=None if scenario == "embedded" else [public],
                       schema=True, schematron=False, policy=ALL, aad="")
        expected = dict(integrity="valid" if intact else "invalid", authenticated=trusted,
                        keyTrust="trusted" if trusted else "untrusted" if intact else "notEstablished",
                        schema="valid")
        cases[scenario] = dict(request=request, expected=expected)
    return cases


def exercise(run, xsd, docs, encoded, outcomes, *, only=None, errors=None):
    cases = {}
    if not docs:
        return cases
    for writer in MODELS:
        for fmt, flag in (("xml", "--sign"), ("cose", "--mcbor-sign")):
            path = f"signed/{writer}/{fmt}"
            if only and not only.startswith(path + "/"):
                continue
            prefix = "raw:p256#" if fmt == "xml" else "p256#"
            inputs = {prefix + k: ET.tostring(doc, encoding="unicode") for k, doc in docs.items()}
            rows = run(writer, inputs, flag)
            for key, doc in docs.items():
                row = rows[prefix + key]
                try:
                    scenarios = controls(fmt, row, doc, encoded[key].get("hex"), xsd)
                except (KeyError, ValueError, TypeError, IndexError, AttributeError, ET.XMLSyntaxError,
                        cbor2.CBORDecodeError) as error:
                    if errors is not None:
                        errors[key, path + "/source"] = str(row.get("error") or error)
                    outcomes[key][path + "/source"] = False
                    continue
                outcomes[key][path + "/source"] = True
                for scenario, case in scenarios.items():
                    if not only or only.startswith(f"{path}/{scenario}/"):
                        cases[f"{key}/{path}/{scenario}"] = case

    assess(run, cases, outcomes, only)
    return cases


def assess(run, cases, outcomes, only=None):
    """Replay original signed bytes with each native reader, including the writer."""
    requests = {k: json.dumps(v["request"]) for k, v in cases.items()}
    for reader in MODELS:
        if not requests or (only and only.split("/")[-2] != reader):
            continue
        for label, result in run(reader, requests, "--assessment").items():
            key, path = label.split("/", 1)
            for field, value in cases[label]["expected"].items():
                actual = result.get(field)
                outcomes[key][f"{path}/{reader}/{field}"] = type(actual) is type(value) and actual == value
