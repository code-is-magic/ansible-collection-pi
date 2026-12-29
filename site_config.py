"""Explicit public lab settings. No external controller or credential integration."""
from dataclasses import dataclass
import os
from pathlib import Path
import re

import yaml

from filter_plugins.pi_payload import Target


@dataclass(frozen=True, repr=False)
class PiProfile:
    target: Target
    ssh_public_keys: tuple[str, str]
    wifi_country: str

    def __post_init__(self):
        if (self.target.hostname not in {"demo-pi","fixture-pi"}
                or len(self.ssh_public_keys) != 2
                or any(not isinstance(name,str) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*[.]pub", name)
                       for name in self.ssh_public_keys)
                or len(set(self.ssh_public_keys)) != 2
                or not re.fullmatch("[A-Z]{2}", self.wifi_country)):
            raise SystemExit("Invalid lab hostname, key filenames or Wi-Fi country")


def load_profile() -> PiProfile:
    config = yaml.safe_load((Path(__file__).resolve().parent / "host_vars/demo-pi.yml").read_text())
    if not (config.get("pi_target_enabled") is True and os.environ.get("PI_DEPLOY_TARGET") == "demo-pi"
            and config["pi_target"]["hostname"] == "demo-pi"):
        raise SystemExit("Explicitly configure an operator target before building an image")
    keys = config.get("ssh_public_keys")
    country = config.get("wifi_country")
    if not isinstance(keys, list) or not isinstance(country, str):
        raise SystemExit("Set two ssh_public_keys filenames and a wifi_country")
    return PiProfile(Target.parse(config["pi_target"]), tuple(keys), country)
