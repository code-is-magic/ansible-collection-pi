"""Native collection filter tests with the disabled example target."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from ansible_collections.code_is_magic.pi.plugins.filter.pi_payload import FilterModule


def example() -> dict:
    settings = Path(__file__).resolve().parents[4] / "host_vars" / "demo-pi.yml"
    return yaml.safe_load(settings.read_text())["pi_target"]


def test_literal_replacement() -> None:
    target = example()
    filters = FilterModule().filters()
    assert filters["pi_validate_target"](target)
    assert filters["pi_render"]("{{ opaque }} @@pi.user@@", target) == "{{ opaque }} " + target["user"]


def test_reject_unsafe_input() -> None:
    filters = FilterModule().filters()
    with pytest.raises(ValueError, match="workspace"):
        filters["pi_validate_target"](dict(example(), workspace="/tmp/../bad"))
    with pytest.raises(ValueError, match="payload token"):
        filters["pi_render"]("@@pi.missing@@", example())
