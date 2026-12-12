//! Interactive, fixture-only E0 window. No external URL entry point.
use crate::engine::Session;
use crate::navigation::{Action, History, Page, Phase, Ticket};
use gtk4::{Align, Button, Label, Orientation, glib, prelude::*};
use std::{
    cell::{Cell, RefCell},
    rc::Rc,
};
use webkit6::{LoadEvent, WebView, prelude::*};

#[derive(Clone, Copy)]
enum Command {
    Navigate(Action),
    Home,
    Stop,
    Quit,
}

struct Window {
    widget: gtk4::Window,
    content: gtk4::Box,
    home: gtk4::Box,
    back: Button,
    forward: Button,
    reload: Button,
    stop: Button,
    location: Label,
    status: Label,
    history: RefCell<History>,
    current: RefCell<Option<(Ticket, WebView)>>,
    session: RefCell<Option<Session>>,
    confirming: Cell<bool>,
    events: glib::MainLoop,
}

pub fn run() {
    let widget = gtk4::Window::builder()
        .title("UwU Browser · Локальный стенд")
        .default_width(960)
        .default_height(600)
        .build();
    let column = gtk4::Box::new(Orientation::Vertical, 0);
    let controls = gtk4::Box::new(Orientation::Horizontal, 6);
    controls.set_margin_top(8);
    controls.set_margin_bottom(8);
    controls.set_margin_start(10);
    controls.set_margin_end(10);
    let content = gtk4::Box::new(Orientation::Vertical, 0);
    content.set_vexpand(true);
    let home = gtk4::Box::new(Orientation::Vertical, 12);
    home.set_valign(Align::Center);
    home.set_halign(Align::Center);
    home.set_hexpand(true);
    home.set_vexpand(true);
    let title = Label::new(Some("UwU Browser"));
    title.add_css_class("title-1");
    home.append(&title);
    home.append(&Label::new(Some(
        "Локальные страницы · Данные не сохраняются",
    )));
    content.append(&home);
    let location = Label::new(None);
    location.set_selectable(true);
    location.set_hexpand(true);
    location.set_ellipsize(gtk4::pango::EllipsizeMode::End);
    let status = Label::new(None);
    status.set_margin_bottom(6);
    column.append(&controls);
    column.append(&status);
    column.append(&content);
    widget.set_child(Some(&column));
    let ui = Rc::new(Window {
        widget,
        content,
        home,
        location,
        status,
        back: Button::with_label("Назад"),
        forward: Button::with_label("Вперёд"),
        reload: Button::with_label("Обновить"),
        stop: Button::with_label("Стоп"),
        history: RefCell::default(),
        current: RefCell::default(),
        session: RefCell::default(),
        confirming: Cell::new(false),
        events: glib::MainLoop::new(None, false),
    });
    let home_button = Button::with_label("На старт");
    for (button, cmd) in [
        (&home_button, Command::Home),
        (&ui.back, Command::Navigate(Action::Back)),
        (&ui.forward, Command::Navigate(Action::Forward)),
        (&ui.reload, Command::Navigate(Action::Reload)),
        (&ui.stop, Command::Stop),
    ] {
        ui.bind(button, cmd);
        controls.append(button);
    }
    let menu = gtk4::MenuButton::builder().label("Страницы").build();
    let popover = gtk4::Popover::new();
    let choices = gtk4::Box::new(Orientation::Vertical, 4);
    popover.set_child(Some(&choices));
    menu.set_popover(Some(&popover));
    controls.append(&menu);
    controls.append(&ui.location);
    for page in Page::ALL {
        let button = Button::with_label(page.title());
        ui.bind(&button, Command::Navigate(Action::Open(page)));
        ui.home.append(&button);
        let item = Button::with_label(page.title());
        let weak = popover.downgrade();
        item.connect_clicked(move |_| {
            if let Some(popover) = weak.upgrade() {
                popover.popdown();
            }
        });
        ui.bind(&item, Command::Navigate(Action::Open(page)));
        choices.append(&item);
    }
    let weak = Rc::downgrade(&ui);
    ui.widget.connect_close_request(move |_| {
        if let Some(ui) = weak.upgrade() {
            ui.request(Command::Quit);
        }
        glib::Propagation::Stop
    });
    ui.shortcuts(&menu);
    ui.refresh();
    // Signal readiness only after the window has completed a mapped frame.
    let first_frame = Cell::new(None);
    ui.widget.add_tick_callback(move |window, clock| {
        if window.is_mapped()
            && first_frame
                .replace(Some(clock.frame_counter()))
                .is_some_and(|frame| frame < clock.frame_counter())
        {
            eprintln!("UwU Browser: first frame ready");
            return glib::ControlFlow::Break;
        }
        glib::ControlFlow::Continue
    });
    ui.widget.present();
    ui.events.run();
}

