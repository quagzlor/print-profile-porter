"""Edits to the model side of a project (Metadata/model_settings.config, 3D/3dmodel.model)."""
import math, re, xml.etree.ElementTree as ET

NS = '{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}'
PART_META_SKIP = {'name', 'matrix', 'extruder', 'source_file', 'source_object_id', 'source_volume_id',
                  'source_offset_x', 'source_offset_y', 'source_offset_z', 'source_in_inches', 'source_in_meters',
                  'face_count', 'is_modifier'}


def _fmt(v):
    if abs(v) < 1e-12:
        return '0'
    r = repr(float(v))
    return r[:-2] if r.endswith('.0') else r


def normalize_part_matrices(model_xml, settings_xml):
    """Set each part's 'matrix' copy in model_settings.config to the component transform it really has in
    3dmodel.model. Orca and Bambu let that copy drift by a multiple on every save; the slicers read the
    component transform, so this is tidying, and it stops the drift being carried on. Returns (xml, changes)."""
    root = ET.fromstring(model_xml.encode('utf-8'))
    comp = {}
    for o in root.iter(NS + 'object'):
        for c in o.iter(NS + 'component'):
            a = [float(x) for x in c.get('transform', '1 0 0 0 1 0 0 0 1 0 0 0').split()]
            comp[(o.get('id'), c.get('objectid'))] = [a[0], a[3], a[6], a[9], a[1], a[4], a[7], a[10],
                                                     a[2], a[5], a[8], a[11], 0, 0, 0, 1]
    changes = []

    def fix_obj(om):
        oid = om.group(1)

        def fix_part(pm):
            key = (oid, pm.group(1))
            old = re.search(r'<metadata key="matrix" value="([^"]*)"/>', pm.group(0))
            if key not in comp or not old:
                return pm.group(0)
            want = comp[key]
            if [round(float(x), 5) for x in old.group(1).split()] == [round(v, 5) for v in want]:
                return pm.group(0)
            changes.append(f'object {oid} part {pm.group(1)}')
            return pm.group(0).replace(old.group(0), f'<metadata key="matrix" value="{" ".join(_fmt(v) for v in want)}"/>')
        return re.sub(r'<part id="(\d+)".*?</part>', fix_part, om.group(0), flags=re.S)
    out = re.sub(r'<object id="(\d+)"[^>]*>.*?</object>', fix_obj, settings_xml, flags=re.S)
    return out, changes


def set_plate_filament_maps(settings_xml, n):
    want = ' '.join(['1'] * n)
    vols = ' '.join(['0'] * n)
    s = re.sub(r'<metadata key="filament_maps" value="[^"]*"/>', f'<metadata key="filament_maps" value="{want}"/>', settings_xml)
    return re.sub(r'<metadata key="filament_volume_maps" value="[^"]*"/>', f'<metadata key="filament_volume_maps" value="{vols}"/>', s)


def object_settings(settings_xml):
    """[(object id, object name, part id or None, key, value)] for the per-object and per-part settings."""
    out = []
    for om in re.finditer(r'<object id="(\d+)"[^>]*>(.*?)</object>', settings_xml, re.S):
        oid, body = om.group(1), om.group(2)
        head = body.split('<part', 1)[0]
        name = re.search(r'<metadata key="name" value="([^"]*)"', head)
        name = name.group(1) if name else '?'
        for k, v in re.findall(r'<metadata key="([^"]+)" value="([^"]*)"/>', head):
            if k not in PART_META_SKIP:
                out.append((oid, name, None, k, v))
        for pm in re.finditer(r'<part id="(\d+)"[^>]*>(.*?)</part>', body, re.S):
            for k, v in re.findall(r'<metadata key="([^"]+)" value="([^"]*)"/>', pm.group(2)):
                if k not in PART_META_SKIP:
                    out.append((oid, name, pm.group(1), k, v))
    return out


def plates(settings_xml):
    """[(plate number, [object ids on it])] from model_settings.config. Plates without a number are skipped."""
    out = []
    for pl in re.findall(r'<plate>(.*?)</plate>', settings_xml, re.S):
        m = re.search(r'key="plater_id" value="(\d+)"', pl)
        if m:
            out.append((int(m.group(1)), re.findall(r'key="object_id" value="(\d+)"', pl)))
    return out


