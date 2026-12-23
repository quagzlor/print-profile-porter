"""Baselines: what a slicer's settings are before you touch them, and what a project changed from them.

A baseline comes from, in order of preference:
  1. a calibration: a default project you saved from that slicer (File > New, add any object, pick the printer,
     process and filament, save) and registered with `profile-port calibrate`. Works for every slicer, including
     OrcaSlicer 2.5, whose system profiles are packed in .opc files.
  2. the slicer's installed system presets, resolved through 'inherits' and 'include'.
  3. the slicer's own record in the project (different_settings_to_system): names only, no default values.
"""
import os, json, re, shutil, datetime, functools, glob
from . import slicers, presets as P
from .project import BadProject, Project, same, load_json, write_atomic, same_file, slot_values

# Per-slot bookkeeping, not settings: a slot's colour, its own number, and how many drying values Bambu stores for
# each slot. A default project's second slot differs in these from the first without anything having been changed.
SLOT_IDENTITY = {'filament_colour', 'filament_multi_colour', 'filament_self_index', 'filament_dev_value_count',
                 'filament_ids', 'default_filament_colour', 'filament_colour_type'}

# Belongs to the project, not to a preset: where the prime towers stand and how much each colour change purges.
PROJECT_DATA = {'wipe_tower_x', 'wipe_tower_y', 'flush_volumes_matrix', 'flush_volumes_vector'}

DATA = os.environ.get('PROFILE_PORT_DATA') or slicers.ROOT          # calibrations sit with the tool, so the folder is portable
DEFAULTS = os.path.join(slicers.ROOT, 'defaults')          # the ready-made ones that come with the tool
MACHINE_HINT = re.compile(r'^(machine_|printable_|printer_|bed_|extruder_|nozzle_(diameter|height|volume|type|hrc)|'
                          r'gcode_flavor|host_|print_host|thumbnails|use_relative_e|z_offset|retract|wipe$|z_hop|'
                          r'deretraction|retraction|single_extruder|manual_filament|purge_in_prime|cooling_tube|'
                          r'parking_pos|extra_loading|high_current|enable_filament_ramming|silent_mode|scan_first|'
                          r'auxiliary_fan|support_(air_filtration|chamber_temp_control|multi_bed)|fan_speedup|'
                          r'fan_kickstart|time_cost|time_lapse|head_wrap|best_object_pos|default_bed_type|'
                          r'grab_length|upward_compat|disable_m73|emit_machine|bbl_|enable_long_retraction|'
                          r'long_retractions_when_cut|retraction_distances_when_cut|preferred_orientation|'
                          r'(change_filament|layer_change|before_layer_change|machine_pause|template_custom|'
                          r'printing_by_object|time_lapse|wrapping_detection)_gcode)')


# ---------- calibration store ----------
def _cal_dir(sid):
    return os.path.join(DATA, 'calibration', sid)


def _own(sid):
    """Calibrations you registered for a slicer, as stored in its index, whose file is still there."""
    p = os.path.join(_cal_dir(sid), 'index.json')
    if not os.path.isfile(p):
        return []
    try:
        idx = load_json(p)
    except ValueError as e:
        raise SystemExit(f'{p} is damaged ({e}). Delete it and run `profile-port calibrate` again.')
    return [e for e in idx if os.path.isfile(os.path.join(_cal_dir(sid), e.get('file', '')))]


@functools.lru_cache(maxsize=None)
def _describe(path, mtime):
    """(slicer id, index entry) of a default project; mtime only keeps the cache honest."""
    pr = Project(path)
    s = pr.settings
    return pr.slicer_id, {'printer': s.get('printer_settings_id'), 'process': s.get('print_settings_id'),
                          'filaments': pr.filaments, 'nozzle': nozzle_of(s), 'layer_height': str(s.get('layer_height')),
                          'file': os.path.basename(path)}


def calibrations(sid):
    """Usable calibrations for a slicer, each with its 'path': your own, or the included ones if you have none."""
    out = []
    for e in _own(sid):
        p = os.path.join(_cal_dir(sid), e['file'])
        if 'nozzle' not in e:                               # entries from before nozzle was recorded
            d = _describe(p, os.path.getmtime(p))[1]
            e = dict(e, nozzle=d['nozzle'], layer_height=d['layer_height'])
        out.append(dict(e, path=p))
    if out:
        return out
    for p in sorted(glob.glob(os.path.join(glob.escape(DEFAULTS), '*.3mf'))):
        try:
            owner, e = _describe(p, os.path.getmtime(p))
        except BadProject:
            continue
        if owner == sid:
            out.append(dict(e, path=p, added='included'))
    return out


