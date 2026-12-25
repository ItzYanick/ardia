use std::cell::{Cell, RefCell};

use objc2::rc::{Retained, Weak};
use objc2::runtime::{AnyObject, NSObject, NSObjectProtocol, ProtocolObject};
use objc2::{DefinedClass, MainThreadMarker, MainThreadOnly, class, define_class, msg_send};
use objc2_app_kit::{NSView, NSWindow};
use objc2_foundation::{NSArray, NSError, NSPoint, NSRect, NSRectEdge, NSSize, NSString};
use objc2_web_kit::{
    WKWebExtensionAction, WKWebExtensionContext, WKWebExtensionController,
    WKWebExtensionControllerDelegate, WKWebExtensionTab, WKWebExtensionWindow, WKWebView,
};

use super::{ExtensionTab, TABS};
use crate::web_extensions::Anchor;

pub(super) struct Place {
    window: Weak<NSWindow>,
    controller: Retained<WKWebExtensionController>,
}

define_class!(
    #[unsafe(super(NSObject))]
    #[thread_kind = MainThreadOnly]
    #[name = "ArdiaWebExtensionWindow"]
    #[ivars = Place]
    pub(super) struct ExtensionWindow;

    unsafe impl NSObjectProtocol for ExtensionWindow {}

    unsafe impl WKWebExtensionWindow for ExtensionWindow {
        #[unsafe(method_id(tabsForWebExtensionContext:))]
        fn tabs(
            &self,
            _context: &WKWebExtensionContext,
        ) -> Retained<NSArray<ProtocolObject<dyn WKWebExtensionTab>>> {
            let tabs: Vec<_> = self
                .open_tabs()
                .into_iter()
                .map(|(_, tab)| ProtocolObject::from_retained(tab))
                .collect();
            NSArray::from_retained_slice(&tabs)
        }

        #[unsafe(method_id(activeTabForWebExtensionContext:))]
        fn active_tab(
            &self,
            _context: &WKWebExtensionContext,
        ) -> Option<Retained<ProtocolObject<dyn WKWebExtensionTab>>> {
            self.front_tab().map(ProtocolObject::from_retained)
        }
    }
);

impl ExtensionWindow {
    fn open_tabs(&self) -> Vec<(u64, Retained<ExtensionTab>)> {
        let Some(window) = self.ivars().window.load() else {
            return Vec::new();
        };
        TABS.with(|tabs| {
            tabs.borrow()
                .iter()
                .filter(|open| open.controller == self.ivars().controller)
                .filter(|open| {
                    let web = open.tab.ivars().load();
                    web.and_then(|web| web.window()).as_ref() == Some(&window)
                })
                .map(|open| (open.shown, open.tab.clone()))
                .collect()
        })
    }

    fn front_tab(&self) -> Option<Retained<ExtensionTab>> {
        self.open_tabs()
            .into_iter()
            .filter(|(_, tab)| tab.ivars().load().is_some_and(|web| on_screen(&web)))
            .max_by_key(|(shown, _)| *shown)
            .map(|(_, tab)| tab)
    }
}

define_class!(
    #[unsafe(super(NSObject))]
    #[thread_kind = MainThreadOnly]
    #[name = "ArdiaWebExtensionDelegate"]
    pub(super) struct ExtensionDelegate;

    unsafe impl NSObjectProtocol for ExtensionDelegate {}

    unsafe impl WKWebExtensionControllerDelegate for ExtensionDelegate {
        #[unsafe(method_id(webExtensionController:openWindowsForExtensionContext:))]
        fn open_windows(
            &self,
            controller: &WKWebExtensionController,
            _context: &WKWebExtensionContext,
        ) -> Retained<NSArray<ProtocolObject<dyn WKWebExtensionWindow>>> {
            let windows: Vec<_> = windows_of(controller)
                .into_iter()
                .map(ProtocolObject::from_retained)
                .collect();
            NSArray::from_retained_slice(&windows)
        }

        #[unsafe(method_id(webExtensionController:focusedWindowForExtensionContext:))]
        fn focused_window(
            &self,
            controller: &WKWebExtensionController,
            _context: &WKWebExtensionContext,
        ) -> Option<Retained<ProtocolObject<dyn WKWebExtensionWindow>>> {
            focused(controller).map(ProtocolObject::from_retained)
        }

        #[unsafe(method(webExtensionController:presentPopupForAction:forExtensionContext:completionHandler:))]
        fn present_popup(
            &self,
            controller: &WKWebExtensionController,
            action: &WKWebExtensionAction,
            context: &WKWebExtensionContext,
            done: &block2::DynBlock<dyn Fn(*mut NSError)>,
        ) {
            if present(controller, action, context) {
                done.call((std::ptr::null_mut(),));
            } else {
                let problem = NSError::new(1, &NSString::from_str("ArdiaWebExtensions"));
                done.call((Retained::as_ptr(&problem).cast_mut(),));
            }
        }
    }
);

struct Click {
    extension: String,
    anchor: Option<Anchor>,
}

thread_local! {
    static WINDOWS: RefCell<Vec<Retained<ExtensionWindow>>> = const { RefCell::new(Vec::new()) };
    static DELEGATE: RefCell<Option<Retained<ExtensionDelegate>>> = const { RefCell::new(None) };
    static SHOWN: Cell<u64> = const { Cell::new(0) };
    static CLICK: RefCell<Option<Click>> = const { RefCell::new(None) };
}

fn on_screen(web: &WKWebView) -> bool {
    web.window().is_some() && !web.isHiddenOrHasHiddenAncestor()
}

