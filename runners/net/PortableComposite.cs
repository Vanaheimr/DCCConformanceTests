using System.Formats.Asn1;
using System.Security.Cryptography;
using System.Security.Cryptography.Xml;
using System.Text;
using System.Text.Json;
using System.Xml;
using System.Xml.Linq;
using Org.BouncyCastle.Asn1.X9;
using Org.BouncyCastle.Crypto;
using Org.BouncyCastle.Crypto.Digests;
using Org.BouncyCastle.Crypto.Generators;
using Org.BouncyCastle.Crypto.Parameters;
using Org.BouncyCastle.Security;
using org.GraphDefined.Vanaheimr.DCC;

// Independent RFC 10073 test adapter, also exercised alongside CompositeMLDsa.
// Uses .NET ML-DSA and RSA, and Bouncy Castle for EC, EdDSA and SHAKE.
internal sealed class PortableComposite
{
    private static readonly JsonElement Registry =
        JsonSerializer.Deserialize<JsonElement>(File.ReadAllText("runners/composite.json"));
    private readonly string profile, oid, traditional;
    private readonly byte[] label;
    private readonly MLDsaAlgorithm pq;
    private readonly int pqKeySize, pqSignatureSize;

    private static readonly XNamespace Ds = "http://www.w3.org/2000/09/xmldsig#";
    private static readonly XNamespace Ds11 = "http://www.w3.org/2009/xmldsig11#";
    private const string Exc = SignedXml.XmlDsigExcC14NTransformUrl;

    private static byte[] Canonical(XElement element)
    {
        var doc = new XmlDocument { PreserveWhitespace = true, XmlResolver = null };
        using var reader = element.CreateReader();
        doc.Load(reader);
        var transform = new XmlDsigExcC14NTransform();
        transform.LoadInput(doc);
        using var stream = (Stream)transform.GetOutput(typeof(Stream));
        using var output = new MemoryStream();
        stream.CopyTo(output);
        return output.ToArray();
    }

    private XElement Info(XElement payload)
    {
        var uri = "http://www.w3.org/2026/08/xmldsig-more#" + profile;
        const string digestUri = "http://www.w3.org/2001/04/xmlenc#sha512";
        var digest = SHA512.HashData(Canonical(payload));
        var transform = new XElement(Ds + "Transform", new XAttribute("Algorithm", SignedXml.XmlDsigEnvelopedSignatureTransformUrl));
        return new XElement(Ds + "SignedInfo", new XAttribute("xmlns", Ds.NamespaceName),
            new XElement(Ds + "CanonicalizationMethod", new XAttribute("Algorithm", Exc)),
            new XElement(Ds + "SignatureMethod", new XAttribute("Algorithm", uri)),
            new XElement(Ds + "Reference", new XAttribute("URI", ""),
                new XElement(Ds + "Transforms", transform,
                    new XElement(Ds + "Transform", new XAttribute("Algorithm", Exc))),
                new XElement(Ds + "DigestMethod", new XAttribute("Algorithm", digestUri)),
                new XElement(Ds + "DigestValue", Convert.ToBase64String(digest))));
    }

    private static string Attach(XElement root, XElement info, byte[] signature, string spki)
    {
        root.Add(new XElement(Ds + "Signature", info,
            new XElement(Ds + "SignatureValue", Convert.ToBase64String(signature)),
            new XElement(Ds + "KeyInfo", new XElement(Ds11 + "DEREncodedKeyValue",
                new XAttribute(XNamespace.Xmlns + "dsig11", Ds11), spki))));
        return root.ToString(SaveOptions.DisableFormatting);
    }

    internal PortableComposite(string profile)
    {
        this.profile = profile;
        var entry = Registry.GetProperty(profile);
        oid = "1.3.6.1.5.5.7.6." + entry[0].GetInt32();
        label = Encoding.ASCII.GetBytes("COMPSIG-" + entry[1].GetString());
        traditional = profile[8..profile.LastIndexOf('-')];
        (pq, pqKeySize, pqSignatureSize) = profile[..7] switch {
            "mldsa44" => (MLDsaAlgorithm.MLDsa44, 1312, 2420),
            "mldsa65" => (MLDsaAlgorithm.MLDsa65, 1952, 3309),
            "mldsa87" => (MLDsaAlgorithm.MLDsa87, 2592, 4627),
            _ => throw new ArgumentException(profile)
        };
    }