def _mat(t):
    a = [float(x) for x in (t or '1 0 0 0 1 0 0 0 1 0 0 0').split()]
    return a


def _apply(a, p):
    x, y, z = p
    return (a[0] * x + a[3] * y + a[6] * z + a[9], a[1] * x + a[4] * y + a[7] * z + a[10], a[2] * x + a[5] * y + a[8] * z + a[11])


def _compose(outer, inner):
    """3MF row-vector transforms: apply inner, then outer."""
    o = lambda r, c: outer[r * 3 + c] if r < 3 else outer[9 + c]
    i = lambda r, c: inner[r * 3 + c] if r < 3 else inner[9 + c]
    out = []
    for r in range(4):
        for c in range(3):
            v = sum((i(r, k) if r < 3 else i(3, k)) * o(k, c) for k in range(3))
            if r == 3:
                v += o(3, c)
            out.append(v)
    return out


def item_footprints(files):
    """{build item object id: (minx, miny, maxx, maxy)} in bed coordinates, from the mesh vertices."""
    VERT = re.compile(rb'<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"')
    hull = {}                                            # (path, object id) -> sampled vertices

    def verts(path, oid):
        key = (path, oid)
        if key not in hull:
            data = files.get(path.lstrip('/'), b'')
            m = re.search(rb'<object id="' + oid.encode() + rb'"[^>]*>(.*?)</object>', data, re.S)
            pts = [(float(a), float(b), float(c)) for a, b, c in VERT.findall(m.group(1))] if m else []
            hull[key] = pts
        return hull[key]
    main = files['3D/3dmodel.model'].decode('utf-8', 'replace')
    objs = {o.group(1): o.group(2) for o in re.finditer(r'<object id="(\d+)"[^>]*>(.*?)</object>', main, re.S)}
    out = {}
    for oid, t in re.findall(r'<item objectid="(\d+)"[^>]*?transform="([^"]*)"', main):
        it = _mat(t)
        xs, ys = [], []
        comps = list(re.finditer(r'<component ([^>]*)/>', objs.get(oid, '')))
        # Orca/Bambu store each part as a component pointing at a mesh in 3D/Objects/; other tools put the mesh
        # in the object itself.
        parts = [(dict(re.findall(r'([\w:]+)="([^"]*)"', c.group(1)))) for c in comps] or \
                [{'objectid': oid, 'p:path': '/3D/3dmodel.model'}]
        for attrs in parts:
            path = attrs.get('p:path', '/3D/3dmodel.model')
            m = _compose(it, _mat(attrs.get('transform')))
            for p in verts(path, attrs['objectid']):
                x, y, _ = _apply(m, p)
                xs.append(x); ys.append(y)
        if xs:
            out[oid] = (min(xs), min(ys), max(xs), max(ys))
    return out


def _bed(settings):
    pts = [tuple(float(v) for v in p.split('x')) for p in settings.get('printable_area') or ['0x0', '256x0', '256x256', '0x256']]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    excl = [tuple(float(v) for v in p.split('x')) for p in settings.get('bed_exclude_area') or [] if 'x' in p]
    ex = None
    if len(excl) >= 3:
        ex = (min(p[0] for p in excl), min(p[1] for p in excl), max(p[0] for p in excl), max(p[1] for p in excl))
        if ex[2] - ex[0] <= 0 or ex[3] - ex[1] <= 0:
            ex = None
    return (min(xs), min(ys), max(xs), max(ys)), ex


TOWER_DEPTH = 25.0       # a prime tower's depth is only known after slicing; a typical two-colour one


def tower_rect(settings, x, y):
    w = _first(settings.get('prime_tower_width'), 35)
    brim = _first(settings.get('prime_tower_brim_width'), 3)
    return (x - brim, y - brim, x + w + brim, y + TOWER_DEPTH + brim)