fn windows_of(controller: &WKWebExtensionController) -> Vec<Retained<ExtensionWindow>> {
    WINDOWS.with(|windows| {
        let windows = windows.borrow();
        let here = windows
            .iter()
            .filter(|window| &*window.ivars().controller == controller);
        here.cloned().collect()
    })
}

fn focused(controller: &WKWebExtensionController) -> Option<Retained<ExtensionWindow>> {
    let [key, main]: [Option<Retained<NSWindow>>; 2] = unsafe {
        let app: Retained<AnyObject> = msg_send![class!(NSApplication), sharedApplication];
        [msg_send![&*app, keyWindow], msg_send![&*app, mainWindow]]
    };
    let windows = windows_of(controller);
    [key, main].into_iter().flatten().find_map(|front| {
        let mut windows = windows.iter();
        windows
            .find(|window| window.ivars().window.load().as_ref() == Some(&front))
            .cloned()
    })
}

pub(super) fn serve(controller: &WKWebExtensionController, mtm: MainThreadMarker) {
    let delegate = DELEGATE.with(|delegate| {
        delegate
            .borrow_mut()
            .get_or_insert_with(|| {
                let made = ExtensionDelegate::alloc(mtm).set_ivars(());
                unsafe { msg_send![super(made), init] }
            })
            .clone()
    });
    unsafe { controller.setDelegate(Some(ProtocolObject::from_ref(&*delegate))) };
}

pub(super) fn window_of(
    web: &WKWebView,
    controller: &WKWebExtensionController,
) -> Option<Retained<ExtensionWindow>> {
    let window = web.window()?;
    let mut windows = windows_of(controller).into_iter();
    windows.find(|known| known.ivars().window.load().as_ref() == Some(&window))
}

fn forget_closed_windows() {
    let gone: Vec<Retained<ExtensionWindow>> = WINDOWS.with(|windows| {
        let (kept, gone) = windows
            .take()
            .into_iter()
            .partition(|window| window.ivars().window.load().is_some());
        windows.replace(kept);
        gone
    });
    for window in gone {
        let controller = &window.ivars().controller;
        unsafe { controller.didCloseWindow(ProtocolObject::from_ref(&*window)) };
    }
}

pub(super) fn shown(web: &WKWebView) {
    let Some(mtm) = MainThreadMarker::new().filter(|_| on_screen(web)) else {
        return;
    };
    let turn = SHOWN.get() + 1;
    let found = TABS.with(|tabs| {
        let mut tabs = tabs.borrow_mut();
        let open = tabs.iter_mut().find(|open| open.shows(web))?;
        open.shown = turn;
        Some((open.controller.clone(), open.tab.clone()))
    });
    let (Some((controller, tab)), Some(native)) = (found, web.window()) else {
        return;
    };
    SHOWN.set(turn);
    forget_closed_windows();
    if window_of(web, &controller).is_none() {
        let made = ExtensionWindow::alloc(mtm).set_ivars(Place {
            window: Weak::from_retained(&native),
            controller: controller.clone(),
        });
        let made: Retained<ExtensionWindow> = unsafe { msg_send![super(made), init] };
        WINDOWS.with(|windows| windows.borrow_mut().push(made.clone()));
        unsafe { controller.didOpenWindow(ProtocolObject::from_ref(&*made)) };
    }
    unsafe {
        controller.didActivateTab_previousActiveTab(ProtocolObject::from_ref(&*tab), None);
        if let Some(window) = focused(&controller) {
            controller.didFocusWindow(Some(ProtocolObject::from_ref(&*window)));
        }
    }
}

pub(super) fn click(
    web: &WKWebView,
    context: &WKWebExtensionContext,
    extension: &str,
    anchor: Option<Anchor>,
) {
    shown(web);
    let tab = TABS.with(|tabs| {
        let tabs = tabs.borrow();
        let open = tabs.iter().find(|open| open.shows(web));
        open.map(|open| open.tab.clone())
    });
    let Some(tab) = tab else {
        return;
    };
    CLICK.replace(Some(Click {
        extension: extension.to_owned(),
        anchor,
    }));
    unsafe { context.performActionForTab(Some(ProtocolObject::from_ref(&*tab))) };
}

fn present(
    controller: &WKWebExtensionController,
    action: &WKWebExtensionAction,
    context: &WKWebExtensionContext,
) -> bool {
    let extension = unsafe { context.uniqueIdentifier() }.to_string();
    let click = CLICK.take().filter(|click| click.extension == extension);
    let shown = focused(controller)
        .and_then(|window| window.front_tab())
        .and_then(|tab| tab.ivars().load());
    let (Some(web), Some(popover)) = (shown, unsafe { action.popupPopover() }) else {
        return false;
    };
    let content = web.window().and_then(|window| window.contentView());
    let (view, place) = match (click.and_then(|click| click.anchor), content) {
        (Some(anchor), Some(content)) => {
            let y = anchor.origin_y(content.bounds().size.height, content.isFlipped());
            let place = NSRect::new(
                NSPoint::new(anchor.x, y),
                NSSize::new(anchor.width, anchor.height),
            );
            (content, place)
        }
        _ => {
            let page = web.bounds().size;
            let y = if web.isFlipped() {
                0.0
            } else {
                page.height - 1.0
            };
            let place = NSRect::new(NSPoint::new(page.width - 1.0, y), NSSize::new(1.0, 1.0));
            (Retained::into_super(web), place)
        }
    };
    let below = if view.isFlipped() {
        NSRectEdge::MaxY
    } else {
        NSRectEdge::MinY
    };
    let view: &NSView = &view;
    popover.showRelativeToRect_ofView_preferredEdge(place, view, below);
    true
}
