"""Validate role input and expand explicit @@pi.name@@ tokens, never executable template code."""
from collections.abc import Mapping
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Network
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
# Canonical RFC allocations, expressed as (network octets, prefix length).
# is_private would also accept loopback and documentation ranges for the bridge.
PRIVATE = (
    IPv4Network((bytes([10, 0, 0, 0]), 8)),
    IPv4Network((bytes([172, 16, 0, 0]), 12)),
    IPv4Network((bytes([192, 168, 0, 0]), 16)),
)
SHARED = IPv4Network((bytes([100, 64, 0, 0]), 10))  # RFC 6598 shared address space
TOKEN = re.compile(r"@@pi\.([a-z_0-9]+)@@")


def require(condition, field):
    if not condition:
        raise ValueError("Invalid pi_target field: " + field)


@dataclass(frozen=True)
class Target:
    hostname: str
    architecture: str
    release: str
    user: str
    workspace: str
    tailnet_ipv4: str
    magic_dns: str
    control_hostname: str
    control_ipv4: str
    control_port: int
    bridge_subnet: str
    bridge_gateway: str
    bridge_proxy: str
    bridge_files: str
    timezone: str

    @classmethod
    def parse(cls, raw):
        fields = cls.__annotations__
        require(isinstance(raw, Mapping) and set(raw) == set(fields), "keys")
        for name, kind in fields.items():
            require(isinstance(raw[name], kind) and not isinstance(raw[name], bool), name)
        target = cls(**raw)
        require(target.architecture == "aarch64" and target.release == "trixie", "platform")
        require(re.fullmatch(LABEL, target.hostname), "hostname")
        for name in ("magic_dns", "control_hostname"):
            value = raw[name]
            require(len(value) <= 253 and re.fullmatch(rf"{LABEL}(?:\.{LABEL})+", value), name)
        require(target.magic_dns != target.control_hostname, "control_hostname")
        require(re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", target.user) and target.user != "root", "user")
        require(re.fullmatch(rf"/home/{target.user}(?:/[A-Za-z0-9_][A-Za-z0-9_.-]*)+", target.workspace),
                "workspace")
        require(1 <= target.control_port <= 65535, "control_port")
        require(re.fullmatch(r"[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+)*", target.timezone), "timezone")
        try:
            ZoneInfo(target.timezone)
        except ZoneInfoNotFoundError:
            raise ValueError("Invalid pi_target field: timezone") from None
        try:
            tail = IPv4Address(target.tailnet_ipv4)
            control = IPv4Address(target.control_ipv4)
            bridge = IPv4Network(target.bridge_subnet)
            members = {IPv4Address(raw[key]) for key in ("bridge_gateway", "bridge_proxy", "bridge_files")}
        except ValueError:
            raise ValueError("Invalid pi_target IPv4 address or subnet") from None
        require(tail in SHARED, "tailnet_ipv4")
        example = (target.hostname, target.control_hostname, str(control)) in {
            ("sample-pi", "control.example", "203.0.113.23"),
            ("fixture-pi", "control.example", "203.0.113.23"),
            ("fixture-pi", "controller.example.org", "203.0.113.24"),
        }
        require((control.is_global and not control.is_multicast) or example, "control_ipv4")
        require(str(bridge) == target.bridge_subnet and any(bridge.subnet_of(net) for net in PRIVATE), "bridge_subnet")
        require(len(members) == 3 and all(ip in bridge and ip not in (bridge.network_address, bridge.broadcast_address)
                                          for ip in members), "bridge members")
        return target


def pi_validate_target(raw):
    Target.parse(raw)
    return True


def pi_render(source, raw):
    target = Target.parse(raw)
    require(isinstance(source, str), "payload")
    values = {name: str(value) for name, value in vars(target).items()}
    values.update(relative_workspace=target.workspace[1:],
                  tailnet_prefix=".".join(target.tailnet_ipv4.split(".")[:2]) + ".")

    def substitute(match):
        key = match[1]
        require(key in values, "payload token")
        return values[key]

    # Quoted network markers keep the Compose source valid YAML. Emit the
    # validated IPv4 values in the original scalar form on the device.
    source = re.sub(r'(?m)^( +(?:- )?(?:ipv4_address|subnet|gateway): )"(@@pi[.]bridge_[a-z]+@@)"$', r'\1\2', source)
    result = TOKEN.sub(substitute, source)
    require("@@pi" not in result, "unresolved payload token")
    return result


class FilterModule:
    def filters(self):
        return {"pi_render": pi_render, "pi_validate_target": pi_validate_target}
