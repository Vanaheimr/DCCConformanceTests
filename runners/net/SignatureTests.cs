#pragma warning disable SYSLIB5006 // SLH-DSA is experimental in .NET 11.
using System.Security.Cryptography;
using System.Text.Json;
using org.GraphDefined.Vanaheimr.DCC;

internal static class SignatureTests
{
    private static MLDsa Generate(string name) => MLDsa.GenerateKey(name switch {
        "ml-dsa-44" => MLDsaAlgorithm.MLDsa44,
        "ml-dsa-65" => MLDsaAlgorithm.MLDsa65,
        "ml-dsa-87" => MLDsaAlgorithm.MLDsa87,
        _ => throw new ArgumentException(name)
    });

    internal static object Sign(string profile, string xml, bool adapter, bool edAdapter, CompositeSignatureProvider provider)
    {
        if (profile.StartsWith("mldsa", StringComparison.Ordinal))
            return adapter ? new PortableComposite(profile).Sign(xml) : CompositeFixtures.Sign(profile, xml, provider);
        if (profile.Contains("ml-dsa-") && !MLDsa.IsSupported)
            return new { unsupported = true };

        if (profile.StartsWith("append:"))
        {
            using var key = Generate(profile.Split('+')[1]);
            using var credential = DCCSigningCredential.FromMLDsa(key);
            return new { xml = DCCXmlSignature.AppendSignatureToXmlString(xml, credential),
                         keys = new[] { Convert.ToBase64String(key.ExportSubjectPublicKeyInfo()) } };
        }
        var certificate = DigitalCalibrationCertificate.Parse(xml);
        if (profile == "rsa-sha256")
        {
            using var rsaKey = RSA.Create(3072);
            return new { xml = certificate.SignToXmlString(rsaKey),
                         keys = new[] { Convert.ToBase64String(rsaKey.ExportSubjectPublicKeyInfo()) } };
        }
        if (profile.StartsWith("slh-dsa-"))
        {
            var algorithm = profile switch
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
            using var slhKey = SlhDsa.GenerateKey(algorithm);
            return new { xml = certificate.SignToXmlString(slhKey),
                         keys = new[] { Convert.ToBase64String(slhKey.ExportSubjectPublicKeyInfo()) } };
        }
        var firstOnly = profile.StartsWith("first:");
        var parts = (firstOnly ? profile[6..] : profile).Split('+');
        if (parts[0].StartsWith("ml-dsa-"))
        {
            using var key = Generate(parts[0]);
            return new { xml = certificate.SignToXmlString(key),
                         keys = new[] { Convert.ToBase64String(key.ExportSubjectPublicKeyInfo()) } };
        }

        using var pq = parts.Length == 2 ? Generate(parts[1]) : null;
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
            using var ec = ECDsa.Create(parts[0] switch {
                "p256" => ECCurve.NamedCurves.nistP256,
                "p384" => ECCurve.NamedCurves.nistP384,
                "p521" => ECCurve.NamedCurves.nistP521,
                _ => throw new ArgumentException(profile)
            });
            keys.Add(Convert.ToBase64String(ec.ExportSubjectPublicKeyInfo()));
            using var first = DCCSigningCredential.FromECDsa(ec, signatureId: "classical");
            signed = second == null ? certificate.SignToXmlString(ec, allowCoSignatures: firstOnly)
                                    : certificate.SignHybridDualToXmlString(first, second);
        }
        if (pq != null)
            keys.Add(Convert.ToBase64String(pq.ExportSubjectPublicKeyInfo()));
        return new { xml = signed, keys };
    }

    private record Request(string profile, string xml, string[] keys, string policy);

    internal static object Verify(string json, bool adapter, bool edAdapter, CompositeSignatureProvider provider)
    {
        var request = JsonSerializer.Deserialize<Request>(json)!;
        var parts = request.profile.Split('+');
        var policy = Enum.Parse<DCCSignaturePolicy>(request.policy);
        if (request.keys.Length != parts.Length)
            return new { valid = false };
        if (request.profile.StartsWith("mldsa", StringComparison.Ordinal))
            return adapter
                ? new { valid = new PortableComposite(request.profile).Verify(request.xml, request.keys[0], policy) }
                : CompositeFixtures.Verify(request.profile, request.xml, request.keys[0], policy, provider);
        if (parts[0] is "ed25519" or "ed448")
        {
            if (!edAdapter)
                throw new NotSupportedException("Standalone EdDSA requires --ed-adapter");
            return new { valid = EdFixtures.Verify(request.xml, parts, request.keys, policy) };
        }

        using var ec = ECDsa.Create();
        var trusted = new List<DCCVerificationKey>();
        using var rsa = parts[0] == "rsa-sha256" ? RSA.Create() : null;
        if (rsa != null)
        {
            rsa.ImportSubjectPublicKeyInfo(Convert.FromBase64String(request.keys[0]), out _);
            trusted.Add(DCCVerificationKey.FromRSA(rsa));
        }
        using var slh = parts[0].StartsWith("slh-dsa-") ?
            SlhDsa.ImportSubjectPublicKeyInfo(Convert.FromBase64String(request.keys[0])) : null;
        if (slh != null)
            trusted.Add(DCCVerificationKey.FromSlhDsa(slh));
        if (parts[0].StartsWith('p'))
        {
            ec.ImportSubjectPublicKeyInfo(Convert.FromBase64String(request.keys[0]), out _);
            trusted.Add(DCCVerificationKey.FromECDsa(ec));
        }
        using var pq = parts[^1].StartsWith("ml-dsa-") ?
            MLDsa.ImportSubjectPublicKeyInfo(Convert.FromBase64String(request.keys[^1])) : null;
        if (pq != null)
            trusted.Add(DCCVerificationKey.FromMLDsa(pq));

        var result = DCCXmlSignature.Verify(request.xml, trustedKeys: trusted,
            validateSchema: true, policy: policy);
        return new { valid = result.AllValid, errors = result.Errors, count = result.Signatures.Count,
                     hybrid = result.IsHybridProtected, pq = result.IsQuantumResistant };
    }
}
