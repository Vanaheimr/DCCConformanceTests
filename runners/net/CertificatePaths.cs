using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
using System.Text.Json;
using System.Xml.Linq;
using org.GraphDefined.Vanaheimr.DCC;

// Only public certificates, public enrolment keys and signed documents cross this boundary.
internal static class CertificatePaths
{
    internal static void Run(bool issue)
    {
        using var request = JsonDocument.Parse(Console.In.ReadToEnd());
        var data = request.RootElement;
        var output = new Dictionary<string, object>();
        if (issue) Issue(data, output);
        else foreach (var row in data.EnumerateObject())
        {
            var r = row.Value;
            var policy = new DCCCertificateTrust(r.GetProperty("anchors").EnumerateArray().Select(c => c.GetBytesFromBase64()),
                DateTimeOffset.FromUnixTimeSeconds(r.GetProperty("at").GetInt64()));
            output[row.Name] = r.TryGetProperty("xml", out var xml) ? policy.VerifyXml(xml.GetString()!)
                : policy.VerifyCose(r.GetProperty("cose").GetBytesFromBase64());
        }
        Console.Write(JsonSerializer.Serialize(output, JsonSerializerOptions.Web));
    }

    private static void Issue(JsonElement data, Dictionary<string, object> output)
    {
        var xml = data.GetProperty("xml").GetString()!;
        var doc = DigitalCalibrationCertificate.Parse(xml);
        var start = DateTimeOffset.Parse("2025-01-01T00:00:00Z");
        var end = start.AddYears(15);
        static ECDsa Key() => ECDsa.Create(ECCurve.NamedCurves.nistP256);
        static CertificateRequest Request(string name, ECDsa key, bool ca, bool sign = true, int depth = 1)
        {
            var req = new CertificateRequest("CN=" + name, key, HashAlgorithmName.SHA256);
            req.CertificateExtensions.Add(new X509BasicConstraintsExtension(ca, ca, ca ? depth : 0, true));
            req.CertificateExtensions.Add(new X509KeyUsageExtension(!sign ? X509KeyUsageFlags.KeyAgreement :
                ca ? X509KeyUsageFlags.KeyCertSign : X509KeyUsageFlags.DigitalSignature, true));
            return req;
        }
        using var rootKey = Key();
        using var wrongKey = Key();
        using var issuerKey = Key();
        using var signer = Key();
        using var root = Request("DCC Root",rootKey,true).CreateSelfSigned(start,end);
        using var other = Request("DCC Root",wrongKey,true).CreateSelfSigned(start,end);
        using var forbidden = Request("DCC Root",rootKey,true,false).Create(root,start,end,[7]);
        using var limited = Request("DCC Root",rootKey,true,true,0).CreateSelfSigned(start,end);
        using var issuer = Request("DCC Issuer",issuerKey,true,true,0).Create(root,start,end,[1]);
        using var ca = issuer.CopyWithPrivateKey(issuerKey);
        using var notCa = Request("DCC Issuer",issuerKey,false).Create(root,start,end,[2]);
        using var noSigning = Request("DCC Issuer",issuerKey,true,false).Create(root,start,end,[6]);
        using var leaf = Request("DCC Lab",signer,false).Create(ca,start.AddYears(1),end.AddYears(-1),[3]);
        using var wrongUse = Request("DCC Lab",signer,false,false).Create(ca,start,end,[4]);
        output["root"] = root.RawData;
        output["wrong"] = other.RawData;
        output["forbidden"] = forbidden.RawData;
        output["limited"] = limited.RawData;
        output["issuer"] = issuer.RawData;
        output["leaf"] = leaf.RawData;
        foreach (var key in data.GetProperty("keys").EnumerateObject())
        {
            using var pk = Key();
            pk.ImportSubjectPublicKeyInfo(key.Value.GetBytesFromBase64(),out _);
            using var issued = Request("DCC " + key.Name,pk,false).Create(ca,start,end,RandomNumberGenerator.GetBytes(16));
            output[key.Name] = issued.RawData;
        }
        void Sign(string name, X509Certificate2 certificate, params X509Certificate2[] issuers)
        {
            using var credential = DCCSigningCredential.FromECDsa(signer,certificate);
            credential.XmlIssuers = issuers;
            output[name] = new {
                xml = DCCXmlSignature.SignToXmlString(XDocument.Parse(xml, LoadOptions.PreserveWhitespace),credential),
                cose = DCCMcborSignature.SignWithCertificateChain(doc,credential,issuers,false)
            };
        }
        Sign("normal",leaf,issuer);
        Sign("included",leaf,issuer,root);
        Sign("incomplete",leaf);
        Sign("nonCA",leaf,notCa);
        Sign("issuerUsage",leaf,noSigning);
        Sign("usage",wrongUse,issuer);
        Sign("duplicate",leaf,issuer,issuer);
        Sign("reordered",leaf,root,issuer);
        var damaged = issuer.RawData;
        damaged[^1] ^= 1;
        using var broken = X509CertificateLoader.LoadCertificate(damaged);
        Sign("broken",leaf,broken);
        using var bound = DCCSigningCredential.FromECDsa(signer,leaf);
        bound.CertificateBinding = DCCCertificateBinding.X5T;
        output["x5t"] = DCCMcborSignature.SignWithCertificateChain(doc,bound,[issuer],false);
        bound.XmlIssuers = [issuer];
        var first = DCCXmlSignature.SignToXmlString(XDocument.Parse(xml, LoadOptions.PreserveWhitespace),bound,true);
        using var rsa = RSA.Create(2048);
        var req = new CertificateRequest("CN=RSA Lab", rsa, HashAlgorithmName.SHA256, RSASignaturePadding.Pkcs1);
        req.CertificateExtensions.Add(new X509BasicConstraintsExtension(false, false, 0, true));
        req.CertificateExtensions.Add(new X509KeyUsageExtension(X509KeyUsageFlags.DigitalSignature, true));
        using var rsaLeaf = req.Create(ca.SubjectName, X509SignatureGenerator.CreateForECDsa(issuerKey), start, end, [5]);
        using var second = DCCSigningCredential.FromRSA(rsa, rsaLeaf);
        second.XmlIssuers = [issuer];
        output["rsaLeaf"] = rsaLeaf.RawData;
        output["rsa"] = new {
            xml = DCCXmlSignature.SignToXmlString(XDocument.Parse(xml, LoadOptions.PreserveWhitespace), second),
            cose = DCCMcborSignature.SignWithCertificateChain(doc, second, [issuer], false)
        };
        output["multiple"] = DCCXmlSignature.AppendSignatureToXmlString(first,second);
        using var bare = DCCSigningCredential.FromECDsa(signer);
        output["mixed"] = DCCXmlSignature.AppendSignatureToXmlString(first,bare);
    }
}
