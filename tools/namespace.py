"""Pure mapping for a verified, separately staged collection runtime."""
from pathlib import PurePosixPath
import re


def render_text(source: str, namespace: str) -> str:
    """Map the service prefix in UTF-8 source, without evaluating templates."""
    if not isinstance(namespace, str) or not re.fullmatch("[a-z][a-z0-9]{0,30}", namespace):
        raise ValueError("Expected a lowercase service namespace of 1 to 31 characters")
    if not isinstance(source, str):
        raise TypeError("Expected text")
    # One pass prevents reprocessing the supplied namespace when it ends in demo.
    replacements = {
        "demo-": namespace + "-", "demo_": namespace + "_",
        "DEMO_": namespace.upper() + "_", "Demo Pi": namespace.capitalize() + " Pi",
        "Demo-Pi": namespace.capitalize() + "-Pi",
    }
    return re.sub("demo-|demo_|DEMO_|Demo Pi|Demo-Pi", lambda m: replacements[m[0]], source)


def render_name(path: str, namespace: str) -> str:
    """Return a relative archive path. The caller must also reject links and collisions."""
    if not isinstance(path, str) or not path or "\x00" in path or "\\" in path:
        raise ValueError("Expected a relative POSIX path")
    name = PurePosixPath(path)
    if path == "." or name.is_absolute() or path != name.as_posix() or ".." in name.parts:
        raise ValueError("Invalid archive path")
    return render_text(path, namespace)
