"""Regression tests for UnitManager underscore-key lookup bug.

Background
----------
``UnitManager.convert`` used to normalise a unit string (strip underscores,
lower-case), fail to find that normalised form as a table key, search for a
matching key but then *assign the normalised form* back before indexing the
table.  For every unit whose canonical key contains an underscore (``ft_lbf``,
``kn_m``, ``n_m``, ``klbf_ft``, ``pa_s``, ``kg_m3``) the index raised
``KeyError``.  Torque was the worst case because its canonical unit *is*
``ft_lbf``, so every ``create_record`` call for torque crashed with
``KeyError`` instead of returning a ``UnitRecord``.

The fix adds ``_resolve_unit_key`` that returns the real table key and uses it
in ``convert``; ``KeyError`` is now also caught and re-raised as ``ValueError``
so the documented public contract holds everywhere.
"""
from __future__ import annotations

import math
import pytest

from core.unit_manager import UnitManager


# ---------------------------------------------------------------------------
# _resolve_unit_key
# ---------------------------------------------------------------------------

class TestResolveUnitKey:
    """Unit tests for the internal helper introduced by the fix."""

    def _units(self):
        # Build a small table that mirrors the torque sub-dict
        return {
            "ft_lbf": (1.0, 0.0),
            "kn_m": (737.562149, 0.0),
            "nm": (0.737562149, 0.0),
        }

    def test_exact_match_returned(self):
        units = self._units()
        assert UnitManager._resolve_unit_key(units, "ft_lbf") == "ft_lbf"

    def test_case_insensitive_match_returns_real_key(self):
        units = self._units()
        # 'FT_LBF' normalises to 'ftlbf' which is not a key; must still resolve
        result = UnitManager._resolve_unit_key(units, "FT_LBF")
        assert result == "ft_lbf"

    def test_underscore_stripped_match_returns_real_key(self):
        units = self._units()
        # 'ft-lbf' normalises to 'ftlbf'; 'ft_lbf' normalises to the same
        # In the actual torque table 'ft-lbf' IS a direct key, so the test
        # checks the normalise-match branch via a patched lookup.
        result = UnitManager._resolve_unit_key(units, "kN_m")
        assert result == "kn_m"

    def test_unknown_unit_returns_none(self):
        units = self._units()
        assert UnitManager._resolve_unit_key(units, "florp") is None


# ---------------------------------------------------------------------------
# Torque conversions (all previously crashed with KeyError)
# ---------------------------------------------------------------------------

class TestTorqueConversions:
    """Every torque path that used to raise KeyError."""

    def test_ft_lbf_identity(self):
        result = UnitManager.convert(1000, "torque", "ft_lbf", "ft_lbf")
        assert result == pytest.approx(1000.0)

    def test_kn_m_to_ft_lbf(self):
        # 1 kN·m = 737.562149 ft·lbf
        result = UnitManager.convert(1.0, "torque", "kn_m", "ft_lbf")
        assert result == pytest.approx(737.562149, rel=1e-5)

    def test_n_m_to_ft_lbf(self):
        # 1 N·m = 0.737562 ft·lbf
        result = UnitManager.convert(1.0, "torque", "n_m", "ft_lbf")
        assert result == pytest.approx(0.737562149, rel=1e-5)

    def test_klbf_ft_to_ft_lbf(self):
        # 1 klbf·ft = 1000 ft·lbf
        result = UnitManager.convert(1.0, "torque", "klbf_ft", "ft_lbf")
        assert result == pytest.approx(1000.0, rel=1e-5)

    def test_ft_lbf_to_kn_m(self):
        # 737.562149 ft·lbf should round-trip back to 1 kN·m
        result = UnitManager.convert(737.562149, "torque", "ft_lbf", "kn_m")
        assert result == pytest.approx(1.0, rel=1e-5)

    def test_kn_m_to_ft_lbf_via_hyphen_alias(self):
        # 'kn-m' is also a table key
        result = UnitManager.convert(1.0, "torque", "kn-m", "ft_lbf")
        assert result == pytest.approx(737.562149, rel=1e-5)

    def test_create_record_torque_returns_record_not_exception(self):
        """create_record must return a UnitRecord, not raise KeyError."""
        from core.unit_manager import UnitRecord
        record = UnitManager.create_record("param.torque", "torque", "kn_m", 2.0)
        assert isinstance(record, UnitRecord)
        assert record.normalized_value is not None
        assert math.isfinite(record.normalized_value)
        assert record.confidence == 1.0

    def test_create_record_failed_unit_produces_failed_record(self):
        from core.unit_manager import UnitRecord
        record = UnitManager.create_record("param.torque", "torque", "unknown_unit", 2.0)
        assert isinstance(record, UnitRecord)
        assert record.normalized_value is None
        assert record.confidence == 0.0
        assert "FAILED" in record.conversion_rule


# ---------------------------------------------------------------------------
# Other underscore-key quantities
# ---------------------------------------------------------------------------

class TestOtherUnderscoreKeys:
    """pa_s and kg_m3 also have underscore table keys."""

    def test_pa_s_to_cp(self):
        # 1 Pa·s = 1000 cP
        result = UnitManager.convert(1.0, "viscosity", "pa_s", "cp")
        assert result == pytest.approx(1000.0, rel=1e-5)

    def test_kg_m3_to_ppg(self):
        # 1000 kg/m³ ≈ 8.3454 ppg
        result = UnitManager.convert(1000.0, "density", "kg_m3", "ppg")
        assert result == pytest.approx(8.34540445, rel=1e-4)


# ---------------------------------------------------------------------------
# Public contract: bad input → ValueError, never KeyError
# ---------------------------------------------------------------------------

class TestErrorContract:
    """The fix catches KeyError and re-raises as ValueError."""

    def test_unknown_from_unit_raises_value_error(self):
        with pytest.raises(ValueError):
            UnitManager.convert(100, "torque", "florp", "ft_lbf")

    def test_unknown_to_unit_raises_value_error(self):
        with pytest.raises(ValueError):
            UnitManager.convert(100, "torque", "ft_lbf", "florp")

    def test_key_error_never_surfaces(self):
        """No code path in convert() should let a KeyError escape."""
        try:
            UnitManager.convert(100, "torque", "ft_lbf", "ft_lbf")
        except KeyError as exc:
            pytest.fail(f"KeyError escaped convert(): {exc}")


# ---------------------------------------------------------------------------
# Regression: None / empty inputs still return None without raising
# ---------------------------------------------------------------------------

class TestNullContract:
    def test_none_value_returns_none(self):
        assert UnitManager.convert(None, "torque", "kn_m", "ft_lbf") is None

    def test_empty_string_returns_none(self):
        assert UnitManager.convert("", "torque", "kn_m", "ft_lbf") is None
