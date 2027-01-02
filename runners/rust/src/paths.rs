use super::{json, Result, Value};
use base64::{engine::general_purpose::STANDARD as B64, Engine};
use std::io::{self, Write};
use vanaheimr_dcc::signatures::{cose, xml, Options, SigningKey, Trust};

fn bytes(v: &Value) -> Result<Vec<u8>> {
    Ok(B64.decode(v.as_str().ok_or("expected bytes")?)?)
}

pub fn run(sign: bool) -> Result<()> {
    if sign {
        let key = SigningKey::generate("p256".parse()?)?;
        println!("{}", B64.encode(key.verification_key().spki()));
        io::stdout().flush()?;
        let req: Value = serde_json::from_reader(io::stdin().lock())?;
        let leaf = bytes(&req["leaf"])?;
        let issuer = bytes(&req["issuer"])?;
        let chain: &[&[u8]] = &[&leaf, &issuer];
        let xml = xml::sign_with_chain(
            req["xml"].as_str().ok_or("xml")?,
            &key,
            false,
            Default::default(),
            chain,
        )?;
        let cose = cose::sign(
            &bytes(&req["payload"])?,
            &key,
            cose::SignOptions {
                certificates: chain,
                ..Default::default()
            },
        )?;
        return Ok(serde_json::to_writer(
            io::stdout().lock(),
            &json!({"xml":xml,"cose":B64.encode(cose)}),
        )?);
    }
    let cases: Value = serde_json::from_reader(io::stdin().lock())?;
    let mut out = json!({});
    for (name, row) in cases.as_object().ok_or("cases")? {
        let roots = row["anchors"]
            .as_array()
            .ok_or("anchors")?
            .iter()
            .map(bytes)
            .collect::<Result<Vec<_>>>()?;
        let anchors: Vec<_> = roots.iter().map(Vec::as_slice).collect();
        let options = Options {
            trust: Trust::Authorities {
                anchors: &anchors,
                at: row["at"].as_i64().ok_or("time")?,
            },
            ..Default::default()
        };
        let r = if let Some(source) = row["xml"].as_str() {
            xml::verify(source, options)
        } else {
            cose::verify(&bytes(&row["cose"])?, &[], options)
        }?;
        let signers: Vec<_> = r
            .signatures
            .iter()
            .map(|s| {
                json!({
                    "valid": s.valid,
                    "algorithm": s.algorithm.name(),
                    "path": s.path.as_ref().map(|p| p.to_json())
                })
            })
            .collect();
        out[name] =
            json!({"integrity":r.integrity,"authenticated":r.authenticated,"signers":signers});
    }
    Ok(serde_json::to_writer(io::stdout().lock(), &out)?)
}
