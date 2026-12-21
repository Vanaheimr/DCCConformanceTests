using System.Globalization;
using System.Text.Json;
using System.Xml;
using System.Xml.Linq;
using org.GraphDefined.Vanaheimr.DCC;

internal static class MonteCarloTests
{
    private static decimal Number(JsonElement x)
        => decimal.Parse(x.GetString()!, NumberStyles.Float, CultureInfo.InvariantCulture);

    public static object Run(string input)
    {
        using var document = JsonDocument.Parse(input);
        var data = document.RootElement;
        if (data.TryGetProperty("resultXml", out var resultXml))
        {
            using var source = XmlReader.Create(new StringReader(resultXml.GetString()!),
                new XmlReaderSettings { DtdProcessing = DtdProcessing.Prohibit, XmlResolver = null });
            var real = DSIReal.Parse(XElement.Load(source));
            if (real.Unit.Text != @"\volt" || real.Uncertainty is not DSICoverageIntervalMU mu ||
                mu.CoverageProbability is not double p) throw new FormatException("Invalid result interval");
            return new {
                mean = real.Value.ToString(), u = mu.ValueStandardMU.ToString(), lower = mu.IntervalMin.ToString(),
                upper = mu.IntervalMax.ToString(), probability = p.ToString("R", CultureInfo.InvariantCulture)
            };
        }
        var probability = Number(data.GetProperty("probability"));
        var intervalName = data.GetProperty("interval").GetString();
        var interval = intervalName switch {
            "shortest" => DCCMonteCarloInterval.Shortest,
            "symmetric" => DCCMonteCarloInterval.Symmetric,
            _ => (DCCMonteCarloInterval) (-1)
        };
        var capture = data.TryGetProperty("capture", out var flag) && flag.GetBoolean();
        var values = new List<decimal>();
        DCCMonteCarloAdaptiveResult? adaptive = null;

        DCCMonteCarloResult Evaluate()
        {
            if (data.TryGetProperty("xml", out var xml))
            {
                using var source = XmlReader.Create(new StringReader(xml.GetString()!),
                    new XmlReaderSettings { DtdProcessing = DtdProcessing.Prohibit, XmlResolver = null });
                if (!DSIRealListXmlList.TryParse(XElement.Load(source), out var list) ||
                    list.Units.Count != 1 || list.Units[0].Text != @"\volt") throw new FormatException("Invalid sample list");
                return DCCMonteCarlo.Summarize(list.Values, probability, interval);
            }
            if (data.TryGetProperty("samples", out var samples))
                return DCCMonteCarlo.Summarize(samples.EnumerateArray().Select(Number), probability, interval);

            var seed = ulong.Parse(data.GetProperty("seed").GetString()!, CultureInfo.InvariantCulture);
            var model = data.GetProperty("model").GetString();
            Func<DCCMonteCarloSampler, decimal[]>? draw = null;
            if (data.TryGetProperty("covariance", out var matrix))
                draw = DCCMonteCarlo.MultivariateNormal(data.GetProperty("means").EnumerateArray().Select(Number).ToArray(),
                    new DSICovarianceMatrix(GumTests.Rows(matrix).Select(col =>
                        col.Select(value => new DSICovarianceComponent(value, @"\one")))));

            decimal Model(DCCMonteCarloSampler random)
            {
                decimal x;
                switch (model)
                {
                    case "normal": return random.Normal();
                    case "rectangular": return random.Rectangular(-1, 1);
                    case "triangular": return random.Triangular(-1, 1);
                    case "constant": return 17.125m;
                    case "square":
                        x = random.Rectangular(-1, 1);
                        return x * x;
                    case "joint":
                    case "difference":
                        var joint = draw!(random);
                        return model == "joint" ? joint[0] * joint[1] : joint[0] - joint[^1];
                    case "negative": return random.Normal(0, -1);
                    case "reversed": return random.Rectangular(2, 1);
                    default: throw new FormatException("Unknown model");
                }
            }

            if (data.TryGetProperty("maxBatches", out var count))
            {
                adaptive = DCCMonteCarlo.Adaptive(Model, count.GetInt32(), seed,
                    data.TryGetProperty("digits", out var digits) ? digits.GetInt32() : 2, probability, interval);
                return adaptive.Result;
            }
            return DCCMonteCarlo.Propagate(r => {
                var x = Model(r);
                if (capture) values.Add(x);
                return x;
            }, data.GetProperty("trials").GetInt32(), seed, probability, interval);
        }

        try
        {
            var result = Evaluate();
            var output = new Dictionary<string, object> {
                ["trials"] = result.Trials, ["interval"] = intervalName!, ["probability"] = result.Probability.ToString(),
                ["mean"] = result.Estimate.ToString(), ["u"] = result.StandardUncertainty.ToString(),
                ["lower"] = result.Lower.ToString(), ["upper"] = result.Upper.ToString()
            };
            if (adaptive != null)
            {
                output["converged"] = adaptive.Converged;
                output["batches"] = adaptive.Batches;
                output["tolerance"] = adaptive.Tolerance.ToString();
            }
            if (capture) output["resultXml"] = result.ToDSIReal(@"\volt").ToXml().ToString(SaveOptions.DisableFormatting);
            if (capture)
                output["xml"] = new DSIRealListXmlList(values, [@"\volt"]).ToXml().ToString(SaveOptions.DisableFormatting);
            return output;
        }
        catch (ArgumentException) { return new { rejected = true }; }
    }
}