def calibrate(path, sid=None):
    """Register a default project as the baseline for its slicer + printer + process (+ filaments)."""
    pr = Project(path)
    sid = sid or pr.slicer_id
    if sid != pr.slicer_id:
        raise SystemExit(f'{os.path.basename(path)} was written by {pr.slicer_id}, not {sid}.')
    rec = pr.recorded_changes()
    dirty = rec['process'] + rec['machine'] + [k for f in rec['filament'] for k in f]
    s = pr.settings
    entry = {'printer': s.get('printer_settings_id'), 'process': s.get('print_settings_id'),
             'filaments': pr.filaments, 'nozzle': nozzle_of(s), 'layer_height': str(s.get('layer_height')),
             'source': os.path.abspath(path),
             'added': datetime.date.today().isoformat(), 'had_changes': dirty}
    d = _cal_dir(sid)
    os.makedirs(d, exist_ok=True)
    fname = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', f'{entry["printer"]}__{entry["process"]}') + '.3mf'
    dest = os.path.join(d, fname)
    if not same_file(path, dest):                      # calibrating the stored copy again: nothing to copy
        shutil.copyfile(path, dest)
    entry['file'] = fname
    idx = [e for e in _own(sid) if e['file'] != fname] + [entry]
    write_atomic(os.path.join(d, 'index.json'), json.dumps(idx, indent=2, ensure_ascii=False).encode('utf-8'))
    entry['has_objects'] = bool(re.search(r'<item ', pr.text('3D/3dmodel.model')))
    return sid, entry, dirty


def nozzle_of(settings):
    n = settings.get('nozzle_diameter')
    n = n[0] if isinstance(n, list) and n else n
    try:
        return f'{float(n):g}'
    except (TypeError, ValueError):
        return None


def calibration_project(sid, printer=None, process=None, filament=None, nozzle=None, layer_height=None):
    """Best calibration Project for a slicer: same nozzle size first, then same printer, layer height, process."""
    best, score = None, -1
    for e in calibrations(sid):
        sc = ((nozzle is not None and e['nozzle'] == nozzle) * 16 + (e['printer'] == printer) * 8
              + (layer_height is not None and e.get('layer_height') == str(layer_height)) * 4
              + (e['process'] == process) * 2 + (filament in e['filaments']) * 1)
        if sc > score:
            best, score = e, sc
    if not best:
        return None, None
    return Project(best['path']), best


# ---------- what did a project change ----------
class Changes:
    def __init__(self):
        self.sections = []   # (label, preset name, baseline description, [(key, yours, default)])
        self.notes = []

    def count(self):
        return {lab: len(rows) for lab, _, _, rows in self.sections}


def _diff(settings, base, keys, slot=None, n=1, skip=()):
    rows = []
    for k in sorted(keys):
        if k in P.META or k in skip or k not in settings or k not in base:
            continue
        mine, ref = settings[k], base[k]
        if slot is not None and isinstance(mine, list):
            L = len(ref) if isinstance(ref, list) else 1
            if isinstance(ref, list) and len(ref) == n * L and n > 1:
                ref = ref[slot * L:(slot + 1) * L]
            if len(mine) == n * L or len(mine) == len(settings.get('filament_self_index') or []):
                mine = slot_values(settings, mine, slot, n)
        if not same(mine, ref, k):
            rows.append((k, mine, ref) if 'gcode' not in k else
                        (k, f'<custom G-code, {len(str(mine))} chars>', f'<{len(str(ref))} chars>'))
    return rows


