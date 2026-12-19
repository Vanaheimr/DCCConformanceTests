using System.Security.Cryptography;
using System.Text.Json;
using org.GraphDefined.Vanaheimr.DCC;

internal static class SignatureTests
{
    internal static object Sign(string profile, string xml)
    {
        if (profile is not ("p256" or "first") && !MLDsa.IsSupported)
            return new { unsupported = true };

        if (profile == "append")
        {
            using var key = MLDsa.GenerateKey(MLDsaAlgorithm.MLDsa65);
            using var credential = DCCSigningCredential.FromMLDsa(key);
            return new { xml = DCCXmlSignature.AppendSignatureToXmlString(xml, credential),
                         keys = new[] { Convert.ToBase64String(key.ExportSubjectPublicKeyInfo()) } };
        }
        var certificate = DigitalCalibrationCertificate.Parse(xml);
        using var ec = ECDsa.Create(ECCurve.NamedCurves.nistP256);
        var ecPublic = Convert.ToBase64String(ec.ExportSubjectPublicKeyInfo());
        if (profile is "p256" or "first")
            return new { xml = certificate.SignToXmlString(ec, allowCoSignatures: profile == "first"),
                         keys = new[] { ecPublic } };

        using var pq = MLDsa.GenerateKey(profile switch {
            "ml-dsa-44" => MLDsaAlgorithm.MLDsa44,
            "ml-dsa-65" or "hybrid" => MLDsaAlgorithm.MLDsa65,
            "ml-dsa-87" => MLDsaAlgorithm.MLDsa87,
            _ => throw new ArgumentException(profile)
        });
        var pqPublic = Convert.ToBase64String(pq.ExportSubjectPublicKeyInfo());
        if (profile != "hybrid")
            return new { xml = certificate.SignToXmlString(pq), keys = new[] { pqPublic } };

        using var first = DCCSigningCredential.FromECDsa(ec, signatureId: "classical");
        using var second = DCCSigningCredential.FromMLDsa(pq, signatureId: "postquantum");
        return new { xml = certificate.SignHybridDualToXmlString(first, second),
                     keys = new[] { ecPublic, pqPublic } };
    }

    private record Request(string profile, string xml, string[] keys, string policy);

    internal static object Verify(string json)
    {
        var request = JsonSerializer.Deserialize<Request>(json)!;
        if (request.profile != "p256" && !MLDsa.IsSupported)
            return new { unsupported = true };

        using var ec = ECDsa.Create();
        var trusted = new List<DCCVerificationKey>();
        if (request.profile is "p256" or "hybrid")
        {
            ec.ImportSubjectPublicKeyInfo(Convert.FromBase64String(request.keys[0]), out _);
            trusted.Add(DCCVerificationKey.FromECDsa(ec));
        }
        using var pq = request.profile == "p256" ? null :
            MLDsa.ImportSubjectPublicKeyInfo(Convert.FromBase64String(request.keys[^1]));
        if (pq != null)
            trusted.Add(DCCVerificationKey.FromMLDsa(pq));

        var result = DCCXmlSignature.Verify(request.xml, trustedKeys: trusted,
            validateSchema: true, policy: Enum.Parse<DCCSignaturePolicy>(request.policy));
        return new { valid = result.AllValid, errors = result.Errors, count = result.Signatures.Count,
                     hybrid = result.IsHybridProtected, pq = result.IsQuantumResistant };
    }
}
