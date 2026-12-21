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
    main = files['3D/3dmodel.model'].decode('utf-8')
    objs = {o.group(1): o.group(2) for o in re.finditer(r'<object id="(\d+)"[^>]*>(.*?)</object>', main, re.S)}
    out = {}
    for oid, t in re.findall(r'<item objectid="(\d+)"[^>]*?transform="([^"]*)"', main):
        it = _mat(t)
        xs, ys = [], []
        for c in re.finditer(r'<component ([^>]*)/>', objs.get(oid, '')):
            attrs = dict(re.findall(r'([\w:]+)="([^"]*)"', c.group(1)))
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


def relayout_plates(files, src_settings, dst_settings):
    """Move each plate's objects from the source bed's plate grid to the target's, centring each plate's group of
    objects on the target bed and keeping their arrangement. Returns (new 3dmodel xml, warnings)."""
    PLATE_GAP = 1.2                                      # plates sit 1/5 of a bed apart
    (s_bed, _), (d_bed, d_ex) = _bed(src_settings), _bed(dst_settings)
    sw, sh = s_bed[2] - s_bed[0], s_bed[3] - s_bed[1]
    dw, dh = d_bed[2] - d_bed[0], d_bed[3] - d_bed[1]
    ms = files['Metadata/model_settings.config'].decode('utf-8')
    plates = []
    for pl in re.findall(r'<plate>(.*?)</plate>', ms, re.S):
        idx = int(re.search(r'key="plater_id" value="(\d+)"', pl).group(1))
        plates.append((idx, re.findall(r'key="object_id" value="(\d+)"', pl)))
    n = max([i for i, _ in plates] or [1])
    cols = max(1, math.ceil(math.sqrt(n)))
    foot = item_footprints(files)
    main = files['3D/3dmodel.model'].decode('utf-8')
    shift, warn = {}, []
    for idx, oids in plates:
        col, row = (idx - 1) % cols, (idx - 1) // cols
        boxes = [foot[o] for o in oids if o in foot]
        if not boxes:
            continue
        gx0, gy0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
        gx1, gy1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
        tx0, ty0 = col * dw * PLATE_GAP + d_bed[0], -row * dh * PLATE_GAP + d_bed[1]
        if same_layout := (abs(sw - dw) < 1e-6 and abs(sh - dh) < 1e-6):
            # same bed size: keep positions unless something is off the target bed
            sx0, sy0 = col * sw * PLATE_GAP + s_bed[0], -row * sh * PLATE_GAP + s_bed[1]
            if gx0 >= sx0 and gy0 >= sy0 and gx1 <= sx0 + sw and gy1 <= sy0 + sh and not d_ex:
                continue
        dx = tx0 + (dw - (gx1 - gx0)) / 2 - gx0
        dy = ty0 + (dh - (gy1 - gy0)) / 2 - gy0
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
    return main, warn, len(shift)


def set_application(model_xml, app):
    return re.sub(r'(<metadata name="Application">)[^<]*(</metadata>)', lambda m: m.group(1) + app + m.group(2), model_xml, count=1)
