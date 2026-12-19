using System.Globalization;
using System.Text;
using System.Text.Json;
using System.Xml;
using System.Xml.Linq;
using org.GraphDefined.Vanaheimr.DCC;
using org.GraphDefined.Vanaheimr.MetrologicalCBOR;

Console.InputEncoding = Console.OutputEncoding = new UTF8Encoding(false);
CultureInfo.CurrentCulture = CultureInfo.InvariantCulture;
var inputs = JsonSerializer.Deserialize<Dictionary<string, string>>(Console.In.ReadToEnd())!;
var results = new Dictionary<string, object>();
var adapter = args.Contains("--adapter");
var edAdapter = args.Contains("--ed-adapter");
var provider = args.Contains("--portable") ? CompositeSignatureProvider.Portable : CompositeSignatureProvider.DotNet;
foreach (var (name, input) in inputs)
{
    try
    {
        if (args.Contains("--providers"))
        {
            results[name] = CompositeFixtures.Providers(name);
            continue;
        }
        if (args.Contains("--kat"))
        {
            results[name] = CompositeFixtures.KnownAnswer(name, input, adapter, provider);
            continue;
        }
        if (args.Contains("--sign") || args.Contains("--verify"))
        {
            results[name] = args.Contains("--sign")
                ? SignatureTests.Sign(name, input, adapter, edAdapter, provider)
                : SignatureTests.Verify(input, adapter, edAdapter, provider);
            continue;
        }
        if (args.Contains("--decode"))
        {
            var reading = DSIReal.FromMetrologicalValue(MetrologicalValue.Parse(Convert.FromHexString(input)));
            results[name] = new { reading = Reading(reading) };
            continue;
        }
        if (args.Contains("--curve"))
        {
            var curve = DCCCalibrationCurve.FromMetrologicalVectors(
                [MetrologicalValue.Parse("(100.00 ±0.02) V, k=2, p=0.95, dist=normal"),
                 MetrologicalValue.Parse("(300.00 ±0.06) V, k=2, p=0.95, dist=normal"),
                 MetrologicalValue.Parse("(500.00 ±0.08) V, k=2, p=0.95, dist=normal")],
                [MetrologicalValue.Parse("100.10 V"), MetrologicalValue.Parse("300.30 V"),
                 MetrologicalValue.Parse("500.10 V")]);
            var evaluation = curve.Evaluate(MetrologicalValue.Parse(input));
            results[name] = new { corrected = evaluation.CorrectedValue.Value.ToString(),
                                  correction = evaluation.AppliedCorrection.ToString(),
                                  uncertainty = evaluation.CombinedExpandedUncertainty.ToString() };
            continue;
        }

        using var stream = new MemoryStream(Encoding.UTF8.GetBytes(input));
        var streamValid = DCCSchema.Validate(stream).IsValid;
        using var reader = XmlReader.Create(new StringReader(input),
            new XmlReaderSettings { DtdProcessing = DtdProcessing.Prohibit, XmlResolver = null });
        var validation = DCCSchema.Validate(XDocument.Load(reader));
        if (!validation.IsValid || args.Contains("--validate"))
        {
            results[name] = new { valid = validation.IsValid, streamValid, errors = validation.Errors };
            continue;
        }
        var certificate = DigitalCalibrationCertificate.Parse(input);
        var groups = certificate.MeasurementResults.MeasurementResults;
        var readings = groups.SelectMany(group => group.Results)
                             .SelectMany(result => result.Data.Items)
                             .Select(item => item.Quantity?.Value.DSIQuantityValue)
                             .OfType<DSIReal>().ToArray();
        if (args.Contains("--encode"))
        {
            if (!readings.Single().TryToMetrologicalValue(out var value))
                throw new FormatException("No metrological value");
            results[name] = new { hex = Convert.ToHexStringLower(value.ToByteArray()) };
            continue;
        }
        if (args.Contains("--units"))
        {
            var reading = readings.Single();
            results[name] = new {
                volts = reading.TryToVolt(out var v) ? v.Value.ToString() : null,
                amperes = reading.TryToAmpere(out var a) ? a.Value.ToString() : null,
                watts = reading.TryToWatt(out var w) ? w.Value.ToString() : null
            };
            continue;
        }
        results[name] = new {
            valid = true,
            streamValid,
            xml = certificate.ToXmlString(),
            model = new {
                id = certificate.AdministrativeData.CoreData.UniqueIdentifier,
                counts = groups.Select(group => group.Results.Count),
                readings = readings.Select(Reading)
            }
        };
    }
    catch (Exception error)
    {
        results[name] = new { error = error.ToString() };
    }
}
Console.Write(JsonSerializer.Serialize(results));

static string[] Reading(DSIReal real) => [real.Value.ToString(CultureInfo.InvariantCulture), real.Unit.Text];
