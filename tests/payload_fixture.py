"""Test helpers against the same rendered source bytes that Ansible installs."""
from pathlib import Path
import runpy
import tempfile

import yaml
from plugins.filter.pi_payload import pi_render

ROOT = Path(__file__).resolve().parents[1]
TARGET = yaml.safe_load((ROOT / 'host_vars/demo-pi.yml').read_text())['pi_target']


def role_sources(section, root=ROOT):
    """Scan source files without treating Python runtime caches as inputs."""
    for path in (root / "roles").glob(f"*/{section}/**/*"):
        if "__pycache__" in path.relative_to(root).parts or path.suffix == ".pyc":
            continue
        if path.is_file():
            yield path


def controller_sources():
    """Resolve the source map for localhost fixtures with no inventory directory."""
    text = (ROOT / 'group_vars/all/sources.yml').read_text()
    return yaml.safe_load(text.replace('{{ (pi_controller_root | default(inventory_dir)) }}', str(ROOT)))


def render_file(path, target=TARGET):
    return pi_render(Path(path).read_text(), target)


def run_payload(path, target=TARGET):
    with tempfile.TemporaryDirectory() as root:
        script = Path(root) / Path(path).name
        script.write_text(render_file(path, target))
        return runpy.run_path(str(script))
