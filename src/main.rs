#![cfg_attr(windows, windows_subsystem = "windows")]
#![deny(unsafe_code)]

use std::env;
#[cfg(windows)]
#[allow(unsafe_code)]
mod windows;

use std::ffi::{OsStr, OsString};
use std::io::{self, Write};

#[cfg(windows)]
const BATCH_DISPATCH: &str = "--tj-hook-batch-dispatch";

fn main() {
    let arguments: Vec<_> = env::args_os().skip(1).collect();
    #[cfg(windows)]
    if arguments
        .first()
        .is_some_and(|argument| argument == OsStr::new(BATCH_DISPATCH))
    {
        let result = if arguments
            .get(1)
            .is_some_and(|argument| argument == OsStr::new("--"))
        {
            windows::batch_dispatch(&arguments[2..])
        } else {
            Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "invalid internal batch dispatch",
            ))
        };
        match result {
            Ok(code) => std::process::exit(code as i32),
            Err(error) => {
                let _ = writeln!(io::stderr(), "tj_hook: {error}");
                std::process::exit(127);
            }
        }
    }
    let mut preserve_descendants = false;
    let mut forwarded = Vec::new();
    let mut options = true;
    let mut separator = false;
    for argument in arguments {
        if options && argument == OsStr::new("--preserve-descendants") {
            preserve_descendants = true;
        } else if options && argument == OsStr::new("--") {
            options = false;
            separator = true;
        } else {
            forwarded.push(argument);
            options = false;
        }
    }
    if !separator && forwarded.len() == 1 && forwarded[0] == "--version" {
        let _ = writeln!(io::stdout(), "tj_hook {}", env!("CARGO_PKG_VERSION"));
        return;
    }
    match run(&forwarded, preserve_descendants) {
        Ok(code) => std::process::exit(code as i32),
        Err(error) => {
            let _ = writeln!(io::stderr(), "tj_hook: {error}");
            std::process::exit(127);
        }
    }
}

fn run(arguments: &[OsString], preserve_descendants: bool) -> io::Result<u32> {
    if arguments.is_empty() {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "usage: tj_hook -- <executable> [arguments...]",
        ));
    }
    #[cfg(windows)]
    {
        windows::run(arguments, preserve_descendants)
    }
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        let _ = preserve_descendants;
        Err(std::process::Command::new(&arguments[0])
            .args(&arguments[1..])
            .exec())
    }
}
