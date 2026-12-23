# print-profile-porter

Take a print you've set up in one slicer, and get a clean project for another one.

I tune my prints in OrcaSlicer, but the sites all want something different. MakerWorld wants a Bambu Studio project,
Nexprint wants an Elegoo Slicer one, and both reject anything with custom presets. Redoing every plate by hand each
time gets old fast, so I made this.

You give it your project, and it rebuilds it on the other slicer's **stock** printer and filament presets. Your model,
plates, parts, modifiers and per-object settings all stay. The process settings you changed come along too, and
everything else is left on stock.

It should work with OrcaSlicer, Bambu Studio, Elegoo Slicer, QIDI Studio, Creality Print, Snapmaker Orca, Anycubic
Slicer Next, and any other Orca-family fork that keeps its profiles in `%APPDATA%\<Slicer>\system`. I've mainly used it
to go from Orca to Bambu Studio and Elegoo Slicer, on Windows.

You'll need Python 3.9 or newer. That's it, there's nothing else to install.

## Quick start

Download this folder, open a terminal in it, and run everything from there.

### Step 1: See which slicers you have

```
python -m profile_port slicers
```

### Step 2: Calibrate

The tool needs to know what "stock" looks like in each slicer, so you give it a default project from each one. You only
need to do this once.

I've put some in `defaults\` for the Bambu Lab P2S (Bambu Studio 2.9.2) and the Elegoo Centauri Carbon 2 (Elegoo Slicer
1.5.3), with 0.2mm and 0.4mm nozzles:

```
python -m profile_port calibrate "defaults\Default Bambu 0.4mm.3mf"
python -m profile_port calibrate "defaults\Default Elegoo 0.4mm.3mf"
python -m profile_port calibrations
```

Using something else? Make your own:

1. Start a new project in that slicer.
2. Pick the stock printer, nozzle, process and filament you want to publish with.
3. Add any object. A cube is fine.
4. Don't change anything else! Save it, then run `calibrate` on that file.

Note: You need one per printer and nozzle size. A 0.2mm project needs a 0.2mm calibration.

### Step 3: Convert

I recommend doing a dry run first. It shows you what would happen, without writing anything.

```
python -m profile_port convert "My print.3mf" --to bambu --dry-run
```

If that looks good, do it for real. `--slice` also slices both versions, so you can compare the time and filament:

```
python -m profile_port convert "My print.3mf" --to bambu --slice
python -m profile_port convert "My print.3mf" --to elegoo -o "My print E.3mf"
```

### Step 4: Open it and save it

Open the result in its slicer, have a look through the plates, and save it. You shouldn't get any "custom preset" or
"third-party" warnings. Saving also updates the thumbnails, since the tool just keeps the old ones.

## What you'll see

Here's one of mine, going from Orca to Bambu Studio:

```
> python -m profile_port convert "My print.3mf" --to bambu -o "My print B.3mf" --slice
Wrote My print B.3mf
  - Filaments: slot 1 Creality Hyper PETG @Qidi Q2 0.4 nozzle -> Bambu PETG HF @BBL P2S 0.4 nozzle; ...
  - Moved 6 object(s) onto the bambu plate grid (each plate centred on its bed).
  - plate 1: prime tower moved to (159, 199) to clear the models.
  - object "Assembly": brim ears are painted by hand in Bambu Studio, so none print until you paint them.

Carried from the source (your process changes):
setting                stock here  now
enable_support         "0"         "1"
sparse_infill_pattern  "grid"      "gyroid"
support_style          "default"   "tree_hybrid"
wall_loops             "2"         "3"

Not carried:
Filament 1: nozzle_temperature_range_high  ["260"]  replaced by the stock filament preset
Printer: nozzle_type  ["hardened_steel"]  printer settings stay stock

Check against stock presets: Process 4, Filament 1 0, Filament 2 0, Printer 0

         source (orca)          result (bambu)
plate 1  3h38m / 146.8 + 1.6 g  3h30m / 142.8 + 1.3 g
...
```

The "Check against stock presets" line is the one to look at. Here, the only things that aren't stock are the 4 process
settings I changed. The filaments and printer should be at 0, that's what the sites want.

## What doesn't carry over

