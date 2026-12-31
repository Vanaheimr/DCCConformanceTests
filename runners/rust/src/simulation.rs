//! Only the shared measurement models and the translation to the runner protocol.
use super::{matrix, row, Result};
use serde_json::{json, Value};
use vanaheimr_dcc::{
    dsi::{Estimate, Quantity},
    monte_carlo::*,
    parse_decimal as dec, Decimal, Error,
};

fn strings(xs: &[Decimal]) -> Vec<String> {
    xs.iter().map(ToString::to_string).collect()
}
fn read_region(q: Quantity) -> Result<Value> {
    let (points, mu) = match &q {
        Quantity::Measurement(m) if m.name() == "realListXMLList" => (
            (0..m.values.first().len())
                .map(|i| m.point(i))
                .collect::<Option<Vec<_>>>(),
            m.joint.as_ref(),
        ),
        Quantity::Series(s) if q.name() == "realList" => (
            (0..s.rows.len()).map(|i| s.row(i)).collect(),
            s.joint.as_ref(),
        ),
        _ => return Err("expected real list".into()),
    };
    let points = points.ok_or("incomplete point")?;
    let (shape, m, k, p) = match &mu.ok_or("missing joint uncertainty")?.estimate {
        Estimate::Rectangular(m, k, p) => ("rectangular", m, k, p),
        Estimate::Ellipsoidal(m, k, p) => ("ellipsoidal", m, k, p),
        _ => return Err("missing joint region".into()),
    };
    let mut values = Vec::new();
    let mut products = Vec::new();
    for j in 0..m.columns.len() {
        let mut col = Vec::new();
        let mut units = Vec::new();
        for i in 0..points.len() {
            let (x, u) = m.get(i, j).ok_or("short covariance column")?;
            col.push(x.as_str());
            units.push(u.as_str());
        }
        if m.get(points.len(), j).is_some() {
            return Err("long covariance column".into());
        }
        values.push(col);
        products.push(units);
    }
    Ok(
        json!({"region":shape,"k":k.values()[0].as_str(),"probability":p.values()[0].as_str(),
        "estimates":points.iter().map(|x|x.first.as_str()).collect::<Vec<_>>(),
        "units":points.iter().map(|x|x.unit.as_str()).collect::<Vec<_>>(),
        "covariance":values,"products":products}),
    )
}
fn count(x: &Value) -> Result<usize> {
    Ok(usize::try_from(x.as_u64().ok_or("expected count")?)?)
}
fn options(v: &Value) -> Result<Adaptive> {
    Ok(Adaptive {
        max_batches: count(&v["maxBatches"])?,
        digits: if v["digits"].is_null() {
            2
        } else {
            count(&v["digits"])?
        },
    })
}
fn scalar(v: &Value, c: &Coverage, r: &mut Sampler) -> Result<Value> {
    let name = v["interval"].as_str().ok_or("missing interval")?;
    let interval = match name {
        "symmetric" => Interval::Symmetric,
        "shortest" => Interval::Shortest,
        _ => return Err(Error::Invalid("interval").into()),
    };
    let gaussian = if v["covariance"].is_null() {
        None
    } else {
        Some(Gaussian::new(
            row(&v["means"])?,
            &matrix(&v["covariance"])?,
        )?)
    };
    let (a, b, zero) = (dec("-1")?, dec("1")?, dec("0")?);
    let mut values = Vec::new();
    let capture = v["capture"] == true;
    let kind = v["model"].as_str();
    let model = || -> vanaheimr_dcc::Result<Decimal> {
        let x = match kind {
            Some("normal") => r.normal(&zero, &b)?,
            Some("rectangular") => r.rectangular(&a, &b)?,
            Some("triangular") => r.triangular(&a, &b)?,
            Some("constant") => dec("17.125")?,
            Some("negative") => r.normal(&zero, &a)?,
            Some("reversed") => r.rectangular(&b, &a)?,
            Some("square") => {
                let t = r.rectangular(&a, &b)?;
                multiply(&t, &t)?
            }
            Some("difference" | "joint") => {
                let x = gaussian
                    .as_ref()
                    .ok_or(Error::Invalid("missing covariance"))?
                    .draw(r)?;
                if x.len() < 2 {
                    return Err(Error::Invalid("expected at least two inputs"));
                }
                if kind == Some("joint") {
                    multiply(&x[0], &x[1])?
                } else {
                    x[0].checked_sub(&x[x.len() - 1])?
                }
            }
            _ => return Err(Error::Unsupported("test model")),
        };
        if capture {
            values.push(x.clone())
        }
        Ok(x)
    };
    let mut out = json!({});
    let result = if let Some(xml) = v["xml"].as_str() {
        let Quantity::Measurement(m) = Quantity::parse(xml)? else {
            return Err("expected samples".into());
        };
        if m.name() != "realListXMLList"
            || m.metadata
                .unit
                .as_ref()
                .is_none_or(|u| u.values().len() != 1 || u.values()[0].as_str() != r"\volt")
        {
            return Err("expected volts".into());
        }
        let xs = m
            .values
            .first()
            .iter()
            .map(|x| x.decimal().cloned())
            .collect::<Option<Vec<_>>>()
            .ok_or("non-finite sample")?;
        summarize(&xs, c, interval)?
    } else if v["samples"].is_array() {
        summarize(&row(&v["samples"])?, c, interval)?
    } else if !v["maxBatches"].is_null() {
        let t = adaptive(options(v)?, c, interval, model)?;
        out = json!({"batches":t.batches,"converged":t.converged,"tolerance":t.tolerances[0].to_string()});
        t.result
    } else {
        propagate(count(&v["trials"])?, c, interval, model)?
    };
    if capture {
        out["xml"] = json!(Quantity::real_list(&values, &[r"\volt"])?.to_xml());
        out["resultXml"] = json!(result.to_dsi(r"\volt")?.to_xml());
    }
    out["mean"] = json!(result.estimate.to_string());
    out["u"] = json!(result.u.to_string());
    out["lower"] = json!(result.lower.to_string());
    out["upper"] = json!(result.upper.to_string());
    out["interval"] = json!(name);
    out["trials"] = json!(result.trials);
    out["probability"] = json!(result.probability.to_string());
    Ok(out)
}

