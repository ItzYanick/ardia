use std::cell::UnsafeCell;
use std::io::Write as _;
use std::ops::{Deref, DerefMut};
use std::panic::Location;
use std::sync::OnceLock;
use std::sync::atomic::{AtomicPtr, AtomicU32, AtomicU64, Ordering::Relaxed};
use std::sync::mpsc::Sender;
use std::time::{Duration, Instant};

use parking_lot::lock_api::RawMutex as _;
use windows_sys::Win32::System::Threading::{GetCurrentThread, GetCurrentThreadId, GetThreadPriority};

static MAIN_LOCKS: AtomicU64 = AtomicU64::new(0);
static LOW_HOLDS: AtomicU64 = AtomicU64::new(0);
static OTHER_HOLDS: AtomicU64 = AtomicU64::new(0);
static LOW_BY_THREAD: std::sync::Mutex<std::collections::BTreeMap<(String, String), u64>> = std::sync::Mutex::new(std::collections::BTreeMap::new());
static TICK_CPU: AtomicU64 = AtomicU64::new(0);
static LENDS: AtomicU64 = AtomicU64::new(0);

fn lends() -> bool {
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| std::env::var_os("F9_LENDS").is_some())
}

fn say(line: String) {
    static SAY: OnceLock<Option<Sender<String>>> = OnceLock::new();
    let say = SAY.get_or_init(|| {
        let mut file = std::fs::File::create(std::env::var_os("F9_LOCK_TRACE")?).ok()?;
        let (say, said) = std::sync::mpsc::channel::<String>();
        std::thread::spawn(move || {
            loop {
                let line = said.recv_timeout(Duration::from_millis(200)).unwrap_or_else(|_| {
                    format!(
                        "count main {} low {} other {} lent {} tickcpu {}",
                        MAIN_LOCKS.load(Relaxed),
                        LOW_HOLDS.load(Relaxed),
                        OTHER_HOLDS.load(Relaxed),
                        LENDS.load(Relaxed),
                        TICK_CPU.load(Relaxed)
                    )
                });
                let _ = writeln!(file, "{line}");
                if line.starts_with("count") {
                    let by: Vec<_> = LOW_BY_THREAD.lock().unwrap().iter().map(|((thread, site), n)| format!("{thread}|{site}|{n}")).collect();
                    let _ = writeln!(file, "bylow {}", by.join(";"));
                }
            }
        });
        Some(say)
    });
    if let Some(say) = say {
        let _ = say.send(line);
    }
}

thread_local! {
    static THREAD: u32 = {
        let id = unsafe { GetCurrentThreadId() };
        let name = std::thread::current().name().unwrap_or("unnamed").to_owned();
        say(format!("name {id} {}", if crate::record::on_main() { "MAIN" } else { &name }));
        id
    };
}

fn low() -> bool {
    unsafe { GetThreadPriority(GetCurrentThread()) < 0 }
}

struct Raw {
    parked: parking_lot::RawMutex,
    real: crate::raw_lock::RawLock,
    lends: bool,
}

impl Raw {
    fn try_lock(&self) -> bool {
        if self.lends { self.real.try_lock() } else { self.parked.try_lock() }
    }

    fn wait(&self) {
        if self.lends { self.real.lock() } else { self.parked.lock() }
    }

    fn unlock(&self) {
        unsafe { if self.lends { self.real.unlock() } else { self.parked.unlock() } }
    }
}

pub struct Mutex<T> {
    raw: Raw,
    holder: AtomicPtr<Location<'static>>,
    holder_thread: AtomicU32,
    value: UnsafeCell<T>,
}

unsafe impl<T: Send> Send for Mutex<T> {}
unsafe impl<T: Send> Sync for Mutex<T> {}

pub struct Guard<'a, T> {
    mutex: &'a Mutex<T>,
    site: &'static Location<'static>,
    from: Instant,
    _not_send: std::marker::PhantomData<*const ()>,
}

