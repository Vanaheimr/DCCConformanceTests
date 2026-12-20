#pragma warning disable SYSLIB5006 // SLH-DSA and CompositeMLDsa are experimental in .NET 11.
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
using System.Text.Json;
using Org.BouncyCastle.Asn1.X509;
using Org.BouncyCastle.Crypto.Operators;
using Org.BouncyCastle.Math;
using Org.BouncyCastle.Security;
using Org.BouncyCastle.X509;
using org.GraphDefined.Vanaheimr.DCC;
using org.GraphDefined.Vanaheimr.MetrologicalCBOR;

internal static class McborDccTests
{
    private static SlhDsaSignatureProvider SlhProvider(CompositeSignatureProvider provider) => provider switch
    {
        CompositeSignatureProvider.Portable => SlhDsaSignatureProvider.Portable,
        CompositeSignatureProvider.DotNet => SlhDsaSignatureProvider.DotNet,
        _ => throw new ArgumentOutOfRangeException(nameof(provider))
    };

    private static MLDsaSignatureProvider MlProvider(CompositeSignatureProvider provider) => provider switch
    {
        CompositeSignatureProvider.Portable => MLDsaSignatureProvider.Portable,
        CompositeSignatureProvider.DotNet => MLDsaSignatureProvider.DotNet,
        _ => throw new ArgumentOutOfRangeException(nameof(provider))
    };

    private static MLDsaAlgorithm ResolveMLDsa(string name) => name switch
    {
        "ml-dsa-44" or "hash-ml-dsa-44-with-sha512" => MLDsaAlgorithm.MLDsa44,
        "ml-dsa-65" or "hash-ml-dsa-65-with-sha512" => MLDsaAlgorithm.MLDsa65,
        "ml-dsa-87" or "hash-ml-dsa-87-with-sha512" => MLDsaAlgorithm.MLDsa87,
        _ => throw new ArgumentException(name)
    };

    private static SlhDsaAlgorithm ResolveSlhDsa(string profile)
    {
        var prehash = profile.StartsWith("hash-slh-dsa-", StringComparison.Ordinal);
        var parameterSet = prehash ? profile[5..].Split("-with-")[0] : profile;
        return parameterSet switch
        {
            "slh-dsa-sha2-128s" => SlhDsaAlgorithm.SlhDsaSha2_128s,
            "slh-dsa-sha2-128f" => SlhDsaAlgorithm.SlhDsaSha2_128f,
            "slh-dsa-sha2-192s" => SlhDsaAlgorithm.SlhDsaSha2_192s,
            "slh-dsa-sha2-192f" => SlhDsaAlgorithm.SlhDsaSha2_192f,
            "slh-dsa-sha2-256s" => SlhDsaAlgorithm.SlhDsaSha2_256s,
            "slh-dsa-sha2-256f" => SlhDsaAlgorithm.SlhDsaSha2_256f,
            "slh-dsa-shake-128s" => SlhDsaAlgorithm.SlhDsaShake128s,
            "slh-dsa-shake-128f" => SlhDsaAlgorithm.SlhDsaShake128f,
            "slh-dsa-shake-192s" => SlhDsaAlgorithm.SlhDsaShake192s,
            "slh-dsa-shake-192f" => SlhDsaAlgorithm.SlhDsaShake192f,
            "slh-dsa-shake-256s" => SlhDsaAlgorithm.SlhDsaShake256s,
            "slh-dsa-shake-256f" => SlhDsaAlgorithm.SlhDsaShake256f,
            _ => throw new ArgumentException(profile)
        };
    }

