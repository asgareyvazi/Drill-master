"""Read-only source freshness for stored results — no silent recalculation or history rewrite.

Revision-linked calculations compare survey, architecture and directional-plan sources within their supported
well / wellbore / plan lineage. M130 bit-run cost scenarios, M133 mud evaluations and M314 DDR hydraulics checks
expose their frozen DDR source records here, using method-specific source checks without re-running the engineering
method. Structured M70 case-lineage links are checked against D87 content fingerprints where the source table has
an identity contract; a missing, replaced, changed or foreign source is distinguished, while legacy timestamp-only
and unsupported source types stay NOT LINKED. The same canonical results appear in Calc History, the Well Workspace
and W14.

* ``CURRENT``        - every source reference recognized by this service was assessable and matched its pin; this is
  not a claim that every engineering input has a source link;
* ``SOURCE CHANGED`` - a newer relevant revision exists or a pinned source's content changed;
* ``SOURCE REPLACED`` - a source id now resolves to a record created after the immutable lineage link;
* ``SOURCE FOREIGN`` - a source record or wellbore belongs to a different well / wellbore;
* ``SOURCE MISSING`` - a named source revision or row no longer exists;
* ``NOT LINKED``     - source freshness cannot be assessed (typed inputs, unsupported source identity, or an
  incomplete snapshot). A legacy timestamp-only lineage link is not called CURRENT.

Read-only. Nothing is recalculated, re-pointed or marked: a changed source is shown, and re-running stays an
explicit user action (Calc History > Recalculate / Save recalculation), which creates a NEW linked record.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Tuple

CURRENT = "CURRENT"
SOURCE_CHANGED = "SOURCE CHANGED"
SOURCE_MISSING = "SOURCE MISSING"
SOURCE_REPLACED = "SOURCE REPLACED"
SOURCE_FOREIGN = "SOURCE FOREIGN"
NOT_LINKED = "NOT LINKED"
# CURRENT is only the aggregate result when every named source was assessable and matched. A known stale finding
# outranks an unassessed source, but NOT LINKED outranks CURRENT so partial evidence is never reported as all-current.
SEVERITY = {CURRENT: 0, NOT_LINKED: 1, SOURCE_CHANGED: 2, SOURCE_REPLACED: 3,
            SOURCE_FOREIGN: 4, SOURCE_MISSING: 5}

SURVEY = "survey_revisions"
ARCHITECTURE = "well_architecture_revisions"
DIRECTIONAL_PLAN = "directional_plan_revisions"
DDR_BIT_RUN = "ddr_bit_run"
DDR_MUD_REPORT = "ddr_mud_report"
DDR_HYDRAULICS = "ddr_hydraulics"
CALCULATION_LINK = "calculation_source_link"
KIND_LABELS = {SURVEY: "survey", ARCHITECTURE: "architecture", DIRECTIONAL_PLAN: "directional plan",
               DDR_BIT_RUN: "DDR bit run", DDR_MUD_REPORT: "DDR mud report",
               DDR_HYDRAULICS: "DDR hydraulics", CALCULATION_LINK: "lineage"}
_USES_REFS = ("casing_calculations", "torque_drag_calculations", "calculation_cases")


@dataclass(frozen=True)
class SourceState:
    kind: str                       # survey / architecture / plan revision, DDR source, or structured lineage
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
        if self.state in (SOURCE_CHANGED, SOURCE_REPLACED, SOURCE_FOREIGN, SOURCE_MISSING):
            kinds = sorted({KIND_LABELS.get(s.kind, s.kind) for s in self.sources if s.state == self.state})
            return f"{self.state} ({', '.join(kinds)})"
        return self.state

    @property
    def text(self) -> str:
        if not self.sources:
            return "NOT LINKED — the result names no source revision (typed inputs); freshness not assessed."
        return " ".join(s.text for s in self.sources)


def _reference_id(value) -> Optional[int]:
    if isinstance(value, dict):
        value = value.get("value")
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def source_refs(entry) -> List[Tuple[str, int]]:
    """(kind, record id) pairs the stored result names, in a fixed order (survey first)."""
    from core import calculation_history as ch

    refs: List[Tuple[str, int]] = []
    inputs = entry.inputs if isinstance(entry.inputs, dict) else {}
    if entry.table in _USES_REFS:
        survey = ch.survey_ref(inputs) if entry.table != "casing_calculations" else None
        arch = ch.architecture_ref(inputs) if entry.table != "torque_drag_calculations" else None
        if survey is not None:
            refs.append((SURVEY, survey))
        if arch is not None:
            refs.append((ARCHITECTURE, arch))
        if entry.table == "calculation_cases":
            plan = ch.plan_ref(inputs)
            if plan is not None:
                refs.append((DIRECTIONAL_PLAN, plan))
    elif entry.table == ARCHITECTURE:
        value = _reference_id(inputs.get("survey_revision_id"))
        if value is not None:
            refs.append((SURVEY, value))
    elif entry.table == DIRECTIONAL_PLAN:
        tie_in = inputs.get("tie_in") if isinstance(inputs.get("tie_in"), dict) else {}
        value = _reference_id(tie_in.get("survey_revision_id"))
        if value is not None:
            refs.append((SURVEY, value))
    return refs


def _models():
    from core import database as d

    return {SURVEY: d.SurveyRevision, ARCHITECTURE: d.WellArchitectureRevision,
            DIRECTIONAL_PLAN: d.DirectionalPlanRevision}


def _load(session, refs: Iterable[Tuple[str, int]]) -> Dict[str, Dict[int, Dict[str, Any]]]:
    """Rows for referenced revisions and their comparable lineage: kind -> id -> scope / revision / parent."""
    models = _models()
    wanted: Dict[str, set] = {}
    for kind, rid in refs:
        wanted.setdefault(kind, set()).add(rid)
    rows: Dict[str, Dict[int, Dict[str, Any]]] = {}
    for kind, ids in wanted.items():
        model = models[kind]
        rows[kind] = {}
        if kind == DIRECTIONAL_PLAN:
            used = (session.query(model.id, model.plan_key).filter(model.id.in_(sorted(ids))).all())
            keys = sorted({key for _rid, key in used if key})
            if not keys:
                continue
            query = session.query(model.id, model.well_id, model.wellbore_id, model.revision, model.parent_id,
                                  model.plan_key, model.results)
            for rid, well, wellbore, number, parent, plan_key, results in query.filter(model.plan_key.in_(keys)):
                result_sha = results.get("result_sha256") if isinstance(results, dict) else None
                rows[kind][rid] = {"well_id": well, "wellbore_id": wellbore, "revision": number,
                                   "parent_id": parent, "plan_key": plan_key, "result_sha256": result_sha}
            continue
        used = session.query(model.id, model.well_id).filter(model.id.in_(sorted(ids))).all()
        wells = sorted({w for _i, w in used})
        if not wells:
            continue
        if kind == SURVEY:
            query = session.query(model.id, model.well_id, model.wellbore_id, model.revision, model.parent_id,
                                  model.stations_sha256)
            for rid, well, wellbore, number, parent, stations_sha in query.filter(model.well_id.in_(wells)):
                rows[kind][rid] = {"well_id": well, "wellbore_id": wellbore, "revision": number,
                                   "parent_id": parent, "stations_sha256": stations_sha}
        else:
            query = session.query(model.id, model.well_id, model.wellbore_id, model.revision, model.parent_id)
            for rid, well, wellbore, number, parent in query.filter(model.well_id.in_(wells)):
                rows[kind][rid] = {"well_id": well, "wellbore_id": wellbore, "revision": number,
                                   "parent_id": parent}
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


def _plan_pin(entry) -> Tuple[Optional[str], Optional[int], Optional[str]]:
    """Stored M368 plan identity (key, revision, results SHA) when the case recorded it."""
    inputs = entry.inputs if isinstance(entry.inputs, dict) else {}

    def value(key):
        raw = inputs.get(key)
        return raw.get("value") if isinstance(raw, dict) else raw

    plan_key = value("plan_key")
    revision = value("plan_revision")
    results_sha = value("plan_result_sha256")
    snapshot = inputs.get("snapshot")
    snapshot = snapshot.get("value") if isinstance(snapshot, dict) else None
    plan = snapshot.get("plan") if isinstance(snapshot, dict) else None
    if isinstance(plan, dict):
        plan_key = plan_key or plan.get("plan_key")
        revision = revision if revision is not None else plan.get("revision")
        results_sha = results_sha or plan.get("result_sha256")
    revision = revision if isinstance(revision, int) and not isinstance(revision, bool) else None
    plan_key = plan_key if isinstance(plan_key, str) and plan_key else None
    results_sha = results_sha if isinstance(results_sha, str) and results_sha else None
    return plan_key, revision, results_sha


def _survey_pin(entry) -> Optional[str]:
    inputs = entry.inputs if isinstance(entry.inputs, dict) else {}
    if entry.table == DIRECTIONAL_PLAN:
        tie = inputs.get("tie_in") if isinstance(inputs.get("tie_in"), dict) else {}
        value = tie.get("survey_sha256")
    else:
        value = inputs.get("survey_stations_sha256")
        value = value.get("value") if isinstance(value, dict) else value
        if not value and entry.table in ("torque_drag_calculations", "calculation_cases"):
            source = inputs.get("survey_source") if isinstance(inputs.get("survey_source"), dict) else {}
            value = source.get("stations_sha256")
        if not value and entry.table == "calculation_cases":
            snapshot = inputs.get("snapshot")
            snapshot = snapshot.get("value") if isinstance(snapshot, dict) else None
            survey = snapshot.get("survey") if isinstance(snapshot, dict) else None
            value = survey.get("stations_sha256") if isinstance(survey, dict) else None
    return value if isinstance(value, str) and value else None


def _assess_ref(rows: Dict[int, Dict[str, Any]], kind: str, rid: int, entry=None) -> SourceState:
    label = KIND_LABELS[kind]
    used = rows.get(rid)
    if used is None:
        return SourceState(kind, rid, SOURCE_MISSING, f"The {label} revision id {rid} it used no longer exists.")
    if entry is not None:
        target_well, target_bore = entry.well_id, entry.wellbore_id
        if target_well is not None and used["well_id"] != target_well:
            return SourceState(kind, rid, SOURCE_FOREIGN,
                               f"The {label} revision id {rid} belongs to well {used['well_id']}; the calculation "
                               f"is scoped to well {target_well}.")
        if (target_bore is not None and used["wellbore_id"] is not None and
                target_bore != used["wellbore_id"]):
            return SourceState(kind, rid, SOURCE_FOREIGN,
                               f"The {label} revision id {rid} belongs to wellbore {used['wellbore_id']}; the "
                               f"calculation is scoped to wellbore {target_bore}.")
    if kind == SURVEY and entry is not None:
        pin = _survey_pin(entry)
        if pin and used.get("stations_sha256") and pin != used["stations_sha256"]:
            return SourceState(kind, rid, SOURCE_CHANGED,
                               f"Survey revision id {rid} no longer matches the stations SHA-256 captured with the "
                               "calculation; the stored result was NOT recalculated.")
    if kind == DIRECTIONAL_PLAN and entry is not None:
        expected_key, expected_revision, expected_hash = _plan_pin(entry)
        if ((expected_key and used.get("plan_key") != expected_key) or
                (expected_revision is not None and used["revision"] != expected_revision)):
            return SourceState(kind, rid, SOURCE_REPLACED,
                               f"Directional plan revision id {rid} no longer identifies the plan revision captured "
                               "with the calculation; the stored result was not changed.")
        if expected_hash and used.get("result_sha256") and expected_hash != used["result_sha256"]:
            return SourceState(kind, rid, SOURCE_CHANGED,
                               f"Directional plan revision id {rid} no longer matches the plan-results SHA-256 "
                               "captured with the calculation; the stored result was NOT recalculated.")
    if kind == DIRECTIONAL_PLAN:
        plan_key = used.get("plan_key")
        newer = sorted(((r["revision"], i) for i, r in rows.items()
                        if r.get("plan_key") == plan_key and r["well_id"] == used["well_id"]
                        and r["revision"] > used["revision"]
                        and _same_bore(used["wellbore_id"], r["wellbore_id"])))
    else:
        newer = sorted(((r["revision"], i) for i, r in rows.items()
                        if r["well_id"] == used["well_id"] and r["revision"] > used["revision"]
                        and _same_bore(used["wellbore_id"], r["wellbore_id"])))
    if not newer:
        return SourceState(kind, rid, CURRENT, f"Uses {label} revision {used['revision']} (the newest).")
    latest_number, latest_id = newer[-1]
    if kind == DIRECTIONAL_PLAN:
        relation = ("a later revision of the same plan" if _descends(rows, latest_id, rid)
                    else "a later revision on another branch of the same plan")
        return SourceState(kind, rid, SOURCE_CHANGED,
                           f"Uses directional plan revision {used['revision']}; {len(newer)} newer revision(s) of "
                           f"that plan exist, the newest is revision {latest_number} ({relation}). The stored result "
                           "was NOT recalculated: review it and re-run explicitly if the change matters.")
    relation = ("a correction / continuation of the one used" if _descends(rows, latest_id, rid)
                else "on another branch, not derived from the one used")
    return SourceState(kind, rid, SOURCE_CHANGED,
                       f"Uses {label} revision {used['revision']}; {len(newer)} newer revision(s) exist, the newest "
                       f"is revision {latest_number} ({relation}). The stored result was NOT recalculated: review "
                       "it and re-run explicitly if the change matters.")


def _assess_ddr_sources(db, entries) -> Dict[str, SourceState]:
    """Assess frozen M130/M133/M314 DDR sources without replaying engineering methods."""
    from core import calculation_history as ch

    out: Dict[str, SourceState] = {}
    bit_groups = {}
    mud_entries = []
    hydraulics_entries = []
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
        elif entry.method == "m314.ddr_bit_hydraulics_check":
            hydraulics_entries.append(entry)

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

    if hydraulics_entries:
        try:
            from core import ddr_hydraulics_check as hc

            assessments = hc.source_assessments(db, hydraulics_entries)
        except Exception as exc:  # silent-ok: expose source-read failure; never report CURRENT
            assessments = {entry.key: {"state": NOT_LINKED, "source_id": None,
                                       "text": f"DDR mud rows for M314 could not be read ({type(exc).__name__}: "
                                               f"{exc}); freshness not assessed"} for entry in hydraulics_entries}
        for entry in hydraulics_entries:
            result = assessments.get(entry.key, {"state": NOT_LINKED, "source_id": None,
                                                   "text": "M314 source rows were not assessed."})
            out[entry.key] = SourceState(DDR_HYDRAULICS, result.get("source_id"), result["state"], result["text"])
    return out


def _source_link_state(link, source, entry, *, model_registered: bool, identity_supported: bool) -> SourceState:
    """Assess one immutable calculation-source link without replaying either calculation."""
    from core import record_identity

    table = str(link.source_table or "")
    key = f"{table}:{link.source_id}"
    if not model_registered:
        return SourceState(CALCULATION_LINK, key, NOT_LINKED,
                           f"Lineage source {key} uses an unregistered record type; its existence and freshness "
                           "cannot be assessed.")
    if source is None:
        return SourceState(CALCULATION_LINK, key, SOURCE_MISSING,
                           f"Lineage source {key} no longer exists; the saved calculation copy was not changed.")

    # Scope ownership can be checked even when the source table has no fingerprint contract. Do that first so a
    # known cross-well / cross-wellbore link is not hidden by the separate NOT LINKED content-freshness result.
    target_well = entry.well_id
    source_well = getattr(source, "well_id", None)
    linked_well = link.source_well_id
    if ((target_well is not None and source_well is not None and source_well != target_well) or
            (linked_well is not None and target_well is not None and linked_well != target_well)):
        owner = (f"belongs to well {source_well}" if source_well is not None
                 else f"was recorded as belonging to well {linked_well}")
        return SourceState(CALCULATION_LINK, key, SOURCE_FOREIGN,
                           f"Lineage source {key} {owner}; the calculation is scoped to well {target_well}. "
                           "Foreign-well sources are not treated as current.")
    if linked_well is not None and source_well != linked_well:
        return SourceState(CALCULATION_LINK, key, SOURCE_CHANGED,
                           f"Lineage source {key} no longer has the well identity recorded with the link.")
    if target_well is not None and source_well is None and hasattr(source, "well_id"):
        return SourceState(CALCULATION_LINK, key, NOT_LINKED,
                           f"Lineage source {key} has no well identity; same-well freshness not assessed.")

    source_bore = getattr(source, "wellbore_id", None)
    linked_bore = link.source_wellbore_id
    if (target_well is not None and entry.wellbore_id is not None and source_bore is not None and
            source_bore != entry.wellbore_id):
        return SourceState(CALCULATION_LINK, key, SOURCE_FOREIGN,
                           f"Lineage source {key} belongs to wellbore {source_bore}; the calculation is scoped to "
                           f"wellbore {entry.wellbore_id}.")
    if linked_bore != source_bore:
        return SourceState(CALCULATION_LINK, key, SOURCE_CHANGED,
                           f"Lineage source {key} no longer has the wellbore identity recorded with the link.")
    if (entry.wellbore_id is not None and source_bore is None and hasattr(source, "wellbore_id")):
        return SourceState(CALCULATION_LINK, key, NOT_LINKED,
                           f"Lineage source {key} has no wellbore identity; wellbore-specific freshness not assessed.")
    if not identity_supported:
        return SourceState(CALCULATION_LINK, key, NOT_LINKED,
                           f"Lineage source {key} exists and its recorded scope is consistent, but its record type has "
                           "no supported content-identity contract; content freshness not assessed.")

    linked_at, created_at = link.created_at, getattr(source, "created_at", None)
    created_after_link = (created_at is not None and linked_at is not None and created_at > linked_at)
    identity = record_identity.compare(table, link.source_fingerprint, source)
    if created_after_link:
        return SourceState(CALCULATION_LINK, key, SOURCE_REPLACED,
                           f"Lineage source {key} was created after the immutable link; the old source id was "
                           "replaced/reused. The saved calculation retains its snapshot.")
    if identity == record_identity.DIFFERENT:
        return SourceState(CALCULATION_LINK, key, SOURCE_CHANGED,
                           f"Lineage source {key} no longer matches its pinned content fingerprint; its content "
                           "changed or the id was reused. The saved calculation was not recalculated.")
    if identity == record_identity.MATCH:
        return SourceState(CALCULATION_LINK, key, CURRENT,
                           f"Lineage source {key} matches the immutable content fingerprint captured with the link.")
    if identity == record_identity.NOT_PINNED:
        return SourceState(CALCULATION_LINK, key, NOT_LINKED,
                           f"Lineage source {key} is a legacy timestamp-only link without a content fingerprint; "
                           "freshness not assessed.")
    return SourceState(CALCULATION_LINK, key, NOT_LINKED,
                       f"Lineage source {key} has no supported content-identity contract; freshness not assessed.")


def _assess_calculation_links(db, entries) -> Dict[str, Tuple[SourceState, ...]]:
    """Assess structured M70 lineage for cases whose source rows have a D87 identity contract."""
    cases = [entry for entry in entries if entry.table == "calculation_cases"]
    if not cases or db is None:
        return {}
    from core import database as d
    from core import record_identity

    by_table = {mapper.class_.__tablename__: mapper.class_ for mapper in d.Base.registry.mappers}
    out: Dict[str, Tuple[SourceState, ...]] = {}
    with db.session_scope() as session:
        from core.database import CalculationSourceLink

        links = (session.query(CalculationSourceLink).filter(
            CalculationSourceLink.case_id.in_(sorted({entry.record_id for entry in cases})))
            .order_by(CalculationSourceLink.id).all())
        case_by_id = {entry.record_id: entry for entry in cases}
        grouped: Dict[str, set] = {}
        for link in links:
            grouped.setdefault(str(link.source_table or ""), set()).add(link.source_id)
        source_rows = {}
        for table, ids in grouped.items():
            model = by_table.get(table)
            if model is None:
                continue
            source_rows[table] = {row.id: row for row in session.query(model).filter(model.id.in_(sorted(ids))).all()}
        for link in links:
            entry = case_by_id.get(link.case_id)
            if entry is None:
                continue
            table = str(link.source_table or "")
            source = source_rows.get(table, {}).get(link.source_id)
            state = _source_link_state(link, source, entry, model_registered=table in by_table,
                                       identity_supported=table in record_identity.IDENTITY_COLUMNS)
            out.setdefault(entry.key, tuple())
            out[entry.key] += (state,)
    return out


def assess_many(db, entries) -> Dict[str, Freshness]:
    """entry.key -> Freshness for every entry (batched revision, DDR, and structured-lineage checks)."""
    entries = list(entries)
    refs_by_key = {e.key: source_refs(e) for e in entries}
    every = [ref for refs in refs_by_key.values() for ref in refs]
    rows: Dict[str, Dict[int, Dict[str, Any]]] = {}
    if every and db is not None:
        with db.session_scope() as session:
            rows = _load(session, every)
    ddr = _assess_ddr_sources(db, entries)
    links = _assess_calculation_links(db, entries)
    out: Dict[str, Freshness] = {}
    for entry in entries:
        refs = refs_by_key[entry.key]
        states = tuple([_assess_ref(rows.get(kind, {}), kind, rid, entry) for kind, rid in refs] +
                       list(links.get(entry.key, ())) +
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


def latest_revision_id(db, kind: str, well_id: Optional[int], *, plan_key: Optional[str] = None) -> Optional[int]:
    """The highest-numbered revision id of a survey / architecture kind for the well, or a named plan lineage."""
    if db is None or well_id is None:
        return None
    model = _models()[kind]
    with db.session_scope() as session:
        query = session.query(model.id).filter(model.well_id == well_id)
        if kind == DIRECTIONAL_PLAN:
            if not plan_key:
                raise ValueError("A directional-plan latest-revision lookup requires plan_key.")
            query = query.filter(model.plan_key == plan_key)
        row = query.order_by(model.revision.desc()).first()
        return row[0] if row else None
