# print-profile-porter

Take a print you've set up in one slicer, and get clean projects for the others.

* It won't overwrite your original. If the converted file already exists, it won't replace that either, unless you use
  `--force`.
* Nothing goes online. Everything happens on your computer.
* Dodgy 3mf files get refused. A 3mf is really just a zip, so it checks for things like zip bombs, and never unpacks
  them to disk.
* Slicing uses a copy of your project, in a temporary folder.

I tune my prints in OrcaSlicer, but the sites all want something different. MakerWorld wants a Bambu Studio project,
Nexprint wants an Elegoo Slicer one, and both reject anything with custom presets. Redoing every plate by hand each
time gets old fast, so I made this.

It doesn't have to be Orca though. You pick your 'home' slicer, the one you like to work in, and it converts from that to
the others.

Each version uses the other slicer's **stock** printer and filament presets. Your model, plates, parts, modifiers and
per-object settings all stay. The process settings you changed come along too, and everything else is left on stock.

It should work with OrcaSlicer, Bambu Studio, Elegoo Slicer, QIDI Studio, Creality Print, Snapmaker Orca, Anycubic
Slicer Next, and most other Orca-family forks. I've mainly used it to go from Orca to Bambu Studio and Elegoo Slicer, on
Windows.

**Mac and Linux are untested!** It knows where to look for slicers there, but I only have Windows, so nobody has tried it
with real slicers yet. If you give it a go, let me know how it went in the
[Issues tab](https://github.com/quagzlor/print-profile-porter/issues).

Note: I haven't tested this too extensively, so check the result in the slicer before you print or publish it. If you
run into any issues, please report them under the [Issues tab](https://github.com/quagzlor/print-profile-porter/issues).
See [What I've tested](#what-ive-tested) for the details.

You'll need Python 3.9 or newer. That's it, there's nothing else to install.

## Quick start

Download this folder, open a terminal in it, and run everything from there. On Mac and Linux, you may need to type
`python3` instead of `python`.

### Step 1: Pick your home slicer

See which slicers it can find:

```
python -m profile_port slicers
```

Then pick yours, using the short name from that list:

```
python -m profile_port home orca
```

If it can't find one of yours, make a `slicers.json` in the folder it shows at the bottom of that list, and tell it where
to look:

```json
{"orca": {"exe": "D:\\Apps\\OrcaSlicer\\orca-slicer.exe"},
 "myfork": {"data_folder": "MyFork", "exe": "C:\\Apps\\MyFork\\myfork.exe", "names": ["MyFork"]}}
```

### Step 2: Check the calibrations

The tool needs to know what "stock" looks like in each slicer, so it uses a default project from each one. I've included
these, and they work straight away:

| Slicer | Printer | Nozzles |
|---|---|---|
| Bambu Studio 2.9.2 | Bambu Lab P2S | 0.2mm, 0.4mm |
| Elegoo Slicer 1.5.3 | Elegoo Centauri Carbon 2 | 0.2mm, 0.4mm |
| OrcaSlicer 2.5 | Qidi Q2 | 0.2mm, 0.4mm |

If those are fine for you, go to Step 3. Otherwise, make your own:

1. Start a new project in that slicer.
2. Pick the stock printer, nozzle, process and filament you want to publish with.
3. Add any object. A cube is fine.
4. Don't change anything else! Save it, then run this on the file:

```
python -m profile_port calibrate "My default.3mf"
```

Note: You need one per printer and nozzle size. Once you've added your own for a slicer, it stops using my ones for that
slicer.

Note 2: If you're converting to Orca, you'll get a stock filament of the right type (usually a Generic one), but check the
temperatures and speeds before you print. Orca packs its presets in a way the tool can't fully read, so some of those
values come from your original filament.

If you'd like another slicer included, ask in the [Issues
tab](https://github.com/quagzlor/print-profile-porter/issues).

### Step 3: Convert

I recommend doing a dry run first. It shows you what would happen, without writing anything.

```
python -m profile_port convert "My print.3mf" --dry-run
```

If that looks good, do it for real. You'll get one file for each of the other slicers. It'll tell you if it skipped any,
and why.

```
python -m profile_port convert "My print.3mf"
```

Add `--slice` to slice them all as well, so you can compare the time and filament. It also checks the real size of the
prime towers, and moves any that hit a model or hang off the bed. It slices the file again if it moved one, so big prints
can take a few minutes.

If you only want one slicer, use `--to`:

```
python -m profile_port convert "My print.3mf" --slice
python -m profile_port convert "My print.3mf" --to elegoo -o "My print E.3mf"
```

**Or just drag and drop:** on Windows, drag your `.3mf` onto `Drop 3mf here.bat` in this folder. You'll get the converted
files next to the original. You can drop a few at once, and it'll ask for your home slicer the first time. It uses your
[default settings](#default-settings).

### Step 4: Open it and save it

Open each result in its slicer, have a look through the plates, and save it. You shouldn't get any "custom preset" or
"third-party" warnings. Saving also updates the thumbnails, since the tool just keeps the old ones.

## What you'll see

Here's one of mine, going from Orca to just Bambu Studio:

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

## What I've tested

This was all on Windows 11, with OrcaSlicer 2.5.4, Bambu Studio 2.9.2 and Elegoo Slicer 1.5.3.

| From | To | What I tried |
|---|---|---|
| Orca (Qidi Q2) | Bambu Studio (P2S) and Elegoo Slicer (Centauri Carbon 2) | A few of my own prints with a 0.4mm nozzle, from one filament up to a multi-plate one with 6. I sliced them, and opened some in the slicers |
| Bambu Studio | Orca | One PETG print and some cubes, sliced only |
| Bambu Studio | Elegoo Slicer | One print and a cube, sliced only |
| Elegoo Slicer | Bambu Studio | Just a cube, sliced only |

I've also done some test prints from the converted files, without any issues.

Some things to keep in mind:

* The 0.2mm nozzle has only been tried with a cube.
* I haven't tried QIDI Studio, Creality Print, Snapmaker Orca, Anycubic Slicer Next, or any printers besides the ones above.
* Mac and Linux are untested. The automatic tests run on them, but those use made-up slicer folders, not real slicers.
* On Linux, it can't slice with a Flatpak slicer. Converting should still work. For AppImages, it looks in
  `~/Applications`, `~/.local/bin`, `~/bin` and `/opt`. If yours is somewhere else, put it in `slicers.json`.
* Prime tower sizes are an estimate, unless you use `--slice`. So if you're using more than one filament, either use that
  or check the towers yourself.

## Commands

| Command | What it does |
|---|---|
| `home ID` | sets your home slicer (leave out the ID to see what it is) |
| `slicers` | lists the slicers it found on your computer |
| `calibrate FILE` | saves a default project as "stock" for its slicer |
| `calibrations` | lists the ones it's using |
| `report FILE...` | shows what you changed from the defaults (`--out R.md` saves it to a file) |
| `convert FILE` | rebuilds a project for your other slicers |
| `slice FILE` | slices every plate, and gives you the time and grams |

Put `python -m profile_port` in front of these.

### Installing it

You don't have to install it, but if you'd rather just type `profile-port` from any folder, run this:

```
pip install https://github.com/quagzlor/print-profile-porter/archive/refs/heads/main.zip
```

Your settings and calibrations then go in a `print-profile-porter` folder, next to your slicers' own settings.
`profile-port slicers` shows you where that is. If you'd rather keep everything in the folder you downloaded, run
`pip install -e .` in there instead.

Options for `convert`:

| Option | What it does |
|---|---|
| `--to ID` | converts to just this slicer (you can repeat it). You need this if the file isn't from your home slicer |
| `--dry-run` | shows what would change, without writing anything |
| `-o OUT.3mf` | where to save it (default is `<source> <slicer>.3mf`, next to the original) |
| `--slice` | slices every version, compares them, and checks the prime towers |
| `--filament NAME` | lets you pick the stock filament yourself (repeat it for each slot) |
| `--template T.3mf` | uses this project as the base instead of a calibration |
| `--reset-template` | puts back any values in the template that aren't stock |
| `--allow-nozzle-change` | converts even if the nozzle sizes don't match |
| `--force` | replaces the output file if it's already there |

Note: `-o`, `--filament` and `--template` only work with one slicer at a time.

## Default settings

If you keep typing the same options, put them in a `settings.json` in this folder (or [where it keeps your
settings](#installing-it), if you installed it). `home` saves to the same file. Leave
out anything you don't need:

```json
{
  "home": "orca",
  "to": ["bambu", "elegoo"],
  "slice": true,
  "out_dir": "D:\\Prints\\Converted"
}
```

| Setting | What it does |
|---|---|
| `home` | your home slicer |
| `to` | which slicers to convert to (default is all the ones it can) |
| `slice` | `true` always slices and compares |
| `out_dir` | the folder to save to (default is next to the original) |
| `filaments` | your own filament matches, see below |
| `reset_template`, `allow_nozzle_change` | the same as the options above |

Anything you type wins over this file, so `--no-slice` skips slicing just this once.

### Your own filament matches

If you don't like the stock filament it picks, you can choose which one to use. Add `filaments` to the same file, with a
list for each slicer you convert to:

```json
{
  "home": "orca",
  "filaments": {
    "elegoo": {"Bambu PETG HF": "Elegoo Rapid PETG"},
    "bambu": {"Creality Hyper PETG": "Bambu PETG Basic"}
  }
}
```

Your filament goes on the left, and the stock one you want goes on the right. You can leave out the `@...` part of the
names. Anything you don't list still gets matched automatically.

Note: Both have to be the same type, so you can't match PETG to PLA.

## How it decides things

* **Process:** it uses the stock process from your calibration. If your layer height is different, it looks for the stock
  process with that layer height.
* **Filament:** each slot gets the closest stock filament of the same type. It tries the printer's own brand first, then
  the same kind (Silk, Wood, Matte etc), then the closest speed and temperature. Your own matches come before all of that.
  Your colours stay the same.
* **Settings:** it only brings over what you changed, plus anything those settings need to work.
* **Plates:** everything gets moved to fit the new bed, and prime towers get moved out of the way of your models. It'll
  warn you if something doesn't fit, or if it's a tight squeeze.

At the end it lists what came along and what didn't, and why.

## Code layout

If you haven't installed it, everything stays in this folder, so you can copy it to another computer and it all comes along.

| Path | What it does |
|---|---|
| `Drop 3mf here.bat` | drag your files onto this to convert them |
| `profile_port\cli.py` | the commands |
| `profile_port\drop.py` | converts the files you dropped |
| `profile_port\project.py` | reads and writes 3mf files |
| `profile_port\settings.py` | reads `settings.json` |
| `profile_port\slicers.py` | finds your slicers, and works out which one made a file |
| `profile_port\presets.py` | reads the stock presets |
| `profile_port\baseline.py` | calibrations, and the `report` command |
| `profile_port\convert.py` | the actual converting |
| `profile_port\model.py` | plates, prime towers and per-object settings |
| `profile_port\slicecli.py` | runs the slicers and reads the results |
| `profile_port\defaults\` | the default projects I've included |
| `calibration\` | your saved calibrations (git ignores these). Set `PROFILE_PORT_DATA` to keep them in another folder |
| `local\` | a spot for your own projects and reports (git ignores this too) |
| `tests\` | the tests |

The stuff I still want to add is in [ROADMAP.md](ROADMAP.md).

## Licence

[CC BY-NC 4.0](LICENSE). Remix it and share it, just credit me. Please ask first if you want to use it commercially.
