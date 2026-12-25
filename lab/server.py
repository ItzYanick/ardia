import http.server, sys, time
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        if self.path == "/favicon.ico": self.send_response(404); self.end_headers(); return
        agent = self.headers.get("User-Agent", ""); name = "Chromium" if "Chrome/" in agent else "Safari" if "Safari/" in agent else agent[:40]
        print(f"SERVER {self.path} by {name} cookie={self.headers.get('Cookie') or 'none'}", flush=True)
        go = "<script>setTimeout(()=>{location.href='ardialab://done?code=42'},3500)</script>" if self.path.startswith("/ok") else ""
        body = f"<title>Example sign-in</title><body style='font:24px -apple-system;margin:50px;background:#eef4ff'><h2>Sign in to Example</h2><p>{'Approving…' if go else 'Waiting for you…'}</p>{go}".encode()
        self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Set-Cookie", "seen=yes; Path=/; Max-Age=3600"); self.end_headers(); self.wfile.write(body)
http.server.ThreadingHTTPServer(("127.0.0.1", 8799), H).serve_forever()
