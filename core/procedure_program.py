"""M665-M674: W14 v2 operational procedure program - versioned schema, immutable revisions, review workflow.

What it is
----------
A structured, well-bound operational program (steps, checklist, HSE notes) stored as insert-only events in
``procedure_program_revisions``. Every content change and every workflow action inserts a new row; nothing is
updated or deleted (storage guard ``trg_procedure_program_*``). The legacy W14 procedures
(``operational_procedures``) and the six built-in templates are left untouched and stay readable.

Schema ``w14.program/1`` (canonical JSON, SHA-256 over ``json.dumps(sort_keys=True, ensure_ascii=False)``)::

    {"schema": "w14.program/1", "title": str, "procedure_type": str, "objective": str,
     "steps": [{"uid": str, "phase": str, "activity": str, "parallel": str, "caution": str,
                "responsible": str, "hold_point": bool,
                "calc_refs": [{"kind": "calculation_case", "case_id": int, "method": str,
                               "method_version": str, "results_sha256": str}],
                "legacy_flags": [{"text": str, "resolution": str}]}],
     "checklist": [{"category": str, "item": str, "responsible": str, "legacy_flags": [...]}],
     "hse": [str],
     "template": null | {"name": str, "template_sha256": str, "classification": str}}

Workflow (``TRANSITIONS``)::

    Draft --submit--> In Review --review--> Reviewed --approve--> Approved
                      In Review / Reviewed --request_changes--> Changes Requested --revise--> Draft
    Draft / Changes Requested / Approved --revise--> Draft (a new content revision; an Approved row stays history)

Rules
-----
* Every action needs a named, active user (``user_id``); there is no automatic, batch or system approval.
* ``approve`` needs ``can_approve_reports`` and the typed confirmation phrase ``approval_phrase(row)``, which names
  the revision and the content hash, so the approval is a deliberate human action on that exact content.
* Four eyes: the user who wrote the content (last ``create``/``revise``) may not review, request changes on or
  approve it; the approver may not be the reviewer.
* ``submit`` and ``approve`` need a ready program (``readiness``): valid structure, every legacy-template number
  resolved for this well, and every calculation reference CURRENT (not STALE, MISSING, ALTERED, FOREIGN_WELL or
  NOT_WELL_SPECIFIC). SCREENING / WORKSHEET / TRAINING AID references stay as visible warnings.
* A guided engineering-case draft is blocked until an operator-reviewed procedure step is added and its explicit
  no-site-controls HSE placeholder is replaced. The generated engineering-basis review step is not an operating step.
* "Approved" is a DrillMaster workflow state recorded by a named user. It is NOT a signature (P16), NOT field
  acceptance and NOT a regulatory approval.

Legacy templates (M666)
-----------------------
The built-in templates (``core.default_procedure_templates``, hash-pinned by ``test_default_procedure_templates``)
are classified ``LEGACY_CLASSIFICATION``: their numbers (pressures, rates, turns, weights, sizes) are generic
text from the original data, not well-specific and not DrillMaster calculations. A program created from a template
carries one ``legacy_flags`` entry per number; each must be resolved (confirmed or replaced, with a note) before
submission. The template content itself is never edited or deleted.
"""
# FROZEN: out of scope (Prog-Proc) - see PRODUCT_SCOPE.md. Do not extend. Removal requires owner approval.
from __future__ import annotations

import hashlib
import json
import re
import uuid
from typing import Any, Callable, Dict, List, Optional

SCHEMA_VERSION = "w14.program/1"
METHOD_ID = "w14.procedure_program"
METHOD_VERSION = "1"

DRAFT, IN_REVIEW, CHANGES_REQUESTED, REVIEWED, APPROVED = (
    "Draft", "In Review", "Changes Requested", "Reviewed", "Approved")
STATUSES = (DRAFT, IN_REVIEW, CHANGES_REQUESTED, REVIEWED, APPROVED)
EDIT_PERMISSION = "can_edit_reports"
APPROVE_PERMISSION = "can_approve_reports"

#: {status: {action: next status}}; ``revise`` is the content action, the rest are workflow actions.
TRANSITIONS: Dict[str, Dict[str, str]] = {
    DRAFT: {"revise": DRAFT, "submit": IN_REVIEW},
    IN_REVIEW: {"review": REVIEWED, "request_changes": CHANGES_REQUESTED},
    REVIEWED: {"approve": APPROVED, "request_changes": CHANGES_REQUESTED},
    CHANGES_REQUESTED: {"revise": DRAFT},
    APPROVED: {"revise": DRAFT},
}
ACTION_PERMISSION = {"revise": EDIT_PERMISSION, "submit": EDIT_PERMISSION, "review": EDIT_PERMISSION,
                     "request_changes": EDIT_PERMISSION, "approve": APPROVE_PERMISSION}
COMMENT_REQUIRED = frozenset({"request_changes"})
NOT_BY_AUTHOR = frozenset({"review", "request_changes", "approve"})
NEEDS_READINESS = frozenset({"submit", "approve"})

LEGACY_CLASSIFICATION = ("LEGACY TEMPLATE - NEEDS ENGINEERING REVIEW: numbers are generic text from the original "
                         "template, not well-specific and not DrillMaster calculations")
NOT_SIGNED_NOTE = ("A DrillMaster workflow state recorded by a named user's action. NOT a signature, NOT field "
                   "acceptance, NOT a regulatory approval.")

CURRENT, STALE, MISSING, ALTERED, FOREIGN_WELL, NOT_WELL_SPECIFIC = (
    "CURRENT", "STALE", "MISSING", "ALTERED", "FOREIGN_WELL", "NOT_WELL_SPECIFIC")
BLOCKING_REF_STATES = frozenset({STALE, MISSING, ALTERED, FOREIGN_WELL, NOT_WELL_SPECIFIC})
CAUTION_LABELS = ("SCREENING", "WORKSHEET", "TRAINING AID", "PLANNING AID", "REFERENCE-ONLY")

# A guided case-basis draft is intentionally incomplete: it is review material, not an operational sequence.
GUIDED_DRAFT_PHASE = "Engineering basis review"
GUIDED_DRAFT_ACTIVITY_PREFIX = "Review saved engineering case #"
GUIDED_DRAFT_HSE_PLACEHOLDER = (
    "No site-specific hazards, barriers or controls are inferred. Add and review the approved well-specific HSE "
    "controls before submission.")