    private static CompositeMLDsaAlgorithm ResolveComposite(string profile) => profile switch
    {
        "mldsa44-rsa2048-pss-sha256" => CompositeMLDsaAlgorithm.MLDsa44WithRSA2048Pss,
        "mldsa44-rsa2048-pkcs15-sha256" => CompositeMLDsaAlgorithm.MLDsa44WithRSA2048Pkcs15,
        "mldsa44-ed25519-sha512" => CompositeMLDsaAlgorithm.MLDsa44WithEd25519,
        "mldsa44-ecdsa-p256-sha256" => CompositeMLDsaAlgorithm.MLDsa44WithECDsaP256,
        "mldsa65-rsa3072-pss-sha512" => CompositeMLDsaAlgorithm.MLDsa65WithRSA3072Pss,
        "mldsa65-rsa3072-pkcs15-sha512" => CompositeMLDsaAlgorithm.MLDsa65WithRSA3072Pkcs15,
        "mldsa65-rsa4096-pss-sha512" => CompositeMLDsaAlgorithm.MLDsa65WithRSA4096Pss,
        "mldsa65-rsa4096-pkcs15-sha512" => CompositeMLDsaAlgorithm.MLDsa65WithRSA4096Pkcs15,
        "mldsa65-ecdsa-p256-sha512" => CompositeMLDsaAlgorithm.MLDsa65WithECDsaP256,
        "mldsa65-ecdsa-p384-sha512" => CompositeMLDsaAlgorithm.MLDsa65WithECDsaP384,
        "mldsa65-ecdsa-brainpoolp256r1-sha512" => CompositeMLDsaAlgorithm.MLDsa65WithECDsaBrainpoolP256r1,
        "mldsa65-ed25519-sha512" => CompositeMLDsaAlgorithm.MLDsa65WithEd25519,
        "mldsa87-ecdsa-p384-sha512" => CompositeMLDsaAlgorithm.MLDsa87WithECDsaP384,
        "mldsa87-ecdsa-brainpoolp384r1-sha512" => CompositeMLDsaAlgorithm.MLDsa87WithECDsaBrainpoolP384r1,
        "mldsa87-ed448-shake256" => CompositeMLDsaAlgorithm.MLDsa87WithEd448,
        "mldsa87-rsa3072-pss-sha512" => CompositeMLDsaAlgorithm.MLDsa87WithRSA3072Pss,
        "mldsa87-rsa4096-pss-sha512" => CompositeMLDsaAlgorithm.MLDsa87WithRSA4096Pss,
        "mldsa87-ecdsa-p521-sha512" => CompositeMLDsaAlgorithm.MLDsa87WithECDsaP521,
        _ => throw new ArgumentException(profile)
    };

