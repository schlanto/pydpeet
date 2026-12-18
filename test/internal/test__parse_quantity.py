"""Tests for parsing battery db values with units (``pydpeet.vebtan.config``)."""

import pytest

from pydpeet.vebtan.config import (
    DbBatteryCell,
    DbBatteryType,
    _parse_optional_quantity,
    _parse_quantity,
    _parse_required_quantity,
    db_config_into_battery_config,
)


def _battery_type(v_max="4.2", v_min="2.5", c_nom="4.8") -> DbBatteryType:
    return DbBatteryType(
        id=1,
        name="TestType",
        manufacturer=None,
        cathode=None,
        anode=None,
        v_nom=None,
        c_nom=c_nom,
        e_nom=None,
        v_max=v_max,
        v_min=v_min,
        mass=None,
        dimensions=None,
        t_chg_min=None,
        t_chg_max=None,
        t_dis_min=None,
        t_dis_max=None,
        t_sto_min=None,
        t_sto_max=None,
    )


CELL = DbBatteryCell(id=1, name="TestCell")


class Test__parse_quantity_valid:
    @pytest.mark.parametrize(
        ("value", "expected_unit", "expected"),
        [
            ("4.2", "V", 4.2),  # without unit
            ("4", "V", 4.0),
            ("4.2 V", "V", 4.2),
            ("4.2V", "V", 4.2),
            ("4.2 v", "V", 4.2),  # case-insensitive
            ("4200 mV", "V", 4.2),
            ("3,7 V", "V", 3.7),  # decimal comma
            ("  2.5 V  ", "V", 2.5),  # surrounding whitespace
            ("4.8 Ah", "Ah", 4.8),
            ("1500 mAh", "Ah", 1.5),
            ("1500mAh", "Ah", 1.5),
            ("4.8 Ah (meas)", "Ah", 4.8),  # note in brackets
            ("5.55 Wh (calc)", "Wh", 5.55),
            ("1e3 mAh", "Ah", 1.0),  # exponent notation (accepted by float() before)
            (".5 Ah", "Ah", 0.5),
        ],
    )
    def test_value(self, value, expected_unit, expected):
        assert _parse_quantity(value, expected_unit, "field", "cell") == pytest.approx(expected)


class Test__parse_quantity_invalid:
    @pytest.mark.parametrize(
        ("value", "expected_unit"),
        [
            ("abc", "V"),  # not a number
            ("4.2 V 3", "V"),  # trailing garbage
            ("4.2 Ah", "V"),  # wrong unit
            ("4200 mV", "Ah"),  # wrong unit (scaled)
            ("4.2 A", "V"),  # unknown unit
            ("4.2 Volt", "V"),  # unknown unit
        ],
    )
    def test_raises(self, value, expected_unit):
        with pytest.raises(ValueError, match="Battery cell 'cell'"):
            _parse_quantity(value, expected_unit, "field", "cell")


class Test__parse_optional_and_required_quantity:
    @pytest.mark.parametrize("value", [None, "", "   "])
    def test_optional_empty_returns_none(self, value):
        assert _parse_optional_quantity(value, "Ah", "cNom", "cell") is None

    @pytest.mark.parametrize("value", [None, "", "   "])
    def test_required_empty_raises(self, value):
        with pytest.raises(ValueError, match="must not be null"):
            _parse_required_quantity(value, "V", "vMax", "cell")


class Test_db_config_into_battery_config_units:
    def test_values_with_units(self):
        config = db_config_into_battery_config(CELL, _battery_type(v_max="4.2 V", v_min="2500 mV", c_nom="4800 mAh"))
        assert config.max_voltage == pytest.approx(4.2)
        assert config.min_voltage == pytest.approx(2.5)
        assert config.c_ref == pytest.approx(4.8)
        assert config.cell_name == "TestCell"

    def test_values_without_units_unchanged(self):
        config = db_config_into_battery_config(CELL, _battery_type())
        assert (config.max_voltage, config.min_voltage, config.c_ref) == (4.2, 2.5, 4.8)

    def test_decimal_comma(self):
        config = db_config_into_battery_config(CELL, _battery_type(v_max="4,2 V", v_min="2,5 V", c_nom="4,8 Ah"))
        assert (config.max_voltage, config.min_voltage, config.c_ref) == pytest.approx((4.2, 2.5, 4.8))

    def test_c_nom_none(self):
        config = db_config_into_battery_config(CELL, _battery_type(c_nom=None))
        assert config.c_ref is None

    def test_wrong_unit_raises(self):
        with pytest.raises(ValueError, match="vMax"):
            db_config_into_battery_config(CELL, _battery_type(v_max="4.2 Ah"))

    def test_min_not_below_max_raises(self):
        with pytest.raises(ValueError, match="must be lower"):
            db_config_into_battery_config(CELL, _battery_type(v_max="2500 mV", v_min="4.2 V"))
