"""M566-M570: read-only WITSML 1.4.1.1 trajectory pilot: fetch, preview with review, import as a survey revision.

PILOT. The client reads one ``trajectory`` (with its ``trajectoryStation`` children) through ``WMLS_GetFromStore``
of the WITSML 1.4.1.1 Store API (SOAP 1.1, data namespace ``http://www.witsml.org/schemas/1series``). It never calls
AddToStore, UpdateInStore or DeleteFromStore. It is not a real-time or streaming feed (no ETP, no subscription, no
polling); each preview is one user-started read. It is not a certified WITSML client. ``core.witsml_import`` (the
older file placeholder) is unchanged.

Import safety:

* transport: HTTPS only. Plain HTTP is accepted only for a loopback host, which the synthetic mock server uses.
  User information in the URL is refused. The timeout is user-declared and bounded.
* auth: HTTP Basic over that transport. The password comes from a callable at request time and is never stored in
  the preview, the revision, ``source_ref``, logs or error text. 401/403 is an AUTH error and is not retried.
* redirects (M603 / M656): **every HTTP 3xx is refused** and not retried. urllib's default handler follows
  301/302/303 as a GET to any Location and copies the ``Authorization`` header, which sent the Basic credentials to
  another origin (reproduced against loopback servers before this fix). The store URL must be the final endpoint.
* TLS (M657): an explicit ``ssl.create_default_context()``: certificate-chain and host-name verification on, never
  disabled. Proxies come from the environment (urllib default); HTTPS through a proxy is tunnelled (CONNECT).
* retry: a timeout, a connection error or HTTP 5xx is retried at most ``max_retries`` times with a stated backoff.
  Auth, other 4xx, a WITSML error code (< 0) and schema problems are not retried.
* pagination: return code 2 / 1002 (partial success: growing-object nodes not returned) re-queries from the last
  MD received (``mdMn``). A page with no deeper station is refused (no progress). The page count is bounded.
* dedup: a station repeated with the same MD and angles is kept once (counted). The same MD with different values
  is refused.
* schema: DOCTYPE / ENTITY declarations are refused (no entity expansion) in any encoding: an expat pass runs
  before the tree is built (M658: a UTF-16 document slipped past the byte pattern and an internal entity changed a
  station value); element nesting is bounded (``MAX_XML_DEPTH``); the response size is bounded; the data
  namespace and ``version="1.4.1.1"`` are required, and a data element (``trajectoryStation``, ``md``, ...) in another
  or no namespace is refused, never skipped (M658: such a station was silently dropped); there must be exactly one
  trajectory, and each station needs ``md``, ``incl`` and ``azi`` with ``uom``.
* integrity (M662): negative MD or inclination outside 0-180 deg is refused before review; an azimuth outside
  0-360 is a preview warning (normalised by the survey import).
* SSRF (M659): IP-literal hosts that are link-local (e.g. cloud metadata), unspecified, multicast or reserved are
  refused; private addresses stay allowed for on-premises stores.
* DNS rebinding (O-1, fixed after M700): a host name is resolved ONCE when the transport is built
  (``resolve_and_pin``). If ANY address it resolves to is link-local, unspecified, multicast or reserved (IPv4-mapped
  IPv6 included), the name is refused. Every request of that fetch then connects to the pinned address, and TLS still
  verifies the certificate against the host NAME. A second DNS answer can therefore not move the session (with its
  credentials) to another address between pages. Environment proxies are not used, because they would bypass the
  pin.
* replay (M661): an import whose payload SHA-256 is already a ``witsml`` revision of the well is refused (nothing
  written); a failed or partial read never reaches the database (the preview is built only after the last page).
* units: MD in ``m`` or ``ft`` (one unit per trajectory, passed to the survey revision as the declared source
  unit; 1 ft = 0.3048 m exactly, done by ``core.survey_revisions``). Angles in ``dega``, or ``rad`` converted
  exactly. Anything else is refused.
* wrong well: the returned ``uidWell`` / ``uidWellbore`` / ``uid`` must equal the request. A preview is bound to
  the DrillMaster well it was started for and cannot be imported into another well. The WITSML ``aziRef`` must
  equal the user's declared azimuth reference: no conversion, no inference. The depth datum is declared by the
  user and never inferred (P10).

The import is a new immutable survey revision with ``source_type = "witsml"`` and ``source_ref`` = host, uids and
the payload SHA-256 (no credentials).
"""
# FROZEN: out of scope (side-tool) - see PRODUCT_SCOPE.md. Do not extend. Removal requires owner approval.
from __future__ import annotations

