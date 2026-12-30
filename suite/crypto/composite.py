"""RFC 10073 public reference vectors and the DCC.NET atomic XMLDSig profile."""
import base64
import json
from pathlib import Path

from lxml import etree as ET

REGISTRY = json.loads(Path("runners/composite.json").read_text("utf8"))
CORE = ("mldsa44-ecdsa-p256-sha256", "mldsa65-ecdsa-p256-sha512",
        "mldsa65-ecdsa-p384-sha512", "mldsa87-ecdsa-p384-sha512")
DS = "{http://www.w3.org/2000/09/xmldsig#}"
DS11 = "{http://www.w3.org/2009/xmldsig11#}"
URI = "http://www.w3.org/2026/08/xmldsig-more#"


def profiles(extended):
    return tuple(REGISTRY) if extended else CORE


def spki_header(profile, size):
    # Fixed RFC 10073 AlgorithmIdentifier with no parameters, followed by a BIT STRING.
    oid = REGISTRY[profile][0]
    return (b"\x30\x82" + (size + 17).to_bytes(2, "big") +
            bytes.fromhex("300a06082b060105050706") + bytes([oid]) +
            b"\x03\x82" + (size + 1).to_bytes(2, "big") + b"\x00")


def reference_inputs():
    data = json.loads(Path("vectors/rfc10073.json").read_text("utf8"))
    if data["tests"].keys() != REGISTRY.keys():
        raise ValueError("RFC 10073 vector set and algorithm registry disagree")
    inputs = {}
    for profile, row in data["tests"].items():
        raw = base64.b64decode(row["pk"], validate=True)
        spki = base64.b64encode(spki_header(profile, len(raw)) + raw).decode("ascii")
        inputs[profile] = dict(**row, m=data["m"], ctx=data["ctx"], spki=spki)
    return inputs


def reference_checks(run, check, reader, vectors, selected):
    inputs = {k: json.dumps(vectors[k]) for k in selected}
    for profile, result in run(reader, inputs, "--kat").items():
        for field, expected in (("empty", True), ("context", True), ("mismatch", False)):
            check(f"rfc10073/{profile}/{reader}/{field}", result.get(field) is expected, result)


def envelope(check, name, profile, block, key):
    method = block.find(DS + "SignedInfo/" + DS + "SignatureMethod")
    check(name + "/algorithm", method is not None and method.get("Algorithm") == URI + profile)
    embedded = block.findall(DS + "KeyInfo/" + DS11 + "DEREncodedKeyValue")
    spki = base64.b64decode(key, validate=True)
    check(name + "/spki", len(embedded) == 1 and embedded[0].text == key and len(spki) > 21
          and spki.startswith(spki_header(profile, len(spki) - 21)))


def mutations(profile, xml):
    doc = ET.fromstring(xml.encode())
    node = doc.find(DS + "Signature/" + DS + "SignatureValue")
    raw = base64.b64decode(node.text, validate=True)
    boundary = {"mldsa44": 2420, "mldsa65": 3309, "mldsa87": 4627}[profile.split("-")[0]]
    if len(raw) <= boundary:
        raise ValueError(f"{profile} is missing the traditional component")
    # Change the last octet, leaving the DER structure of ECDSA signatures intact.
    for variant, changed in (("changed-traditional", raw[:-1] + bytes([raw[-1] ^ 1])),
                             ("missing-traditional", raw[:boundary]),
                             ("missing-ml-dsa", raw[boundary:])):
        node.text = base64.b64encode(changed).decode("ascii")
        yield variant, ET.tostring(doc, encoding="unicode")
