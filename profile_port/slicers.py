"""Find installed Orca-family slicers (OrcaSlicer, Bambu Studio and their forks) and tell which one wrote a 3mf."""
import os, re, json, glob

APPDATA = os.environ.get('APPDATA', '')
PROGRAM_DIRS = [os.environ.get('ProgramFiles', r'C:\Program Files'), os.environ.get('ProgramFiles(x86)', ''),
                os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Programs')]

# id -> (settings folder name under %APPDATA%, program folder, exe, how it names itself inside 3mf files)
KNOWN = {
    'orca':      ('OrcaSlicer',      'OrcaSlicer',      'orca-slicer.exe',     ['OrcaSlicer']),
    'bambu':     ('BambuStudio',     'Bambu Studio',    'bambu-studio.exe',    ['BambuStudio']),
    'elegoo':    ('ElegooSlicer',    'ElegooSlicer',    'elegoo-slicer.exe',   ['ElegooSlicer']),
    'qidi':      ('QIDIStudio',      'QIDIStudio',      'qidi-studio.exe',     ['QIDIStudio', 'QIDI Studio']),
    'creality':  ('Creality Print',  'Creality Print',  'CrealityPrint.exe',   ['CrealityPrint', 'Creality Print']),
    'snapmaker': ('Snapmaker_Orca',  'Snapmaker_Orca',  'snapmaker-orca.exe',  ['Snapmaker_Orca', 'Snapmaker Orca']),
    'anycubic':  ('AnycubicSlicerNext', 'AnycubicSlicerNext', 'AnycubicSlicerNext.exe', ['AnycubicSlicerNext']),
}
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # the tool's own folder
# Optional overrides and extra forks, e.g. {"orca": {"exe": "D:\\Apps\\OrcaSlicer\\orca-slicer.exe"}} or a new fork
# {"myfork": {"data_folder": "MyFork", "exe": "myfork.exe", "names": ["MyFork"]}}. Any field may be left out for a
# slicer listed in KNOWN; data_folder and exe may be absolute paths.
LOCAL_CONFIG = os.path.join(ROOT, 'slicers.json')


class Slicer:
    def __init__(self, sid, label, data_dir, exe, names):
        self.id, self.label, self.data_dir, self.exe, self.names = sid, label, data_dir, exe, names

    @property
    def system_dir(self):
        return os.path.join(self.data_dir, 'system')

    @property
    def user_dir(self):
        return os.path.join(self.data_dir, 'user')

    def packed_profiles(self):
        """True if the system profiles are packed (OrcaSlicer 2.5 .opc) instead of plain json."""
        return bool(glob.glob(os.path.join(self.system_dir, '*.opc'))) and not glob.glob(
            os.path.join(self.system_dir, '*', 'machine'))

    def __repr__(self):
        return f'<Slicer {self.id}: {self.data_dir}>'


def _find_exe(prog_folder, exe):
    for base in PROGRAM_DIRS:
        if base:
            p = os.path.join(base, prog_folder, exe)
            if os.path.isfile(p):
                return p
    return None


def _guess_exe(folder):
    """The program of a fork that isn't in KNOWN: 'My Fork\\my-fork.exe' in a folder named like its settings."""
    plain = lambda s: re.sub(r'[^a-z0-9]+', '', s.lower())
    for base in filter(None, PROGRAM_DIRS):
        for p in glob.glob(os.path.join(glob.escape(os.path.join(base, folder)), '*.exe')):
            if plain(os.path.basename(p)[:-4]) == plain(folder):
                return p
    return None


def discover():
    """{id: Slicer} for every Orca-family slicer with a settings folder on this computer."""
    found = {}
    table = dict(KNOWN)
    for sid, v in _local_config().items():
        data, prog, exe, names = table.get(sid, (None, None, None, [sid]))
        data = v.get('data_folder', data)
        if not data or not (v.get('exe') or exe):
            raise SystemExit(f'{LOCAL_CONFIG}: "{sid}" needs "data_folder" and "exe".')
        table[sid] = (data, v.get('program_folder', prog or data), v.get('exe', exe), v.get('names', names))
    for sid, (data, prog, exe, names) in table.items():
        d = data if os.path.isabs(data) else os.path.join(APPDATA, data)
        if os.path.isdir(os.path.join(d, 'system')):
            e = exe if os.path.isabs(exe) else _find_exe(prog, exe)
            found[sid] = Slicer(sid, data, d, e, names)
    # any other fork: a folder with system/<vendor>/machine/*.json
    known_dirs = {os.path.normcase(s.data_dir) for s in found.values()}
    for d in glob.glob(os.path.join(APPDATA, '*')):
        if os.path.normcase(d) in known_dirs or not os.path.isdir(os.path.join(d, 'system')):
            continue
        if glob.glob(os.path.join(d, 'system', '*', 'machine', '*.json')):
            name = os.path.basename(d)
            sid = re.sub(r'[^a-z0-9]+', '', name.lower())
            found[sid] = Slicer(sid, name, d, _guess_exe(name), [name])
    return found


def _local_config():
    if not os.path.isfile(LOCAL_CONFIG):
        return {}
    try:
        with open(LOCAL_CONFIG, encoding='utf-8') as f:
            cfg = json.load(f)
    except ValueError as e:
        raise SystemExit(f'{LOCAL_CONFIG} is not valid JSON: {e}')
    if not isinstance(cfg, dict) or not all(isinstance(v, dict) for v in cfg.values()):
        raise SystemExit(f'{LOCAL_CONFIG} should map slicer ids to objects, e.g. {{"orca": {{"exe": "..."}}}}.')
    return cfg


def get(sid):
    s = discover()
    if sid not in s:
        raise SystemExit(f'Slicer "{sid}" not found. Installed: {", ".join(s) or "none"}')
    return s[sid]


def detect(slice_info, app):
    """Which slicer wrote a project, from slice_info.config and the 3dmodel 'Application' metadata."""
    m = re.search(r'X-BBL-Client-Name" value="([^"]+)"', slice_info)
    # Order matters: forks name themselves in X-BBL-Client-Name; OrcaSlicer only adds OrcaSlicer-Version and
    # writes Application="BambuStudio-..." like Bambu does, so the Application name is checked last.
    texts = ([m.group(1)] if m else []) + (['OrcaSlicer'] if 'OrcaSlicer-Version' in slice_info else []) + [app]
    table = dict(KNOWN)
    for t in texts:
        for sid, (_, _, _, names) in table.items():
            if any(t.startswith(n) or t.replace(' ', '').startswith(n.replace(' ', '')) for n in names):
                return sid
    return 'bambu'  # Bambu Studio writes neither a client name nor an Orca version
