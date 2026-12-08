#!/usr/bin/env python3
"""M568: SYNTHETIC WITSML 1.4.1.1 store (WMLS_GetFromStore for one trajectory) for tests and demos. Loopback only.

Serves SYNTHETIC stations (no real well data) in pages of ``page_size``: result code 2 while stations remain, then 1.
``mdMn`` is honoured inclusively, so the boundary station is re-sent and the client must deduplicate it. Basic auth
is checked against the configured user/password. Faults for safety tests:

    fail_first      answer HTTP 503 to the first N requests
    delay_s         sleep before answering (timeout tests)
    wrong_uid       return another uidWell
    doctype         prepend a DOCTYPE with an entity to XMLout
    stall           always answer result 2 with the same page (no progress)
    mixed_units     the second page uses ft
    error_code      answer this negative WITSML result code
    azi_ref         the aziRef text (default "grid north")
    version         the data version attribute (default 1.4.1.1)

Adversarial modes (M663):

    utf16_entity    the whole SOAP response in UTF-16 with a DOCTYPE whose internal entity rewrites a station value
    foreign_station the second station of each page is moved to a foreign namespace
    deep_nesting    XMLout carries an element nested this many levels deep
    bad_incl        the station at this index reports an inclination of 200 deg
    error_on_page   answer WITSML error -999 on this (1-based) page, after earlier pages succeeded

Usage (demo)::

    PYTHONPATH=. python tools/witsml/mock_store.py --port 8765      # http://127.0.0.1:8765/store, user syn / syn
"""
# FROZEN: out of scope (side-tool) - see PRODUCT_SCOPE.md. Do not extend. Removal requires owner approval.
from __future__ import annotations

import argparse
import base64
import re
import sys
import threading
import time
import xml.etree.ElementTree as ET
from html import unescape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from core import witsml_pilot as wp  # noqa: E402

UIDS = {"uid_well": "SYN-W-001", "uid_wellbore": "SYN-WB-001", "uid": "SYN-T-001"}


def synthetic_stations(n: int = 25, step_m: float = 30.0) -> List[Dict[str, float]]:
    """A SYNTHETIC build section: vertical to 300 m, then 3 deg / 30 m build on azimuth 45 deg."""
    out = []
    for i in range(n):
        md = i * step_m
        inc = 0.0 if md <= 300.0 else min(60.0, 3.0 * (md - 300.0) / 30.0)
        out.append({"md": md, "incl": inc, "azi": 45.0 if inc else 0.0})
    return out


