"""Application DDR import service, shared by the desktop dialog and certification.

No Qt dependency. Preview/confirmation remains in the dialog; this service is
its sole transactional domain/persistence pathway (not an alternate importer).
"""
import os
from pathlib import Path
import json
import logging
from datetime import date as dt_date
from typing import Optional
from core.value_normalizer import ValueNormalizer
from core.canonical_schema import FIELD_SPECS
from core.text_utils import wrap_text
from core.ddr_continuation import defer_undecided_continuations, preserve_line_breaks
from core.import_review_queue import build_review_queue, queue_summary
from core.import_quality import (
    ImportValidator, find_duplicates, TimeLogValidator, ReviewItem,
    build_review_manifest, restore_missing_review_rows, unresolved_review_items,
)
from core.import_diagnostics import PersistenceIssue, ImportStatus, determine_import_status
from core.import_coverage import summary_line as unmapped_summary_line, unmapped_content_diagnostic

logger = logging.getLogger(__name__)

def _canonical_review_row(payload: dict, *, default_status: str = "REVIEW_REQUIRED") -> dict:
    """Normalize every producer to the shared, lossless ReviewItem shape.

    Persistence producers may only have a row-level ``_source_cells`` map,
    while field mapping has an Excel cell.  Both are retained: ``source_cell``
    is the compact display token and ``source_location`` is the structured
    lineage object used by audits and exports.
    """
    row = dict(payload or {})
    if "row" not in row and row.get("source_row") is not None:
        row["row"] = row["source_row"]
    if "source_location" not in row and row.get("source_cells") is not None:
        row["source_location"] = row["source_cells"]
    location = row.get("source_location")
    if isinstance(location, dict):
        location = dict(location)
        location.setdefault("file", row.get("file") or row.get("source_document", ""))
        location.setdefault("sheet", row.get("sheet", ""))
        if row.get("row"):
            location.setdefault("row", row["row"])
        if row.get("column") not in (None, ""):
            location.setdefault("column", row["column"])
        row["source_location"] = location
    if isinstance(row.get("source_cell"), dict):
        row["source_location"] = row.get("source_location") or row["source_cell"]
        cell_map = row["source_cell"]
        row["source_cell"] = (
            cell_map.get("cell") or cell_map.get("source_cell")
            or "; ".join(str(value) for value in cell_map.values() if value not in (None, ""))
        )
    elif not row.get("source_cell") and isinstance(location, dict):
        # Use a compact cell token for display, while retaining the complete
        # row/table cell map in source_location.
        row["source_cell"] = location.get("cell") or location.get("address") or ""
        if not row["source_cell"] and isinstance(location.get("cells"), dict):
            row["source_cell"] = "; ".join(
                str(value) for value in location["cells"].values() if value not in (None, "")
            )
        if not row["source_cell"]:
            row["source_cell"] = "; ".join(
                str(value) for key, value in location.items()
                if key not in {"file", "sheet", "row", "column", "table"}
                and value not in (None, "")
                and not isinstance(value, (dict, list))
            )
    row.setdefault("source_document", row.get("file", ""))
    field = row.get("field") or row.get("canonical_field") or row.get("target_field", "")
    row["field"] = field
    if not row.get("entity"):
        row["entity"] = "time_log_morning" if "continuation_text" in row else row.get("record_type", "time_log")
    if row.get("entity") == "time_log" and "." in field:
        row["entity"] = field.split(".", 1)[0]
    row.setdefault("detected_table", row.get("entity", ""))
    row.setdefault("expected_type", "canonical value")
    row.setdefault("mapping_method", row.get("extraction_method") or (
        "excel-template" if row.get("sheet") or row.get("file") else "persistence-validation"
    ))
    row.setdefault("classification", row.get("classification") or "review-required")
    row.setdefault("status", default_status)
    row.setdefault("decision", "REVIEW")
    row.setdefault("reason", row.get("message", "Review required"))
    row.setdefault("validation_message", row.get("reason", "Review required"))
    return ReviewItem.from_dict(row).to_dict()


def _enrich_record_reviews(items: list, records: list, entity: str) -> list:
    """Attach table provenance to persistence-generated review rows."""
    indexed = {
        record.get("_source_row"): record
        for record in records or []
        if isinstance(record, dict) and record.get("_source_row") is not None
    }
    for item in items or []:
        record = indexed.get(item.get("source_row"))
        if record is None and isinstance(item.get("source_location"), dict):
            source_cells = item["source_location"].get("cells") or item["source_location"]
            record = next(
                (candidate for candidate in records or []
                 if isinstance(candidate, dict) and candidate.get("_source_cells") == source_cells),
                None,
            )
        if not isinstance(record, dict):
            record = {}
        location = dict(record.get("_source_location") or {})
        location.setdefault("file", record.get("_source_file", ""))
        location.setdefault("sheet", record.get("_source_sheet", ""))
        location.setdefault("row", record.get("_source_row"))
        location.setdefault("cells", record.get("_source_cells", {}))
        item.setdefault("source_location", location)
        item.setdefault("file", record.get("_source_file", ""))
        item.setdefault("sheet", record.get("_source_sheet", ""))
        item.setdefault("source_document", record.get("_source_file", ""))
        item.setdefault("entity", entity)
        item.setdefault("detected_table", entity)
        item.setdefault("mapping_method", "excel-template-table")
        item.setdefault("expected_type", "canonical row")
    return items