    private static (DCCSigningCredential Credential, string Spki, IDisposable Key) CreateSigner(
        string alg, CompositeSignatureProvider provider)
    {
        if (alg.StartsWith("mldsa", StringComparison.Ordinal))
        {
            var comp = DCCCompositeKey.GenerateKey(ResolveComposite(alg), provider);
            var spki = Convert.ToBase64String(comp.ExportSubjectPublicKeyInfo());
            return (DCCSigningCredential.FromCompositeMLDsa(comp), spki, comp);
        }
        if (alg.StartsWith("hash-ml-dsa-", StringComparison.Ordinal))
        {
            var hml = DCCMLDsaKey.GenerateHashKey(ResolveMLDsa(alg), MlProvider(provider));
            var spki = Convert.ToBase64String(hml.ExportSubjectPublicKeyInfo());
            return (DCCSigningCredential.FromHashMLDsa(hml), spki, hml);
        }
        if (alg.StartsWith("ml-dsa-", StringComparison.Ordinal))
        {
            var pq = MLDsa.GenerateKey(ResolveMLDsa(alg));
            var spki = Convert.ToBase64String(pq.ExportSubjectPublicKeyInfo());
            return (DCCSigningCredential.FromMLDsa(pq), spki, pq);
        }
        if (alg.StartsWith("hash-slh-dsa-", StringComparison.Ordinal))
        {
            var hslh = DCCSlhDsaKey.GenerateHashKey(ResolveSlhDsa(alg), SlhProvider(provider));
            var spki = Convert.ToBase64String(hslh.ExportSubjectPublicKeyInfo());
            return (DCCSigningCredential.FromHashSlhDsa(hslh), spki, hslh);
        }
        if (alg.StartsWith("slh-dsa-", StringComparison.Ordinal))
        {
            var slh = DCCSlhDsaKey.GenerateKey(ResolveSlhDsa(alg), SlhProvider(provider));
            var spki = Convert.ToBase64String(slh.ExportSubjectPublicKeyInfo());
            return (DCCSigningCredential.FromSlhDsa(slh), spki, slh);
        }
        if (alg is "ed25519" or "ed448")
        {
            var ed = DCCPortableEdDsa.GenerateKey(alg == "ed25519" ? DCCEdDsaAlgorithm.Ed25519 : DCCEdDsaAlgorithm.Ed448);
            var spki = Convert.ToBase64String(ed.ExportSubjectPublicKeyInfo());
            return (DCCSigningCredential.FromEdDsa(ed), spki, ed);
        }
        if (alg.Contains("rsa", StringComparison.Ordinal))
        {
            var rsa = RSA.Create(3072);
            var hash = alg.Contains("384") ? HashAlgorithmName.SHA384
                     : alg.Contains("512") ? HashAlgorithmName.SHA512
                     : HashAlgorithmName.SHA256;
            var padding = alg.EndsWith("MGF1", StringComparison.Ordinal)
                ? RSASignaturePadding.Pss
                : RSASignaturePadding.Pkcs1;
            var spki = Convert.ToBase64String(rsa.ExportSubjectPublicKeyInfo());
            return (DCCSigningCredential.FromRSA(rsa, hash, padding), spki, rsa);
        }
        var ec = ECDsa.Create(alg switch
        {
            "p256" => ECCurve.NamedCurves.nistP256,
            "p384" => ECCurve.NamedCurves.nistP384,
            "p521" => ECCurve.NamedCurves.nistP521,
            _ => throw new ArgumentException(alg)
        });
        return (DCCSigningCredential.FromECDsa(ec), Convert.ToBase64String(ec.ExportSubjectPublicKeyInfo()), ec);
    }

    private static (DCCVerificationKey Key, IDisposable Inner) ImportVerifier(
        string alg, byte[] spki, CompositeSignatureProvider provider)
    {
        if (alg.StartsWith("mldsa", StringComparison.Ordinal))
        {
            var comp = DCCCompositeKey.ImportSubjectPublicKeyInfo(spki, provider);
            return (DCCVerificationKey.FromCompositeMLDsa(comp), comp);
        }
        if (alg.StartsWith("hash-ml-dsa-", StringComparison.Ordinal))
        {
            var hml = DCCMLDsaKey.ImportHashSubjectPublicKeyInfo(spki, MlProvider(provider));
            return (DCCVerificationKey.FromHashMLDsa(hml), hml);
        }
        if (alg.StartsWith("ml-dsa-", StringComparison.Ordinal))
        {
            var pq = MLDsa.ImportSubjectPublicKeyInfo(spki);
            return (DCCVerificationKey.FromMLDsa(pq), pq);
        }
        if (alg.StartsWith("hash-slh-dsa-", StringComparison.Ordinal))
        {
            var hslh = DCCSlhDsaKey.ImportHashSubjectPublicKeyInfo(spki, SlhProvider(provider));
            return (DCCVerificationKey.FromHashSlhDsa(hslh), hslh);
        }
        if (alg.StartsWith("slh-dsa-", StringComparison.Ordinal))
        {
            var slh = DCCSlhDsaKey.ImportSubjectPublicKeyInfo(spki, SlhProvider(provider));
            return (DCCVerificationKey.FromSlhDsa(slh), slh);
        }
        if (alg is "ed25519" or "ed448")
        {
            var ed = DCCPortableEdDsa.ImportSubjectPublicKeyInfo(spki);
            return (DCCVerificationKey.FromEdDsa(ed), ed);
        }
        if (alg.Contains("rsa", StringComparison.Ordinal))
        {
            var rsa = RSA.Create();
            rsa.ImportSubjectPublicKeyInfo(spki, out _);
            return (DCCVerificationKey.FromRSA(rsa), rsa);
        }
        var ec = ECDsa.Create();
        ec.ImportSubjectPublicKeyInfo(spki, out _);
        return (DCCVerificationKey.FromECDsa(ec), ec);
    }

