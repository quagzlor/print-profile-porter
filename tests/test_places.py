"""Where slicers and your own files are looked for on each system. The Mac and Linux folders here are made up."""
import os, unittest
from unittest import mock

from test_basics import Tmp
from profile_port import baseline as B, slicers as S


class Places(Tmp):
    def touch(self, *parts):
        p = self.p(os.path.join(*parts))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, 'w').close()
        return p

    def slicer(self, *parts):
        os.makedirs(self.p(os.path.join(*parts, 'system', 'V', 'machine')))
        self.touch(*parts, 'system', 'V', 'machine', 'm.json')

    def discover(self, system, **env):
        config, programs = S.places(system, self.d, env)
        # leave out this computer's own /Applications and so on
        programs = [p for p in programs if p.startswith(self.d)]
        with mock.patch.multiple(S, SYSTEM=system, CONFIG_DIRS=config, PROGRAM_DIRS=programs,
                                 LOCAL_CONFIG=self.p('none.json')), \
                mock.patch.object(S.shutil, 'which', lambda n: env.get('which', {}).get(n)):
            return S.discover()

    def test_windows(self):
        self.slicer('Roaming', 'OrcaSlicer')
        exe = self.touch('PF', 'OrcaSlicer', 'orca-slicer.exe')
        found = self.discover('win32', APPDATA=self.p('Roaming'), ProgramFiles=self.p('PF'))
        self.assertEqual({k: s.exe for k, s in found.items()}, {'orca': exe})

    def test_mac(self):
        for name in ('OrcaSlicer', 'BambuStudio', 'My Fork'):
            self.slicer('Library', 'Application Support', name)
        orca = self.touch('Applications', 'OrcaSlicer.app', 'Contents', 'MacOS', 'OrcaSlicer')
        self.touch('Applications', 'OrcaSlicer.app', 'Contents', 'MacOS', 'helper')
        bambu = self.touch('Applications', 'Bambu Studio.app', 'Contents', 'MacOS', 'BambuStudio')
        fork = self.touch('Applications', 'MyFork.app', 'Contents', 'MacOS', 'my-fork')
        found = self.discover('darwin')
        self.assertEqual({k: s.exe for k, s in found.items()}, {'orca': orca, 'bambu': bambu, 'myfork': fork})

    def test_linux(self):
        self.slicer('.config', 'OrcaSlicer')
        self.slicer('.config', 'BambuStudio')
        self.slicer('.var', 'app', 'com.elegoo.Slicer', 'config', 'ElegooSlicer')          # a Flatpak
        image = self.touch('Applications', 'OrcaSlicer_Linux_V2.5.4.AppImage')
        self.touch('Applications', 'Other.AppImage')
        found = self.discover('linux', which={'bambu-studio': '/usr/bin/bambu-studio'})
        self.assertEqual({k: s.exe for k, s in found.items()},
                         {'orca': image, 'bambu': '/usr/bin/bambu-studio', 'elegoo': None})

    def test_linux_with_its_own_config_folder(self):
        self.slicer('cfg', 'OrcaSlicer')
        self.assertEqual(list(self.discover('linux', XDG_CONFIG_HOME=self.p('cfg'))), ['orca'])


class YourFiles(Tmp):
    def test_they_stay_in_a_downloaded_folder(self):
        open(self.p('pyproject.toml'), 'w').close()
        self.assertEqual(S.your_folder(self.d, ['X']), self.d)

    def test_an_installed_copy_keeps_them_with_your_other_settings(self):
        self.assertEqual(S.your_folder(self.d, ['X', 'Y']), os.path.join('X', 'print-profile-porter'))

    def test_the_included_defaults_come_with_the_package(self):
        self.assertEqual(os.path.dirname(B.DEFAULTS), os.path.dirname(os.path.abspath(S.__file__)))
        self.assertEqual(len([f for f in os.listdir(B.DEFAULTS) if f.endswith('.3mf')]), 6)


if __name__ == '__main__':
    unittest.main()
