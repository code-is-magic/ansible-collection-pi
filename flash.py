import hashlib
import os
import plistlib
import re
import subprocess
import sys
import time
from pathlib import Path
from tempfile import NamedTemporaryFile

from verify_card import check_seed, verify


def inspect(card: str, size: int) -> tuple:
    if not re.fullmatch(r'disk[1-9][0-9]*', card):
        raise SystemExit('Expected a whole disk identifier')
    info = plistlib.loads(subprocess.check_output(['diskutil', 'info', '-plist', card]))
    disks = plistlib.loads(subprocess.check_output(['diskutil', 'list', '-plist', 'physical']))
    capacity = info.get('TotalSize')
    protocol = info.get('BusProtocol')
    internal = info.get('Internal')
    if not (all(info.get(k) is True for k in ('WholeDisk', 'Removable', 'WritableMedia'))
            and info.get('DeviceIdentifier') == card and info.get('DeviceNode') == '/dev/' + card
            and isinstance(capacity, int) and not isinstance(capacity, bool) and capacity >= size
            and (internal is False or internal is True and protocol == 'Secure Digital')
            and card in disks.get('WholeDisks', []) and info.get('MediaName')):
        raise SystemExit('Expected a writable removable physical card large enough for image')
    # Partition UUIDs change after the write. Compare hardware fields only.
    return (info['MediaName'], capacity, protocol, internal, info.get('DeviceTreePath'))


def flash(card: str):
    image = Path('.build/demo-pi.img')
    if image.is_symlink() or not image.is_file():
        raise SystemExit('Expected a regular image file')
    with image.open('rb') as src:
        initial = os.fstat(src.fileno())
        size = initial.st_size
        if not size or size % 1048576:
            raise SystemExit('Expected MiB-aligned Pi image')
        if hashlib.file_digest(src, 'sha256').hexdigest() != image.with_suffix('.sha256').read_text().strip():
            raise SystemExit('Image checksum mismatch')
        check_seed(image)
        device = inspect(card, size)
        raw = '/dev/r' + card
        subprocess.run(['diskutil', 'unmountDisk', card], check=True)
        if inspect(card, size) != device:
            raise SystemExit('Card changed')
        current = image.stat()
        if not os.path.samestat(initial, current) or initial.st_mtime_ns != current.st_mtime_ns:
            raise SystemExit('Image changed')
        # Feed the checked descriptor directly. Never have privileged dd reopen the source.
        src.seek(0)
        subprocess.run(['sudo', '-n', 'dd', f'of={raw}', 'bs=4m'], stdin=src, check=True)
        subprocess.run(['sync'], check=True)
        # Disk Arbitration can briefly remount bootfs and create Spotlight metadata.
        for attempt in range(4):
            if inspect(card, size) != device:
                raise SystemExit('Card changed during readback')
            if subprocess.run(['diskutil', 'unmountDisk', card], check=False).returncode == 0:
                break
            time.sleep(2)
        else:
            raise SystemExit('Could not unmount card for verification')
        if inspect(card, size) != device:
            raise SystemExit('Card changed before readback')
        with NamedTemporaryFile(dir=image.parent) as copy:
            subprocess.run(['sudo', '-n', 'dd', f'if={raw}', 'bs=1m', f'count={size // 1048576}'],
                           stdout=copy, check=True)
            if not os.path.samestat(initial, image.stat()) or initial.st_mtime_ns != image.stat().st_mtime_ns:
                raise SystemExit('Image changed during readback')
            verify(image, Path(copy.name))
        if inspect(card, size) != device:
            raise SystemExit('Card changed before eject')
        subprocess.run(['diskutil', 'eject', card], check=True)


if __name__ == '__main__':
    flash(sys.argv[1])
