using System.Security.Cryptography;
using System.Text.Json;
using org.GraphDefined.Vanaheimr.DCC;

internal static class VerificationTests
{
    private record Request(string format, string data, string[]? keys, string policy,
                           bool schema, bool schematron, string aad);

    private static string Status(Enum status) => JsonNamingPolicy.CamelCase.ConvertName(status.ToString());

    internal static object Assess(string input)
    {
        var request = JsonSerializer.Deserialize<Request>(input)!;
        var keys = new List<DCCVerificationKey>();
        var providers = new List<ECDsa>();
        try
        {
            foreach (var spki in request.keys ?? [])
            {
                var ec = ECDsa.Create();
                providers.Add(ec);
                ec.ImportSubjectPublicKeyInfo(Convert.FromBase64String(spki), out _);
                keys.Add(DCCVerificationKey.FromECDsa(ec));
            }
            var trusted = request.keys is null ? null : keys;
            var policy = Enum.Parse<DCCSignaturePolicy>(request.policy);
            DCCVerificationResult result = request.format == "xml"
                ? DCCXmlSignature.Verify(request.data, trusted, request.schema, request.schematron, policy)
                : DCCMcborSignature.Verify(Convert.FromHexString(request.data), trusted, request.schema,
                                           request.schematron, policy, Convert.FromHexString(request.aad));
            return new
            {
                integrity = Status(result.Integrity), keyTrust = Status(result.KeyTrust),
                authenticated = result.Authenticated, policyStatus = Status(result.PolicyStatus),
                schema = Status(result.Schema), schematron = Status(result.Schematron),
                domainValidity = Status(result.DomainValidity), accepted = result.Accepted, allValid = result.AllValid,
                rules = result.Profile?.Findings.Where(f => f.Role == "error").Select(f => f.Id).Order().ToArray() ?? [],
                warnings = result.Profile?.Findings.Where(f => f.Role == "warning").Select(f => f.Id).Order().ToArray() ?? [],
                signers = result is DCCSignatureVerificationResult xml
                    ? xml.Signatures.Select(s => new { integrity = Status(s.Integrity), key = s.TrustedKeyIndex })
                    : ((DCCMcborSignatureVerificationResult)result).Signatures.Select(s => new { integrity = Status(s.Integrity), key = s.TrustedKeyIndex })
            };
        }
        finally
        {
            foreach (var key in keys) key.Dispose();
            foreach (var ec in providers) ec.Dispose();
        }
    }
}
