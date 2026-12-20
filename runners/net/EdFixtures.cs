using System.Security.Cryptography;
using System.Security.Cryptography.Xml;
using System.Xml;
using System.Xml.Linq;
using Org.BouncyCastle.Crypto;
using Org.BouncyCastle.Crypto.Parameters;
using Org.BouncyCastle.Crypto.Signers;
using Org.BouncyCastle.Security;
using Org.BouncyCastle.X509;
using org.GraphDefined.Vanaheimr.DCC;

// Only for the fixed XMLDSig fixtures. DCC.NET has no standalone EdDSA XML binding.
internal static partial class EdFixtures
{
    private static readonly XNamespace Ds = "http://www.w3.org/2000/09/xmldsig#";
    private static readonly XNamespace Filter = "http://www.w3.org/2002/06/xmldsig-filter2";
    private static readonly XNamespace Ds11 = "http://www.w3.org/2009/xmldsig11#";
    private const string Exc = SignedXml.XmlDsigExcC14NTransformUrl;

    internal static byte[] Canonical(XElement element)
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

    internal static XElement Info(XElement payload, string algorithm, bool dual)
    {
        var uri = algorithm.StartsWith("mldsa", StringComparison.Ordinal)
            ? "http://www.w3.org/2026/08/xmldsig-more#" + algorithm
            : "http://www.w3.org/2021/04/xmldsig-more#eddsa-" + algorithm;
        return Info(payload, uri, algorithm == "ed25519" ? HashAlgorithmName.SHA256 : HashAlgorithmName.SHA512, dual);
    }

    internal static XElement Info(XElement payload, string uri, HashAlgorithmName hash, bool dual)
    {
        var data = Canonical(payload);
        var (digestUri, digest) = hash.Name switch
        {
            "SHA256" => ("http://www.w3.org/2001/04/xmlenc#sha256", SHA256.HashData(data)),
            "SHA384" => ("http://www.w3.org/2001/04/xmldsig-more#sha384", SHA384.HashData(data)),
            "SHA512" => ("http://www.w3.org/2001/04/xmlenc#sha512", SHA512.HashData(data)),
            _ => throw new ArgumentException(nameof(hash))
        };
        var transform = dual
            ? new XElement(Ds + "Transform", new XAttribute("Algorithm", Filter.NamespaceName),
                new XElement(Filter + "XPath", new XAttribute(XNamespace.Xmlns + "dsig-xpath", Filter),
                    new XAttribute(XNamespace.Xmlns + "ds", Ds), new XAttribute("Filter", "subtract"), "/*/ds:Signature"))
            : new XElement(Ds + "Transform", new XAttribute("Algorithm", SignedXml.XmlDsigEnvelopedSignatureTransformUrl));
        return new XElement(Ds + "SignedInfo", new XAttribute("xmlns", Ds.NamespaceName),
            new XElement(Ds + "CanonicalizationMethod", new XAttribute("Algorithm", Exc)),
            new XElement(Ds + "SignatureMethod", new XAttribute("Algorithm", uri)),
            new XElement(Ds + "Reference", new XAttribute("URI", ""),
                new XElement(Ds + "Transforms", transform,
                    new XElement(Ds + "Transform", new XAttribute("Algorithm", Exc))),
                new XElement(Ds + "DigestMethod", new XAttribute("Algorithm", digestUri)),
                new XElement(Ds + "DigestValue", Convert.ToBase64String(digest))));
    }

    private static ISigner Signer(string algorithm) =>
        algorithm == "ed25519" ? new Ed25519Signer() : new Ed448Signer(Array.Empty<byte>());

    internal static (string Xml, string PublicKey) Sign(DigitalCalibrationCertificate certificate,
                                                       string algorithm, bool dual)
    {
        var random = new SecureRandom();
        AsymmetricCipherKeyPair pair;
        if (algorithm == "ed25519")
        {
            var key = new Ed25519PrivateKeyParameters(random);
            pair = new(key.GeneratePublicKey(), key);
        }
        else
        {
            var key = new Ed448PrivateKeyParameters(random);
            pair = new(key.GeneratePublicKey(), key);
        }
        var root = certificate.ToXDocument().Root!;
        var info = Info(root, algorithm, dual);
        var signer = Signer(algorithm);
        signer.Init(true, pair.Private);
        var bytes = Canonical(info);
        signer.BlockUpdate(bytes, 0, bytes.Length);
        var spki = Convert.ToBase64String(SubjectPublicKeyInfoFactory.CreateSubjectPublicKeyInfo(pair.Public).GetEncoded());
        return (Attach(root, info, signer.GenerateSignature(), spki), spki);
    }

