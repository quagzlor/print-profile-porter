"""Read and write 3mf projects from Orca-family slicers without disturbing what we don't change.

A 3mf is a zip. It is read into memory (never unpacked to disk), with limits so that a damaged or hostile file
can't exhaust memory, and written back to a temporary file that replaces the target only once it is complete.
"""
import io, json, os, re, tempfile, zipfile
from . import slicers

# Limits for reading a 3mf. Real projects are a few MB to a few hundred MB unpacked.
MAX_ENTRIES = 10_000
MAX_ENTRY_BYTES = 1 << 30          # 1 GiB for any one file inside the zip
MAX_TOTAL_BYTES = 2 << 30          # 2 GiB unpacked in all
MAX_RATIO = 200                    # unpacked / packed; meshes compress ~5-20x, zip bombs ~1000x


class BadProject(SystemExit):
    """A file that isn't a readable slicer project. Shown to the user as a plain message, not a traceback."""


def read_zip(path):
    """(entry names in order, {name: bytes}) from a 3mf, refusing zip bombs and unsafe entry names."""
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as e:
        raise BadProject(f'{path}: not a readable 3mf ({e}).')
    with z:
        infos = z.infolist()
        if len(infos) > MAX_ENTRIES:
            raise BadProject(f'{path}: {len(infos)} entries inside; refusing (limit {MAX_ENTRIES}).')
        total, files, order = 0, {}, []
        for i in infos:
            n = i.filename
            if n.startswith(('/', '\\')) or '..' in re.split(r'[\\/]', n) or ':' in n:
                raise BadProject(f'{path}: unsafe entry name {n!r}; refusing.')
            if i.file_size > MAX_ENTRY_BYTES or (i.compress_size and i.file_size / i.compress_size > MAX_RATIO
                                                  and i.file_size > 10 << 20):
                raise BadProject(f'{path}: entry {n} unpacks to {i.file_size} bytes; refusing.')
            total += i.file_size
            if total > MAX_TOTAL_BYTES:
                raise BadProject(f'{path}: unpacks to more than {MAX_TOTAL_BYTES} bytes; refusing.')
            with z.open(i) as f:
                data = f.read(i.file_size + 1)        # the declared size is checked, not trusted
            if len(data) > i.file_size:
                raise BadProject(f'{path}: entry {n} is larger than it claims; refusing.')
            order.append(n)
            files[n] = data
    return order, files


def write_atomic(path, data):
    """Write bytes to path via a temporary file in the same folder, so a failure never leaves half a file."""
    d = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(prefix='.profile-port-', suffix='.tmp', dir=d)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def load_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def same_file(a, b):
    """True if two paths name the same file (case-insensitive on Windows, links followed)."""
    na, nb = (os.path.normcase(os.path.realpath(p)) for p in (a, b))
    return na == nb or (os.path.exists(a) and os.path.exists(b) and os.path.samefile(a, b))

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
    'close_optional_fan_first_x_layers', 'optional_fan_full_speed_layer', 'initial_layer_fan_speed',
    'chamber_temperatures', 'chamber_minimal_temperature', 'pellet_flow_coefficient', 'min_temperature_when_ec',
    'overhang_threshold_participating_cooling', 'override_process_overhang_speed', 'circle_compensation_speed',
    'cooling_perimeter_transition_distance', 'cooling_slowdown_logic', 'no_slow_down_for_cooling_on_outwalls',
    'effect_plate_temp', 'effect_plate_temp_initial_layer', 'diameter_limit',
    'counter_coef_1', 'counter_coef_2', 'counter_coef_3', 'counter_limit_min', 'counter_limit_max',
    'hole_coef_1', 'hole_coef_2', 'hole_coef_3', 'hole_limit_min', 'hole_limit_max'}
NOT_PER_FILAMENT = {'filament_map_mode', 'filament_type_map', 'flush_volumes_matrix', 'flush_volumes_vector',
                    'different_settings_to_system', 'inherits_group', 'filament_settings_id'}


def slot_values(settings, v, i, n):
    """Filament slot i's part of a per-slot list. Slots can hold different numbers of values (one per hotend
    variant of that filament); filament_self_index then names the slot each value belongs to."""
    owners = settings.get('filament_self_index')
    if isinstance(owners, list) and len(owners) == len(v) > n:
        mine = [x for x, o in zip(v, owners) if str(o) == str(i + 1)]
        if mine:
            return mine
    L = max(len(v) // max(n, 1), 1)
    return v[i * L:(i + 1) * L]


class Project:
    def __init__(self, path):
        self.path = path
        self.order, self.files = read_zip(path)
        if 'Metadata/project_settings.config' not in self.files:
            raise BadProject(f'{path}: no Metadata/project_settings.config, so not an Orca-family slicer project.')
        try:
            self.settings = json.loads(self.files['Metadata/project_settings.config'])
        except ValueError as e:
            raise BadProject(f'{path}: project settings are not valid JSON ({e}).')
        for name in ('3D/3dmodel.model', 'Metadata/model_settings.config'):
            if re.search(rb'<!(DOCTYPE|ENTITY)', self.files.get(name, b'')[:4096]):
                raise BadProject(f'{path}: {name} declares XML entities; refusing.')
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
        """Write the project to path. Never writes over the file it was read from."""
        if same_file(path, self.path):
            raise SystemExit(f'Refusing to overwrite the source project {self.path}.')
        self.files['Metadata/project_settings.config'] = json.dumps(
            self.settings, indent=4, ensure_ascii=False).encode('utf-8')
        # [Content_Types].xml first (3mf readers expect it), then the original order, then new entries
        pos = {n: i for i, n in enumerate(self.order)}
        names = sorted(self.files, key=lambda n: (n != '[Content_Types].xml', pos.get(n, len(pos))))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
            for n in names:
                z.writestr(n, self.files[n])
        write_atomic(path, buf.getvalue())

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
        total = len(self.settings.get('filament_self_index') or [])      # slots with different numbers of values
        out = set()
        for k, v in self.settings.items():
            if not isinstance(v, list) or k in NOT_PER_FILAMENT or (len(v) % n and len(v) != total):
                continue
            if k.startswith('filament_') or k in FILAMENT_SIDE or k in filament_preset_keys:
                out.add(k)
        return out

    def slot(self, key, i):
        v = self.settings.get(key)
        if not isinstance(v, list):
            return v
        return slot_values(self.settings, v, i, self.n)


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
            if re.fullmatch(r'-?\d+(\.\d+)?[xX,]-?\d+(\.\d+)?', s):
                return tuple(round(float(p), 6) for p in re.split('[xX,]', s))
            return s
        return x
    return [one(x) for x in v] if isinstance(v, list) else [one(v)]


def same(a, b, key=''):
    return norm(a, key) == norm(b, key)


def same_spelling_aside(a, b, key=''):
    """Like same(), but '45%' also equals '45': the slicers write some values with a % sign and their preset
    files without one. Only for comparing a value the slicer wrote itself with its own preset."""
    strip = lambda v: [x[1] if isinstance(x, tuple) and x and x[0] == '%' else x for x in norm(v, key)]
    return strip(a) == strip(b)


def show(v, n=60):
    s = json.dumps(v, ensure_ascii=False)
    return s if len(s) <= n else s[:n - 3] + '...'
