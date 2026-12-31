//! Batch adapter for the supported DCC.RS profiles. Comparisons live in Python.
use serde_json::{json, Value};
mod decisions;
mod signatures;
mod simulation;
use std::collections::BTreeMap;
use std::io;
use vanaheimr_dcc::{
    dsi::{Point, Quantity, Values},
    gum::DccGum,
    parse_decimal, Decimal, DigitalCalibrationCertificate, Error, Real,
};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

fn row(value: &Value) -> Result<Vec<Decimal>> {
    value
        .as_array()
        .ok_or("expected row")?
        .iter()
        .map(|x| Ok(parse_decimal(x.as_str().ok_or("expected decimal text")?)?))
        .collect()
}

fn matrix(value: &Value) -> Result<Vec<Vec<Decimal>>> {
    value
        .as_array()
        .ok_or("expected matrix")?
        .iter()
        .map(row)
        .collect()
}

fn gum(input: &str) -> Result<Value> {
    let v: Value = serde_json::from_str(input)?;
    let model = if let Some(covariance) = v.get("covariance") {
        let cov = matrix(covariance)?;
        if let Some(units) = v.get("units") {
            let units: Vec<Vec<String>> = serde_json::from_value(units.clone())?;
            DccGum::from_covariance_with_units(&cov, &units)?
        } else {
            DccGum::from_covariance(&cov)?
        }
    } else {
        DccGum::from_correlations(&row(&v["uncertainties"])?, &matrix(&v["correlations"])?)?
    };
    let k = parse_decimal(v["k"].as_str().ok_or("missing k")?)?;
    let jacobian = matrix(&v["jacobian"])?;
    let joint = model.propagate_many(&jacobian, &k)?;
    let mut outputs = Vec::new();
    for (row, y) in jacobian.iter().zip(&joint.outputs) {
        let scalar = model.propagate(row, &k)?;
        outputs.push(json!({
            "variance": scalar.variance.to_string(),
            "standard": scalar.standard_uncertainty.to_string(),
            "expanded": scalar.expanded_uncertainty.to_string(),
            "k": scalar.coverage_factor.to_string(),
            "jointStandard": y.standard_uncertainty.to_string(),
            "jointExpanded": y.expanded_uncertainty.to_string()
        }));
    }
    let covariance: Vec<Vec<_>> = joint
        .covariance
        .iter()
        .map(|r| r.iter().map(ToString::to_string).collect())
        .collect();
    Ok(json!({"outputs": outputs, "covariance": covariance}))
}

fn point(values: &Values, p: Point<'_>) -> Value {
    let kind = match values {
        Values::Real(_) => "real",
        Values::Constant(_) => "constant",
        Values::Cartesian(..) => "cartesian",
        Values::Polar(..) => "polar",
        Values::Interval(..) => "interval",
    };
    json!([
        kind,
        p.first.as_str(),
        p.second.map(|n| n.as_str()),
        p.unit.as_str(),
        p.phase.map(|u| u.as_str()),
        p.digits,
        p.kind,
        p.unit_pid,
        p.phase_pid,
        p.uncertainty.map(|u| u.kind()),
        p.joint.map(|u| u.kind())
    ])
}

fn collect(q: &Quantity, points: &mut Vec<Value>) -> Result<()> {
    match q {
        Quantity::Measurement(m) => {
            for i in 0..m.values.first().len() {
                points.push(point(&m.values, m.point(i).ok_or("missing point")?));
            }
        }
        Quantity::Series(s) => {
            for (i, m) in s.rows.iter().enumerate() {
                points.push(point(&m.values, s.row(i).ok_or("missing row")?));
            }
        }
        Quantity::List { children, .. } | Quantity::Hybrid(children) => {
            for item in children {
                collect(item, points)?;
            }
        }
    }
    Ok(())
}

