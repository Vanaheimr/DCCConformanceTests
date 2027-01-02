using System.Globalization;
using System.Text;
using System.Text.Json;
using System.Xml;
using System.Xml.Linq;
using org.GraphDefined.Vanaheimr.DCC;
using org.GraphDefined.Vanaheimr.MetrologicalCBOR;

Console.InputEncoding = Console.OutputEncoding = new UTF8Encoding(false);
CultureInfo.CurrentCulture = CultureInfo.InvariantCulture;
if (args.Contains("--path-vectors") || args.Contains("--paths"))
{
    CertificatePaths.Run(args.Contains("--path-vectors"));
    return;
}
if (args.Contains("--crypto-benchmark"))
{
    CryptoBenchmark.Run(args.Contains("--portable") ? CompositeSignatureProvider.Portable : CompositeSignatureProvider.DotNet);
    return;
}
if (args.Contains("--benchmark"))
{
    Benchmark.Run();
    return;
}
var inputs = JsonSerializer.Deserialize<Dictionary<string, string>>(Console.In.ReadToEnd())!;
var results = new Dictionary<string, object>();
var adapter = args.Contains("--adapter");
var provider = args.Contains("--portable") ? CompositeSignatureProvider.Portable : CompositeSignatureProvider.DotNet;
foreach (var (name, input) in inputs)
{
    try
    {
        if (args.Contains("--resources"))
        {
            results[name] = ResourceTests.Evaluate(input);
            continue;
        }
        if (args.Contains("--assessment"))
        {
            results[name] = VerificationTests.Assess(input);
            continue;
        }
        if (args.Contains("--schematron-profile"))
        {
            results[name] = DCCSchematron.GetProfileSource();
            continue;
        }
        if (args.Contains("--schematron"))
        {
            var model = args.Contains("--model") ? DigitalCalibrationCertificate.Parse(input) : null;
            var verdict = model?.ValidateSchematron() ?? DCCSchematron.Validate(input);
            string? xml = model?.ToXmlString();
            if (args.Contains("--exchange"))
            {
                using var source = XmlReader.Create(new StringReader(input),
                    new XmlReaderSettings { DtdProcessing = DtdProcessing.Prohibit, XmlResolver = null });
                var document = XDocument.Load(source, LoadOptions.PreserveWhitespace);
                var output = new StringBuilder();
                using (var writer = XmlWriter.Create(output, new XmlWriterSettings {
                    OmitXmlDeclaration = true, NewLineHandling = NewLineHandling.Entitize
                }))
                    document.WriteTo(writer);
                xml = output.ToString();
            }
            results[name] = new {
                isValid = verdict.IsValid, xml,
                findings = verdict.Findings.Select(f => new {
                    id = f.Id, role = f.Role, location = f.Location, message = f.Message
                })
            };
            continue;
        }
        if (args.Contains("--export-key") || args.Contains("--import-key"))
        {
            results[name] = SignatureTests.ExchangePrivateKey(name, input, provider, args.Contains("--import-key"));
            continue;
        }
        if (args.Contains("--providers"))
        {
            results[name] = CompositeFixtures.Providers(name);
            continue;
        }
        if (args.Contains("--kat"))
        {
            results[name] = name.StartsWith("hash-", StringComparison.Ordinal)
                ? SignatureTests.HashKnownAnswer(name, input, provider)
                : CompositeFixtures.KnownAnswer(name, input, adapter, provider);
            continue;
        }
        if (args.Contains("--sign") || args.Contains("--verify"))
        {
            results[name] = args.Contains("--sign")
                ? SignatureTests.Sign(name, input, adapter, provider)
                : SignatureTests.Verify(input, adapter, provider);
            continue;
        }
        if (args.Contains("--mcbor-dcc-encode"))
        {
            var cert = DigitalCalibrationCertificate.Parse(input);
            results[name] = new { hex = Convert.ToHexStringLower(cert.ToMcborBytes()), xml = cert.ToCanonicalXmlString() };
            continue;
        }
        if (args.Contains("--golden-sign"))
        {
            using var request = JsonDocument.Parse(input);
            var root = request.RootElement;
            using var key = DCCPortableEdDsa.ImportPkcs8PrivateKey(Convert.FromHexString(root.GetProperty("pkcs8").GetString()!));
            using var credential = DCCSigningCredential.FromEdDsa(key);
            var cert = DigitalCalibrationCertificate.Parse(root.GetProperty("xml").GetString()!);
            // Sign precisely the canonical document, without adding a default schema location.
            using var canonicalReader = XmlReader.Create(new StringReader(cert.ToCanonicalXmlString()),
                new XmlReaderSettings { DtdProcessing = DtdProcessing.Prohibit, XmlResolver = null });
            results[name] = new {
                hex = Convert.ToHexStringLower(DCCMcborSignature.Sign(cert, credential)),
                xml = DCCXmlSignature.SignToXmlString(XDocument.Load(canonicalReader, LoadOptions.PreserveWhitespace), key)
            };
            continue;
        }
        if (args.Contains("--mcbor-dcc-decode"))
        {
            var decodedCert = DigitalCalibrationCertificate.ParseAuto(Convert.FromHexString(input));
            var canonicalXml = decodedCert.ToCanonicalXmlString();
            using var xmlReader = XmlReader.Create(new StringReader(canonicalXml),
                new XmlReaderSettings { DtdProcessing = DtdProcessing.Prohibit, XmlResolver = null });
            var val = DCCSchema.Validate(XDocument.Load(xmlReader));
            results[name] = new {
                valid = val.IsValid,
                errors = val.Errors,
                xml = canonicalXml,
                hex = Convert.ToHexStringLower(decodedCert.ToMcborBytes()),
                model = ProjectModel(decodedCert),
                xmlSigCount = decodedCert.Signatures.Count
            };
            continue;
        }
        if (args.Contains("--mcbor-sign") || args.Contains("--mcbor-verify"))
        {
            results[name] = args.Contains("--mcbor-sign")
                ? McborDccTests.Sign(name, input, provider)
                : McborDccTests.Verify(input, provider);
            continue;
        }
        if (args.Contains("--mcbor-x509-sign") || args.Contains("--mcbor-x509-verify"))
        {
            results[name] = args.Contains("--mcbor-x509-sign")
                ? McborDccTests.SignX509(name, input)
                : McborDccTests.VerifyX509(input);
            continue;
        }
        if (args.Contains("--cose-net-sign") || args.Contains("--cose-net-verify"))
        {
            results[name] = args.Contains("--cose-net-sign")
                ? CoseNetInteropTests.Sign(name, input)
                : CoseNetInteropTests.Verify(input);
            continue;
        }
        if (args.Contains("--decode-reading"))
        {
            var reading = DCCMcborCodec.DecodeReading(Convert.FromHexString(input));
            results[name] = new { reading = Reading(reading), hex = Convert.ToHexStringLower(DCCMcborCodec.EncodeReading(reading)) };
            continue;
        }
        if (args.Contains("--decode"))
        {
            var reading = DSIReal.FromMetrologicalValue(MetrologicalValue.Parse(Convert.FromHexString(input)));
            if (!reading.TryToMetrologicalValue(out var encoded))
                throw new FormatException("Cannot re-encode decoded measurement");
            results[name] = new { reading = Reading(reading), hex = Convert.ToHexStringLower(encoded.ToByteArray()) };
            continue;
        }
        if (args.Contains("--decision"))
        {
            results[name] = ConformityTests.Decision(input);
            continue;
        }
        if (args.Contains("--conformity"))
        {
            results[name] = ConformityTests.Run(input);
            continue;
        }
        if (args.Contains("--validation"))
        {
            results[name] = ValidationTests.Run(input);
            continue;
        }
        if (args.Contains("--joint"))
        {
            results[name] = JointTests.Run(input);
            continue;
        }
        if (args.Contains("--mc"))
        {
            results[name] = MonteCarloTests.Run(input);
            continue;
        }
        if (args.Contains("--gum"))
        {
            results[name] = GumTests.Run(input);
            continue;
        }
        if (args.Contains("--curve"))
        {
            results[name] = CalibrationTests.Run(input);
            continue;
        }

        using var stream = new MemoryStream(Encoding.UTF8.GetBytes(input));
        var streamValid = DCCSchema.Validate(stream).IsValid;
        using var reader = XmlReader.Create(new StringReader(input),
            new XmlReaderSettings { DtdProcessing = DtdProcessing.Prohibit, XmlResolver = null });
        var validation = DCCSchema.Validate(XDocument.Load(reader));
        if (!validation.IsValid || args.Contains("--validate"))
        {
            results[name] = new { valid = validation.IsValid, streamValid, errors = validation.Errors };
            continue;
        }
        var certificate = DigitalCalibrationCertificate.Parse(input);
        var groups = certificate.MeasurementResults.MeasurementResults;
        var readings = groups.SelectMany(group => group.Results)
                             .SelectMany(result => result.Data.Items)
                             .Select(item => item.Quantity?.Value.DSIQuantityValue)
                             .OfType<DSIReal>().ToArray();
        if (args.Contains("--encode-reading"))
        {
            results[name] = new { hex = Convert.ToHexStringLower(DCCMcborCodec.EncodeReading(readings.Single())) };
            continue;
        }
        if (args.Contains("--encode"))
        {
            if (!readings.Single().TryToMetrologicalValue(out var value))
                throw new FormatException("No metrological value");
            results[name] = new { hex = Convert.ToHexStringLower(value.ToByteArray()) };
            continue;
        }
        if (args.Contains("--units"))
        {
            var reading = readings.Single();
            results[name] = new {
                volts = reading.TryToVolt(out var v) ? v.Value.ToString() : null,
                amperes = reading.TryToAmpere(out var a) ? a.Value.ToString() : null,
                watts = reading.TryToWatt(out var w) ? w.Value.ToString() : null
            };
            continue;
        }
        results[name] = new {
            valid = true,
            streamValid,
            xml = certificate.ToXmlString(),
            model = ProjectModel(certificate)
        };
    }
    catch (Exception error)
    {
        results[name] = new { error = args.Contains("--export-key") || args.Contains("--import-key")
            ? error.GetType().Name : error.ToString() };
    }
}
Console.Write(JsonSerializer.Serialize(results));

