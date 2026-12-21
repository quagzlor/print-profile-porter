"""Read and write 3mf projects from Orca-family slicers without disturbing what we don't change."""
import io, json, re, zipfile
from . import slicers

# Per-filament options that a filament preset may not define but the project still stores once per slot.
FILAMENT_SIDE = {
    'chamber_temperature', 'activate_air_filtration', 'activate_air_filtration_during_print',
    'activate_air_filtration_on_completion', 'activate_chamber_temp_control', 'adaptive_pressure_advance',
    'adaptive_pressure_advance_bridges', 'adaptive_pressure_advance_model', 'adaptive_pressure_advance_overhangs',
    'dont_slow_down_outer_wall', 'idle_temperature', 'internal_bridge_fan_speed',
    'support_material_interface_fan_speed', 'textured_cool_plate_temp', 'textured_cool_plate_temp_initial_layer',
    'additional_cooling_fan_speed', 'additional_fan_full_speed_layer', 'close_additional_fan_first_x_layers',
    'default_filament_colour', 'enable_overhang_bridge_fan', 'first_x_layer_fan_speed', 'ironing_fan_speed',
    'long_retractions_when_ec', 'retraction_distances_when_ec', 'volumetric_speed_coefficients',
    'cool_plate_temp', 'cool_plate_temp_initial_layer', 'eng_plate_temp', 'eng_plate_temp_initial_layer',
    'hot_plate_temp', 'hot_plate_temp_initial_layer', 'textured_plate_temp', 'textured_plate_temp_initial_layer',
    'supertack_plate_temp', 'supertack_plate_temp_initial_layer', 'nozzle_temperature',
    'nozzle_temperature_initial_layer', 'nozzle_temperature_range_low', 'nozzle_temperature_range_high',
    'fan_max_speed', 'fan_min_speed', 'fan_cooling_layer_time', 'slow_down_layer_time', 'slow_down_min_speed',
    'slow_down_for_layer_cooling', 'reduce_fan_stop_start_freq', 'close_fan_the_first_x_layers',
    'full_fan_speed_layer', 'overhang_fan_speed', 'overhang_fan_threshold', 'temperature_vitrification',
    'pressure_advance', 'enable_pressure_advance', 'required_nozzle_HRC', 'during_print_exhaust_fan_speed',
    'complete_print_exhaust_fan_speed', 'pre_start_fan_time', 'impact_strength_z', 'fins_extrude_safe_temp',
    'first_x_layer_part_fan_speed', 'first_x_layer_optional_fan_speed', 'optional_cooling_fan_speed',
    'close_optional_fan_first_x_layers', 'optional_fan_full_speed_layer'}
NOT_PER_FILAMENT = {'filament_map_mode', 'filament_type_map', 'flush_volumes_matrix', 'flush_volumes_vector',
                    'different_settings_to_system', 'inherits_group', 'filament_settings_id'}


class Project:
    def __init__(self, path):
        self.path = path
        with zipfile.ZipFile(path) as z:
            self.order = z.namelist()
            self.files = {n: z.read(n) for n in self.order}
        self.settings = json.loads(self.files['Metadata/project_settings.config'])
        self.slicer_id = slicers.detect(self.text('Metadata/slice_info.config'), self.application())

    # ---- raw entries ----
    def text(self, name):
        return self.files.get(name, b'').decode('utf-8', 'replace')

    def set_text(self, name, s):
        if name not in self.files:
            self.order.append(name)
        self.files[name] = s.encode('utf-8')

    def application(self):
        m = re.search(r'<metadata name="Application">([^<]*)</metadata>', self.text('3D/3dmodel.model')[:6000])
        return m.group(1) if m else ''

    def save(self, path):
        self.files['Metadata/project_settings.config'] = json.dumps(
            self.settings, indent=4, ensure_ascii=False).encode('utf-8')
        names = sorted(self.files, key=lambda n: (n != '[Content_Types].xml', self.order.index(n) if n in self.order else 1e9))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
            for n in names:
                z.writestr(n, self.files[n])
        open(path, 'wb').write(buf.getvalue())

    # ---- settings helpers ----
    @property
    def filaments(self):
        return list(self.settings.get('filament_settings_id') or [])

    @property
    def n(self):
        return len(self.filaments)

    def inherits_group(self):
        return list(self.settings.get('inherits_group') or [])

    def recorded_changes(self):
        """The slicer's own record: {'process': [...], 'filament': [[...] per slot], 'machine': [...]}."""
        d = self.settings.get('different_settings_to_system') or []
        split = lambda s: [k for k in (s or '').split(';') if k]
        if len(d) < 2:
            return {'process': split(d[0]) if d else [], 'filament': [], 'machine': []}
        return {'process': split(d[0]), 'filament': [split(x) for x in d[1:-1]], 'machine': split(d[-1])}

    def per_filament_keys(self, filament_preset_keys=()):
        n = max(self.n, 1)
        out = set()
        for k, v in self.settings.items():
            if not isinstance(v, list) or k in NOT_PER_FILAMENT or len(v) % n:
                continue
            if k.startswith('filament_') or k in FILAMENT_SIDE or k in filament_preset_keys:
                out.add(k)
        return out

    def slot(self, key, i, width=None):
        v = self.settings.get(key)
        if not isinstance(v, list):
            return v
        L = width or max(len(v) // max(self.n, 1), 1)
        return v[i * L:(i + 1) * L]


# ---- comparing values the way the slicer means them ----
def norm(v, key=''):
    """'12' == '12.0'; '0%' == '0'; density keys store '100%' or '100'; '0.5,0.5' == '0.5x0.5';
    '144x144/PNG' == '144x144'; a scalar equals a one-item list."""
    def one(x):
        if isinstance(x, str):
            s = re.sub(r'/png$', '', x.strip(), flags=re.I)
            if re.fullmatch(r'-?\d+(\.\d+)?%?', s):
                f = round(float(s.rstrip('%')), 6)
                return ('%', f) if s.endswith('%') and f != 0 and not key.endswith('density') else f
            if re.fullmatch(r'-?\d+(\.\d+)?[x,]-?\d+(\.\d+)?', s):
                return tuple(round(float(p), 6) for p in re.split('[x,]', s))
            return s
        return x
    return [one(x) for x in v] if isinstance(v, list) else [one(v)]


def same(a, b, key=''):
    return norm(a, key) == norm(b, key)


def show(v, n=60):
    s = json.dumps(v, ensure_ascii=False)
    return s if len(s) <= n else s[:n - 3] + '...'
