"""profile-port - print-profile-porter command line.

  profile-port home [ID]                                 show or set your home slicer, the one you design in
  profile-port slicers                                   Orca-family slicers found on this computer
  profile-port calibrate <default.3mf> [--slicer ID]     register a default project as that slicer's baseline
  profile-port calibrations                              list registered baselines
  profile-port report <project.3mf>... [--out FILE.md]   what each project changed from its slicer's defaults
  profile-port convert <source.3mf> [--to ID] [--slice] [--dry-run]
                                                         rebuild a project for your other slicers (or just one) on
                                                         their stock presets; `convert -h` lists every option
  profile-port slice <project.3mf> [--slicer ID]         slice every plate with the slicer's own CLI; time and grams
"""
import argparse, os, sys
from . import __version__, slicers, baseline, convert as C, settings, slicecli
from .project import Project, same_file


def _table(rows, head):
    w = [max(len(str(r[i])) for r in rows + [head]) for i in range(len(head))]
    line = lambda r: '  '.join(str(c).ljust(w[i]) for i, c in enumerate(r))
    return '\n'.join([line(head), line(['-' * x for x in w])] + [line(r) for r in rows])


def _known():
    return sorted(set(slicers.KNOWN) | set(slicers.discover()))


def cmd_home(a):
    if a.slicer:
        known = _known()
        if a.slicer not in known:
            raise SystemExit(f'I don\'t know a slicer called "{a.slicer}". Use one of: {", ".join(known)}.')
        settings.set_home(a.slicer)
    home = settings.load().get('home')
    print(f'Home slicer: {home}' if home else 'No home slicer yet. Set it with: profile-port home orca')


def cmd_slicers(a):
    found = slicers.discover()
    if not found:
        print(f'No Orca-family slicers found. I looked in: {", ".join(slicers.CONFIG_DIRS)}')
    for sid, s in found.items():
        packed = ' (system profiles packed in .opc: calibrate it for full baselines)' if s.packed_profiles() else ''
        n = len(baseline.calibrations(sid))
        print(f'{sid:10} {s.label:16} exe: {s.exe or "not found"}{packed}; {n} calibration(s)')
    print(f'\nYour settings and calibrations are kept in {baseline.DATA}')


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


def _slice(sid, path, converted):
    """(results per plate, problem or None). In a converted file, a prime tower that hits something is moved, and the
    file is sliced again. Each plate gets one try per kind of problem, so this always ends."""
    exe = slicers.get(sid).exe
    if not converted:
        return slicecli.slice_all(exe, path)
    refused_before, moved_before = set(), set()
    while True:
        try:
            r, problem = slicecli.slice_all(exe, path)
        except SystemExit as e:                               # not even the first plate
            r, problem = {}, str(e)
        refused = None
        if problem and 'conflict' in problem.lower():         # the slicer stops at the first plate it won't slice
            refused = next((p for p in range(1, slicecli.plate_count(path) + 1) if p not in r), None)
        if refused in refused_before:
            refused = None
        moved, notes = C.check_towers(path, {p: s for p, s in r.items() if p not in moved_before}, refused)
        for n in notes:
            print(f'  - {sid}: {n}')
        if not moved:
            return r, problem
        print(f'  - {sid}: slicing it again to check.')
        refused_before.add(refused)
        moved_before |= moved - {refused}


def _slice_table(projects):
    """projects: [(label, path, slicer id)], the source first and then any converted from it -> (printable comparison
    table, True if every one sliced fully)."""
    res, problems = [], []
    for i, (label, path, sid) in enumerate(projects):
        try:
            r, problem = _slice(sid, path, converted=i > 0)
        except SystemExit as e:                               # keep the results of the others
            r, problem = {}, str(e)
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
    return _table(rows, ['', *[l for l, _ in res]]) + ''.join(f'\n! {p}' for p in problems), not problems


def _targets(a, src, cfg):
    """([slicer ids to convert to], [(slicer id, why it is skipped)])."""
    if a.to:
        return list(dict.fromkeys(a.to)), []
    home, sid = cfg.get('home'), src.slicer_id
    if not home:
        raise SystemExit('Set your home slicer first (profile-port home orca), or say which one you want with --to.')
    if sid != home:
        raise SystemExit(f'{os.path.basename(a.source)} was made in {sid}, not your home slicer ({home}). '
                         f'Say what to convert it to with --to.')
    found, nozzle = slicers.discover(), baseline.nozzle_of(src.settings)
    todo, skipped = [], []
    for t in dict.fromkeys(cfg.get('to') or found):
        if t == sid:
            continue
        cals = baseline.calibrations(t)
        if t not in found:
            skipped.append((t, 'not installed'))
        elif not cals:
            skipped.append((t, 'no calibration'))
        elif not a.allow_nozzle_change and nozzle and nozzle not in [c['nozzle'] for c in cals]:
            skipped.append((t, f'no calibration for a {nozzle} mm nozzle'))
        else:
            todo.append(t)
    return todo, skipped


