# print-profile-porter

Rebuild a 3D-print project for another Orca-family slicer, on that slicer's **stock** printer and filament presets.

Print-sharing sites each want their own slicer: MakerWorld wants a Bambu Studio project, Nexprint wants an Elegoo
Slicer one, and both reject projects on custom presets. If you tune a print in OrcaSlicer (or any fork), `ppp`
turns it into a clean project for each site. It keeps your model, plates, parts, modifiers and per-object settings.
It carries over the process settings you actually changed and leaves everything else on stock.

Works with OrcaSlicer, Bambu Studio, Elegoo Slicer, QIDI Studio, Creality Print, Snapmaker Orca, Anycubic Slicer
Next, and any other fork that keeps system profiles under `%APPDATA%\<Slicer>\system`. Windows is the tested
platform. It needs Python 3.9 or newer and nothing else: no packages to install.

## Quick start

Everything happens inside this folder. Run the commands from here.

1. **See what's installed.**

   ```
   python -m ppp slicers
   ```

2. **Calibrate each slicer you publish for, once**, with a default project from that slicer. `defaults\` has ready
   ones for the Bambu Lab P2S (Bambu Studio 2.9.2) and the Elegoo Centauri Carbon 2 (Elegoo Slicer 1.5.3), each
   with a 0.2 mm and a 0.4 mm nozzle:

   ```
   python -m ppp calibrate "defaults\Default Bambu 0.4mm.3mf"
   python -m ppp calibrate "defaults\Default Elegoo 0.4mm.3mf"
   python -m ppp calibrations
   ```

   For another printer, nozzle, process or slicer version, save your own: in that slicer, make a new project, pick
   the stock printer, nozzle, process and filament you publish with, add any object, change nothing else, and save
   it anywhere. Then run `calibrate` on that file.

   Do one per printer and nozzle size: a 0.2 mm nozzle project needs a 0.2 mm calibration.

3. **Convert.**

   ```
   python -m ppp convert "My print.3mf" --to bambu --dry-run     # see what would happen, write nothing
   python -m ppp convert "My print.3mf" --to bambu --slice       # write "My print bambu.3mf" and compare slices
   python -m ppp convert "My print.3mf" --to elegoo -o "My print E.3mf"
   ```

4. **Open the result in its slicer once** and save it. It should load with no "custom preset" or "third-party"
   warning. Saving refreshes the plate thumbnails, which `ppp` keeps from the source.

### A worked example

```
> python -m ppp convert "Bit Case.3mf" --to bambu -o "Bit Case B.3mf" --slice
Wrote Bit Case B.3mf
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

"Check against stock presets" re-reads the result: here only the 4 process settings you changed differ from stock,
and the filaments and printer are untouched.

## Commands

| Command | What it does |
|---|---|
| `ppp slicers` | Orca-family slicers found on this computer, their program and calibration count |
| `ppp calibrate FILE [--slicer ID]` | register a default project as that slicer's baseline |
| `ppp calibrations` | list registered baselines |
| `ppp report FILE... [--out R.md]` | what each project changed from its slicer's defaults, per process, filament slot and printer |
| `ppp convert FILE --to ID` | rebuild a project for another slicer on its stock presets |
| `ppp slice FILE [--slicer ID]` | slice every plate with the slicer's own command line; time and grams per plate |

`convert` options:

| | |
|---|---|
| `--dry-run` | show what would change without writing anything |
| `-o OUT.3mf` | output file (default: `<source> <slicer>.3mf` next to the source) |
| `--filament NAME` | choose the stock filament yourself (repeat once per slot) |
| `--template T.3mf` | use this project as the target template instead of a calibration |
| `--reset-template` | reset values in the template that differ from stock without being marked as changed |
| `--allow-nozzle-change` | convert even though the template's nozzle size differs from the source's |
| `--slice` | slice source and result with their slicers and compare time and filament |
| `--force` | replace the output file if it exists |

`pip install -e .` gives you an `ppp` command as well. Install it editable (`-e`), so calibrations stay in this folder.

## What convert does

* Uses the template's stock printer and process. If the source's layer height differs, it switches to the stock
  process with that layer height. It refuses a template with a different nozzle size.
* Gives every filament slot the closest stock filament of the same type: the printer's own brand first (Bambu
  filament on Bambu printers, Elegoo on Elegoo), then the same kind (Silk, Wood, Matte...), then the closest speed
  and temperature. Your colours are kept.