def changes(pr, use_calibration=True):
    """What this project set differently from its slicer's defaults, per process / filament slot / printer."""
    sid = pr.slicer_id
    sl = slicers.discover().get(sid)
    ps = P.Presets(sl) if sl else None
    s = pr.settings
    ig = pr.inherits_group()
    rec = pr.recorded_changes()
    out = Changes()
    cal, cal_entry = (calibration_project(sid, s.get('printer_settings_id'), s.get('print_settings_id'))
                      if use_calibration else (None, None))
    if cal and cal_entry['printer'] != s.get('printer_settings_id'):
        out.notes.append(f'Calibration for {sid} is for printer "{cal_entry["printer"]}", not this one; ignored.')
        cal = None

    # resolve system presets where we can, for values and to know which key belongs where
    def sysp(t, name, hint):
        if not ps or not ps.available():
            return None, 'no readable system presets' + (' (packed .opc)' if sl and sl.packed_profiles() else '')
        root, how = ps.system_root(t, name, hint)
        return (ps.resolve(t, root), how if root != name else 'system preset') if root else (None, how)

    fil_sys = [sysp('filament', f, ig[1 + i] if len(ig) > 1 + i else None) for i, f in enumerate(pr.filaments)]
    proc_sys = sysp('process', s.get('print_settings_id', ''), ig[0] if ig else None)
    mach_sys = sysp('machine', s.get('printer_settings_id', ''), ig[-1] if ig else None)
    fil_keys = set().union(*[set(f[0]) for f in fil_sys if f[0]]) if fil_sys else set()
    per_fil = pr.per_filament_keys(fil_keys)

    def classify(k):
        if k in per_fil:
            return 'filament'
        if mach_sys[0] and k in mach_sys[0]:
            return 'machine'
        if proc_sys[0] and k in proc_sys[0]:
            return 'process'
        return 'machine' if MACHINE_HINT.match(k) else 'process'

    def section(label, name, t, sysv, recorded, slot=None):
        if cal is not None and (t != 'filament' or name in cal.filaments):
            cs = cal.settings
            cslot = cal.filaments.index(name) if t == 'filament' else None
            keys = [k for k in s if classify(k) == t and k in cs]
            rows = []
            for k in keys:
                mine = pr.slot(k, slot) if t == 'filament' else s[k]
                ref = cal.slot(k, cslot) if t == 'filament' else cs[k]
                if k in P.META or k in SLOT_IDENTITY or k in PROJECT_DATA:
                    continue
                if not same(mine, ref, k):
                    rows.append((k, mine, ref) if 'gcode' not in k else
                                (k, '<custom G-code>', '<calibration G-code>'))
            out.sections.append((label, name, f'calibration ({cal_entry["file"]})', sorted(rows)))
            return
        base, how = sysv
        if base is not None:
            # per-slot keys are filament ones
            skip = SLOT_IDENTITY | PROJECT_DATA | ((fil_keys | per_fil) if t != 'filament' else set())
            rows = _diff(s, base, base.keys(), slot, pr.n, skip)
            # preset files don't list every setting (brim_type, for one); for those, go by the slicer's own record
            for k in recorded:
                if k in s and k not in base and k not in P.META and k not in skip:
                    v = pr.slot(k, slot) if slot is not None else s[k]
                    rows.append((k, '<custom G-code>' if 'gcode' in k else v, None))
            rows.sort(key=lambda r: r[0])
            out.sections.append((label, name, f'system preset {os.path.basename(base["_path"])[:-5]} ({how})', rows))
            return
        rows = []
        for k in recorded:
            v = pr.slot(k, slot) if slot is not None else s.get(k)
            rows.append((k, '<custom G-code>' if 'gcode' in k else v, None))
        out.sections.append((label, name, f'slicer record only ({how}); run `profile-port calibrate` for defaults', rows))

    section('Process', s.get('print_settings_id', ''), 'process', proc_sys, rec['process'])
    for i, f in enumerate(pr.filaments):
        section(f'Filament {i + 1}', f, 'filament', fil_sys[i], rec['filament'][i] if i < len(rec['filament']) else [], i)
    section('Printer', s.get('printer_settings_id', ''), 'machine', mach_sys, rec['machine'])

    # anything the slicer recorded that we didn't find (or vice versa) is worth a note
    found = {k for _, _, _, rows in out.sections for k, _, _ in rows}
    recorded_all = set(rec['process']) | set(rec['machine']) | {k for f in rec['filament'] for k in f}
    hidden = sorted(found - recorded_all - {'filament_settings_id'})
    if hidden:
        out.notes.append('Changed but not in the slicer\'s own record (different_settings_to_system): '
                         + ', '.join(hidden))
    return out


def report_md(path, use_calibration=True):
    pr = Project(path)
    ch = changes(pr, use_calibration)
    s = pr.settings
    lines = [f'## {os.path.basename(path)}', '',
             f'Written by **{pr.slicer_id}** ({pr.application() or "?"}); printer `{s.get("printer_settings_id")}`, '
             f'process `{s.get("print_settings_id")}`, {pr.n} filament slot(s).', '']
    for label, name, src, rows in ch.sections:
        lines += [f'### {label}: `{name}`', '', f'Baseline: {src}.', '']
        if rows:
            lines += ['| Setting | This project | Default |', '|---|---|---|']
            for k, a, b in rows:
                lines.append(f'| `{k}` | {_cell(a)} | {"?" if b is None else _cell(b)} |')
        else:
            lines.append('No changes.')
        lines.append('')
    lines += [f'- {n}' for n in ch.notes]
    return '\n'.join(lines) + '\n', ch


def _cell(v):
    from .project import show
    return show(v).replace('|', '\\|')