    internal static object Sign(string profile, string input, CompositeSignatureProvider provider)
    {
        var append = profile.StartsWith("append:", StringComparison.Ordinal);
        var clean = profile.Replace("first:", "", StringComparison.Ordinal)
                           .Replace("append:", "", StringComparison.Ordinal)
                           .Split('#')[0];
        var parts = clean.Split('+');
        if (parts.Any(p => p.StartsWith("ml-dsa-", StringComparison.Ordinal)) && !MLDsa.IsSupported)
            return new { unsupported = true };

        var disposables = new List<IDisposable>();
        try
        {
            if (append)
            {
                var (cred, spki, key) = CreateSigner(parts[1], provider);
                disposables.Add(key);
                disposables.Add(cred);
                var appended = DCCMcborSignature.AppendSignature(Convert.FromHexString(input), cred);
                return new { hex = Convert.ToHexStringLower(appended), keys = new[] { spki } };
            }

            var cert = DigitalCalibrationCertificate.Parse(input);
            var keys = new List<string>(parts.Length);
            byte[] signedBytes;
            if (parts.Length == 2)
            {
                var (c1, s1, k1) = CreateSigner(parts[0], provider);
                var (c2, s2, k2) = CreateSigner(parts[1], provider);
                disposables.AddRange([k1, c1, k2, c2]);
                keys.Add(s1);
                keys.Add(s2);
                signedBytes = DCCMcborSignature.SignHybridDual(cert, c1, c2);
            }
            else
            {
                var (c1, s1, k1) = CreateSigner(parts[0], provider);
                disposables.AddRange([k1, c1]);
                keys.Add(s1);
                signedBytes = DCCMcborSignature.Sign(cert, c1);
            }
            return new
            {
                hex = Convert.ToHexStringLower(signedBytes),
                keys,
                privateKeyRoundTrip = clean.StartsWith("mldsa", StringComparison.Ordinal)
            };
        }
        finally
        {
            foreach (var d in disposables) d.Dispose();
        }
    }

    private record VerifyRequest(string profile, string hex, string[] keys, string policy, bool embedded = false);

    internal static object Verify(string json, CompositeSignatureProvider provider)
    {
        // Ensure portable static constructors register EdDSA / SLH-DSA / Composite importers.
        _ = DCCSlhDsaKey.ResolveProvider();
        var request = JsonSerializer.Deserialize<VerifyRequest>(json)!;
        var parts = request.profile.Split('+');
        var policy = Enum.Parse<DCCSignaturePolicy>(request.policy);
        var bytes = Convert.FromHexString(request.hex);

        if (request.embedded)
        {
            var embResult = request.profile.StartsWith("mldsa", StringComparison.Ordinal)
                ? DCCCompositeKey.VerifyEmbeddedMcbor(bytes, provider, policy)
                : request.profile.StartsWith("hash-ml-dsa-", StringComparison.Ordinal)
                ? DCCMLDsaKey.VerifyEmbeddedMcbor(bytes, MlProvider(provider), policy)
                : (request.profile.StartsWith("slh-dsa-", StringComparison.Ordinal) || request.profile.StartsWith("hash-slh-dsa-", StringComparison.Ordinal))
                ? DCCSlhDsaKey.VerifyEmbeddedMcbor(bytes, SlhProvider(provider), policy)
                : request.profile is "ed25519" or "ed448"
                ? DCCPortableEdDsa.VerifyEmbeddedMcbor(bytes, policy)
                : DCCMcborSignature.Verify(bytes, policy: policy);
            return new
            {
                valid = embResult.AllValid && embResult.Signatures.Count == parts.Length,
                errors = embResult.Errors,
                xml = embResult.Certificate?.ToCanonicalXmlString(),
                xmlSigCount = embResult.Certificate?.Signatures.Count ?? 0
            };
        }

