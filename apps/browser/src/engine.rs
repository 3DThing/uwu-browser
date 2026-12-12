//! WebKit ownership and policy for web and fixture views.
use gtk4::glib;
use std::{cell::Cell, rc::Rc};
use webkit6::{PolicyDecisionType as Decision, WebView, prelude::*};

pub const PSL_PARENT: &str = "http://a.uwu-alpha.test:8765/psl.html";
const PSL_FRAMES: [&str; 6] = [
    "http://b.uwu-alpha.test:8765/psl-frame.html",
    "http://a.uwu-beta.test:8765/psl-frame.html",
    "http://uwu-e0-a.co.uk:8765/psl-frame.html",
    "http://uwu-e0-b.co.uk:8765/psl-frame.html",
    "http://uwu-e0-a.github.io:8765/psl-frame.html",
    "http://uwu-e0-b.github.io:8765/psl-frame.html",
];

const REDIRECT_A: &str = "http://127.0.0.1:8765/redirect-a.html";
const REDIRECT_START: &str = "http://127.0.0.1:8765/redirect-start";
const REDIRECT_HOP: &str = "http://127.0.0.2:8765/redirect-hop";
const REDIRECT_C: &str = "http://127.0.0.3:8765/redirect-c.html";
const REDIRECT_BLOCK: &str = "http://127.0.0.3:8765/redirect-block";
const REDIRECT_FORBIDDEN: &str = "http://127.0.0.4:8765/redirect-forbidden";

pub const TLS_INVALID: &str = "https://127.0.0.1:8767/tls-invalid.html";

const HISTORY_A: &str = "http://127.0.0.1:8765/history.html";
const HISTORY_B: &str = "http://127.0.0.2:8765/history.html";

/// Native navigation commands for the dedicated, isolated history scenario.
pub fn history_step(view: &WebView, command: u8) -> bool {
    match (command, view.uri().as_deref()) {
        (b'n', Some(HISTORY_A)) => view.load_uri(HISTORY_B),
        (b'b', Some(HISTORY_B)) if view.can_go_back() => view.go_back(),
        (b'g', Some(HISTORY_A)) if view.can_go_forward() => view.go_forward(),
        _ => return false,
    }
    true
}

pub struct Session {
    network: webkit6::NetworkSession,
    context: webkit6::WebContext,
}

impl Session {
    pub fn ephemeral() -> Self {
        let network = webkit6::NetworkSession::new_ephemeral();
        assert!(network.is_ephemeral());
        network.set_persistent_credential_storage_enabled(false);
        assert!(!network.is_persistent_credential_storage_enabled());
        network.connect_download_started(|_, download| download.cancel());
        Self {
            network,
            context: webkit6::WebContext::new(),
        }
    }

    pub fn create(&self, uri: &str, probe: Option<bool>) -> Option<WebView> {
        self.build(Some(uri), probe, |_| {})
    }

    pub fn web(&self, open: impl Fn(&str) + 'static) -> Option<WebView> {
        self.build(None, Some(true), open)
    }

