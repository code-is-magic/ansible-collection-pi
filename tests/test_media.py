"""No disks, mounts, SSH, project secrets or device commands."""
import contextlib
import hashlib
import lzma
import plistlib
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml
from pyfatfs.PyFat import PyFat
from pyfatfs.PyFatFS import PyFatFS

import flash
from filter_plugins.pi_payload import Target
from payload_fixture import TARGET
from site_config import PiProfile
import seed
from verify_card import SEEDS, check_seed, verify

MIB = 1 << 20


ROOT = Path(__file__).resolve().parents[1]


class Media(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(contextlib.chdir(temp.name))
        self.cache = Path('.build')
        self.cache.mkdir(mode=0o700)
        self.image = seed.image
        self.card = Path('card')
        self.checksum = self.image.with_suffix('.sha256')

    def make_image(self):
        fat = Path('boot')
        fat.touch()
        fs = PyFat()
        fs.mkfs(str(fat), PyFat.FAT_TYPE_FAT32, size=40*MIB)
        fs.close()
        with PyFatFS(str(fat)) as boot:
            for name in SEEDS:
                boot.writebytes(name, b'synthetic')
        mbr = bytearray(512)
        mbr[510:] = b'\x55\xaa'
        mbr[450], mbr[466] = 12, 131
        for pos, value in zip((454, 458, 470, 474), (1, 40, 41, 1)):
            mbr[pos:pos+4] = (value * 2048).to_bytes(4, 'little')
        with self.image.open('wb') as out, fat.open('rb') as src:
            out.write(mbr)
            out.seek(MIB)
            shutil.copyfileobj(src, out)
            out.truncate(42*MIB)

    def sign(self):
        with self.image.open('rb') as src:
            self.checksum.write_text(hashlib.file_digest(src, 'sha256').hexdigest())

    def test_target(self):
        info = dict(WholeDisk=True, Removable=True, WritableMedia=True, Internal=False,
                    DeviceIdentifier='disk7', DeviceNode='/dev/disk7', MediaName='reader',
                    TotalSize=MIB, BusProtocol='USB')
        with patch('flash.subprocess.check_output') as query:
            for card in ('disk0', 'disk7s2', 'rdisk7', 'disk7\n', '/dev/disk7'):
                with self.assertRaises(SystemExit):
                    flash.inspect(card, 1)
            query.assert_not_called()
            for change in (dict(WholeDisk=False), dict(Removable=False), dict(WritableMedia=False),
                           dict(Internal=True), dict(DeviceIdentifier='disk1'), dict(TotalSize=1),
                           dict(DeviceNode='/dev/disk1'), dict(WholeDisk='false'), {}):
                query.side_effect = [plistlib.dumps(info | change),
                                     plistlib.dumps(dict(WholeDisks=['disk7'] if change else []))]
                with self.assertRaises(SystemExit):
                    flash.inspect('disk7', MIB)
            for change in ({}, dict(Internal=True, BusProtocol='Secure Digital')):
                query.side_effect = [plistlib.dumps(info | change), plistlib.dumps(dict(WholeDisks=['disk7']))]
                self.assertEqual(flash.inspect('disk7', MIB)[0], 'reader')

    def test_no_write_on_mismatch_or_swap(self):
        self.image.write_bytes(bytes(MIB))
        self.checksum.write_text('0'*64)
        with patch('flash.subprocess.run') as run, patch('flash.inspect') as inspect:
            with self.assertRaisesRegex(SystemExit, 'checksum'):
                flash.flash('disk7')
            self.sign()
            with self.assertRaisesRegex(SystemExit, 'partition table'):
                flash.flash('disk7')
            run.assert_not_called()
            inspect.assert_not_called()
            inspect.side_effect = [('reader', 1), ('different', 1)]
            with patch('flash.check_seed'), self.assertRaisesRegex(SystemExit, 'Card changed'):
                flash.flash('disk7')
            run.assert_called_once_with(['diskutil', 'unmountDisk', 'disk7'], check=True)

    def test_readback(self):
        self.make_image()
        check_seed(self.image)
        shutil.copyfile(self.image, self.card)
        with PyFatFS(str(self.card), offset=MIB) as fs:
            fs.makedir('.Spotlight-V100')
            fs.writebytes('.Spotlight-V100/index', b'os')
        verify(self.image, self.card)
        with PyFatFS(str(self.card), offset=MIB) as fs:
            fs.writebytes('setup.sh', b'bad')
        with self.assertRaisesRegex(SystemExit, 'Boot file'):
            verify(self.image, self.card)
        with PyFatFS(str(self.card), offset=MIB) as fs:
            fs.writebytes('unexpected', b'x')
            fs.remove('join.key')
        with self.assertRaisesRegex(SystemExit, 'Incomplete Pi seed'):
            check_seed(self.card)
        with self.assertRaisesRegex(SystemExit, 'Unexpected'):
            verify(self.image, self.card)
        for offset, problem in ((MIB,'Boot record'), (41*MIB,'Root partition')):
            shutil.copyfile(self.image, self.card)
            with self.card.open('r+b') as disk:
                disk.seek(offset)
                original = disk.read(1)[0]
                disk.seek(offset)
                disk.write(bytes([original ^ 255]))
            with self.assertRaisesRegex(SystemExit, problem):
                verify(self.image, self.card)
        self.card.write_bytes(b'x')
        with self.assertRaisesRegex(SystemExit, 'Incomplete'):
            verify(self.image, self.card)
        with self.image.open('r+b') as out:
            out.seek(458)
            out.write(bytes(4))
        with self.assertRaisesRegex(SystemExit, 'bounds'):
            check_seed(self.image)

    def test_fake_flash(self):
        self.make_image()
        self.sign()
        calls = []

        def fake(args, **kwargs):
            calls.append(args)
            if args[:3] == ['sudo','-n','dd']:
                if 'stdin' in kwargs:
                    self.assertEqual(kwargs['stdin'].tell(), 0)
                    self.assertIn('of=/dev/rdisk7', args)
                else:
                    self.assertIn('count=42', args)
                    with self.image.open('rb') as src:
                        shutil.copyfileobj(src, kwargs['stdout'])
            return subprocess.CompletedProcess(args, 0)

        with patch('flash.inspect', return_value=('reader', 42*MIB)), patch('flash.subprocess.run', fake):
            flash.flash('disk7')
        self.assertEqual(calls[-1], ['diskutil', 'eject', 'disk7'])

    def test_private_build(self):
        self.make_image()
        (self.cache/'base.img.xz').write_bytes(lzma.compress(self.image.read_bytes(), preset=0))
        (self.cache/'ts.tgz').write_bytes(b'fixture')
        (self.cache/'join.key').write_text('x'*20)
        script = (ROOT/'firstboot.sh').read_bytes()
        Path('firstboot.sh').write_bytes(script)
        keys = Path('.ssh')
        keys.mkdir()
        settings = dict(TARGET, user='fixture', workspace='/home/fixture/test', hostname='fixture-pi',
                        control_hostname='control.example', control_ipv4='203.0.113.23', control_port=443)
        profile = PiProfile(Target.parse(settings), ('first.pub','second.pub'), 'GB')
        for name in profile.ssh_public_keys:
            (keys/name).write_text('ssh-rsa fixture')
        password = 'test-$' + '{fake}'
        real_run = subprocess.run

        def local(args, **kwargs):
            if args[0] == 'xz':
                return real_run(args, **kwargs)
            self.assertIn(args[0], ('ssh-keygen', '/sbin/fsck_msdos'))
            return subprocess.CompletedProcess(args, 0)

        with patch('seed.read_wifi', return_value=('fixture',password)), patch('seed.load_profile', return_value=profile), \
             patch('seed.Path.home', return_value=Path.cwd()), patch('seed.subprocess.run', local):
            seed.build()
            for output in (self.image, self.checksum, self.image.with_suffix('.img.xz')):
                self.assertEqual(output.stat().st_mode & 0o777, 0o600)
            with PyFatFS(str(self.image), offset=MIB, read_only=True) as fs:
                self.assertIn(b'https://control.example:443', fs.readbytes('setup.sh'))
                self.assertNotIn(b'@@pi.', fs.readbytes('setup.sh'))
                network = yaml.safe_load(fs.readbytes('network-config'))
                self.assertTrue(network['wifis']['wlan0']['access-points']['fixture']['password'] == password)
                self.assertTrue(network['ethernets']['eth0']['dhcp4'])
                user = yaml.safe_load(fs.readbytes('user-data'))
                self.assertEqual(user['users'][0]['name'], 'fixture')
                self.assertEqual(network['wifis']['wlan0']['regulatory-domain'], 'GB')
                self.assertEqual(len(user['users'][0]['ssh_authorized_keys']), 2)
                self.assertEqual(user['runcmd'], [['/bin/sh', '/boot/firmware/setup.sh']])
                self.assertFalse(user['ssh_pwauth'])
            (keys/'second.pub').write_text('ssh-rsa first\nssh-rsa second')
            with self.assertRaisesRegex(SystemExit, 'one SSH'):
                seed.build()
            self.assertFalse(self.checksum.exists())
            self.assertFalse(any(p.is_dir() for p in self.cache.iterdir()))

    def test_no_eject_after_failed_unmount(self):
        self.image.write_bytes(bytes(MIB))
        self.sign()
        calls = []

        def fail_retry(args, **kwargs):
            calls.append(args)
            return subprocess.CompletedProcess(args, int(len(calls) > 3))

        with patch('flash.inspect', return_value=('reader', MIB)), patch('flash.check_seed'), \
             patch('flash.subprocess.run', fail_retry), patch('flash.time.sleep'), \
             self.assertRaisesRegex(SystemExit, 'Could not unmount'):
            flash.flash('disk7')
        self.assertEqual(calls[3:], [['diskutil', 'unmountDisk', 'disk7']] * 4)

    def test_build_pins_and_first_boot(self):
        tasks = yaml.safe_load((ROOT/'build.yml').read_text())[0]['tasks']
        invalidation = next(t for t in tasks if t.get('ansible.builtin.file', {}).get('state') == 'absent')
        self.assertEqual(invalidation['ansible.builtin.file']['path'], '{{ cache }}/demo-pi.sha256')
        self.assertTrue(all('ansible.builtin.assert' in t for t in tasks[:tasks.index(invalidation)]))
        download = next(t for t in tasks if 'ansible.builtin.get_url' in t)
        self.assertLess(tasks.index(invalidation), tasks.index(download))
        self.assertEqual(download['ansible.builtin.get_url']['checksum'], 'sha256:{{ item.sha }}')
        self.assertEqual({item['file'] for item in download['loop']}, {'base.img.xz', 'ts.tgz'})
        for item in download['loop']:
            self.assertRegex(item['sha'], r'^[0-9a-f]{64}$')
        script = (ROOT/'firstboot.sh').read_text()
        subprocess.run(['/bin/sh', '-n'], input=script, text=True, check=True)
        self.assertIn('--auth-key=file:/boot/firmware/join.key', script)
        self.assertIn('ExecStartPost=/usr/bin/rm -f /boot/firmware/join.key', script)
        self.assertIn('Restart=on-failure', script)

    def test_repack_and_secrets(self):
        self.image.write_bytes(b'one')
        archive = Path('fixture.xz')
        archive.write_bytes(lzma.compress(b'two'))
        with self.assertRaisesRegex(SystemExit, 'verification'):
            seed.verify(self.image, archive)
        self.assertFalse(self.checksum.exists())
        for value in (None, 'short', 'a'*64, 'bad\nvalue'):
            with self.assertRaises(SystemExit) as error:
                seed.Wifi('fixture', value)
            self.assertNotIn(str(value), str(error.exception))
        self.assertNotIn('synthetic', repr(seed.Wifi('fixture','synthetic')))
