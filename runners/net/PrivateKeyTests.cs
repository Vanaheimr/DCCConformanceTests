#pragma warning disable SYSLIB5006 // SlhDsa and CompositeMLDsa are experimental in .NET 11.
using System.Formats.Asn1;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Security.Cryptography.Pkcs;
using System.Text.Json;
using org.GraphDefined.Vanaheimr.DCC;

internal static partial class SignatureTests
{
    // Test-only password and comparison key are generated per exchange and passed via stdin.
    private sealed record Exchange(string password, string challenge, string? pem, string? xml, bool coSign = false);

    // Windows CNG can re-export the same RSA private exponent in a different representation.
    // Report the input tag separately, and only if every other field survived unchanged.
    private static string? RsaInputTag(Exchange request, byte[] exported, byte[] challenge, bool composite)
    {
        var pem = request.pem.AsSpan();
        var encrypted = Convert.FromBase64String(pem[PemEncoding.Find(pem).Base64Data].ToString());
        var input = Pkcs8PrivateKeyInfo.DecryptAndDecode(request.password, encrypted, out _);
        try
        {
            var output = Pkcs8PrivateKeyInfo.Decode(exported, out var read, skipCopy: true);
            static bool ParametersValid(Pkcs8PrivateKeyInfo key, bool composite) =>
                composite ? !key.AlgorithmParameters.HasValue :
                key.AlgorithmId.Value == "1.2.840.113549.1.1.1" &&
                key.AlgorithmParameters is { } parameters && parameters.Span.SequenceEqual("\x05\0"u8);
            if (read != exported.Length || input.AlgorithmId.Value != output.AlgorithmId.Value ||
                !ParametersValid(input, composite) || !ParametersValid(output, composite) ||
                input.Attributes.Count != 0 || output.Attributes.Count != 0)
                throw new CryptographicException("Unexpected RSA PKCS#8 envelope.");

            var before = input.PrivateKeyBytes;
            var after = output.PrivateKeyBytes;
            if (CryptographicOperations.FixedTimeEquals(before.Span, after.Span))
                return null;
            if (composite)
            {
                if (!CryptographicOperations.FixedTimeEquals(before.Span[..32], after.Span[..32]))
                    throw new CryptographicException("ML-DSA seed changed.");
                before = before[32..];
                after = after[32..];
            }

            static AsnReader RsaFields(ReadOnlyMemory<byte> key)
            {
                var reader = new AsnReader(key, AsnEncodingRules.DER);
                var fields = reader.ReadSequence();
                reader.ThrowIfNotEmpty();
                return fields;
            }

            var left = RsaFields(before);
            var right = RsaFields(after);
            // PKCS#1 RSAPrivateKey: version, n, e, d, p, q, dP, dQ, qInv.
            for (var i = 0; i < 9; i++)
            {
                var equal = CryptographicOperations.FixedTimeEquals(left.ReadIntegerBytes().Span, right.ReadIntegerBytes().Span);
                if (!equal && i != 3)
                    throw new CryptographicException("Unexpected change to RSA parameters.");
            }
            left.ThrowIfNotEmpty();
            right.ThrowIfNotEmpty();

            // Require the complete re-export, including d, to match the platform's own encoding.
            using var rsa = RSA.Create();
            rsa.ImportRSAPrivateKey(before.Span, out var consumed);
            var normalized = rsa.ExportRSAPrivateKey();
            try
            {
                if (consumed != before.Length || !CryptographicOperations.FixedTimeEquals(normalized, after.Span))
                    throw new CryptographicException("Unexpected RSA re-export.");
            }
            finally { CryptographicOperations.ZeroMemory(normalized); }

            var der = input.Encode();
            try { return Convert.ToBase64String(HMACSHA256.HashData(challenge, der)); }
            finally { CryptographicOperations.ZeroMemory(der); }
        }
        finally
        {
            if (MemoryMarshal.TryGetArray(input.PrivateKeyBytes, out var bytes))
                CryptographicOperations.ZeroMemory(bytes.AsSpan());
        }
    }

