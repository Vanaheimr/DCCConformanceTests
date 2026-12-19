#pragma warning disable SYSLIB5006 // CompositeMLDsa is experimental in .NET 11.
using System.Security.Cryptography;
using System.Text.Json;
using org.GraphDefined.Vanaheimr.DCC;

internal static class CompositeFixtures
{
    private static CompositeMLDsaAlgorithm Resolve(string profile) => profile switch
    {
        "mldsa44-rsa2048-pss-sha256" => CompositeMLDsaAlgorithm.MLDsa44WithRSA2048Pss,
        "mldsa44-rsa2048-pkcs15-sha256" => CompositeMLDsaAlgorithm.MLDsa44WithRSA2048Pkcs15,
        "mldsa44-ed25519-sha512" => CompositeMLDsaAlgorithm.MLDsa44WithEd25519,
        "mldsa44-ecdsa-p256-sha256" => CompositeMLDsaAlgorithm.MLDsa44WithECDsaP256,
        "mldsa65-rsa3072-pss-sha512" => CompositeMLDsaAlgorithm.MLDsa65WithRSA3072Pss,
        "mldsa65-rsa3072-pkcs15-sha512" => CompositeMLDsaAlgorithm.MLDsa65WithRSA3072Pkcs15,
        "mldsa65-rsa4096-pss-sha512" => CompositeMLDsaAlgorithm.MLDsa65WithRSA4096Pss,
        "mldsa65-rsa4096-pkcs15-sha512" => CompositeMLDsaAlgorithm.MLDsa65WithRSA4096Pkcs15,
        "mldsa65-ecdsa-p256-sha512" => CompositeMLDsaAlgorithm.MLDsa65WithECDsaP256,
        "mldsa65-ecdsa-p384-sha512" => CompositeMLDsaAlgorithm.MLDsa65WithECDsaP384,
        "mldsa65-ecdsa-brainpoolp256r1-sha512" => CompositeMLDsaAlgorithm.MLDsa65WithECDsaBrainpoolP256r1,
        "mldsa65-ed25519-sha512" => CompositeMLDsaAlgorithm.MLDsa65WithEd25519,
        "mldsa87-ecdsa-p384-sha512" => CompositeMLDsaAlgorithm.MLDsa87WithECDsaP384,
        "mldsa87-ecdsa-brainpoolp384r1-sha512" => CompositeMLDsaAlgorithm.MLDsa87WithECDsaBrainpoolP384r1,
        "mldsa87-ed448-shake256" => CompositeMLDsaAlgorithm.MLDsa87WithEd448,
        "mldsa87-rsa3072-pss-sha512" => CompositeMLDsaAlgorithm.MLDsa87WithRSA3072Pss,
        "mldsa87-rsa4096-pss-sha512" => CompositeMLDsaAlgorithm.MLDsa87WithRSA4096Pss,
        "mldsa87-ecdsa-p521-sha512" => CompositeMLDsaAlgorithm.MLDsa87WithECDsaP521,
        _ => throw new ArgumentException(profile)
    };

    internal static object Sign(string profile, string xml)
    {
        var algorithm = Resolve(profile);
        if (!CompositeMLDsa.IsAlgorithmSupported(algorithm))
        {
            if (!MLDsa.IsSupported) return new { unsupported = true };
            return new PortableComposite(profile).Sign(xml);
        }
        using var key = CompositeMLDsa.GenerateKey(algorithm);
        var certificate = DigitalCalibrationCertificate.Parse(xml);
        return new { xml = certificate.SignToXmlString(key), keys = new[] {
            Convert.ToBase64String(key.ExportSubjectPublicKeyInfo())
        } };
    }

    private record Vector(byte[] m, byte[] ctx, byte[] spki, byte[] s, byte[] sWithContext);

    internal static object KnownAnswer(string profile, string input)
    {
        var vector = JsonSerializer.Deserialize<Vector>(input)!;
        if (!CompositeMLDsa.IsAlgorithmSupported(Resolve(profile)))
        {
            var adapter = new PortableComposite(profile);
            return new {
                empty = adapter.VerifyData(vector.m, vector.spki, vector.s, []),
                context = adapter.VerifyData(vector.m, vector.spki, vector.sWithContext, vector.ctx),
                mismatch = adapter.VerifyData(vector.m, vector.spki, vector.sWithContext, [])
            };
        }
        using var key = CompositeMLDsa.ImportSubjectPublicKeyInfo(vector.spki);
        if (key.Algorithm != Resolve(profile)) throw new FormatException("Unexpected composite OID");
        return new {
            empty = key.VerifyData(vector.m, vector.s),
            context = key.VerifyData(vector.m, vector.sWithContext, vector.ctx),
            mismatch = key.VerifyData(vector.m, vector.sWithContext)
        };
    }

    internal static object Verify(string profile, string xml, string spki, DCCSignaturePolicy policy)
    {
        if (!CompositeMLDsa.IsAlgorithmSupported(Resolve(profile)))
            return new { valid = new PortableComposite(profile).Verify(xml, spki) };
        using var key = CompositeMLDsa.ImportSubjectPublicKeyInfo(Convert.FromBase64String(spki));
        if (key.Algorithm != Resolve(profile)) return new { valid = false };
        var result = DCCXmlSignature.Verify(xml, key, validateSchema: true, policy: policy);
        var embedded = result.AllValid && DCCXmlSignature.Verify(xml, validateSchema: true, policy: policy).AllValid;
        return new { valid = result.AllValid && result.Signatures.Count == 1
                            && result.IsHybridProtected && result.IsQuantumResistant && embedded,
                     errors = result.Errors };
    }
}
