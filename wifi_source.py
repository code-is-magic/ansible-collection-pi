"""Explicit local input. There is no credential-manager integration."""
import json
import os
from pathlib import Path
import stat


def read_wifi() -> tuple[str, str]:
    raw = os.environ.get("PI_WIFI_FILE")
    if not raw or not Path(raw).is_absolute():
        raise SystemExit("Set PI_WIFI_FILE to an absolute path outside the project")
    path = Path(raw)
    if path.resolve().is_relative_to(Path(__file__).resolve().parent):
        raise SystemExit("Keep private input outside the project")
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or info.st_mode & 0o077 or info.st_size > 4096):
                raise SystemExit("Expected a private file owned by this user, mode 0600 or stricter")
            data = json.loads(stream.read(4097))
        if not isinstance(data, dict) or set(data) != {"ssid", "password"}:
            raise ValueError
        ssid, password = data["ssid"], data["password"]
        if not (isinstance(ssid, str) and 1 <= len(ssid.encode()) <= 32 and ssid.isprintable()
                and isinstance(password, str) and password.isascii() and password.isprintable()
                and 8 <= len(password) <= 63):
            raise ValueError
        return ssid, password
    except (OSError, ValueError, RecursionError):
        raise SystemExit("Expected private JSON with valid ssid and password fields") from None
