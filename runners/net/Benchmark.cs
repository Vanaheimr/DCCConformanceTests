using System.Diagnostics;
using System.Text;
using System.Text.Json;
using org.GraphDefined.Vanaheimr.DCC;

internal static class Benchmark
{
    private record Request(string operation, byte[] input, int warmup, int samples);

    internal static void Barrier(string name)
    {
        Console.WriteLine(name);
        if (Console.ReadLine() is null)
            throw new EndOfStreamException("Benchmark controller disconnected.");
    }

    internal static void Run()
    {
        var request = JsonSerializer.Deserialize<Request>(Console.ReadLine()!)!;
        var xml = request.operation.StartsWith("xml-", StringComparison.Ordinal)
            ? Encoding.UTF8.GetString(request.input) : "";
        byte[] ConvertDocument() => request.operation switch
        {
            "xml-xml" => Encoding.UTF8.GetBytes(DigitalCalibrationCertificate.Parse(xml, validateSchema: true).ToCanonicalXmlString()),
            "xml-mcbor" => DigitalCalibrationCertificate.Parse(xml, validateSchema: true).ToMcborBytes(),
            "mcbor-xml" => Encoding.UTF8.GetBytes(DigitalCalibrationCertificate.FromMcborBytes(request.input).ToCanonicalXmlString()),
            "mcbor-mcbor" => DigitalCalibrationCertificate.FromMcborBytes(request.input).ToMcborBytes(),
            _ => throw new ArgumentException("Unknown benchmark.")
        };

        var times = new long[request.samples];
        byte[]? reference = null;
        Barrier("ready");
        for (var i = -request.warmup; i < request.samples; i++)
        {
            var start = Stopwatch.GetTimestamp();
            var bytes = ConvertDocument();
            var ticks = Stopwatch.GetTimestamp() - start;
            if (i >= 0)
                times[i] = (long)(ticks * (1_000_000_000.0 / Stopwatch.Frequency));
            reference ??= bytes;
            if (!bytes.AsSpan().SequenceEqual(reference))
                throw new InvalidDataException("Inconsistent benchmark output.");
        }
        Barrier("done");
        Console.WriteLine(JsonSerializer.Serialize(new { samplesNs = times, output = reference }));
    }
}
