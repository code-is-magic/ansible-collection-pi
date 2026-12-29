"""Run offline Molecule with temporary state and no host inventory or SSH agent."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    bin_dir = Path(sys.executable).parent
    program = bin_dir / "molecule"
    if not os.access(program, os.X_OK):
        raise SystemExit("Missing project Molecule. Run make setup-dev.")
    with tempfile.TemporaryDirectory(prefix="pi-role-tests-") as scratch:
        env = dict(HOME=scratch, XDG_CACHE_HOME=scratch + "/cache",
                   PATH=str(bin_dir) + os.pathsep + os.environ["PATH"],
                   LANG="en_US.UTF-8" if sys.platform == "darwin" else "C.UTF-8",
                   ANSIBLE_COLLECTIONS_PATH=str(ROOT / ".collections"),
                   ANSIBLE_CONFIG=str(ROOT / "ansible.cfg"),
                   MOLECULE_OFFLINE="true", PI_TEST_ROOT=scratch)
        subprocess.run([program, "--env-file", scratch + "/unused.yml", "test", "--all"],
                       cwd=ROOT, env=env, check=True, timeout=300)


if __name__ == "__main__":
    main()
