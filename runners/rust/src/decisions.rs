//! Map the shared wire fixtures to the public decision APIs.
use super::Result;
use serde_json::{json, Value};
use vanaheimr_dcc::{assessment, Document, Error};

pub fn execute(input: &str) -> Result<Value> {
    let mut rule: Value = serde_json::from_str(input)?;
    let fields = rule.as_object_mut().ok_or("expected decision rule")?;
    let xml = fields.remove("xml").unwrap_or(Value::Null);
    let hex = fields.remove("hex").unwrap_or(Value::Null);
    let capture = fields.remove("capture").is_some_and(|value| value == true);
    let settings = rule.to_string();
    let check = || -> Result<Value> {
        if let Some(h) = hex.as_str() {
            let report = assessment::check_mcbor_statements(&hex::decode(h)?, &settings)?;
            return Ok(serde_json::from_str(&report)?);
        }
        let Some(source) = xml.as_str() else {
            let result = assessment::assess_joint(&rule["joint"].to_string())?;
            return Ok(serde_json::from_str(&result)?);
        };
        let issued;
        let document = if capture {
            issued = assessment::issue_statements(source, &settings)?;
            &issued
        } else {
            source
        };
        let mut result: Value =
            serde_json::from_str(&assessment::check_statements(document, &settings)?)?;
        if capture {
            result["xml"] = json!(document);
            result["hex"] = json!(hex::encode(Document::parse(document)?.to_mcbor()?));
        }
        Ok(result)
    };
    match check() {
        Err(e)
            if matches!(
                e.downcast_ref::<Error>(),
                Some(Error::Invalid(_) | Error::Limit(_))
            ) =>
        {
            Ok(json!({"rejected":true}))
        }
        other => other,
    }
}
