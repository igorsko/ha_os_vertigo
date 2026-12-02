"""Conservative energy accounting from observed device states."""

from math import isfinite

from .const import HEAT, HEAT_LEVEL, POWER

POWER_KEYS = ("fan_watts", "heat_1_watts", "heat_2_watts", "heat_3_watts", "heat_4_watts")


def calibrated(options, key):
    """Zero means not calibrated, never a measured zero."""
    value = options.get(key, 0)
    if type(value) in (int, float) and isfinite(value) and value > 0:
        return float(value)
    return None


def estimate(frame, options):
    """Return electrical watts, heater watts, heater active, fan active.

    Heat calibration is incremental above fan draw. Fan calibration is an
    average at the chosen operating speed, not a measured speed curve.
    """
    power = frame.get(POWER)
    if power is False:
        return 0.0, 0.0, False, False
    if power is not True:
        return None, None, None, None
    heat = frame.get(HEAT)
    fan = calibrated(options, "fan_watts")
    if type(heat) is not bool:
        return None, None, None, True
    if not heat:
        return fan, 0.0, False, True
    level = frame.get(HEAT_LEVEL)
    thermal = calibrated(options, f"heat_{level}_watts") if level in ("1", "2", "3", "4") else None
    electrical = fan + thermal if fan is not None and thermal is not None else None
    return electrical, thermal, True, True


class EnergyAccounting:
    """Integrate only adjacent observations, never downtime or unknown values."""

    def __init__(self, totals=None):
        self.totals = [0.0] * 4
        if isinstance(totals, list) and len(totals) == 4:
            for index, value in enumerate(totals):
                if type(value) in (int, float) and isfinite(value) and value >= 0:
                    self.totals[index] = float(value)
        self.previous = None
        self.sample_time = None
        self.current = (None, None, None, None)

    def observe(self, frame, options, now, max_gap):
        current = estimate(frame, options)
        if self.previous is not None and self.sample_time is not None:
            elapsed = now - self.sample_time
            if 0 < elapsed <= max_gap:
                for index, (old, new) in enumerate(zip(self.previous, current, strict=True)):
                    # Do not assume the transition time if the samples differ.
                    if old is not None and new is not None and old == new:
                        divisor = 3_600_000 if index < 2 else 3600
                        self.totals[index] += old * elapsed / divisor
        self.previous = current
        self.sample_time = now
        self.current = current

    def invalidate(self):
        self.previous = None
        self.sample_time = None
        self.current = (None, None, None, None)
