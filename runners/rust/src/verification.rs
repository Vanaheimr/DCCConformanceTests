//! Map the shared wire requests to public Rust APIs. Python owns the oracle.
use super::{json, Result, Value};
use vanaheimr_dcc::{
    assessment, gum::DccGum, monte_carlo::*, parse_decimal as dec, schematron, Error,
};

pub fn assess(input: &str) -> Result<Value> {
    let v: Value = serde_json::from_str(input)?;
    let data = v["data"].as_str().ok_or("missing data")?;
    let mut settings =
        json!({"policy":v["policy"],"schema":v["schema"],"schematron":v["schematron"]});
    if let Some(keys) = v["keys"].as_array() {
        settings["keys"] = Value::Array(
            keys.iter()
                .map(|k| json!({"algorithm":"p256","spki":k}))
                .collect(),
        );
    } else {
        settings["embedded"] = json!(true);
    }
    let settings = settings.to_string();
    let result = match v["format"].as_str() {
        Some("xml") => assessment::assess_xml(data, &settings)?,
        Some("cose") => assessment::assess_cose(
            &hex::decode(data)?,
            &hex::decode(v["aad"].as_str().ok_or("missing aad")?)?,
            &settings,
        )?,
        _ => return Err("unknown format".into()),
    };
    Ok(serde_json::from_str(&result)?)
}

pub fn resources(input: &str) -> Result<Value> {
    let mut v: Value = serde_json::from_str(input)?;
    let source = v["data"].take();
    let data = source.as_str().unwrap_or_default();
    let op = v["op"].as_str().ok_or("missing op")?;
    let size = v["size"].as_u64().unwrap_or(100) as usize;
    let mut calls = 0usize;
    let mut run = || -> Result<()> {
        let settings = v.to_string();
        match op {
            "profile" => {
                schematron::validate(data)?;
            }
            "xml" | "autoXml" => assessment::inspect_document(
                data.as_bytes(),
                if op == "xml" { "xml" } else { "auto" },
                &settings,
            )?,
            "binary" | "auto" => assessment::inspect_document(
                &hex::decode(data)?,
                if op == "binary" { "mcbor" } else { "auto" },
                &settings,
            )?,
            "verifyXml" | "verifyCose" => {
                let mut options = v.clone();
                options["embedded"] = json!(true);
                options["schema"] = json!(false);
                options["schematron"] = json!(false);
                let options = options.to_string();
                let result = if op == "verifyXml" {
                    assessment::assess_xml(data, &options)?
                } else {
                    assessment::assess_cose(&hex::decode(data)?, &[], &options)?
                };
                let r: Value = serde_json::from_str(&result)?;
                if r["allValid"] != true || r["authenticated"] != false || r["accepted"] != false {
                    return Err(result.into());
                }
            }
            "gum" | "jacobian" => {
                let one = dec("1")?;
                let n = if op == "gum" { size } else { 1 };
                let mut matrix = vec![vec![dec("0")?; n]; n];
                for (i, row) in matrix.iter_mut().enumerate() {
                    row[i] = one.clone();
                }
                let gum = DccGum::from_correlations(&vec![one.clone(); n], &matrix)?;
                if op == "jacobian" {
                    gum.propagate_many(&vec![vec![one.clone()]; size], &one)?;
                }
            }
            "pairs" | "samples" => {
                let mut request = v.clone();
                request["kind"] = json!(op);
                request["tolerance"] = json!({"upper":"1"});
                request["measured"] = json!("0");
                request[op] = if op == "pairs" {
                    json!([["0", "0"], ["1", "2"], ["2", "1"]])
                } else {
                    json!(["0", "1", "2"])
                };
                assessment::assess_conformity(&request.to_string())?;
            }
            "fixed" | "joint" | "adaptive" | "jointAdaptive" => {
                let mut coverage = Coverage::new(dec("0.95")?)?;
                coverage.limits = assessment::simulation_limits(&settings)?;
                let opts = Adaptive {
                    digits: 2,
                    max_batches: if op == "adaptive" { 2 } else { 11 },
                };
                if matches!(op, "fixed" | "adaptive") {
                    let model = || {
                        calls += 1;
                        dec(&calls.to_string())
                    };
                    if op == "fixed" {
                        propagate(size, &coverage, Interval::Symmetric, model)?;
                    } else {
                        adaptive(opts, &coverage, Interval::Symmetric, model)?;
                    }
                } else {
                    let model = || {
                        calls += 1;
                        [calls, calls * calls, calls % 3]
                            .map(|n| dec(&n.to_string()))
                            .into_iter()
                            .collect()
                    };
                    if op == "joint" {
                        propagate_many(size, &coverage, Region::Rectangular, model)?;
                    } else {
                        adaptive_many(opts, &coverage, Region::Rectangular, model)?;
                    }
                }
            }
            _ => return Err("unknown operation".into()),
        }
        Ok(())
    };
    let status = match run() {
        Ok(()) => "ok",
        Err(e) => match e.downcast_ref::<Error>().and_then(Error::limit_code) {
            Some(code) => code,
            None => return Err(e),
        },
    };
    Ok(json!({"status":status,"calls":calls}))
}
