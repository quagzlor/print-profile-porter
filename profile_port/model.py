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


def _hull(pts):
    """Convex hull of (x, y) points, counter-clockwise."""
    pts = sorted(set(pts))
    if len(pts) < 3:
        return pts

    def half(ps):
        h = []
        for p in ps:
            while len(h) > 1 and ((h[-1][0] - h[-2][0]) * (p[1] - h[-2][1])
                                  - (h[-1][1] - h[-2][1]) * (p[0] - h[-2][0])) <= 0:
                h.pop()
            h.append(p)
        return h[:-1]
    return half(pts) + half(pts[::-1])


def _hits(rect, hull):
    """True if an axis-aligned rectangle overlaps a counter-clockwise convex outline."""
    xs, ys = [p[0] for p in hull], [p[1] for p in hull]
    if rect[0] >= max(xs) or rect[2] <= min(xs) or rect[1] >= max(ys) or rect[3] <= min(ys):
        return False
    corners = [(x, y) for x in (rect[0], rect[2]) for y in (rect[1], rect[3])]
    for (ax, ay), (bx, by) in zip(hull, hull[1:] + hull[:1]):       # an edge with the whole rectangle outside it?
        if all((bx - ax) * (cy - ay) - (by - ay) * (cx - ax) <= 0 for cx, cy in corners):
            return False
    return True


def item_footprints(files):
    """{build item object id: (minx, miny, maxx, maxy)} in bed coordinates, from the mesh vertices."""
    return {o: box for o, (box, _) in item_shapes(files).items()}


def item_shapes(files):
    """{build item object id: (bounding box, convex outline)} in bed coordinates, from the mesh vertices."""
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
            low, high = {}, {}                           # only the extremes of each 0.1 mm strip can be on the hull
            for p in zip(xs, ys):
                b = round(p[0], 1)
                low[b] = min(low.get(b, p), p, key=lambda q: q[1])
                high[b] = max(high.get(b, p), p, key=lambda q: q[1])
            out[oid] = ((min(xs), min(ys), max(xs), max(ys)), _hull([*low.values(), *high.values()]))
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


# A prime tower's real size is only known after slicing. These come from towers measured in Orca, Bambu Studio and
# Elegoo Slicer G-code: the brim starts up to 7 mm before the set position, and the tower's area grows with the number of
# filament changes per layer (about 27 mm square for two filaments, 47 mm for four). Materials that need more purging
# make it deeper: 56 mm for PETG with PETG-CF. So towers get TOWER_ROOM in depth where the plate has it.
TOWER_LEAD = 7.0
TOWER_SIDE = 27.0
TOWER_ROOM = 60.0


def tower_reach(settings, filaments=2):
    """(before, right, up): how far a prime tower with its brim may extend from its set position."""
    w = _first(settings.get('prime_tower_width'), 35)
    brim = _first(settings.get('prime_tower_brim_width'), 3)
    side = TOWER_SIDE * math.sqrt(max(filaments - 1, 1))
    return max(TOWER_LEAD, brim), max(w + 6, side) + brim, side + brim


