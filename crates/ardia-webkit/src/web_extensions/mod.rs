use std::collections::{BTreeMap, BTreeSet};
use std::path::PathBuf;

pub use crate::platform::web_extensions::{perform_action, runnable_folder, set_enabled, settle};

pub(crate) const SCHEME: &str = "safari-web-extension";

#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct WebExtension {
    pub id: String,
    pub version: String,
    pub folder: PathBuf,
    pub apis: BTreeSet<String>,
    pub hosts: BTreeSet<String>,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Anchor {
    pub x: f64,
    pub y: f64,
    pub width: f64,
    pub height: f64,
}

impl Anchor {
    pub fn origin_y(self, window_height: f64, flipped: bool) -> f64 {
        if flipped {
            self.y
        } else {
            window_height - self.y - self.height
        }
    }
}

impl WebExtension {
    pub(crate) fn same_files(&self, other: &WebExtension) -> bool {
        self.version == other.version && self.folder == other.folder
    }

    fn keeps_running_as(&self, next: &WebExtension) -> bool {
        self.same_files(next) && next.hosts.is_superset(&self.hosts)
    }
}

#[derive(Debug, Default, PartialEq, Eq)]
pub struct Change {
    pub unload: Vec<String>,
    pub load: Vec<WebExtension>,
    pub regrant: Vec<WebExtension>,
}

pub fn change(loaded: &BTreeMap<String, WebExtension>, wanted: &[WebExtension]) -> Change {
    let mut change = Change::default();
    for (id, current) in loaded {
        if !wanted
            .iter()
            .any(|next| next.id == *id && current.keeps_running_as(next))
        {
            change.unload.push(id.clone());
        }
    }
    for next in wanted {
        match loaded.get(&next.id) {
            Some(current) if current == next => {}
            Some(current) if current.keeps_running_as(next) => change.regrant.push(next.clone()),
            _ => change.load.push(next.clone()),
        }
    }
    change
}

#[cfg(test)]
mod tests;
