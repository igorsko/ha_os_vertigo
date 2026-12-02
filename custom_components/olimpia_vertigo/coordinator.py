"""One serialized local connection shared by every entity."""

import asyncio
from datetime import UTC, datetime, timedelta
import logging
from time import monotonic

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import VertigoAPI, VertigoError
from .energy import EnergyAccounting
from .const import CONF_DEVICE_ID, CONF_INTERVAL, CONF_LOCAL_KEY, DOMAIN, HEAT, POWER

_LOGGER = logging.getLogger(__name__)
COOLDOWN_SECONDS = 30
HEATER_CONFIRM_RETRIES = 3
HEATER_CONFIRM_INTERVAL = 1


class VertigoCoordinator(DataUpdateCoordinator):
    """Run blocking I/O off the event loop and serialize status and commands."""

    def __init__(self, hass, entry):
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            config_entry=entry,
            update_interval=timedelta(seconds=entry.options.get(CONF_INTERVAL, 15)),
            always_update=True,
        )
        self.api = VertigoAPI(entry.data[CONF_DEVICE_ID], entry.data["host"], entry.data[CONF_LOCAL_KEY])
        self.lock = asyncio.Lock()
        self.snapshot = {}
        self.closed = False
        self.cooldown_until = 0.0
        self.cooldown_uncertain = True
        self.cooldown_store = Store(hass, 1, f"{DOMAIN}.cooldown.{entry.entry_id}")
        self.command_generation = 0
        self.shutdown_lock = asyncio.Lock()
        self.energy_store = Store(hass, 1, f"{DOMAIN}.energy.{entry.entry_id}")
        self.energy = EnergyAccounting()
        self.energy_save_pending = False
        self.energy_loaded = False
        self.consecutive_failures = 0
        self.last_success = None
        self.last_failure = None
        self.last_error_kind = None
        self.parameter_seen = {}
        self.last_frame_keys = set()

    async def async_load_cooldown(self):
        """Restart with a conservative full cooling period on the next OFF request."""
        stored = await self.cooldown_store.async_load()
        # Even a clean previous state cannot rule out external heater use while offline.
        self.cooldown_uncertain = True
        if not isinstance(stored, dict) or stored.get("pending") is not False:
            self.cooldown_until = monotonic() + COOLDOWN_SECONDS

    async def _mark_cooldown_pending(self):
        self.cooldown_uncertain = True
        await self.cooldown_store.async_save({"pending": True})

    async def _mark_cooldown_complete(self):
        await self.cooldown_store.async_save({"pending": False})
        self.cooldown_uncertain = False
        self.cooldown_until = 0.0

    async def async_load_energy(self):
        stored = await self.energy_store.async_load()
        self.energy_loaded = True
        self.energy = EnergyAccounting((stored or {}).get("totals"))

    def _energy_observe(self, frame):
        self.energy.observe(
            frame, self.config_entry.options, monotonic(),
            self.update_interval.total_seconds() * 2,
        )
        if not self.energy_save_pending:
            self.energy_save_pending = True
            self.energy_store.async_delay_save(self._energy_save_data, 30)

    def _energy_save_data(self):
        self.energy_save_pending = False
        return {"totals": list(self.energy.totals)}

    def _record_frame(self, frame):
        now = monotonic()
        self.last_success = datetime.now(UTC).isoformat()
        if self.consecutive_failures:
            _LOGGER.info("Vertigo local communication recovered")
        self.consecutive_failures = 0
        self.last_error_kind = None
        # External controls can reactivate heat during a cooling interval.
        if frame.get(HEAT) is True:
            self.cooldown_uncertain = True
        self.last_frame_keys = set(frame)
        self.parameter_seen.update({dp: now for dp in frame})

    def _record_failure(self, kind):
        self.cooldown_uncertain = True
        self.consecutive_failures += 1
        self.last_failure = datetime.now(UTC).isoformat()
        self.last_error_kind = kind
        self.energy.invalidate()
        self.snapshot.clear()
        self.parameter_seen.clear()
        self.last_frame_keys.clear()

    def parameter_is_fresh(self, dp):
        seen = self.parameter_seen.get(dp)
        return seen is not None and monotonic() - seen <= 2 * self.update_interval.total_seconds()

    async def _run(self, method, *args):
        # A cancelled caller must not release the lock while its worker owns the socket.
        task = self.hass.async_add_executor_job(method, *args)
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            try:
                await task
            except Exception:
                pass
            raise

    async def _async_update_data(self):
        async with self.lock:
            if self.closed:
                raise UpdateFailed("Connection closed")
            try:
                frame = await self._run(self.api.status)
                self._record_frame(frame)
                self._energy_observe(frame)
                self.snapshot = {**self.snapshot, **frame}
                return dict(self.snapshot)
            except VertigoError as err:
                self._record_failure("status_read_failed")
                raise UpdateFailed("Vertigo is unreachable or credentials are invalid") from err

    async def _read_locked(self):
        """Read fresh parameters rather than trusting a merged snapshot."""
        frame = await self._run(self.api.status)
        self._record_frame(frame)
        self._energy_observe(frame)
        self.snapshot = {**self.snapshot, **frame}
        self.async_set_updated_data(dict(self.snapshot))
        return frame

    async def _write_locked(self, values):
        frame = await self._run(self.api.command, values)
        self._record_frame(frame)
        self._energy_observe(frame)
        self.snapshot = {**self.snapshot, **frame}
        self.async_set_updated_data(dict(self.snapshot))
        return frame

    async def _confirm_heater_off_locked(self, frame, require_fan=False):
        """Read back delayed or partial status without replaying the write."""
        for attempt in range(HEATER_CONFIRM_RETRIES + 1):
            if frame.get(HEAT) is False and (
                not require_fan or frame.get(POWER) is True
            ):
                return True
            if attempt < HEATER_CONFIRM_RETRIES:
                await asyncio.sleep(HEATER_CONFIRM_INTERVAL)
                frame = await self._read_locked()
        self.last_error_kind = "heater_off_unconfirmed"
        self.last_failure = datetime.now(UTC).isoformat()
        _LOGGER.warning(
            "Heater OFF not confirmed after %s additional reads (DP 103: %s, DP 1: %s)",
            HEATER_CONFIRM_RETRIES,
            frame.get(HEAT) if type(frame.get(HEAT)) is bool else "missing or invalid",
            frame.get(POWER) if type(frame.get(POWER)) is bool else "missing or invalid",
        )
        return False

    async def _power_off_locked(self):
        """Confirm master OFF without replaying the command."""
        frame = await self._write_locked({POWER: False})
        for attempt in range(HEATER_CONFIRM_RETRIES + 1):
            if frame.get(POWER) is False:
                await self._mark_cooldown_complete()
                return
            if attempt < HEATER_CONFIRM_RETRIES:
                await asyncio.sleep(HEATER_CONFIRM_INTERVAL)
                frame = await self._read_locked()
        self.cooldown_uncertain = True
        self.last_error_kind = "power_off_unconfirmed"
        self.last_failure = datetime.now(UTC).isoformat()
        raise HomeAssistantError("Appliance shutdown was not confirmed")

    def _ensure_open(self):
        if self.closed:
            raise HomeAssistantError("Vertigo connection is closed")

    async def command(self, values):
        """Coordinate every master-power-off command, including zero fan speed."""
        try:
            if values.get(POWER) is False:
                if values != {POWER: False}:
                    raise HomeAssistantError("Unsupported combined shutdown command")
                async with self.shutdown_lock:
                    await self._shutdown()
                return
            async with self.lock:
                self._ensure_open()
                if values.get(POWER) is True or values.get(HEAT) is True:
                    # Explicit restart supersedes a pending full shutdown.
                    self.command_generation += 1
                    if values.get(HEAT) is True:
                        await self._mark_cooldown_pending()
                if values.get(HEAT) is False:
                    await self._mark_cooldown_pending()
                    # A later fan-off request must still honor the cooling period.
                    self.cooldown_until = max(self.cooldown_until, monotonic() + COOLDOWN_SECONDS)
                frame = await self._write_locked(values)
                if values.get(HEAT) is False:
                    if not await self._confirm_heater_off_locked(frame):
                        raise HomeAssistantError("Heater shutdown was not confirmed")
                    self.cooldown_until = monotonic() + COOLDOWN_SECONDS
                    self.cooldown_uncertain = False
        except VertigoError as err:
            self._record_failure("command_or_readback_failed")
            self.async_set_update_error(UpdateFailed("Local command failed"))
            raise HomeAssistantError("Command failed; check the Vertigo state") from err

    async def _shutdown(self):
        async with self.lock:
            self._ensure_open()
            generation = self.command_generation
            frame = await self._read_locked()
            if frame.get(POWER) is False:
                await self._mark_cooldown_complete()
                return
            if frame.get(POWER) is not True or type(frame.get(HEAT)) is not bool:
                raise HomeAssistantError("Cannot confirm heater and fan state")
            if frame[HEAT]:
                await self._mark_cooldown_pending()
                frame = await self._write_locked({HEAT: False})
                if not await self._confirm_heater_off_locked(frame, require_fan=True):
                    raise HomeAssistantError("Cannot confirm heater off with fan running")
                self.cooldown_until = monotonic() + COOLDOWN_SECONDS
                self.cooldown_uncertain = False
            elif self.cooldown_uncertain:
                await self._mark_cooldown_pending()
                self.cooldown_until = monotonic() + COOLDOWN_SECONDS
                self.cooldown_uncertain = False
            delay = max(0.0, self.cooldown_until - monotonic())
            if not delay:
                await self._power_off_locked()
                return

        # Leave polling and explicit restart commands responsive during cooling.
        await asyncio.sleep(delay)
        async with self.lock:
            self._ensure_open()
            if generation != self.command_generation:
                return
            if self.cooldown_uncertain or monotonic() < self.cooldown_until:
                raise HomeAssistantError("Cooling period changed; request shutdown again")
            frame = await self._read_locked()
            if frame.get(POWER) is False:
                await self._mark_cooldown_complete()
                return
            if frame.get(POWER) is not True or frame.get(HEAT) is not False:
                self.cooldown_uncertain = True
                raise HomeAssistantError("Heater or fan state changed during cooling")
            await self._power_off_locked()

    async def close(self):
        async with self.lock:
            self.closed = True
            await self._run(self.api.close)
            if self.energy_loaded:
                await self.energy_store.async_save({"totals": list(self.energy.totals)})
