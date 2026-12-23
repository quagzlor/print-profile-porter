# Roadmap

Open work, in the order it should be done. Remove an item when it's finished; the git log keeps the history.

## Before going public

1. **0.2 mm nozzle calibrations.** Needs a default project saved from each slicer with a 0.2 mm nozzle.
2. **Finish the rename** to print-profile-porter: the GitHub repo and the project folder still have the old name
   (slicer-profile-sync). Do this before anything links here.
3. **CI**: `.github/workflows/tests.yml` runs the tests on Windows. Check its first run after the next push.
4. **Tag a release and make the repo public.** Only with the owner's go-ahead.

## Later

* **Exact prime tower sizes.** `convert` estimates them from a few towers measured in sliced G-code
  (`tower_reach` in `model.py`) and warns when a plate is tight. `--slice` could measure the real one.
* **Thumbnails** without opening the slicer. Opening and saving the result there already refreshes them.
* **Read Orca's packed `.opc` presets**, so Orca projects get real default values without a calibration.
