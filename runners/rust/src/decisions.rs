//! Issue and re-evaluate DCC statements on XML and binary certificates.
use super::{matrix, row, Result};
use serde_json::{json, Value};
use vanaheimr_dcc::{
    decision::{matches_statement, Bounds, DecisionRule, Guard, JointRegion, JointRule, Mode},
    mcbor::McborDocument,
    model::{DataEntry, Quantity, StatementList, StatementMetaData},
    parse_decimal, schema, schematron, Decimal, Document, Error,
};
fn string(v: &Value) -> Result<&str> {
    v.as_str().ok_or("missing text".into())
}
fn items(v: &Value) -> Result<&[Value]> {
    v.as_array()
        .map(Vec::as_slice)
        .ok_or("missing array".into())
}
fn decimal(v: &Value) -> Result<Decimal> {
    Ok(parse_decimal(string(v)?)?)
}
fn bounds(v: &Value) -> Result<Bounds> {
    Ok(Bounds::new(
        v.get("lower").map(decimal).transpose()?.as_ref(),
        v.get("upper").map(decimal).transpose()?.as_ref(),
    )?)
}
fn region(r: &Value) -> Result<JointRegion> {
    if let Some(b) = r.get("box") {
        Ok(JointRegion::cartesian(
            items(b)?.iter().map(bounds).collect::<Result<_>>()?,
        )?)
    } else {
        let radius = r
            .get("radius")
            .map(decimal)
            .transpose()?
            .unwrap_or(parse_decimal("1")?);
        Ok(JointRegion::ellipsoid(
            &row(&r["center"])?,
            &matrix(&r["shape"])?,
            &radius,
        )?)
    }
}
fn statements(v: &Value, qs: &[&Quantity]) -> Result<Vec<StatementMetaData>> {
    if let Some(j) = v.get("joint") {
        let units = items(&j["units"])?
            .iter()
            .map(string)
            .collect::<Result<Vec<_>>>()?;
        let rule = JointRule::new(
            &units,
            region(&j["tolerance"])?,
            j.get("acceptance").map(region).transpose()?,
        )?;
        let mut rows = vec![rule.statement(qs)?];
        let axes = items(&j["individual"])?;
        if axes.len() != qs.len() {
            return Err("axis count".into());
        }
        for ((a, u), q) in axes.iter().zip(units).zip(qs) {
            rows.push(
                DecisionRule::new(Mode::Binary, u, bounds(a)?, Guard::Simple)?.statement(&[*q])?,
            );
        }
        return Ok(rows);
    }
    let mode = match string(&v["mode"])? {
        "binary" => Mode::Binary,
        "nonBinary" => Mode::NonBinary,
        "passOnly" => Mode::PassOnly,
        "failOnly" => Mode::FailOnly,
        _ => return Err(Error::Invalid("decision mode").into()),
    };
    let guard = match (v.get("guard"), v.get("acceptance"), v.get("multiplier")) {
        (None, None, None) => Guard::Simple,
        (Some(w), None, None) => Guard::Fixed(decimal(w)?),
        (None, Some(a), None) => Guard::Acceptance(bounds(a)?),
        (None, None, Some(r)) => Guard::Expanded(decimal(r)?),
        _ => return Err(Error::Invalid("multiple guards").into()),
    };
    let rule = DecisionRule::new(mode, string(&v["unit"])?, bounds(&v["tolerance"])?, guard)?;
    Ok(vec![rule.statement(qs)?])
}
fn errors(xml: &str) -> Result<Vec<&'static str>> {
    Ok(schematron::validate(xml)?
        .findings
        .into_iter()
        .filter(|f| f.role == schematron::Role::Error)
        .map(|f| f.id)
        .collect())
}
pub fn execute(v: &Value) -> Result<Value> {
    let decoded;
    let input = if let Some(h) = v.get("hex") {
        decoded = McborDocument::from_mcbor(&hex::decode(string(h)?)?)?.to_canonical_xml()?;
        &decoded
    } else {
        string(&v["xml"])?
    };
    if schema::validate(input).is_err() {
        return Ok(json!({"rejected":true,"errors":errors(input)?}));
    }
    let mut body = Document::parse(input)?.into_unsigned()?;
    let qs = body
        .measurement_results
        .measurement_result
        .iter()
        .flat_map(|m| &m.results.result)
        .flat_map(|r| &r.data.entries)
        .map(|item| match item {
            DataEntry::Quantity(q) => Ok(q.as_ref()),
            _ => Err("expected quantity"),
        })
        .collect::<std::result::Result<Vec<_>, _>>()?;
    let expected = match statements(v, &qs) {
        Ok(rows) => rows,
        Err(e) if matches!(e.downcast_ref::<Error>(), Some(Error::Invalid(_))) => {
            return Ok(json!({"rejected":true}))
        }
        Err(e) => return Err(e),
    };
    let capture = v["capture"] == true;
    if capture {
        body.administrative_data.statements = Some(Box::new(StatementList {
            statement: expected.clone(),
        }));
    }
    let xml = body.to_canonical_xml()?;
    let rows = &body
        .administrative_data
        .statements
        .as_ref()
        .ok_or("missing statements")?
        .statement;
    let s = rows.first().ok_or("empty statements")?;
    let statuses = if let Some(list) = &s.conformity_xml_list {
        list.split_ascii_whitespace().collect::<Vec<_>>()
    } else {
        vec![s.conformity.as_deref().ok_or("missing status")?]
    };
    let mut result = json!({"statuses":statuses,"convention":s.convention,
        "consistent":rows.len()==expected.len()&&expected.iter().zip(rows).all(|(e,a)|matches_statement(e,a)),
        "valid":schema::validate(&xml).is_ok(),"errors":errors(if capture {&xml}else{input})?});
    if v.get("joint").is_some() {
        result["individual"] = json!(rows[1..].iter().map(|r| &r.conformity).collect::<Vec<_>>());
    }
    if capture {
        result["xml"] = json!(xml);
        result["hex"] = json!(hex::encode(body.to_mcbor()?));
    }
    Ok(result)
}
