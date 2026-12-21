"""sps - slicer-profile-sync command line.

  sps slicers                                   Orca-family slicers found on this computer
  sps calibrate <default.3mf> [--slicer ID]     register a default project as that slicer's baseline
  sps calibrations                              list registered baselines
  sps report <project.3mf>... [--out FILE.md]   what each project changed from its slicer's defaults
  sps convert <source.3mf> --to ID [--template T.3mf] [--filament NAME ...] [-o OUT.3mf] [--slice]
                                                rebuild a project for another slicer on its stock presets
  sps slice <project.3mf> [--slicer ID]         slice every plate with the slicer's own CLI; time and grams
"""
import argparse, os, sys
from . import slicers, baseline, convert as C, slicecli
from .project import Project


def _table(rows, head):
    w = [max(len(str(r[i])) for r in rows + [head]) for i in range(len(head))]
    line = lambda r: '  '.join(str(c).ljust(w[i]) for i, c in enumerate(r))
    return '\n'.join([line(head), line(['-' * x for x in w])] + [line(r) for r in rows])


def cmd_slicers(a):
    found = slicers.discover()
    if not found:
        print('No Orca-family slicer settings folders found under %APPDATA%.')
    for sid, s in found.items():
        packed = ' (system profiles packed in .opc: calibrate it for full baselines)' if s.packed_profiles() else ''
        n = len(baseline.calibrations(sid))
        print(f'{sid:10} {s.label:16} exe: {s.exe or "not found"}{packed}; {n} calibration(s)')


def cmd_calibrate(a):
    sid, entry, dirty = baseline.calibrate(a.project, a.slicer)
    print(f'{sid}: baseline for printer "{entry["printer"]}", process "{entry["process"]}", '
          f'filament(s) {entry["filaments"]} saved.')
    if dirty:
        print(f'  Note: this file already has changed settings ({", ".join(dirty)}). A baseline should be an untouched '
              f'default; those values will count as defaults.')


def cmd_calibrations(a):
    for sid in slicers.discover():
        for e in baseline.calibrations(sid):
            print(f'{sid:10} {e["printer"]} | {e["process"]} | {", ".join(e["filaments"])}  ({e["added"]})')


def cmd_report(a):
    parts = ['# Settings changed from slicer defaults', '']
    for p in a.projects:
        md, ch = baseline.report_md(p, not a.no_calibration)
        parts.append(md)
        print(f'{os.path.basename(p)}: ' + ', '.join(f'{k} {v}' for k, v in ch.count().items()))
    text = '\n'.join(parts)
    if a.out:
        open(a.out, 'w', encoding='utf-8').write(text)
        print('report:', a.out)
    elif not a.quiet:
        print(text)


def _slice_table(projects):
    """projects: [(label, path, slicer id)] -> printable comparison table."""
    res, problems = [], []
    for label, path, sid in projects:
        s = slicers.get(sid)
        r, problem = slicecli.slice_all(s.exe, path)
        res.append((label, r))
        if problem:
            problems.append(f'{label}: {problem}')
    plates = sorted(set().union(*[set(r) for _, r in res], set(range(1, slicecli.plate_count(projects[0][1]) + 1))))
    rows = []
    for p in plates:
        row = [f'plate {p}']
        for _, r in res:
            st = r.get(p)
            row.append('not sliced' if not st else f'{slicecli.fmt_time(st["seconds"])} / ' + ' + '.join(f'{g:.1f}' for g in st['grams']) + ' g')
        rows.append(row)
    return _table(rows, ['', *[l for l, _ in res]]) + ''.join(f'\n! {p}' for p in problems)


def cmd_convert(a):
    out = a.out or os.path.splitext(a.source)[0] + f' {a.to}.3mf'
    if os.path.abspath(out) == os.path.abspath(a.source):
        raise SystemExit('Refusing to overwrite the source project.')
    if os.path.exists(out) and not a.force:
        raise SystemExit(f'{out} exists; pass --force to replace it.')
    path, log, chosen = C.convert(a.source, a.to, out, a.template, a.filament, reset_template=a.reset_template,
                                  allow_nozzle_change=a.allow_nozzle_change)
    print(f'Wrote {path}')
    for n in log.notes:
        print('  -', n)
    if log.carried:
        print('\nCarried from the source (your process changes):')
        print(_table([[k, b, c] for k, b, c in log.carried], ['setting', 'stock here', 'now']))
    if log.not_carried:
        print('\nNot carried:')
        print(_table([[k, v, why] for k, v, why in log.not_carried], ['setting', 'source value', 'why']))
    md, ch = baseline.report_md(path, use_calibration=False)
    print('\nCheck against stock presets: ' + ', '.join(f'{k} {v}' for k, v in ch.count().items()))
    if a.slice:
        src = Project(a.source)
        print('\n' + _slice_table([(f'source ({src.slicer_id})', a.source, src.slicer_id), (f'result ({a.to})', path, a.to)]))


def cmd_slice(a):
    sid = a.slicer or Project(a.project).slicer_id
    print(_slice_table([(sid, a.project, sid)]))


def main(argv=None):
    ap = argparse.ArgumentParser(prog='sps', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest='cmd', required=True)
    sp.add_parser('slicers').set_defaults(f=cmd_slicers)
    c = sp.add_parser('calibrate'); c.add_argument('project'); c.add_argument('--slicer'); c.set_defaults(f=cmd_calibrate)
    sp.add_parser('calibrations').set_defaults(f=cmd_calibrations)
    r = sp.add_parser('report'); r.add_argument('projects', nargs='+'); r.add_argument('--out')
    r.add_argument('--no-calibration', action='store_true'); r.add_argument('-q', '--quiet', action='store_true')
    r.set_defaults(f=cmd_report)
    v = sp.add_parser('convert'); v.add_argument('source'); v.add_argument('--to', required=True)
    v.add_argument('--template'); v.add_argument('--filament', action='append')
    v.add_argument('-o', '--out'); v.add_argument('--slice', action='store_true'); v.add_argument('--force', action='store_true')
    v.add_argument('--reset-template', action='store_true', help='reset template values that differ from stock unmarked')
    v.add_argument('--allow-nozzle-change', action='store_true', help='convert even if the template nozzle differs')
    v.set_defaults(f=cmd_convert)
    s = sp.add_parser('slice'); s.add_argument('project'); s.add_argument('--slicer'); s.set_defaults(f=cmd_slice)
    a = ap.parse_args(argv)
    a.f(a)


if __name__ == '__main__':
    main()
