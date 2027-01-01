//! One isolated workload. The parent samples process memory at both barriers.
use crate::Result;
use base64::{engine::general_purpose::STANDARD as B64, Engine};
use serde_json::{json, Value};
use std::io::{self, Write};
use std::time::Instant;
use vanaheimr_dcc::{mcbor::McborDocument, Document};

pub(super) fn barrier(name: &str) -> Result<()> {
    println!("{name}");
    io::stdout().flush()?;
    if io::stdin().read_line(&mut String::new())? == 0 {
        return Err("benchmark controller disconnected".into());
    }
    Ok(())
}

pub fn run() -> Result<()> {
    let mut line = String::new();
    io::stdin().read_line(&mut line)?;
    let request: Value = serde_json::from_str(&line)?;
    let raw = B64.decode(request["input"].as_str().ok_or("missing input")?)?;
    let op = request["operation"].as_str().ok_or("missing operation")?;
    let warmup = request["warmup"].as_u64().ok_or("missing warmup")?;
    let samples = request["samples"].as_u64().ok_or("missing samples")?;
    let xml = if op.starts_with("xml-") {
        std::str::from_utf8(&raw)?
    } else {
        ""
    };
    let convert = || -> Result<Vec<u8>> {
        Ok(match op {
            "xml-xml" => Document::parse(xml)?.to_canonical_xml()?.into_bytes(),
            "xml-mcbor" => Document::parse(xml)?.to_mcbor()?,
            "mcbor-xml" => McborDocument::from_mcbor(&raw)?
                .to_canonical_xml()?
                .into_bytes(),
            "mcbor-mcbor" => McborDocument::from_mcbor(&raw)?.to_mcbor()?,
            _ => return Err("unknown benchmark".into()),
        })
    };
    let mut times = Vec::new();
    let mut reference = None;
    barrier("ready")?;
    for i in 0..warmup + samples {
        let start = Instant::now();
        let bytes = convert()?;
        let ns = start.elapsed().as_nanos() as u64;
        if i >= warmup {
            times.push(ns);
        }
        if let Some(first) = &reference {
            if first != &bytes {
                return Err("inconsistent benchmark output".into());
            }
        } else {
            reference = Some(bytes);
        }
    }
    barrier("done")?;
    let output = B64.encode(reference.ok_or("empty benchmark")?);
    println!("{}", json!({"samplesNs":times, "output":output}));
    Ok(())
}
