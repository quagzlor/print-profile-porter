"""Tests that need no slicer installed: python -m unittest discover -s tests

Each test builds the small 3mf files it needs in a temporary folder.
"""
import json, os, sys, tempfile, unittest, zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from profile_port import project as PJ, model as M, convert as C, baseline as B, slicers as S   # noqa: E402

CUBE = ''.join(f'<vertex x="{x}" y="{y}" z="{z}"/>' for x in (0, 10) for y in (0, 10) for z in (0, 10))


def model_xml(items):
    """3dmodel.model with one 10 mm cube object per (object id, x, y) placed by its build item."""
    objs = ''.join(f'<object id="{o}" type="model"><mesh><vertices>{CUBE}</vertices><triangles/></mesh></object>'
                   for o, _, _ in items)
    build = ''.join(f'<item objectid="{o}" transform="1 0 0 0 1 0 0 0 1 {x} {y} 0"/>' for o, x, y in items)
    return ('<?xml version="1.0" encoding="UTF-8"?><model xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
            '<metadata name="Application">OrcaSlicer-2.3.0</metadata>'
            f'<resources>{objs}</resources><build>{build}</build></model>')


def settings_xml(plates, extruders=None):
    """model_settings.config: plates = {plate number: [object ids]}, extruders = {object id: filament}."""
    extruders = extruders or {}
    objs = ''.join(f'<object id="{o}"><metadata key="name" value="obj{o}"/>'
                   f'<metadata key="extruder" value="{extruders.get(o, 1)}"/></object>'
                   for ids in plates.values() for o in ids)
    pls = ''.join(f'<plate><metadata key="plater_id" value="{p}"/>'
                  + ''.join(f'<model_instance><metadata key="object_id" value="{o}"/></model_instance>' for o in ids)
                  + '</plate>' for p, ids in plates.items())
    return f'<?xml version="1.0"?><config>{objs}{pls}</config>'


def make_3mf(path, settings=None, entries=None, plates=None, items=None, extruders=None):
    settings = settings or {'printer_settings_id': 'P', 'print_settings_id': 'Q', 'filament_settings_id': ['F'],
                            'printable_area': ['0x0', '270x0', '270x270', '0x270'], 'layer_height': '0.2'}
    plates = plates or {1: ['1']}
    items = items or [('1', 130, 130)]
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', '<Types/>')
        z.writestr('3D/3dmodel.model', model_xml(items))
        z.writestr('Metadata/model_settings.config', settings_xml(plates, extruders))
        z.writestr('Metadata/project_settings.config', json.dumps(settings))
        z.writestr('Metadata/slice_info.config', '<config><header><header_item key="X-BBL-Client-Name" value="OrcaSlicer"/>'
                                                 '<header_item key="OrcaSlicer-Version" value="2.3"/></header></config>')
        for n, data in (entries or {}).items():
            z.writestr(n, data)
    return path


