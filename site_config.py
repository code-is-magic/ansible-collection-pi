"""Controller inputs for an explicitly selected single-host inventory."""
from dataclasses import asdict, dataclass
import os
from pathlib import Path
import re

import yaml

from plugins.filter.pi_payload import LABEL, Target


@dataclass(frozen=True, repr=False)
class PiProfile:
    target: Target
    ssh_public_keys: tuple[str, str]
    wifi_country: str

    def __post_init__(self):
        Target.parse(asdict(self.target))
        if (len(self.ssh_public_keys) != 2
                or any(not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*[.]pub", name)
                       for name in self.ssh_public_keys)
                or len(set(self.ssh_public_keys)) != 2
                or not re.fullmatch("[A-Z]{2}", self.wifi_country)):
            raise SystemExit("Invalid key filenames or Wi-Fi country")


def inventory_path():
    return Path(os.environ.get("PI_INVENTORY", Path(__file__).resolve().with_name("inventory.yml"))).resolve()


def operator():
    host = os.environ.get("PI_DEPLOY_TARGET", "")
    if host in {"all", "localhost", "ungrouped"} or not re.fullmatch(LABEL, host):
        raise SystemExit("Set PI_DEPLOY_TARGET to one configured inventory hostname")
    path = inventory_path()
    try:
        inventory = yaml.safe_load(path.read_text())
        config = yaml.safe_load((path.parent / "host_vars" / (host + ".yml")).read_text())
        target = Target.parse(config["pi_target"])
        if (inventory != {"all": {"hosts": {host: {}}}} or config.get("pi_target_enabled") is not True
                or target.hostname != host or target.control_hostname.endswith((".example", ".example.org", ".invalid"))
                or target.magic_dns.endswith((".example", ".example.org", ".invalid"))):
            raise ValueError
    except (KeyError, OSError, TypeError, ValueError, yaml.YAMLError):
        raise SystemExit("Expected a matching, enabled private inventory and host configuration") from None
    return target, config


def load_profile() -> PiProfile:
    target, config = operator()
    keys = config.get("ssh_public_keys")
    country = config.get("wifi_country")
    if not isinstance(keys, list) or not isinstance(country, str):
        raise SystemExit("Set two ssh_public_keys filenames and a wifi_country")
    return PiProfile(target, tuple(keys), country)
