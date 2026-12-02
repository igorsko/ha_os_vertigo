# Physical validation checklist

Status: not performed. Record device variant, firmware, HA version and integration version, with credentials removed.

Use normal manufacturer-approved operating conditions, supervise tests, and retain hardware protections. Stop if unexpected behavior occurs; use the manufacturer's instructions to safely stop the appliance. Do not disconnect power to simulate a fault while heating.

| Check | Acceptance |
|---|---|
| Local setup | Read-only connection check, all supported entities available |
| Fan | Nine speeds and supported presets match device |
| Heater | Four levels and temperature commands match device |
| Heater OFF | Heating stops; ventilation remains available |
| Fan OFF after heat | Heater OFF confirmed, fan remains on for at least 30 seconds, then master OFF confirmed |
| Restart of HA while cooling | No automatic replay; new OFF request requires conservative cooling interval |
| Communication loss | Verify with heater inactive or simulator first; no automatic replay |
| Energy | Calibrate fan and incremental heating watts using appropriately rated meter; compare estimates with readings |
| Dashboard | Export, import manually; check renamed entities and mobile layout |
| Diagnostics | No keys, device IDs or network addresses in shared export |

Do not label 1.0 stable until the supervised hardware checks have passed. Record failures and sanitized diagnostics. Estimated energy is not a measurement; no accuracy claim without comparison.
