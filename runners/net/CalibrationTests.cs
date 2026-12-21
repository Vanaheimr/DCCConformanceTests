using System.Text.Json;
using System.Xml.Linq;
using org.GraphDefined.Vanaheimr.DCC;
using org.GraphDefined.Vanaheimr.MetrologicalCBOR;

internal static class CalibrationTests
{
    private static string Table(MetrologicalValue[] values, string format)
        => (format == "compact"
                ? DSIRealListXmlList.FromMetrologicalValues(values).ToXml()
                : new DSIRealList(values.Select(v => DSIReal.FromMetrologicalValue(v))).ToXml())
           .ToString(SaveOptions.DisableFormatting);

    private static DCCCalibrationCurve ReadTables(JsonElement transfer)
    {
        var reference = XElement.Parse(transfer.GetProperty("referenceXml").GetString()!);
        var indicated = XElement.Parse(transfer.GetProperty("indicatedXml").GetString()!);
        if (DSIRealListXmlList.TryParse(reference, out var r) && DSIRealListXmlList.TryParse(indicated, out var d))
            return DCCCalibrationCurve.FromDSIRealLists(r, d);
        if (DSIRealList.TryParse(reference, out var a) && DSIRealList.TryParse(indicated, out var b))
            return DCCCalibrationCurve.FromDSIRealLists(a, b);
        throw new FormatException("Invalid D-SI calibration tables");
    }

    private static string Encode(MetrologicalValue value) => Convert.ToHexStringLower(value.ToByteArray());
    private static MetrologicalValue Decode(JsonElement hex)
        => MetrologicalValue.Parse(Convert.FromHexString(hex.GetString()!));

    private static object Reading(MetrologicalValue value) => new {
        value = value.Value.ToString(),
        prefix = value.Prefix.Exponent,
        uncertainty = value.Uncertainty?.Value.ToString(),
        k = value.Uncertainty?.CoverageFactor.ToString()
    };

    private static object Mpe(DCCMpeConformityResult verdict) => new {
        compliant = verdict.IsCompliant,
        systematic = verdict.MeasuredError.ToString(),
        limit = verdict.MaximumPermissibleError.ToString(),
        guard = verdict.GuardBandedLimit.ToString(),
        uncertainty = verdict.ExpandedUncertainty.ToString()
    };

    public static object Run(string input)
    {
        using var document = JsonDocument.Parse(input);
        var data = document.RootElement;
        string Text(string key) => data.GetProperty(key).GetString()!;
        bool Flag(string key) => data.TryGetProperty(key, out var value) && value.GetBoolean();
        decimal Number(string key, decimal fallback = 0m)
            => data.TryGetProperty(key, out var value) ? decimal.Parse(value.GetString()!) : fallback;
        MetrologicalValue[] Vector(string key) => data.GetProperty(key).EnumerateArray()
            .Select(v => MetrologicalValue.Parse(v.GetString()!)).ToArray();

        try
        {
            var importing = data.TryGetProperty("transfer", out var transfer);
            var live = importing ? Decode(transfer.GetProperty("liveHex")) : MetrologicalValue.Parse(Text("live"));
            if (data.TryGetProperty("standard", out var standard))
                return new { mpe = Mpe(DCCCalibrationCurve.CheckMaximumPermissibleError(
                    live, MetrologicalValue.Parse(standard.GetString()!), Number("percent"), Number("floor"),
                    Flag("guarded"), Number("factor", 2m))) };

            var curve = importing ? ReadTables(transfer)
                                  : DCCCalibrationCurve.FromMetrologicalVectors(Vector("reference"), Vector("indicated"));
            var result = data.TryGetProperty("correlations", out var correlations)
                ? curve.EvaluateCorrelated(live, GumTests.Rows(correlations), Number("factor", 2m), Flag("extrapolate"))
                : curve.Evaluate(live, Flag("extrapolate"));
            var corrected = result.CorrectedValue;
            object? exported = null;
            object? received = null;
            if (importing)
            {
                var decoded = Decode(transfer.GetProperty("correctedHex"));
                if (decoded.Unit != corrected.Unit) throw new FormatException("Corrected unit changed");
                received = Reading(decoded);
            }
            else if (data.TryGetProperty("format", out var format))
            {
                exported = new {
                    referenceXml = Table(Vector("reference"), format.GetString()!),
                    indicatedXml = Table(Vector("indicated"), format.GetString()!),
                    liveHex = Encode(live), correctedHex = Encode(corrected)
                };
            }
            return new {
                corrected = Reading(corrected),
                correction = result.AppliedCorrection.ToString(),
                systematic = result.EstimatedSystematicError.ToString(),
                calibration = result.InterpolatedExpandedUncertainty.ToString(),
                uncertainty = result.CombinedExpandedUncertainty.ToString(),
                k = result.CoverageFactor.ToString(),
                extrapolated = result.IsExtrapolated,
                mpe = data.TryGetProperty("percent", out _)
                    ? Mpe(curve.CheckConformityAtReading(live, Number("percent"), Number("floor"),
                                                         Flag("guarded"), Flag("extrapolate"))) : null,
                transfer = exported, received
            };
        }
        catch (ArgumentOutOfRangeException error)
        {
            return new { rejected = error.ParamName == "liveIndicatedReading" ? "range" : "limit" };
        }
        catch (ArgumentException error)
        {
            return new { rejected = error.Message.Contains("unit", StringComparison.OrdinalIgnoreCase) ? "unit" : "points" };
        }
    }
}
