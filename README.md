# slicer-profile-sync

Rebuild a 3D-print project for another Orca-family slicer, on that slicer's **stock** printer and filament presets.

Print-sharing sites each want their own slicer: MakerWorld wants a Bambu Studio project, Nexprint wants an Elegoo
Slicer one, and both reject projects on custom presets. If you tune a print in OrcaSlicer (or any fork), `sps`
turns it into a clean project for each site. It keeps your model, plates, parts, modifiers and per-object settings.
It carries over the process settings you actually changed and leaves everything else on stock.

Works with OrcaSlicer, Bambu Studio, Elegoo Slicer, QIDI Studio, Creality Print, Snapmaker Orca, Anycubic Slicer
Next, and any other fork that keeps system profiles under `%APPDATA%\<Slicer>\system`. Windows is the tested
platform. Only Python 3.9+ is needed, with no other packages.

## What it does

* **Report**: lists what a project changed compared with its slicer's defaults, per process, filament slot and
  printer. It also shows the changes the slicer's own record (`different_settings_to_system`) misses.
* **Calibrate**: you give it a default project saved from each slicer, and that becomes the baseline. It's useful
  when the slicer's system profiles can't be read (OrcaSlicer 2.5 packs them into `.opc` files) or when you want
  a different starting point.
* **Convert**: takes a source project and a target slicer (and its calibration or a template project) and writes
  a new 3mf that:
  * uses the template's stock printer and process;
  * gives every filament slot the closest stock filament of the same type, preferring the printer's own brand
    (Bambu filament on Bambu printers, Elegoo filament on Elegoo printers), and keeps your colours;
  * applies only the process settings you changed;
  * moves each plate onto the target bed and plate grid, and warns if a plate doesn't fit or hits an excluded
    bed area;
  * keeps per-object and per-part settings, and warns about ones the target doesn't have (for example, Bambu
    Studio only has hand-painted brim ears);
  * resizes the flush matrix and plate filament maps, drops stale slice caches, and resets drifted part matrices;
  * rebuilds the slicer's record of what differs from stock, so the file loads clean;
  * prints what carried over and what didn't, and why.
* **Slice**: runs the slicer's own command line on every plate and prints time and grams per plate, optionally
  side by side with the source.

## Use

```
python -m sps slicers                       # what's installed
python -m sps calibrate "Bambu default.3mf" # once per slicer/printer: a fresh project saved from that slicer
python -m sps calibrate "Elegoo default.3mf"
python -m sps report "My print.3mf"
python -m sps convert "My print.3mf" --to bambu --slice
python -m sps convert "My print.3mf" --to elegoo -o "My print E.3mf"
```

Or `pip install -e .` and use `sps ...` (editable, so calibrations stay in this folder).

### Making a calibration project

In the target slicer, start a new project and choose the system printer and process you want to publish with.
Add any model (a cube is fine), leave every setting untouched, and save. Then run `sps calibrate` on it. You can
register several per slicer (different printers, nozzles or processes). `convert` uses the one with the
source's nozzle size and layer height, or you can pass `--template file.3mf`. If the template's process has a
different layer height from the source's, `convert` switches to the stock process that matches it. It refuses a
template with a different nozzle size.

If the template has values that differ from stock without being marked as changed (some slicers leave these
behind), `convert` tells you. `--reset-template` puts them back to stock.

### Options

| | |
|---|---|
| `--filament NAME` | choose the stock filament yourself (repeat once per slot) |
| `--template T.3mf` | use this project as the target template instead of a calibration |
| `--reset-template` | reset hidden non-stock values in the template |
| `--allow-nozzle-change` | convert even though the template's nozzle size differs from the source's |
| `--slice` | slice source and result with their slicers and compare time and filament |
| `--force` | overwrite the output |

Calibrations are kept inside the tool's own folder, in `calibration\<slicer>\`, so copying the folder takes them
along (set `SPS_DATA` to use another folder). `calibrate` copies the project you give it there, so the file you
saved can live anywhere. The folder is git-ignored because calibrations are your own files. Slicer install paths
can be overridden in `slicers.json` in the same folder:

```json
{"orca": {"exe": "D:\\Apps\\OrcaSlicer\\orca-slicer.exe"}}
```

## What can't carry over

* **Filament tuning**: flow ratio, temperatures, volumetric speed and so on. The sites need stock filament
  presets, so you get the closest stock one instead.
* **Printer changes**: custom G-code, layer-height limits, nozzle type and the like. Printers stay stock.
* **Features one slicer doesn't have**, such as automatic brim ears in Bambu Studio. These show up as warnings.

## Checking the result

Open the result in its slicer once. It should load with no "custom preset" or "third-party" warning. Re-save it
to refresh the plate thumbnails, since `sps` keeps the source's thumbnails.

## Licence

[CC BY-NC 4.0](LICENSE): remix and share with attribution. No commercial use without permission.
