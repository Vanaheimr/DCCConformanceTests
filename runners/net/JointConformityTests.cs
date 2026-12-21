using System.Globalization;
using System.Text.Json;
using org.GraphDefined.Vanaheimr.DCC;

internal static partial class ConformityTests
{
    private static decimal[] Point(JsonElement v) => v.EnumerateArray().Select(Number).ToArray();

    private static DCCJointRegion Region(JsonElement r)
        => r.TryGetProperty("box", out var box)
            ? DCCJointRegion.Box(box.EnumerateArray().Select(Limits).ToArray())
            : DCCJointRegion.Ellipsoid(Point(r.GetProperty("center")), GumTests.Rows(r.GetProperty("shape")),
                r.TryGetProperty("radius", out var radius) ? Number(radius) : 1m);

    private static DCCJointConformity JointRule(JsonElement j)
        => new(j.GetProperty("units").EnumerateArray().Select(x => (DSIUnit) x.GetString()!).ToArray(),
               Region(j.GetProperty("tolerance")), j.TryGetProperty("acceptance", out var a) ? Region(a) : null);

    private static object AssessJoint(JsonElement j)
    {
        try
        {
            var rule = JointRule(j);
            var trials = j.GetProperty("trials").GetInt32();
            var seed = ulong.Parse(j.GetProperty("seed").GetString()!, CultureInfo.InvariantCulture);
            decimal[] Vector(string name) => Point(j.GetProperty(name));
            DSICovarianceMatrix Matrix(string name) => new(GumTests.Rows(j.GetProperty(name)).Select((col, i) =>
                col.Select((v, k) => new DSICovarianceComponent(v, j.GetProperty("products")[i][k].GetString()!))));
            DCCJointAssessment a;
            switch (j.GetProperty("kind").GetString())
            {
                case "pairs":
                    return Global(rule.GlobalSamples(j.GetProperty("pairs").EnumerateArray().Select(p =>
                        p.GetArrayLength() == 2 ? ((IReadOnlyList<decimal>) Point(p[0]), (IReadOnlyList<decimal>) Point(p[1]))
                                                 : throw new ArgumentException("Expected a pair."))));
                case "process":
                    return Global(rule.GlobalNormal(Vector("means"), Matrix("covariance"), Matrix("errors"), trials, seed,
                        j.TryGetProperty("bias", out var bias) ? Point(bias) : null));
                case "normal":
                    a = rule.AssessNormal(Vector("measured"), Vector("means"), Matrix("covariance"), trials, seed);
                    break;
                case "correlated":
                    a = rule.AssessCorrelatedNormal(Vector("measured"), Vector("means"), Vector("u"),
                        GumTests.Rows(j.GetProperty("correlations")), trials, seed);
                    break;
                case "samples":
                    a = rule.AssessSamples(Vector("measured"), GumTests.Rows(j.GetProperty("samples")));
                    break;
                default: throw new FormatException("Unknown joint model");
            }
            var result = a.Result;
            return new {
                accepted = result.Accepted, hits = a.ConformingTrials, trials = a.Trials,
                pc = result.ConformanceProbability.ToString(), consumer = result.SpecificConsumerRisk?.ToString(),
                producer = result.SpecificProducerRisk?.ToString(), meets = a.MeetsProbability(Number(j.GetProperty("minimum")))
            };
        }
        catch (ArgumentException) { return new { rejected = true }; }
    }
}
