using System.Security.Cryptography;
using System.Text.Json;
using Org.BouncyCastle.Asn1.X509;
using Org.BouncyCastle.Crypto;
using Org.BouncyCastle.Crypto.Generators;
using Org.BouncyCastle.Crypto.Parameters;
using Org.BouncyCastle.Security;
using Org.BouncyCastle.X509;
using org.GraphDefined.Vanaheimr.COSE;
using org.GraphDefined.Vanaheimr.DCC;
using org.GraphDefined.Vanaheimr.MetrologicalCBOR;

internal static class CoseNetInteropTests
{
    private static COSEAlgorithm ResolveAlgorithm(string alg) => alg switch
    {
        "p256" => new COSEAlgorithm(-7),
        "p384" => new COSEAlgorithm(-35),
        "p521" => new COSEAlgorithm(-36),
        "ed25519" or "ed448" => new COSEAlgorithm(-8),
        "rsa-sha256" => new COSEAlgorithm(-257),
        "rsa-sha384" => new COSEAlgorithm(-258),
        "rsa-sha512" => new COSEAlgorithm(-259),
        "sha256-rsa-MGF1" => new COSEAlgorithm(-37),
        "sha384-rsa-MGF1" => new COSEAlgorithm(-38),
        "sha512-rsa-MGF1" => new COSEAlgorithm(-39),
        "ml-dsa-44" => new COSEAlgorithm(-48),
        "ml-dsa-65" => new COSEAlgorithm(-49),
        "ml-dsa-87" => new COSEAlgorithm(-50),
        "mldsa44-ed25519-sha512" => new COSEAlgorithm(-58),
        _ => throw new ArgumentException($"Unsupported COSE.NET algorithm '{alg}'.")
    };

    private static (AsymmetricKeyParameter PrivateKey, byte[] Spki, COSEAlgorithm Alg) GenerateKey(string alg)
    {
        var coseAlg = ResolveAlgorithm(alg);
        if (alg == "mldsa44-ed25519-sha512")
        {
            var priv = CompositeMLDsaPrivateKeyParameters.Generate(CompositeMLDsaParameters.MLDsa44Ed25519);
            var spki = priv.GetPublicKey().ToSubjectPublicKeyInfo().GetDerEncoded();
            return (priv, spki, coseAlg);
        }
        if (alg.StartsWith("ml-dsa-", StringComparison.Ordinal))
        {
            var param = alg switch
            {
                "ml-dsa-44" => MLDsaParameters.ml_dsa_44,
                "ml-dsa-65" => MLDsaParameters.ml_dsa_65,
                "ml-dsa-87" => MLDsaParameters.ml_dsa_87,
                _ => throw new ArgumentException(alg)
            };
            var kp = param.NewKeyPair();
            var spki = SubjectPublicKeyInfoFactory.CreateSubjectPublicKeyInfo(kp.Public).GetDerEncoded();
            return (kp.Private, spki, coseAlg);
        }
        if (alg == "ed25519")
        {
            var gen = new Ed25519KeyPairGenerator();
            gen.Init(new Ed25519KeyGenerationParameters(new SecureRandom()));
            var kp = gen.GenerateKeyPair();
            return (kp.Private, SubjectPublicKeyInfoFactory.CreateSubjectPublicKeyInfo(kp.Public).GetDerEncoded(), coseAlg);
        }
        if (alg == "ed448")
        {
            var gen = new Ed448KeyPairGenerator();
            gen.Init(new Ed448KeyGenerationParameters(new SecureRandom()));
            var kp = gen.GenerateKeyPair();
            return (kp.Private, SubjectPublicKeyInfoFactory.CreateSubjectPublicKeyInfo(kp.Public).GetDerEncoded(), coseAlg);
        }
        if (alg.Contains("rsa", StringComparison.Ordinal))
        {
            using var rsa = RSA.Create(3072);
            var pkcs8 = rsa.ExportPkcs8PrivateKey();
            try
            {
                return (PrivateKeyFactory.CreateKey(pkcs8), rsa.ExportSubjectPublicKeyInfo(), coseAlg);
            }
            finally
            {
                CryptographicOperations.ZeroMemory(pkcs8);
            }
        }
        using var ec = ECDsa.Create(alg switch
        {
            "p256" => ECCurve.NamedCurves.nistP256,
            "p384" => ECCurve.NamedCurves.nistP384,
            "p521" => ECCurve.NamedCurves.nistP521,
            _ => throw new ArgumentException(alg)
        });
        var ecPkcs8 = ec.ExportPkcs8PrivateKey();
        try
        {
            return (PrivateKeyFactory.CreateKey(ecPkcs8), ec.ExportSubjectPublicKeyInfo(), coseAlg);
        }
        finally
        {
            CryptographicOperations.ZeroMemory(ecPkcs8);
        }
    }

