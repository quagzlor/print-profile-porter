# Roadmap

Open work, in the order it should be done. Remove an item when it's finished; the git log keeps the history.

## Next

1. **Drag and drop.** Drop a `.3mf` onto a file and get the converted versions next to it, using the choices in
   `settings.json`.
2. **Your own filament matches** in `settings.json`, such as "Bambu PETG HF always becomes Elegoo Rapid PETG". For now it
   picks the closest stock one, or you pass `--filament` each time.
3. **Mac and Linux.** The tool only looks for slicers in Windows folders. Needs someone with a Mac or Linux PC to test it.
4. **A normal `pip install`.** It only works with `-e` for now, because the included defaults get left behind otherwise.
5. **A simple bug report form** for the Issues tab.

## Later

* **Exact prime tower sizes.** `convert` estimates them from a few towers measured in sliced G-code
  (`tower_reach` in `model.py`) and warns when a plate is tight. `--slice` could measure the real one.
* **Thumbnails** without opening the slicer. Opening and saving the result there already refreshes them.
* **More slicers and printers**, on request.
* **Read Orca's packed `.opc` presets**, so converting to Orca can use the stock filament values too. Only the names are read
  now; the values are in a binary layout that can change between versions.
