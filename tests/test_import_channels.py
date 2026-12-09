"""Import channel registry: the claims must match the repository and the file-capability matrix."""

from __future__ import annotations

from pathlib import Path

import pytest

from core.import_capabilities import NOT_IMPLEMENTED as FILE_NOT_IMPLEMENTED
from core.import_capabilities import capability_for
from core.import_channels import (
    NOT_IMPLEMENTED,
    PILOT,
    channel_for_suffix,
    channel_registry,
    working_channels,
)

ROOT = Path(__file__).resolve().parents[1]


def test_channel_keys_are_unique():
    keys = [c.key for c in channel_registry()]
    assert len(keys) == len(set(keys))


@pytest.mark.parametrize("channel", channel_registry(), ids=lambda c: c.key)
def test_implementing_module_exists(channel):
    assert (ROOT / channel.module).is_file(), channel.module


@pytest.mark.parametrize("channel", channel_registry(), ids=lambda c: c.key)
def test_ui_claim_matches_a_real_dialog(channel):
    if channel.ui:
        assert (ROOT / channel.ui).is_file(), channel.ui
    else:
        assert channel.status == NOT_IMPLEMENTED


@pytest.mark.parametrize("channel", channel_registry(), ids=lambda c: c.key)
def test_status_and_data_agree(channel):
    assert channel.status in (PILOT, NOT_IMPLEMENTED)
    if channel.status == PILOT:
        assert channel.data, "a working channel must say what it imports"
        assert channel.ui, "a working channel needs a review dialog"
        assert "pilot" in channel.note.lower() or "not field-accepted" in channel.note.lower()
    else:
        assert channel.data == ()
        assert not channel.imports_data


def test_no_channel_claims_real_time_or_certification():
    for channel in channel_registry():
        text = channel.note.lower()
        assert "real-time" not in text or "not real-time" in text
        assert "certified" not in text or "not a certified" in text


def test_witsml_has_a_working_store_channel_and_a_placeholder_file_channel():
    working = {c.key for c in working_channels()}
    assert "witsml_store_trajectory" in working
    assert "witsml_file" not in working


@pytest.mark.parametrize("suffix", [".witsml", ".xml", ".las"])
def test_file_suffix_claims_agree_with_capability_matrix(suffix):
    # A file channel that claims a suffix must be placeholder-only, exactly as the file matrix says.
    claims = channel_for_suffix(suffix)
    assert claims, suffix
    for channel in claims:
        assert channel.status == NOT_IMPLEMENTED
    assert capability_for(f"sample{suffix}").status == FILE_NOT_IMPLEMENTED


def test_witsml_store_dialog_uses_the_pilot_module():
    source = (ROOT / "dialogs" / "witsml_import_dialog.py").read_text(encoding="utf-8")
    assert "witsml_pilot" in source


def test_witsml_store_client_never_calls_write_operations():
    source = (ROOT / "core" / "witsml_pilot.py").read_text(encoding="utf-8")
    for forbidden in ("WMLS_AddToStore", "WMLS_UpdateInStore", "WMLS_DeleteFromStore"):
        assert forbidden not in source
    assert "WMLS_GetFromStore" in source


def test_placeholder_file_engine_still_imports_nothing(tmp_path):
    from core.witsml_import import WITSMLImportEngine

    sample = tmp_path / "survey.xml"
    sample.write_text("<witsml><trajectory/></witsml>", encoding="utf-8")
    result = WITSMLImportEngine.import_to_db(str(sample), 1)
    assert result["success"] is False
    assert "not yet implemented" in result["error"]


def test_registry_module_is_pure_data():
    source = (ROOT / "core" / "import_channels.py").read_text(encoding="utf-8").lower()
    for forbidden in ("pyside6", "sqlite3", "sqlalchemy", "urllib", "socket", "drillai", "prog_proc", "progproc"):
        assert forbidden not in source
