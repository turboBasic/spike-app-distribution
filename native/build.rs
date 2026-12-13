use std::{env, fs, path::PathBuf};

fn main() {
    let root = PathBuf::from(env::var_os("CARGO_MANIFEST_DIR").unwrap())
        .parent()
        .unwrap()
        .to_path_buf();
    let manifest = fs::read_to_string(root.join("pyproject.toml")).expect("read project version");
    let project = manifest
        .split("[project]")
        .nth(1)
        .expect("[project] section");
    let version = project
        .lines()
        .find_map(|line| line.trim().strip_prefix("version = \"")?.strip_suffix('\"'))
        .expect("project version");
    println!("cargo:rustc-env=PORTABLE_GEO_SPIKE_VERSION={version}");
    println!(
        "cargo:rerun-if-changed={}",
        root.join("pyproject.toml").display()
    );
}
