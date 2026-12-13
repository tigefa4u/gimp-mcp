---
name: gimp-mcp
description: Control GIMP 3.2 through the gimp-mcp MCP server to inspect images, edit layers, selections, text, and paths, apply GEGL filters, and export files.
license: GPL-3.0-only
---

# GIMP via gimp-mcp

Use this skill when a task needs real image editing in GIMP 3.2 (not ImageMagick):
layered documents, selections, text, paths, filters, colour management, or format
export. The tools talk to a running GIMP over a local socket; everything is typed
JSON, so prefer the first-class tools over shelling out to GIMP batch scripts.

## Prerequisites

- GIMP 3.2.x (`gimp-3.2`, `gimp`, or the Flatpak app) and Python 3 with PyGObject.
- Install the plug-in: `python3 install.py` (or `python3 install.py --link` while
  developing).
- In GIMP: **Filters → Development → Start MCP Server** (some builds:
  **Tools → Start MCP Server**). It listens on `127.0.0.1:9876`.
- Start the bridge: `python3 gimp_mcp_client.py`, then register that command in
  your MCP client. `GIMP_MCP_PORT` overrides the port.

## Workflow

1. Discover state: `gimp_status`, `gimp_list_images`, `gimp_get_image`,
   `gimp_list_layers`. Image/layer ids come from these results.
2. Create or open: `gimp_create_image`, `gimp_open_file`, or `gimp_load_layer`
   for one layer of a file. `gimp_open_raw` decodes camera raw through
   `rawtherapee-cli`/`darktable-cli` (GIMP's own raw loaders block headless).
3. Edit: layer tools (`gimp_layer_scale`, `gimp_layer_resize`, masks, groups,
   `gimp_set_layer_mode`), drawable tools (`gimp_fill`, `gimp_stroke_item`,
   `gimp_levels`, `gimp_curves`, `gimp_bucket_fill`, `gimp_gradient_fill`,
   `gimp_extract_component`), selections (`gimp_select_rectangle`,
   `gimp_select_by_color`, `gimp_selection_modify`, `gimp_path_to_selection`),
   text (`gimp_create_text_layer`, `gimp_set_text_layout`, `gimp_set_text_markup`),
   and paths (`gimp_create_path`, `gimp_add_path_stroke`, `gimp_path_stroke_layer`).
4. Non-destructive GEGL: `gimp_list_filter_operations`, `gimp_add_filter`,
   `gimp_set_filter_properties`, `gimp_merge_filters`. Filter opacity/blend are
   read-only in GIMP 3.2.
5. Verify with `gimp_get_pixel`/`gimp_histogram` or by exporting; then
   `gimp_export_image` (typed per-format options) or `gimp_save_xcf` for layers.

## Escape hatches

- `gimp_execute_pdb` — any PDB procedure by name with a JSON args object.
- `gimp_call_method` — any GI method on an image/layer/item/channel/path/
  display/context; `kind:id` and `color:#rrggbb` strings resolve to live objects.
- `gimp_run_python` — arbitrary GIMP Python in the plug-in process.

Prefer typed tools: they validate inputs and return structured errors. Use the
escape hatches only for gaps (PDB arrays, interactive-only surfaces) and treat
`run_python` like running code with GIMP's privileges.

## Conventions and pitfalls

- Colours through the API are linear RGBA floats, not sRGB bytes; `#808080`
  round-trips to ~0.216.
- Operations that need a selection say so; run `gimp_select_none` before layer
  transforms that would otherwise act on a floating selection.
- `gimp_get_pixel` reads the unfiltered drawable; filters affect the projection,
  so verify filtered output by exporting.
- Built-in brushes, gradients, and palettes are read-only; create custom ones.
- The socket is unauthenticated on localhost. Never expose the port.
- Tool reference: `docs/TOOLS.md`. Known gaps: `TODO.md` → Known limitations.