def relayout_plates(files, src_settings, dst_settings, multi=None):
    """Move each plate's objects from the source bed's plate grid to the target's, centring each plate's group of
    objects (with its prime tower, on plates that use several filaments) on the target bed and keeping their
    arrangement. Returns (new 3dmodel xml, warnings, objects moved, per-plate info)."""
    swx, swy = _list(src_settings.get('wipe_tower_x')), _list(src_settings.get('wipe_tower_y'))
    PLATE_GAP = 1.2                                      # plates sit 1/5 of a bed apart
    (s_bed, _), (d_bed, d_ex) = _bed(src_settings), _bed(dst_settings)
    sw, sh = s_bed[2] - s_bed[0], s_bed[3] - s_bed[1]
    dw, dh = d_bed[2] - d_bed[0], d_bed[3] - d_bed[1]
    ms = files.get('Metadata/model_settings.config', b'').decode('utf-8', 'replace')
    plate_list = plates(ms)
    n = max([i for i, _ in plate_list] or [1])
    cols = max(1, math.ceil(math.sqrt(n)))
    foot = item_footprints(files)
    main = files['3D/3dmodel.model'].decode('utf-8')
    shift, warn, info = {}, [], {}
    for idx, oids in plate_list:
        col, row = (idx - 1) % cols, (idx - 1) // cols
        boxes = [foot[o] for o in oids if o in foot]
        if not boxes:
            continue
        gx0, gy0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
        gx1, gy1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
        tx0, ty0 = col * dw * PLATE_GAP + d_bed[0], -row * dh * PLATE_GAP + d_bed[1]
        sx0, sy0 = col * sw * PLATE_GAP + s_bed[0], -row * sh * PLATE_GAP + s_bed[1]
        if multi and idx in multi and len(swx) >= idx and len(swy) >= idx:
            r = tower_rect(src_settings, float(swx[idx - 1]) + sx0, float(swy[idx - 1]) + sy0)
            gx0, gy0, gx1, gy1 = min(gx0, r[0]), min(gy0, r[1]), max(gx1, r[2]), max(gy1, r[3])
        keep = (abs(sw - dw) < 1e-6 and abs(sh - dh) < 1e-6 and not d_ex
                and gx0 >= sx0 and gy0 >= sy0 and gx1 <= sx0 + sw and gy1 <= sy0 + sh)
        dx = 0.0 if keep else tx0 + (dw - (gx1 - gx0)) / 2 - gx0
        dy = 0.0 if keep else ty0 + (dh - (gy1 - gy0)) / 2 - gy0
        # plate-local: offset that maps a source plate-local point (the wipe tower) to the target plate
        info[idx] = {'off': (sx0 + dx - tx0, sy0 + dy - ty0),
                     'boxes': [(b[0] + dx - tx0, b[1] + dy - ty0, b[2] + dx - tx0, b[3] + dy - ty0) for b in boxes]}
        if keep:
            continue
        if gx1 - gx0 > dw or gy1 - gy0 > dh:
            warn.append(f'plate {idx}: its objects span {gx1 - gx0:.0f} x {gy1 - gy0:.0f} mm, more than the '
                        f'{dw:.0f} x {dh:.0f} mm bed; arrange it in the slicer.')
        elif d_ex:
            ex = (d_ex[0] + tx0 - d_bed[0], d_ex[1] + ty0 - d_bed[1], d_ex[2] + tx0 - d_bed[0], d_ex[3] + ty0 - d_bed[1])
            for o in oids:
                b = foot.get(o)
                if b and b[0] + dx < ex[2] and b[2] + dx > ex[0] and b[1] + dy < ex[3] and b[3] + dy > ex[1]:
                    warn.append(f'plate {idx}: object {o} overlaps the excluded bed area; move it in the slicer.')
        for o in oids:
            shift[o] = (dx, dy)

    def fix(m):
        o = m.group(1)
        if o not in shift:
            return m.group(0)
        a = _mat(m.group(2))
        a[9] += shift[o][0]; a[10] += shift[o][1]
        return m.group(0).replace(m.group(2), ' '.join(_fmt(v) for v in a))
    main = re.sub(r'<item objectid="(\d+)"[^>]*?transform="([^"]*)"', fix, main)
    return main, warn, len(shift), info


