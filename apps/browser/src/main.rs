#![forbid(unsafe_code)]
mod address;
mod browser;
mod engine;
mod integration;
mod navigation;
mod ui;
use gtk4::{glib, prelude::*};
use std::io::Read;
use webkit6::prelude::*;

fn main() {
    if !integration::lab_environment() {
        eprintln!("Только изолированный стенд scripts/lab");
        std::process::exit(2);
    }
    gtk4::init().expect("Wayland");
    if integration::online() {
        browser::run();
        return;
    }
    if std::env::var("UWU_LAB_MODE").as_deref() == Ok("local") {
        ui::run();
        return;
    }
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
    let mut views = Vec::<engine::Measurement>::new();
    let mut session = None;
    let mut second_session = None;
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
                b'a' | b'i' | b'p' | b'f' | b'u' | b'h' | b's' | b'd' | b'j' | b'w'
                    if views.len() < 5 && (!matches!(cmd[0], b'h' | b'd' | b'j') || views.is_empty()) =>
                {
                    let probe = match cmd[0] {
                        b'i' | b'h' | b's' | b'd' | b'j' | b'w' => Some(true),
                        b'p' => Some(false),
                        _ => None,
                    };
                    let path = match cmd[0] {
                        b'p' | b'i' => "probe.html",
                        b'f' | b'u' => "privacy.html",
                        b'h' => "history.html",
                        b's' => "service.html",
                        b'j' => "redirect-a.html",
                        _ => "article.html",
                    };
                    let uri = if cmd[0] == b'd' {
                        engine::PSL_PARENT.into()
                    } else {
                        format!("http://127.0.0.{}:8765/{path}", views.len() + 1)
                    };
                    let profile = session.get_or_insert_with(engine::Session::ephemeral);
                    let Some(view) = profile.create(&uri, probe) else {
                        println!("unavailable");
                        return glib::ControlFlow::Continue;
                    };
                    stack.add_child(&view);
                    stack.set_visible_child(&view);
                    views.push(engine::Measurement::open(view, uri, cmd[0] == b'f'));
                }
                b'k' | b'l' | b'm' | b'o' | b'v' | b'K' | b'L' | b'M' | b'O' | b'V' | b'Z'
                    if views.len() < 5 && (cmd[0] != b'Z' || views.is_empty()) =>
                {
                    let command = cmd[0].to_ascii_lowercase();
                    let phase = match command {
                        b'k' => "a-seed",
                        b'l' => "a-read",
                        b'm' => "b-seed",
                        b'o' => "b-read",
                        b'z' => "fresh",
                        _ => "a-final",
                    };
                    let profile = if matches!(command, b'm' | b'o') {
                        &mut second_session
                    } else {
                        &mut session
                    };
                    let page = if cmd[0].is_ascii_uppercase() {
                        "storage.html"
                    } else {
                        "session.html"
                    };
                    let uri = format!("http://127.0.0.1:8765/{page}?phase={phase}");
                    let Some(view) = profile
                        .get_or_insert_with(engine::Session::ephemeral)
                        .create(&uri, Some(true))
                    else {
                        println!("unavailable");
                        return glib::ControlFlow::Continue;
                    };
                    stack.add_child(&view);
                    stack.set_visible_child(&view);
                    views.push(engine::Measurement::open(view, uri, false));
                }
                b'1'..=b'5' if views.len() < 5 => {
                    let phase = match cmd[0] {
                        b'1' => "a-first",
                        b'2' => "a-repeat",
                        b'3' => "b-first",
                        b'4' => "a-final",
                        _ => "b-repeat",
                    };
                    let profile = if matches!(cmd[0], b'3' | b'5') {
                        &mut second_session
                    } else {
                        &mut session
                    };
                    let uri = format!("http://cache.uwu-dns.test:8765/dns.html?phase={phase}");
                    let Some(view) = profile
                        .get_or_insert_with(engine::Session::ephemeral)
                        .create(&uri, Some(true))
                    else {
                        println!("unavailable");
                        return glib::ControlFlow::Continue;
                    };
                    stack.add_child(&view);
                    stack.set_visible_child(&view);
                    views.push(engine::Measurement::open(view, uri, false));
                }
                b'6'..=b'9' | b'0' | b't'
                    if views.len() < 5 && (cmd[0] != b't' || views.is_empty()) =>
                {
                    let phase = match cmd[0] {
                        b'6' => "a-first",
                        b'7' => "a-repeat",
                        b'8' => "b-first",
                        b'9' => "b-repeat",
                        _ => "a-final",
                    };
                    let profile = if matches!(cmd[0], b'8' | b'9') {
                        &mut second_session
                    } else {
                        &mut session
                    };
                    let uri = if cmd[0] == b't' {
                        engine::TLS_INVALID.into()
                    } else {
                        format!("https://127.0.0.1:8766/tls.html?phase={phase}")
                    };
                    let Some(view) = profile
                        .get_or_insert_with(engine::Session::ephemeral)
                        .create(&uri, Some(true))
                    else {
                        println!("unavailable");
                        return glib::ControlFlow::Continue;
                    };
                    stack.add_child(&view);
                    stack.set_visible_child(&view);
                    views.push(engine::Measurement::open(view, uri, false));
                }
                b'n' | b'b' | b'g' => {
                    if !views
                        .last()
                        .is_some_and(|v| engine::history_step(&v.view, cmd[0]))
                    {
                        println!("failed");
                    }
                }
                b'c' => {
                    stack.set_visible_child(&home);
                    home.grab_focus();
                    if views.is_empty() {
                        println!("closed");
                    }
                    let pending = std::rc::Rc::new(std::cell::Cell::new(views.len()));
                    for v in views.drain(..) {
                        let remaining = pending.clone();
                        v.view.add_weak_ref_notify_local(move || {
                            remaining.set(remaining.get() - 1);
                            if remaining.get() == 0 {
                                println!("closed");
                            }
                        });
                        v.cancel();
                        stack.remove(&v.view);
                    }
                    session = None;
                    second_session = None;
                }
                b'x' => {
                    if let Some(view) = views.last() {
                        view.view.terminate_web_process()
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