def _convert_one(a, sid, out, matches):
    for name, p in (('source', a.source), ('template', a.template)):
        if p and same_file(out, p):
            raise SystemExit(f'Refusing to overwrite the {name} project {p}; choose another -o.')
    if not a.dry_run and os.path.exists(out) and not a.force:
        raise SystemExit(f'{out} already exists. Move or delete it first, or use --force to replace it.')
    path, log, chosen, result = C.convert(a.source, sid, None if a.dry_run else out, a.template, a.filament,
                                          reset_template=a.reset_template, allow_nozzle_change=a.allow_nozzle_change,
                                          matches=matches)
    print(f'Dry run: nothing written (would write {out}).' if a.dry_run else f'Wrote {path}')
    for n in log.notes:
        print('  -', n)
    if log.carried:
        print('\nCarried from the source (your process changes):')
        print(_table([[k, b, c] for k, b, c in log.carried], ['setting', 'stock here', 'now']))
    if log.not_carried:
        print('\nNot carried:')
        print(_table([[k, v, why] for k, v, why in log.not_carried], ['setting', 'source value', 'why']))
    if not a.dry_run:
        md, ch = baseline.report_md(path, use_calibration=False)
        print('\nCheck against stock presets: ' + ', '.join(f'{k} {v}' for k, v in ch.count().items()))


def cmd_convert(a):
    cfg = settings.load()
    for k in ('slice', 'reset_template', 'allow_nozzle_change'):          # what you type wins over settings.json
        if getattr(a, k) is None:
            setattr(a, k, cfg.get(k, False))
    for sid in cfg.get('filaments') or {}:
        if sid not in _known():
            raise SystemExit(f'{settings.path()}: "filaments" has a slicer called "{sid}", which I don\'t know. '
                             f'Use one of: {", ".join(_known())}.')
    if len(a.to or []) != 1:
        for option, value in (('-o', a.out), ('--template', a.template), ('--filament', a.filament)):
            if value:
                raise SystemExit(f'{option} only works for one slicer at a time; say which one with --to.')
    src = Project(a.source)
    todo, skipped = _targets(a, src, cfg)
    folder = cfg.get('out_dir') or os.path.dirname(a.source)
    name = os.path.splitext(os.path.basename(a.source))[0]
    if cfg.get('out_dir') and not a.out and not a.dry_run:
        os.makedirs(folder, exist_ok=True)
    made, failed, sliced = [], [], True
    for sid in todo:
        out = a.out or os.path.join(folder, f'{name} {sid}.3mf')
        if len(todo) > 1:
            print(f'\n===== {sid} =====')
        try:
            _convert_one(a, sid, out, (cfg.get('filaments') or {}).get(sid))
            made.append((sid, out))
        except (SystemExit, Exception) as e:                               # one slicer's problem shouldn't stop the rest
            if len(todo) == 1:
                raise
            print(f'{sid} failed: {e if isinstance(e, SystemExit) else f"{type(e).__name__}: {e}"}')
            failed.append(sid)
    if a.slice and made and not a.dry_run:
        table, sliced = _slice_table([(f'source ({src.slicer_id})', a.source, src.slicer_id)]
                                     + [(f'result ({sid})', out, sid) for sid, out in made])
        print('\n' + table)
    if skipped:
        print()
    for sid, why in skipped:
        print(f'Skipped {sid}: {why}.')
    if failed:
        print(f'Failed: {", ".join(failed)}. See above for why.')
    if not todo:
        print('Nothing to convert to. Calibrate another slicer first, or pick one with --to.')
    return 1 if failed or not made or not sliced else 0


def cmd_slice(a):
    sid = a.slicer or Project(a.project).slicer_id
    table, ok = _slice_table([(sid, a.project, sid)])
    print(table)
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(prog='profile-port', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--version', action='version', version=f'profile-port {__version__}')
    sp = ap.add_subparsers(dest='cmd', required=True)

    h = sp.add_parser('home', help='show or set your home slicer')
    h.add_argument('slicer', nargs='?', help='slicer id, such as orca (see `profile-port slicers`)')
    h.set_defaults(f=cmd_home)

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
    v.add_argument('--to', action='append', metavar='ID',
                   help='convert to this slicer only (repeatable; default: every other slicer with a calibration)')
    v.add_argument('--template', help='use this target project as the template instead of a calibration')
    v.add_argument('--filament', action='append', help='stock filament preset for the next slot (repeatable)')
    v.add_argument('-o', '--out', help='output file (default: "<source> <slicer>.3mf")')
    v.add_argument('--slice', action=argparse.BooleanOptionalAction, help='slice source and result and compare')
    v.add_argument('--force', action='store_true', help='replace the output file if it exists')
    v.add_argument('--dry-run', action='store_true', help='show what would change without writing anything')
    v.add_argument('--reset-template', action=argparse.BooleanOptionalAction, help='reset template values that differ from stock unmarked')
    v.add_argument('--allow-nozzle-change', action=argparse.BooleanOptionalAction, help='convert even if the template nozzle differs')
    v.set_defaults(f=cmd_convert)

    s = sp.add_parser('slice', help="slice every plate with the slicer's own CLI")
    s.add_argument('project')
    s.add_argument('--slicer', help='slicer id (default: the one that wrote the project)')
    s.set_defaults(f=cmd_slice)

    a = ap.parse_args(argv)
    return a.f(a) or 0


if __name__ == '__main__':
    sys.exit(main())