fn short(site: &Location<'_>) -> String {
    let file = site.file().replace('\\', "/");
    format!("{}:{}", file.rsplit("/src/").next().unwrap_or(&file), site.line())
}

impl<T> Mutex<T> {
    pub fn new(value: T) -> Self {
        Mutex {
            raw: Raw {
                parked: parking_lot::RawMutex::INIT,
                real: crate::raw_lock::RawLock::INIT,
                lends: lends(),
            },
            holder: AtomicPtr::new(std::ptr::null_mut()),
            holder_thread: AtomicU32::new(0),
            value: UnsafeCell::new(value),
        }
    }

    fn taken(&self, site: &'static Location<'static>) -> Guard<'_, T> {
        self.holder.store(std::ptr::from_ref(site).cast_mut(), Relaxed);
        self.holder_thread.store(THREAD.with(|id| *id), Relaxed);
        Guard {
            mutex: self,
            site,
            from: Instant::now(),
            _not_send: std::marker::PhantomData,
        }
    }

    #[track_caller]
    pub fn try_lock(&self) -> Option<Guard<'_, T>> {
        let site = Location::caller();
        self.raw.try_lock().then(|| self.taken(site))
    }

    #[track_caller]
    pub fn try_lock_for(&self, limit: Duration) -> Option<Guard<'_, T>> {
        let site = Location::caller();
        let started = Instant::now();
        while !self.raw.try_lock() {
            if started.elapsed() > limit {
                return None;
            }
            std::thread::sleep(Duration::from_micros(200));
        }
        Some(self.taken(site))
    }

    #[track_caller]
    pub fn lock(&self) -> Guard<'_, T> {
        let site = Location::caller();
        if !self.raw.try_lock() {
            let by = unsafe { self.holder.load(Relaxed).as_ref() };
            let thread = self.holder_thread.load(Relaxed);
            let started = Instant::now();
            self.raw.wait();
            if crate::record::on_main() {
                say(format!(
                    "wait {} {} {} {thread}",
                    started.elapsed().as_micros(),
                    short(site),
                    by.map_or_else(|| "?".to_owned(), short)
                ));
            }
        }
        self.taken(site)
    }
}

impl<T> Deref for Guard<'_, T> {
    type Target = T;

    fn deref(&self) -> &T {
        unsafe { &*self.mutex.value.get() }
    }
}

impl<T> DerefMut for Guard<'_, T> {
    fn deref_mut(&mut self) -> &mut T {
        unsafe { &mut *self.mutex.value.get() }
    }
}

impl<T> Drop for Guard<'_, T> {
    fn drop(&mut self) {
        let held = self.from.elapsed();
        self.mutex.raw.unlock();
        if crate::record::on_main() {
            MAIN_LOCKS.fetch_add(1, Relaxed);
            return;
        }
        let is_low = low();
        let thread = std::thread::current().name().unwrap_or("unnamed").to_owned();
        let site = if thread == "ardia-tab-lifecycle-tick" { String::new() } else { short(self.site) };
        if thread == "ardia-tab-lifecycle-tick" {
            let mut times = [windows_sys::Win32::Foundation::FILETIME::default(); 4];
            let [made, ended, kernel, user] = &mut times;
            unsafe { windows_sys::Win32::System::Threading::GetThreadTimes(GetCurrentThread(), made, ended, kernel, user) };
            let of = |t: &windows_sys::Win32::Foundation::FILETIME| u64::from(t.dwHighDateTime) << 32 | u64::from(t.dwLowDateTime);
            TICK_CPU.store((of(&times[2]) + of(&times[3])) / 10_000, Relaxed);
        }
        *LOW_BY_THREAD.lock().unwrap().entry((format!("{}{thread}", if is_low { "low " } else { "normal " }), site)).or_default() += 1;
        let holds = if is_low { &LOW_HOLDS } else { &OTHER_HOLDS };
        holds.fetch_add(1, Relaxed);
        if held > Duration::from_millis(2) {
            say(format!("held {} {} {}", held.as_micros(), short(self.site), THREAD.with(|id| *id)));
        }
    }
}
