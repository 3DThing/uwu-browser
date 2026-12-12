//! Linux/Wayland launch boundary. Keep OS-specific checks out of the navigation model.
use std::env;

fn isolated(devices: &str) -> bool {
    devices
        .lines()
        .skip(2)
        .filter_map(|line| line.split_once(':').map(|x| x.0.trim()))
        .eq(["lo"])
}

// These are prerequisites of scripts/lab. The actual network boundary is bwrap.
pub fn lab_environment() -> bool {
    env::args_os().len() == 1
        && env::var("HOME").as_deref() == Ok("/tmp/user")
        && env::var("XDG_RUNTIME_DIR").as_deref() == Ok("/run/lab")
        && env::var("WAYLAND_DISPLAY").as_deref() == Ok("wayland-0")
        && env::var("GDK_BACKEND").as_deref() == Ok("wayland")
        && !env::vars_os().any(|(key, _)| key.as_encoded_bytes().starts_with(b"WEBKIT_"))
        && isolated(&std::fs::read_to_string("/proc/net/dev").unwrap_or_default())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn rejects_missing_or_external_interfaces() {
        assert!(!isolated(""));
        assert!(isolated("a\nb\n lo: 0"));
        assert!(!isolated("a\nb\n lo: 0\n eth0: 0"));
    }
}
