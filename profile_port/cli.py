"""profile-port - print-profile-porter command line.

  profile-port slicers                                   Orca-family slicers found on this computer
  profile-port calibrate <default.3mf> [--slicer ID]     register a default project as that slicer's baseline
  profile-port calibrations                              list registered baselines
  profile-port report <project.3mf>... [--out FILE.md]   what each project changed from its slicer's defaults
  profile-port convert <source.3mf> --to ID [--template T.3mf] [--filament NAME ...] [-o OUT.3mf] [--slice] [--dry-run]
                                                         rebuild a project for another slicer on its stock presets
  profile-port slice <project.3mf> [--slicer ID]         slice every plate with the slicer's own CLI; time and grams
"""
import argparse, os
from . import __version__, slicers, baseline, convert as C, slicecli
from .project import Project, same_file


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
    if not entry.get('has_objects'):
        print('  Note: it has no object on its plate. That is fine as a template, but `profile-port slice` can\'t slice it; '
              'add any object if you want to check the slicer runs.')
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
        if a.out.lower().endswith('.3mf') or any(same_file(a.out, p) for p in a.projects):
            raise SystemExit(f'Refusing to write the report over {a.out}; give a .md file name.')
        with open(a.out, 'w', encoding='utf-8') as f:
            f.write(text)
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
    for name, p in (('source', a.source), ('template', a.template)):
        if p and same_file(out, p):
            raise SystemExit(f'Refusing to overwrite the {name} project {p}; choose another -o.')
    if not a.dry_run and os.path.exists(out) and not a.force:
        raise SystemExit(f'{out} exists; pass --force to replace it.')
    path, log, chosen, result = C.convert(a.source, a.to, None if a.dry_run else out, a.template, a.filament,
                                          reset_template=a.reset_template, allow_nozzle_change=a.allow_nozzle_change)
    print(f'Dry run: nothing written (would write {out}).' if a.dry_run else f'Wrote {path}')
    for n in log.notes:
        print('  -', n)
    if log.carried:
        print('\nCarried from the source (your process changes):')
        print(_table([[k, b, c] for k, b, c in log.carried], ['setting', 'stock here', 'now']))
    if log.not_carried:
        print('\nNot carried:')
        print(_table([[k, v, why] for k, v, why in log.not_carried], ['setting', 'source value', 'why']))
    if a.dry_run:
        return
    md, ch = baseline.report_md(path, use_calibration=False)
    print('\nCheck against stock presets: ' + ', '.join(f'{k} {v}' for k, v in ch.count().items()))
    if a.slice:
        src = Project(a.source)
        print('\n' + _slice_table([(f'source ({src.slicer_id})', a.source, src.slicer_id), (f'result ({a.to})', path, a.to)]))


def cmd_slice(a):
    sid = a.slicer or Project(a.project).slicer_id
    print(_slice_table([(sid, a.project, sid)]))


def main(argv=None):
    ap = argparse.ArgumentParser(prog='profile-port', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--version', action='version', version=f'profile-port {__version__}')
    sp = ap.add_subparsers(dest='cmd', required=True)

    sp.add_parser('slicers', help='list Orca-family slicers on this computer').set_defaults(f=cmd_slicers)

    c = sp.add_parser('calibrate', help="register a default project as a slicer's baseline")
    c.add_argument('project', help='a fresh default project saved from the slicer')
    c.add_argument('--slicer', help='slicer id, if it is detected wrongly')
    c.set_defaults(f=cmd_calibrate)

    sp.add_parser('calibrations', help='list registered baselines').set_defaults(f=cmd_calibrations)

    r = sp.add_parser('report', help="what projects changed from their slicer's defaults")
    r.add_argument('projects', nargs='+')
    r.add_argument('--out', help='write the report to this .md file')
    r.add_argument('--no-calibration', action='store_true', help='compare with system presets only')
    r.add_argument('-q', '--quiet', action='store_true', help='print only the counts')
    r.set_defaults(f=cmd_report)

    v = sp.add_parser('convert', help='rebuild a project for another slicer on its stock presets')
    v.add_argument('source')
    v.add_argument('--to', required=True, help='target slicer id (see `profile-port slicers`)')
    v.add_argument('--template', help='use this target project as the template instead of a calibration')
    v.add_argument('--filament', action='append', help='stock filament preset for the next slot (repeatable)')
    v.add_argument('-o', '--out', help='output file (default: "<source> <slicer>.3mf")')
    v.add_argument('--slice', action='store_true', help='slice source and result and compare')
    v.add_argument('--force', action='store_true', help='replace the output file if it exists')
    v.add_argument('--dry-run', action='store_true', help='show what would change without writing anything')
    v.add_argument('--reset-template', action='store_true', help='reset template values that differ from stock unmarked')
    v.add_argument('--allow-nozzle-change', action='store_true', help='convert even if the template nozzle differs')
    v.set_defaults(f=cmd_convert)

    s = sp.add_parser('slice', help="slice every plate with the slicer's own CLI")
    s.add_argument('project')
    s.add_argument('--slicer', help='slicer id (default: the one that wrote the project)')
    s.set_defaults(f=cmd_slice)

    a = ap.parse_args(argv)
    a.f(a)


if __name__ == '__main__':
    main()
