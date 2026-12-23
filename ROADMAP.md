# Roadmap

Open work, in the order it should be done. Remove an item when it's finished; the git log keeps the history.

## Next

1. **Mac and Linux.** The tool only looks for slicers in Windows folders. Needs someone with a Mac or Linux PC to test it.
2. **A normal `pip install`.** It only works with `-e` for now, because the included defaults get left behind otherwise.

## Later

* **Exact prime tower sizes.** `convert` estimates them from a few towers measured in sliced G-code
  (`tower_reach` in `model.py`) and warns when a plate is tight. `--slice` could measure the real one.
* **Thumbnails** without opening the slicer. Opening and saving the result there already refreshes them.
* **More slicers**, on request.
* **Read Orca's packed `.opc` presets**, so converting to Orca can use the stock filament values too. Only the names are read
  now; the values are in a binary layout that can change between versions.
