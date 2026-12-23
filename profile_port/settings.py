"""settings.json: your home slicer and the options you'd otherwise type every time."""
import json, os
from . import baseline
from .project import load_json, write_atomic

# There's no "force" on purpose: replacing files is something you type each time.
KINDS = {'home': str, 'to': list, 'slice': bool, 'out_dir': str, 'reset_template': bool, 'allow_nozzle_change': bool,
         'filaments': dict}
WORDS = {str: 'text in quotes', list: 'a list, like ["bambu", "elegoo"]', bool: 'true or false',
         dict: 'like {"elegoo": {"Bambu PETG HF": "Elegoo Rapid PETG"}}'}


def path():
    return os.path.join(baseline.DATA, 'settings.json')


def load():
    p = path()
    if not os.path.isfile(p):
        return {}
    try:
        cfg = load_json(p)
    except ValueError as e:
        raise SystemExit(f'{p} is not valid JSON: {e}')
    if not isinstance(cfg, dict):
        raise SystemExit(f'{p} should look like {{"home": "orca"}}.')
    for k, v in cfg.items():
        if k not in KINDS:
            raise SystemExit(f'{p}: there is no setting "{k}". It can have: {", ".join(KINDS)}.')
        if not isinstance(v, KINDS[k]) or (k == 'to' and not all(isinstance(x, str) for x in v)) \
                or (k == 'filaments' and not all(isinstance(m, dict) and all(isinstance(x, str) and x for x in m.values())
                                                 for m in v.values())):
            raise SystemExit(f'{p}: "{k}" should be {WORDS[KINDS[k]]}.')
    return cfg


def set_home(sid):
    cfg = dict(load(), home=sid)
    os.makedirs(baseline.DATA, exist_ok=True)
    write_atomic(path(), json.dumps(cfg, indent=2, ensure_ascii=False).encode('utf-8'))
