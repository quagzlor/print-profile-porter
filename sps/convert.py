"""Rebuild a project for another Orca-family slicer on that slicer's stock presets.

Inputs: the source project, and a template from the target slicer: a default project saved there with the printer
and process you want (registered with `sps calibrate`, or passed with --template). The result keeps the source's
model, plates, parts and per-object settings, takes every printer/process/filament value from the target's stock
presets, and then applies only the process settings you changed in the source.
"""
import copy, json, os, re
from . import slicers, presets as P, model as M
from .project import Project, same, show
from .baseline import changes, calibration_project, nozzle_of

BRAND = {'BBL': 'bambu', 'Elegoo': 'elegoo', 'Qidi': 'qidi', 'Creality': 'creality', 'Snapmaker': 'snapmaker',
         'Anycubic': 'anycubic', 'Prusa': 'prusa', 'Voron': 'voron'}


class Log:
    def __init__(self):
        self.carried, self.not_carried, self.notes = [], [], []


def _as_shape(value, like):
    """Value in the same shape (scalar or n-item list) the target stores that key in."""
    if isinstance(like, list):
        v = value if isinstance(value, list) else [value]
        return (v * len(like))[:len(like)] if len(v) != len(like) else v
    return value[0] if isinstance(value, list) and value else value


VENDOR_WORDS = {'bambu', 'lab', 'bbl', 'elegoo', 'sunlu', 'generic', 'qidi', 'creality', 'esun', 'polymaker',
                'polyterra', 'polylite', 'prusament', 'overture', 'eryone', 'jayo', 'kingroon', 'anycubic', 'snapmaker',
                'voxelab', 'hatchbox', 'inland', 'amolen', 'geeetech', 'ziro', 'tinmorry', 'kexcelled', 'fiberlogy',
                'colorfabb', 'devil', 'design', 'spectrum', 'fillamentum', 'extrudr', 'das', 'filament', 'rapid',
                'hf', 'hyper', 'highspeed', 'hs'}
PLAIN_WORDS = {'basic', 'standard', 'normal', 'classic'}
# A changed setting whose meaning depends on another one: the partner follows it when the slicers' defaults differ
# (tree support styles need a tree support type; the two slicers may default to different types).
DEPENDS = {
    'support_style': ('support_type',),
    'enable_support': ('support_type', 'support_threshold_angle'),
    'support_type': ('support_style',),
    'tree_support_branch_angle': ('support_type',),
    'ironing_type': ('ironing_pattern', 'ironing_flow', 'ironing_spacing'),
    'brim_type': ('brim_width', 'brim_object_gap'),
}
HF_WORDS = {'hf', 'hyper', 'highspeed', 'hs', 'rapid'}   # high-flow lines under different brand names


def _quals(name, ftype):
    """Descriptive words of a filament preset name: 'Sunlu PLA Silk Dual @Qidi Q2' -> {'silk', 'dual'}."""
    head = name.split('@', 1)[0].lower().replace('+', ' plus ')
    words = {re.sub(r'\d+$', '', w) for w in re.split(r'[\s_\-+()/]+', head) if w}
    return {w for w in words if w and w not in VENDOR_WORDS and w != (ftype or '').lower()
            and not re.fullmatch(r'[\d.]+', w)}


def pick_filament(ps, printer, want_type, src_name, src_maxvol, src_temp, prefer_suffix=None):
    """Closest stock filament for this printer: same type, same descriptive words (Silk, Wood, Matte...), no
    extra ones, the printer's own brand, then closest volumetric speed and temperature."""
    vend = ps.vendor_of('machine', printer) or ''
    brand = BRAND.get(vend, vend).lower()
    want = _quals(src_name, want_type)
    hf = bool(HF_WORDS & set(src_name.lower().split('@')[0].split()))
    best, best_score = None, None
    for name in ps.instantiable('filament'):
        try:
            r = ps.resolve('filament', name)
        except Exception:
            continue
        ftype = (r.get('filament_type') or [''])[0]
        if ftype.upper() != (want_type or '').upper():
            continue
        cp = r.get('compatible_printers') or []
        cond = r.get('compatible_printers_condition') or ''
        if cp and printer not in cp:
            continue
        if not cp and cond and printer.split(' ')[0].lower() not in cond.lower() and printer not in cond:
            pass
        fvendor = ' '.join(r.get('filament_vendor') or []).lower()
        score = 0.0
        if brand and (brand in fvendor or brand in name.lower()):
            score -= 1000
        have = _quals(name, ftype)
        score -= 500 * len(want & have)                 # same kind: Silk -> Silk, Wood -> Wood
        score += 300 * len(have - want - PLAIN_WORDS)   # extra kind the source isn't: Palette, Translucent, CF
        score += 100 * len(want - have)                 # kind the stock one lacks
        is_hf = bool(HF_WORDS & set(name.lower().split('@')[0].split()))
        score += 0 if is_hf == hf else 150
        if prefer_suffix and name.endswith('@' + prefer_suffix):
            score -= 150                                 # the printer's own variant, not a generic @System one
        if '@system' in name.lower() or '@base' in name.lower():
            score += 100
        mv = float((r.get('filament_max_volumetric_speed') or ['0'])[0] or 0)
        nt = float((r.get('nozzle_temperature') or ['0'])[0] or 0)
        score += abs(mv - src_maxvol) * 2 + abs(nt - src_temp) * 0.5
        if best_score is None or score < best_score:
            best, best_score = name, score
    return best


