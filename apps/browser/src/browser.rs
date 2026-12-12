//! Interactive network window. Each page owns its web history and native controls.
use crate::{address, engine::Session};
use gtk4::{
    Align, Button, Entry, Label, Notebook,
    Orientation::{Horizontal, Vertical},
    glib,
    prelude::*,
};
use std::{
    cell::{OnceCell, RefCell},
    rc::Rc,
};
use webkit6::{WebView, prelude::*};

struct Browser {
    book: Notebook,
    pages: gtk4::Stack,
    tabs: RefCell<Vec<Rc<Tab>>>,
    session: OnceCell<Session>,
    events: glib::MainLoop,
}

struct Tab {
    marker: gtk4::Box,
    root: gtk4::Box,
    title: Label,
    bar: Entry,
    home: gtk4::Box,
    error: Label,
    back: Button,
    forward: Button,
    reload: Button,
    view: OnceCell<WebView>,
}

fn icon(name: &str, tip: &str) -> Button {
    let b = Button::from_icon_name(name);
    b.set_tooltip_text(Some(tip));
    b.add_css_class("flat");
    b
}

pub fn run() {
    crate::integration::apply_color_scheme();
    let window = gtk4::Window::builder()
        .title("UwU Browser")
        .default_width(1100)
        .default_height(720)
        .build();
    window.add_css_class("uwu");
    let css = gtk4::CssProvider::new();
    css.load_from_data(&(crate::integration::palette() + include_str!("browser.css")));
    gtk4::style_context_add_provider_for_display(
        &WidgetExt::display(&window),
        &css,
        gtk4::STYLE_PROVIDER_PRIORITY_APPLICATION,
    );
    let book = Notebook::builder()
        .hexpand(true)
        .scrollable(true)
        .show_border(false)
        .build();
    book.add_css_class("browser");
    let pages = gtk4::Stack::new();
    pages.add_css_class("browser");
    window.set_child(Some(&pages));
    let strip = gtk4::Box::new(Horizontal, 6);
    strip.add_css_class("strip");
    strip.append(&book);
    let add = icon("list-add-symbolic", "Новая вкладка (Ctrl+T)");
    strip.append(&add);
    let buttons = gtk4::WindowControls::new(gtk4::PackType::End);
    buttons.set_decoration_layout(Some(":minimize,maximize,close"));
    strip.append(&buttons);
    let handle = gtk4::WindowHandle::new();
    handle.set_child(Some(&strip));
    window.set_titlebar(Some(&handle));
    let browser = Rc::new(Browser {
        book,
        pages,
        tabs: RefCell::default(),
        session: OnceCell::new(),
        events: glib::MainLoop::new(None, false),
    });
    let weak = Rc::downgrade(&browser);
    browser.book.connect_switch_page(move |_, marker, _| {
        if let Some(b) = weak.upgrade()
            && let Some(t) = b.tabs.borrow().iter().find(|t| t.marker == *marker)
        {
            b.pages.set_visible_child(&t.root);
        }
    });
    let weak = Rc::downgrade(&browser);
    add.connect_clicked(move |_| {
        if let Some(b) = weak.upgrade() {
            b.open()
        }
    });
    let events = browser.events.clone();
    window.connect_close_request(move |_| {
        events.quit();
        glib::Propagation::Proceed
    });
    let keys = gtk4::EventControllerKey::new();
    keys.set_propagation_phase(gtk4::PropagationPhase::Capture);
    let weak = Rc::downgrade(&browser);
    keys.connect_key_pressed(move |_, key, _, state| {
        use gtk4::gdk::{Key, ModifierType as M};
        let Some(b) = weak.upgrade() else {
            return glib::Propagation::Proceed;
        };
        let Some(i) = b.book.current_page() else {
            return glib::Propagation::Proceed;
        };
        let tab = b.tabs.borrow()[i as usize].clone();
        let n = b.book.n_pages();
        let ctrl = M::CONTROL_MASK;
        match (key, state & gtk4::accelerator_get_default_mod_mask()) {
            (Key::t | Key::Cyrillic_ie, M::CONTROL_MASK) => b.open(),
            (Key::w | Key::Cyrillic_tse, M::CONTROL_MASK) => b.close(&tab),
            (Key::l | Key::Cyrillic_de, M::CONTROL_MASK) => tab.focus(),
            (Key::Tab | Key::Page_Down, M::CONTROL_MASK) => {
                b.book.set_current_page(Some((i + 1) % n))
            }
            (Key::Page_Up, M::CONTROL_MASK) => b.book.set_current_page(Some((i + n - 1) % n)),
            (Key::ISO_Left_Tab | Key::Tab, m) if m == ctrl | M::SHIFT_MASK => {
                b.book.set_current_page(Some((i + n - 1) % n))
            }
            (Key::r | Key::Cyrillic_ka, M::CONTROL_MASK) => {
                if let Some(v) = tab.view.get() {
                    v.reload()
                }
            }
            (Key::F5, m) if m.is_empty() => {
                if let Some(v) = tab.view.get() {
                    v.reload()
                }
            }
            (Key::Left, M::ALT_MASK) => tab.back.emit_clicked(),
            (Key::Right, M::ALT_MASK) => tab.forward.emit_clicked(),
            (Key::Escape, m) if m.is_empty() && tab.view.get().is_some_and(|v| v.is_loading()) => {
                tab.reload.emit_clicked()
            }
            _ => return glib::Propagation::Proceed,
        }
        glib::Propagation::Stop
    });
    window.add_controller(keys);
    browser.open();
    window.present();
    #[cfg(test)]
    smoke(browser.clone());
    browser.events.run();
    #[cfg(test)]
    {
        let tabs = browser.tabs.borrow();
        assert_eq!(tabs.len(), 1);
        if std::env::var_os("UWU_MEDIA_TEST").is_some() {
            assert!(browser.book.width() > window.width() - 230);
            assert_eq!(tabs[0].title.text(), "Media OK");
            return;
        }
        assert_eq!(tabs[0].title.text(), "Example Domain");
        assert_eq!(tabs[0].bar.text(), "https://example.org/");
        assert!(!tabs[0].error.is_visible());
    }
}

