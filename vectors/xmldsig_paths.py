"""XMLDSig structures on the canonical voltage certificate, independent of both writers."""
from base64 import b64encode
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding
from lxml import etree as ET

from suite.crypto.signatures import DS

URI = DS[1:-1]
GOLDEN = Path(__file__).parent / "golden"
# Public test modulus only. DSA/PGP/SPKI values below are structural octets.
MODULUS = ("kUAgDuOFeXdkzgxOqpao4/C8K1fxJfcecGiKH4VQS6on977havWuw9Dk5XkvuPw6obcQl5/yyvnaZqTK"
           "lvv60T26qF/zU85eOiCAPpCy1Hc5j8b9LYzESW9PfzfeXrHzk7MAOyJBkugvOMAFOh+PFOjbLNeGTQ2u"
           "z4RmzYJb9CoUbni17SGT1rnUVRJWv4KAuluONhyTHhG9Unh8Vxo8TD3py6LNRUJVmyJMs4mGmPyoxXVI"
           "n7dg6GBoqvvaEA3w6UAYYyglAn0LVeFGLJm8N9ou4QtvWTHC1Uf60f99BFBL9iRN5ZfVBByALex0HyAy"
           "DkNGORU9vYt5Tk3i925nnw==")


def b64(data):
    return b64encode(data).decode("ascii")


def certificate_data():
    # Same public fixture seed as signed-ed25519. Fixed dates, serial and DER.
    seed = sha256(b"DCCConformanceTests/golden/v1/ed25519/test-only").digest()
    key = Ed25519PrivateKey.from_private_bytes(seed)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "DCC Test")])
    start, end = (datetime(year, 1, 1, tzinfo=UTC) for year in (2024, 2034))
    serial = 9007199254740993
    ski = x509.SubjectKeyIdentifier.from_public_key(key.public_key())
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).serial_number(serial)
            .not_valid_before(start).not_valid_after(end).public_key(key.public_key())
            .add_extension(ski, critical=False).sign(key, None))
    crl = (x509.CertificateRevocationListBuilder().issuer_name(name).last_update(start)
           .next_update(end).sign(key, None))
    encoded = b64(cert.public_bytes(Encoding.DER))
    data = ('<X509Data><X509IssuerSerial><X509IssuerName>CN=DCC Test</X509IssuerName>'
            f'<X509SerialNumber>{serial}</X509SerialNumber></X509IssuerSerial>'
            f'<X509SKI>{b64(ski.digest)}</X509SKI><X509SubjectName>CN=DCC Test</X509SubjectName>'
            f'<X509Certificate>{encoded}</X509Certificate>'
            f'<X509CRL>{b64(crl.public_bytes(Encoding.DER))}</X509CRL>'
            '<status xmlns="urn:dcc:test">test only</status></X509Data>')
    return data, encoded