import base64
import hashlib
import ipaddress
import math
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence
from urllib.parse import urlsplit
from xml.sax.saxutils import escape

PILOT_VERSION = "M567 WITSML 1.4.1.1 read-only trajectory pilot v1"
LABEL = ("PILOT - read-only WITSML 1.4.1.1 trajectory import with review; not real-time, not a certified WITSML "
         "client, not field-accepted")
NS = "http://www.witsml.org/schemas/1series"
SOAP_NS = "http://schemas.xmlsoap.org/soap/envelope/"
STORE_NS = "http://www.witsml.org/wsdl/120"
SOAP_ACTION = "http://www.witsml.org/action/120/Store.WMLS_GetFromStore"
DATA_VERSION = "1.4.1.1"
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
MAX_XML_DEPTH = 64          # M658: element nesting bound (a 1.4.1.1 trajectory response needs about 8)
MAX_PAGES = 50
MAX_TIMEOUT_S = 120.0
COMPLETE, PARTIAL = (1, 1001), (2, 1002)
MD_UNITS = ("m", "ft")
ANGLE_UNITS = {"dega": 1.0, "rad": 180.0 / math.pi}
AZI_REF = {"true north": "true", "grid north": "grid", "magnetic north": "magnetic"}
DUP_TOL = 1e-9

AUTH, TIMEOUT, TRANSPORT, SERVER, SCHEMA, UNITS, WRONG_WELL, PAGINATION, CONFIG, REVIEW = (
    "AUTH", "TIMEOUT", "TRANSPORT", "SERVER", "SCHEMA", "UNITS", "WRONG_WELL", "PAGINATION", "CONFIG", "REVIEW")
INTEGRITY, REPLAY = "INTEGRITY", "REPLAY"
#: M658: 1.4.1.1 element names this client reads; one of them in another (or no) namespace is refused, never skipped
DATA_ELEMENTS = frozenset({"trajectorys", "trajectory", "trajectoryStation", "md", "incl", "azi", "aziRef",
                           "nameWell", "nameWellbore", "name", "mdMn", "mdMx"})
RETRYABLE = (TIMEOUT, TRANSPORT)


class WitsmlError(Exception):
    def __init__(self, category: str, message: str, *, retryable: bool = False):
        super().__init__(f"{category}: {message}")
        self.category = category
        self.retryable = retryable


@dataclass(frozen=True)
class ConnectionSpec:
    url: str
    username: str
    timeout_s: float = 30.0
    max_retries: int = 2
    backoff_s: Sequence[float] = (1.0, 2.0)

    def host(self) -> str:
        return urlsplit(self.url).hostname or ""


@dataclass
class TrajectoryRef:
    uid_well: str
    uid_wellbore: str
    uid: str


@dataclass
class PilotPreview:
    well_id: int
    ref: TrajectoryRef
    host: str
    header: Dict[str, str] = field(default_factory=dict)
    rows: List[Dict[str, float]] = field(default_factory=list)          # md in source unit, angles in degrees
    md_unit: str = ""
    pages: int = 0
    retries: int = 0
    duplicates_dropped: int = 0
    warnings: List[str] = field(default_factory=list)
    payload_sha256: str = ""
    version: str = PILOT_VERSION

    def source_ref(self) -> str:
        return (f"witsml://{self.host}|well={self.ref.uid_well}|wellbore={self.ref.uid_wellbore}|"
                f"trajectory={self.ref.uid}|sha256={self.payload_sha256}")


def _ip_literal(host: str):
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        return None  # silent-ok: a host name, not an IP literal (names are not resolved here; see M659)