    private static byte[] DecryptEdPkcs8(string pem, string password)
    {
        var fields = PemEncoding.Find(pem);
        if (pem[fields.Label] != "ENCRYPTED PRIVATE KEY") throw new CryptographicException("Expected encrypted PKCS#8.");
        var encrypted = Convert.FromBase64String(pem[fields.Base64Data]);
        var info = Pkcs8PrivateKeyInfo.DecryptAndDecode(password, encrypted, out var read);
        try
        {
            if (read != encrypted.Length || info.AlgorithmParameters.HasValue || info.Attributes.Count != 0)
                throw new CryptographicException("Unexpected EdDSA PKCS#8 envelope.");
            return info.Encode();
        }
        finally
        {
            if (MemoryMarshal.TryGetArray(info.PrivateKeyBytes, out var bytes))
                CryptographicOperations.ZeroMemory(bytes.AsSpan());
        }
    }

    internal static object ExchangePrivateKey(string profile, string input, CompositeSignatureProvider provider, bool importing)
    {
        var request = JsonSerializer.Deserialize<Exchange>(input)!;
        var certificate = importing ? DigitalCalibrationCertificate.Parse(request.xml!) : null;
        var pbe = new PbeParameters(PbeEncryptionAlgorithm.Aes256Cbc, HashAlgorithmName.SHA256, 1000);

        object Result(byte[] spki, string? pem, string? xml, byte[] der, Func<DCCSigningCredential> credential)
        {
            try
            {
                var challenge = Convert.FromBase64String(request.challenge);
                var tag = HMACSHA256.HashData(challenge, der);
                // Encrypt the same portable DER that we compare. Windows CNG's direct encrypted
                // ECDSA export adds a KeyUsage attribute and repeats the curve in ECPrivateKey.
                if (!importing && pem == null)
                {
                    var pkcs8 = Pkcs8PrivateKeyInfo.Decode(der, out var read, skipCopy: true);
                    if (read != der.Length) throw new CryptographicException("Trailing private key data.");
                    pem = PemEncoding.WriteString("ENCRYPTED PRIVATE KEY", pkcs8.Encrypt(request.password, pbe));
                }
                var rsaInputTag = importing && OperatingSystem.IsWindows() && profile.Contains("rsa", StringComparison.Ordinal)
                    ? RsaInputTag(request, der, challenge, profile.StartsWith("mldsa", StringComparison.Ordinal)) : null;
                string? cose = null;
                if (certificate != null)
                {
                    using var signer = credential();
                    cose = Convert.ToHexStringLower(DCCMcborSignature.Sign(certificate, signer));
                }
                return new { spki = Convert.ToBase64String(spki), tag = Convert.ToBase64String(tag), rsaInputTag, pem, xml, cose };
            }
            finally
            {
                CryptographicOperations.ZeroMemory(der);
            }
        }

        if (profile.StartsWith("ml-dsa-", StringComparison.Ordinal))
        {
            using var key = importing
                ? MLDsa.ImportFromEncryptedPem(request.pem!, request.password)
                : GenerateMLDsa(profile);
            if (key.Algorithm != MLAlgorithm(profile))
                throw new CryptographicException("Unexpected ML-DSA parameter set.");
            return Result(key.ExportSubjectPublicKeyInfo(),
                importing ? null : key.ExportEncryptedPkcs8PrivateKeyPem(request.password, pbe),
                certificate?.SignToXmlString(key, allowCoSignatures: request.coSign), key.ExportPkcs8PrivateKey(),
                () => DCCSigningCredential.FromMLDsa(key));
        }

        if (profile is "p256" or "p384" or "p521")
        {
            using var key = importing ? ECDsa.Create() : GenerateECDsa(profile);
            if (importing) key.ImportFromEncryptedPem(request.pem, request.password);
            if (key.ExportParameters(false).Curve.Oid.Value != EcCurve(profile).Oid.Value)
                throw new CryptographicException("Unexpected ECDSA curve.");
            return Result(key.ExportSubjectPublicKeyInfo(), null,
                certificate?.SignToXmlString(key, allowCoSignatures: request.coSign), key.ExportPkcs8PrivateKey(),
                () => DCCSigningCredential.FromECDsa(key));
        }

        if (profile is "ed25519" or "ed448")
        {
            var algorithm = EdAlgorithm(profile);
            var der = importing ? DecryptEdPkcs8(request.pem!, request.password) : null;
            try
            {
                using var key = der == null ? DCCPortableEdDsa.GenerateKey(algorithm) : DCCPortableEdDsa.ImportPkcs8PrivateKey(der);
                if (key.Algorithm != algorithm) throw new CryptographicException("Unexpected EdDSA algorithm.");
                return Result(key.ExportSubjectPublicKeyInfo(), null,
                    certificate?.SignToXmlString(key, allowCoSignatures: request.coSign), key.ExportPkcs8PrivateKey(),
                    () => DCCSigningCredential.FromEdDsa(key));
            }
            finally
            {
                if (der != null) CryptographicOperations.ZeroMemory(der);
            }
        }