    fn build(
        &self,
        fixture: Option<&str>,
        probe: Option<bool>,
        open: impl Fn(&str) + 'static,
    ) -> Option<WebView> {
        let settings = webkit6::Settings::builder()
            .enable_webrtc(false)
            .enable_media_stream(false)
            .enable_encrypted_media(false)
            .enable_developer_extras(false)
            .enable_fullscreen(false)
            .allow_file_access_from_file_urls(false)
            .allow_universal_access_from_file_urls(false)
            .allow_top_navigation_to_data_urls(false)
            .allow_modal_dialogs(false)
            .javascript_can_open_windows_automatically(false)
            .media_playback_requires_user_gesture(true)
            .build();
        if fixture.is_none() {
            settings.set_enable_media(true);
            settings.set_enable_mediasource(true);
            settings.set_enable_media_capabilities(true);
            settings.set_media_playback_allows_inline(true);
            settings.set_enable_smooth_scrolling(false);
        }
        if let Some(experimental) = probe {
            let mut enabled = false;
            if let Some(features) = webkit6::Settings::all_features() {
                for f in (0..features.length()).filter_map(|i| features.get(i)) {
                    if let Some(id) = f.identifier()
                        && id.to_ascii_lowercase().contains("isolation")
                    {
                        if experimental && id == "SiteIsolation" {
                            settings.set_feature_enabled(&f, true);
                            enabled = settings.is_feature_enabled(&f);
                        }
                        eprintln!(
                            "{id} {:?} enabled={}",
                            f.status(),
                            settings.is_feature_enabled(&f)
                        );
                    }
                }
            }
            if experimental && !enabled {
                return None;
            }
        }
        let view = WebView::builder()
            .network_session(&self.network)
            .web_context(&self.context)
            .settings(&settings)
            .build();
        view.connect_permission_request(|_, request| {
            eprintln!("denied {}", request.type_().name());
            request.deny();
            true
        });
        view.connect_authenticate(|_, request| {
            request.cancel();
            true
        });
        view.connect_run_file_chooser(|_, request| {
            request.cancel();
            true
        });
        view.connect_context_menu(|_, _, _| true);
        view.connect_enter_fullscreen(|_| true);
        view.connect_script_dialog(|_, _| true);
        view.connect_show_notification(|_, _| true);
        if fixture.is_some_and(|uri| uri != TLS_INVALID) {
            view.connect_load_failed_with_tls_errors(|_, _, _, _| true);
        }
        let Some(uri) = fixture else {
            view.connect_decide_policy(move |_, decision, kind| {
                if kind == Decision::NewWindowAction {
                    let link = decision
                        .downcast_ref::<webkit6::NavigationPolicyDecision>()
                        .and_then(|d| d.navigation_action())
                        .filter(|a| {
                            a.is_user_gesture()
                                && a.navigation_type() == webkit6::NavigationType::LinkClicked
                        })
                        .and_then(|a| a.request())
                        .filter(|r| r.http_method().as_deref() == Some("GET"))
                        .and_then(|r| r.uri())
                        .filter(|uri| crate::address::is_web(uri));
                    decision.ignore();
                    if let Some(uri) = link {
                        open(&uri);
                    }
                    return true;
                }
                let allowed = match kind {
                    Decision::NavigationAction => decision
                        .downcast_ref::<webkit6::NavigationPolicyDecision>()
                        .and_then(|d| d.navigation_action())
                        .and_then(|a| a.request())
                        .and_then(|r| r.uri())
                        .is_some_and(|uri| {
                            matches!(uri.as_str(), "about:blank" | "about:srcdoc")
                                || crate::address::is_web(&uri)
                        }),
                    Decision::Response => decision
                        .downcast_ref::<webkit6::ResponsePolicyDecision>()
                        .is_some_and(|r| r.is_mime_type_supported()),
                    _ => false,
                };
                if allowed {
                    decision.use_()
                } else {
                    decision.ignore()
                }
                true
            });
            return Some(view);
        };
        let policy = Policy::new(uri, probe.is_some());
        view.connect_decide_policy(move |_, decision, kind| {
            let allowed = match kind {
                Decision::NavigationAction => decision
                    .downcast_ref::<webkit6::NavigationPolicyDecision>()
                    .and_then(|d| d.navigation_action())
                    .is_some_and(|action| {
                        action.request().is_some_and(|request| {
                            policy.navigation(&request, action.is_redirect())
                        })
                    }),
                Decision::Response => decision
                    .downcast_ref::<webkit6::ResponsePolicyDecision>()
                    .is_some_and(|d| {
                        d.is_mime_type_supported()
                            && d.request().is_some_and(|r| policy.request(&r, false))
                            && d.response().is_some_and(|r| {
                                r.status_code() == 200
                                    && r.mime_type().as_deref() == Some("text/html")
                            })
                    }),
                _ => false,
            };
            if allowed {
                decision.use_()
            } else {
                decision.ignore()
            }
            true
        });
        Some(view)
    }
}

struct Policy {
    document: String,
    probe: bool,
    started: Cell<bool>,
    redirect_stage: Cell<u8>,
}

impl Policy {
    fn new(uri: &str, probe: bool) -> Self {
        Self {
            document: uri.into(),
            probe,
            started: Cell::new(false),
            redirect_stage: Cell::new(0),
        }
    }
    fn redirect_fixture(&self) -> bool {
        self.probe && self.document == REDIRECT_A
    }

    fn navigation(&self, request: &webkit6::URIRequest, redirect: bool) -> bool {
        if !self.redirect_fixture() {
            return !redirect && self.request(request, true);
        }
        let before = self.redirect_stage.get();
        let allowed = request.uri().is_some_and(|uri| {
            self.redirect_navigation(&uri, redirect, request.http_method().as_deref())
        });
        if before == 5 && self.redirect_stage.get() == 6 {
            println!("redirect-blocked");
        }
        allowed
    }

    fn redirect_navigation(&self, uri: &str, redirect: bool, method: Option<&str>) -> bool {
        if !self.redirect_fixture() || method != Some("GET") {
            return false;
        }
        let stage = self.redirect_stage.get();
        let allowed = matches!(
            (stage, uri, redirect),
            (0, REDIRECT_A, false)
                | (1, REDIRECT_START, false)
                | (2, REDIRECT_HOP, true)
                | (3, REDIRECT_C, true)
                | (4, REDIRECT_BLOCK, false)
        );
        if allowed || (stage == 5 && uri == REDIRECT_FORBIDDEN && redirect) {
            self.redirect_stage.set(stage + 1);
        }
        allowed
    }