def _refused_address(address) -> bool:
    """True for an address class that is never a store: link-local (cloud metadata), unspecified, multicast or
    reserved. An IPv4-mapped IPv6 address is judged by the IPv4 address it carries."""
    mapped = getattr(address, "ipv4_mapped", None)
    if mapped is not None:
        address = mapped
    if address.is_loopback:
        return False
    return address.is_link_local or address.is_unspecified or address.is_multicast or address.is_reserved


def resolve_and_pin(host: str, port: int, resolver=None) -> str:
    """O-1: resolve ``host`` once and return the address every request of this transport connects to.

    Every resolved address is checked, not only the first: a name with one acceptable and one refused address is
    refused as a whole. ``resolver`` is ``socket.getaddrinfo`` (injectable for tests)."""
    import socket

    literal = _ip_literal(host)
    if literal is not None:
        if _refused_address(literal):
            raise WitsmlError(CONFIG, f"the address {host} (link-local, unspecified, multicast or reserved) is refused")
        return str(literal)
    try:
        infos = (resolver or socket.getaddrinfo)(host, port, 0, socket.SOCK_STREAM)
    except OSError as exc:
        raise WitsmlError(TRANSPORT, f"the store host name could not be resolved ({type(exc).__name__})",
                          retryable=True) from None
    addresses = []
    for info in infos:
        text = info[4][0].split("%", 1)[0]        # drop an IPv6 zone id
        address = ipaddress.ip_address(text)
        if _refused_address(address):
            raise WitsmlError(CONFIG, f"the store host {host} resolves to {text} (link-local, unspecified, multicast "
                                      "or reserved); the store URL is refused")
        if text not in addresses:
            addresses.append(text)
    if not addresses:
        raise WitsmlError(TRANSPORT, f"the store host {host} resolved to no address", retryable=True)
    return addresses[0]


def _loopback(host: str) -> bool:
    if host == "localhost":
        return True
    literal = _ip_literal(host)
    return literal is not None and literal.is_loopback       # a host name that is not "localhost" -> https required


def validate_spec(spec: ConnectionSpec) -> None:
    parts = urlsplit(spec.url or "")
    if parts.username is not None or parts.password is not None or "@" in (parts.netloc or ""):
        raise WitsmlError(CONFIG, "credentials in the URL are refused; enter the user name and password separately")
    literal = _ip_literal(parts.hostname or "")
    if literal is not None and not literal.is_loopback and (
            literal.is_link_local or literal.is_unspecified or literal.is_multicast or literal.is_reserved):
        raise WitsmlError(CONFIG, f"the address {parts.hostname} (link-local, unspecified, multicast or reserved) is "
                                  "refused as a store URL")
    if parts.scheme == "https" and parts.hostname:
        pass
    elif parts.scheme == "http" and parts.hostname and _loopback(parts.hostname):
        pass
    else:
        raise WitsmlError(CONFIG, "the store URL must be https:// (plain http only for a loopback test server)")
    if not spec.username:
        raise WitsmlError(CONFIG, "a user name is required")
    if not (0 < float(spec.timeout_s) <= MAX_TIMEOUT_S):
        raise WitsmlError(CONFIG, f"the timeout must be between 0 and {MAX_TIMEOUT_S:g} s")
    if not (0 <= int(spec.max_retries) <= 5):
        raise WitsmlError(CONFIG, "retries must be between 0 and 5")


def _uid(value: str, name: str) -> str:
    text = str(value or "").strip()
    if not text or len(text) > 64 or not re.fullmatch(r"[A-Za-z0-9._:\-]+", text):
        raise WitsmlError(CONFIG, f"{name} must be 1-64 characters of letters, digits, . _ : -")
    return text


def build_query(ref: TrajectoryRef, md_min: Optional[float] = None, md_uom: str = "") -> str:
    md_filter = (f'<mdMn uom="{escape(md_uom)}">{md_min!r}</mdMn>' if md_min is not None else "")
    return (f'<trajectorys xmlns="{NS}" version="{DATA_VERSION}">'
            f'<trajectory uidWell="{escape(ref.uid_well)}" uidWellbore="{escape(ref.uid_wellbore)}" '
            f'uid="{escape(ref.uid)}"><nameWell/><nameWellbore/><name/>{md_filter}<aziRef/>'
            '<trajectoryStation uid=""><md uom=""/><incl uom=""/><azi uom=""/></trajectoryStation>'
            '</trajectory></trajectorys>')


