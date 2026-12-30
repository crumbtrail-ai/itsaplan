"""Stand-in for the outside services this instance talks to, so that a test instance never reaches the real ones.

Answers over HTTPS for every host named in OUTSIDE_HOSTS, with a certificate signed by an authority made at first start
and shared with the app through the "outside-ca" volume. GET /_seen lists what was received (plain HTTP, port 8080).
"""
import hashlib, json, os, ssl, subprocess, threading, time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import routes

CA = "/ca"
HOSTS = [h.strip() for h in os.environ["OUTSIDE_HOSTS"].split(",") if h.strip()]
seen = deque(maxlen=2000)


def sh(*args):
    subprocess.run(args, check=True, capture_output=True)


def certificate():
    os.makedirs(CA, exist_ok=True)
    if not os.path.exists(f"{CA}/ca.pem"):
        sh("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "3650", "-keyout", "/keys/ca.key",
           "-out", f"{CA}/ca.tmp", "-subj", "/CN=Outside stand-in", "-addext", "basicConstraints=critical,CA:TRUE",
           "-addext", "keyUsage=critical,keyCertSign,cRLSign")
        os.chmod(f"{CA}/ca.tmp", 0o644)
        os.rename(f"{CA}/ca.tmp", f"{CA}/ca.pem")
    with open("/tmp/san", "w") as f:
        f.write("subjectAltName=" + ",".join("DNS:" + h for h in HOSTS) + "\nextendedKeyUsage=serverAuth\n")
    sh("openssl", "req", "-new", "-newkey", "rsa:2048", "-nodes", "-keyout", "/tmp/s.key", "-out", "/tmp/s.csr", "-subj", "/CN=outside")
    sh("openssl", "x509", "-req", "-in", "/tmp/s.csr", "-CA", f"{CA}/ca.pem", "-CAkey", "/keys/ca.key", "-CAcreateserial",
       "-CAserial", "/tmp/ca.srl", "-days", "800", "-out", "/tmp/s.pem", "-extfile", "/tmp/san")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def answer(self):
        size = int(self.headers.get("content-length") or 0)
        raw = self.rfile.read(size) if size else b""
        if self.headers.get("transfer-encoding", "").lower() == "chunked":
            while (n := int(self.rfile.readline().split(b";")[0], 16)):
                raw += self.rfile.read(n)
                self.rfile.readline()
            self.rfile.readline()
        host = (self.headers.get("host") or "").split(":")[0]
        at = urlsplit(self.path)
        if at.path == "/_seen":
            return self.send(200, "application/json", json.dumps(list(seen), ensure_ascii=False).encode())
        if at.path == "/_health":
            return self.send(200, "text/plain", b"ok")
        ask = routes.Ask(self.command, host, at.path, parse_qs(at.query, keep_blank_values=True), dict(self.headers), raw)
        seen.append({"at": time.strftime("%FT%TZ", time.gmtime()), "method": self.command, "host": host, "path": self.path,
                     "body": raw[:1500].decode("utf-8", "replace")})
        try:
            status, kind, body = routes.answer(ask)
        except Exception as e:
            status, kind, body = 500, "application/json", json.dumps({"error": repr(e)}).encode()
        self.send(status, kind, body)

    def send(self, status, kind, body):
        self.send_response(status)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = answer


if __name__ == "__main__":
    certificate()
    tls = ThreadingHTTPServer(("0.0.0.0", 443), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain("/tmp/s.pem", "/tmp/s.key")
    context.set_alpn_protocols(["http/1.1"])
    tls.socket = context.wrap_socket(tls.socket, server_side=True, do_handshake_on_connect=False)
    threading.Thread(target=tls.serve_forever, daemon=True).start()
    print("outside stand-in answers for", ", ".join(HOSTS), flush=True)
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