impl Browser {
    fn close(&self, tab: &Tab) {
        let Some(index) = self.book.page_num(&tab.marker) else {
            return;
        };
        let removed = self.tabs.borrow_mut().remove(index as usize);
        self.book.remove_page(Some(index));
        self.pages.remove(&removed.root);
        if let Some(view) = removed.view.get() {
            view.stop_loading()
        }
        if self.book.n_pages() == 0 {
            self.events.quit()
        }
    }

    fn open(self: &Rc<Self>) {
        let root = gtk4::Box::new(Vertical, 0);
        let toolbar = gtk4::Box::new(Horizontal, 8);
        toolbar.add_css_class("tools");
        root.append(&toolbar);
        let bar = Entry::builder()
            .hexpand(true)
            .placeholder_text("Поиск в Google или введите адрес")
            .primary_icon_name("system-search-symbolic")
            .build();
        let home = gtk4::Box::new(Vertical, 22);
        home.set_halign(Align::Center);
        home.set_valign(Align::Center);
        home.set_vexpand(true);
        home.set_hexpand(true);
        let logo = gtk4::Box::new(Horizontal, 10);
        logo.set_halign(Align::Center);
        let emblem = crate::integration::emblem();
        logo.append(&emblem);
        let brand = Label::new(Some("UwU Browser"));
        brand.add_css_class("brand");
        logo.append(&brand);
        home.append(&logo);
        let search = Entry::builder()
            .placeholder_text("Поиск в Google или введите адрес")
            .primary_icon_name("system-search-symbolic")
            .width_chars(40)
            .build();
        search.add_css_class("search");
        home.append(&search);
        let links = gtk4::Box::new(Horizontal, 10);
        links.set_halign(Align::Center);
        home.append(&links);

        let tab = Rc::new(Tab {
            marker: gtk4::Box::new(Horizontal, 0),
            root,
            home,
            bar,
            title: Label::new(Some("Новая вкладка")),
            error: Label::new(None),
            back: icon("go-previous-symbolic", "Назад (Alt+←)"),
            forward: icon("go-next-symbolic", "Вперёд (Alt+→)"),
            reload: icon("view-refresh-symbolic", "Обновить (Ctrl+R)"),
            view: OnceCell::new(),
        });
        tab.error.add_css_class("warning");
        tab.error.set_visible(false);
        tab.root.append(&tab.error);
        tab.root.append(&tab.home);
        let navigation = gtk4::Box::new(Horizontal, 0);
        navigation.add_css_class("navigation");
        toolbar.append(&navigation);
        for button in [&tab.back, &tab.forward, &tab.reload] {
            button.set_sensitive(false);
            navigation.append(button);
        }
        toolbar.append(&tab.bar);
        let profile = gtk4::Image::from_icon_name("user-not-tracked-symbolic");
        profile.set_tooltip_text(Some(
            "Временный профиль · История удаляется при закрытии окна",
        ));
        profile.add_css_class("profile");
        toolbar.append(&profile);
        let header = gtk4::Box::new(Horizontal, 8);
        header.append(&gtk4::Image::from_icon_name("web-browser-symbolic"));
        tab.title.set_width_chars(17);
        tab.title.set_max_width_chars(17);
        tab.title.set_xalign(0.);
        tab.title.set_ellipsize(gtk4::pango::EllipsizeMode::End);
        header.append(&tab.title);
        let close = icon("window-close-symbolic", "Закрыть вкладку (Ctrl+W)");
        header.append(&close);
        let browser = Rc::downgrade(self);
        let weak = Rc::downgrade(&tab);
        close.connect_clicked(move |_| {
            if let (Some(b), Some(t)) = (browser.upgrade(), weak.upgrade()) {
                b.close(&t)
            }
        });
        for entry in [&tab.bar, &search] {
            let browser = Rc::downgrade(self);
            let weak = Rc::downgrade(&tab);
            entry.connect_activate(move |e| {
                if let (Some(b), Some(t)) = (browser.upgrade(), weak.upgrade()) {
                    t.load(&b, &e.text())
                }
            });
        }
        for (name, url) in [
            ("Google", "https://www.google.com/"),
            ("Википедия", "https://ru.wikipedia.org/"),
            ("YouTube", "https://www.youtube.com/"),
            ("GitHub", "https://github.com/"),
        ] {
            let link = Button::new();
            let tile = gtk4::Box::new(Vertical, 8);
            let glyph = Label::new(Some(match name {
                "YouTube" => "▶",
                "Википедия" => "W",
                "GitHub" => "GH",
                _ => "G",
            }));
            glyph.add_css_class("glyph");
            glyph.set_halign(Align::Center);
            tile.append(&glyph);
            tile.append(&Label::new(Some(name)));
            link.set_child(Some(&tile));
            link.add_css_class("shortcut");
            let browser = Rc::downgrade(self);
            let weak = Rc::downgrade(&tab);
            link.connect_clicked(move |_| {
                if let (Some(b), Some(t)) = (browser.upgrade(), weak.upgrade()) {
                    t.load(&b, url)
                }
            });
            links.append(&link);
        }
        self.tabs.borrow_mut().push(tab.clone());
        self.pages.add_child(&tab.root);
        let index = self.book.append_page(&tab.marker, Some(&header));
        self.book.set_current_page(Some(index));
        tab.focus();
    }
}

