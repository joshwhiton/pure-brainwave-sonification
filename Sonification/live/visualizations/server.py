"""The page: the spectrogram with its controls. Sends it every frequency being played. Python's own web server, this computer only."""
import json, queue, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
PAGE = HERE / "spectrogram.html"
# The page may only talk back to this server: no outside scripts, fonts, images or connections.
CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; "
       "img-src blob: data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


class VisualServer:
    def __init__(self, port):
        self.new, self.frame, self.n, self.closed = threading.Condition(), None, 0, False
        self.asked = queue.Queue()  # (command, where to put the answer), carried out by brainwave.py
        me, hosts = self, (f"127.0.0.1:{port}", f"localhost:{port}")

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.headers.get("Host") not in hosts:  # another site posing as this address
                    return self.send_error(403)
                if self.path == "/":
                    body = PAGE.read_bytes()
                    self.head("text/html; charset=utf-8", len(body))
                    self.wfile.write(body)
                elif self.path == "/all":
                    self.head("text/event-stream")
                    try:
                        me.feed(self.wfile)
                    except OSError:
                        pass  # page closed
                else:
                    self.send_error(404)

            def do_POST(self):  # the page may only ask for the controls it shows
                n = self.headers.get("Content-Length", "")
                if (self.headers.get("Host") not in hosts or self.path != "/do" or not n.isdigit() or int(n) > 200
                        or self.headers.get("Origin") not in tuple("http://" + h for h in hosts)):
                    return self.send_error(403)
                try:
                    c = json.loads(self.rfile.read(int(n)))
                    ok = c["do"] in ("bands", "mute", "unmute", "baseline", "artifacts", "volume", "quiet", "resume")
                except (ValueError, KeyError, TypeError):
                    ok = False
                return self.ask(c) if ok else self.send_error(400)

            def ask(self, c):
                answer = queue.Queue()
                me.asked.put((c, answer))
                try:
                    ok, message = answer.get(timeout=3)
                except queue.Empty:
                    ok, message = False, "Brainwave did not answer"
                body = message.encode()
                self.head("text/plain; charset=utf-8", len(body), 200 if ok else 409)
                self.wfile.write(body)

            def head(self, kind, length=None, code=200):
                self.send_response(code)
                self.send_header("Content-Type", kind)
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Security-Policy", CSP)
                if length is not None:
                    self.send_header("Content-Length", str(length))
                self.end_headers()

            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.http.daemon_threads = True
        self.url = f"http://127.0.0.1:{port}/"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def publish(self, frame):
        with self.new:
            self.frame, self.n = frame, self.n + 1
            self.new.notify_all()

    def feed(self, out):
        seen = 0
        while True:
            with self.new:
                self.new.wait_for(lambda: self.n != seen or self.closed, timeout=2)
                frame, seen, closed = self.frame, self.n, self.closed
            out.write(b"event: end\ndata: {}\n\n" if closed else b"data: " + json.dumps(frame).encode() + b"\n\n")
            out.flush()
            if closed:
                return

    def close(self):
        with self.new:
            self.closed = True
            self.new.notify_all()
        self.http.shutdown()