    fn request(&self, request: &webkit6::URIRequest, navigation: bool) -> bool {
        request.http_method().as_deref() == Some("GET")
            && request
                .uri()
                .is_some_and(|uri| self.accepts(&uri, navigation))
    }
    fn accepts(&self, uri: &str, navigation: bool) -> bool {
        if self.redirect_fixture() {
            return !navigation
                && matches!(
                    (self.redirect_stage.get(), uri),
                    (1, REDIRECT_A) | (4, REDIRECT_C)
                );
        }
        if self.probe && self.document == PSL_PARENT && PSL_FRAMES.contains(&uri) {
            return self.started.get();
        }
        // Only the history probe permits repeated visits to its two exact fixtures.
        if self.probe && self.document == HISTORY_A {
            return match uri {
                HISTORY_A => {
                    if navigation {
                        self.started.set(true);
                    }
                    true
                }
                HISTORY_B => self.started.get(),
                _ => false,
            };
        }
        if uri == self.document {
            return !navigation || !self.started.replace(true);
        }
        self.probe
            && self.started.get()
            && self.document.ends_with("/probe.html")
            && uri == "http://127.0.0.2:8765/frame"
    }
}

/// Keep pending filter work and lifecycle signals scoped to a single benchmark view.
pub struct Measurement {
    pub view: WebView,
    live: Rc<Cell<bool>>,
    job: Option<glib::JoinHandle<()>>,
}

impl Measurement {
    pub fn open(view: WebView, uri: String, filtered: bool) -> Self {
        let live = Rc::new(Cell::new(true));
        if uri == TLS_INVALID {
            let state = live.clone();
            view.connect_load_failed_with_tls_errors(move |_, failed_uri, _, errors| {
                if state.replace(false) {
                    if failed_uri == TLS_INVALID
                        && errors == gtk4::gio::TlsCertificateFlags::BAD_IDENTITY
                    {
                        println!("tls-bad-identity");
                    } else {
                        println!("tls-other-error");
                    }
                }
                true
            });
        }
        let state = live.clone();
        let redirect = uri == REDIRECT_A;
        view.connect_load_failed(move |_, _, failed_uri, _| {
            if redirect && matches!(failed_uri, REDIRECT_BLOCK | REDIRECT_FORBIDDEN) {
                // A denied redirect can emit a cancellation after the policy signal.
                return true;
            }
            if state.replace(false) {
                println!("failed")
            }
            true
        });
        let state = live.clone();
        let history = uri == HISTORY_A;
        if history {
            let state = live.clone();
            view.connect_title_notify(move |v| {
                if state.get()
                    && let Some(title) = v.title()
                    && matches!(
                        title.as_str(),
                        "history-ready:a:fresh"
                            | "history-ready:a:restored"
                            | "history-ready:b:fresh"
                            | "history-ready:b:restored"
                    )
                {
                    println!("{title}");
                }
            });
        }
        view.connect_load_changed(move |_, event| {
            // The history controller waits for pageshow, including BFCache restores.
            if !history && !redirect && state.get() && event == webkit6::LoadEvent::Finished {
                println!("loaded")
            }
        });
        let state = live.clone();
        view.connect_web_process_terminated(move |_, _| {
            if state.replace(false) {
                println!("terminated")
            }
        });
        let job = if filtered {
            let weak = view.downgrade();
            let state = live.clone();
            Some(glib::spawn_future_local(async move {
                let store = webkit6::UserContentFilterStore::new("/tmp/user/filters");
                let rules = glib::Bytes::from_static(
                    br#"[{"trigger":{"url-filter":"/blocked$"},"action":{"type":"block"}}]"#,
                );
                let result = store.save_future("lab", &rules).await;
                let Some(v) = weak.upgrade().filter(|_| state.get()) else {
                    return;
                };
                match (result, v.user_content_manager()) {
                    (Ok(filter), Some(manager)) => {
                        manager.add_filter(&filter);
                        v.load_uri(&uri);
                    }
                    _ => {
                        state.set(false);
                        println!("failed");
                    }
                }
            }))
        } else {
            view.load_uri(&uri);
            None
        };
        Self { view, live, job }
    }