fn execute(mode: &str, input: &str) -> Result<Value> {
    match mode {
        "--decision" => decisions::execute(&serde_json::from_str(input)?),
        "--schematron-profile" => Ok(json!(vanaheimr_dcc::schematron::PROFILE)),
        "--schematron" => {
            let xml = if std::env::args().nth(2).as_deref() == Some("--model") {
                vanaheimr_dcc::Document::parse(input)?.to_canonical_xml()?
            } else {
                // Raw Schematron must see unresolved IDREFs and original list
                // whitespace. Only the model path requires XSD validation.
                input.to_owned()
            };
            let report = vanaheimr_dcc::schematron::validate(&xml)?;
            let findings:Vec<_> = report.findings.iter().map(|f|
                json!({"id":f.id,"role":f.role.as_str(),"location":f.location,"message":f.message})
            ).collect();
            Ok(json!({"isValid":report.is_valid(),"findings":findings,"xml":xml}))
        }
        "--mcbor-dcc-encode" => {
            let doc = vanaheimr_dcc::Document::parse(input)?;
            Ok(
                json!({"xml":doc.to_canonical_xml()?, "hex":hex::encode(doc.to_mcbor()?), "valid":true}),
            )
        }
        "--mcbor-dcc-decode" => {
            let doc = vanaheimr_dcc::mcbor::McborDocument::from_mcbor(&hex::decode(input)?)?;
            Ok(
                json!({"xml":doc.to_canonical_xml()?, "hex":hex::encode(doc.to_mcbor()?), "valid":true}),
            )
        }
        "--edit-document" => {
            let request: Value = serde_json::from_str(input)?;
            let mut model = vanaheimr_dcc::model::Document::parse(
                request["xml"].as_str().ok_or("missing XML")?,
            )?
            .into_unsigned()?;
            model.administrative_data.core_data.unique_identifier =
                request["id"].as_str().ok_or("missing identifier")?.into();
            model
                .measurement_results
                .measurement_result
                .first_mut()
                .and_then(|group| group.name.content.first_mut())
                .ok_or("missing result name")?
                .value = request["name"]
                .as_str()
                .ok_or("missing result name")?
                .into();
            if let Some(attachment) = model.document.as_mut() {
                attachment.file_name = request["file"].as_str().ok_or("missing file name")?.into();
            }
            Ok(json!({"xml": model.to_canonical_xml()?}))
        }
        "--document" => {
            let doc = vanaheimr_dcc::model::Document::parse(input)?;
            let model = doc.body();
            Ok(json!({
                "xml": doc.to_canonical_xml()?,
                "id": model.administrative_data.core_data.unique_identifier,
                "groups": model.measurement_results.measurement_result.len(),
                "signatures": doc.signatures(),
                "schemaLocation": model.schema_location,
                "reportTitle": model.report_title.is_some(),
                "comment": model.comment.is_some(),
                "document": model.document.is_some(),
            }))
        }
        "--validate" => Ok(match vanaheimr_dcc::schema::validate(input) {
            Ok(()) => json!({"valid":true}),
            Err(error) => json!({"valid":false,"error":error.to_string()}),
        }),
        "--units" => {
            let doc = DigitalCalibrationCertificate::parse_quantities(input)?;
            let [Quantity::Measurement(m)] = doc.quantities() else {
                return Err("expected scalar".into());
            };
            let p = m.point(0).ok_or("missing point")?;
            let convert = |target: &str| -> Result<Option<String>> {
                let target = target.parse()?;
                match p.unit.convert(p.first, &target) {
                    Ok(n) => Ok(Some(n.to_string())),
                    Err(Error::Unsupported(_)) => Ok(None),
                    Err(e) => Err(e.into()),
                }
            };
            Ok(
                json!({"volts":convert(r"\volt")?,"amperes":convert(r"\ampere")?,"watts":convert(r"\watt")?}),
            )
        }
        "--quantities" => {
            let doc = DigitalCalibrationCertificate::parse_quantities(input)?;
            let mut points = Vec::new();
            for q in doc.quantities() {
                collect(q, &mut points)?;
            }
            Ok(json!({"xml":doc.to_xml()?,"points":points,"id":doc.identifier()}))
        }
        "--encode-reading" => {
            let doc = DigitalCalibrationCertificate::parse(input)?;
            let [real] = doc.readings() else {
                return Err("expected one reading".into());
            };
            let bytes = real.to_dcc_mcbor()?;
            let decoded = Real::from_dcc_mcbor(&bytes)?;
            Ok(json!({"hex": hex::encode(bytes), "id": doc.identifier(),
                      "reading": [real.value(), real.unit()], "xml": doc.with_reading(0, &decoded)?}))
        }
        "--decode-reading" => {
            let real = Real::from_dcc_mcbor(&hex::decode(input)?)?;
            Ok(
                json!({"reading": [real.value(), real.unit()], "xml": real.to_xml(),
                      "hex": hex::encode(real.to_dcc_mcbor()?)}),
            )
        }
        "--mc" | "--joint" | "--validation" | "--conformity" => {
            match simulation::dispatch(input, mode) {
                Err(e)
                    if matches!(
                        e.downcast_ref::<Error>(),
                        Some(Error::Invalid(_) | Error::Limit(_))
                    ) =>
                {
                    Ok(json!({"rejected": true}))
                }
                other => other,
            }
        }
        "--gum" => match gum(input) {
            Err(e) if matches!(e.downcast_ref::<Error>(), Some(Error::Invalid(_))) => {
                Ok(json!({"rejected": true}))
            }
            other => other,
        },
        _ => Err("unknown mode".into()),
    }
}

fn main() -> Result<()> {
    // Expanded FIPS keys and signature arrays need more than the default Windows stack.
    let task = std::thread::Builder::new()
        .stack_size(32 * 1024 * 1024)
        .spawn(|| batch().map_err(|e| e.to_string()))?;
    task.join().map_err(|_| "adapter thread failed")??;
    Ok(())
}

fn batch() -> Result<()> {
    let mode = std::env::args().nth(1).ok_or("missing mode")?;
    let cases: BTreeMap<String, String> = serde_json::from_reader(io::stdin().lock())?;
    let mut output = BTreeMap::new();
    let mut keys = BTreeMap::new();
    for (name, input) in cases {
        output.insert(
            name.clone(),
            match mode.as_str() {
                "--kat" => signatures::kat(&name, &input),
                "--golden-sign" => signatures::golden(&input),
                "--sign" | "--mcbor-sign" => {
                    signatures::issue(&name, &input, mode == "--sign", &mut keys)
                }
                "--verify" | "--mcbor-verify" | "--mcbor-x509-verify" => {
                    signatures::verify(&input, mode == "--verify").or_else(|e| {
                        Ok(json!({"valid":false,"authenticated":false,"errors":[e.to_string()]}))
                    })
                }
                _ => execute(&mode, &input),
            }
            .unwrap_or_else(|e| json!({"error": e.to_string()})),
        );
    }
    serde_json::to_writer(io::stdout().lock(), &output)?;
    Ok(())
}
