#pragma warning disable SYSLIB5006 // SlhDsa is experimental in .NET 11.
using System.Security.Cryptography;
using System.Text.Json;
using org.GraphDefined.Vanaheimr.DCC;

internal static partial class SignatureTests
{
    // Test-only password and comparison key are generated per exchange and passed via stdin.
    private sealed record Exchange(string password, string challenge, string? pem, string? xml);

    internal static object ExchangePrivateKey(string profile, string input, CompositeSignatureProvider provider, bool importing)
    {
        var request = JsonSerializer.Deserialize<Exchange>(input)!;
        var certificate = importing ? DigitalCalibrationCertificate.Parse(request.xml!) : null;
        var pbe = new PbeParameters(PbeEncryptionAlgorithm.Aes256Cbc, HashAlgorithmName.SHA256, 1000);

        object Result(byte[] spki, string? pem, string? xml, byte[] der)
        {
            try
            {
                var tag = HMACSHA256.HashData(Convert.FromBase64String(request.challenge), der);
                return new { spki = Convert.ToBase64String(spki), tag = Convert.ToBase64String(tag), pem, xml };
            }
            finally
            {
                CryptographicOperations.ZeroMemory(der);
            }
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
