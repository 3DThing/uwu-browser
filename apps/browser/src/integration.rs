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
    (cfg!(test) || env::args_os().len() == 1)
        && env::var("HOME").as_deref() == Ok("/tmp/user")
        && env::var("XDG_RUNTIME_DIR").as_deref() == Ok("/run/lab")
        && env::var("WAYLAND_DISPLAY").as_deref() == Ok("wayland-0")
        && env::var("GDK_BACKEND").as_deref() == Ok("wayland")
        && !env::vars_os().any(|(key, _)| key.as_encoded_bytes().starts_with(b"WEBKIT_"))
        && (online() || isolated(&std::fs::read_to_string("/proc/net/dev").unwrap_or_default()))
}

pub fn online() -> bool {
    env::var("UWU_LAB_MODE").as_deref() == Ok("online")
}

fn dark_surface(rgb: &str) -> bool {
    let n = u32::from_str_radix(rgb, 16).unwrap_or(0x2f2030);
    let (r, g, b) = ((n >> 16) & 255, (n >> 8) & 255, n & 255);
    299 * r + 587 * g + 114 * b < 128000
}

pub fn apply_color_scheme() {
    use gtk4::{glib::EnumClass, prelude::*};
    let Some(settings) = gtk4::Settings::default() else {
        return;
    };
    let palette = env::var("UWU_PALETTE").unwrap_or_default();
    let dark = dark_surface(palette.split_whitespace().next().unwrap_or_default());
    // WebKit reads the interface scheme on GTK 4.20+. Keep the GTK 4.10 fallback.
    let key = "gtk-interface-color-scheme";
    if let Some(value) = settings
        .find_property(key)
        .and_then(|p| EnumClass::with_type(p.value_type()))
        .and_then(|c| c.to_value_by_nick(if dark { "dark" } else { "light" }))
    {
        settings.set_property_from_value(key, &value);
    } else {
        settings.set_gtk_application_prefer_dark_theme(dark);
    }
}

pub fn palette() -> String {
    let source = env::var("UWU_PALETTE").unwrap_or_default();
    let mut colors = source.split_whitespace();
    [
        ("surface", "2f2030"),
        ("ink", "efcbdf"),
        ("accent", "efa8ce"),
        ("chrome", "372337"),
    ]
    .into_iter()
    .map(|(name, fallback)| {
        let rgb = colors
            .next()
            .filter(|s| s.len() == 6 && s.bytes().all(|c| c.is_ascii_hexdigit()))
            .unwrap_or(fallback);
        format!("@define-color uwu_{name} #{rgb};\n")
    })
    .collect()
}

pub fn emblem() -> gtk4::Image {
    let path = "/usr/share/uwu-os/Design/PinkPie/Icons/uwu-os.svg";
    let icon = if std::path::Path::new(path).is_file() {
        gtk4::Image::from_file(path)
    } else {
        gtk4::Image::from_icon_name("web-browser-symbolic")
    };
    icon.set_pixel_size(50);
    icon
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn pinkpie_schemes() {
        assert!(dark_surface("2f2030"));
        assert!(dark_surface("112439"));
        assert!(!dark_surface("f6fbff"));
    }
    #[test]
    fn rejects_missing_or_external_interfaces() {
        assert!(!isolated(""));
        assert!(isolated("a\nb\n lo: 0"));
        assert!(!isolated("a\nb\n lo: 0\n eth0: 0"));
    }
}
