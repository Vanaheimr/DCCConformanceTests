using System.Globalization;
using System.Text.Json;
using System.Xml;
using System.Xml.Linq;
using org.GraphDefined.Vanaheimr.DCC;
using org.GraphDefined.Vanaheimr.MetrologicalCBOR;

internal static partial class ConformityTests
{
    private static XElement Read(string xml)
    {
        using var source = XmlReader.Create(new StringReader(xml),
            new XmlReaderSettings { DtdProcessing = DtdProcessing.Prohibit, XmlResolver = null });
        return XElement.Load(source);
    }

    private static object Item(DCCConformityResult r, XElement? export = null)
    {
        var result = new Dictionary<string, object?> {
            ["accepted"] = r.Accepted, ["pc"] = r.ConformanceProbability.ToString(),
            ["outside"] = r.NonconformanceProbability.ToString(),
            ["consumer"] = r.SpecificConsumerRisk?.ToString(), ["producer"] = r.SpecificProducerRisk?.ToString()
        };
        if (export != null) result["xml"] = export.ToString(SaveOptions.DisableFormatting);
        return result;
    }

    private static object Global(DCCGlobalRisks r) => new {
        pc = r.ConformanceProbability.ToString(), pa = r.AcceptanceProbability.ToString(),
        consumer = r.ConsumerRisk.ToString(), producer = r.ProducerRisk.ToString()
    };

    private static decimal Number(JsonElement e)
        => decimal.Parse(e.GetString()!, NumberStyles.Float, CultureInfo.InvariantCulture);

    private static DCCConformityLimits Limits(JsonElement e)
        => new(e.TryGetProperty("lower", out var lo) ? Number(lo) : null,
               e.TryGetProperty("upper", out var hi) ? Number(hi) : null);

    public static object Decision(string input)
    {
        using var document = JsonDocument.Parse(input);
        var d = document.RootElement;
        var joint = d.TryGetProperty("joint", out var j);
        if (joint && j.GetProperty("kind").GetString() != "dcc") return AssessJoint(j);
        if (d.TryGetProperty("xml", out var raw) && !DCCSchema.Validate(new XDocument(Read(raw.GetString()!))).IsValid)
            return new { rejected = true, errors = DCCSchematron.Validate(raw.GetString()!).Findings
                .Where(f => f.Role == "error").Select(f => f.Id) };
        var source = d.TryGetProperty("hex", out var hex)
            ? DigitalCalibrationCertificate.ParseAuto(Convert.FromHexString(hex.GetString()!))
            : DigitalCalibrationCertificate.Parse(d.GetProperty("xml").GetString()!);
        var quantities = source.MeasurementResults.MeasurementResults.SelectMany(g => g.Results)
            .SelectMany(r => r.Data.Items).Select(i => i.Quantity ?? throw new FormatException("Expected quantity")).ToArray();
        var admin = source.AdministrativeData;
        var capture = d.TryGetProperty("capture", out var c) && c.GetBoolean();
        try
        {
            DCCStatementMetaData[] statements;
            bool consistent;
            if (joint)
            {
                var jointRule = JointRule(j);
                var axes = j.GetProperty("individual").EnumerateArray().Select((t, i) =>
                    new DCCDecisionRule(new DCCConformity(Limits(t)), j.GetProperty("units")[i].GetString()!)).ToArray();
                statements = capture
                    ? [jointRule.CreateStatement(quantities), .. axes.Select((rule, i) => rule.CreateStatement([quantities[i]]))]
                    : admin.Statements!.ToArray();
                consistent = statements.Length == 1 + axes.Length && jointRule.Matches(statements[0], quantities) &&
                    axes.Select((rule, i) => rule.Matches(statements[i + 1], [quantities[i]])).All(x => x);
            }
            else
            {
                var t = Limits(d.GetProperty("tolerance"));
                var limits = d.TryGetProperty("guard", out var guard) ? DCCConformity.Guarded(t, Number(guard))
                    : new DCCConformity(t, d.TryGetProperty("acceptance", out var a) ? Limits(a) : null);
                var mode = Enum.Parse<DCCDecisionMode>(d.GetProperty("mode").GetString()!, true);
                var rule = new DCCDecisionRule(limits, d.GetProperty("unit").GetString()!, mode,
                    d.TryGetProperty("multiplier", out var r) ? Number(r) : null);
                statements = capture ? [rule.CreateStatement(quantities)] : admin.Statements!.ToArray();
                consistent = statements.Length == 1 && rule.Matches(statements[0], quantities);
            }
            var statement = statements[0];
            var cert = capture ? new DigitalCalibrationCertificate(
                new DCCAdministrativeData(admin.DccSoftware, admin.CoreData, admin.Items, admin.CalibrationLaboratory,
                    admin.ResponsiblePersons, admin.Customer, admin.RefTypeDefinitions, statements),
                source.MeasurementResults, source.ReportTitle, source.Comment, source.Document,
                source.SchemaVersion, schemaLocation: source.SchemaLocation) : source;
            var xml = cert.ToCanonicalXmlString();
            var semantic = DCCSchematron.Validate(capture || d.TryGetProperty("hex", out _) ? xml : d.GetProperty("xml").GetString()!);
            var result = new Dictionary<string, object?> {
                ["statuses"] = (statement.ConformityXmlList ?? [statement.Conformity!.Value])
                    .Select(x => JsonNamingPolicy.CamelCase.ConvertName(x.ToString())),
                ["convention"] = statement.Convention,
                ["consistent"] = consistent,
                ["valid"] = DCCSchema.Validate(new XDocument(Read(xml))).IsValid,
                ["errors"] = semantic.Findings.Where(f => f.Role == "error").Select(f => f.Id)
            };
            if (joint) result["individual"] = statements.Skip(1).Select(s => JsonNamingPolicy.CamelCase.ConvertName(s.Conformity!.Value.ToString()));
            if (capture)
            {
                result["xml"] = xml;
                result["hex"] = Convert.ToHexStringLower(cert.ToMcborBytes());
            }
            return result;
        }
        catch (ArgumentException) { return new { rejected = true }; }
    }

