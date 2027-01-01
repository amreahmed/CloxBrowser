"""Verify Clox's HTTP and TLS broker against local servers with temporary certificates."""

from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import re
import shutil
import ssl
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread


ROOT = Path(__file__).resolve().parents[1]


def make_certificates(directory: Path):
    def openssl(*args):
        subprocess.run(["openssl", *args], cwd=directory, check=True, timeout=10)

    key = ["-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-noenc"]
    openssl("req", "-x509", *key, "-days", "1", "-subj", "/CN=Clox test CA",
            "-keyout", "root.key", "-out", "root.pem",
            "-addext", "basicConstraints=critical,CA:TRUE",
            "-addext", "keyUsage=critical,keyCertSign")
    for name, san in [("good", "IP:127.0.0.1"), ("wrong", "DNS:example.org"), ("unknown", "IP:127.0.0.1")]:
        openssl("req", "-new", *key, "-subj", f"/CN={name}",
                "-keyout", f"{name}.key", "-out", f"{name}.csr")
        (directory / "leaf.conf").write_text(
            "basicConstraints=critical,CA:FALSE\n"
            "keyUsage=critical,digitalSignature\n"
            "extendedKeyUsage=serverAuth\n"
            f"subjectAltName={san}\n"
        )
        issuer = ["-key", f"{name}.key"] if name == "unknown" else ["-CA", "root.pem", "-CAkey", "root.key"]
        openssl("x509", "-req", "-in", f"{name}.csr", "-out", f"{name}.pem", "-days", "1",
                "-extfile", "leaf.conf", *issuer)


class Page(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.requests.append(self.path)
        body = b"<p>hello</p>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def run(directory: Path):
    # Only the test process trusts this CA. Build a disposable test target
    # from the application's pinned packages, with the ephemeral ports fixed.
    make_certificates(directory)
    package = directory / "clox_net"
    shutil.copytree(ROOT / "clox_net", package)
    shutil.copytree(ROOT / "clox_core", directory / "clox_core")
    shutil.copy(ROOT / "package.lock", directory)
    workspace = (ROOT / "workspace.blood").read_text()
    (directory / "workspace.blood").write_text(
        re.sub(r"members: \[[^\]]*\]", 'members: ["clox_core", "clox_net"]', workspace, count=1)
    )
    manifest = package / "package.blood"
    manifest.write_text(manifest.read_text().replace(
        "deps: [", 'deps: [\n        Dep { name: "tls.awslc", source: .Blood, caps: [.Fs, .Random], allow_ffi: true }'
    ))
    with ExitStack() as stack:
        servers = {}
        for name in ["good", "unknown", "wrong"]:
            server = stack.enter_context(HTTPServer(("127.0.0.1", 0), Page))
            server.requests = []
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(directory / f"{name}.pem", directory / f"{name}.key")
            server.socket = context.wrap_socket(server.socket, server_side=True)
            Thread(target=server.serve_forever, daemon=True).start()
            stack.callback(server.shutdown)
            servers[name] = server
        roots = json.dumps((directory / "root.pem").read_text())
        (package / "transport_tests.blood").write_text(f"""
namespace clox_net

test "local certificate chains and host names" {{
    provide {{ tls.awslc.Sys, tls.awslc.Live, std.sys.TlsRoots.Test, std.sys.Dns.Live,
              std.sys.Net.Live, std.sys.Poll.Live, std.sys.Clock.Live, std.sys.Random.Live }} {{
        std.sys.TlsRoots.Test.set_pem(b{roots})
        assert fetch("https://127.0.0.1:{servers['good'].server_port}/")?.source == "<p>hello</p>"
        assert (try fetch("https://127.0.0.1:{servers['unknown'].server_port}/")) is .Err(.Tls)
        assert (try fetch("https://127.0.0.1:{servers['wrong'].server_port}/")) is .Err(.Tls)
    }}
}}
""")
        subprocess.run(["blood", "--frozen", "test", "clox_net", "--engine", "native",
                        "-k", "local certificate chains"], cwd=directory, check=True, timeout=180)
        assert servers["good"].requests == ["/"]
        assert not servers["unknown"].requests and not servers["wrong"].requests


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        run(Path(temp))
    print("TLS passed for the trusted host and rejected the wrong host and unknown issuer")