impl Tab {
    fn focus(&self) {
        self.bar.grab_focus();
        self.bar.select_region(0, -1)
    }
    fn warn(&self, message: &str) {
        self.error.set_text(message);
        self.error.set_visible(true);
    }
    fn load(self: &Rc<Self>, browser: &Rc<Browser>, text: &str) {
        let Some(url) = address::resolve(text) else {
            self.warn("Проверьте адрес. Поддерживаются HTTP и HTTPS.");
            return;
        };
        if self.view.get().is_none() {
            let weak = Rc::downgrade(browser);
            let Some(view) = browser
                .session
                .get_or_init(Session::ephemeral)
                .web(move |uri| {
                    if let Some(b) = weak.upgrade() {
                        b.open();
                        let tab = b.tabs.borrow().last().cloned();
                        if let Some(tab) = tab {
                            tab.load(&b, uri);
                        }
                    }
                })
            else {
                self.warn("Изоляция сайтов WebKit недоступна.");
                return;
            };
            self.attach(&view);
            self.view.set(view).unwrap();
        }
        let view = self.view.get().unwrap();
        self.error.set_visible(false);
        // Keep the current origin visible until the replacement commits.
        self.bar.set_text(&view.uri().unwrap_or_default());
        view.grab_focus();
        view.load_uri(&url);
    }
    fn attach(self: &Rc<Self>, view: &WebView) {
        self.home.set_visible(false);
        view.set_vexpand(true);
        view.set_hexpand(true);
        self.root.append(view);
        for (button, action) in [
            (&self.back, WebView::go_back as fn(&WebView)),
            (&self.forward, WebView::go_forward),
            (&self.reload, |v| {
                if v.is_loading() {
                    v.stop_loading()
                } else {
                    v.reload()
                }
            }),
        ] {
            let weak = view.downgrade();
            button.connect_clicked(move |_| {
                if let Some(v) = weak.upgrade() {
                    action(&v)
                }
            });
        }
        self.reload.set_sensitive(true);
        let weak = Rc::downgrade(self);
        view.connect_title_notify(move |v| {
            if let Some(t) = weak.upgrade() {
                let title = v
                    .title()
                    .filter(|s| !s.is_empty())
                    .or_else(|| v.uri())
                    .unwrap_or_default();
                t.title.set_text(&title);
                t.title.set_tooltip_text(Some(&title));
            }
        });
        let weak = Rc::downgrade(self);
        view.connect_is_loading_notify(move |v| {
            if let Some(t) = weak.upgrade() {
                let loading = v.is_loading();
                t.reload.set_icon_name(if loading {
                    "process-stop-symbolic"
                } else {
                    "view-refresh-symbolic"
                });
                t.reload.set_tooltip_text(Some(if loading {
                    "Остановить (Esc)"
                } else {
                    "Обновить (Ctrl+R)"
                }));
                t.back.set_sensitive(v.can_go_back());
                t.forward.set_sensitive(v.can_go_forward());
            }
        });
        let weak = Rc::downgrade(self);
        view.connect_uri_notify(move |v| {
            if !v.is_loading()
                && let Some(t) = weak.upgrade()
                && let Some(url) = v.uri()
            {
                if t.bar.text() != url {
                    t.bar.set_text(&url);
                }
                t.back.set_sensitive(v.can_go_back());
                t.forward.set_sensitive(v.can_go_forward());
            }
        });
        let weak = Rc::downgrade(self);
        view.connect_load_changed(move |v, event| {
            if let Some(t) = weak.upgrade() {
                match event {
                    webkit6::LoadEvent::Started => {
                        t.error.set_visible(false);
                        t.title.set_text("Загрузка…")
                    }
                    webkit6::LoadEvent::Committed => {
                        let url = v.uri().unwrap_or_default();
                        t.bar.set_text(&url);
                        t.title.set_text(&url);
                        t.bar.set_icon_from_icon_name(
                            gtk4::EntryIconPosition::Primary,
                            Some(if url.starts_with("https://") {
                                "network-server-symbolic"
                            } else {
                                "dialog-warning-symbolic"
                            }),
                        );
                    }
                    _ => {}
                }
            }
        });
        let weak = Rc::downgrade(self);
        view.connect_load_failed(move |_, _, _, err| {
            if !err.matches(webkit6::NetworkError::Cancelled)
                && let Some(t) = weak.upgrade()
            {
                t.warn("Не удалось открыть страницу. Проверьте адрес и подключение.");
                t.title.set_text("Ошибка загрузки")
            }
            true
        });
        let weak = Rc::downgrade(self);
        view.connect_load_failed_with_tls_errors(move |_, _, _, _| {
            if let Some(t) = weak.upgrade() {
                t.warn("Ошибка сертификата. Соединение заблокировано.");
                t.title.set_text("Ошибка TLS")
            }
            true
        });
        let weak = Rc::downgrade(self);
        view.connect_is_web_process_responsive_notify(move |v| {
            const STALLED: &str = "Страница не отвечает. Подождите или обновите её (Ctrl+R).";
            if let Some(t) = weak.upgrade() {
                if !v.is_web_process_responsive() {
                    t.warn(STALLED);
                } else if t.error.text() == STALLED {
                    t.error.set_visible(false);
                }
            }
        });
        let weak = Rc::downgrade(self);
        view.connect_web_process_terminated(move |_, _| {
            if let Some(t) = weak.upgrade() {
                t.warn("Процесс страницы завершился. Нажмите Ctrl+R.")
            }
        });
    }
}

