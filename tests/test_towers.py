"""The real prime tower, read from sliced G-code, and moving it if it hits something."""
import os, shutil, unittest
from unittest import mock

from test_basics import Tmp, make_3mf
from test_home import HomeSetup, run
from profile_port import convert as C, model as M, project as PJ, slicecli

BED = ['0x0', '256x0', '256x256', '0x256']


def gcode(x0, y0, x1, y1, kind='; FEATURE: Prime tower'):
    return '\n'.join(['G1 X5 Y5 E1', kind, f'G1 X{x0} Y{y0} F900', f'G1 X{x1} E1.2', f'G1 Y{y1} E.5', 'G1 X250 Y250',
                      'G1 X250 Y1 E-1', 'G1 E3', '; FEATURE: Outer wall', 'G1 X1 Y1 E1', '; filament used [g] = 1.0', ''])


class Measuring(Tmp):
    def tower(self, text):
        with open(self.p('g.gcode'), 'w') as f:
            f.write(text)
        return slicecli.stats(self.p('g.gcode'))['tower']

    def test_only_what_the_tower_prints_counts(self):
        self.assertEqual(self.tower(gcode(100, 50, 140, 95)), (100, 50, 140, 95))
        self.assertEqual(self.tower(gcode(100, 50, 140, 95, ';TYPE:Prime tower')), (100, 50, 140, 95))

    def test_no_tower(self):
        self.assertIsNone(self.tower('; FEATURE: Outer wall\nG1 X5 Y5 E1\n'))


class Estimate(unittest.TestCase):
    def test_it_covers_every_tower_measured_so_far(self):
        # (filaments, left, front, right) with a 35 mm tower and 3 mm brim: Orca, Orca, Bambu, Elegoo
        for n, left, front, right in ((4, 3.2, 3.2, 48.2), (2, 3.2, 3.2, 43.8), (4, 3.2, 3.2, 44.7), (2, 5.8, 6.4, 40.8)):
            before, est, _ = M.tower_reach({'prime_tower_width': '35', 'prime_tower_brim_width': '3'}, n)
            self.assertGreaterEqual(before, max(left, front))
            self.assertGreaterEqual(est, right)


class Moving(Tmp):
    """One 10 mm cube at (100..110, 100..110), and a tower set at (x, y)."""

    def check(self, x, y, box, refused=None, **settings):
        path = make_3mf(self.p('a.3mf'), items=[('1', 100, 100)],
                        settings=dict({'printable_area': BED, 'filament_settings_id': ['F', 'F'],
                                       'wipe_tower_x': [str(x)], 'wipe_tower_y': [str(y)]}, **settings))
        moved, notes = C.check_towers(path, {1: {'tower': box}} if box else {}, refused)
        s = PJ.Project(path).settings
        return moved, notes, float(s['wipe_tower_x'][0]), float(s['wipe_tower_y'][0])

    def test_a_clear_tower_stays(self):
        self.assertEqual(self.check(150, 150, (147, 147, 195, 195)), (set(), [], 150, 150))

    def test_a_tower_on_a_model_moves_clear_of_it(self):
        moved, notes, x, y = self.check(70, 100, (67, 97, 112, 140))
        self.assertTrue(moved and notes)
        self.assertTrue(x + 42 <= 100 or x - 3 >= 110 or y + 40 <= 100 or y - 3 >= 110, (x, y))
        self.assertTrue(x >= 3 and y >= 3 and x + 42 <= 256 and y + 40 <= 256, (x, y))

    def test_a_tower_off_the_bed_moves_back_on(self):
        moved, _, x, y = self.check(215, 220, (212, 217, 260, 262))
        self.assertTrue(moved)
        self.assertTrue(x + 45 <= 256 and y + 42 <= 256, (x, y))

    def test_it_avoids_the_excluded_corner(self):
        moved, _, x, y = self.check(5, 5, (2, 2, 47, 47), bed_exclude_area=['0x0', '18x0', '18x28', '0x28'])
        self.assertTrue(moved)
        self.assertTrue(x - 3 >= 18 or y - 3 >= 28, (x, y))

    def test_no_room_says_so_and_changes_nothing(self):
        small = ['0x0', '112x0', '112x112', '0x112']
        moved, notes, x, y = self.check(10, 10, (7, 7, 111, 111), printable_area=small)
        self.assertEqual((moved, x, y), (set(), 10, 10))
        self.assertIn('plate 1', notes[0])

    def test_a_plate_the_slicer_refused_gets_a_roomier_spot(self):
        moved, notes, x, y = self.check(60, 97, None, refused=1)       # beside the cube, but its supports are in the way
        self.assertEqual(moved, {1})
        self.assertTrue(x + 45 <= 95 or x - 7 >= 115 or y + 30 <= 95 or y - 7 >= 115, (x, y))
        self.assertGreater(abs(x - 60) + abs(y - 97), 5)

    def test_a_reading_that_makes_no_sense_is_ignored(self):
        self.assertEqual(self.check(200, 200, (1, 1, 240, 240))[:2], (set(), []))


class WhileConverting(HomeSetup):
    def test_a_moved_tower_is_sliced_again(self):
        self.settings(home='orca', to=['bambu'])
        os.makedirs(self.p(os.path.join('AppData', 'OrcaSlicer', 'system')))
        self.default('BambuStudio', wipe_tower_x=['15'], wipe_tower_y=['220'])
        sliced = []

        def fake(exe, path, **kw):
            name = os.path.basename(path)
            sliced.append(name)
            x, y = 0, 0
            if name == 'print bambu.3mf':
                s = PJ.Project(path).settings
                x, y = float(s['wipe_tower_x'][0]), float(s['wipe_tower_y'][0])
            return {1: {'seconds': 60, 'grams': [1.0], 'max_z': 1, 'tower': (x - 3, y - 3, x + 48, y + 48)}}, None
        with mock.patch.object(slicecli, 'slice_all', fake):
            code, text = run('convert', self.src, '--slice')
        self.assertEqual(sliced, ['print.3mf', 'print bambu.3mf', 'print bambu.3mf'], text)
        self.assertEqual(code, 0, text)
        self.assertIn('prime tower', text)


    def refusing(self, times):
        """A slicer that refuses the converted file this many times, then slices it. Returns (code, text, slices)."""
        self.settings(home='orca', to=['bambu'])
        self.default('BambuStudio', wipe_tower_x=['15'], wipe_tower_y=['220'], filament_settings_id=['Bambu PETG'])
        os.makedirs(self.p(os.path.join('AppData', 'OrcaSlicer', 'system')))
        left = [times]

        def fake(exe, path, **kw):
            if 'bambu' in os.path.basename(path):
                left[0] -= 1
                if left[0] >= 0:
                    raise SystemExit('produced no G-code. exit -101: G-code conflicts detected')
            return {1: {'seconds': 60, 'grams': [1.0], 'max_z': 1, 'tower': None}}, None
        with mock.patch.object(slicecli, 'slice_all', fake):
            code, text = run('convert', self.src, '--slice')
        return code, text, times - left[0]

    def test_a_refused_plate_is_tried_again_once(self):
        code, text, _ = self.refusing(1)
        self.assertEqual(code, 0, text)
        code, text, slices = self.refusing_again()
        self.assertEqual((code, slices), (1, 2), text)
        self.assertIn('conflicts', text)

    def refusing_again(self):
        os.remove(self.p('print bambu.3mf'))
        shutil.rmtree(self.p(os.path.join('AppData', 'OrcaSlicer')))
        return self.refusing(9)


if __name__ == '__main__':
    unittest.main()