* Applies only the process settings you changed, plus any setting they depend on (tree supports need a tree
  support type, for example).
* Moves each plate onto the target bed and plate grid, and puts each prime tower somewhere clear of the models.
  It warns if a plate doesn't fit or hits an excluded bed area.
* Keeps per-object and per-part settings, and warns about ones the target doesn't have (for example, Bambu
  Studio only has hand-painted brim ears).
* Resizes the flush matrix and plate filament maps, drops stale slice caches and resets drifted part matrices.
* Rebuilds the slicer's record of what differs from stock, so the file loads clean.
* Prints what carried over and what didn't, and why.

## What can't carry over

* **Filament tuning**: flow ratio, temperatures, volumetric speed and so on. The sites need stock filament
  presets, so you get the closest stock one instead.
* **Printer changes**: custom G-code, nozzle type, layer-height limits and the like. Printers stay stock.
* **Features one slicer doesn't have**, such as automatic brim ears in Bambu Studio. These show up as warnings.

## Where things are kept

Everything belongs to this folder; copy the folder and it all comes along.

| Path | What |
|---|---|
| `ppp\` | the program |
| `tests\` | tests (`python -m unittest discover -s tests`) |
| `defaults\` | ready-made default projects to calibrate with |
| `calibration\<slicer>\` | registered calibrations and their `index.json` (git-ignored: your own files) |
| `slicers.json` | optional: slicer locations, if they aren't found (git-ignored) |
| `local\` | a place for your own projects and reports (git-ignored) |

The only things read from outside the folder are the slicers themselves: their program (found under
`Program Files` or `%LOCALAPPDATA%\Programs`) and their presets (under `%APPDATA%\<Slicer>\system`). If a slicer is
installed somewhere else, say where in `slicers.json`:

```json
{"orca": {"exe": "D:\\Apps\\OrcaSlicer\\orca-slicer.exe"},
 "myfork": {"data_folder": "MyFork", "exe": "C:\\Apps\\MyFork\\myfork.exe", "names": ["MyFork"]}}
```

Set the `PPP_DATA` environment variable to keep calibrations in another folder.

## Safety

* **Your files are never overwritten.** `convert` refuses to write over its source or template (paths are compared
  case-insensitively on Windows), and won't replace an existing output without `--force`. `report --out` refuses
  to write over a `.3mf`. Every file is written to a temporary file first and then moved into place, so a crash
  can't leave half a project.
* **3mf files are read safely.** A 3mf is a zip. `ppp` reads it into memory and never unpacks it to disk. It refuses
  entry names that would point outside the archive (`..`, absolute paths, drive letters), zip bombs (an entry over
  1 GiB, more than 2 GiB in all, or an entry over 10 MB that packs more than 200 times smaller), entries larger
  than they claim, more than 10,000 entries, and XML that declares entities.
* **Slicers are run safely.** `slice` runs the slicer on a copy of the project in a temporary folder. It passes the
  arguments as a list, with no shell in between, so file names can't inject commands. Each run has a one-hour limit.
* **Nothing goes over the network.**

## How the code is laid out

| Module | Job |
|---|---|
| `cli.py` | the commands and their options |
| `project.py` | reading and writing 3mf projects safely; comparing values the way the slicers mean them |
| `slicers.py` | finding installed slicers; telling which slicer wrote a file |
| `presets.py` | reading a slicer's system presets and resolving their `inherits` / `include` chains |
| `baseline.py` | calibrations, and what a project changed from its defaults (`report`) |
| `convert.py` | rebuilding a project for another slicer: filament and process choice, carrying your changes |
| `model.py` | the model side: moving plates to a new bed, prime towers, part matrices, per-object settings |
| `slicecli.py` | running a slicer's own command line and reading time and grams from the G-code |

## Tests

```
python -m unittest discover -s tests
```

The tests build the small 3mf files they need, so they need no slicer installed. They cover safe reading (zip
bombs, unsafe names, XML entities, non-projects), safe writing, value comparison, filament name matching, plate
moves, prime tower placement, the record of changed settings, `slicers.json` and calibration.

Open work is listed in [ROADMAP.md](ROADMAP.md).

## Licence

[CC BY-NC 4.0](LICENSE): remix and share with attribution. No commercial use without permission.