def _filaments(multi, plate):
    return multi[plate] if isinstance(multi, dict) and plate in multi else 2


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
    shapes = item_shapes(files)
    foot = {o: box for o, (box, _) in shapes.items()}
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
            before, right, up = tower_reach(src_settings, _filaments(multi, idx))
            wx, wy = float(swx[idx - 1]) + sx0, float(swy[idx - 1]) + sy0
            r = (wx - before, wy - before, wx + right, wy + up)
            # the estimate is generous: don't let it make a plate that fits look too big for the bed
            r = (max(r[0], sx0), max(r[1], sy0), min(r[2], sx0 + sw), min(r[3], sy0 + sh))
            gx0, gy0, gx1, gy1 = min(gx0, r[0]), min(gy0, r[1]), max(gx1, r[2]), max(gy1, r[3])
        keep = (abs(sw - dw) < 1e-6 and abs(sh - dh) < 1e-6 and not d_ex
                and gx0 >= sx0 and gy0 >= sy0 and gx1 <= sx0 + sw and gy1 <= sy0 + sh)
        dx = 0.0 if keep else tx0 + (dw - (gx1 - gx0)) / 2 - gx0
        dy = 0.0 if keep else ty0 + (dh - (gy1 - gy0)) / 2 - gy0
        # plate-local: offset that maps a source plate-local point (the wipe tower) to the target plate
        info[idx] = {'off': (sx0 + dx - tx0, sy0 + dy - ty0),
                     'boxes': [(b[0] + dx - tx0, b[1] + dy - ty0, b[2] + dx - tx0, b[3] + dy - ty0) for b in boxes],
                     'hulls': [[(x + dx - tx0, y + dy - ty0) for x, y in shapes[o][1]] for o in oids if o in foot]}
        if keep:
            continue
        if gx1 - gx0 > dw or gy1 - gy0 > dh:
            warn.append(f'plate {idx}: its objects span {gx1 - gx0:.0f} x {gy1 - gy0:.0f} mm, more than the '
                        f'{dw:.0f} x {dh:.0f} mm bed; arrange it in the slicer.')
        elif d_ex:
            ex = (d_ex[0] + tx0 - d_bed[0], d_ex[1] + ty0 - d_bed[1], d_ex[2] + tx0 - d_bed[0], d_ex[3] + ty0 - d_bed[1])
            for o in oids:
                if o in shapes and _hits(ex, [(x + dx, y + dy) for x, y in shapes[o][1]]):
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
    margin = 3.0
    sx = _list(src_settings.get('wipe_tower_x'))
    sy = _list(src_settings.get('wipe_tower_y'))
    tx, ty = _list(settings.get('wipe_tower_x')), _list(settings.get('wipe_tower_y'))
    before, dx_, dy_ = tower_reach(settings)
    dflt = (float(tx[0]) if tx else bw - dx_ - 20, float(ty[0]) if ty else bh - dy_ - 20)
    xs, ys, notes = [], [], []

    def clear(x, y, pi):
        if x - before < 0 or y - before < 0 or x + dx_ > bw or y + dy_ > bh:
            return False
        r = (x - before - margin, y - before - margin, x + dx_ + margin, y + dy_ + margin)
        if ex and r[0] < ex[2] - bed[0] and r[2] > ex[0] - bed[0] and r[1] < ex[3] - bed[1] and r[3] > ex[1] - bed[1]:
            return False
        hulls = pi.get('hulls') or [[(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])] for b in pi['boxes']]
        return not any(_hits(r, h) for h in hulls)

    for i in range(1, n_plates + 1):
        pi = info.get(i, {'off': (0, 0), 'boxes': []})
        before, dx_, least = tower_reach(settings, _filaments(multi, i))
        dy_ = least
        if len(sx) >= i and len(sy) >= i:
            x, y = float(sx[i - 1]) + pi['off'][0], float(sy[i - 1]) + pi['off'][1]
        else:
            x, y = dflt
        if multi is not None and i not in multi:          # single-filament plate: no tower; just keep it on the bed
            x = min(max(x, before), bw - dx_); y = min(max(y, before), bh - dy_)
        else:
            for dy_ in sorted({max(d, least) for d in (TOWER_ROOM, 50, 40, least)}, reverse=True):   # roomiest first
                if clear(x, y, pi):
                    break
                cands = [(cx, cy) for cx in range(math.ceil(before), int(bw - dx_) + 1, 3)
                         for cy in range(math.ceil(before), int(bh - dy_) + 1, 3) if clear(cx, cy, pi)]
                if cands:
                    nx, ny = min(cands, key=lambda c: (c[0] - x) ** 2 + (c[1] - y) ** 2)
                    notes.append(f'plate {i}: prime tower moved to ({nx}, {ny}) to clear the models.')
                    x, y = float(nx), float(ny)
                    break
            else:
                dy_ = TOWER_ROOM                          # nothing fits; the note below says so
                notes.append(f'plate {i}: no clear spot for the prime tower; place it in the slicer if this plate '
                             f'uses more than one filament.')
            if dy_ < TOWER_ROOM:
                notes.append(f'plate {i}: little room for the prime tower (about {dy_:.0f} mm deep); slice it and check '
                             f'that the tower stays on the bed and clear of the models.')
        xs.append(_fmt(round(x, 3))); ys.append(_fmt(round(y, 3)))
    return xs, ys, notes


