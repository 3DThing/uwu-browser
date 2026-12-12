use gtk4::glib::{Uri, UriFlags};

pub fn is_web(value: &str) -> bool {
    !value.contains(['\\', '\r', '\n', '\t'])
        && Uri::parse(value, UriFlags::ENCODED).is_ok_and(|u| {
            matches!(u.scheme().as_str(), "https" | "http")
                && u.userinfo().is_none()
                && u.host()
                    .is_some_and(|h| !h.is_empty() && !h.contains(char::is_whitespace))
        })
}

pub fn resolve(input: &str) -> Option<String> {
    let value = input.trim();
    if value.is_empty() || value.chars().any(char::is_control) {
        return None;
    }
    if is_web(value) {
        return Some(value.into());
    }
    let first = value.split_whitespace().next()?;
    if first.contains(['.', ':', '/', '@', '?', '#', '\\']) || first == "localhost" {
        if value.contains(char::is_whitespace) || value.contains("://") || value.starts_with('/') {
            return None;
        }
        let url = format!("https://{value}");
        return is_web(&url).then_some(url);
    }
    Some(format!(
        "https://www.google.com/search?q={}",
        Uri::escape_string(value, None, false)
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn addresses_and_search() {
        assert_eq!(
            resolve(" example.org/path ").unwrap(),
            "https://example.org/path"
        );
        assert_eq!(
            resolve("http://localhost:8000").unwrap(),
            "http://localhost:8000"
        );
        assert_eq!(
            resolve("rust & gtk").unwrap(),
            "https://www.google.com/search?q=rust%20%26%20gtk"
        );
    }
    #[test]
    fn rejects_unsafe_input() {
        for s in [
            "",
            "file:///tmp/test",
            "javascript:alert(1)",
            "https://user:pass@example.org",
            "https://",
            "https://bad host/?key",
            "data:text/html,test",
            "about:blank",
        ] {
            assert_eq!(resolve(s), None, "{s}");
        }
    }
}