* **Filament tuning.** Flow ratio, temperatures, volumetric speed etc. The sites want stock filaments, so you get the
  closest stock one instead.
* **Printer changes.** Custom G-code, nozzle type and so on. The printer stays stock.
* **Things the other slicer can't do.** For example, Orca can add brim ears automatically, but in Bambu Studio you have
  to paint them on by hand. You'll get a warning for these.

## Commands

| Command | What it does |
|---|---|
| `slicers` | lists the slicers it found on your computer |
| `calibrate FILE` | saves a default project as "stock" for its slicer |
| `calibrations` | lists the ones you've saved |
| `report FILE...` | shows what you changed from the defaults (`--out R.md` saves it to a file) |
| `convert FILE --to ID` | rebuilds a project for another slicer |
| `slice FILE` | slices every plate, and gives you the time and grams |

Put `python -m profile_port` in front of these. If you'd rather just type `profile-port`, run `pip install -e .` in this
folder first. Keep the `-e`, so your calibrations stay in here.

Options for `convert`:

| Option | What it does |
|---|---|
| `--dry-run` | shows what would change, without writing anything |
| `-o OUT.3mf` | where to save it (default is `<source> <slicer>.3mf`, next to the original) |
| `--slice` | slices both versions and compares them |
| `--filament NAME` | lets you pick the stock filament yourself (repeat it for each slot) |
| `--template T.3mf` | uses this project as the base instead of a calibration |
| `--reset-template` | puts back any values in the template that aren't stock |
| `--allow-nozzle-change` | converts even if the nozzle sizes don't match |
| `--force` | replaces the output file if it's already there |

## How it decides things

* **Process:** it uses the stock process from your calibration. If your layer height is different, it looks for the stock
  process with that layer height.
* **Filament:** each slot gets the closest stock filament of the same type. It tries the printer's own brand first, then
  the same kind (Silk, Wood, Matte etc), then the closest speed and temperature. Your colours stay the same.
* **Settings:** it only brings over what you changed, plus anything those settings need to work.
* **Plates:** everything gets moved to fit the new bed, and prime towers get moved out of the way of your models. It'll
  warn you if something doesn't fit, or if it's a tight squeeze.

At the end it lists what came along and what didn't, and why.

## Is it safe?

* **It won't overwrite your original.** It also won't replace an existing file unless you use `--force`.
* **Nothing goes online.** Everything happens on your computer.
* **Dodgy 3mf files get refused.** A 3mf is really just a zip, so it checks for things like zip bombs and files trying to
  end up outside the folder. It never unpacks them to disk.
* **Slicing uses a copy** of your project, in a temporary folder.

## Where things are

Everything stays in this folder, so you can copy it to another computer and it all comes along.

| Path | What's in it |
|---|---|
| `profile_port\` | the program |
| `defaults\` | default projects you can calibrate with |
| `calibration\` | your saved calibrations (git ignores these) |
| `local\` | a spot for your own projects and reports (git ignores this too) |
| `slicers.json` | optional, see below |
| `tests\` | the tests |

If it can't find one of your slicers, tell it where to look in `slicers.json`:

```json
{"orca": {"exe": "D:\\Apps\\OrcaSlicer\\orca-slicer.exe"},
 "myfork": {"data_folder": "MyFork", "exe": "C:\\Apps\\MyFork\\myfork.exe", "names": ["MyFork"]}}
```

If you want your calibrations somewhere else, set the `PROFILE_PORT_DATA` environment variable to that folder.

## If you want to poke at the code

| File | What it does |
|---|---|
| `cli.py` | the commands |
| `project.py` | reads and writes 3mf files |
| `slicers.py` | finds your slicers, and works out which one made a file |
| `presets.py` | reads the stock presets |
| `baseline.py` | calibrations, and the `report` command |
| `convert.py` | the actual converting |
| `model.py` | plates, prime towers and per-object settings |
| `slicecli.py` | runs the slicers and reads the results |

To run the tests (you don't need a slicer installed for these):

```
python -m unittest discover -s tests
```

The stuff I still want to add is in [ROADMAP.md](ROADMAP.md).

## Licence

[CC BY-NC 4.0](LICENSE). Remix it and share it, just credit me. Please ask first if you want to use it commercially.
