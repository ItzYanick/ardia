use std::io;
use std::path::{Path, PathBuf};

use ardia_state::TabId;

use crate::web_extensions::{Anchor, WebExtension};

pub fn set_enabled(_: bool) -> bool {
    false
}

pub fn settle(_: &str, _: Vec<WebExtension>) {}

pub fn perform_action(_: &TabId, _: &str, _: Option<Anchor>) -> bool {
    false
}

pub fn runnable_folder(folder: &Path, _: &Path) -> io::Result<PathBuf> {
    Ok(folder.to_owned())
}
