use std::{env, fs, process::{Command, exit}};

fn main() {
    let executable = env::current_exe()
        .and_then(fs::canonicalize)
        .unwrap_or_else(|error| fail(error));
    let bin = executable.parent().unwrap_or_else(|| fail("launcher has no parent directory"));
    let runtime = bin.parent().unwrap_or_else(|| fail("launcher is not in a bin directory")).join("runtime");
    let python = if cfg!(windows) {
        runtime.join("python/python.exe")
    } else {
        runtime.join("python/bin/python3.13")
    };
    if !python.is_file() {
        fail(format!("bundled Python not found: {}", python.display()));
    }

    let mut command = Command::new(python);
    command.arg("-I").arg("-B").arg("-m").arg("portable_geo_spike");
    command.args(env::args_os().skip(1));
    for key in ["PYTHONHOME", "PYTHONPATH", "PYTHONEXECUTABLE", "__PYVENV_LAUNCHER__"] {
        command.env_remove(key);
    }
    let status = command.status().unwrap_or_else(|error| fail(format!("could not start bundled Python: {error}")));
    exit(status.code().unwrap_or(1));
}

fn fail(error: impl std::fmt::Display) -> ! {
    eprintln!("portable-geo-spike launcher: {error}");
    exit(1)
}
