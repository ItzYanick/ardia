use std::ffi::CString;
use std::io;
use std::os::unix::ffi::OsStrExt;
use std::path::{Component, Path, PathBuf};

use serde_json::Value;

const SOCKETS: &str = "ardia-worker-sockets.js";
const WORKER: &str = "ardia-worker.js";

pub fn runnable_folder(folder: &Path, own: &Path) -> io::Result<PathBuf> {
    let text = std::fs::read_to_string(folder.join("manifest.json"))?;
    let Ok(mut manifest) = serde_json::from_str::<Value>(text.trim_start_matches('\u{feff}'))
    else {
        return Ok(folder.to_owned());
    };
    let background = &manifest["background"];
    let module = background["type"] == "module";
    let worker = background["service_worker"].as_str().unwrap_or_default();
    let worker = PathBuf::from(worker.trim_start_matches('/'));
    let inside = |part| matches!(part, Component::Normal(_) | Component::CurDir);
    let Some(name) = worker
        .file_name()
        .filter(|_| worker.components().all(inside))
    else {
        return Ok(folder.to_owned());
    };
    let near = worker.with_file_name("");
    let [sockets, original] =
        [SOCKETS, name.to_string_lossy().as_ref()].map(|name| Value::from(format!("./{name}")));
    let script = if module {
        format!("import {sockets};\nimport {original};\n")
    } else {
        format!("importScripts({sockets}, {original});\n")
    };
    manifest["background"]["service_worker"] = near.join(WORKER).to_string_lossy().into();
    let next = own.with_extension("next");
    remove(&next)?;
    std::fs::create_dir_all(own.parent().unwrap_or(own))?;
    clone_folder(folder, &next)?;
    std::fs::write(
        next.join(&near).join(SOCKETS),
        include_str!("worker_sockets.js"),
    )?;
    std::fs::write(next.join(&near).join(WORKER), script)?;
    std::fs::write(next.join("manifest.json"), manifest.to_string())?;
    remove(own)?;
    std::fs::rename(&next, own)?;
    Ok(own.to_owned())
}

fn remove(folder: &Path) -> io::Result<()> {
    match std::fs::remove_dir_all(folder) {
        Err(problem) if problem.kind() != io::ErrorKind::NotFound => Err(problem),
        _ => Ok(()),
    }
}

fn clone_folder(from: &Path, to: &Path) -> io::Result<()> {
    let [from, to] = [from, to].map(|path| CString::new(path.as_os_str().as_bytes()));
    let (from, to) = (from?, to?);
    match unsafe { libc::clonefile(from.as_ptr(), to.as_ptr(), 0) } {
        0 => Ok(()),
        _ => Err(io::Error::last_os_error()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn extension(worker: &str, kind: &str) -> (tempfile::TempDir, PathBuf, PathBuf) {
        let scratch = tempfile::tempdir().unwrap();
        let folder = scratch.path().join("files");
        let path = folder.join(worker);
        std::fs::create_dir_all(path.parent().unwrap()).unwrap();
        std::fs::create_dir_all(folder.join("popup")).unwrap();
        std::fs::write(path, "original").unwrap();
        std::fs::write(folder.join("popup/index.html"), "popup").unwrap();
        std::fs::write(
            folder.join("manifest.json"),
            format!(r#"{{"name":"a","background":{{"service_worker":"{worker}"{kind}}}}}"#),
        )
        .unwrap();
        let own = scratch.path().join("own/a");
        (scratch, folder, own)
    }

    fn read(path: PathBuf) -> String {
        std::fs::read_to_string(path).unwrap()
    }

    #[test]
    fn a_worker_starts_behind_the_socket_script_and_keeps_its_other_files() {
        let (_scratch, folder, own) = extension("worker.js", "");
        assert_eq!(runnable_folder(&folder, &own).unwrap(), own);
        assert_eq!(
            read(own.join("ardia-worker.js")),
            "importScripts(\"./ardia-worker-sockets.js\", \"./worker.js\");\n"
        );
        assert!(read(own.join("manifest.json")).contains(r#""service_worker":"ardia-worker.js""#));
        assert_eq!(read(own.join("worker.js")), "original");
        assert_eq!(read(own.join("popup/index.html")), "popup");
        assert!(read(folder.join("manifest.json")).contains(r#""service_worker":"worker.js""#));
    }

    #[test]
    fn a_nested_module_worker_keeps_its_own_folder_as_base() {
        let (_scratch, folder, own) = extension("js/deep/worker.js", r#","type":"module""#);
        std::fs::write(folder.join("js/lib.js"), "lib").unwrap();
        runnable_folder(&folder, &own).unwrap();
        assert_eq!(
            read(own.join("js/deep/ardia-worker.js")),
            "import \"./ardia-worker-sockets.js\";\nimport \"./worker.js\";\n"
        );
        assert_eq!(read(own.join("js/lib.js")), "lib");
        assert_eq!(read(own.join("js/deep/worker.js")), "original");
        assert!(!folder.join("js/deep/ardia-worker.js").exists());
    }

    #[test]
    fn an_update_replaces_every_file() {
        let (_scratch, folder, own) = extension("worker.js", "");
        runnable_folder(&folder, &own).unwrap();
        std::fs::write(folder.join("worker.js"), "updated").unwrap();
        std::fs::remove_dir_all(folder.join("popup")).unwrap();
        runnable_folder(&folder, &own).unwrap();
        assert_eq!(read(own.join("worker.js")), "updated");
        assert!(!own.join("popup").exists());
        assert!(!own.with_extension("next").exists());
    }

    #[test]
    fn extensions_without_a_plain_worker_run_from_their_own_folder() {
        for worker in ["../worker.js", ""] {
            let (_scratch, folder, own) = extension("worker.js", "");
            std::fs::write(
                folder.join("manifest.json"),
                format!(r#"{{"background":{{"service_worker":"{worker}"}}}}"#),
            )
            .unwrap();
            assert_eq!(runnable_folder(&folder, &own).unwrap(), folder);
            assert!(!own.exists());
        }
    }
}
