"""Slice every plate of a project with a slicer's own command line and read time and filament from the G-code."""
import os, re, glob, subprocess, tempfile, shutil

PAT = re.compile(r'^;\s*(estimated printing time \(normal mode\)|total estimated time|model printing time|'
                 r'filament used \[g\]|total filament weight \[g\]|total filament used \[g\]|max_z_height)\s*[:=]\s*(.*)$', re.I)


def _secs(t):
    t = t.split(';')[0]
    return sum(int(n) * {'d': 86400, 'h': 3600, 'm': 60, 's': 1}[u] for n, u in re.findall(r'(\d+)\s*([dhms])', t))


def fmt_time(s):
    h, m = divmod(round(s / 60), 60)
    return f'{h}h{m:02d}m'


def stats(gcode):
    lines = open(gcode, encoding='utf-8', errors='replace').read().splitlines()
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
    return {'seconds': _secs(t or ''), 'grams': per, 'max_z': float(hits.get('max_z_height', 0) or 0)}


def slice_all(exe, project, keep_dir=None):
    """{plate number: stats} for every plate. Uses the slicer's CLI (--slice 0)."""
    if not exe or not os.path.isfile(exe):
        raise SystemExit(f'Slicer program not found: {exe}')
    work = keep_dir or tempfile.mkdtemp(prefix='sps_')
    os.makedirs(work, exist_ok=True)
    src = os.path.join(work, 'in.3mf')
    shutil.copyfile(project, src)
    r = subprocess.run([exe, '--slice', '0', '--outputdir', work, src], capture_output=True, text=True, cwd=work)
    msg = ' '.join(open(p, encoding='utf-8', errors='replace').read().strip()
                   for p in glob.glob(os.path.join(work, '*.log')))
    out = {}
    for g in sorted(glob.glob(os.path.join(work, 'plate_*.gcode')), key=lambda p: int(re.findall(r'\d+', os.path.basename(p))[0])):
        out[int(re.findall(r'\d+', os.path.basename(g))[0])] = stats(g)
    if not keep_dir:
        shutil.rmtree(work, ignore_errors=True)
    if not out:
        raise SystemExit(f'{os.path.basename(exe)} produced no G-code (exit {r.returncode}). {msg or r.stderr[-500:]}')
    return out
