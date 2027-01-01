use super::{json, Result, Value};
use base64::{engine::general_purpose::STANDARD as B64, Engine};
use std::collections::BTreeMap;
use vanaheimr_dcc::{
    mcbor::McborDocument,
    signatures::{cose, xml, Options, Policy, SigningKey, Trust, VerificationKey},
    Document,
};

fn bytes(value: &Value) -> Result<Vec<u8>> {
    Ok(B64.decode(value.as_str().ok_or("missing base64")?)?)
}

// Private material and the comparison challenge stay inside the dedicated
// exchange pipes. Do not attach request data or provider diagnostics to errors.
pub fn exchange(profile: &str, input: &str, importing: bool) -> Result<Value> {
    use hmac::{Hmac, KeyInit, Mac};
    use sha2::Sha256;

    let mut row: Value = serde_json::from_str(input)?;
    let algorithm = profile.parse()?;
    let Value::String(password) = row["password"].take() else {
        return Err("missing password".into());
    };
    let password = zeroize::Zeroizing::new(password);
    let challenge = zeroize::Zeroizing::new(bytes(&row["challenge"])?);
    if challenge.len() != 32 {
        return Err("invalid challenge".into());
    }
    let key = if importing {
        SigningKey::from_encrypted_pkcs8_pem(
            algorithm,
            row["pem"].as_str().ok_or("missing PEM")?,
            &password,
        )?
    } else {
        SigningKey::generate(algorithm)?
    };
    let mut mac = Hmac::<Sha256>::new_from_slice(&challenge)?;
    mac.update(key.to_pkcs8_der()?.as_bytes());
    let mut result = json!({"tag":B64.encode(mac.finalize().into_bytes()),"spki":B64.encode(key.verification_key().spki())});
    if importing {
        let doc = Document::parse(row["xml"].as_str().ok_or("missing XML")?)?;
        result["cose"] = json!(hex::encode(cose::sign(
            &doc.to_mcbor()?,
            &key,
            Default::default()
        )?));
        result["xml"] = json!(xml::sign(
            &doc.to_canonical_xml()?,
            &key,
            row["coSign"] == true
        )?);
    } else {
        let pem = key.to_encrypted_pkcs8_pem_with_iterations(&password, 1000)?;
        result["pem"] = json!(pem.as_str());
    }
    Ok(result)
}

pub fn kat(name: &str, input: &str) -> Result<Value> {
    let row: Value = serde_json::from_str(input)?;
    let key = VerificationKey::from_spki(name.parse()?, &bytes(&row["spki"])?)?;
    if name.starts_with("hash-") {
        let msg = bytes(&row["message"])?;
        let sig = bytes(&row["signature"])?;
        return Ok(
            json!({"valid":key.verify(&msg,&sig,&bytes(&row["context"])?) ,"mismatch":key.verify(&msg,&sig,&[])}),
        );
    }
    let msg = bytes(&row["m"])?;
    let sig = bytes(&row["sWithContext"])?;
    Ok(
        json!({"empty":key.verify(&msg,&bytes(&row["s"])?,&[]),"context":key.verify(&msg,&sig,&bytes(&row["ctx"])?),"mismatch":key.verify(&msg,&sig,&[])}),
    )
}

pub fn golden(input: &str) -> Result<Value> {
    let row: Value = serde_json::from_str(input)?;
    let doc = Document::parse(row["xml"].as_str().ok_or("missing XML")?)?;
    let seed = row["pkcs8"]
        .as_str()
        .and_then(|s| s.strip_prefix("302e020100300506032b657004220420"))
        .ok_or("expected Ed25519 test seed")?;
    let key = SigningKey::from_seed("ed25519".parse()?, &hex::decode(seed)?)?;
    if let Some(cert) = row.get("leaf") {
        let der = bytes(cert)?;
        let certificates = &[der.as_slice()];
        let payload = doc.to_mcbor()?;
        let sign = |thumbprint| {
            cose::sign(
                &payload,
                &key,
                cose::SignOptions {
                    certificates,
                    thumbprint,
                    ..Default::default()
                },
            )
        };
        return Ok(json!({"x5chain":hex::encode(sign(false)?),"x5t":hex::encode(sign(true)?)}));
    }
    Ok(
        json!({"xml":xml::sign(&doc.to_canonical_xml()?,&key,false)?,"hex":hex::encode(cose::sign(&doc.to_mcbor()?,&key,Default::default())?)}),
    )
}

