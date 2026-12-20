#pragma warning disable SYSLIB5006 // SLH-DSA is experimental in .NET 11.
using System.Security.Cryptography;
using System.Text.Json;
using System.Xml;
using System.Xml.Linq;
using org.GraphDefined.Vanaheimr.DCC;

internal static partial class SignatureTests
{
    private static SlhDsaSignatureProvider SlhProvider(CompositeSignatureProvider provider) => provider switch
    {
        CompositeSignatureProvider.Portable => SlhDsaSignatureProvider.Portable,
        CompositeSignatureProvider.DotNet => SlhDsaSignatureProvider.DotNet,
        _ => throw new ArgumentOutOfRangeException(nameof(provider))
    };

    private static MLDsaSignatureProvider MlProvider(CompositeSignatureProvider provider) => provider switch
    {
        CompositeSignatureProvider.Portable => MLDsaSignatureProvider.Portable,
        CompositeSignatureProvider.DotNet => MLDsaSignatureProvider.DotNet,
        _ => throw new ArgumentOutOfRangeException(nameof(provider))
    };

    internal static object HashKnownAnswer(string profile, string input, CompositeSignatureProvider provider)
    {
        using var doc = JsonDocument.Parse(input);
        byte[] Field(string name) => doc.RootElement.GetProperty(name).GetBytesFromBase64();
        using DCCPreHashKey key = profile.StartsWith("hash-ml-dsa-", StringComparison.Ordinal)
            ? DCCMLDsaKey.ImportHashSubjectPublicKeyInfo(Field("spki"), MlProvider(provider))
            : DCCSlhDsaKey.ImportHashSubjectPublicKeyInfo(Field("spki"), SlhProvider(provider));
        var message = Field("message");
        var signature = Field("signature");
        return new { valid = key.VerifyData(message, signature, Field("context")),
                     mismatch = key.VerifyData(message, signature) };
    }

    private static MLDsa GenerateMLDsa(string name) => MLDsa.GenerateKey(MLAlgorithm(name));

    private static MLDsaAlgorithm MLAlgorithm(string name) => name switch {
        "ml-dsa-44" => MLDsaAlgorithm.MLDsa44,
        "ml-dsa-65" => MLDsaAlgorithm.MLDsa65,
        "ml-dsa-87" => MLDsaAlgorithm.MLDsa87,
        _ => throw new ArgumentException(name)
    };

    private static ECDsa GenerateECDsa(string name) => ECDsa.Create(EcCurve(name));

    private static ECCurve EcCurve(string name) => name switch {
        "p256" => ECCurve.NamedCurves.nistP256,
        "p384" => ECCurve.NamedCurves.nistP384,
        "p521" => ECCurve.NamedCurves.nistP521,
        _ => throw new ArgumentException(name)
    };

    private static XDocument ParseXml(string xml)
    {
        using var reader = XmlReader.Create(new StringReader(xml),
            new XmlReaderSettings { DtdProcessing = DtdProcessing.Prohibit, XmlResolver = null });
        return XDocument.Load(reader, LoadOptions.PreserveWhitespace);
    }

    private static MLDsaAlgorithm HashMLAlgorithm(string profile) => profile switch
    {
        "hash-ml-dsa-44-with-sha512" => MLDsaAlgorithm.MLDsa44,
        "hash-ml-dsa-65-with-sha512" => MLDsaAlgorithm.MLDsa65,
        "hash-ml-dsa-87-with-sha512" => MLDsaAlgorithm.MLDsa87,
        _ => throw new ArgumentException(profile)
    };

