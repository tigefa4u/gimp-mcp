# GIMP-MCP: Integrating GIMP with AI through Model Context Protocol

[![Tests](https://github.com/tigefa4u/gimp-mcp/actions/workflows/tests.yml/badge.svg)](https://github.com/tigefa4u/gimp-mcp/actions/workflows/tests.yml)
[![pre-commit.ci status](https://results.pre-commit.ci/badge/github/tigefa4u/gimp-mcp/feature/gimp-3-compatibility.svg)](https://results.pre-commit.ci/latest/github/tigefa4u/gimp-mcp/feature/gimp-3-compatibility)

**GIMP-MCP** connects the **GNU Image Manipulation Program (GIMP 3.x)** with AI models using the **Model Context Protocol (MCP)**. This integration enables AI assistants (such as Claude, Antigravity, Cursor, and custom MCP clients) to interact directly with GIMP: inspecting open canvases, creating layers, scaling images, applying GEGL filters, executing PDB procedures, and running custom Python scripts in real time.

---

## Table of Contents

- [Features](#features)
- [Prerequisites](#prerequisites)
- [Installation](#installation)
- [Usage](#usage)
  - [1. Start MCP Server in GIMP](#1-start-mcp-server-in-gimp)
  - [2. Run the MCP Client / Bridge](#2-run-the-mcp-client--bridge)
  - [3. Configure in Your AI / MCP Client](#3-configure-in-your-ai--mcp-client)
- [Available MCP Tools](#available-mcp-tools)
- [Agent skill](#agent-skill)
- [Architecture](#architecture)
- [Contributing](#contributing)
- [License](#license)

---

## Features

Plug-in version **0.6.0** — see [CHANGELOG.md](CHANGELOG.md) for the
release history and known gaps.

- **GIMP 3.x Support**: Native GObject Introspection bindings (`gi.repository.Gimp`, `Gegl`, `GLib`, `Gtk`). GIMP 2.10 is not supported.
- **Interactive Control GUI**: When started from GIMP's menu, a lightweight status window appears showing connection state, live activity logs, and a Stop button without blocking or freezing GIMP.
- **Headless & Batch Support**: Can also run headlessly in batch mode or automated workflows using `gimp-console`.
- **1000+ PDB Procedures**: Execute any procedure from GIMP's Procedural Database with automatic type conversion for images, drawables, files, and colors.
- **GEGL Filters**: Apply filters such as Gaussian Blur, Pixelize, Sepia, and more directly to layers.
- **Full Python Scripting**: Execute arbitrary Python snippets inside GIMP's runtime for advanced compositing.
- **Thread-Safe Architecture**: All external socket calls are dispatched onto GIMP's main GLib event loop via `GLib.idle_add`, preventing UI freezes and crashes.

---

## Prerequisites

- **GIMP 3.0+** (tested on GIMP 3.2.6).
- **Python 3.10+** with `PyGObject` installed.
- Required Python dependencies:
  ```bash
  pip install -r requirements.txt
  ```

---

## Installation

### Automatic Installation

Run the provided installation script:

```bash
python3 install.py
```

The installer will:
1. Detect your installed GIMP version (e.g. GIMP 3.2.6).
2. Locate the user plug-ins directory (`~/.config/GIMP/3.2/plug-ins/`).
3. Create the plugin directory structure (`gimp_mcp_server/gimp_mcp_server.py`).
4. Set executable permissions and verify registration with GIMP.

To install as a symbolic link (convenient for development):
```bash
python3 install.py --link
```

### Manual Installation (GIMP 3.x)

1. Create a dedicated subdirectory in your GIMP 3 plug-ins folder:
   ```bash
   mkdir -p ~/.config/GIMP/3.2/plug-ins/gimp_mcp_server
   ```
2. Copy `gimp_mcp_server.py` into that directory:
   ```bash
   cp gimp_mcp_server.py ~/.config/GIMP/3.2/plug-ins/gimp_mcp_server/gimp_mcp_server.py
   chmod +x ~/.config/GIMP/3.2/plug-ins/gimp_mcp_server/gimp_mcp_server.py
   ```
3. Restart GIMP.

---

## Usage

### 1. Start MCP Server in GIMP

1. Open GIMP on your desktop.
2. In the top menu, go to:
   - **Filters** > **Development** > **Start MCP Server**
   *(or **Tools** > **Start MCP Server**)*
3. A small dialog will appear confirming:
   ```
   GIMP MCP Server is active
   Listening on 127.0.0.1:9876
   ```
4. You can keep this window open while working in GIMP. When finished, click **Stop Server** or close the window.

### 2. Run the MCP Client / Bridge

Run the FastMCP bridge process:

```bash
python3 gimp_mcp_client.py
```

By default, it connects to `127.0.0.1:9876`. You can customize the host or port using environment variables:
```bash
GIMP_MCP_PORT=9876 python3 gimp_mcp_client.py
```

### 3. Configure in Your AI / MCP Client

Add GIMP-MCP to your MCP client configuration (e.g., Claude Desktop `claude_desktop_config.json` or Antigravity MCP settings):

```json
{
  "mcpServers": {
    "gimp": {
      "command": "python3",
      "args": ["/home/sugeng/Projects/Github/gimp-mcp/gimp_mcp_client.py"],
      "env": {
        "GIMP_MCP_PORT": "9876"
      }
    }
  }
}
```

---

## Available MCP Tools

The full per-tool reference (239 tools with signatures and descriptions) is
generated into [docs/TOOLS.md](docs/TOOLS.md) by
`python3 tools/generate_tool_reference.py`.

| Tool | Description |
|------|-------------|
| `gimp_status` | Check if GIMP is connected, get GIMP version and open canvas count |
| `gimp_list_images` | List all open images with ID, width, height, and title |
| `gimp_get_image` | Inspect a specific image (or the first open image), its dimensions, and layer tree |
| `gimp_create_image` | Create a new canvas with customizable dimensions and fill color |
| `gimp_list_layers` | List all layers in an image |
| `gimp_create_layer` | Add a new layer with custom dimensions, opacity, and blend mode |
| `gimp_set_layer_visibility` | Toggle visibility of any layer |
| `gimp_set_layer_opacity` | Adjust opacity (0.0 - 100.0) of a layer |
| `gimp_remove_layer` | Delete a layer from an image |
| `gimp_scale_layer` | Scale a single layer to new pixel dimensions |
| `gimp_resize_layer` | Resize a layer and offset its content |
| `gimp_resize_layer_to_image` | Resize a layer to cover the whole canvas |
| `gimp_flip_layer` | Flip a layer horizontally or vertically in place |
| `gimp_rotate_layer` | Rotate a layer 90°, 180°, or 270° |
| `gimp_offset_layer` | Offset a layer's content (transparent, wrap-around, or color fill) |
| `gimp_duplicate_layer` | Duplicate a layer directly above the source |
| `gimp_set_layer_name` | Rename a layer |
| `gimp_add_layer_mask` | Add a white/black/alpha/selection/copy layer mask |
| `gimp_remove_layer_mask` | Remove a layer mask, applying or discarding it |
| `gimp_set_mask_visibility` | Show or hide a layer's mask on the canvas |
| `gimp_set_mask_editing` | Switch the paint target between layer and mask |
| `gimp_raise_layer` | Move a layer up one step, or to the top with `to_end` |
| `gimp_lower_layer` | Move a layer down one step, or to the bottom with `to_end` |
| `gimp_reorder_layer` | Move a layer to an absolute stack position |
| `gimp_add_alpha` | Add an alpha channel to a layer |
| `gimp_remove_alpha` | Flatten a layer to drop its alpha channel |
| `gimp_create_text_layer` | Add a text layer (font, size, color, offsets, position) |
| `gimp_set_text` | Replace a text layer's text; it resizes to fit |
| `gimp_set_text_font` | Change a text layer's font family and size |
| `gimp_set_text_color` | Set a text layer's fill color |
| `gimp_set_text_justification` | Align text: LEFT, CENTER, RIGHT, FILL |
| `gimp_set_text_layout` | Line spacing, letter spacing, indent, language, antialias |
| `gimp_set_text_markup` | Set Pango markup (bold/italic spans) on a text layer |
| `gimp_set_text_outline` | Outline colour, width, antialias, caps, joins, miter |
| `gimp_get_text_info` | Report text, font, size, unit, color, justification, layout, outline, bounds |
| `gimp_list_fonts` | List font identifiers, optionally filtered |
| `gimp_get_colors` / `gimp_set_colors` | Read or set the foreground/background colors |
| `gimp_swap_colors` / `gimp_reset_colors` | Swap or reset to GIMP's default colors |
| `gimp_levels_stretch` / `gimp_extract_component` / `gimp_shadow_buffer` | Auto levels; reduce to one component; merge/free the shadow buffer |
| `gimp_invert` | Invert a layer (sRGB or linear) |
| `gimp_desaturate` | Desaturate with LUMINANCE/LUMA/LIGHTNESS/AVERAGE/VALUE |
| `gimp_brightness_contrast` | Adjust brightness and contrast (−1.0…1.0) |
| `gimp_colorize` | Colorize with hue/saturation/lightness |
| `gimp_posterize` | Reduce to N tonal levels |
| `gimp_threshold` | Threshold between low/high thresholds |
| `gimp_list_channels` | List channels with size, opacity, visibility, mask overlay, color |
| `gimp_create_channel` | Add an empty channel (image-sized by default) |
| `gimp_duplicate_channel` | Copy a channel above the source |
| `gimp_remove_channel` | Delete a channel |
| `gimp_set_channel_properties` | Update a channel's name, opacity, visibility, mask overlay, color |
| `gimp_save_selection_to_channel` | Save the current selection as a channel |
| `gimp_channel_to_selection` | Turn a channel into the image selection |
| `gimp_new_channel_from_component` | Build a channel from RED/GREEN/BLUE/ALPHA/GRAY/INDEXED |
| `gimp_combine_masks` | Combine two channels (REPLACE/ADD/SUBTRACT/INTERSECT + offset) |
| `gimp_create_path` / `gimp_list_paths` / `gimp_delete_path` | Manage vector paths |
| `gimp_add_path_stroke` | Add a polyline stroke (single point starts an extendable stroke) |
| `gimp_add_path_ellipse` | Add an ellipse stroke |
| `gimp_extend_path_stroke` | Extend a stroke with lines or cubic curves |
| `gimp_get_path_info` | Control points, length, and closure per stroke |
| `gimp_copy_path` / `gimp_remove_path_stroke` / `gimp_close_path_stroke` / `gimp_path_stroke_measure` | Duplicate a path; edit and measure strokes |
| `gimp_path_to_selection` | Path → selection (closed strokes only) |
| `gimp_stroke_path` | Paint a path onto a layer with brush and foreground color |
| `gimp_path_from_text_layer` | Glyph outlines of a text layer as a path |
| `gimp_export_path` / `gimp_import_paths` | SVG path export and import |
| `gimp_translate_path_stroke` / `gimp_scale_path_stroke` / `gimp_rotate_path_stroke` | Transform one path stroke |
| `gimp_flip_path_stroke` / `gimp_reverse_path_stroke` | Flip or reverse a stroke's direction |
| `gimp_get_palette` | List a palette's entries (index, name, colour) |
| `gimp_add_palette_entry` / `gimp_set_palette_entry` / `gimp_delete_palette_entry` | Edit palette swatches |
| `gimp_add_guide` / `gimp_list_guides` / `gimp_delete_guide` / `gimp_find_guide` | Manage guides (orientation, position, tolerance search) |
| `gimp_get_grid` / `gimp_set_grid` | Read or set grid style, spacing, offset, and colors |
| `gimp_add_sample_point` / `gimp_list_sample_points` / `gimp_get_sample_point` / `gimp_delete_sample_point` | Manage colour sample points |
| `gimp_get_context` / `gimp_reset_context` | Snapshot or reset the whole paint context |
| `gimp_set_context_options` / `gimp_context_stack` | Opacity, feather, metrics, gradient fill options; push/pop context stack |
| `gimp_set_resource` | Select a brush, pattern, gradient, palette, font, or dynamics |
| `gimp_list_resources` | List resource names, filterable |
| `gimp_set_sample_options` | Sampling threshold, merged, criterion, transparency |
| `gimp_set_interpolation` | NONE / LINEAR / CUBIC / NOHALO / LOHALO |
| `gimp_set_line_options` | Line width, cap, join, miter limit |
| `gimp_set_brush_options` | Brush size, hardness, spacing, angle, aspect ratio, force |
| `gimp_get_image_resolution` / `gimp_set_image_resolution` | Print resolution (DPI) and unit |
| `gimp_resize_image_to_layers` | Shrink the canvas to the layer bounds |
| `gimp_convert_image_mode` | RGB / GRAY / INDEXED (dither, palette, colours) |
| `gimp_set_image_precision` | U8/U16/U32/HALF/FLOAT/DOUBLE with linearity |
| `gimp_get_image_thumbnail` | Base64 PNG thumbnail with dimensions |
| `gimp_apply_image_policy` / `gimp_clean_image` / `gimp_image_tattoo_state` | EXIF rotation and profile policies; dirty-count reset; tattoo counter |
| `gimp_set_image_file` / `gimp_set_component` / `gimp_set_frozen` | Mark Save's target; toggle image components; freeze layer/path/channel lists |
| `gimp_undo_group_start` / `gimp_undo_group_end` | Collapse edits into one undo step |
| `gimp_set_undo_enabled` | Enable/disable the image undo stack |
| `gimp_set_undo_frozen` | Freeze/thaw undo recording (nestable) |
| `gimp_get_selected_layers` / `gimp_set_selected_layers` | Read or set the layer selection |
| `gimp_list_load_formats` | List the 91 file loaders |
| `gimp_open_raw` | Decode a camera raw via rawtherapee-cli/darktable-cli, then load |
| `gimp_load_layer` / `gimp_load_layers` | Load a file as one layer / all its layers |
| `gimp_save_xcf` | Save a layered XCF (records it as the native file) |
| `gimp_get_image_file` | Native and exported file paths with existence checks |
| `gimp_get_image_metadata` / `gimp_set_image_comment` | Metadata summary; set the image comment |
| `gimp_list_filters` | Layers' non-destructive GEGL filters |
| `gimp_list_filter_operations` | Available GEGL operations (filterable) |
| `gimp_get_filter_options` | A filter's properties with types and defaults |
| `gimp_add_filter` | Attach a non-destructive filter with properties |
| `gimp_remove_filter` / `gimp_set_filter_visibility` | Remove or bypass a filter |
| `gimp_set_filter_properties` | Change an attached filter's settings |
| `gimp_merge_filters` | Bake the whole filter stack |
| `gimp_select_polygon` | Create a polygon selection from `[x, y]` points, with optional feather |
| `gimp_select_freehand` | Create a freehand selection with optional path smoothing |
| `gimp_select_foreground` | Extract a foreground selection from a trimap layer |
| `gimp_select_rectangle` | Select a rectangle (REPLACE/ADD/SUBTRACT/INTERSECT, optional feather) |
| `gimp_select_ellipse` | Select an ellipse inside a bounding box |
| `gimp_select_round_rectangle` | Select a rectangle with rounded corners |
| `gimp_select_contiguous` | Fuzzy-select the connected region at a point |
| `gimp_select_all` | Select the whole canvas |
| `gimp_select_by_color` | Select pixels matching a color, with a tolerance threshold |
| `gimp_modify_selection` | Grow, shrink, border, or feather the current selection |
| `gimp_select_none` | Clear the current selection |
| `gimp_invert_selection` | Invert the current selection |
| `gimp_clear_selection` | Clear pixels inside the selection on a layer |
| `gimp_fill` | Fill a layer with a color, honoring the current selection |
| `gimp_fill_polygon` | Draw a filled polygon in one call (select the points, then fill) |
| `gimp_stroke_selection` | Outline the current selection with a colored line |
| `gimp_crop_to_selection` | Crop the image to the selection bounds |
| `gimp_autocrop` | Crop the image to a layer's visible pixels, with optional margin |
| `gimp_resize_canvas` | Resize the canvas and move layers by an offset |
| `gimp_scale_image` | Scale the whole image to new pixel dimensions |
| `gimp_flatten_image` | Merge every visible layer into one |
| `gimp_merge_visible_layers` | Flatten visible layers with a chosen merge type |
| `gimp_merge_down` | Merge a layer into the one below |
| `gimp_create_group` | Create an empty layer group at a stack position |
| `gimp_insert_layer_into_group` | Move an existing layer into a group |
| `gimp_set_group_expanded` | Collapse or expand a group in the layer list |
| `gimp_merge_group` | Merge a group's children into one layer (keeps the image's other layers) |
| `gimp_set_layer_locks` | Set alpha, content, position, or visibility locks on a layer |
| `gimp_set_parasite` | Attach a parasite to an image or item (text, int list, or base64) |
| `gimp_get_parasite` | Read a parasite's flags and data (bytes, base64, UTF-8 text) |
| `gimp_list_parasites` | List parasites on an image or item |
| `gimp_delete_parasite` | Detach a parasite |
| `gimp_get_color_profile` | Report embedded and effective colour profiles |
| `gimp_set_color_profile` | Assign an ICC profile from a file or builtin (srgb/adobe/linear) |
| `gimp_convert_color_profile` | Convert pixels to another profile with an intent and BPC |
| `gimp_export_color_profile` | Write an image's ICC profile to a file |
| `gimp_get_simulation` | Report the soft-proof simulation profile, intent, and BPC |
| `gimp_set_simulation` | Set or clear the soft-proof simulation |
| `gimp_copy` | Copy a layer selection (or the whole visible image) to the clipboard |
| `gimp_cut` | Cut the selection out of a layer into the clipboard |
| `gimp_paste` | Paste the clipboard as a new layer, anchored by default |
| `gimp_paste_as_new_image` | Paste the clipboard into a new image |
| `gimp_get_selection_value` / `gimp_cut_to_buffer` | Per-pixel selection coverage; cut into a named buffer |
| `gimp_copy_visible` / `gimp_copy_visible_to_buffer` / `gimp_pick_layer` | Copy merged projection; find the layer visible at a point |
| `gimp_copy_to_buffer` | Copy into a named buffer (GIMP suffixes duplicate names) |
| `gimp_paste_from_buffer` | Paste a named buffer into a layer |
| `gimp_list_buffers` | List named buffers |
| `gimp_get_buffer` / `gimp_image_palette` | Buffer dimensions/type; read or replace an indexed image's colormap |
| `gimp_rename_buffer` | Rename a named buffer |
| `gimp_delete_buffer` | Delete a named buffer |
| `gimp_duplicate_image` | Duplicate a whole image into a new view |
| `gimp_close_image` | Close an image the server opened (user-opened tabs must be closed in GIMP) |
| `gimp_open_file` | Open an existing image file from disk |
| `gimp_save_image` | Save/export image to PNG, JPEG, TIFF, or XCF |
| `gimp_export_image` | Export with explicit format options (compression, quality, …) |
| `gimp_list_export_formats` | List every export format and its PDB procedure |
| `gimp_get_export_options` | Inspect a format's options, types, and defaults |
| `gimp_export_selection` | Export only the selected area to a file |
| `gimp_format_info` | Report a format's MIME types, extensions, and procedures |
| `gimp_link_layer_new` | Link an external image file as a link layer |
| `gimp_link_layer_get` | Report a link layer's file, MIME type, and file existence |
| `gimp_link_layer_set_file` | Point a link layer at a different file |
| `gimp_get_floating_selection` | Report the floating selection and its attached drawable |
| `gimp_anchor_floating_selection` | Anchor a floating selection into its target |
| `gimp_remove_floating_selection` | Discard a floating selection |
| `gimp_levels` | Colour levels: input/output ranges and gamma |
| `gimp_curves` | Curves by spline points or 256 explicit samples |
| `gimp_hue_saturation` | Hue offset, lightness, saturation per hue range |
| `gimp_color_balance` | Colour balance for shadows, midtones, or highlights |
| `gimp_equalize` | Equalize a layer's histogram |
| `gimp_shadows_highlights` | Lighten shadows / recover highlights |
| `gimp_get_pixel` | Read one pixel as linear RGBA floats |
| `gimp_set_pixel` | Write one pixel |
| `gimp_histogram` | Histogram statistics for a channel |
| `gimp_stroke_item` | Stroke an item's outline (e.g. a path) onto a layer |
| `gimp_bucket_fill` | Seed-fill a contiguous region with a fill type |
| `gimp_gradient_fill` | Fill a layer with a gradient |
| `gimp_vector_layer_new` | Create a vector layer from a path |
| `gimp_get_vector_layer` | Report a vector layer's fill and stroke settings |
| `gimp_set_vector_fill` | Set a vector layer's fill colour/enabled state |
| `gimp_set_vector_stroke` | Stroke colour, width + unit, caps/joins, miter, dash pattern/offset |
| `gimp_refresh_vector_layer` | Re-render a vector layer after its path changes |
| `gimp_paint` | Paint a stroke with paintbrush, pencil, eraser, airbrush, smudge, convolve, clone, or heal |
| `gimp_progress` | Drive GIMP's progress indicator (init/update/pulse/text/end) |
| `gimp_message` | Show a message through GIMP's message handler |
| `gimp_message_handler` | Get or set the message handler (console / error console / message box) |
| `gimp_present_display` | Bring an image's display window to the front |
| `gimp_list_help_topics` | List GIMP's help topics |
| `gimp_create_palette` | Create an empty palette resource |
| `gimp_rename_palette` | Rename a palette resource |
| `gimp_delete_palette` | Delete a palette resource |
| `gimp_rename_resource` | Rename a palette/brush/gradient/pattern/font |
| `gimp_delete_resource` | Delete a palette/brush/gradient/pattern/font |
| `gimp_set_palette_columns` / `gimp_export_palette` | Palette display columns; write CSS/Java/PHP/Python/text |
| `gimp_get_brush` / `gimp_set_brush` / `gimp_create_brush` | Inspect and edit generated brush shape, radius, spikes, hardness, aspect, angle, spacing |
| `gimp_get_gradient_segments` / `gimp_set_gradient_segment` | Read and edit gradient segment positions, endpoint colours, colour model, blending |
| `gimp_gradient_segment_op` | Segment-range ops: delete, flip, move, replicate, split, blend, redistribute, set enums |
| `gimp_get_gradient_samples` | Uniform or per-position gradient colour samples |
| `gimp_refresh_resources` | Rescan brush/pattern/gradient/palette/font/dynamics resources |
| `gimp_get_item_info` | Type, parent, children, locks, colour tag, tattoo, parasites of any item |
| `gimp_color_out_of_gamut` | Check a colour or pixel against a profile's gamut |
| `gimp_layer_from_visible` | Create a layer from the visible projection |
| `gimp_layer_from_drawable` | Copy a drawable into a new layer |
| `gimp_get_layer_thumbnail` | Render a layer thumbnail as base64 PNG |
| `gimp_get_layer_bounds` | Report a layer's size, offsets, and content bounds |
| `gimp_translate_selection` | Move the selection by an integer offset |
| `gimp_align_layer` | Align a layer to the canvas (left/center/right, top/middle/bottom) |
| `gimp_paint_method` | Get or set the paint method and stroke method (LINE/PAINT_METHOD) |
| `gimp_line_dash` | Get or set the line dash pattern and offset |
| `gimp_transform_options` | Get or set transform direction and resize mode |
| `gimp_dynamics` | Get or set brush dynamics and paint fade options |
| `gimp_transform_shear` | Shear a layer horizontally or vertically |
| `gimp_transform_matrix` | Apply a 3×3 transform matrix to a layer |
| `gimp_transform_2d` | Scale/rotate a layer about a source point |
| `gimp_transform_perspective` | Apply a perspective transform from 4 corner pairs |
| `gimp_set_tattoo` | Set an item's permanent tattoo identifier |
| `gimp_selection_sharpen` | Sharpen the selection mask (drop anti-aliasing) |
| `gimp_selection_flood` | Fill holes in the selection mask |
| `gimp_set_dither_matrix` | Set/reset the dither matrix for indexed conversions |
| `gimp_set_text_advanced` | Set hint style, outline dash offset, or outline direction |
| `gimp_get_channel_info` | Channel attributes (tag, tattoo, type) plus a PNG thumbnail |
| `gimp_set_channel_color_tag` | Set a channel's colour tag |
| `gimp_set_layer_color_tag` | Set a layer's colour tag |
| `gimp_set_layer_mode` | Set blend mode, composite mode, and composite/blend colour space |
| `gimp_pick_color` | Sample a colour from the image |
| `gimp_context_save` | Snapshot the full tool context (colours, resources, paint, sampling) |
| `gimp_context_restore` | Restore a context snapshot, reporting partial failures |
| `gimp_get_selected_items` | Report selected layer/channel/path/drawable ids |
| `gimp_set_selected_items` | Select channels and/or paths by id |
| `gimp_get_metadata` | Read EXIF/IPTC/XMP tags, a tag value, or the metadata XML |
| `gimp_save_metadata` | Write image metadata as XML |
| `gimp_load_metadata` | Apply metadata XML from a file |
| `gimp_set_metadata_tag` | Set an EXIF/IPTC/XMP tag (string or long) |
| `gimp_clear_metadata_tag` | Remove a metadata tag |
| `gimp_move_guide` | Move a guide by recreating it at a new position |
| `gimp_rasterize_text_layer` | Bake a text layer into a plain raster layer (glyphs only) |
| `gimp_get_layer_mask` | Report a layer's mask id and geometry for drawable edits |
| `gimp_apply_filter` | Apply GEGL filters (e.g. `gegl:gaussian-blur`, `gegl:sepia`) |
| `gimp_execute_pdb` | Execute any of the 1,000+ GIMP Procedural Database (PDB) commands |
| `gimp_search_pdb` | Search available PDB procedures by keyword |
| `gimp_get_pdb_info` | Inspect procedure documentation, input arguments, and return types |
| `gimp_run_python` | Run arbitrary Python code directly inside GIMP's runtime environment |
| `gimp_call_method` | Call any GI method on an image/layer/context, with Python lists and `kind:id`/`color:#rrggbb` refs |
| `gimp_refresh_display` | Force GIMP to redraw and flush display changes to screen |

---

## Agent skill

The repository is an installable [agent skill](https://www.skills.sh/docs) — the
instructions live in `skills/gimp-mcp/SKILL.md`, which the CLI discovers through
the standard `skills/<name>/SKILL.md` layout:

```bash
npx skills add tigefa4u/gimp-mcp            # pick agents/skills interactively
npx skills add tigefa4u/gimp-mcp --skill gimp-mcp -a claude-code
```

The skill covers the install/start sequence, the tool families, the
`execute_pdb`/`call_method`/`run_python` escape hatches, and the API's linear
colour and selection pitfalls. It installs instructions only; GIMP and the
plug-in still come from the steps above.

## Architecture

```
+------------------------------------+        +----------------------------------------+
|             AI Client              |        |                  GIMP                  |
| (Claude Desktop, Antigravity, etc) |        |                                        |
+-----------------+------------------+        |  +----------------------------------+  |
                  |                           |  |      gimp_mcp_server Plugin      |  |
                  | MCP Protocol (stdio)      |  |  (Filters > Dev > Start Server)  |  |
                  v                           |  |                                  |  |
+------------------------------------+        |  |  +----------------------------+  |  |
|         gimp_mcp_client.py         |        |  |  | TCP Socket Server (:9876)  |  |  |
|              (FastMCP)             |        |  |  +-------------+--------------+  |  |
+-----------------+------------------+        |  +----------------|-----------------+  |
                  |                           |                   |                    |
                  | TCP Socket (JSON lines)   |                   | GLib.idle_add      |
                  +--------------------------->-------------------+                    |
                                              |                   v                    |
                                              |       GIMP Main UI & PDB Core          |
                                              |        (Thread-Safe Execution)         |
                                              +----------------------------------------+
```

---

## Contributing

Contributions to GIMP-MCP are welcome! Whether you are fixing bugs, improving GIMP 3.x API coverage, adding new MCP tools, or updating documentation, here is how you can contribute:

### Development Setup

1. **Fork and clone the repository**:
   ```bash
   git clone https://github.com/<your-username>/gimp-mcp.git
   cd gimp-mcp
   ```

2. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

3. **Install the plugin in development (symlink) mode**:
   Using the `--link` flag links your working copy directly into GIMP's plug-ins directory so any code edits in `gimp_mcp_server.py` take effect immediately without having to re-copy:
   ```bash
   python3 install.py --link
   ```

### Development & Testing

1. **Test plug-in registration**:
   Verify that GIMP indexes the plugin without errors:
   ```bash
   gimp-console -c --batch-interpreter python-fu-eval -b "pass" --quit
   ```

2. **Run the headless smoke test** (60 checks in a few seconds):
   It starts its own isolated GIMP (`--new-instance`, no GUI, port 9877), exercises
   image creation, fills, selections, layers/masks, export options, and the
   `execute_pdb`/`call_method` escape hatches, asserts rendered pixels when Pillow is
   installed, then shuts the instance down. It never touches a GIMP session you are
   working in.
   ```bash
   python3 install.py                      # the test runs the installed plug-in
   python3 tests/headless_smoke.py --start
   ```
   Against an already running bridge (leaves that instance up):
   ```bash
   python3 tests/headless_smoke.py --port 9876
   ```
   `--keep` leaves a started instance running; `--gimp <path>` picks a specific binary.
   A mise task wraps the common case: `mise run test`.

   The client-side resilience suite runs without GIMP: `mise run test-client`.
   Lint runs the same hooks as pre-commit.ci: `mise run lint`
   (`uvx pre-commit run --all-files`), and `mise run lint-update` bumps hook
   revisions. `ruff.toml` limits ruff to correctness rules (E4/E7/E9, F, and
   bugbear B006/B008/B017); E402 is ignored for the server because
   `gi.require_version()` must run before the `gi.repository` imports. The `ci:`
   block in `.pre-commit-config.yaml` enables PR autofixes and monthly hook
   updates on pre-commit.ci.

   GitHub Actions runs the same suite on `ubuntu-26.04`. Because the 26.04
   archive ships GIMP 3.2.2, the job installs GIMP **3.2.8** from
   `ppa:ubuntuhandbook1/gimp-3` and starts the runner with
   `--gimp "$(command -v gimp)"`; Ubuntu exposes the binary as `gimp`, not
   `gimp-3.2`.

3. **Run the FastMCP bridge**:
   ```bash
   python3 gimp_mcp_client.py
   ```

4. **Verify socket communication by hand**:
   With GIMP running (or using `gimp-console` in batch mode), send a command line to the
   bridge and read the JSON reply: `printf '{"command":"ping"}\n' | nc 127.0.0.1 9876`

### Submitting Changes

1. **Create a feature branch**:
   ```bash
   git checkout -b feature/your-feature-name
   ```

2. **Commit your changes**:
   Make sure commit messages are descriptive and concise:
   ```bash
   git commit -m "Add feature: your feature description"
   ```

3. **Push to your fork**:
   ```bash
   git push origin feature/your-feature-name
   ```

4. **Submit a Pull Request**:
   Describe the problem you are solving, the changes made, and steps to test.

---

## Timeouts and errors

- The bridge enforces a **60 s** wait for GIMP's main loop per command; a
  command that misses it returns `code: "TIMEOUT"`.
- The client socket timeout is **90 s** by default (margin above the server
  guard) and can be raised for long Python/PDB work with `GIMP_MCP_TIMEOUT`
  (seconds). A client timeout never retries the command, because it may have
  already executed.
- A read-only command (list/get/probe) that loses the connection before a
  response is retried **once**; mutating commands are never retried, because
  they may have already executed. `python3 tests/test_client_resilience.py`
  covers both paths with a fake bridge.
- Error responses carry a `code`: `INVALID_REQUEST`, `UNKNOWN_COMMAND`,
  `TIMEOUT`, `TOOL_ERROR` (a validated handler refused the request;
  `message` is the human-readable reason), or `INTERNAL_ERROR` (unexpected
  exception, with `error_type` and `traceback`).

## Security

- `gimp_run_python`, `gimp_call_method`, and `gimp_execute_pdb` execute
  arbitrary code with the user's privileges. Treat the MCP server as a local
  automation surface for a GIMP you are driving yourself.
- The bridge listens on `127.0.0.1` only and has **no authentication**: any
  local process that can connect can drive GIMP (write files, run Python).
  Do not expose the port through a tunnel, container port mapping, or firewall
  rule.
- The server picks port 9876 by default; `GIMP_MCP_PORT` changes it on both
  sides. Test instances use 9877 so they never touch a live session.

---

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.
