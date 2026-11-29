"""M687: database back-compatibility for the M601-M700 additions (disposable SQLite files, SYNTHETIC rows).

The W14 v2 table ``procedure_program_revisions`` (M665) was added WITHOUT a schema-version bump (created like other
new tables; guards installed on open). A database written before M665 has schema version 6, legacy procedures and no
program table. Opening it with the current code must: keep every legacy row byte-identical, keep schema version 6,
create the table, install the four program guards, and be idempotent on the next open. Nothing else is migrated.
"""
from __future__ import annotations

import sqlite3

import pytest

from core.database import DatabaseManager
from tests.test_database_migration_acceptance import _configure

PROGRAM_TRIGGERS = {"trg_procedure_program_immutable_v1", "trg_procedure_program_noreplace_v1",
                    "trg_procedure_program_nodupkey_v1", "trg_procedure_program_nodelete_v1"}


def _open(path):
    manager = DatabaseManager()
    assert manager.initialize(), manager.last_diagnostic
    return manager


def _triggers(path):
    with sqlite3.connect(path) as con:
        return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='trigger' "
                                          "AND name LIKE 'trg_procedure_program%'")}


def test_a_pre_m665_database_gains_the_program_table_and_guards_and_keeps_legacy_rows(tmp_path, monkeypatch):
    path = tmp_path / "pre_m665.sqlite"
    _configure(tmp_path, monkeypatch, path)
    manager = _open(path)
    manager.close()
    installed = _triggers(path)
    assert installed, "the current code installs program guards"
    with sqlite3.connect(path) as con:
        company = con.execute("INSERT INTO companies (name) VALUES ('SYN-CO')").lastrowid
        project = con.execute("INSERT INTO projects (name, company_id) VALUES ('SYN-P', ?)", (company,)).lastrowid
        well = con.execute("INSERT INTO wells (name, code, project_id) VALUES ('SYN-OLD', 'SYN-OLD', ?)",
                           (project,)).lastrowid
        user = con.execute("INSERT INTO users (username, password_hash, full_name, is_active) VALUES "
                           "('syn_m687', 'x', 'SYN M687', 1)").lastrowid
        con.execute("INSERT INTO operational_procedures (well_id, title, status) VALUES (?, 'SYN legacy', "
                    "'Approved')", (well,))
        for name in installed:                                   # rewind to the pre-M665 shape
            con.execute(f"DROP TRIGGER {name}")
        con.execute("DROP TABLE procedure_program_revisions")
        legacy_before = con.execute("SELECT * FROM operational_procedures").fetchall()
        assert con.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] == 6

    manager = _open(path)
    try:
        from core import procedure_program as pp

        content = pp.blank_content("SYN after upgrade", "tripping")
        content["steps"] = [pp.new_step("SYN step")]
        row = pp.create_program(manager, well, content, user_id=user, has_permission=lambda _p: True)
        assert row["revision"] == 1
    finally:
        manager.close()
    assert _triggers(path) == installed
    with sqlite3.connect(path) as con:
        assert con.execute("SELECT * FROM operational_procedures").fetchall() == legacy_before
        assert con.execute("SELECT version FROM schema_version").fetchall() == [(6,)]
        with pytest.raises(sqlite3.DatabaseError):
            con.execute("UPDATE procedure_program_revisions SET title = 'tampered'")

    manager = _open(path)                                          # idempotent second open
    manager.close()
    assert _triggers(path) == installed
    with sqlite3.connect(path) as con:
        assert con.execute("SELECT COUNT(*) FROM procedure_program_revisions").fetchone()[0] == 1


def test_the_program_guards_are_exactly_the_four_documented(tmp_path, monkeypatch):
    path = tmp_path / "fresh.sqlite"
    _configure(tmp_path, monkeypatch, path)
    _open(path).close()
    assert _triggers(path) == PROGRAM_TRIGGERS