        if (request.keys.Length != parts.Length)
            return new { valid = false };

        var disposables = new List<IDisposable>();
        try
        {
            var trusted = new List<DCCVerificationKey>(parts.Length);
            for (var i = 0; i < parts.Length; i++)
            {
                var (vk, inner) = ImportVerifier(parts[i], Convert.FromBase64String(request.keys[i]), provider);
                disposables.Add(inner);
                disposables.Add(vk);
                trusted.Add(vk);
            }
            var result = DCCMcborSignature.Verify(bytes, trustedKeys: trusted, policy: policy);
            return new
            {
                valid = result.AllValid && result.Signatures.Count == parts.Length,
                errors = result.Errors,
                xml = result.Certificate?.ToCanonicalXmlString(),
                xmlSigCount = result.Certificate?.Signatures.Count ?? 0
            };
        }
        finally
        {
            foreach (var d in disposables) d.Dispose();
        }
    }

    private static X509Certificate2 BuildEd25519X509(
        string issuerCn, string subjectCn, byte[] subjectSpki, DCCEdDsaKey issuerKey, bool isCa)
    {
        var pkcs8 = issuerKey.ExportPkcs8PrivateKey();
        try
        {
            var bcPriv = PrivateKeyFactory.CreateKey(pkcs8);
            var bcPub = PublicKeyFactory.CreateKey(subjectSpki);
            var gen = new X509V3CertificateGenerator();
            gen.SetSerialNumber(new BigInteger(1, RandomNumberGenerator.GetBytes(12)));
            gen.SetIssuerDN(new X509Name($"CN={issuerCn}"));
            gen.SetSubjectDN(new X509Name($"CN={subjectCn}"));
            gen.SetNotBefore(DateTime.UtcNow.AddDays(-1));
            gen.SetNotAfter(DateTime.UtcNow.AddYears(isCa ? 5 : 2));
            gen.SetPublicKey(bcPub);
            gen.AddExtension(X509Extensions.BasicConstraints, isCa, new BasicConstraints(isCa));
            var bcCert = gen.Generate(new Asn1SignatureFactory("Ed25519", bcPriv));
            return X509CertificateLoader.LoadCertificate(bcCert.GetEncoded());
        }
        finally
        {
            CryptographicOperations.ZeroMemory(pkcs8);
        }
    }

    private static byte[] RewriteX5ChainUnprotected(
        byte[] signedBytes, byte[][] certChainDer, byte[] spkiBytes, bool includeSpki)
    {
        var outer = CBORValue.Parse(signedBytes, CBORReaderOptions.Canonical);
        var coseArr = outer.UntaggedValue.AsArray();
        var sigArr = coseArr[3].AsArray()[0].AsArray();
        var x5Val = certChainDer.Length == 1
            ? CBORValue.FromBytes(certChainDer[0])
            : CBORValue.FromArray(certChainDer.Select(CBORValue.FromBytes).ToArray());
        var unprot = new List<KeyValuePair<CBORValue, CBORValue>>(2)
        {
            new(CBORValue.FromInt64(33), x5Val)
        };
        if (includeSpki)
            unprot.Add(new(CBORValue.FromText("spki"), CBORValue.FromBytes(spkiBytes)));

        var newSig = CBORValue.FromArray([sigArr[0], CBORValue.FromMap(unprot), sigArr[2]]);
        var rebuilt = CBORValue.Tagged(
            CBORTag.COSESign,
            CBORValue.FromArray([coseArr[0], coseArr[1], coseArr[2], CBORValue.FromArray([newSig])]));
        return rebuilt.ToByteArray(CBORWriterOptions.Canonical);
    }

