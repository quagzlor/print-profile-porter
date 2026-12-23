"""Read a slicer's system and user presets and resolve them the way the slicer does."""
import glob, os, re
from .project import load_json

TYPES = ('machine', 'process', 'filament')
# Keys that describe a preset rather than set anything.
META = {'type', 'name', 'inherits', 'from', 'setting_id', 'instantiation', 'compatible_printers',
        'compatible_printers_condition', 'compatible_prints', 'compatible_prints_condition', 'filament_id',
        'description', 'is_custom_defined', 'version', 'renamed_from', 'base_id', 'user_id', 'updated_time',
        'print_settings_id', 'printer_settings_id', 'filament_settings_id', 'inherits_group',
        'different_settings_to_system', 'printer_model', 'printer_variant', 'default_print_profile',
        'default_filament_profile', 'upward_compatible_machine', 'filament_vendor', 'filament_ids', 'include',
        '_path'}


def _vendor(path):
    p = path.replace('\\', '/')
    return p.split('/system/')[-1].split('/')[0] if '/system/' in p else None


class Presets:
    def __init__(self, slicer):
        self.slicer = slicer
        self.idx = {t: {} for t in TYPES}
        self.user = {t: {} for t in TYPES}
        for root, store in ((slicer.system_dir, self.idx), (slicer.user_dir, self.user)):
            for dp, _, fs in os.walk(root):
                parts = set(dp.replace('\\', '/').split('/'))
                t = next((x for x in TYPES if x in parts), None)
                if t:
                    for f in fs:
                        if f.endswith('.json'):
                            store[t].setdefault(f[:-5], []).append(os.path.join(dp, f))
        self._cache = {}

    def available(self):
        return any(self.idx[t] for t in TYPES)

    def has(self, t, name):
        return name in self.idx[t]

    def packed_names(self, t):
        """Names of the system presets in OrcaSlicer's packed .opc files. Only the names are read: the values sit in a
        binary layout that can change between versions."""
        out = []
        for p in sorted(glob.glob(os.path.join(glob.escape(self.slicer.system_dir), '*.opc'))):
            with open(p, 'rb') as f:
                data = f.read()
            for m in re.findall(rb'\b' + t.encode() + rb'/([^\x00-\x1f]{1,200}?)\.json', data):
                out.append(m.decode('utf-8', 'replace').rsplit('/', 1)[-1])
        return list(dict.fromkeys(out))

    def _pick(self, paths, near):
        v = _vendor(near) if near else None
        for p in paths:
            if v and _vendor(p) == v:
                return p
        return paths[0]

    def resolve(self, t, name, near=None, _depth=0):
        """Resolved system preset: its 'inherits' chain, then any 'include' templates (Bambu keeps G-code
        there), then its own keys. Parents are taken from the same vendor folder first, because forks repeat
        names like fdm_machine_common across vendors."""
        key = (t, name, _vendor(near) if near else None)
        if key in self._cache:
            return dict(self._cache[key])
        if _depth > 30:
            raise RuntimeError(f'inherits loop at {name}')
        paths = self.idx[t].get(name)
        if not paths:
            raise KeyError(f'{t} preset not installed: {name}')
        path = self._pick(paths, near)
        j = load_json(path)
        base = self.resolve(t, j['inherits'], path, _depth + 1) if j.get('inherits') else {}
        for inc in j.get('include') or []:
            base.update({k: v for k, v in self.resolve(t, inc, path, _depth + 1).items() if k not in META})
        base.update(j)
        base.pop('include', None)
        base['_path'] = path
        self._cache[key] = base
        return dict(base)

    def system_root(self, t, name, hint=None):
        """(system preset name, how it was found) a project preset sits on, or (None, reason)."""
        if name in self.idx[t]:
            return name, 'system preset'
        seen, cur = [], name
        while cur in self.user[t] and cur not in seen:
            seen.append(cur)
            cur = load_json(self.user[t][cur][0]).get('inherits', '')
            if cur in self.idx[t]:
                return cur, f'user preset "{name}", inherits from it'
        if hint and hint in self.idx[t]:
            return hint, f'"{name}" is not installed; the project says it inherits from it'
        return None, f'"{name}" is not an installed system or user preset'

    def instantiable(self, t):
        """Names of presets a user can pick (instantiation true)."""
        out = []
        for name, paths in self.idx[t].items():
            try:
                j = load_json(paths[0])
            except (OSError, ValueError):                 # a broken preset file: skip it, as the slicer does
                continue
            if str(j.get('instantiation', '')).lower() == 'true':
                out.append(name)
        return sorted(out)

    def vendor_of(self, t, name):
        p = self.idx[t].get(name)
        return _vendor(p[0]) if p else None
