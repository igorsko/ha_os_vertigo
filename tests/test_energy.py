"""Energy model regression tests."""

import pytest

from custom_components.olimpia_vertigo.const import HEAT, HEAT_LEVEL, POWER
from custom_components.olimpia_vertigo.energy import EnergyAccounting, estimate

OPTIONS = {"fan_watts": 50, "heat_1_watts": 500}
HEATING = {POWER: True, HEAT: True, HEAT_LEVEL: "1"}


def test_estimate():
    assert estimate(HEATING, OPTIONS) == (550, 500, True, True)
    assert estimate({POWER: False}, {}) == (0, 0, False, False)
    assert estimate({POWER: True, HEAT: False}, OPTIONS) == (50, 0, False, True)
    assert estimate(HEATING, {}) == (None, None, True, True)
    assert estimate({}, OPTIONS) == (None, None, None, None)


def test_integrates_and_restores():
    accounting = EnergyAccounting()
    accounting.observe(HEATING, OPTIONS, 0, 30)
    accounting.observe(HEATING, OPTIONS, 20, 30)
    assert accounting.totals == pytest.approx([550 * 20 / 3600000, 500 * 20 / 3600000,
                                               20 / 3600, 20 / 3600])
    restored = EnergyAccounting(accounting.totals)
    restored.observe(HEATING, OPTIONS, 1000, 30)
    assert restored.totals == accounting.totals


def test_gap_and_disconnect():
    accounting = EnergyAccounting()
    accounting.observe(HEATING, OPTIONS, 0, 30)
    accounting.observe(HEATING, OPTIONS, 100, 30)
    accounting.invalidate()
    accounting.observe(HEATING, OPTIONS, 110, 30)
    assert accounting.totals == [0, 0, 0, 0]


def test_uncalibrated_runtime_and_transition():
    accounting = EnergyAccounting()
    accounting.observe(HEATING, {}, 0, 30)
    accounting.observe(HEATING, {}, 10, 30)
    accounting.observe({POWER: False}, {}, 20, 30)
    assert accounting.totals == pytest.approx([0, 0, 10 / 3600, 10 / 3600])
