# Olimpia Splendid Vertigo for Home Assistant

Independent custom integration for local control of the OS Home / Tuya 3.3 Vertigo variant. Uses [TinyTuya](https://github.com/jasonacox/tinytuya), without LocalTuya or a cloud connection for normal operation.

**Version 0.4.0 (pending validation)** adds estimated energy accounting and preserves coordinated heater cooldown. The parameter map comes from an OS Home device schema and commands previously checked through LocalTuya. Automated tests target Home Assistant 2026.10.0 with a simulated transport; the standalone integration and cooldown sequence have not yet been validated on physical hardware. Compatibility with other Vertigo variants is unverified.

![Example Vertigo dashboard](docs/images/vertigo-dashboard.png)

*Example dashboard using the existing LocalTuya entities. The standalone component exposes the same functions and adds a separate oscillation switch. The image contains only the Vertigo card.*

## Features

- Fan power and nine speed levels.
- Horizontal oscillation, also exposed as a separate switch.
- Normal, Sleep, Turbo and Fresh presets.
- Heater on/off, four heating levels, target and ambient temperature.
- Coordinated shutdown: heater OFF confirmation, 30-second fan cooldown, then master power OFF.
- UV lamp and acoustic signal; switch off the acoustic signal for silent operation.
- Timer disabled or 1–8 hours, remaining minutes and raw fault code.
- Manual setup wizard, connection check, address/key reconfiguration and configurable polling.

Heater OFF disables heating while preserving fan power. Fan OFF switches off the whole appliance after confirming heater OFF and allowing 30 seconds of cooling when heating was active. An explicit restart supersedes pending shutdown. On communication failure, the integration does not send an unconfirmed power-off command. This software sequence is not a substitute for hardware protection and cannot control shutdowns initiated outside Home Assistant. The countdown uses a monotonic clock and cooling intent is persisted; a restart requires a new shutdown request and conservative cooling interval. The device's own timer, physical controls and other clients are outside this coordination. Setting a temperature does not turn heating on. Manual fan speed returns the fan preset to Normal. No commands are replayed automatically after reconnecting.

## Requirements

- Home Assistant **2026.10.0 or newer**. Only 2026.10.0 has been tested.
- Vertigo with the parameter map in [docs/parameters.md](docs/parameters.md) and Tuya protocol **3.3**.
- Home Assistant can reach the device on TCP 6668.
- Your device's IP address/hostname, device ID and 16-byte local key.

The component does **not** retrieve a local key automatically. OS Home account linking to the Tuya developer platform may not be available for every OEM account. See [parameter recovery](docs/parameters-recovery.md), including an optional Android emulator method.

## Install with HACS

1. In HACS, open the menu → **Custom repositories**.
2. Add `https://github.com/igorsko/ha_os_vertigo`, category **Integration**.
3. Download **Olimpia Splendid Vertigo** and restart Home Assistant.
4. Disable any existing local integration for this same device and close OS Home before the connection check.
5. Open **Settings → Devices & services → Add integration → Olimpia Splendid Vertigo**.
6. Enter a name, address, device ID and local key. The wizard performs a read-only local status check.

This is a HACS custom repository, not a claim of inclusion in the HACS default catalogue or an official Home Assistant integration.

## Manual installation

Copy only `custom_components/olimpia_vertigo` from this repository into `/config/custom_components/olimpia_vertigo`, restart Home Assistant, then follow steps 4–6 above. Keep the directory name `olimpia_vertigo`; it is the integration domain, independent of the GitHub repository name.

## Installazione e utilizzo in italiano

In HACS aggiungi questo repository come **Integrazione personalizzata**, scaricalo e riavvia Home Assistant. In **Impostazioni → Dispositivi e servizi → Aggiungi integrazione** cerca **Olimpia Splendid Vertigo**. Inserisci i parametri del tuo dispositivo: indirizzo, ID e chiave locale. Il modulo è disponibile in italiano.

Prima della verifica chiudi OS Home e disabilita l'altra integrazione locale dello stesso Vertigo. Il dispositivo potrebbe non gestire più connessioni locali contemporaneamente. Per tornare alla configurazione precedente, disabilita questo componente e riabilita l'integrazione precedente: non è necessario riassociare il dispositivo.

Le entità nuove hanno identificatori propri: la plancia precedente non viene sostituita automaticamente. Puoi aggiungerle dal dispositivo tramite **Aggiungi alla plancia**, oppure adattare [l'esempio YAML](examples/dashboard.yaml) agli ID assegnati nel tuo sistema.

**Silenzioso:** disattiva **Segnale acustico**. **Riscaldamento spento:** spegne il riscaldamento lasciando la ventilazione disponibile. **Ventilatore spento:** spegne il riscaldamento, ne verifica lo stato e mantiene la ventola accesa per 30 secondi se il riscaldamento era attivo. Poi spegne l'apparecchio. Un comando di riaccensione annulla lo spegnimento in attesa. La sequenza non è ancora collaudata sul dispositivo reale. Un riavvio o lo scaricamento dell'integrazione può interrompere il raffreddamento programmato; i comandi esterni a Home Assistant e il timer interno non sono intercettati. Le protezioni hardware originali restano indispensabili. La temperatura viene inviata come intero da 1 a 30 °C, secondo lo schema rilevato.

## Troubleshooting

- **Cannot connect:** verify the address, firewall and local key; close other clients. Reserve the address in the router's DHCP settings.
- **Key changed:** a new pairing may replace it. Obtain the current key and use the integration's **Reconfigure** menu.
- **Unavailable:** communication has failed or a required parameter is missing. The integration does not invent a device state.
- **Command did not apply:** the UI reflects read-back status rather than an assumed success. Check the mode and device directly.
- **Fault code:** raw bitmap only; meanings of individual flags have not been established.
- **Different model/firmware:** do not assume this parameter map applies. Open an issue with sanitized diagnostics and model details, never a key or account dump.

## Development and validation

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements-test.txt
.venv/bin/python -m pytest -q
.venv/bin/ruff check .
```

Tests include simulated cooldown ordering and rejection of unconfirmed heater shutdown, as well as wire types, all nine speed round trips, heater semantics, read-back state, failure handling, serialized I/O, cancellation, sanitized diagnostics and actual Home Assistant platform loading/unloading and config flows. They do not command real hardware.

The integration uses one serialized local client, executor-based blocking I/O and a shared [Home Assistant update coordinator](https://developers.home-assistant.io/docs/integration_fetching_data/). Polling defaults to 15 seconds and can be changed to 10–120 seconds through **Options**. Credentials remain in Home Assistant's configuration storage and are excluded from integration diagnostics.

## License

Copyright (c) 2026 igorsko and ha_os_vertigo contributors.

The project is distributed under the [GNU General Public License, version 3 (GPL-3.0-only)](LICENSE). The original MIT copyright and permission notice is retained in [LICENSES/MIT.txt](LICENSES/MIT.txt) for previously MIT-licensed code; existing MIT grants remain valid. TinyTuya is a separately installed MIT-licensed dependency.

Community project, not affiliated with Olimpia Splendid, Tuya or Home Assistant. Product information: [Olimpia Splendid Vertigo](https://www.olimpiasplendid.it/trattamento-aria/purificatori-daria/vertigo).

## Energy accounting (0.2.2)

Configure average fan watts and incremental resistance watts for each of the four heating levels under integration Options. Zero means uncalibrated. Use a plug power meter to measure fan-only draw and subtract it from combined heating draw at each level. No manufacturer wattage defaults are assumed. The six new sensors expose estimated electrical/thermal watts, cumulative electrical/thermal kWh and observed heating/fan hours. Electrical kWh has the energy device class and total-increasing state class for Home Assistant Energy; do not add both thermal and electrical counters as electricity consumption. Totals persist per configuration entry. Unknown samples, outages, long gaps and intervals with differing endpoint states are not integrated for the affected metric. Estimates can undercount and do not measure standby, UV, speed-specific draw or thermostat cycling between observations. Thermal watts are incremental resistance input, not measured useful heat. Abrupt shutdown may lose recent unsaved increments. No changes to cooldown control. Hardware and downstream integration compatibility still require validation.

## Shutdown confirmation (0.2.3)

Heater OFF is written once. If the first status response is delayed or incomplete, up to three additional read-only polls are attempted at one-second intervals. Full appliance shutdown still requires explicit heater-off and fan-on confirmation in a fresh frame, followed by 30 seconds of cooling and a final state check. If confirmation fails, master power is not switched off. Hardware validation is pending.

## Connection diagnostics (0.2.4)

Diagnostics expose the last successful and failed communication timestamps, consecutive transport failures, the last error category and stale datapoint IDs. A transport failure invalidates cached observations; normal polling attempts recovery without replaying commands. Partial responses expire individual parameters after twice the polling interval. The error categories do not prove an authentication failure. Shutdown confirmation still requires a fresh response and retains the 30-second cooling sequence. The integration uses standard Home Assistant entities and has no dependency on Smart Heating Energy Manager.

## Persistent cooling guard (0.2.5)

Cooling intent is stored before heater commands. After a restart or communication failure, a new full shutdown request requires a fresh confirmed heater-off state and a conservative 30-second delay. A loss of communication or observed heater reactivation during cooling invalidates the pending shutdown. Shutdown commands are never replayed automatically after restart. Physical validation remains required.

## Optional dashboard (0.3.0)

In Developer Tools → Actions, run `olimpia_vertigo.export_dashboard` and select your Vertigo configuration entry. Copy the returned `views` configuration into a new dashboard's raw configuration editor, or append its single view to an existing `views` list (JSON is valid YAML). It groups ventilation, heating, functions, estimated energy and diagnostics, using the actual enabled entity IDs including renamed entities. The integration does not create, replace or modify dashboards automatically. No custom frontend dependency or Smart Heating Energy Manager dependency is required. Review the view before saving. Existing dashboards remain untouched.

## Final shutdown confirmation (0.4.0)

Master OFF now requires an explicit readback of power OFF, with bounded read-only retries. An ambiguous response is reported as an error rather than success, and the cooling guard remains uncertain. No write is replayed by the coordinator. See [physical validation checklist](docs/physical-validation.md) before considering a stable release.
