using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Security.Cryptography.Pkcs;
using Org.BouncyCastle.Crypto;
using Org.BouncyCastle.Crypto.Parameters;
using Org.BouncyCastle.Security;
using Org.BouncyCastle.X509;
using org.GraphDefined.Vanaheimr.DCC;

internal static partial class EdFixtures
{
    internal static (byte[] Spki, string? Xml, byte[] Der) ExchangeKey(
        string profile, DigitalCalibrationCertificate? certificate, string? pem, string password)
    {
        var input = certificate == null ? null : Decrypt(pem!, password);
        try
        {
#if DCC_PORTABLE_EDDSA
            var algorithm = profile == "ed25519" ? DCCEdDsaAlgorithm.Ed25519 : DCCEdDsaAlgorithm.Ed448;
            using var key = input == null ? DCCPortableEdDsa.GenerateKey(algorithm) : DCCPortableEdDsa.ImportPkcs8PrivateKey(input);
            if (key.Algorithm != algorithm) throw new CryptographicException("Wrong EdDSA algorithm.");
            var spki = key.ExportSubjectPublicKeyInfo();
            byte[] Export() => key.ExportPkcs8PrivateKey();
            byte[] SignInfo(byte[] data) => key.SignData(data);
#else
            AsymmetricKeyParameter key = input != null ? PrivateKeyFactory.CreateKey(input) :
                profile == "ed25519" ? new Ed25519PrivateKeyParameters(new SecureRandom()) : new Ed448PrivateKeyParameters(new SecureRandom());
            AsymmetricKeyParameter pub = key switch
            {
                Ed25519PrivateKeyParameters sk when profile == "ed25519" => sk.GeneratePublicKey(),
                Ed448PrivateKeyParameters sk when profile == "ed448" => sk.GeneratePublicKey(),
                _ => throw new CryptographicException("Wrong EdDSA algorithm.")
            };
            var spki = SubjectPublicKeyInfoFactory.CreateSubjectPublicKeyInfo(pub).GetEncoded();
            // RFC 8410 seed-only PKCS#8, without the optional public key.
            byte[] Export()
            {
                var info = Org.BouncyCastle.Pkcs.PrivateKeyInfoFactory.CreatePrivateKeyInfo(key);
                return new Org.BouncyCastle.Asn1.Pkcs.PrivateKeyInfo(info.PrivateKeyAlgorithm, info.ParsePrivateKey()).GetEncoded();
            }
            byte[] SignInfo(byte[] data)
            {
                var signer = Signer(profile);
                signer.Init(true, key);
                signer.BlockUpdate(data);
                return signer.GenerateSignature();
            }
#endif
            if (certificate == null) return (spki, null, Export());
            var root = certificate.ToXDocument().Root!;
            var signedInfo = Info(root, profile, false);
            var xml = Attach(root, signedInfo, SignInfo(Canonical(signedInfo)), Convert.ToBase64String(spki));
            return (spki, xml, Export());
        }
        finally
        {
            if (input != null) CryptographicOperations.ZeroMemory(input);
        }
    }

    private static byte[] Decrypt(string pem, string password)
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
}
