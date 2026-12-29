"""Build and verify the versioned collection, without a Galaxy server."""
import argparse
import gzip
import io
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
# Development tooling stays outside the offline controller distribution.
EXCLUDE = {
    ".github", ".gitignore", "tests/test_ci.py", "ui/.gitignore", ".ansible-lint",
    ".claude", ".copier-answers.yml", ".devcontainer", ".editorconfig", ".gitattributes",
    ".githooks", ".hadolint.yaml", ".mcp.json", ".pre-commit-config.yaml", "AGENTS.md",
    "CLAUDE.md", "REPO.md", "_typos.toml", "compose.yaml", "data", "logs", "make",
    "project.mk", "Makefile", "renovate.json5", "typos.base.toml", "zizmor.yml",
    "tools/dev.py", "ansible", "devkit.toml", ".disclose-allow",
}


def tooling(path):
    return (str(path) in EXCLUDE or path.parts[0] in EXCLUDE or path.name == "PURPOSE.md"
            or path.is_relative_to("docs/template") or path.is_relative_to("tests/sanity"))



def check(condition, message):
    if not condition:
        raise SystemExit(message)


def sources():
    # Ignore controller caches and local credentials even on a developer checkout.
    files = subprocess.check_output(["git","ls-files","-z"],cwd=ROOT).decode().split("\0")
    for name in sorted(filter(None,files)):
        path = Path(name)
        if tooling(path):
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
    # Canonicalize the order of FILES.json, preserving each Galaxy file digest.
    # Archives from different filesystems must not depend on directory traversal order.
    with tarfile.open(source, "r:gz") as raw, target.open("wb") as output, \
            gzip.GzipFile(filename="",fileobj=output,mode="wb",mtime=0) as stream, \
            tarfile.open(fileobj=stream,mode="w") as archive:
        files = json.load(raw.extractfile("FILES.json"))
        files["files"].sort(key=lambda row: row["name"])
        manifest = json.load(raw.extractfile("MANIFEST.json"))
        encoded = json.dumps(files, sort_keys=True, indent=1).encode()
        manifest["file_manifest_file"]["chksum_sha256"] = sha256(encoded).hexdigest()
        overrides = {"FILES.json": encoded, "MANIFEST.json": json.dumps(manifest,sort_keys=True,indent=1).encode()}
        for entry in sorted(raw, key=lambda e: e.name):
            check(entry.isfile() or entry.isdir(), "Unexpected link in collection")
            entry.mtime = entry.uid = entry.gid = 0
            entry.uname = entry.gname = ""
            entry.pax_headers = {}
            if entry.name in overrides:
                entry.size = len(overrides[entry.name])
                archive.addfile(entry, io.BytesIO(overrides[entry.name]))
            else:
                archive.addfile(entry,raw.extractfile(entry) if entry.isfile() else None)


def clean_revision():
    status = subprocess.check_output(["git","status","--porcelain","--untracked-files=all"],cwd=ROOT)
    check(not status, "Release builds require a clean committed checkout")
    return subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT).decode().strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", action="store_true", help="Package only a clean Git commit")
    revision = clean_revision() if parser.parse_args().release else None
    galaxy = Path(sys.executable).with_name("ansible-galaxy")
    check(galaxy.is_file(), "Run make controller-setup for ansible-galaxy")
    config = yaml.safe_load((ROOT/"galaxy.yml").read_text())
    check((config["namespace"],config["name"]) == ("code_is_magic","pi"),"Unexpected collection identity")
    name = f"code_is_magic-pi-{config['version']}.tar.gz"
    check(not DIST.is_symlink() and (INSTALL/PREFIX).resolve() == INSTALL/PREFIX,
          "Unexpected collection output links")
    DIST.mkdir(exist_ok=True)
    paths = set(sources())
    with tempfile.TemporaryDirectory(dir=DIST) as scratch:
        tmp = Path(scratch)
        stage = tmp/PREFIX
        if revision:
            tree = subprocess.check_output(["git","ls-tree","-rz",revision],cwd=ROOT)
            objects = {}
            for record in tree.split(b"\0"):
                if record:
                    header, filename = record.split(b"\t",1)
                    mode, kind, oid = header.decode().split()
                    check(kind == "blob" and mode in {"100644","100755"}, "Unsupported Git entry")
                    objects[Path(filename.decode())] = mode,oid
        for path in sorted(paths):
            dest = stage/path
            dest.parent.mkdir(parents=True,exist_ok=True)
            if revision:
                mode,oid = objects[path]
                dest.write_bytes(subprocess.check_output(["git","cat-file","blob",oid],cwd=ROOT))
                dest.chmod(0o755 if mode == "100755" else 0o644)
            else:
                shutil.copy(ROOT/path,dest)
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
        if revision:
            check(clean_revision() == revision, "Revision changed while building")
            print(f"Clean revision {revision}")
        digest = sha256(artifact.read_bytes()).hexdigest()
        artifact.replace(DIST/name)
        checksum = tmp/(name+".sha256")
        checksum.write_text(f"{digest}  {name}\n")
        checksum.replace(DIST/checksum.name)
        print(f"Verified {len(expected)} files, SHA-256 {digest}")


if __name__=="__main__":
    main()
