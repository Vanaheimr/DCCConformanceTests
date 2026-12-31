#pragma warning disable SYSLIB5006 // CompositeMLDsa is experimental in .NET 11.
using System.Security.Cryptography;
using System.Text.Json;
using org.GraphDefined.Vanaheimr.DCC;

internal static class CompositeFixtures
{
    internal static CompositeMLDsaAlgorithm Resolve(string profile) => profile switch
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

    internal static object Providers(string profile) => new
    {
        dotnet = CompositeMLDsa.IsAlgorithmSupported(Resolve(profile)),
        portable = DCCCompositeKey.ResolveProvider(Resolve(profile), CompositeSignatureProvider.Portable)
                   == CompositeSignatureProvider.Portable,
        adapter = MLDsa.IsSupported,
        slh = SlhDsa.IsSupported
    };

    internal static object Sign(string profile, string xml, CompositeSignatureProvider provider)
    {
        var algorithm = Resolve(profile);
        using var original = DCCCompositeKey.GenerateKey(algorithm, provider);
        var spki = original.ExportSubjectPublicKeyInfo();
        var bridge = provider == CompositeSignatureProvider.Portable && CompositeMLDsa.IsAlgorithmSupported(algorithm)
                         ? CompositeSignatureProvider.DotNet
                         : CompositeSignatureProvider.Portable;
        using var key = RoundTrip(original, bridge, provider);
        if (DCCCompositeKey.GetProvider(key) != provider) throw new InvalidOperationException("Unexpected signing provider");
        var certificate = DigitalCalibrationCertificate.Parse(xml);
        return new {
            xml = certificate.SignToXmlString(key),
            keys = new[] { Convert.ToBase64String(spki) },
            privateKeyRoundTrip = key.Algorithm == algorithm && spki.SequenceEqual(key.ExportSubjectPublicKeyInfo())
        };
    }

    // Keep all private material inside this process. Verify the final XML against the original SPKI.
    private static CompositeMLDsa RoundTrip(CompositeMLDsa original, CompositeSignatureProvider bridge,
                                             CompositeSignatureProvider provider)
    {
        var password = RandomNumberGenerator.GetBytes(32);
        try
        {
            var raw = original.ExportCompositeMLDsaPrivateKey();
            CompositeMLDsa imported;
            try
            {
                imported = DCCCompositeKey.ImportCompositeMLDsaPrivateKey(original.Algorithm, raw, bridge);
            }
            finally
            {
                CryptographicOperations.ZeroMemory(raw);
            }
            using (imported)
            {
                if (DCCCompositeKey.GetProvider(imported) != bridge)
                    throw new InvalidOperationException("Unexpected private key import provider");
                var pbe = new PbeParameters(PbeEncryptionAlgorithm.Aes256Cbc, HashAlgorithmName.SHA256, 1000);
                var encrypted = imported.ExportEncryptedPkcs8PrivateKey(password, pbe);
                return DCCCompositeKey.ImportEncryptedPkcs8PrivateKey(password, encrypted, provider);
            }
        }
        finally
        {
            CryptographicOperations.ZeroMemory(password);
        }
    }

    private record Vector(byte[] m, byte[] ctx, byte[] spki, byte[] s, byte[] sWithContext);

    internal static object KnownAnswer(string profile, string input, bool adapter, CompositeSignatureProvider provider)
    {
        var vector = JsonSerializer.Deserialize<Vector>(input)!;
        if (adapter)
        {
            var fixture = new PortableComposite(profile);
            return new {
                empty = fixture.VerifyData(vector.m, vector.spki, vector.s, []),
                context = fixture.VerifyData(vector.m, vector.spki, vector.sWithContext, vector.ctx),
                mismatch = fixture.VerifyData(vector.m, vector.spki, vector.sWithContext, [])
            };
        }
        using var key = DCCCompositeKey.ImportSubjectPublicKeyInfo(vector.spki, provider);
        if (key.Algorithm != Resolve(profile)) throw new FormatException("Unexpected composite OID");
        return new {
            empty = key.VerifyData(vector.m, vector.s),
            context = key.VerifyData(vector.m, vector.sWithContext, vector.ctx),
            mismatch = key.VerifyData(vector.m, vector.sWithContext)
        };
    }

    internal static object Verify(string profile, string xml, string? spki, DCCSignaturePolicy policy,
                                  CompositeSignatureProvider provider, bool embeddedOnly = false)
    {
        if (embeddedOnly)
        {
            var embeddedResult = DCCCompositeKey.VerifyEmbedded(xml, provider, validateSchema: true, policy: policy);
            return new { valid = embeddedResult.AllValid && embeddedResult.Signatures.Count == 1
                                && embeddedResult.IsHybridProtected && embeddedResult.IsQuantumResistant,
                         errors = embeddedResult.Errors };
        }
        using var key = DCCCompositeKey.ImportSubjectPublicKeyInfo(Convert.FromBase64String(spki!), provider);
        if (DCCCompositeKey.GetProvider(key) != provider) throw new InvalidOperationException("Unexpected verification provider");
        if (key.Algorithm != Resolve(profile)) return new { valid = false };
        var result = DCCXmlSignature.Verify(xml, key, validateSchema: true, policy: policy);
        var embedded = result.AllValid && DCCCompositeKey.VerifyEmbedded(xml, provider, validateSchema: true, policy: policy).AllValid;
        return new { authenticated = result.Authenticated,
                     valid = result.AllValid && result.Signatures.Count == 1
                            && result.IsHybridProtected && result.IsQuantumResistant && embedded,
                     errors = result.Errors };
    }
}