def soap_request(query: str) -> bytes:
    return (f'<?xml version="1.0" encoding="utf-8"?><soap:Envelope xmlns:soap="{SOAP_NS}"><soap:Body>'
            f'<WMLS_GetFromStore xmlns="{STORE_NS}"><WMLtypeIn>trajectory</WMLtypeIn>'
            f'<QueryIn>{escape(query)}</QueryIn><OptionsIn>returnElements=requested</OptionsIn>'
            '<CapabilitiesIn></CapabilitiesIn></WMLS_GetFromStore></soap:Body></soap:Envelope>').encode("utf-8")


def _prescan(raw: bytes, what: str) -> None:
    """M658: expat pass before the tree is built: refuses DOCTYPE / ENTITY in ANY encoding and bounds the depth."""
    from xml.parsers import expat

    parser = expat.ParserCreate()
    depth = [0]

    def doctype(*_args):
        raise WitsmlError(SCHEMA, f"{what} contains a DOCTYPE / ENTITY declaration (refused)")

    def start(*_args):
        depth[0] += 1
        if depth[0] > MAX_XML_DEPTH:
            raise WitsmlError(SCHEMA, f"{what} nests elements deeper than {MAX_XML_DEPTH} levels (refused)")

    def end(*_args):
        depth[0] -= 1

    parser.StartDoctypeDeclHandler = doctype
    parser.EntityDeclHandler = doctype
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    try:
        parser.Parse(raw, True)
    except expat.ExpatError as exc:
        raise WitsmlError(SCHEMA, f"{what} is not well-formed XML ({exc})") from exc


def _safe_xml(text: Any, what: str) -> ET.Element:
    raw = text.encode("utf-8") if isinstance(text, str) else bytes(text or b"")
    if len(raw) > MAX_RESPONSE_BYTES:
        raise WitsmlError(SCHEMA, f"{what} exceeds {MAX_RESPONSE_BYTES} bytes")
    if re.search(rb"<!\s*(DOCTYPE|ENTITY)", raw, re.IGNORECASE):
        raise WitsmlError(SCHEMA, f"{what} contains a DOCTYPE / ENTITY declaration (refused)")
    _prescan(raw, what)
    try:
        return ET.fromstring(raw)
    except ET.ParseError as exc:
        raise WitsmlError(SCHEMA, f"{what} is not well-formed XML ({exc})") from exc


def parse_soap(body: Any) -> Dict[str, Any]:
    root = _safe_xml(body, "the SOAP response")
    resp = root.find(f".//{{{STORE_NS}}}WMLS_GetFromStoreResponse")
    if resp is None:
        resp = next((el for el in root.iter() if el.tag.endswith("WMLS_GetFromStoreResponse")), None)
    if resp is None:
        raise WitsmlError(SCHEMA, "no WMLS_GetFromStoreResponse in the SOAP body")

    def child(name: str) -> Optional[str]:
        el = next((c for c in resp if c.tag.rsplit("}", 1)[-1] == name), None)
        return None if el is None else (el.text or "")

    result = child("Result")
    try:
        code = int(str(result).strip())
    except (TypeError, ValueError) as exc:
        raise WitsmlError(SCHEMA, f"the WITSML result code {result!r} is not an integer") from exc
    return {"result": code, "xml_out": child("XMLout") or "", "message": (child("SuppMsgOut") or "")[:300]}


def _num(el: Optional[ET.Element], what: str) -> float:
    if el is None or el.text is None:
        raise WitsmlError(SCHEMA, f"{what} is missing")
    try:
        value = float(el.text.strip())
    except ValueError as exc:
        raise WitsmlError(SCHEMA, f"{what} {el.text.strip()!r} is not a number") from exc
    if not math.isfinite(value):
        raise WitsmlError(SCHEMA, f"{what} is not finite")
    return value