def _source_fingerprint(source_snapshot: dict) -> str:
    """Fingerprint source evidence, not mutable review decisions/corrections."""
    import hashlib

    metadata = source_snapshot.get("metadata") or {}
    raw_ir = metadata.get("raw_ir") if isinstance(metadata, dict) else None
    if isinstance(raw_ir, dict) and (raw_ir.get("cell_values") or raw_ir.get("cells")):
        identity = {"raw_ir": raw_ir}
    else:
        # Non-document callers still receive deterministic payload idempotency. The M175 target-well
        # decision is an operator decision, not source evidence: a retry with a fresh decision is the same source.
        # M176: the file-level provenance record (name, SHA-256, rules versions) is evidence about the file,
        # not report content; a renamed copy of the same payload is the same source.
        identity = source_snapshot
        if isinstance(metadata, dict) and {"well_identity_decision", "source_provenance"} & set(metadata):
            identity = dict(source_snapshot, metadata={k: v for k, v in metadata.items()
                                                       if k not in ("well_identity_decision", "source_provenance")})
    encoded = json.dumps(identity, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _strip_unaccepted_review_proposals(extracted: dict) -> None:
    """Fail closed: proposed values require an explicit ACCEPT/CONFIRMED.

    The preview is not the only service caller.  This persistence-boundary
    guard removes rejected and unresolved scalar/table proposals even when a
    caller bypasses the dialog or sends an incomplete review payload.
    """
    metadata = extracted.get("metadata") or {}
    review_rows = metadata.get("review_matrix") or []
    accepted = {"ACCEPT", "CONFIRMED"}
    storage_by_section = {
        "time_log": "time_logs_24h",
        "time_log_morning": "time_logs_morning",
        "survey": "surveys",
        "bha": "bha_components",
        "mud_chemical": "bulk_materials",
        "bop": "bop_components",
        "formation": "formation_data",
        "service": "service_companies",
    }

    def remove_value(record, key, field_path):
        if not isinstance(record, dict):
            return
        record.pop(key, None)
        record.pop(f"{key}_source", None)
        for metadata_key in ("_source_cells", "_source_rows", "_source_columns"):
            values = record.get(metadata_key)
            if isinstance(values, dict):
                values.pop(field_path, None)

    # If any accepted decision exists for the same scalar field, do not let a
    # stale unresolved REVIEW duplicate strip the recovered value. Explicit
    # REJECT/DEFER decisions must still strip.
    accepted_fields = {
        str(item.get("target_field") or item.get("canonical_field") or "")
        for item in review_rows
        if isinstance(item, dict)
        and str(item.get("decision", "REVIEW") or "REVIEW").strip().upper() in accepted
    }

    for item in review_rows:
        if not isinstance(item, dict):
            continue
        decision = str(item.get("decision", "REVIEW") or "REVIEW").strip().upper()
        if decision in accepted:
            continue
        field_path_check = str(item.get("target_field") or item.get("canonical_field") or "")
        if (field_path_check and field_path_check in accepted_fields and "." in field_path_check
                and decision not in {"REJECT", "DEFER", "IGNORED", "IGNORE"}):
            _section, _key = field_path_check.split(".", 1)
            _storage = storage_by_section.get(_section, _section)
            _target = extracted.get(str(item.get("detected_table") or "scalar"))
            if not isinstance(_target, list):
                _target = extracted.get(_storage)
            if not isinstance(_target, list):
                continue
        field_path = str(item.get("target_field") or item.get("canonical_field") or "")
        if "." not in field_path:
            continue
        section, key = field_path.split(".", 1)
        storage = storage_by_section.get(section, section)
        table_name = str(item.get("detected_table") or "scalar")
        source_location = item.get("source_location") if isinstance(item.get("source_location"), dict) else {}
        source_row = item.get("row") or source_location.get("row")
        source_cell = str(item.get("source_cell") or source_location.get("cell") or "")
        source_sheet = str(item.get("sheet") or source_location.get("sheet") or "")

        # Row-oriented review must mutate the canonical row, not a fabricated
        # scalar section with the same dotted field name.
        rows = extracted.get(table_name) if table_name not in {"", "scalar"} else None
        if not isinstance(rows, list):
            rows = extracted.get(storage)
        if isinstance(rows, list):
            matched = []
            for record in rows:
                if not isinstance(record, dict):
                    continue
                source_cells = record.get("_source_cells") or {}
                cell_match = bool(source_cell and source_cells.get(field_path) == source_cell)
                row_match = bool(source_row is not None and record.get("_source_row") == source_row)
                sheet_match = not source_sheet or record.get("_source_sheet") in (None, "", source_sheet)
                if (cell_match or row_match) and sheet_match:
                    matched.append(record)
            if not matched and len(rows) == 1 and table_name == "scalar":
                # Legacy scalar list sections have one record and no row map.
                matched = [record for record in rows if isinstance(record, dict)]
            if not matched and table_name not in {"", "scalar"}:
                # Cannot prove which record owns the proposal: remove that
                # field from every row rather than persist an unreviewed fact.
                matched = [record for record in rows if isinstance(record, dict)]
            for record in matched:
                remove_value(record, key, field_path)
            continue

        section_data = extracted.get(storage)
        if isinstance(section_data, dict):
            remove_value(section_data, key, field_path)


class DDRImportService:
    def __init__(self, db_manager=None, well_id=None):
        self.db = db_manager
        self.well_id = well_id

    def import_records(self, extracted):
        from core.save_outcome import public_status
        result = self._do_import(extracted)
        result["outcome_status"] = public_status(result["status"])
        return result

    def assess_well_identity(self, well_info, session=None):
        """M175: compare the selected well with the well the source names (read-only)."""
        from core.database import Project, Well
        from core.ddr_well_identity import WellRef, assess
        owns_session = session is None
        session = session or self.db.create_session()
        try:
            projects = {row[0]: row[1] for row in session.query(Project.id, Project.name).all()}
            wells = [WellRef(w.id, self._safe_text(w.name, ""), self._safe_text(w.code, ""), w.project_id,
                             self._safe_text(projects.get(w.project_id), ""))
                     for w in session.query(Well).all()]
            selected = next((w for w in wells if self.well_id and w.id == self.well_id), None)
            return assess(selected, well_info or {}, wells, project_count=len(projects))
        finally:
            if owns_session:
                session.close()

    def _find_existing_import_well(self, well_info, session):
        """Read-only lookup: the existing well the source identity resolves to (``None`` when there is none).

        Refuses an ambiguous or self-contradictory identity (:class:`core.ddr_well_identity.WellIdentityRefused`).
        """
        from core.ddr_well_identity import WellIdentityRefused
        assessment = self.assess_well_identity(well_info, session)
        if assessment.refused and (assessment.source_name or assessment.source_code):
            raise WellIdentityRefused(assessment.message, assessment)
        return assessment.matches[0].id if len(assessment.matches) == 1 else None

    def _resolve_import_well(self, well_info, session=None, decision=None):
        """Resolve the import target well under ``ddr-well-identity-v1`` (M175).

        The target is never switched silently: when the source names another well than the selected one, an
        explicit operator ``decision`` (``core.ddr_well_identity.make_decision``) is required and re-validated
        here. A new well is created only from an unambiguous identity - with no well selected and exactly one
        project, or on the explicit ``CREATE_SOURCE_WELL`` choice.
        """
        from core.ddr_well_identity import validate_decision
        owns_session = session is None
        session = session or self.db.create_session()
        try:
            assessment = self.assess_well_identity(well_info, session)
            target, create = validate_decision(assessment, decision)
            if not create:
                self.well_id = target
                return self.well_id
            well_id = self._create_import_well(well_info, assessment, session)
            if owns_session:
                session.commit()
            return well_id
        finally:
            if owns_session:
                session.close()

    def _create_import_well(self, well_info, assessment, session):
        from core.database import Project, Well
        if assessment.selected is not None:
            project_id = assessment.selected.project_id
        else:
            project_ids = [r[0] for r in session.query(Project.id).all()]
            if len(project_ids) != 1:
                raise ValueError("Select a well/project context before importing: project identity is ambiguous")
            project_id = project_ids[0]
        if not project_id:
            raise ValueError("Cannot create imported well: no project exists")
        name, code = assessment.source_name, assessment.source_code
        valid_keys = {c.name for c in Well.__table__.columns}
        values = {k: v for k, v in (well_info or {}).items() if k in valid_keys and k != "id"}
        values.update({"project_id": project_id, "name": name or code})
        if code:
            values["code"] = code
        values = self.db.coerce_model_values(Well, values)
        well = Well(**values)
        session.add(well)
        session.flush()
        self.well_id = well.id
        return well.id


    def _do_import(self, extracted, refresh_ui=True):
        from core.save_outcome import public_status
        result = self._execute_import(extracted, refresh_ui=refresh_ui)
        result["outcome_status"] = public_status(result["status"])
        return result

    def _execute_import(self, extracted: dict, refresh_ui: bool = True) -> dict:
        """Run one import under the data-layer import scope (requires can_import)."""
        from core.authorization import IMPORT_SCOPE, operation_scope
        with operation_scope(IMPORT_SCOPE):
            return self._execute_import_scoped(extracted, refresh_ui)

    def _execute_import_scoped(self, extracted: dict, refresh_ui: bool = True) -> dict:
        """Core import logic with atomic transaction and no fake defaults."""
        from copy import deepcopy
        extracted = deepcopy(extracted)
        source_snapshot = json.loads(json.dumps(extracted, sort_keys=True, default=str))
        source_fingerprint = _source_fingerprint(source_snapshot)
        # A review row dropped between extraction and persistence is not an
        # implicit acceptance. Restore it from the producer-side manifest so
        # the source proposal is stripped and remains auditable as pending.
        restore_missing_review_rows(extracted.get("metadata") or {})
        # Keep the unmodified proposal set in the audit snapshot above, but
        # never let REVIEW/REJECT rows reach ORM construction as canonical facts.
        _strip_unaccepted_review_proposals(extracted)
        # M296: the numeric header fields that reach persistence are classified (number / blank / explicit
        # token / ambiguous); ambiguous values are removed and kept as review items, never interpreted.
        from core import ddr_import_value_states as import_states
        value_state_plan = import_states.prepare(extracted)
        selected_well_id = self.well_id
        results = {
            "imported": 0,
            "failed": 0,
            "details": [],
            "well_id": self.well_id,
            "report_id": None,
            "section_id": None,
            "import_report": None,
            "status": "ACCEPT",
            "review": 0,
            "review_items": [],
            "diagnostics": [],
            "validation_errors": 0,
            "validation_diagnostics": [],
        }
        # Every object created or updated below participates in this one
        # session. Helpers receive it explicitly and only flush for IDs.
        try:
            self.db.assert_import_schema_supported()
        except Exception as schema_exc:
            issue = getattr(schema_exc, "issue", None) or PersistenceIssue.from_exception(
                schema_exc,
                stage="schema.compatibility",
                entity="database",
                operation="verify-before-import",
                status=ImportStatus.PERSISTENCE_ERROR.value,
            )
            results["status"] = ImportStatus.PERSISTENCE_ERROR.value
            results["failed"] = 1
            results["diagnostics"].append(issue.to_dict())
            results["details"].append(f"❌ Import blocked by schema compatibility: {issue.message}")
            return results
        session = self.db.create_session()
        report_id = None
        stage = "validation"

        try:
            # Source identity is checked before validation or well mutation.
            # Review edits can change canonical proposals, but they must not
            # turn a retry of an already-imported source into a new report or
            # a conflicting Well insert.
            # M175: the target well is decided before anything else and never switched silently.
            from core.ddr_well_identity import (CHOOSE_SELECTED, SAME, WELL_IDENTITY_CONTRACT,
                                                WellIdentityRefused, validate_decision)
            identity_metadata = extracted.get("metadata") if isinstance(extracted.get("metadata"), dict) else {}
            identity_decision = identity_metadata.get("well_identity_decision")
            identity = self.assess_well_identity(extracted.get("well_info", {}), session)
            # Idempotency first (read-only): an identical source already imported under the selected well or
            # under the well the source identifies is returned, nothing is written.
            scopes = [w for w in dict.fromkeys(
                [selected_well_id, identity.matches[0].id if len(identity.matches) == 1 else None]) if w]
            previous = None
            for scope in scopes or [None]:
                previous = self.db.find_import_audit(source_fingerprint, session=session, well_id=scope)
                if previous:
                    break
            if not previous:
                try:
                    planned_well_id, create_well = validate_decision(identity, identity_decision)
                except WellIdentityRefused as refusal:
                    results["status"] = ImportStatus.VALIDATION_ERROR.value
                    results["failed"] = 1
                    results["well_identity"] = {"assessment": refusal.assessment.to_dict(),
                                                "decision": identity_decision}
                    results["diagnostics"].append({
                        "stage": "import.well_identity", "entity": "well", "field": "well_info.name",
                        "status": ImportStatus.VALIDATION_ERROR.value, "outcome_status": "INVALID_SOURCE",
                        "message": str(refusal), "contract": WELL_IDENTITY_CONTRACT,
                        "well_identity_status": refusal.assessment.status})
                    results["details"].append(f"❌ {refusal}")
                    return results
                results["well_identity"] = {"assessment": identity.to_dict(), "decision": identity_decision}
            # Overriding the source's well keeps its identity as evidence only: its header values are not
            # written onto the selected well's master data.
            keep_selected_master = bool(isinstance(identity_decision, dict)
                                        and identity_decision.get("choice") == CHOOSE_SELECTED
                                        and identity.status != SAME)
            if previous:
                prior_result = dict(previous["result"])
                prior_result.update(imported=0, reimport=True)
                prior_result["details"] = [
                    "Identical source already imported for well id "
                    f"{prior_result.get('well_id')}; existing report retained without duplicate records - "
                    "nothing saved"
                ]
                self.well_id = prior_result.get("well_id", scopes[0] if scopes else selected_well_id)
                return prior_result

            from core.database import Section
            report_data = extracted.get("daily_report", {})
            quality = ImportValidator.validate_rows([report_data], "daily_report", "Daily Report")
            time_logs = extracted.get("time_logs_24h", []) or []

            # Professional time log validation
            metadata = extracted.get("metadata") if isinstance(extracted.get("metadata"), dict) else {}
            time_validation = TimeLogValidator.validate_logs(
                time_logs, sheet="Time Logs 24H",
                continuation_allowed=bool(metadata.get("continuation_allowed", True)))
            quality.issues.extend(time_validation.issues)

            # Keep every source row through the persistence boundary. Invalid
            # and continuation rows are represented as ReviewItems there;
            # they are never silently filtered out before provenance capture.
            extracted["time_logs_24h"] = time_logs

            duplicate_indexes = set(find_duplicates(time_logs, "time_log"))
            quality.total += time_validation.total
            quality.failed += time_validation.failed
            results["import_report"] = quality.as_dict()
            results["import_report"]["review"].extend((extracted.get("metadata") or {}).get("review_matrix", []))
            results["import_report"]["review"] = [
                _canonical_review_row(item)
                for item in results["import_report"].get("review", [])
            ]
            # The audit retains every accepted/rejected review observation,
            # but public status reflects only decisions that remain pending.
            results["review"] = len(
                unresolved_review_items(results["import_report"].get("review", []))
            )
            results["review_items"].extend(results["import_report"].get("review", []))
            unmapped = (extracted.get("metadata") or {}).get("unmapped_content")
            if unmapped:
                # Informational lineage: never changes status or values.
                results["unmapped_content"] = unmapped
                line = unmapped_summary_line(unmapped)
                if line:
                    results["details"].append(line)

            # Every collected validation error participates in final status.
            # Validation is completed before any destructive/write operation.
            if quality.errors:
                results["validation_errors"] = len(quality.errors)
                results["validation_diagnostics"] = [
                    PersistenceIssue(
                        stage="validation.import",
                        entity=issue.field or "import_record",
                        field=issue.field or "",
                        source={"file": extracted.get("metadata", {}).get("source_file", ""), "sheet": issue.sheet, "row": issue.row},
                        row=issue.row,
                        original_value=issue.value,
                        expected_type="canonical value",
                        operation="validate",
                        message=issue.message,
                        status=ImportStatus.VALIDATION_ERROR.value,
                    ).to_dict()
                    for issue in quality.errors
                ]
                results["diagnostics"].extend(results["validation_diagnostics"])
                results["status"] = ImportStatus.VALIDATION_ERROR.value
                first = quality.errors[:3]
                summary_bits = []
                for issue in first:
                    where = f"{issue.sheet}" + (f" row {issue.row}" if issue.row is not None else "")
                    field = issue.field or "field"
                    val = ""
                    if issue.value not in (None, ""):
                        val = f" (value={issue.value!r})"
                    summary_bits.append(f"{field} @ {where}: {issue.message}{val}")
                extra = "" if len(quality.errors) <= 3 else f" (+{len(quality.errors) - 3} more)"
                results["details"].append(
                    f"❌ Import stopped before persistence: {len(quality.errors)} validation error(s) — "
                    + "; ".join(summary_bits) + extra
                )
                session.rollback()
                return results

            if duplicate_indexes:
                results["details"].append(f"⚠️ Skipped {len(duplicate_indexes)} duplicate time-log rows")

            # Well
            stage = "well"
            wi = extracted.get("well_info", {})
            # Well-level header attributes that live in the report header
            # (LTA days, actual rig days) belong on the Well record too —
            # generic copy, not company-specific.
            _dr_header = extracted.get("daily_report", {}) or {}
            for _wkey in ("lta_day", "actual_rig_days"):
                if (
                    _wkey in _dr_header
                    and _dr_header.get(_wkey) not in (None, "")
                    and _wkey not in wi
                ):
                    wi[_wkey] = _dr_header[_wkey]
            if create_well:
                self._create_import_well(wi, identity, session)
            elif planned_well_id is not None:
                self.well_id = planned_well_id
            results["well_id"] = self.well_id
            if identity.requires_decision:
                self.db._add_mandatory_audit(
                    session, "ddr_well_identity_decision", "well", self.well_id, identity.status,
                    # Compact (the audit detail column holds 500 characters); the full assessment and decision
                    # are part of the ddr_import audit result of the same transaction.
                    json.dumps({"contract": WELL_IDENTITY_CONTRACT, "status": identity.status,
                                "selected": selected_well_id,
                                "source": {"name": identity.source_name[:60], "code": identity.source_code[:40]},
                                "matches": [m.id for m in identity.matches][:5],
                                "choice": identity_decision.get("choice"), "target": self.well_id,
                                "reason": str(identity_decision.get("reason") or "")[:120],
                                "by": str(identity_decision.get("decided_by") or "")[:40],
                                "fingerprint": source_fingerprint[:16]}, ensure_ascii=False, default=str))
            previous = self.db.find_import_audit(source_fingerprint, session=session, well_id=self.well_id)
            if previous:
                prior_result = dict(previous["result"])
                prior_result.update(imported=0, reimport=True)
                prior_result["details"] = ["Identical source already imported; existing report retained without duplicate records"]
                self.well_id = prior_result["well_id"]
                return prior_result

            if wi and keep_selected_master:
                results["details"].append("ℹ️ Well Info: source well header kept as evidence only "
                                          "(imported into the selected well by operator decision)")
            elif wi:
                wi_save = dict(wi)
                wi_save["id"] = self.well_id
                if self.db.save_well(wi_save, session=session):
                    results["details"].append(f"✅ Well Info: {len(wi)} fields (identity resolved via universal aliases)")

            # Wellbore (Schema v3) — attribute ONLY when the source explicitly
            # names one. No wellbore is invented from a rig, a well name, or a
            # section: an ambiguous DDR leaves wellbore_id = NULL ("unknown"),
            # preserving uncertainty over fabricating certainty. A sidetrack
            # name is a distinct wellbore and is never merged into its parent.
            stage = "wellbore"
            wellbore_id = None
            wellbore_name = self._safe_text(
                wi.get("wellbore_name") or wi.get("wellbore"), ""
            )
            if wellbore_name:
                wellbore_type = (
                    "sidetrack"
                    if self._safe_text(wi.get("wellbore_type"), "").lower()
                    == "sidetrack"
                    else "original"
                )
                wellbore_id = self.db.get_or_create_wellbore(
                    self.well_id,
                    wellbore_name,
                    session=session,
                    wellbore_type=wellbore_type,
                )
                if wellbore_id:
                    results["wellbore_id"] = wellbore_id
                    results["details"].append(
                        f"✅ Wellbore '{wellbore_name}' resolved "
                        f"(identity: well + wellbore name)"
                    )

            # Section
            #
            # Section identity is scoped to its wellbore, not just its well.
            # When a wellbore is deterministically known, the same section name
            # under a *different* bore (e.g. an "8-1/2\"" hole drilled in both the
            # original bore and a sidetrack) is a DISTINCT section — reusing the
            # original bore's section would attach this report to the wrong bore
            # and produce a contradictory ownership chain. When no wellbore is
            # known, fall back to (well, name) among the un-attributed sections.
            stage = "section"
            section_name = self._safe_text(wi.get("section_name"), "Imported Section")
            section_id = None

            # Deterministic section identity — never an arbitrary ``.first()``
            # among ambiguous candidates. Same-name sections can legitimately
            # exist under different bores (e.g. an 8-1/2" hole drilled in both
            # the original bore and a sidetrack), so picking one by row order
            # could attach this report to the wrong bore.
            candidates = (
                session.query(Section)
                .filter(
                    Section.well_id == self.well_id,
                    Section.name == section_name,
                )
                .all()
            )
            existing = None
            adopt_null = False
            if wellbore_id:
                # 1) an exact section already owned by this bore (unique by the
                #    persistence invariants) wins outright.
                owned = [s for s in candidates if s.wellbore_id == wellbore_id]
                if owned:
                    existing = owned[0]
                else:
                    # 2) otherwise adopt an un-attributed (NULL-scope) same-name
                    #    section ONLY when exactly one exists — two NULL
                    #    candidates are ambiguous and must not be guessed.
                    null_sections = [s for s in candidates if s.wellbore_id is None]
                    if len(null_sections) == 1:
                        existing = null_sections[0]
                        adopt_null = True
                    # len(null_sections) >= 2 → ambiguous: fall through to create
                    # a fresh, unambiguous section owned by this bore.
            else:
                # Unknown bore: only an un-attributed same-name section can
                # match, and only when it is unique.
                null_sections = [s for s in candidates if s.wellbore_id is None]
                if len(null_sections) == 1:
                    existing = null_sections[0]

            if existing:
                section_id = existing.id
                # Backfill wellbore_id only when we now have a deterministic
                # attribution and the section had none — never overwrite an
                # existing, possibly different, wellbore assignment.
                if wellbore_id and adopt_null and existing.wellbore_id is None:
                    existing.wellbore_id = wellbore_id
            else:
                dr_data = extracted.get("daily_report", {})
                depth_from = ValueNormalizer.to_float(dr_data.get("depth_0000"))
                depth_to = ValueNormalizer.to_float(dr_data.get("depth_2400"))
                new_section = Section(
                    well_id=self.well_id,
                    wellbore_id=wellbore_id,
                    name=section_name,
                    code=self._safe_text(wi.get("section_code"), ""),
                    depth_from=depth_from,
                    depth_to=depth_to,
                )
                session.add(new_section)
                session.flush()
                section_id = new_section.id
                results["details"].append(f"✅ Section '{section_name}' created (identity: name + depth range)")

            if not section_id:
                results["validation_errors"] += 1
                results["status"] = ImportStatus.VALIDATION_ERROR.value
                issue = PersistenceIssue(
                    stage="validation.section", entity="section", field="section_id",
                    original_value=section_name, operation="validate",
                    message="No valid section could be resolved", status=ImportStatus.VALIDATION_ERROR.value,
                )
                results["diagnostics"].append(issue.to_dict())
                results["details"].append("❌ No valid section - MISSING_INPUT")
                session.rollback()
                return results

            results["section_id"] = section_id

            # Daily Report - no fake defaults
            stage = "daily_report"
            dr = dict(extracted.get("daily_report", {}))
            dr["well_id"] = self.well_id
            dr["section_id"] = section_id
            # Carry the deterministically-resolved wellbore onto the report;
            # stays absent (NULL) when the source did not name a wellbore.
            if wellbore_id:
                dr["wellbore_id"] = wellbore_id
            raw_report_date = dr.get("report_date") or wi.get("report_date")
            if raw_report_date in (None, ""):
                results["validation_errors"] += 1
                results["status"] = ImportStatus.VALIDATION_ERROR.value
                issue = PersistenceIssue(
                    stage="validation.daily_report", entity="daily_report", field="report_date",
                    original_value=raw_report_date, operation="validate",
                    message="Report date is required", status=ImportStatus.VALIDATION_ERROR.value,
                )
                results["diagnostics"].append(issue.to_dict())
                results["details"].append("❌ Import stopped: report date is missing - MISSING_INPUT")
                session.rollback()
                return results
            dr["report_date"] = self._normalize_date(raw_report_date)
            dr.setdefault("status", "Draft")

            supplied_report_number = ValueNormalizer.to_int(dr.get("report_number"))
            report_num = self._ensure_report_number(dr, section_id, session=session)
            dr["report_number"] = report_num
            dr["report_number_source"] = "imported" if supplied_report_number else "generated"

            if not dr.get("rig_day"):
                dr["rig_day"] = report_num
            else:
                dr["rig_day"] = ValueNormalizer.to_int(dr["rig_day"]) or report_num

            # Depth fields - preserve None, no fake 0
            for depth_field in ["depth_0000", "depth_0600", "depth_2400"]:
                parsed_depth = ValueNormalizer.to_float(dr.get(depth_field))
                dr[depth_field] = parsed_depth  # None if missing, not 0

            # Notes (Note#01/Note#02 ...) -> report summary, deduplicated
            # and stripped of stray label cells; the note_* keys themselves
            # are not DailyReport columns and are dropped by the saver.
            note_values = []
            for key in sorted(k for k in dr if k.startswith("note_")):
                val = dr.get(key)
                if isinstance(val, str) and val.strip() and val.strip().lower().startswith("note#"):
                    if val not in note_values:
                        note_values.append(val.strip())
            if note_values:
                existing_summary = (dr.get("summary") or "").strip()
                if existing_summary:
                    dr["summary"] = existing_summary + "\n\n" + "\n".join(note_values)
                else:
                    dr["summary"] = "\n".join(note_values)

            # Operation forecast (next-day plan) from the report header
            # -> DailyReport.forecast (nullable; absent stays absent).
            if dr.get("forecast") in (None, ""):
                forecast_val = extracted.get("daily_report", {}).get("forecast")
                if isinstance(forecast_val, str) and forecast_val.strip():
                    dr["forecast"] = forecast_val.strip()

            # The outer transaction itself protects existing reports; taking
            # a separately committed snapshot would create a second boundary.
            saved = self.db.save_daily_report(dr, session=session)
            report_id = None

            if saved and saved.get("id"):
                report_id = saved["id"]
                results["report_id"] = report_id
                results["imported"] += 1
                results["details"].append(f"✅ Report #{saved.get('report_number', '?')} - Atomic transaction started")
            else:
                report_id = self._create_fallback_report(dr, section_id, report_num, results, session=session)

            if not report_id:
                results["details"].append("❌ Could not create Daily Report")
                results["validation_errors"] += 1
                results["status"] = ImportStatus.VALIDATION_ERROR.value
                issue = PersistenceIssue(
                    stage="persistence.daily_report", entity="daily_report", field="id",
                    original_value=dr, operation="insert",
                    message="Daily report could not be created", status=ImportStatus.VALIDATION_ERROR.value,
                )
                results["diagnostics"].append(issue.to_dict())
                session.rollback()
                return results

            results["report_id"] = report_id

            # M296: explicit header tokens (N/A, ?, NR ...) become recorded value states in this transaction;
            # an existing state is never superseded and a contradiction is reported, not repaired.
            stage = "value_states"
            value_state_outcomes = import_states.record_import_states(
                self.db, session, report_id, value_state_plan, fingerprint=source_fingerprint)
            results["value_states"] = {"contract": import_states.CONTRACT, "fields": value_state_plan["fields"],
                                       "outcomes": value_state_outcomes,
                                       "ambiguous": list(value_state_plan["ambiguous"])}
            line = import_states.summary(value_state_plan, value_state_outcomes)
            if line:
                results["details"].append(line)

            # Mud with unit preservation
            stage = "mud_report"
            mud_data = extracted.get("mud_report", {}) or {}
            # The existing MudReport widget/model is PCF-native. Source
            # representation remains in immutable audit; all explicit units
            # reach the same domain unit, including suffix-bearing strings.
            from core.mud_records import mud_density_pcf
            try:
                mud_data, density_lineage = mud_density_pcf(mud_data)
            except (TypeError, ValueError, OverflowError) as exc:
                # Unit ambiguity is a field-level review, not a reason to abort
                # an otherwise valid report transaction. Never persist the raw
                # magnitude into the PCF-native MudReport column.
                original_mw = mud_data.get("mw")
                mud_data["mw_source"] = original_mw
                mud_data["mw"] = None
                density_lineage = None
                results["review_items"].append(_canonical_review_row({
                    "entity": "mud_report",
                    "field": "mud_report.mw",
                    "original_value": original_mw,
                    "normalized_value": None,
                    "expected_type": "density with explicit source unit",
                    "status": ImportStatus.REVIEW_REQUIRED.value,
                    "decision": "REVIEW",
                    "reason": str(exc),
                    "source_document": (extracted.get("metadata") or {}).get("source_file", ""),
                    "mapping_method": "mud-density-unit-resolution",
                    "classification": "unit-review",
                }))
                results["review"] = results.get("review", 0) + 1
            if density_lineage:
                results.setdefault("unit_lineage", {})["mud_report.mw"] = density_lineage
                results["details"].append("Density converted to PCF using the existing UnitManager")

            self._save_mud_report(mud_data, report_id, dr["report_date"],
                                  daily_report=dr, session=session)

            # Drilling params with universal aliases
            stage = "drilling_parameters"
            drilling_extracted = extracted.get("drilling_params", {})
            # Map WOB aliases
            wob_aliases = ["wob", "wt. on bit", "bit load", "weight on bit", "w.o.b", "wob_max"]
            for alias in wob_aliases:
                if alias in drilling_extracted and "wob_max" not in drilling_extracted:
                    drilling_extracted["wob_max"] = drilling_extracted[alias]

            self._save_drilling_params(
                drilling_extracted, report_id, dr["report_date"],
                param_table=extracted.get("drilling_params_table") or [],
                scr_data=extracted.get("scr_data") or [],
                session=session,
            )

            # M148/M150: continuation rows nobody decided are kept as deferred review items (never a time log,
            # never dropped, never attached silently) - the same result for every import route.
            stage = "continuation_review"
            defer_undecided_continuations(
                extracted, continuation_allowed=bool(metadata.get("continuation_allowed", True)))
            persistence_reviews = []
            if extracted.get("time_logs_24h"):
                stage = "time_logs_24h"
                time_result = self._save_time_logs(report_id, extracted["time_logs_24h"], session=session)
                persistence_reviews.extend(time_result.get("review", []))
                results.setdefault("review_items", []).extend(
                    _canonical_review_row(item) for item in time_result.get("review", [])
                )
                results["review"] = results.get("review", 0) + len(time_result.get("review", []))
                results["details"].append(
                    f"✅ Time logs: {time_result.get('valid', 0)} valid, "
                    f"{len(time_result.get('review', []))} reviewable - no invented times"
                )

            if extracted.get("time_logs_morning"):
                stage = "time_logs_morning"
                morning_result = self._save_morning_logs(report_id, extracted["time_logs_morning"], session=session)
                persistence_reviews.extend(morning_result.get("review", []))
                results.setdefault("review_items", []).extend(
                    _canonical_review_row(item) for item in morning_result.get("review", [])
                )
                results["review"] = results.get("review", 0) + len(morning_result.get("review", []))
                results["details"].append(
                    f"✅ Morning logs: {morning_result.get('valid', 0)} valid, "
                    f"{len(morning_result.get('review', []))} reviewable continuation/invalid rows"
                )

            # Atomic multi-tab import
            stage = "multi_tab_persistence"
            if hasattr(self.db, 'save_imported_multi_tab_data_atomic'):
                try:
                    multi_res = self.db.save_imported_multi_tab_data_atomic(
                        self.well_id, report_id, extracted, session=session
                    )
                    results.setdefault("diagnostics", []).extend(multi_res.get("diagnostics", []))
                    review_rows = [
                        _canonical_review_row(item)
                        for item in multi_res.get("review_rows", [])
                    ]
                    results.setdefault("review_items", []).extend(review_rows)
                    results["review"] = results.get("review", 0) + multi_res.get("review", 0)
                    results["validation_errors"] = results.get("validation_errors", 0) + multi_res.get("validation_errors", 0)
                    if multi_res.get("validation_errors", 0):
                        session.rollback()
                        results["status"] = ImportStatus.VALIDATION_ERROR.value
                        results["imported"] = 0
                        results["failed"] = 0
                        results["details"].append(
                            "❌ Import rolled back before commit: validation errors in report-scoped rows"
                        )
                        return results
                    for k, count in multi_res.items():
                        if k in ("failed", "error", "imported", "review", "diagnostics", "review_rows", "validation_errors", "survey_review", "survey_rejected", "survey_calculated"):
                            if k == "failed":
                                results["failed"] += int(count or 0)
                            continue
                        if isinstance(count, (int, float)) and count > 0:
                            results["details"].append(f"✅ {k}: {count} records imported (atomic)")
                    results["imported"] += multi_res.get("imported", 0)
                except Exception as atomic_exc:
                    logger.error(f"Atomic multi-tab import failed: {atomic_exc}", exc_info=True)
                    diagnostic = getattr(atomic_exc, "issue", None)
                    atomic_result = getattr(atomic_exc, "result", {}) or {}
                    results.setdefault("diagnostics", []).extend(
                        item for item in atomic_result.get("diagnostics", [])
                        if item not in results["diagnostics"]
                    )
                    if diagnostic is not None and diagnostic.to_dict() not in results["diagnostics"]:
                        results.setdefault("diagnostics", []).append(diagnostic.to_dict())
                    results.setdefault("review_items", []).extend(
                        _canonical_review_row(item)
                        for item in atomic_result.get("review_rows", [])
                    )
                    results["failed"] += 1
                    results["details"].append(f"↩️ Atomic rollback: {atomic_exc} - No partial data kept")
                    raise

            if results["failed"]:
                session.rollback()
                results["details"].append("↩️ Import rolled back: no partial report was kept - Transaction integrity preserved")
                results["imported"] = 0
                return results

            # M150: the review queue is stored in the same transaction as the report it belongs to.
            stage = "review_queue"
            queue = build_review_queue(
                extracted, persistence_reviews=persistence_reviews,
                counted_reviews=(results.get("import_report") or {}).get("review", []))
            queued = self.db.save_import_review_items(
                report_id, queue, fingerprint=source_fingerprint,
                source=str((extracted.get("metadata") or {}).get("source_file") or ""), session=session)
            summary = queue_summary(queue)
            results["review_queue"] = summary
            results["review"] = results.get("review", 0) + summary["pending_not_counted"]
            if queued:
                results["details"].append(
                    f"🗂 Review queue: {summary['pending']} item(s) kept for review, "
                    f"{summary['attached']} continuation(s) attached, {summary['closed']} decided")
            results["status"] = determine_import_status(
                persistence_error=False,
                validation_error=bool(results.get("validation_errors", 0)),
                review_required=bool(results.get("review", 0)),
            )
            stage = "daily_report_calculations"
            self.db.auto_update_from_daily_report(report_id, session=session)
            self.db.save_import_audit(report_id, source_fingerprint, source_snapshot, results, session=session)
            # Provenance/reviews and domain rows commit together.
            session.commit()
            results["details"].append("✅ Atomic transaction committed - valid rows saved; review rows retained in import audit")
            return results

        except Exception as e:
            results["failed"] = max(1, results.get("failed", 0))
            diagnostic = getattr(e, "issue", None)
            if diagnostic is None:
                diagnostic = PersistenceIssue.from_exception(
                    e,
                    stage=f"import.{stage}",
                    entity=stage,
                    operation="flush/commit",
                )
            results["status"] = diagnostic.status
            issue_dict = diagnostic.to_dict()
            if issue_dict not in results.setdefault("diagnostics", []):
                results["diagnostics"].append(issue_dict)
            results["details"].append(f"❌ Error: {str(e)}")
            logger.error(f"Import error: {e}", exc_info=True)
            if session:
                try:
                    session.rollback()
                    results["details"].append("↩️ Import rolled back after failure - No orphan data")
                except Exception:
                    logger.error("Import rollback failed", exc_info=True)
            return results
        finally:
            if session:
                try:
                    session.close()
                except Exception as exc:
                    logger.warning("Session close failed: %s", type(exc).__name__)


    def _ensure_report_number(self, dr: dict, section_id: int, session=None) -> int:
        if dr.get("report_number"):
            num = ValueNormalizer.to_int(dr["report_number"])
            if num and num > 0:
                return num

        from core.database import DailyReport
        owns_session = session is None
        session = session or self.db.create_session()
        try:
            last = session.query(DailyReport).filter(
                DailyReport.section_id == section_id,
            ).order_by(DailyReport.report_number.desc()).first()
            return (last.report_number + 1) if last else 1
        finally:
            if owns_session:
                session.close()


    def _create_fallback_report(self, dr: dict, section_id: int, report_num: int, results: dict, session=None) -> int:
        from core.database import DailyReport
        owns_session = session is None
        session = session or self.db.create_session()
        try:
            existing = session.query(DailyReport).filter(
                DailyReport.well_id == self.well_id,
                DailyReport.section_id == section_id,
                DailyReport.report_number == report_num,
            ).first()

            if not existing:
                existing = DailyReport(
                    well_id=self.well_id,
                    section_id=section_id,
                    report_number=report_num,
                    report_date=dr["report_date"],
                    status="Draft",
                    rig_day=report_num,
                    depth_0000=dr.get("depth_0000"),
                    depth_0600=dr.get("depth_0600"),
                    depth_2400=dr.get("depth_2400"),
                    summary=dr.get("summary", ""),
                )
                session.add(existing)
                session.flush()
                if owns_session:
                    session.commit()
                results["details"].append(f"⚠️ Fallback report #{report_num} - No fake defaults, depth preserved as NULL if missing")

            report_id = existing.id
            results["report_id"] = report_id
            return report_id

        except Exception as e:
            if owns_session:
                session.rollback()
                logger.error(f"Fallback report error: {e}")
                return None
            raise
        finally:
            if owns_session:
                session.close()


    def _save_mud_report(self, mr: dict, report_id: int, report_date, daily_report=None, session=None):
        if not mr:
            return
        mr_save = dict(mr)
        mr_save.update({
            "well_id": self.well_id,
            "report_id": report_id,
            "report_date": report_date,
        })
        float_fields = [
            'mw', 'pv', 'yp', 'funnel_vis', 'gel_10s',
            'gel_10m', 'fl', 'cake_thickness', 'ph',
            'temperature', 'solid_percent', 'oil_percent',
            'water_percent', 'chloride', 'volume_hole',
            'loss_surface', 'loss_downhole',
            'calcium', 'kcl', 'mbt', 'pf_mf',
            'total_hardness', 'flowline_temp',
        ]
        for field in float_fields:
            if field in mr_save and mr_save[field] not in (None, ""):
                # Preserve None, don't convert empty to 0
                converted = ValueNormalizer.to_float(mr_save[field])
                mr_save[field] = converted  # None if missing

        # Report-header mud volume block (pit readings) -> MudReport.
        # Values only; header labels are never stored.
        if daily_report:
            pit_block = {}
            pit_labels = {
                "suction1_mw": "suction1_mw", "suction1_vol": "suction1_vol",
                "suction2_mw": "suction2_mw", "suction2_vol": "suction2_vol",
                "degasser_mw": "degasser_mw", "degasser_vol": "degasser_vol",
                "desander_mw": "desander_mw", "desander_vol": "desander_vol",
                "desilter_vol": "desilter_vol",
                "middle_mw": "middle_mw", "middle_vol": "middle_vol",
                "reserve1_mw": "reserve1_mw", "reserve1_vol": "reserve1_vol",
                "reserve2_mw": "reserve2_mw", "reserve2_vol": "reserve2_vol",
                "reserve3_mw": "reserve3_mw", "reserve3_vol": "reserve3_vol",
                "sand_trap_mw": "sand_trap_mw", "sand_trap_vol": "sand_trap_vol",
            }
            for src_key, dst_key in pit_labels.items():
                val = daily_report.get(src_key)
                if val not in (None, ""):
                    pit_block[dst_key] = val
            if pit_block:
                mr_save["pit_volumes_json"] = json.dumps(pit_block, ensure_ascii=False)
            # Scalar mud-volume fields from the report header when the mud
            # table itself did not supply them.
            if mr_save.get("volume_hole") in (None, "") and daily_report.get("vol_in_hole") not in (None, ""):
                mr_save["volume_hole"] = ValueNormalizer.to_float(daily_report["vol_in_hole"])
            if mr_save.get("total_circulated") in (None, "") and daily_report.get("total_circ_vol") not in (None, ""):
                mr_save["total_circulated"] = ValueNormalizer.to_float(daily_report["total_circ_vol"])
            if mr_save.get("loss_downhole") in (None, "") and daily_report.get("mud_lost_downhole") not in (None, ""):
                mr_save["loss_downhole"] = ValueNormalizer.to_float(daily_report["mud_lost_downhole"])
            if mr_save.get("loss_surface") in (None, "") and daily_report.get("mud_lost_surface") not in (None, ""):
                mr_save["loss_surface"] = ValueNormalizer.to_float(daily_report["mud_lost_surface"])

        # Preserve original source tokens for non-numeric properties
        # (e.g. 'N.C' -> NULL + provenance) instead of dropping them.
        # Raw/source tokens live in the immutable import audit, not in the
        # user's mud summary or a numeric model column.
        for key in list(mr_save):
            if key.endswith("_source"):
                mr_save.pop(key)

        try:
            self.db.save_mud_report(mr_save, session=session)
        except Exception:
            # Persistence failures belong to the outer import transaction;
            # never convert them into a successful-looking empty phase.
            raise


    @staticmethod
    def _fraction_to_32nds(text) -> Optional[float]:
        """'18/32"' -> 18; '3/4"' -> 24; None for Open/text values."""
        if not text:
            return None
        s = str(text).strip().replace('"', '').replace('"', '')
        parts = s.split("/")
        try:
            if len(parts) == 1:
                return float(parts[0]) * 32.0
            return float(parts[0]) / float(parts[1]) * 32.0
        except (ValueError, ZeroDivisionError):  # silent-ok: unparseable nozzle size is unknown (None), never 0
            return None


    def _save_drilling_params(self, dp: dict, report_id: int, report_date, param_table=None, scr_data=None, session=None):
        if not dp:
            return
        dp_save = dict(dp)
        dp_save.update({
            "well_id": self.well_id,
            "report_id": report_id,
            "report_date": report_date,
        })

        # Pack nozzle anchors (nozzle1_no/1_size, nozzle2_no/2_size) into
        # the nozzles_json column, preserving the original text tokens
        # (e.g. '18/32"', 'Open') so no size is invented.
        nozzles = []
        for idx in (1, 2):
            qty = ValueNormalizer.to_int(dp_save.get(f"nozzle{idx}_no"))
            size_text = dp_save.get(f"nozzle{idx}_size")
            if qty is None and not size_text:
                continue
            size_32 = self._fraction_to_32nds(size_text)
            nozzles.append({
                "row": idx,
                "size_32nd": size_32,
                "quantity": qty,
                "diameter_inch": round(size_32 / 32.0, 4) if size_32 is not None else None,
                "text": str(size_text).strip() if size_text is not None else "",
            })
        if nozzles:
            dp_save["nozzles_json"] = json.dumps(nozzles, ensure_ascii=False)

        # Merge the Drilling Parameters table rows (W.O.B / RPM / Torque /
        # Pump Pressure min-max) into the scalar record — generic keyword
        # matching on the parameter name, not company-specific.
        if param_table:
            param_keywords = {
                "w.o.b": "wob", "wt. on bit": "wob", "weight on bit": "wob",
                "bit load": "wob", "wob": "wob",
                "surf. rpm": "rpm", "rotary speed": "rpm", "rotary": "rpm",
                "rpm": "rpm",
                "torque": "torque",
                "pump pressure": "pump_pressure",
                "pump output": "pump_output",
            }
            for row in param_table:
                if not isinstance(row, dict):
                    continue
                name = str(row.get("name", "")).lower().strip()
                for keyword, field in param_keywords.items():
                    if keyword in name:
                        if row.get("min") not in (None, "") and f"{field}_min" not in dp_save:
                            dp_save[f"{field}_min"] = ValueNormalizer.to_float(row["min"])
                        if row.get("max") not in (None, "") and f"{field}_max" not in dp_save:
                            dp_save[f"{field}_max"] = ValueNormalizer.to_float(row["max"])
                        break

        # Bit run summary keys map onto the DrillingParameters bit columns;
        # canonical aliases (bit_cum_drilled, bit_hours_on_bottom, ...) are
        # normalized here — never dropped.
        bit_key_map = {
            "bit_cum_drilled": "cum_drilled",
            "bit_hours_on_bottom": "hours_on_bottom",
            "bit_cum_hrs_on_bottom": "cum_hours",
            "cum_bit_avg_rop": "avg_rop",
        }
        for src_key, dst_key in bit_key_map.items():
            if src_key in dp_save and dp_save[src_key] not in (None, ""):
                if dst_key not in dp_save or dp_save[dst_key] in (None, ""):
                    dp_save[dst_key] = dp_save[src_key]
            dp_save.pop(src_key, None)

        # SCR table rows (pump/SPM/FR/SPP) -> pumpN_spm / pumpN_spp columns.
        # Generic pump-number extraction from the pump name ('Pump No. #1').
        scr_rows = scr_data or []
        if isinstance(scr_rows, list):
            for row in scr_rows:
                if not isinstance(row, dict):
                    continue
                pump_name = str(row.get("pump", "")).strip()
                if not pump_name:
                    continue
                digits = [ch for ch in pump_name if ch.isdigit()]
                if not digits:
                    continue
                pump_no = int(digits[0])
                if pump_no not in (1, 2, 3):
                    continue
                for key, col in (("spm", f"pump{pump_no}_spm"),
                                 ("spp", f"pump{pump_no}_spp")):
                    val = row.get(key)
                    if val not in (None, "") and col not in dp_save:
                        dp_save[col] = ValueNormalizer.to_float(val)

        float_fields = [
            'bit_size', 'depth_in', 'depth_out', 'avg_rop',
            'wob_min', 'wob_max', 'rpm_min', 'rpm_max',
            'torque_min', 'torque_max',
            'pump_pressure_min', 'pump_pressure_max',
            'pump_output_min', 'pump_output_max',
            'tfa', 'hours_on_bottom',
        ]
        for field in float_fields:
            if field in dp_save and dp_save[field] not in (None, ""):
                dp_save[field] = ValueNormalizer.to_float(dp_save[field])

        try:
            self.db.save_drilling_parameters(dp_save, session=session)
        except Exception:
            raise


    def _save_time_logs(self, report_id: int, logs: list, session=None):
        """Save valid 24-hour rows in the caller's transaction.

        Invalid source rows are returned as review items rather than swallowed;
        a caller-owned session receives exceptions so the outer import can
        rollback every report-scoped object.
        """
        owns_session = session is None
        session = session or self.db.create_session()
        review_items = []
        saved_rows = []
        saved = 0
        try:
            from core.database import TimeLog24H
            session.query(TimeLog24H).filter(TimeLog24H.report_id == report_id).delete()
            from core.domain_records import npt_record
            from core.database import Company, ServiceCompany
            companies = {row[0] for row in session.query(Company.name).all() if row[0]}
            companies.update(row[0] for row in session.query(ServiceCompany.company_name).all() if row[0])
            for index, log in enumerate(logs):
                log, npt_reviews = npt_record(log, companies)
                review_items.extend(npt_reviews)
                time_from = ValueNormalizer.to_time(log.get("time_from"))
                time_to = ValueNormalizer.to_time(log.get("time_to"))
                if time_from is None or time_to is None:
                    review_items.append({
                        "source_cell": log.get("source_cell") or log.get("source_cells"),
                        "source_row": log.get("source_row") or log.get("_source_row") or index,
                        "original_value": {"time_from": log.get("time_from"), "time_to": log.get("time_to")},
                        "normalized_value": {"time_from": time_from, "time_to": time_to},
                        "classification": "invalid_time_range",
                        "reason": "Both time anchors are required for persistence",
                        "status": "REVIEW_REQUIRED",
                    })
                    continue
                raw_duration = log.get("duration")
                try:
                    duration = None if raw_duration in (None, "") else float(raw_duration)
                except (TypeError, ValueError, OverflowError):  # silent-ok: reported by the check just below
                    duration = None
                if raw_duration not in (None, "") and duration is None:
                    review_items.append({
                        "source_cell": log.get("source_cell") or log.get("source_cells"),
                        "source_row": log.get("source_row") or log.get("_source_row") or index,
                        "original_value": raw_duration,
                        "normalized_value": None,
                        "classification": "invalid_duration",
                        "reason": "Duration must be numeric when supplied",
                        "status": "REVIEW_REQUIRED",
                    })
                    continue
                if duration is not None and (duration < 0 or duration > 24):
                    review_items.append({
                        "source_cell": log.get("source_cell") or log.get("source_cells"),
                        "source_row": log.get("source_row") or log.get("_source_row") or index,
                        "original_value": raw_duration,
                        "normalized_value": duration,
                        "classification": "invalid_duration",
                        "reason": "Duration must be between 0 and 24 hours",
                        "status": "REVIEW_REQUIRED",
                    })
                    continue
                combo_resolution = log.get("_combo_resolution") or {}
                unresolved_combo = [
                    item for item in combo_resolution.values()
                    if isinstance(item, dict) and item.get("status") != "ACCEPT"
                ]
                if unresolved_combo:
                    for item in unresolved_combo:
                        review_items.append({
                            "source_cell": log.get("source_cell") or log.get("source_cells"),
                            "source_row": log.get("source_row") or log.get("_source_row") or index,
                            "field": item.get("field", ""),
                            "original_value": item.get("source_value"),
                            "normalized_value": None,
                            "classification": "combo_" + str(item.get("method", "unresolved")),
                            "reason": item.get("reason", "ComboBox value requires review"),
                            "status": "REVIEW_REQUIRED",
                        })
                    continue
                description = str(log.get("activity_description", ""))
                row = TimeLog24H(
                    report_id=report_id, time_from=time_from, time_to=time_to,
                    duration=duration, main_phase=str(log.get("main_phase", ""))[:100],
                    main_code=str(log.get("main_code", ""))[:100],
                    sub_code=str(log.get("sub_code", ""))[:100],
                    status=str(log.get("status", ""))[:50], is_npt=bool(log.get("is_npt", False)),
                    npt_category=str(log.get("npt_category", ""))[:100],
                    # An attached continuation keeps its line break (M148); other text is cleaned as before.
                    activity_description=(preserve_line_breaks(description) if log.get("_continuations")
                                          else wrap_text(description)),
                    contractor=str(log.get("contractor") or "")[:100],
                )
                session.add(row)
                saved_rows.append((logs[index], row))
                saved += 1
            session.flush()
            for source_log, row in saved_rows:
                if isinstance(source_log, dict):
                    source_log["_saved_id"] = row.id
            if owns_session:
                session.commit()
            return {"valid": saved, "review": _enrich_record_reviews(review_items, logs, "time_log")}
        except Exception:
            if owns_session:
                session.rollback()
            logger.exception("Time log save error")
            raise
        finally:
            if owns_session:
                session.close()


    def _save_morning_logs(self, report_id: int, logs: list, session=None):
        """Persist anchored morning rows and retain continuation rows as review."""
        owns_session = session is None
        session = session or self.db.create_session()
        review_items = []
        saved = 0
        try:
            from core.database import TimeLogMorning
            session.query(TimeLogMorning).filter(TimeLogMorning.report_id == report_id).delete()
            from core.domain_records import npt_record
            from core.database import Company, ServiceCompany
            companies = {row[0] for row in session.query(Company.name).all() if row[0]}
            companies.update(row[0] for row in session.query(ServiceCompany.company_name).all() if row[0])
            for index, log in enumerate(logs):
                log, npt_reviews = npt_record(log, companies)
                review_items.extend(npt_reviews)
                time_from = ValueNormalizer.to_time(log.get("time_from"))
                time_to = ValueNormalizer.to_time(log.get("time_to"))
                description = str(log.get("activity_description") or "").strip()
                if time_from is None or time_to is None:
                    classification = log.get("classification") or (
                        "continuation" if description else "invalid_time_range"
                    )
                    review_items.append({
                        "source_cell": log.get("source_cell") or log.get("source_cells"),
                        "source_row": log.get("source_row") or log.get("_source_row") or index,
                        "continuation_text": description if classification == "continuation" else "",
                        "original_value": {"time_from": log.get("time_from"), "time_to": log.get("time_to"), "description": description},
                        "normalized_value": {"time_from": time_from, "time_to": time_to},
                        "classification": classification,
                        "reason": log.get("review_reason") or (
                            "Continuation row has no independent time anchor; no time was invented"
                            if classification == "continuation" else
                            "Both time anchors are required for persistence"
                        ),
                        "status": "REVIEW_REQUIRED",
                    })
                    continue
                raw_duration = log.get("duration")
                try:
                    duration = None if raw_duration in (None, "") else float(raw_duration)
                except (TypeError, ValueError, OverflowError):  # silent-ok: reported by the check just below
                    duration = None
                if raw_duration not in (None, "") and duration is None:
                    review_items.append({
                        "source_cell": log.get("source_cell") or log.get("source_cells"),
                        "source_row": log.get("source_row") or log.get("_source_row") or index,
                        "original_value": raw_duration,
                        "normalized_value": None,
                        "classification": "invalid_duration",
                        "reason": "Duration must be numeric when supplied",
                        "status": "REVIEW_REQUIRED",
                    })
                    continue
                if duration is not None and (duration < 0 or duration > 24):
                    review_items.append({
                        "source_cell": log.get("source_cell") or log.get("source_cells"),
                        "source_row": log.get("source_row") or log.get("_source_row") or index,
                        "original_value": raw_duration,
                        "normalized_value": duration,
                        "classification": "invalid_duration",
                        "reason": "Duration must be between 0 and 24 hours",
                        "status": "REVIEW_REQUIRED",
                    })
                    continue
                combo_resolution = log.get("_combo_resolution") or {}
                unresolved_combo = [
                    item for item in combo_resolution.values()
                    if isinstance(item, dict) and item.get("status") != "ACCEPT"
                ]
                if unresolved_combo:
                    for item in unresolved_combo:
                        review_items.append({
                            "source_cell": log.get("source_cell") or log.get("source_cells"),
                            "source_row": log.get("source_row") or log.get("_source_row") or index,
                            "field": item.get("field", ""),
                            "original_value": item.get("source_value"),
                            "normalized_value": None,
                            "classification": "combo_" + str(item.get("method", "unresolved")),
                            "reason": item.get("reason", "ComboBox value requires review"),
                            "status": "REVIEW_REQUIRED",
                        })
                    continue
                session.add(TimeLogMorning(
                    report_id=report_id, time_from=time_from, time_to=time_to,
                    duration=duration, main_phase=str(log.get("main_phase", ""))[:100],
                    main_code=str(log.get("main_code", ""))[:100],
                    sub_code=str(log.get("sub_code", ""))[:100],
                    status=str(log.get("status", ""))[:50], is_npt=bool(log.get("is_npt", False)),
                    npt_category=str(log.get("npt_category", ""))[:100],
                    # An attached continuation keeps its line break (M148), as in the 24-hour table.
                    activity_description=(preserve_line_breaks(description) if log.get("_continuations")
                                          else wrap_text(description)),
                    contractor=str(log.get("contractor") or "")[:100],
                ))
                saved += 1
            session.flush()
            if owns_session:
                session.commit()
            return {"valid": saved, "review": _enrich_record_reviews(review_items, logs, "time_log_morning")}
        except Exception:
            if owns_session:
                session.rollback()
            logger.exception("Morning log save error")
            raise
        finally:
            if owns_session:
                session.close()


    def _normalize_date(self, value) -> dt_date:
        result = ValueNormalizer.to_date(value)
        return result


    def _safe_text(self, value, default="") -> str:
        result = ValueNormalizer.to_str(value)
        if not result or result.endswith(":"):
            return default
        return result


    @staticmethod
    def _auto_match_template(sheet_names: list) -> dict:
        """Find a company template whose sheet sections fit this workbook.

        Generic rule: a template matches when every template sheet section
        name (the part after 'sheet_<n>_') exists among the workbook's
        sheet titles. Returns None when no template matches, so imports
        fall back to heuristic detection.
        """
        templates_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "templates",
        )
        if not os.path.isdir(templates_dir):
            return None
        available = set(sheet_names)
        best = None
        best_count = -1
        candidates = []
        for filename in sorted(os.listdir(templates_dir)):
            if not filename.endswith(".json") or filename.startswith("_"):
                continue
            path = os.path.join(templates_dir, filename)
            try:
                with open(path, encoding="utf-8") as fh:
                    tmpl = json.load(fh)
            except (OSError, ValueError) as exc:
                # An unreadable template is skipped, but visibly: matching may
                # otherwise fall back to a less specific layout without notice.
                logger.warning("Skipping unreadable DDR template %s: %s", filename, type(exc).__name__)
                continue
            if not isinstance(tmpl, dict):
                continue
            sheet_keys = [k for k in tmpl if k.startswith("sheet_")]
            if not sheet_keys:
                continue
            ok = True
            for key in sheet_keys:
                parts = key.split("_", 2)
                name = parts[2] if len(parts) > 2 else parts[1]
                # Template keys use underscores where workbook sheets use
                # spaces (e.g. sheet_2_DDR_Data <-> "DDR Data").
                normalized = name.replace("_", " ").lower()
                if normalized not in {s.lower() for s in available}:
                    ok = False
                    break
            if ok and len(sheet_keys) > best_count:
                best_count = len(sheet_keys)
                best = tmpl
                candidates = [filename]
            elif ok and len(sheet_keys) == best_count:
                candidates.append(filename)
        if len(candidates) > 1:
            raise ValueError("Ambiguous workbook templates; select explicitly: " + ", ".join(candidates))
        return best

    @staticmethod
    def _coerce_report_date_value(value):
        """Parse a date value to ISO YYYY-MM-DD, or None if ambiguous/unparseable."""
        import re
        from datetime import date, datetime
        if value in (None, ""):
            return None
        if isinstance(value, datetime):
            return value.date().isoformat()
        if isinstance(value, date):
            return value.isoformat()
        s = str(value).strip()
        if not s:
            return None
        # ISO-like
        m = re.search(r"(?<!\d)(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)", s)
        if m:
            try:
                return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
            except ValueError:
                return None
        # dd-Mon-yyyy / dd-Month-yyyy (common in DDRs)
        m = re.search(r"(?<!\d)(\d{1,2})[-\s]([A-Za-z]{3,9})[-\s](20\d{2})(?!\d)", s)
        if m:
            months = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
                      "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}
            mo = months.get(m.group(2)[:3].lower())
            if mo:
                try:
                    return date(int(m.group(3)), mo, int(m.group(1))).isoformat()
                except ValueError:
                    return None
        # Common dd/mm/yyyy or dd-mm-yyyy (day-first, unambiguous when day>12)
        m = re.search(r"(?<!\d)(\d{1,2})[-/.](\d{1,2})[-/.](20\d{2})(?!\d)", s)
        if m:
            a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            day = month = None
            if a > 12 and 1 <= b <= 12:
                day, month = a, b
            elif b > 12 and 1 <= a <= 12:
                day, month = b, a
            elif a <= 12 and b <= 12:
                # Ambiguous (e.g. 01/02/2023) - refuse to guess.
                return None
            if day and month:
                try:
                    return date(y, month, day).isoformat()
                except ValueError:
                    return None
        return None

    @staticmethod
    def _filename_report_date_fallback_value(source_name: str):
        """Return an ISO date parsed from the filename, or None.

        This is evidence from the source file name (not guessed). Used only as a
        fallback when the workbook contains no report_date cell/value.
        """
        import re
        from datetime import date
        raw = str(source_name or "")
        # Prefer the basename; fall back to full path if basename has no date.
        candidates = [Path(raw).name, raw]
        for name in candidates:
            m = re.search(r"(?<!\d)(20\d{2})[-_](\d{2})[-_](\d{2})(?!\d)", name)
            if not m:
                continue
            try:
                return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
            except ValueError:
                continue
        return None

    def _apply_filename_report_date_fallback(self, extracted: dict, review_rows: list, *, source_name: str) -> None:
        """Fill missing daily_report.report_date from filename as explicit fallback.

        Some real DDR workbooks (e.g. OEOC named files) contain the report date in
        the file name but not in a cell/location the extractor recognizes. Blocking
        the whole import with a single missing required field is a poor operator
        outcome; silently fabricating data is worse. We therefore:
        - only apply when report_date is missing;
        - first reuse an already-extracted well_info.report_date (real extracted value);
        - otherwise use only an unambiguous YYYY-MM-DD token from the filename (source evidence);
        - record provenance and add a visible preview/audit row.
        The row is marked ACCEPT so _strip_unaccepted_review_proposals does not
        remove the fallback value; confidence/reason/provenance keep it auditable.
        """
        daily = extracted.get("daily_report")
        if not isinstance(daily, dict) or daily.get("report_date") not in (None, ""):
            return
        # Prefer a value already extracted into another section (not guessed).
        fallback = None
        source_kind = "filename-fallback"
        reason = "Report date not found in workbook cells; used unambiguous YYYY-MM-DD date from filename. Confirm the date before relying on it."
        well_info = extracted.get("well_info")
        if isinstance(well_info, dict) and well_info.get("report_date") not in (None, ""):
            fallback = str(well_info.get("report_date")).strip() or None
            source_kind = "cross-section-copy"
            reason = "Report date missing in daily_report section; reused report date already extracted from well_info."
        if not fallback:
            # Last-resort inside extracted data: a single unambiguous date-like field
            # in daily_report (excluding spud/start/move/end) that was extracted but
            # not mapped to report_date.
            candidates = []
            for k, v in (daily.items() if isinstance(daily, dict) else []):
                if not isinstance(k, str) or "date" not in k.lower():
                    continue
                if any(x in k.lower() for x in ("spud", "start", "move", "end", "finish")):
                    continue
                if v in (None, ""):
                    continue
                parsed = self._coerce_report_date_value(v)
                if parsed:
                    candidates.append((k, parsed))
            # Also check well_info for non-report date-like candidates.
            if not candidates and isinstance(well_info, dict):
                for k, v in well_info.items():
                    if not isinstance(k, str) or "date" not in k.lower():
                        continue
                    if k.lower() == "report_date" or any(x in k.lower() for x in ("spud", "start", "move", "end", "finish")):
                        continue
                    if v in (None, ""):
                        continue
                    parsed = self._coerce_report_date_value(v)
                    if parsed:
                        candidates.append((f"well_info.{k}", parsed))
            uniq = list(dict.fromkeys(v for _, v in candidates))
            if len(uniq) == 1:
                fallback = uniq[0]
                source_kind = "extracted-date-field"
                reason = f"Report date missing; reused unambiguous extracted date field ({candidates[0][0]}). Confirm before relying on it."
        if not fallback:
            fallback = self._filename_report_date_fallback_value(source_name)
        if not fallback:
            return
        daily["report_date"] = fallback
        daily["report_date_source"] = "filename_fallback"
        meta = extracted.setdefault("metadata", {})
        prov = meta.setdefault("field_provenance", {})
        source_cell = "(filename)" if source_kind == "filename-fallback" else "(well_info.report_date)"
        prov["daily_report.report_date"] = {
            "source_file": str(source_name or ""),
            "source_sheet": "",
            "source_cell": source_cell,
            "merged_cell": "",
            "source_header": "",
            "source_row": None,
            "source_column": None,
            "original_value": Path(str(source_name or "")).name if source_kind == "filename-fallback" else fallback,
            "normalized_value": fallback,
            "extraction_method": source_kind,
            "confidence": 0.75 if source_kind == "filename-fallback" else 0.95,
            "validation_state": "warning",
            "review_state": "accepted_with_warning" if source_kind == "filename-fallback" else "accepted",
            "note": "Report date missing in workbook; used unambiguous date token from filename as fallback evidence." if source_kind == "filename-fallback" else "Copied from extracted well_info.report_date.",
        }
        # Remove any existing unresolved proposal for the same field so it cannot
        # cause _strip_unaccepted_review_proposals() to strip the recovered value.
        review_rows[:] = [
            r for r in review_rows
            if not (isinstance(r, dict)
                    and str(r.get("target_field") or r.get("canonical_field") or "") == "daily_report.report_date"
                    and str(r.get("decision", "REVIEW") or "REVIEW").strip().upper() not in {"ACCEPT", "CONFIRMED"})
        ]
        review_rows.append({
            "file": str(source_name or ""),
            "sheet": "",
            "row": None,
            "column": 0,
            "source_location": {
                "file": str(source_name or ""),
                "sheet": "",
                "row": None,
                "column": 0,
                "cell": source_cell,
            },
            "detected_table": "daily_report",
            "source_cell": source_cell,
            "entity": "daily_report",
            "mapping_method": source_kind,
            "classification": source_kind,
            "original_value": Path(str(source_name or "")).name if source_kind == "filename-fallback" else fallback,
            "normalized_value": fallback,
            "value": fallback,
            "proposed_value": fallback,
            "unit": "",
            "target_field": "daily_report.report_date",
            "canonical_field": "daily_report.report_date",
            "confidence": 0.75 if source_kind == "filename-fallback" else 0.95,
            "certainty": "MEDIUM" if source_kind == "filename-fallback" else "HIGH",
            "status": "WARNING",
            "expected_type": "date",
            "decision": "ACCEPT",
            "reason": reason,
            "transform": source_kind,
            "review_state": "accepted_with_warning" if source_kind == "filename-fallback" else "accepted",
        })

    def extract_file(self, path, template=None, limits=None, source_file=None, profile=None):
        """Actual desktop Excel pipeline without presentation or persistence.

        M213: the file is refused before it is read when it exceeds the generic workbook limits
        (``core.workbook_io.WorkbookLimits``; a report profile can only tighten them).
        """
        from core.workbook_io import HARD_LIMITS, check_workbook_file, check_workbook_shape
        from core.workbook_io import load_workbook_readonly_safe as load_workbook
        from core.excel_intelligence import ExcelIntelligence
        limits = limits or HARD_LIMITS
        identity_source = str(source_file or path)
        source_name = Path(identity_source).name
        check_workbook_file(path, limits)
        # The declared dimensions first (read-only mode reads no cells), then the real used range below.
        declared = load_workbook(path, read_only=True)
        try:
            check_workbook_shape(declared, limits)
        finally:
            declared.close()
        workbook = load_workbook(path, data_only=False, read_only=False)
        check_workbook_shape(workbook, limits)
        cached_workbook = load_workbook(path, data_only=True, read_only=False)
        try:
            template = template if template is not None else self._auto_match_template([ws.title for ws in workbook.worksheets])
            excel_engine = ExcelIntelligence(
                workbook,
                template or {},
                source_file=identity_source,
                cached_workbook=cached_workbook,
                profile=profile,
            )
            rep = (
                excel_engine.extract()
                if template
                else excel_engine.extract_generic()
            )
            rep.file_name = identity_source
            extracted = dict(rep.canonical_json)
            review_rows = [
                {
                    "file": source_name,
                    "sheet": r.sheet,
                    "row": r.row,
                    "column": r.col,
                    "source_location": {
                        "file": source_name,
                        "sheet": r.sheet,
                        "row": r.row,
                        "column": r.col,
                        "cell": r.cell,
                    },
                    "detected_table": "scalar",
                    "source_cell": r.cell,
                    "entity": r.canonical_field.split(".", 1)[0] if "." in r.canonical_field else "",
                    "mapping_method": r.source or "excel-template",
                    "classification": (
                        "mapping-conflict" if r.status == "CONFLICT"
                        else "invalid-source-token" if r.canonical_field in rep.source_tokens
                        else "missing-source-value" if r.status == "UNRESOLVED"
                        else "confidence-review"
                    ),
                    "original_value": rep.source_tokens.get(r.canonical_field, {}).get("original_value", r.value),
                    "normalized_value": rep.source_tokens.get(r.canonical_field, {}).get("normalized_value", r.value),
                    "value": rep.source_tokens.get(r.canonical_field, {}).get("normalized_value", r.value),
                    "unit": r.canonical_unit,
                    "target_field": r.canonical_field,
                    "canonical_field": r.canonical_field,
                    "confidence": r.confidence,
                    "certainty": r.certainty,
                    "status": r.status,
                    "expected_type": rep.source_tokens.get(r.canonical_field, {}).get("expected_type", r.data_type),
                    "decision": "REVIEW" if r.status != "OK" or r.canonical_field in rep.source_tokens else "ACCEPT",
                    "reason": r.reason,
                }
                for r in rep.field_results
                if r.status != "OK" or r.certainty == "LOW" or rep.source_tokens.get(r.canonical_field, {}).get("review", False)
            ]
            if not template:
                # A generic table header is only structural evidence. Surface
                # every populated cell as a row-scoped proposal so neither
                # the service nor the preview silently accepts table data.
                for table in rep.table_results:
                    canonical_rows = extracted.get(table.name, [])
                    for record in table.records:
                        source_row = record.get("_source_row")
                        source_cells = record.get("_source_cells") or {}
                        canonical_row = next(
                            (candidate for candidate in canonical_rows
                             if isinstance(candidate, dict) and candidate.get("_source_row") == source_row),
                            {},
                        )
                        for field_path, original_value in record.items():
                            if str(field_path).startswith("_") or original_value in (None, "") or "." not in str(field_path):
                                continue
                            key = str(field_path).split(".")[-1]
                            source_cell = str(source_cells.get(field_path) or "")
                            try:
                                source_column = int(source_cell.split("C", 1)[1])
                            except (IndexError, ValueError):  # silent-ok: no R1C1 column in the source reference; 0 means unknown column
                                source_column = 0
                            try:
                                row_number = int(source_cell.split("R", 1)[1].split("C", 1)[0])
                            except (IndexError, ValueError):
                                row_number = int(source_row or 0)
                            spec = FIELD_SPECS.get(field_path)
                            proposed = canonical_row.get(key)
                            review_rows.append({
                                "file": source_name,
                                "sheet": table.sheet,
                                "row": row_number,
                                "column": source_column,
                                "source_location": {
                                    "file": source_name,
                                    "sheet": table.sheet,
                                    "row": row_number,
                                    "column": source_column,
                                    "cell": source_cell,
                                    "table": table.name,
                                    "cells": {field_path: source_cell},
                                },
                                "detected_table": table.name,
                                "source_cell": source_cell,
                                "entity": field_path.split(".", 1)[0],
                                "mapping_method": "generic-semantic-table",
                                "classification": "generic-table-candidate",
                                "original_value": original_value,
                                "normalized_value": proposed,
                                "value": proposed,
                                "unit": spec.unit if spec else "",
                                "target_field": field_path,
                                "canonical_field": field_path,
                                "confidence": table.confidence,
                                "certainty": "MEDIUM",
                                "status": "REVIEW_REQUIRED",
                                "expected_type": spec.quantity if spec else "canonical value",
                                "decision": "REVIEW",
                                "reason": "Generic table structure is heuristic; confirm this row value before import.",
                            })
            self._apply_filename_report_date_fallback(extracted, review_rows, source_name=source_name)

            extracted["metadata"] = {
                "template": (template or {}).get("name", ""),
                "template_version": rep.template_version,
                "review_matrix": review_rows,
                "review_manifest": build_review_manifest(review_rows),
                "source_tokens": rep.source_tokens,
                "field_provenance": rep.field_provenance,
                "duplicate_mappings": rep.duplicate_mappings,
                "raw_ir": rep.raw_document.to_dict(include_cells=True) if rep.raw_document is not None else None,
                # Locations/counts of populated cells no extraction step used
                # (informational; no values, no proposed mapping).
                "unmapped_content": unmapped_content_diagnostic(rep),
            }
            if profile is not None:
                used_targets = {
                    result.canonical_field
                    for result in rep.field_results
                    if str(result.source or "").startswith(f"report-profile:{profile.key}:v{profile.version}")
                }
                used_targets.update(
                    column.get("canonical")
                    for table in rep.table_results
                    for column in (table.columns or [])
                    if column.get("canonical")
                )
                used_mappings = []
                seen_profile_mappings = set()
                for raw_cell in rep.raw_document.cells if rep.raw_document is not None else []:
                    label = str(raw_cell.value or "").strip()
                    target = profile.resolve(label)
                    identity = (label.casefold(), target)
                    if not target or target not in used_targets or identity in seen_profile_mappings:
                        continue
                    seen_profile_mappings.add(identity)
                    used_mappings.append({
                        "field": target,
                        "label": label,
                        "profile": profile.key,
                        "version": profile.version,
                        "source_sheet": raw_cell.location.sheet,
                        "source_cell": raw_cell.location.cell,
                    })
                extracted["metadata"]["profile"] = {
                    "key": profile.key,
                    "name": profile.name,
                    "version": profile.version,
                    "confidence_threshold": profile.confidence_threshold,
                    "mappings": used_mappings,
                }
        finally:
            workbook.close()
            cached_workbook.close()
        return rep, extracted
