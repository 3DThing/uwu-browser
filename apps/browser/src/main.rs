#![forbid(unsafe_code)]
use gtk4::{glib, prelude::*};
use std::io::Read;
use webkit6::prelude::*;

fn isolated(devices: &str) -> bool {
    devices
        .lines()
        .skip(2)
        .filter_map(|line| line.split_once(':').map(|x| x.0.trim()))
        .eq(["lo"])
}

fn main() {
    if std::env::args_os().len() != 1
        || !isolated(&std::fs::read_to_string("/proc/net/dev").unwrap_or_default())
        || std::env::var("GDK_BACKEND").as_deref() != Ok("wayland")
        || std::env::vars_os().any(|(k, _)| k.as_encoded_bytes().starts_with(b"WEBKIT_"))
    {
        eprintln!("Только изолированный стенд scripts/lab");
        std::process::exit(2);
    }
    gtk4::init().expect("Wayland");
    let window = gtk4::Window::builder()
        .title("UwU Browser · E0")
        .default_width(960)
        .default_height(600)
        .build();
    let home = gtk4::Entry::builder()
        .placeholder_text("Проверка ввода · UwU Browser")
        .halign(gtk4::Align::Center)
        .valign(gtk4::Align::Center)
        .build();
    let stack = gtk4::Stack::new();
    stack.add_child(&home);
    window.set_child(Some(&stack));
    let event_loop = glib::MainLoop::new(None, false);
    let quit = event_loop.clone();
    window.connect_close_request(move |_| {
        quit.quit();
        glib::Propagation::Proceed
    });
    window.present();
    println!("home");
    let mut views = Vec::<webkit6::WebView>::new();
    let mut session = None;
    let quit = event_loop.clone();
    glib_unix::unix_fd_add_local(
        0,
        glib::IOCondition::IN | glib::IOCondition::HUP,
        move |_, _| {
            let mut cmd = [0];
            if std::io::stdin().read_exact(&mut cmd).is_err() {
                cmd[0] = b'q'
            }
            match cmd[0] {
                b'a' | b'i' | b'p' | b'f' | b'u' if views.len() < 5 => {
                    let (network, context) = session.get_or_insert_with(|| {
                        let n = webkit6::NetworkSession::new_ephemeral();
                        assert!(n.is_ephemeral());
                        n.set_persistent_credential_storage_enabled(false);
                        assert!(!n.is_persistent_credential_storage_enabled());
                        (n, webkit6::WebContext::new())
                    });
                    let settings = webkit6::Settings::builder()
                        .enable_webrtc(false)
                        .enable_media_stream(false)
                        .build();
                    let mut enabled = false;
                    if matches!(cmd[0], b'p' | b'i')
                        && let Some(features) = webkit6::Settings::all_features()
                    {
                        for feature in (0..features.length()).filter_map(|i| features.get(i)) {
                            if let Some(id) = feature.identifier()
                                && id.to_ascii_lowercase().contains("isolation")
                            {
                                if cmd[0] == b'i' && id == "SiteIsolation" {
                                    settings.set_feature_enabled(&feature, true);
                                    enabled = settings.is_feature_enabled(&feature);
                                }
                                eprintln!(
                                    "{id} {:?} enabled={}",
                                    feature.status(),
                                    settings.is_feature_enabled(&feature)
                                );
                            }
                        }
                    }
                    if cmd[0] == b'i' && !enabled {
                        println!("unavailable");
                        return glib::ControlFlow::Continue;
                    }
                    let view = webkit6::WebView::builder()
                        .network_session(network)
                        .web_context(context)
                        .settings(&settings)
                        .build();
                    view.connect_permission_request(|_, request| {
                        eprintln!("denied {}", request.type_().name());
                        request.deny();
                        true
                    });
                    view.connect_load_failed(|_, _, _, _| {
                        println!("failed");
                        true
                    });
                    view.connect_load_changed(|_, event| {
                        if event == webkit6::LoadEvent::Finished {
                            println!("loaded")
                        }
                    });
                    view.connect_web_process_terminated(|_, _| println!("terminated"));
                    stack.add_child(&view);
                    stack.set_visible_child(&view);
                    let path = match cmd[0] {
                        b'p' | b'i' => "probe.html",
                        b'f' | b'u' => "privacy.html",
                        _ => "article.html",
                    };
                    let uri = format!("http://127.0.0.{}:8765/{path}", views.len() + 1);
                    if cmd[0] == b'f' {
                        let weak = view.downgrade();
                        glib::spawn_future_local(async move {
                            let store = webkit6::UserContentFilterStore::new("/tmp/user/filters");
                            let rules=glib::Bytes::from_static(br#"[{"trigger":{"url-filter":"/blocked$"},"action":{"type":"block"}}]"#);
                            let result = store.save_future("lab", &rules).await;
                            let Some(v) = weak.upgrade() else { return };
                            match result {
                                Ok(filter) => {
                                    v.user_content_manager()
                                        .expect("content manager")
                                        .add_filter(&filter);
                                    v.load_uri(&uri);
                                }
                                Err(_) => println!("failed"),
                            }
                        });
                    } else {
                        view.load_uri(&uri);
                    }
                    views.push(view);
                }
                b'c' => {
                    stack.set_visible_child(&home);
                    home.grab_focus();
                    let pending = std::rc::Rc::new(std::cell::Cell::new(views.len()));
                    for v in views.drain(..) {
                        let remaining = pending.clone();
                        v.add_weak_ref_notify_local(move || {
                            remaining.set(remaining.get() - 1);
                            if remaining.get() == 0 {
                                println!("closed");
                            }
                        });
                        v.stop_loading();
                        stack.remove(&v);
                    }
                    session = None;
                }
                b'x' => {
                    if let Some(view) = views.last() {
                        view.terminate_web_process()
                    }
                }
                _ => {
                    quit.quit();
                    return glib::ControlFlow::Break;
                }
            }
            glib::ControlFlow::Continue
        },
    );
    event_loop.run();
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
