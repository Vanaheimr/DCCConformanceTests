using System.Globalization;
using System.Text.Json;
using System.Xml;
using System.Xml.Linq;
using org.GraphDefined.Vanaheimr.DCC;

internal static class JointTests
{
    private static object Read(string xml)
    {
        using var source = XmlReader.Create(new StringReader(xml),
            new XmlReaderSettings { DtdProcessing = DtdProcessing.Prohibit, XmlResolver = null });
        var root = XElement.Load(source);
        DSIRegionMU? mu;
        string[] estimates, units;
        if (DSIRealListXmlList.TryParse(root, out var compact))
        {
            mu = compact.MultivariateUncertainty;
            estimates = compact.Values.Select(x => x.ToString()).ToArray();
            units = compact.Units.Select(x => x.Text).ToArray();
        }
        else if (DSIRealList.TryParse(root, out var list))
        {
            mu = list.MultivariateUncertainty;
            estimates = list.Items.Select(x => x.Value.ToString()).ToArray();
            units = list.Items.Select(x => x.Unit.Text).ToArray();
        }
        else throw new FormatException("Invalid real list");
        if (mu?.CoverageProbability is not double p) throw new FormatException("Missing D-SI region");
        var columns = mu.CovarianceMatrix.Columns;
        return new {
            estimates, units,
            covariance = columns.Select(col => col.Select(x => x.Value.ToString())),
            products = columns.Select(col => col.Select(x => x.Unit.Text)),
            region = mu.Kind.ToString().ToLowerInvariant(), probability = p.ToString("R", CultureInfo.InvariantCulture),
            k = mu.CoverageFactor.ToString()
        };
    }

    public static object Run(string input)
    {
        using var document = JsonDocument.Parse(input);
        var data = document.RootElement;
        if (data.TryGetProperty("xml", out var xml)) return Read(xml.GetString()!);
        var p = decimal.Parse(data.GetProperty("probability").GetString()!, CultureInfo.InvariantCulture);
        var region = data.GetProperty("region").GetString() switch {
            "ellipsoidal" => DSIRegionKind.Ellipsoidal, "rectangular" => DSIRegionKind.Rectangular,
            _ => (DSIRegionKind) 255
        };
        var model = data.TryGetProperty("model", out var m) ? m.GetString() : "";
        var seed = ulong.Parse(data.GetProperty("seed").GetString()!, CultureInfo.InvariantCulture);
        var i = 0;
        decimal[] Model(DCCMonteCarloSampler random)
        {
            switch (model)
            {
                case "shared":
                    var a = random.Normal(0, .316227766016837933m);
                    var b = random.Normal(0, .316227766016837933m);
                    var c = random.Rectangular(-2.3874672772626644m, 2.3874672772626644m);
                    return [a + c, b + c];
                case "nonlinear":
                    var x = random.Rectangular(-1, 1);
                    var y = random.Rectangular(-1, 1);
                    return [x - y, x * y, x * x];
                case "stable":
                case "drift":
                case "tails":
                    var flip = model == "drift" && i % 20000 >= 10000;
                    var first = i % 2 == 1 ? 1 : -1;
                    var second = flip && i % 10000 < 8000 ? first : i % 4 < 2 ? -1 : 1;
                    var tails = model == "tails" && i % 20000 >= 10000;
                    var scale = tails ? (i % 10000 < 2500 ? 2 : 0) : 1;
                    i++;
                    return [scale * first, scale * second];
                default: throw new FormatException("Unknown vector model");
            }
        }

        try
        {
            DCCMonteCarloJointResult result;
            var output = new Dictionary<string, object>();
            if (data.TryGetProperty("samples", out var samples))
            {
                var rows = GumTests.Rows(samples);
                if (data.TryGetProperty("bins", out var bins))
                {
                    var grid = DCCMonteCarlo.SmallestRegion(rows, bins.GetInt32(), p);
                    return new {
                        minimum = grid.Minimum.Select(x => x.ToString()), maximum = grid.Maximum.Select(x => x.ToString()),
                        covered = grid.CoveredTrials, cells = grid.Cells.Select(c => new { indices = c.Indices, count = c.Count })
                    };
                }
                result = DCCMonteCarlo.SummarizeMany(rows, p, region);
            }
            else if (data.TryGetProperty("maxBatches", out var batches))
            {
                var run = DCCMonteCarlo.AdaptiveMany(Model, batches.GetInt32(), seed, 2, p, region);
                result = run.Result;
                output["converged"] = run.Converged;
                output["batches"] = run.Batches;
                output["rho"] = run.EigenvalueTolerance.ToString();
                output["kappa"] = run.FactorTolerance.ToString();
                output["tolerances"] = run.Tolerances.Select(x => x.ToString());
            }
            else result = DCCMonteCarlo.PropagateMany(Model, data.GetProperty("trials").GetInt32(), seed, p, region);

            output["trials"] = result.Trials;
            output["estimates"] = result.Estimates.Select(x => x.ToString());
            output["u"] = result.StandardUncertainties.Select(x => x.ToString());
            output["covariance"] = result.Covariance.Select(row => row.Select(x => x.ToString()));
            output["correlation"] = result.Correlation.Select(row => row.Select(x => x?.ToString()));
            output["rank"] = result.Rank;
            output["covered"] = result.CoveredTrials;
            output["region"] = result.Region.ToString().ToLowerInvariant();
            output["probability"] = result.Probability.ToString();
            output["k"] = result.CoverageFactor.ToString();
            if (data.TryGetProperty("format", out var format))
            {
                var units = data.GetProperty("units").EnumerateArray().Select(x => new DSIUnit(x.GetString()!)).ToArray();
                var root = format.GetString() == "compact" ? result.ToDSIRealListXmlList(units).ToXml()
                                                           : result.ToDSIRealList(units).ToXml();
                output["xml"] = root.ToString(SaveOptions.DisableFormatting);
            }
            return output;
        }
        catch (ArgumentException) { return new { rejected = true }; }
    }
}
