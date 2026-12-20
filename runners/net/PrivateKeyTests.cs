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
    private sealed record Exchange(string password, string challenge, string? pem, string? xml);

    // Windows CNG can re-export the same RSA private exponent in a different representation.
    // Report the input tag separately, and only if every other field survived unchanged.
    private static string? RsaInputTag(Exchange request, byte[] exported, byte[] challenge)
    {
        var pem = request.pem.AsSpan();
        var encrypted = Convert.FromBase64String(pem[PemEncoding.Find(pem).Base64Data].ToString());
        var input = Pkcs8PrivateKeyInfo.DecryptAndDecode(request.password, encrypted, out _);
        try
        {
            var output = Pkcs8PrivateKeyInfo.Decode(exported, out var read, skipCopy: true);
            if (read != exported.Length || input.AlgorithmId.Value != output.AlgorithmId.Value ||
                input.AlgorithmParameters.HasValue || output.AlgorithmParameters.HasValue ||
                input.Attributes.Count != 0 || output.Attributes.Count != 0)
                throw new CryptographicException("Unexpected composite PKCS#8 envelope.");

            var before = input.PrivateKeyBytes;
            var after = output.PrivateKeyBytes;
            if (CryptographicOperations.FixedTimeEquals(before.Span, after.Span))
                return null;
            if (!CryptographicOperations.FixedTimeEquals(before.Span[..32], after.Span[..32]))
                throw new CryptographicException("ML-DSA seed changed.");

            static AsnReader RsaFields(ReadOnlyMemory<byte> key)
            {
                var reader = new AsnReader(key[32..], AsnEncodingRules.DER);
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
            rsa.ImportRSAPrivateKey(before.Span[32..], out var consumed);
            var normalized = rsa.ExportRSAPrivateKey();
            try
            {
                if (consumed != before.Length - 32 || !CryptographicOperations.FixedTimeEquals(normalized, after.Span[32..]))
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

    internal static object ExchangePrivateKey(string profile, string input, CompositeSignatureProvider provider, bool importing)
    {
        var request = JsonSerializer.Deserialize<Exchange>(input)!;
        var certificate = importing ? DigitalCalibrationCertificate.Parse(request.xml!) : null;
        var pbe = new PbeParameters(PbeEncryptionAlgorithm.Aes256Cbc, HashAlgorithmName.SHA256, 1000);

        object Result(byte[] spki, string? pem, string? xml, byte[] der)
        {
            try
            {
                var challenge = Convert.FromBase64String(request.challenge);
                var tag = HMACSHA256.HashData(challenge, der);
                var rsaInputTag = importing && OperatingSystem.IsWindows() && profile.Contains("-rsa", StringComparison.Ordinal)
                    ? RsaInputTag(request, der, challenge) : null;
                return new { spki = Convert.ToBase64String(spki), tag = Convert.ToBase64String(tag), rsaInputTag, pem, xml };
            }
            finally
            {
                CryptographicOperations.ZeroMemory(der);
            }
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
                certificate?.SignToXmlString(key), key.ExportPkcs8PrivateKey());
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
                certificate?.SignToXmlString(key), key.ExportPkcs8PrivateKey());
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
                certificate?.SignToXmlString(key), key.ExportPkcs8PrivateKey());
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
            certificate?.SignToXmlString(hashMl), hashMl.ExportPkcs8PrivateKey());
    }
}
