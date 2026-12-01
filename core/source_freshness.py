"""Phase 2: source freshness of stored results — is the source revision a result used still the newest one?

A stored calculation (casing run, torque & drag run, calculation case, well architecture revision) may name the
source revision it was computed from: a survey revision (``calculation_history.survey_ref`` / the architecture
revision's ``survey_revision_id``) or a well architecture revision (``calculation_history.architecture_ref``).
This module compares that revision with the revisions of the same kind that exist NOW for the same well:

* ``CURRENT``        - every named source revision is still the highest-numbered revision of its kind for the well;
* ``SOURCE CHANGED`` - a newer revision of that kind exists for the same wellbore (or at well level). The text says whether the newer revision descends
  from the one used (a correction / append of it) or is on another branch, so the engineer can judge it;
* ``SOURCE MISSING`` - the named revision no longer exists (deleted with its well, or never stored);
* ``NOT LINKED``     - the result names no source revision (typed inputs): freshness cannot be assessed.

Read-only. Nothing is recalculated, re-pointed or marked: a changed source is shown, and re-running stays an
explicit user action (Calc History > Recalculate / Save recalculation), which creates a NEW linked record.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Tuple

CURRENT = "CURRENT"
SOURCE_CHANGED = "SOURCE CHANGED"
SOURCE_MISSING = "SOURCE MISSING"
NOT_LINKED = "NOT LINKED"
SEVERITY = {NOT_LINKED: 0, CURRENT: 1, SOURCE_CHANGED: 2, SOURCE_MISSING: 3}

SURVEY = "survey_revisions"
ARCHITECTURE = "well_architecture_revisions"
KIND_LABELS = {SURVEY: "survey", ARCHITECTURE: "architecture"}
_USES_REFS = ("casing_calculations", "torque_drag_calculations", "calculation_cases")


@dataclass(frozen=True)
class SourceState:
    kind: str                       # SURVEY | ARCHITECTURE
    revision_id: int
    state: str
    text: str


@dataclass(frozen=True)
class Freshness:
    state: str
    sources: Tuple[SourceState, ...] = field(default_factory=tuple)

    @property
    def short(self) -> str:
        """Table cell text: the state plus the changed kinds."""
        if self.state in (SOURCE_CHANGED, SOURCE_MISSING):
            kinds = sorted({KIND_LABELS[s.kind] for s in self.sources if s.state == self.state})
            return f"{self.state} ({', '.join(kinds)})"
        return self.state

    @property
    def text(self) -> str:
        if not self.sources:
            return "NOT LINKED — the result names no source revision (typed inputs); freshness not assessed."
        return " ".join(s.text for s in self.sources)


def source_refs(entry) -> List[Tuple[str, int]]:
    """(kind, revision id) pairs the stored result names, in a fixed order (survey first)."""
    from core import calculation_history as ch

    refs: List[Tuple[str, int]] = []
    inputs = entry.inputs or {}
    if entry.table in _USES_REFS:
        survey = ch.survey_ref(inputs) if entry.table != "casing_calculations" else None
        arch = ch.architecture_ref(inputs) if entry.table != "torque_drag_calculations" else None
        if survey is not None:
            refs.append((SURVEY, survey))
        if arch is not None:
            refs.append((ARCHITECTURE, arch))
    elif entry.table == ARCHITECTURE:
        value = inputs.get("survey_revision_id")
        if isinstance(value, int) and not isinstance(value, bool):
            refs.append((SURVEY, value))
    return refs


def _models():
    from core import database as d

    return {SURVEY: d.SurveyRevision, ARCHITECTURE: d.WellArchitectureRevision}


def _load(session, refs: Iterable[Tuple[str, int]]) -> Dict[str, Dict[int, Dict[str, Any]]]:
    """Every revision row of the kinds and wells involved: kind -> id -> {well_id, wellbore_id, revision, parent}."""
    models = _models()
    wanted: Dict[str, set] = {}
    for kind, rid in refs:
        wanted.setdefault(kind, set()).add(rid)
    rows: Dict[str, Dict[int, Dict[str, Any]]] = {}
    for kind, ids in wanted.items():
        model = models[kind]
        used = session.query(model.id, model.well_id).filter(model.id.in_(sorted(ids))).all()
        wells = sorted({w for _i, w in used})
        rows[kind] = {}
        if not wells:
            continue
        query = session.query(model.id, model.well_id, model.wellbore_id, model.revision, model.parent_id)
        for rid, well, wellbore, number, parent in query.filter(model.well_id.in_(wells)):
            rows[kind][rid] = {"well_id": well, "wellbore_id": wellbore, "revision": number, "parent_id": parent}
    return rows


def _descends(rows: Dict[int, Dict[str, Any]], child: int, ancestor: int) -> bool:
    seen = set()
    while child is not None and child not in seen:
        if child == ancestor:
            return True
        seen.add(child)
        child = (rows.get(child) or {}).get("parent_id")
    return False


def _same_bore(used: Optional[int], other: Optional[int]) -> bool:
    """A revision of ANOTHER wellbore of the same well is not a newer source; a revision without a wellbore (well
    level) is, and a used revision without a wellbore is compared with every revision of the well."""
    return used is None or other is None or used == other


def _assess_ref(rows: Dict[int, Dict[str, Any]], kind: str, rid: int) -> SourceState:
    label = KIND_LABELS[kind]
    used = rows.get(rid)
    if used is None:
        return SourceState(kind, rid, SOURCE_MISSING, f"The {label} revision id {rid} it used no longer exists.")
    newer = sorted(((r["revision"], i) for i, r in rows.items()
                    if r["well_id"] == used["well_id"] and r["revision"] > used["revision"]
                    and _same_bore(used["wellbore_id"], r["wellbore_id"])))
    if not newer:
        return SourceState(kind, rid, CURRENT, f"Uses {label} revision {used['revision']} (the newest).")
    latest_number, latest_id = newer[-1]
    relation = ("a correction / continuation of the one used" if _descends(rows, latest_id, rid)
                else "on another branch, not derived from the one used")
    return SourceState(kind, rid, SOURCE_CHANGED,
                       f"Uses {label} revision {used['revision']}; {len(newer)} newer revision(s) exist, the newest "
                       f"is revision {latest_number} ({relation}). The stored result was NOT recalculated: review "
                       "it and re-run explicitly if the change matters.")


def assess_many(db, entries) -> Dict[str, Freshness]:
    """entry.key -> Freshness for every entry (one query per revision kind)."""
    entries = list(entries)
    refs_by_key = {e.key: source_refs(e) for e in entries}
    every = [ref for refs in refs_by_key.values() for ref in refs]
    rows: Dict[str, Dict[int, Dict[str, Any]]] = {}
    if every and db is not None:
        with db.session_scope() as session:
            rows = _load(session, every)
    out: Dict[str, Freshness] = {}
    for key, refs in refs_by_key.items():
        states = tuple(_assess_ref(rows.get(kind, {}), kind, rid) for kind, rid in refs)
        worst = max((s.state for s in states), key=SEVERITY.__getitem__, default=NOT_LINKED)
        out[key] = Freshness(worst, states)
    return out


def assess(db, entry) -> Freshness:
    return assess_many(db, [entry])[entry.key]


def summary(freshness: Dict[str, Freshness]) -> Dict[str, int]:
    counts = {state: 0 for state in SEVERITY}
    for item in freshness.values():
        counts[item.state] += 1
    return counts


def latest_revision_id(db, kind: str, well_id: Optional[int]) -> Optional[int]:
    """The highest-numbered revision id of ``kind`` for the well (None when the well has none)."""
    if db is None or well_id is None:
        return None
    model = _models()[kind]
    with db.session_scope() as session:
        row = session.query(model.id).filter(model.well_id == well_id).order_by(model.revision.desc()).first()
        return row[0] if row else None