    internal static object SignX509(string spec, string xmlInput)
    {
        var split = spec.Split('#', 2);
        var alg = split[0];
        var mode = split.Length > 1 ? split[1] : "single-with-spki";
        var includeSpki = mode.EndsWith("-with-spki", StringComparison.Ordinal);
        var useChain = mode.StartsWith("chain-", StringComparison.Ordinal);
        var now = DateTimeOffset.UtcNow;
        var subjectCn = $"DCC.NET {alg} Leaf";
        var caCn = $"DCC.NET {alg} Test CA";
        var disposables = new List<IDisposable>();
        try
        {
            DCCSigningCredential credential;
            byte[] leafSpki;
            X509Certificate2 leafCert;
            X509Certificate2? caCert = null;

            if (alg == "ed25519")
            {
                var leafKey = DCCPortableEdDsa.GenerateKey(DCCEdDsaAlgorithm.Ed25519);
                disposables.Add(leafKey);
                leafSpki = leafKey.ExportSubjectPublicKeyInfo();
                if (useChain)
                {
                    var caKey = DCCPortableEdDsa.GenerateKey(DCCEdDsaAlgorithm.Ed25519);
                    disposables.Add(caKey);
                    caCert = BuildEd25519X509(caCn, caCn, caKey.ExportSubjectPublicKeyInfo(), caKey, isCa: true);
                    leafCert = BuildEd25519X509(caCn, subjectCn, leafSpki, caKey, isCa: false);
                    disposables.Add(caCert);
                }
                else
                {
                    leafCert = BuildEd25519X509(subjectCn, subjectCn, leafSpki, leafKey, isCa: false);
                }
                disposables.Add(leafCert);
                credential = DCCSigningCredential.FromEdDsa(leafKey, certificate: leafCert);
            }
            else if (alg.Contains("rsa", StringComparison.Ordinal))
            {
                var leafKey = RSA.Create(3072);
                disposables.Add(leafKey);
                leafSpki = leafKey.ExportSubjectPublicKeyInfo();
                var leafReq = new CertificateRequest($"CN={subjectCn}", leafKey, HashAlgorithmName.SHA256, RSASignaturePadding.Pkcs1);
                leafReq.CertificateExtensions.Add(new X509BasicConstraintsExtension(false, false, 0, false));
                if (useChain)
                {
                    var caKey = RSA.Create(3072);
                    disposables.Add(caKey);
                    var caReq = new CertificateRequest($"CN={caCn}", caKey, HashAlgorithmName.SHA256, RSASignaturePadding.Pkcs1);
                    caReq.CertificateExtensions.Add(new X509BasicConstraintsExtension(true, false, 0, true));
                    caReq.CertificateExtensions.Add(new X509KeyUsageExtension(X509KeyUsageFlags.KeyCertSign | X509KeyUsageFlags.CrlSign, true));
                    caCert = caReq.CreateSelfSigned(now.AddDays(-1), now.AddYears(5));
                    leafCert = leafReq.Create(caCert, now.AddDays(-1), now.AddYears(2), RandomNumberGenerator.GetBytes(12));
                    disposables.Add(caCert);
                }
                else
                {
                    leafCert = leafReq.CreateSelfSigned(now.AddDays(-1), now.AddYears(2));
                }
                disposables.Add(leafCert);
                var padding = alg.EndsWith("MGF1", StringComparison.Ordinal) ? RSASignaturePadding.Pss : RSASignaturePadding.Pkcs1;
                credential = DCCSigningCredential.FromRSA(leafKey, HashAlgorithmName.SHA256, padding, certificate: leafCert);
            }
            else
            {
                var curve = alg switch
                {
                    "p256" => ECCurve.NamedCurves.nistP256,
                    "p384" => ECCurve.NamedCurves.nistP384,
                    "p521" => ECCurve.NamedCurves.nistP521,
                    _ => throw new ArgumentException($"Unsupported X.509 EC profile '{alg}'.")
                };
                var hash = alg == "p384" ? HashAlgorithmName.SHA384 : alg == "p521" ? HashAlgorithmName.SHA512 : HashAlgorithmName.SHA256;
                var leafKey = ECDsa.Create(curve);
                disposables.Add(leafKey);
                leafSpki = leafKey.ExportSubjectPublicKeyInfo();
                var leafReq = new CertificateRequest($"CN={subjectCn}", leafKey, hash);
                leafReq.CertificateExtensions.Add(new X509BasicConstraintsExtension(false, false, 0, false));
                if (useChain)
                {
                    var caKey = ECDsa.Create(curve);
                    disposables.Add(caKey);
                    var caReq = new CertificateRequest($"CN={caCn}", caKey, hash);
                    caReq.CertificateExtensions.Add(new X509BasicConstraintsExtension(true, false, 0, true));
                    caReq.CertificateExtensions.Add(new X509KeyUsageExtension(X509KeyUsageFlags.KeyCertSign | X509KeyUsageFlags.CrlSign, true));
                    caCert = caReq.CreateSelfSigned(now.AddDays(-1), now.AddYears(5));
                    leafCert = leafReq.Create(caCert, now.AddDays(-1), now.AddYears(2), RandomNumberGenerator.GetBytes(12));
                    disposables.Add(caCert);
                }
                else
                {
                    leafCert = leafReq.CreateSelfSigned(now.AddDays(-1), now.AddYears(2));
                }
                disposables.Add(leafCert);
                credential = DCCSigningCredential.FromECDsa(leafKey, certificate: leafCert);
            }
            disposables.Add(credential);

            var cert = DigitalCalibrationCertificate.Parse(xmlInput);
            var signedBytes = DCCMcborSignature.Sign(cert, credential);
            var chainDer = caCert is not null ? new[] { leafCert.RawData, caCert.RawData } : new[] { leafCert.RawData };
            if (!includeSpki || useChain)
                signedBytes = RewriteX5ChainUnprotected(signedBytes, chainDer, leafSpki, includeSpki);

            return new
            {
                hex = Convert.ToHexStringLower(signedBytes),
                certs = chainDer.Select(Convert.ToBase64String).ToArray(),
                spki = Convert.ToBase64String(leafSpki),
                subject = leafCert.Subject
            };
        }
        finally
        {
            foreach (var d in disposables) d.Dispose();
        }
    }

