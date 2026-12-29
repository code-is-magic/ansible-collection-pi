"""Validate the Pi MBR and compare readback allowing macOS metadata on FAT."""
from pathlib import Path
from pyfatfs.PyFatFS import PyFatFS

SEEDS = ('network-config', 'user-data', 'setup.sh', 'ts.tgz', 'join.key')


def boot_range(image: Path) -> tuple[int, int]:
    with image.open('rb') as disk:
        mbr = disk.read(512)
    if len(mbr) != 512 or mbr[510:] != b'\x55\xaa' or mbr[450] not in (11, 12) or mbr[466] != 0x83:
        raise SystemExit('Expected a Pi FAT32 and Linux partition table')
    start, length, root, sectors = (
        int.from_bytes(mbr[n:n + 4], 'little') * 512 for n in (454, 458, 470, 474))
    end = start + length
    if not (0 < start < end <= root < root + sectors <= image.stat().st_size):
        raise SystemExit('Invalid Pi partition bounds')
    return start, end


def check_seed(image: Path):
    start = boot_range(image)[0]
    with PyFatFS(str(image), offset=start, read_only=True) as fs:
        if not all(fs.isfile(name) and fs.getsize(name) for name in SEEDS):
            raise SystemExit('Incomplete Pi seed')


def compare(a, b, length, label):
    while length:
        n = min(length, 4 * 1024 * 1024)
        block = a.read(n)
        if len(block) != n or block != b.read(n):
            raise SystemExit(label + ' mismatch')
        length -= n


def verify(image: Path, card: Path):
    size = image.stat().st_size
    if card.stat().st_size != size:
        raise SystemExit('Incomplete readback')
    start, end = boot_range(image)
    with image.open('rb') as a, card.open('rb') as b:
        compare(a, b, start + 512, 'Boot record')
        a.seek(end)
        b.seek(end)
        compare(a, b, size - end, 'Root partition')
    with PyFatFS(str(image), offset=start, read_only=True) as original, PyFatFS(
            str(card), offset=start, read_only=True) as actual:
        files = set(original.walk.files())
        allowed = ('/.fseventsd/', '/.Spotlight-V100/')
        for walk in ('files', 'dirs'):
            expected = files if walk == 'files' else set(original.walk.dirs())
            observed = set(getattr(actual.walk, walk)())
            extras = observed - expected
            if expected - observed or any(not (path + '/').startswith(allowed) for path in extras):
                raise SystemExit('Unexpected boot partition contents')
        for path in files:
            if original.readbytes(path) != actual.readbytes(path):
                raise SystemExit('Boot file mismatch')
        print('Boot record, root partition and', len(files), 'boot files matched')


if __name__ == '__main__':
    verify(Path('.build/demo-pi.img'), Path('.build/readback.img'))