        if (IsRsa(profile))
        {
            using var key = importing ? RSA.Create() : RSA.Create(3072);
            if (importing) key.ImportFromEncryptedPem(request.pem, request.password);
            if (key.KeySize != 3072) throw new CryptographicException("Expected RSA-3072.");
            var (hash, padding) = RsaParameters(profile);
            var xml = certificate?.SignToXmlString(key, hash, padding, allowCoSignatures: request.coSign);
            return Result(key.ExportSubjectPublicKeyInfo(),
                importing ? null : key.ExportEncryptedPkcs8PrivateKeyPem(request.password, pbe),
                xml, key.ExportPkcs8PrivateKey(),
                () => DCCSigningCredential.FromRSA(key, hash, padding));
        }

        if (profile.StartsWith("mldsa", StringComparison.Ordinal))
        {
            var algorithm = CompositeFixtures.Resolve(profile);
            using var key = importing
                ? DCCCompositeKey.ImportFromEncryptedPem(request.pem, request.password, provider)
                : DCCCompositeKey.GenerateKey(algorithm, provider);
            if (key.Algorithm != algorithm || DCCCompositeKey.GetProvider(key) != provider)
                throw new CryptographicException("Unexpected composite profile or provider.");
            return Result(key.ExportSubjectPublicKeyInfo(),
                importing ? null : key.ExportEncryptedPkcs8PrivateKeyPem(request.password, pbe),
                certificate?.SignToXmlString(key), key.ExportPkcs8PrivateKey(),
                () => DCCSigningCredential.FromCompositeMLDsa(key));
        }

        if (profile.StartsWith("slh-dsa-", StringComparison.Ordinal))
        {
            var algorithm = SlhAlgorithm(profile);
            var expected = SlhProvider(provider);
            using var key = importing
                ? DCCSlhDsaKey.ImportFromEncryptedPem(request.pem, request.password, expected)
                : DCCSlhDsaKey.GenerateKey(algorithm, expected);
            if (key.Algorithm != algorithm || DCCSlhDsaKey.GetProvider(key) != expected)
                throw new CryptographicException("Unexpected SLH-DSA profile or provider.");
            return Result(key.ExportSubjectPublicKeyInfo(),
                importing ? null : key.ExportEncryptedPkcs8PrivateKeyPem(request.password, pbe),
                certificate?.SignToXmlString(key), key.ExportPkcs8PrivateKey(),
                () => DCCSigningCredential.FromSlhDsa(key));
        }

        if (profile.StartsWith("hash-slh-dsa-", StringComparison.Ordinal))
        {
            var algorithm = SlhAlgorithm(profile);
            var expected = SlhProvider(provider);
            using var key = importing
                ? DCCSlhDsaKey.ImportHashFromEncryptedPem(request.pem, request.password, expected)
                : DCCSlhDsaKey.GenerateHashKey(algorithm, expected);
            if (key.Algorithm != algorithm || DCCSlhDsaKey.GetProvider(key) != expected)
                throw new CryptographicException("Unexpected HashSLH-DSA profile or provider.");
            return Result(key.ExportSubjectPublicKeyInfo(),
                importing ? null : key.ExportEncryptedPkcs8PrivateKeyPem(request.password, pbe),
                certificate?.SignToXmlString(key), key.ExportPkcs8PrivateKey(),
                () => DCCSigningCredential.FromHashSlhDsa(key));
        }

        var ml = HashMLAlgorithm(profile);
        var mlProvider = MlProvider(provider);
        using var hashMl = importing
            ? DCCMLDsaKey.ImportHashFromEncryptedPem(request.pem, request.password, mlProvider)
            : DCCMLDsaKey.GenerateHashKey(ml, mlProvider);
        if (hashMl.Algorithm != ml || DCCMLDsaKey.GetProvider(hashMl) != mlProvider)
            throw new CryptographicException("Unexpected HashML-DSA profile or provider.");
        return Result(hashMl.ExportSubjectPublicKeyInfo(),
            importing ? null : hashMl.ExportEncryptedPkcs8PrivateKeyPem(request.password, pbe),
            certificate?.SignToXmlString(hashMl), hashMl.ExportPkcs8PrivateKey(),
            () => DCCSigningCredential.FromHashMLDsa(hashMl));
    }
}