def parse_trajectory(xml_out: str, ref: TrajectoryRef) -> Dict[str, Any]:
    root = _safe_xml(xml_out, "XMLout")
    for el in root.iter():
        namespace, _sep, local = el.tag[1:].partition("}") if el.tag.startswith("{") else ("", "", el.tag)
        if local in DATA_ELEMENTS and namespace != NS:
            raise WitsmlError(SCHEMA, f"element {local!r} in namespace {namespace or 'none'!r}, not the 1.4.1.1 data "
                                      "namespace (refused, not skipped)")
    if root.tag != f"{{{NS}}}trajectorys":
        raise WitsmlError(SCHEMA, f"the root element is {root.tag!r}, not the 1.4.1.1 'trajectorys'")
    if root.get("version") != DATA_VERSION:
        raise WitsmlError(SCHEMA, f"data schema version {root.get('version')!r} is not {DATA_VERSION}")
    trajs = root.findall(f"{{{NS}}}trajectory")
    if len(trajs) != 1:
        raise WitsmlError(SCHEMA, f"{len(trajs)} trajectories returned; exactly one was requested")
    t = trajs[0]
    got = (t.get("uidWell"), t.get("uidWellbore"), t.get("uid"))
    if got != (ref.uid_well, ref.uid_wellbore, ref.uid):
        raise WitsmlError(WRONG_WELL, f"the store returned well/wellbore/trajectory {got}, not the requested "
                                      f"{(ref.uid_well, ref.uid_wellbore, ref.uid)}")

    def text(name: str) -> str:
        el = t.find(f"{{{NS}}}{name}")
        return (el.text or "").strip() if el is not None else ""

    stations = []
    for i, st in enumerate(t.findall(f"{{{NS}}}trajectoryStation"), 1):
        out: Dict[str, Any] = {"uid": st.get("uid") or ""}
        for key in ("md", "incl", "azi"):
            el = st.find(f"{{{NS}}}{key}")
            out[key] = _num(el, f"station {i} {key}")
            out[key + "_uom"] = (el.get("uom") or "").strip()
            if not out[key + "_uom"]:
                raise WitsmlError(SCHEMA, f"station {i} {key} has no uom")
        stations.append(out)
    return {"header": {"nameWell": text("nameWell"), "nameWellbore": text("nameWellbore"), "name": text("name"),
                       "aziRef": text("aziRef")}, "stations": stations}


def build_opener(pinned_address: Optional[str] = None):
    """M603 / M656-M657: an opener that never follows a redirect and verifies TLS (chain and host name).

    With ``pinned_address`` (O-1) every connection goes to that address, TLS is still verified against the URL host
    name, and environment proxies are not used."""
    import http.client
    import socket
    import ssl
    import urllib.request

    class _RefuseRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None        # urllib then raises HTTPError(3xx); http_transport reports it as a refused redirect

    context = ssl.create_default_context()
    if context.verify_mode != ssl.CERT_REQUIRED or not context.check_hostname:
        raise WitsmlError(CONFIG, "TLS verification is not available")
    if pinned_address is None:
        return urllib.request.build_opener(_RefuseRedirect(), urllib.request.HTTPSHandler(context=context))

    class _PinnedHTTPS(http.client.HTTPSConnection):
        def connect(self):
            sock = socket.create_connection((pinned_address, self.port), self.timeout, self.source_address)
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)   # verify the NAME

    class _PinnedHTTP(http.client.HTTPConnection):     # plain http is accepted only for loopback test servers
        def connect(self):
            self.sock = socket.create_connection((pinned_address, self.port), self.timeout, self.source_address)

    class _PinnedHTTPSHandler(urllib.request.HTTPSHandler):
        def https_open(self, req):
            return self.do_open(_PinnedHTTPS, req, context=context)

    class _PinnedHTTPHandler(urllib.request.HTTPHandler):
        def http_open(self, req):
            return self.do_open(_PinnedHTTP, req)

    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _RefuseRedirect(), _PinnedHTTPHandler(),
                                       _PinnedHTTPSHandler(context=context))