fn joint(v: &Value, c: &Coverage, r: &mut Sampler) -> Result<Value> {
    let name = v["region"].as_str().ok_or("missing region")?;
    let region = match name {
        "ellipsoidal" => Region::Ellipsoidal,
        "rectangular" => Region::Rectangular,
        _ => return Err(Error::Invalid("region").into()),
    };
    if !v["bins"].is_null() {
        let g = smallest_region(&matrix(&v["samples"])?, count(&v["bins"])?, c)?;
        return Ok(
            json!({"minimum":strings(&g.minimum),"maximum":strings(&g.maximum),"covered":g.covered,
            "cells":g.cells.iter().map(|v|json!({"indices":v.indices,"count":v.count})).collect::<Vec<_>>() }),
        );
    }
    let kind = v["model"].as_str();
    let mut i = 0;
    let (a, b, z, u, low, high) = (
        dec("-1")?,
        dec("1")?,
        dec("0")?,
        dec(".316227766016837933")?,
        dec("-2.3874672772626644")?,
        dec("2.3874672772626644")?,
    );
    let model = || -> vanaheimr_dcc::Result<Vec<Decimal>> {
        Ok(match kind {
            Some("shared") => {
                let x = r.normal(&z, &u)?;
                let y = r.normal(&z, &u)?;
                let t = r.rectangular(&low, &high)?;
                vec![x.checked_add(&t)?, y.checked_add(&t)?]
            }
            Some("nonlinear") => {
                let x = r.rectangular(&a, &b)?;
                let y = r.rectangular(&a, &b)?;
                vec![x.checked_sub(&y)?, multiply(&x, &y)?, multiply(&x, &x)?]
            }
            Some("stable" | "drift" | "tails") => {
                let odd = i % 20000 >= 10000;
                let x = if i % 2 == 0 { -1 } else { 1 };
                let y = if kind == Some("drift") && odd && i % 10000 < 8000 {
                    x
                } else if i % 4 < 2 {
                    -1
                } else {
                    1
                };
                let scale = if kind == Some("tails") && odd {
                    if i % 10000 < 2500 {
                        2
                    } else {
                        0
                    }
                } else {
                    1
                };
                i += 1;
                vec![Decimal::from_int(scale * x)?, Decimal::from_int(scale * y)?]
            }
            _ => return Err(Error::Unsupported("test model")),
        })
    };
    let mut out = json!({});
    let t = if v["samples"].is_array() {
        summarize_many(&matrix(&v["samples"])?, c, region)?
    } else if !v["maxBatches"].is_null() {
        let t = adaptive_many(options(v)?, c, region, model)?;
        let d = t.result.u.len();
        out = json!({"converged":t.converged,"batches":t.batches,"tolerances":strings(&t.tolerances[..d]),
            "rho":t.tolerances[d].to_string(),"kappa":t.tolerances[d+1].to_string()});
        t.result
    } else {
        propagate_many(count(&v["trials"])?, c, region, model)?
    };
    if let Some(fmt) = v["format"].as_str() {
        let units = v["units"]
            .as_array()
            .ok_or("missing units")?
            .iter()
            .map(Value::as_str)
            .collect::<Option<Vec<_>>>()
            .ok_or("missing units")?;
        out["xml"] = json!(t.to_dsi(&units, fmt == "compact")?.to_xml());
    }
    out["trials"] = json!(t.trials);
    out["probability"] = json!(t.probability.to_string());
    out["region"] = json!(name);
    out["estimates"] = json!(strings(&t.estimates));
    out["u"] = json!(strings(&t.u));
    out["covariance"] = json!(t.covariance.iter().map(|r| strings(r)).collect::<Vec<_>>());
    out["correlation"] = json!(t
        .correlation
        .iter()
        .map(|r| r
            .iter()
            .map(|x| x.as_ref().map(ToString::to_string))
            .collect::<Vec<_>>())
        .collect::<Vec<_>>());
    out["k"] = json!(t.k.to_string());
    out["rank"] = json!(t.rank);
    out["covered"] = json!(t.covered);
    Ok(out)
}