def place_wipe_towers(settings, src_settings, info, n_plates, multi=None):
    """Per-plate prime tower positions for the target (wipe_tower_x / wipe_tower_y, plate-local). Each source
    tower moves with its plate's objects; if it then overlaps an object or leaves the bed, the nearest clear spot
    is used. Returns notes."""
    (bed, ex) = _bed(settings)
    bw, bh = bed[2] - bed[0], bed[3] - bed[1]
    w = float(_first(settings.get('prime_tower_width'), 35))
    brim = float(_first(settings.get('prime_tower_brim_width'), 3))
    margin = 3.0
    sx = _list(src_settings.get('wipe_tower_x'))
    sy = _list(src_settings.get('wipe_tower_y'))
    tx, ty = _list(settings.get('wipe_tower_x')), _list(settings.get('wipe_tower_y'))
    dx_, dy_ = w + brim, TOWER_DEPTH + brim             # extent beyond (x, y)
    dflt = (float(tx[0]) if tx else bw - dx_ - 20, float(ty[0]) if ty else bh - dy_ - 20)
    xs, ys, notes = [], [], []

    def clear(x, y, boxes):
        if x - brim < 0 or y - brim < 0 or x + dx_ > bw or y + dy_ > bh:
            return False
        r = (x - brim - margin, y - brim - margin, x + dx_ + margin, y + dy_ + margin)
        if ex and r[0] < ex[2] - bed[0] and r[2] > ex[0] - bed[0] and r[1] < ex[3] - bed[1] and r[3] > ex[1] - bed[1]:
            return False
        return not any(r[0] < b[2] and r[2] > b[0] and r[1] < b[3] and r[3] > b[1] for b in boxes)

    for i in range(1, n_plates + 1):
        pi = info.get(i, {'off': (0, 0), 'boxes': []})
        if len(sx) >= i and len(sy) >= i:
            x, y = float(sx[i - 1]) + pi['off'][0], float(sy[i - 1]) + pi['off'][1]
        else:
            x, y = dflt
        if multi is not None and i not in multi:          # single-filament plate: no tower; just keep it on the bed
            x = min(max(x, brim), bw - dx_); y = min(max(y, brim), bh - dy_)
        elif not clear(x, y, pi['boxes']):
            cands = [(cx, cy) for cx in range(int(brim) + 1, int(bw - dx_), 5) for cy in range(int(brim) + 1, int(bh - dy_), 5)
                     if clear(cx, cy, pi['boxes'])]
            if cands:
                nx, ny = min(cands, key=lambda c: (c[0] - x) ** 2 + (c[1] - y) ** 2)
                notes.append(f'plate {i}: prime tower moved to ({nx}, {ny}) to clear the models.')
                x, y = float(nx), float(ny)
            else:
                notes.append(f'plate {i}: no clear spot for the prime tower; place it in the slicer if this plate '
                             f'uses more than one filament.')
        xs.append(_fmt(round(x, 3))); ys.append(_fmt(round(y, 3)))
    return xs, ys, notes


def plate_extruders(settings_xml):
    """{plate number: set of filament numbers its objects and parts use}."""
    obj = {}
    for om in re.finditer(r'<object id="(\d+)"[^>]*>(.*?)</object>', settings_xml, re.S):
        obj[om.group(1)] = set(re.findall(r'<metadata key="extruder" value="(\d+)"/>', om.group(2))) or {'1'}
    return {idx: set().union(set(), *[obj.get(o, {'1'}) for o in oids]) for idx, oids in plates(settings_xml)}


def _list(v):
    return v if isinstance(v, list) else ([] if v is None else [v])


def _first(v, default):
    v = _list(v)
    try:
        return float(v[0])
    except (IndexError, TypeError, ValueError):
        return default


def set_application(model_xml, app):
    return re.sub(r'(<metadata name="Application">)[^<]*(</metadata>)', lambda m: m.group(1) + app + m.group(2), model_xml, count=1)