    private sealed record X509VerifyRequest(string profile, string hex, string[] certs, string policy, bool embedded = false);

    internal static object VerifyX509(string json)
    {
        _ = DCCSlhDsaKey.ResolveProvider();
        var req = JsonSerializer.Deserialize<X509VerifyRequest>(json)!;
        var policy = Enum.Parse<DCCSignaturePolicy>(req.policy);
        var bytes = Convert.FromHexString(req.hex);

        if (req.embedded)
        {
            var emb = req.profile is "ed25519" or "ed448"
                ? DCCPortableEdDsa.VerifyEmbeddedMcbor(bytes, policy)
                : DCCMcborSignature.Verify(bytes, policy: policy);
            return new
            {
                valid = emb.AllValid && emb.Signatures.Count == 1,
                errors = emb.Errors,
                subjects = emb.SignerSubjects
            };
        }

        if (req.certs.Length != 1)
            return new { valid = false };

        using var trustedCert = X509CertificateLoader.LoadCertificate(Convert.FromBase64String(req.certs[0]));
        var result = DCCMcborSignature.Verify(bytes, trustedCertificate: trustedCert, policy: policy);
        return new
        {
            valid = result.AllValid && result.Signatures.Count == 1,
            errors = result.Errors,
            subjects = result.SignerSubjects
        };
    }
}
