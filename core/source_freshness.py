"""Read-only source freshness for stored results — no silent recalculation or history rewrite.

Revision-linked calculations compare survey and architecture sources within the same well / wellbore lineage.
M130 bit-run cost scenarios and M133 mud evaluations also expose their frozen DDR source records here, using the
method-specific input fingerprint checks (without re-running the engineering method). The same result appears in
Calc History, the Well Workspace, and W14 program-reference evaluation.

* ``CURRENT``        - every linked source remains consistent with the source snapshot used;
* ``SOURCE CHANGED`` - a newer relevant revision exists, or the source record / fingerprint / identity changed;
* ``SOURCE MISSING`` - a named source revision or row no longer exists;
* ``NOT LINKED``     - source freshness cannot be assessed (for example, typed inputs or an incomplete snapshot).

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
DDR_BIT_RUN = "ddr_bit_run"
DDR_MUD_REPORT = "ddr_mud_report"
KIND_LABELS = {SURVEY: "survey", ARCHITECTURE: "architecture", DDR_BIT_RUN: "DDR bit run",
               DDR_MUD_REPORT: "DDR mud report"}
_USES_REFS = ("casing_calculations", "torque_drag_calculations", "calculation_cases")


@dataclass(frozen=True)
class SourceState:
    kind: str                       # survey / architecture revision, or a DDR source record/run key
    revision_id: Any                # legacy field name; identifies the source record (not always a revision)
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


def _assess_ddr_sources(db, entries) -> Dict[str, SourceState]:
    """Assess the frozen DDR input links used by M130 bit-run and M133 mud cases, without replaying engines."""
    from core import calculation_history as ch

    out: Dict[str, SourceState] = {}
    bit_groups = {}
    mud_entries = []
    for entry in entries:
        if entry.table != "calculation_cases":
            continue
        inputs = entry.inputs if isinstance(entry.inputs, dict) else {}
        if entry.method == ch.BIT_RUN_METHOD:
            run = inputs.get("run") if isinstance(inputs, dict) else None
            source_id = (f"{run.get('bit_no')} / rerun {run.get('rerun')}" if isinstance(run, dict) else "")
            if entry.well_id is None:
                out[entry.key] = SourceState(DDR_BIT_RUN, source_id, NOT_LINKED,
                                             "The saved bit-run case has no well scope; DDR freshness not assessed.")
            elif inputs.get("well_id") != entry.well_id or inputs.get("wellbore_id") != entry.wellbore_id:
                out[entry.key] = SourceState(DDR_BIT_RUN, source_id, SOURCE_CHANGED,
                                             "The saved DDR bit-run scope does not match the calculation record; "
                                             "source values were not inspected.")
            else:
                bit_groups.setdefault((entry.well_id, entry.wellbore_id), []).append(entry)
        elif entry.method == ch.MUD_METHOD:
            mud_entries.append(entry)

    if bit_groups:
        from core import bit_runs as br

        for (well_id, wellbore_id), group in bit_groups.items():
            if db is None:
                current = None
                failure = "DDR source was not re-read because no database is available; freshness not assessed"
            else:
                try:
                    current = br.load_runs(db, well_id, wellbore_id)
                except Exception as exc:  # silent-ok: expose the source-read failure in the Sources tooltip; never CURRENT
                    current = None
                    failure = (f"DDR bit-run source could not be read ({type(exc).__name__}: {exc}); "
                               "freshness not assessed")
                else:
                    failure = ""
            for entry in group:
                inputs = entry.inputs if isinstance(entry.inputs, dict) else {}
                run = inputs.get("run") if isinstance(inputs.get("run"), dict) else {}
                source_id = f"{run.get('bit_no')} / rerun {run.get('rerun')}"
                if current is None:
                    out[entry.key] = SourceState(DDR_BIT_RUN, source_id, NOT_LINKED, failure)
                    continue
                from core import bit_runs as br

                result = br.assess_source_snapshot(inputs, current, expected_well_id=entry.well_id,
                                                   expected_wellbore_id=entry.wellbore_id)
                state = NOT_LINKED if result["state"] == "NOT ASSESSED" else result["state"]
                out[entry.key] = SourceState(DDR_BIT_RUN, source_id, state, result["text"])

    if mud_entries:
        try:
            from core import mud_engineering as me

            assessments = me.source_assessments(
                db, [(entry.inputs if isinstance(entry.inputs, dict) else {}, entry.well_id) for entry in mud_entries])
        except Exception as exc:  # silent-ok: expose the source-read failure in the Sources tooltip; never CURRENT
            assessments = [{"state": NOT_LINKED, "source_id": None,
                            "text": f"DDR mud-report source could not be read ({type(exc).__name__}: {exc}); "
                                    "freshness not assessed"} for _entry in mud_entries]
        for entry, result in zip(mud_entries, assessments):
            out[entry.key] = SourceState(DDR_MUD_REPORT, result.get("source_id"), result["state"], result["text"])
    return out


def assess_many(db, entries) -> Dict[str, Freshness]:
    """entry.key -> Freshness for every entry (batched revision lookups plus scoped DDR source checks)."""
    entries = list(entries)
    refs_by_key = {e.key: source_refs(e) for e in entries}
    every = [ref for refs in refs_by_key.values() for ref in refs]
    rows: Dict[str, Dict[int, Dict[str, Any]]] = {}
    if every and db is not None:
        with db.session_scope() as session:
            rows = _load(session, every)
    ddr = _assess_ddr_sources(db, entries)
    out: Dict[str, Freshness] = {}
    for entry in entries:
        refs = refs_by_key[entry.key]
        states = tuple([_assess_ref(rows.get(kind, {}), kind, rid) for kind, rid in refs] +
                       ([ddr[entry.key]] if entry.key in ddr else []))
        worst = max((s.state for s in states), key=SEVERITY.__getitem__, default=NOT_LINKED)
        out[entry.key] = Freshness(worst, states)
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