def settle_towers(files, settings, boxes, refused=None, filaments=2):
    """Move prime towers that hit a model or leave the bed, now that their real size is known.
    boxes: {plate: (left, front, right, back) the tower printed, in G-code coordinates}. refused: a plate the slicer
    wouldn't slice because something is in the tower's way (often supports), so its size is estimated and it gets a
    roomier spot. Returns (settings to change, notes, plates changed)."""
    bed, ex = _bed(settings)
    bw, bh = bed[2] - bed[0], bed[3] - bed[1]
    ex = ex and (ex[0] - bed[0], ex[1] - bed[1], ex[2] - bed[0], ex[3] - bed[1])
    xs, ys = list(_list(settings.get('wipe_tower_x'))), list(_list(settings.get('wipe_tower_y')))
    plate_list = plates(files.get('Metadata/model_settings.config', b'').decode('utf-8', 'replace'))
    cols = max(1, math.ceil(math.sqrt(max([i for i, _ in plate_list] or [1]))))
    shapes, notes, moved = None, [], set()
    for idx, oids in plate_list:
        if not (boxes.get(idx) or idx == refused) or len(xs) < idx or len(ys) < idx:
            continue
        x, y = float(xs[idx - 1]), float(ys[idx - 1])
        if idx == refused:
            left = front = tower_reach(settings, filaments)[0]
            right, back = tower_reach(settings, filaments)[1:]
            b = (x - left + bed[0], y - front + bed[1], x + right + bed[0], y + back + bed[1])
        else:
            b = boxes[idx]
        left, front, right, back = x - (b[0] - bed[0]), y - (b[1] - bed[1]), b[2] - bed[0] - x, b[3] - bed[1] - y
        if not (-5 < left < 30 and -5 < front < 30 and right > 0 and back > 0):
            continue                                     # doesn't start near where it was set: not a reading to trust
        shapes = shapes or item_shapes(files)
        ox, oy = (idx - 1) % cols * bw * 1.2 + bed[0], -((idx - 1) // cols) * bh * 1.2 + bed[1]     # as relayout_plates
        hulls = [[(px - ox, py - oy) for px, py in shapes[o][1]] for o in oids if o in shapes]

        def clear(cx, cy, gap):
            r = (cx - left, cy - front, cx + right, cy + back)
            if r[0] < -0.05 or r[1] < -0.05 or r[2] > bw + 0.05 or r[3] > bh + 0.05:
                return False
            r = (r[0] - gap, r[1] - gap, r[2] + gap, r[3] + gap)
            if ex and r[0] < ex[2] and r[2] > ex[0] and r[1] < ex[3] and r[3] > ex[1]:
                return False
            return not any(_hits(r, h) for h in hulls)
        if idx != refused and clear(x, y, 0):
            continue
        near = 5 if idx == refused else 0                # no use trying the same spot again
        for gap in (10, 6) if idx == refused else (3, 1):
            spots = [(cx, cy) for cx in range(math.ceil(left), int(bw - right) + 1, 2)
                     for cy in range(math.ceil(front), int(bh - back) + 1, 2)
                     if clear(cx, cy, gap) and math.hypot(cx - x, cy - y) >= near]
            if spots:
                nx, ny = min(spots, key=lambda c: (c[0] - x) ** 2 + (c[1] - y) ** 2)
                xs[idx - 1], ys[idx - 1] = str(nx), str(ny)
                moved.add(idx)
                why = 'something was in the way of the prime tower' if idx == refused else \
                    'the sliced prime tower hit a model or the edge of the bed'
                notes.append(f'plate {idx}: {why}, so I moved it to ({nx}, {ny}).')
                break
        else:
            notes.append(f'WARNING: plate {idx}: the prime tower (about {b[2] - b[0]:.0f} x {b[3] - b[1]:.0f} mm) hits a model or '
                         f'the edge of the bed, and there\'s no room for it anywhere else. Rearrange this plate in the slicer.')
    return ({'wipe_tower_x': xs, 'wipe_tower_y': ys} if moved else {}), notes, moved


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


def set_application(model_xml, template_xml):
    """Stamp a model as written by the slicer that wrote template_xml: its Application line, and the OrcaSlicer
    version line if it has one. OrcaSlicer's command line refuses a file of its own without that line."""
    app = re.search(r'<metadata name="Application">[^<]*</metadata>', template_xml)
    if not app:
        return model_xml
    orca = re.search(r'<metadata name="OrcaSlicer">[^<]*</metadata>', template_xml)
    stamp = app.group(0) + ('\n ' + orca.group(0) if orca else '')
    model_xml = re.sub(r'\s*<metadata name="OrcaSlicer">[^<]*</metadata>', '', model_xml)
    return re.sub(r'<metadata name="Application">[^<]*</metadata>', lambda m: stamp, model_xml, count=1)