    internal static string Attach(XElement root, XElement info, byte[] signature, string spki)
    {
        root.Add(new XElement(Ds + "Signature", info,
            new XElement(Ds + "SignatureValue", Convert.ToBase64String(signature)),
            new XElement(Ds + "KeyInfo", new XElement(Ds11 + "DEREncodedKeyValue",
                new XAttribute(XNamespace.Xmlns + "dsig11", Ds11), spki))));
        return root.ToString(SaveOptions.DisableFormatting);
    }

    internal static (string Xml, string PublicKey) Append(string existingXml, string algorithm)
    {
        using var reader = XmlReader.Create(new StringReader(existingXml),
            new XmlReaderSettings { DtdProcessing = DtdProcessing.Prohibit, XmlResolver = null });
        var document = XDocument.Load(reader, LoadOptions.PreserveWhitespace);
        var root = document.Root!;
        var payload = new XElement(root);
        foreach (var existing in payload.Elements(Ds + "Signature").ToArray())
            existing.Remove();
        var random = new SecureRandom();
        AsymmetricCipherKeyPair pair;
        if (algorithm == "ed25519")
        {
            var key = new Ed25519PrivateKeyParameters(random);
            pair = new(key.GeneratePublicKey(), key);
        }
        else
        {
            var key = new Ed448PrivateKeyParameters(random);
            pair = new(key.GeneratePublicKey(), key);
        }
        var info = Info(payload, algorithm, true);
        var signer = Signer(algorithm);
        signer.Init(true, pair.Private);
        var bytes = Canonical(info);
        signer.BlockUpdate(bytes, 0, bytes.Length);
        var spki = Convert.ToBase64String(SubjectPublicKeyInfoFactory.CreateSubjectPublicKeyInfo(pair.Public).GetEncoded());
        return (Attach(root, info, signer.GenerateSignature(), spki), spki);
    }

    internal static bool Verify(string xml, string[] parts, string[] keys, DCCSignaturePolicy policy, bool embedded = false)
    {
        var dual = parts.Length == 2;
        if (!dual && policy != DCCSignaturePolicy.RequireAllPresentValid) return false;
        using var reader = XmlReader.Create(new StringReader(xml),
            new XmlReaderSettings { DtdProcessing = DtdProcessing.Prohibit, XmlResolver = null });
        var document = XDocument.Load(reader, LoadOptions.PreserveWhitespace);
        if (!DCCSchema.Validate(document).IsValid) return false;
        var root = document.Root!;
        var blocks = root.Elements(Ds + "Signature").ToArray();
        if (blocks.Length != parts.Length || root.Descendants(Ds + "Signature").Count() != parts.Length)
            return false;

        var resolvedKeys = keys;
        if (embedded)
        {
            resolvedKeys = blocks.Select(b => b.Element(Ds + "KeyInfo")?.Element(Ds11 + "DEREncodedKeyValue")?.Value.Trim() ?? "").ToArray();
            if (resolvedKeys.Any(string.IsNullOrEmpty)) return false;
        }
        else if (keys.Length != parts.Length) return false;

        var edIndex = Array.FindIndex(parts, p => p is "ed25519" or "ed448");
        var pqIndex = dual ? 1 - edIndex : -1;
        var info = blocks[edIndex].Element(Ds + "SignedInfo")!;
        var signature = Convert.FromBase64String(blocks[edIndex].Element(Ds + "SignatureValue")!.Value);
        if (dual && info.Descendants(Filter + "XPath").SingleOrDefault()?.GetNamespaceOfPrefix("ds") != Ds)
            return false;
        var actual = Canonical(info);
        blocks[edIndex].Remove();
        // Filter 2 subtracts every root signature. Check the remaining ML-DSA
        // signature with the native DCC.NET verifier and its own trusted key.
        if (dual)
        {
            using var pq = MLDsa.ImportSubjectPublicKeyInfo(Convert.FromBase64String(resolvedKeys[pqIndex]));
            var result = DCCXmlSignature.Verify(root.ToString(SaveOptions.DisableFormatting), pq,
                validateSchema: true, policy: DCCSignaturePolicy.RequirePostQuantum);
            if (!result.AllValid || result.Signatures.Single().AlgorithmUri !=
                "http://www.w3.org/2026/08/xmldsig-more#" + parts[pqIndex]) return false;
            blocks[pqIndex].Remove();
        }
        if (!actual.SequenceEqual(Canonical(Info(root, parts[edIndex], dual)))) return false;
        var verifier = Signer(parts[edIndex]);
        verifier.Init(false, PublicKeyFactory.CreateKey(Convert.FromBase64String(resolvedKeys[edIndex])));
        verifier.BlockUpdate(actual, 0, actual.Length);
        return verifier.VerifySignature(signature);
    }
}