    private static SlhDsaAlgorithm SlhAlgorithm(string profile)
    {
        var prehash = profile.StartsWith("hash-slh-dsa-", StringComparison.Ordinal);
        var parameterSet = prehash ? profile[5..].Split("-with-")[0] : profile;
        return parameterSet switch
        {
            "slh-dsa-sha2-128s" => SlhDsaAlgorithm.SlhDsaSha2_128s,
            "slh-dsa-sha2-128f" => SlhDsaAlgorithm.SlhDsaSha2_128f,
            "slh-dsa-sha2-192s" => SlhDsaAlgorithm.SlhDsaSha2_192s,
            "slh-dsa-sha2-192f" => SlhDsaAlgorithm.SlhDsaSha2_192f,
            "slh-dsa-sha2-256s" => SlhDsaAlgorithm.SlhDsaSha2_256s,
            "slh-dsa-sha2-256f" => SlhDsaAlgorithm.SlhDsaSha2_256f,
            "slh-dsa-shake-128s" => SlhDsaAlgorithm.SlhDsaShake128s,
            "slh-dsa-shake-128f" => SlhDsaAlgorithm.SlhDsaShake128f,
            "slh-dsa-shake-192s" => SlhDsaAlgorithm.SlhDsaShake192s,
            "slh-dsa-shake-192f" => SlhDsaAlgorithm.SlhDsaShake192f,
            "slh-dsa-shake-256s" => SlhDsaAlgorithm.SlhDsaShake256s,
            "slh-dsa-shake-256f" => SlhDsaAlgorithm.SlhDsaShake256f,
            _ => throw new ArgumentException(profile)
        };
    }

    internal static object Sign(string profile, string xml, bool adapter, bool edAdapter, CompositeSignatureProvider provider)
    {
        if (profile.StartsWith("mldsa", StringComparison.Ordinal))
            return adapter ? new PortableComposite(profile).Sign(xml) : CompositeFixtures.Sign(profile, xml, provider);
        if (profile.StartsWith("hash-ml-dsa-", StringComparison.Ordinal))
        {
            var parameterSet = HashMLAlgorithm(profile);
            using var key = DCCMLDsaKey.GenerateHashKey(parameterSet, MlProvider(provider));
            return new { xml = DigitalCalibrationCertificate.Parse(xml).SignToXmlString(key),
                         provider = DCCMLDsaKey.GetProvider(key).ToString().ToLowerInvariant(),
                         keys = new[] { Convert.ToBase64String(key.ExportSubjectPublicKeyInfo()) } };
        }
        if (profile.Contains("ml-dsa-") && !MLDsa.IsSupported)
            return new { unsupported = true };

        if (profile.StartsWith("raw:", StringComparison.Ordinal))
        {
            var alg = profile[4..].Split('#')[0];
            var doc = ParseXml(xml);
            using var ec = GenerateECDsa(alg);
            return new {
                xml = DCCXmlSignature.SignToXmlString(doc, ec),
                keys = new[] { Convert.ToBase64String(ec.ExportSubjectPublicKeyInfo()) }
            };
        }