    private byte[] Representative(byte[] data, byte[] context)
    {
        byte[] digest;
        if (profile.EndsWith("-shake256"))
        {
            var shake = new ShakeDigest(256);
            shake.BlockUpdate(data, 0, data.Length);
            digest = new byte[64];
            shake.OutputFinal(digest, 0, digest.Length);
        }
        else digest = profile.EndsWith("-sha256") ? SHA256.HashData(data) : SHA512.HashData(data);
        return [.. "CompositeAlgorithmSignatures2025"u8, .. label, checked((byte)context.Length), .. context, .. digest];
    }

    private byte[] Spki(byte[] raw)
    {
        var writer = new AsnWriter(AsnEncodingRules.DER);
        using (writer.PushSequence())
        {
            using (writer.PushSequence()) writer.WriteObjectIdentifier(oid);
            writer.WriteBitString(raw);
        }
        return writer.Encode();
    }

    private ECDomainParameters Domain()
    {
        var name = traditional[6..] switch {
            "p256" => "secp256r1", "p384" => "secp384r1", "p521" => "secp521r1",
            "brainpoolp256r1" => "brainpoolP256r1", "brainpoolp384r1" => "brainpoolP384r1",
            _ => throw new ArgumentException(traditional)
        };
        return new ECDomainParameters(ECNamedCurveTable.GetByName(name));
    }

    private ISigner EcSigner(bool signing, AsymmetricKeyParameter key, byte[] message)
    {
        var signer = SignerUtilities.GetSigner(traditional switch {
            "ed25519" => "Ed25519", "ed448" => "Ed448",
            "ecdsa-p521" => "SHA512withECDSA",
            "ecdsa-p384" or "ecdsa-brainpoolp384r1" => "SHA384withECDSA",
            "ecdsa-p256" or "ecdsa-brainpoolp256r1" => "SHA256withECDSA",
            _ => throw new ArgumentException(traditional)
        });
        signer.Init(signing, key);
        signer.BlockUpdate(message, 0, message.Length);
        return signer;
    }

    private int RsaSize => int.Parse(traditional.AsSpan(3, 4));
    private HashAlgorithmName RsaHash => RsaSize == 4096 ? HashAlgorithmName.SHA384 : HashAlgorithmName.SHA256;
    private RSASignaturePadding Padding => traditional.EndsWith("-pss") ? RSASignaturePadding.Pss : RSASignaturePadding.Pkcs1;

    private (byte[] Key, byte[] Signature) TraditionalSign(byte[] message)
    {
        if (traditional.StartsWith("rsa"))
        {
            using var rsa = RSA.Create(RsaSize);
            return (rsa.ExportRSAPublicKey(), rsa.SignData(message, RsaHash, Padding));
        }
        var random = new SecureRandom();
        if (traditional == "ed25519")
        {
            var key = new Ed25519PrivateKeyParameters(random);
            return (key.GeneratePublicKey().GetEncoded(), EcSigner(true, key, message).GenerateSignature());
        }
        if (traditional == "ed448")
        {
            var key = new Ed448PrivateKeyParameters(random);
            return (key.GeneratePublicKey().GetEncoded(), EcSigner(true, key, message).GenerateSignature());
        }
        var generator = new ECKeyPairGenerator();
        generator.Init(new ECKeyGenerationParameters(Domain(), random));
        var pair = generator.GenerateKeyPair();
        return (((ECPublicKeyParameters)pair.Public).Q.GetEncoded(false),
                EcSigner(true, pair.Private, message).GenerateSignature());
    }