class MockStore:
    def __init__(self, *, user: str = "syn", password: str = "syn", page_size: int = 10,
                 stations: Optional[List[Dict[str, Any]]] = None, **faults: Any):
        self.user, self.password, self.page_size = user, password, page_size
        self.stations = stations if stations is not None else synthetic_stations()
        self.faults = faults
        self.requests: List[Dict[str, Any]] = []
        self._server: Optional[ThreadingHTTPServer] = None

    # ---- request decoding (independent of the client's parser) ---------------------------------------------------
    @staticmethod
    def decode(body: bytes) -> Dict[str, Any]:
        text = body.decode("utf-8")
        m = re.search(r"<QueryIn>(.*)</QueryIn>", text, re.S)
        query = ET.fromstring(unescape(m.group(1))) if m else None
        out: Dict[str, Any] = {"ok": query is not None}
        if query is not None:
            t = query.find(f"{{{wp.NS}}}trajectory")
            out.update(uid_well=t.get("uidWell"), uid_wellbore=t.get("uidWellbore"), uid=t.get("uid"))
            mn = t.find(f"{{{wp.NS}}}mdMn")
            out["md_min"] = float(mn.text) if mn is not None and mn.text else None
        return out

    def respond(self, headers, body: bytes):
        n = len(self.requests)
        auth = headers.get("Authorization", "")
        expected = "Basic " + base64.b64encode(f"{self.user}:{self.password}".encode()).decode()
        req = self.decode(body)
        self.requests.append({"md_min": req.get("md_min"), "auth_ok": auth == expected,
                              "soap_action": headers.get("SOAPAction")})
        if self.faults.get("delay_s"):
            time.sleep(float(self.faults["delay_s"]))
        if auth != expected:
            return 401, b"unauthorised"
        if n < int(self.faults.get("fail_first", 0)):
            return 503, b"busy"
        if self.faults.get("error_on_page") and n + 1 >= int(self.faults["error_on_page"]):
            return 200, wp.mock_soap_response(-999, "", "SYNTHETIC failure in the middle of a paged read")
        if self.faults.get("error_code"):
            return 200, wp.mock_soap_response(int(self.faults["error_code"]), "", "SYNTHETIC store error")
        ref = {k: req[k] for k in ("uid_well", "uid_wellbore", "uid")}
        if (ref["uid_well"], ref["uid_wellbore"], ref["uid"]) != tuple(UIDS.values()):
            return 200, wp.mock_soap_response(1, f'<trajectorys xmlns="{wp.NS}" version="1.4.1.1"/>')
        md_min = req.get("md_min")
        remaining = [s for s in self.stations if md_min is None or s["md"] >= md_min]
        if self.faults.get("stall"):
            remaining = self.stations
        page = [dict(s) for s in remaining[: self.page_size]]
        if self.faults.get("bad_incl") is not None:
            bad = self.stations[int(self.faults["bad_incl"])]["md"]
            for s in page:
                if s["md"] == bad:
                    s["incl"] = 200.0
        more = len(remaining) > self.page_size or bool(self.faults.get("stall"))
        if self.faults.get("mixed_units") and md_min is not None:
            for s in page:
                s["md_uom"] = "ft"
        out_ref = dict(UIDS)
        if self.faults.get("wrong_uid"):
            out_ref["uid_well"] = "SYN-W-OTHER"
        xml = wp.mock_trajectory_xml(out_ref, page, azi_ref=self.faults.get("azi_ref", "grid north"),
                                     version=self.faults.get("version", wp.DATA_VERSION))
        if self.faults.get("doctype"):
            xml = '<!DOCTYPE t [<!ENTITY a "aaaaaaaaaa">]>' + xml
        if self.faults.get("foreign_station"):
            parts = xml.split("<trajectoryStation", 2)
            if len(parts) == 3:
                tail = parts[2].replace("</trajectoryStation>", "</x:trajectoryStation>", 1)
                xml = (parts[0] + "<trajectoryStation" + parts[1] + '<x:trajectoryStation xmlns:x="urn:syn-foreign"'
                       + tail)
        if self.faults.get("deep_nesting"):
            depth = int(self.faults["deep_nesting"])
            xml = xml.replace("</trajectory>", "<n>" * depth + "</n>" * depth + "</trajectory>", 1)
        if self.faults.get("utf16_entity"):
            soap = wp.mock_soap_response(2 if more else 1, xml).decode("utf-8")
            soap = soap.replace("&gt;0.0&lt;/incl&gt;", "&gt;&evil;&lt;/incl&gt;", 1)
            body = soap.split("?>", 1)[1] if soap.startswith("<?xml") else soap
            doc = '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE e [<!ENTITY evil "77.0">]>' + body
            return 200, doc.encode("utf-16")
        return 200, wp.mock_soap_response(2 if more else 1, xml)

    # ---- server ----------------------------------------------------------------------------------------------------
    def start(self, port: int = 0) -> str:
        store = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                length = int(self.headers.get("Content-Length") or 0)
                status, payload = store.respond(self.headers, self.rfile.read(length))
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "text/xml; charset=utf-8")
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                except (BrokenPipeError, ConnectionResetError):
                    pass  # silent-ok: the client timed out and closed the socket (timeout tests)

            def log_message(self, *args):  # keep test output clean; nothing secret is logged either way
                return

        self._server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{self._server.server_address[1]}/store"

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    store = MockStore()
    url = store.start(args.port)
    print(f"SYNTHETIC WITSML store at {url} (user syn / password syn); uids {UIDS}; Ctrl+C to stop")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        store.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