class Tmp(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.d = self._d.name

    def tearDown(self):
        self._d.cleanup()

    def p(self, name):
        return os.path.join(self.d, name)


class SafeReading(Tmp):
    def test_reads_a_normal_project(self):
        pr = PJ.Project(make_3mf(self.p('a.3mf')))
        self.assertEqual(pr.settings['printer_settings_id'], 'P')
        self.assertEqual(pr.slicer_id, 'orca')

    def test_refuses_path_traversal_names(self):
        for bad in ('../evil.txt', '/abs.txt', 'C:/x.txt', 'Metadata/../../x'):
            with self.subTest(bad=bad):
                with self.assertRaises(PJ.BadProject):
                    PJ.Project(make_3mf(self.p('t.3mf'), entries={bad: 'x'}))

    def test_refuses_zip_bomb(self):
        with zipfile.ZipFile(self.p('bomb.3mf'), 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('Metadata/project_settings.config', '{}')
            z.writestr('3D/big.model', b'\0' * (40 << 20))           # 40 MB of zeros packs to ~40 KB
        with self.assertRaises(PJ.BadProject):
            PJ.Project(self.p('bomb.3mf'))

    def test_refuses_xml_entities(self):
        path = make_3mf(self.p('e.3mf'))
        pr_files = PJ.read_zip(path)[1]
        with zipfile.ZipFile(self.p('e2.3mf'), 'w') as z:
            for n, data in pr_files.items():
                z.writestr(n, b'<!DOCTYPE x [<!ENTITY a "aaaa">]>' + data if n == '3D/3dmodel.model' else data)
        with self.assertRaises(PJ.BadProject):
            PJ.Project(self.p('e2.3mf'))

    def test_not_a_zip_is_a_clear_error(self):
        open(self.p('x.3mf'), 'w').write('hello')
        with self.assertRaises(PJ.BadProject):
            PJ.Project(self.p('x.3mf'))

    def test_not_a_slicer_project(self):
        with zipfile.ZipFile(self.p('y.3mf'), 'w') as z:
            z.writestr('3D/3dmodel.model', '<model/>')
        with self.assertRaises(PJ.BadProject):
            PJ.Project(self.p('y.3mf'))


class SafeWriting(Tmp):
    def test_never_overwrites_its_source(self):
        src = make_3mf(self.p('Src.3mf'))
        pr = PJ.Project(src)
        before = open(src, 'rb').read()
        for same in (src, self.p('src.3MF') if os.name == 'nt' else src):
            with self.assertRaises(SystemExit):
                pr.save(same)
        self.assertEqual(open(src, 'rb').read(), before)

    def test_save_round_trips_and_leaves_no_temp_files(self):
        pr = PJ.Project(make_3mf(self.p('a.3mf')))
        pr.settings['layer_height'] = '0.12'
        pr.save(self.p('b.3mf'))
        self.assertEqual(PJ.Project(self.p('b.3mf')).settings['layer_height'], '0.12')
        self.assertEqual(zipfile.ZipFile(self.p('b.3mf')).namelist()[0], '[Content_Types].xml')
        self.assertEqual(sorted(os.listdir(self.d)), ['a.3mf', 'b.3mf'])


class Slots(Tmp):
    def test_slots_can_store_different_numbers_of_values(self):
        # OrcaSlicer 2.5: a filament with hotend variants stores one value per variant; filament_self_index says whose
        pr = PJ.Project(make_3mf(self.p('a.3mf')))
        pr.settings = {'filament_settings_id': ['A', 'B', 'C'], 'filament_self_index': ['1', '2', '2', '2', '3'],
                       'nozzle_temperature': ['220', '230', '231', '232', '255'], 'filament_type': ['PLA', 'PLA', 'PETG']}
        self.assertEqual([pr.slot('nozzle_temperature', i) for i in range(3)], [['220'], ['230', '231', '232'], ['255']])
        self.assertEqual([pr.slot('filament_type', i) for i in range(3)], [['PLA'], ['PLA'], ['PETG']])
        self.assertIn('nozzle_temperature', pr.per_filament_keys())


class Values(unittest.TestCase):
    def test_same_treats_slicer_spellings_as_equal(self):
        self.assertTrue(PJ.same('12', '12.0'))
        self.assertTrue(PJ.same('0%', '0'))
        self.assertTrue(PJ.same('15%', '15', 'sparse_infill_density'))
        self.assertTrue(PJ.same(['0.4'], '0.4'))
        self.assertTrue(PJ.same('0.5,0.5', '0.5x0.5'))
        self.assertFalse(PJ.same('15%', '15', 'top_shell_thickness'))
        self.assertFalse(PJ.same('3', '2'))

    def test_filament_words(self):
        self.assertEqual(C._quals('Sunlu PLA Silk Dual @Qidi Q2 0.4 nozzle', 'PLA'), {'silk', 'dual'})
        self.assertEqual(C._quals('Bambu PLA Basic @BBL A1', 'PLA'), {'basic'})
        self.assertEqual(C._quals('Elegoo PLA+ @ECC2', 'PLA'), {'plus'})

    def test_num(self):
        self.assertEqual(C._num(['220']), 220.0)
        self.assertEqual(C._num('nil'), 0.0)
        self.assertEqual(C._num(None, 5), 5)


class Plates(Tmp):
    def test_plate_extruders(self):
        xml = settings_xml({1: ['1', '2'], 2: ['3']}, {'2': 2})
        self.assertEqual(M.plate_extruders(xml), {1: {'1', '2'}, 2: {'1'}})

    def test_plate_without_number_is_skipped(self):
        xml = settings_xml({1: ['1']}).replace('</config>', '<plate><metadata key="x" value="y"/></plate></config>')
        self.assertEqual(M.plates(xml), [(1, ['1'])])

    def test_relayout_centres_plate_on_smaller_bed(self):
        pr = PJ.Project(make_3mf(self.p('a.3mf'), items=[('1', 130, 130)]))
        dst = {'printable_area': ['0x0', '256x0', '256x256', '0x256']}
        main, warn, moved, info = M.relayout_plates(pr.files, pr.settings, dst)
        self.assertEqual((moved, warn), (1, []))
        pr.files['3D/3dmodel.model'] = main.encode()
        (x0, y0, x1, y1), = M.item_footprints(pr.files).values()
        self.assertAlmostEqual((x0 + x1) / 2, 128)
        self.assertAlmostEqual((y0 + y1) / 2, 128)

    def test_wipe_tower_moves_clear_of_models(self):
        settings = {'printable_area': ['0x0', '256x0', '256x256', '0x256'], 'prime_tower_width': '35',
                    'wipe_tower_x': ['100'], 'wipe_tower_y': ['100']}
        info = {1: {'off': (0, 0), 'boxes': [(90, 90, 160, 160)]}}
        xs, ys, notes = M.place_wipe_towers(settings, settings, info, 1, multi={1})
        x, y = float(xs[0]), float(ys[0])
        # tower footprint (brim 3, width 35, depth ~25) plus the 3 mm margin must not touch the model's box
        self.assertTrue(x + 38 + 3 <= 90 or x - 6 >= 160 or y + 28 + 3 <= 90 or y - 6 >= 160, (x, y))
        self.assertTrue(notes)

    def test_wipe_tower_fits_beside_a_diagonal_object(self):
        # a long part at 45 degrees: its bounding box covers the bed, but two corners are free
        settings = {'printable_area': ['0x0', '256x0', '256x256', '0x256'], 'prime_tower_width': '35',
                    'wipe_tower_x': ['110'], 'wipe_tower_y': ['110']}
        hull = [(5, 5), (60, 5), (250, 195), (250, 250), (195, 250), (5, 60)]
        info = {1: {'off': (0, 0), 'boxes': [(5, 5, 250, 250)], 'hulls': [hull]}}
        xs, ys, notes = M.place_wipe_towers(settings, settings, info, 1, multi={1: 4})
        x, y = float(xs[0]), float(ys[0])
        self.assertIn('moved', notes[0])
        self.assertTrue(x - y > 100 or y - x > 100, (x, y))

    def test_wipe_tower_keeps_room_for_what_the_slicers_really_print(self):
        # measured on sliced plates: up to 7 mm before the set position, and 45 mm past it with 4 filaments
        settings = {'printable_area': ['0x0', '256x0', '256x256', '0x256'], 'prime_tower_width': '35'}
        for start in ('0', '213'):
            src = dict(settings, wipe_tower_x=[start], wipe_tower_y=[start])
            xs, ys, _ = M.place_wipe_towers(settings, src, {}, 1, multi={1: 4})
            for v in (float(xs[0]), float(ys[0])):
                self.assertGreaterEqual(v - 7, 0)
                self.assertLessEqual(v + 45, 256)

    def test_wipe_tower_takes_the_roomiest_spot_and_warns_when_tight(self):
        # a PETG / PETG-CF tower measured 56 mm deep, twice a same-material one
        settings = {'printable_area': ['0x0', '256x0', '256x256', '0x256'], 'prime_tower_width': '35',
                    'wipe_tower_x': ['100'], 'wipe_tower_y': ['220']}
        for free, tight in ((80, False), (50, True)):               # free strip along the top of the bed
            with self.subTest(free=free):
                info = {1: {'off': (0, 0), 'boxes': [(0, 0, 256, 256 - free)]}}
                xs, ys, notes = M.place_wipe_towers(settings, settings, info, 1, multi={1: 2})
                self.assertEqual(any('little room' in n for n in notes), tight, notes)
                if not tight:
                    self.assertLessEqual(float(ys[0]) + 57, 256)

    def test_hulls_follow_the_mesh(self):
        pr = PJ.Project(make_3mf(self.p('a.3mf'), items=[('1', 130, 130)]))
        self.assertEqual(sorted(M.item_shapes(pr.files)['1'][1]), [(130, 130), (130, 140), (140, 130), (140, 140)])


class LocalConfig(Tmp):
    def test_readme_example_override_works(self):
        appdata = self.p('AppData')
        os.makedirs(os.path.join(appdata, 'OrcaSlicer', 'system'))
        exe = self.p('orca-slicer.exe')
        open(exe, 'w').close()
        cfg = self.p('slicers.json')
        json.dump({'orca': {'exe': exe}}, open(cfg, 'w'))
        with mock.patch.object(S, 'CONFIG_DIRS', [appdata]), mock.patch.object(S, 'LOCAL_CONFIG', cfg), \
                mock.patch.object(S, 'PROGRAM_DIRS', []):
            found = S.discover()
        self.assertEqual(found['orca'].exe, exe)

    def test_bad_config_is_a_clear_error(self):
        cfg = self.p('slicers.json')
        open(cfg, 'w').write('{not json')
        with mock.patch.object(S, 'LOCAL_CONFIG', cfg):
            with self.assertRaises(SystemExit):
                S.discover()


class Calibration(Tmp):
    def test_calibrate_copies_into_the_store_and_lists_it(self):
        src = make_3mf(self.p('Default.3mf'))
        with mock.patch.object(B, 'DATA', self.p('store')):
            sid, entry, dirty = B.calibrate(src)
            self.assertEqual((sid, dirty), ('orca', []))
            self.assertEqual([e['file'] for e in B.calibrations('orca')], [entry['file']])
            B.calibrate(os.path.join(B._cal_dir('orca'), entry['file']))   # the stored copy itself: no error
            self.assertEqual(len(B.calibrations('orca')), 1)
        self.assertTrue(os.path.isfile(src))


class FakeSlicers(Tmp):
    """A made-up Bambu Studio install with one printer, process and filament, and projects to convert."""

    BED = ['0x0', '256x0', '256x256', '0x256']

    def setUp(self):
        super().setUp()
        sysdir = self.p(os.path.join('AppData', 'BambuStudio', 'system', 'BBL'))
        stock = {'machine': {'name': 'M', 'nozzle_diameter': ['0.4'], 'printable_area': self.BED},
                 'process': {'name': 'Std', 'compatible_printers': ['M'], 'layer_height': '0.2', 'wall_loops': '2'},
                 'filament': {'name': 'Bambu PETG', 'compatible_printers': ['M'], 'filament_type': ['PETG']}}
        for t, preset in stock.items():
            os.makedirs(os.path.join(sysdir, t))
            with open(os.path.join(sysdir, t, preset['name'] + '.json'), 'w') as f:
                json.dump(dict(preset, instantiation='true'), f)
        for obj, name, value in ((S, 'SYSTEM', 'win32'), (S, 'CONFIG_DIRS', [self.p('AppData')]), (S, 'LOCAL_CONFIG', self.p('none.json')),
                                 (S, 'PROGRAM_DIRS', []), (B, 'DATA', self.p('store')),
                                 (B, 'DEFAULTS', self.p('defaults'))):
            patch = mock.patch.object(obj, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def project(self, name, slicer, changed=(), **settings):
        base = {'printer_settings_id': 'M', 'print_settings_id': 'Std', 'filament_settings_id': ['Bambu PETG'],
                'filament_type': ['PETG'], 'nozzle_diameter': ['0.4'], 'printable_area': self.BED,
                'layer_height': '0.2', 'wall_loops': '2', 'brim_type': 'auto_brim',      # brim_type and
                'support_critical_regions_only': '0',                    # this one are in no stock preset file
                'different_settings_to_system': [';'.join(changed), '', '']}
        info = f'<config><header><header_item key="X-BBL-Client-Name" value="{slicer}"/></header></config>'
        path = make_3mf(self.p('tmp_' + name), settings=dict(base, **settings))
        pr = PJ.Project(path)
        pr.set_text('Metadata/slice_info.config', info)
        pr.save(self.p(name))
        return self.p(name)

    def convert(self, src, tpl):
        out = C.convert(src, 'bambu', self.p('out.3mf'), template=tpl)[0]
        return PJ.Project(out)


class RecordOfChanges(FakeSlicers):
    """different_settings_to_system: a slicer puts back the stock value of any changed setting missing from it."""

    def test_carried_settings_the_stock_preset_leaves_out_are_recorded(self):
        src = self.project('src.3mf', 'OrcaSlicer', ('brim_type', 'support_critical_regions_only', 'wall_loops'),
                           brim_type='no_brim', support_critical_regions_only='1', wall_loops='3')
        pr = self.convert(src, self.project('tpl.3mf', 'BambuStudio'))
        self.assertEqual(pr.settings['brim_type'], 'no_brim')
        self.assertEqual(pr.recorded_changes()['process'],
                         ['brim_type', 'support_critical_regions_only', 'wall_loops'])

    def test_a_carried_setting_equal_to_the_default_is_not_recorded(self):
        src = self.project('src.3mf', 'OrcaSlicer', ('brim_type',), brim_type='auto_brim')
        pr = self.convert(src, self.project('tpl.3mf', 'BambuStudio'))
        self.assertEqual(pr.recorded_changes()['process'], [])

    def test_changes_already_in_the_template_stay_recorded(self):
        src = self.project('src.3mf', 'OrcaSlicer')
        pr = self.convert(src, self.project('tpl.3mf', 'BambuStudio', ('brim_type',), brim_type='no_brim'))
        self.assertEqual(pr.settings['brim_type'], 'no_brim')
        self.assertEqual(pr.recorded_changes()['process'], ['brim_type'])

    def test_report_ignores_what_only_depends_on_the_plate_and_slot_count(self):
        cal = self.project('cal.3mf', 'BambuStudio', filament_settings_id=['Bambu PETG'] * 2,
                           filament_type=['PETG'] * 2, wipe_tower_x=['15'], wipe_tower_y=['220'],
                           flush_volumes_matrix=['0', '190', '670', '0'], flush_volumes_vector=['140'] * 4,
                           min_temperature_when_ec=['-1'] * 2, overhang_threshold_participating_cooling=['95%'] * 2)
        B.calibrate(cal)
        src = self.project('src.3mf', 'BambuStudio', ('wall_loops',), wall_loops='3', wipe_tower_x=['3'],
                           wipe_tower_y=['3'], flush_volumes_matrix=['0'], flush_volumes_vector=['140'] * 2,
                           min_temperature_when_ec=['-1'], overhang_threshold_participating_cooling=['95%'])
        ch = B.changes(PJ.Project(src))
        self.assertEqual({lab: rows for lab, _, _, rows in ch.sections},
                         {'Process': [('wall_loops', '3', '2')], 'Filament 1': [], 'Printer': []})

    def test_report_shows_recorded_changes_the_stock_preset_leaves_out(self):
        src = self.project('src.3mf', 'BambuStudio', ('brim_type', 'wall_loops'), brim_type='no_brim', wall_loops='3')
        rows = next(rows for label, _, _, rows in B.changes(PJ.Project(src)).sections if label == 'Process')
        self.assertEqual(rows, [('brim_type', 'no_brim', None), ('wall_loops', '3', '2')])


if __name__ == '__main__':
    unittest.main()