def http_transport(spec: ConnectionSpec, password: Callable[[], str]) -> Callable[[bytes], bytes]:
    """The real HTTPS transport (urllib). Returns a callable request(body) -> response body."""
    import socket
    import urllib.error
    import urllib.request

    parts = urlsplit(spec.url)
    pinned = resolve_and_pin(parts.hostname or "", parts.port or (443 if parts.scheme == "https" else 80))
    opener = build_opener(pinned)                  # O-1: one resolution per transport; every page goes to it

    def request(body: bytes) -> bytes:
        token = base64.b64encode(f"{spec.username}:{password()}".encode("utf-8")).decode("ascii")
        req = urllib.request.Request(spec.url, data=body, method="POST", headers={
            "Content-Type": "text/xml; charset=utf-8", "SOAPAction": SOAP_ACTION, "Authorization": f"Basic {token}"})
        try:
            with opener.open(req, timeout=float(spec.timeout_s)) as resp:     # noqa: S310 (https checked)
                data = resp.read(MAX_RESPONSE_BYTES + 1)
        except urllib.error.HTTPError as exc:
            if 300 <= exc.code < 400:
                raise WitsmlError(TRANSPORT, f"the store answered HTTP {exc.code} (redirect); redirects are refused so "
                                             "the credentials are never sent to another address - enter the final "
                                             "store URL") from None
            if exc.code in (401, 403):
                raise WitsmlError(AUTH, f"the store refused the credentials (HTTP {exc.code})") from None
            raise WitsmlError(TRANSPORT, f"HTTP {exc.code}", retryable=exc.code >= 500) from None
        except (socket.timeout, TimeoutError):
            raise WitsmlError(TIMEOUT, f"no response within {spec.timeout_s:g} s", retryable=True) from None
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, (socket.timeout, TimeoutError)):
                raise WitsmlError(TIMEOUT, f"no response within {spec.timeout_s:g} s", retryable=True) from None
            raise WitsmlError(TRANSPORT, f"connection failed ({type(exc.reason).__name__})", retryable=True) from None
        except OSError as exc:
            raise WitsmlError(TRANSPORT, f"connection failed ({type(exc).__name__})", retryable=True) from None
        if len(data) > MAX_RESPONSE_BYTES:
            raise WitsmlError(SCHEMA, f"the response exceeds {MAX_RESPONSE_BYTES} bytes")
        return data

    return request


def _call(send: Callable[[bytes], bytes], body: bytes, spec: ConnectionSpec, sleep: Callable[[float], None],
          counter: Dict[str, int]) -> bytes:
    attempt = 0
    while True:
        try:
            return send(body)
        except WitsmlError as exc:
            if not (exc.retryable and exc.category in RETRYABLE) or attempt >= int(spec.max_retries):
                raise
            delay = spec.backoff_s[min(attempt, len(spec.backoff_s) - 1)] if spec.backoff_s else 0.0
            attempt += 1
            counter["retries"] += 1
            sleep(delay)


