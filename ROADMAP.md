# Roadmap

Open work, in the order it should be done. Remove an item when it's finished; the git log keeps the history.

## Next

1. **Confirm the brim fix in the slicers.** Changed settings that the stock preset files don't list (`brim_type`,
   `support_critical_regions_only`...) are now in `different_settings_to_system`, and tests cover it. Still to do:
   open a fresh, never-saved conversion in Bambu Studio and Elegoo Slicer and check that "No brim" holds.
2. **P2S check in Bambu Studio.** In the same session, check that a P2S conversion with several filaments loads with
   no warnings. A one-filament one already did.

## Before going public

3. **0.2 mm nozzle calibrations.** Needs a default project saved from each slicer with a 0.2 mm nozzle.
4. **Finish the rename** to print-profile-porter: the GitHub repo and the project folder still have the old name
   (slicer-profile-sync). Do this before anything links here.
5. **CI**: `.github/workflows/tests.yml` runs the tests on Windows. Check its first run after the next push.
6. **Tag a release and make the repo public.** Only with the owner's go-ahead.

## Later

* **Exact prime tower sizes.** `convert` estimates them from a few towers measured in sliced G-code
  (`tower_reach` in `model.py`) and warns when a plate is tight. `--slice` could measure the real one.
* **Thumbnails** without opening the slicer. Opening and saving the result there already refreshes them.
* **Read Orca's packed `.opc` presets**, so Orca projects get real default values without a calibration.
