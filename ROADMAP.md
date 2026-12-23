# Roadmap

Open work, in the order it should be done. Remove an item when it's finished; the git log keeps the history.

## Before going public

1. **Tag a release and make the repo public.** Only with the owner's go-ahead.

## Later

* **Exact prime tower sizes.** `convert` estimates them from a few towers measured in sliced G-code
  (`tower_reach` in `model.py`) and warns when a plate is tight. `--slice` could measure the real one.
* **Thumbnails** without opening the slicer. Opening and saving the result there already refreshes them.
* **Read Orca's packed `.opc` presets**, so Orca projects get real default values without a calibration.