pub fn execute(input: &str, many: bool) -> Result<Value> {
    let v: Value = serde_json::from_str(input)?;
    if many {
        if let Some(xml) = v["xml"].as_str() {
            return read_region(Quantity::parse(xml)?);
        }
    } else if let Some(xml) = v["resultXml"].as_str() {
        let Quantity::Measurement(m) = Quantity::parse(xml)? else {
            return Err("expected scalar".into());
        };
        let point = m.point(0).ok_or("missing point")?;
        if m.name() != "real" || point.unit.as_str() != r"\volt" {
            return Err("expected volts".into());
        }
        let Estimate::Interval(u, l, h, p) =
            &point.uncertainty.ok_or("missing uncertainty")?.estimate
        else {
            return Err("expected interval".into());
        };
        return Ok(
            json!({"mean":point.first.as_str(),"u":u.values()[0].as_str(),"lower":l.values()[0].as_str(),
            "upper":h.values()[0].as_str(),"probability":p.values()[0].as_str()}),
        );
    }
    let mut random = Sampler::new(v["seed"].as_str().unwrap_or("0").parse()?);
    let c = Coverage::new(dec(v["probability"]
        .as_str()
        .ok_or("missing probability")?)?)?;
    if many {
        joint(&v, &c, &mut random)
    } else {
        scalar(&v, &c, &mut random)
    }
}

pub fn dispatch(input: &str, mode: &str) -> Result<Value> {
    use vanaheimr_dcc::assessment;
    if matches!(mode, "--mc" | "--joint") {
        return execute(input, mode == "--joint");
    }
    let mut v: Value = serde_json::from_str(input)?;
    if mode == "--conformity" {
        if v["kind"] == "mpe" {
            v["relativeMpePercent"] = json!("1")
        }
        return Ok(serde_json::from_str(&assessment::assess_conformity(
            &v.to_string(),
        )?)?);
    }
    v["unit"] = json!(r"\volt");
    let mut random = Sampler::new(v["seed"].as_str().unwrap_or("0").parse()?);
    let (a, b, z) = (dec("-1")?, dec("1")?, dec("0")?);
    let shift = dec(v["shift"].as_str().unwrap_or("0"))?;
    let mut i = 0;
    let result = assessment::validate_gum(&v.to_string(), || {
        Ok(match v["model"].as_str() {
            Some("normal") => random.normal(&z, &b)?,
            Some("rectangular") => random.rectangular(&a, &b)?,
            Some("constant") => dec("17.125")?,
            Some("square") => {
                let x = random.rectangular(&a, &b)?;
                multiply(&x, &x)?
            }
            Some("shift") => {
                let offset = if i >= 10000 { &shift } else { &z };
                let x = offset.checked_add(if i % 2 == 0 { &a } else { &b })?;
                i += 1;
                x
            }
            _ => return Err(Error::Unsupported("validation model")),
        })
    })?;
    Ok(serde_json::from_str(&result)?)
}