        if (profile.StartsWith("append:", StringComparison.Ordinal))
        {
            var secondAlg = profile[7..].Split('+')[1];
            if (secondAlg.StartsWith("ml-dsa-", StringComparison.Ordinal))
            {
                using var key = GenerateMLDsa(secondAlg);
                using var credential = DCCSigningCredential.FromMLDsa(key);
                return new { xml = DCCXmlSignature.AppendSignatureToXmlString(xml, credential),
                             keys = new[] { Convert.ToBase64String(key.ExportSubjectPublicKeyInfo()) } };
            }
            if (secondAlg is "ed25519" or "ed448")
            {
                if (!edAdapter)
                    throw new NotSupportedException("Standalone EdDSA requires --ed-adapter");
                var ed = EdFixtures.Append(xml, secondAlg);
                return new { xml = ed.Xml, keys = new[] { ed.PublicKey } };
            }
            using var ec = GenerateECDsa(secondAlg);
            using var ecCred = DCCSigningCredential.FromECDsa(ec);
            return new { xml = DCCXmlSignature.AppendSignatureToXmlString(xml, ecCred),
                         keys = new[] { Convert.ToBase64String(ec.ExportSubjectPublicKeyInfo()) } };
        }
        var certificate = DigitalCalibrationCertificate.Parse(xml);
        if (profile == "rsa-sha256")
        {
            using var rsaKey = RSA.Create(3072);
            return new { xml = certificate.SignToXmlString(rsaKey),
                         keys = new[] { Convert.ToBase64String(rsaKey.ExportSubjectPublicKeyInfo()) } };
        }
        var prehash = profile.StartsWith("hash-slh-dsa-", StringComparison.Ordinal);
        if (prehash || profile.StartsWith("slh-dsa-", StringComparison.Ordinal))
        {
            var algorithm = SlhAlgorithm(profile);
            if (prehash)
            {
                using var hashKey = DCCSlhDsaKey.GenerateHashKey(algorithm, SlhProvider(provider));
                return new { xml = certificate.SignToXmlString(hashKey),
                             provider = DCCSlhDsaKey.GetProvider(hashKey).ToString().ToLowerInvariant(),
                             keys = new[] { Convert.ToBase64String(hashKey.ExportSubjectPublicKeyInfo()) } };
            }
            using var slhKey = DCCSlhDsaKey.GenerateKey(algorithm, SlhProvider(provider));
            return new { xml = certificate.SignToXmlString(slhKey),
                         provider = DCCSlhDsaKey.GetProvider(slhKey).ToString().ToLowerInvariant(),
                         keys = new[] { Convert.ToBase64String(slhKey.ExportSubjectPublicKeyInfo()) } };
        }
        var firstOnly = profile.StartsWith("first:", StringComparison.Ordinal);
        var parts = (firstOnly ? profile[6..] : profile).Split('+');
        if (parts[0].StartsWith("ml-dsa-", StringComparison.Ordinal))
        {
            using var key = GenerateMLDsa(parts[0]);
            var pqKey = Convert.ToBase64String(key.ExportSubjectPublicKeyInfo());
            var firstSigned = certificate.SignToXmlString(key, allowCoSignatures: firstOnly || parts.Length == 2);
            if (parts.Length == 1)
                return new { xml = firstSigned, keys = new[] { pqKey } };
            if (parts[1] is "ed25519" or "ed448")
            {
                if (!edAdapter)
                    throw new NotSupportedException("Standalone EdDSA requires --ed-adapter");
                var ed = EdFixtures.Append(firstSigned, parts[1]);
                return new { xml = ed.Xml, keys = new[] { pqKey, ed.PublicKey } };
            }
            using var ec = GenerateECDsa(parts[1]);
            using var ecCred = DCCSigningCredential.FromECDsa(ec, signatureId: "classical");
            return new { xml = DCCXmlSignature.AppendSignatureToXmlString(firstSigned, ecCred),
                         keys = new[] { pqKey, Convert.ToBase64String(ec.ExportSubjectPublicKeyInfo()) } };
        }

        using var pq = parts.Length == 2 ? GenerateMLDsa(parts[1]) : null;
        using var second = pq == null ? null : DCCSigningCredential.FromMLDsa(pq, signatureId: "postquantum");
        var keys = new List<string>();
        string signed;
        if (parts[0] is "ed25519" or "ed448")
        {
            if (!edAdapter)
                throw new NotSupportedException("Standalone EdDSA requires --ed-adapter");
            var ed = EdFixtures.Sign(certificate, parts[0], firstOnly || second != null);
            keys.Add(ed.PublicKey);
            signed = second == null ? ed.Xml : DCCXmlSignature.AppendSignatureToXmlString(ed.Xml, second);
        }
        else
        {
            using var ec = GenerateECDsa(parts[0]);
            keys.Add(Convert.ToBase64String(ec.ExportSubjectPublicKeyInfo()));
            using var first = DCCSigningCredential.FromECDsa(ec, signatureId: "classical");
            signed = second == null ? certificate.SignToXmlString(ec, allowCoSignatures: firstOnly)
                                    : certificate.SignHybridDualToXmlString(first, second);
        }
        if (pq != null)
            keys.Add(Convert.ToBase64String(pq.ExportSubjectPublicKeyInfo()));
        return new { xml = signed, keys };
    }

    private record Request(string profile, string xml, string[] keys, string policy, bool embedded = false);

    internal static object Verify(string json, bool adapter, bool edAdapter, CompositeSignatureProvider provider)
    {
        var request = JsonSerializer.Deserialize<Request>(json)!;
        var parts = request.profile.Split('+');
        var policy = Enum.Parse<DCCSignaturePolicy>(request.policy);
        if (!request.embedded && request.keys.Length != parts.Length)
            return new { valid = false };
        if (RsaFixtures.Supports(request.profile))
            return new { valid = !request.embedded && policy == DCCSignaturePolicy.RequireAllPresentValid &&
                                 RsaFixtures.Verify(ParseXml(request.xml), request.profile, request.keys[0]) };
        if (request.profile.StartsWith("mldsa", StringComparison.Ordinal))
            return adapter
                ? new { valid = request.embedded
                    ? new PortableComposite(request.profile).VerifyEmbedded(request.xml, policy)
                    : new PortableComposite(request.profile).Verify(request.xml, request.keys[0], policy) }
                : CompositeFixtures.Verify(request.profile, request.xml, request.embedded ? null : request.keys[0],
                    policy, provider, request.embedded);
        if (parts.Any(p => p is "ed25519" or "ed448"))
        {
            if (!edAdapter)
                throw new NotSupportedException("Standalone EdDSA requires --ed-adapter");
            return new { valid = EdFixtures.Verify(request.xml, parts, request.keys, policy, request.embedded) };
        }