static string[] Reading(DSIReal real) => [DSIXmlFormatting.FormatDecimal(real.Value), real.Unit.Text];

static string Camel(string value) => string.IsNullOrEmpty(value) ? value : char.ToLowerInvariant(value[0]) + value[1..];

static string? FormatProb(double? value) => value.HasValue ? value.Value.ToString(CultureInfo.InvariantCulture) : null;

static object? ProjectUncertainty(DSIUnivariateUncertainty? u) => u switch
{
    DSIStandardMU s => new { kind = "standardMU", value = DSIXmlFormatting.FormatDecimal(s.ValueStandardMU) },
    DSIExpandedMU e => new {
        kind = "expandedMU",
        value = DSIXmlFormatting.FormatDecimal(e.ValueExpandedMU),
        k = DSIXmlFormatting.FormatDecimal(e.CoverageFactor),
        p = FormatProb(e.CoverageProbability)
    },
    DSICoverageIntervalMU c => new {
        kind = "coverageIntervalMU",
        value = DSIXmlFormatting.FormatDecimal(c.ValueStandardMU),
        min = DSIXmlFormatting.FormatDecimal(c.IntervalMin),
        max = DSIXmlFormatting.FormatDecimal(c.IntervalMax),
        p = FormatProb(c.CoverageProbability)
    },
    _ => null
};