def fixtures():
    """Only alter the signature block. Preserve the signed payload byte for byte."""
    original = (GOLDEN / "signed-ed25519/canonical.xml").read_text("utf8")
    def document(extra="", objects=""):
        return original.replace("</KeyInfo>", extra + "</KeyInfo>").replace(
            "</Signature>", objects + "</Signature>")

    yield "names", document("<KeyName>Lab Δ &amp; Co.</KeyName><MgmtData>rack-01</MgmtData>"
                            "<KeyName>backup</KeyName>").replace("<KeyInfo>", '<KeyInfo Id="keys">')
    yield "rsa", document(f"<KeyValue><RSAKeyValue><Modulus>{MODULUS}</Modulus>"
                          "<Exponent>AQAB</Exponent></RSAKeyValue></KeyValue>")
    yield "dsa", document("<KeyValue><DSAKeyValue><P>Fw==</P><Q>Cw==</Q><G>Ag==</G><Y>CA==</Y>"
                          "<J>Ag==</J><Seed>AAD/</Seed><PgenCounter>AQ==</PgenCounter></DSAKeyValue></KeyValue>")
    yield "key-extension", document('<KeyValue><key xmlns="urn:dcc:test" kind="raw">AP+A</key></KeyValue>')
    data, cert = certificate_data()
    yield "x509", document(data)
    yield "pgp", document('<PGPData><PGPKeyID>AAECAwQFBgc=</PGPKeyID><PGPKeyPacket>AP+A</PGPKeyPacket>'
                          '<note xmlns="urn:dcc:test">first</note></PGPData>'
                          '<PGPData><PGPKeyPacket>gP8A</PGPKeyPacket></PGPData>')
    yield "spki", document('<SPKIData><SPKISexp>KDM6Zm9vKQ==</SPKISexp>'
                           '<note xmlns="urn:dcc:test">one</note><SPKISexp>KDM6YmFyKQ==</SPKISexp></SPKIData>')
    yield "retrieval", document(
        f'<RetrievalMethod URI="#packet" Type="{URI}rawX509Certificate"><Transforms>'
        f'<Transform Algorithm="{URI}base64"></Transform></Transforms></RetrievalMethod>',
        f'<Object Id="packet" Encoding="{URI}base64" MimeType="application/pkix-cert">{cert}</Object>')
    yield "objects", document(objects=(
        '<Object Id="notes" MimeType="text/xml">before<note xmlns="urn:dcc:test" lang="de">Größe</note>after</Object>'
        '<Object Id="details"><SignatureProperties><SignatureProperty Target="#signature">'
        '<serial xmlns="urn:dcc:test">00042</serial></SignatureProperty></SignatureProperties></Object>'
    )).replace('<Signature xmlns=', '<Signature Id="signature" xmlns=').replace(
        '<SignatureValue>', '<SignatureValue Id="value">')

    # Preserve the original signature value while changing SignedInfo.
    # These are schema-valid transport cases and must fail signature verification.
    yield "references", original.replace("<SignedInfo ", '<SignedInfo Id="info" ').replace(
        '<Reference URI="">', f'<Reference Id="ref" Type="{URI}Object" URI="">').replace(
        "</Transform>", '<XPath>self::node()</XPath><parameter xmlns="urn:dcc:test">1</parameter></Transform>', 1)
    # Strict wildcards require a declared global element. DigestMethod is lax.
    unit = r'<unit xmlns="https://ptb.de/si">\volt</unit>'
    yield "methods", original.replace("</CanonicalizationMethod>", unit + "</CanonicalizationMethod>").replace(
        "</SignatureMethod>", "<HMACOutputLength>128</HMACOutputLength>" + unit + "</SignatureMethod>").replace(
        "</DigestMethod>", '<length xmlns="urn:dcc:test">256</length></DigestMethod>')


def invalid_cases():
    sources = dict(fixtures())
    for case, field in (
        ("names", "SignedInfo"), ("names", "SignatureValue"), ("names", "Reference"),
        ("names", "DigestMethod"), ("names", "DigestValue"), ("names", "CanonicalizationMethod"),
        ("names", "SignatureMethod"), ("retrieval", "RetrievalMethod/Transforms/Transform"),
        ("rsa", "Modulus"), ("rsa", "Exponent"), ("dsa", "Q"), ("dsa", "Y"),
        ("dsa", "Seed"), ("dsa", "PgenCounter"), ("x509", "X509IssuerName"),
        ("x509", "X509SerialNumber"), ("pgp", "PGPData[2]/PGPKeyPacket"),
        ("spki", "SPKISexp"), ("objects", "SignatureProperty"),
    ):
        doc = ET.fromstring(sources[case].encode())
        node = doc.find(".//" + DS + field.replace("/", "/" + DS))
        node.getparent().remove(node)
        yield "xmldsig-missing-" + field.split("/")[-1], doc

    for tag in ("SignatureMethod", "DigestMethod", "CanonicalizationMethod", "Transform"):
        doc = ET.fromstring(sources["names"].encode())
        del doc.find(".//" + DS + tag).attrib["Algorithm"]
        yield "xmldsig-algorithm-" + tag, doc

    for case, tag in (("x509", "X509SerialNumber"), ("methods", "HMACOutputLength")):
        doc = ET.fromstring(sources[case].encode())
        doc.find(".//" + DS + tag).text = "1.5"
        yield "xmldsig-integer-" + tag, doc

    for tag in ("CanonicalizationMethod", "SignatureMethod"):
        doc = ET.fromstring(sources["methods"].encode())
        doc.find(".//" + DS + tag)[-1].tag = "{urn:dcc:test}undeclared"
        yield "xmldsig-strict-" + tag, doc

    doc = ET.fromstring(sources["objects"].encode())
    doc.find(".//" + DS + "Object").set("Id", "signature")
    yield "xmldsig-duplicate-id", doc
