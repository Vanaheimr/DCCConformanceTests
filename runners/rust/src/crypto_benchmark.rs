//! One timed profile per process. The controller receives only public proofs.
use crate::{benchmark::barrier, Result};
use base64::{engine::general_purpose::STANDARD as B64, Engine};
use serde_json::{json, Value};
use std::collections::BTreeMap;
use std::io;
use std::time::Instant;
use vanaheimr_dcc::{
    signatures::{cose, xml, Algorithm, Options, Policy, SigningKey, Trust, VerificationKey},
    Document,
};

pub fn run() -> Result<()> {
    let mut line = String::new();
    io::stdin().read_line(&mut line)?;
    let row: Value = serde_json::from_str(&line)?;
    let parts = row["profile"]
        .as_str()
        .ok_or("profile")?
        .split('+')
        .map(str::parse::<Algorithm>)
        .collect::<std::result::Result<Vec<_>, _>>()?;
    let doc = Document::parse(row["xml"].as_str().ok_or("xml")?)?;
    let policy = match row["policy"].as_str() {
        Some("RequireHybrid") => Policy::Hybrid,
        Some("RequirePostQuantum") => Policy::PostQuantum,
        Some("RequireAllPresentValid") => Policy::All,
        _ => return Err("unknown policy".into()),
    };
    let warmup = row["warmup"].as_u64().ok_or("warmup")?;
    let samples = row["samples"].as_u64().ok_or("samples")?;
    let mut times: BTreeMap<&str, Vec<u64>> = BTreeMap::new();
    let mut proof = None;
    barrier("ready")?;
    for i in 0..warmup + samples {
        macro_rules! measure {
            ($name:literal, $operation:expr) => {{
                let start = Instant::now();
                let result = $operation;
                let ns = start.elapsed().as_nanos() as u64;
                if i >= warmup {
                    times.entry($name).or_default().push(ns);
                }
                result
            }};
        }
        let public = |keys: &[SigningKey]| {
            keys.iter()
                .map(|k| k.verification_key().spki().to_vec())
                .collect::<Vec<_>>()
        };
        let (generated, keys) = measure!("generate", {
            let generated = parts
                .iter()
                .copied()
                .map(SigningKey::generate)
                .collect::<std::result::Result<Vec<_>, _>>()?;
            let keys = public(&generated);
            (generated, keys)
        });
        // SecretDocument zeroizes the DER on drop, including early exits.
        let der = measure!(
            "export",
            generated
                .iter()
                .map(SigningKey::to_pkcs8_der)
                .collect::<std::result::Result<Vec<_>, _>>()?
        );
        let (imported, restored) = measure!("import", {
            let imported = parts
                .iter()
                .zip(&der)
                .map(|(&alg, d)| SigningKey::from_pkcs8_der(alg, d.as_bytes()))
                .collect::<std::result::Result<Vec<_>, _>>()?;
            let restored = public(&imported);
            (imported, restored)
        });
        if restored != keys {
            return Err("imported SPKI mismatch".into());
        }
        let pins = parts
            .iter()
            .zip(&keys)
            .map(|(&alg, spki)| VerificationKey::from_spki(alg, spki))
            .collect::<std::result::Result<Vec<_>, _>>()?;
        let options = Options {
            trust: Trust::Pinned(&pins),
            policy,
            ..Default::default()
        };
        let signed = measure!("xmlSign", {
            let mut xml = doc.to_canonical_xml()?;
            for key in &imported {
                xml = xml::sign(&xml, key, parts.len() == 2)?;
            }
            xml
        });
        let x = measure!("xmlVerify", xml::verify(&signed, options)?);
        let wire = measure!("coseSign", {
            let mut data = cose::sign(&doc.to_mcbor()?, &imported[0], Default::default())?;
            if let Some(second) = imported.get(1) {
                data = cose::append(&data, second, Default::default())?;
            }
            data
        });
        let c = measure!("coseVerify", cose::verify(&wire, &[], options)?);
        for report in [x, c] {
            if !report.valid()
                || !report.authenticated
                || !report
                    .signatures
                    .iter()
                    .map(|s| s.algorithm)
                    .eq(parts.iter().copied())
            {
                return Err("unauthenticated benchmark output".into());
            }
        }
        if i + 1 == warmup + samples {
            proof = Some((keys, signed, wire));
        }
    }
    barrier("done")?;
    let (keys, xml, cose) = proof.ok_or("empty benchmark")?;
    let keys = keys.iter().map(|x| B64.encode(x)).collect::<Vec<_>>();
    println!(
        "{}",
        json!({"times":times, "keys":keys, "xml":xml, "cose":B64.encode(cose)})
    );
    Ok(())
}
