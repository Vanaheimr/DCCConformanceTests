using System.Text;
using System.Text.Json;
using org.GraphDefined.Vanaheimr.DCC;

internal static class ResourceTests
{
    private static readonly JsonSerializerOptions Options = new(JsonSerializerDefaults.Web);
    private record Request(string Op, string Data = "", int Size = 100);

    internal static object Evaluate(string input)
    {
        var request = JsonSerializer.Deserialize<Request>(input, Options)!;
        var limits = JsonSerializer.Deserialize<DCCResourceLimits>(input, Options)!;
        var work = JsonSerializer.Deserialize<DCCSimulationLimits>(input, Options)!;
        var calls = 0;
        var n = request.Size;
        decimal Scalar(DCCMonteCarloSampler _) => ++calls;
        decimal[] Vector(DCCMonteCarloSampler _) => [++calls, calls * calls, calls % 3];
        var rule = new DCCConformity(new(Upper: 1));
        var status = "ok";
        try
        {
            switch (request.Op)
            {
                case "profile":
                    DCCSchematron.Validate(request.Data);
                    break;
                case "xml":
                    DigitalCalibrationCertificate.Parse(request.Data, false, limits);
                    break;
                case "autoXml":
                    DigitalCalibrationCertificate.ParseAuto(Encoding.UTF8.GetBytes(request.Data), limits: limits);
                    break;
                case "binary":
                    DigitalCalibrationCertificate.FromMcborBytes(Convert.FromHexString(request.Data), limits);
                    break;
                case "auto":
                    DigitalCalibrationCertificate.ParseAuto(Convert.FromHexString(request.Data), limits: limits);
                    break;
                case "verifyXml":
                case "verifyCose":
                    DCCVerificationResult result = request.Op == "verifyXml"
                        ? DCCXmlSignature.Verify(request.Data, null, false, false, limits: limits)
                        : DCCMcborSignature.Verify(Convert.FromHexString(request.Data), null, false, false, limits: limits);
                    if (result.Accepted || result.Authenticated) throw new InvalidOperationException("Unexpected trust");
                    if (!result.AllValid)
                        status = result.Integrity == DCCIntegrity.NotChecked ? result.LimitCode ?? "unchecked" : "invalid";
                    break;
                case "fixed":
                    DCCMonteCarlo.Propagate(Scalar, n, 42, limits: work);
                    break;
                case "joint":
                    DCCMonteCarlo.PropagateMany(Vector, n, 42, limits: work);
                    break;
                case "adaptive":
                    DCCMonteCarlo.Adaptive(Scalar, 2, 42, limits: work);
                    break;
                case "jointAdaptive":
                    DCCMonteCarlo.AdaptiveMany(Vector, 11, 42, limits: work);
                    break;
                case "samples":
                    rule.AssessSamples(0, [0, 1, 2], work);
                    break;
                case "pairs":
                    rule.GlobalSamples([(0, 0), (1, 2), (2, 1)], work);
                    break;
                case "gum":
                    var identity = Enumerable.Range(0, n).Select(i =>
                        Enumerable.Range(0, n).Select(j => i == j ? 1m : 0m).ToArray()).ToArray();
                    DCCGum.FromCorrelations(Enumerable.Repeat(1m, n).ToArray(), identity);
                    break;
                case "jacobian":
                    DCCGum.FromCorrelations([1], [[1]]).PropagateMany(Enumerable.Repeat(new decimal[] { 1 }, n).ToArray());
                    break;
                default: throw new ArgumentException("Unknown resource test");
            }
        }
        catch (DCCLimitException ex) { status = ex.Code; }
        return new { status, calls };
    }
}
