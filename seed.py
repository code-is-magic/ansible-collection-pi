import hashlib
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml
from pyfatfs.PyFatFS import PyFatFS

from enroll import JoinKey
from plugins.filter.pi_payload import pi_render
from site_config import load_profile as default_profile
from verify_card import boot_range
from wifi_source import read_wifi as default_wifi

cache = Path('.build')
image = cache / 'demo-pi.img'


@dataclass(frozen=True, repr=False)
class Wifi:
    ssid: str
    password: str

    def __post_init__(self):
        if (not isinstance(self.ssid, str) or not self.ssid.isprintable()
                or not self.ssid.strip() or len(self.ssid.encode()) > 32):
            raise SystemExit('Missing or invalid wireless network name')
        if (not isinstance(self.password, str) or any(c in self.password for c in '\x00\r\n')
                or not 8 <= len(self.password.encode()) <= 63):
            raise SystemExit('Missing or invalid wireless password')


def build(load_profile=None, read_wifi=None):
    if cache.is_symlink() or not cache.is_dir() or cache.stat().st_mode & 0o077:
        raise SystemExit('Expected a private build directory')
    # A failed rebuild must never leave a flashable stale checksum.
    image.with_suffix('.sha256').unlink(missing_ok=True)
    with TemporaryDirectory(dir=cache) as directory:
        staged = Path(directory) / image.name
        prepare(staged, load_profile or default_profile, read_wifi or default_wifi)
        checksum = staged.with_suffix('.sha256')
        for source in (staged, staged.with_suffix('.img.xz'), checksum):
            source.chmod(0o600)
            source.replace(cache / source.name)


def prepare(image: Path, load_profile, read_wifi):
    profile = load_profile()
    wifi = Wifi(*read_wifi())
    keys = []
    for name in profile.ssh_public_keys:
        key = Path.home() / '.ssh' / name
        public = key.read_text().strip()
        if len(public.splitlines()) != 1 or not public.startswith(('ssh-', 'ecdsa-', 'sk-')):
            raise SystemExit('Expected one SSH public key per file')
        subprocess.run(['ssh-keygen', '-lf', '-'], input=(public + '\n').encode(),
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        keys.append(public)
    network = dict(version=2, renderer='NetworkManager',
                   ethernets={'eth0': dict(dhcp4=True, optional=True)},
                   wifis={'wlan0': {'dhcp4': True, 'optional': True, 'regulatory-domain': profile.wifi_country,
                                    'access-points': {wifi.ssid: dict(password=wifi.password)}}})
    admin = dict(name=profile.target.user, groups=['sudo', 'netdev'], shell='/bin/bash', lock_passwd=True,
                 sudo='ALL=(ALL) NOPASSWD:ALL', ssh_authorized_keys=keys)
    user = dict(hostname=profile.target.hostname, manage_etc_hosts=True, timezone=profile.target.timezone,
                users=[admin], enable_ssh=True, disable_root=True, ssh_pwauth=False,
                runcmd=[['/bin/sh', '/boot/firmware/setup.sh']])
    setup = pi_render(Path(__file__).with_name('firstboot.sh').read_text(), asdict(profile.target))
    files = {'network-config': yaml.safe_dump(network).encode(),
             'user-data': b'#cloud-config\n' + yaml.safe_dump(user).encode(),
             'setup.sh': setup.encode(), 'ts.tgz': (cache / 'ts.tgz').read_bytes()}
    files["join.key"] = JoinKey((cache / "join.key").read_text()).value.encode()
    with image.open('wb') as out:
        subprocess.run(['xz', '-dc', cache / 'base.img.xz'], stdout=out, check=True)
    offset, end = boot_range(image)
    with PyFatFS(str(image), offset=offset) as fs:
        for name, data in files.items():
            if fs.exists(name):
                fs.remove(name)
            fs.writebytes(name, data)
    # pyfatfs leaves the FAT32 free-space counter stale. Repair only the staged boot partition.
    boot = image.parent / 'boot.fat'
    with image.open('r+b') as disk:
        length = end - offset
        disk.seek(offset)
        boot.write_bytes(disk.read(length))
        subprocess.run(['/sbin/fsck_msdos', '-y', boot], check=True)
        subprocess.run(['/sbin/fsck_msdos', '-n', boot], check=True)
        disk.seek(offset)
        if boot.stat().st_size != length:
            raise SystemExit('Unexpected repaired boot partition length')
        disk.write(boot.read_bytes())
    boot.unlink()
    with PyFatFS(str(image), offset=offset, read_only=True) as fs:
        for name, data in files.items():
            if fs.readbytes(name) != data:
                raise SystemExit(f'Failed verification of {name}')
    archive = image.with_suffix('.img.xz')
    with archive.open('wb') as out:
        subprocess.run(['xz', '-T4', '-1', '-c', image], stdout=out, check=True)
    verify(image, archive)


def verify(image: Path, archive: Path):
    with image.open('rb') as src:
        digest = hashlib.file_digest(src, 'sha256').hexdigest()
    with subprocess.Popen(['xz', '-dc', archive], stdout=subprocess.PIPE) as proc:
        actual = hashlib.file_digest(proc.stdout, 'sha256').hexdigest()
        if proc.wait() or digest != actual:
            raise SystemExit('Repacked image verification failed')
    image.with_suffix('.sha256').write_text(digest + '\n')


if __name__ == '__main__':
    build()
