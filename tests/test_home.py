"""The home slicer, settings.json, included defaults, and converting to several slicers at once."""
import contextlib, io, json, os, shutil, unittest
from unittest import mock

import test_basics as T
from profile_port import baseline as B, cli, convert as C, model as M, project as PJ, settings as ST, slicers as S


def run(*args):
    """(exit code, everything printed) of one command."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        try:
            code = cli.main(list(args)) or 0
        except SystemExit as e:
            code = e.code
            if isinstance(code, str):
                out.write(code)
                code = 1
    return code, out.getvalue()


class HomeSetup(T.FakeSlicers):
    def setUp(self):
        super().setUp()
        self.install('ElegooSlicer', 'Elegoo')
        self.src = self.project('print.3mf', 'OrcaSlicer', ('wall_loops',), wall_loops='3')
        self.default('BambuStudio')
        self.default('ElegooSlicer')

    def install(self, folder, vendor):
        shutil.copytree(self.p(os.path.join('AppData', 'BambuStudio', 'system', 'BBL')),
                        self.p(os.path.join('AppData', folder, 'system', vendor)))

    def default(self, slicer, **settings):
        os.makedirs(self.p('defaults'), exist_ok=True)
        shutil.copy(self.project(slicer + '.3mf', slicer, **settings), self.p('defaults'))

    def settings(self, **values):
        os.makedirs(self.p('store'), exist_ok=True)
        with open(ST.path(), 'w') as f:
            json.dump(values, f)

    def made(self, folder='.'):
        return sorted(f for f in os.listdir(self.p(folder)) if f.startswith('print '))


class Home(HomeSetup):
    def test_home_is_remembered_and_keeps_other_settings(self):
        self.settings(slice=False)
        self.assertEqual(run('home', 'orca')[0], 0)
        self.assertEqual(ST.load(), {'slice': False, 'home': 'orca'})
        self.assertIn('orca', run('home')[1])

    def test_home_refuses_a_slicer_it_does_not_know(self):
        code, text = run('home', 'orca-slicer')
        self.assertEqual(code, 1)
        self.assertIn('orca', text)
        self.assertEqual(ST.load(), {})

    def test_converts_to_every_other_slicer(self):
        run('home', 'orca')
        code, text = run('convert', self.src)
        self.assertEqual((code, self.made()), (0, ['print bambu.3mf', 'print elegoo.3mf']), text)
        for f in self.made():
            self.assertEqual(PJ.Project(self.p(f)).settings['wall_loops'], '3')

    def test_works_from_any_home(self):
        self.default('OrcaSlicer')
        os.makedirs(self.p(os.path.join('AppData', 'OrcaSlicer', 'system')))
        run('home', 'elegoo')
        src = self.project('print.3mf', 'ElegooSlicer', ('wall_loops',), wall_loops='4')
        code, text = run('convert', src)
        self.assertEqual((code, self.made()), (0, ['print bambu.3mf', 'print orca.3mf']), text)

    def test_without_a_home_it_asks_for_one(self):
        code, text = run('convert', self.src)
        self.assertEqual((code, self.made()), (1, []))
        self.assertIn('home', text)

    def test_a_file_from_another_slicer_needs_to(self):
        run('home', 'bambu')
        code, text = run('convert', self.src)
        self.assertEqual((code, self.made()), (1, []))
        self.assertIn('--to', text)
        self.assertEqual(run('convert', self.src, '--to', 'bambu')[0], 0)
        self.assertEqual(self.made(), ['print bambu.3mf'])

    def test_skips_a_slicer_without_that_nozzle_and_says_so(self):
        self.default('ElegooSlicer', nozzle_diameter=['0.2'])
        run('home', 'orca')
        code, text = run('convert', self.src)
        self.assertEqual((code, self.made()), (0, ['print bambu.3mf']))
        self.assertRegex(text, r'Skipped elegoo.*0\.4')

    def test_one_failure_does_not_stop_the_others(self):
        run('home', 'orca')
        open(self.p('print bambu.3mf'), 'w').close()                  # already there, and no --force
        code, text = run('convert', self.src)
        self.assertEqual((code, self.made()), (1, ['print bambu.3mf', 'print elegoo.3mf']))
        self.assertEqual(os.path.getsize(self.p('print bambu.3mf')), 0)
        self.assertIn('--force', text)

    def test_one_file_options_need_one_target(self):
        run('home', 'orca')
        for option in (['-o', self.p('x.3mf')], ['--template', self.p('BambuStudio.3mf')], ['--filament', 'F']):
            code, text = run('convert', self.src, *option)
            self.assertEqual((code, self.made()), (1, []), option)
            self.assertIn('--to', text)

    def test_settings_are_the_defaults_and_options_win(self):
        self.settings(home='orca', to=['elegoo', 'creality'], out_dir=self.p('done'), slice=True)
        code, text = run('convert', self.src, '--no-slice')
        self.assertEqual((code, self.made('done'), self.made()), (0, ['print elegoo.3mf'], []), text)
        self.assertRegex(text, 'Skipped creality.*not installed')
        self.assertNotIn('plate 1', text)
        run('convert', self.src, '--to', 'bambu', '--no-slice')
        self.assertEqual(self.made('done'), ['print bambu.3mf', 'print elegoo.3mf'])

    def test_a_slicer_that_will_not_slice_does_not_hide_the_rest(self):
        self.settings(home='orca', to=['bambu', 'creality'])
        code, text = run('convert', self.src, '--slice')               # none of the made-up slicers has a program
        self.assertEqual((code, self.made()), (1, ['print bambu.3mf']))
        self.assertIn('not sliced', text)
        self.assertIn('Skipped creality', text)

    def test_a_dry_run_writes_nothing(self):
        self.settings(home='orca', out_dir=self.p('done'))
        self.assertEqual(run('convert', self.src, '--dry-run')[0], 0)
        self.assertEqual((self.made(), os.path.exists(self.p('done'))), ([], False))

    def test_bad_settings_are_a_clear_error(self):
        for text in ('{', '[]', '{"hmoe": "orca"}', '{"slice": "yes"}', '{"to": "bambu"}'):
            os.makedirs(self.p('store'), exist_ok=True)
            with open(ST.path(), 'w') as f:
                f.write(text)
            with self.assertRaises(SystemExit) as e:
                ST.load()
            self.assertIn('settings.json', str(e.exception), text)

    def test_your_own_calibration_replaces_the_included_ones(self):
        self.assertEqual([e['added'] for e in B.calibrations('bambu')], ['included'])
        B.calibrate(self.project('mine.3mf', 'BambuStudio', printer_settings_id='Mine'))
        self.assertEqual([e['printer'] for e in B.calibrations('bambu')], ['Mine'])
        with open(os.path.join(B._cal_dir('bambu'), 'index.json')) as f:
            self.assertEqual(len(json.load(f)), 1)

    def test_finds_the_program_of_a_slicer_it_has_not_heard_of(self):
        self.install('My Fork', 'V')
        os.makedirs(self.p(os.path.join('Programs', 'My Fork')))
        exe = self.p(os.path.join('Programs', 'My Fork', 'my-fork.exe'))
        open(exe, 'w').close()
        with mock.patch.object(S, 'PROGRAM_DIRS', [self.p('Programs')]):
            self.assertEqual(S.discover()['myfork'].exe, exe)


class PackedPresets(T.FakeSlicers):
    """OrcaSlicer 2.5 packs its presets, so its filaments come from the calibration."""

    def setUp(self):
        super().setUp()
        os.makedirs(self.p(os.path.join('AppData', 'OrcaSlicer', 'system')))
        self.tpl = self.project('orca.3mf', 'OrcaSlicer', filament_settings_id=['Generic PLA', 'Generic PETG'],
                                filament_type=['PLA', 'PETG'], nozzle_temperature=['220', '245'],
                                filament_ids=['GFL99', 'GFG99'], wall_loops='2')

    def convert(self, *types, **kw):
        src = self.project('src.3mf', 'BambuStudio', ('wall_loops',), wall_loops='3',
                           filament_settings_id=[f'Bambu {t}' for t in types], filament_type=list(types),
                           nozzle_temperature=['250'] * len(types))
        return PJ.Project(C.convert(src, 'orca', self.p('out.3mf'), template=self.tpl, **kw)[0])

    def test_filaments_are_matched_by_type(self):
        s = self.convert('PETG', 'PLA', 'PETG').settings
        self.assertEqual(s['filament_settings_id'], ['Generic PETG', 'Generic PLA', 'Generic PETG'])
        self.assertEqual(s['nozzle_temperature'], ['245', '220', '245'])
        self.assertEqual(s['filament_ids'], ['GFG99', 'GFL99', 'GFG99'])
        self.assertEqual(s['different_settings_to_system'], ['wall_loops', '', '', '', ''])

    def test_the_file_is_stamped_as_the_target_slicers_own(self):
        # OrcaSlicer's command line refuses a file without its own version line; other slicers shouldn't have it
        line = '<metadata name="OrcaSlicer">2.5.4</metadata>'
        orca = M.set_application('<model><metadata name="Application">BambuStudio-2</metadata><build/></model>',
                                 f'<model><metadata name="Application">BambuStudio-2.8</metadata>{line}{line}</model>')
        self.assertEqual(orca, f'<model><metadata name="Application">BambuStudio-2.8</metadata>\n {line}<build/></model>')
        bambu = M.set_application(orca, '<model><metadata name="Application">BambuStudio-2.9</metadata></model>')
        self.assertEqual(bambu, '<model><metadata name="Application">BambuStudio-2.9</metadata><build/></model>')

    def pack(self, *names):
        with open(self.p(os.path.join('AppData', 'OrcaSlicer', 'system', 'Qidi.opc')), 'wb') as f:
            f.write(b'ZCRO\x02\0\0\0' + b''.join(n.encode() + b'\x20\0\0\0\0\0\0\0filament/Q2/' + n.encode()
                                                + b'.json\x03\0' for n in names))
        self.tpl = self.project('orca.3mf', 'OrcaSlicer', filament_settings_id=['Generic PLA @Q2'],
                                filament_type=['PLA'], nozzle_temperature=['220'], filament_ids=['GFL99'],
                                filament_max_volumetric_speed=['14'], filament_start_gcode=['; orca'])

    def test_a_type_missing_from_the_calibration_uses_the_name_of_a_packed_preset(self):
        self.pack('Brand PETG @Q2', 'Generic PETG-CF @Q2', 'Generic PETG @Q2', 'Generic PETG @Other')
        s = self.convert('PETG', 'PLA').settings
        self.assertEqual(s['filament_settings_id'], ['Generic PETG @Q2', 'Generic PLA @Q2'])
        self.assertEqual(s['filament_type'], ['PETG', 'PLA'])
        self.assertEqual(s['nozzle_temperature'], ['250', '220'])      # the source's PETG, the calibration's PLA
        self.assertEqual(s['filament_start_gcode'], ['; orca'] * 2)    # G-code never comes from the source
        self.assertEqual(s['filament_ids'], ['', 'GFL99'])

    def test_the_material_type_has_to_match_exactly(self):
        self.pack('Generic PETG-CF @Q2', 'Brand Support For PETG @Q2', 'Generic TPU 95A @Q2', 'Generic PA @System')
        with self.assertRaises(SystemExit):
            self.convert('PETG')
        self.assertEqual(self.convert('TPU').filaments, ['Generic TPU 95A @Q2'])
        self.assertEqual(self.convert('PA').filaments, ['Generic PA @System'])
        with self.assertRaises(SystemExit):
            self.convert('PLA', filaments=['Generic PA @System'])

    def test_your_own_match_picks_a_packed_preset(self):
        self.pack('Brand PETG Fast @Q2', 'Brand PETG Fast @Other', 'Generic PETG @Q2', 'Brand PLA @Q2')
        self.assertEqual(self.convert('PETG', 'PLA', matches={'Bambu PETG': 'brand petg fast'}).filaments,
                         ['Brand PETG Fast @Q2', 'Generic PLA @Q2'])
        self.assertEqual(self.convert('PLA', matches={'Bambu PLA': 'Generic PLA'}).filaments, ['Generic PLA @Q2'])
        for bad in ('Brand PLA', 'Generic PLA', 'Nope'):
            with self.assertRaises(SystemExit):
                self.convert('PETG', matches={'Bambu PETG': bad})

    def test_a_missing_type_says_what_to_do(self):
        with self.assertRaises(SystemExit) as e:
            self.convert('TPU')
        self.assertIn('TPU', str(e.exception))
        self.assertIn('calibrat', str(e.exception))

    def test_a_named_filament_must_be_in_the_calibration(self):
        self.assertEqual(self.convert('PETG', filaments=['Generic PLA']).filaments, ['Generic PLA'])
        with self.assertRaises(SystemExit):
            self.convert('PETG', filaments=['Nope'])


if __name__ == '__main__':
    unittest.main()
