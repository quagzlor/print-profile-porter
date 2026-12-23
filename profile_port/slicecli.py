"""Slice every plate of a project with a slicer's own command line and read time and filament from the G-code.

The slicer is run on a copy of the project in a temporary folder (the original is never touched), as a plain
argument list with no shell, with a time limit.
"""
import os, re, glob, json, subprocess, tempfile, shutil

TIMEOUT = 60 * 60       # seconds for one project; a big multi-plate file takes a few minutes

PAT = re.compile(r'^;\s*(estimated printing time \(normal mode\)|total estimated time|model printing time|'
                 r'filament used \[g\]|total filament weight \[g\]|total filament used \[g\]|max_z_height)\s*[:=]\s*(.*)$', re.I)


def _secs(t):
    t = t.split(';')[0]
    return sum(int(n) * {'d': 86400, 'h': 3600, 'm': 60, 's': 1}[u] for n, u in re.findall(r'(\d+)\s*([dhms])', t))


def fmt_time(s):
    h, m = divmod(round(s / 60), 60)
    return f'{h}h{m:02d}m'


def _read_text(path):
    with open(path, encoding='utf-8', errors='replace') as f:
        return f.read().strip()


def _tower(lines):
    """(left, front, right, back) of everything the prime tower prints, or None."""
    on, box, x, y = False, None, None, None
    for ln in lines:
        if ln.startswith(';'):
            m = re.match(r';\s*(?:TYPE|FEATURE):\s*(.*)', ln)
            if m:
                on, x, y = 'prime tower' in m.group(1).lower(), None, None       # skipping the rest keeps this quick
        elif on and ln.startswith(('G0 ', 'G1 ', 'G2 ', 'G3 ')):
            a = dict(re.findall(r'([XYE])(-?\d*\.?\d+)', ln.split(';')[0]))
            old, x, y = (x, y), float(a['X']) if 'X' in a else x, float(a['Y']) if 'Y' in a else y
            if float(a.get('E', 0)) > 0 and ('X' in a or 'Y' in a):
                for px, py in (old, (x, y)):
                    if px is not None and py is not None:
                        box = (min(box[0], px), min(box[1], py), max(box[2], px), max(box[3], py)) if box else (px, py, px, py)
    return box


def stats(gcode):
    lines = _read_text(gcode).splitlines()
    hits = {}
    for ln in lines[:500] + lines[-2000:]:
        m = PAT.match(ln)
        if m:
            hits.setdefault(m.group(1).lower(), m.group(2).strip())
    # Bambu: "; model printing time: 4h 8m 9s; total estimated time: 4h 14m 25s"
    t = hits.get('estimated printing time (normal mode)')
    if not t and 'model printing time' in hits:
        mt = re.search(r'total estimated time:\s*(.*)', hits['model printing time'])
        t = mt.group(1) if mt else hits['model printing time']
    grams = hits.get('total filament weight [g]') or hits.get('filament used [g]') or '0'
    per = [float(x) for x in re.split(r'[,\s]+', grams.strip()) if x]
    return {'seconds': _secs(t or ''), 'grams': per, 'max_z': float(hits.get('max_z_height', 0) or 0),
            'tower': _tower(lines)}


def plate_count(project):
    from .project import read_zip
    _, files = read_zip(project)
    return files.get('Metadata/model_settings.config', b'').decode('utf-8', 'replace').count('<plate>') or 1


def slice_all(exe, project, keep_dir=None, timeout=TIMEOUT):
    """({plate number: stats}, problem text or None) for every plate, using the slicer's CLI (--slice 0).
    A slicer stops at the first plate that fails, so later plates are missing from the result."""
    if not exe or not os.path.isfile(exe):
        raise SystemExit(f'Slicer program not found: {exe}')
    work = keep_dir or tempfile.mkdtemp(prefix='profile_port_')
    os.makedirs(work, exist_ok=True)
    src = os.path.join(work, 'in.3mf')
    shutil.copyfile(project, src)
    try:
        r = subprocess.run([exe, '--slice', '0', '--outputdir', work, src], capture_output=True, text=True,
                           encoding='utf-8', errors='replace', cwd=work, timeout=timeout)
        rc = r.returncode if r.returncode < 2 ** 31 else r.returncode - 2 ** 32   # Windows reports it unsigned
    except subprocess.TimeoutExpired:
        rc = f'timeout after {timeout} s'
    msgs = [_read_text(p) for p in glob.glob(os.path.join(work, '*.log'))]
    rj = os.path.join(work, 'result.json')
    if os.path.isfile(rj):
        try:
            j = json.loads(_read_text(rj))
            if j.get('error_string'):
                msgs.append(f'plate {j.get("plate_index", "?")}: {j["error_string"].strip()}')
        except ValueError:
            pass
    out = {}
    for g in glob.glob(os.path.join(work, 'plate_*.gcode')):
        out[int(re.findall(r'\d+', os.path.basename(g))[0])] = stats(g)
    if not keep_dir:
        shutil.rmtree(work, ignore_errors=True)
    problem = None
    if rc != 0 or not out:
        problem = f'{os.path.basename(exe)} exit {rc}' + (': ' + ' '.join(m for m in msgs if m) if any(msgs) else '')
    if not out:
        raise SystemExit(f'{os.path.basename(exe)} produced no G-code. {problem}')
    return out, problem
