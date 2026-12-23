# Roadmap

Open work, in the order it should be done. Remove an item when it's finished; the git log keeps the history.

## Before going public

1. **Tag a release and make the repo public.** Only with the owner's go-ahead.

## Later

* **Exact prime tower sizes.** `convert` estimates them from a few towers measured in sliced G-code
  (`tower_reach` in `model.py`) and warns when a plate is tight. `--slice` could measure the real one.
* **Thumbnails** without opening the slicer. Opening and saving the result there already refreshes them.
* **More slicers and printers**, on request.
* **Read Orca's packed `.opc` presets**, so converting to Orca can use the stock filament values too. Only the names are read
  now; the values are in a binary layout that can change between versions.