    public static object Run(string input)
    {
        using var document = JsonDocument.Parse(input);
        var data = document.RootElement;
        string Text(string name) => data.GetProperty(name).GetString()!;
        decimal N(string name) => Number(data.GetProperty(name));
        var kind = Text("kind");
        try
        {
            if (kind == "mpe")
            {
                var mpe = DCCCalibrationCurve.CheckMaximumPermissibleError(
                    MetrologicalValue.Parse(Text("live")), MetrologicalValue.Parse(Text("reference")),
                    1m, 0m, data.GetProperty("guarded").GetBoolean(), N("k"));
                return Item(DCCConformity.AssessMpeNormal(mpe, N("k")));
            }
            var tolerance = Limits(data.GetProperty("tolerance"));
            var rule = data.TryGetProperty("guard", out var guard)
                ? DCCConformity.Guarded(tolerance, Number(guard))
                : new DCCConformity(tolerance, data.TryGetProperty("acceptance", out var a) ? Limits(a) : null);
            var capture = data.TryGetProperty("capture", out var c) && c.GetBoolean();
            var root = data.TryGetProperty("xml", out var xml) ? Read(xml.GetString()!) : null;
            switch (kind)
            {
                case "capability":
                    try { return new { cm = rule.MeasurementCapabilityIndex(N("u")).ToString() }; }
                    catch (InvalidOperationException) { return new { rejected = true }; }
                case "interval":
                    var interval = root != null ? DSIReal.Parse(root) : new DSIReal(N("measured"), Text("unit"),
                        Uncertainty: new DSICoverageIntervalMU(N("u"), N("minimum"), N("maximum"), (double) N("p")));
                    var bounds = rule.AssessIntervalReading(interval, Text("unit"));
                    var report = new Dictionary<string, object> {
                        ["accepted"] = bounds.Accepted, ["low"] = bounds.MinimumProbability.ToString(),
                        ["high"] = bounds.MaximumProbability.ToString()
                    };
                    if (capture) report["xml"] = interval.ToXml().ToString(SaveOptions.DisableFormatting);
                    return report;
                case "normal":
                    return Item(rule.AssessNormal(N("measured"), N("u"),
                        data.TryGetProperty("estimate", out var est) ? Number(est) : null));
                case "uniform":
                    return Item(rule.AssessRectangular(N("measured"), N("minimum"), N("maximum")));
                case "samples":
                    if (root != null)
                    {
                        if (!DSIRealListXmlList.TryParse(root, out var list) || list.Units.Count != 1 ||
                            list.Units[0].Text != Text("unit")) throw new FormatException("Invalid sample list");
                        return Item(rule.AssessSamples(N("measured"), list.Values));
                    }
                    var samples = data.GetProperty("samples").EnumerateArray().Select(Number).ToArray();
                    return Item(rule.AssessSamples(N("measured"), samples),
                        capture ? new DSIRealListXmlList(samples, [Text("unit")]).ToXml() : null);
                case "standard":
                case "expanded":
                    var distribution = data.TryGetProperty("distribution", out var pdf) ? pdf.GetString() : "normal";
                    var reading = root != null ? DSIReal.Parse(root) : new DSIReal(N("measured"), Text("unit"),
                        Uncertainty: kind == "standard" ? new DSIStandardMU(N("u"), distribution)
                                                       : new DSIExpandedMU(N("u"), N("k"), Distribution: distribution));
                    var unit = data.TryGetProperty("limitUnit", out _) ? Text("limitUnit") : Text("unit");
                    return Item(rule.AssessNormalReading(reading, unit), capture ? reading.ToXml() : null);
                case "global":
                    return Global(rule.GlobalNormal(N("mean"), N("process"), N("measurement"),
                        data.TryGetProperty("bias", out var bias) ? Number(bias) : 0m));
                case "pairs":
                    return Global(rule.GlobalSamples(data.GetProperty("pairs").EnumerateArray().Select(row =>
                        (Number(row[0]), Number(row[1])))));
                default: throw new FormatException("Unknown conformity case");
            }
        }
        catch (ArgumentException) { return new { rejected = true }; }
    }
}
