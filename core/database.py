"""
Database - SQLAlchemy ORM setup and DatabaseManager class
"""
import math
from core.legacy_bha import protect_bha_insert, protect_bha_record, require_editable_bha
import logging
import re
from datetime import datetime, date, timezone, time as datetime_time
from typing import Optional, Dict, Any, List

from pathlib import Path

from core import sqlite_connection as _sqlite_connection  # noqa: F401 - registers the explicit date adapters (D16)
from core.runtime_config import backup_dir as configured_backup_dir
from core.runtime_config import database_path as configured_database_path
from core.default_procedure_templates import default_procedure_templates


def _now_utc() -> datetime:
    """برگرداندن زمان UTC بدون tzinfo (برای SQLite سازگاری)"""
    return datetime.now(timezone.utc).replace(tzinfo=None)
    
from sqlalchemy import (
    func,
    create_engine,
    event,
    Column,
    Integer,
    String,
    Float,
    Date,
    DateTime,
    Boolean,
    ForeignKey,
    JSON,
    Text,
    Time,
    Numeric,
    UniqueConstraint,
    Index,
    text as sql_text,
)
from sqlalchemy.orm import sessionmaker, relationship, Session, declarative_base, backref
from sqlalchemy.pool import StaticPool
import json

import hashlib
import os
import secrets
try:
    import bcrypt
    _BCRYPT_AVAILABLE = True
except ImportError:
    _BCRYPT_AVAILABLE = False
    import logging
    logging.getLogger(__name__).warning(
        "bcrypt not installed. Using SHA-256 (less secure). "
        "Install with: pip install bcrypt"
    )

from contextlib import contextmanager, nullcontext
from core.import_diagnostics import (
    OwnershipIntegrityError,
    PersistenceError, PersistenceIssue, SchemaMigrationError, ImportStatus, determine_import_status,
)
logger = logging.getLogger(__name__)

# Re-export the shared policy for existing application callers.
from core.credential_policy import (
    bootstrap_password_for_role as bootstrap_password_for_role,
    _BOOTSTRAP_PASSWORD_ENV as _BOOTSTRAP_PASSWORD_ENV,
    _DEVELOPMENT_FIXTURE_PASSWORDS, runtime_environment, is_production_environment, resolve_bootstrap_passwords, validate_production_password, is_development_password,
    CredentialLifecycleError,
)

Base = declarative_base()
# ==================== Constants ====================
class DBConstants:
    """ثابت‌های دیتابیس"""
    # Backup
    MAX_BACKUP_FILES = 10
    
    # Audit
    MAX_AUDIT_DETAILS_LENGTH = 500
    
    # Search
    MIN_SEARCH_LENGTH = 2
    MAX_SEARCH_RESULTS = 50
    MAX_SEARCH_PER_TABLE = 10
    
    # Report
    MAX_REPORT_SUMMARY_TRUNCATE = 100
    MAX_RECENT_REPORTS = 50
    
    # Cache
    HIERARCHY_CACHE_TTL = 30.0  # ثانیه
    
class AuditLog(Base):
    """ثبت تغییرات کاربران"""
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    username = Column(String(50))
    action = Column(String(50), nullable=False)  # create, update, delete, login, logout
    entity_type = Column(String(50))  # well, report, section, ...
    entity_id = Column(Integer)
    entity_name = Column(String(200))
    details = Column(Text)
    ip_address = Column(String(50))
    timestamp = Column(DateTime, default=_now_utc)

    user = relationship("User", backref="audit_logs")

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    username = Column(String(50), nullable=False, unique=True)
    password_hash = Column(String(255), nullable=False)
    full_name = Column(String(100))
    email = Column(String(100))
    role = Column(String(50), default="user")  # admin, manager, engineer, viewer
    department = Column(String(100))
    phone = Column(String(50))
    is_active = Column(Boolean, default=True)
    permissions = Column(JSON, nullable=True)  # اضافه شد
    created_at = Column(DateTime, default=_now_utc)
    last_login = Column(DateTime)


class LoginThrottle(Base):
    """Persistent failed-login state per submitted username (schema v5).

    Keyed by a digest of the normalized submitted name
    (core.login_throttle.throttle_key) whether or not such an account exists,
    so lockouts do not reveal which usernames are real and mistyped input
    (e.g. a password typed into the username field) is never stored. Written only
    by DatabaseManager.authenticate_user / unlock_account (system scope).
    """
    __tablename__ = "login_throttle"

    username_key = Column(String(255), primary_key=True)
    failed_count = Column(Integer, nullable=False, default=0)
    lockouts = Column(Integer, nullable=False, default=0)
    first_failed_at = Column(DateTime)
    last_failed_at = Column(DateTime)
    locked_until = Column(DateTime)


class Company(Base):
    __tablename__ = "companies"

    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False, unique=True)
    code = Column(String(50), unique=True)
    address = Column(Text)
    contact_person = Column(String(100))
    contact_email = Column(String(100))
    contact_phone = Column(String(50))
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)

    projects = relationship(
        "Project", back_populates="company", cascade="all, delete-orphan"
    )


class Project(Base):
    __tablename__ = "projects"

    id = Column(Integer, primary_key=True)
    company_id = Column(
        Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    name = Column(String(100), nullable=False)
    code = Column(String(50), unique=True)
    location = Column(Text)
    start_date = Column(Date)
    end_date = Column(Date)
    status = Column(String(50), default="Active")
    manager = Column(String(100))
    budget = Column(Float, default=0.0)
    currency = Column(String(10), default="USD")
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)

    company = relationship("Company", back_populates="projects")
    wells = relationship("Well", back_populates="project", cascade="all, delete-orphan")


class Well(Base):
    __tablename__ = "wells"

    id = Column(Integer, primary_key=True)
    project_id = Column(
        Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    name = Column(String(100), nullable=False)
    code = Column(String(50), unique=True)
    field_name = Column(String(100))
    location = Column(Text)
    coordinates = Column(String(100))
    elevation = Column(Float, default=0.0)
    water_depth = Column(Float, default=0.0)
    spud_date = Column(Date)
    target_depth = Column(Float)
    status = Column(String(50), default="Planning")
    well_type = Column(String(50))
    purpose = Column(String(100))
    well_type_field = Column(String(50), default="Onshore")
    section_name = Column(String(100))
    client = Column(String(100))
    client_rep = Column(String(100))
    operator = Column(String(100))
    project_name = Column(String(100))
    rig_name = Column(String(100))
    drilling_contractor = Column(String(100))
    report_no = Column(String(100))
    rig_type = Column(String(50))
    well_shape = Column(String(50))
    gle_msl = Column(Float)
    rte_msl = Column(Float)
    gle_rte = Column(Float)
    estimated_final_depth = Column(Float)
    derrick_height = Column(Integer)
    lta_day = Column(Integer)
    actual_rig_days = Column(Integer)
    rig_heading = Column(Float)
    kop1 = Column(Float)
    kop2 = Column(Float)
    formation = Column(String(100))
    latitude = Column(Float)
    longitude = Column(Float)
    northing = Column(Float)
    easting = Column(Float)
    start_hole_date = Column(Date)
    rig_move_date = Column(Date)
    report_date = Column(Date)
    operation_manager = Column(String(100))
    superintendent = Column(String(100))
    supervisor_day = Column(String(100))
    supervisor_night = Column(String(100))
    geologist1 = Column(String(100))
    geologist2 = Column(String(100))
    drilling_engineer = Column(String(100))
    tool_pusher_day = Column(String(100))
    tool_pusher_night = Column(String(100))
    objectives = Column(Text)

    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)

    project = relationship("Project", back_populates="wells")
    wellbores = relationship(
        "Wellbore", back_populates="well", cascade="all, delete-orphan"
    )
    sections = relationship(
        "Section", back_populates="well", cascade="all, delete-orphan"
    )
    daily_reports = relationship(
        "DailyReport", back_populates="well", cascade="all, delete-orphan"
    )


class Wellbore(Base):
    """A physical drilling path within a Well (Schema v3 foundation).

    Identity rules (see docs/audits/2026-09-12_WELLBORE_SCHEMA_V3.md):

    * A Wellbore has an immutable integer primary key and a stable ``well_id``
      foreign key. It never changes identity because the rig, the display
      name, or the daily-report source name changes.
    * ``wellbore_type`` is structural, not an engineering measurement: an
      ``"original"`` hole is the default single bore; a ``"sidetrack"`` is a
      distinct bore that preserves lineage to its parent via
      ``parent_wellbore_id``. A sidetrack is NOT a new Well.
    * Physical facts remain honest: ``kickoff_md`` is nullable — unknown stays
      unknown, and an explicit 0 is a real value, never invented.
    """

    __tablename__ = "wellbores"

    id = Column(Integer, primary_key=True)
    well_id = Column(
        Integer, ForeignKey("wells.id", ondelete="CASCADE"), nullable=False
    )
    name = Column(String(100), nullable=False)
    code = Column(String(50))
    # "original" (default single bore) or "sidetrack" (branch with lineage).
    wellbore_type = Column(String(30), nullable=False, default="original")
    # Sidetrack lineage: the wellbore this one branched from (NULL = root).
    parent_wellbore_id = Column(
        Integer, ForeignKey("wellbores.id", ondelete="SET NULL"), nullable=True
    )
    # Kick-off measured depth for a sidetrack; NULL when unknown, never 0-by-default.
    kickoff_md = Column(Float)
    status = Column(String(50), default="Active")
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)

    well = relationship("Well", back_populates="wellbores")
    parent = relationship(
        "Wellbore", remote_side=[id], backref="sidetracks"
    )
    sections = relationship(
        "Section", back_populates="wellbore", foreign_keys="Section.wellbore_id"
    )
    daily_reports = relationship(
        "DailyReport",
        back_populates="wellbore",
        foreign_keys="DailyReport.wellbore_id",
    )


class Section(Base):
    __tablename__ = "sections"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id", ondelete="CASCADE"), nullable=False)
    # Schema v3: a section belongs to a specific wellbore. Nullable for
    # backward compatibility — historical rows and rows whose wellbore cannot
    # be deterministically attributed stay NULL ("unknown"), never fabricated.
    wellbore_id = Column(
        Integer, ForeignKey("wellbores.id", ondelete="SET NULL"), nullable=True
    )
    name = Column(String(100), nullable=False)
    code = Column(String(50))
    depth_from = Column(Float, default=0.0)
    depth_to = Column(Float, default=0.0)
    diameter = Column(Float)
    hole_size = Column(Float)
    purpose = Column(String(100))
    description = Column(Text)
    planned_days = Column(Float)
    planned_rop = Column(Float)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)

    well = relationship("Well", back_populates="sections")
    wellbore = relationship(
        "Wellbore", back_populates="sections", foreign_keys=[wellbore_id]
    )
    daily_reports = relationship("DailyReport", back_populates="section", cascade="all, delete-orphan")

class DailyReport(Base):
    __tablename__ = "daily_reports"

    id = Column(Integer, primary_key=True)
    well_id = Column(
        Integer, ForeignKey("wells.id", ondelete="CASCADE"), nullable=False
    )
    section_id = Column(
        Integer, ForeignKey("sections.id", ondelete="CASCADE"), nullable=True
    )
    # Schema v3: the wellbore this report was recorded against. Nullable for
    # backward compatibility — a report whose wellbore cannot be deterministically
    # resolved stays NULL ("unknown"), never guessed from rig or free text.
    wellbore_id = Column(
        Integer, ForeignKey("wellbores.id", ondelete="SET NULL"), nullable=True
    )
    report_date = Column(Date, nullable=False)
    report_number = Column(Integer, default=1)
    rig_day = Column(Integer, default=1)
    report_title = Column(String(200))
    # Depth trichotomy: NULL = depth not reported (missing), 0.0 = an explicitly
    # reported zero depth, value = reported depth. NO client-side default — a
    # `default=0.0` fired for explicit None at INSERT, collapsing an unknown
    # imported depth into a fabricated 0 and defeating the None-aware missing-
    # depth logic used across data_quality, operations_intelligence, report_engine
    # and the W12 time/depth chart. (No DDL change: the emitted column stays
    # FLOAT nullable; only the Python-side default is removed.)
    depth_0000 = Column(Float)
    depth_0600 = Column(Float)
    depth_2400 = Column(Float)
    summary = Column(Text)
    forecast = Column(Text)
    status = Column(String(50), default="Draft")
    rop_meter = Column(Float)
    wob = Column(Float)
    rpm = Column(Float)
    torque = Column(Float)
    pressure = Column(Float)
    mud_weight_in = Column(Float)
    mud_weight_out = Column(Float)
    # Separate DDR header remark measurement (MW (PCF)); this is not the
    # MudReport table's Data-tab mud-weight sample and must not be merged with it.
    mw_pcf = Column(Float)
    bit_number = Column(String(50))
    equipment_data = Column(JSON, nullable=True)
    header_snapshot = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))


    well = relationship("Well", back_populates="daily_reports")
    section = relationship("Section", back_populates="daily_reports")
    wellbore = relationship(
        "Wellbore", back_populates="daily_reports", foreign_keys=[wellbore_id]
    )
    creator = relationship("User", foreign_keys=[created_by])
    time_logs_24h = relationship(
        "TimeLog24H", back_populates="report", cascade="all, delete-orphan"
    )
    time_logs_morning = relationship(
        "TimeLogMorning", back_populates="report", cascade="all, delete-orphan"
    )


# --------------------------------------------------------------------------
# Ownership-integrity invariants (forensic audit 2026-09-12)
# --------------------------------------------------------------------------
# A foreign key only proves the referenced row exists; it does NOT prove the
# referenced row belongs to the same Well/Wellbore. The Well → Wellbore →
# Section → DailyReport chain is kept internally consistent here, at the
# persistence boundary, so contradictory states can never be committed no
# matter which save path is used (ORM helpers, import service, direct session).
#
# NULL is always allowed: a legacy/ambiguous row whose wellbore is unknown
# keeps wellbore_id = NULL. This enforces coherence WITHOUT fabricating
# identity — the two rules are complementary.

VALID_WELLBORE_TYPES = frozenset({"original", "sidetrack"})


def _resolve_wellbore(session, wellbore_id):
    """Return the Wellbore for an id using pending + persisted state."""
    if wellbore_id is None:
        return None
    obj = session.get(Wellbore, wellbore_id)
    if obj is not None:
        return obj
    for pending in session.new:
        if isinstance(pending, Wellbore) and pending.id == wellbore_id:
            return pending
    return None


def _resolve_section(session, section_id):
    if section_id is None:
        return None
    obj = session.get(Section, section_id)
    if obj is not None:
        return obj
    for pending in session.new:
        if isinstance(pending, Section) and pending.id == section_id:
            return pending
    return None


def _check_wellbore_invariants(session, wb):
    # Structural type must be one of the known values.
    wb_type = wb.wellbore_type if wb.wellbore_type is not None else "original"
    if wb_type not in VALID_WELLBORE_TYPES:
        raise OwnershipIntegrityError(
            f"Invalid wellbore_type {wb.wellbore_type!r}; "
            f"expected one of {sorted(VALID_WELLBORE_TYPES)}"
        )
    if wb.parent_wellbore_id is not None:
        # A bore cannot be its own parent.
        if wb.id is not None and wb.parent_wellbore_id == wb.id:
            raise OwnershipIntegrityError(
                f"Wellbore {wb.id} cannot be its own parent"
            )
        # Only a sidetrack may carry lineage.
        if wb_type != "sidetrack":
            raise OwnershipIntegrityError(
                "Only a sidetrack wellbore may have a parent_wellbore_id; "
                f"wellbore_type={wb_type!r}"
            )
        parent = _resolve_wellbore(session, wb.parent_wellbore_id)
        if parent is not None and parent.well_id != wb.well_id:
            raise OwnershipIntegrityError(
                f"Sidetrack lineage crosses wells: wellbore well_id={wb.well_id} "
                f"but parent {wb.parent_wellbore_id} belongs to well "
                f"{parent.well_id}"
            )


def _check_section_invariants(session, sec):
    if sec.wellbore_id is None:
        return  # unknown ownership is allowed (no fabrication)
    bore = _resolve_wellbore(session, sec.wellbore_id)
    if bore is not None and bore.well_id != sec.well_id:
        raise OwnershipIntegrityError(
            f"Section ownership conflict: section well_id={sec.well_id} but "
            f"wellbore {sec.wellbore_id} belongs to well {bore.well_id}"
        )


def _check_daily_report_invariants(session, dr):
    section = _resolve_section(session, dr.section_id)
    if section is not None and section.well_id != dr.well_id:
        raise OwnershipIntegrityError(
            f"DailyReport ownership conflict: report well_id={dr.well_id} but "
            f"section {dr.section_id} belongs to well {section.well_id}"
        )
    if dr.wellbore_id is None:
        return  # unknown ownership is allowed (no fabrication)
    bore = _resolve_wellbore(session, dr.wellbore_id)
    if bore is not None and bore.well_id != dr.well_id:
        raise OwnershipIntegrityError(
            f"DailyReport ownership conflict: report well_id={dr.well_id} but "
            f"wellbore {dr.wellbore_id} belongs to well {bore.well_id}"
        )
    # If the report is also tied to a section, the section's (non-NULL) wellbore
    # must be the same bore — a report cannot claim a different bore than its
    # own section.
    if section is not None and section.wellbore_id is not None:
        if section.wellbore_id != dr.wellbore_id:
            raise OwnershipIntegrityError(
                f"DailyReport ownership conflict: report wellbore_id="
                f"{dr.wellbore_id} contradicts section {dr.section_id} wellbore "
                f"{section.wellbore_id}"
            )


def _resolve_daily_report(session, report_id):
    if report_id is None:
        return None
    obj = session.get(DailyReport, report_id)
    if obj is not None:
        return obj
    for pending in session.new:
        if isinstance(pending, DailyReport) and pending.id == report_id:
            return pending
    return None


def _check_report_scoped_well_ownership(session, obj):
    """A report-scoped snapshot (BHA / Bit / Downhole …) that names a
    ``report_id`` must belong to the same well as that report.

    A foreign key only proves the report row exists; it does not prove the
    snapshot's ``well_id`` agrees with the report's well. A NULL ``report_id``
    is a valid well-level snapshot and is left untouched — unknown ownership is
    never fabricated.
    """
    report_id = getattr(obj, "report_id", None)
    if report_id is None:
        return
    well_id = getattr(obj, "well_id", None)
    if well_id is None:
        return
    report = _resolve_daily_report(session, report_id)
    if report is not None and report.well_id != well_id:
        raise OwnershipIntegrityError(
            f"{type(obj).__name__} ownership conflict: record well_id={well_id} "
            f"but report {report_id} belongs to well {report.well_id}"
        )


def _check_auxiliary_ownership(session, obj):
    """Explicit section/plan references must agree with their well/report."""
    well_id = getattr(obj, "well_id", None)
    if well_id is None:
        return
    for field, model in (("section_id", Section), ("plan_id", WellPlan)):
        identity = getattr(obj, field, None)
        if identity is None:
            continue
        parent = session.get(model, identity)
        if parent is None or parent.well_id != well_id:
            raise OwnershipIntegrityError(f"{type(obj).__name__} ownership conflict: {field}={identity} is not owned by well {well_id}")
    report_id = getattr(obj, "report_id", None)
    section_id = getattr(obj, "section_id", None)
    if report_id is not None and section_id is not None:
        report = _resolve_daily_report(session, report_id)
        if report is not None and report.section_id is not None and report.section_id != section_id:
            raise OwnershipIntegrityError(f"{type(obj).__name__} ownership conflict: section {section_id} contradicts report {report_id}")


def _discover_report_scoped_well_models():
    """Every mapped model that carries a NOT-NULL ``well_id`` AND a nullable
    ``report_id`` foreign key onto ``daily_reports.id``.

    ``_check_report_scoped_well_ownership`` is a pure NON-CONTRADICTION check:
    it fires only when ``report_id`` is set and rejects only when the record's
    ``well_id`` disagrees with that report's ``well_id``. A NULL ``report_id``
    (a legitimate well-level record) always passes — the check never fabricates
    ownership, it only forbids a record in well A from naming well B's report.

    That contradiction is invalid for EVERY model of this shape, whatever its
    semantic role (daily snapshot, longitudinal record, or audit row): a
    ``report_id`` FK onto ``daily_reports`` cannot legitimately point at another
    well's report. So the guarded set is derived structurally from the schema,
    not hand-maintained — no identically-shaped model can silently escape it
    (the M25 tree guarded only BHA/Bit/Downhole while 27 peers were unprotected).
    """
    models = set()
    for mapper in Base.registry.mappers:
        cls = mapper.class_
        table = cls.__table__
        cols = table.columns
        if "well_id" not in cols or "report_id" not in cols:
            continue
        if cols["well_id"].nullable:
            continue
        fks = list(cols["report_id"].foreign_keys)
        if fks and fks[0].target_fullname == "daily_reports.id":
            models.add(cls.__name__)
    return frozenset(models)


# Report-linked tables whose (well_id, report_id) pair must stay coherent —
# discovered from the schema so the guard cannot drift behind new models.
# Populated lazily on first flush (all models are mapped by then); computing it
# at module-import time would miss the models defined later in this file.
_REPORT_SCOPED_WELL_MODELS = None


def _report_scoped_well_models():
    global _REPORT_SCOPED_WELL_MODELS
    if _REPORT_SCOPED_WELL_MODELS is None:
        _REPORT_SCOPED_WELL_MODELS = _discover_report_scoped_well_models()
    return _REPORT_SCOPED_WELL_MODELS


def _ownership_dependents(session, obj):
    """Revalidate unchanged children when a persisted parent's scope changes.

    Ordinary FK constraints cannot enforce agreement of redundant owner IDs.
    Query only on ownership edits; identity-map values include simultaneous
    child edits, so coherent moves remain valid. Bulk/raw SQL does not fire this
    hook; SQLite storage triggers mirror the owner-chain checks for those writers.
    """
    from sqlalchemy import inspect

    fields = {
        Wellbore: ("well_id",),
        Section: ("well_id", "wellbore_id"),
        DailyReport: ("well_id", "section_id", "wellbore_id"),
        WellPlan: ("well_id",),
    }.get(type(obj), ())
    state = inspect(obj)
    relationship_edit = any(
        any(column.key in fields for column in rel.local_columns)
        and state.attrs[rel.key].history.has_changes()
        for rel in state.mapper.relationships
    )
    if not state.persistent or not (relationship_edit or any(
            state.attrs[f].history.has_changes() for f in fields)):
        return []
    references = []
    if isinstance(obj, Wellbore):
        references = [(Section, Section.wellbore_id),
                      (DailyReport, DailyReport.wellbore_id),
                      (Wellbore, Wellbore.parent_wellbore_id)]
    elif isinstance(obj, Section):
        references = [(m.class_, m.class_.section_id) for m in Base.registry.mappers
                      if hasattr(m.class_, "section_id") and hasattr(m.class_, "well_id")]
    elif isinstance(obj, WellPlan):
        references = [(PlannedActivity, PlannedActivity.plan_id)]
    elif isinstance(obj, DailyReport):
        references = [(mapper.class_, mapper.class_.report_id)
                      for mapper in Base.registry.mappers
                      if mapper.class_.__name__ in _report_scoped_well_models()]
    children = []
    for model, fk in references:
        children.extend(session.query(model).filter(fk == obj.id).all())
    return [child for child in children if child not in session.deleted]


@event.listens_for(Session, "before_flush")
def _enforce_ownership_integrity(session, flush_context, instances):
    """Reject contradictory ownership before it can be committed. Runs for every
    ordinary ORM session flush; SQLite triggers mirror the hierarchy checks for
    raw SQL and bulk writes that bypass this hook. Parent scope edits also
    revalidate their unchanged dependents.
    """
    from sqlalchemy import inspect

    changed = list(session.new) + list(session.dirty)
    affected = set(changed)
    for obj in changed:
        affected.update(_ownership_dependents(session, obj))
    affected.difference_update(session.deleted)
    # Relationship assignments synchronize FK columns during the flush, after
    # before_flush. Keep strong references and validate the synchronized state
    # too; otherwise e.g. SafetyReport(report=foreign_report) bypasses the guard.
    session.info["_ownership_pending"] = affected
    relationship_edit = any(
        state.attrs[rel.key].history.has_changes()
        and any(c.key in {"well_id", "wellbore_id", "section_id", "report_id", "plan_id"}
                for c in rel.local_columns)
        for obj in changed for state in [inspect(obj)]
        for rel in state.mapper.relationships
    )
    if not relationship_edit:
        _validate_ownership_objects(session, affected)


def _validate_ownership_objects(session, objects):
    guarded = _report_scoped_well_models()
    for obj in objects:
        _check_auxiliary_ownership(session, obj)
        if isinstance(obj, Wellbore):
            _check_wellbore_invariants(session, obj)
        elif isinstance(obj, Section):
            _check_section_invariants(session, obj)
        elif isinstance(obj, DailyReport):
            _check_daily_report_invariants(session, obj)
        elif type(obj).__name__ in guarded:
            _check_report_scoped_well_ownership(session, obj)


@event.listens_for(Session, "after_flush_postexec")
def _validate_synchronized_ownership(session, flush_context):
    _validate_ownership_objects(session, session.info.pop("_ownership_pending", ()))


@event.listens_for(Session, "after_rollback")
def _clear_pending_ownership(session):
    session.info.pop("_ownership_pending", None)


# Data-layer authorization (M43): no-op unless a DatabaseManager enforces it.
from core import authorization as _authorization  # noqa: E402

_authorization.install(Session)


class ReportRevision(Base):
    """Immutable snapshot of a daily report for audit/version history."""
    __tablename__ = "report_revisions"
    id = Column(Integer, primary_key=True)
    report_id = Column(Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=False)
    revision_no = Column(Integer, nullable=False)
    status = Column(String(30), default="Draft", nullable=False)
    snapshot = Column(JSON, nullable=False)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=_now_utc, nullable=False)
    comment = Column(Text)


class ApprovalAction(Base):
    """Approval/rejection history; never overwrite actions."""
    __tablename__ = "approval_actions"
    id = Column(Integer, primary_key=True)
    report_id = Column(Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=False)
    action = Column(String(20), nullable=False)  # submit, approve, reject
    status = Column(String(30), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    comment = Column(Text)
    created_at = Column(DateTime, default=_now_utc, nullable=False)


class TimeLog24H(Base):
    __tablename__ = "time_logs_24h"

    id = Column(Integer, primary_key=True)
    report_id = Column(Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True)
    time_from = Column(Time, nullable=False)
    time_to = Column(Time, nullable=False)
    duration = Column(Float)
    main_phase = Column(String(100))
    main_code = Column(String(100))
    sub_code = Column(String(100))
    status = Column(String(50))
    is_npt = Column(Boolean, default=False)
    npt_category = Column(String(100), nullable=True)
    activity_description = Column(Text)
    contractor = Column(String(100), nullable=True)

    report = relationship("DailyReport", back_populates="time_logs_24h")


class TimeLogMorning(Base):
    __tablename__ = "time_logs_morning"

    id = Column(Integer, primary_key=True)
    report_id = Column(Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=False)
    time_from = Column(Time, nullable=False)
    time_to = Column(Time, nullable=False)
    duration = Column(Float)
    main_phase = Column(String(100))
    main_code = Column(String(100))
    sub_code = Column(String(100))
    status = Column(String(50))
    is_npt = Column(Boolean, default=False)
    npt_category = Column(String(100), nullable=True)
    activity_description = Column(Text)
    contractor = Column(String(100), nullable=True)

    report = relationship("DailyReport", back_populates="time_logs_morning")


class ImportReviewItem(Base):
    """M150: a DDR review proposal kept after a (partial) import - never lost, never canonical by default.

    One row per proposal and report (``review_id`` is the contract identity, unique even for repeated text).
    ``state`` is one of ``core.ddr_continuation.REVIEW_STATES``; the original text, its source location and the
    proposal payload are kept verbatim. Decisions taken later are audited (``ddr_review_decision``).
    """
    __tablename__ = "import_review_items"
    __table_args__ = (UniqueConstraint("report_id", "review_id", name="uq_import_review_item"),)

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id", ondelete="CASCADE"), nullable=False)
    report_id = Column(Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=False)
    review_id = Column(String(80), nullable=False)
    review_type = Column(String(40), nullable=False, default="field")
    target_field = Column(String(160))
    state = Column(String(40), nullable=False, default="DEFERRED_UNRESOLVED")
    eligible = Column(Boolean, nullable=True)
    source_file = Column(String(255))
    source_fingerprint = Column(String(128))
    source_sheet = Column(String(160))
    source_page = Column(Integer, nullable=True)
    source_row = Column(Integer, nullable=True)
    original_text = Column(Text)
    reason = Column(Text)
    payload_json = Column(Text)
    parent_time_log_id = Column(Integer, ForeignKey("time_logs_24h.id", ondelete="SET NULL"), nullable=True)
    contract_version = Column(String(40))
    created_at = Column(DateTime, default=_now_utc, nullable=False)
    resolved_at = Column(DateTime, nullable=True)
    resolved_by = Column(String(100), nullable=True)
    resolution_note = Column(Text, nullable=True)
    # M173: every operator decision of this item, oldest first (JSON list); never rewritten, only appended.
    decision_history_json = Column(Text, nullable=True)


def _review_history(item) -> list:
    from core.review_scalar_correction import history
    return history(item)


class DrillingParameters(Base):
    __tablename__ = "drilling_parameters"

    id = Column(Integer, primary_key=True)
    well_id = Column(
        Integer, ForeignKey("wells.id", ondelete="CASCADE"), nullable=False
    )
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    report_date = Column(Date, nullable=False)
    bit_no = Column(String(50))
    bit_rerun = Column(Integer, default=1)
    bit_size = Column(Float)
    bit_type = Column(String(50))
    manufacturer = Column(String(100))
    iadc_code = Column(String(50))
    nozzles_json = Column(Text)
    tfa = Column(Float)
    depth_in = Column(Float)
    depth_out = Column(Float)
    bit_drilled = Column(Float)
    cum_drilled = Column(Float)
    hours_on_bottom = Column(Float)
    cum_hours = Column(Float)
    wob_min = Column(Float)
    wob_max = Column(Float)
    rpm_min = Column(Float)
    rpm_max = Column(Float)
    torque_min = Column(Float)
    torque_max = Column(Float)
    pump_pressure_min = Column(Float)
    pump_pressure_max = Column(Float)
    pump_output_min = Column(Float)
    pump_output_max = Column(Float)
    pump1_spm = Column(Float)
    pump1_spp = Column(Float)
    pump2_spm = Column(Float)
    pump2_spp = Column(Float)
    pump3_spm = Column(Float)
    pump3_spp = Column(Float)
    pump_liner_size = Column(String(200))
    avg_rop = Column(Float)
    hsi = Column(Float)
    annular_velocity = Column(Float)
    bit_revolution = Column(Float)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship(
        "Well",
        backref=backref("drilling_parameters", cascade="all, delete-orphan")
    )
    creator = relationship("User", foreign_keys=[created_by])


class MudReport(Base):
    __tablename__ = "mud_reports"

    id = Column(Integer, primary_key=True)
    well_id = Column(
        Integer, ForeignKey("wells.id", ondelete="CASCADE"), nullable=False
    )
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    report_date = Column(Date, nullable=False)
    mud_type = Column(String(50))
    sample_time = Column(Time)
    mw = Column(Float)
    pv = Column(Float)
    yp = Column(Float)
    funnel_vis = Column(Float)
    gel_10s = Column(Float)
    gel_10m = Column(Float)
    fl = Column(Float)
    cake_thickness = Column(Float)
    ph = Column(Float)
    temperature = Column(Float)
    solid_percent = Column(Float)
    oil_percent = Column(Float)
    water_percent = Column(Float)
    chloride = Column(Float)
    calcium = Column(Float)
    kcl = Column(Float)
    mbt = Column(Float)
    pf_mf = Column(Float)
    total_hardness = Column(Float)
    flowline_temp = Column(Float)
    pit_volumes_json = Column(Text)
    volume_hole = Column(Float)
    total_circulated = Column(Float)
    loss_downhole = Column(Float)
    loss_surface = Column(Float)
    chemicals_json = Column(Text)
    summary = Column(Text)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship(
        "Well",
        backref=backref("mud_reports", cascade="all, delete-orphan")
    )
    creator = relationship("User", foreign_keys=[created_by])


class CementReport(Base):
    __tablename__ = "cement_reports"

    id = Column(Integer, primary_key=True)
    well_id = Column(
        Integer, ForeignKey("wells.id", ondelete="CASCADE"), nullable=False
    )
    section_id = Column(
        Integer, ForeignKey("sections.id", ondelete="CASCADE"), nullable=True
    )
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    report_date = Column(Date, nullable=False)
    report_name = Column(String(100))
    cement_type = Column(String(50))
    job_type = Column(String(100))
    materials_json = Column(Text)
    slurry_density = Column(Float)
    slurry_yield = Column(Float)
    mix_water = Column(Float)
    thickening_time = Column(String(20))
    compressive_strength = Column(Float)
    fluid_loss = Column(Float)
    cement_volume = Column(Float)
    displacement_volume = Column(Float)
    top_of_cement = Column(Float)
    bottom_of_cement = Column(Float)
    summary = Column(Text)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship(
        "Well",
        backref=backref("cement_reports", cascade="all, delete-orphan")
    )
    creator = relationship("User", foreign_keys=[created_by])


class CasingReport(Base):
    __tablename__ = "casing_reports"

    id = Column(Integer, primary_key=True)
    well_id = Column(
        Integer, ForeignKey("wells.id", ondelete="CASCADE"), nullable=False
    )
    section_id = Column(
        Integer, ForeignKey("sections.id", ondelete="CASCADE"), nullable=True
    )
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    report_date = Column(Date, nullable=False)
    report_name = Column(String(100))
    casing_type = Column(String(50))
    casing_json = Column(Text)
    tally_json = Column(Text)
    burst_pressure = Column(Float)
    collapse_pressure = Column(Float)
    tensile_strength = Column(Float)
    makeup_torque = Column(Float)
    drift_diameter = Column(Float)
    internal_yield = Column(Float)
    running_speed = Column(Float)
    fillup_frequency = Column(Integer)
    centralizer_spacing = Column(Float)
    scratcher_spacing = Column(Float)
    summary = Column(Text)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship(
        "Well",
        backref=backref("casing_reports", cascade="all, delete-orphan")
    )
    creator = relationship("User", foreign_keys=[created_by])

class WellboreSchematic(Base):
    __tablename__ = "wellbore_schematics"

    id = Column(Integer, primary_key=True)
    well_id = Column(
        Integer, ForeignKey("wells.id", ondelete="CASCADE"), nullable=False
    )
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    report_date = Column(Date, nullable=False)
    schematic_name = Column(String(100))
    image_data = Column(Text)
    layers_json = Column(Text)
    elements_json = Column(Text)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship(
        "Well",
        backref=backref("wellbore_schematics", cascade="all, delete-orphan")
    )
    creator = relationship("User", foreign_keys=[created_by])


class TripSheetEntry(Base):
    __tablename__ = "trip_sheet_entries"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=False)
    section_id = Column(Integer, ForeignKey("sections.id"), nullable=True)
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    time = Column(Time, nullable=False)
    activity = Column(String(200), nullable=False)
    depth = Column(Float)
    cum_trip = Column(Float)
    duration = Column(Float)
    remarks = Column(Text)
    supervisor = Column(String(100))
    verified = Column(Boolean, default=False)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship(
        "Well",
        backref=backref("trip_sheet_entries", cascade="all, delete-orphan")
    )
    section = relationship("Section", backref="trip_sheet_entries")
    report = relationship("DailyReport", backref="trip_sheet_entries")
    creator = relationship("User", foreign_keys=[created_by])


class SurveyPoint(Base):
    __tablename__ = "survey_points"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=False)
    section_id = Column(Integer, ForeignKey("sections.id"), nullable=True)
    calculation_id = Column(
        Integer, ForeignKey("trajectory_calculations.id"), nullable=True
    )
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    md = Column(Float, nullable=False)
    # Missing source angles remain NULL and are surfaced for review; the
    # trajectory engine refuses incomplete stations. Older databases with
    # NOT NULL angle columns are relaxed by _migrate_nullable_contracts.
    inc = Column(Float, nullable=True)
    azi = Column(Float, nullable=True)
    tvd = Column(Float)
    north = Column(Float)
    east = Column(Float)
    vs = Column(Float)
    hd = Column(Float)
    dls = Column(Float)
    tool = Column(String(50), default="MWD")
    remarks = Column(Text)
    measured_at = Column(DateTime)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship(
        "Well",
        backref=backref("survey_points", cascade="all, delete-orphan")
    )
    section = relationship("Section", backref="survey_points")
    calculation = relationship("TrajectoryCalculation", backref="survey_points")
    creator = relationship("User", foreign_keys=[created_by])


class TrajectoryCalculation(Base):
    __tablename__ = "trajectory_calculations"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=False)
    section_id = Column(Integer, ForeignKey("sections.id"), nullable=True)
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    method = Column(String(50), default="Minimum Curvature")
    # M108: full method version of records saved from M108 on; NULL = unversioned legacy (never back-filled)
    method_version = Column(String(120), nullable=True)
    calculation_date = Column(Date, nullable=False)
    parameters_json = Column(JSON, nullable=True)
    results_json = Column(JSON, nullable=True)
    target_north = Column(Float)
    target_east = Column(Float)
    target_tvd = Column(Float)
    total_hd = Column(Float)
    total_tvd = Column(Float)
    total_md = Column(Float)
    calculated_by = Column(Integer, ForeignKey("users.id"))
    description = Column(Text)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)

    well = relationship(
        "Well",
        backref=backref("trajectory_calculations", cascade="all, delete-orphan")
    )
    section = relationship("Section", backref="trajectory_calculations")
    calculator = relationship("User", foreign_keys=[calculated_by])


class TrajectoryPlot(Base):
    __tablename__ = "trajectory_plots"

    id = Column(Integer, primary_key=True)
    calculation_id = Column(Integer, ForeignKey("trajectory_calculations.id"))
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    plot_type = Column(String(50))
    title = Column(String(200))
    plot_data_json = Column(JSON)
    image_data = Column(Text)
    image_format = Column(String(10))
    created_at = Column(DateTime, default=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    calculation = relationship("TrajectoryCalculation", backref="plots")
    creator = relationship("User", foreign_keys=[created_by])


class BitReport(Base):
    __tablename__ = "bit_reports"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=False)
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    report_date = Column(Date, nullable=False)
    report_name = Column(String(200))
    bit_records_json = Column(JSON)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)

    well = relationship(
        "Well",
        backref=backref("bit_reports", cascade="all, delete-orphan")
    )

class BHAReport(Base):
    __tablename__ = "bha_reports"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=False)
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    bha_name = Column(String(100), nullable=False)
    bha_data_json = Column(JSON)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)

    well = relationship(
        "Well",
        backref=backref("bha_reports", cascade="all, delete-orphan")
    )

class DownholeEquipment(Base):
    __tablename__ = "downhole_equipment"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=False)
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    equipment_data_json = Column(JSON)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)

    well = relationship(
        "Well",
        backref=backref("downhole_equipment", cascade="all, delete-orphan")
    )

class FormationReport(Base):
    __tablename__ = "formation_reports"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=False)
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    report_name = Column(String(200))
    formations_json = Column(JSON)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)

    well = relationship(
        "Well",
        backref=backref("formation_reports", cascade="all, delete-orphan")
    )

class LogisticsPersonnel(Base):
    __tablename__ = "logistics_personnel"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=False)
    section_id = Column(Integer, ForeignKey("sections.id"), nullable=True)
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    name = Column(String(100), nullable=False)
    position = Column(String(100))
    company = Column(String(100))
    arrival_date = Column(Date)
    departure_date = Column(Date)
    contact_info = Column(String(200))
    remarks = Column(Text)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship(
        "Well",
        backref=backref("logistics_personnel", cascade="all, delete-orphan")
    )
    section = relationship("Section", backref="logistics_personnel")
    report = relationship("DailyReport", backref="logistics_personnel")
    creator = relationship("User", foreign_keys=[created_by])


class ServiceCompanyPOB(Base):
    __tablename__ = "service_company_pob"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=False)
    section_id = Column(Integer, ForeignKey("sections.id"), nullable=True)
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    company_name = Column(String(100), nullable=False)
    service_type = Column(String(100))
    # No default: an unknown headcount must persist NULL. A fabricated 0/1 is a
    # safety-relevant claim ("nobody on board") that nobody entered.
    personnel_count = Column(Integer)
    date_in = Column(Date)
    date_out = Column(Date)
    remarks = Column(Text)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship(
        "Well",
        backref=backref("service_company_pob", cascade="all, delete-orphan")
    )
    section = relationship("Section", backref="service_company_pob")
    report = relationship("DailyReport", backref="service_company_pob")
    creator = relationship("User", foreign_keys=[created_by])


class FuelWaterInventory(Base):
    __tablename__ = "fuel_water_inventory"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=False)
    section_id = Column(Integer, ForeignKey("sections.id"), nullable=True)
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    report_date = Column(Date, nullable=False)
    fuel_type = Column(String(50), default="Diesel")
    fuel_consumed = Column(Float, default=0.0)
    fuel_stock = Column(Float, default=0.0)
    fuel_received = Column(Float, default=0.0)
    fuel_camp_consumed = Column(Float)
    fuel_camp_stock = Column(Float)
    fuel_camp_received = Column(Float)
    dw_consumed = Column(Float)
    dw_stock = Column(Float)
    dw_received = Column(Float)
    water_consumed = Column(Float, default=0.0)
    water_stock = Column(Float, default=0.0)
    water_received = Column(Float, default=0.0)
    fuel_remaining = Column(Float)
    water_remaining = Column(Float)
    days_remaining_fuel = Column(Float)
    days_remaining_water = Column(Float)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship(
        "Well",
        backref=backref("fuel_water_inventory", cascade="all, delete-orphan")
    )
    section = relationship("Section", backref="fuel_water_inventory")
    report = relationship("DailyReport", backref="fuel_water_inventory")
    creator = relationship("User", foreign_keys=[created_by])


class BulkMaterials(Base):
    __tablename__ = "bulk_materials"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=False)
    section_id = Column(Integer, ForeignKey("sections.id"), nullable=True)
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    report_date = Column(Date, nullable=False)
    material_name = Column(String(100), nullable=False)
    unit = Column(String(50), default="kg")
    # Trichotomy by design: NULL = opening not reported (missing),
    # 0.0 = explicitly reported zero stock, value = reported stock.
    # No client-side default: it coerced explicit None to 0.0 at INSERT,
    # collapsing missing into zero. (No DDL change: `default` here is
    # client-side only; the emitted schema stays `FLOAT` nullable.)
    initial_stock = Column(Float)
    # received/used absent = no movement (0.0) — established daily-report
    # convention, distinct from the opening-stock trichotomy.
    received = Column(Float, default=0.0)
    used = Column(Float, default=0.0)
    # NULL = closing unknown (opening was missing and could not be
    # carried forward); otherwise derived opening + received - used.
    current_stock = Column(Float)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship(
        "Well",
        backref=backref("bulk_materials", cascade="all, delete-orphan")
    )
    section = relationship("Section", backref="bulk_materials")
    report = relationship("DailyReport", backref="bulk_materials")
    creator = relationship("User", foreign_keys=[created_by])


class InventoryItem(Base):
    """General consumable/materials inventory (the W5 "Inventory" tab).

    This is a DISTINCT domain from ``BulkMaterials`` (the mud/drilling bulk
    ledger consumed wholesale by ``MudChemicalLedger``) and from
    ``FuelWaterInventory`` (a fixed fuel/water schema). General inventory
    carries an item ``category`` and reorder ``min_level``/``max_level``
    thresholds that neither of those models represents, and it must never be
    merged into the mud chemical ledger.

    Identity is (well_id, report_id, item_name): the same item in the same
    report is one upsert; the same item in a different report is a distinct
    daily record; the same item in a different well is never merged.

    Three-state numeric semantics (matching BulkMaterials):
        NULL  = not reported (unknown)
        0.0   = explicitly reported zero
        value = reported quantity
    ``opening_stock`` uses this trichotomy (no client default). ``received``
    and ``used`` default 0.0 (absence = no movement, the daily-report
    convention). ``current_stock`` (closing) is derived opening + received -
    used when opening is known, else NULL (never a fabricated 0).
    ``min_level``/``max_level`` are reorder thresholds, not daily movements.
    """
    __tablename__ = "inventory_items"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id", ondelete="CASCADE"), nullable=False)
    section_id = Column(Integer, ForeignKey("sections.id"), nullable=True)
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    report_date = Column(Date)
    item_name = Column(String(150), nullable=False)
    category = Column(String(100))
    unit = Column(String(50))
    # Trichotomy by design (see class docstring): no client-side default so an
    # explicit None stays NULL (unknown) instead of being coerced to 0.0.
    opening_stock = Column(Float)
    received = Column(Float, default=0.0)
    used = Column(Float, default=0.0)
    # NULL = closing unknown (opening missing); else opening + received - used.
    current_stock = Column(Float)
    # Reorder thresholds (reference settings, not daily transactions). NULL =
    # not set.
    min_level = Column(Float)
    max_level = Column(Float)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship(
        "Well",
        backref=backref("inventory_items", cascade="all, delete-orphan")
    )
    section = relationship("Section", backref="inventory_items")
    report = relationship("DailyReport", backref="inventory_items")
    creator = relationship("User", foreign_keys=[created_by])


class TransportLog(Base):
    __tablename__ = "transport_logs"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=False)
    section_id = Column(Integer, ForeignKey("sections.id"), nullable=True)
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    log_date = Column(Date, nullable=False)
    vehicle_type = Column(String(50), nullable=False)
    vehicle_name = Column(String(100), nullable=False)
    vehicle_id = Column(String(50))
    arrival_time = Column(Time)
    departure_time = Column(Time)
    duration = Column(Float)
    # No defaults: an unrecorded passenger count must persist NULL (it feeds POB).
    passengers_in = Column(Integer)
    passengers_out = Column(Integer)
    cargo_description = Column(Text)
    status = Column(String(50), default="Scheduled")
    purpose = Column(String(200))
    remarks = Column(Text)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship(
        "Well",
        backref=backref("transport_logs", cascade="all, delete-orphan")
    )
    section = relationship("Section", backref="transport_logs")
    report = relationship("DailyReport", backref="transport_logs")
    creator = relationship("User", foreign_keys=[created_by])


class TransportNotes(Base):
    __tablename__ = "transport_notes"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=False)
    section_id = Column(Integer, ForeignKey("sections.id"), nullable=True)
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    note_date = Column(Date, nullable=False)
    title = Column(String(200))
    content = Column(Text, nullable=False)
    category = Column(String(50), default="General")
    priority = Column(String(20), default="Normal")
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship(
        "Well",
        backref=backref("transport_notes", cascade="all, delete-orphan")
    )
    section = relationship("Section", backref="transport_notes")
    report = relationship("DailyReport", backref="transport_notes")
    creator = relationship("User", foreign_keys=[created_by])


class SafetyReport(Base):
    __tablename__ = "safety_reports"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=False)
    section_id = Column(Integer, ForeignKey("sections.id"), nullable=True)
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    report_date = Column(Date, nullable=False)
    report_type = Column(String(50), default="Daily")
    title = Column(String(200))
    last_fire_drill = Column(Date)
    last_bop_drill = Column(Date)
    last_h2s_drill = Column(Date)
    days_without_lti = Column(Integer)
    lti_count = Column(Integer)
    near_miss_count = Column(Integer)
    last_rams_test = Column(Date)
    test_pressure = Column(Float)
    last_koomey_test = Column(Date)
    days_since_last_test = Column(Integer)
    bop_stack_json = Column(JSON)
    recycled_volume = Column(Float)
    waste_ph = Column(Float)
    turbidity = Column(String(100))
    hardness = Column(String(100))
    cutting_volume = Column(Float)
    oil_content = Column(Float)
    waste_type = Column(String(100))
    disposal_method = Column(String(100))
    waste_history_json = Column(JSON)
    safety_observations = Column(Text)
    incidents_json = Column(JSON)
    equipment_checks = Column(JSON)
    status = Column(String(50), default="Draft")
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship(
        "Well",
        backref=backref("safety_reports", cascade="all, delete-orphan")
    )
    section = relationship("Section", backref="safety_reports")
    report = relationship("DailyReport", backref="safety_reports")
    creator = relationship("User", foreign_keys=[created_by])


class SafetyIncident(Base):
    __tablename__ = "safety_incidents"

    id = Column(Integer, primary_key=True)
    safety_report_id = Column(
        Integer, ForeignKey("safety_reports.id"), nullable=False
    )
    incident_date = Column(Date, nullable=False)
    incident_time = Column(Time, nullable=False)
    incident_type = Column(String(100), nullable=False)
    severity = Column(String(50), default="Minor")
    location = Column(String(200))
    description = Column(Text, nullable=False)
    personnel_involved = Column(Text)
    injuries = Column(Text)
    immediate_response = Column(Text)
    corrective_actions = Column(Text)
    root_cause = Column(Text)
    investigator = Column(String(100))
    status = Column(String(50), default="Open")
    resolved_date = Column(Date)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    safety_report = relationship("SafetyReport", backref="incidents")
    creator = relationship("User", foreign_keys=[created_by])


class BOPComponent(Base):
    __tablename__ = "bop_components"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=False)
    safety_report_id = Column(Integer, ForeignKey("safety_reports.id"), nullable=True)
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    component_name = Column(String(100), nullable=False)
    component_type = Column(String(50), nullable=False)
    working_pressure = Column(Float, nullable=False)
    size = Column(String(50))
    ram_type = Column(String(100))
    manufacturer = Column(String(100))
    serial_number = Column(String(100))
    last_test_date = Column(Date)
    next_test_due = Column(Date)
    test_pressure = Column(Float)
    test_result = Column(String(50), default="Pass")
    status = Column(String(50), default="Operational")
    remarks = Column(Text)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship(
        "Well",
        backref=backref("bop_components", cascade="all, delete-orphan")
    )
    safety_report = relationship("SafetyReport", backref="bop_components")
    creator = relationship("User", foreign_keys=[created_by])


class WasteRecord(Base):
    __tablename__ = "waste_records"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=False)
    safety_report_id = Column(Integer, ForeignKey("safety_reports.id"), nullable=True)
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    record_date = Column(Date, nullable=False)
    waste_type = Column(String(100), nullable=False)
    volume = Column(Float, nullable=False)
    unit = Column(String(20), default="BBL")
    ph = Column(Float)
    turbidity = Column(String(100))
    hardness = Column(String(100))
    oil_content = Column(Float)
    disposal_method = Column(String(100))
    disposal_date = Column(Date)
    disposal_company = Column(String(100))
    waste_ticket_number = Column(String(100))
    manifest_number = Column(String(100))
    remarks = Column(Text)
    status = Column(String(50), default="Pending Disposal")
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship(
        "Well",
        backref=backref("waste_records", cascade="all, delete-orphan")
    )
    safety_report = relationship("SafetyReport", backref="waste_records")
    creator = relationship("User", foreign_keys=[created_by])


class ServiceCompany(Base):
    __tablename__ = "service_companies"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=False)
    section_id = Column(Integer, ForeignKey("sections.id"), nullable=True)
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    company_name = Column(String(200), nullable=False)
    service_type = Column(String(100))
    start_datetime = Column(DateTime)
    end_datetime = Column(DateTime)
    contact_person = Column(String(100))
    contact_phone = Column(String(50))
    contact_email = Column(String(100))
    equipment_used = Column(Text)
    # No default: see ServiceCompanyPOB.personnel_count.
    personnel_count = Column(Integer)
    status = Column(String(50), default="Active")
    description = Column(Text)
    npt_hours = Column(Float, nullable=True)
    hole_section = Column(String(100))
    duration_day = Column(Float)
    condition = Column(String(50))
    issue = Column(Text)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship(
        "Well",
        backref=backref("service_companies", cascade="all, delete-orphan")
    )
    section = relationship("Section", backref="service_companies")
    report = relationship("DailyReport", backref="service_companies")
    creator = relationship("User", foreign_keys=[created_by])


class ServiceNote(Base):
    __tablename__ = "service_notes"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=False)
    section_id = Column(Integer, ForeignKey("sections.id"), nullable=True)
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    note_number = Column(Integer, nullable=False)
    note_type = Column(String(50), default="General")
    content = Column(Text, nullable=False)
    priority = Column(String(20), default="Medium")
    status = Column(String(50), default="Active")
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship(
        "Well",
        backref=backref("service_notes", cascade="all, delete-orphan")
    )
    section = relationship("Section", backref="service_notes")
    report = relationship("DailyReport", backref="service_notes")
    creator = relationship("User", foreign_keys=[created_by])


class MaterialRequest(Base):
    __tablename__ = "material_requests"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=False)
    section_id = Column(Integer, ForeignKey("sections.id"), nullable=True)
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    request_date = Column(Date, nullable=False)
    requested_items = Column(Text)
    # No default: an unrecorded quantity must persist NULL, not a measured 0.0.
    requested_quantity = Column(Float)
    requested_unit = Column(String(50), default="units")
    outstanding_items = Column(Text)
    outstanding_quantity = Column(Float)
    received_items = Column(Text)
    received_quantity = Column(Float)
    received_date = Column(Date)
    backload_items = Column(Text)
    backload_quantity = Column(Float)
    backload_date = Column(Date)
    remarks = Column(Text)
    status = Column(String(50), default="Pending")
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship(
        "Well",
        backref=backref("material_requests", cascade="all, delete-orphan")
    )
    section = relationship("Section", backref="material_requests")
    report = relationship("DailyReport", backref="material_requests")
    creator = relationship("User", foreign_keys=[created_by])


class EquipmentLog(Base):
    __tablename__ = "equipment_logs"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=False)
    section_id = Column(Integer, ForeignKey("sections.id"), nullable=True)
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    equipment_type = Column(String(100))
    equipment_name = Column(String(200), nullable=False)
    equipment_id = Column(String(100))
    manufacturer = Column(String(100))
    serial_number = Column(String(100))
    service_date = Column(Date)
    service_type = Column(String(100))
    service_provider = Column(String(200))
    # No ORM default: an omitted/unknown hours_worked must persist NULL. A
    # fabricated 0.0 is an explicit "worked zero hours" claim (mission §NULL/ZERO).
    hours_worked = Column(Float)
    status = Column(String(50), default="Operational")
    notes = Column(Text)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship(
        "Well",
        backref=backref("equipment_logs", cascade="all, delete-orphan")
    )
    section = relationship("Section", backref="equipment_logs")
    report = relationship("DailyReport", backref="equipment_logs")
    creator = relationship("User", foreign_keys=[created_by])


class SevenDaysLookahead(Base):
    __tablename__ = "seven_days_lookahead"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=False)
    section_id = Column(Integer, ForeignKey("sections.id"), nullable=True)
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    plan_date = Column(Date, nullable=False)
    day_number = Column(Integer, nullable=False)
    activity = Column(Text, nullable=False)
    tools = Column(Text)
    responsible = Column(String(200))
    remarks = Column(Text)
    status = Column(String(50), default="Planned")
    priority = Column(String(20), default="Normal")
    # No default: unreported progress is unknown, not 0%.
    progress_percentage = Column(Integer)
    actual_start = Column(DateTime)
    actual_end = Column(DateTime)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship(
        "Well",
        backref=backref("lookahead_plans", cascade="all, delete-orphan")
    )
    section = relationship("Section", backref="lookahead_plans")
    report = relationship("DailyReport", backref="lookahead_plans")
    creator = relationship("User", foreign_keys=[created_by])


class NPTReport(Base):
    __tablename__ = "npt_reports"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=False)
    section_id = Column(Integer, ForeignKey("sections.id"), nullable=True)
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    npt_date = Column(Date, nullable=False)
    start_time = Column(Time, nullable=False)
    end_time = Column(Time, nullable=False)
    duration_hours = Column(Float, nullable=False)
    npt_category = Column(String(100), nullable=False)
    npt_code = Column(String(50), nullable=False)
    npt_description = Column(Text, nullable=False)
    responsible_party = Column(String(200))
    department = Column(String(100))
    cost_impact = Column(Float)
    delay_days = Column(Float)
    safety_incident = Column(Boolean, default=False)
    root_cause = Column(Text)
    corrective_action = Column(Text)
    prevention_plan = Column(Text)
    status = Column(String(50), default="Active")
    resolved_date = Column(Date)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship(
        "Well",
        backref=backref("npt_reports", cascade="all, delete-orphan")
    )
    section = relationship("Section", backref="npt_reports")
    report = relationship("DailyReport", backref="npt_reports")
    creator = relationship("User", foreign_keys=[created_by])


class ActivityCode(Base):
    __tablename__ = "activity_codes"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=False)
    main_phase = Column(String(100), nullable=False)
    main_code = Column(String(50), nullable=False)
    sub_code = Column(String(50), nullable=False)
    code_name = Column(String(200), nullable=False)
    code_description = Column(Text)
    is_productive = Column(Boolean, default=True)
    is_npt = Column(Boolean, default=False)
    color_code = Column(String(10), default="#0078D4")
    usage_count = Column(Integer, default=0)
    total_hours = Column(Float, default=0.0)
    last_used = Column(Date)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship(
        "Well",
        backref=backref("activity_codes", cascade="all, delete-orphan")
    )
    creator = relationship("User", foreign_keys=[created_by])


class TimeDepthData(Base):
    __tablename__ = "time_depth_data"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=False)
    section_id = Column(Integer, ForeignKey("sections.id"), nullable=True)
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    timestamp = Column(DateTime, nullable=False)
    depth = Column(Float, nullable=False)
    activity_code = Column(String(50))
    rop = Column(Float)
    wob = Column(Float)
    rpm = Column(Float)
    torque = Column(Float)
    cumulative_time = Column(Float)
    daily_progress = Column(Float)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship(
        "Well",
        backref=backref("time_depth_data", cascade="all, delete-orphan")
    )
    section = relationship("Section", backref="time_depth_data")
    creator = relationship("User", foreign_keys=[created_by])


class ROPAnalysis(Base):
    __tablename__ = "rop_analysis"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=False)
    section_id = Column(Integer, ForeignKey("sections.id"), nullable=True)
    report_id = Column(
        Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True
    )
    analysis_date = Column(Date, nullable=False)
    start_depth = Column(Float, nullable=False)
    end_depth = Column(Float, nullable=False)
    avg_rop = Column(Float)
    max_rop = Column(Float)
    min_rop = Column(Float)
    rop_std_dev = Column(Float)
    formation_type = Column(String(100))
    bit_type = Column(String(50))
    hydraulics_efficiency = Column(Float)
    drill_string_config = Column(String(200))
    rop_chart_data = Column(JSON)
    depth_chart_data = Column(JSON)
    recommendations = Column(Text)
    efficiency_score = Column(Integer)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship(
        "Well",
        backref=backref("rop_analysis", cascade="all, delete-orphan")
    )
    section = relationship("Section", backref="rop_analysis")
    creator = relationship("User", foreign_keys=[created_by])

class ExportTemplate(Base):
    __tablename__ = "export_templates"

    id = Column(Integer, primary_key=True)
    name = Column(String(200), nullable=False)
    template_type = Column(String(50))
    description = Column(Text)
    well_selection = Column(JSON)
    report_selection = Column(JSON)
    date_range = Column(JSON)
    format_settings = Column(JSON)
    options = Column(JSON)
    layout_config = Column(JSON)
    styling = Column(JSON)
    headers_footers = Column(JSON)
    is_default = Column(Boolean, default=False)
    is_shared = Column(Boolean, default=False)
    shared_with = Column(JSON)
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    creator = relationship("User", foreign_keys=[created_by])


class DDRReportProfile(Base):
    """M54: one immutable version of a DDR report profile (insert-only)."""

    __tablename__ = "ddr_report_profiles"
    __table_args__ = (UniqueConstraint("profile_key", "version", name="uq_ddr_report_profile_version"),)

    id = Column(Integer, primary_key=True)
    profile_key = Column(String(100), nullable=False)
    version = Column(Integer, nullable=False)
    name = Column(String(200), nullable=False)
    operator = Column(String(200))
    report_format = Column(String(20), nullable=False, default="any")
    payload = Column(JSON, nullable=False)
    note = Column(Text)
    created_at = Column(DateTime, default=_now_utc, nullable=False)
    created_by = Column(Integer, ForeignKey("users.id"))

class DirectionalPlanRevision(Base):
    """M62: one immutable revision of a directional well plan.

    Inputs and results are written once; a change is a new revision with
    ``parent_id`` pointing at the revision it came from. Only ``status`` may
    change afterwards (draft -> approved -> archived), never the plan content.
    """

    __tablename__ = "directional_plan_revisions"
    __table_args__ = (UniqueConstraint("plan_key", "revision", name="uq_directional_plan_revision"),)

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id", ondelete="CASCADE"), nullable=False)
    wellbore_id = Column(Integer, ForeignKey("wellbores.id", ondelete="SET NULL"))
    plan_key = Column(String(64), nullable=False)
    name = Column(String(200), nullable=False)
    revision = Column(Integer, nullable=False)
    parent_id = Column(Integer, ForeignKey("directional_plan_revisions.id", ondelete="SET NULL"))
    status = Column(String(20), nullable=False, default="draft")
    method = Column(String(200), nullable=False)
    method_version = Column(String(100), nullable=False)
    inputs = Column(JSON, nullable=False)
    results = Column(JSON, nullable=False)
    note = Column(Text)
    created_at = Column(DateTime, default=_now_utc, nullable=False)
    created_by = Column(Integer, ForeignKey("users.id"))


class CalculationCase(Base):
    """M63: an immutable, named engineering calculation run (insert-only).

    ``inputs`` is the exact input set, ``results`` the displayed outputs, and
    ``method``/``method_version`` the calculator that produced them. Cloning
    or recalculating inserts a new case with ``parent_id``; nothing is edited.
    """

    __tablename__ = "calculation_cases"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id", ondelete="CASCADE"))
    wellbore_id = Column(Integer, ForeignKey("wellbores.id", ondelete="SET NULL"))
    calculator = Column(String(200), nullable=False)
    name = Column(String(200), nullable=False)
    method = Column(String(200), nullable=False)
    method_version = Column(String(100), nullable=False)
    inputs = Column(JSON, nullable=False)
    results = Column(JSON, nullable=False)
    parent_id = Column(Integer, ForeignKey("calculation_cases.id", ondelete="SET NULL"))
    note = Column(Text)
    created_at = Column(DateTime, default=_now_utc, nullable=False)
    created_by = Column(Integer, ForeignKey("users.id"))


class CalculationSourceLink(Base):
    """M70: structured lineage from a calculation case to the record it came from.

    One row per relationship (``link_type`` = ``recalculation_of``). The
    source is addressed by table name and primary key (history sources live in
    several tables, so no single FK is possible); ``source_well_id`` must equal
    the case's well, which the service checks. Insert-only (storage trigger).
    """

    __tablename__ = "calculation_source_links"

    id = Column(Integer, primary_key=True)
    case_id = Column(Integer, ForeignKey("calculation_cases.id", ondelete="CASCADE"), nullable=False)
    link_type = Column(String(40), nullable=False)
    source_table = Column(String(100), nullable=False)
    source_id = Column(Integer, nullable=False)
    source_well_id = Column(Integer, ForeignKey("wells.id", ondelete="CASCADE"))
    source_wellbore_id = Column(Integer, ForeignKey("wellbores.id", ondelete="SET NULL"))
    source_method = Column(String(200))
    source_method_version = Column(String(100))
    recalc_method = Column(String(200))
    recalc_method_version = Column(String(100))
    verification_status = Column(String(40), nullable=False)
    method_changed = Column(Boolean, nullable=False, default=False)
    source_fingerprint = Column(String(80), nullable=True)  # M365 (D87): record_identity content fingerprint
    created_at = Column(DateTime, default=_now_utc, nullable=False)


class CalculationArchiveMark(Base):
    """M286: archive / restore of a calculation-history record, as append-only events.

    A record is archived while its latest mark is ``ARCHIVE``. Archiving hides a record from the default
    workbench list. It never deletes, edits or re-runs the record, and the record stays citable and
    comparable. The source is addressed by table name and primary key, as in ``calculation_source_links``.
    ``source_created_at`` snapshots the source row's ``created_at``: a mark applies only while that row still
    exists with the same timestamp, so a record that later reuses a deleted row's id never inherits its marks.
    Every mark carries a reason and a mandatory audit record. Insert-only (storage guard
    ``trg_calculation_archive_mark_*``).
    """

    __tablename__ = "calculation_archive_marks"

    id = Column(Integer, primary_key=True)
    source_table = Column(String(100), nullable=False)
    source_id = Column(Integer, nullable=False)
    source_created_at = Column(DateTime, nullable=True)    # the source row's created_at when it was marked
    source_fingerprint = Column(String(80), nullable=True)  # M365 (D87): record_identity content fingerprint
    well_id = Column(Integer, ForeignKey("wells.id", ondelete="CASCADE"))
    action = Column(String(10), nullable=False)            # ARCHIVE | RESTORE
    reason = Column(Text, nullable=False)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    created_at = Column(DateTime, default=_now_utc, nullable=False)



class DdrValueState(Base):
    """M272: the recorded state of one numeric DDR header field (``core.ddr_value_states``, append-only).

    REPORTED / ZERO / CALCULATED / UNKNOWN / NOT_APPLICABLE / NOT_REPORTED. The latest event per (report, field)
    wins, and each event carries a mandatory audit record. Insert-only (storage guard ``trg_ddr_value_state_*``).
    The guard deletes a row only once its report is gone, so a report delete removes these after the report.
    """
    DELETED_AFTER_REPORT = True

    __tablename__ = "ddr_value_states"

    id = Column(Integer, primary_key=True)
    report_id = Column(Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=False)
    field = Column(String(60), nullable=False)
    state = Column(String(20), nullable=False)
    method = Column(Text)
    note = Column(Text)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    created_at = Column(DateTime, default=_now_utc, nullable=False)

# Nullable columns added after a table first shipped: (table, column, SQLite type).
def report_reference_action(model) -> str:
    """The declared ON DELETE action of ``model.report_id`` towards daily_reports ('' when none) - M116 D33."""
    column = model.__table__.c.get("report_id")
    actions = {str(fk.ondelete or "").upper() for fk in getattr(column, "foreign_keys", ())
               if fk.column.table.name == "daily_reports"}
    return actions.pop() if len(actions) == 1 else ""


ADDITIVE_COLUMNS = (
    # M365 (D87): content fingerprint of the source row (pre-M365 marks and links stay NULL = timestamp rule).
    ("calculation_archive_marks", "source_fingerprint", "VARCHAR(80)"),
    ("calculation_source_links", "source_fingerprint", "VARCHAR(80)"),
    # M173: decision history of a queued DDR review item (legacy rows stay NULL = no recorded history).
    ("import_review_items", "decision_history_json", "TEXT"),
    ("survey_revisions", "results_sha256", "VARCHAR(64)"),
    # M104: MSE lineage, recorded for new saves only (legacy rows stay NULL = unknown).
    ("mse_calculations", "wellbore_id", "INTEGER REFERENCES wellbores(id) ON DELETE SET NULL"),
    ("mse_calculations", "report_id", "INTEGER REFERENCES daily_reports(id) ON DELETE SET NULL"),
    ("mse_calculations", "input_source", "VARCHAR(80)"),
    ("mse_calculations", "lineage_version", "INTEGER"),
    # M123: MSE lineage v2 - explicit MD only, input units (legacy rows stay NULL = not recorded).
    ("mse_calculations", "md_m", "FLOAT"),
    ("mse_calculations", "md_entered_value", "FLOAT"),
    ("mse_calculations", "md_entered_unit", "VARCHAR(8)"),
    ("mse_calculations", "input_units_json", "JSON"),
    # M108: trajectory records carry their method version (legacy rows stay NULL = unversioned).
    ("trajectory_calculations", "method_version", "VARCHAR(120)"),
)


class SurveyRevision(Base):
    """M72: an immutable, numbered snapshot of a well's survey stations.

    Stations are stored canonically (MD in metres, inclination and azimuth in
    degrees) together with the declared source unit, azimuth reference and
    depth datum, the provenance of the rows and the minimum-curvature result
    and its SHA-256.  Rows are insert-only (storage trigger); a correction is
    a new revision (``replace``/``append``/``branch``) with ``parent_id``.
    """

    __tablename__ = "survey_revisions"
    __table_args__ = (UniqueConstraint("well_id", "revision", name="uq_survey_revision"),)

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id", ondelete="CASCADE"), nullable=False)
    wellbore_id = Column(Integer, ForeignKey("wellbores.id", ondelete="SET NULL"))
    revision = Column(Integer, nullable=False)
    parent_id = Column(Integer, ForeignKey("survey_revisions.id", ondelete="SET NULL"))
    mode = Column(String(20), nullable=False)
    source_type = Column(String(40), nullable=False)
    source_ref = Column(Text)
    source_unit = Column(String(10), nullable=False)
    azimuth_reference = Column(String(20), nullable=False)
    depth_datum = Column(String(40), nullable=False)
    stations_json = Column(Text, nullable=False)
    station_count = Column(Integer, nullable=False)
    stations_sha256 = Column(String(64), nullable=False)
    results_json = Column(Text, nullable=False)
    # M105: SHA-256 of the stored results (``RESULTS_HASH_VERSION``); NULL for revisions
    # saved before M105 - never backfilled (the row is immutable and the hash was not recorded).
    results_sha256 = Column(String(64))
    warnings_json = Column(Text)
    method = Column(String(100), nullable=False)
    method_version = Column(String(100), nullable=False)
    note = Column(Text)
    created_at = Column(DateTime, default=_now_utc, nullable=False)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))


class WellArchitectureRevision(Base):
    """M74: an immutable, numbered, validated well architecture.

    Components (sections, casing, liners, tubing, shoes, formations, packers,
    cement/TOC, accessories) are stored canonically (MD in metres, sizes in
    inches) with their SHA-256 and the validation result. Tied to a wellbore
    and, optionally, the survey revision it was drawn against. Insert-only
    (storage trigger); a change is a new revision with ``parent_id``.
    """

    __tablename__ = "well_architecture_revisions"
    __table_args__ = (UniqueConstraint("well_id", "revision", name="uq_well_architecture_revision"),)

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id", ondelete="CASCADE"), nullable=False)
    wellbore_id = Column(Integer, ForeignKey("wellbores.id", ondelete="SET NULL"))
    survey_revision_id = Column(Integer, ForeignKey("survey_revisions.id", ondelete="SET NULL"))
    revision = Column(Integer, nullable=False)
    parent_id = Column(Integer, ForeignKey("well_architecture_revisions.id", ondelete="SET NULL"))
    components_json = Column(Text, nullable=False)
    component_count = Column(Integer, nullable=False)
    components_sha256 = Column(String(64), nullable=False)
    validation_json = Column(Text, nullable=False)
    schema_version = Column(String(100), nullable=False)
    note = Column(Text)
    created_at = Column(DateTime, default=_now_utc, nullable=False)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))


class PlannedActivity(Base):
    """فعالیت‌های برنامه‌ریزی شده برای هر چاه و سکشن"""
    __tablename__ = "planned_activities"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id", ondelete="CASCADE"), nullable=False)
    section_id = Column(Integer, ForeignKey("sections.id", ondelete="CASCADE"), nullable=True)
    plan_id = Column(Integer, ForeignKey("well_plans.id", ondelete="CASCADE"), nullable=True)  # ← اضافه شد
    
    # اطلاعات فعالیت
    activity_name = Column(String(200), nullable=False)
    activity_code = Column(String(50))
    phase_code = Column(String(100))
    
    # زمان‌بندی برنامه
    planned_start = Column(DateTime, nullable=False)
    planned_end = Column(DateTime, nullable=False)
    planned_duration_hours = Column(Float)
    
    # اطلاعات عمق
    planned_depth_from = Column(Float)
    planned_depth_to = Column(Float)
    
    # پیشرفت
    progress_percent = Column(Float, default=0.0)
    is_completed = Column(Boolean, default=False)
    actual_duration_hours = Column(Float)
    
    # ارتباطات
    well = relationship(
        "Well",
        backref=backref("planned_activities", cascade="all, delete-orphan")
    )    
    
    
    section = relationship("Section", backref="planned_activities")
    plan = relationship("WellPlan", back_populates="activities") 
    
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)

class WellPlan(Base):
    """برنامه حفاری کلی چاه"""
    __tablename__ = "well_plans"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id", ondelete="CASCADE"), nullable=False)
    plan_name = Column(String(200), nullable=False)
    plan_version = Column(String(50), default="1.0")
    
    # اطلاعات کلی برنامه
    planned_spud_date = Column(Date)
    planned_finish_date = Column(Date)
    planned_total_days = Column(Float)
    planned_final_depth = Column(Float)
    
    # وضعیت
    is_active = Column(Boolean, default=True)
    description = Column(Text)
    
    well = relationship(
        "Well",
        backref=backref("plans", cascade="all, delete-orphan")
    )
    activities = relationship("PlannedActivity", back_populates="plan", cascade="all, delete-orphan") 
    
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    

# ==================== DWI/Procedure Tables ====================

class OperationalProcedure(Base):
    """جدول اصلی پروسیجرهای عملیاتی"""
    __tablename__ = "operational_procedures"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id", ondelete="CASCADE"), nullable=False)
    section_id = Column(Integer, ForeignKey("sections.id"), nullable=True)
    
    # اطلاعات کلی
    title = Column(String(300), nullable=False)
    procedure_type = Column(String(100))  # liner_running, cementing, casing_running, ...
    revision = Column(String(20), default="Rev 0")
    revision_date = Column(Date)
    
    # اطلاعات چاه (auto-fill)
    rig_name = Column(String(100))
    well_name = Column(String(100))
    field_name = Column(String(100))
    
    # وضعیت
    status = Column(String(50), default="Draft")  # Draft, Under Review, Approved, Superseded
    
    # افراد مسئول
    prepared_by = Column(String(100))
    checked_by = Column(String(100))
    approved_by = Column(String(100))
    
    # محتوا
    objective = Column(Text)
    hse_focus = Column(Text)
    general_notes = Column(Text)
    
    # تاریخچه
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    # روابط
    well = relationship(
        "Well",
        backref=backref("procedures", cascade="all, delete-orphan")
    )    
    steps = relationship("ProcedureStep", back_populates="procedure", 
                        cascade="all, delete-orphan", order_by="ProcedureStep.step_number")
    checklist_items = relationship("ProcedureChecklist", back_populates="procedure",
                                   cascade="all, delete-orphan")
    approvals = relationship("ProcedureApproval", back_populates="procedure",
                             cascade="all, delete-orphan")
    pjsm_meetings = relationship("PJSMRecord", back_populates="procedure",
                                  cascade="all, delete-orphan")


class ProcedureStep(Base):
    """مراحل پروسیجر"""
    __tablename__ = "procedure_steps"

    id = Column(Integer, primary_key=True)
    procedure_id = Column(Integer, ForeignKey("operational_procedures.id", ondelete="CASCADE"), 
                         nullable=False)
    
    step_number = Column(Integer, nullable=False)
    activity_description = Column(Text, nullable=False)
    parallel_activities = Column(Text)  # موارد موازی/یادآوری
    caution_notes = Column(Text)        # هشدارها
    
    # وضعیت اجرا
    is_completed = Column(Boolean, default=False)
    completed_by = Column(String(100))
    completed_at = Column(DateTime)
    remarks = Column(Text)
    
    created_at = Column(DateTime, default=_now_utc)
    
    procedure = relationship("OperationalProcedure", back_populates="steps")


class ProcedureChecklist(Base):
    """چک‌لیست پروسیجر"""
    __tablename__ = "procedure_checklists"

    id = Column(Integer, primary_key=True)
    procedure_id = Column(Integer, ForeignKey("operational_procedures.id", ondelete="CASCADE"),
                         nullable=False)
    
    category = Column(String(100))       # Equipment, HSE, Personnel, Materials
    item_description = Column(Text, nullable=False)
    responsible = Column(String(100))
    
    # تأیید
    verified = Column(Boolean, default=False)
    verified_by = Column(String(100))
    verified_at = Column(DateTime)
    
    # N/A
    not_applicable = Column(Boolean, default=False)
    remarks = Column(Text)
    
    sort_order = Column(Integer, default=0)
    created_at = Column(DateTime, default=_now_utc)
    
    procedure = relationship("OperationalProcedure", back_populates="checklist_items")


class ProcedureApproval(Base):
    """تأییدیه‌های پروسیجر"""
    __tablename__ = "procedure_approvals"

    id = Column(Integer, primary_key=True)
    procedure_id = Column(Integer, ForeignKey("operational_procedures.id", ondelete="CASCADE"),
                         nullable=False)
    
    role = Column(String(50))   # Prepared by, Checked by, Approved by
    name = Column(String(100))
    title = Column(String(100))
    signature_date = Column(Date)
    is_signed = Column(Boolean, default=False)
    comments = Column(Text)
    
    created_at = Column(DateTime, default=_now_utc)
    
    procedure = relationship("OperationalProcedure", back_populates="approvals")


class PJSMRecord(Base):
    """Pre-Job Safety Meeting"""
    __tablename__ = "pjsm_records"

    id = Column(Integer, primary_key=True)
    procedure_id = Column(Integer, ForeignKey("operational_procedures.id", ondelete="CASCADE"),
                         nullable=False)
    
    meeting_date = Column(DateTime, default=_now_utc)
    meeting_location = Column(String(200))
    conducted_by = Column(String(100))
    
    # شرکت‌کنندگان (JSON)
    attendees_json = Column(JSON)
    
    # موضوعات (JSON list)
    topics_discussed_json = Column(JSON)
    
    # اقدامات (JSON list)
    action_items_json = Column(JSON)
    
    hse_concerns = Column(Text)
    general_notes = Column(Text)
    
    created_at = Column(DateTime, default=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))
    
    procedure = relationship("OperationalProcedure", back_populates="pjsm_meetings")


class DrillPipeSpecRecord(Base):
    """Canonical drill-pipe *reference* specification (global master data).

    This is reference/master data, NOT operational data: it is deliberately
    global-scoped (no well/report/project FK), mirroring the existing
    ``procedure_templates`` / ``export_templates`` reusable-reference precedent.
    It must never be confused with operational drill-pipe *inventory*
    (``equipment_logs``, well/report-scoped) or a drill-string *run*.

    The row is written and read only through
    ``core.engineering.drill_pipe.DrillPipeSpec`` via the reference repository;
    ``payload_json`` holds the full spec (provenance, issues, unmapped extra) so
    a record round-trips losslessly. ``identity_fingerprint`` is the deterministic
    natural key (UNIQUE) derived from the spec's domain identity — never a row
    index.
    """
    __tablename__ = "drill_pipe_specs"

    id = Column(Integer, primary_key=True)
    identity_fingerprint = Column(String(400), nullable=False, unique=True)

    # Denormalized canonical columns (queryable); canonical units are
    # inches for diameters, ppf for weight, klbf for tensile.
    manufacturer = Column(String(200))
    model = Column(String(200))
    nominal_od_in = Column(Float)
    nominal_weight_ppf = Column(Float)
    grade = Column(String(100))
    connection = Column(String(100))
    nominal_id_in = Column(Float)
    tool_joint_od_in = Column(Float)
    tool_joint_id_in = Column(Float)
    drift_in = Column(Float)
    tensile_rating_klbf = Column(Float)

    # Provenance (reuses the spec's Provenance fields, flattened for queries).
    source = Column(String(200))
    source_revision = Column(String(100))
    status = Column(String(50), default="unverified")

    # Lossless full spec for round-trip reconstruction.
    payload_json = Column(Text)

    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    creator = relationship("User", foreign_keys=[created_by])


class TubularReferenceSet(Base):
    """M157: one *version* of a tubular reference library (DP/HWDP/DC/tool joint/casing/tubing/liner).

    Global reference data (no well FK). A set is DRAFT while items are added and becomes immutable once
    PUBLISHED (the repository refuses any change; ``content_fingerprint`` proves it). A revision is a new row
    with ``version + 1``; older versions stay readable so calculation snapshots that cite them remain valid.
    """
    __tablename__ = "tubular_reference_sets"
    __table_args__ = (UniqueConstraint("name", "version", name="uq_tubular_reference_set_version"),)

    id = Column(Integer, primary_key=True)
    name = Column(String(200), nullable=False)
    version = Column(Integer, nullable=False, default=1)
    status = Column(String(20), nullable=False, default="DRAFT")
    content_fingerprint = Column(String(64))
    notes = Column(Text)
    created_at = Column(DateTime, default=_now_utc)
    published_at = Column(DateTime)
    created_by = Column(Integer, ForeignKey("users.id"))

    items = relationship("TubularReferenceItem", back_populates="reference_set", cascade="all, delete-orphan")


class TubularReferenceItem(Base):
    """M157: one typed tubular specification inside a reference set, with full provenance.

    ``payload_json`` holds the lossless spec (every unknown field stays null - never a default) and its
    provenance (origin manufacturer/user/derived, document, URL, revision, page, units, licence, file
    fingerprint). ``fingerprint`` is the SHA-256 of that canonical payload.
    """
    __tablename__ = "tubular_reference_items"
    __table_args__ = (UniqueConstraint("set_id", "fingerprint", name="uq_tubular_reference_item"),)

    id = Column(Integer, primary_key=True)
    set_id = Column(Integer, ForeignKey("tubular_reference_sets.id", ondelete="CASCADE"), nullable=False, index=True)
    component_type = Column(String(20), nullable=False, index=True)
    designation = Column(String(200))
    nominal_od_in = Column(Float)
    weight_ppf = Column(Float)
    grade = Column(String(100))
    connection = Column(String(100))
    origin = Column(String(20), nullable=False)
    payload_json = Column(Text, nullable=False)
    fingerprint = Column(String(64), nullable=False)

    reference_set = relationship("TubularReferenceSet", back_populates="items")


class TorqueDragCalculationRecord(Base):
    """A persisted, reproducible Torque & Drag calculation run (history).

    This mirrors the existing ``trajectory_calculations`` convention (a
    ``*_json`` input snapshot + result blob + promoted summary columns +
    timestamps), but is **global-scoped**: ``well_id`` is optional because the
    Engineering Calculator (W13) is a standalone tool that is frequently used
    without a well context. When a well IS selected it is recorded for context,
    but it is never required and never part of the engineering identity.

    Reproducibility contract (see docs audit):

    * ``input_snapshot_json`` is the *complete* canonical historical input
      (survey + component specs + scalar parameters + engine method + snapshot
      schema version), built by
      ``core.engineering.torque_drag_persistence.build_snapshot``. It is
      self-contained: reconstruction never reads the mutable master catalog, so
      later catalog mutation cannot rewrite this run's history (§5/§7/§9).
    * ``result_json`` is the derived engine result at execution time.
    * ``method`` records the engine algorithm identity so a future numerical
      change is detectable rather than silent (§13).
    * ``reference_fingerprints_json`` lists the catalog reference identities the
      run used (engineering fingerprints, NOT database primary keys) for
      traceability (§8).

    Each save is a distinct historical *run* (an execution event); runs are not
    deduplicated (§14).
    """
    __tablename__ = "torque_drag_calculations"

    id = Column(Integer, primary_key=True)

    # Optional context (never required; not part of engineering identity).
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=True)
    label = Column(String(200))

    # Algorithm + snapshot identity for reproducibility.
    method = Column(String(200), nullable=False)
    snapshot_schema_version = Column(Integer, nullable=False, default=1)

    # Self-contained historical input snapshot and derived result.
    input_snapshot_json = Column(JSON, nullable=False)
    result_json = Column(JSON, nullable=True)

    # Reference traceability (engineering fingerprints, not DB ids).
    reference_fingerprints_json = Column(JSON, nullable=True)

    # Promoted headline claims (queryable; canonical klbf / ft-lbf).
    hookload_pickup_klbf = Column(Float)
    hookload_slackoff_klbf = Column(Float)
    hookload_rotating_klbf = Column(Float)
    surface_torque_rotating_ft_lbf = Column(Float)
    total_buoyed_weight_klbf = Column(Float)

    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship("Well", foreign_keys=[well_id])
    creator = relationship("User", foreign_keys=[created_by])


class CasingCalculationRecord(Base):
    """A persisted, reproducible Casing-strength calculation run (history).

    This is DrillMaster's SECOND persistent engineering calculation. It follows
    the same historical-integrity principles proven for Torque & Drag (frozen
    self-contained input snapshot + full derived result + engine method +
    snapshot schema version + promoted summary columns + timestamps), but it is
    an INDEPENDENT concrete model — casing has a different input class (no
    survey; pipe geometry + pressures/loads/design factors) and a different
    result (flat scalar ratings), so it is not forced into a shared ORM base
    (mission §18/§19: keep implementations concrete unless the ORM shape is
    genuinely shared, which it is not).

    Global-scoped: ``well_id`` is optional because the Engineering Calculator
    (W13) casing-strength tool is frequently used without a well context.

    IMPORTANT honesty note (mission §13): unlike drill pipe, the casing "Select
    from API 5CT database" dialog is backed by a HARD-CODED preset table with no
    durable persisted identity/provenance. This record therefore does NOT store
    a reference fingerprint — the frozen numeric snapshot fully reconstructs the
    calculation on its own, and claiming catalog traceability would be
    misleading. If an authoritative casing catalog is built later, a fingerprint
    column can be added then.
    """
    __tablename__ = "casing_calculations"

    id = Column(Integer, primary_key=True)

    # Optional context (never required; not part of engineering identity).
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=True)
    label = Column(String(200))

    # Algorithm + snapshot identity for reproducibility.
    method = Column(String(200), nullable=False)
    snapshot_schema_version = Column(Integer, nullable=False, default=1)

    # Self-contained historical input snapshot and derived result.
    input_snapshot_json = Column(JSON, nullable=False)
    result_json = Column(JSON, nullable=True)

    # Promoted headline claims (queryable; canonical psi / lbf).
    burst_rating_psi = Column(Float)
    collapse_rating_psi = Column(Float)
    pipe_body_yield_lbf = Column(Float)
    governing_burst_psi = Column(Float)
    governing_collapse_psi = Column(Float)
    governing_tension_lbf = Column(Float)

    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship("Well", foreign_keys=[well_id])
    creator = relationship("User", foreign_keys=[created_by])


class CementCalculationRecord(Base):
    """A persisted, reproducible Cement job-volume calculation run (history).

    This is DrillMaster's THIRD persistent engineering calculation. It follows
    the same historical-integrity principles proven for Torque & Drag and Casing
    (frozen self-contained input snapshot + full derived result + engine method
    + snapshot schema version + promoted summary columns + timestamps), but it is
    again an INDEPENDENT concrete model. Cement's input class (hole/casing
    geometry + multi-leg slurry program + hydrostatic column) and its result
    (mixed scalars PLUS nested ``lead``/``tail`` legs and a ``stacked_hydrostatic``
    layer list) differ from both prior calculations, so it is deliberately not
    forced into a shared ORM base (mission §28/§33/§34: keep implementations
    concrete unless the ORM shape is genuinely shared, which it is not).

    Global-scoped: ``well_id`` is optional because the Engineering Calculator
    (W13) cement worksheet is frequently used without a well context.

    Reference note (mission §23): cement job-volume inputs are direct engineering
    values (geometry, lengths, densities, yields) with NO catalog/preset behind
    them, so — like casing — this record stores NO reference fingerprint. The
    frozen numeric snapshot alone fully reconstructs the run.
    """
    __tablename__ = "cement_calculations"

    id = Column(Integer, primary_key=True)

    # Optional context (never required; not part of engineering identity).
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=True)
    label = Column(String(200))

    # Algorithm + snapshot identity for reproducibility.
    method = Column(String(200), nullable=False)
    snapshot_schema_version = Column(Integer, nullable=False, default=1)

    # Self-contained historical input snapshot and derived result.
    input_snapshot_json = Column(JSON, nullable=False)
    result_json = Column(JSON, nullable=True)

    # Promoted headline claims (queryable; canonical bbl / sacks / psi).
    slurry_volume_bbl = Column(Float)
    annular_with_excess_bbl = Column(Float)
    displacement_volume_bbl = Column(Float)
    total_pump_bbl = Column(Float)
    sacks = Column(Float)
    hydrostatic_psi = Column(Float)

    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship("Well", foreign_keys=[well_id])
    creator = relationship("User", foreign_keys=[created_by])


class WellControlKillSheetCalculationRecord(Base):
    """A persisted, reproducible Well Control **kill sheet** run (history).

    DrillMaster's FOURTH persistent engineering calculation — and its first
    *composite* one. Unlike Torque & Drag, Casing and Cement (each a single
    engine call), a kill sheet runs three ``WellControlEngine`` calls plus
    domain-level derived arithmetic and a choke schedule, producing a bespoke
    ``KillSheetResult``. The historical claim is owned by the COMPOSITE, so this
    record stores the composite's frozen canonical input snapshot and its whole
    correctness-relevant result — NOT three separate sub-engine records (mission
    §51/§70). It is again an INDEPENDENT concrete model: the kill sheet's input
    (well geometry + mud/kick state + pump program + immutable pipe program) and
    result (scalars PLUS nested string/annular detail lists PLUS a choke
    schedule) differ from all three prior calculations, so it is deliberately not
    forced into a shared ORM base (mission §49: keep implementations concrete
    unless the ORM shape is genuinely shared, which it is not).

    Global-scoped: ``well_id`` is optional because the W13 Well Control worksheet
    is frequently used without a well context.

    Reference note (mission §35/§36): the kill-sheet pipe program is a MIXED
    reference (built-in presets / optional DrillPipe catalog / manual entry), but
    the calculation consumes only each segment's numeric od/id/length/type, which
    are frozen into the snapshot. Reconstruction needs no live catalog, so this
    record stores NO reference fingerprint — the frozen numeric snapshot alone
    reproduces the run.
    """
    __tablename__ = "well_control_kill_sheet_calculations"

    id = Column(Integer, primary_key=True)

    # Optional context (never required; not part of engineering identity).
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=True)
    label = Column(String(200))

    # Algorithm + snapshot identity for reproducibility.
    method = Column(String(200), nullable=False)
    snapshot_schema_version = Column(Integer, nullable=False, default=1)

    # Self-contained historical input snapshot and whole derived result.
    input_snapshot_json = Column(JSON, nullable=False)
    result_json = Column(JSON, nullable=True)

    # Promoted headline claims (queryable; safety-critical figures).
    kill_mw_ppg = Column(Float)
    icp_psi = Column(Float)
    fcp_psi = Column(Float)
    maasp_psi = Column(Float)
    total_well_vol_bbl = Column(Float)
    stk_total = Column(Float)
    kick_height_ft = Column(Float)

    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship("Well", foreign_keys=[well_id])
    creator = relationship("User", foreign_keys=[created_by])


class MSECalculationRecord(Base):
    """A persisted, reproducible MSE (Teale) calculation run (history).

    DrillMaster's FIFTH persistent engineering calculation. It follows the same
    historical-integrity principles proven for the four prior calculations
    (frozen self-contained input snapshot + full derived result + engine method
    + snapshot schema version + promoted summary columns + timestamps), but it is
    again an INDEPENDENT concrete model. MSE's input set (five drilling
    parameters — WOB, RPM, torque, ROP, bit diameter) and its flat scalar result
    (mse_psi decomposed into axial/rotary terms + derived bit area) differ from
    all four prior calculations, so it is deliberately not forced into a shared
    ORM base (mission §42/§43/§45: keep implementations concrete unless the ORM
    shape is genuinely shared, which it is not).

    Global-scoped: ``well_id`` is optional because the Engineering Calculator
    (W13) Bit Hydraulics worksheet is frequently used without a well context.

    Reference note (mission §24/§25): every MSE input is a direct drilling
    parameter (WOB/RPM/torque/ROP/bit diameter) with NO catalog/preset behind it
    — the W13 bit diameter is a direct user value, not a Bit-catalog lookup — so
    this record stores NO reference fingerprint. The frozen numeric snapshot
    alone fully reconstructs the run.
    """
    __tablename__ = "mse_calculations"

    id = Column(Integer, primary_key=True)

    # Optional context (never required; not part of engineering identity).
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=True)
    label = Column(String(200))

    # Algorithm + snapshot identity for reproducibility.
    method = Column(String(200), nullable=False)
    snapshot_schema_version = Column(Integer, nullable=False, default=1)

    # Self-contained historical input snapshot and derived result.
    input_snapshot_json = Column(JSON, nullable=False)
    result_json = Column(JSON, nullable=True)

    # Promoted headline claims (queryable; canonical psi / in²).
    mse_psi = Column(Float)
    axial_term_psi = Column(Float)
    rotary_term_psi = Column(Float)
    bit_area_in2 = Column(Float)

    # M104 lineage (additive, nullable): the wellbore and daily report selected when the run was saved
    # (validated to belong to ``well_id``), where the inputs came from, and the lineage schema version.
    # NULL ``lineage_version`` = saved before M104: lineage unknown, never backfilled.
    wellbore_id = Column(Integer, ForeignKey("wellbores.id", ondelete="SET NULL"), nullable=True)
    report_id = Column(Integer, ForeignKey("daily_reports.id", ondelete="SET NULL"), nullable=True)
    input_source = Column(String(80))
    lineage_version = Column(Integer)
    # M123 (D6) lineage v2, additive and nullable: the measured depth of the run ONLY when the user entered it
    # (canonical metres plus the exact entered value and unit), and the units of the frozen inputs.  Never
    # derived from a report, a survey or the current selection; NULL = not recorded.
    md_m = Column(Float)
    md_entered_value = Column(Float)
    md_entered_unit = Column(String(8))
    input_units_json = Column(JSON)

    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship("Well", foreign_keys=[well_id])
    creator = relationship("User", foreign_keys=[created_by])


class MSELineageRepair(Base):
    """M123 (D6): one audited repair of ONE unknown lineage field of a stored MSE run.

    Append-only (storage guard ``trg_mse_lineage_repair_*``; insert-only policy).  The MSE record itself is
    never rewritten: a repair is a separate, attributed annotation with the evidence, the reason, the
    confirming user, the timestamp and the before/after values.  Only a field that is unknown on the record
    (and not already repaired) can be repaired; the value must belong to the record's well.  ``value_label``
    freezes the human-readable value at repair time, so the evidence stays readable after a report delete
    unlinks ``report_id`` (D33) or a wellbore delete unlinks ``wellbore_id``.
    """
    __tablename__ = "mse_lineage_repairs"

    id = Column(Integer, primary_key=True)
    mse_calculation_id = Column(Integer, ForeignKey("mse_calculations.id", ondelete="CASCADE"), nullable=False)
    well_id = Column(Integer, ForeignKey("wells.id", ondelete="CASCADE"), nullable=False)
    field = Column(String(20), nullable=False)          # 'wellbore_id' | 'report_id' | 'md_m'
    wellbore_id = Column(Integer, ForeignKey("wellbores.id", ondelete="SET NULL"))
    report_id = Column(Integer, ForeignKey("daily_reports.id", ondelete="SET NULL"))
    md_m = Column(Float)
    md_entered_value = Column(Float)
    md_entered_unit = Column(String(8))
    value_label = Column(String(200), nullable=False)
    before_value = Column(String(200), nullable=False)
    evidence = Column(Text, nullable=False)
    reason = Column(Text, nullable=False)
    confirmed_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    confirmed_at = Column(DateTime, nullable=False, default=_now_utc)
    method_version = Column(String(60), nullable=False)


class NPTEventDecision(Base):
    """M134: one audited user decision for an UNCERTAIN NPT group (register events ↔ DDR time-log NPT rows).

    Append-only (storage guard ``trg_npt_event_decision_*``; insert-only policy). The row ids are frozen evidence,
    not foreign keys: a later edit or delete of a register event, a time-log row or a report never rewrites the
    decision; ``rows_sha256`` (the rows' times, durations and reports at decision time) makes it STALE instead.
    The confirming user is the session's identified actor; a mandatory audit record is written with it.
    """
    __tablename__ = "npt_event_decisions"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id", ondelete="CASCADE"), nullable=False)
    register_ids_json = Column(Text, nullable=False)
    time_log_ids_json = Column(Text, nullable=False)
    rows_sha256 = Column(String(64), nullable=False)
    decision = Column(String(20), nullable=False)          # 'SAME_EVENT' | 'DIFFERENT_EVENTS'
    group_label = Column(String(300), nullable=False)
    evidence = Column(Text, nullable=False)
    reason = Column(Text, nullable=False)
    confirmed_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    confirmed_at = Column(DateTime, nullable=False, default=_now_utc)
    method_version = Column(String(60), nullable=False)


class TrajectoryViewRevision(Base):
    """M178: one immutable revision of a named, saved Well Trajectory Viewer view.

    Replaces the legacy W6 "Trajectory Plot" save (``trajectory_plots``: report-bound, unnamed, no well, wellbore
    or revision binding). A view is bound to its well, optionally to a wellbore and to the survey revision it
    shows, and stores a snapshot of the composed stations (canonical metres / degrees / deg per 30 m) and the
    SHA-256 of the input stations, so a reopened view is compared with the current data (MATCH / DIFFERENT /
    NOT_REPRODUCIBLE / UNREADABLE) instead of being silently redrawn from changed surveys.

    Insert-only (storage guard ``trg_trajectory_view_*``; insert-only policy). Revise, clone, archive and
    restore each insert a new row; ``view_key`` groups the revisions of one view, ``parent_id`` is the lineage.
    ``source_report_id`` is frozen evidence (a report scope), not a foreign key.
    """
    __tablename__ = "trajectory_view_revisions"
    __table_args__ = (UniqueConstraint("view_key", "revision", name="uq_trajectory_view_revision"),)

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id", ondelete="CASCADE"), nullable=False)
    wellbore_id = Column(Integer, ForeignKey("wellbores.id", ondelete="SET NULL"))
    view_key = Column(String(36), nullable=False)
    revision = Column(Integer, nullable=False)
    parent_id = Column(Integer, ForeignKey("trajectory_view_revisions.id", ondelete="SET NULL"))
    action = Column(String(20), nullable=False)            # CREATE | REVISE | CLONE | ARCHIVE | RESTORE
    status = Column(String(20), nullable=False)            # ACTIVE | ARCHIVED
    name = Column(String(200), nullable=False)
    source_kind = Column(String(30), nullable=False)       # survey_points | survey_revision
    source_report_id = Column(Integer)
    survey_revision_id = Column(Integer, ForeignKey("survey_revisions.id", ondelete="SET NULL"))
    source_sha256 = Column(String(64), nullable=False)
    settings_json = Column(Text, nullable=False)
    stations_json = Column(Text, nullable=False)
    station_count = Column(Integer, nullable=False)
    stations_sha256 = Column(String(64), nullable=False)
    trajectory_json = Column(Text, nullable=False)
    method = Column(String(100), nullable=False)
    method_version = Column(String(100), nullable=False)
    note = Column(Text)
    created_at = Column(DateTime, default=_now_utc, nullable=False)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))


class ProcedureProgramRevision(Base):
    """M665-M674 (W14 v2): one immutable event of an operational procedure program.

    ``program_key`` groups the rows of one program; ``revision`` numbers every row (content change or workflow
    action) and ``content_revision`` only the content changes. ``content_json`` is the canonical structured program
    (``core.procedure_program.SCHEMA_VERSION``) and ``content_sha256`` its SHA-256. Workflow states: Draft, In
    Review, Changes Requested, Reviewed, Approved (``core.procedure_program.TRANSITIONS``). An Approved row is a
    DrillMaster workflow state recorded by a named user's action - not a signature and not field acceptance.

    Insert-only (storage guard ``trg_procedure_program_*``; insert-only policy); only the nullable references may
    be cleared by their FK ``SET NULL``.
    """
    __tablename__ = "procedure_program_revisions"
    __table_args__ = (UniqueConstraint("program_key", "revision", name="uq_procedure_program_revision"),)

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id", ondelete="CASCADE"), nullable=False)
    program_key = Column(String(36), nullable=False)
    revision = Column(Integer, nullable=False)
    content_revision = Column(Integer, nullable=False)
    parent_id = Column(Integer, ForeignKey("procedure_program_revisions.id", ondelete="SET NULL"))
    action = Column(String(30), nullable=False)          # create | revise | submit | request_changes | review | approve
    status = Column(String(30), nullable=False)          # Draft | In Review | Changes Requested | Reviewed | Approved
    schema_version = Column(String(40), nullable=False)
    title = Column(String(300), nullable=False)
    content_json = Column(Text, nullable=False)
    content_sha256 = Column(String(64), nullable=False)
    comment = Column(Text)
    actor_name = Column(String(100), nullable=False)
    created_at = Column(DateTime, default=_now_utc, nullable=False)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))


class MudVolumeCalculationRecord(Base):
    """A persisted, reproducible Mud Volume balance calculation run (history).

    DrillMaster's SIXTH persistent engineering calculation. It follows the same
    historical-integrity principles proven for the five prior calculations
    (frozen self-contained input snapshot + full derived result + engine method
    + snapshot schema version + promoted summary columns + timestamps), but it is
    again an INDEPENDENT concrete model. The mud volume balance input set (eight
    bbl volume terms) and its flat scalar result (input echo + final_volume_bbl
    + net_change_bbl) differ from all five prior calculations, so it is
    deliberately not forced into a shared ORM base (mission §36/§39/§41: keep
    implementations concrete unless the ORM shape is genuinely shared, which it
    is not).

    Global-scoped: ``well_id`` is optional because the Engineering Calculator
    (W13) mud worksheet is frequently used without a well context.

    Reference note (mission §22): every input is a direct engineering volume in
    bbl with NO catalog/preset behind it, so this record stores NO reference
    fingerprint. The frozen numeric snapshot alone fully reconstructs the run.
    """
    __tablename__ = "mud_volume_calculations"

    id = Column(Integer, primary_key=True)

    # Optional context (never required; not part of engineering identity).
    well_id = Column(Integer, ForeignKey("wells.id"), nullable=True)
    label = Column(String(200))

    # Algorithm + snapshot identity for reproducibility.
    method = Column(String(200), nullable=False)
    snapshot_schema_version = Column(Integer, nullable=False, default=1)

    # Self-contained historical input snapshot and derived result.
    input_snapshot_json = Column(JSON, nullable=False)
    result_json = Column(JSON, nullable=True)

    # Promoted headline claims (queryable; canonical bbl).
    active_volume_bbl = Column(Float)
    final_volume_bbl = Column(Float)
    net_change_bbl = Column(Float)

    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship("Well", foreign_keys=[well_id])
    creator = relationship("User", foreign_keys=[created_by])


class ProcedureTemplate(Base):
    """قالب‌های آماده پروسیجر"""
    __tablename__ = "procedure_templates"

    id = Column(Integer, primary_key=True)
    name = Column(String(200), nullable=False)
    procedure_type = Column(String(100), nullable=False)
    description = Column(Text)
    
    # محتوای قالب (JSON)
    template_steps_json = Column(JSON)
    template_checklist_json = Column(JSON)
    template_hse_json = Column(JSON)
    
    is_default = Column(Boolean, default=False)
    created_at = Column(DateTime, default=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

class CostRecord(Base):
    """رکورد هزینه"""
    __tablename__ = "cost_records"

    id = Column(Integer, primary_key=True)
    well_id = Column(Integer, ForeignKey("wells.id", ondelete="CASCADE"), nullable=False)
    
    category = Column(String(100), nullable=False)
    description = Column(Text)
    planned_cost = Column(Float)
    actual_cost = Column(Float)
    variance = Column(Float)
    # No currency default: an unspecified currency stays NULL (unknown) rather
    # than being silently asserted as USD (§9 no-fabrication). Callers set it
    # explicitly when the source provides a code.
    currency = Column(String(10))
    
    cost_date = Column(Date)
    afe_number = Column(String(50))
    vendor = Column(String(200))
    invoice_number = Column(String(100))
    
    cost_type = Column(String(50), default="OPEX")
    status = Column(String(50), default="Pending")
    
    created_at = Column(DateTime, default=_now_utc)
    updated_at = Column(DateTime, default=_now_utc, onupdate=_now_utc)
    created_by = Column(Integer, ForeignKey("users.id"))

    well = relationship(
        "Well",
        backref=backref("cost_records", cascade="all, delete-orphan")
    )    
@event.listens_for(CostRecord, "before_insert")
@event.listens_for(CostRecord, "before_update")
def _canonicalize_cost_record(_mapper, _connection, record):
    """All ORM writers, including atomic import, share derived cost semantics."""
    from core.cost_semantics import canonical_variance, normalize_currency
    from core.engineering.result import optional_number
    record.planned_cost = optional_number(record.planned_cost, "planned_cost")
    record.actual_cost = optional_number(record.actual_cost, "actual_cost")
    record.currency = normalize_currency(record.currency)
    record.variance = canonical_variance(record.planned_cost, record.actual_cost)


class Document(Base):
    """An imported reference document (M44 document library).

    Library-wide (not tied to a well, so well deletion is unaffected).  The
    SHA-256 of the file bytes prevents importing the same file twice.
    """
    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("sha256", name="uq_documents_sha256"),)

    id = Column(Integer, primary_key=True)
    file_name = Column(String(260), nullable=False)
    sha256 = Column(String(64), nullable=False)
    size_bytes = Column(Integer, nullable=False)
    kind = Column(String(20), nullable=False)            # pdf | text | image
    page_count = Column(Integer, nullable=False)          # pages in the source file
    status = Column(String(30), nullable=False)           # extraction outcome at import
    imported_at = Column(DateTime, default=_now_utc, nullable=False)
    imported_by = Column(String(100))
    note = Column(Text)

    pages = relationship("DocumentPage", backref="document", cascade="all, delete-orphan",
                         order_by="DocumentPage.page_no")
    # M45: user-confirmed well/report links leave with the document.
    links = relationship("DocumentLink", cascade="all, delete-orphan", passive_deletes=True)


class DocumentPage(Base):
    """Reviewed text of one page/location of a document; the search unit."""
    __tablename__ = "document_pages"
    __table_args__ = (UniqueConstraint("document_id", "page_no", name="uq_document_pages_page"),)

    id = Column(Integer, primary_key=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    page_no = Column(Integer, nullable=False)             # 1-based page (or section) in the source
    location = Column(String(60), nullable=False)         # "page 3", "lines 81-160", "image"
    text = Column(Text, nullable=False)
    method = Column(String(20), nullable=False)           # pdf-text | text-file | ocr
    review_status = Column(String(20), nullable=False)    # extracted | approved | edited
    confidence = Column(Float)                            # OCR engine score (not a probability)


class DocumentLink(Base):
    """A user-confirmed link from a library document to a well and, optionally,
    one of that well's daily reports (M45, see core/document_links.py).

    Written only by ``DocumentLinkService`` after an explicit user action;
    never inferred from the text.  ``report_id`` NULL means a well-level link.
    ``page_no`` is the optional anchor page opened from the well/report page.
    A link leaves with its document, well or report; the audit trail keeps
    its history.  The ownership guard rejects a report of another well.
    """
    __tablename__ = "document_links"
    __table_args__ = (
        UniqueConstraint("document_id", "well_id", "report_id", name="uq_document_links_target"),
        # SQLite treats NULLs as distinct in UNIQUE constraints, so the
        # well-level link (report_id NULL) needs its own partial unique index.
        Index("uq_document_links_well_level", "document_id", "well_id", unique=True,
              sqlite_where=sql_text("report_id IS NULL")),
    )

    id = Column(Integer, primary_key=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    well_id = Column(Integer, ForeignKey("wells.id", ondelete="CASCADE"), nullable=False)
    report_id = Column(Integer, ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=True)
    page_no = Column(Integer)                             # optional anchor page of the document
    note = Column(String(200))
    linked_at = Column(DateTime, default=_now_utc, nullable=False)
    linked_by = Column(String(100))


# ----------------------------------------------------------------------
# DatabaseManager class with updated save/get methods for key tables
# ----------------------------------------------------------------------
# Secondary indexes (schema v6) are declared in one audited module and
# attached to the single model registry here; see core/schema_indexes.py.
from core import schema_indexes as _schema_indexes  # noqa: E402

_schema_indexes.install(Base.metadata)


class DatabaseManager:
    def __init__(self, bootstrap_passwords=None):
        self._bootstrap_override = dict(bootstrap_passwords) if bootstrap_passwords is not None else None
        self.engine = None
        self.Session = None
        self.last_diagnostic = None
        # v3 adds wellbore attribution. v4 adds the distinct nullable DDR
        # header `mw_pcf` measurement; the non-destructive v3->v4 upgrade is
        # applied in _apply_safe_schema_upgrades. v5 (M43) adds the
        # login_throttle table (persistent lockout state); it is created by the
        # generic missing-table step, and the version bump makes older
        # applications - which would ignore lockouts - refuse the database.
        # v6 (M43) adds the audited secondary indexes of core/schema_indexes.py
        # (additive; created by name after all column upgrades).
        self.schema_version = 6
        from core.authorization import AuthorizationState
        self._authorization = AuthorizationState(audit_writer=self._record_authorization_denials)

        # Mutable database state belongs in the OS user-data directory, not
        # beside the installed package. Tests and operators can override this
        # with DRILLMASTER_DB_PATH or by assigning db_path before initialize().
        self.db_path = configured_database_path()

    @property
    def _get_current_user_info(self):
        """دریافت اطلاعات کاربر جاری به صورت lazy"""
        try:
            from core.permissions import permissions
            return {
                'user_id': permissions.user_id,
                'username': permissions.username,
            }
        except Exception:
            return {'user_id': None, 'username': 'system'}
            
    def initialize(self):
        """Open the database, validate its version, and apply one atomic migration."""
        try:
            runtime_environment()  # reject ambiguous/unknown modes before touching disk
            self.last_diagnostic = None
            if self.db_path != ":memory:":
                Path(self.db_path).expanduser().parent.mkdir(parents=True, exist_ok=True)
            from core import sqlite_connection

            from core import db_maintenance

            timeout_ms = sqlite_connection.busy_timeout_ms()
            # Restore must refuse new connections/checkouts and drain the ones
            # in use; the gate exists before the engine so it can guard the
            # pool's connection creator.
            gate = db_maintenance.gate_for(self)
            self.engine = self._create_engine(gate, timeout_ms)
            db_maintenance.install_gate(self)

            self.Session = sessionmaker(bind=self.engine, autoflush=False, autocommit=False,
                                        info={"authorization": self._authorization_state()})
            # Reject a future schema before create_all can create any new
            # application tables around it.
            self._reject_future_schema()
            self._apply_safe_schema_upgrades()
            self._verify_import_schema()
            if self.db_path != ":memory:":
                # M136: owner-only (0600) on POSIX; reported, never fatal (core.file_protection).
                from core import file_protection
                self.file_protection = file_protection.protect_database_files(str(Path(self.db_path).expanduser()))
            from core.authorization import system_scope
            with system_scope():
                self.create_default_data()
            return True
        except CredentialLifecycleError as exc:
            self.last_diagnostic = {"credential_error": True, "code": exc.code,
                                    "message": str(exc), "stage": "authentication.bootstrap"}
            logger.error("Database credential initialization blocked: %s", exc)
            return False
        except SchemaMigrationError as exc:
            self.last_diagnostic = exc.issue.to_dict()
            logger.error("Database schema migration failed: %s", exc.issue.message, exc_info=True)
            return False
        except Exception as exc:
            issue = PersistenceIssue.from_exception(
                exc,
                stage="schema.initialization",
                entity="database",
                operation="initialize",
            )
            self.last_diagnostic = issue.to_dict()
            logger.error("Database initialization failed: %s", exc, exc_info=True)
            return False

        finally:
            self._bootstrap_override = None  # first-run UI secrets are not retained on the manager

    def _create_engine(self, gate, timeout_ms: int):
        """One engine per manager: a real pool for a file, one connection for ``:memory:``.

        File-backed (M47): ``QueuePool`` - each session checks out its own
        DB-API connection, so one session's rollback, close or failed flush
        cannot affect another's transaction, and no connection is used by two
        threads at once. Every new connection is opened by
        ``sqlite_connection.connect`` (settings applied and verified, fail
        closed) inside ``gate.connecting()`` so restore can refuse it.

        In-memory (tests only): every ``:memory:`` connection is a separate
        empty database, so one shared connection (``StaticPool``) is the only
        way the schema and data are visible to all sessions. That engine is
        not safe for concurrent use and is never evidence of file-backed
        concurrency behaviour.
        """
        from sqlalchemy import event
        from sqlalchemy.pool import QueuePool

        from core import sqlite_connection

        common = {"echo": False, "pool_pre_ping": True,
                  # account hashes must not appear in SQL exception parameters
                  "hide_parameters": True}
        if self.db_path == ":memory:":
            engine = create_engine(
                "sqlite:///:memory:",
                connect_args={"check_same_thread": False, "timeout": timeout_ms / 1000},
                poolclass=StaticPool, **common)

            @event.listens_for(engine, "connect")
            def configure_memory(dbapi_connection, connection_record):
                connection_record.info["sqlite_settings"] = sqlite_connection.configure(
                    dbapi_connection, timeout_ms=timeout_ms)
            return engine

        path = self.db_path

        def open_connection():
            with gate.connecting():
                return sqlite_connection.connect(path, timeout_ms=timeout_ms, check_same_thread=False)

        engine = create_engine(f"sqlite:///{path}", creator=open_connection, poolclass=QueuePool,
                               **sqlite_connection.pool_settings(), **common)

        @event.listens_for(engine, "connect")
        def record_settings(dbapi_connection, connection_record):
            # Every DB-API connection (initial, after dispose, after a failed
            # pre-ping) was configured by open_connection; keep the read-back.
            connection_record.info["sqlite_settings"] = sqlite_connection.effective_settings(
                dbapi_connection)

        @event.listens_for(engine, "checkout")
        def require_foreign_keys(dbapi_connection, connection_record, connection_proxy):
            # Fail closed: a pooled connection that no longer enforces foreign
            # keys (e.g. a migration's PRAGMA foreign_keys=OFF that could not
            # be undone) is discarded and replaced, never reused.
            if dbapi_connection.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
                from sqlalchemy.exc import DisconnectionError

                raise DisconnectionError("pooled SQLite connection lost foreign-key enforcement")
        return engine

    def connection_diagnostics(self) -> dict:
        """Pool and maintenance-gate counts for logs and tests (no SQL, no data)."""
        engine = self.engine
        pool = getattr(engine, "pool", None)
        info = {"pool": type(pool).__name__ if pool is not None else None}
        for name in ("checkedout", "checkedin", "overflow", "size"):
            method = getattr(pool, name, None)
            if callable(method):
                info[name] = method()
        gate = getattr(self, "_maintenance_gate", None)
        if gate is not None:
            info["gate"] = gate.snapshot()
        return info

    @staticmethod
    def _quote_sqlite_identifier(value: str) -> str:
        return '"' + str(value).replace('"', '""') + '"'

    def _raw_table_exists(self, connection, table_name: str) -> bool:
        row = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table_name,),
        ).fetchone()
        return row is not None

    def _raw_schema_version(self, connection) -> Optional[int]:
        if not self._raw_table_exists(connection, "schema_version"):
            return None
        rows = connection.execute("SELECT version FROM schema_version ORDER BY version").fetchall()
        if not rows:
            return None
        versions = [int(row[0]) for row in rows if row[0] is not None]
        if not versions:
            return None
        return max(versions)

    def _reject_future_schema(self):
        raw = self.engine.raw_connection()
        try:
            version = self._raw_schema_version(raw)
            if version is not None and version > self.schema_version:
                issue = PersistenceIssue(
                    stage="schema.compatibility",
                    entity="schema_version",
                    field="version",
                    original_value=version,
                    normalized_value=version,
                    expected_type=f"supported schema <= {self.schema_version}",
                    operation="verify",
                    message=(
                        f"Unsupported future database schema version {version}; "
                        f"this application supports version {self.schema_version}"
                    ),
                    status=ImportStatus.PERSISTENCE_ERROR.value,
                )
                raise SchemaMigrationError(issue)
        finally:
            raw.close()

    @staticmethod
    def _split_sql_definitions(body: str) -> list[str]:
        """Split a CREATE TABLE body on top-level commas only."""
        pieces, start, depth = [], 0, 0
        quote = None
        i = 0
        while i < len(body):
            char = body[i]
            if quote:
                if char == quote:
                    if i + 1 < len(body) and body[i + 1] == quote:
                        i += 1
                    else:
                        quote = None
            elif char in "'\"`":
                quote = char
            elif char == "[":
                quote = "]"
            elif char == "(":
                depth += 1
            elif char == ")":
                depth = max(0, depth - 1)
            elif char == "," and depth == 0:
                pieces.append(body[start:i])
                start = i + 1
            i += 1
        pieces.append(body[start:])
        return pieces

    @staticmethod
    def _definition_name(definition: str) -> Optional[str]:
        match = re.match(r"\s*(?:\"([^\"]+)\"|`([^`]+)`|\[([^\]]+)\]|([^\s]+))", definition)
        if not match:
            return None
        return next((item for item in match.groups() if item is not None), None)

    def _rewrite_live_create_sql(self, create_sql: str, table_name: str,
                                 temporary_name: str, relaxed_columns: set[str]) -> str:
        """Rewrite only the table name and targeted NOT NULL tokens.

        The original SQLite CREATE TABLE statement remains authoritative for
        every other column, default, constraint, and foreign-key clause.
        """
        if not create_sql:
            raise RuntimeError(f"Missing sqlite_master CREATE SQL for {table_name}")
        open_index = create_sql.find("(")
        if open_index < 0:
            raise RuntimeError(f"Invalid CREATE SQL for {table_name}")
        depth, quote, close_index = 0, None, None
        i = open_index
        while i < len(create_sql):
            char = create_sql[i]
            if quote:
                if char == quote:
                    if i + 1 < len(create_sql) and create_sql[i + 1] == quote:
                        i += 1
                    else:
                        quote = None
            elif char in "'\"`":
                quote = char
            elif char == "[":
                quote = "]"
            elif char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
                if depth == 0:
                    close_index = i
                    break
            i += 1
        if close_index is None:
            raise RuntimeError(f"Unbalanced CREATE SQL for {table_name}")
        header = create_sql[:open_index]
        header = re.sub(
            r"(?is)(CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?)"
            r"(?:\"[^\"]+\"|`[^`]+`|\[[^\]]+\]|[^\s(]+)\s*$",
            lambda match: match.group(1) + self._quote_sqlite_identifier(temporary_name),
            header,
        )
        if self._quote_sqlite_identifier(temporary_name) not in header:
            raise RuntimeError(f"Could not rename live CREATE SQL for {table_name}")
        definitions = []
        for definition in self._split_sql_definitions(create_sql[open_index + 1:close_index]):
            name = self._definition_name(definition)
            if name in relaxed_columns and not re.match(r"\s*(?:PRIMARY|UNIQUE|CONSTRAINT|FOREIGN|CHECK)\b", definition, re.I):
                definition = re.sub(r"\s+NOT\s+NULL\b", "", definition, count=1, flags=re.I)
            definitions.append(definition)
        return header + "(" + ",".join(definitions) + ")" + create_sql[close_index + 1:]

    def _live_table_contract(self, connection, table_name: str) -> dict:
        q = self._quote_sqlite_identifier(table_name)
        columns = connection.execute(f"PRAGMA table_info({q})").fetchall()
        indexes = connection.execute(f"PRAGMA index_list({q})").fetchall()
        foreign_keys = connection.execute(f"PRAGMA foreign_key_list({q})").fetchall()
        objects = connection.execute(
            "SELECT type, name, sql FROM sqlite_master "
            "WHERE tbl_name=? AND type IN ('index','trigger') AND sql IS NOT NULL "
            "ORDER BY type,name",
            (table_name,),
        ).fetchall()
        return {
            "columns": [row[1] for row in columns],
            "indexes": [row[1] for row in indexes if row[1]],
            "foreign_keys": [tuple(row) for row in foreign_keys],
            "objects": [(row[0], row[1]) for row in objects],
        }

    def _rebuild_live_table(self, connection, table_name: str, relaxed_columns: set[str]):
        q = self._quote_sqlite_identifier(table_name)
        row = connection.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name=?",
            (table_name,),
        ).fetchone()
        if not row or not row[0]:
            raise RuntimeError(f"Cannot rebuild {table_name}: live CREATE SQL is unavailable")
        contract = self._live_table_contract(connection, table_name)
        columns = connection.execute(f"PRAGMA table_info({q})").fetchall()
        names = [row[1] for row in columns]
        temporary_name = f"__drillmaster_migrate_{table_name}"
        create_sql = self._rewrite_live_create_sql(row[0], table_name, temporary_name, relaxed_columns)
        connection.execute(create_sql)
        quoted_columns = ", ".join(self._quote_sqlite_identifier(name) for name in names)
        qt = self._quote_sqlite_identifier(temporary_name)
        connection.execute(
            f"INSERT INTO {qt} ({quoted_columns}) SELECT {quoted_columns} FROM {q}"
        )
        connection.execute(f"DROP TABLE {q}")
        connection.execute(
            f"ALTER TABLE {qt} RENAME TO {self._quote_sqlite_identifier(table_name)}"
        )
        # External indexes and triggers are not part of CREATE TABLE. Recreate
        # their original SQL after the old table has been removed.
        # The dropped objects' SQL is captured before the rebuild in _capture_live_objects
        # (sqlite_master no longer lists an object once its table is dropped).
        return contract

    def _capture_live_objects(self, connection, table_name: str) -> list[tuple[str, str, str]]:
        return [
            tuple(row)
            for row in connection.execute(
                "SELECT type, name, sql FROM sqlite_master "
                "WHERE tbl_name=? AND type IN ('index','trigger') AND sql IS NOT NULL",
                (table_name,),
            ).fetchall()
        ]

    def _rebuild_live_table_preserving_objects(self, connection, table_name: str, relaxed_columns: set[str]):
        q = self._quote_sqlite_identifier(table_name)
        table_row = connection.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table_name,)
        ).fetchone()
        if not table_row or not table_row[0]:
            raise RuntimeError(f"Cannot rebuild {table_name}: live CREATE SQL is unavailable")
        objects = self._capture_live_objects(connection, table_name)
        foreign_keys_before = [tuple(row) for row in connection.execute(
            f"PRAGMA foreign_key_list({q})"
        ).fetchall()]
        columns = connection.execute(f"PRAGMA table_info({q})").fetchall()
        names = [row[1] for row in columns]
        temporary_name = f"__drillmaster_migrate_{table_name}"
        connection.execute(
            self._rewrite_live_create_sql(table_row[0], table_name, temporary_name, relaxed_columns)
        )
        quoted_columns = ", ".join(self._quote_sqlite_identifier(name) for name in names)
        qt = self._quote_sqlite_identifier(temporary_name)
        connection.execute(f"INSERT INTO {qt} ({quoted_columns}) SELECT {quoted_columns} FROM {q}")
        connection.execute(f"DROP TABLE {q}")
        connection.execute(f"ALTER TABLE {qt} RENAME TO {q}")
        for object_type, object_name, object_sql in objects:
            if object_sql:
                connection.execute(object_sql)
        after = self._live_table_contract(connection, table_name)
        if after["columns"] != names:
            raise RuntimeError(f"Column preservation check failed for {table_name}")
        after_objects = self._capture_live_objects(connection, table_name)
        if {name for typ, name, _ in after_objects if typ == "index"} != {name for typ, name, _ in objects if typ == "index"}:
            raise RuntimeError(f"Index preservation check failed for {table_name}")
        if sorted(after["foreign_keys"]) != sorted(foreign_keys_before):
            raise RuntimeError(f"Foreign-key preservation check failed for {table_name}")

    def _install_wellbore_foreign_key(self, connection, table_name: str):
        """Rebuild ``table_name`` so its ``wellbore_id`` column carries a real
        physical SQLite foreign key to ``wellbores(id)``.

        SQLite's ``ALTER TABLE ... ADD COLUMN`` cannot attach an inline FK, so a
        freshly created v3 database (built from ORM DDL) physically enforces the
        wellbore FK while a v2→v3 *upgraded* database would not. That asymmetry
        is closed here by rebuilding the table from its own live CREATE SQL with
        the FK clause injected, preserving every column, index, trigger, and row.
        Runs inside the FK-off migration transaction; the caller's
        ``foreign_key_check`` validates the result.
        """
        q = self._quote_sqlite_identifier(table_name)
        table_row = connection.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name=?",
            (table_name,),
        ).fetchone()
        if not table_row or not table_row[0]:
            return
        # Already has a wellbore FK? Nothing to do (fresh DBs, re-runs).
        existing_fks = connection.execute(
            f"PRAGMA foreign_key_list({q})"
        ).fetchall()
        if any(row[2] == "wellbores" for row in existing_fks):
            return
        columns = {
            row[1] for row in connection.execute(f"PRAGMA table_info({q})").fetchall()
        }
        if "wellbore_id" not in columns:
            return

        create_sql = table_row[0]
        # Find the closing paren of the column/constraint list (quote-aware).
        open_index = create_sql.find("(")
        depth, quote, close_index, i = 0, None, None, open_index
        while i < len(create_sql):
            char = create_sql[i]
            if quote:
                if char == quote:
                    if i + 1 < len(create_sql) and create_sql[i + 1] == quote:
                        i += 1
                    else:
                        quote = None
            elif char in "'\"`":
                quote = char
            elif char == "[":
                quote = "]"
            elif char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
                if depth == 0:
                    close_index = i
                    break
            i += 1
        if close_index is None:
            raise RuntimeError(f"Unbalanced CREATE SQL for {table_name}")

        fk_clause = (
            ', FOREIGN KEY(wellbore_id) REFERENCES wellbores (id) '
            'ON DELETE SET NULL'
        )
        temporary_name = f"__drillmaster_fk_{table_name}"
        qt = self._quote_sqlite_identifier(temporary_name)
        header = create_sql[:open_index]
        header = re.sub(
            r"(?is)(CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?)"
            r"(?:\"[^\"]+\"|`[^`]+`|\[[^\]]+\]|[^\s(]+)\s*$",
            lambda match: match.group(1) + qt,
            header,
        )
        if qt not in header:
            raise RuntimeError(f"Could not rename live CREATE SQL for {table_name}")
        new_sql = (
            header
            + create_sql[open_index:close_index]
            + fk_clause
            + create_sql[close_index:]
        )

        objects = self._capture_live_objects(connection, table_name)
        names = [
            row[1] for row in connection.execute(f"PRAGMA table_info({q})").fetchall()
        ]
        quoted_columns = ", ".join(
            self._quote_sqlite_identifier(name) for name in names
        )
        connection.execute(new_sql)
        connection.execute(
            f"INSERT INTO {qt} ({quoted_columns}) SELECT {quoted_columns} FROM {q}"
        )
        connection.execute(f"DROP TABLE {q}")
        connection.execute(f"ALTER TABLE {qt} RENAME TO {q}")
        for _type, _name, object_sql in objects:
            if object_sql:
                connection.execute(object_sql)
        after = self._live_table_contract(connection, table_name)
        if after["columns"] != names:
            raise RuntimeError(
                f"Column preservation check failed installing wellbore FK on {table_name}"
            )
        if not any(row[2] == "wellbores" for row in after["foreign_keys"]):
            raise RuntimeError(
                f"Wellbore foreign key was not installed on {table_name}"
            )

    def _migrate_nullable_contracts(self, inspector=None, *, connection=None) -> list[dict]:
        """Relax only ORM-nullability mismatches using the live SQLite schema."""
        owns_connection = connection is None
        raw = connection or self.engine.raw_connection()
        try:
            table_names = {
                row[0] for row in raw.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            mismatches = []
            for table_name, model_table in Base.metadata.tables.items():
                if table_name not in table_names:
                    continue
                installed = {
                    row[1]: row for row in raw.execute(
                        f"PRAGMA table_info({self._quote_sqlite_identifier(table_name)})"
                    ).fetchall()
                }
                relaxed = set()
                for column in model_table.columns:
                    item = installed.get(column.name)
                    if item is not None and column.nullable and bool(item[3]):
                        relaxed.add(column.name)
                        mismatches.append({
                            "table": table_name,
                            "column": column.name,
                            "orm_nullable": True,
                            "database_nullable": False,
                        })
                if relaxed:
                    self._rebuild_live_table_preserving_objects(raw, table_name, relaxed)
            if owns_connection:
                raw.commit()
            return mismatches
        finally:
            if owns_connection:
                raw.close()

    def _verify_import_schema(self):
        """Verify the schema contract required by the import boundary."""
        raw = self.engine.raw_connection()
        try:
            version = self._raw_schema_version(raw)
            if version != self.schema_version:
                raise RuntimeError(f"Unsupported schema version {version!r}; expected {self.schema_version}")
            missing_tables = [
                name for name in Base.metadata.tables
                if not self._raw_table_exists(raw, name)
            ]
            if missing_tables:
                raise RuntimeError(f"Missing required tables: {', '.join(missing_tables)}")
            fk = raw.execute("PRAGMA foreign_keys").fetchone()
            if not fk or int(fk[0]) != 1:
                raise RuntimeError("SQLite foreign-key enforcement is disabled")
            for table_name, model_table in Base.metadata.tables.items():
                installed = {
                    row[1]: row for row in raw.execute(
                        f"PRAGMA table_info({self._quote_sqlite_identifier(table_name)})"
                    ).fetchall()
                }
                missing = [col.name for col in model_table.columns if col.name not in installed]
                if missing:
                    raise RuntimeError(f"Missing columns in {table_name}: {', '.join(missing)}")
                for col in model_table.columns:
                    if col.nullable and installed[col.name][3]:
                        raise RuntimeError(f"Nullable contract not migrated: {table_name}.{col.name}")
        finally:
            raw.close()

    def assert_import_schema_supported(self):
        """Fail closed before any report-scoped import write.

        Isolated in-memory test engines historically build ``Base.metadata``
        directly.  They receive an explicit current-``schema_version`` marker
        here, while file-backed databases without a migrated marker fail closed
        and must go through ``initialize()``.
        """
        self._reject_future_schema()
        raw = self.engine.raw_connection()
        try:
            url = str(getattr(self.engine, "url", ""))
            if ":memory:" in url:
                # Legacy isolated test engines do not install the initialize()
                # connect listener. Enable the same invariant before verify;
                # file-backed production databases fail closed instead.
                raw.execute("PRAGMA foreign_keys=ON")
            if self._raw_schema_version(raw) is None:
                url = str(getattr(self.engine, "url", ""))
                if ":memory:" not in url:
                    raise RuntimeError("Database schema is not initialized; call DatabaseManager.initialize()")
                raw.execute(
                    "CREATE TABLE IF NOT EXISTS schema_version "
                    "(version INTEGER NOT NULL, applied_at DATETIME NOT NULL)"
                )
                raw.execute("DELETE FROM schema_version")
                raw.execute(
                    "INSERT INTO schema_version(version, applied_at) VALUES (?, ?)",
                    (self.schema_version, _now_utc()),
                )
                raw.commit()
        finally:
            raw.close()
        try:
            self._verify_import_schema()
        except Exception as exc:
            issue = exc.issue if isinstance(exc, SchemaMigrationError) else PersistenceIssue.from_exception(
                exc,
                stage="schema.compatibility",
                entity="database",
                operation="verify-before-import",
                status=ImportStatus.PERSISTENCE_ERROR.value,
            )
            raise PersistenceError(issue, result={"diagnostics": [issue.to_dict()]}) from exc

    def _verify_stored_ownership(self, connection):
        """Reject contradictory legacy/external rows; never backfill ownership.

        Single-column SQLite FKs prove existence, not redundant owner agreement.
        Run inside the migration transaction before marking the schema current.
        """
        checks = [
            ("sections", "wellbores", "wellbore_id", "child.well_id != parent.well_id"),
            ("daily_reports", "wellbores", "wellbore_id", "child.well_id != parent.well_id"),
            ("daily_reports", "sections", "section_id",
             "child.well_id != parent.well_id OR "
             "(child.wellbore_id IS NOT NULL AND parent.wellbore_id IS NOT NULL "
             "AND child.wellbore_id != parent.wellbore_id)"),
            ("wellbores", "wellbores", "parent_wellbore_id", "child.well_id != parent.well_id"),
        ]
        checks.extend(
            (mapper.class_.__tablename__, "daily_reports", "report_id", "child.well_id != parent.well_id")
            for mapper in Base.registry.mappers
            if mapper.class_.__name__ in _report_scoped_well_models()
        )
        checks.extend((m.class_.__tablename__, "sections", "section_id", "child.well_id != parent.well_id")
                      for m in Base.registry.mappers
                      if hasattr(m.class_, "well_id") and hasattr(m.class_, "section_id"))
        checks.extend((m.class_.__tablename__, "daily_reports", "report_id",
                       "child.section_id IS NOT NULL AND parent.section_id IS NOT NULL AND child.section_id != parent.section_id")
                      for m in Base.registry.mappers
                      if hasattr(m.class_, "report_id") and hasattr(m.class_, "section_id"))
        checks.append(("planned_activities", "well_plans", "plan_id", "child.well_id != parent.well_id"))
        for child, parent, fk, conflict in checks:
            # Identifiers come only from the mapped schema, never user input.
            quote = self._quote_sqlite_identifier
            invalid = connection.execute(
                f"SELECT child.id FROM {quote(child)} AS child "
                f"JOIN {quote(parent)} AS parent ON child.{quote(fk)} = parent.id "
                f"WHERE {conflict} LIMIT 1"
            ).fetchone()
            if invalid:
                raise OwnershipIntegrityError(
                    f"Stored ownership conflict: {child} id={invalid[0]} contradicts {parent}; "
                    "restore or explicitly review the source database (no automatic repair)"
                )

    def _apply_safe_schema_upgrades(self):
        """Apply supported legacy-to-v3 upgrades in one SQLite transaction.

        The live SQLite schema is the source of truth during rebuilds. ORM
        metadata is used only to identify which nullable contracts the current
        application requires; it never supplies the replacement table.
        """
        raw = self.engine.raw_connection()
        migration_started = False
        try:
            version = self._raw_schema_version(raw)
            if version is not None and version > self.schema_version:
                self._reject_future_schema()
            # SQLite only permits toggling foreign_keys outside a transaction.
            raw.commit()
            raw.execute("PRAGMA foreign_keys=OFF")
            if int(raw.execute("PRAGMA foreign_keys").fetchone()[0]) != 0:
                raise RuntimeError("SQLite refused to disable foreign-key checks before migration")
            raw.execute("BEGIN")
            migration_started = True
            raw.execute(
                "CREATE TABLE IF NOT EXISTS schema_version "
                "(version INTEGER NOT NULL, applied_at DATETIME NOT NULL)"
            )
            # Create missing application tables inside the same transaction;
            # do not use metadata.create_all before migration because that
            # would leave new tables behind after a failed legacy rebuild.
            from sqlalchemy.schema import CreateIndex, CreateTable
            for model_table in Base.metadata.sorted_tables:
                if not self._raw_table_exists(raw, model_table.name):
                    raw.execute(str(CreateTable(model_table).compile(dialect=self.engine.dialect)))
            version = self._raw_schema_version(raw)
            if version is not None and version > self.schema_version:
                raise RuntimeError(f"Unsupported future schema version {version}")
            if version in (None, 1):
                upgrades = [
                    ("drilling_parameters", "pump_liner_size", "VARCHAR(200)"),
                    ("service_companies", "npt_hours", "FLOAT"),
                    ("service_companies", "hole_section", "VARCHAR(100)"),
                    ("service_companies", "duration_day", "FLOAT"),
                    ("service_companies", "condition", "VARCHAR(50)"),
                    ("service_companies", "issue", "TEXT"),
                    ("mud_reports", "calcium", "FLOAT"),
                    ("mud_reports", "kcl", "FLOAT"),
                    ("mud_reports", "mbt", "FLOAT"),
                    ("mud_reports", "pf_mf", "FLOAT"),
                    ("mud_reports", "total_hardness", "FLOAT"),
                    ("mud_reports", "flowline_temp", "FLOAT"),
                    ("mud_reports", "pit_volumes_json", "TEXT"),
                    ("fuel_water_inventory", "fuel_camp_consumed", "FLOAT"),
                    ("fuel_water_inventory", "fuel_camp_stock", "FLOAT"),
                    ("fuel_water_inventory", "fuel_camp_received", "FLOAT"),
                    ("fuel_water_inventory", "dw_consumed", "FLOAT"),
                    ("fuel_water_inventory", "dw_stock", "FLOAT"),
                    ("fuel_water_inventory", "dw_received", "FLOAT"),
                    ("daily_reports", "forecast", "TEXT"),
                    ("wells", "drilling_engineer", "VARCHAR(100)"),
                ]
                for table_name, column_name, ddl_type in upgrades:
                    if not self._raw_table_exists(raw, table_name):
                        continue
                    columns = {
                        row[1] for row in raw.execute(
                            f"PRAGMA table_info({self._quote_sqlite_identifier(table_name)})"
                        ).fetchall()
                    }
                    if column_name not in columns:
                        raw.execute(
                            f"ALTER TABLE {self._quote_sqlite_identifier(table_name)} "
                            f"ADD COLUMN {self._quote_sqlite_identifier(column_name)} {ddl_type}"
                        )
            if version in (None, 1, 2):
                # Schema v3: add the nullable wellbore foreign keys to the two
                # longitudinal tables. The wellbores table itself was created
                # above by the generic "missing table" step. Columns are added
                # as plain nullable INTEGER (no fabricated backfill): existing
                # rows keep wellbore_id = NULL ("unknown") until a deterministic
                # attribution assigns them. ADD COLUMN cannot express an inline
                # REFERENCES clause portably; the table rebuild below installs
                # the physical FK on upgraded databases as well.
                v3_upgrades = [
                    ("sections", "wellbore_id", "INTEGER"),
                    ("daily_reports", "wellbore_id", "INTEGER"),
                ]
                for table_name, column_name, ddl_type in v3_upgrades:
                    if not self._raw_table_exists(raw, table_name):
                        continue
                    columns = {
                        row[1] for row in raw.execute(
                            f"PRAGMA table_info({self._quote_sqlite_identifier(table_name)})"
                        ).fetchall()
                    }
                    if column_name not in columns:
                        raw.execute(
                            f"ALTER TABLE {self._quote_sqlite_identifier(table_name)} "
                            f"ADD COLUMN {self._quote_sqlite_identifier(column_name)} {ddl_type}"
                        )
                # Close the physical-FK asymmetry: a v2->v3 upgraded database
                # must enforce the wellbore FK exactly like a freshly created v3
                # database, so a dangling wellbore_id can never be inserted and
                # ON DELETE SET NULL is honoured at the storage layer too.
                for table_name in ("sections", "daily_reports"):
                    if self._raw_table_exists(raw, table_name):
                        self._install_wellbore_foreign_key(raw, table_name)
            if version in (None, 1, 2, 3):
                # v4 keeps the distinct DDR header MW (PCF) source measurement
                # without backfilling from MudReport.mw or mud_weight_in/out.
                # Existing reports remain NULL (unknown) until explicit source
                # evidence is imported or entered.
                table_name, column_name = "daily_reports", "mw_pcf"
                if self._raw_table_exists(raw, table_name):
                    columns = {
                        row[1] for row in raw.execute(
                            f"PRAGMA table_info({self._quote_sqlite_identifier(table_name)})"
                        ).fetchall()
                    }
                    if column_name not in columns:
                        raw.execute(
                            f"ALTER TABLE {self._quote_sqlite_identifier(table_name)} "
                            f"ADD COLUMN {self._quote_sqlite_identifier(column_name)} FLOAT"
                        )
            # M105+: additive nullable columns on tables that may already exist, checked on every
            # startup (idempotent, no backfill, no version gate).
            for table_name, column_name, ddl_type in ADDITIVE_COLUMNS:
                if not self._raw_table_exists(raw, table_name):
                    continue
                columns = {row[1] for row in raw.execute(
                    f"PRAGMA table_info({self._quote_sqlite_identifier(table_name)})").fetchall()}
                if column_name not in columns:
                    raw.execute(f"ALTER TABLE {self._quote_sqlite_identifier(table_name)} "
                                f"ADD COLUMN {self._quote_sqlite_identifier(column_name)} {ddl_type}")
            # Verify and repair nullable contracts on every startup, including
            # v2 databases whose live schema was changed by an old installer.
            self._migrate_nullable_contracts(connection=raw)
            # Model indexes (v6) are created last, by name, so every column
            # added by the version upgrades above already exists. Same
            # transaction: a failure rolls the whole migration back.
            for model_table in Base.metadata.sorted_tables:
                for index in model_table.indexes:
                    if index.name and not raw.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='index' AND name=?", (index.name,)
                    ).fetchone():
                        raw.execute(str(CreateIndex(index).compile(dialect=self.engine.dialect)))
            # M70: storage-level immutability for engineering history tables.
            from core import storage_guards
            storage_guards.install(raw)
            raw.execute("DELETE FROM schema_version")
            raw.execute(
                "INSERT INTO schema_version(version, applied_at) VALUES (?, ?)",
                (self.schema_version, _now_utc()),
            )
            foreign_key_errors = raw.execute("PRAGMA foreign_key_check").fetchall()
            if foreign_key_errors:
                raise RuntimeError(f"Foreign-key integrity check failed: {foreign_key_errors[:3]}")
            self._verify_stored_ownership(raw)
            raw.commit()
            migration_started = False
        except SchemaMigrationError:
            if migration_started:
                raw.rollback()
            raise
        except Exception as exc:
            if migration_started:
                raw.rollback()
            issue = PersistenceIssue.from_exception(
                exc,
                stage="schema.migration",
                entity="database",
                operation="atomic-migrate",
                status=ImportStatus.PERSISTENCE_ERROR.value,
            )
            raise SchemaMigrationError(issue) from exc
        finally:
            try:
                raw.execute("PRAGMA foreign_keys=ON")
                raw.commit()
            finally:
                raw.close()
        self._verify_import_schema()

    def audit_orm_schema_nullable_contract(self) -> list[dict]:
        """Return installed ORM-nullability mismatches without modifying data."""
        from sqlalchemy import inspect
        inspector = inspect(self.engine)
        mismatches = []
        for table_name, model_table in Base.metadata.tables.items():
            if table_name not in inspector.get_table_names():
                continue
            installed = {item["name"]: item for item in inspector.get_columns(table_name)}
            for column in model_table.columns:
                item = installed.get(column.name)
                if item is not None and column.nullable and not item.get("nullable", True):
                    mismatches.append({
                        "table": table_name,
                        "column": column.name,
                        "orm_nullable": True,
                        "database_nullable": False,
                    })
        return mismatches

    def _bootstrap_passwords(self) -> Dict[str, str]:
        """Resolve the same secure policy used by desktop setup and reset."""
        if is_production_environment() and not _BCRYPT_AVAILABLE:
            raise CredentialLifecycleError("BCRYPT_REQUIRED", "bcrypt is required for production authentication; install the application dependencies.")
        return resolve_bootstrap_passwords(self._bootstrap_override)

    def _reject_unsafe_existing_credentials(self, session) -> None:
        """Reject development secrets for EVERY account, including renamed users."""
        if not is_production_environment():
            return
        if not _BCRYPT_AVAILABLE:
            raise CredentialLifecycleError("BCRYPT_REQUIRED", "bcrypt is required for production authentication; install the application dependencies.")
        recovery = (" Close DrillMaster and back up the database. Configure secure bootstrap credentials, "
                    "then run python reset_database.py to erase/recreate the entire database. "
                    "Environment passwords do not overwrite existing accounts.")
        for user in session.query(User).all():
            if not re.fullmatch(r"\$2[aby]\$\d{2}\$[./A-Za-z0-9]{53}", str(user.password_hash)):
                raise CredentialLifecycleError("UNSAFE_EXISTING_CREDENTIAL",
                    "Production database contains a non-bcrypt or malformed credential." + recovery)
            if any(self._verify_password(password, user.password_hash)
                   for password in _DEVELOPMENT_FIXTURE_PASSWORDS.values()):
                raise CredentialLifecycleError("UNSAFE_EXISTING_CREDENTIAL",
                    "Production database contains an unsafe development credential." + recovery)

    def create_default_data(self):
        session = self.create_session()
        try:
            if session.query(User).count() == 0:
                passwords = self._bootstrap_passwords()

                users = [
                    dict(
                        username="admin",
                        full_name="Administrator",
                        email="admin@drillmaster.com",
                        role="admin",
                        department="Management",
                        permissions={
                            "can_create_well": True,
                            "can_delete_well": True,
                            "can_edit_reports": True,
                            "can_approve_reports": True,
                            "can_manage_users": True,
                            "can_export": True,
                            "can_import": True,
                        }
                    ),
                    dict(
                        username="engineer",
                        full_name="Drilling Engineer",
                        email="engineer@drillmaster.com",
                        role="engineer",
                        department="Operations",
                        permissions={
                            "can_create_well": True,
                            "can_delete_well": False,
                            "can_edit_reports": True,
                            "can_approve_reports": False,
                            "can_manage_users": False,
                            "can_export": True,
                            "can_import": True,
                        }
                    ),
                    dict(
                        username="viewer",
                        full_name="Report Viewer",
                        email="viewer@drillmaster.com",
                        role="viewer",
                        department="Management",
                        permissions={
                            "can_create_well": False,
                            "can_delete_well": False,
                            "can_edit_reports": False,
                            "can_approve_reports": False,
                            "can_manage_users": False,
                            "can_export": True,
                            "can_import": False,
                        }
                    ),
                ]
                for user in users:
                    if user["username"] in passwords:
                        session.add(User(**user, password_hash=self._hash_password(passwords[user["username"]])))

                if not is_production_environment():
                    company = Company(
                        name="Default Company",
                        code="DC001",
                        address="123 Industry St, Houston, TX",
                        contact_person="John Smith",
                        contact_email="info@company.com",
                        contact_phone="+1-234-567-8900",
                    )
                    session.add(company)
                    project = Project(
                        company=company,
                        name="Default Project",
                        code="DP001",
                        location="Gulf of Mexico",
                        start_date=datetime(2024, 1, 1).date(),
                        status="Active",
                        manager="Jane Doe",
                        budget=5000000.00,
                        currency="USD",
                    )
                    session.add(project)
                    well = Well(
                        project=project,
                        name="Default Well",
                        code="DW001",
                        field_name="Default Field",
                        location="Block A-12",
                        coordinates="28.5, -88.5",
                        elevation=10.5,
                        water_depth=1500.0,
                        spud_date=datetime(2024, 3, 1).date(),
                        target_depth=3500.0,
                        status="Planning",
                        well_type="Exploration",
                        purpose="Oil Production",
                        well_type_field="Offshore",
                    )
                    session.add(well)
                session.commit()
            else:
                self._reject_unsafe_existing_credentials(session)
        except Exception as e:
            session.rollback()
            if is_production_environment():
                raise
            logger.error(f"Error creating default data: {str(e)}")
        finally:
            session.close()

    def create_session(self) -> Session:
        """ایجاد session - از session_scope استفاده کن تا tracking درست باشد"""
        return self.Session()

    def release_session(self, session):
        """بستن session"""
        try:
            session.close()
        except Exception as exc:
            # Closing must not mask the caller's outcome, but a failure here can
            # signal a broken connection: record it (type only; no SQL/params).
            logger.warning("Session close failed: %s", type(exc).__name__)

    @contextmanager
    def session_scope(self):
        """
        Context manager برای session ایمن با tracking.
        
        استفاده:
            with db.session_scope() as session:
                data = session.query(Well).all()
        """
        session = self.Session()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()
            
    def _hash_password(self, password: str) -> str:
        """Hash a password with bcrypt; weak fallback is development-only."""
        if is_production_environment():
            if not _BCRYPT_AVAILABLE:
                raise CredentialLifecycleError("BCRYPT_REQUIRED", "bcrypt is required for production authentication.")
            validate_production_password(password)
        if _BCRYPT_AVAILABLE:
            salt = bcrypt.gensalt(rounds=12)
            return bcrypt.hashpw(
                password.encode('utf-8'), salt
            ).decode('utf-8')
        else:
            # ✅ SHA-256 با per-password random salt (بهتر از static salt)
            salt = secrets.token_hex(32)
            hashed = hashlib.sha256(
                f"{salt}{password}".encode('utf-8')
            ).hexdigest()
            return f"sha256:{salt}:{hashed}"

    _BCRYPT_PREFIXES = ("$2a$", "$2b$", "$2y$")
    _timing_hash = None

    def _verify_password(self, password: str, stored_hash: str) -> bool:
        """Verify a password; fails closed on anything but a valid known format.

        * bcrypt hashes are checked with bcrypt; a malformed hash or bcrypt
          error is refused (logged), never retried against another format;
        * the per-password-salted ``sha256:`` format, produced only when bcrypt
          is unavailable, verifies outside production only;
        * the retired static-salt SHA-256 format of pre-2024 development
          databases no longer verifies (M43); production already refused it.
        """
        stored = str(stored_hash or "")
        if stored.startswith(self._BCRYPT_PREFIXES):
            if not _BCRYPT_AVAILABLE:
                logger.error("Stored credential is bcrypt but bcrypt is not installed; authentication refused")
                return False
            try:
                return bcrypt.checkpw(password.encode("utf-8"), stored.encode("utf-8"))
            except (ValueError, TypeError):
                logger.warning("Malformed bcrypt credential; authentication refused")
                return False
        if stored.startswith("sha256:") and not is_production_environment():
            parts = stored.split(":", 2)
            if len(parts) == 3:
                _, salt, expected = parts
                actual = hashlib.sha256(f"{salt}{password}".encode("utf-8")).hexdigest()
                return secrets.compare_digest(actual, expected)
        return False

    def _equalize_unknown_user_timing(self, password: str) -> None:
        """Spend a bcrypt verification when no account matched."""
        if not _BCRYPT_AVAILABLE:
            return
        if DatabaseManager._timing_hash is None:
            DatabaseManager._timing_hash = bcrypt.hashpw(secrets.token_bytes(16), bcrypt.gensalt(rounds=12))
        bcrypt.checkpw(password.encode("utf-8"), DatabaseManager._timing_hash)

    def authenticate_user(self, username: str, password: str) -> Optional[Any]:
        """Return the user object or ``None`` (one outcome for every failure).

        Wrong password, unknown or inactive account, a locked account and a
        development password in production all return ``None``. Failures are
        counted per submitted name (core.login_throttle) and audited; a locked
        name is refused without verifying the password.
        """
        from core import login_throttle as throttle
        from core.authorization import system_scope

        if not isinstance(password, str) or not password or not str(username or "").strip():
            return None
        key = throttle.throttle_key(username)
        policy = throttle.policy_from_environment()
        with system_scope():
            session = self.create_session()
            try:
                connection = session.connection()
                if throttle.locked_until(connection, key):
                    session.add(AuditLog(action="login_rejected_locked", entity_type="user",
                                         details="account temporarily locked", timestamp=_now_utc()))
                    session.commit()
                    return None
                user = (
                    session.query(User)
                    .filter(User.username == username, User.is_active == True)  # noqa: E712
                    .first()
                )
                verified = False
                if user is None:
                    self._equalize_unknown_user_timing(password)
                else:
                    stored = str(user.password_hash or "")
                    production = is_production_environment()
                    if production and (is_development_password(password)
                                       or not stored.startswith(self._BCRYPT_PREFIXES)):
                        verified = False  # development secrets and legacy hashes never authenticate in production
                    else:
                        verified = self._verify_password(password, stored)
                if verified:
                    throttle.clear(connection, key)
                    user.last_login = _now_utc()
                    if _BCRYPT_AVAILABLE and not str(user.password_hash).startswith(self._BCRYPT_PREFIXES):
                        user.password_hash = self._hash_password(password)  # upgrade a development sha256 hash
                    user_data = {
                        "id": user.id,
                        "username": user.username,
                        "full_name": getattr(user, "full_name", user.username),
                        "role": getattr(user, "role", "user"),
                        "email": getattr(user, "email", f"{user.username}@drillmaster.com"),
                        "permissions": user.permissions or {},
                    }
                    session.commit()
                    return type("UserObject", (), user_data)()
                outcome = throttle.record_failure(connection, key, policy)
                session.add(AuditLog(
                    action="login_failed", entity_type="user",
                    user_id=user.id if user is not None else None,
                    username=user.username if user is not None else None,
                    details=("consecutive failures: %d" % outcome.failed_count) if user is not None
                    else "no matching active account", timestamp=_now_utc()))
                if outcome.newly_locked:
                    session.add(AuditLog(
                        action="login_locked", entity_type="user",
                        user_id=user.id if user is not None else None,
                        username=user.username if user is not None else None,
                        details="locked until %sZ" % outcome.locked_until.isoformat(timespec="seconds"),
                        timestamp=_now_utc()))
                session.commit()
                return None
            except Exception:
                session.rollback()
                logger.exception("Authentication error")
                return None
            finally:
                session.close()

    def _require_user_manager(self, actor) -> object:
        from core.authorization import AuthorizationError, MANAGE_USERS

        actor = actor if actor is not None else self._authorization_state().principal
        try:
            allowed = actor is not None and bool(actor.has_permission(MANAGE_USERS))
        except Exception:
            logger.exception("Permission resolution failed; access denied")
            allowed = False
        if not allowed:
            try:
                self._record_authorization_denials([{"table": "login_throttle", "operation": "admin",
                                                     "required": [MANAGE_USERS],
                                                     "user_id": getattr(actor, "user_id", None),
                                                     "username": str(getattr(actor, "username", "") or "")}])
            except Exception:
                logger.exception("Could not record an authorization denial in the audit log")
            raise AuthorizationError("login_throttle", "admin", (MANAGE_USERS,))
        return actor

    def unlock_account(self, username: str, actor=None) -> bool:
        """Clear the lockout of ``username``; requires ``can_manage_users``.

        ``actor`` defaults to the enforced principal; with neither, the call
        is refused (fail closed). Returns whether any throttle state existed.
        """
        from core import login_throttle as throttle
        from core.authorization import system_scope

        actor = self._require_user_manager(actor)
        with system_scope(), self.session_scope() as session:
            cleared = throttle.clear(session.connection(), throttle.throttle_key(username))
            target = session.query(User).filter(User.username == username).first()
            session.add(AuditLog(action="account_unlocked", entity_type="user",
                                 entity_id=target.id if target is not None else None,
                                 entity_name=target.username if target is not None else None,
                                 user_id=getattr(actor, "user_id", None),
                                 username=str(getattr(actor, "username", "") or "")[:50] or None,
                                 details="lockout cleared" if cleared else "no lockout state",
                                 timestamp=_now_utc()))
        return cleared

    def get_locked_accounts(self, actor=None) -> list:
        """Currently locked accounts (named when they match a user); admin only."""
        from core import login_throttle as throttle

        self._require_user_manager(actor)
        with self.session_scope() as session:
            names = [row[0] for row in session.query(User.username).all()]
            return throttle.locked_accounts(session.connection(), names)

    def enforce_authorization(self, principal) -> None:
        """Enforce the data-layer policy (core.authorization) for ``principal``.

        Called by the application after login. ``principal`` must expose
        ``has_permission(name)``; enforcement cannot be switched off again on
        this manager.
        """
        if principal is None or not callable(getattr(principal, "has_permission", None)):
            raise ValueError("an authorization principal with has_permission() is required")
        state = self._authorization_state()
        factory = getattr(self, "Session", None)
        if factory is not None:
            # A factory created elsewhere (e.g. assigned by a test or script)
            # must carry the state too, or enforcement would silently not apply.
            kw = getattr(factory, "kw", None)
            if not isinstance(kw, dict) or not callable(getattr(factory, "configure", None)):
                raise RuntimeError("cannot enforce authorization: unsupported session factory")
            info = dict(kw.get("info") or {})
            if info.get("authorization") is not state:
                info["authorization"] = state
                factory.configure(info=info)
        state.principal = principal
        state.enforced = True

    @property
    def authorization_enforced(self) -> bool:
        return bool(self._authorization_state().enforced)

    def _authorization_state(self):
        """The manager's authorization state (created lazily for managers
        constructed without ``__init__``)."""
        state = getattr(self, "_authorization", None)
        if state is None:
            from core.authorization import AuthorizationState
            state = AuthorizationState(audit_writer=self._record_authorization_denials)
            self._authorization = state
        return state

    def _record_authorization_denials(self, denials) -> None:
        """Write denied mutations to audit_logs in their own transaction."""
        from core.authorization import system_scope

        if self.Session is None:
            logger.error("Authorization denial(s) could not be audited: database not initialized")
            return
        with system_scope():
            session = self.Session()
            try:
                for denial in denials:
                    session.add(AuditLog(
                        action="authorization_denied", entity_type=str(denial.get("table") or "")[:50],
                        user_id=denial.get("user_id"),
                        username=(str(denial.get("username") or "")[:50] or None),
                        details=json.dumps({k: denial.get(k) for k in ("operation", "required", "scope")},
                                           sort_keys=True)[:500],
                        timestamp=_now_utc()))
                session.commit()
            except Exception:
                session.rollback()
                raise
            finally:
                session.close()

    def generic_save(self, model, data: dict):
        """Persist a mapped model using only columns declared by its table."""
        valid = {column.name for column in model.__table__.columns}
        values = {k: v for k, v in (data or {}).items() if k in valid and k != "id"}
        with self.session_scope() as session:
            obj = session.get(model, data.get("id")) if data and data.get("id") else None
            if data and data.get("id") and obj is None:
                raise ValueError(f"{model.__name__} no longer exists; reload before saving")
            if obj is None:
                protect_bha_insert(session, model, values)
                obj = model(**values)
                session.add(obj)
                session.flush()
            else:
                protect_bha_record(obj)
                for key, value in values.items():
                    setattr(obj, key, value)
                session.flush()
            return obj.id

    def generic_get_list(self, model, filters=None, limit=None):
        with self.session_scope() as session:
            query = session.query(model)
            for key, value in (filters or {}).items():
                if hasattr(model, key):
                    query = query.filter(getattr(model, key) == value)
            if limit:
                query = query.limit(int(limit))
            return [{column.name: getattr(row, column.name) for column in model.__table__.columns} for row in query.all()]

    def generic_delete(self, model, object_id):
        with self.session_scope() as session:
            obj = session.get(model, object_id)
            if obj is None:
                return False
            protect_bha_record(obj)
            session.delete(obj)
            return True

    def get_hierarchy(self):
        """دریافت hierarchy - با session_scope"""
        try:
            with self.session_scope() as session:
                companies = session.query(Company).all()
                hierarchy = []
                for company in companies:
                    company_data = {
                        "id": company.id,
                        "name": company.name,
                        "code": company.code,
                        "projects": [],
                    }
                    for project in company.projects:
                        project_data = {
                            "id": project.id,
                            "name": project.name,
                            "code": project.code,
                            "wells": [],
                        }
                        for well in project.wells:
                            project_data["wells"].append({
                                "id": well.id,
                                "name": well.name,
                                "code": well.code,
                                "status": well.status,
                                "updated_at": well.updated_at,
                            })
                        company_data["projects"].append(project_data)
                    hierarchy.append(company_data)
                return hierarchy
        except Exception as e:
            logger.error(f"Error getting hierarchy: {str(e)}")
            raise  # collection query failure is not an empty dataset
            
    def get_full_hierarchy(self):
        """
        ✅ بارگذاری کامل hierarchy در یک query با eager loading
        جایگزین N+1 query pattern
        """
        from sqlalchemy.orm import joinedload
        
        session = self.create_session()
        try:
            companies = session.query(Company).options(
                joinedload(Company.projects)
                .joinedload(Project.wells)
                .joinedload(Well.sections)
                .joinedload(Section.daily_reports)
            ).options(
                joinedload(Company.projects)
                .joinedload(Project.wells)
                .joinedload(Well.wellbores)
            ).all()
            
            def _section_data(section, well):
                return {
                    "id": section.id,
                    "name": section.name,
                    "well_id": well.id,
                    "wellbore_id": section.wellbore_id,
                    "reports": [
                        {
                            "id": r.id,
                            "report_date": r.report_date,
                            "report_number": r.report_number,
                            "section_id": section.id,
                            "well_id": well.id,
                            "wellbore_id": section.wellbore_id,
                        }
                        for r in sorted(
                            section.daily_reports,
                            key=lambda r: r.report_date or date.min,
                            reverse=True
                        )[:50]
                    ],
                }

            hierarchy = []
            for company in companies:
                company_data = {
                    "id": company.id,
                    "name": company.name,
                    "code": company.code,
                    "projects": [],
                }
                for project in company.projects:
                    project_data = {
                        "id": project.id,
                        "name": project.name,
                        "code": project.code,
                        "wells": [],
                    }
                    for well in project.wells:
                        # Unknown depth sorts last; it is never ordered as 0 m.
                        sorted_sections = sorted(
                            well.sections,
                            key=lambda s: (s.depth_from is None, s.depth_from or 0))
                        well_data = {
                            "id": well.id,
                            "name": well.name,
                            "code": well.code,
                            "status": well.status,
                            # Flat section list preserved for backward
                            # compatibility (legacy consumers / NULL-bore wells).
                            "sections": [
                                _section_data(s, well) for s in sorted_sections],
                            # Bore-aware grouping: sections nested under their
                            # owning wellbore so the UI can distinguish an
                            # original hole from a sidetrack that reuses a
                            # section name. Only populated when wellbores exist;
                            # sections with an unknown bore appear under
                            # ``unassigned_sections`` (never fabricated onto the
                            # original bore).
                            "wellbores": [],
                            "unassigned_sections": [],
                        }
                        sections_by_bore = {}
                        for section in sorted_sections:
                            sections_by_bore.setdefault(
                                section.wellbore_id, []).append(
                                    _section_data(section, well))
                        for wb in sorted(well.wellbores, key=lambda w: w.id):
                            well_data["wellbores"].append({
                                "id": wb.id,
                                "well_id": well.id,
                                "name": wb.name,
                                "code": wb.code,
                                "wellbore_type": wb.wellbore_type,
                                "parent_wellbore_id": wb.parent_wellbore_id,
                                "kickoff_md": wb.kickoff_md,
                                "status": wb.status,
                                "sections": sections_by_bore.get(wb.id, []),
                            })
                        # Sections whose bore is unknown (legacy NULL) — kept
                        # visible and honestly labelled, not hidden or reattached.
                        well_data["unassigned_sections"] = sections_by_bore.get(
                            None, [])
                        project_data["wells"].append(well_data)
                    company_data["projects"].append(project_data)
                hierarchy.append(company_data)
            return hierarchy
        except Exception as e:
            logger.error(f"Error getting full hierarchy: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()
            
    def get_all_projects(self):
        session = self.create_session()
        try:
            projects = session.query(Project).all()
            return [{"id": p.id, "name": p.name, "code": p.code} for p in projects]
        except Exception as e:
            logger.error(f"Error getting projects: {str(e)}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    def get_well_by_id(self, well_id: int)-> Optional[Dict[str, Any]]:
        session = self.create_session()
        try:
            well = session.query(Well).filter(Well.id == well_id).first()
            if well:
                # ✅ خودکار از ستون‌های مدل dict بساز
                result = {}
                for column in Well.__table__.columns:
                    result[column.name] = getattr(well, column.name)
                return result
            return None
        except Exception as e:
            logger.error(f"Error getting well {well_id}: {e}")
            return None
        finally:
            session.close()
            
    def get_sections_by_well(self, well_id: int)-> List[Dict[str, Any]]:
        session = self.create_session()
        try:
            sections = session.query(Section).filter(Section.well_id == well_id).order_by(Section.depth_from).all()
            return [
                {
                    "id": s.id,
                    "name": s.name,
                    "code": s.code,
                    # Bore scope preserved: a section belongs to a specific
                    # wellbore. NULL = legacy/un-attributed (unknown bore), never
                    # silently reassigned to the original bore.
                    "wellbore_id": s.wellbore_id,
                    "depth_from": s.depth_from,
                    "depth_to": s.depth_to,
                    "diameter": s.diameter,
                    "hole_size": s.hole_size,
                    "purpose": s.purpose,
                    "description": s.description,
                    "created_at": s.created_at,
                    "updated_at": s.updated_at,
                }
                for s in sections
            ]
        except Exception as e:
            logger.error(f"Error getting sections for well {well_id}: {str(e)}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()
    
    def save_section(self, section_data: dict, session: Optional[Session] = None):
        """Save/update a section, optionally inside an import transaction."""
        owns_session = session is None
        session = session or self.create_session()
        try:
            if section_data.get("id"):
                section = session.query(Section).filter(Section.id == section_data["id"]).first()
                if section:
                    for key, value in section_data.items():
                        if key != "id" and hasattr(section, key):
                            setattr(section, key, value)
                    section.updated_at = _now_utc()
            else:
                valid_keys = {column.name for column in Section.__table__.columns}
                section = Section(**{k: v for k, v in section_data.items() if k in valid_keys and k != "id"})
                session.add(section)
                session.flush()
            if owns_session:
                session.commit()
            return section.id
        except Exception as e:
            if owns_session:
                session.rollback()
                logger.error(f"Error saving section: {e}")
                return None
            raise
        finally:
            if owns_session:
                session.close()
        
    def save_wellbore(self, wellbore_data: dict, session: Optional[Session] = None):
        """Save/update a Wellbore, optionally inside an import transaction.

        Mirrors :meth:`save_section`: only real model columns are persisted,
        and no values are fabricated. Sidetrack lineage (``parent_wellbore_id``,
        ``kickoff_md``) is stored exactly as supplied — unknown stays NULL.
        """
        owns_session = session is None
        session = session or self.create_session()
        try:
            if wellbore_data.get("id"):
                wellbore = (
                    session.query(Wellbore)
                    .filter(Wellbore.id == wellbore_data["id"])
                    .first()
                )
                if wellbore:
                    # well_id is an identity field: a wellbore never migrates to
                    # a different well (that would orphan its sections/reports).
                    new_well_id = wellbore_data.get("well_id")
                    if new_well_id is not None and new_well_id != wellbore.well_id:
                        raise OwnershipIntegrityError(
                            f"Cannot move wellbore {wellbore.id} from well "
                            f"{wellbore.well_id} to well {new_well_id}: "
                            "well_id is immutable"
                        )
                    for key, value in wellbore_data.items():
                        if key not in ("id", "well_id") and hasattr(wellbore, key):
                            setattr(wellbore, key, value)
                    wellbore.updated_at = _now_utc()
            else:
                valid_keys = {column.name for column in Wellbore.__table__.columns}
                wellbore = Wellbore(
                    **{
                        k: v
                        for k, v in wellbore_data.items()
                        if k in valid_keys and k != "id"
                    }
                )
                session.add(wellbore)
                session.flush()
            if owns_session:
                session.commit()
            return wellbore.id
        except OwnershipIntegrityError:
            # Contradictory ownership is never silently swallowed.
            if owns_session:
                session.rollback()
            raise
        except Exception as e:
            if owns_session:
                session.rollback()
                logger.error(f"Error saving wellbore: {e}")
                return None
            raise
        finally:
            if owns_session:
                session.close()

    def get_or_create_wellbore(
        self,
        well_id: int,
        name: str,
        session: Optional[Session] = None,
        wellbore_type: str = "original",
        parent_wellbore_id: Optional[int] = None,
        kickoff_md: Optional[float] = None,
    ) -> Optional[int]:
        """Return the id of the wellbore ``name`` under ``well_id``, creating it
        if absent.

        Identity is ``(well_id, name)`` — a wellbore is never merged across
        wells, and a sidetrack (a distinct name such as ``"ST #1"``) is never
        collapsed into its parent. Nothing is fabricated: unknown lineage stays
        NULL.

        When a wellbore with this ``(well_id, name)`` already exists, its
        authoritative identity metadata is reconciled against the incoming
        values (import-identity safety, §23):

        * ``wellbore_type`` or ``parent_wellbore_id`` that CONTRADICT the stored
          non-null values (e.g. ``original`` vs ``sidetrack``, or a different
          parent bore) are a conflict and raise ``OwnershipIntegrityError`` —
          authoritative lineage is never silently mutated.
        * A stored value that is NULL/unknown is safely ENRICHED from an explicit
          incoming value (e.g. first-known kickoff_md or parent). Enrichment
          never overwrites a known value.
        * Everything matching (or incoming values omitted) is IDEMPOTENT.
        """
        if well_id is None or not name:
            return None
        owns_session = session is None
        session = session or self.create_session()
        try:
            existing = (
                session.query(Wellbore)
                .filter(Wellbore.well_id == well_id, Wellbore.name == name)
                .first()
            )
            if existing:
                self._reconcile_wellbore_identity(
                    existing, wellbore_type, parent_wellbore_id, kickoff_md)
                if owns_session:
                    session.commit()
                return existing.id
            wellbore = Wellbore(
                well_id=well_id,
                name=name,
                wellbore_type=wellbore_type,
                parent_wellbore_id=parent_wellbore_id,
                kickoff_md=kickoff_md,
            )
            session.add(wellbore)
            session.flush()
            if owns_session:
                session.commit()
            return wellbore.id
        except OwnershipIntegrityError:
            # Contradictory ownership is never silently swallowed.
            if owns_session:
                session.rollback()
            raise
        except Exception as e:
            if owns_session:
                session.rollback()
                logger.error(f"Error resolving wellbore: {e}")
                return None
            raise
        finally:
            if owns_session:
                session.close()

    @staticmethod
    def _reconcile_wellbore_identity(
        existing, wellbore_type, parent_wellbore_id, kickoff_md
    ):
        """Reconcile an incoming wellbore identity against the stored row.

        Raises ``OwnershipIntegrityError`` on a genuine contradiction (two
        known-but-different values for type or parent). Safely enriches a stored
        NULL from an explicit incoming value. Never overwrites a known value.
        """
        # wellbore_type: this column is NOT NULL (create default "original"), so
        # a stored "original" cannot be distinguished from an explicitly-asserted
        # "original". Flipping a bore's fundamental type is high-risk, so a plain
        # "original" incoming value (the caller's non-asserted fallback) is
        # treated as "no assertion" and ignored, while an EXPLICIT incoming type
        # that differs from the stored type is a CONFLICT — never a silent flip.
        incoming_type_asserted = bool(wellbore_type) and wellbore_type != "original"
        if incoming_type_asserted and wellbore_type != existing.wellbore_type:
            raise OwnershipIntegrityError(
                f"Wellbore '{existing.name}' type conflict: stored "
                f"'{existing.wellbore_type}' vs incoming '{wellbore_type}'. "
                f"Authoritative identity is not silently mutated (review needed).")

        # parent_wellbore_id: a different KNOWN parent is a lineage conflict; a
        # stored NULL is enriched from an explicit incoming parent.
        if parent_wellbore_id is not None:
            if existing.parent_wellbore_id is None:
                existing.parent_wellbore_id = parent_wellbore_id
            elif existing.parent_wellbore_id != parent_wellbore_id:
                raise OwnershipIntegrityError(
                    f"Wellbore '{existing.name}' parent conflict: stored "
                    f"parent {existing.parent_wellbore_id} vs incoming "
                    f"{parent_wellbore_id}. Lineage is not silently changed.")

        # kickoff_md: safe enrichment of an unknown depth; a different known
        # value is left as-is (no silent overwrite) — a measured-depth revision
        # is an explicit edit, not an import side effect.
        if kickoff_md is not None and existing.kickoff_md is None:
            existing.kickoff_md = kickoff_md

    def get_wellbores_by_well(self, well_id: int) -> List[Dict[str, Any]]:
        """Return all wellbores for a well as plain dicts (ordered by id)."""
        session = self.create_session()
        try:
            wellbores = (
                session.query(Wellbore)
                .filter(Wellbore.well_id == well_id)
                .order_by(Wellbore.id)
                .all()
            )
            return [
                {
                    "id": wb.id,
                    "well_id": wb.well_id,
                    "name": wb.name,
                    "code": wb.code,
                    "wellbore_type": wb.wellbore_type,
                    "parent_wellbore_id": wb.parent_wellbore_id,
                    "kickoff_md": wb.kickoff_md,
                    "status": wb.status,
                }
                for wb in wellbores
            ]
        except Exception as e:
            logger.error(f"Error getting wellbores for well {well_id}: {str(e)}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    def get_daily_reports_by_section(self, section_id: int)-> List[Dict[str, Any]]:
        session = self.create_session()
        try:
            reports = (
                session.query(DailyReport)
                .filter(DailyReport.section_id == section_id)
                .order_by(DailyReport.report_date.desc())
                .all()
            )
            return [
                {
                    "id": r.id,
                    "report_date": r.report_date,
                    "report_number": r.report_number,
                    "report_title": r.report_title,
                    "rig_day": r.rig_day,
                    "depth_2400": r.depth_2400,
                    "mw_pcf": r.mw_pcf,
                    "summary": r.summary,
                    "status": r.status,
                    "well_id": r.well_id,
                    # Bore scope preserved in the selection/display payload: a
                    # report belongs to a specific wellbore. NULL = unknown bore,
                    # never silently reassigned. Consumers that build a selection
                    # context (main_window, w2, w10) rely on this dimension.
                    "wellbore_id": r.wellbore_id,
                    "section_id": r.section_id,
                }
                for r in reports
            ]
        except Exception as e:
            logger.error(f"Error getting daily reports for section {section_id}: {str(e)}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()
            

    @staticmethod
    def coerce_model_values(model, data: dict) -> dict:
        """Placeholder-safe coercion for model dicts.

        Workbook placeholders ('-', '--', 'N.C', 'n/a', ...) must never
        crash numeric columns — they become NULL, never 0. Non-numeric
        strings on numeric columns are dropped to NULL as well, and so is
        any value that is not a finite number ('nan', 'inf', '-inf',
        '1e400', ``float('inf')``): a non-finite float is not a measurement,
        it is unknown, so it becomes NULL exactly like the engineering
        persistence helpers (``core/engineering/*_persistence.py``:
        ``number if math.isfinite(number) else None``).
        """
        _PLACEHOLDERS = {"-", "--", "n/a", "na", "n.c", "not available", "none", ""}
        numeric_types = (Integer, Float, Numeric)
        out = {}
        for k, v in data.items():
            if v is None or k == "id":
                out[k] = v
                continue
            col = model.__table__.columns.get(k)
            if col is not None and isinstance(col.type, numeric_types):
                if isinstance(v, str):
                    stripped = v.strip().lower()
                    if stripped in _PLACEHOLDERS:
                        out[k] = None
                        continue
                    try:
                        number = float(v.replace(",", "").strip())
                    except (ValueError, TypeError):  # silent-ok: non-numeric text is unknown (None), never 0
                        out[k] = None
                    else:
                        out[k] = number if math.isfinite(number) else None
                elif isinstance(v, bool):
                    out[k] = int(v)
                elif isinstance(v, float) and not math.isfinite(v):
                    # 'nan'/'inf' are accepted by float() but are not measurements;
                    # never write one into an authoritative numeric column.
                    out[k] = None
                else:
                    out[k] = v
            else:
                out[k] = v
        return out

    def save_well(self, well_data: dict, session: Optional[Session] = None) -> bool:
        from core.domain_records import optional_date
        well_data = dict(well_data)
        for field in ('spud_date', 'start_hole_date', 'rig_move_date', 'report_date'):
            if field in well_data:
                well_data[field] = optional_date(well_data[field])

        valid_keys = {c.name for c in Well.__table__.columns}
        filtered_data = self.coerce_model_values(
            Well, {k: v for k, v in well_data.items() if k in valid_keys}
        )
        owns_session = session is None
        session = session or self.create_session()
        try:
            well_id = filtered_data.get("id")
            if well_id:
                well = session.query(Well).filter(Well.id == well_id).first()
                if not well:
                    return False
                for key, value in filtered_data.items():
                    if key != "id" and hasattr(well, key):
                        setattr(well, key, value)
                well.updated_at = _now_utc()
            else:
                well = Well(**filtered_data)
                session.add(well)
            session.flush()
            if owns_session:
                # Mandatory audit in the same transaction (a caller-owned
                # session audits at its own commit boundary).
                self._add_mandatory_audit(session, "update" if well_id else "create", "well",
                                          well.id, filtered_data.get("name") or well.name)
                session.commit()
            return True
        except Exception as e:
            if owns_session:
                session.rollback()
                logger.error(f"Error saving well: {e}")
                return False
            raise
        finally:
            if owns_session:
                session.close()
    
    # ---------- Audited hierarchy deletes ----------
    # Audit classes used by the data layer (see docs/mission-reports, M43 closure):
    #   mandatory   - written in the business transaction by _add_mandatory_audit;
    #                 if the record cannot be written the mutation is rolled back.
    #                 Used for irreversible deletes, import lineage, survey edits,
    #                 safety reviews, account administration.
    #   security    - authorization denials and login events; written in their own
    #                 transaction so a refused change still leaves a trace.
    #   best-effort - log_audit(): its own transaction after the business commit;
    #                 a failure is logged and reported through the return value.
    _AUDITED_DELETE_MODELS = {"company": "Company", "project": "Project", "well": "Well", "section": "Section"}

    def _audit_actor(self) -> tuple:
        """(user_id, username) of the enforced principal, else the UI session user."""
        principal = self._authorization_state().principal
        if principal is None:
            info = self._get_current_user_info
            return info.get("user_id"), info.get("username")
        try:
            return getattr(principal, "user_id", None), getattr(principal, "username", None)
        except Exception:  # silent-ok: actor labels are context; the record is still written
            return None, None

    def _add_mandatory_audit(self, session, action: str, entity_type: str, entity_id=None,
                             entity_name=None, details: str = "") -> None:
        """Add an audit record to ``session``'s transaction (mandatory class).

        The record is flushed immediately so a failure surfaces inside the
        caller's transaction, which then rolls the business change back.
        """
        user_id, username = self._audit_actor()
        if user_id is not None and session.get(User, user_id) is None:
            # The session user has no row in THIS database (e.g. after a
            # restore or a database switch). Keep the record, attributed by
            # name only, instead of failing the business change on the FK.
            user_id = None
        session.add(AuditLog(
            action=action, entity_type=entity_type, entity_id=entity_id,
            entity_name=str(entity_name)[:200] if entity_name else None,
            details=details[:500] if details else "",
            user_id=user_id, username=(str(username)[:50] if username else None),
            timestamp=_now_utc()))
        session.flush()

    def delete_hierarchy_entity(self, entity_type: str, entity_id: int) -> bool:
        """Delete a company, project, well, section or daily report with its audit record.

        One transaction: the ORM cascade (or, for reports, the explicit child
        sweep), the authorization check and the audit record commit or roll
        back together. Returns False when the entity does not exist; raises on
        refusal (AuthorizationError) or any database/audit failure.
        """
        if entity_type == "report":
            return self.delete_daily_report(entity_id)
        model_name = self._AUDITED_DELETE_MODELS.get(entity_type)
        if model_name is None:
            raise ValueError(f"unsupported entity type for delete: {entity_type!r}")
        model = globals()[model_name]
        with self.session_scope() as session:
            obj = session.get(model, entity_id)
            if obj is None:
                return False
            name = getattr(obj, "name", None) or f"{entity_type} {entity_id}"
            swept = self._sweep_unmapped_children(session, entity_type, entity_id)
            session.delete(obj)
            session.flush()  # cascade + authorization before the audit record
            details = ", ".join(f"{table}: {count}" for table, count in swept.items() if count)
            self._add_mandatory_audit(session, "delete", entity_type, entity_id, name,
                                      details=f"also removed/unlinked {details}" if details else None)
            return True

    # M96: well-scoped tables whose well FK has no ON DELETE action and no ORM cascade (legacy W13 repository
    # history).  Without this sweep any saved W13 calculation made its well undeletable (IntegrityError ->
    # delete_well() == False).  They are removed with the well, like every other well-scoped history row.
    _UNMAPPED_WELL_CHILDREN = ("casing_calculations", "cement_calculations", "mse_calculations",
                               "mud_volume_calculations", "torque_drag_calculations",
                               "well_control_kill_sheet_calculations")
    # Section references with no ON DELETE action: the row belongs to the well, its section becomes unknown.
    _UNMAPPED_SECTION_REFERENCES = (("operational_procedures", "section_id"),)

    def _sweep_unmapped_children(self, session, entity_type: str, entity_id: int) -> Dict[str, int]:
        if entity_type == "section":
            well_ids, section_ids = [], [entity_id]
        else:
            column = {"company": Project.company_id, "project": Well.project_id, "well": Well.id}[entity_type]
            query = session.query(Well.id)
            if entity_type == "company":
                query = query.join(Project, Well.project_id == Project.id)
            well_ids = [row[0] for row in query.filter(column == entity_id)]
            section_ids = [row[0] for row in session.query(Section.id).filter(Section.well_id.in_(well_ids))] \
                if well_ids else []
        from sqlalchemy import func, select
        from core.authorization import HIERARCHY_DELETE_UNLINK, operation_scope
        counts: Dict[str, int] = {}

        def present(tbl, condition) -> int:
            return session.execute(select(func.count()).select_from(tbl).where(condition)).scalar_one()

        if section_ids:
            for table, column_name in self._UNMAPPED_SECTION_REFERENCES:
                tbl = Base.metadata.tables[table]
                condition = tbl.c[column_name].in_(section_ids)
                if present(tbl, condition):
                    with operation_scope(HIERARCHY_DELETE_UNLINK):
                        counts[table] = session.execute(tbl.update().where(condition)
                                                        .values({column_name: None})).rowcount
        if well_ids:
            for table in self._UNMAPPED_WELL_CHILDREN:
                tbl = Base.metadata.tables[table]
                condition = tbl.c.well_id.in_(well_ids)
                if present(tbl, condition):     # policy: DELETE_REPORTS / DELETE_WELL, checked by the ORM hook
                    counts[table] = session.execute(tbl.delete().where(condition)).rowcount
        return counts

    def delete_well(self, well_id: int) -> bool:
        """Delete a well (cascade) with a mandatory audit record; False on any failure."""
        try:
            return self.delete_hierarchy_entity("well", well_id)
        except Exception as e:
            logger.error("Error deleting well %s: %s", well_id, type(e).__name__)
            return False
            
    def close(self):
        if self.engine:
            self.engine.dispose()

    # ---------- Daily Report methods (unchanged except for title in queries) ----------
    def get_daily_reports_by_well(self, well_id: int):
        session = self.create_session()
        try:
            reports = (
                session.query(DailyReport)
                .filter(DailyReport.well_id == well_id)
                .order_by(DailyReport.report_date.desc())
                .all()
            )
            return [
                {
                    "id": r.id,
                    "report_number": r.report_number,
                    "report_date": r.report_date,
                    "report_title": r.report_title,
                    "rig_day": r.rig_day,
                    "depth_2400": r.depth_2400,
                    "mw_pcf": r.mw_pcf,
                    "summary": (r.summary[:100] + "..." if r.summary and len(r.summary) > 100 else (r.summary or "")),
                    "status": r.status,
                }
                for r in reports
            ]
        except Exception as e:
            logger.error(f"Error getting daily reports for well {well_id}: {str(e)}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    def save_daily_report(self, data: dict, session: Optional[Session] = None):
        owns_session = session is None
        session = session or self.create_session()
        try:
            if "report_date" in data and isinstance(data["report_date"], str):
                try:
                    data["report_date"] = datetime.strptime(data["report_date"], "%Y-%m-%d").date()
                except ValueError:  # silent-ok: unparseable date stays text; the Date column rejects it and the save returns None
                    pass
            report_id = data.get("id")
            if report_id:
                report = session.query(DailyReport).filter(DailyReport.id == report_id).first()
                if not report:
                    return None
                # Edit-lock: on the interactive edit path, a report whose
                # workflow state is not editable (Submitted/Under Review/
                # Approved/Final) must not be mutated. Status itself is
                # workflow-controlled and never changed through a plain save.
                if owns_session:
                    from core.report_lifecycle import is_editable
                    if not is_editable(report.status):
                        raise ValueError(
                            f"Report is {report.status or 'locked'} and cannot be edited. "
                            "Use the workflow actions to change its state.")
                valid_keys = {c.name for c in DailyReport.__table__.columns}
                for k, v in data.items():
                    if k == 'id' or k not in valid_keys or not hasattr(report, k):
                        continue
                    if k == 'status' and owns_session:
                        continue  # status is workflow-controlled, not editable via save
                    setattr(report, k, v)
                report.updated_at = _now_utc()
            else:
                valid_keys = {c.name for c in DailyReport.__table__.columns}
                report = DailyReport(**{k: v for k, v in data.items() if k in valid_keys})
                session.add(report)
            session.flush()
            if owns_session:
                # Mandatory audit in the same transaction (a caller-owned
                # session audits at its own commit boundary).
                self._add_mandatory_audit(session, "update" if report_id else "create", "daily_report",
                                          report.id, f"Report #{report.report_number}")
                session.commit()
            return {
                "id": report.id,
                "report_number": report.report_number,
                "report_date": report.report_date,
                "rig_day": report.rig_day,
                "depth_0000": report.depth_0000,
                "depth_0600": report.depth_0600,
                "depth_2400": report.depth_2400,
                "summary": report.summary or "",
                "status": report.status or "Draft",
                "well_id": report.well_id,
                # Bore dimension in the save return payload so any caller that
                # builds a selection/context from it keeps the wellbore scope
                # (§46). Mirrors the persisted row; NULL = unknown bore.
                "wellbore_id": report.wellbore_id,
                "section_id": report.section_id,
            }
        except Exception as e:
            if owns_session:
                session.rollback()
                logger.error(f"Error saving daily report: {e}")
                return None
            raise
        finally:
            if owns_session:
                session.close()
            
    def snapshot_import_target(self, well_id, section_id, report_date):
        session = self.create_session()
        try:
            report = session.query(DailyReport).filter_by(well_id=well_id, section_id=section_id, report_date=report_date).one_or_none()
            return self.create_import_snapshot(report.id) if report else None
        finally:
            session.close()

    def create_import_snapshot(self, report_id: int):
        """Capture report and report-scoped children for compensating rollback."""
        session = self.create_session()
        try:
            snapshot = {"report": None, "children": []}
            report = session.get(DailyReport, report_id)
            if report is None:
                return snapshot
            snapshot["report"] = {column.name: getattr(report, column.name) for column in DailyReport.__table__.columns}
            for mapper in list(Base.registry.mappers):
                model = mapper.class_
                if model is DailyReport or not hasattr(model, "report_id"):
                    continue
                for row in session.query(model).filter(getattr(model, "report_id") == report_id).all():
                    snapshot["children"].append((model, {column.name: getattr(row, column.name) for column in model.__table__.columns}))
            from copy import deepcopy
            return deepcopy(snapshot)
        finally:
            session.close()

    def restore_import_snapshot(self, snapshot):
        """Restore a previously captured report snapshot after failed import."""
        if not snapshot or not snapshot.get("report"):
            return False
        session = self.create_session()
        try:
            from copy import deepcopy
            snapshot = deepcopy(snapshot)
            report_id = snapshot["report"]["id"]
            report = session.get(DailyReport, report_id)
            if report is None:
                return False
            for mapper in list(Base.registry.mappers):
                model = mapper.class_
                if model is not DailyReport and hasattr(model, "report_id"):
                    session.query(model).filter(getattr(model, "report_id") == report_id).delete(synchronize_session=False)
            report = session.get(DailyReport, report_id)
            if report:
                for key, value in snapshot["report"].items():
                    if key != "id":
                        setattr(report, key, value)
            for model, values in snapshot.get("children", []):
                session.add(model(**values))
            session.commit()
            return True
        except Exception:
            session.rollback()
            logger.error("Import snapshot restore failed", exc_info=True)
            return False
        finally:
            session.close()

    def delete_daily_report(self, report_id: int) -> bool:
        """Delete a report and every report-scoped child atomically."""
        with self.session_scope() as session:
            report = session.get(DailyReport, report_id)
            if report is None:
                return False
            # Do not rely solely on SQLite FK pragma: several legacy tables
            # predate cascade definitions. Delete all mapped report children.
            removed = unlinked = 0
            after_report = []
            for mapper in list(Base.registry.mappers):
                model = mapper.class_
                if model is DailyReport or not hasattr(model, "report_id"):
                    continue
                if getattr(model, "DELETED_AFTER_REPORT", False):
                    # M272: an insert-only record whose storage guard allows a delete only once its report is gone
                    after_report.append(model)
                    continue
                if report_reference_action(model) == "SET NULL":
                    # M116 (D33): a lineage reference becomes unknown; the referencing record is kept.
                    from core.authorization import REPORT_DELETE_UNLINK, operation_scope
                    table = model.__table__
                    with operation_scope(REPORT_DELETE_UNLINK):
                        unlinked += session.execute(table.update().where(table.c.report_id == report_id)
                                                    .values({"report_id": None})).rowcount
                    continue
                column = getattr(model, "report_id")
                removed += session.query(model).filter(column == report_id).delete(synchronize_session=False)
            label = f"Report #{report.report_number}" if report.report_number is not None else f"report {report_id}"
            session.delete(report)
            session.flush()
            for model in after_report:                             # same transaction, now that the owner is gone
                removed += session.query(model).filter(model.report_id == report_id).delete(synchronize_session=False)
            # Mandatory audit: same transaction; counts only, never row content.
            details = {"child_rows_deleted": removed}
            if unlinked:
                details["references_unlinked"] = unlinked
            self._add_mandatory_audit(session, "delete", "daily_report", report_id, label,
                                      json.dumps(details, sort_keys=True))
            return True

    def get_planned_total_days(self, well_id: int):
        """Return the active WellPlan's planned total days, or None if unknown.

        Read-only helper so consumers (e.g. the W16 AFE header) can *mirror* the
        authoritative planned-days value that the Planning tab owns, without
        introducing a second persistence path for it.
        """
        session = self.create_session()
        try:
            plan = session.query(WellPlan).filter(
                WellPlan.well_id == well_id
                , WellPlan.is_active == True  # noqa: E712 - SQLAlchemy column expression (SQL `= 1`); .is_(True) would change the SQL
            ).one_or_none()
            if not plan or plan.planned_total_days is None:
                return None
            return float(plan.planned_total_days)
        finally:
            session.close()

    def get_actual_vs_plan(self, well_id: int):
        """Return data-backed plan-vs-actual metrics for monitoring dashboards.

        Time, ROP and cost values are taken from persisted records only. In
        particular, a report count is not treated as 24 hours and a rig-day
        price is never invented here.
        """
        session = self.create_session()
        try:
            plan = session.query(WellPlan).filter(
                WellPlan.well_id == well_id
                , WellPlan.is_active == True  # noqa: E712 - SQLAlchemy column expression (SQL `= 1`); .is_(True) would change the SQL
            ).one_or_none()
            activities = []
            if plan:
                activities = session.query(PlannedActivity).filter(
                    PlannedActivity.plan_id == plan.id
                ).all()
            reports = session.query(DailyReport).filter(
                DailyReport.well_id == well_id
            ).order_by(DailyReport.report_date).all()
            time_logs = session.query(TimeLog24H).join(
                DailyReport, TimeLog24H.report_id == DailyReport.id
            ).filter(DailyReport.well_id == well_id).all()
            drilling_params = session.query(DrillingParameters).filter(
                DrillingParameters.well_id == well_id
            ).all()
            cost_records = session.query(CostRecord).filter(
                CostRecord.well_id == well_id
            ).all()

            from core.actual_vs_plan import summarize_actual_vs_plan

            return summarize_actual_vs_plan(plan, activities, reports, time_logs, drilling_params, cost_records)
        except Exception as exc:
            logger.error("Actual vs plan failed: %s", exc, exc_info=True)
            empty = {"planned": None, "actual": None, "delta": None, "pct": None, "status": "unavailable"}
            return {
                "depth": empty.copy(), "hours": empty.copy(), "rop": empty.copy(),
                "cost": empty.copy(), "npt_hours": None, "plan_id": None,
                "reports": 0, "warnings": [str(exc)], "scope": "PARTIAL / DATA-DEPENDENT",
            }
        finally:
            session.close()

    def get_daily_report_by_id(self, report_id: int):
        session = self.create_session()
        try:
            report = session.query(DailyReport).filter(
                DailyReport.id == report_id
            ).first()
            if report:
                result = {}
                for col in DailyReport.__table__.columns:
                    result[col.name] = getattr(report, col.name)
                return result
            return None
        finally:
            session.close()
 

    def create_report_revision(self, report_id: int, status="Draft", comment=""):
        """Header-only revision writer — COMPATIBILITY/TEST ONLY.

        Production revisions are created atomically inside :meth:`transition_report`
        with a COMPLETE snapshot (report + all report-owned child records). This
        legacy helper snapshots only the DailyReport header and has no production
        callers. Do not use it for new work.
        """
        with self.session_scope() as session:
            report = session.get(DailyReport, report_id)
            if report is None:
                return None
            columns = {column.name for column in DailyReport.__table__.columns}
            snapshot = {}
            for name in columns:
                value = getattr(report, name)
                snapshot[name] = value.isoformat() if isinstance(value, (date, datetime, datetime_time)) else value
            latest = session.query(ReportRevision).filter_by(report_id=report_id).order_by(ReportRevision.revision_no.desc()).first()
            revision = ReportRevision(report_id=report_id, revision_no=(latest.revision_no + 1 if latest else 1), status=status, snapshot=snapshot, comment=comment)
            session.add(revision)
            session.flush()
            return revision.id

    def set_report_status(self, report_id: int, status: str, user_id=None, comment=""):
        """Low-level status writer — COMPATIBILITY/TEST ONLY, not a production path.

        This does NOT enforce the lifecycle state machine, permissions, actor
        identity, content validation, or complete snapshots. The single
        authoritative production mutation path is :meth:`transition_report`.
        Retained only because existing tests exercise the raw status field; it
        has no production callers. Do not wire UI or services to it.
        """
        allowed = {"Draft", "Submitted", "Under Review", "Rejected", "Approved", "Final"}
        if status not in allowed:
            raise ValueError(f"Unsupported report status: {status}")
        with self.session_scope() as session:
            report = session.get(DailyReport, report_id)
            if report is None:
                return False
            if report.status == "Final" and status != "Final":
                raise ValueError("Final reports cannot be downgraded")
            report.status = status
            action = "submit" if status == "Submitted" else "approve" if status in {"Approved", "Final"} else "reject" if status == "Rejected" else "update"
            session.add(ApprovalAction(report_id=report_id, action=action, status=status, user_id=user_id, comment=comment))
            return True

    # ORM classes that make up the complete, report-owned DDR snapshot. Named
    # here so core.report_snapshot stays Qt/ORM-agnostic and free of import
    # cycles. Implements report_snapshot.CHILD_COLLECTIONS; this is deliberately
    # distinct from next-day copying. Derived analytics are excluded.
    _SNAPSHOT_MODELS = {
        "TimeLog24H": TimeLog24H, "TimeLogMorning": TimeLogMorning,
        "DrillingParameters": DrillingParameters, "MudReport": MudReport,
        "CementReport": CementReport, "CasingReport": CasingReport,
        "BitReport": BitReport, "BHAReport": BHAReport,
        "DownholeEquipment": DownholeEquipment, "FormationReport": FormationReport,
        "SafetyReport": SafetyReport, "WellboreSchematic": WellboreSchematic,
        "TripSheetEntry": TripSheetEntry, "SurveyPoint": SurveyPoint,
        "LogisticsPersonnel": LogisticsPersonnel, "ServiceCompanyPOB": ServiceCompanyPOB,
        "FuelWaterInventory": FuelWaterInventory, "BulkMaterials": BulkMaterials,
        "TransportLog": TransportLog, "TransportNotes": TransportNotes,
        "ServiceCompany": ServiceCompany, "ServiceNote": ServiceNote,
        "MaterialRequest": MaterialRequest, "EquipmentLog": EquipmentLog,
        "SevenDaysLookahead": SevenDaysLookahead, "NPTReport": NPTReport,
    }

    def transition_report(self, report_id, action, has_permission=None, user_id=None,
                          comment="", expected_well_id=None, expected_section_id=None):
        """Atomically drive one Daily Report lifecycle transition.

        Backend-authoritative: verifies an authenticated actor and permission,
        validates the transition against the domain state machine, enforces
        required comments, validates operational content for irreversible
        actions, checks well/section ownership, then writes status change, a
        COMPLETE immutable revision snapshot, and the approval action inside ONE
        transaction. Any failure rolls the whole thing back — no partial
        lifecycle state. Returns a ``core.report_lifecycle.LifecycleResult``.
        """
        from core.report_lifecycle import (
            decide_transition, LifecycleOutcome, LifecycleResult,
            ACTION_CREATES_REVISION, ACTION_REQUIRES_VALIDATION,
        )
        from core.report_snapshot import build_report_snapshot

        # SECURITY: no unconditional authorization fallback. A caller with no
        # permission resolver cannot authorize a lifecycle action (§14/§16/§53).
        if has_permission is None:
            return LifecycleResult(False, LifecycleOutcome.PERMISSION_DENIED,
                                   "No authorization context supplied for lifecycle action.",
                                   report_id=report_id)
        # SECURITY: an authenticated actor is mandatory for lifecycle writes
        # (§15/§40). We never persist a NULL actor onto a revision/action.
        if user_id is None:
            return LifecycleResult(False, LifecycleOutcome.PERMISSION_DENIED,
                                   "An authenticated user is required for this action.",
                                   report_id=report_id)
        try:
            # The action-specific permission is checked by decide_transition
            # below; the data-layer guard trusts exactly this write pattern
            # (status/updated_at, revision, approval action) - nothing else.
            from core.authorization import REPORT_LIFECYCLE, operation_scope
            with operation_scope(REPORT_LIFECYCLE), self.session_scope() as session:
                report = session.get(DailyReport, report_id)
                if report is None:
                    return LifecycleResult(False, LifecycleOutcome.NOT_FOUND,
                                           "Report not found.", report_id=report_id)

                # Ownership / context integrity: a report must belong to the
                # well and section the caller believes it does.
                if expected_well_id is not None and report.well_id != expected_well_id:
                    return LifecycleResult(
                        False, LifecycleOutcome.CONTEXT_ERROR,
                        "Report does not belong to the selected well.",
                        report_id=report_id)
                if expected_section_id is not None and report.section_id != expected_section_id:
                    return LifecycleResult(
                        False, LifecycleOutcome.CONTEXT_ERROR,
                        "Report does not belong to the selected section.",
                        report_id=report_id)

                current_status = report.status or "Draft"
                decision = decide_transition(current_status, action, has_permission, comment)
                if not decision.ok:
                    return LifecycleResult(False, decision.outcome, decision.message,
                                           report_id=report_id, new_status=current_status)

                # Server-side content validation for irreversible actions. A
                # button being enabled is not validation (§18/§19/§20).
                if action in ACTION_REQUIRES_VALIDATION:
                    from core.validators import DailyReportValidator
                    report_data = {c.name: getattr(report, c.name)
                                   for c in DailyReport.__table__.columns}
                    validation = DailyReportValidator.validate(report_data)
                    if not validation.is_valid:
                        reasons = "; ".join(e["message"] for e in validation.errors)
                        return LifecycleResult(
                            False, LifecycleOutcome.VALIDATION_ERROR,
                            f"Report cannot be {action}ed: {reasons}",
                            report_id=report_id, new_status=current_status)

                next_status = decision.next_status
                report.status = next_status
                report.updated_at = _now_utc()
                session.flush()  # ensure snapshot captures the new status/updated_at

                revision_id = None
                if action in ACTION_CREATES_REVISION:
                    # COMPLETE self-contained snapshot of the persisted report
                    # and all its report-owned operational child records (§4-§12).
                    snapshot = build_report_snapshot(session, report, self._SNAPSHOT_MODELS)
                    latest = session.query(ReportRevision).filter_by(report_id=report_id).order_by(ReportRevision.revision_no.desc()).first()
                    revision = ReportRevision(
                        report_id=report_id,
                        revision_no=(latest.revision_no + 1 if latest else 1),
                        status=next_status, snapshot=snapshot, created_by=user_id,
                        comment=comment or "")
                    session.add(revision)
                    session.flush()
                    revision_id = revision.id

                approval = ApprovalAction(report_id=report_id, action=action,
                                          status=next_status, user_id=user_id,
                                          comment=comment or "")
                session.add(approval)
                session.flush()
                action_id = approval.id

                return LifecycleResult(True, LifecycleOutcome.SUCCESS, "",
                                       report_id=report_id, new_status=next_status,
                                       revision_id=revision_id, action_id=action_id)
        except Exception as exc:  # persistence failure -> full rollback happened
            logger.error("Report transition failed: %s", exc, exc_info=True)
            return LifecycleResult(False, LifecycleOutcome.PERSISTENCE_ERROR,
                                   str(exc), report_id=report_id)

    def get_usernames_by_id(self, user_ids):
        """Map a set of user ids to display names for audit/history views."""
        ids = {uid for uid in (user_ids or []) if uid is not None}
        if not ids:
            return {}
        with self.session_scope() as session:
            rows = session.query(User).filter(User.id.in_(ids)).all()
            return {u.id: (u.full_name or u.username) for u in rows}

    def get_report_revisions(self, report_id: int):
        with self.session_scope() as session:
            rows = session.query(ReportRevision).filter_by(report_id=report_id).order_by(ReportRevision.revision_no.desc()).all()
            return [{"id": r.id, "revision_no": r.revision_no, "status": r.status, "snapshot": r.snapshot, "created_by": r.created_by, "created_at": r.created_at, "comment": r.comment} for r in rows]

    def get_approval_history(self, report_id: int):
        with self.session_scope() as session:
            rows = session.query(ApprovalAction).filter_by(report_id=report_id).order_by(ApprovalAction.created_at.desc()).all()
            return [{"id": a.id, "action": a.action, "status": a.status, "user_id": a.user_id, "comment": a.comment, "created_at": a.created_at} for a in rows]

    def find_import_audit(self, fingerprint, session=None, well_id=None):
        with (self.session_scope() if session is None else nullcontext(session)) as active:
            rows = active.query(AuditLog).filter_by(action="ddr_import", entity_type="daily_report").all()
            for row in rows:
                data = json.loads(row.details)
                target = active.get(DailyReport, row.entity_id)
                if data.get("fingerprint") == fingerprint and target and (well_id is None or target.well_id == well_id):
                    return data
        return None

    def save_import_audit(self, report_id, fingerprint, source, result, session=None):
        """Immutable import lineage in the existing audit store, not UI fields."""
        with (self.session_scope() if session is None else nullcontext(session)) as active:
            active.add(AuditLog(action="ddr_import", entity_type="daily_report", entity_id=report_id,
                                details=json.dumps({"fingerprint": fingerprint, "source": source, "result": result},
                                                   ensure_ascii=False, default=str)))
            active.flush()

    # ---- M150: persisted DDR review queue -------------------------------------------------------------------
    def save_import_review_items(self, report_id: int, items, *, fingerprint: str = "", source: str = "",
                                 session=None) -> int:
        """Store review proposals of an import for ``report_id`` (one row per review identity).

        ``items`` are review payloads with a final state (``state`` from ``core.ddr_continuation.REVIEW_STATES``).
        An identity already stored for the report is left untouched (idempotent re-save).
        """
        from core.ddr_continuation import CONTINUATION_CONTRACT_VERSION, REVIEW_STATES
        with (self.session_scope() if session is None else nullcontext(session)) as active:
            report = active.get(DailyReport, report_id)
            if report is None:
                raise ValueError(f"Report {report_id} does not exist; review items were not stored")
            known = {row[0] for row in active.query(ImportReviewItem.review_id)
                     .filter(ImportReviewItem.report_id == report_id).all()}
            stored = 0
            for item in items or ():
                review_id = str(item.get("review_id") or "")
                state = str(item.get("state") or "")
                if not review_id or review_id in known:
                    continue
                if state not in REVIEW_STATES:
                    raise ValueError(f"Unknown review state {state!r}")
                location = item.get("location") if isinstance(item.get("location"), dict) else {}
                page, row = location.get("page", item.get("page")), location.get("row", item.get("row"))
                row = ImportReviewItem(
                    well_id=report.well_id, report_id=report_id, review_id=review_id[:80],
                    review_type=str(item.get("review_type") or "field")[:40],
                    target_field=str(item.get("target_field") or "")[:160] or None, state=state,
                    eligible=item.get("eligible"), source_file=(source or "")[:255] or None,
                    source_fingerprint=(fingerprint or "")[:128] or None,
                    source_sheet=str(location.get("sheet") or item.get("sheet") or "")[:160] or None,
                    source_page=int(page) if isinstance(page, int) else None,
                    source_row=int(row) if isinstance(row, int) else None,
                    original_text=None if item.get("text") is None else str(item.get("text")),
                    reason=str(item.get("reason") or "") or None,
                    payload_json=json.dumps(item, ensure_ascii=False, default=str),
                    parent_time_log_id=item.get("parent_time_log_id"),
                    contract_version=str(item.get("contract") or CONTINUATION_CONTRACT_VERSION)[:40])
                active.add(row)
                if row.review_type != "continuation" and row.target_field:
                    # M173: the canonical target and its value now - the optimistic-concurrency baseline of a
                    # later correction from the queue (or the reason the item can never be corrected there).
                    from core.review_scalar_correction import snapshot_target
                    active.flush()
                    payload = dict(item)
                    payload["target_at_creation"] = snapshot_target(active, row)
                    row.payload_json = json.dumps(payload, ensure_ascii=False, default=str)
                known.add(review_id)
                stored += 1
            active.flush()
            return stored

    def get_import_review_items(self, well_id: int, *, report_id: Optional[int] = None,
                                states: Optional[tuple] = None) -> list:
        """Review items of one well (optionally one report / some states), with the parent activity text."""
        with self.session_scope() as session:
            query = session.query(ImportReviewItem).filter(ImportReviewItem.well_id == well_id)
            if report_id is not None:
                query = query.filter(ImportReviewItem.report_id == report_id)
            if states:
                query = query.filter(ImportReviewItem.state.in_(tuple(states)))
            out = []
            for item in query.order_by(ImportReviewItem.report_id, ImportReviewItem.id).all():
                parent = session.get(TimeLog24H, item.parent_time_log_id) if item.parent_time_log_id else None
                report = session.get(DailyReport, item.report_id)
                out.append({
                    "id": item.id, "well_id": item.well_id, "report_id": item.report_id,
                    "report_date": report.report_date if report else None, "review_id": item.review_id,
                    "review_type": item.review_type, "target_field": item.target_field, "state": item.state,
                    "eligible": item.eligible, "source_file": item.source_file, "source_sheet": item.source_sheet,
                    "source_page": item.source_page, "source_row": item.source_row,
                    "original_text": item.original_text, "reason": item.reason,
                    "payload": json.loads(item.payload_json) if item.payload_json else {},
                    "parent_time_log_id": item.parent_time_log_id,
                    "parent": ({"id": parent.id, "time_from": parent.time_from, "time_to": parent.time_to,
                                "description": parent.activity_description} if parent is not None else None),
                    "contract_version": item.contract_version, "created_at": item.created_at,
                    "resolved_at": item.resolved_at, "resolved_by": item.resolved_by,
                    "resolution_note": item.resolution_note,
                    "decision_history": _review_history(item),
                })
            return out

    def resolve_import_review_item(self, item_id: int, well_id: int, decision: str, note: str = "") -> dict:
        """Decide one queued review item of the selected well; audited; returns the new state.

        ``ATTACH_CONTINUATION`` appends the full text (line break kept) to the parent 24-hour activity, only for
        an eligible continuation whose parent row still exists in the same report and well. ``REJECT`` and
        ``IGNORED`` close the item without changing canonical data; ``DEFER`` keeps it open. A decided item is
        not decided again unless it is reopened (M173); every decision stays in its decision history.
        """
        from core.ddr_continuation import (ATTACH_CONTINUATION, DEFERRED_UNRESOLVED, SAFELY_ATTACHED_CONTINUATION,
                                           VALIDATION_ERROR, attach_text, review_state_for)
        decision = str(decision or "").strip().upper()
        state = review_state_for(decision)
        if decision in {"ACCEPT", "CONFIRMED"}:
            raise ValueError("A queued review item cannot be accepted blindly: attach a continuation, reject or "
                             "ignore it, or correct a scalar value (preview and confirm)")
        from core.review_scalar_correction import claim_review_item
        with self.session_scope() as session:
            claim_review_item(session, item_id)          # M215 (D67): one decision at a time per database
            item = session.get(ImportReviewItem, item_id)
            if item is None or item.well_id != well_id:
                raise ValueError("The review item is not an item of the selected well; nothing was changed")
            if item.state not in (DEFERRED_UNRESOLVED, VALIDATION_ERROR):
                raise ValueError(f"The review item is already decided ({item.state}); nothing was changed")
            details = {"item": item.id, "review_id": item.review_id, "report_id": item.report_id,
                       "before": item.state, "after": state}
            if decision == ATTACH_CONTINUATION:
                parent = session.get(TimeLog24H, item.parent_time_log_id) if item.parent_time_log_id else None
                if item.review_type != "continuation" or not item.eligible:
                    raise ValueError("Only an eligible continuation can be attached; nothing was changed")
                if parent is None or parent.report_id != item.report_id:
                    raise ValueError("The parent activity of this continuation no longer exists in its report; "
                                     "nothing was changed")
                before = parent.activity_description or ""
                record = {"activity_description": before}
                attach_text(record, item.original_text or "", {"review_id": item.review_id})
                parent.activity_description = record["activity_description"]
                details.update(parent=parent.id, description_before_len=len(before),
                               description_after_len=len(parent.activity_description),
                               description_after_sha256=hashlib.sha256(
                                   parent.activity_description.encode("utf-8")).hexdigest()[:16])
                state = SAFELY_ATTACHED_CONTINUATION
            if state != DEFERRED_UNRESOLVED:
                item.state = state
                item.resolved_at = _now_utc()
                item.resolved_by = (self._audit_actor()[1] or "")[:100] or None
                item.resolution_note = note or None
            from core.review_scalar_correction import append_history
            append_history(item, {"action": decision, "before_state": details["before"], "after_state": item.state,
                                  "note": note or None, "by": (self._audit_actor()[1] or "")[:100] or None})
            self._add_mandatory_audit(session, "ddr_review_decision", "import_review_item", item.id,
                                      item.review_id, json.dumps(details, default=str))
            return {"id": item.id, "state": item.state}

    def _save_atomic(self, session, model, data: dict):
        """Internal atomic save using provided session."""
        valid = {c.name for c in model.__table__.columns}
        values = {k: v for k, v in (data or {}).items() if k in valid and k != "id"}
        obj_id = data.get("id") if isinstance(data, dict) else None
        obj = session.get(model, obj_id) if obj_id else None
        if obj is None:
            obj = model(**values)
            session.add(obj)
            session.flush()
        else:
            for k, v in values.items():
                setattr(obj, k, v)
            session.flush()
        return obj.id

    def save_imported_multi_tab_data_atomic(self, well_id: int, report_id: int, extracted: dict, session: Optional[Session] = None) -> dict:
        """Atomic transaction for all import tables.

        Implements:
        Begin Transaction
            Well
            Project
            Section
            Daily Report (already created)
            Mud
            Drilling Parameters
            Time Logs
            Bit
            BHA
            Survey
            Equipment
            Logistics
            Safety
            Services
            Cost
        Commit / Rollback All

        Guarantees:
        - No partial report remains
        - No orphan child data
        - Previous report not corrupted (via snapshot)
        """
        from core.domain_records import isolate_import_rows
        extracted, isolated_reviews = isolate_import_rows(extracted)
        if session is None:
            # The orchestration boundary verifies once before opening its
            # caller-owned session. Reusing a session must not open a second
            # raw connection or transaction underneath it.
            self.assert_import_schema_supported()
        results = {
            "failed": 0,
            "imported": 0,
            "review": 0,
            "validation_errors": 0,
            "status": ImportStatus.ACCEPT.value,
            "diagnostics": [],
            "review_rows": isolated_reviews,
        }
        results["review"] = len(isolated_reviews)
        try:
            with (self.session_scope() if session is None else nullcontext(session)) as session:
                report_obj = session.get(DailyReport, report_id)
                if report_obj is None:
                    raise ValueError(f"Report {report_id} not found for atomic import")
                imported_report_date = report_obj.report_date
                # Historical NOT NULL survey-angle columns are migrated to
                # nullable by initialize(), so an incomplete survey row is kept
                # with NULL angles plus a review item (prepare_surveys).

                # Helper to count
                def count(key, ok, *, review=False, reason=""):
                    amount = 1 if not isinstance(ok, int) else ok
                    if amount:
                        results[key] = results.get(key, 0) + amount
                        results["imported"] += amount
                    elif review:
                        results["review"] += 1
                        results.setdefault("review_rows", []).append({
                            "entity": key,
                            "field": "",
                            "source_location": {},
                            "source_cell": "",
                            "reason": reason or "Source row requires review and was not persisted",
                            "classification": "persistence-review",
                            "mapping_method": "persistence-validation",
                            "expected_type": "canonical value",
                            "status": "REVIEW_REQUIRED",
                            "decision": "REVIEW",
                        })

                def validation_issue(*, entity, field="", row=None, source=None, original=None, normalized=None, message=""):
                    results["validation_errors"] = results.get("validation_errors", 0) + 1
                    results.setdefault("diagnostics", []).append(PersistenceIssue(
                        stage="persistence.validation",
                        entity=entity,
                        field=field,
                        source=source,
                        row=row,
                        original_value=original,
                        normalized_value=normalized,
                        expected_type="canonical value",
                        operation="validate",
                        message=message,
                        status="VALIDATION_ERROR",
                    ).to_dict())

                def review_issue(*, entity, field="", row=None, source=None, original=None, message=""):
                    results["review"] = results.get("review", 0) + 1
                    location = dict(source) if isinstance(source, dict) else {}
                    location.setdefault("row", row)
                    results.setdefault("review_rows", []).append({
                        "entity": entity,
                        "field": field,
                        "row": row,
                        "source_location": location,
                        "source_cell": location.get("cell") or location.get("address") or "",
                        "original_value": original,
                        "normalized_value": None,
                        "classification": _review_classification(entity, field, message),
                        "reason": message,
                        "status": ImportStatus.REVIEW_REQUIRED.value,
                        "decision": "REVIEW",
                        "mapping_method": "persistence-validation",
                        "expected_type": "canonical value",
                    })

                def _source_for_row(row):
                    if not isinstance(row, dict):
                        return {}
                    location = dict(row.get("_source_location") or {})
                    cells = row.get("_source_cells")
                    if cells is not None:
                        location.setdefault("cells", cells)
                    location.setdefault("file", row.get("_source_file", ""))
                    location.setdefault("sheet", row.get("_source_sheet", ""))
                    location.setdefault("row", row.get("_source_row"))
                    location.setdefault("table", "")
                    return location

                def _review_classification(entity, field, message):
                    text = str(message or "").lower()
                    if "continuation" in text:
                        return "continuation-row"
                    if "angle" in text or "survey" in str(entity).lower():
                        return "survey-ambiguity"
                    if "bop" in str(entity).lower() or "component type" in text:
                        return "bop-ambiguity"
                    if "missing" in text or "required" in text:
                        return "missing-required-value"
                    return "persistence-review"

                def _required_text(row, names):
                    return any(str(row.get(name, "") or "").strip() for name in names)

                def _number_value(value):
                    if value in (None, ""):
                        return None
                    try:
                        number = float(value)
                    except (TypeError, ValueError):  # silent-ok: non-numeric -> None; callers raise a validation issue for supplied values
                        return None
                    return number if math.isfinite(number) else None

                # Validate every row that would otherwise be discarded by a
                # report-scoped phase. The old ``continue`` branches remain
                # defensive guards, but no malformed source row is silent.
                required_rows = (
                    ("pob_records", ("company_name",)),
                    ("service_companies", ("company_name",)),
                    ("lookahead", ("activity",)),
                    ("casing_data", ("size",)),
                    ("cement_additives", ("material_type",)),
                    ("bha_components", ("component_name", "name")),
                    ("downhole_equipment", ("equipment_name", "name")),
                    ("formation_data", ("formation_name", "name")),
                    ("bulk_materials", ("material_name",)),
                    ("bop_components", ("component_name", "name")),
                    ("waste_records", ("waste_type",)),
                    ("cost_records", ("category", "cost_category")),
                    ("equipment_logs", ("equipment_name",)),
                )
                for collection, names in required_rows:
                    collection_rows = extracted.get(collection) or []
                    if not isinstance(collection_rows, list):
                        continue
                    for row_number, row in enumerate(collection_rows, 1):
                        if not isinstance(row, dict):
                            review_issue(
                                entity=collection, row=row_number, source=None,
                                original=row, message="Source row is not a mapping; row retained for review"
                            )
                        elif not _required_text(row, names):
                            review_issue(
                                entity=collection, field="/".join(names), row=row_number,
                                source=_source_for_row(row), original=row,
                                message=f"Required source field missing: {' or '.join(names)}; row retained for review"
                            )

                for key, value in (extracted.get("logistics") or {}).items() if isinstance(extracted.get("logistics"), dict) else []:
                    if value not in (None, "") and _number_value(value) is None and str(key).startswith("pob_"):
                        validation_issue(
                            entity="logistics", field=str(key), original=value,
                            message="Personnel count must be numeric when supplied"
                        )

                for collection, field_name in (("waste_records", "volume"),):
                    for row_number, row in enumerate(extracted.get(collection) or [], 1):
                        if isinstance(row, dict) and row.get(field_name) in (None, ""):
                            review_issue(
                                entity=collection, field=field_name, row=row_number,
                                source=_source_for_row(row), original=row,
                                message=f"Required source field missing: {field_name}; row retained for review"
                            )

                for row_number, row in enumerate(extracted.get("bop_components") or [], 1):
                    if isinstance(row, dict):
                        if not _required_text(row, ("component_type", "type")):
                            review_issue(entity="bop_components", field="component_type", row=row_number, source=_source_for_row(row), original=row, message="BOP component type is required; no type was invented")
                        if row.get("working_pressure") in (None, ""):
                            review_issue(entity="bop_components", field="working_pressure", row=row_number, source=_source_for_row(row), original=row.get("working_pressure"), message="Working pressure is required; row retained for review")
                        elif _number_value(row.get("working_pressure")) is None:
                            validation_issue(entity="bop_components", field="working_pressure", row=row_number, source=_source_for_row(row), original=row.get("working_pressure"), message="Working pressure must be numeric")

                for collection, field_name in (("waste_records", "volume"), ("equipment_logs", "hours_worked")):
                    for row_number, row in enumerate(extracted.get(collection) or [], 1):
                        if isinstance(row, dict) and row.get(field_name) not in (None, "") and _number_value(row.get(field_name)) is None:
                            validation_issue(entity=collection, field=field_name, row=row_number, source=_source_for_row(row), original=row.get(field_name), message=f"{field_name} must be numeric when supplied")

                if results.get("validation_errors"):
                    results["status"] = ImportStatus.VALIDATION_ERROR.value
                    return results

                # 1. Surveys: same domain service used by manual Save.
                surveys = extracted.get("surveys") or []
                if surveys:
                    result = self.save_survey_records([
                        dict(row, well_id=well_id, report_id=report_id, section_id=report_obj.section_id)
                        if isinstance(row, dict) else row for row in surveys
                    ], session=session)
                    count("surveys", result["accepted"])
                    results["review"] += len(result["review_items"])
                    results["survey_review"] = len(result["review_items"])
                    results["review_rows"].extend(result["review_items"])
                    results["survey_rejected"] = result["rejected"]
                    results["survey_calculated"] = result["calculated"]

                # 2. POB
                pobs = extracted.get("pob_records") or []
                if not pobs and isinstance(extracted.get("logistics"), dict):
                    # Canonical logistics breakdown (pob_rig/pob_client/...)
                    # -> one ServiceCompanyPOB row per category. The total
                    # row is intentionally NOT stored (the UI sums the
                    # breakdown; storing it would double-count).
                    logistics = extracted["logistics"]
                    pob_categories = [
                        ("pob_rig", "Rig Crew"),
                        ("pob_client", "Client"),
                        ("pob_msa", "MSA"),
                        ("pob_service", "Service Company"),
                        ("pob_catering", "Catering + Guard"),
                        ("pob_labour", "Labour"),
                        ("pob_other", "Other"),
                    ]
                    for key, label in pob_categories:
                        val = logistics.get(key)
                        if val in (None, ""):
                            continue
                        try:
                            count_v = int(float(str(val).replace(",", "")))
                        except (ValueError, TypeError):  # silent-ok: unreachable for validated input: non-numeric pob_* values are rejected above (VALIDATION_ERROR)
                            continue
                        if count_v == 0:
                            continue
                        pobs.append({
                            "company_name": label,
                            "service_type": "POB",
                            "personnel_count": count_v,
                        })
                if pobs:
                    saved = 0
                    for p in pobs:
                        if not isinstance(p, dict):
                            continue
                        p = dict(p)
                        if not str(p.get("company_name", "")).strip():
                            continue
                        p["well_id"] = well_id
                        p["report_id"] = report_id
                        valid_keys = {c.name for c in ServiceCompanyPOB.__table__.columns}
                        filtered = {k: v for k, v in p.items() if k in valid_keys and k != "id"}
                        session.add(ServiceCompanyPOB(**filtered))
                        saved += 1
                    count("pob_records", saved)

                # 2b. Service Companies
                service_companies = extracted.get("service_companies", [])
                if service_companies:
                    saved = 0
                    for sc in service_companies:
                        if not isinstance(sc, dict):
                            continue
                        item = dict(sc)
                        if not str(item.get("company_name", "")).strip():
                            continue
                        item["well_id"] = well_id
                        item["report_id"] = report_id
                        valid_keys = {c.name for c in ServiceCompany.__table__.columns}
                        filtered = {k: v for k, v in item.items() if k in valid_keys and k != "id"}
                        session.add(ServiceCompany(**filtered))
                        saved += 1
                    count("service_companies", saved)

                # 2c. Seven Days Lookahead
                lookahead = extracted.get("lookahead", [])
                if lookahead:
                    saved = 0
                    for idx, la in enumerate(lookahead):
                        if not isinstance(la, dict):
                            continue
                        if not str(la.get("activity", "")).strip():
                            continue
                        remarks = str(la.get("comments", "") or "")
                        hours = la.get("hours")
                        if hours not in (None, ""):
                            try:
                                number = float(hours)
                                hrs = f"[HRs: {number:.0f}] " if number == int(number) else f"[HRs: {number}] "
                            except (TypeError, ValueError, OverflowError):
                                # Non-numeric or non-finite hours (e.g. a range) are kept
                                # verbatim in remarks: never dropped, never turned into a number.
                                hrs = f"[HRs: {str(hours).strip()}] "
                            remarks = hrs + remarks if remarks else hrs.strip()

                        def _to_dt(val):
                            if isinstance(val, datetime):
                                return val
                            if isinstance(val, str):
                                for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
                                    try:
                                        return datetime.strptime(val, fmt)
                                    except ValueError:  # silent-ok: try the next accepted date format
                                        continue
                            return None

                        day_val = la.get("day") or la.get("date_start")
                        parsed_day = _to_dt(day_val)
                        plan_date = day_val if isinstance(day_val, date) and not isinstance(day_val, datetime) else (parsed_day.date() if parsed_day else imported_report_date)
                        session.add(SevenDaysLookahead(
                            well_id=well_id,
                            section_id=report_obj.section_id,
                            report_id=report_id,
                            plan_date=plan_date,
                            day_number=int(la.get("day_number") or (idx + 1)),
                            activity=str(la.get("activity", ""))[:500],
                            tools=str(la.get("tools", "") or "")[:200],
                            responsible=str(la.get("responsible", "") or "")[:200],
                            remarks=remarks,
                            status="Planned",
                            priority="Normal",
                            # No progress column exists in the source: unknown, not 0%.
                            progress_percentage=None,
                            # Planned dates are not evidence of actual execution.
                            # Original scheduled start/end remain in import audit.
                            actual_start=_to_dt(la.get("actual_start")),
                            actual_end=_to_dt(la.get("actual_end")),
                        ))
                        saved += 1
                    count("lookahead", saved)

                # 3. Casing
                casing = extracted.get("casing_report")
                casing_rows = extracted.get("casing_data") or []
                if casing and isinstance(casing, dict):
                    casing = dict(casing)
                    casing["well_id"] = well_id
                    casing["report_id"] = report_id
                    casing.setdefault("report_date", imported_report_date)
                    valid_keys = {c.name for c in CasingReport.__table__.columns}
                    filtered = {k: v for k, v in casing.items() if k in valid_keys and k != "id"}
                    # Check if exists for report_id
                    existing = session.query(CasingReport).filter(CasingReport.report_id == report_id).first()
                    if existing:
                        for k, v in filtered.items():
                            if k not in ("id",):
                                setattr(existing, k, v)
                        existing.updated_at = _now_utc()
                    else:
                        session.add(CasingReport(**filtered))
                    count("casing_report", 1)
                elif isinstance(casing_rows, list) and casing_rows:
                    # Row-oriented casing string table (size/weight/grade/
                    # thread/depth...) -> CasingReport.casing_json.
                    rows = [dict(r) for r in casing_rows if isinstance(r, dict) and str(r.get("size", "")).strip()]
                    if rows:
                        existing = session.query(CasingReport).filter(CasingReport.report_id == report_id).first()
                        casing_json = json.dumps(rows, ensure_ascii=False)
                        if existing:
                            if not existing.casing_json:
                                existing.casing_json = casing_json
                            existing.updated_at = _now_utc()
                        else:
                            session.add(CasingReport(
                                well_id=well_id, report_id=report_id,
                                report_date=imported_report_date,
                                casing_type=str(rows[0].get("grade", ""))[:50],
                                casing_json=casing_json,
                            ))
                        count("casing_data", len(rows))

                # 4. Cement
                cement = extracted.get("cement_report")
                cement_additives = extracted.get("cement_additives") or []
                if cement and isinstance(cement, dict):
                    cement = dict(cement)
                    cement["well_id"] = well_id
                    cement["report_id"] = report_id
                    cement.setdefault("report_date", imported_report_date)
                    valid_keys = {c.name for c in CementReport.__table__.columns}
                    filtered = {k: v for k, v in cement.items() if k in valid_keys and k != "id"}
                    existing = session.query(CementReport).filter(CementReport.report_id == report_id).first()
                    if existing:
                        for k, v in filtered.items():
                            setattr(existing, k, v)
                        existing.updated_at = _now_utc()
                    else:
                        session.add(CementReport(**filtered))
                    count("cement_report", 1)
                elif isinstance(cement_additives, list) and cement_additives:
                    # Cement additive inventory rows (material_type/used/
                    # received/on_hand/unit) -> CementReport.materials_json,
                    # rendered by the Cement tab materials table.
                    materials = []
                    for r in cement_additives:
                        if not isinstance(r, dict):
                            continue
                        mat = str(r.get("material_type", "")).strip()
                        if not mat:
                            continue
                        materials.append({
                            "material": mat,
                            "type": "Cement Additive",
                            "received": r.get("received"),
                            "consumed": r.get("used"),
                            "backload": None,
                            "inventory": r.get("on_hand"),
                            "unit": r.get("unit", "kg"),
                        })
                    if materials:
                        existing = session.query(CementReport).filter(CementReport.report_id == report_id).first()
                        materials_json = json.dumps(materials, ensure_ascii=False)
                        if existing:
                            if not existing.materials_json:
                                existing.materials_json = materials_json
                            existing.updated_at = _now_utc()
                        else:
                            session.add(CementReport(
                                well_id=well_id, report_id=report_id,
                                report_date=imported_report_date,
                                report_name="Imported Cement Additives",
                                materials_json=materials_json,
                            ))
                        count("cement_additives", len(materials))

                # 5. Bit
                bit = extracted.get("bit_report")
                if bit and isinstance(bit, dict):
                    bit = dict(bit)
                    bit["report_id"] = report_id
                    if "bit_records_json" not in bit:
                        bit["bit_records_json"] = json.dumps([dict(bit)], ensure_ascii=False)
                    elif isinstance(bit["bit_records_json"], (dict, list)):
                        bit["bit_records_json"] = json.dumps(bit["bit_records_json"], ensure_ascii=False)
                    existing = session.query(BitReport).filter(BitReport.report_id == report_id).first()
                    if existing:
                        existing.bit_records_json = bit["bit_records_json"]
                        existing.updated_at = _now_utc()
                    else:
                        valid_keys = {c.name for c in BitReport.__table__.columns}
                        filtered = {k: v for k, v in bit.items() if k in valid_keys and k != "id"}
                        filtered["well_id"] = well_id
                        filtered.setdefault("report_date", imported_report_date)
                        session.add(BitReport(**filtered))
                    count("bit_report", 1)

                # 6. BHA
                bha = extracted.get("bha_report")
                bha_components = extracted.get("bha_components") or []
                if bha and isinstance(bha, dict):
                    bha = dict(bha)
                    bha["report_id"] = report_id
                    existing = session.query(BHAReport).filter(BHAReport.report_id == report_id).first()
                    if existing:
                        require_editable_bha(existing.bha_data_json)
                        existing.bha_name = bha.get("bha_name", existing.bha_name)
                        existing.bha_data_json = bha.get("bha_data", existing.bha_data_json)
                        existing.updated_at = _now_utc()
                    else:
                        session.add(BHAReport(well_id=well_id, report_id=report_id, bha_name=bha.get("bha_name", "Imported BHA"), bha_data_json=bha.get("bha_data", {})))
                    count("bha_report", 1)
                elif bha_components:
                    # Row-oriented BHA table (component_name/od/length/...)
                    # -> BHAReport.bha_data_json, consumed by the BHA tab.
                    existing = session.query(BHAReport).filter(BHAReport.report_id == report_id).first()
                    from core.domain_records import bha_record
                    rows = [bha_record(r) for r in bha_components if isinstance(r, dict) and str(r.get("component_name") or r.get("Component Name") or "").strip()]
                    from core.domain_records import BHA_FIELDS, is_metadata_value
                    for source_row, mapped in zip(bha_components, rows):
                        if not mapped.get("Tool Type"):
                            review_issue(entity="bha", field="tool_type", source=_source_for_row(source_row), original=source_row.get("component_name"), message="BHA tool type requires catalogue review")
                        for target, aliases in BHA_FIELDS.items():
                            raw = next((source_row[k] for k in (target, *aliases) if source_row.get(k) is not None), None)
                            if raw is not None and mapped.get(target) is None:
                                review_issue(entity="bha", field=target, source=_source_for_row(source_row), original=raw,
                                             message="Metadata is not domain data" if is_metadata_value(raw) else "Invalid or unresolved BHA field")
                    if existing:
                        require_editable_bha(existing.bha_data_json)
                        existing.bha_name = existing.bha_name or "Imported BHA"
                        existing.bha_data_json = rows or existing.bha_data_json
                        existing.updated_at = _now_utc()
                    elif rows:
                        session.add(BHAReport(well_id=well_id, report_id=report_id,
                                              bha_name="Imported BHA", bha_data_json=rows))
                    count("bha_report", len(rows))

                # 6b. Downhole equipment (row-oriented table)
                downhole_rows = extracted.get("downhole_equipment") or []
                if isinstance(downhole_rows, list) and downhole_rows:
                    from core.domain_records import named_record, DOWNHOLE_FIELDS
                    rows = [named_record(r, DOWNHOLE_FIELDS) for r in downhole_rows if isinstance(r, dict) and str(r.get("equipment_name", "")).strip()]
                    if rows:
                        existing = session.query(DownholeEquipment).filter(DownholeEquipment.report_id == report_id).first()
                        if existing:
                            existing.equipment_data_json = rows
                            existing.updated_at = _now_utc()
                        else:
                            session.add(DownholeEquipment(well_id=well_id, report_id=report_id, equipment_data_json=rows))
                        count("downhole_equipment", len(rows))

                # 6c. Formation tops (row-oriented table)
                formation_rows = extracted.get("formation_data") or []
                if isinstance(formation_rows, list) and formation_rows:
                    from core.domain_records import named_record, FORMATION_FIELDS
                    rows = [named_record(r, FORMATION_FIELDS) for r in formation_rows if isinstance(r, dict) and str(r.get("name", "")).strip()]
                    if rows:
                        existing = session.query(FormationReport).filter(FormationReport.report_id == report_id).first()
                        if existing:
                            existing.formations_json = rows
                            existing.updated_at = _now_utc()
                        else:
                            session.add(FormationReport(well_id=well_id, report_id=report_id,
                                                        report_name="Imported Formations", formations_json=rows))
                        count("formation_data", len(rows))

                # Mud consumables and fuel/water inventory have distinct destinations.
                # Use the manual MudReport service in the caller's transaction.
                from core.domain_records import material_route, chemical_record
                chemicals, bulks = [], []
                for material in extracted.get("bulk_materials") or []:
                    route = material_route(material)
                    if route == "mud":
                        chemical, resolution = chemical_record(material)
                        chemicals.append(chemical)
                        if not resolution.accepted:
                            review_issue(entity="mud_chemical", field="type", source=_source_for_row(material),
                                         original=chemical["product"], message=resolution.reason)
                    elif route == "fuel_water":
                        bulks.append(material)
                    else:
                        review_issue(entity="bulk_materials", field="material_name", source=_source_for_row(material),
                                     original=material, message="Unsupported or ambiguous inventory destination; not routed to Fuel/Water")
                if chemicals:
                    self.save_mud_report({"well_id": well_id, "report_id": report_id,
                                          "report_date": imported_report_date,
                                          "chemicals_json": json.dumps(chemicals, ensure_ascii=False, default=str)}, session=session)
                    count("mud_chemicals", len(chemicals))

                # 7. Bulk Materials - only confirmed fuel/water materials

                if bulks:
                    saved = 0
                    for b in bulks:
                        if not isinstance(b, dict):
                            continue
                        b = dict(b)
                        if not str(b.get("material_name", "")).strip():
                            continue
                        b["well_id"] = well_id
                        b["report_id"] = report_id
                        b.setdefault("report_date", imported_report_date)
                        # Calculate current_stock with ledger formula if not provided
                        if b.get("on_hand") is not None:
                            b["current_stock"] = b["on_hand"]
                        if b.get("current_stock") is None and b.get("initial_stock") is not None:
                            init = float(b["initial_stock"])
                            recv = float(b.get("received", 0) or 0)
                            used = float(b.get("used", 0) or 0)
                            ret = float(b.get("returned", 0) or 0)
                            adj = float(b.get("adjusted", 0) or 0)
                            b["current_stock"] = init + recv + adj - used - ret
                        valid_keys = {c.name for c in BulkMaterials.__table__.columns}
                        filtered = {k: v for k, v in b.items() if k in valid_keys and k != "id"}
                        # Re-import of the same report must upsert, never
                        # duplicate, the material rows it owns.
                        existing_bulk = session.query(BulkMaterials).filter(
                            BulkMaterials.report_id == report_id,
                            BulkMaterials.material_name == b["material_name"],
                        ).first()
                        if existing_bulk:
                            for key, value in filtered.items():
                                if key not in ("id", "well_id", "report_id"):
                                    setattr(existing_bulk, key, value)
                            existing_bulk.updated_at = _now_utc()
                        else:
                            session.add(BulkMaterials(**filtered))
                        saved += 1
                    count("bulk_materials", saved)

                # 8. Fuel/Water
                fw = extracted.get("fuel_water")
                if fw and isinstance(fw, dict):
                    fw = dict(fw)
                    fw["well_id"] = well_id
                    fw["report_id"] = report_id
                    fw.setdefault("report_date", imported_report_date)
                    # Canonical keys (fw_*, dw_*, fuel_rig_*, fuel_camp_*)
                    # map onto the FuelWaterInventory columns; missing
                    # source values stay NULL — never invent 0.
                    canonical_map = {
                        "fw_on_hand": "water_stock", "fw_received": "water_received",
                        "fw_used": "water_consumed",
                        "dw_on_hand": "dw_stock", "dw_received": "dw_received",
                        "dw_used": "dw_consumed",
                        "fuel_rig_on_hand": "fuel_stock",
                        "fuel_rig_received": "fuel_received",
                        "fuel_rig_used": "fuel_consumed",
                        "fuel_camp_on_hand": "fuel_camp_stock",
                        "fuel_camp_received": "fuel_camp_received",
                        "fuel_camp_used": "fuel_camp_consumed",
                    }
                    for src_key, dst_key in canonical_map.items():
                        if src_key in fw and dst_key not in fw:
                            fw[dst_key] = fw[src_key]

                    def _fwf(key):
                        val = fw.get(key)
                        if val in (None, ""):
                            return None
                        try:
                            return float(val)
                        except (TypeError, ValueError):  # silent-ok: non-numeric stock is unknown (None), never 0
                            return None
                    fuel_stock = _fwf("fuel_stock")
                    fuel_recv = _fwf("fuel_received")
                    fuel_cons = _fwf("fuel_consumed")
                    water_stock = _fwf("water_stock")
                    water_recv = _fwf("water_received")
                    water_cons = _fwf("water_consumed")
                    if None not in (fuel_stock, fuel_recv, fuel_cons):
                        fw["fuel_remaining"] = fuel_stock + fuel_recv - fuel_cons
                        fw["days_remaining_fuel"] = (
                            fw["fuel_remaining"] / fuel_cons if fuel_cons > 0 else None
                        )
                    if None not in (water_stock, water_recv, water_cons):
                        fw["water_remaining"] = water_stock + water_recv - water_cons
                        fw["days_remaining_water"] = (
                            fw["water_remaining"] / water_cons if water_cons > 0 else None
                        )
                    valid_keys = {c.name for c in FuelWaterInventory.__table__.columns}
                    filtered = {k: v for k, v in fw.items() if k in valid_keys and k != "id"}
                    # SQLAlchemy Python defaults also fire for omitted source
                    # values. Explicit SQL NULL prevents fabricated quantities
                    # (and a guessed diesel identity) in imported inventories.
                    from sqlalchemy import null
                    for column in FuelWaterInventory.__table__.columns:
                        if column.nullable and column.default is not None and isinstance(column.type, (Float, Integer)) and not column.foreign_keys:
                            if filtered.get(column.name) is None:
                                filtered[column.name] = null()
                    if not fw.get("fuel_type"):
                        filtered["fuel_type"] = null()
                    existing = session.query(FuelWaterInventory).filter(FuelWaterInventory.report_id == report_id).first()
                    if existing:
                        for k, v in filtered.items():
                            setattr(existing, k, v)
                        existing.updated_at = _now_utc()
                    else:
                        session.add(FuelWaterInventory(**filtered))
                    count("fuel_water", 1)

                # 9. Safety & BOP
                safety = extracted.get("safety") or extracted.get("safety_report")
                if safety and isinstance(safety, dict):
                    safety = dict(safety)
                    safety["well_id"] = well_id
                    safety["report_id"] = report_id
                    safety.setdefault("report_date", imported_report_date)
                    safety.setdefault("report_type", "Daily")
                    # Unsupported calendars and unmapped fields remain audit
                    # metadata. Never contaminate safety observations with lineage.
                    date_source = {}
                    from core.domain_records import optional_date
                    for fld in ("last_fire_drill", "last_bop_drill", "last_h2s_drill", "last_bop_test"):
                        raw = safety.get(fld)
                        if raw in (None, ""):
                            continue
                        if fld == "last_bop_test":
                            safety.pop(fld, None)  # no matching SafetyReport column
                            date_source[fld] = raw
                            continue
                        try:
                            safety[fld] = optional_date(raw)
                        except ValueError:
                            date_source[fld] = raw
                            safety[fld] = None
                    if date_source:
                        session.add(AuditLog(action="import_source_metadata", entity_type="safety",
                                             entity_id=report_id, details=json.dumps(date_source, default=str)))
                    valid_keys = {c.name for c in SafetyReport.__table__.columns}
                    filtered = {k: v for k, v in safety.items() if k in valid_keys and k != "id"}
                    filtered = self.coerce_model_values(SafetyReport, filtered)
                    from sqlalchemy import null
                    for column in SafetyReport.__table__.columns:
                        if column.nullable and column.default is not None and isinstance(column.type, (Float, Integer)) and not column.foreign_keys:
                            if filtered.get(column.name) is None:
                                filtered[column.name] = null()
                    self.save_safety_report(filtered, session=session)
                    count("safety_report", 1)

                bops = extracted.get("bop_components", [])
                if bops:
                    saved = 0
                    for bp in bops:
                        if not isinstance(bp, dict):
                            continue
                        bp = dict(bp)
                        # Canonical records use short keys: name (not
                        # component_name), last_test (not last_test_date).
                        if not str(bp.get("component_name") or bp.get("name", "")).strip():
                            continue
                        if bp.get("name") and not bp.get("component_name"):
                            bp["component_name"] = bp["name"]
                        # Canonical 'type' -> model component_type
                        if bp.get("type") and not bp.get("component_type"):
                            bp["component_type"] = bp["type"]
                        # 'rams' placeholder -> None (no invented values)
                        if str(bp.get("rams", "")).strip() in ("-", "--", "n/a"):
                            bp["rams"] = None
                        # last_test: keep Gregorian dates (year 1990-2100);
                        # Jalali dates (e.g. 1403-07-30) and other tokens
                        # are preserved in remarks for provenance instead
                        # of being silently stored as a wrong calendar year.
                        lt = bp.get("last_test")
                        if lt not in (None, ""):
                            lt_s = str(lt).strip()
                            parsed_date = None
                            try:
                                parsed_date = datetime.strptime(
                                    lt_s, "%Y-%m-%d"
                                ).date()
                                if not (1990 <= parsed_date.year <= 2100):
                                    parsed_date = None
                            except (ValueError, TypeError):  # silent-ok: unparseable/non-Gregorian date -> None; the original is kept in remarks below
                                parsed_date = None
                            bp["last_test_date"] = parsed_date
                            if parsed_date is None:
                                bp["remarks"] = (
                                    f"{bp.get('remarks') or ''} "
                                    f"last_test original: {lt}"
                                ).strip()
                        if not str(bp.get("component_type") or "").strip():
                            continue
                        bp["well_id"] = well_id
                        bp["report_id"] = report_id
                        valid_keys = {c.name for c in BOPComponent.__table__.columns}
                        filtered = {k: v for k, v in bp.items() if k in valid_keys and k != "id"}
                        filtered = self.coerce_model_values(BOPComponent, filtered)
                        # working_pressure is NOT NULL: skip rows where the
                        # workbook had no numeric pressure (never invent 0).
                        try:
                            if filtered.get("working_pressure") is None:
                                continue
                            float(filtered["working_pressure"])
                        except (ValueError, TypeError):  # silent-ok: rows without a numeric pressure were already sent to review/validation above
                            continue
                        session.add(BOPComponent(**filtered))
                        saved += 1
                    count("bop_components", saved)

                wastes = extracted.get("waste_records", [])
                if wastes:
                    saved = 0
                    for w in wastes:
                        if not isinstance(w, dict):
                            continue
                        w = dict(w)
                        w["well_id"] = well_id
                        w["report_id"] = report_id
                        w.setdefault("record_date", imported_report_date)
                        if not w.get("waste_type") or w.get("volume") in (None, ""):
                            continue
                        valid_keys = {c.name for c in WasteRecord.__table__.columns}
                        filtered = {k: v for k, v in w.items() if k in valid_keys and k != "id"}
                        session.add(WasteRecord(**filtered))
                        saved += 1
                    count("waste_records", saved)

                # 10. Cost
                costs = extracted.get("cost_records", [])
                if costs:
                    saved = 0
                    for c in costs:
                        if not isinstance(c, dict):
                            continue
                        c = dict(c)
                        c["well_id"] = well_id
                        # Resolve the ``cost_category`` alias BEFORE filtering to
                        # the physical columns. Reading it from the post-filter
                        # dict never worked (``cost_category`` is not a column),
                        # so a source row that carried its category only under
                        # the alias was silently dropped together with its
                        # amounts. Resolve against the raw row instead. A row
                        # with neither ``category`` nor ``cost_category`` is
                        # already routed to review by the required-field loop
                        # above, so the bare ``continue`` never loses money.
                        if not c.get("category") and c.get("cost_category"):
                            c["category"] = c["cost_category"]
                        valid_keys = {cname.name for cname in CostRecord.__table__.columns}
                        filtered = {k: v for k, v in c.items() if k in valid_keys and k != "id"}
                        if not filtered.get("category"):
                            continue
                        session.add(CostRecord(**filtered))
                        saved += 1
                    count("cost_records", saved)

                # 11. Equipment
                equipment_logs = extracted.get("equipment_logs", [])
                if equipment_logs:
                    saved = 0
                    for elog in equipment_logs:
                        if not isinstance(elog, dict):
                            continue
                        item = dict(elog)
                        if not str(item.get("equipment_name", "")).strip():
                            continue
                        item["well_id"] = well_id
                        item["report_id"] = report_id
                        if item.get("hours_worked") not in (None, ""):
                            item["hours_worked"] = float(item["hours_worked"])
                        valid_keys = {c.name for c in EquipmentLog.__table__.columns}
                        filtered = {k: v for k, v in item.items() if k in valid_keys and k != "id"}
                        session.add(EquipmentLog(**filtered))
                        saved += 1
                    count("equipment_logs", saved)

                # 11b. Solid control equipment rows -> EquipmentLog
                solid_control = extracted.get("solid_control") or []
                if isinstance(solid_control, list) and solid_control:
                    saved = 0
                    for sc in solid_control:
                        if not isinstance(sc, dict):
                            continue
                        name = str(sc.get("equipment", "")).strip()
                        if not name or name.lower() in ("equipment", "name"):
                            continue
                        notes_parts = []
                        if str(sc.get("size_cones", "")).strip():
                            notes_parts.append(f"cones: {sc['size_cones']}")
                        if sc.get("cum_hrs") not in (None, ""):
                            notes_parts.append(f"cum hrs: {sc['cum_hrs']}")
                        hours = None
                        raw_hours = sc.get("daily_hrs")
                        if raw_hours not in (None, ""):
                            try:
                                candidate = float(raw_hours)
                            except (TypeError, ValueError):  # silent-ok: routed to review_issue just below; kept unknown
                                candidate = None
                            if candidate is not None and math.isfinite(candidate) and candidate >= 0:
                                hours = candidate
                            else:
                                review_issue(
                                    entity="solid_control", field="daily_hrs",
                                    source=_source_for_row(sc), original=raw_hours,
                                    message="daily hours must be a finite non-negative "
                                            "number; kept as unknown, never 0",
                                )
                        session.add(EquipmentLog(
                            well_id=well_id, report_id=report_id,
                            equipment_name=name,
                            equipment_type="Solid Control",
                            hours_worked=hours,
                            notes="; ".join(notes_parts) if notes_parts else None,
                        ))
                        saved += 1
                    count("solid_control", saved)

                # 11c. Material request from the report header block
                dr_mr = (extracted.get("daily_report") or {}).get("material_request_detail")
                if dr_mr and str(dr_mr).strip():
                    detail = str(dr_mr).strip()
                    # Skip pure section-header labels (e.g. 'Material
                    # Request') — keep only genuine requested items.
                    if detail.lower() != "material request":
                        from sqlalchemy import null
                        session.add(MaterialRequest(
                            well_id=well_id,
                            section_id=report_obj.section_id,
                            report_id=report_id,
                            request_date=imported_report_date,
                            requested_items=detail,
                            requested_quantity=null(), requested_unit=null(),
                            outstanding_quantity=null(), received_quantity=null(), backload_quantity=null(),
                        ))
                        count("material_requests", 1)

                # 12. Downhole
                downhole = extracted.get("downhole_equipment")
                if downhole and isinstance(downhole, dict):
                    existing = session.query(DownholeEquipment).filter(DownholeEquipment.report_id == report_id).first()
                    if existing:
                        existing.equipment_data_json = downhole.get("equipment_data_json", existing.equipment_data_json)
                        existing.updated_at = _now_utc()
                    else:
                        valid_keys = {c.name for c in DownholeEquipment.__table__.columns}
                        filtered = {k: v for k, v in downhole.items() if k in valid_keys and k != "id"}
                        filtered["well_id"] = well_id
                        filtered["report_id"] = report_id
                        session.add(DownholeEquipment(**filtered))
                    count("downhole_equipment", 1)

                session.flush()
                if results.get("validation_errors"):
                    session.rollback()
            results["status"] = determine_import_status(
                validation_error=bool(results.get("validation_errors")),
                review_required=bool(results.get("review")),
            )
            return results
        except PersistenceError:
            raise
        except Exception as exc:
            logger.error(f"Atomic import failed, rollback: {exc}", exc_info=True)
            results["failed"] += 1
            results["status"] = ImportStatus.PERSISTENCE_ERROR.value
            results["error"] = str(exc)
            issue = PersistenceIssue.from_exception(
                exc,
                stage="persistence.atomic_import",
                entity="import_report",
                operation="flush/commit",
            )
            results["diagnostics"].append(issue.to_dict())
            raise PersistenceError(issue, result=results) from exc

    def save_imported_multi_tab_data(self, well_id: int, report_id: int, extracted: dict) -> dict:
        """Persist imported sections through one atomic transaction only.

        This compatibility name is still used by older callers, but the old
        per-table rescue loop was unsafe: after an atomic failure it could
        leave a partially written import.  There is intentionally no legacy
        fallback here.
        """
        return self.save_imported_multi_tab_data_atomic(well_id, report_id, extracted)

    # ---------- Drilling Parameters ----------
    def save_drilling_parameters(self, data: dict, session: Optional[Session] = None):
        owns_session = session is None
        session = session or self.create_session()
        try:
            if data.get('report_id'):
                existing = session.query(DrillingParameters).filter(
                    DrillingParameters.report_id == data['report_id']
                ).first()
            elif data.get('well_id') and data.get('report_date'):
                existing = session.query(DrillingParameters).filter(
                    DrillingParameters.well_id == data['well_id'],
                    DrillingParameters.report_date == data['report_date'],
                ).first()
            else:
                existing = None
            columns = set(DrillingParameters.__table__.columns.keys())
            clean = self.coerce_model_values(
                DrillingParameters, {k: v for k, v in data.items() if k in columns}
            )
            if existing:
                for key, value in clean.items():
                    if hasattr(existing, key) and key not in ['id', 'well_id', 'report_date', 'report_id']:
                        setattr(existing, key, value)
                existing.updated_at = _now_utc()
                record_id = existing.id
            else:
                new_record = DrillingParameters(**clean)
                session.add(new_record)
                session.flush()
                record_id = new_record.id
            if owns_session:
                session.commit()
            return record_id
        except Exception as e:
            if owns_session:
                session.rollback()
                logger.error(f"Error saving drilling parameters: {e}")
                return None
            raise
        finally:
            if owns_session:
                session.close()

    def get_drilling_parameters(
        self,
        well_id: int = None,
        report_id: int = None,
        report_date=None
    ) -> Optional[Dict[str, Any]]:
        session = self.create_session()
        try:
            query = session.query(DrillingParameters)
            if report_id:
                query = query.filter(
                    DrillingParameters.report_id == report_id
                )
            elif well_id:
                query = query.filter(
                    DrillingParameters.well_id == well_id
                )
                if report_date:
                    query = query.filter(
                        DrillingParameters.report_date == report_date
                    )
            params = query.order_by(
                DrillingParameters.report_date.desc()
            ).first()

            if params:
                result = {}
                for column in DrillingParameters.__table__.columns:
                    result[column.name] = getattr(params, column.name)
                return result
            return None
        except Exception as e:
            logger.error(f"Error getting drilling parameters: {e}")
            return None
        finally:
            session.close()

    # ---------- Mud Report ----------
    def save_mud_report(self, data: dict, session: Optional[Session] = None):
        owns_session = session is None
        session = session or self.create_session()
        try:
            if data.get('report_id'):
                existing = session.query(MudReport).filter(MudReport.report_id == data['report_id']).first()
            elif data.get('well_id') and data.get('report_date'):
                existing = session.query(MudReport).filter(
                    MudReport.well_id == data['well_id'], MudReport.report_date == data['report_date']
                ).first()
            else:
                existing = None
            if existing:
                for key, value in data.items():
                    if hasattr(existing, key) and key not in ['id', 'well_id', 'report_date', 'report_id']:
                        setattr(existing, key, value)
                existing.updated_at = _now_utc()
                record_id = existing.id
            else:
                columns = set(MudReport.__table__.columns.keys())
                new_record = MudReport(**{k: v for k, v in data.items() if k in columns})
                session.add(new_record)
                session.flush()
                record_id = new_record.id
            if owns_session:
                session.commit()
            return record_id
        except Exception as e:
            if owns_session:
                session.rollback()
                logger.error(f"Error saving mud report: {e}")
                return None
            raise
        finally:
            if owns_session:
                session.close()

    def get_mud_report(self, well_id: int = None, report_id: int = None, report_date=None):
        session = self.create_session()
        try:
            query = session.query(MudReport)
            if report_id:
                query = query.filter(MudReport.report_id == report_id)
            elif well_id:
                query = query.filter(MudReport.well_id == well_id)
                if report_date:
                    query = query.filter(MudReport.report_date == report_date)
            report = query.order_by(MudReport.report_date.desc()).first()
            if report:
                return {
                    "id": report.id,
                    "well_id": report.well_id,
                    "report_id": report.report_id,
                    "report_date": report.report_date,
                    "mud_type": report.mud_type,
                    "sample_time": report.sample_time,
                    "mw": report.mw,
                    "pv": report.pv,
                    "yp": report.yp,
                    "funnel_vis": report.funnel_vis,
                    "gel_10s": report.gel_10s,
                    "gel_10m": report.gel_10m,
                    "fl": report.fl,
                    "cake_thickness": report.cake_thickness,
                    "ph": report.ph,
                    "temperature": report.temperature,
                    "solid_percent": report.solid_percent,
                    "oil_percent": report.oil_percent,
                    "water_percent": report.water_percent,
                    "chloride": report.chloride,
                    "calcium": report.calcium,
                    "kcl": report.kcl,
                    "mbt": report.mbt,
                    "pf_mf": report.pf_mf,
                    "total_hardness": report.total_hardness,
                    "flowline_temp": report.flowline_temp,
                    "pit_volumes_json": report.pit_volumes_json,
                    "volume_hole": report.volume_hole,
                    "total_circulated": report.total_circulated,
                    "loss_downhole": report.loss_downhole,
                    "loss_surface": report.loss_surface,
                    "chemicals_json": report.chemicals_json,
                    "summary": report.summary,
                    "created_at": report.created_at,
                    "updated_at": report.updated_at,
                }
            return None
        except Exception as e:
            logger.error(f"Error getting mud report: {e}")
            return None
        finally:
            session.close()

    # ---------- Cement Report ----------
    def save_cement_report(self, data: dict):
        session = self.create_session()
        try:
            existing = None
            if data.get('section_id') and data.get('well_id'):
                existing = session.query(CementReport).filter(
                    CementReport.well_id == data['well_id'],
                    CementReport.section_id == data['section_id']
                ).first()
            elif data.get('report_id'):
                existing = session.query(CementReport).filter(
                    CementReport.report_id == data['report_id']
                ).first()

            if existing:
                for key, value in data.items():
                    if hasattr(existing, key) and key not in ['id']:
                        setattr(existing, key, value)
                existing.updated_at = _now_utc()
                record_id = existing.id
            else:
                valid_keys = {c.name for c in CementReport.__table__.columns}
                filtered = {k: v for k, v in data.items() if k in valid_keys}
                new_record = CementReport(**filtered)
                session.add(new_record)
                session.flush()
                record_id = new_record.id

            session.commit()
            return record_id
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving cement report: {e}")
            return None
        finally:
            session.close()

    def get_cement_report(self, well_id=None, section_id=None,
                           report_id=None, report_date=None):
        session = self.create_session()
        try:
            query = session.query(CementReport)
            if section_id:
                query = query.filter(
                    CementReport.section_id == section_id
                )
            elif report_id:
                query = query.filter(
                    CementReport.report_id == report_id
                )
            elif well_id:
                query = query.filter(
                    CementReport.well_id == well_id
                )
            report = query.order_by(
                CementReport.report_date.desc()
            ).first()
            if report:
                result = {}
                for col in CementReport.__table__.columns:
                    result[col.name] = getattr(report, col.name)
                return result
            return None
        except Exception as e:
            logger.error(f"Error getting cement report: {e}")
            return None
        finally:
            session.close()
    # ---------- Casing Report ----------
    def save_casing_report(self, data: dict):
        session = self.create_session()
        try:
            existing = None
            if data.get('section_id') and data.get('well_id'):
                existing = session.query(CasingReport).filter(
                    CasingReport.well_id == data['well_id'],
                    CasingReport.section_id == data['section_id']
                ).first()
            elif data.get('report_id'):
                existing = session.query(CasingReport).filter(
                    CasingReport.report_id == data['report_id']
                ).first()

            if existing:
                for key, value in data.items():
                    if hasattr(existing, key) and key not in ['id']:
                        setattr(existing, key, value)
                existing.updated_at = _now_utc()
                record_id = existing.id
            else:
                valid_keys = {c.name for c in CasingReport.__table__.columns}
                filtered = {k: v for k, v in data.items() if k in valid_keys}
                new_record = CasingReport(**filtered)
                session.add(new_record)
                session.flush()
                record_id = new_record.id

            session.commit()
            return record_id
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving casing report: {e}")
            return None
        finally:
            session.close()

    def get_casing_report(self, well_id=None, section_id=None,
                           report_id=None, report_date=None):
        session = self.create_session()
        try:
            query = session.query(CasingReport)
            if section_id:
                query = query.filter(
                    CasingReport.section_id == section_id
                )
            elif report_id:
                query = query.filter(
                    CasingReport.report_id == report_id
                )
            elif well_id:
                query = query.filter(
                    CasingReport.well_id == well_id
                )
            report = query.order_by(
                CasingReport.report_date.desc()
            ).first()
            if report:
                result = {}
                for col in CasingReport.__table__.columns:
                    result[col.name] = getattr(report, col.name)
                return result
            return None
        except Exception as e:
            logger.error(f"Error getting casing report: {e}")
            return None
        finally:
            session.close()
    # ---------- Wellbore Schematic ----------
    def save_wellbore_schematic(self, data: dict):
        session = self.create_session()
        try:
            if data.get('report_id'):
                existing = session.query(WellboreSchematic).filter(
                    WellboreSchematic.report_id == data['report_id']
                ).first()
            elif data.get('well_id') and data.get('report_date'):
                existing = session.query(WellboreSchematic).filter(
                    WellboreSchematic.well_id == data['well_id'],
                    WellboreSchematic.report_date == data['report_date'],
                ).first()
            else:
                existing = None

            if existing:
                for key, value in data.items():
                    if hasattr(existing, key) and key not in ['id', 'well_id', 'report_date', 'report_id']:
                        setattr(existing, key, value)
                existing.updated_at = _now_utc()
                record_id = existing.id
            else:
                new_schematic = WellboreSchematic(**data)
                session.add(new_schematic)
                session.flush()
                record_id = new_schematic.id

            session.commit()
            return record_id
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving wellbore schematic: {e}")
            return None
        finally:
            session.close()

    def get_wellbore_schematic(self, well_id: int = None, report_id: int = None, report_date=None):
        session = self.create_session()
        try:
            query = session.query(WellboreSchematic)
            if report_id:
                query = query.filter(WellboreSchematic.report_id == report_id)
            elif well_id:
                query = query.filter(WellboreSchematic.well_id == well_id)
                if report_date:
                    query = query.filter(WellboreSchematic.report_date == report_date)
            schematic = query.order_by(WellboreSchematic.report_date.desc()).first()
            if schematic:
                return {
                    "id": schematic.id,
                    "well_id": schematic.well_id,
                    "report_id": schematic.report_id,
                    "report_date": schematic.report_date,
                    "schematic_name": schematic.schematic_name,
                    "image_data": schematic.image_data,
                    "layers_json": schematic.layers_json,
                    "elements_json": schematic.elements_json,
                }
            return None
        except Exception as e:
            logger.error(f"Error getting wellbore schematic: {e}")
            return None
        finally:
            session.close()


    # ========== Bit Report ==========
    def save_bit_report(self, well_id: int, report_data: dict):
        session = self.create_session()
        try:
            # A bit snapshot must belong to the same well as its report — the
            # same guard already applied to BHA / Downhole / Formation saves.
            self._require_report_well(session, well_id, report_data.get('report_id'))
            existing = None
            if report_data.get('report_id'):
                existing = session.query(BitReport).filter(
                    BitReport.report_id == report_data['report_id']
                ).first()
            elif report_data.get('id'):
                existing = session.query(BitReport).filter(
                    BitReport.id == report_data['id']
                ).first()
            
            bit_records = report_data.get('bit_records_json')
            if isinstance(bit_records, (dict, list)):
                bit_records_json = json.dumps(bit_records, indent=2, default=str)
            elif isinstance(bit_records, str):
                bit_records_json = bit_records
            else:
                bit_records_json = "[]"
            
            logger.debug(f"Saving bit report JSON length: {len(bit_records_json)}")
            
            if existing:
                existing.report_date = report_data.get('report_date', existing.report_date)
                existing.report_name = report_data.get('report_name', existing.report_name)
                existing.bit_records_json = bit_records_json
                existing.updated_at = _now_utc()
                record_id = existing.id
            else:
                report_date = report_data.get("report_date")
                if report_date is None:
                    logger.error("report_date is required for a new BitReport")
                    return None
                new_report = BitReport(
                    well_id=well_id,
                    report_id=report_data.get('report_id'),
                    report_date=report_date,
                    report_name=report_data.get('report_name', f"Bit_Report_{datetime.now().strftime('%Y%m%d_%H%M%S')}"),
                    bit_records_json=bit_records_json,
                    created_at=_now_utc()
                )
                session.add(new_report)
                session.flush()
                record_id = new_report.id
            
            session.commit()
            logger.debug(f"Bit report saved with ID: {record_id}")
            return record_id
        except (OwnershipIntegrityError, ValueError):
            # Contradictory ownership is a caller error, never silently swallowed.
            session.rollback()
            raise
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving bit report: {e}")
            return None
        finally:
            session.close()
    # ========== BHA Report ==========
    @staticmethod
    def _require_report_well(session, well_id, report_id):
        """FK existence alone does not enforce the report/well pair."""
        if report_id is not None:
            report = session.get(DailyReport, report_id)
            if report is None or report.well_id != well_id:
                raise ValueError("Report does not belong to the selected well")

    def save_bha_report(self, well_id: int, bha_data: dict):
        from core.domain_records import bha_records
        bha_data = dict(bha_data)
        if "bha_data_json" in bha_data and "bha_data" not in bha_data:
            bha_data["bha_data"] = bha_data["bha_data_json"]
        if "bha_data" in bha_data:
            bha_data["bha_data"] = bha_records(bha_data["bha_data"])
        session = self.create_session()
        try:
            self._require_report_well(session, well_id, bha_data.get("report_id"))
            if bha_data.get('report_id'):
                existing = session.query(BHAReport).filter(
                    BHAReport.report_id == bha_data['report_id']
                ).first()
            elif well_id and bha_data.get('bha_name'):
                existing = session.query(BHAReport).filter(
                    BHAReport.well_id == well_id,
                    BHAReport.bha_name == bha_data.get('bha_name'),
                ).first()
            else:
                existing = None

            if existing:
                require_editable_bha(existing.bha_data_json)
                existing.bha_name = bha_data.get('bha_name', existing.bha_name)
                existing.bha_data_json = bha_data.get('bha_data', existing.bha_data_json)
                existing.updated_at = _now_utc()
                record_id = existing.id
            else:
                report = BHAReport(
                    well_id=well_id,
                    report_id=bha_data.get('report_id'),
                    bha_name=bha_data.get('bha_name', 'Unnamed BHA'),
                    bha_data_json=bha_data.get('bha_data', {}),
                    created_at=_now_utc()
                )
                session.add(report)
                session.flush()
                record_id = report.id
            session.commit()
            return record_id
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving BHA report: {e}")
            raise
        finally:
            session.close()

    def get_bha_report(self, well_id: int, report_id: int = None):
        session = self.create_session()
        try:
            query = session.query(BHAReport).filter(
                BHAReport.well_id == well_id
            )
            if report_id:
                query = query.filter(BHAReport.report_id == report_id)
            bha = query.order_by(BHAReport.updated_at.desc()).first()
            if bha:
                return {
                    "id": bha.id,
                    "well_id": bha.well_id,
                    "report_id": bha.report_id,
                    "bha_name": bha.bha_name,
                    "bha_configs": bha.bha_data_json,
                    "created_at": bha.created_at,
                    "updated_at": bha.updated_at
                }
            return None
        except Exception as e:
            logger.error(f"Error getting BHA report: {e}")
            raise
        finally:
            session.close()
            
    # ========== Downhole Equipment ==========
    def save_downhole_equipment(self, well_id: int, equipment_data: dict):
        from core.domain_records import named_record, collection_value, DOWNHOLE_FIELDS
        equipment_data = dict(equipment_data)
        if "equipment_data_json" in equipment_data:
            equipment_data["equipment_data_json"] = [named_record(row, DOWNHOLE_FIELDS) for row in collection_value(equipment_data["equipment_data_json"], "equipment_data_json")]
        session = self.create_session()
        try:
            self._require_report_well(session, well_id, equipment_data.get("report_id"))
            if equipment_data.get('report_id'):
                existing = session.query(DownholeEquipment).filter(
                    DownholeEquipment.report_id == equipment_data['report_id']
                ).first()
            elif well_id:
                existing = session.query(DownholeEquipment).filter(
                    DownholeEquipment.well_id == well_id
                ).first()
            else:
                existing = None

            if existing:
                existing.equipment_data_json = equipment_data.get('equipment_data_json', existing.equipment_data_json)
                existing.updated_at = _now_utc()
                record_id = existing.id
            else:
                equip = DownholeEquipment(
                    well_id=well_id,
                    report_id=equipment_data.get('report_id'),
                    equipment_data_json=equipment_data.get('equipment_data_json', []),
                    created_at=_now_utc()
                )
                session.add(equip)
                session.flush()
                record_id = equip.id
            session.commit()
            return record_id
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving downhole equipment: {e}")
            raise
        finally:
            session.close()

    def get_downhole_equipment(self, well_id: int, report_id: int = None):
        session = self.create_session()
        try:
            query = session.query(DownholeEquipment).filter(
                DownholeEquipment.well_id == well_id
            )
            if report_id:
                query = query.filter(
                    DownholeEquipment.report_id == report_id
                )
            equip = query.order_by(
                DownholeEquipment.updated_at.desc()
            ).first()
            if equip:
                return {
                    "id": equip.id,
                    "well_id": equip.well_id,
                    "report_id": equip.report_id,
                    "equipment_data": equip.equipment_data_json,
                    "created_at": equip.created_at,
                    "updated_at": equip.updated_at
                }
            return None
        except Exception as e:
            logger.error(f"Error getting downhole equipment: {e}")
            raise
        finally:
            session.close()

 
    # ========== Formation Report ==========
    def save_formation_report(self, well_id: int, formation_data: dict):
        from core.domain_records import named_record, collection_value, FORMATION_FIELDS
        formation_data = dict(formation_data)
        if "formations" in formation_data:
            formation_data["formations"] = [named_record(row, FORMATION_FIELDS) for row in collection_value(formation_data["formations"], "formations")]
        session = self.create_session()
        try:
            self._require_report_well(session, well_id, formation_data.get("report_id"))
            if formation_data.get('report_id'):
                existing = session.query(FormationReport).filter(
                    FormationReport.report_id == formation_data['report_id']
                ).first()
            elif well_id and formation_data.get('report_name'):
                existing = session.query(FormationReport).filter(
                    FormationReport.well_id == well_id,
                    FormationReport.report_name == formation_data['report_name'],
                ).first()
            else:
                existing = None

            if existing:
                existing.report_name = formation_data.get('report_name', existing.report_name)
                existing.formations_json = formation_data.get('formations', existing.formations_json)
                existing.updated_at = _now_utc()
                record_id = existing.id
            else:
                report = FormationReport(
                    well_id=well_id,
                    report_id=formation_data.get('report_id'),
                    report_name=formation_data.get('report_name', f"Formation_Report_{datetime.now().strftime('%Y%m%d_%H%M%S')}"),
                    formations_json=formation_data.get('formations', []),
                    created_at=_now_utc()
                )
                session.add(report)
                session.flush()
                record_id = report.id
            session.commit()
            return record_id
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving formation report: {e}")
            raise
        finally:
            session.close()

    def get_formation_report(self, well_id: int, report_id: int = None):
        session = self.create_session()
        try:
            query = session.query(FormationReport).filter(FormationReport.well_id == well_id)
            if report_id is not None:
                query = query.filter(FormationReport.report_id == report_id)
            report = query.order_by(FormationReport.updated_at.desc()).first()
            if report:
                return {
                    "id": report.id,
                    "well_id": report.well_id,
                    "report_name": report.report_name,
                    "formations": report.formations_json or [],
                    "created_at": report.created_at,
                    "updated_at": report.updated_at,
                }
            return None
        except Exception as e:
            logger.error(f"Error getting formation report: {e}")
            raise
        finally:
            session.close()
        
    # ========== Trip Sheet ==========
    def save_trip_sheet_entries(self, entries: list):
        session = self.create_session()
        try:
            for entry_data in entries:
                # اصلاح: استفاده از dict access به جای object access
                report_id = entry_data.get('report_id') if isinstance(entry_data, dict) else getattr(entry_data, 'report_id', None)
                well_id = entry_data.get('well_id') if isinstance(entry_data, dict) else getattr(entry_data, 'well_id', None)
                time_val = entry_data.get('time') if isinstance(entry_data, dict) else getattr(entry_data, 'time', None)
                activity = entry_data.get('activity') if isinstance(entry_data, dict) else getattr(entry_data, 'activity', '')

                if isinstance(time_val, str):
                    from datetime import datetime
                    time_val = datetime.strptime(time_val, "%H:%M").time()

                depth = entry_data.get('depth') if isinstance(entry_data, dict) else getattr(entry_data, 'depth', None)
                cum_trip = entry_data.get('cum_trip') if isinstance(entry_data, dict) else getattr(entry_data, 'cum_trip', None)
                duration = entry_data.get('duration') if isinstance(entry_data, dict) else getattr(entry_data, 'duration', None)
                remarks = entry_data.get('remarks', '') if isinstance(entry_data, dict) else getattr(entry_data, 'remarks', '')
                supervisor = entry_data.get('supervisor', '') if isinstance(entry_data, dict) else getattr(entry_data, 'supervisor', '')
                verified = entry_data.get('verified', False) if isinstance(entry_data, dict) else getattr(entry_data, 'verified', False)
                section_id = entry_data.get('section_id') if isinstance(entry_data, dict) else getattr(entry_data, 'section_id', None)
                created_by = entry_data.get('created_by') if isinstance(entry_data, dict) else getattr(entry_data, 'created_by', None)

                new_entry = TripSheetEntry(
                    well_id=well_id,
                    section_id=section_id,
                    report_id=report_id,
                    time=time_val,
                    activity=activity,
                    depth=depth,
                    cum_trip=cum_trip,
                    duration=duration,
                    remarks=remarks,
                    supervisor=supervisor,
                    verified=verified,
                    created_by=created_by
                )
                session.add(new_entry)
            session.commit()
            return True
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving trip sheet entries: {e}")
            return False
        finally:
            session.close()


    def load_trip_sheet_entries(self, well_id: int = None, section_id: int = None, report_id: int = None):
        session = self.create_session()
        try:
            query = session.query(TripSheetEntry)
            if report_id:
                query = query.filter(TripSheetEntry.report_id == report_id)
            elif well_id:
                query = query.filter(TripSheetEntry.well_id == well_id)
            if section_id:
                query = query.filter(TripSheetEntry.section_id == section_id)
            entries = query.order_by(TripSheetEntry.time).all()
            return [
                {
                    'id': e.id,
                    'well_id': e.well_id,
                    'section_id': e.section_id,
                    'report_id': e.report_id,
                    'time': e.time.strftime("%H:%M") if e.time else "",
                    'activity': e.activity,
                    'depth': e.depth,
                    'cum_trip': e.cum_trip,
                    'duration': e.duration,
                    'remarks': e.remarks,
                    'supervisor': e.supervisor,
                    'verified': e.verified,
                    'created_at': e.created_at,
                    'updated_at': e.updated_at
                }
                for e in entries
            ]
        except Exception as e:
            logger.error(f"Error loading trip sheet entries: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    # ========== Survey Points ==========
    def save_survey_records(self, points: list, session: Optional[Session] = None, *, replace_scope=None):
        """Shared Add/Edit/Delete-snapshot persistence with stable row identity.

        replace_scope=(well_id, report_id) explicitly declares a complete UI
        snapshot. Missing rows are deleted ONLY when that snapshot is valid.
        An invalid row never turns into a deletion; accepted edits still save.
        """
        from core.survey_records import prepare_surveys, DERIVED_FIELDS
        from core.domain_records import collection_value
        points = collection_value(points, "surveys")
        groups = {}
        for row in points:
            context = (row.get("well_id"), row.get("report_id"))
            if replace_scope is not None and context != tuple(replace_scope):
                raise ValueError("Survey snapshot contains a different well/report context")
            groups.setdefault(context, []).append(row)
        records, reviews, rejected = [], [], 0
        for rows in groups.values():
            accepted, issues, bad = prepare_surveys(rows)
            records.extend(accepted)
            reviews.extend(issues)
            rejected += bad
        contexts = set(groups)
        if replace_scope is not None:
            contexts.add(tuple(replace_scope))
        calculated = 0
        with (self.session_scope() if session is None else nullcontext(session)) as active:
            for well_id, report_id in contexts:
                if not well_id or active.get(Well, well_id) is None:
                    raise ValueError("Survey requires an existing well")
                if report_id:
                    report = active.get(DailyReport, report_id)
                    if report is None or report.well_id != well_id:
                        raise ValueError("Survey report does not belong to the selected well")
            retained = set()
            used_ids = set()
            for row in records:
                well_id, report_id = row.get("well_id"), row.get("report_id")
                row_id = row.get("id")
                if row_id is not None:
                    if row_id in used_ids:
                        raise ValueError("Duplicate survey record ID in edit batch")
                    used_ids.add(row_id)
                    existing = active.get(SurveyPoint, row_id)
                    if existing is None or (existing.well_id, existing.report_id) != (well_id, report_id):
                        raise ValueError("Survey ID does not belong to this well/report")
                    collision = active.query(SurveyPoint).filter_by(well_id=well_id, report_id=report_id, md=row["md"]).first()
                    if collision is not None and collision.id != row_id:
                        raise ValueError("Edited measured depth collides with another station")
                else:
                    existing = active.query(SurveyPoint).filter_by(well_id=well_id, report_id=report_id, md=row["md"]).first()
                if existing is None:
                    existing = SurveyPoint(well_id=well_id, report_id=report_id)
                    active.add(existing)
                for key in ("md", "inc", "azi", *DERIVED_FIELDS):
                    setattr(existing, key, row.get(key))
                for key in ("tool", "remarks", "section_id", "calculation_id", "measured_at"):
                    if key in row:
                        setattr(existing, key, row[key])
                active.flush()
                retained.add(existing.id)
            if replace_scope is not None and not rejected:
                query = active.query(SurveyPoint).filter_by(well_id=replace_scope[0], report_id=replace_scope[1])
                if retained:
                    query = query.filter(~SurveyPoint.id.in_(retained))
                query.delete(synchronize_session=False)
            active.flush()
            for well_id, report_id in contexts:
                stations = active.query(SurveyPoint).filter_by(well_id=well_id, report_id=report_id).order_by(SurveyPoint.md).all()
                derived, _, _ = prepare_surveys([{k: getattr(p, k) for k in ("md", "inc", "azi")} for p in stations])
                by_md = {p["md"]: p for p in derived}
                for station in stations:
                    for key in DERIVED_FIELDS:
                        setattr(station, key, by_md[station.md][key])
                    calculated += station.tvd is not None
            audit_report_id = next(iter(contexts))[1] if len(contexts) == 1 else None
            active.add(AuditLog(action="survey_edit", entity_type="daily_report" if audit_report_id else "survey_batch", entity_id=audit_report_id, details=json.dumps({
                "source": points, "replace_scope": replace_scope, "review_items": reviews,
            }, default=str)))
            active.flush()
        return {"accepted": len(records), "rejected": rejected, "review_items": reviews,
                "calculated": calculated, "status": "INVALID_SOURCE" if rejected else "REVIEW_REQUIRED" if reviews else "SUCCESS"}

    def save_survey_points(self, points: list):
        """Compatibility boolean API; manual and import use save_survey_records."""
        result = self.save_survey_records(points)
        return result["rejected"] == 0

    def load_survey_points(self, well_id: int = None, calculation_id: int = None, report_id: int = None):
        session = self.create_session()
        try:
            query = session.query(SurveyPoint)
            if report_id:
                query = query.filter(SurveyPoint.report_id == report_id)
            elif well_id:
                query = query.filter(SurveyPoint.well_id == well_id)
            if calculation_id:
                query = query.filter(SurveyPoint.calculation_id == calculation_id)
            points = query.order_by(SurveyPoint.md).all()
            return [
                {
                    'id': p.id,
                    'well_id': p.well_id,
                    'section_id': p.section_id,
                    'calculation_id': p.calculation_id,
                    'report_id': p.report_id,
                    'md': p.md,
                    'inc': p.inc,
                    'azi': p.azi,
                    'tvd': p.tvd,
                    'north': p.north,
                    'east': p.east,
                    'vs': p.vs,
                    'hd': p.hd,
                    'dls': p.dls,
                    'tool': p.tool,
                    'remarks': p.remarks,
                    'measured_at': p.measured_at,
                    'created_at': p.created_at,
                    'updated_at': p.updated_at
                }
                for p in points
            ]
        except Exception as e:
            logger.error(f"Error loading survey points: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    # ========== Trajectory Calculation ==========
    def save_trajectory_calculation(self, calculation_data: dict):
        """Insert a NEW trajectory calculation (M108 / D27: never updates an earlier record in place).

        ``method_version`` is stored only when the caller supplies one; nothing is assumed.
        """
        session = self.create_session()
        try:
            calc = TrajectoryCalculation(
                well_id=calculation_data['well_id'],
                section_id=calculation_data.get('section_id'),
                report_id=calculation_data.get('report_id'),
                method=calculation_data.get('method', 'Minimum Curvature'),
                method_version=calculation_data.get('method_version'),
                calculation_date=calculation_data.get('calculation_date', date.today()),
                parameters_json=calculation_data.get('parameters', {}),
                results_json=calculation_data.get('results', {}),
                target_north=calculation_data.get('target_north'),
                target_east=calculation_data.get('target_east'),
                target_tvd=calculation_data.get('target_tvd'),
                total_hd=calculation_data.get('total_hd'),
                total_tvd=calculation_data.get('total_tvd'),
                total_md=calculation_data.get('total_md'),
                description=calculation_data.get('description', ''),
                calculated_by=calculation_data.get('calculated_by')
            )
            session.add(calc)
            session.flush()
            record_id = calc.id

            # Save associated survey points
            survey_points = calculation_data.get('survey_points', [])
            for point in survey_points:
                new_point = SurveyPoint(
                    well_id=calc.well_id,
                    section_id=calc.section_id,
                    calculation_id=record_id,
                    report_id=calculation_data.get('report_id'),
                    md=point['md'],
                    inc=point['inc'],
                    azi=point['azi'],
                    tvd=point.get('tvd'),
                    north=point.get('north'),
                    east=point.get('east'),
                    vs=point.get('vs'),
                    hd=point.get('hd'),
                    dls=point.get('dls'),
                    tool=point.get('tool', 'MWD'),
                    remarks=point.get('remarks')
                )
                session.add(new_point)

            session.commit()
            return record_id
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving trajectory calculation: {e}")
            return None
        finally:
            session.close()

    def load_trajectory_calculations(self, well_id: int = None, report_id: int = None):
        session = self.create_session()
        try:
            query = session.query(TrajectoryCalculation)
            if report_id:
                query = query.filter(TrajectoryCalculation.report_id == report_id)
            elif well_id:
                query = query.filter(TrajectoryCalculation.well_id == well_id)
            calcs = query.order_by(TrajectoryCalculation.calculation_date.desc()).all()
            return [
                {
                    'id': c.id,
                    'well_id': c.well_id,
                    'section_id': c.section_id,
                    'report_id': c.report_id,
                    'method': c.method,
                    'calculation_date': c.calculation_date,
                    'parameters': c.parameters_json or {},
                    'results': c.results_json or {},
                    'target_north': c.target_north,
                    'target_east': c.target_east,
                    'target_tvd': c.target_tvd,
                    'total_hd': c.total_hd,
                    'total_tvd': c.total_tvd,
                    'total_md': c.total_md,
                    'description': c.description,
                    'calculated_by': c.calculated_by,
                    'created_at': c.created_at,
                    'updated_at': c.updated_at,
                    'survey_points': self.load_survey_points(calculation_id=c.id, report_id=report_id)
                }
                for c in calcs
            ]
        except Exception as e:
            logger.error(f"Error loading trajectory calculations: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    # ========== Trajectory Plot ==========
    def save_trajectory_plot(self, plot_data: dict):
        session = self.create_session()
        try:
            plot = TrajectoryPlot(
                calculation_id=plot_data.get('calculation_id'),
                report_id=plot_data.get('report_id'),
                plot_type=plot_data.get('plot_type'),
                title=plot_data.get('title', 'Trajectory Plot'),
                plot_data_json=plot_data.get('plot_data', {}),
                image_data=plot_data.get('image_data'),
                image_format=plot_data.get('image_format', 'png'),
                created_by=plot_data.get('created_by')
            )
            session.add(plot)
            session.commit()
            return plot.id
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving trajectory plot: {e}")
            return None
        finally:
            session.close()

    def load_trajectory_plots(self, calculation_id: int = None, report_id: int = None):
        session = self.create_session()
        try:
            query = session.query(TrajectoryPlot)
            if report_id:
                query = query.filter(TrajectoryPlot.report_id == report_id)
            elif calculation_id:
                query = query.filter(TrajectoryPlot.calculation_id == calculation_id)
            plots = query.order_by(TrajectoryPlot.created_at.desc()).all()
            return [
                {
                    'id': p.id,
                    'calculation_id': p.calculation_id,
                    'report_id': p.report_id,
                    'plot_type': p.plot_type,
                    'title': p.title,
                    'plot_data': p.plot_data_json or {},
                    'image_data': p.image_data,
                    'image_format': p.image_format,
                    'created_at': p.created_at
                }
                for p in plots
            ]
        except Exception as e:
            logger.error(f"Error loading trajectory plots: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    # ========== Logistics Personnel ==========
    def save_logistics_personnel(self, personnel_data: dict):
        session = self.create_session()
        try:
            if personnel_data.get("id"):
                personnel = session.query(LogisticsPersonnel).filter(
                    LogisticsPersonnel.id == personnel_data["id"]
                ).first()
                if personnel:
                    for key, value in personnel_data.items():
                        if hasattr(personnel, key) and key != 'id':
                            setattr(personnel, key, value)
                    personnel.updated_at = _now_utc()
                    record_id = personnel.id
                else:
                    return None
            else:
                personnel = LogisticsPersonnel(
                    well_id=personnel_data["well_id"],
                    section_id=personnel_data.get("section_id"),
                    report_id=personnel_data.get("report_id"),
                    name=personnel_data["name"],
                    position=personnel_data.get("position", ""),
                    company=personnel_data.get("company", ""),
                    arrival_date=personnel_data.get("arrival_date"),
                    departure_date=personnel_data.get("departure_date"),
                    contact_info=personnel_data.get("contact_info", ""),
                    remarks=personnel_data.get("remarks", ""),
                    created_by=personnel_data.get("created_by")
                )
                session.add(personnel)
                session.flush()
                record_id = personnel.id
            session.commit()
            return record_id
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving logistics personnel: {e}")
            return None
        finally:
            session.close()

    def get_logistics_personnel(self, well_id: int = None, section_id: int = None, report_id: int = None):
        session = self.create_session()
        try:
            query = session.query(LogisticsPersonnel)
            if report_id:
                query = query.filter(LogisticsPersonnel.report_id == report_id)
            elif well_id:
                query = query.filter(LogisticsPersonnel.well_id == well_id)
            if section_id:
                query = query.filter(LogisticsPersonnel.section_id == section_id)
            personnel = query.order_by(LogisticsPersonnel.arrival_date.desc()).all()
            return [
                {
                    "id": p.id,
                    "well_id": p.well_id,
                    "section_id": p.section_id,
                    "report_id": p.report_id,
                    "name": p.name,
                    "position": p.position,
                    "company": p.company,
                    "arrival_date": p.arrival_date,
                    "departure_date": p.departure_date,
                    "contact_info": p.contact_info,
                    "remarks": p.remarks,
                    "created_at": p.created_at,
                    "updated_at": p.updated_at
                }
                for p in personnel
            ]
        except Exception as e:
            logger.error(f"Error getting logistics personnel: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    def delete_logistics_personnel(self, personnel_id: int):
        session = self.create_session()
        try:
            personnel = session.query(LogisticsPersonnel).filter(
                LogisticsPersonnel.id == personnel_id
            ).first()
            if personnel:
                session.delete(personnel)
                session.commit()
                return True
            return False
        except Exception as e:
            session.rollback()
            logger.error(f"Error deleting logistics personnel: {e}")
            return False
        finally:
            session.close()

    # ========== Service Company POB ==========
    def save_service_company_pob(self, pob_data: dict):
        from core.domain_records import optional_date
        pob_data = dict(pob_data)
        for field in ("date_in", "date_out"):
            if field in pob_data:
                pob_data[field] = optional_date(pob_data[field])
        if "personnel_count" in pob_data:
            from core.value_normalizer import ValueNormalizer
            count = ValueNormalizer.normalize(pob_data["personnel_count"], "integer")
            if not count.ok or count.value is None or count.value < 0:
                raise ValueError("POB personnel_count requires a non-negative integer")
            pob_data["personnel_count"] = count.value
        session = self.create_session()
        try:
            if pob_data.get("id"):
                pob = session.query(ServiceCompanyPOB).filter(ServiceCompanyPOB.id == pob_data["id"]).first()
                if pob:
                    for key, value in pob_data.items():
                        if hasattr(pob, key) and key != 'id':
                            setattr(pob, key, value)
                    pob.updated_at = _now_utc()
                    record_id = pob.id
                else:
                    return None
            else:
                pob = ServiceCompanyPOB(
                    well_id=pob_data["well_id"],
                    section_id=pob_data.get("section_id"),
                    report_id=pob_data.get("report_id"),
                    company_name=pob_data["company_name"],
                    service_type=pob_data.get("service_type", ""),
                    personnel_count=pob_data.get("personnel_count"),
                    date_in=pob_data.get("date_in"),
                    date_out=pob_data.get("date_out"),
                    remarks=pob_data.get("remarks", ""),
                    created_by=pob_data.get("created_by")
                )
                session.add(pob)
                session.flush()
                record_id = pob.id
            session.commit()
            return record_id
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving service company POB: {e}")
            raise
        finally:
            session.close()

    def get_service_company_pob(self, well_id: int = None, section_id: int = None, report_id: int = None):
        session = self.create_session()
        try:
            query = session.query(ServiceCompanyPOB)
            if report_id:
                query = query.filter(ServiceCompanyPOB.report_id == report_id)
            elif well_id:
                query = query.filter(ServiceCompanyPOB.well_id == well_id)
            if section_id:
                query = query.filter(ServiceCompanyPOB.section_id == section_id)
            pobs = query.order_by(ServiceCompanyPOB.date_in.desc()).all()
            return [
                {
                    "id": p.id,
                    "well_id": p.well_id,
                    "section_id": p.section_id,
                    "report_id": p.report_id,
                    "company_name": p.company_name,
                    "service_type": p.service_type,
                    "personnel_count": p.personnel_count,
                    "date_in": p.date_in,
                    "date_out": p.date_out,
                    "remarks": p.remarks,
                    "created_at": p.created_at,
                    "updated_at": p.updated_at
                }
                for p in pobs
            ]
        except Exception as e:
            logger.error(f"Error getting service company POB: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    def calculate_total_pob(self, well_id: int = None, section_id: int = None, report_id: int = None):
        session = self.create_session()
        try:
            query = session.query(ServiceCompanyPOB)
            if report_id:
                query = query.filter(ServiceCompanyPOB.report_id == report_id)
            elif well_id:
                query = query.filter(ServiceCompanyPOB.well_id == well_id)
            if section_id:
                query = query.filter(ServiceCompanyPOB.section_id == section_id)
            pobs = query.all()
            counts = [p.personnel_count for p in pobs]
            # An incomplete roster is UNKNOWN: it must never read as "0 on board"
            # (that is the safety-critical zero), and neither is a query failure.
            if any(count is None for count in counts):
                return None
            return sum(counts)
        except Exception as e:
            logger.error(f"Error calculating total POB: {e}")
            return None
        finally:
            session.close()
    
    def delete_service_company_pob(self, pob_id: int):
        session = self.create_session()
        try:
            pob = session.query(ServiceCompanyPOB).filter(
                ServiceCompanyPOB.id == pob_id
            ).first()
            if pob:
                session.delete(pob)
                session.commit()
                return True
            return False
        except Exception as e:
            session.rollback()
            logger.error(f"Error deleting service company POB: {e}")
            return False
        finally:
            session.close()
            
    # ========== Fuel/Water Inventory ==========
    def save_fuel_water_inventory(self, inventory_data: dict):
        session = self.create_session()
        try:
            if 'report_id' in inventory_data and inventory_data['report_id']:
                existing = session.query(FuelWaterInventory).filter(
                    FuelWaterInventory.report_id == inventory_data['report_id']
                ).first()
            elif 'well_id' in inventory_data and 'report_date' in inventory_data:
                existing = session.query(FuelWaterInventory).filter(
                    FuelWaterInventory.well_id == inventory_data['well_id'],
                    FuelWaterInventory.report_date == inventory_data['report_date']
                ).first()
            else:
                existing = None

            def _stock_in(key):
                """Read an opening stock preserving the three states:
                an explicit number (incl. 0.0) is a fact; a missing key or a
                NULL/blank value is UNKNOWN (None) — never silently 0.0."""
                if key not in inventory_data:
                    return None
                v = inventory_data[key]
                if v is None or v == "":
                    return None
                try:
                    return float(v)
                except (TypeError, ValueError):  # silent-ok: non-numeric inventory value is unknown (None)
                    return None

            def _movement_in(key):
                """D75: a movement given as None / blank is UNKNOWN and stays NULL (the W7 widget sends None for
                its "—" mark, the DDR importer stores NULL); only an omitted key keeps the legacy 0.0 default."""
                return _stock_in(key) if key in inventory_data else 0.0

            fuel_consumed = _movement_in("fuel_consumed")
            fuel_received = _movement_in("fuel_received")
            fuel_stock = _stock_in("fuel_stock")
            water_consumed = _movement_in("water_consumed")
            water_received = _movement_in("water_received")
            water_stock = _stock_in("water_stock")
            # Carry the previous day's closing balance forward, but ONLY to fill
            # a MISSING opening (None). A new day with no movement must not reset
            # stock to zero; an explicitly-reported opening (incl. 0.0) is a fact
            # and is never overwritten by carry-forward.
            if not existing and inventory_data.get("carry_forward", True) and inventory_data.get("well_id") and inventory_data.get("report_date"):
                previous = session.query(FuelWaterInventory).filter(
                    FuelWaterInventory.well_id == inventory_data["well_id"],
                    FuelWaterInventory.report_date < inventory_data["report_date"],
                ).order_by(FuelWaterInventory.report_date.desc()).first()
                if previous:
                    if fuel_stock is None:
                        fuel_stock = (
                            previous.fuel_remaining
                            if previous.fuel_remaining is not None
                            else previous.fuel_stock
                        )
                    if water_stock is None:
                        water_stock = (
                            previous.water_remaining
                            if previous.water_remaining is not None
                            else previous.water_stock
                        )
            # An unknown opening or movement yields an unknown remaining — never a
            # value derived from a fabricated 0 stock or 0 movement.
            fuel_remaining = (
                None if None in (fuel_stock, fuel_received, fuel_consumed)
                else fuel_stock + fuel_received - fuel_consumed
            )
            water_remaining = (
                None if None in (water_stock, water_received, water_consumed)
                else water_stock + water_received - water_consumed
            )

            # Runway is UNKNOWN (None -> "N/A"), never a fabricated 0, when
            # daily consumption is not a known positive rate. A 0-day value
            # would read as an imminent-stockout alarm; that is a truth
            # corruption when there is simply no burn to divide by.
            from core.fuel_water_semantics import days_remaining as _days_remaining
            days_remaining_fuel = _days_remaining(fuel_remaining, fuel_consumed)
            days_remaining_water = _days_remaining(water_remaining, water_consumed)

            if existing:
                for key, value in inventory_data.items():
                    if hasattr(existing, key) and key not in ['id', 'well_id', 'report_date', 'report_id']:
                        setattr(existing, key, value)
                existing.fuel_remaining = fuel_remaining
                existing.water_remaining = water_remaining
                existing.days_remaining_fuel = days_remaining_fuel
                existing.days_remaining_water = days_remaining_water
                existing.updated_at = _now_utc()
                record_id = existing.id
            else:
                # fuel_stock / water_stock carry a column default of 0.0, so an
                # UNKNOWN (None) opening must be inserted as an explicit SQL NULL
                # to stop the default from fabricating a 0.0 stock fact.
                from sqlalchemy import null as _sql_null
                inventory = FuelWaterInventory(
                    well_id=inventory_data["well_id"],
                    section_id=inventory_data.get("section_id"),
                    report_id=inventory_data.get("report_id"),
                    report_date=inventory_data["report_date"],
                    fuel_type=inventory_data.get("fuel_type", "Diesel"),
                    fuel_consumed=(_sql_null() if fuel_consumed is None else fuel_consumed),
                    fuel_stock=(_sql_null() if fuel_stock is None else fuel_stock),
                    fuel_received=(_sql_null() if fuel_received is None else fuel_received),
                    fuel_camp_consumed=inventory_data.get("fuel_camp_consumed"),
                    fuel_camp_stock=inventory_data.get("fuel_camp_stock"),
                    fuel_camp_received=inventory_data.get("fuel_camp_received"),
                    dw_consumed=inventory_data.get("dw_consumed"),
                    dw_stock=inventory_data.get("dw_stock"),
                    dw_received=inventory_data.get("dw_received"),
                    water_consumed=(_sql_null() if water_consumed is None else water_consumed),
                    water_stock=(_sql_null() if water_stock is None else water_stock),
                    water_received=(_sql_null() if water_received is None else water_received),
                    fuel_remaining=fuel_remaining,
                    water_remaining=water_remaining,
                    days_remaining_fuel=days_remaining_fuel,
                    days_remaining_water=days_remaining_water,
                    created_by=inventory_data.get("created_by")
                )
                session.add(inventory)
                session.flush()
                record_id = inventory.id

            session.commit()
            return record_id
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving fuel/water inventory: {e}")
            return None
        finally:
            session.close()

    def get_fuel_water_inventory(self, well_id: int = None, report_id: int = None, report_date: date = None):
        session = self.create_session()
        try:
            query = session.query(FuelWaterInventory)
            if report_id:
                query = query.filter(FuelWaterInventory.report_id == report_id)
            elif well_id:
                query = query.filter(FuelWaterInventory.well_id == well_id)
                if report_date:
                    query = query.filter(FuelWaterInventory.report_date == report_date)
            inventories = query.order_by(FuelWaterInventory.report_date.desc()).all()
            if not inventories and report_id and well_id and report_date:
                inventories = session.query(FuelWaterInventory).filter(
                    FuelWaterInventory.well_id == well_id,
                    FuelWaterInventory.report_date < report_date,
                ).order_by(FuelWaterInventory.report_date.desc()).all()[:1]
                # Mark the previous record as a carried-forward preview. Only the closing balance is projected;
                # the day's movements are unknown (None), never a measured 0 (M217 / D71 residual).
                carry = []
                for previous in inventories:
                    carry.append({
                        "id": None, "well_id": well_id, "section_id": previous.section_id,
                        "report_id": report_id, "report_date": report_date,
                        "fuel_type": previous.fuel_type, "fuel_consumed": None,
                        "fuel_stock": previous.fuel_remaining, "fuel_received": None,
                        "fuel_remaining": previous.fuel_remaining, "water_consumed": None,
                        "water_stock": previous.water_remaining, "water_received": None,
                        "water_remaining": previous.water_remaining,
                        "days_remaining_fuel": previous.days_remaining_fuel,
                        "days_remaining_water": previous.days_remaining_water,
                        "created_at": None, "updated_at": None,
                        # Explicit marker: this row is a carry-forward PREVIEW
                        # projected from the previous report's closing balance,
                        # not a persisted record for the requested date. Readers
                        # must not mistake it for actual saved data.
                        "is_carry_forward_preview": True,
                        "source_report_date": previous.report_date,
                    })
                if carry:
                    return carry
            return [
                {
                    "id": i.id,
                    "well_id": i.well_id,
                    "section_id": i.section_id,
                    "report_id": i.report_id,
                    "report_date": i.report_date,
                    "fuel_type": i.fuel_type,
                    "fuel_consumed": i.fuel_consumed,
                    "fuel_stock": i.fuel_stock,
                    "fuel_received": i.fuel_received,
                    "fuel_remaining": i.fuel_remaining,
                    "fuel_camp_consumed": i.fuel_camp_consumed,
                    "fuel_camp_stock": i.fuel_camp_stock,
                    "fuel_camp_received": i.fuel_camp_received,
                    "dw_consumed": i.dw_consumed,
                    "dw_stock": i.dw_stock,
                    "dw_received": i.dw_received,
                    "water_consumed": i.water_consumed,
                    "water_stock": i.water_stock,
                    "water_received": i.water_received,
                    "water_remaining": i.water_remaining,
                    "days_remaining_fuel": i.days_remaining_fuel,
                    "days_remaining_water": i.days_remaining_water,
                    "created_at": i.created_at,
                    "updated_at": i.updated_at,
                    "is_carry_forward_preview": False,
                }
                for i in inventories
            ]
        except Exception as e:
            logger.error(f"Error getting fuel/water inventory: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    # ========== General Inventory (W5 InventoryTab) ==========
    def save_inventory_items(self, well_id: int, report_id, rows: list,
                             report_date=None, section_id=None, user_id=None):
        """Persist a W5 inventory worksheet to InventoryItem atomically.

        The whole worksheet for (well_id, report_id) is one logical save: its
        current rows are replaced together in ONE transaction, so a failure on
        any row rolls the entire save back (no partial worksheet), and clearing
        the UI then saving yields an empty persisted collection for that report
        (older reports are untouched). Identity is (well_id, report_id,
        item_name).

        Three-state semantics are enforced through ``core.inventory_semantics``:
        a blank opening stays NULL (unknown), an explicit 0 stays 0.0, closing
        is derived only when opening is known. Carry-forward fills a MISSING
        opening from the previous report's closing; it never overwrites a
        supplied opening.

        Legacy migration: saving the worksheet for a (well_id, report_id) is the
        explicit act that makes ``InventoryItem`` authoritative for that scope,
        so any legacy ``EquipmentLog`` "Inventory" notes rows for the SAME
        (well_id, report_id) are retired in the same transaction. This makes
        migration deterministic and, crucially, prevents a cleared worksheet
        from being re-populated by stale legacy rows on the next load.
        """
        from core.inventory_semantics import normalize_item_row, derive_closing
        with self.session_scope() as session:
            # Replace this report's inventory rows only.
            q = session.query(InventoryItem).filter(InventoryItem.well_id == well_id)
            if report_id is not None:
                q = q.filter(InventoryItem.report_id == report_id)
            else:
                q = q.filter(InventoryItem.report_id.is_(None))
                if report_date is not None:
                    q = q.filter(InventoryItem.report_date == report_date)
            q.delete(synchronize_session=False)

            # Retire legacy notes-encoded inventory for the SAME scope so it can
            # neither shadow nor resurrect the authoritative store. Scoped to
            # equipment_type="Inventory" only; other EquipmentLog rows untouched.
            legacy_q = session.query(EquipmentLog).filter(
                EquipmentLog.well_id == well_id,
                EquipmentLog.equipment_type == "Inventory",
            )
            if report_id is not None:
                legacy_q = legacy_q.filter(EquipmentLog.report_id == report_id)
            else:
                legacy_q = legacy_q.filter(EquipmentLog.report_id.is_(None))
            legacy_q.delete(synchronize_session=False)

            # Enforce item-name identity within THIS worksheet: two rows whose
            # names normalize identically (whitespace-trimmed, case-sensitive —
            # matching normalize_item_row) are a duplicate-identity error, not a
            # silent merge/overwrite. Reject the WHOLE save so the previously
            # persisted worksheet is preserved (session_scope rolls back the
            # delete above). Detection precedes any insert -> no partial save.
            seen_names = set()
            normalized_rows = []
            for raw in rows:
                if not isinstance(raw, dict):
                    continue
                norm = normalize_item_row(raw)
                if not norm["item_name"]:
                    continue  # a blank item name is not an inventory line
                if norm["item_name"] in seen_names:
                    raise ValueError(
                        "Duplicate inventory item name in worksheet: "
                        f"{norm['item_name']!r}. Each item must be unique per "
                        "report; merge the rows or rename before saving.")
                seen_names.add(norm["item_name"])
                normalized_rows.append(norm)

            saved = 0
            for norm in normalized_rows:
                opening = norm["opening_stock"]
                # Carry-forward only a genuinely MISSING opening.
                if opening is None and report_date is not None:
                    previous = session.query(InventoryItem).filter(
                        InventoryItem.well_id == well_id,
                        InventoryItem.item_name == norm["item_name"],
                        InventoryItem.unit == norm["unit"],
                        InventoryItem.report_date < report_date,
                    )
                    latest_date = previous.with_entities(func.max(InventoryItem.report_date)).scalar()
                    candidates = previous.filter(InventoryItem.report_date == latest_date).limit(2).all()
                    if len(candidates) == 1:
                        opening = candidates[0].current_stock
                closing = derive_closing(opening, norm["received"], norm["used"])
                session.add(InventoryItem(
                    well_id=well_id,
                    section_id=section_id,
                    report_id=report_id,
                    report_date=report_date,
                    item_name=norm["item_name"],
                    category=norm["category"],
                    unit=norm["unit"],
                    opening_stock=opening,
                    received=norm["received"],
                    used=norm["used"],
                    current_stock=closing,
                    min_level=norm["min_level"],
                    max_level=norm["max_level"],
                    created_by=user_id,
                ))
                saved += 1
            return saved

    def get_inventory_items(self, well_id: int = None, report_id=None,
                            report_date=None):
        """Return persisted InventoryItem rows (as dicts), unknown preserved."""
        session = self.create_session()
        try:
            query = session.query(InventoryItem)
            if well_id is not None:
                query = query.filter(InventoryItem.well_id == well_id)
            if report_id is not None:
                query = query.filter(InventoryItem.report_id == report_id)
            if report_date is not None:
                query = query.filter(InventoryItem.report_date == report_date)
            rows = query.order_by(InventoryItem.item_name).all()
            return [
                {col.name: getattr(r, col.name)
                 for col in InventoryItem.__table__.columns}
                for r in rows
            ]
        except Exception as e:
            logger.error(f"Error getting inventory items: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    def get_legacy_inventory_notes(self, well_id: int, report_id=None):
        """Read-only compatibility: decode legacy EquipmentLog "Inventory" rows.

        Older data stored W5 inventory as an encoded ``notes`` string on
        ``EquipmentLog`` (equipment_type="Inventory",
        notes="Stock:..|Recv:..|Used:..|Rem:..|Unit:.."). This deterministic
        reader lets the UI surface that legacy data once so it can be migrated
        by re-saving; it never writes and never reinterprets ambiguous notes.
        Returns a list of dicts using the InventoryItem field names; values it
        cannot parse remain None (unknown), never a fabricated 0.
        """
        from core.inventory_semantics import to_float_or_none
        logs = self.get_equipment_logs(
            well_id=well_id, report_id=report_id, equipment_type="Inventory")
        out = []
        for log in logs or []:
            notes = log.get("notes", "") or ""
            parts = {}
            for part in notes.split("|"):
                if ":" in part:
                    k, v = part.split(":", 1)
                    parts[k.strip()] = v.strip()
            out.append({
                "item_name": log.get("equipment_name", "") or "",
                "category": log.get("equipment_id", "") or "",
                "opening_stock": to_float_or_none(parts.get("Stock")),
                "received": to_float_or_none(parts.get("Recv")),
                "used": to_float_or_none(parts.get("Used")),
                "current_stock": to_float_or_none(parts.get("Rem")),
                "unit": parts.get("Unit") or None,
                "min_level": None,
                "max_level": None,
            })
        return out

    # ========== Bulk Materials ==========
    def save_bulk_material(self, material_data: dict):
        session = self.create_session()
        try:
            from core.inventory_semantics import normalize_movement
            from core.engineering.result import optional_number
            material_data = dict(material_data)
            for field in ("received", "used"):
                if field in material_data:
                    material_data[field] = normalize_movement(material_data[field])
            if "initial_stock" in material_data:
                value = material_data["initial_stock"]
                material_data["initial_stock"] = optional_number(
                    value.strip() if isinstance(value, str) else value, "initial stock"
                )
            if material_data.get('report_id'):
                existing = session.query(BulkMaterials).filter(
                    BulkMaterials.well_id == material_data['well_id'],
                    BulkMaterials.report_id == material_data['report_id'],
                    BulkMaterials.unit == material_data.get('unit', 'kg'),
                    BulkMaterials.material_name == material_data['material_name']
                ).one_or_none()
            elif material_data.get('well_id') and material_data.get('report_date'):
                existing = session.query(BulkMaterials).filter(
                    BulkMaterials.well_id == material_data['well_id'],
                    BulkMaterials.report_date == material_data['report_date'],
                    BulkMaterials.report_id.is_(None),
                    BulkMaterials.unit == material_data.get('unit', 'kg'),
                    BulkMaterials.material_name == material_data['material_name']
                ).one_or_none()
            else:
                existing = None

            if existing:
                for key, value in material_data.items():
                    if hasattr(existing, key) and key not in ['id', 'well_id', 'report_date', 'report_id']:
                        setattr(existing, key, value)
                # Closing stays unknown (NULL) when the opening is
                # unknown; never fabricated from a synthetic 0.
                if existing.initial_stock is None:
                    existing.current_stock = None
                else:
                    existing.current_stock = (
                        (existing.initial_stock or 0.0)
                        + (existing.received or 0.0)
                        - (existing.used or 0.0)
                    )
                existing.updated_at = _now_utc()
                record_id = existing.id
            else:
                # Opening trichotomy: explicit value (incl. 0.0) is a
                # fact and is preserved; missing (None) may be carried
                # forward from the previous closing — never the other
                # way around. Carry-forward NEVER overwrites a supplied
                # opening, whatever its value.
                initial_raw = material_data.get("initial_stock")
                initial_stock = (
                    float(initial_raw) if initial_raw is not None else None
                )
                received = float(material_data.get("received", 0.0) or 0.0)
                used = float(material_data.get("used", 0.0) or 0.0)
                if (
                    initial_stock is None
                    and material_data.get("carry_forward", True)
                    and material_data.get("well_id")
                    and material_data.get("report_date")
                ):
                    previous_query = session.query(BulkMaterials).filter(
                        BulkMaterials.well_id == material_data["well_id"],
                        BulkMaterials.material_name == material_data["material_name"],
                        BulkMaterials.unit == material_data.get("unit", "kg"),
                        BulkMaterials.report_date < material_data["report_date"],
                    )
                    latest_date = previous_query.with_entities(func.max(BulkMaterials.report_date)).scalar()
                    candidates = previous_query.filter(BulkMaterials.report_date == latest_date).limit(2).all()
                    if len(candidates) == 1:
                        initial_stock = candidates[0].current_stock
                current_stock = (
                    initial_stock + received - used
                    if initial_stock is not None
                    else None
                )
                material = BulkMaterials(
                    well_id=material_data["well_id"],
                    section_id=material_data.get("section_id"),
                    report_id=material_data.get("report_id"),
                    report_date=material_data["report_date"],
                    material_name=material_data["material_name"],
                    unit=material_data.get("unit", "kg"),
                    initial_stock=initial_stock,
                    received=received,
                    used=used,
                    current_stock=current_stock,
                    created_by=material_data.get("created_by")
                )
                session.add(material)
                session.flush()
                record_id = material.id
            session.commit()
            return record_id
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving bulk material: {e}")
            return None
        finally:
            session.close()

    def get_bulk_materials(self, well_id: int = None, report_id: int = None, report_date: date = None):
        session = self.create_session()
        try:
            query = session.query(BulkMaterials)
            if report_id:
                query = query.filter(BulkMaterials.report_id == report_id)
            elif well_id:
                query = query.filter(BulkMaterials.well_id == well_id)
                if report_date:
                    query = query.filter(BulkMaterials.report_date == report_date)
            materials = query.order_by(BulkMaterials.material_name).all()
            if not materials and report_id and well_id and report_date:
                materials = session.query(BulkMaterials).filter(
                    BulkMaterials.well_id == well_id,
                    BulkMaterials.report_date < report_date,
                ).order_by(BulkMaterials.report_date.desc()).all()
                if materials:
                    return [{
                        "id": None, "well_id": well_id, "section_id": m.section_id,
                        "report_id": report_id, "report_date": report_date,
                        "material_name": m.material_name, "unit": m.unit,
                        "initial_stock": m.current_stock, "received": 0.0,
                        "used": 0.0, "current_stock": m.current_stock,
                        "created_at": None, "updated_at": None,
                    } for m in materials]
            return [
                {
                    "id": m.id,
                    "well_id": m.well_id,
                    "section_id": m.section_id,
                    "report_id": m.report_id,
                    "report_date": m.report_date,
                    "material_name": m.material_name,
                    "unit": m.unit,
                    "initial_stock": m.initial_stock,
                    "received": m.received,
                    "used": m.used,
                    "current_stock": m.current_stock,
                    "created_at": m.created_at,
                    "updated_at": m.updated_at
                }
                for m in materials
            ]
        except Exception as e:
            logger.error(f"Error getting bulk materials: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    def calculate_bulk_totals(self, well_id: int = None, report_id: int = None, report_date: date = None):
        session = self.create_session()
        try:
            query = session.query(BulkMaterials)
            if report_id:
                query = query.filter(BulkMaterials.report_id == report_id)
            elif well_id:
                query = query.filter(BulkMaterials.well_id == well_id)
                if report_date:
                    query = query.filter(BulkMaterials.report_date == report_date)
            materials = query.all()
            # A total containing an unrecorded quantity is UNKNOWN, never a
            # smaller number (canonical complete-total contract).
            from core.cost_semantics import complete_total

            def _total(values):
                values = list(values)
                return complete_total(values) if values else 0.0

            return {
                "total_initial_stock": _total(m.initial_stock for m in materials),
                "total_received": _total(m.received for m in materials),
                "total_used": _total(m.used for m in materials),
                "total_current_stock": _total(m.current_stock for m in materials),
                "material_count": len(materials),
            }
        except Exception as e:
            logger.error(f"Error calculating bulk totals: {e}")
            return {}
        finally:
            session.close()

    # ========== Transport Log ==========
    def save_transport_log(self, log_data: dict):
        session = self.create_session()
        try:
            if log_data.get("id"):
                log = session.query(TransportLog).filter(TransportLog.id == log_data["id"]).first()
                if log:
                    for key, value in log_data.items():
                        if hasattr(log, key) and key != 'id':
                            setattr(log, key, value)
                    log.updated_at = _now_utc()
                    record_id = log.id
                else:
                    return None
            else:
                log = TransportLog(
                    well_id=log_data["well_id"],
                    section_id=log_data.get("section_id"),
                    report_id=log_data.get("report_id"),
                    log_date=log_data["log_date"],
                    vehicle_type=log_data["vehicle_type"],
                    vehicle_name=log_data["vehicle_name"],
                    vehicle_id=log_data.get("vehicle_id"),
                    arrival_time=log_data.get("arrival_time"),
                    departure_time=log_data.get("departure_time"),
                    duration=log_data.get("duration"),
                    passengers_in=log_data.get("passengers_in"),
                    passengers_out=log_data.get("passengers_out"),
                    cargo_description=log_data.get("cargo_description", ""),
                    status=log_data.get("status", "Scheduled"),
                    purpose=log_data.get("purpose", ""),
                    remarks=log_data.get("remarks", ""),
                    created_by=log_data.get("created_by")
                )
                session.add(log)
                session.flush()
                record_id = log.id
            session.commit()
            return record_id
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving transport log: {e}")
            return None
        finally:
            session.close()

    def get_transport_logs(self, well_id: int = None, vehicle_type: str = None, log_date: date = None, report_id: int = None):
        session = self.create_session()
        try:
            query = session.query(TransportLog)
            if report_id:
                query = query.filter(TransportLog.report_id == report_id)
            elif well_id:
                query = query.filter(TransportLog.well_id == well_id)
            if vehicle_type:
                query = query.filter(TransportLog.vehicle_type == vehicle_type)
            if log_date:
                query = query.filter(TransportLog.log_date == log_date)
            logs = query.order_by(TransportLog.log_date.desc(), TransportLog.arrival_time).all()
            return [
                {
                    "id": entry.id,
                    "well_id": entry.well_id,
                    "section_id": entry.section_id,
                    "report_id": entry.report_id,
                    "log_date": entry.log_date,
                    "vehicle_type": entry.vehicle_type,
                    "vehicle_name": entry.vehicle_name,
                    "vehicle_id": entry.vehicle_id,
                    "arrival_time": entry.arrival_time.strftime("%H:%M") if entry.arrival_time else "",
                    "departure_time": entry.departure_time.strftime("%H:%M") if entry.departure_time else "",
                    "duration": entry.duration,
                    "passengers_in": entry.passengers_in,
                    "passengers_out": entry.passengers_out,
                    "cargo_description": entry.cargo_description,
                    "status": entry.status,
                    "purpose": entry.purpose,
                    "remarks": entry.remarks,
                    "created_at": entry.created_at,
                    "updated_at": entry.updated_at
                }
                for entry in logs
            ]
        except Exception as e:
            logger.error(f"Error getting transport logs: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    # ========== Transport Notes ==========
    def save_transport_note(self, note_data: dict):
        session = self.create_session()
        try:
            if note_data.get("id"):
                note = session.query(TransportNotes).filter(TransportNotes.id == note_data["id"]).first()
                if note:
                    for key, value in note_data.items():
                        if hasattr(note, key) and key != 'id':
                            setattr(note, key, value)
                    note.updated_at = _now_utc()
                    record_id = note.id
                else:
                    return None
            else:
                note = TransportNotes(
                    well_id=note_data["well_id"],
                    section_id=note_data.get("section_id"),
                    report_id=note_data.get("report_id"),
                    note_date=note_data["note_date"],
                    title=note_data.get("title", ""),
                    content=note_data["content"],
                    category=note_data.get("category", "General"),
                    priority=note_data.get("priority", "Normal"),
                    created_by=note_data.get("created_by")
                )
                session.add(note)
                session.flush()
                record_id = note.id
            session.commit()
            return record_id
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving transport note: {e}")
            return None
        finally:
            session.close()

    def get_transport_notes(self, well_id: int = None, category: str = None, note_date: date = None, report_id: int = None):
        session = self.create_session()
        try:
            query = session.query(TransportNotes)
            if report_id:
                query = query.filter(TransportNotes.report_id == report_id)
            elif well_id:
                query = query.filter(TransportNotes.well_id == well_id)
            if category:
                query = query.filter(TransportNotes.category == category)
            if note_date:
                query = query.filter(TransportNotes.note_date == note_date)
            notes = query.order_by(TransportNotes.note_date.desc(), TransportNotes.priority).all()
            return [
                {
                    "id": n.id,
                    "well_id": n.well_id,
                    "section_id": n.section_id,
                    "report_id": n.report_id,
                    "note_date": n.note_date,
                    "title": n.title,
                    "content": n.content,
                    "category": n.category,
                    "priority": n.priority,
                    "created_at": n.created_at,
                    "updated_at": n.updated_at
                }
                for n in notes
            ]
        except Exception as e:
            logger.error(f"Error getting transport notes: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    # ========== Safety Report ==========
    def save_safety_report(self, report_data: dict, session: Optional[Session] = None):
        owns_session = session is None
        session = session or self.create_session()
        try:
            if report_data.get('report_id'):
                existing = session.query(SafetyReport).filter(
                    SafetyReport.report_id == report_data['report_id'],
                    SafetyReport.report_type == report_data.get("report_type", "Daily")
                ).one_or_none()
            elif report_data.get('well_id') and report_data.get('report_date'):
                existing = session.query(SafetyReport).filter(
                    SafetyReport.well_id == report_data['well_id'],
                    SafetyReport.report_date == report_data['report_date'],
                    SafetyReport.report_type == report_data.get('report_type', 'Daily')
                ).one_or_none()
            else:
                existing = None

            old_collections = {key: getattr(existing, key) if existing is not None else [] for key in ("bop_stack_json", "waste_history_json")}
            if existing:
                for key, value in report_data.items():
                    if hasattr(existing, key) and key not in ['id', 'well_id', 'report_date', 'report_id']:
                        setattr(existing, key, value)
                existing.updated_at = _now_utc()
                record_id = existing.id
            else:
                report = SafetyReport(**report_data)
                session.add(report)
                session.flush()
                record_id = report.id
            self.last_safety_review = self._sync_safety_children(session, record_id, report_data)
            target = session.get(SafetyReport, record_id)
            for key, entity in (("bop_stack_json", "bop_components"), ("waste_history_json", "waste_records")):
                if key in report_data:
                    rejected = any(r.get("entity") == entity for r in self.last_safety_review)
                    setattr(target, key, old_collections[key] if rejected else [])
            session.flush()
            if owns_session:
                session.commit()
            return record_id
        except Exception as e:
            if not owns_session:
                raise
            session.rollback()
            logger.error(f"Error saving safety report: {e}")
            return None
        finally:
            if owns_session:
                session.close()

    def _sync_safety_children(self, session, safety_id, data):
        """Manual Safety Save uses the same child models as import, atomically.

        Replace only the explicitly edited collection. No repeated-save
        duplicates, and source-invalid rows remain in the audit for correction.
        """
        from core.domain_records import collection_value, isolate_import_rows, optional_date
        mappings = (
            ("bop_stack_json", "bop_components", BOPComponent, {
                "Name": "component_name", "Type": "component_type", "WP (psi)": "working_pressure",
                "Size (in)": "size", "RAMs": "ram_type", "Last Test": "last_test_date", "Next Due": "next_test_due", "Remarks": "remarks"}),
            ("waste_history_json", "waste_records", WasteRecord, {
                "Date": "record_date", "Type": "waste_type", "Volume (BBL)": "volume", "pH": "ph",
                "Disposal Method": "disposal_method", "Remarks": "remarks"}),
        )
        reviews = []
        for key, collection, model, mapping in mappings:
            if key not in data:
                continue
            rows = []
            for index, source in enumerate(collection_value(data[key], key), 1):
                row = {target: source.get(label) for label, target in mapping.items()}
                row["_source_location"] = {"table": key, "row": index}
                rows.append(row)
            normalized, issues = isolate_import_rows({collection: rows})
            accepted = []
            for row in normalized[collection]:
                try:
                    for field in ("last_test_date", "next_test_due", "record_date"):
                        if field in row:
                            row[field] = optional_date(row[field])
                    if model is WasteRecord and row.get("record_date") is None:
                        raise ValueError("Waste record date is required; no report/today date invented")
                    accepted.append(row)
                except ValueError as exc:
                    from core.canonical_mapper import review_item
                    issues.append(review_item(field=collection + ".date", entity=collection, original_value=row,
                                              location=row["_source_location"], reason=str(exc), status="INVALID_SOURCE").to_dict())
            if issues:
                reviews.extend(issues)
                # Keep the stored collection intact. Other independent safety
                # collections may still save. Preserve attempted edits in audit.
                continue
            query = session.query(model).filter(model.well_id == data["well_id"])
            if data.get("report_id"):
                query = query.filter(model.report_id == data["report_id"])
            else:
                query = query.filter(model.safety_report_id == safety_id)
            query.delete(synchronize_session=False)
            for row in accepted:
                values = {key: value for key, value in row.items() if not key.startswith("_")}
                values.update(well_id=data["well_id"], report_id=data.get("report_id"), safety_report_id=safety_id)
                self._save_atomic(session, model, values)
            reviews.extend(issues)
        if reviews:
            session.add(AuditLog(action="safety_review", entity_type="safety_report", entity_id=safety_id,
                                 details=json.dumps(reviews, default=str)))
        return reviews

    def get_safety_report(self, well_id: int = None, report_id: int = None, report_date: date = None, report_type: str = 'Daily'):
        session = self.create_session()
        try:
            query = session.query(SafetyReport)
            if report_id:
                query = query.filter(SafetyReport.report_id == report_id, SafetyReport.report_type == report_type)
            elif well_id:
                query = query.filter(SafetyReport.well_id == well_id, SafetyReport.report_type == report_type)
                if report_date:
                    query = query.filter(SafetyReport.report_date == report_date)
            candidates = query.order_by(SafetyReport.report_date.desc()).limit(2).all()
            if len(candidates) > 1 and candidates[0].report_date == candidates[1].report_date:
                raise ValueError("Ambiguous safety reports for the selected date/context")
            report = candidates[0] if candidates else None
            from core.domain_records import collection_value
            child_report_id = report.report_id if report is not None else report_id
            child_well_id = report.well_id if report is not None else well_id
            bops = self.get_bop_components(well_id=child_well_id, report_id=child_report_id)
            wastes = self.get_waste_records(well_id=child_well_id, report_id=child_report_id)
            bop_view = [{target: row.get(source) for target, source in {
                "Name": "component_name", "Type": "component_type", "WP (psi)": "working_pressure",
                "Size (in)": "size", "RAMs": "ram_type", "Last Test": "last_test_date",
                "Next Due": "next_test_due", "Remarks": "remarks"}.items()} for row in bops]
            waste_view = [{target: row.get(source) for target, source in {
                "Date": "record_date", "Type": "waste_type", "Volume (BBL)": "volume", "pH": "ph",
                "Disposal Method": "disposal_method", "Remarks": "remarks"}.items()} for row in wastes]
            if report:
                return {
                    'id': report.id,
                    'well_id': report.well_id,
                    'section_id': report.section_id,
                    'report_id': report.report_id,
                    'report_date': report.report_date,
                    'report_type': report.report_type,
                    'title': report.title,
                    'last_fire_drill': report.last_fire_drill,
                    'last_bop_drill': report.last_bop_drill,
                    'last_h2s_drill': report.last_h2s_drill,
                    'days_without_lti': report.days_without_lti,
                    'lti_count': report.lti_count,
                    'near_miss_count': report.near_miss_count,
                    'last_rams_test': report.last_rams_test,
                    'test_pressure': report.test_pressure,
                    'last_koomey_test': report.last_koomey_test,
                    'days_since_last_test': report.days_since_last_test,
                    'bop_stack_json': bop_view or collection_value(report.bop_stack_json, 'bop_stack_json'),
                    'recycled_volume': report.recycled_volume,
                    'waste_ph': report.waste_ph,
                    'turbidity': report.turbidity,
                    'hardness': report.hardness,
                    'cutting_volume': report.cutting_volume,
                    'oil_content': report.oil_content,
                    'waste_type': report.waste_type,
                    'disposal_method': report.disposal_method,
                    'waste_history_json': waste_view or collection_value(report.waste_history_json, 'waste_history_json'),
                    'safety_observations': report.safety_observations,
                    'incidents_json': report.incidents_json,
                    'equipment_checks': report.equipment_checks,
                    'status': report.status,
                    'created_at': report.created_at,
                    'updated_at': report.updated_at,
                    'created_by': report.created_by
                }
            if bops or wastes:
                return {"bop_stack_json": bop_view, "waste_history_json": waste_view}
            return None
        except Exception:
            logger.exception("Error getting safety report")
            raise
        finally:
            session.close()

    # ========== BOP Component ==========
    def save_bop_component(self, component_data: dict):
        session = self.create_session()
        try:
            if component_data.get('id'):
                comp = session.query(BOPComponent).filter(BOPComponent.id == component_data['id']).first()
                if comp:
                    for key, value in component_data.items():
                        if hasattr(comp, key) and key != 'id':
                            setattr(comp, key, value)
                    comp.updated_at = _now_utc()
                    record_id = comp.id
                else:
                    return None
            else:
                comp = BOPComponent(**component_data)
                session.add(comp)
                session.flush()
                record_id = comp.id
            session.commit()
            return record_id
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving BOP component: {e}")
            return None
        finally:
            session.close()

    def get_bop_components(self, well_id: int = None, report_id: int = None):
        session = self.create_session()
        try:
            query = session.query(BOPComponent)
            if report_id:
                query = query.filter(BOPComponent.report_id == report_id)
            elif well_id:
                query = query.filter(BOPComponent.well_id == well_id)
            comps = query.order_by(BOPComponent.component_type, BOPComponent.component_name).all()
            return [
                {
                    'id': c.id,
                    'well_id': c.well_id,
                    'safety_report_id': c.safety_report_id,
                    'report_id': c.report_id,
                    'component_name': c.component_name,
                    'component_type': c.component_type,
                    'working_pressure': c.working_pressure,
                    'size': c.size,
                    'ram_type': c.ram_type,
                    'manufacturer': c.manufacturer,
                    'serial_number': c.serial_number,
                    'last_test_date': c.last_test_date,
                    'next_test_due': c.next_test_due,
                    'test_pressure': c.test_pressure,
                    'test_result': c.test_result,
                    'status': c.status,
                    'remarks': c.remarks,
                    'created_at': c.created_at,
                    'updated_at': c.updated_at
                }
                for c in comps
            ]
        except Exception as e:
            logger.error(f"Error getting BOP components: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    # ========== Waste Record ==========
    def save_waste_record(self, record_data: dict):
        session = self.create_session()
        try:
            record = WasteRecord(**record_data)
            session.add(record)
            session.commit()
            return record.id
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving waste record: {e}")
            return None
        finally:
            session.close()

    def get_waste_records(self, well_id: int = None, start_date: date = None, end_date: date = None, report_id: int = None):
        session = self.create_session()
        try:
            query = session.query(WasteRecord)
            if report_id:
                query = query.filter(WasteRecord.report_id == report_id)
            elif well_id:
                query = query.filter(WasteRecord.well_id == well_id)
            if start_date:
                query = query.filter(WasteRecord.record_date >= start_date)
            if end_date:
                query = query.filter(WasteRecord.record_date <= end_date)
            records = query.order_by(WasteRecord.record_date.desc()).all()
            return [
                {
                    'id': r.id,
                    'well_id': r.well_id,
                    'safety_report_id': r.safety_report_id,
                    'report_id': r.report_id,
                    'record_date': r.record_date,
                    'waste_type': r.waste_type,
                    'volume': r.volume,
                    'unit': r.unit,
                    'ph': r.ph,
                    'turbidity': r.turbidity,
                    'hardness': r.hardness,
                    'oil_content': r.oil_content,
                    'disposal_method': r.disposal_method,
                    'disposal_date': r.disposal_date,
                    'disposal_company': r.disposal_company,
                    'waste_ticket_number': r.waste_ticket_number,
                    'manifest_number': r.manifest_number,
                    'remarks': r.remarks,
                    'status': r.status,
                    'created_at': r.created_at,
                    'updated_at': r.updated_at
                }
                for r in records
            ]
        except Exception as e:
            logger.error(f"Error getting waste records: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    # ========== Safety Incident ==========
    def save_safety_incident(self, incident_data: dict):
        session = self.create_session()
        try:
            incident = SafetyIncident(**incident_data)
            session.add(incident)
            session.commit()
            return incident.id
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving safety incident: {e}")
            return None
        finally:
            session.close()

    def get_safety_incidents(self, well_id: int = None, start_date: date = None, end_date: date = None, report_id: int = None):
        session = self.create_session()
        try:
            query = session.query(SafetyIncident).join(SafetyReport)
            if report_id:
                query = query.filter(SafetyReport.report_id == report_id)
            elif well_id:
                query = query.filter(SafetyReport.well_id == well_id)
            if start_date:
                query = query.filter(SafetyIncident.incident_date >= start_date)
            if end_date:
                query = query.filter(SafetyIncident.incident_date <= end_date)
            incidents = query.order_by(SafetyIncident.incident_date.desc(), SafetyIncident.incident_time.desc()).all()
            return [
                {
                    'id': i.id,
                    'safety_report_id': i.safety_report_id,
                    'incident_date': i.incident_date,
                    'incident_time': i.incident_time.strftime('%H:%M') if i.incident_time else '',
                    'incident_type': i.incident_type,
                    'severity': i.severity,
                    'location': i.location,
                    'description': i.description,
                    'personnel_involved': i.personnel_involved,
                    'injuries': i.injuries,
                    'immediate_response': i.immediate_response,
                    'corrective_actions': i.corrective_actions,
                    'root_cause': i.root_cause,
                    'investigator': i.investigator,
                    'status': i.status,
                    'resolved_date': i.resolved_date,
                    'created_at': i.created_at,
                    'updated_at': i.updated_at
                }
                for i in incidents
            ]
        except Exception as e:
            logger.error(f"Error getting safety incidents: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    # ========== Service Company ==========
    def save_service_company(self, company_data: dict):
        # company_name is NOT NULL; reject generic table false-positives before
        # opening a transaction and avoid noisy IntegrityError traces.
        if not str((company_data or {}).get("company_name", "")).strip():
            logger.warning("Skipping service row without company_name")
            return None
        session = self.create_session()
        try:
            if company_data.get("id"):
                company = session.query(ServiceCompany).filter(ServiceCompany.id == company_data["id"]).first()
                if company:
                    for key, value in company_data.items():
                        if hasattr(company, key) and key != 'id':
                            setattr(company, key, value)
                    company.updated_at = _now_utc()
                    record_id = company.id
                else:
                    return None
            else:
                company = ServiceCompany(
                    well_id=company_data["well_id"],
                    section_id=company_data.get("section_id"),
                    report_id=company_data.get("report_id"),
                    company_name=company_data["company_name"],
                    service_type=company_data.get("service_type", ""),
                    start_datetime=company_data.get("start_datetime"),
                    end_datetime=company_data.get("end_datetime"),
                    contact_person=company_data.get("contact_person", ""),
                    contact_phone=company_data.get("contact_phone", ""),
                    contact_email=company_data.get("contact_email", ""),
                    equipment_used=company_data.get("equipment_used", ""),
                    personnel_count=company_data.get("personnel_count"),
                    status=company_data.get("status", "Active"),
                    description=company_data.get("description", ""),
                    npt_hours=company_data.get("npt_hours"),
                    hole_section=company_data.get("hole_section", ""),
                    duration_day=company_data.get("duration_day"),
                    condition=company_data.get("condition", ""),
                    issue=company_data.get("issue", ""),
                    created_by=company_data.get("created_by")
                )
                session.add(company)
                session.flush()
                record_id = company.id
            session.commit()
            return record_id
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving service company: {e}")
            return None
        finally:
            session.close()

    def get_service_companies(self, well_id: int = None, section_id: int = None, report_id: int = None, status: str = None):
        session = self.create_session()
        try:
            query = session.query(ServiceCompany)
            if report_id:
                query = query.filter(ServiceCompany.report_id == report_id)
            elif well_id:
                query = query.filter(ServiceCompany.well_id == well_id)
            if section_id:
                query = query.filter(ServiceCompany.section_id == section_id)
            if status:
                query = query.filter(ServiceCompany.status == status)
            companies = query.order_by(ServiceCompany.start_datetime.desc()).all()
            return [
                {
                    "id": c.id,
                    "well_id": c.well_id,
                    "section_id": c.section_id,
                    "report_id": c.report_id,
                    "company_name": c.company_name,
                    "service_type": c.service_type,
                    "start_datetime": c.start_datetime,
                    "end_datetime": c.end_datetime,
                    "contact_person": c.contact_person,
                    "contact_phone": c.contact_phone,
                    "contact_email": c.contact_email,
                    "equipment_used": c.equipment_used,
                    "personnel_count": c.personnel_count,
                    "status": c.status,
                    "description": c.description,
                    "npt_hours": c.npt_hours,
                    "hole_section": c.hole_section,
                    "duration_day": c.duration_day,
                    "condition": c.condition,
                    "issue": c.issue,
                    "created_at": c.created_at,
                    "updated_at": c.updated_at
                }
                for c in companies
            ]
        except Exception as e:
            logger.error(f"Error getting service companies: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    def delete_service_company(self, company_id: int):
        session = self.create_session()
        try:
            company = session.query(ServiceCompany).filter(ServiceCompany.id == company_id).first()
            if company:
                session.delete(company)
                session.commit()
                return True
            return False
        except Exception as e:
            session.rollback()
            logger.error(f"Error deleting service company: {e}")
            return False
        finally:
            session.close()

    # ========== Service Note ==========
    def save_service_note(self, note_data: dict):
        session = self.create_session()
        try:
            if note_data.get("id"):
                note = session.query(ServiceNote).filter(ServiceNote.id == note_data["id"]).first()
                if note:
                    for key, value in note_data.items():
                        if hasattr(note, key) and key != 'id':
                            setattr(note, key, value)
                    note.updated_at = _now_utc()
                    record_id = note.id
                else:
                    return None
            else:
                note = ServiceNote(
                    well_id=note_data["well_id"],
                    section_id=note_data.get("section_id"),
                    report_id=note_data.get("report_id"),
                    note_number=note_data["note_number"],
                    note_type=note_data.get("note_type", "General"),
                    content=note_data["content"],
                    priority=note_data.get("priority", "Medium"),
                    status=note_data.get("status", "Active"),
                    created_by=note_data.get("created_by")
                )
                session.add(note)
                session.flush()
                record_id = note.id
            session.commit()
            return record_id
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving service note: {e}")
            return None
        finally:
            session.close()

    def get_service_notes(self, well_id: int = None, section_id: int = None, report_id: int = None, note_type: str = None):
        session = self.create_session()
        try:
            query = session.query(ServiceNote)
            if report_id:
                query = query.filter(ServiceNote.report_id == report_id)
            elif well_id:
                query = query.filter(ServiceNote.well_id == well_id)
            if section_id:
                query = query.filter(ServiceNote.section_id == section_id)
            if note_type:
                query = query.filter(ServiceNote.note_type == note_type)
            notes = query.order_by(ServiceNote.note_number).all()
            return [
                {
                    "id": n.id,
                    "well_id": n.well_id,
                    "section_id": n.section_id,
                    "report_id": n.report_id,
                    "note_number": n.note_number,
                    "note_type": n.note_type,
                    "content": n.content,
                    "priority": n.priority,
                    "status": n.status,
                    "created_at": n.created_at,
                    "updated_at": n.updated_at
                }
                for n in notes
            ]
        except Exception as e:
            logger.error(f"Error getting service notes: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    def delete_service_note(self, note_id: int):
        session = self.create_session()
        try:
            note = session.query(ServiceNote).filter(ServiceNote.id == note_id).first()
            if note:
                session.delete(note)
                session.commit()
                return True
            return False
        except Exception as e:
            session.rollback()
            logger.error(f"Error deleting service note: {e}")
            return False
        finally:
            session.close()

    # ========== Material Request ==========
    def save_material_request(self, request_data: dict):
        session = self.create_session()
        try:
            if request_data.get("id"):
                request = session.query(MaterialRequest).filter(MaterialRequest.id == request_data["id"]).first()
                if request:
                    for key, value in request_data.items():
                        if hasattr(request, key) and key != 'id':
                            setattr(request, key, value)
                    request.updated_at = _now_utc()
                    record_id = request.id
                else:
                    return None
            else:
                request = MaterialRequest(
                    well_id=request_data["well_id"],
                    section_id=request_data.get("section_id"),
                    report_id=request_data.get("report_id"),
                    request_date=request_data["request_date"],
                    requested_items=request_data.get("requested_items", ""),
                    requested_quantity=request_data.get("requested_quantity"),
                    requested_unit=request_data.get("requested_unit", "units"),
                    outstanding_items=request_data.get("outstanding_items", ""),
                    outstanding_quantity=request_data.get("outstanding_quantity"),
                    received_items=request_data.get("received_items", ""),
                    received_quantity=request_data.get("received_quantity"),
                    received_date=request_data.get("received_date"),
                    backload_items=request_data.get("backload_items", ""),
                    backload_quantity=request_data.get("backload_quantity"),
                    backload_date=request_data.get("backload_date"),
                    remarks=request_data.get("remarks", ""),
                    status=request_data.get("status", "Pending"),
                    created_by=request_data.get("created_by")
                )
                session.add(request)
                session.flush()
                record_id = request.id
            session.commit()
            return record_id
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving material request: {e}")
            return None
        finally:
            session.close()

    def get_material_requests(self, well_id: int = None, section_id: int = None, report_id: int = None, status: str = None, start_date=None, end_date=None):
        session = self.create_session()
        try:
            query = session.query(MaterialRequest)
            if report_id:
                query = query.filter(MaterialRequest.report_id == report_id)
            elif well_id:
                query = query.filter(MaterialRequest.well_id == well_id)
            if section_id:
                query = query.filter(MaterialRequest.section_id == section_id)
            if status:
                query = query.filter(MaterialRequest.status == status)
            if start_date:
                query = query.filter(MaterialRequest.request_date >= start_date)
            if end_date:
                query = query.filter(MaterialRequest.request_date <= end_date)
            requests = query.order_by(MaterialRequest.request_date.desc()).all()
            return [
                {
                    "id": r.id,
                    "well_id": r.well_id,
                    "section_id": r.section_id,
                    "report_id": r.report_id,
                    "request_date": r.request_date,
                    "requested_items": r.requested_items,
                    "requested_quantity": r.requested_quantity,
                    "requested_unit": r.requested_unit,
                    "outstanding_items": r.outstanding_items,
                    "outstanding_quantity": r.outstanding_quantity,
                    "received_items": r.received_items,
                    "received_quantity": r.received_quantity,
                    "received_date": r.received_date,
                    "backload_items": r.backload_items,
                    "backload_quantity": r.backload_quantity,
                    "backload_date": r.backload_date,
                    "remarks": r.remarks,
                    "status": r.status,
                    "created_at": r.created_at,
                    "updated_at": r.updated_at
                }
                for r in requests
            ]
        except Exception as e:
            logger.error(f"Error getting material requests: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    def calculate_material_balance(self, well_id: int = None, section_id: int = None, report_id: int = None):
        session = self.create_session()
        try:
            query = session.query(MaterialRequest)
            if report_id:
                query = query.filter(MaterialRequest.report_id == report_id)
            elif well_id:
                query = query.filter(MaterialRequest.well_id == well_id)
            if section_id:
                query = query.filter(MaterialRequest.section_id == section_id)
            requests = query.all()
            from core.cost_semantics import complete_total

            def _total(values):
                values = list(values)
                return complete_total(values) if values else 0.0

            total_requested = _total(r.requested_quantity for r in requests)
            total_received = _total(r.received_quantity for r in requests)
            total_backload = _total(r.backload_quantity for r in requests)
            # An unknown component makes the balance unknown (no partial arithmetic).
            balance = (total_requested - total_received + total_backload
                       if None not in (total_requested, total_received, total_backload) else None)
            return {
                "total_requested": total_requested,
                "total_received": total_received,
                "total_backload": total_backload,
                "balance": balance,
                "request_count": len(requests)
            }
        except Exception as e:
            logger.error(f"Error calculating material balance: {e}")
            return {}
        finally:
            session.close()

    def delete_material_request(self, request_id: int):
        session = self.create_session()
        try:
            request = session.query(MaterialRequest).filter(MaterialRequest.id == request_id).first()
            if request:
                session.delete(request)
                session.commit()
                return True
            return False
        except Exception as e:
            session.rollback()
            logger.error(f"Error deleting material request: {e}")
            return False
        finally:
            session.close()

    # ========== Equipment Log ==========
    def save_equipment_records(self, well_id, report_id, equipment_type, records):
        """Atomic editor snapshot for one report/type, including explicit clear."""
        from core.domain_records import collection_value
        from core.save_outcome import SaveOutcome
        rows = collection_value(records, "equipment")
        with self.session_scope() as session:
            report = session.get(DailyReport, report_id)
            if report is None or report.well_id != well_id:
                raise ValueError("Select an equipment report belonging to this well")
            ids = []
            for row in rows:
                data = dict(row, well_id=well_id, report_id=report_id, equipment_type=equipment_type)
                if data.get("id"):
                    previous = session.get(EquipmentLog, data["id"])
                    if previous is None or (previous.well_id, previous.report_id, previous.equipment_type) != (well_id, report_id, equipment_type):
                        raise ValueError("Equipment ID does not belong to this report/type")
                identity = self.save_equipment_log(data, session=session)
                if identity in ids:
                    raise ValueError("Duplicate equipment identity in editor snapshot")
                ids.append(identity)
            query = session.query(EquipmentLog).filter_by(well_id=well_id, report_id=report_id, equipment_type=equipment_type)
            if ids:
                query = query.filter(~EquipmentLog.id.in_(ids))
            query.delete(synchronize_session=False)
            session.add(AuditLog(action="equipment_edit", entity_type="daily_report", entity_id=report_id,
                                 details=json.dumps({"type": equipment_type, "source": records}, default=str)))
        return SaveOutcome(saved=len(ids))

    def save_equipment_log(self, log_data: dict, session: Optional[Session] = None):
        from core.value_normalizer import ValueNormalizer
        from core.domain_records import optional_date
        if not str((log_data or {}).get("equipment_name") or "").strip():
            raise ValueError("Equipment equipment_name is required")
        log_data = dict(log_data)
        if "hours_worked" in log_data:
            hours = ValueNormalizer.normalize(log_data["hours_worked"], "number")
            if not hours.ok or (hours.value is None and log_data["hours_worked"] not in (None, "")) or (hours.value is not None and hours.value < 0):
                raise ValueError("Equipment hours_worked must be finite and non-negative")
            log_data["hours_worked"] = hours.value
        if "service_date" in log_data:
            log_data["service_date"] = optional_date(log_data["service_date"])
        owns_session = session is None
        session = session or self.create_session()
        try:
            if not log_data.get("id") and log_data.get("report_id"):
                matches = session.query(EquipmentLog).filter_by(well_id=log_data["well_id"], report_id=log_data["report_id"],
                    equipment_type=log_data.get("equipment_type", ""), equipment_name=log_data["equipment_name"],
                    equipment_id=log_data.get("equipment_id", "")).all()
                if len(matches) > 1:
                    raise ValueError("Equipment identity is ambiguous; select the record ID explicitly")
                if matches:
                    log_data["id"] = matches[0].id
            if log_data.get("id"):
                log = session.query(EquipmentLog).filter(EquipmentLog.id == log_data["id"]).first()
                if log:
                    if "well_id" in log_data and log.well_id != log_data["well_id"]:
                        raise ValueError("Equipment ID belongs to another well")
                    for key, value in log_data.items():
                        if hasattr(log, key) and key != 'id':
                            setattr(log, key, value)
                    log.updated_at = _now_utc()
                    record_id = log.id
                else:
                    raise ValueError("Equipment ID does not exist")
            else:
                log = EquipmentLog(
                    well_id=log_data["well_id"],
                    section_id=log_data.get("section_id"),
                    report_id=log_data.get("report_id"),
                    equipment_type=log_data.get("equipment_type", ""),
                    equipment_name=log_data["equipment_name"],
                    equipment_id=log_data.get("equipment_id", ""),
                    manufacturer=log_data.get("manufacturer", ""),
                    serial_number=log_data.get("serial_number", ""),
                    service_date=log_data.get("service_date"),
                    service_type=log_data.get("service_type", ""),
                    service_provider=log_data.get("service_provider", ""),
                    hours_worked=log_data.get("hours_worked"),
                    status=log_data.get("status", "Operational"),
                    notes=log_data.get("notes", ""),
                    created_by=log_data.get("created_by")
                )
                session.add(log)
                session.flush()
                record_id = log.id
            if owns_session:
                session.commit()
            return record_id
        except Exception as e:
            if owns_session:
                session.rollback()
            logger.error(f"Error saving equipment log: {e}")
            raise
        finally:
            if owns_session:
                session.close()

    def get_equipment_logs(self, well_id: int = None, section_id: int = None, report_id: int = None, equipment_type: str = None, status: str = None):
        session = self.create_session()
        try:
            query = session.query(EquipmentLog)
            if report_id:
                query = query.filter(EquipmentLog.report_id == report_id)
            elif well_id:
                query = query.filter(EquipmentLog.well_id == well_id)
            if section_id:
                query = query.filter(EquipmentLog.section_id == section_id)
            if equipment_type:
                query = query.filter(EquipmentLog.equipment_type == equipment_type)
            if status:
                query = query.filter(EquipmentLog.status == status)
            logs = query.order_by(EquipmentLog.service_date.desc()).all()
            return [
                {
                    "id": entry.id,
                    "well_id": entry.well_id,
                    "section_id": entry.section_id,
                    "report_id": entry.report_id,
                    "equipment_type": entry.equipment_type,
                    "equipment_name": entry.equipment_name,
                    "equipment_id": entry.equipment_id,
                    "manufacturer": entry.manufacturer,
                    "serial_number": entry.serial_number,
                    "service_date": entry.service_date,
                    "service_type": entry.service_type,
                    "service_provider": entry.service_provider,
                    "hours_worked": entry.hours_worked,
                    "status": entry.status,
                    "notes": entry.notes,
                    "created_at": entry.created_at,
                    "updated_at": entry.updated_at
                }
                for entry in logs
            ]
        except Exception as e:
            logger.error(f"Error getting equipment logs: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    def get_equipment_summary(self, well_id: int = None, section_id: int = None, report_id: int = None):
        session = self.create_session()
        try:
            query = session.query(EquipmentLog)
            if report_id:
                query = query.filter(EquipmentLog.report_id == report_id)
            elif well_id:
                query = query.filter(EquipmentLog.well_id == well_id)
            if section_id:
                query = query.filter(EquipmentLog.section_id == section_id)
            logs = query.all()
            summary = {
                "total_equipment": len(logs),
                "operational": 0,
                "under_maintenance": 0,
                "out_of_service": 0,
                "total_hours": 0.0,
                "hours_not_recorded": 0,
                "by_type": {}
            }
            for entry in logs:
                if entry.status == "Operational":
                    summary["operational"] += 1
                elif entry.status == "Under Maintenance":
                    summary["under_maintenance"] += 1
                elif entry.status == "Out of Service":
                    summary["out_of_service"] += 1
                # An unknown duration makes the aggregate unknown: it must never
                # read as if that equipment contributed zero hours.
                if entry.hours_worked is None:
                    summary["hours_not_recorded"] += 1
                    summary["total_hours"] = None
                elif summary["total_hours"] is not None:
                    summary["total_hours"] += entry.hours_worked
                eq_type = entry.equipment_type or "Unknown"
                if eq_type not in summary["by_type"]:
                    summary["by_type"][eq_type] = {"count": 0, "operational": 0,
                                                   "total_hours": 0.0,
                                                   "hours_not_recorded": 0}
                summary["by_type"][eq_type]["count"] += 1
                if entry.status == "Operational":
                    summary["by_type"][eq_type]["operational"] += 1
                if entry.hours_worked is None:
                    summary["by_type"][eq_type]["hours_not_recorded"] += 1
                    summary["by_type"][eq_type]["total_hours"] = None
                elif summary["by_type"][eq_type]["total_hours"] is not None:
                    summary["by_type"][eq_type]["total_hours"] += entry.hours_worked
            return summary
        except Exception as e:
            logger.error(f"Error getting equipment summary: {e}")
            return {}
        finally:
            session.close()

    def delete_equipment_log(self, log_id: int):
        session = self.create_session()
        try:
            log = session.query(EquipmentLog).filter(EquipmentLog.id == log_id).first()
            if log:
                session.delete(log)
                session.commit()
                return True
            return False
        except Exception as e:
            session.rollback()
            logger.error(f"Error deleting equipment log: {e}")
            return False
        finally:
            session.close()

    # ========== Seven Days Lookahead ==========
    def save_lookahead_records(self, well_id, report_id, records):
        """Persist an explicit planning editor snapshot, never guessed dates.

        Stable IDs preserve rows/dates/actuals; invalid rows inhibit deletion.
        Valid rows save independently, unexpected failures roll back the batch.
        """
        from core.domain_records import collection_value, optional_date
        from core.save_outcome import SaveOutcome, SaveIssue
        result, accepted = SaveOutcome(), []
        for index, source in enumerate(collection_value(records, "lookahead"), 1):
            row = dict(source)
            try:
                row["plan_date"] = optional_date(row.get("plan_date"))
                if row["plan_date"] is None:
                    raise ValueError("plan_date is required; supply the planned date")
                if not str(row.get("activity") or "").strip():
                    raise ValueError("activity is required")
                if row.get("day_number") is not None:
                    row["day_number"] = int(row["day_number"])
                accepted.append(row)
            except (ValueError, TypeError) as exc:
                result.issues.append(SaveIssue("Lookahead", str(exc), status="INVALID_SOURCE", row=index,
                                              corrective_action="Correct this plan row and save again; no existing rows were deleted."))
        with self.session_scope() as session:
            report = session.get(DailyReport, report_id)
            if report is None or report.well_id != well_id:
                raise ValueError("Planning report does not belong to the selected well")
            ids = []
            for row in accepted:
                if row.get("id"):
                    previous = session.get(SevenDaysLookahead, row["id"])
                    if previous is None or previous.report_id != report_id or previous.well_id != well_id:
                        raise ValueError("Lookahead ID does not belong to this report")
                row.update(well_id=well_id, report_id=report_id)
                ids.append(self._save_atomic(session, SevenDaysLookahead, row))
                result.saved += 1
            if not result.issues:
                query = session.query(SevenDaysLookahead).filter_by(well_id=well_id, report_id=report_id)
                if ids:
                    query = query.filter(~SevenDaysLookahead.id.in_(ids))
                query.delete(synchronize_session=False)
            session.add(AuditLog(action="lookahead_edit", entity_type="daily_report", entity_id=report_id,
                                 details=json.dumps({"source": records, "result": result.to_dict()}, default=str)))
        return result

    def save_seven_days_lookahead(self, lookahead_data: dict):
        """
        ✅ FIX: حذف import PySide از داخل تابع دیتابیس
        تبدیل‌های نوع در لایه UI انجام می‌شوند.
        """
        session = self.create_session()
        try:
            from datetime import datetime, date

            def _to_python_date(val):
                """تبدیل ایمن به Python date"""
                if val is None:
                    return None
                if isinstance(val, date):
                    return val
                if isinstance(val, str):
                    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y"):
                        try:
                            return datetime.strptime(val, fmt).date()
                        except ValueError:  # silent-ok: try the next accepted date format
                            continue
                return None

            def _to_python_datetime(val):
                """تبدیل ایمن به Python datetime"""
                if val is None:
                    return None
                if isinstance(val, datetime):
                    return val
                if isinstance(val, str):
                    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
                        try:
                            return datetime.strptime(val, fmt)
                        except ValueError:  # silent-ok: try the next accepted date format
                            continue
                return None

            raw_plan_date = lookahead_data.get("plan_date")
            plan_date = _to_python_date(raw_plan_date)
            if raw_plan_date not in (None, "") and plan_date is None:
                logger.error("Invalid plan_date for SevenDaysLookahead")
                return None
            actual_start = _to_python_datetime(lookahead_data.get("actual_start"))
            actual_end = _to_python_datetime(lookahead_data.get("actual_end"))

            record_id = lookahead_data.get("id")
            if record_id:
                plan = session.query(SevenDaysLookahead).filter(
                    SevenDaysLookahead.id == record_id
                ).first()
                if plan:
                    plan.well_id = lookahead_data.get("well_id", plan.well_id)
                    plan.section_id = lookahead_data.get("section_id", plan.section_id)
                    plan.report_id = lookahead_data.get("report_id", plan.report_id)
                    if plan_date is not None:
                        plan.plan_date = plan_date
                    plan.day_number = lookahead_data.get("day_number", plan.day_number)
                    plan.activity = lookahead_data.get("activity", plan.activity)
                    plan.tools = lookahead_data.get("tools", plan.tools)
                    plan.responsible = lookahead_data.get("responsible", plan.responsible)
                    plan.remarks = lookahead_data.get("remarks", plan.remarks)
                    plan.status = lookahead_data.get("status", plan.status)
                    plan.priority = lookahead_data.get("priority", plan.priority)
                    plan.progress_percentage = lookahead_data.get(
                        "progress_percentage", plan.progress_percentage
                    )
                    if actual_start is not None:
                        plan.actual_start = actual_start
                    if actual_end is not None:
                        plan.actual_end = actual_end
                    plan.updated_at = _now_utc()
                    session.commit()
                    return record_id
                else:
                    logger.error(f"SevenDaysLookahead id={record_id} not found")
                    return None

            well_id = lookahead_data.get("well_id")
            if not well_id:
                logger.error("well_id is required for SevenDaysLookahead")
                return None
            if plan_date is None:
                logger.error("plan_date is required for a new SevenDaysLookahead")
                return None

            new_plan = SevenDaysLookahead(
                well_id=well_id,
                section_id=lookahead_data.get("section_id"),
                report_id=lookahead_data.get("report_id"),
                plan_date=plan_date,
                day_number=lookahead_data.get("day_number", 1),
                activity=lookahead_data.get("activity", ""),
                tools=lookahead_data.get("tools", ""),
                responsible=lookahead_data.get("responsible", ""),
                remarks=lookahead_data.get("remarks", ""),
                status=lookahead_data.get("status", "Planned"),
                priority=lookahead_data.get("priority", "Normal"),
                progress_percentage=lookahead_data.get("progress_percentage"),
                actual_start=actual_start,
                actual_end=actual_end,
                created_by=lookahead_data.get("created_by"),
                created_at=_now_utc(),
                updated_at=_now_utc()
            )
            session.add(new_plan)
            session.commit()
            return new_plan.id

        except Exception as e:
            session.rollback()
            logger.error(f"Error saving seven days lookahead: {e}")
            return None
        finally:
            session.close()
            
    def get_seven_days_lookahead(self, well_id: int = None, section_id: int = None, start_date: date = None, end_date: date = None, report_id: int = None):
        session = self.create_session()
        try:
            query = session.query(SevenDaysLookahead)
            if report_id:
                query = query.filter(SevenDaysLookahead.report_id == report_id)
            elif well_id:
                query = query.filter(SevenDaysLookahead.well_id == well_id)
            if section_id:
                query = query.filter(SevenDaysLookahead.section_id == section_id)
            if start_date:
                query = query.filter(SevenDaysLookahead.plan_date >= start_date)
            if end_date:
                query = query.filter(SevenDaysLookahead.plan_date <= end_date)
            plans = query.order_by(SevenDaysLookahead.plan_date, SevenDaysLookahead.day_number).all()
            return [
                {
                    "id": p.id,
                    "well_id": p.well_id,
                    "section_id": p.section_id,
                    "report_id": p.report_id,
                    "plan_date": p.plan_date,
                    "day_number": p.day_number,
                    "activity": p.activity,
                    "tools": p.tools,
                    "responsible": p.responsible,
                    "remarks": p.remarks,
                    "status": p.status,
                    "progress_percentage": p.progress_percentage,
                    "actual_start": p.actual_start,
                    "actual_end": p.actual_end,
                    "created_at": p.created_at,
                    "updated_at": p.updated_at
                }
                for p in plans
            ]
        except Exception as e:
            logger.error(f"Error getting seven days lookahead: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    # ========== NPT Report ==========
    def save_npt_report(self, npt_data: dict, session: Optional[Session] = None):
        owns_session = session is None
        session = session or self.create_session()
        try:
            npt_data = dict(npt_data)
            if not npt_data.get("id") and npt_data.get("report_id"):
                existing = session.query(NPTReport).filter_by(report_id=npt_data["report_id"], start_time=npt_data["start_time"], end_time=npt_data["end_time"]).first()
                if existing:
                    npt_data["id"] = existing.id
            if npt_data.get("id"):
                report = session.query(NPTReport).filter(NPTReport.id == npt_data["id"]).first()
                if report:
                    for key, value in npt_data.items():
                        if hasattr(report, key) and key != 'id':
                            setattr(report, key, value)
                    report.updated_at = _now_utc()
                    record_id = report.id
                else:
                    return None
            else:
                report = NPTReport(
                    well_id=npt_data["well_id"],
                    section_id=npt_data.get("section_id"),
                    report_id=npt_data.get("report_id"),
                    npt_date=npt_data["npt_date"],
                    start_time=npt_data["start_time"],
                    end_time=npt_data["end_time"],
                    duration_hours=npt_data["duration_hours"],
                    npt_category=npt_data["npt_category"],
                    npt_code=npt_data["npt_code"],
                    npt_description=npt_data["npt_description"],
                    responsible_party=npt_data.get("responsible_party", ""),
                    cost_impact=npt_data.get("cost_impact"),
                    status=npt_data.get("status", "Active"),
                    created_by=npt_data.get("created_by")
                )
                session.add(report)
                session.flush()
                record_id = report.id
            session.flush()
            if owns_session:
                session.commit()
            return record_id
        except Exception as e:
            if not owns_session:
                raise
            session.rollback()
            logger.error(f"Error saving NPT report: {e}")
            return None
        finally:
            if owns_session:
                session.close()

    def get_npt_reports(self, well_id: int = None, start_date: date = None, end_date: date = None, npt_code: str = None, report_id: int = None):
        session = self.create_session()
        try:
            query = session.query(NPTReport)
            if report_id:
                query = query.filter(NPTReport.report_id == report_id)
            elif well_id:
                query = query.filter(NPTReport.well_id == well_id)
            if start_date:
                query = query.filter(NPTReport.npt_date >= start_date)
            if end_date:
                query = query.filter(NPTReport.npt_date <= end_date)
            if npt_code:
                query = query.filter(NPTReport.npt_code == npt_code)
            reports = query.order_by(NPTReport.npt_date.desc(), NPTReport.start_time).all()
            return [
                {
                    "id": r.id,
                    "well_id": r.well_id,
                    "section_id": r.section_id,
                    "report_id": r.report_id,
                    "npt_date": r.npt_date,
                    "start_time": r.start_time.strftime("%H:%M") if r.start_time else "",
                    "end_time": r.end_time.strftime("%H:%M") if r.end_time else "",
                    "duration_hours": r.duration_hours,
                    "npt_category": r.npt_category,
                    "npt_code": r.npt_code,
                    "npt_description": r.npt_description,
                    "responsible_party": r.responsible_party,
                    "cost_impact": r.cost_impact,
                    "status": r.status,
                    "created_at": r.created_at,
                    "updated_at": r.updated_at
                }
                for r in reports
            ]
        except Exception as e:
            logger.error(f"Error getting NPT reports: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    def calculate_npt_statistics(self, well_id: int = None, start_date: date = None, end_date: date = None, report_id: int = None):
        session = self.create_session()
        try:
            query = session.query(NPTReport)
            if report_id:
                query = query.filter(NPTReport.report_id == report_id)
            elif well_id:
                query = query.filter(NPTReport.well_id == well_id)
            if start_date:
                query = query.filter(NPTReport.npt_date >= start_date)
            if end_date:
                query = query.filter(NPTReport.npt_date <= end_date)
            reports = query.all()
            from core.cost_semantics import complete_total

            def _total(values):
                values = list(values)
                return complete_total(values) if values else 0.0

            total_npt_hours = _total(r.duration_hours for r in reports)
            total_npt_events = len(reports)
            grouped_cat, grouped_code = {}, {}
            for r in reports:
                grouped_cat.setdefault(r.npt_category or "Unknown", []).append(r.duration_hours)
                grouped_code.setdefault(r.npt_code or "Unknown", []).append(r.duration_hours)
            # A category/code total with an unrecorded duration is unknown, and so is
            # an average over an incomplete set (never a lower number).
            category_stats = {cat: _total(values) for cat, values in grouped_cat.items()}
            code_stats = {code: _total(values) for code, values in grouped_code.items()}
            return {
                "total_npt_hours": total_npt_hours,
                "total_npt_events": total_npt_events,
                "average_npt_per_event": (0 if total_npt_events == 0 else
                                          (None if total_npt_hours is None
                                           else total_npt_hours / total_npt_events)),
                "category_stats": category_stats,
                "code_stats": code_stats,
                "reports": len(reports)
            }
        except Exception as e:
            logger.error(f"Error calculating NPT statistics: {e}")
            return {}
        finally:
            session.close()

    # ========== Activity Code ==========
    def save_activity_code(self, code_data: dict):
        session = self.create_session()
        try:
            existing = session.query(ActivityCode).filter(
                ActivityCode.well_id == code_data["well_id"],
                ActivityCode.main_phase == code_data["main_phase"],
                ActivityCode.main_code == code_data["main_code"],
                ActivityCode.sub_code == code_data["sub_code"]
            ).first()
            if existing:
                for key, value in code_data.items():
                    if hasattr(existing, key) and key not in ['id', 'well_id']:
                        setattr(existing, key, value)
                existing.updated_at = _now_utc()
                record_id = existing.id
            else:
                code = ActivityCode(
                    well_id=code_data["well_id"],
                    main_phase=code_data["main_phase"],
                    main_code=code_data["main_code"],
                    sub_code=code_data["sub_code"],
                    code_name=code_data["code_name"],
                    code_description=code_data.get("code_description", ""),
                    is_productive=code_data.get("is_productive", True),
                    is_npt=code_data.get("is_npt", False),
                    color_code=code_data.get("color_code", "#0078D4"),
                    created_by=code_data.get("created_by")
                )
                session.add(code)
                session.flush()
                record_id = code.id
            session.commit()
            return record_id
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving activity code: {e}")
            return None
        finally:
            session.close()

    def get_activity_codes(self, well_id: int = None, main_phase: str = None):
        session = self.create_session()
        try:
            query = session.query(ActivityCode)
            if well_id:
                query = query.filter(ActivityCode.well_id == well_id)
            if main_phase:
                query = query.filter(ActivityCode.main_phase == main_phase)
            codes = query.order_by(ActivityCode.main_phase, ActivityCode.main_code, ActivityCode.sub_code).all()
            return [
                {
                    "id": c.id,
                    "well_id": c.well_id,
                    "main_phase": c.main_phase,
                    "main_code": c.main_code,
                    "sub_code": c.sub_code,
                    "code_name": c.code_name,
                    "code_description": c.code_description,
                    "is_productive": c.is_productive,
                    "is_npt": c.is_npt,
                    "color_code": c.color_code,
                    "usage_count": c.usage_count,
                    "total_hours": c.total_hours,
                    "last_used": c.last_used,
                    "created_at": c.created_at,
                    "updated_at": c.updated_at
                }
                for c in codes
            ]
        except Exception as e:
            logger.error(f"Error getting activity codes: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    def update_code_usage(self, well_id: int, code_data: list, session: Optional[Session] = None):
        owns_session = session is None
        session = session or self.create_session()
        try:
            for usage in code_data:
                code = session.query(ActivityCode).filter(
                    ActivityCode.well_id == well_id,
                    ActivityCode.sub_code == usage["sub_code"]
                ).first()
                if code:
                    code.usage_count = usage.get("count", 0)
                    code.total_hours = usage.get("hours", 0.0)
                    code.last_used = usage.get("last_used", code.last_used)
                    code.updated_at = _now_utc()
            session.flush()
            if owns_session:
                session.commit()
            return True
        except Exception as e:
            if not owns_session:
                raise
            session.rollback()
            logger.error(f"Error updating code usage: {e}")
            return False
        finally:
            if owns_session:
                session.close()

    # ========== Time Depth Data ==========
    def save_time_depth_data(self, data: dict, session: Optional[Session] = None):
        owns_session = session is None
        session = session or self.create_session()
        try:
            point = TimeDepthData(
                well_id=data["well_id"],
                section_id=data.get("section_id"),
                report_id=data.get("report_id"),
                timestamp=data["timestamp"],
                depth=data["depth"],
                activity_code=data.get("activity_code"),
                rop=data.get("rop"),
                wob=data.get("wob"),
                rpm=data.get("rpm"),
                torque=data.get("torque"),
                cumulative_time=data.get("cumulative_time"),
                daily_progress=data.get("daily_progress"),
                created_by=data.get("created_by")
            )
            existing = session.query(TimeDepthData).filter_by(report_id=data.get("report_id"), well_id=data["well_id"], timestamp=data["timestamp"]).first()
            if existing:
                for key in data:
                    if key not in {"id", "well_id", "report_id"} and hasattr(existing, key):
                        setattr(existing, key, data[key])
                point = existing
            else:
                session.add(point)
            session.flush()
            if owns_session:
                session.commit()
            return point.id
        except Exception as e:
            if not owns_session:
                raise
            session.rollback()
            logger.error(f"Error saving time depth data: {e}")
            return None
        finally:
            if owns_session:
                session.close()

    def get_time_depth_data(self, well_id: int = None, report_id: int = None, start_date=None, end_date=None, min_depth=None, max_depth=None):
        session = self.create_session()
        try:
            query = session.query(TimeDepthData)
            if report_id:
                query = query.filter(TimeDepthData.report_id == report_id)
            elif well_id:
                query = query.filter(TimeDepthData.well_id == well_id)
            if start_date:
                query = query.filter(TimeDepthData.timestamp >= start_date)
            if end_date:
                query = query.filter(TimeDepthData.timestamp <= end_date)
            if min_depth:
                query = query.filter(TimeDepthData.depth >= min_depth)
            if max_depth:
                query = query.filter(TimeDepthData.depth <= max_depth)
            data = query.order_by(TimeDepthData.timestamp).all()
            return [
                {
                    "id": d.id,
                    "timestamp": d.timestamp,
                    "depth": d.depth,
                    "activity_code": d.activity_code,
                    "rop": d.rop,
                    "wob": d.wob,
                    "rpm": d.rpm,
                    "torque": d.torque,
                    "cumulative_time": d.cumulative_time,
                    "daily_progress": d.daily_progress
                }
                for d in data
            ]
        except Exception as e:
            logger.error(f"Error getting time depth data: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    # ========== ROP Analysis ==========
    def save_rop_analysis(self, analysis_data: dict):
        session = self.create_session()
        try:
            analysis = ROPAnalysis(
                well_id=analysis_data["well_id"],
                section_id=analysis_data.get("section_id"),
                report_id=analysis_data.get("report_id"),
                analysis_date=analysis_data["analysis_date"],
                start_depth=analysis_data["start_depth"],
                end_depth=analysis_data["end_depth"],
                avg_rop=analysis_data.get("avg_rop"),
                max_rop=analysis_data.get("max_rop"),
                min_rop=analysis_data.get("min_rop"),
                rop_std_dev=analysis_data.get("rop_std_dev"),
                formation_type=analysis_data.get("formation_type"),
                bit_type=analysis_data.get("bit_type"),
                hydraulics_efficiency=analysis_data.get("hydraulics_efficiency"),
                drill_string_config=analysis_data.get("drill_string_config"),
                rop_chart_data=analysis_data.get("rop_chart_data"),
                depth_chart_data=analysis_data.get("depth_chart_data"),
                recommendations=analysis_data.get("recommendations"),
                efficiency_score=analysis_data.get("efficiency_score"),
                created_by=analysis_data.get("created_by")
            )
            session.add(analysis)
            session.commit()
            return analysis.id
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving ROP analysis: {e}")
            return None
        finally:
            session.close()

    def get_rop_analysis(self, well_id: int = None, start_date: date = None, end_date: date = None, report_id: int = None):
        session = self.create_session()
        try:
            query = session.query(ROPAnalysis)
            if report_id:
                query = query.filter(ROPAnalysis.report_id == report_id)
            elif well_id:
                query = query.filter(ROPAnalysis.well_id == well_id)
            if start_date:
                query = query.filter(ROPAnalysis.analysis_date >= start_date)
            if end_date:
                query = query.filter(ROPAnalysis.analysis_date <= end_date)
            analyses = query.order_by(ROPAnalysis.analysis_date.desc()).all()
            return [
                {
                    "id": a.id,
                    "well_id": a.well_id,
                    "section_id": a.section_id,
                    "report_id": a.report_id,
                    "analysis_date": a.analysis_date,
                    "start_depth": a.start_depth,
                    "end_depth": a.end_depth,
                    "avg_rop": a.avg_rop,
                    "max_rop": a.max_rop,
                    "min_rop": a.min_rop,
                    "rop_std_dev": a.rop_std_dev,
                    "formation_type": a.formation_type,
                    "bit_type": a.bit_type,
                    "hydraulics_efficiency": a.hydraulics_efficiency,
                    "drill_string_config": a.drill_string_config,
                    "efficiency_score": a.efficiency_score,
                    "recommendations": a.recommendations,
                    "created_at": a.created_at,
                    "updated_at": a.updated_at
                }
                for a in analyses
            ]
        except Exception as e:
            logger.error(f"Error getting ROP analysis: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()


    def generate_time_depth_chart_data(self, well_id: int):
        session = self.create_session()
        try:
            reports = session.query(DailyReport).filter_by(well_id=well_id)\
                             .order_by(DailyReport.report_date).all()
            data = {
                "timestamps": [],
                "depths": [],
                "rop": [],
                "data_points": 0
            }
            for r in reports:
                # A missing depth/ROP is not a zero data point: skip the pair so the
                # chart shows a gap instead of an invented value (arrays stay aligned).
                if r.report_date and r.depth_2400 is not None and r.rop_meter is not None:
                    data["timestamps"].append(
                        datetime.combine(r.report_date, datetime.min.time())
                    )
                    data["depths"].append(r.depth_2400)
                    data["rop"].append(r.rop_meter)
            data["data_points"] = len(data["timestamps"])
            return data if data["data_points"] > 0 else None
        except Exception as e:
            logger.error(f"Error generating time-depth chart: {e}")
            return None
        finally:
            session.close()

    def generate_rop_chart_data(self, well_id: int, section_id: int = None):
        session = self.create_session()
        try:
            query = session.query(DrillingParameters).filter(
                DrillingParameters.well_id == well_id
            )
            if section_id:
                # اصلاح: join صحیح
                query = query.join(
                    DailyReport, DrillingParameters.report_id == DailyReport.id
                ).filter(DailyReport.section_id == section_id)

            params = query.order_by(DrillingParameters.report_date).all()
            data = {
                "timestamps": [],
                "rop": [],
                "wob": [],
                "rpm": [],
                "depths": [],
                "data_points": 0
            }
            for p in params:
                # Unrecorded parameters are gaps, never 0 data points (a 0 WOB point
                # would read as a real slack-off). None keeps the arrays aligned.
                if p.report_date and p.avg_rop is not None and p.depth_out is not None:
                    mid_wob = ((p.wob_min + p.wob_max) / 2
                               if p.wob_min is not None and p.wob_max is not None else None)
                    mid_rpm = ((p.rpm_min + p.rpm_max) / 2
                               if p.rpm_min is not None and p.rpm_max is not None else None)
                    data["timestamps"].append(datetime.combine(p.report_date, datetime.min.time()))
                    data["rop"].append(p.avg_rop)
                    data["wob"].append(mid_wob)
                    data["rpm"].append(mid_rpm)
                    data["depths"].append(p.depth_out)
            data["data_points"] = len(data["timestamps"])
            return data if data["data_points"] > 0 else None
        except Exception as e:
            logger.error(f"Error generating ROP chart: {e}")
            return None
        finally:
            session.close()



    def auto_update_from_daily_report(self, report_id: int, session: Optional[Session] = None):
        owns_session = session is None
        session = session or self.create_session()
        try:
            report = session.query(DailyReport).filter(DailyReport.id == report_id).first()
            if not report:
                return False

            # Track only our own derived records. Never delete manual rows
            # based merely on matching timestamps or an empty source report.
            prior = session.query(AuditLog).filter_by(action="daily_derived", entity_type="daily_report", entity_id=report_id).order_by(AuditLog.id.desc()).first()
            previous = json.loads(prior.details) if prior else {}
            generated = {"npt_ids": [], "time_depth_ids": []}

            # NPT from time logs
            npt_logs = session.query(TimeLog24H).filter(
                TimeLog24H.report_id == report_id,
                TimeLog24H.is_npt == True  # noqa: E712 - SQLAlchemy column expression (SQL `= 1`); .is_(True) would change the SQL
            ).all()
            unrecorded_npt = 0
            for log in npt_logs:
                if log.duration is None:
                    # NPTReport.duration_hours is NOT NULL, so a row cannot carry
                    # "unknown". Deriving one with 0 h would state a duration the
                    # operator never recorded, so the source log is left underived.
                    unrecorded_npt += 1
                    continue
                # Preserve the source attribution: when the NPT row names a
                # company (contractor column), keep it as responsible party
                # instead of a generic placeholder.
                responsible = (log.contractor or "").strip() or None
                npt_data = {
                    "well_id": report.well_id,
                    "section_id": report.section_id,
                    "report_id": report_id,
                    "npt_date": report.report_date,
                    "start_time": log.time_from,
                    "end_time": log.time_to,
                    "duration_hours": log.duration,
                    "npt_category": "Daily Report",
                    "npt_code": log.main_code or "NPT",
                    "npt_description": log.activity_description or "NPT from daily report",
                    "responsible_party": responsible,
                    "status": "Active"
                }
                generated["npt_ids"].append(self.save_npt_report(npt_data, session=session))

            # Update activity code usage
            all_logs = session.query(TimeLog24H).join(DailyReport).filter(DailyReport.well_id == report.well_id).all()
            code_usage = {}
            for log in all_logs:
                code = log.main_code
                if not code:
                    continue
                code_usage.setdefault(code, {"count": 0, "hours": 0, "last_used": None,
                                             "unrecorded_hours": 0})
                used_on = session.get(DailyReport, log.report_id).report_date
                if used_on and (code_usage[code]["last_used"] is None or used_on > code_usage[code]["last_used"]):
                    code_usage[code]["last_used"] = used_on
                code_usage[code]["count"] += 1
                if log.duration is None:
                    code_usage[code]["unrecorded_hours"] += 1
                else:
                    code_usage[code]["hours"] += log.duration
            # These are aggregates, not additive counters. Reset disappeared
            # codes as well, including when the final source row is removed.
            session.query(ActivityCode).filter_by(well_id=report.well_id).update({"usage_count": 0, "total_hours": 0.0, "last_used": None}, synchronize_session=False)
            if unrecorded_npt:
                logger.warning("Derived NPT skipped for %s log(s) with no recorded duration "
                               "in report %s (unknown duration cannot be stored)",
                               unrecorded_npt, report_id)
            # A code whose hours are incomplete reports unknown (NULL), never a subtotal.
            usage_list = [
                {"sub_code": code,
                 **{**data, "hours": None if data["unrecorded_hours"] else data["hours"]}}
                for code, data in code_usage.items()
            ]
            if usage_list:
                self.update_code_usage(report.well_id, usage_list, session=session)

            # Time vs Depth
            if report.depth_2400 is not None and report.report_date:
                generated["time_depth_ids"].append(self.save_time_depth_data({
                    "well_id": report.well_id,
                    "section_id": report.section_id,
                    "report_id": report_id,
                    "timestamp": datetime.combine(report.report_date, datetime.min.time()),
                    "depth": report.depth_2400,
                    "daily_progress": report.depth_2400 - report.depth_0000 if report.depth_0000 is not None else None,
                }, session=session))

            for key, model in (("npt_ids", NPTReport), ("time_depth_ids", TimeDepthData)):
                stale = set(previous.get(key, [])) - set(generated[key])
                if stale:
                    session.query(model).filter(model.report_id == report_id, model.id.in_(stale)).delete(synchronize_session=False)
            session.add(AuditLog(action="daily_derived", entity_type="daily_report", entity_id=report_id, details=json.dumps(generated)))
            session.flush()
            if owns_session:
                session.commit()
            return True
        except Exception as e:
            if not owns_session:
                raise
            session.rollback()
            logger.error(f"Error auto-updating from daily report: {e}")
            return False
        finally:
            if owns_session:
                session.close()

    # ========== Export Templates ==========
    def save_export_template(self, template_data: dict):
        session = self.create_session()
        try:
            if template_data.get("id"):
                template = session.query(ExportTemplate).filter(ExportTemplate.id == template_data["id"]).first()
                if template:
                    for key, value in template_data.items():
                        if hasattr(template, key) and key != 'id':
                            setattr(template, key, value)
                    template.updated_at = _now_utc()
                    record_id = template.id
                else:
                    return None
            else:
                template = ExportTemplate(**template_data)
                session.add(template)
                session.flush()
                record_id = template.id
            session.commit()
            return record_id
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving export template: {e}")
            return None
        finally:
            session.close()

    def get_export_templates(self, template_type: str = None, created_by: int = None):
        session = self.create_session()
        try:
            query = session.query(ExportTemplate)
            if template_type:
                query = query.filter(ExportTemplate.template_type == template_type)
            if created_by:
                query = query.filter(
                    (ExportTemplate.created_by == created_by) |
                    (ExportTemplate.is_shared == True)  # noqa: E712 - SQLAlchemy column expression (SQL `= 1`); .is_(True) would change the SQL
                )
            templates = query.order_by(ExportTemplate.is_default.desc(), ExportTemplate.updated_at.desc()).all()
            return [
                {
                    "id": t.id,
                    "name": t.name,
                    "template_type": t.template_type,
                    "description": t.description,
                    "well_selection": t.well_selection,
                    "report_selection": t.report_selection,
                    "date_range": t.date_range,
                    "format_settings": t.format_settings,
                    "options": t.options,
                    "layout_config": t.layout_config,
                    "styling": t.styling,
                    "headers_footers": t.headers_footers,
                    "is_default": t.is_default,
                    "is_shared": t.is_shared,
                    "shared_with": t.shared_with,
                    "created_at": t.created_at,
                    "updated_at": t.updated_at,
                    "created_by": t.created_by
                }
                for t in templates
            ]
        except Exception as e:
            logger.error(f"Error getting export templates: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    def get_export_template_by_id(self, template_id: int):
        session = self.create_session()
        try:
            template = session.query(ExportTemplate).filter(ExportTemplate.id == template_id).first()
            if template:
                return {
                    "id": template.id,
                    "name": template.name,
                    "template_type": template.template_type,
                    "description": template.description,
                    "well_selection": template.well_selection,
                    "report_selection": template.report_selection,
                    "date_range": template.date_range,
                    "format_settings": template.format_settings,
                    "options": template.options,
                    "layout_config": template.layout_config,
                    "styling": template.styling,
                    "headers_footers": template.headers_footers,
                    "is_default": template.is_default,
                    "is_shared": template.is_shared,
                    "shared_with": template.shared_with,
                    "created_at": template.created_at,
                    "updated_at": template.updated_at,
                    "created_by": template.created_by
                }
            return None
        except Exception as e:
            logger.error(f"Error getting export template: {e}")
            return None
        finally:
            session.close()

    def delete_export_template(self, template_id: int) -> bool:
        try:
            with self.session_scope() as session:
                template = session.query(ExportTemplate).filter(
                    ExportTemplate.id == template_id
                ).first()
                if template:
                    session.delete(template)
                    return True
                return False
        except Exception as e:
            logger.error(f"Error deleting export template: {e}")
            return False
            
    def set_default_template(self, template_id: int, template_type: str):
        session = self.create_session()
        try:
            session.query(ExportTemplate).filter(
                ExportTemplate.template_type == template_type,
                ExportTemplate.is_default == True  # noqa: E712 - SQLAlchemy column expression (SQL `= 1`); .is_(True) would change the SQL
            ).update({"is_default": False})
            template = session.query(ExportTemplate).filter(ExportTemplate.id == template_id).first()
            if template:
                template.is_default = True
                template.updated_at = _now_utc()
                session.commit()
                return True
            return False
        except Exception as e:
            session.rollback()
            logger.error(f"Error setting default template: {e}")
            return False
        finally:
            session.close()

    def get_bit_report(self, well_id: int, report_id: int = None):
        session = self.create_session()
        try:
            query = session.query(BitReport).filter(BitReport.well_id == well_id)
            if report_id:
                query = query.filter(BitReport.report_id == report_id)
            report = query.order_by(BitReport.report_date.desc()).first()
            if report:
                return {
                    "id": report.id,
                    "well_id": report.well_id,
                    "report_id": report.report_id,
                    "report_date": report.report_date,
                    "report_name": report.report_name,
                    "bit_records_json": report.bit_records_json,
                    "created_at": report.created_at,
                    "updated_at": report.updated_at
                }
            return None
        finally:
            session.close()
            
    # ==================== Procedure Methods ====================

    def save_procedure(self, data: dict) -> int:
        """ذخیره یا آپدیت پروسیجر"""
        session = self.create_session()
        try:
            if data.get('id'):
                proc = session.query(OperationalProcedure).filter(
                    OperationalProcedure.id == data['id']
                ).first()
                if proc:
                    for key, value in data.items():
                        if key != 'id' and hasattr(proc, key):
                            setattr(proc, key, value)
                    proc.updated_at = _now_utc()
            else:
                proc = OperationalProcedure(**{
                    k: v for k, v in data.items() 
                    if hasattr(OperationalProcedure, k)
                })
                session.add(proc)
            
            session.flush()
            proc_id = proc.id
            session.commit()
            return proc_id
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving procedure: {e}")
            return None
        finally:
            session.close()

    def get_procedures_by_well(self, well_id: int) -> list:
        """دریافت همه پروسیجرهای یک چاه"""
        session = self.create_session()
        try:
            procs = session.query(OperationalProcedure).filter(
                OperationalProcedure.well_id == well_id
            ).order_by(OperationalProcedure.created_at.desc()).all()
            
            return [{
                "id": p.id,
                "title": p.title,
                "procedure_type": p.procedure_type,
                "revision": p.revision,
                "revision_date": p.revision_date,
                "status": p.status,
                "prepared_by": p.prepared_by,
                "approved_by": p.approved_by,
                "created_at": p.created_at,
            } for p in procs]
        except Exception as e:
            logger.error(f"Error getting procedures: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    def get_procedure_by_id(self, proc_id: int) -> dict:
        """دریافت کامل یک پروسیجر"""
        session = self.create_session()
        try:
            p = session.query(OperationalProcedure).filter(
                OperationalProcedure.id == proc_id
            ).first()
            if not p:
                return None
            
            return {
                "id": p.id,
                "well_id": p.well_id,
                "section_id": p.section_id,
                "title": p.title,
                "procedure_type": p.procedure_type,
                "revision": p.revision,
                "revision_date": p.revision_date,
                "rig_name": p.rig_name,
                "well_name": p.well_name,
                "field_name": p.field_name,
                "status": p.status,
                "prepared_by": p.prepared_by,
                "checked_by": p.checked_by,
                "approved_by": p.approved_by,
                "objective": p.objective,
                "hse_focus": p.hse_focus,
                "general_notes": p.general_notes,
                "created_at": p.created_at,
            }
        except Exception as e:
            logger.error(f"Error getting procedure: {e}")
            return None
        finally:
            session.close()

    def delete_procedure(self, proc_id: int) -> bool:
        session = self.create_session()
        try:
            p = session.query(OperationalProcedure).filter(
                OperationalProcedure.id == proc_id
            ).first()
            if p:
                session.delete(p)
                session.commit()
                return True
            return False
        except Exception as e:
            session.rollback()
            logger.error(f"Error deleting procedure: {e}")
            return False
        finally:
            session.close()

    # -------- Steps --------
    def save_procedure_steps(self, proc_id: int, steps: list) -> bool:
        session = self.create_session()
        try:
            # حذف مراحل قبلی
            session.query(ProcedureStep).filter(
                ProcedureStep.procedure_id == proc_id
            ).delete()
            
            for i, step in enumerate(steps):
                s = ProcedureStep(
                    procedure_id=proc_id,
                    step_number=i + 1,
                    activity_description=step.get('activity_description', ''),
                    parallel_activities=step.get('parallel_activities', ''),
                    caution_notes=step.get('caution_notes', ''),
                    is_completed=step.get('is_completed', False),
                    completed_by=step.get('completed_by', ''),
                    remarks=step.get('remarks', ''),
                )
                session.add(s)
            
            session.commit()
            return True
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving steps: {e}")
            return False
        finally:
            session.close()

    def get_procedure_steps(self, proc_id: int) -> list:
        session = self.create_session()
        try:
            steps = session.query(ProcedureStep).filter(
                ProcedureStep.procedure_id == proc_id
            ).order_by(ProcedureStep.step_number).all()
            
            return [{
                "id": s.id,
                "step_number": s.step_number,
                "activity_description": s.activity_description,
                "parallel_activities": s.parallel_activities,
                "caution_notes": s.caution_notes,
                "is_completed": s.is_completed,
                "completed_by": s.completed_by,
                "completed_at": s.completed_at,
                "remarks": s.remarks,
            } for s in steps]
        except Exception as e:
            logger.error(f"Error getting steps: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    def update_step_completion(self, step_id: int, is_completed: bool, 
                                completed_by: str = "") -> bool:
        session = self.create_session()
        try:
            step = session.query(ProcedureStep).filter(
                ProcedureStep.id == step_id
            ).first()
            if step:
                step.is_completed = is_completed
                step.completed_by = completed_by
                step.completed_at = _now_utc() if is_completed else None
                session.commit()
                return True
            return False
        except Exception as e:
            session.rollback()
            logger.error(f"Error updating step: {e}")
            return False
        finally:
            session.close()

    # -------- Checklist --------
    def save_checklist_items(self, proc_id: int, items: list) -> bool:
        session = self.create_session()
        try:
            session.query(ProcedureChecklist).filter(
                ProcedureChecklist.procedure_id == proc_id
            ).delete()
            
            for i, item in enumerate(items):
                c = ProcedureChecklist(
                    procedure_id=proc_id,
                    category=item.get('category', ''),
                    item_description=item.get('item_description', ''),
                    responsible=item.get('responsible', ''),
                    verified=item.get('verified', False),
                    verified_by=item.get('verified_by', ''),
                    not_applicable=item.get('not_applicable', False),
                    remarks=item.get('remarks', ''),
                    sort_order=i,
                )
                session.add(c)
            
            session.commit()
            return True
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving checklist: {e}")
            return False
        finally:
            session.close()

    def get_checklist_items(self, proc_id: int) -> list:
        session = self.create_session()
        try:
            items = session.query(ProcedureChecklist).filter(
                ProcedureChecklist.procedure_id == proc_id
            ).order_by(ProcedureChecklist.sort_order).all()
            
            return [{
                "id": i.id,
                "category": i.category,
                "item_description": i.item_description,
                "responsible": i.responsible,
                "verified": i.verified,
                "verified_by": i.verified_by,
                "verified_at": i.verified_at,
                "not_applicable": i.not_applicable,
                "remarks": i.remarks,
            } for i in items]
        except Exception as e:
            logger.error(f"Error getting checklist: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    def update_checklist_item(self, item_id: int, verified: bool, 
                               verified_by: str = "", remarks: str = "") -> bool:
        session = self.create_session()
        try:
            item = session.query(ProcedureChecklist).filter(
                ProcedureChecklist.id == item_id
            ).first()
            if item:
                item.verified = verified
                item.verified_by = verified_by
                item.verified_at = _now_utc() if verified else None
                item.remarks = remarks
                session.commit()
                return True
            return False
        except Exception as e:
            session.rollback()
            logger.error(f"Error updating checklist item: {e}")
            return False
        finally:
            session.close()

    # -------- Templates --------
    def get_procedure_templates(self, procedure_type: str = None) -> list:
        session = self.create_session()
        try:
            query = session.query(ProcedureTemplate)
            if procedure_type:
                query = query.filter(ProcedureTemplate.procedure_type == procedure_type)
            templates = query.all()
            return [{
                "id": t.id,
                "name": t.name,
                "procedure_type": t.procedure_type,
                "description": t.description,
                "template_steps_json": t.template_steps_json,
                "template_checklist_json": t.template_checklist_json,
                "template_hse_json": t.template_hse_json,
            } for t in templates]
        except Exception as e:
            logger.error(f"Error getting templates: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    def save_procedure_template(self, data: dict) -> int:
        session = self.create_session()
        try:
            template = ProcedureTemplate(
                name=data['name'],
                procedure_type=data['procedure_type'],
                description=data.get('description', ''),
                template_steps_json=data.get('steps', []),
                template_checklist_json=data.get('checklist', []),
                template_hse_json=data.get('hse', []),
            )
            session.add(template)
            session.commit()
            return template.id
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving template: {e}")
            return None
        finally:
            session.close()

    # -------- PJSM --------
    def save_pjsm(self, data: dict) -> int:
        session = self.create_session()
        try:
            pjsm = PJSMRecord(
                procedure_id=data['procedure_id'],
                meeting_date=data.get('meeting_date', _now_utc()),
                meeting_location=data.get('meeting_location', ''),
                conducted_by=data.get('conducted_by', ''),
                attendees_json=data.get('attendees', []),
                topics_discussed_json=data.get('topics', []),
                action_items_json=data.get('action_items', []),
                hse_concerns=data.get('hse_concerns', ''),
                general_notes=data.get('general_notes', ''),
            )
            session.add(pjsm)
            session.commit()
            return pjsm.id
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving PJSM: {e}")
            return None
        finally:
            session.close()

    def create_default_procedure_templates(self):
        """Seed the built-in procedure templates once (idempotent).

        Runs for every role when the procedure tab opens, so it is system
        bookkeeping for the data-layer guard, not a user edit.
        """
        from core.authorization import system_scope
        with system_scope():
            return self._create_default_procedure_templates()

    def _create_default_procedure_templates(self):
        session = self.create_session()
        try:
            if session.query(ProcedureTemplate).count() > 0:
                return
            
            templates = self._get_default_templates()
            for t in templates:
                template = ProcedureTemplate(**t)
                session.add(template)
            session.commit()
            logger.info(f"Created {len(templates)} default procedure templates")
        except Exception as e:
            session.rollback()
            logger.error(f"Error creating templates: {e}")
        finally:
            session.close()

    def _get_default_templates(self) -> list:
        """قالب‌های پیش‌فرض پروسیجر"""
        return default_procedure_templates()

    def save_cost_record(self, data: dict):
        session = self.create_session()
        try:
            if data.get("id"):
                record = session.query(CostRecord).filter(
                    CostRecord.id == data["id"]
                ).first()
                if record:
                    for k, v in data.items():
                        if k != "id" and hasattr(record, k):
                            setattr(record, k, v)
                    record.updated_at = _now_utc()
                    record_id = record.id
                else:
                    return None
            else:
                valid = {c.name for c in CostRecord.__table__.columns}
                filtered = {k: v for k, v in data.items() if k in valid}
                record = CostRecord(**filtered)
                session.add(record)
                session.flush()
                record_id = record.id
            from core.cost_semantics import canonical_variance, normalize_currency
            record.currency = normalize_currency(record.currency)
            record.variance = canonical_variance(record.planned_cost, record.actual_cost)
            session.commit()
            return record_id
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving cost: {e}")
            return None
        finally:
            session.close()

    def save_afe_worksheet(self, well_id: int, rows: list, afe_number=None,
                           currency=None, user_id=None):
        """Persist a W16 AFE budget worksheet to CostRecord atomically.

        The AFE worksheet is a single logical user operation: all of its budget
        (``cost_type=AFE``) lines for the well are replaced together in ONE
        transaction. A failure on any row rolls the whole save back — no partial
        worksheet (§34). Non-AFE OPEX cost lines for the well are untouched.
        Variance and currency are normalized through the canonical cost helper
        so the persisted values can never contradict the summary.
        """
        from core.cost_semantics import afe_row_to_cost_record, COST_TYPE_BUDGET
        with self.session_scope() as session:
            # Replace only this well's AFE-budget lines; leave OPEX lines alone.
            session.query(CostRecord).filter(
                CostRecord.well_id == well_id,
                CostRecord.cost_type == COST_TYPE_BUDGET,
            ).delete(synchronize_session=False)
            saved = 0
            for row in rows:
                if not isinstance(row, dict):
                    continue
                if not (row.get("category") or "").strip():
                    continue  # a blank category is not a cost line
                data = afe_row_to_cost_record(
                    dict(row, id=None), well_id, afe_number=afe_number,
                    currency=currency)
                if user_id is not None:
                    data["created_by"] = user_id
                valid = {c.name for c in CostRecord.__table__.columns}
                session.add(CostRecord(**{k: v for k, v in data.items() if k in valid}))
                saved += 1
            return saved

    def get_cost_records(self, well_id: int, category: str = None):
        session = self.create_session()
        try:
            query = session.query(CostRecord).filter(
                CostRecord.well_id == well_id
            )
            if category:
                query = query.filter(CostRecord.category == category)
            records = query.order_by(CostRecord.cost_date.desc()).all()
            return [{col.name: getattr(r, col.name) for col in CostRecord.__table__.columns} for r in records]
        except Exception as e:
            logger.error(f"Error getting costs: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    def get_cost_summary(self, well_id: int):
        """Category AND currency groups; no implicit conversion or NULL-to-zero."""
        return self.get_cost_totals(well_id)["groups"]

    def get_cost_totals(self, well_id: int):
        from core.cost_semantics import summarize_costs
        return summarize_costs(self.get_cost_records(well_id))

    def log_audit(self, action, entity_type="", entity_id=None,
                  entity_name="", details="", user_id=None, username=""):
        """Best-effort audit record in its own transaction (see the audit classes
        above _add_mandatory_audit). Never raises; returns whether it was written.
        Use _add_mandatory_audit inside the business transaction when the
        mutation must not survive without its record."""
        session = self.create_session()
        try:
            log = AuditLog(
                user_id=user_id,
                username=username,
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                entity_name=entity_name,
                details=details[:500] if details else "",
                timestamp=_now_utc()
            )
            session.add(log)
            session.commit()
            return True
        except Exception as e:
            session.rollback()
            logger.error("Audit log error (%s %s): %s", action, entity_type, type(e).__name__)
            return False
        finally:
            session.close()

    def get_audit_logs(self, entity_type=None, entity_id=None,
                       user_id=None, limit=100):
        session = self.create_session()
        try:
            query = session.query(AuditLog)
            if entity_type:
                query = query.filter(AuditLog.entity_type == entity_type)
            if entity_id:
                query = query.filter(AuditLog.entity_id == entity_id)
            if user_id:
                query = query.filter(AuditLog.user_id == user_id)
            logs = query.order_by(AuditLog.timestamp.desc()).limit(limit).all()
            return [{col.name: getattr(entry, col.name) for col in AuditLog.__table__.columns} for entry in logs]
        except Exception as e:
            logger.error(f"Get audit logs error: {e}")
            raise  # collection query failure is not an empty dataset
        finally:
            session.close()

    def backup_to(self, destination) -> Optional[str]:
        """Create a consistent SQLite backup at ``destination``.

        SQLite's backup API includes WAL state and is safer than copying the
        main file while the application is running. The destination path is
        returned only after the backup completes successfully.
        """
        import sqlite3
        import tempfile

        if self.db_path == ":memory:" or not os.path.exists(self.db_path):
            return None
        destination = Path(destination).expanduser()
        try:
            if destination.resolve() == Path(self.db_path).expanduser().resolve():
                logger.warning("Refusing to overwrite the live database with its own backup")
                return None
        except OSError as exc:
            logger.warning("Backup destination could not be resolved: %s", type(exc).__name__)
            return None
        temporary = None
        source_connection = None
        destination_connection = None
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(prefix=".drillmaster-backup-", suffix=".db", dir=destination.parent, delete=False) as handle:
                temporary = Path(handle.name)
            # Fail if the source disappears after the existence check; plain
            # connect() would create an empty DB and publish a false backup.
            from core import sqlite_connection

            source_connection = sqlite_connection.connect(self.db_path, read_only=True)
            destination_connection = sqlite3.connect(str(temporary))
            with destination_connection:
                source_connection.backup(destination_connection)
            # A self-contained single file (no -wal companion), verified
            # before it may replace anything at the destination.
            destination_connection.execute("PRAGMA journal_mode=DELETE").fetchall()
            destination_connection.close()
            destination_connection = None
            from core.db_maintenance import VerificationError, verify_integrity

            try:
                verify_integrity(temporary)
            except VerificationError as exc:
                logger.error("Database backup failed verification: %s", exc)
                return None
            os.replace(temporary, destination)
            temporary = None
            logger.info("Database backup created: %s", destination)
            return str(destination)
        except (OSError, sqlite3.Error):
            logger.exception("Database backup failed")
            return None
        finally:
            if source_connection is not None:
                source_connection.close()
            if destination_connection is not None:
                destination_connection.close()
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    logger.warning("Could not remove incomplete temporary backup: %s", temporary)

    def auto_backup(self, backup_dir=None):
        """Create a verified automatic backup (scheduler identity) with retention.

        Delegates to core.db_maintenance.BackupService: unique names, verified
        before promotion, manifest, retention of verified backups only.
        Returns the backup path, or None when no verified backup was created.
        """
        from core.db_maintenance import BackupService

        target_dir = Path(backup_dir) if backup_dir else configured_backup_dir()
        result = BackupService(self, target_dir).create_backup(scheduled=True)
        return result.path if result.ok else None
            
    def search_all(self, query_text: str, well_id: int = None, limit: int = 50) -> list:
        if not query_text or len(query_text) < 2:
            return []

        session = self.create_session()
        results = []

        def escape_like(text: str) -> str:
            return (
                text
                .replace('\\', '\\\\')
                .replace('%', '\\%')
                .replace('_', '\\_')
            )

        escaped = escape_like(query_text)
        q = f"%{escaped}%"

        try:
            # Wells
            well_query = session.query(Well)
            if well_id is not None:
                well_query = well_query.filter(Well.id == well_id)
            wells = well_query.filter(
                (Well.name.ilike(q, escape='\\')) |
                (Well.code.ilike(q, escape='\\')) |
                (Well.field_name.ilike(q, escape='\\')) |
                (Well.rig_name.ilike(q, escape='\\')) |
                (Well.operator.ilike(q, escape='\\'))
            ).limit(10).all()
            
            for w in wells:
                results.append({
                    "type": "well",
                    "well_id": w.id,
                    "report_id": None,
                    "id": w.id,
                    "title": w.name,
                    "subtitle": f"Code: {w.code} | Field: {w.field_name}",
                    "icon": "🛢️",
                })

            dr_query = session.query(DailyReport).filter(
                DailyReport.summary.ilike(q, escape='\\')
            )
            if well_id is not None:
                dr_query = dr_query.filter(DailyReport.well_id == well_id)
            reports = dr_query.limit(10).all() 
            for r in reports:
                results.append({
                    "type": "report",
                    "well_id": r.well_id,
                    "report_id": r.id,
                    "id": r.id,
                    "title": f"Report #{r.report_number} - {r.report_date}",
                    "subtitle": (r.summary or "")[:100],
                    "icon": "📅",
                })

            # Time Logs
            log_query = session.query(TimeLog24H, DailyReport.well_id).join(DailyReport, TimeLog24H.report_id == DailyReport.id)
            if well_id is not None:
                log_query = log_query.filter(DailyReport.well_id == well_id)
            logs = log_query.filter(
                TimeLog24H.activity_description.ilike(q, escape='\\')
            ).limit(10).all()
            for entry, owner_well_id in logs:
                results.append({
                    "type": "timelog",
                    "well_id": owner_well_id,
                    "report_id": entry.report_id,
                    "id": entry.id,
                    "title": f"{entry.main_code or ''} - {entry.time_from}",
                    "subtitle": (entry.activity_description or "")[:100],
                    "icon": "🕐",
                })

        except Exception as e:
            logger.error(f"Search error: {e}")
            raise  # a failed search must not become an empty or partial success
        finally:
            session.close()

        return results[:limit]
