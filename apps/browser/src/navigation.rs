//! Trusted fixture identifiers. No free-form text is converted into a network request.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Page {
    Article,
    Form,
    Media,
}

impl Page {
    pub const ALL: [Self; 3] = [Self::Article, Self::Form, Self::Media];

    pub fn title(self) -> &'static str {
        match self {
            Self::Article => "Статья",
            Self::Form => "Форма",
            Self::Media => "Аудио",
        }
    }

    pub fn uri(self) -> &'static str {
        match self {
            Self::Article => "http://127.0.0.1:8765/article.html",
            Self::Form => "http://127.0.0.1:8765/form.html",
            Self::Media => "http://127.0.0.1:8765/media.html",
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Action {
    Open(Page),
    Back,
    Forward,
    Reload,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Phase {
    Home,
    Loading,
    Committed,
    Ready,
    Stopped,
    Failed,
    Crashed,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct Ticket {
    serial: u64,
    pub page: Page,
}

// A ticket covers a single view and a single document. Replacements never reuse a view.
#[derive(Default)]
pub struct History {
    entries: Vec<Page>,
    cursor: Option<usize>,
    serial: u64,
    active: Option<(Ticket, Action, Phase)>,
}

impl History {
    pub fn phase(&self) -> Phase {
        self.active.map_or(Phase::Home, |(_, _, phase)| phase)
    }

    pub fn confirmed(&self) -> Option<Page> {
        match self.active {
            Some((ticket, _, Phase::Ready | Phase::Committed)) => Some(ticket.page),
            _ => None,
        }
    }

    pub fn target(&self, action: Action) -> Option<Page> {
        match action {
            Action::Open(page) => Some(page),
            Action::Back => self.entries.get(self.cursor?.checked_sub(1)?).copied(),
            Action::Forward => self.entries.get(self.cursor? + 1).copied(),
            Action::Reload => self.active.map(|(ticket, _, _)| ticket.page),
        }
    }

    pub fn begin(&mut self, action: Action) -> Option<Ticket> {
        let page = self.target(action)?;
        // A retry of an uncommitted back/forward request retains the original intent.
        let intent = match (action, self.active) {
            (Action::Reload, Some((_, intent, _))) => intent,
            _ => action,
        };
        self.serial = self.serial.checked_add(1)?;
        let ticket = Ticket {
            serial: self.serial,
            page,
        };
        self.active = Some((ticket, intent, Phase::Loading));
        Some(ticket)
    }

    pub fn transition(&mut self, ticket: Ticket, next: Phase) -> bool {
        let Some((current, action, phase)) = self.active else {
            return false;
        };
        if current != ticket {
            return false;
        }
        match (phase, next) {
            (Phase::Loading, Phase::Committed) => {
                match action {
                    Action::Open(page) => {
                        self.entries.truncate(self.cursor.map_or(0, |i| i + 1));
                        if self.entries.len() == 64 {
                            self.entries.remove(0);
                        }
                        self.entries.push(page);
                        self.cursor = Some(self.entries.len() - 1);
                    }
                    Action::Back => self.cursor = self.cursor.and_then(|i| i.checked_sub(1)),
                    Action::Forward => self.cursor = self.cursor.map(|i| i + 1),
                    Action::Reload => {}
                }
                self.active = Some((ticket, Action::Reload, next));
                return true;
            }
            (Phase::Committed, Phase::Ready)
            | (Phase::Loading | Phase::Committed, Phase::Failed | Phase::Stopped)
            | (Phase::Loading | Phase::Committed | Phase::Ready, Phase::Crashed) => {}
            _ => return false,
        }
        self.active = Some((ticket, action, next));
        true
    }

    pub fn home(&mut self) {
        self.active = None;
        self.entries.clear();
        self.cursor = None;
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn closing_before_commit_invalidates_old_callbacks() {
        let mut h = History::default();
        let old = h.begin(Action::Open(Page::Article)).unwrap();
        h.home();
        let new = h.begin(Action::Open(Page::Article)).unwrap();
        assert!(!h.transition(old, Phase::Committed));
        assert!(h.transition(new, Phase::Committed));
        assert!(!h.transition(old, Phase::Crashed));
        assert_eq!(h.confirmed(), Some(Page::Article));
    }
    #[test]
    fn failed_back_retry_commits_once() {
        let mut h = History::default();
        for p in [Page::Article, Page::Form] {
            let t = h.begin(Action::Open(p)).unwrap();
            assert!(h.transition(t, Phase::Committed));
        }
        let t = h.begin(Action::Back).unwrap();
        assert!(h.transition(t, Phase::Failed));
        assert!(!h.transition(t, Phase::Ready));
        assert_eq!(h.target(Action::Forward), None);
        let retry = h.begin(Action::Reload).unwrap();
        assert!(h.transition(retry, Phase::Committed));
        assert!(!h.transition(retry, Phase::Committed));
        assert_eq!(h.target(Action::Forward), Some(Page::Form));
    }
}
