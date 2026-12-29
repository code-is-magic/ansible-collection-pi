"""Build and verify the versioned collection, without a Galaxy server."""
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

import yaml

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
INSTALL = ROOT / ".collections"
PREFIX = Path("ansible_collections/code_is_magic/pi")
EXCLUDE = {".github", ".gitignore", "tests/test_ci.py", "ui/.gitignore"}


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def sources():
    # Ignore controller caches and local credentials even on a developer checkout.
    files = subprocess.check_output(["git","ls-files","-z"],cwd=ROOT).decode().split("\0")
    for name in sorted(filter(None,files)):
        path = Path(name)
        if name in EXCLUDE or path.parts[0] in EXCLUDE:
            continue
        check(not any(p.startswith((".env",".build",".venv",".claude",".collections")) or
                      p in ("node_modules","profiles","dist","__pycache__") for p in path.parts)
              and path.suffix not in {".key",".pem",".vault",".img",".xz",".gz",".p12"},
              "Unexpected private or generated input")
        source = ROOT/path
        check(source.is_file() and not source.is_symlink() and source.resolve() == source,
              "Missing or linked tracked input")
        yield path


def normalize(source, target):
    # Keep the Galaxy manifests and bytes, discard local owner and timestamp metadata.
    with tarfile.open(source, "r:gz") as raw, target.open("wb") as output, \
            gzip.GzipFile(filename="",fileobj=output,mode="wb",mtime=0) as stream, \
            tarfile.open(fileobj=stream,mode="w") as archive:
        for entry in sorted(raw, key=lambda e: e.name):
            check(entry.isfile() or entry.isdir(), "Unexpected link in collection")
            entry.mtime = entry.uid = entry.gid = 0
            entry.uname = entry.gname = ""
            entry.pax_headers = {}
            archive.addfile(entry,raw.extractfile(entry) if entry.isfile() else None)


def main():
    galaxy = Path(sys.executable).with_name("ansible-galaxy")
    check(galaxy.is_file(), "Run make setup for ansible-galaxy")
    config = yaml.safe_load((ROOT/"galaxy.yml").read_text())
    check((config["namespace"],config["name"]) == ("code_is_magic","pi"),"Unexpected collection identity")
    name = f"code_is_magic-pi-{config['version']}.tar.gz"
    check(not DIST.is_symlink() and not INSTALL.is_symlink(), "Unexpected collection output links")
    DIST.mkdir(exist_ok=True)
    paths = set(sources())
    with tempfile.TemporaryDirectory(dir=DIST) as scratch:
        tmp = Path(scratch)
        stage = tmp/PREFIX
        for path in sorted(paths):
            (stage/path).parent.mkdir(parents=True,exist_ok=True)
            shutil.copy(ROOT/path,stage/path)
        subprocess.run([galaxy,"collection","build","--output-path",tmp],cwd=stage,check=True)
        artifact = tmp/"normalized"/name
        artifact.parent.mkdir()
        normalize(tmp/name,artifact)
        env = dict(os.environ,ANSIBLE_COLLECTIONS_PATH=str(INSTALL))
        subprocess.run([galaxy,"collection","install","--offline","--no-deps","--force",
                        "-p",INSTALL,artifact],cwd=ROOT,env=env,check=True)
        installed = INSTALL/PREFIX
        expected = paths - {Path("galaxy.yml")}
        manifest = json.loads((installed/"FILES.json").read_text())
        actual = {Path(row["name"]) for row in manifest["files"] if row["ftype"]=="file"}
        check(expected==actual, f"Unexpected collection entries: {sorted(map(str,actual^expected))}")
        check(all((installed/p).read_bytes()==(ROOT/p).read_bytes() for p in expected),
              "Installed collection differs from the checkout")
        digest = sha256(artifact.read_bytes()).hexdigest()
        artifact.replace(DIST/name)
        checksum = tmp/(name+".sha256")
        checksum.write_text(f"{digest}  {name}\n")
        checksum.replace(DIST/checksum.name)
        print(f"Verified {len(expected)} files, SHA-256 {digest}")


if __name__=="__main__":
    main()
