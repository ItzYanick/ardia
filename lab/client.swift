import AppKit
import AuthenticationServices

final class Client: NSObject, NSApplicationDelegate, ASWebAuthenticationPresentationContextProviding {
  let window = NSWindow(contentRect: NSRect(x: 80, y: 420, width: 420, height: 180), styleMask: [.titled], backing: .buffered, defer: false)
  let label = NSTextField(labelWithString: "Signing in…")
  var session: ASWebAuthenticationSession?
  func applicationDidFinishLaunching(_ note: Notification) {
    let args = CommandLine.arguments
    window.title = "Test app"
    label.frame = NSRect(x: 20, y: 70, width: 380, height: 40)
    label.font = .systemFont(ofSize: 15)
    window.contentView?.addSubview(label)
    window.makeKeyAndOrderFront(nil)
    NSApp.activate(ignoringOtherApps: true)
    let started = Date()
    let done: (URL?, Error?) -> Void = { url, error in
      let code = (error as NSError?).map { "\($0.domain) \($0.code)" } ?? "none"
      let text = "url=\(url?.absoluteString ?? "none") error=\(code) after=\(String(format: "%.1f", Date().timeIntervalSince(started)))s"
      print("CLIENT \(text)")
      fflush(stdout)
      DispatchQueue.main.async {
        self.label.stringValue = url != nil ? "Signed in: \(url!.absoluteString)" : "Not signed in (cancelled)"
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) { exit(0) }
      }
    }
    let session = ASWebAuthenticationSession(url: URL(string: args[1])!, callbackURLScheme: "ardialab", completionHandler: done)
    session.presentationContextProvider = self
    session.prefersEphemeralWebBrowserSession = args.contains("private")
    self.session = session
    print("CLIENT start=\(session.start())")
    fflush(stdout)
    if args.contains("cancel") { DispatchQueue.main.asyncAfter(deadline: .now() + 5) { session.cancel(); print("CLIENT asked to cancel"); fflush(stdout) } }
    DispatchQueue.main.asyncAfter(deadline: .now() + 25) { print("CLIENT no answer after 25s"); exit(3) }
  }
  func presentationAnchor(for session: ASWebAuthenticationSession) -> ASPresentationAnchor { window }
}
let app = NSApplication.shared
let client = Client()
app.delegate = client
app.setActivationPolicy(.regular)
app.run()