impl Window {
    fn shortcuts(self: &Rc<Self>, menu: &gtk4::MenuButton) {
        use gtk4::gdk::{Key, ModifierType as Mod};
        let keys = gtk4::EventControllerKey::new();
        keys.set_propagation_phase(gtk4::PropagationPhase::Capture);
        let weak = Rc::downgrade(self);
        let picker = menu.downgrade();
        keys.connect_key_pressed(move |_, key, _, state| {
            let Some(ui) = weak.upgrade() else {
                return glib::Propagation::Proceed;
            };
            let mods = state & gtk4::accelerator_get_default_mod_mask();
            let command = match (key, mods) {
                (Key::Left, Mod::ALT_MASK) => Command::Navigate(Action::Back),
                (Key::Right, Mod::ALT_MASK) => Command::Navigate(Action::Forward),
                (Key::r, Mod::CONTROL_MASK) => Command::Navigate(Action::Reload),
                (Key::l, Mod::CONTROL_MASK) => {
                    if let Some(menu) = picker.upgrade() {
                        menu.popup();
                    }
                    return glib::Propagation::Stop;
                }
                (Key::Escape, m) if m.is_empty() => Command::Stop,
                _ => return glib::Propagation::Proceed,
            };
            ui.request(command);
            glib::Propagation::Stop
        });
        self.widget.add_controller(keys);
    }

    fn bind(self: &Rc<Self>, button: &Button, cmd: Command) {
        let weak = Rc::downgrade(self);
        button.connect_clicked(move |_| {
            if let Some(ui) = weak.upgrade() {
                ui.request(cmd)
            }
        });
    }

    fn request(self: &Rc<Self>, cmd: Command) {
        if let Command::Navigate(action) = cmd
            && self.history.borrow().target(action).is_none()
        {
            return;
        }
        if matches!(cmd, Command::Stop)
            && !matches!(
                self.history.borrow().phase(),
                Phase::Loading | Phase::Committed
            )
        {
            return;
        }
        if self.confirming.get() {
            return;
        }
        if self.history.borrow().confirmed() != Some(Page::Form) {
            self.execute(cmd);
            return;
        }
        self.confirming.set(true);
        let dialog = gtk4::AlertDialog::builder()
            .message("Закрыть форму?")
            .detail("Текст черновика будет потерян.")
            .buttons(["Остаться", "Закрыть форму"])
            .cancel_button(0)
            .default_button(0)
            .modal(true)
            .build();
        let weak = Rc::downgrade(self);
        let ticket = self.current.borrow().as_ref().map(|(ticket, _)| *ticket);
        dialog.choose(
            Some(&self.widget),
            None::<&gtk4::gio::Cancellable>,
            move |result| {
                let Some(ui) = weak.upgrade() else { return };
                ui.confirming.set(false);
                let current = ui.current.borrow().as_ref().map(|(ticket, _)| *ticket);
                if matches!(result, Ok(1)) && ticket == current {
                    ui.execute(cmd);
                }
            },
        );
    }

