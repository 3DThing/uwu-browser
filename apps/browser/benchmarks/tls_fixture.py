"""Synthetic TLS 1.2 fixture; no trust exceptions or external connections."""
import http.server
from pathlib import Path
import ssl
import subprocess
import threading
from urllib.parse import parse_qs, urlsplit

PHASES = ("a-first", "a-repeat", "b-first", "b-repeat", "a-final")


def certificates(root):
    root = Path(root)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)

    def openssl(*args):
        subprocess.run(["openssl", *args], cwd=root, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

    openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
            "-subj", "/CN=UwU E0 synthetic CA", "-keyout", "ca.key", "-out", "ca.pem",
            "-addext", "basicConstraints=critical,CA:TRUE",
            "-addext", "keyUsage=critical,keyCertSign,cRLSign")
    for serial, (name, ip) in enumerate((("valid", "127.0.0.1"), ("invalid", "127.0.0.2")), 1):
        openssl("req", "-new", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=UwU E0 fixture",
                "-keyout", name + ".key", "-out", name + ".csr")
        (root / "leaf.ext").write_text("basicConstraints=critical,CA:FALSE\n"
                                       "keyUsage=critical,digitalSignature,keyEncipherment\n"
                                       "extendedKeyUsage=serverAuth\nsubjectAltName=IP:" + ip + "\n")
        openssl("x509", "-req", "-in", name + ".csr", "-CA", "ca.pem", "-CAkey", "ca.key",
                "-set_serial", str(serial), "-days", "1", "-extfile", "leaf.ext", "-out", name + ".pem")
    (root / "ca.key").unlink()


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        parts = urlsplit(self.path)
        query = parse_qs(parts.query, keep_blank_values=True)
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            return self.send_error(404)
        if self.server.invalid:
            if self.path != "/tls-invalid.html":
                return self.send_error(404)
            self.server.invalid_request.set()
        elif (parts.path != "/tls.html" or set(query) != {"phase"} or
              len(query["phase"]) != 1 or query["phase"][0] not in PHASES):
            return self.send_error(404)
        else:
            self.server.events.put(dict(phase=query["phase"][0], version=self.connection.version(),
                                        reused=self.connection.session_reused))
        body = b"<!doctype html><title>TLS fixture</title><p>TLS fixture</p>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, root, port, events, invalid=False):
        self.invalid = invalid
        self.events = events
        self.invalid_request = threading.Event()
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.minimum_version = self.context.maximum_version = ssl.TLSVersion.TLSv1_2
        name = "invalid" if invalid else "valid"
        self.context.load_cert_chain(str(Path(root) / (name + ".pem")), str(Path(root) / (name + ".key")))
        super().__init__(("127.0.0.1", port), Handler)

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(4)
        try:
            return self.context.wrap_socket(connection, server_side=True), address
        except OSError:
            connection.close()
            raise

    def shutdown_request(self, connection):
        # Clean TLS shutdown preserves sessions in OpenSSL's cache.
        try:
            raw = connection.unwrap()
        except OSError:
            connection.close()
        else:
            raw.close()