def fetch(spec: ConnectionSpec, password: Callable[[], str], ref: TrajectoryRef, *, well_id: int,
          transport: Optional[Callable[[bytes], bytes]] = None, sleep: Callable[[float], None] = time.sleep,
          max_pages: int = MAX_PAGES) -> PilotPreview:
    """Read one trajectory (all pages) and return a preview; nothing is written."""
    validate_spec(spec)
    ref = TrajectoryRef(_uid(ref.uid_well, "uidWell"), _uid(ref.uid_wellbore, "uidWellbore"), _uid(ref.uid, "uid"))
    send = transport or http_transport(spec, password)
    preview = PilotPreview(well_id=int(well_id), ref=ref, host=spec.host())
    counter = {"retries": 0}
    digest = hashlib.sha256()
    by_md: Dict[float, Dict[str, float]] = {}
    md_unit = ""
    md_min: Optional[float] = None
    header: Optional[Dict[str, str]] = None
    while True:
        if preview.pages >= max_pages:
            raise WitsmlError(PAGINATION, f"more than {max_pages} pages; the read was stopped")
        soap = parse_soap(_call(send, soap_request(build_query(ref, md_min, md_unit)), spec, sleep, counter))
        preview.pages += 1
        if soap["result"] < 0:
            raise WitsmlError(SERVER, f"WITSML error code {soap['result']}: {soap['message']}")
        if soap["result"] not in COMPLETE + PARTIAL:
            raise WitsmlError(SCHEMA, f"unexpected WITSML result code {soap['result']}")
        digest.update(soap["xml_out"].encode("utf-8"))
        parsed = parse_trajectory(soap["xml_out"], ref)
        if header is None:
            header = parsed["header"]
        elif parsed["header"]["aziRef"] and parsed["header"]["aziRef"] != header["aziRef"]:
            raise WitsmlError(SCHEMA, "the azimuth reference changed between pages")
        deepest_before = max(by_md) if by_md else None
        for st in parsed["stations"]:
            if st["md_uom"] not in MD_UNITS:
                raise WitsmlError(UNITS, f"MD unit {st['md_uom']!r} is not supported (m or ft)")
            if md_unit and st["md_uom"] != md_unit:
                raise WitsmlError(UNITS, f"mixed MD units {md_unit!r} and {st['md_uom']!r} in one trajectory")
            md_unit = st["md_uom"]
            angles = {}
            for key in ("incl", "azi"):
                if st[key + "_uom"] not in ANGLE_UNITS:
                    raise WitsmlError(UNITS, f"angle unit {st[key + '_uom']!r} is not supported (dega or rad)")
                angles[key] = st[key] * ANGLE_UNITS[st[key + "_uom"]]
            row = {"md": st["md"], "inc": angles["incl"], "azi": angles["azi"]}
            if row["md"] < 0 or not 0.0 <= row["inc"] <= 180.0:
                raise WitsmlError(INTEGRITY, f"station MD {st['md']:g} {md_unit}: negative MD or inclination "
                                             f"{row['inc']:g} deg outside 0-180 (refused before review)")
            if not 0.0 <= row["azi"] < 360.0:
                preview.warnings.append(f"MD {st['md']:g} {md_unit}: azimuth {row['azi']:g} deg is outside 0-360 "
                                        "and will be normalised by the survey import")
            same = next((k for k in by_md if abs(k - st["md"]) <= DUP_TOL), None)
            if same is not None:
                old = by_md[same]
                if abs(old["inc"] - row["inc"]) <= 1e-9 and abs(old["azi"] - row["azi"]) <= 1e-9:
                    preview.duplicates_dropped += 1
                    continue
                raise WitsmlError(SCHEMA, f"MD {st['md']:g} {md_unit} appears twice with different angles")
            by_md[st["md"]] = row
        if soap["result"] in COMPLETE:
            break
        deepest = max(by_md) if by_md else None
        if deepest is None or (deepest_before is not None and deepest <= deepest_before):
            raise WitsmlError(PAGINATION, "the store reported more data but returned no deeper station")
        md_min = deepest
    preview.header = header or {}
    preview.rows = [by_md[k] for k in sorted(by_md)]
    preview.md_unit = md_unit
    preview.retries = counter["retries"]
    preview.payload_sha256 = digest.hexdigest()
    if preview.duplicates_dropped:
        preview.warnings.append(f"{preview.duplicates_dropped} repeated station(s) kept once")
    if preview.header.get("aziRef", "").lower() not in AZI_REF:
        preview.warnings.append(f"the store states azimuth reference {preview.header.get('aziRef')!r}; it must be "
                                "true, grid or magnetic north to import")
    return preview


