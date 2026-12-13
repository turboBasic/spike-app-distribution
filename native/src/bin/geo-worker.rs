use rand_chacha::ChaCha8Rng;
use rand_core::{RngCore, SeedableRng};
use serde::{Deserialize, Serialize};
use std::io::{self, Read};

const PROTOCOL_VERSION: u32 = 1;
const MAX_REQUEST_BYTES: usize = 4096;
const MIN_SAMPLES: u64 = 1;
const MAX_SAMPLES: u64 = 10_000_000;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request {
    operation: String,
    protocol_version: u32,
    seed: Option<u64>,
    samples: Option<u64>,
}

#[derive(Debug, Serialize)]
struct Response {
    protocol_version: u32,
    operation: &'static str,
    seed: u64,
    samples: u64,
    estimate: f64,
}

#[derive(Serialize)]
struct ErrorResponse {
    protocol_version: u32,
    error: ErrorDetail,
}

#[derive(Serialize)]
struct ErrorDetail {
    code: &'static str,
    message: String,
}

fn error(code: &'static str, message: impl Into<String>) -> ErrorResponse {
    ErrorResponse {
        protocol_version: PROTOCOL_VERSION,
        error: ErrorDetail {
            code,
            message: message.into(),
        },
    }
}

fn calculate(seed: u64, samples: u64) -> f64 {
    let mut rng = ChaCha8Rng::seed_from_u64(seed);
    let inside = (0..samples)
        .filter(|_| {
            let x = rng.next_u32() as f64 / (u32::MAX as f64 + 1.0);
            let y = rng.next_u32() as f64 / (u32::MAX as f64 + 1.0);
            x * x + y * y <= 1.0
        })
        .count();
    4.0 * inside as f64 / samples as f64
}

fn handle(input: &[u8]) -> Result<Response, ErrorResponse> {
    let request: Request =
        serde_json::from_slice(input).map_err(|e| error("invalid_json", e.to_string()))?;
    if request.protocol_version != PROTOCOL_VERSION {
        return Err(error("unsupported_version", "protocol_version must be 1"));
    }
    if request.operation != "calculate" {
        return Err(error("unknown_operation", "operation must be calculate"));
    }
    let seed = request
        .seed
        .ok_or_else(|| error("invalid_request", "seed is required"))?;
    let samples = request
        .samples
        .ok_or_else(|| error("invalid_request", "samples is required"))?;
    if !(MIN_SAMPLES..=MAX_SAMPLES).contains(&samples) {
        return Err(error(
            "invalid_samples",
            "samples must be between 1 and 10000000",
        ));
    }
    Ok(Response {
        protocol_version: PROTOCOL_VERSION,
        operation: "calculate",
        seed,
        samples,
        estimate: calculate(seed, samples),
    })
}

fn main() {
    if std::env::args().nth(1).as_deref() == Some("--version") {
        println!("{}", env!("PORTABLE_GEO_SPIKE_VERSION"));
        return;
    }
    let mut input = Vec::new();
    let result = io::stdin()
        .take((MAX_REQUEST_BYTES + 1) as u64)
        .read_to_end(&mut input);
    let response = match result {
        Err(e) => Err(error("io_error", e.to_string())),
        Ok(_) if input.len() > MAX_REQUEST_BYTES => {
            Err(error("request_too_large", "request exceeds 4096 bytes"))
        }
        Ok(_) => handle(&input),
    };
    match response {
        Ok(response) => println!(
            "{}",
            serde_json::to_string(&response).expect("serialize response")
        ),
        Err(response) => {
            eprintln!("{}", response.error.message);
            println!(
                "{}",
                serde_json::to_string(&response).expect("serialize error")
            );
            std::process::exit(2);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn request(operation: &str, version: u32, seed: u64, samples: u64) -> Vec<u8> {
        serde_json::to_vec(&serde_json::json!({"operation": operation, "protocol_version": version, "seed": seed, "samples": samples})).unwrap()
    }

    #[test]
    fn identical_requests_are_deterministic() {
        assert_eq!(calculate(42, 100_000), calculate(42, 100_000));
    }

    #[test]
    fn seeded_estimate_is_plausible() {
        let estimate = calculate(42, 100_000);
        assert!((3.0..3.3).contains(&estimate), "{estimate}");
    }

    #[test]
    fn validates_protocol_and_sample_boundaries() {
        assert_eq!(handle(b"{").unwrap_err().error.code, "invalid_json");
        assert_eq!(
            handle(&request("other", 1, 0, 1)).unwrap_err().error.code,
            "unknown_operation"
        );
        assert_eq!(
            handle(&request("calculate", 2, 0, 1))
                .unwrap_err()
                .error
                .code,
            "unsupported_version"
        );
        for samples in [0, 10_000_001] {
            assert_eq!(
                handle(&request("calculate", 1, 0, samples))
                    .unwrap_err()
                    .error
                    .code,
                "invalid_samples"
            );
        }
        assert!(handle(&request("calculate", 1, 0, 1)).is_ok());
        assert!(handle(&request("calculate", 1, 0, 10_000_000)).is_ok());
    }
}