    pub fn cancel(&self) {
        self.live.set(false);
        if let Some(job) = &self.job {
            job.abort();
        }
        self.view.stop_loading();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn redirect_probe_enforces_exact_chain() {
        let p = Policy::new(REDIRECT_A, true);
        assert!(!p.redirect_navigation(REDIRECT_HOP, true, Some("GET")));
        assert!(p.redirect_navigation(REDIRECT_A, false, Some("GET")));
        assert!(p.accepts(REDIRECT_A, false));
        assert!(!p.redirect_navigation(REDIRECT_START, false, Some("POST")));
        assert!(p.redirect_navigation(REDIRECT_START, false, Some("GET")));
        assert!(!p.redirect_navigation(REDIRECT_C, true, Some("GET")));
        assert!(!p.redirect_navigation(REDIRECT_HOP, false, Some("GET")));
        assert!(p.redirect_navigation(REDIRECT_HOP, true, Some("GET")));
        assert!(p.redirect_navigation(REDIRECT_C, true, Some("GET")));
        assert!(p.accepts(REDIRECT_C, false));
        assert!(!p.accepts(REDIRECT_HOP, false));
        assert!(p.redirect_navigation(REDIRECT_BLOCK, false, Some("GET")));
        assert!(!p.redirect_navigation(REDIRECT_FORBIDDEN, true, Some("GET")));
        assert_eq!(p.redirect_stage.get(), 6);
        assert!(!p.accepts(REDIRECT_FORBIDDEN, false));
        assert!(!p.redirect_navigation(REDIRECT_A, false, Some("GET")));
        let ordinary = Policy::new(REDIRECT_A, false);
        assert!(!ordinary.redirect_navigation(REDIRECT_A, false, Some("GET")));
    }

    #[test]
    fn psl_probe_allows_only_exact_fixture_frames() {
        let p = Policy::new(PSL_PARENT, true);
        assert!(!p.accepts(PSL_FRAMES[0], true));
        assert!(p.accepts(PSL_PARENT, true));
        for uri in PSL_FRAMES {
            assert!(p.accepts(uri, true));
            assert!(p.accepts(uri, false));
        }
        for uri in [
            "http://b.uwu-alpha.test:8765/psl-frame.html?extra",
            "https://b.uwu-alpha.test:8765/psl-frame.html",
            "http://uwu-e0-c.github.io:8765/psl-frame.html",
            "http://127.0.0.2:8765/frame",
        ] {
            assert!(!p.accepts(uri, true));
            assert!(!p.accepts(uri, false));
        }
        let ordinary = Policy::new(PSL_PARENT, false);
        assert!(ordinary.accepts(PSL_PARENT, true));
        assert!(!ordinary.accepts(PSL_FRAMES[0], true));
    }

    #[test]
    fn service_probe_allows_only_its_document() {
        for doc in [
            "http://127.0.0.1:8765/service.html",
            "http://127.0.0.2:8765/service.html",
        ] {
            let p = Policy::new(doc, true);
            assert!(p.accepts(doc, true));
            assert!(p.accepts(doc, false));
            assert!(!p.accepts(doc, true));
            for uri in [
                "http://127.0.0.2:8765/frame",
                "http://127.0.0.1:8765/service-worker.js",
                "http://127.0.0.3:8765/service.html",
            ] {
                assert!(!p.accepts(uri, true));
                assert!(!p.accepts(uri, false));
            }
        }
    }

    #[test]
    fn history_probe_allows_only_two_documents() {
        let p = Policy::new(HISTORY_A, true);
        assert!(!p.accepts(HISTORY_B, true));
        assert!(p.accepts(HISTORY_A, true));
        assert!(p.accepts(HISTORY_B, true));
        assert!(p.accepts(HISTORY_B, false));
        assert!(p.accepts(HISTORY_A, true));
        assert!(p.accepts(HISTORY_B, true));
        for uri in [
            "http://127.0.0.2:8765/frame",
            "http://127.0.0.2:8765/history.html?extra",
            "https://127.0.0.1:8765/history.html",
            "http://127.0.0.3:8765/history.html",
            "file:///etc/hosts",
        ] {
            assert!(!p.accepts(uri, true));
            assert!(!p.accepts(uri, false));
        }
        let ordinary = Policy::new(HISTORY_A, false);
        assert!(ordinary.accepts(HISTORY_A, true));
        assert!(!ordinary.accepts(HISTORY_B, true));
        assert!(!ordinary.accepts(HISTORY_A, true));
    }

    #[test]
    fn exact_document_once_and_frame_only_in_probe() {
        let doc = "http://127.0.0.1:8765/article.html";
        let frame = "http://127.0.0.2:8765/frame";
        let p = Policy::new(doc, false);
        for bad in [
            frame,
            "file:///etc/hosts",
            "http://127.0.0.1:8765/article.html?secret",
            "http://127.0.0.1:8765@other.test/article.html",
        ] {
            assert!(!p.accepts(bad, true));
        }
        assert!(p.accepts(doc, true));
        assert!(p.accepts(doc, false));
        assert!(!p.accepts(doc, true));
        assert!(!p.accepts(frame, true));
        let p = Policy::new("http://127.0.0.1:8765/probe.html", true);
        assert!(!p.accepts(frame, true));
        assert!(p.accepts(&p.document, true));
        assert!(p.accepts(frame, true));
    }
}