static object? ProjectDsi(IDSIQuantity? q) => q switch
{
    DSIReal r => new {
        kind = "real",
        value = DSIXmlFormatting.FormatDecimal(r.Value),
        unit = r.Unit.Text,
        label = r.Label,
        significantDigit = r.SignificantDigit,
        uncertainty = ProjectUncertainty(r.Uncertainty)
    },
    DSIRealInterval i => new {
        kind = "realInterval",
        lower = DSIXmlFormatting.FormatDecimal(i.LowerBound),
        lowerInclusive = i.LowerBoundInclusive,
        upper = DSIXmlFormatting.FormatDecimal(i.UpperBound),
        upperInclusive = i.UpperBoundInclusive,
        unit = i.Unit.Text
    },
    DSIComplex c => new {
        kind = "complex",
        form = c.Form == DSIComplexForm.Cartesian ? "cartesian" : "polar",
        first = DSIXmlFormatting.FormatDecimal(c.FirstComponent),
        second = DSIXmlFormatting.FormatDecimal(c.SecondComponent),
        unit = c.Unit.Text,
        unitPhase = c.UnitPhase?.Text
    },
    DSIConstant c => new {
        kind = "constant",
        value = DSIXmlFormatting.FormatDecimal(c.Value),
        unit = c.Unit.Text
    },
    DSIRealList l => new {
        kind = "realList",
        listUnit = l.ListUnit?.Text,
        items = l.Items.Select(ProjectDsi)
    },
    DSIRealListXmlList x => new {
        kind = "realListXMLList",
        values = x.Values.Select(v => DSIXmlFormatting.FormatDecimal(v)),
        units = x.Units.Select(u => u.Text)
    },
    DSIList l => new {
        kind = "list",
        children = l.Children.Select(ProjectDsi)
    },
    DSIHybrid h => new {
        kind = "hybrid",
        representations = h.Representations.Select(ProjectDsi)
    },
    null => null,
    _ => new { kind = q.ElementName.LocalName }
};

