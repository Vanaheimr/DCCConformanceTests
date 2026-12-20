using System.Security.Cryptography;
using System.Xml.Linq;
using org.GraphDefined.Vanaheimr.DCC;

// Private-key exchange only. The pinned DCC.NET XML signer selects RSA-SHA256.
internal static class RsaFixtures
{
    internal static bool Supports(string profile) => profile is
        "rsa-sha384" or "rsa-sha512" or "sha256-rsa-MGF1" or "sha384-rsa-MGF1" or "sha512-rsa-MGF1";

    private static (string Uri, HashAlgorithmName Hash, RSASignaturePadding Padding) Parameters(string profile)
    {
        if (!Supports(profile)) throw new ArgumentException(nameof(profile));
        var hash = profile switch
        {
            "sha256-rsa-MGF1" => HashAlgorithmName.SHA256,
            "rsa-sha384" or "sha384-rsa-MGF1" => HashAlgorithmName.SHA384,
            _ => HashAlgorithmName.SHA512
        };
        return profile.EndsWith("MGF1", StringComparison.Ordinal)
            ? ("http://www.w3.org/2007/05/xmldsig-more#" + profile, hash, RSASignaturePadding.Pss)
            : ("http://www.w3.org/2001/04/xmldsig-more#" + profile, hash, RSASignaturePadding.Pkcs1);
    }

    internal static string Sign(DigitalCalibrationCertificate certificate, string profile, RSA key)
    {
        var (uri, hash, padding) = Parameters(profile);
        var root = certificate.ToXDocument().Root!;
        var info = EdFixtures.Info(root, uri, hash, false);
        var signature = key.SignData(EdFixtures.Canonical(info), hash, padding);
        return EdFixtures.Attach(root, info, signature, Convert.ToBase64String(key.ExportSubjectPublicKeyInfo()));
    }

    internal static bool Verify(XDocument document, string profile, string spki)
    {
        if (!DCCSchema.Validate(document).IsValid) return false;
        var (uri, hash, padding) = Parameters(profile);
        XNamespace ds = "http://www.w3.org/2000/09/xmldsig#";
        var root = document.Root!;
        var block = root.Descendants(ds + "Signature").Single();
        if (block.Parent != root) return false;
        var actual = EdFixtures.Canonical(block.Elements(ds + "SignedInfo").Single());
        var signature = Convert.FromBase64String(block.Elements(ds + "SignatureValue").Single().Value);
        block.Remove();
        if (!actual.SequenceEqual(EdFixtures.Canonical(EdFixtures.Info(root, uri, hash, false)))) return false;
        using var key = RSA.Create();
        var bytes = Convert.FromBase64String(spki);
        key.ImportSubjectPublicKeyInfo(bytes, out var read);
        return read == bytes.Length && key.KeySize == 3072 && key.VerifyData(actual, signature, hash, padding);
    }
}
