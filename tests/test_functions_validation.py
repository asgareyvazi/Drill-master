"""Regression tests for CentralFunctions validation helpers.

This module covers the mud_type KeyError regression and basic validation
behavior for well, mud, drilling, and date-range helpers.
"""
from datetime import date

import pytest

from core.functions import CentralFunctions


@pytest.fixture
def cf():
    return CentralFunctions()


# --- validate_mud_data ------------------------------------------------------


def test_validate_mud_data_missing_mud_type_returns_error_not_keyerror(cf):
    result = cf.validate_mud_data({})
    assert "mud_type" in result


def test_validate_mud_data_none_mud_type_returns_error(cf):
    result = cf.validate_mud_data({"mud_type": None})
    assert "mud_type" in result


def test_validate_mud_data_empty_mud_type_returns_error(cf):
    result = cf.validate_mud_data({"mud_type": ""})
    assert "mud_type" in result


def test_validate_mud_data_present_mud_type_has_no_mud_type_error(cf):
    result = cf.validate_mud_data({"mud_type": "Water Base Mud"})
    assert "mud_type" not in result


@pytest.mark.parametrize("field", ["mw", "pv", "yp", "ph"])
def test_validate_mud_data_invalid_numeric_fields_return_errors(cf, field):
    result = cf.validate_mud_data({
        "mud_type": "Water Base Mud",
        field: "not-a-number",
    })
    assert field in result


@pytest.mark.parametrize("field,value", [
    ("mw", "75.0"),
    ("pv", "22"),
    ("yp", 14),
    ("ph", 10.5),
])
def test_validate_mud_data_valid_numeric_fields_do_not_return_errors(cf, field, value):
    result = cf.validate_mud_data({
        "mud_type": "Water Base Mud",
        field: value,
    })
    assert field not in result


# --- validate_well_data -----------------------------------------------------


def test_validate_well_data_all_required_missing(cf):
    result = cf.validate_well_data({})
    assert "name" in result
    assert "project_id" in result
    assert "well_type" in result


def test_validate_well_data_valid_minimum_payload(cf):
    result = cf.validate_well_data({
        "name": "W-1",
        "project_id": 1,
        "well_type": "Exploration",
    })
    assert result == {}


@pytest.mark.parametrize("field", ["target_depth", "elevation", "water_depth"])
def test_validate_well_data_invalid_numeric_fields_return_errors(cf, field):
    result = cf.validate_well_data({
        "name": "W-1",
        "project_id": 1,
        "well_type": "Exploration",
        field: "not-a-number",
    })
    assert field in result


# --- validate_drilling_data -------------------------------------------------


def test_validate_drilling_data_required_fields_missing(cf):
    result = cf.validate_drilling_data({})
    assert "bit_no" in result
    assert "bit_size" in result
    assert "depth_in" in result
    assert "depth_out" in result


def test_validate_drilling_data_depth_out_must_be_greater_than_depth_in(cf):
    result = cf.validate_drilling_data({
        "bit_no": "1",
        "bit_size": "8.5",
        "depth_in": "2000",
        "depth_out": "2000",
    })
    assert "depth" in result


def test_validate_drilling_data_valid_minimum_payload(cf):
    result = cf.validate_drilling_data({
        "bit_no": "1",
        "bit_size": "8.5",
        "depth_in": "1000",
        "depth_out": "2000",
    })
    assert result == {}


@pytest.mark.parametrize("field", [
    "bit_size",
    "depth_in",
    "depth_out",
    "wob_min",
    "wob_max",
    "rpm_min",
    "rpm_max",
    "torque_min",
    "torque_max",
])
def test_validate_drilling_data_invalid_numeric_fields_return_errors(cf, field):
    payload = {
        "bit_no": "1",
        "bit_size": "8.5",
        "depth_in": "1000",
        "depth_out": "2000",
        field: "not-a-number",
    }
    result = cf.validate_drilling_data(payload)
    assert field in result


# --- validate_date_range ----------------------------------------------------


def test_validate_date_range_valid_order_returns_empty_string(cf):
    result = cf.validate_date_range(date(2026, 1, 1), date(2026, 1, 2))
    assert result == ""


def test_validate_date_range_invalid_order_returns_error(cf):
    result = cf.validate_date_range(date(2026, 1, 2), date(2026, 1, 1))
    assert result


def test_validate_date_range_allows_missing_endpoint(cf):
    assert cf.validate_date_range(None, date(2026, 1, 1)) == ""
    assert cf.validate_date_range(date(2026, 1, 1), None) == ""
