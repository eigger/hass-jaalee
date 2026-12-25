"""Test component setup, unload, and reload lifecycles for Jaalee."""

from __future__ import annotations

import sys
from unittest.mock import MagicMock, patch

import pytest
from habluetooth import get_manager
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.jaalee import get_entry_id_from_device
from custom_components.jaalee.coordinator import (
    JaaleePassiveBluetoothProcessorCoordinator,
)

from .conftest import IBEACON_JAALEE_DATA, make_service_info


async def test_setup_and_unload(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    """Test full setup and clean unload."""
    assert loaded_entry.state is ConfigEntryState.LOADED
    assert isinstance(
        loaded_entry.runtime_data, JaaleePassiveBluetoothProcessorCoordinator
    )

    # Unload entry
    assert await hass.config_entries.async_unload(loaded_entry.entry_id)
    await hass.async_block_till_done()

    assert loaded_entry.state is ConfigEntryState.NOT_LOADED


async def test_reload_entry(hass: HomeAssistant, loaded_entry: MockConfigEntry) -> None:
    """Test reloading the config entry."""
    assert loaded_entry.state is ConfigEntryState.LOADED

    assert await hass.config_entries.async_reload(loaded_entry.entry_id)
    await hass.async_block_till_done()

    assert loaded_entry.state is ConfigEntryState.LOADED


async def test_get_entry_id_from_device(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    """Test retrieving entry ID from device registry."""
    dev_reg = dr.async_get(hass)
    device_entries = dr.async_entries_for_config_entry(dev_reg, loaded_entry.entry_id)
    assert len(device_entries) > 0
    device = device_entries[0]

    entry_id = await get_entry_id_from_device(hass, device.id)
    assert entry_id == loaded_entry.entry_id

    # Unknown device raises ValueError
    with pytest.raises(ValueError, match="Unknown device_id"):
        await get_entry_id_from_device(hass, "non_existent_device")

    # Device without config entries raises ValueError
    mock_empty_device = MagicMock(config_entries=set())
    with patch.object(dev_reg, "async_get", return_value=mock_empty_device):
        with pytest.raises(ValueError, match="No config entries for device"):
            await get_entry_id_from_device(hass, "empty_device_id")


@pytest.mark.parametrize("connectable", [True, False])
async def test_entities_created_from_scanner(
    hass: HomeAssistant,
    enable_bluetooth: None,
    entry: MockConfigEntry,
    connectable: bool,
) -> None:
    """Test advertisements reach the entry from any scanner type (issue #24)."""
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Go through the Bluetooth manager so its connectable filter is applied.
    # The payload also triggers discovery of the core iBeacon integration, whose
    # library is not installed in the test environment.
    with patch.dict(sys.modules, {"ibeacon_ble": MagicMock()}):
        get_manager().scanner_adv_received(
            make_service_info(data=IBEACON_JAALEE_DATA, connectable=connectable)
        )
        await hass.async_block_till_done(wait_background_tasks=True)

    assert dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    states = {
        entity.unique_id.rsplit("-", 1)[-1]: state.state
        for entity in er.async_entries_for_config_entry(
            er.async_get(hass), entry.entry_id
        )
        if (state := hass.states.get(entity.entity_id))
    }
    assert states == {"battery": "100", "temperature": "25.0", "humidity": "50.0"}
