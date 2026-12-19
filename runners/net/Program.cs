using System.Text;
using System.Text.Json;
using org.GraphDefined.Vanaheimr.DCC;

Console.InputEncoding = Console.OutputEncoding = new UTF8Encoding(false);
var inputs = JsonSerializer.Deserialize<Dictionary<string, string>>(Console.In.ReadToEnd())!;
var results = new Dictionary<string, object>();
foreach (var (name, xml) in inputs)
{
    using var stream = new MemoryStream(Encoding.UTF8.GetBytes(xml));
    var validation = DCCSchema.Validate(stream);
    results[name] = new {
        valid = validation.IsValid,
        xml = validation.IsValid ? DigitalCalibrationCertificate.Parse(xml).ToXmlString() : null,
        errors = validation.Errors
    };
}
Console.Write(JsonSerializer.Serialize(results));