pub fn issue(
    name: &str,
    input: &str,
    is_xml: bool,
    cache: &mut BTreeMap<String, SigningKey>,
) -> Result<Value> {
    let (action, profile) = name.split_once(':').unwrap_or(("", name));
    let profile = profile.split('#').next().ok_or("missing profile")?;
    let mut keys = Vec::new();
    let mut data = if action == "append" || action == "raw" && is_xml {
        input.to_string()
    } else {
        let doc = Document::parse(input)?;
        if is_xml {
            doc.to_canonical_xml()?
        } else {
            hex::encode(doc.to_mcbor()?)
        }
    };
    for part in profile.split('+').skip(usize::from(action == "append")) {
        if !cache.contains_key(part) {
            cache.insert(part.into(), SigningKey::generate(part.parse()?)?);
        }
        let key = &cache[part];
        data = if is_xml {
            xml::sign(&data, key, profile.contains('+') || action == "first")?
        } else {
            let raw = hex::decode(&data)?;
            hex::encode(if action == "append" || !keys.is_empty() {
                cose::append(&raw, key, Default::default())?
            } else {
                cose::sign(&raw, key, Default::default())?
            })
        };
        keys.push(B64.encode(key.verification_key().spki()));
    }
    Ok(json!({(if is_xml{"xml"}else{"hex"}):data,"keys":keys}))
}

pub fn verify(input: &str, is_xml: bool) -> Result<Value> {
    let row: Value = serde_json::from_str(input)?;
    let profile = row["profile"].as_str().ok_or("missing profile")?;
    let mut keys = Vec::new();
    let certs;
    let pins;
    let trust = if row["embedded"] == true {
        Trust::Embedded
    } else if let Some(values) = row["certs"].as_array() {
        certs = values.iter().map(bytes).collect::<Result<Vec<_>>>()?;
        pins = certs.iter().map(Vec::as_slice).collect::<Vec<_>>();
        Trust::Certificates(&pins)
    } else {
        let values = row["keys"].as_array().ok_or("missing keys")?;
        if values.len() != profile.split('+').count() {
            return Err("key count".into());
        }
        for (name, value) in profile.split('+').zip(values) {
            keys.push(VerificationKey::from_spki(name.parse()?, &bytes(value)?)?);
        }
        Trust::Pinned(&keys)
    };
    let policy = match row["policy"].as_str() {
        Some("RequireHybrid") => Policy::Hybrid,
        Some("RequirePostQuantum") => Policy::PostQuantum,
        Some("RequireAllPresentValid") | None => Policy::All,
        _ => return Err("unknown policy".into()),
    };
    let opts = Options {
        trust,
        policy,
        ..Default::default()
    };
    let mut xml = None;
    let mut count = 0;
    let report = if is_xml {
        xml::verify(row["xml"].as_str().ok_or("missing XML")?, opts)?
    } else {
        let data = hex::decode(row["hex"].as_str().ok_or("missing COSE")?)?;
        if row["recover"] == true {
            let (report, payload) = cose::open(&data, &[], opts)?;
            let doc = McborDocument::from_mcbor(&payload)?;
            count = doc.signatures().len();
            xml = Some(doc.to_canonical_xml()?);
            report
        } else {
            cose::verify(&data, &[], opts)?
        }
    };
    let same = report
        .signatures
        .iter()
        .map(|s| s.algorithm.name())
        .eq(profile.split('+'));
    Ok(
        json!({"valid":report.valid()&&same,"authenticated":report.authenticated,"integrity":report.integrity,"schemaValid":report.schema_valid,"policy":report.policy_satisfied,"xml":xml,"xmlSigCount":count}),
    )
}
