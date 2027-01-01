#pragma warning disable SYSLIB5006
using System.Diagnostics;
using System.Security.Cryptography;
using System.Text.Json;
using org.GraphDefined.Vanaheimr.DCC;

internal static class CryptoBenchmark
{
    private record Request(string profile, string policy, string xml, int warmup, int samples);

    private static byte[] Export(IDisposable key) => key switch
    {
        AsymmetricAlgorithm classical => classical.ExportPkcs8PrivateKey(),
        DCCEdDsaKey ed => ed.ExportPkcs8PrivateKey(),
        DCCPreHashKey hash => hash.ExportPkcs8PrivateKey(),
        MLDsa ml => ml.ExportPkcs8PrivateKey(),
        SlhDsa slh => slh.ExportPkcs8PrivateKey(),
        CompositeMLDsa composite => composite.ExportPkcs8PrivateKey(),
        _ => throw new ArgumentException("Unsupported benchmark key")
    };

    internal static void Run(CompositeSignatureProvider provider)
    {
        var request = JsonSerializer.Deserialize<Request>(Console.ReadLine()!)!;
        var parts = request.profile.Split('+');
        var policy = Enum.Parse<DCCSignaturePolicy>(request.policy);
        var cert = DigitalCalibrationCertificate.Parse(request.xml);
        var times = new Dictionary<string, List<long>>();
        string[]? keys = null;
        string? xml = null;
        byte[]? cose = null;
        Benchmark.Barrier("ready");
        for (int i = -request.warmup; i < request.samples; i++)
        {
            T Measure<T>(string name, Func<T> operation)
            {
                var start = Stopwatch.GetTimestamp();
                var result = operation();
                var elapsed = Stopwatch.GetTimestamp() - start;
                if (i >= 0)
                {
                    if (!times.TryGetValue(name, out var values)) times[name] = values = [];
                    values.Add((long)(elapsed * (1_000_000_000.0 / Stopwatch.Frequency)));
                }
                return result;
            }

            var resources = new Stack<IDisposable>();
            var privateBytes = new List<byte[]>();
            try
            {
                (DCCSigningCredential Credential, string Spki, IDisposable Key) Signer(string name, byte[]? data)
                {
                    var signer = McborDccTests.CreateSigner(name, provider, data);
                    resources.Push(signer.Key);
                    resources.Push(signer.Credential);
                    return signer;
                }
                var generated = Measure("generate", () => parts.Select(p => Signer(p, null)).ToArray());
                keys = generated.Select(s => s.Spki).ToArray();
                Measure("export", () =>
                {
                    foreach (var signer in generated) privateBytes.Add(Export(signer.Key));
                    return privateBytes.Count;
                });
                var imported = Measure("import", () => parts.Select((p, j) => Signer(p, privateBytes[j])).ToArray());
                if (!keys.SequenceEqual(imported.Select(s => s.Spki)))
                    throw new InvalidDataException("Imported SPKI mismatch");
                var trusted = parts.Select((part, j) =>
                {
                    var (pin, inner) = McborDccTests.ImportVerifier(part, Convert.FromBase64String(keys[j]), provider);
                    resources.Push(inner);
                    resources.Push(pin);
                    return pin;
                }).ToArray();
                var first = imported[0].Credential;
                xml = Measure("xmlSign", () =>
                {
                    var signed = DCCXmlSignature.SignToXmlString(cert.ToXDocument(), first, parts.Length == 2);
                    return parts.Length == 1 ? signed : DCCXmlSignature.AppendSignatureToXmlString(signed, imported[1].Credential);
                });
                var x = Measure("xmlVerify", () => DCCXmlSignature.Verify(xml, trustedKeys: trusted,
                    validateSchema: true, policy: policy));
                cose = Measure("coseSign", () => parts.Length == 1 ? DCCMcborSignature.Sign(cert, first)
                    : DCCMcborSignature.SignHybridDual(cert, first, imported[1].Credential));
                var c = Measure("coseVerify", () => DCCMcborSignature.Verify(cose, trustedKeys: trusted, policy: policy));
                if (!x.AllValid || !x.Authenticated || x.Signatures.Count != parts.Length ||
                    !c.AllValid || !c.Authenticated || c.Signatures.Count != parts.Length)
                    throw new InvalidDataException("Unauthenticated benchmark output");
            }
            finally
            {
                foreach (var data in privateBytes) CryptographicOperations.ZeroMemory(data);
                foreach (var item in resources) item.Dispose();
            }
        }
        Benchmark.Barrier("done");
        Console.WriteLine(JsonSerializer.Serialize(new { times, keys, xml, cose }));
    }
}