        if (request.embedded)
        {
            var embeddedResult = request.profile switch
            {
                _ when request.profile.StartsWith("hash-ml-dsa-", StringComparison.Ordinal)
                    => DCCMLDsaKey.VerifyEmbedded(request.xml, MlProvider(provider), policy: policy),
                _ when request.profile.StartsWith("slh-dsa-", StringComparison.Ordinal) ||
                       request.profile.StartsWith("hash-slh-dsa-", StringComparison.Ordinal)
                    => DCCSlhDsaKey.VerifyEmbedded(request.xml, SlhProvider(provider), policy: policy),
                _ => DCCXmlSignature.Verify(request.xml, trustedKeys: null, validateSchema: true, policy: policy)
            };
            return new { valid = embeddedResult.AllValid && embeddedResult.Signatures.Count == parts.Length,
                         errors = embeddedResult.Errors, count = embeddedResult.Signatures.Count,
                         hybrid = embeddedResult.IsHybridProtected, pq = embeddedResult.IsQuantumResistant };
        }

        var disposables = new List<IDisposable>();
        try
        {
            var trusted = new List<DCCVerificationKey>();
            for (var i = 0; i < parts.Length; i++)
            {
                var part = parts[i];
                var spki = Convert.FromBase64String(request.keys[i]);
                if (part == "rsa-sha256")
                {
                    var rsa = RSA.Create();
                    disposables.Add(rsa);
                    rsa.ImportSubjectPublicKeyInfo(spki, out _);
                    trusted.Add(DCCVerificationKey.FromRSA(rsa));
                }
                else if (part.StartsWith("hash-ml-dsa-", StringComparison.Ordinal))
                {
                    var hashKey = DCCMLDsaKey.ImportHashSubjectPublicKeyInfo(spki, MlProvider(provider));
                    disposables.Add(hashKey);
                    trusted.Add(DCCVerificationKey.FromHashMLDsa(hashKey));
                }
                else if (part.StartsWith("hash-slh-dsa-", StringComparison.Ordinal))
                {
                    var hashKey = DCCSlhDsaKey.ImportHashSubjectPublicKeyInfo(spki, SlhProvider(provider));
                    disposables.Add(hashKey);
                    trusted.Add(DCCVerificationKey.FromHashSlhDsa(hashKey));
                }
                else if (part.StartsWith("slh-dsa-", StringComparison.Ordinal))
                {
                    var slh = DCCSlhDsaKey.ImportSubjectPublicKeyInfo(spki, SlhProvider(provider));
                    disposables.Add(slh);
                    trusted.Add(DCCVerificationKey.FromSlhDsa(slh));
                }
                else if (part.StartsWith('p'))
                {
                    var ec = ECDsa.Create();
                    disposables.Add(ec);
                    ec.ImportSubjectPublicKeyInfo(spki, out _);
                    trusted.Add(DCCVerificationKey.FromECDsa(ec));
                }
                else if (part.StartsWith("ml-dsa-", StringComparison.Ordinal))
                {
                    var pq = MLDsa.ImportSubjectPublicKeyInfo(spki);
                    disposables.Add(pq);
                    trusted.Add(DCCVerificationKey.FromMLDsa(pq));
                }
            }

            var result = DCCXmlSignature.Verify(request.xml, trustedKeys: trusted,
                validateSchema: true, policy: policy);
            return new { valid = result.AllValid && result.Signatures.Count == parts.Length,
                         errors = result.Errors, count = result.Signatures.Count,
                         hybrid = result.IsHybridProtected, pq = result.IsQuantumResistant };
        }
        finally
        {
            foreach (var item in disposables) item.Dispose();
        }
    }
}
