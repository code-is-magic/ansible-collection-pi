"""Validate the complete Vite output tree before deployment."""
import hashlib
from pathlib import Path
import re


def release_id(root: Path) -> str:
    if root.is_symlink() or not (root / 'index.html').is_file():
        raise ValueError("Expected a Vite build with index.html")
    digest = hashlib.sha256()
    total = 0
    for path in sorted(root.rglob('*')):
        name = path.relative_to(root).as_posix()
        if path.is_symlink():
            raise ValueError("Build must not include links")
        if path.is_dir() and name == 'assets':
            continue
        if not path.is_file() or not re.fullmatch(
            r'(?:index\.html|assets/font-license\.html|(?:assets/)?[A-Za-z0-9_-][A-Za-z0-9_.-]*\.(?:css|js|svg|png|ico|woff2|webp))', name
        ):
            raise ValueError("Unexpected file in build")
        total += path.stat().st_size
        if total > 4 * 1024 * 1024:
            raise ValueError("Dashboard exceeds 4 MiB static file budget")
        digest.update(name.encode() + b'\0')
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


if __name__ == '__main__':
    print(release_id(Path.cwd()))
