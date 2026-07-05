# CHM-T36 Converter

A desktop GUI tool that converts KiCad position files (`*-pos.csv`) into the
placement CSV format that a **CharmHigh CHM-T36** pick-and-place machine
accepts. It recalculates rotations, auto-assigns parts to feeders/reels, lets
you tweak everything by hand, validates the output, and exports the exact
file dialect the machine expects.

## Why this exists

The CHM-T36 is very picky about its placement file. Its known-good format is:

* **GBK** encoded, **CRLF** line endings
* four sections, each led by a `%` header row with Chinese labels and `65535`
  section markers (origin offset, feeder/stack definitions, panel array,
  placements).

KiCad outputs a simple UTF-8 CSV with a different layout and a different
rotation convention. This tool bridges the two.

## The rotation math (decoded from a known-good board)

Comparing a known-good CHM file against the KiCad file it came from:

* **X / Y pass straight through** from KiCad (no flip, no scale), rounded to 2
  decimals. A global by-hand offset can be applied on export.
* **Rotation:** `chm_angle = (kicad_rot + 90) mod 360`, snapped to
  `{0, 90, 180, 270}`.

A few parts in any design need a different angle (hand-tweaked, or the part's
pick orientation differs from KiCad's footprint origin). Those are handled by:

1. a **per-footprint rotation offset** stored in the library, and
2. a **per-part manual override** (wins over everything).

## Install & run

```bash
cd Tools/chmt36-converter
pip install -r requirements.txt
python run.py
```

## Workflow

1. **Import KiCad** – pick your `*-pos.csv` and the side(s) to import. Parts
   are auto-assigned to feeders immediately.
2. *(Optional but recommended)* **Import CHM feeders** – point at a known-good
   CHM file (e.g. a previous production run). This loads the **real** origin
   offset and reel definitions (pick offsets, feed widths, comments) and
   matches your loaded parts to their proven reels by reference designator.
   New/renamed parts that don't match are left for `Auto-assign` to fill. The
   learned mapping is saved to the library so future boards reuse it.
3. Review the **components table**. Edit any cell. **Drag rows** (or use
   **Move Up/Move Down**) to set the placement order – the exported record
   order follows the row order, not the `C1/C2/...` designators. Use the
   **Bulk edit** toolbar to set rotation override / skip / speed / head /
   stack across a multi-row selection. Rows are tinted when they have no
   feeder (red), are skipped (grey), or have a non-cardinal angle (amber).
4. Manage **feeders/reels** in the right dock: pick offsets, feed width,
   comment. `Auto-assign` regroups; `Save to Library` remembers the mapping
   for next time.
5. **Validate** – issues appear in the bottom dock (errors block export by
   default).
6. **Export CHM** – writes the GBK/CRLF placement file.

Save your work as a project `.json` to reopen and tweak later.

## Persistent library

`data/library.json` stores cross-design knowledge:

* `feeders` – `package|value -> {stack_id, feed_width, pick offset, comment}`
* `rotation_offsets` – `footprint -> extra degrees`
* `defaults` – base rotation, height, speed, machine origin
* `skip_keywords` – refs/packages auto-marked skip (e.g. fiducials)

Edit it in the **Library** dialog.

## Project layout

```
chmt/
  models.py        data structures + project (de)serialization
  kicad_import.py  KiCad pos CSV parser
  chm_import.py    CHM CSV reader (build feeders from a known-good file)
  rotation.py      rotation transform
  assigner.py      auto feeder assignment + library learning
  chm_export.py    CHM CSV writer (the format authority)
  validation.py    pre-export checks
  library.py       persistent JSON library
  gui/             PySide6 UI
data/library.json  persistent library
tests/             rotation + roundtrip + chm_import + reorder tests
```

## Out of scope (for now)

* Panelization (N-up arrays) – the model leaves room to add it; current export
  is single-board (`panel 0,0`).
