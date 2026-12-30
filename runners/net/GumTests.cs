using System.Globalization;
using System.Text.Json;
using System.Xml;
using System.Xml.Linq;
using org.GraphDefined.Vanaheimr.DCC;

internal static class GumTests
{
    private static decimal Number(JsonElement value)
        => decimal.Parse(value.GetString()!, NumberStyles.Float, CultureInfo.InvariantCulture);

    public static decimal[][] Rows(JsonElement rows)
        => rows.EnumerateArray().Select(row => row.EnumerateArray().Select(Number).ToArray()).ToArray();

    private static DSICovarianceMatrix? ReadMatrix(JsonElement data, bool compact)
    {
        if (data.TryGetProperty("xml", out var xml))
        {
            using var source = XmlReader.Create(new StringReader(xml.GetString()!),
                new XmlReaderSettings { DtdProcessing = DtdProcessing.Prohibit, XmlResolver = null });
            var root = XElement.Load(source);
            var valid = compact ? DSICovarianceMatrix.TryParseXmlList(root, out var matrix)
                                : DSICovarianceMatrix.TryParse(root, out matrix);
            return valid ? matrix : throw new FormatException("Invalid covariance XML");
        }
        if (!data.TryGetProperty("covariance", out var covariance)) return null;
        var hasUnits = data.TryGetProperty("units", out var units);
        return new DSICovarianceMatrix(Rows(covariance).Select((column, i) => column.Select((value, j) =>
            new DSICovarianceComponent(value, hasUnits ? units[i][j].GetString()! : @"\one"))));
    }

    public static object Run(string input)
    {
        using var document = JsonDocument.Parse(input);
        var data = document.RootElement;
        var k = Number(data.GetProperty("k"));
        var rows = Rows(data.GetProperty("jacobian"));
        var export = data.TryGetProperty("format", out var format);
        var compact = export && format.GetString() == "compact";
        try
        {
            var matrix = ReadMatrix(data, compact);
            var model = matrix != null ? DCCGum.FromCovariance(matrix) : DCCGum.FromCorrelations(
                data.GetProperty("uncertainties").EnumerateArray().Select(Number).ToArray(),
                Rows(data.GetProperty("correlations")));
            if (data.TryGetProperty("budget", out var options))
            {
                var b = options.TryGetProperty("degrees", out var degrees)
                    ? model.BudgetForProbability(rows.Single(), degrees.EnumerateArray().Select(
                        d => d.GetString() == "INF" ? (decimal?) null : Number(d)).ToArray(),
                        Number(options.GetProperty("probability")))
                    : model.Budget(rows.Single(), k);
                static string Df(decimal? value) => value?.ToString() ?? "INF";
                var budget = new {
                    variance = b.Result.ExactVariance, standard = b.Result.StandardUncertainty.ToString(),
                    expanded = b.Result.ExpandedUncertainty.ToString(), k = b.Result.CoverageFactor.ToString(),
                    coverage = b.Coverage is null ? null : new {
                        probability = b.Coverage.Probability.ToString(),
                        degrees = b.Coverage.DegreesOfFreedom.Select(Df).ToArray(),
                        effective = Df(b.Coverage.EffectiveDegreesOfFreedom),
                        table = Df(b.Coverage.TableDegreesOfFreedom)
                    },
                    inputs = b.Inputs.Select(x => new {
                        sensitivity = x.Sensitivity.ToString(), standard = x.StandardUncertainty.ToString(),
                        signed = x.SignedContribution.ToString(), diagonal = x.ExactDiagonalVariance,
                        allocated = x.ExactAllocatedVariance, fraction = x.Fraction?.ToString()
                    }).ToArray(),
                    pairs = b.Pairs.Select(x => new {
                        first = x.First, second = x.Second, covariance = x.ExactCovariance,
                        correlation = x.Correlation.ToString(), cross = x.ExactCrossTerm
                    }).ToArray()
                };
                if (matrix != null && export && !data.TryGetProperty("xml", out _))
                    return new { budget, xml = (compact ? matrix.ToXmlList() : matrix.ToXml()).ToString(SaveOptions.DisableFormatting) };
                return new { budget };
            }
            var joint = model.PropagateMany(rows, k);
            var result = new Dictionary<string, object> {
                ["covariance"] = rows.Select((_, i) => rows.Select((_, j) => joint.ExactCovariance(i, j)).ToArray()).ToArray(),
                ["outputs"] = rows.Select((row, i) => {
                    var scalar = model.Propagate(row, k);
                    var output = joint.Outputs[i];
                    return new {
                        variance = scalar.ExactVariance, standard = scalar.StandardUncertainty.ToString(),
                        expanded = scalar.ExpandedUncertainty.ToString(), jointStandard = output.StandardUncertainty.ToString(),
                        jointExpanded = output.ExpandedUncertainty.ToString(), k = output.CoverageFactor.ToString()
                    };
                }).ToArray()
            };
            if (matrix != null && export && !data.TryGetProperty("xml", out _))
                result["xml"] = (compact ? matrix.ToXmlList() : matrix.ToXml()).ToString(SaveOptions.DisableFormatting);
            return result;
        }
        catch (ArgumentException) { return new { rejected = true }; }
    }
}
