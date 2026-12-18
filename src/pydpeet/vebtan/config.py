"""
Raw record types for the VEBTAN battery database, and their mapping onto BatteryConfig.

The ``Db`` prefix distinguishes these raw database records from the analysis-side
BatteryConfig they are translated into by :func:`db_config_into_battery_config`.
See :mod:`pydpeet.vebtan.read` for how these are populated.
"""

import re
from dataclasses import dataclass
from typing import TypeAlias

from pydpeet.process.analyze.configs.battery_config import _BatteryConfigClass, battery_config_wrapper


@dataclass
class DbBatteryCell:
    id: int
    name: str


@dataclass
class DbBatteryBatch:
    id: int
    name: str


@dataclass
class DbBatteryType:
    id: int
    name: str
    manufacturer: int | None
    cathode: str | None
    anode: str | None
    v_nom: str | None
    c_nom: str | None
    e_nom: str | None
    v_max: str | None
    v_min: str | None
    mass: str | None
    dimensions: str | None
    t_chg_min: str | None
    t_chg_max: str | None
    t_dis_min: str | None
    t_dis_max: str | None
    t_sto_min: str | None
    t_sto_max: str | None


# One parsed battery config together with the raw db battery type it was built from.
# The raw type carries the fields (manufacturer, cathode, anode, mass, dimensions, ...)
# that have no equivalent in _BatteryConfigClass and would otherwise be lost.
DbBatteryConfigEntry: TypeAlias = tuple[_BatteryConfigClass, DbBatteryType]


# Supported units per base unit: lower-case unit -> (base unit, factor to base unit)
_UNIT_FACTORS: dict[str, tuple[str, float]] = {
    "v": ("V", 1.0),
    "mv": ("V", 1e-3),
    "ah": ("Ah", 1.0),
    "mah": ("Ah", 1e-3),
    "wh": ("Wh", 1.0),
    "mwh": ("Wh", 1e-3),
    "kwh": ("Wh", 1e3),
}

# Number (decimal point or comma, optional exponent), optional unit, optional note in brackets such as "(calc)"
_QUANTITY_RE = re.compile(r"^\s*([-+]?(?:\d+(?:[.,]\d*)?|[.,]\d+)(?:[eE][-+]?\d+)?)\s*([A-Za-z]*)\s*(?:\([^)]*\))?\s*$")


def _parse_quantity(value: str, expected_unit: str, field_name: str, cell_name: str) -> float:
    """
    Parse a numeric string from the battery db, with an optional unit, into ``expected_unit``.

    Examples (``expected_unit="V"``): ``"4.2"`` -> 4.2, ``"4.2 V"`` -> 4.2, ``"3,7 V"`` -> 3.7,
    ``"4200 mV"`` -> 4.2. Examples (``expected_unit="Ah"``): ``"1500 mAh"`` -> 1.5,
    ``"4.8 Ah (meas)"`` -> 4.8. Without a unit, ``expected_unit`` is assumed.

    Raises
    ------
    ValueError
        If the value cannot be read, the unit is unknown or does not match ``expected_unit``.
    """
    match = _QUANTITY_RE.match(str(value))
    if match is None:
        raise ValueError(
            f"Battery cell '{cell_name}': could not parse '{field_name}' value {value!r} as a number "
            f"(expected unit: {expected_unit})"
        )
    number = float(match.group(1).replace(",", "."))
    unit = match.group(2).lower()
    if not unit:
        return number
    if unit not in _UNIT_FACTORS:
        raise ValueError(f"Battery cell '{cell_name}': unknown unit in '{field_name}' value {value!r}")
    base_unit, factor = _UNIT_FACTORS[unit]
    if base_unit != expected_unit:
        raise ValueError(
            f"Battery cell '{cell_name}': unit of '{field_name}' value {value!r} does not match "
            f"expected unit {expected_unit}"
        )
    return number * factor


def _parse_optional_quantity(value: str | None, expected_unit: str, field_name: str, cell_name: str) -> float | None:
    if value is None or str(value).strip() == "":
        return None
    return _parse_quantity(value, expected_unit, field_name, cell_name)


def _parse_required_quantity(value: str | None, expected_unit: str, field_name: str, cell_name: str) -> float:
    if value is None or str(value).strip() == "":
        raise ValueError(f"Battery cell '{cell_name}': required field '{field_name}' must not be null")
    return _parse_quantity(value, expected_unit, field_name, cell_name)


def db_config_into_battery_config(battery_cell: DbBatteryCell, battery_type: DbBatteryType) -> _BatteryConfigClass:
    """
    Build an (existing-format) BatteryConfig from raw battery db cell/type data.

    Parameters
    ----------
    battery_cell : DbBatteryCell
        The linked battery cell, used for ``cell_name``.
    battery_type : DbBatteryType
        The linked battery type. Its numeric fields (``cNom``, ``vMax``, ``vMin``)
        are parsed to floats and mapped onto ``c_ref``, ``max_voltage`` and
        ``min_voltage``. Values may carry a unit and a decimal comma
        (e.g. ``"4.2 V"``, ``"3,7 V"``, ``"1500 mAh"``); they are converted to V and Ah.
        Values without a unit are taken as V and Ah.

        ``vMax`` and ``vMin`` are required: they map onto non-optional
        BatteryConfig fields that the analyze functions use in arithmetic.
        ``cNom`` may be null, since a ``c_ref`` of ``None`` is handled downstream
        by falling back to the first valid measured capacity.

    Returns
    -------
    _BatteryConfigClass
        A BatteryConfig instance built via :func:`battery_config_wrapper`.

    Raises
    ------
    ValueError
        If ``vMax`` or ``vMin`` is null or empty, if a numeric field cannot be parsed,
        has an unknown unit or a unit that does not match (e.g. ``"4.2 Ah"`` for ``vMax``),
        or if ``min_voltage`` is not lower than ``max_voltage``.
    """
    max_voltage = _parse_required_quantity(battery_type.v_max, "V", "vMax", battery_cell.name)
    min_voltage = _parse_required_quantity(battery_type.v_min, "V", "vMin", battery_cell.name)

    if min_voltage >= max_voltage:
        raise ValueError(
            f"Battery cell '{battery_cell.name}': min_voltage ({min_voltage}) "
            f"must be lower than max_voltage ({max_voltage})"
        )

    return battery_config_wrapper(
        cell_name=battery_cell.name,
        c_ref=_parse_optional_quantity(battery_type.c_nom, "Ah", "cNom", battery_cell.name),
        max_voltage=max_voltage,
        min_voltage=min_voltage,
    )
