//! Batch adapter for the supported DCC.RS profiles. Comparisons live in Python.
use serde_json::{json, Value};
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
    let mode = std::env::args().nth(1).ok_or("missing mode")?;
    let cases: BTreeMap<String, String> = serde_json::from_reader(io::stdin().lock())?;
    let mut output = BTreeMap::new();
    for (name, input) in cases {
        output.insert(
            name,
            execute(&mode, &input).unwrap_or_else(|e| json!({"error": e.to_string()})),
        );
    }
    serde_json::to_writer(io::stdout().lock(), &output)?;
    Ok(())
}