    internal object Sign(string xml)
    {
        var root = DigitalCalibrationCertificate.Parse(xml).ToXDocument().Root!;
        var info = Info(root);
        var message = Representative(Canonical(info), []);
        using var key = MLDsa.GenerateKey(pq);
        var trad = TraditionalSign(message);
        var spki = Convert.ToBase64String(Spki([.. key.ExportMLDsaPublicKey(), .. trad.Key]));
        var signed = Attach(root, info, [.. key.SignData(message, label), .. trad.Signature], spki);
        return new { xml = signed, keys = new[] { spki }, portable = true };
    }

    internal bool VerifyData(byte[] data, byte[] spki, byte[] signature, byte[] context)
    {
        var reader = new AsnReader(spki, AsnEncodingRules.DER);
        var seq = reader.ReadSequence();
        var alg = seq.ReadSequence();
        if (alg.ReadObjectIdentifier() != oid || alg.HasData) return false;
        var raw = seq.ReadBitString(out var unused);
        if (unused != 0 || seq.HasData || reader.HasData || raw.Length <= pqKeySize ||
            signature.Length <= pqSignatureSize) return false;
        var message = Representative(data, context);
        using var key = MLDsa.ImportMLDsaPublicKey(pq, raw[..pqKeySize]);
        if (!key.VerifyData(message, signature[..pqSignatureSize], label)) return false;
        var tail = raw[pqKeySize..];
        var sig = signature[pqSignatureSize..];
        if (traditional.StartsWith("rsa"))
        {
            using var rsa = RSA.Create();
            rsa.ImportRSAPublicKey(tail, out var read);
            return read == tail.Length && rsa.KeySize == RsaSize && rsa.VerifyData(message, sig, RsaHash, Padding);
        }
        AsymmetricKeyParameter publicKey;
        if (traditional == "ed25519") publicKey = new Ed25519PublicKeyParameters(tail, 0);
        else if (traditional == "ed448") publicKey = new Ed448PublicKeyParameters(tail, 0);
        else
        {
            if (tail[0] != 4) return false;
            var domain = Domain();
            publicKey = new ECPublicKeyParameters(domain.Curve.DecodePoint(tail), domain);
        }
        return EcSigner(false, publicKey, message).VerifySignature(sig);
    }

    internal bool VerifyEmbedded(string xml, DCCSignaturePolicy policy)
    {
        using var reader = XmlReader.Create(new StringReader(xml),
            new XmlReaderSettings { DtdProcessing = DtdProcessing.Prohibit, XmlResolver = null });
        var document = XDocument.Load(reader, LoadOptions.PreserveWhitespace);
        XNamespace ds = SignedXmlNamespace;
        XNamespace ds11 = "http://www.w3.org/2009/xmldsig11#";
        var keyEl = document.Root?.Element(ds + "Signature")?.Element(ds + "KeyInfo")?.Element(ds11 + "DEREncodedKeyValue");
        return keyEl is not null && Verify(xml, keyEl.Value.Trim(), policy);
    }

    internal bool Verify(string xml, string spki, DCCSignaturePolicy policy)
    {
        if (policy is not (DCCSignaturePolicy.RequireAllPresentValid
            or DCCSignaturePolicy.RequirePostQuantum
            or DCCSignaturePolicy.RequireHybrid))
            return false;
        using var reader = XmlReader.Create(new StringReader(xml),
            new XmlReaderSettings { DtdProcessing = DtdProcessing.Prohibit, XmlResolver = null });
        var document = XDocument.Load(reader, LoadOptions.PreserveWhitespace);
        if (!DCCSchema.Validate(document).IsValid) return false;
        var root = document.Root!;
        XNamespace ds = SignedXmlNamespace;
        var blocks = root.Descendants(ds + "Signature").ToArray();
        if (blocks.Length != 1 || blocks[0].Parent != root) return false;
        var info = Canonical(blocks[0].Element(ds + "SignedInfo")!);
        var signature = Convert.FromBase64String(blocks[0].Element(ds + "SignatureValue")!.Value);
        blocks[0].Remove();
        return info.SequenceEqual(Canonical(Info(root))) &&
               VerifyData(info, Convert.FromBase64String(spki), signature, []);
    }

    private const string SignedXmlNamespace = "http://www.w3.org/2000/09/xmldsig#";
}
