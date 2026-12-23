# Roadmap

Open work, in the order it should be done. Remove an item when it's finished; the git log keeps the history.

## Next

1. **Confirm the brim fix in the slicers.** Changed settings that the stock preset files don't list (`brim_type`,
   `support_critical_regions_only`...) are now in `different_settings_to_system`, and tests cover it. Still to do:
   open a fresh, never-saved conversion in Bambu Studio and Elegoo Slicer and check that "No brim" holds.
2. **P2S check in Bambu Studio.** In the same session, check that a P2S conversion with several filaments loads with
   no warnings. A one-filament one already did.
3. **False changes in `report`.** A one-filament project saved by Bambu Studio lists about 6 changes nobody made:
   lists sized for one filament, and a stored prime tower position.
4. **Per-slot filament values can be misread.** In an Orca project with 6 filaments, slot 5 (PETG) read as
   `nozzle_temperature ["220", "245"]`, which looks like its neighbour's value and its own. Probably the slots don't
   all store the same number of values. `convert` uses these to choose the stock filament, so check that too.
5. **Prime tower size.** The tower is assumed to be 35 mm wide (`prime_tower_width`) and about 25 mm deep. One plate
   sliced at about 41 mm wide and ran off the bed. The same project also got "no clear spot" on three plates where
   there was room to place towers by hand.

## Before going public

6. **0.2 mm nozzle calibrations.** Needs a default project saved from each slicer with a 0.2 mm nozzle.
7. **Rename.** The name is too close to duke8253's `slicer_profile_sync_tool`. Do this before anything links here.
8. **CI**: run the tests on every push. They need no slicer installed.
9. **Tag a release and make the repo public.** Only with the owner's go-ahead.

## Later

* **Thumbnails** without opening the slicer. Opening and saving the result there already refreshes them.
* **Read Orca's packed `.opc` presets**, so Orca projects get real default values without a calibration.