    private static AsymmetricKeyParameter ImportPublicKey(string alg, byte[] spki)
    {
        if (alg == "mldsa44-ed25519-sha512")
        {
            if (!CompositeMLDsaX509.TryParsePublicKey(SubjectPublicKeyInfo.GetInstance(spki), out var compPub) || compPub is null)
                throw new CryptographicException("Invalid CompositeMLDsa-44-Ed25519 SPKI.");
            return compPub;
        }
        return PublicKeyFactory.CreateKey(spki);
    }

    internal static object Sign(string profile, string xmlInput)
    {
        var payloadBytes = DigitalCalibrationCertificate.Parse(xmlInput).ToMcborBytes();
        var bodyProtected = new COSEHeaders((CBORValue.FromInt64(3), CBORValue.FromText(DCCMcborSignature.ContentType)));
        var parts = profile.Split('+');
        var keys = new List<string>(parts.Length);

        var (priv0, spki0, alg0) = GenerateKey(parts[0]);
        keys.Add(Convert.ToBase64String(spki0));
        var cose = COSESign.Sign(
            Payload: payloadBytes,
            PrivateKey: priv0,
            SignatureProtectedHeader: COSEHeaders.Create(alg0),
            SignatureUnprotectedHeader: new COSEHeaders((CBORValue.FromText("spki"), CBORValue.FromBytes(spki0))),
            BodyProtectedHeader: bodyProtected,
            CanonicalizePayload: false);

        for (var i = 1; i < parts.Length; i++)
        {
            var (privI, spkiI, algI) = GenerateKey(parts[i]);
            keys.Add(Convert.ToBase64String(spkiI));
            cose = cose.AddSignature(
                PrivateKey: privI,
                SignatureProtectedHeader: COSEHeaders.Create(algI),
                SignatureUnprotectedHeader: new COSEHeaders((CBORValue.FromText("spki"), CBORValue.FromBytes(spkiI))));
        }

        var encoded = cose.ToByteArray(CBORWriterOptions.Canonical);
        return new { hex = Convert.ToHexStringLower(encoded), keys };
    }

    private sealed record VerifyRequest(string profile, string hex, string[] keys);

    internal static object Verify(string json)
    {
        var req = JsonSerializer.Deserialize<VerifyRequest>(json)!;
        var bytes = Convert.FromHexString(req.hex);
        var parts = req.profile.Split('+');

        if (!COSESign.TryParse(bytes, out var cose, out var parseErr) || cose is null)
            return new { valid = false, error = parseErr };

        if (!cose.IsTagged || cose.Payload is null)
            return new { valid = false, error = "Expected tagged COSE_Sign with embedded payload." };

        if (cose.ProtectedHeader.ContentType is not { Kind: CBORValueKind.TextString } ct ||
            ct.AsText() != DCCMcborSignature.ContentType)
        {
            return new { valid = false, error = "Unexpected COSE_Sign content_type." };
        }

        if (cose.Signatures.Count != parts.Length || req.keys.Length != parts.Length)
            return new { valid = false, error = "Mismatched signature or key count." };

        _ = DigitalCalibrationCertificate.FromMcborBytes(cose.Payload);

        for (var i = 0; i < parts.Length; i++)
        {
            var pubKey = ImportPublicKey(parts[i], Convert.FromBase64String(req.keys[i]));
            if (!cose.Verify(cose.Signatures[i], pubKey, out var verErr))
                return new { valid = false, error = verErr };
        }

        return new { valid = true };
    }
}