#[cfg(test)]
fn smoke(b: Rc<Browser>) {
    glib::spawn_future_local(async move {
        let first = b.tabs.borrow()[0].clone();
        let media = std::env::var_os("UWU_MEDIA_TEST").is_some();
        first.load(
            &b,
            if media {
                "http://127.0.0.1:8765/"
            } else {
                "https://example.org/"
            },
        );
        b.open();
        let second = b.tabs.borrow()[1].clone();
        let fresh = second.view.get().is_none() && b.book.current_page() == Some(1);
        b.book.set_current_page(Some(0));
        if fresh {
            b.close(&second);
        }
        for _ in 0..100 {
            glib::timeout_future(std::time::Duration::from_millis(150)).await;
            if media && first.title.text() == "Media OK" && fresh {
                break;
            }
            if first.error.is_visible() {
                eprintln!("{}", first.error.text());
                break;
            }
            if fresh && b.book.n_pages() == 1 && first.title.text() == "Example Domain" {
                eprintln!("HTTPS and tabs OK");
                break;
            }
        }
        b.events.quit();
    });
}

#[test]
#[ignore = "requires scripts/lab with network and Wayland"]
fn online_window() {
    assert!(crate::integration::lab_environment() && crate::integration::online());
    gtk4::init().unwrap();
    run();
}