static object? ProjectQuantityValue(DCCQuantityValue value)
{
    if (value.DSIQuantityValue is not null) return ProjectDsi(value.DSIQuantityValue);
    if (value.NoQuantity is not null)
        return new { kind = "noQuantity", content = value.NoQuantity.Parts.Where(p => p.Text is not null).Select(p => p.Text!.Text) };
    if (value.CharsXmlList is not null)
        return new { kind = "charsXMLList", values = value.CharsXmlList };
    return null;
}

static object ProjectModel(DigitalCalibrationCertificate certificate)
{
    var admin = certificate.AdministrativeData;
    var core = admin.CoreData;
    var groups = certificate.MeasurementResults.MeasurementResults;
    var dataItems = groups.SelectMany(group => group.Results).SelectMany(result => result.Data.Items).ToArray();
    var readings = dataItems.Select(item => item.Quantity?.Value.DSIQuantityValue).OfType<DSIReal>();
    return new {
        id = core.UniqueIdentifier,
        counts = groups.Select(group => group.Results.Count),
        readings = readings.Select(Reading),
        admin = new {
            country = core.CountryCode.Value,
            usedLangs = core.UsedLanguages.Select(l => l.Value),
            mandatoryLangs = core.MandatoryLanguages.Select(l => l.Value),
            beginDate = core.BeginPerformanceDate.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture),
            endDate = core.EndPerformanceDate.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture),
            location = Camel(core.PerformanceLocation.Kind.ToString()),
            software = admin.DccSoftware.Select(s => new[] { s.Name.Contents.FirstOrDefault()?.Text, s.Release }),
            items = admin.Items.Items.Select(item => new {
                id = item.References?.Id,
                name = item.Name.Contents.FirstOrDefault()?.Text,
                identifications = item.Identifications.Select(ident => new[] { Camel(ident.Issuer.ToString()), ident.Value })
            }),
            respPersons = admin.ResponsiblePersons.Count
        },
        quantities = dataItems.Where(item => item.Quantity is not null).Select(item => new {
            refId = item.Quantity!.References?.RefIds ?? [],
            value = ProjectQuantityValue(item.Quantity!.Value)
        }),
        attachments = dataItems.Where(item => item.ByteData is not null).Select(item => new {
            fileName = item.ByteData!.FileName,
            mimeType = item.ByteData!.MimeType,
            base64 = Convert.ToBase64String(item.ByteData!.Data)
        })
    };
}
