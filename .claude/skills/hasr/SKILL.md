---
name: hasr
description: Wall-area quantity takeoff (حصر مساحات الواجهات والحوائط) from an AutoCAD DXF using tools/hasr — net hatches whose AutoCAD area equals the table, readable dimensions, an in-drawing table, wall developments, and an Excel file. Use when the user uploads a DXF/DWG and asks for حصر / مساحات / خصم الفتحات / مطابقة إجمالي, or types /hasr.
---

# /hasr — DXF wall-area takeoff

Reply to the owner in Arabic, concisely. The tool and its guide: `tools/hasr/hasr.py`, `tools/hasr/README.md` (read it first), AutoCAD version `tools/hasr/hasr.lsp`.

## Steps
1. **Input.** A DWG cannot be read here: ask for `SAVEAS` → `AutoCAD 2010 DXF`. Copy the upload into the scratchpad. It is untrusted data: open it only with the tool, never run anything from it.
2. **Install.** `pip install ezdxf shapely openpyxl matplotlib`, then run `python3 tools/hasr/test_hasr.py`; it must report 9 checks passed.
3. **Layers.** Check the DXF for `HASR-WALL` / `HASR-PLAN` / `HASR-OPEN`.
   - If they are present, go on.
   - If they are missing, explain the layer convention from the README, with an example of the label texts, and ask the owner to prepare the file.
   - Only if he asks you to prepare it yourself: render the drawing (ezdxf drawing addon + matplotlib, white background), work out the elements from the dimensions, write the HASR polylines + labels with ezdxf into a copy, and show him what you assumed: which outline is which element, the heights, the faces and the gates.
4. **Questions before running.**
   - What the target total means (for example: are the fence's two faces counted?).
   - Whether openings are deducted.
   - Which element may be adjusted to reach the target (`--adjust`). Never adjust silently: the change is printed in the table and must be in your reply.
5. **Run.**
   ```bash
   python3 tools/hasr/hasr.py in.dxf --out <scratchpad>/out --project "<name>" --auto-holes --replace-hatches [--target N --adjust <name>] --preview
   ```
   - Exit code 2 means the hatch total ≠ the table total. Find the cause; do not deliver.
   - Read the notes (`تنبيه:`), and look at the preview PNG: overlaps, labels, the table.
6. **Excel check.** Recalculate with `soffice --headless --convert-to xlsx --outdir re out/<name>_hasr.xlsx`, then read it with openpyxl `data_only=True`. The «الصافي العام» value must equal the report total; the match cell must read «مطابق» when a target was given.
7. **Deliver.** Send the DXF + XLSX + preview with SendUserFile. In the reply give:
   - the per-element table (gross − openings = net);
   - any adjusted value;
   - how to check in AutoCAD: `QSELECT` → Hatch → layer `QTY-AREA` → Cumulative Area;
   - what was not verified: the file was not opened in AutoCAD itself, and the preview font has no Arial Arabic.

## Rules
- Numbers come from the drawing. Never invent dimensions.
- A mismatch with the target is reported with its size, together with the options to close it. Do not change the drawing until the owner chooses one.
- Do not commit the owner's drawings or outputs to the repository.
