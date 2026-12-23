"""Dropping files on "Drop 3mf here.bat", and your own filament matches."""
import json, os, shutil, subprocess, unittest
from unittest import mock

import test_basics   # noqa: F401 (finds the package)
from test_home import HomeSetup, run
from profile_port import convert as C, drop as D, project as PJ, settings as ST

BAT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), D.BAT)


def dropped(*names):
    """The command line Windows makes when files are dropped on the .bat: only names with a space get quotes."""
    return f'C:\\Windows\\system32\\cmd.exe /c ""C:\\My tools\\{D.BAT}" ' + ' '.join(
        f'"{n}"' if ' ' in n else n for n in names) + '"'


class DroppedNames(unittest.TestCase):
    def test_names_come_out_as_they_were(self):
        for names in ([r'C:\a.3mf'], [r'C:\My prints\a b.3mf', r'D:\c.3mf'], [r'C:\cat&dog.3mf', r'C:\100%(1)^!.3mf'],
                      [r'C:\é 日本.3mf'], []):
            self.assertEqual(D.dropped_files(dropped(*names)), names)

    def test_a_normal_terminal_is_not_a_drop(self):
        for line in ('', r'"C:\Windows\system32\cmd.exe" ', r'cmd /k cd C:\x.3mf'):
            self.assertIsNone(D.dropped_files(line))