    fn execute(self: &Rc<Self>, cmd: Command) {
        match cmd {
            Command::Navigate(action) => {
                let Some(ticket) = self.history.borrow_mut().begin(action) else {
                    return;
                };
                self.detach();
                self.home.set_visible(false);
                self.refresh();
                if self.session.borrow().is_none() {
                    let profile = Session::ephemeral();
                    self.session.replace(Some(profile));
                }
                let uri = ticket.page.uri();
                let view = self
                    .session
                    .borrow()
                    .as_ref()
                    .and_then(|s| s.create(uri, None));
                let Some(view) = view else {
                    self.event(ticket, Phase::Failed);
                    return;
                };
                let weak = Rc::downgrade(self);
                view.connect_load_changed(move |v, event| {
                    let Some(ui) = weak.upgrade() else { return };
                    match event {
                        LoadEvent::Committed if v.uri().as_deref() == Some(uri) => {
                            ui.event(ticket, Phase::Committed)
                        }
                        LoadEvent::Committed => ui.event(ticket, Phase::Failed),
                        LoadEvent::Finished => ui.event(ticket, Phase::Ready),
                        _ => {}
                    }
                });
                let weak = Rc::downgrade(self);
                view.connect_load_failed(move |_, _, _, _| {
                    if let Some(ui) = weak.upgrade() {
                        ui.event(ticket, Phase::Failed);
                    }
                    true
                });
                let weak = Rc::downgrade(self);
                view.connect_web_process_terminated(move |_, _| {
                    if let Some(ui) = weak.upgrade() {
                        ui.event(ticket, Phase::Crashed);
                    }
                });
                view.set_vexpand(true);
                view.set_hexpand(true);
                self.current.replace(Some((ticket, view.clone())));
                self.content.append(&view);
                view.load_uri(uri);
            }
            Command::Stop => {
                let ticket = self.current.borrow().as_ref().map(|(ticket, _)| *ticket);
                if let Some(ticket) = ticket {
                    self.event(ticket, Phase::Stopped);
                }
            }
            Command::Home | Command::Quit => {
                self.history.borrow_mut().home();
                self.detach();
                drop(self.session.take());
                self.home.set_visible(true);
                self.refresh();
                if matches!(cmd, Command::Quit) {
                    self.events.quit();
                }
            }
        }
    }

    fn detach(&self) {
        if let Some((_, view)) = self.current.take() {
            view.stop_loading();
            self.content.remove(&view);
        }
    }

    fn event(&self, ticket: Ticket, phase: Phase) {
        if !self.history.borrow_mut().transition(ticket, phase) {
            return;
        }
        if matches!(phase, Phase::Crashed | Phase::Failed | Phase::Stopped) {
            self.detach();
        }
        self.refresh();
    }

    fn refresh(&self) {
        let (phase, page, back, forward) = {
            let h = self.history.borrow();
            (
                h.phase(),
                h.confirmed(),
                h.target(Action::Back).is_some(),
                h.target(Action::Forward).is_some(),
            )
        };
        self.location
            .set_text(page.map_or("Локальный стенд", Page::uri));
        self.back.set_sensitive(back);
        self.forward.set_sensitive(forward);
        self.reload.set_sensitive(phase != Phase::Home);
        self.stop
            .set_sensitive(matches!(phase, Phase::Loading | Phase::Committed));
        self.status.set_text(match phase {
            Phase::Home => "Внешняя сеть отключена",
            Phase::Loading | Phase::Committed => "Загрузка…",
            Phase::Ready => "Локальная страница",
            Phase::Stopped => "Загрузка остановлена",
            Phase::Failed => "Не удалось загрузить страницу. Нажмите «Обновить».",
            Phase::Crashed => "Веб-процесс завершился. Нажмите «Обновить» для повторной загрузки.",
        });
    }
}
