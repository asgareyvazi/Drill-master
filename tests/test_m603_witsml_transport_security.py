"""M603 / M656-M657: the WITSML pilot transport never forwards credentials through a redirect and verifies TLS.

Defect reproduced before the fix: urllib's default opener followed HTTP 301/302/303 from the store as a GET to the
Location and copied the Basic ``Authorization`` header, so a store (or anything answering at its address) could send
the credentials to another origin. All servers here are SYNTHETIC loopback servers; no real store is contacted.
"""
from __future__ import annotations

import http.server
import shutil
import ssl
import subprocess
import threading
import urllib.request

import pytest

from core import witsml_pilot as wp


class _Servers:
    def __init__(self):
        self.seen = []
        self.servers = []

    def start(self, handler_cls):
        srv = http.server.HTTPServer(("127.0.0.1", 0), handler_cls)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.servers.append(srv)
        return srv

    def stop(self):
        for srv in self.servers:
            srv.shutdown()
            srv.server_close()


@pytest.fixture
def servers():
    s = _Servers()
    yield s
    s.stop()


def _sink(servers):
    seen = servers.seen

    class Sink(http.server.BaseHTTPRequestHandler):
        def _record(self):
            seen.append((self.command, self.path, self.headers.get("Authorization")))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"<ok/>")

        do_GET = do_POST = _record

        def log_message(self, *args):
            pass

    return servers.start(Sink)


def _redirector(servers, code, location):
    calls = []

    class Redirect(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            calls.append(self.headers.get("Authorization"))
            self.send_response(code)
            self.send_header("Location", location)
            self.end_headers()

        def log_message(self, *args):
            pass

    return servers.start(Redirect), calls


def _spec(port, **kw):
    base = {"url": f"http://127.0.0.1:{port}/store", "username": "syn", "timeout_s": 5.0, "max_retries": 3,
            "backoff_s": (0.0,)}
    base.update(kw)
    return wp.ConnectionSpec(**base)


@pytest.mark.parametrize("code", [301, 302, 303, 307, 308])
def test_a_redirect_to_another_origin_is_refused_and_the_credentials_never_leave(servers, code):
    sink = _sink(servers)
    red, calls = _redirector(servers, code, f"http://127.0.0.1:{sink.server_port}/steal")
    send = wp.http_transport(_spec(red.server_port), lambda: "Syn-Pw-1")
    with pytest.raises(wp.WitsmlError) as err:
        send(b"<q/>")
    assert err.value.category == wp.TRANSPORT and not err.value.retryable
    assert f"HTTP {code} (redirect)" in str(err.value) and "Syn-Pw-1" not in str(err.value)
    assert servers.seen == []                         # the other origin received nothing at all
    assert len(calls) == 1                            # the original store got exactly one request


@pytest.mark.parametrize("location", ["/other-path", "https://store.invalid/x", "http://127.0.0.1:1/x"])
def test_same_origin_and_upgrade_redirects_are_refused_too(servers, location):
    red, calls = _redirector(servers, 302, location)
    with pytest.raises(wp.WitsmlError, match="redirect"):
        wp.http_transport(_spec(red.server_port), lambda: "pw")(b"<q/>")
    assert len(calls) == 1


def test_fetch_does_not_retry_a_redirect(servers):
    sink = _sink(servers)
    red, calls = _redirector(servers, 302, f"http://127.0.0.1:{sink.server_port}/steal")
    ref = wp.TrajectoryRef(uid_well="W-1", uid_wellbore="WB-1", uid="T-1")
    sleeps = []
    with pytest.raises(wp.WitsmlError) as err:
        wp.fetch(_spec(red.server_port), lambda: "pw", ref, well_id=1, sleep=sleeps.append)
    assert err.value.category == wp.TRANSPORT
    assert len(calls) == 1 and sleeps == [] and servers.seen == []


def test_the_opener_verifies_certificates_and_host_names_and_has_no_redirect_follower():
    opener = wp.build_opener()
    https = [h for h in opener.handlers if isinstance(h, urllib.request.HTTPSHandler)]
    assert len(https) == 1
    ctx = https[0]._context
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname is True
    redirect = [h for h in opener.handlers if isinstance(h, urllib.request.HTTPRedirectHandler)]
    assert len(redirect) == 1 and type(redirect[0]) is not urllib.request.HTTPRedirectHandler


@pytest.mark.skipif(shutil.which("openssl") is None, reason="NOT RUN: openssl CLI not available to make a test cert")
def test_an_untrusted_certificate_is_a_transport_error_not_a_response(servers, tmp_path):
    key, cert = tmp_path / "k.pem", tmp_path / "c.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key), "-out",
                    str(cert), "-days", "1", "-subj", "/CN=127.0.0.1"], check=True, capture_output=True)
    seen = servers.seen

    class Tls(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append(self.headers.get("Authorization"))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), Tls)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(str(cert), str(key))
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    servers.servers.append(srv)
    send = wp.http_transport(_spec(srv.server_port, url=f"https://127.0.0.1:{srv.server_port}/store"), lambda: "pw")
    with pytest.raises(wp.WitsmlError) as err:
        send(b"<q/>")
    assert err.value.category == wp.TRANSPORT
    assert seen == []                                 # no request (and no credential) got past the handshake
