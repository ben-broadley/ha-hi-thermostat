"""Run tests/core on a newer Home Assistant than the test plugin was released for.

The climate names used here arrived in 2026.12; the newest plugin targets 2026.10.
Delete this file once a 2026.12 plugin exists.
"""

import sys

import homeassistant  # noqa: F401  # must load before httpx
import homeassistant.components.logger as logger
import pytest
from homeassistant.components.logger import helpers

logger._clear_logger_overwrites = helpers._clear_logger_overwrites
sys.path.insert(0, ".")
plugin = "pytest_homeassistant_custom_component.plugins"
sys.exit(pytest.main(["-p", plugin, "tests/core", *sys.argv[1:]]))