QUALITY_WORDS = ('standard', 'fine', 'extra fine', 'optimal', 'quality', 'high quality', 'strength', 'draft',
                 'speed', 'detail', 'balanced', 'super')


def pick_process(ps, printer, template_process, want_lh, src_name):
    """Stock process for this printer with the source's layer height, closest in name ('Standard', 'Fine')."""
    suffix = template_process.split('@', 1)[1] if '@' in template_process else None
    words = {w for w in QUALITY_WORDS if w in src_name.lower()}
    best, best_score = None, None
    for name in ps.instantiable('process'):
        try:
            r = ps.resolve('process', name)
        except Exception:
            continue
        cp = r.get('compatible_printers') or []
        if not (printer in cp or (suffix and name.endswith('@' + suffix))):
            continue
        try:
            if abs(float(r.get('layer_height', 0)) - float(want_lh)) > 1e-6:
                continue
        except (TypeError, ValueError):
            continue
        mine = {w for w in QUALITY_WORDS if w in name.lower()}
        score = -10 * len(words & mine) + len(mine - words)
        if best_score is None or score < best_score:
            best, best_score = name, score
    return best


def convert(src_path, target, out_path, template=None, filaments=None, log=None, reset_template=False,
            allow_nozzle_change=False):
    log = log or Log()
    src = Project(src_path)
    sl = slicers.get(target)
    ps = P.Presets(sl)
    if template:
        tpl = Project(template)
        if tpl.slicer_id != target:
            raise SystemExit(f'Template {os.path.basename(template)} is a {tpl.slicer_id} project, not {target}.')
    else:
        tpl, entry = calibration_project(target, nozzle=nozzle_of(src.settings),
                                         layer_height=src.settings.get('layer_height'))
        if not tpl:
            raise SystemExit(f'No template for {target}. Save a default project in {sl.label} with the printer and '
                             f'process you want, then run: sps calibrate "<that.3mf>"   (or pass --template)')
    T = copy.deepcopy(tpl.settings)
    printer = T.get('printer_settings_id')
    sn, tn_ = nozzle_of(src.settings), nozzle_of(T)
    if sn and tn_ and sn != tn_:
        msg = (f'The source uses a {sn} mm nozzle but the {target} template ({printer}) has {tn_} mm. '
               f'Calibrate a default {target} project on a {sn} mm nozzle printer, or pass --template.')
        if not allow_nozzle_change:
            raise SystemExit(msg + ' (--allow-nozzle-change converts anyway.)')
        log.notes.append('WARNING: ' + msg)
    rec_t = tpl.recorded_changes()
    if rec_t['process'] or rec_t['machine'] or any(rec_t['filament']):
        log.notes.append(f'The template itself has changed settings ({rec_t}); they stay in the result.')

    # ---- 1. filaments: one stock preset per source slot ----
    n = src.n
    chosen = []
    for i in range(n):
        if filaments:
            chosen.append(filaments[i] if len(filaments) > i else filaments[-1])
            continue
        ftype = (src.slot('filament_type', i) or [''])[0]
        mv = float((src.slot('filament_max_volumetric_speed', i) or ['0'])[0] or 0)
        nt = float((src.slot('nozzle_temperature', i) or ['0'])[0] or 0)
        sfx = next((f.split('@', 1)[1] for f in tpl.filaments if '@' in f), None)
        pick = pick_filament(ps, printer, ftype, src.filaments[i], mv, nt, prefer_suffix=sfx)
        if not pick:
            raise SystemExit(f'No stock {ftype} filament for {printer} in {sl.label}; pass --filament.')
        chosen.append(pick)
    for c in chosen:
        if not ps.has('filament', c):
            raise SystemExit(f'"{c}" is not a stock filament preset in {sl.label}.')
    resolved = [ps.resolve('filament', c) for c in chosen]
    fil_keys = set().union(*[set(r) for r in resolved]) - P.META
    tn = tpl.n or 1
    per = tpl.per_filament_keys(fil_keys)
    # Bambu's drying data (filament_dev_*) has a different number of values per slot, listed in
    # filament_dev_value_count; take each slot's values straight from its stock preset.
    dev = sorted(k for k in fil_keys if k.startswith('filament_dev_') and k != 'filament_dev_value_count'
                 and all(k in r for r in resolved))
    counts = []
    for k in dev:
        vals = [r[k] if isinstance(r[k], list) else [r[k]] for r in resolved]
        T[k] = [x for v in vals for x in v]
        counts.append(f'{k}:{",".join(str(len(v)) for v in vals)}')
    if dev and ('filament_dev_value_count' in T or any(len(v) != 1 for v in vals)):
        T['filament_dev_value_count'] = counts
    for k in per:
        if k in dev or k == 'filament_dev_value_count':
            continue
        v = T[k]
        L = len(v) // tn
        slot0 = v[:L]
        newv = []
        for i, r in enumerate(resolved):
            chunk = list(slot0)
            if k in r:
                rv = r[k] if isinstance(r[k], list) else [r[k]]
                if len(rv) == L:
                    chunk = list(rv)
            newv += chunk
        T[k] = newv
    T['filament_settings_id'] = list(chosen)
    if 'filament_ids' in T:
        T['filament_ids'] = [r.get('filament_id', '') for r in resolved]
    for key in ('filament_colour', 'filament_multi_colour'):
        if key in T and key in src.settings:
            sv = src.settings[key]
            T[key] = [sv[i] if i < len(sv) else T[key][0] for i in range(n)]
    if 'filament_self_index' in T:
        T['filament_self_index'] = [str(i + 1) for i in range(n)]
    sm = src.settings.get('flush_volumes_matrix') or []
    T['flush_volumes_matrix'] = sm if len(sm) == n * n else [('0' if i == j else '280') for i in range(n) for j in range(n)]
    T['flush_volumes_vector'] = ['140'] * (2 * n)
    if T.get('inherits_group'):
        T['inherits_group'] = [T['inherits_group'][0]] + [''] * n + [T['inherits_group'][-1]]
    log.notes.append('Filaments: ' + '; '.join(f'slot {i + 1} {src.filaments[i]} -> {c}' for i, c in enumerate(chosen)))

    # ---- 2. carry the process settings you changed in the source ----
    ch = changes(src)
    src_lh, t_lh = src.settings.get('layer_height'), T.get('layer_height')
    if src_lh is not None and t_lh is not None and not same(src_lh, t_lh, 'layer_height'):
        changed_lh = any(k == 'layer_height' for lab, _, _, rows in ch.sections if lab == 'Process' for k, _, _ in rows)
        if not changed_lh:                        # layer height came with the source's stock process: match it
            pp = pick_process(ps, printer, T.get('print_settings_id', ''), src_lh, src.settings.get('print_settings_id', ''))
            if pp:
                r = ps.resolve('process', pp)
                for k, v in r.items():
                    if k not in P.META and k in T and k not in per:
                        T[k] = _as_shape(v, T[k])
                log.notes.append(f'Process: {T.get("print_settings_id")} -> {pp}, to keep the source\'s '
                                 f'{show(src_lh)} mm layer height.')
                T['print_settings_id'] = pp
            else:
                log.notes.append(f'No stock {target} process for {printer} has the source\'s {show(src_lh)} mm layer '
                                 f'height; keeping {T.get("print_settings_id")} ({show(t_lh)} mm).')
    proc_sys = None
    try:
        proc_sys = ps.resolve('process', T.get('print_settings_id', ''))
    except KeyError:
        pass
    mach_sys = None
    try:
        mach_sys = ps.resolve('machine', T.get('printer_settings_id', ''))
    except KeyError:
        pass
    for label, sysp in (('printer', mach_sys), ('process', proc_sys)):
        if not sysp:
            continue
        hidden = [k for k in sysp if k not in P.META and k in tpl.settings and k not in per and k not in fil_keys
                  and not same(tpl.settings[k], sysp[k], k)
                  and k not in (rec_t['machine'] if label == 'printer' else rec_t['process'])]
        if hidden and reset_template:
            for k in hidden:
                T[k] = _as_shape(sysp[k], T[k])
            log.notes.append(f'Reset template {label} values to stock: {", ".join(hidden)}.')
        elif hidden:
            log.notes.append(f'The template has {label} values that differ from stock without being marked as changed: '
                             + ', '.join(f'{k}={show(tpl.settings[k])} (stock {show(sysp[k])})' for k in hidden)
                             + '. They are kept; a site checking presets may see them. Re-save the template from a fresh '
                               'default, or pass --reset-template.')
    carried_keys = set()
    for label, name, base, rows in ch.sections:
        if label == 'Process':
            for k, mine, default in rows:
                if k not in T:
                    log.not_carried.append((k, show(mine), f'{sl.label} has no such setting'))
                elif k in per or (mach_sys and k in mach_sys and not (proc_sys and k in proc_sys)):
                    log.not_carried.append((k, show(mine), 'belongs to the printer or filament there'))
                else:
                    before = T[k]
                    T[k] = _as_shape(src.settings[k], T[k])
                    log.carried.append((k, show(before), show(T[k])))
                    carried_keys.add(k)
            # settings that only make sense together: carry the partner too when the slicers' defaults differ
            for k in sorted(carried_keys):
                for dep in DEPENDS.get(k, ()):
                    if dep in T and dep in src.settings and dep not in carried_keys \
                            and not same(T[dep], src.settings[dep], dep):
                        before = T[dep]
                        T[dep] = _as_shape(src.settings[dep], T[dep])
                        log.carried.append((dep, show(before), show(T[dep]) + f'  (goes with {k})'))
        elif label.startswith('Filament'):
            for k, mine, default in rows:
                log.not_carried.append((f'{label}: {k}', show(mine), 'replaced by the stock filament preset'))
        else:
            for k, mine, default in rows:
                log.not_carried.append((f'Printer: {k}', show(mine) if 'gcode' not in k else 'custom G-code',
                                        'printer settings stay stock'))

    # ---- 3. the slicer's own record of what differs from stock ----
    dst = []
    if proc_sys:
        dst.append(';'.join(sorted(k for k in proc_sys if k not in P.META and k in T and k not in per
                                   and not same(T[k], proc_sys[k], k))))
    else:
        dst.append(';'.join(sorted(k for k, _, _ in log.carried)))
    dst += [''] * n
    if mach_sys:
        dst.append(';'.join(sorted(k for k in mach_sys if k not in P.META and k in T and k not in per and k not in fil_keys
                                   and not same(T[k], mach_sys[k], k))))
    else:
        dst.append(rec_t['machine'] and ';'.join(rec_t['machine']) or '')
    T['different_settings_to_system'] = dst

    # ---- 4. model side: the source's model, plates and parts, stamped as the target slicer's file ----
    out = Project(src_path)
    out.settings = T
    out.files['Metadata/slice_info.config'] = tpl.files.get('Metadata/slice_info.config', b'')
    for name in [k for k in out.files if re.fullmatch(r'Metadata/plate_\d+\.json', k)]:
        del out.files[name]                                   # cached slice results of the source
    pe = M.plate_extruders(out.text('Metadata/model_settings.config'))
    painted = any(b'paint_color' in v for k, v in out.files.items() if k.startswith('3D/'))
    multi = set(pe) if painted else {i for i, s in pe.items() if len(s) > 1}
    main, warn, moved, pinfo = M.relayout_plates(out.files, src.settings, T, multi)
    if moved:
        log.notes.append(f'Moved {moved} object(s) onto the {target} plate grid (each plate centred on its bed).')
    log.notes += warn
    n_plates = max(pinfo) if pinfo else 1
    n_plates = max(n_plates, len(re.findall(r'<plate>', out.text('Metadata/model_settings.config'))))
    if 'wipe_tower_x' in T:
        xs, ys, tnotes = M.place_wipe_towers(T, src.settings, pinfo, n_plates, multi)
        T['wipe_tower_x'], T['wipe_tower_y'] = xs, ys
        log.notes += tnotes
    out.settings = T
    out.set_text('3D/3dmodel.model', M.set_application(main, tpl.application()))
    ms = out.text('Metadata/model_settings.config')
    ms, fixed = M.normalize_part_matrices(out.text('3D/3dmodel.model'), ms)
    if fixed:
        log.notes.append(f'Reset {len(fixed)} drifted part matrices.')
    ms = M.set_plate_filament_maps(ms, n)
    out.set_text('Metadata/model_settings.config', ms)
    for oid, oname, pid, k, v in M.object_settings(ms):
        where = f'object "{oname}"' + (f' part {pid}' if pid else '')
        if k not in T:
            log.notes.append(f'{where}: per-object setting {k}={v} is not a {sl.label} setting; it will be ignored.')
        elif k == 'brim_type' and v == 'brim_ears' and target == 'bambu':
            log.notes.append(f'{where}: brim ears are painted by hand in Bambu Studio, so none print until you paint them.')
    out.save(out_path)
    return out_path, log, chosen
