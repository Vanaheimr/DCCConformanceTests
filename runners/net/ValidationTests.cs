using System.Globalization;
using System.Text.Json;
using System.Xml;
using System.Xml.Linq;
using org.GraphDefined.Vanaheimr.DCC;

internal static class ValidationTests
{
    private static DSIReal Read(string xml)
    {
        using var source = XmlReader.Create(new StringReader(xml),
            new XmlReaderSettings { DtdProcessing = DtdProcessing.Prohibit, XmlResolver = null });
        return DSIReal.Parse(XElement.Load(source));
    }

    private static object Report(DCCGumIntervalComparison c) => new {
        gumLower = c.GumLower.ToString(), gumUpper = c.GumUpper.ToString(),
        dl = c.LowerEndpointDifference.ToString(), dh = c.UpperEndpointDifference.ToString(),
        delta = c.NumericalTolerance.ToString(), agree = c.IntervalsAgree
    };

    public static object Run(string input)
    {
        using var document = JsonDocument.Parse(input);
        var data = document.RootElement;
        string Text(string name) => data.GetProperty(name).GetString()!;
        decimal Number(string name) => decimal.Parse(Text(name), NumberStyles.Float, CultureInfo.InvariantCulture);
        var digits = data.GetProperty("digits").GetInt32();
        if (data.TryGetProperty("xml", out _))
            return new { comparison = Report(DCCGum.CompareIntervals(Read(Text("gumXml")), Read(Text("xml")), digits)) };

        var p = Number("probability");
        var estimate = Number("estimate");
        var output = new Dictionary<string, object>();
        void Capture(DSIReal gum, DSIReal mc)
        {
            output["gumXml"] = gum.ToXml().ToString(SaveOptions.DisableFormatting);
            output["xml"] = mc.ToXml().ToString(SaveOptions.DisableFormatting);
        }

        try
        {
            var prediction = DCCGum.FromCorrelations([Number("inputU")], [[1m]]).Propagate([Number("sensitivity")], Number("k"));
            DSIReal Expanded() => new(estimate, @"\volt", Uncertainty: new DSIExpandedMU(
                prediction.ExpandedUncertainty, prediction.CoverageFactor, (double) p));
            var capture = data.TryGetProperty("capture", out var flag) && flag.GetBoolean();
            if (data.TryGetProperty("bounds", out var bounds))
            {
                var values = bounds.EnumerateArray().Select(x =>
                    decimal.Parse(x.GetString()!, NumberStyles.Float, CultureInfo.InvariantCulture)).ToArray();
                var gum = Expanded();
                var mc = new DSIReal(estimate, data.TryGetProperty("mcUnit", out _) ? Text("mcUnit") : @"\volt",
                    Uncertainty: new DSICoverageIntervalMU(Number("u"), values[0], values[1],
                        (double) (data.TryGetProperty("mcP", out _) ? Number("mcP") : p)));
                output["comparison"] = Report(DCCGum.CompareIntervals(gum, mc, digits));
                if (capture) Capture(gum, mc);
                return output;
            }

            var model = Text("model");
            var shift = Number("shift");
            var i = 0;
            decimal Model(DCCMonteCarloSampler r)
            {
                switch (model)
                {
                    case "constant": return 17.125m;
                    case "normal": return r.Normal();
                    case "rectangular": return r.Rectangular(-1, 1);
                    case "square":
                        var x = r.Rectangular(-1, 1);
                        return x * x;
                    case "shift": return (i >= 10000 ? shift : 0m) + (i++ % 2 == 0 ? -1m : 1m);
                    default: throw new FormatException("Unknown validation model");
                }
            }

            var interval = Text("interval") switch {
                "symmetric" => DCCMonteCarloInterval.Symmetric, "shortest" => DCCMonteCarloInterval.Shortest,
                _ => (DCCMonteCarloInterval) (-1)
            };
            var result = DCCGum.ValidateWithMonteCarlo(estimate, prediction, Model, p,
                data.GetProperty("maxBatches").GetInt32(), ulong.Parse(Text("seed"), CultureInfo.InvariantCulture), digits, interval);
            var run = result.MonteCarloResult;
            var sample = run.Result;
            output["comparison"] = Report(result.Comparison);
            output["status"] = JsonNamingPolicy.CamelCase.ConvertName(result.Status.ToString());
            output["validated"] = result.IsValidated;
            output["mc"] = new {
                mean = sample.Estimate.ToString(), u = sample.StandardUncertainty.ToString(),
                lower = sample.Lower.ToString(), upper = sample.Upper.ToString(),
                probability = sample.Probability.ToString(), interval = sample.Interval.ToString().ToLowerInvariant(),
                trials = sample.Trials, batches = run.Batches, converged = run.Converged, tolerance = run.Tolerance.ToString()
            };
            if (capture) Capture(Expanded(), sample.ToDSIReal(@"\volt"));
            return output;
        }
        catch (ArgumentException) { return new { rejected = true }; }
    }
}
