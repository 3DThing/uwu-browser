#![forbid(unsafe_code)]
//! Enter the lab before the dynamic loader resolves any WebKit libraries.
use std::{
    env,
    os::unix::process::CommandExt,
    process::{Command, ExitCode},
};

fn main() -> ExitCode {
    if env::args_os().len() != 1 {
        eprintln!("Внешние адреса отключены в лабораторной сборке.");
        return ExitCode::from(2);
    }
    let Ok(exe) = env::current_exe() else {
        eprintln!("Не удалось определить путь к UwU Browser.");
        return ExitCode::FAILURE;
    };
    let Some(root) = exe
        .ancestors()
        .nth(3)
        .filter(|root| root.join("scripts/lab").is_file())
    else {
        eprintln!("Запустите UwU Browser из target/release внутри проекта.");
        return ExitCode::FAILURE;
    };
    let error = Command::new(root.join("scripts/lab"))
        .args(["gtk4", "local"])
        .env_remove("BASH_ENV")
        .env_remove("ENV")
        .env_remove("LD_LIBRARY_PATH")
        .env_remove("LD_PRELOAD")
        .env("PATH", "/usr/bin:/bin")
        .exec();
    eprintln!("Не удалось открыть изолированный стенд UwU Browser: {error}");
    ExitCode::FAILURE
}
