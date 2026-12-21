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