MAX_STEPS = 500
MAX_TEXT = 4000
# A number with an optional range and an optional unit; a bare step index ("1.") is not text in a step body.
_NUMBER = re.compile(r'(?<![\w.])\d+(?:\.\d+)?(?:\s*[-\u2013]\s*\d+(?:\.\d+)?)?'
                     r'(?:\s*(?:"|psi|klb|klbs|stands/hr|stands|turns|joints|min(?:utes)?|hrs?|bbl|ppg|pcf|m|ft|%))?'
                     r'(?!\w|\.\d)')


class ProgramError(ValueError):
    """A refused program operation; ``code`` is one of VALIDATION, PERMISSION, TRANSITION, NOT_FOUND, CONFLICT."""

    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code


# ---- content -------------------------------------------------------------------------------------------------------
def canonical(content: Dict[str, Any]) -> str:
    return json.dumps(content, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def content_sha256(content: Dict[str, Any]) -> str:
    return hashlib.sha256(canonical(content).encode("utf-8")).hexdigest()


def _text(value: Any, field: str, *, required: bool = False) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ProgramError("VALIDATION", f"{field} must be text")
    if len(value) > MAX_TEXT:
        raise ProgramError("VALIDATION", f"{field} is longer than {MAX_TEXT} characters")
    if required and not value.strip():
        raise ProgramError("VALIDATION", f"{field} is required")
    return value


def _flags(raw: Any, where: str) -> List[Dict[str, str]]:
    flags = []
    for flag in raw or []:
        if not isinstance(flag, dict):
            raise ProgramError("VALIDATION", f"{where}: a legacy flag must be an object")
        flags.append({"text": _text(flag.get("text"), "legacy flag", required=True),
                      "resolution": _text(flag.get("resolution"), "legacy flag resolution")})
    return flags


def blank_content(title: str = "", procedure_type: str = "") -> Dict[str, Any]:
    return {"schema": SCHEMA_VERSION, "title": title, "procedure_type": procedure_type, "objective": "",
            "steps": [], "checklist": [], "hse": [], "template": None}


def new_step(activity: str = "", **fields: Any) -> Dict[str, Any]:
    step = {"uid": uuid.uuid4().hex[:12], "phase": "", "activity": activity, "parallel": "", "caution": "",
            "responsible": "", "hold_point": False, "calc_refs": [], "legacy_flags": []}
    step.update(fields)
    return step


def normalise(content: Dict[str, Any]) -> Dict[str, Any]:
    """Validate the structure and return a canonical copy (missing optional text stays empty, never invented)."""
    if not isinstance(content, dict):
        raise ProgramError("VALIDATION", "the program content must be an object")
    if content.get("schema", SCHEMA_VERSION) != SCHEMA_VERSION:
        raise ProgramError("VALIDATION", f"unsupported program schema {content.get('schema')!r}; "
                                         f"this version reads {SCHEMA_VERSION}")
    steps = content.get("steps") or []
    if not isinstance(steps, list) or len(steps) > MAX_STEPS:
        raise ProgramError("VALIDATION", f"steps must be a list of at most {MAX_STEPS}")
    out = {"schema": SCHEMA_VERSION, "title": _text(content.get("title"), "title", required=True).strip(),
           "procedure_type": _text(content.get("procedure_type"), "procedure type").strip(),
           "objective": _text(content.get("objective"), "objective"), "steps": [], "checklist": [], "hse": [],
           "template": None}
    seen = set()
    for i, step in enumerate(steps, 1):
        if not isinstance(step, dict):
            raise ProgramError("VALIDATION", f"step {i} must be an object")
        uid = _text(step.get("uid"), f"step {i} uid", required=True)
        if uid in seen:
            raise ProgramError("VALIDATION", f"step {i}: duplicate step uid {uid!r}")
        seen.add(uid)
        refs = []
        for ref in step.get("calc_refs") or []:
            if not isinstance(ref, dict) or ref.get("kind") != "calculation_case" or \
                    not isinstance(ref.get("case_id"), int) or isinstance(ref.get("case_id"), bool):
                raise ProgramError("VALIDATION", f"step {i}: a calculation reference needs kind "
                                                 "'calculation_case' and an integer case_id")
            refs.append({"kind": "calculation_case", "case_id": ref["case_id"],
                         "method": _text(ref.get("method"), "reference method"),
                         "method_version": _text(ref.get("method_version"), "reference method version"),
                         "results_sha256": _text(ref.get("results_sha256"), "reference results hash")})
        flags = _flags(step.get("legacy_flags"), f"step {i}")
        hold = step.get("hold_point", False)
        if not isinstance(hold, bool):
            raise ProgramError("VALIDATION", f"step {i}: hold_point must be true or false")
        out["steps"].append({"uid": uid, "phase": _text(step.get("phase"), "phase"),
                             "activity": _text(step.get("activity"), f"step {i} activity", required=True),
                             "parallel": _text(step.get("parallel"), "parallel"),
                             "caution": _text(step.get("caution"), "caution"),
                             "responsible": _text(step.get("responsible"), "responsible"),
                             "hold_point": hold, "calc_refs": refs, "legacy_flags": flags})
    for i, item in enumerate(content.get("checklist") or [], 1):
        if not isinstance(item, dict):
            raise ProgramError("VALIDATION", f"checklist item {i} must be an object")
        out["checklist"].append({"category": _text(item.get("category"), "category"),
                                 "item": _text(item.get("item"), f"checklist item {i}", required=True),
                                 "responsible": _text(item.get("responsible"), "responsible"),
                                 "legacy_flags": _flags(item.get("legacy_flags"), f"checklist item {i}")})
    out["hse"] = [_text(h, "HSE note", required=True) for h in content.get("hse") or []]
    template = content.get("template")
    if template is not None:
        if not isinstance(template, dict):
            raise ProgramError("VALIDATION", "template must be an object or null")
        out["template"] = {"name": _text(template.get("name"), "template name", required=True),
                           "template_sha256": _text(template.get("template_sha256"), "template hash"),
                           "classification": _text(template.get("classification"), "template classification")}
    return out


# ---- legacy templates (M666) ---------------------------------------------------------------------------------------
def legacy_numbers(text: str) -> List[str]:
    """Numbers (with range and unit) in a legacy template text, in order, without duplicates."""
    found: List[str] = []
    for match in _NUMBER.finditer(text or ""):
        token = match.group(0).strip()
        if token not in found:
            found.append(token)
    return found


def template_sha256(template: Dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(template, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def classify_template(template: Dict[str, Any]) -> Dict[str, Any]:
    """Review classification of one built-in template (read-only; the template is not modified)."""
    steps = []
    for step in template.get("template_steps_json") or []:
        numbers = []
        for key in ("activity", "parallel", "caution"):
            numbers += [n for n in legacy_numbers(step.get(key, "")) if n not in numbers]
        if numbers:
            steps.append({"step_number": step.get("step_number"), "numbers": numbers})
    checklist = [{"item": c.get("item", ""), "numbers": legacy_numbers(c.get("item", ""))}
                 for c in template.get("template_checklist_json") or [] if legacy_numbers(c.get("item", ""))]
    return {"name": template.get("name", ""), "classification": LEGACY_CLASSIFICATION,
            "name_numbers": legacy_numbers(template.get("name", "")), "steps": steps, "checklist": checklist,
            "template_sha256": template_sha256(template),
            "flag_count": sum(len(s["numbers"]) for s in steps) + sum(len(c["numbers"]) for c in checklist)}


def legacy_review_register() -> List[Dict[str, Any]]:
    from core.default_procedure_templates import default_procedure_templates

    return [classify_template(t) for t in default_procedure_templates()]


def content_from_template(template: Dict[str, Any]) -> Dict[str, Any]:
    """A Draft program from a legacy template: every number becomes an unresolved legacy flag on its step."""
    klass = classify_template(template)
    content = blank_content(str(template.get("name", "")), str(template.get("procedure_type", "")))
    content["objective"] = str(template.get("description", ""))
    for step in template.get("template_steps_json") or []:
        flags = []
        for key in ("activity", "parallel", "caution"):
            flags += [{"text": n, "resolution": ""} for n in legacy_numbers(step.get(key, ""))
                      if n not in [f["text"] for f in flags]]
        content["steps"].append(new_step(str(step.get("activity", "")), parallel=str(step.get("parallel", "")),
                                         caution=str(step.get("caution", "")), legacy_flags=flags))
    for item in template.get("template_checklist_json") or []:
        content["checklist"].append({"category": str(item.get("category", "")), "item": str(item.get("item", "")),
                                     "responsible": str(item.get("responsible", "")),
                                     "legacy_flags": [{"text": n, "resolution": ""}
                                                      for n in legacy_numbers(str(item.get("item", "")))]})
    content["hse"] = [str(h) for h in template.get("template_hse_json") or []]
    content["template"] = {"name": klass["name"], "template_sha256": klass["template_sha256"],
                           "classification": LEGACY_CLASSIFICATION}
    return normalise(content)


def content_from_engineering_cases(db, well_id: int, case_ids, *, title: Optional[str] = None,
                                   procedure_type: str = "") -> Dict[str, Any]:
    """Start an explicitly non-operational W14 draft from selected, CURRENT saved engineering cases.

    Each saved case becomes a review-only step with the canonical hash-pinned calculation reference. No engineering
    result is copied into activity text as a setpoint; no work sequence, safety barrier, or procedure is inferred.
    The caller still needs to review/edit the draft, add site-specific controls, and use the ordinary four-eyes flow.
    """
    from core import calculation_cases as cc
    from core.database import Well

    if isinstance(well_id, bool) or not isinstance(well_id, int):
        raise ProgramError("VALIDATION", "a selected well id is required for an engineering-aware draft")
    if not isinstance(case_ids, (list, tuple)) or not case_ids or len(case_ids) > 25:
        raise ProgramError("VALIDATION", "select between 1 and 25 saved engineering cases")
    if any(isinstance(case_id, bool) or not isinstance(case_id, int) for case_id in case_ids):
        raise ProgramError("VALIDATION", "every selected saved case needs an integer id")
    if len(set(case_ids)) != len(case_ids):
        raise ProgramError("VALIDATION", "a saved engineering case may be selected only once")
    with db.session_scope() as session:
        well = session.get(Well, well_id)
        if well is None:
            raise ProgramError("NOT_FOUND", f"well {well_id} does not exist")
        well_name = str(well.name)
    cases = [cc.get_case(db, case_id) for case_id in case_ids]
    for case in cases:
        if case.get("well_id") != well_id:
            raise ProgramError("VALIDATION", f"case #{case['id']} belongs to well {case.get('well_id')}, "
                                              f"not selected well {well_id}")
    wellbores = {case.get("wellbore_id") for case in cases}
    if len(wellbores) > 1:
        raise ProgramError("VALIDATION", "selected cases span different wellbores; create separate drafts so scope "
                                          "is not blended")

    content = blank_content(title or f"{well_name} — engineering-supported program draft", procedure_type)
    content["objective"] = (
        f"Draft for {well_name}, assembled from explicitly selected saved engineering calculation cases. "
        "This builder does not generate an operational sequence or infer numerical setpoints. Review the linked "
        "case scope, method limits, units and source freshness; add the approved operating procedure and site-specific "
        "controls before submission.")
    for case in cases:
        reference = reference_for_case(db, case["id"])
        assessment = evaluate_reference(db, well_id, reference)
        if assessment["state"] != CURRENT:
            reasons = "; ".join(assessment.get("reasons") or ()) or assessment["state"]
            raise ProgramError("VALIDATION", f"case #{case['id']} is {assessment['state']} and cannot seed this "
                                              f"draft: {reasons}")
        scope = (f"wellbore {case['wellbore_id']}" if case.get("wellbore_id") is not None else
                 "well-level scope; no wellbore is recorded")
        label = assessment.get("label") or "method label not declared"
        freshness = assessment.get("source_freshness") or "NOT ASSESSED"
        caution = (f"Review only. {label}; source freshness {freshness}. No operating value was copied or inferred. "
                   "Confirm this case's applicability and limits before use.")
        activity = (f"Review saved engineering case #{case['id']}: {case['name']} "
                    f"({case['method']} {case['method_version']}) — {scope}.")
        content["steps"].append(new_step(activity, phase=GUIDED_DRAFT_PHASE, caution=caution,
                                         calc_refs=[reference]))
    content["checklist"] = [
        {"category": "Engineering basis", "item": "Confirm every linked case is for the intended wellbore, section, "
                                                     "depth interval, units and operation.", "responsible": "",
         "legacy_flags": []},
        {"category": "Engineering basis", "item": "Review method applicability, result classification, limits "
                                                     "and freshness; re-run or replace a stale case before use.",
         "responsible": "", "legacy_flags": []},
        {"category": "Operations", "item": "Insert the approved operator procedure, hold points, acceptance "
                                               "criteria and responsible roles; none are inferred by this draft.",
         "responsible": "", "legacy_flags": []},
    ]
    content["hse"] = [GUIDED_DRAFT_HSE_PLACEHOLDER]
    return normalise(content)


# ---- calculation references (M668) --------------------------------------------------------------------------------
def results_sha256(results: Any) -> str:
    return hashlib.sha256(json.dumps(results, sort_keys=True, ensure_ascii=False, default=str)
                          .encode("utf-8")).hexdigest()


def _catalogue_labels() -> Dict[str, str]:
    from core import method_catalogue

    return {e.method_id.replace(" (legacy)", ""): e.label for e in method_catalogue.catalogue()}


def reference_for_case(db, case_id: int) -> Dict[str, Any]:
    """A reference to a stored calculation case, with the hash of its results at reference time."""
    from core.database import CalculationCase

    with db.session_scope() as session:
        case = session.get(CalculationCase, int(case_id))
        if case is None:
            raise ProgramError("NOT_FOUND", f"calculation case {case_id} does not exist")
        return {"kind": "calculation_case", "case_id": case.id, "method": case.method,
                "method_version": case.method_version, "results_sha256": results_sha256(case.results)}


def _verified_source_identity(session, kind: str, revision_id: int, well_id: int) -> Optional[Dict[str, Any]]:
    """Stable geometry identity for a source revision; corrupt, foreign or missing sources are not comparable."""
    from core import database as d

    if kind == "survey":
        row = session.get(d.SurveyRevision, revision_id)
        if row is None or row.well_id != well_id:
            return None
        try:
            stations = json.loads(row.stations_json or "[]")
            if not isinstance(stations, list):
                return None
            from core.survey_revisions import stations_sha256

            if stations_sha256(stations) != row.stations_sha256:
                return None
        except (TypeError, ValueError, KeyError):
            return None
        return {"kind": kind, "well_id": row.well_id, "wellbore_id": row.wellbore_id,
                "stations_sha256": row.stations_sha256, "azimuth_reference": row.azimuth_reference,
                "depth_datum": row.depth_datum, "method": row.method, "method_version": row.method_version}
    if kind == "architecture":
        row = session.get(d.WellArchitectureRevision, revision_id)
        if row is None or row.well_id != well_id:
            return None
        try:
            components = json.loads(row.components_json or "[]")
            if not isinstance(components, list):
                return None
            from core.well_architecture import components_sha256

            if components_sha256(components) != row.components_sha256:
                return None
        except (TypeError, ValueError, KeyError):
            return None
        return {"kind": kind, "well_id": row.well_id, "wellbore_id": row.wellbore_id,
                "components_sha256": row.components_sha256, "schema_version": row.schema_version}
    return None


_SCOPE_FIELDS = frozenset({
    "scope", "scopeid", "scopekey", "well", "wellid", "wellbore", "wellboreid",
    "section", "sectionid", "sectionname", "sectionfrom", "sectionto", "sectiondepth",
    "sectionstart", "sectionend", "sectionstartmd", "sectionendmd", "sectiondepthfrom", "sectiondepthto",
    "interval", "intervalid", "intervalname", "depthinterval", "depthfrom", "depthto", "fromdepth", "todepth",
    "frommd", "tomd", "topmd", "bottommd", "startmd", "endmd", "targetdepth", "targetmd",
})


def _normal_scope_key(value: Any) -> str:
    import re

    return re.sub(r"[^a-z0-9]", "", str(value).lower())


def _is_scope_field(value: Any) -> bool:
    key = _normal_scope_key(value)
    if key in _SCOPE_FIELDS:
        return True
    if "section" in key and any(part in key for part in ("name", "id", "from", "to", "start", "end", "depth")):
        return True
    return "depth" in key and any(part in key for part in ("from", "to", "start", "end", "top", "bottom", "target"))


def _scope_value(value: Any) -> Any:
    """Unwrap widget-capture metadata without dropping a declared unit or structured interval."""
    if isinstance(value, dict):
        if "value" in value:
            out = {"value": _scope_value(value["value"])}
            if value.get("unit") not in (None, ""):
                out["unit"] = value["unit"]
            return out
        return {str(key): _scope_value(child) for key, child in sorted(value.items()) if key != "label"}
    if isinstance(value, list):
        return [_scope_value(child) for child in value]
    return value


def _case_scope_signature(case) -> Optional[str]:
    """Only declared wellbore/section/depth scope, not changing operating inputs, defines replacement scope."""
    if not isinstance(case.inputs, dict):
        return None
    fields = []

    def walk(value: Any, path: tuple = ()) -> None:
        if isinstance(value, dict):
            label = value.get("label")
            if label is not None and _is_scope_field(label) and "value" in value:
                fields.append(("label:" + _normal_scope_key(label), _scope_value(value["value"])))
            for key, child in value.items():
                if key == "label":
                    continue
                if _is_scope_field(key):
                    fields.append(("/".join((*map(str, path), str(key))), _scope_value(child)))
                walk(child, (*path, key))
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk(child, (*path, index))

    try:
        walk(case.inputs)
        return json.dumps(sorted(fields, key=lambda item: (item[0], json.dumps(item[1], sort_keys=True))),
                          sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError):
        return None


def _same_case_scope(older, newer) -> bool:
    if older.well_id != newer.well_id or older.wellbore_id != newer.wellbore_id:
        return False
    old_scope, new_scope = _case_scope_signature(older), _case_scope_signature(newer)
    return old_scope is not None and old_scope == new_scope


def _case_source_integrity(session, case) -> List[str]:
    """Reject unverified/mis-scoped source pins before calling a case current or offering it as a replacement."""
    from core import calculation_history as ch

    inputs = case.inputs if isinstance(case.inputs, dict) else {}
    invalid = []
    for kind, revision_id in (("survey", ch.survey_ref(inputs)),
                              ("architecture", ch.architecture_ref(inputs))):
        if revision_id is not None and _verified_source_identity(session, kind, revision_id, case.well_id) is None:
            invalid.append(f"the referenced {kind} revision id {revision_id} is missing, belongs to another well, "
                           "or fails its stored SHA-256 check")
    return invalid


def evaluate_reference(db, well_id: int, ref: Dict[str, Any], *, labels: Optional[Dict[str, str]] = None
                       ) -> Dict[str, Any]:
    """State of one reference using immutable case identity and canonical source-dependency freshness."""
    from core import calculation_history as ch
    from core.database import CalculationCase

    labels = _catalogue_labels() if labels is None else labels
    out = {"case_id": ref.get("case_id"), "method": ref.get("method", ""),
           "method_version": ref.get("method_version", ""), "state": CURRENT, "reasons": [],
           "source_freshness": "NOT ASSESSED", "source_notes": [],
           "label": labels.get(ref.get("method", ""), "")}
    entry = None
    reasons: List[str] = []
    altered: List[str] = []
    with db.session_scope() as session:
        case = session.get(CalculationCase, ref.get("case_id"))
        if case is None:
            out.update(state=MISSING, reasons=["the referenced calculation case no longer exists"])
            return out
        out["label"] = labels.get(case.method, out["label"])
        out["method"], out["method_version"] = case.method, case.method_version
        if case.well_id is None:
            out.update(state=NOT_WELL_SPECIFIC, reasons=["the case has no well (a global W13 case)"])
            return out
        if case.well_id != int(well_id):
            out.update(state=FOREIGN_WELL, reasons=[f"the case belongs to well {case.well_id}"])
            return out
        if ref.get("method") and ref["method"] != case.method:
            altered.append("the referenced method id no longer matches the stored case")
        if ref.get("method_version") and ref["method_version"] != case.method_version:
            altered.append("the referenced method version no longer matches the stored case")
        if ref.get("results_sha256") and results_sha256(case.results) != ref["results_sha256"]:
            altered.append("the stored results no longer match the hash taken at reference time")
        if altered:
            out.update(state=ALTERED, reasons=altered)
            return out

        altered.extend(_case_source_integrity(session, case))
        signature = _case_scope_signature(case)
        if signature is not None:
            later = session.query(CalculationCase).filter(
                CalculationCase.well_id == case.well_id, CalculationCase.wellbore_id == case.wellbore_id,
                CalculationCase.id > case.id).order_by(CalculationCase.id).all()
            descendants = set()
            for candidate in later:
                if candidate.parent_id == case.id or candidate.parent_id in descendants:
                    descendants.add(candidate.id)
            same_calculator = [candidate for candidate in later if candidate.calculator == case.calculator and
                               _case_scope_signature(candidate) == signature]
            same_scope_descendants = [candidate for candidate in later if candidate.id in descendants and
                                      _case_scope_signature(candidate) == signature]
            if same_scope_descendants:
                latest_child = max(same_scope_descendants, key=lambda row: row.id)
                reasons.append(f"case {latest_child.id} was derived from it (clone / recalculation)")
            if same_calculator:
                latest = max(same_calculator, key=lambda row: row.id)
                if not same_scope_descendants or latest.id != max(same_scope_descendants, key=lambda row: row.id).id:
                    reasons.append(f"a newer {case.calculator!r} case {latest.id} exists for this well")

        entry = ch.HistoryEntry("Calculation case", "calculation_cases", case.id, case.well_id, case.name,
                                case.method, case.method_version, case.created_at, "", case.inputs or {},
                                case.results or {}, f"case #{case.parent_id}" if case.parent_id else "",
                                wellbore_id=case.wellbore_id)

    if altered:
        out.update(state=ALTERED, reasons=altered)
        return out

    from core import source_freshness as sf

    freshness = sf.assess(db, entry)
    out["source_freshness"] = freshness.state
    out["source_notes"] = [source.text for source in freshness.sources if source.state == sf.NOT_LINKED]
    blocking_source_states = (sf.SOURCE_CHANGED, sf.SOURCE_REPLACED, sf.SOURCE_FOREIGN, sf.SOURCE_MISSING)
    if freshness.state in blocking_source_states:
        reasons.extend(source.text for source in freshness.sources if source.state in blocking_source_states)
    if reasons:
        out.update(state=STALE, reasons=reasons)
    return out


def evaluate_references(db, well_id: int, content: Dict[str, Any]) -> List[Dict[str, Any]]:
    labels = _catalogue_labels()
    rows = []
    for number, step in enumerate(content.get("steps") or [], 1):
        for ref in step.get("calc_refs") or []:
            row = evaluate_reference(db, well_id, ref, labels=labels)
            row["step"] = number
            rows.append(row)
    return rows


def suggested_replacement(db, well_id: int, ref: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Offer a current, same-wellbore/same-section-and-depth-scope successor for engineer confirmation.

    A same-calculator replacement must retain its method id/version. A differently named calculation is considered
    only through explicit case-parent lineage, and the result reports any method/version change to the caller. Other
    operating inputs may legitimately differ on a rerun. Source revisions are not treated as scope: the candidate
    must independently pass the canonical freshness and source-integrity checks before it is offered.
    """
    from core.database import CalculationCase

    if evaluate_reference(db, well_id, ref)["state"] != STALE:
        return None
    with db.session_scope() as session:
        case = session.get(CalculationCase, ref.get("case_id"))
        if case is None or case.well_id != int(well_id):
            return None
        scope = _case_scope_signature(case)
        if scope is None:
            return None
        candidates = session.query(CalculationCase).filter(
            CalculationCase.well_id == case.well_id, CalculationCase.wellbore_id == case.wellbore_id,
            CalculationCase.id > case.id).order_by(CalculationCase.id).all()
        lineage = {case.id}
        for candidate in candidates:
            if candidate.parent_id in lineage:
                lineage.add(candidate.id)
        eligible = [candidate for candidate in candidates if
                    (candidate.id in lineage or candidate.calculator == case.calculator) and
                    _case_scope_signature(candidate) == scope and
                    (candidate.id in lineage or
                     (candidate.method == case.method and candidate.method_version == case.method_version))]
        eligible.sort(key=lambda row: row.id, reverse=True)
        candidate_ids = [row.id for row in eligible]
        old_method, old_version = case.method, case.method_version
    for candidate_id in candidate_ids:
        new_ref = reference_for_case(db, candidate_id)
        state = evaluate_reference(db, well_id, new_ref)
        if state["state"] == CURRENT:
            return {"reference": new_ref, "label": state["label"],
                    "method_changed": (new_ref["method"], new_ref["method_version"]) != (old_method, old_version),
                    "previous_method": old_method, "previous_method_version": old_version}
    return None


def replace_reference(content: Dict[str, Any], step_number: int, old_case_id: int,
                      new_ref: Dict[str, Any]) -> Dict[str, Any]:
    """A copy of ``content`` with one step reference replaced (the original is not modified).

    If the new case is already linked to that step, the old reference is simply removed (no duplicates).
    """
    import copy as _copy

    out = _copy.deepcopy(content)
    steps = out.get("steps") or []
    if not 1 <= int(step_number) <= len(steps):
        raise ProgramError("VALIDATION", f"step {step_number} does not exist")
    refs = steps[int(step_number) - 1].get("calc_refs") or []
    index = next((i for i, r in enumerate(refs) if r.get("case_id") == old_case_id), None)
    if index is None:
        raise ProgramError("VALIDATION", f"step {step_number} does not reference calculation case {old_case_id}")
    if any(r.get("case_id") == new_ref.get("case_id") for r in refs):
        del refs[index]
    else:
        refs[index] = dict(new_ref)
    return out


def program_reference_summary(db, well_id: int) -> Dict[str, Any]:
    """Per-well counts for the workspace overview: programs by status and those with blocking references."""
    programs = list_programs(db, well_id)
    by_status: Dict[str, int] = {}
    blocked: List[Dict[str, Any]] = []
    for row in programs:
        by_status[row["status"]] = by_status.get(row["status"], 0) + 1
        states = [r["state"] for r in evaluate_references(db, well_id, row["content"])]
        bad = sorted({s for s in states if s in BLOCKING_REF_STATES})
        if bad:
            blocked.append({"title": row["title"], "status": row["status"], "revision": row["revision"],
                            "states": bad})
    return {"count": len(programs), "by_status": by_status, "blocked": blocked}


def readiness(db, well_id: int, content: Dict[str, Any]) -> Dict[str, List[str]]:
    """Blocking problems (submit / approve refused) and warnings (shown, never hidden)."""
    blocking: List[str] = []
    warnings: List[str] = []
    try:
        content = normalise(content)
    except ProgramError as exc:
        return {"blocking": [str(exc)], "warnings": []}
    if not content["steps"]:
        blocking.append("the program has no steps")
    guided_case_steps = [step for step in content["steps"]
                         if step.get("phase") == GUIDED_DRAFT_PHASE and
                         step.get("activity", "").startswith(GUIDED_DRAFT_ACTIVITY_PREFIX)]
    if guided_case_steps and len(guided_case_steps) == len(content["steps"]):
        blocking.append("the guided engineering-case draft is review-only, not an operational sequence; add the "
                        "operator-reviewed procedure steps before submission or approval")
    if GUIDED_DRAFT_HSE_PLACEHOLDER in content["hse"]:
        blocking.append("the guided engineering-case draft has no site-specific HSE controls; replace its explicit "
                        "placeholder before submission or approval")
    for number, step in enumerate(content["steps"], 1):
        for flag in step["legacy_flags"]:
            if not flag["resolution"].strip():
                blocking.append(f"step {number}: legacy template number {flag['text']!r} is not resolved for this "
                                "well (confirm or replace it, with a note)")
    for number, item in enumerate(content["checklist"], 1):
        for flag in item["legacy_flags"]:
            if not flag["resolution"].strip():
                blocking.append(f"checklist item {number}: legacy template number {flag['text']!r} is not resolved "
                                "for this well (confirm or replace it, with a note)")
    from core import source_freshness as sf

    for ref in evaluate_references(db, well_id, content):
        tag = f"step {ref['step']}: calculation case {ref['case_id']} ({ref['method'] or 'unknown method'})"
        if ref["state"] in BLOCKING_REF_STATES:
            blocking.append(f"{tag} is {ref['state']}: {'; '.join(ref['reasons'])}")
        elif ref.get("source_freshness") == sf.NOT_LINKED:
            detail = "; ".join(ref.get("source_notes") or ()) or "no supported source identity was assessed"
            warnings.append(f"{tag} source freshness is NOT LINKED / not assessed: {detail}")
        if ref["label"] in CAUTION_LABELS:
            warnings.append(f"{tag} is a {ref['label']} result - not a design approval")
    if content["template"]:
        warnings.append(f"created from the legacy template {content['template']['name']!r} "
                        f"({content['template']['classification']})")
    return {"blocking": blocking, "warnings": warnings}


# ---- workflow (M669-M670) -----------------------------------------------------------------------------------------
def _row(r) -> Dict[str, Any]:
    return {"id": r.id, "well_id": r.well_id, "program_key": r.program_key, "revision": r.revision,
            "content_revision": r.content_revision, "parent_id": r.parent_id, "action": r.action,
            "status": r.status, "schema_version": r.schema_version, "title": r.title,
            "content": json.loads(r.content_json), "content_sha256": r.content_sha256, "comment": r.comment or "",
            "actor_name": r.actor_name, "created_by": r.created_by,
            "created_at": r.created_at.isoformat() if r.created_at else ""}


def approval_phrase(row: Dict[str, Any]) -> str:
    """The text an approver types: it names the program revision and the content hash being approved."""
    return f"APPROVE r{row['revision']} {row['content_sha256'][:12]}"


def _actor(session, user_id: Optional[int]) -> str:
    from core.database import User

    if user_id is None or isinstance(user_id, bool) or not isinstance(user_id, int):
        raise ProgramError("PERMISSION", "a named user is required; no automatic or system action is recorded")
    user = session.get(User, user_id)
    if user is None or not user.is_active:
        raise ProgramError("PERMISSION", f"user {user_id} does not exist or is not active")
    return str(user.full_name or user.username)


def decide(current: Optional[Dict[str, Any]], action: str, *, user_id: Optional[int],
           has_permission: Callable[[str], bool], comment: str = "", confirmation: Optional[str] = None,
           author_id: Optional[int] = None, reviewer_id: Optional[int] = None) -> str:
    """Pure transition check; returns the next status or raises ProgramError (order: structure, permission,
    four eyes, comment, confirmation)."""
    status = current["status"] if current else None
    nxt = TRANSITIONS.get(status, {}).get(action) if current else None
    if nxt is None:
        raise ProgramError("TRANSITION", f"cannot {action!r} a program in status {status!r}")
    permission = ACTION_PERMISSION[action]
    if not has_permission(permission):
        raise ProgramError("PERMISSION", f"{action!r} needs the {permission!r} permission")
    if action in NOT_BY_AUTHOR and author_id is not None and user_id == author_id:
        raise ProgramError("PERMISSION", f"the author of this content may not {action.replace('_', ' ')} it "
                                         "(four-eyes rule)")
    if action == "approve" and reviewer_id is not None and user_id == reviewer_id:
        raise ProgramError("PERMISSION", "the reviewer may not also approve (four-eyes rule)")
    if action in COMMENT_REQUIRED and not (comment or "").strip():
        raise ProgramError("VALIDATION", f"a comment is required to {action.replace('_', ' ')}")
    if action == "approve" and (confirmation or "").strip() != approval_phrase(current):
        raise ProgramError("VALIDATION", f"type the confirmation phrase {approval_phrase(current)!r} to approve "
                                         "(approval is a human action on this exact content)")
    return nxt


def _insert(session, *, well_id, key, revision, content_revision, parent_id, action, status, content, comment,
            actor, user_id):
    from core.database import ProcedureProgramRevision

    row = ProcedureProgramRevision(
        well_id=int(well_id), program_key=key, revision=revision, content_revision=content_revision,
        parent_id=parent_id, action=action, status=status, schema_version=SCHEMA_VERSION, title=content["title"],
        content_json=canonical(content), content_sha256=content_sha256(content), comment=comment or None,
        actor_name=actor, created_by=user_id)
    session.add(row)
    session.flush()
    return _row(row)


def create_program(db, well_id: int, content: Dict[str, Any], *, user_id: int,
                   has_permission: Callable[[str], bool], comment: str = "") -> Dict[str, Any]:
    from core.database import Well

    content = normalise(content)
    if not has_permission(EDIT_PERMISSION):
        raise ProgramError("PERMISSION", f"creating a program needs the {EDIT_PERMISSION!r} permission")
    with db.session_scope() as session:
        if session.get(Well, int(well_id)) is None:
            raise ProgramError("NOT_FOUND", f"well {well_id} does not exist")
        actor = _actor(session, user_id)
        return _insert(session, well_id=well_id, key=str(uuid.uuid4()), revision=1, content_revision=1,
                       parent_id=None, action="create", status=DRAFT, content=content, comment=comment,
                       actor=actor, user_id=user_id)


def history(db, program_key: str) -> List[Dict[str, Any]]:
    from core.database import ProcedureProgramRevision as P

    with db.session_scope() as session:
        return [_row(r) for r in session.query(P).filter(P.program_key == program_key).order_by(P.revision)]


def latest(db, program_key: str) -> Dict[str, Any]:
    rows = history(db, program_key)
    if not rows:
        raise ProgramError("NOT_FOUND", f"program {program_key} does not exist")
    return rows[-1]


def list_programs(db, well_id: int) -> List[Dict[str, Any]]:
    """The latest row of every program of the well, newest first."""
    from core.database import ProcedureProgramRevision as P

    with db.session_scope() as session:
        rows = session.query(P).filter(P.well_id == int(well_id)).order_by(P.program_key, P.revision).all()
        heads: Dict[str, Any] = {}
        for r in rows:
            heads[r.program_key] = r
        return sorted((_row(r) for r in heads.values()), key=lambda r: r["id"], reverse=True)


def _roles(rows: List[Dict[str, Any]]) -> Dict[str, Optional[int]]:
    """Author of the current content and the reviewer of the current content revision."""
    author = reviewer = None
    for r in rows:
        if r["action"] in ("create", "revise"):
            author, reviewer = r["created_by"], None
        elif r["action"] == "review":
            reviewer = r["created_by"]
    return {"author_id": author, "reviewer_id": reviewer}


def _advance(db, program_key: str, action: str, *, user_id, has_permission, comment="", confirmation=None,
             content: Optional[Dict[str, Any]] = None, expected_revision: Optional[int] = None) -> Dict[str, Any]:
    from core.database import ProcedureProgramRevision as P

    with db.session_scope() as session:
        rows = [_row(r) for r in session.query(P).filter(P.program_key == program_key).order_by(P.revision)]
        if not rows:
            raise ProgramError("NOT_FOUND", f"program {program_key} does not exist")
        head = rows[-1]
        if expected_revision is not None and head["revision"] != expected_revision:
            raise ProgramError("CONFLICT", f"the program moved to revision {head['revision']} while you worked on "
                                           f"revision {expected_revision}; reload it")
        nxt = decide(head, action, user_id=user_id, has_permission=has_permission, comment=comment,
                     confirmation=confirmation, **_roles(rows))
        actor = _actor(session, user_id)
        if action == "revise":
            body = normalise(content if content is not None else head["content"])
            if content_sha256(body) == head["content_sha256"] and head["status"] == DRAFT:
                raise ProgramError("VALIDATION", "nothing changed; no revision was written")
            content_revision = head["content_revision"] + 1
        else:
            body = head["content"]
            content_revision = head["content_revision"]
        if action in NEEDS_READINESS:
            ready = readiness(db, head["well_id"], body)
            if ready["blocking"]:
                raise ProgramError("VALIDATION", f"cannot {action}: " + " | ".join(ready["blocking"]))
        return _insert(session, well_id=head["well_id"], key=program_key, revision=head["revision"] + 1,
                       content_revision=content_revision, parent_id=head["id"], action=action, status=nxt,
                       content=body, comment=comment, actor=actor, user_id=user_id)


def revise(db, program_key: str, content: Dict[str, Any], *, user_id: int, has_permission, comment: str = "",
           expected_revision: Optional[int] = None) -> Dict[str, Any]:
    return _advance(db, program_key, "revise", user_id=user_id, has_permission=has_permission, comment=comment,
                    content=content, expected_revision=expected_revision)


def transition(db, program_key: str, action: str, *, user_id: int, has_permission, comment: str = "",
               confirmation: Optional[str] = None, expected_revision: Optional[int] = None) -> Dict[str, Any]:
    if action == "revise" or action not in ACTION_PERMISSION:
        raise ProgramError("TRANSITION", f"unknown workflow action {action!r} (content changes use revise())")
    return _advance(db, program_key, action, user_id=user_id, has_permission=has_permission, comment=comment,
                    confirmation=confirmation, expected_revision=expected_revision)


def approved_revision(db, program_key: str) -> Optional[Dict[str, Any]]:
    """The newest Approved row, and whether later content superseded it (``superseded_by`` row id or None)."""
    rows = history(db, program_key)
    approved = [r for r in rows if r["status"] == APPROVED]
    if not approved:
        return None
    last = dict(approved[-1])
    later = [r for r in rows if r["revision"] > last["revision"] and r["action"] == "revise"]
    last["superseded_by"] = later[0]["id"] if later else None
    return last


# ---- report / PDF (M671) ------------------------------------------------------------------------------------------
def _esc(text: Any) -> str:
    from html import escape

    return escape(str(text if text is not None else ""))


def render_html(db, row: Dict[str, Any]) -> str:
    content = row["content"]
    ready = readiness(db, row["well_id"], content)
    refs = evaluate_references(db, row["well_id"], content)
    approved = row["status"] == APPROVED
    banner = (f"Status: {row['status']} (DrillMaster workflow) - {NOT_SIGNED_NOTE}" if approved else
              f"Status: {row['status']} - NOT APPROVED - {NOT_SIGNED_NOTE}")
    parts = [f"<h1>{_esc(content['title'])}</h1>",
             f"<p><b>{_esc(banner)}</b></p>",
             f"<p>Program {_esc(row['program_key'])} - revision {row['revision']} (content revision "
             f"{row['content_revision']}) - schema {_esc(row['schema_version'])} - content SHA-256 "
             f"{_esc(row['content_sha256'])} - last action {_esc(row['action'])} by {_esc(row['actor_name'])} "
             f"at {_esc(row['created_at'])} UTC</p>",
             f"<p>Well id {row['well_id']}. Procedure type: {_esc(content['procedure_type']) or 'not stated'}.</p>"]
    if content["objective"]:
        parts.append(f"<p>Objective: {_esc(content['objective'])}</p>")
    if ready["blocking"] or ready["warnings"]:
        parts.append("<h2>Warnings</h2><ul>" + "".join(f"<li>BLOCKING: {_esc(b)}</li>" for b in ready["blocking"])
                     + "".join(f"<li>{_esc(w)}</li>" for w in ready["warnings"]) + "</ul>")
    parts.append("<h2>Steps</h2><table border='1' cellspacing='0' cellpadding='3'><tr><th>#</th><th>Phase</th>"
                 "<th>Activity</th><th>Parallel / reminder</th><th>Caution</th><th>Responsible</th><th>Hold</th>"
                 "<th>Calculation references</th><th>Legacy numbers</th></tr>")
    by_step: Dict[int, List[str]] = {}
    for ref in refs:
        label = f" [{ref['label']}]" if ref["label"] else ""
        by_step.setdefault(ref["step"], []).append(
            f"case {ref['case_id']} {ref['method']}{label}: {ref['state']} "
            f"(source freshness: {ref.get('source_freshness', 'NOT ASSESSED')})")
    for number, step in enumerate(content["steps"], 1):
        flags = "; ".join(f"{f['text']}: {f['resolution'] or 'UNRESOLVED'}" for f in step["legacy_flags"])
        parts.append(f"<tr><td>{number}</td><td>{_esc(step['phase'])}</td><td>{_esc(step['activity'])}</td>"
                     f"<td>{_esc(step['parallel'])}</td><td>{_esc(step['caution'])}</td>"
                     f"<td>{_esc(step['responsible'])}</td><td>{'HOLD' if step['hold_point'] else ''}</td>"
                     f"<td>{_esc('; '.join(by_step.get(number, [])))}</td><td>{_esc(flags)}</td></tr>")
    parts.append("</table>")
    if content["checklist"]:
        parts.append("<h2>Checklist</h2><ul>" + "".join(
            f"<li>[{_esc(c['category'])}] {_esc(c['item'])} ({_esc(c['responsible'])})"
            + "".join(f" [legacy {_esc(f['text'])}: {_esc(f['resolution'] or 'UNRESOLVED')}]"
                      for f in c["legacy_flags"]) + "</li>"
            for c in content["checklist"]) + "</ul>")
    if content["hse"]:
        parts.append("<h2>HSE</h2><ul>" + "".join(f"<li>{_esc(h)}</li>" for h in content["hse"]) + "</ul>")
    parts.append("<h2>Workflow history</h2><ul>" + "".join(
        f"<li>r{r['revision']} {_esc(r['action'])} &rarr; {_esc(r['status'])} by {_esc(r['actor_name'])} at "
        f"{_esc(r['created_at'])}{(' - ' + _esc(r['comment'])) if r['comment'] else ''}</li>"
        for r in history(db, row["program_key"]) if r["revision"] <= row["revision"]) + "</ul>")
    parts.append(f"<p><i>{_esc(NOT_SIGNED_NOTE)} Generated by DrillMaster {METHOD_ID} v{METHOD_VERSION}.</i></p>")
    return "<html><body>" + "".join(parts) + "</body></html>"


def export_pdf(db, row: Dict[str, Any], path: str) -> str:
    """Write the program revision ``row`` to ``path`` as PDF (Qt text document; needs a QGuiApplication)."""
    from PySide6.QtGui import QGuiApplication, QPageSize, QPdfWriter, QTextDocument

    if QGuiApplication.instance() is None:
        raise ProgramError("VALIDATION", "PDF export needs a running Qt application")
    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setTitle(f"{row['title']} r{row['revision']}")
    writer.setCreator(f"DrillMaster {METHOD_ID} v{METHOD_VERSION}")
    document = QTextDocument()
    document.setHtml(render_html(db, row))
    document.print_(writer)
    del writer
    return str(path)