def import_preview(db, preview: PilotPreview, *, well_id: int, reviewed: bool, azimuth_reference: str,
                   depth_datum: str, mode: str = "initial", parent_id: Optional[int] = None,
                   wellbore_id: Optional[int] = None, user_id: Optional[int] = None) -> Dict[str, Any]:
    """Save a reviewed preview as an immutable survey revision of the well it was fetched for."""
    from core import survey_revisions as sr

    if not reviewed:
        raise WitsmlError(REVIEW, "confirm that the preview was reviewed before importing")
    if not preview.payload_sha256:
        raise WitsmlError(REPLAY, "the preview has no payload SHA-256; fetch it again")
    marker = f"|sha256={preview.payload_sha256}"
    for rev in sr.list_revisions(db, int(well_id)):
        if rev.get("source_type") == "witsml" and str(rev.get("source_ref") or "").endswith(marker):
            raise WitsmlError(REPLAY, f"this WITSML payload is already imported as revision {rev.get('id')}; "
                                      "nothing was written (a replayed import never creates a second revision)")
    if int(well_id) != int(preview.well_id):
        raise WitsmlError(WRONG_WELL, "this preview was fetched for another well; fetch it again for this well")
    stated = AZI_REF.get(preview.header.get("aziRef", "").strip().lower())
    if stated is None:
        raise WitsmlError(REVIEW, f"the store's azimuth reference {preview.header.get('aziRef')!r} is not "
                                  "true, grid or magnetic north")
    if azimuth_reference != stated:
        raise WitsmlError(REVIEW, f"the store states {preview.header.get('aziRef')!r}; the declared reference "
                                  f"{azimuth_reference!r} differs (no conversion is made here)")
    return sr.save_revision(db, int(well_id), preview.rows, mode=mode, parent_id=parent_id, wellbore_id=wellbore_id,
                            source_unit=preview.md_unit, azimuth_reference=azimuth_reference,
                            depth_datum=depth_datum, source_type="witsml", source_ref=preview.source_ref(),
                            note=f"{PILOT_VERSION}; pages {preview.pages}; retries {preview.retries}",
                            user_id=user_id)


def summary_lines(preview: PilotPreview) -> List[str]:
    h = preview.header
    lines = [LABEL, f"{PILOT_VERSION}; host {preview.host}; well {h.get('nameWell')!r} / wellbore "
                    f"{h.get('nameWellbore')!r} / trajectory {h.get('name')!r}",
             f"{len(preview.rows)} stations, MD unit {preview.md_unit}, azimuth reference {h.get('aziRef')!r}; "
             f"{preview.pages} page(s), {preview.retries} retry(ies); payload SHA-256 {preview.payload_sha256}"]
    lines += [f"warning: {w}" for w in preview.warnings]
    return lines


def mock_trajectory_xml(ref: Mapping[str, str], stations: Sequence[Mapping[str, Any]], *, azi_ref: str = "grid north",
                        names: Optional[Mapping[str, str]] = None, version: str = DATA_VERSION) -> str:
    """SYNTHETIC XMLout builder shared by the mock server and the tests (no real well data)."""
    names = names or {"nameWell": "SYN-WITSML-01", "nameWellbore": "SYN-WB-01", "name": "SYN-TRAJ-01"}
    parts = [f'<trajectorys xmlns="{NS}" version="{escape(version)}"><trajectory uidWell="{escape(ref["uid_well"])}" '
             f'uidWellbore="{escape(ref["uid_wellbore"])}" uid="{escape(ref["uid"])}">']
    for key in ("nameWell", "nameWellbore", "name"):
        parts.append(f"<{key}>{escape(names[key])}</{key}>")
    parts.append(f"<aziRef>{escape(azi_ref)}</aziRef>")
    for i, s in enumerate(stations):
        parts.append(f'<trajectoryStation uid="st{i}"><md uom="{s.get("md_uom", "m")}">{s["md"]!r}</md>'
                     f'<incl uom="{s.get("ang_uom", "dega")}">{s["incl"]!r}</incl>'
                     f'<azi uom="{s.get("ang_uom", "dega")}">{s["azi"]!r}</azi></trajectoryStation>')
    parts.append("</trajectory></trajectorys>")
    return "".join(parts)


def mock_soap_response(result: int, xml_out: str, message: str = "") -> bytes:
    return (f'<?xml version="1.0" encoding="utf-8"?><soap:Envelope xmlns:soap="{SOAP_NS}"><soap:Body>'
            f'<WMLS_GetFromStoreResponse xmlns="{STORE_NS}"><Result>{int(result)}</Result>'
            f'<XMLout>{escape(xml_out)}</XMLout><SuppMsgOut>{escape(message)}</SuppMsgOut>'
            '</WMLS_GetFromStoreResponse></soap:Body></soap:Envelope>').encode("utf-8")