class Dropping(HomeSetup):
    def drop(self, *names, answer=''):
        out = []
        with mock.patch('builtins.input', side_effect=[answer]), mock.patch('builtins.print', lambda *a, **k: out.append(' '.join(map(str, a)))):
            code = D.main(dropped(*names))
        return code, '\n'.join(out)

    def test_converts_every_file(self):
        self.settings(home='orca')
        second = self.p('print two & more.3mf')
        shutil.copy(self.src, second)
        code, text = self.drop(self.src, second)
        self.assertEqual(code, 0, text)
        self.assertEqual(self.made(), ['print bambu.3mf', 'print elegoo.3mf', 'print two & more bambu.3mf',
                                       'print two & more elegoo.3mf', 'print two & more.3mf'])

    def test_a_bad_file_does_not_stop_the_rest(self):
        self.settings(home='orca')
        for name in ('bad.3mf', 'model.stl'):
            with open(self.p(name), 'w') as f:
                f.write('x')
        code, text = self.drop(self.p('bad.3mf'), self.p('model.stl'), self.src)
        self.assertEqual((code, self.made()), (1, ['print bambu.3mf', 'print elegoo.3mf']), text)
        self.assertIn('bad.3mf', text)
        self.assertIn('model.stl', text)

    def test_never_replaces_a_file(self):
        self.settings(home='orca', to=['bambu'])
        open(self.p('print bambu.3mf'), 'w').close()
        self.assertEqual(self.drop(self.src)[0], 1)
        self.assertEqual(os.path.getsize(self.p('print bambu.3mf')), 0)

    def test_asks_for_the_home_slicer_the_first_time(self):
        os.makedirs(self.p(os.path.join('AppData', 'OrcaSlicer', 'system')))
        self.assertEqual(self.drop(self.src, answer=' Orca ')[0], 0)
        self.assertEqual(ST.load()['home'], 'orca')
        self.assertEqual(self.made(), ['print bambu.3mf', 'print elegoo.3mf'])

    def test_a_wrong_answer_changes_nothing(self):
        self.assertEqual(self.drop(self.src, answer='nope')[0], 1)
        self.assertEqual((ST.load(), self.made()), ({}, []))

    def test_nothing_dropped_says_how(self):
        code, text = self.drop()
        self.assertEqual(code, D.NOTHING)
        self.assertIn('.3mf', text)

    @unittest.skipUnless(os.name == 'nt', 'a .bat needs Windows')
    def test_the_bat_itself(self):
        self.settings(home='orca')
        tricky = self.p('cat&echo(oops)%OS%!.3mf')
        shutil.copy(self.src, tricky)
        env = dict(os.environ, PROFILE_PORT_DATA=self.p('store'), APPDATA=self.p('AppData'))
        r = subprocess.run(f'cmd.exe /c ""{BAT}" {tricky} "{self.p("no such.3mf")}""', env=env, input=b'\r\n',
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
        text = r.stdout.decode('utf-8', 'replace')
        self.assertIn('cat&echo(oops)%OS%!.3mf', text)
        self.assertIn('no such.3mf', text)
        self.assertNotRegex(text, r'(?<!&echo\()oops')                 # nothing in a file name gets run


class Matches(unittest.TestCase):
    def test_short_names_and_case(self):
        m = {'bambu petg hf': 'X', 'My PLA @Home': 'Y'}
        self.assertEqual(C.match_for(m, 'Bambu PETG HF @BBL P2S'), 'X')
        self.assertEqual(C.match_for(m, 'My PLA @Home'), 'Y')
        self.assertIsNone(C.match_for(m, 'My PLA @Other'))
        self.assertIsNone(C.match_for(m, 'Bambu PETG'))


class MatchesInSettings(HomeSetup):
    def stock(self, name, ftype='PETG', printers=('M',)):
        with open(self.p(os.path.join('AppData', 'BambuStudio', 'system', 'BBL', 'filament', name + '.json')), 'w') as f:
            json.dump({'name': name, 'compatible_printers': list(printers), 'filament_type': [ftype],
                       'instantiation': 'true'}, f)

    def to_bambu(self, matches, *args):
        self.settings(home='orca', to=['bambu'], filaments={'bambu': matches})
        code, text = run('convert', self.src, '--force', *args)
        return PJ.Project(self.p('print bambu.3mf')).filaments if code == 0 else text

    def test_your_match_wins(self):
        self.src = self.project('print.3mf', 'OrcaSlicer', filament_settings_id=['My PETG @Home', 'Other PETG'],
                                filament_type=['PETG', 'PETG'], different_settings_to_system=['', '', '', ''])
        self.stock('Rapid PETG @M2', printers=['M2'])                  # for another printer
        self.stock('Rapid PETG @M')
        self.assertEqual(self.to_bambu({}), ['Bambu PETG', 'Bambu PETG'])
        for name in ('Rapid PETG', 'rapid petg', 'Rapid PETG @M'):
            self.assertEqual(self.to_bambu({'My PETG': name}), ['Rapid PETG @M', 'Bambu PETG'])
        self.assertEqual(self.to_bambu({'My PETG': 'Rapid PETG'}, '--to', 'bambu', '--filament', 'Bambu PETG'),
                         ['Bambu PETG', 'Bambu PETG'])                 # what you type wins

    def test_a_match_that_cannot_be_used_is_a_clear_error(self):
        self.stock('Nice PLA', ftype='PLA')
        self.stock('Far PETG', printers=['M2'])
        for name in ('Nice PLA', 'Far PETG', 'Nope'):
            text = self.to_bambu({'Bambu PETG': name})
            self.assertIn(name, text)
            self.assertIn('settings.json', text)

    def test_other_slicers_keep_their_own(self):
        self.settings(home='orca', filaments={'bambu': {'Bambu PETG': 'Nope'}})
        code, text = run('convert', self.src)
        self.assertEqual((code, self.made()), (1, ['print elegoo.3mf']), text)

    def test_bad_ones_are_a_clear_error(self):
        for bad in ([], {'bambu': 'X'}, {'bambu': {'A': 1}}):
            self.settings(home='orca', filaments=bad)
            code, text = run('convert', self.src)
            self.assertEqual((code, self.made()), (1, []))
            self.assertIn('filaments', text)

    def test_an_unknown_slicer_is_a_clear_error(self):
        self.settings(home='orca', filaments={'bamboo': {'A': 'B'}})
        code, text = run('convert', self.src)
        self.assertEqual((code, self.made()), (1, []))
        self.assertIn('bamboo', text)


if __name__ == '__main__':
    unittest.main()
