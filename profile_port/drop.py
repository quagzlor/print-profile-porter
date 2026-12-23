"""Files dropped onto "Drop 3mf here.bat": convert each one, using the choices in settings.json."""
import os, re, sys, traceback
from . import cli, settings, slicers

BAT = 'Drop 3mf here.bat'
NOTHING = 2                                                 # exit code when no files were dropped


def dropped_files(cmdline):
    """The files in the command line Windows ran the .bat with, or None if it wasn't run from Explorer.
    The .bat can't pass them on itself: a name with an & or % in it would come out wrong, or even get run."""
    _, bat, rest = cmdline.rpartition(BAT + '"')
    if not bat:
        return None
    rest = rest.strip()
    return [a or b for a, b in re.findall(r'"([^"]+)"|([^\s"]+)', rest[:-1] if rest.endswith('"') else rest)]


def _ask_home():
    found = slicers.discover()
    print('Which slicer do you design your prints in? I found:')
    for sid, s in found.items():
        print(f'  {sid:10} {s.label}')
    cli.main(['home', input('Type its short name (from the left) and press Enter: ').strip().lower() or '?'])


def main(cmdline):
    files = dropped_files(cmdline)
    if not files:
        print(f'Drag one or more .3mf projects onto "{BAT}", and you\'ll get the converted ones next to them.')
        return NOTHING
    failed = []
    try:
        if not settings.load().get('home'):
            _ask_home()
    except (SystemExit, EOFError) as e:
        print(e)
        return 1
    for f in files:
        print(f'\n########## {os.path.basename(f)} ##########')
        try:
            if not f.lower().endswith('.3mf'):
                raise SystemExit('Not a .3mf project, so I left it alone.')
            if not os.path.isfile(f):
                raise SystemExit(f'Can\'t find {f}')
            ok = cli.main(['convert', '--', f]) == 0
        except SystemExit as e:
            print(e)
            ok = False
        except Exception:                                   # keep going, but show enough to report it
            print(traceback.format_exc())
            ok = False
        if not ok:
            failed.append(os.path.basename(f))
    print('\n' + (f'Finished, but check these: {", ".join(failed)}' if failed else 'All done.'))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main(os.environ.get('PROFILE_PORT_DROP', '')))
