# gimp-mcp TODO

Status as of GIMP 3.2.8: **290 first-class MCP tools** and **1,031 PDB procedures**.
Everything below is **not yet a first-class tool**. Many gaps are already reachable
through `gimp_execute_pdb` or `gimp_run_python`, subject to the limitations in
[Infrastructure](#infrastructure) and [Known limitations](#known-limitations).

- [x] = implemented as a typed MCP tool
- [ ] = not implemented as a first-class MCP tool

## Current first-class tools

```
status, list_images, get_image, create_image, list_layers, create_layer,
set_layer_visibility, set_layer_opacity, remove_layer, layer_scale,
layer_resize, layer_resize_to_image, layer_flip, layer_rotate, layer_offset,
layer_duplicate, layer_set_name, layer_add_mask, layer_remove_mask,
layer_mask_show, layer_mask_edit, layer_raise, layer_lower, layer_reorder,
layer_add_alpha, layer_remove_alpha, layer_set_locks,
group_create, group_insert_layer, group_set_expanded, group_merge,
copy, cut, cut_to_buffer, paste, paste_as_new_image, copy_visible, copy_visible_to_buffer,
buffer_copy, buffer_paste, buffer_list, buffer_get, buffer_rename, buffer_delete,
text_layer_new, text_set, text_set_font, text_set_color,
text_set_justification, text_set_layout, text_set_markup, text_set_outline, text_info, list_fonts,
get_colors, set_colors, swap_colors, reset_colors,
invert, desaturate, brightness_contrast, colorize, posterize, threshold,
levels_stretch, extract_component, shadow_buffer,
list_channels, create_channel, duplicate_channel, remove_channel,
set_channel_properties, save_selection_to_channel, channel_to_selection,
new_channel_from_component, combine_masks,
path_create, list_paths, path_delete, path_copy, path_add_stroke, path_add_ellipse,
path_remove_stroke, path_close_stroke, path_stroke_measure,
path_extend_stroke, path_info, path_to_selection, path_stroke_layer,
path_from_text_layer, path_export, path_import,
path_translate_stroke, path_scale_stroke, path_rotate_stroke,
path_flip_stroke, path_reverse_stroke,
guide_add, guide_list, guide_delete, guide_find, grid_get, grid_set,
sample_add, sample_list, sample_get, sample_delete,
context_get, context_reset, context_options, context_stack,
set_resource, list_resources,
palette_get, palette_entry_add, palette_entry_set, palette_entry_delete,
set_sample_options, set_interpolation, set_line_options, set_brush_options,
image_resolution_get, image_resolution_set, image_file_set,
image_component, image_frozen, image_resize_to_layers,
image_convert_mode, image_set_precision, image_thumbnail, image_palette,
image_policy, image_clean, image_tattoo,
undo_group_start, undo_group_end, undo_enable, undo_frozen,
selected_layers_get, selected_layers_set,
list_load_formats, load_layer, load_layers, open_raw, save_xcf,
image_file_get, image_metadata_get, image_comment_set,
parasite_set, parasite_get, parasite_list, parasite_delete,
color_profile_get, color_profile_set, color_profile_convert, color_profile_export,
simulation_get, simulation_set,
list_filters, list_filter_operations, filter_options, filter_add,
filter_remove, filter_set_visible, filter_set_properties, filter_merge,
select_polygon, select_freehand, select_foreground, select_rectangle,
select_ellipse, select_round_rectangle, select_all, select_by_color,
select_contiguous, selection_modify, selection_value, select_none,
invert_selection, clear_selection, fill, fill_polygon, stroke_selection,
crop_to_selection, autocrop, resize_canvas, scale_image, flatten_image,
merge_visible_layers, merge_down, duplicate_image, close_image,
open_file, save_image, export_image, export_selection, list_export_formats,
get_export_options, format_info,
apply_filter, link_layer_new, link_layer_get, link_layer_set_file,
floating_sel_get, floating_sel_anchor, floating_sel_remove,
levels, curves, hue_saturation, color_balance, equalize, shadows_highlights,
get_pixel, set_pixel, histogram,
stroke_item, bucket_fill, gradient_fill,
vector_layer_new, vector_layer_get, vector_layer_set_fill,
vector_layer_set_stroke, vector_layer_refresh, paint,
progress, message, message_handler, display_present, help_topics,
palette_create, palette_rename, palette_delete, palette_columns, palette_export,
resource_rename, resource_delete,
resource_refresh, item_info, color_out_of_gamut,
gradient_segments, set_gradient_segment, gradient_segment_op, gradient_samples,
brush_get, brush_set, brush_new,
layer_from_visible, layer_from_drawable, layer_thumbnail, layer_bounds,
selection_translate, align_layer,
paint_method, line_dash, transform_options, dynamics,
transform_shear, transform_matrix, transform_2d, transform_perspective, set_tattoo,
selection_sharpen, selection_flood, set_dither_matrix,
text_set_advanced, channel_info, set_channel_color_tag, set_layer_color_tag,
set_layer_mode, pick_color, pick_layer,
context_save, context_restore, selected_items_get, selected_items_set,
metadata_get, metadata_save, metadata_load, metadata_set_tag, metadata_clear_tag,
move_guide, get_layer_mask, rasterize_text_layer,
execute_pdb, search_pdb, get_pdb_info, run_python, refresh_display,
call_method, call_api
```

The deliberate escape hatches are `gimp_execute_pdb` (any PDB procedure),
`gimp_call_method` (any GI method on an image/layer/item/context, with Python
sequences and `kind:id`/`color:#rrggbb` references), and `gimp_run_python` (any
GIMP Python API). They do not replace validated, discoverable, crash-resistant
first-class tools.

## TODO

### 1. Image lifecycle and transforms

- [x] Scale image (`gimp-image-scale`)
- [x] Resize image / print size (`gimp-image-resize`, exposed as `resize_canvas`)
- [x] Set/get resolution and unit (`gimp_get_image_resolution`, `gimp_set_image_resolution`; image units accept INCH/MM/POINT only — PIXEL/PERCENT are rejected, and the applied unit is verified by readback)
- [x] Duplicate image
- [x] Close/delete image (`gimp_close_image`: deletes the displays the server created first; user-opened tabs cannot be closed through the PDB)
- [x] Flatten image (`gimp-image-flatten`)
- [x] Merge visible layers (`gimp-image-merge-visible-layers`)
- [x] Resize image to layers/content (`gimp_resize_image_to_layers`)
- [x] Convert color mode: RGB, grayscale, indexed (`gimp_convert_image_mode`) and the indexed image colormap (`gimp_image_palette`: read the palette; copy a named palette in; `set_palette` only works on indexed images)
- [x] Set precision (`gimp_set_image_precision`)
- [x] Dither matrix (`gimp_set_dither_matrix`; values 1-255, 0×0 resets)
- [x] Assign/convert colour profile from a file or builtin (`gimp_set_color_profile`, `gimp_convert_color_profile`, `gimp_export_color_profile`, `gimp_get_color_profile`)
- [x] Soft-proof simulation profile, intent, and black-point compensation (`gimp_get_simulation`, `gimp_set_simulation`)
- [x] Exported-file lookup (`gimp_get_image_file`) and path marking (`gimp_set_image_file`; sets Save's target without writing)
- [x] Image status in `gimp_get_image`: name, dirty flag, tattoo state, base type/precision (int + name), unit, resolution, XCF/imported/exported paths, and per-component active/visible (`gimp_set_component`)
- [x] Dirty-count reset (`gimp_clean_image`: `gimp-image-clean-all`; it does NOT save)
- [x] Parasites: attach/read/list/detach on images and items (`gimp_set_parasite`, `gimp_get_parasite`, `gimp_list_parasites`, `gimp_delete_parasite`; data as text, signed byte list, or base64)
- [x] Image thumbnails as base64 PNG (`gimp_get_image_thumbnail`, GdkPixbuf)
- [x] Layer/path/channel list freeze/thaw (`gimp_set_frozen`)
- [x] Undo groups, enable/disable, and freeze/thaw (`gimp_undo_group_start`, `gimp_undo_group_end`, `gimp_set_undo_enabled`, `gimp_set_undo_frozen`; freeze nests, thaw balances)
- [ ] Redo — verified: no PDB procedure name contains `redo` (1,031 names swept), and `Gimp.Image` has no redo method
- [x] Selected layers getters/setters (`gimp_get_selected_layers`, `gimp_set_selected_layers`)
- [x] Selected channel/path/drawable getters and channel/path setters (`gimp_get_selected_items`, `gimp_set_selected_items`; layers have their own tools)
- [x] Image colour picker (`gimp_pick_color`) and the default new-layer mode reported by `gimp_get_image`; the default layer *name* has no API and the mode is read-only
- [x] Item ordering (`raise`/`lower` one step or `to_end=True` for top/bottom, `reorder-item` by position, position lookup)
- [x] Import policies (`gimp_apply_image_policy`: EXIF orientation and colour-profile conversion, non-interactive) and image tattoo state (`gimp_image_tattoo_state`)
- [x] Import/export paths from file (`gimp_import_paths`, `gimp_export_path`)

### 2. Layers and items

- [x] Scale layer (`gimp-layer-scale`)
- [x] Resize layer / resize to image size (`gimp-layer-resize`, `gimp-layer-resize-to-image-size`)
- [x] Rotate/flip/offset layer (`gimp-item-transform-rotate-simple`, `-flip-simple`, `gimp-drawable-offset`)
- [x] Shear, matrix, 2D, and perspective transforms (`gimp_transform_shear`, `gimp_transform_matrix`, `gimp_transform_2d`, `gimp_transform_perspective`); they refuse an active selection like flip/rotate
- [x] Layer masks: create, add, remove, apply or discard
- [x] Edit/show layer masks (`gimp_set_mask_editing`, `gimp_set_mask_visibility`)
- [x] Mask from channel: compose `gimp_channel_to_selection` + `gimp_add_layer_mask(mask_type="SELECTION")` — GIMP 3.2 has no direct channel→mask call (`gimp-layer-create-mask` takes only the mask type)
- [x] Layer groups: create, insert layers, merge, expand/collapse (`gimp_create_group`, `gimp_insert_layer_into_group`, `gimp_merge_group`, `gimp_set_group_expanded`); `layer_info` reports `is_group`, `expanded`, `children`, and `parent_id`
- [x] Duplicate layer
- [x] New layer from drawable or visible (`gimp_layer_from_drawable`, `gimp_layer_from_visible`); a mask is a drawable, so the same call copies one
- [x] Merge down (merge a layer into the one below)
- [x] Merge group (`gimp_merge_group`; the image's other layers are kept)
- [x] Set layer name
- [x] Layer colour tag, tattoo, blend mode, composite mode, and composite/blend colour space (`gimp_set_layer_color_tag`, `gimp_set_tattoo`, `gimp_set_layer_mode`)
- [x] Locks: alpha, content, position, visibility (`gimp_set_layer_locks`; reported per layer in `layer_info`)
- [x] Add/remove alpha channel (`gimp_add_alpha`, `gimp_remove_alpha`)
- [x] Link layers (GIMP 3.2): create, set/get file, MIME type (`gimp_link_layer_new`, `gimp_link_layer_get`, `gimp_link_layer_set_file`)
- [x] Vector layers (GIMP 3.2): create from a path, fill/stroke settings, refresh (`gimp_vector_layer_new`, `gimp_get_vector_layer`, `gimp_set_vector_fill`, `gimp_set_vector_stroke`, `gimp_refresh_vector_layer`)
- [x] Floating selection: get, anchor, remove (`gimp_get_floating_selection`, `gimp_anchor_floating_selection`, `gimp_remove_floating_selection`); promote-to-layer already happens in `gimp_paste`, and `Gimp.floating_sel_attach` is not exposed as a separate tool
- [x] Align a layer to the canvas (`gimp_align_layer`: left/center/right, top/middle/bottom); crop-layer-to-selection has no API in 3.2 (`Drawable` has no crop and `Layer.resize` only reshapes the box)
- [x] Layer thumbnail and bounds (`gimp_get_layer_thumbnail`, `gimp_get_layer_bounds`)
- [x] Layer filters via the generic filter tools (`gimp_list_filters`/`gimp_remove_filter`/`gimp_merge_filters` take any layer; opacity stays read-only)
- [x] Item visibility/name/parent/children/position/lock/parasite helpers (`gimp_get_item_info` works for layers, channels, and paths and now reports the tree position; `layer_info`/`channel_info` remain the detailed views)
- [x] Pick the layer visible at a coordinate (`gimp_pick_layer`, `Image.pick_correlate_layer`; transparent areas fall through to the layer below)

### 3. Drawables and painting

- [x] Fill with foreground/background/pattern/white/transparent and an explicit color (`gimp-drawable-edit-fill`)
- [x] Stroke selection (`gimp-drawable-edit-stroke-selection`)
- [x] Stroke item, bucket fill, and gradient fill (`gimp_stroke_item`, `gimp_bucket_fill`, `gimp_gradient_fill`); bucket fill rejects a fully transparent seed
- [x] Copy the merged visible projection to the clipboard or a named buffer (`gimp_copy_visible`, `gimp_copy_visible_to_buffer`)
- [x] Edit copy/cut/paste, paste as new image, named buffers (`gimp_copy`, `gimp_cut`, `gimp_paste`, `gimp_paste_as_new_image`, `gimp_copy_to_buffer`, `gimp_paste_from_buffer`, `gimp_list_buffers`, `gimp_rename_buffer`, `gimp_delete_buffer`); paste creates a layer, so paste-as-new-layer and paste-as-new-image are covered
- [x] Invert, brightness/contrast, colorize, desaturate, posterize, threshold, auto levels (`gimp_levels_stretch`), and component extraction (`gimp_extract_component`: reduce a drawable to RED/GREEN/BLUE/GRAY/INDEXED/ALPHA in place, optional invert/linear)
- [x] Levels, curves, hue/saturation, colour balance, equalize, shadows/highlights (`gimp_levels`, `gimp_curves`, `gimp_hue_saturation`, `gimp_color_balance`, `gimp_equalize`, `gimp_shadows_highlights`)
- [x] Get/set pixel and histogram statistics (`gimp_get_pixel`, `gimp_set_pixel`, `gimp_histogram`); image thumbnails are `gimp_get_image_thumbnail`
- [x] GEGL filter chain: list, list operations, config options, add, remove, visibility, properties, merge (`gimp_list_filters`, `gimp_list_filter_operations`, `gimp_get_filter_options`, `gimp_add_filter`, `gimp_remove_filter`, `gimp_set_filter_visibility`, `gimp_set_filter_properties`, `gimp_merge_filters`)
- [ ] Filter opacity and blend mode (read-only in GIMP 3.2; the GI setters silently no-op)
- [x] Drawable shadow buffer merge/free (`gimp_shadow_buffer`: `merge_shadow`/`free_shadow`; the buffer itself is a `Gegl.Buffer`, not a `GimpDrawable`, and `get_shadow_buffer()` always returns one)
- [x] Paint tools via `gimp_paint`: paintbrush, pencil, eraser, airbrush, smudge, convolve (blur/sharpen), clone, heal (pressure, fade-out, hardness, clone type). GIMP 3.2 exposes no GI paint entry for ink, mypaint brush, dodge, or burn
- [x] Read/write/edit selection masks and channels as drawables (mask and channel ids work with `gimp_get_pixel`, `gimp_set_pixel`, and `gimp_fill`; verified in the suite)

### 4. Selections

- [x] Rectangle, ellipse, and rounded rectangle selection
- [x] Select all, select by color, and contiguous/fuzzy select
- [x] Grow, shrink, border, and feather selection
- [x] Sharpen and flood selection (`gimp_selection_sharpen`, `gimp_selection_flood`)
- [x] Save/load selection to channel (`gimp_save_selection_to_channel`, `gimp_channel_to_selection`)
- [x] Selection from a channel; channel from a selection
- [x] Path to selection (`gimp_path_to_selection`); selection→path is not exposed by GIMP 3.2 (see the Paths section)
- [x] Translate the selection (`gimp_translate_selection`); its bounds are reported by the selection tools and by the translate result
- [x] Select item alpha / channel content (`gimp-image-select-item` via `gimp_channel_to_selection`)
- [x] Query selection coverage per pixel (`gimp_get_selection_value`, `gimp-selection-value`: 0-255, antialiased edges are partial) and cut into a named buffer (`gimp_cut_to_buffer`; the named sibling of copy-to-buffer)
- [ ] Selection editor / interactive selection control (interactive UI only; no scriptable editor)
- [x] Save/restore the context state used by selection (`gimp_context_save`/`gimp_context_restore` cover feather, feather radius, threshold, antialias, and sample merged)

### 5. Channels

- [x] List, create, duplicate, and delete channels
- [x] New channel from component (`gimp_new_channel_from_component`)
- [x] Combine masks (`gimp_combine_masks`)
- [x] Channel opacity/color/show-masked and name (`gimp_set_channel_properties`)
- [x] Channel to selection; selection to channel
- [x] Channel thumbnail and attributes (`gimp_get_channel_info`: colour tag, tattoo, type, PNG thumbnail)

### 6. Paths

- [x] Create, copy, list, and delete paths (`gimp_create_path`, `gimp_copy_path`, `gimp_list_paths`, `gimp_delete_path`; the copy is inserted and named `… copy`)
- [x] Bezier strokes: move/line/cubic/ellipse/close (`gimp_add_path_stroke`, `gimp_extend_path_stroke`, `gimp_add_path_ellipse`), stroke removal/closing (`gimp_remove_path_stroke`, `gimp_close_path_stroke`), and stroke length/point-at-distance (`gimp_path_stroke_measure`)
- [x] Stroke geometry: control points and length (`gimp_get_path_info`)
- [x] Translate/scale/rotate/flip/reverse strokes (`gimp_translate_path_stroke`, `gimp_scale_path_stroke`, `gimp_rotate_path_stroke`, `gimp_flip_path_stroke`, `gimp_reverse_path_stroke`)
- [x] Path from text layer (`gimp_path_from_text_layer`)
- [ ] Text along path — verified: no procedure name contains `along`; `gimp-path-new-from-text-layer` converts text to a path only
- [ ] Selection to path — not exposed by GIMP 3.2 (no `Image` method, no PDB procedure)
- [x] Path to selection (`gimp_path_to_selection`; only closed strokes contribute a region)
- [x] Stroke path with the paint tool (`gimp_stroke_path`)
- [x] Import/export paths (`gimp_import_paths`, `gimp_export_path`)

### 7. Text

- [x] Create/edit text layer (`gimp_create_text_layer`, `gimp_set_text`)
- [x] Set/get font, font size and unit (`gimp_set_text_font`, `gimp_get_text_info`)
- [x] Text color and justification (`gimp_set_text_color`, `gimp_set_text_justification`)
- [x] Font listing (`gimp_list_fonts`)
- [x] Indent, line spacing, letter spacing, language, kerning, base direction, and text box (`gimp_set_text_layout`; box_width+box_height resize the text box)
- [x] Pango markup (`gimp_set_text_markup`; replaces plain text, and `gimp_set_text` clears the markup)
- [x] Hint style (`gimp_set_text_advanced`, `gimp_text_info` reports it)
- [x] Antialias (`gimp_set_text_layout`)
- [x] Box mode via `gimp_set_text_layout(box_width, box_height)` (`TextLayer.resize`; both dimensions required)
- [x] Outline: color, width, antialias, cap, join, miter (`gimp_set_text_outline`)
- [ ] Outline dash pattern — verified: the 18 `outline` procedures cover colour/width/caps/joins/miter/dash offset/direction only; no dash-pattern setter
- [x] Rasterize a text layer (`gimp_rasterize_text_layer`: merges the text into a new transparent canvas-sized layer below it; `Layer.new_from_drawable` and clipboard paste both keep the TextLayer type)
- [x] Path from text (`gimp_path_from_text_layer`)
- [ ] Text along a path — same verification as the Paths section (no API)

### 8. Context, tools, and resources

- [x] Foreground/background color get/set, swap, and default colors (`gimp_get_colors`, `gimp_set_colors`, `gimp_swap_colors`, `gimp_reset_colors`)
- [x] Context snapshot: colors, resources, line, sampling, interpolation (`gimp_get_context`)
- [x] Brush, pattern, gradient, palette, font selection, plus dynamics by name (`gimp_set_resource`)
- [x] Resource listing with filters (`gimp_list_resources`; brush/pattern/gradient/palette/font)
- [x] Sample threshold, criterion, merged, and transparent (`gimp_set_sample_options`)
- [x] Interpolation (`gimp_set_interpolation`)
- [x] Brush size/hardness/spacing/angle/aspect/force (`gimp_set_brush_options`) and brush resource inspection/editing (`gimp_get_brush`, `gimp_set_brush`, `gimp_create_brush`: generated shape CIRCLE/SQUARE/DIAMOND, radius, spikes, hardness, aspect, angle, spacing, size)
- [x] Line width, cap, join, miter limit (`gimp_set_line_options`); stroke width follows the brush size
- [x] Default context values and reset (`gimp_reset_context`)
- [x] Palette entries: list, add, set colour/name, delete (`gimp_get_palette`, `gimp_add_palette_entry`, `gimp_set_palette_entry`, `gimp_delete_palette_entry`), display columns (`gimp_set_palette_columns`), and CSS/Java/PHP/Python/text export (`gimp_export_palette`, writes the active palette then restores the context)
- [x] Create/rename/delete a palette resource (`gimp_create_palette`, `gimp_rename_palette`, `gimp_delete_palette`; duplicate names are auto-suffixed)
- [x] Paint method, stroke method (`gimp_paint_method` with `stroke_method` LINE/PAINT_METHOD), and line dash pattern/offset (`gimp_line_dash`); there is still no line-style getter in GIMP 3.2
- [x] Transform direction and resize mode (`gimp_transform_options`), brush dynamics and paint fade (`gimp_dynamics`: enable, emulate, name, fade length/repeat)
- [x] Resource rename/delete (`gimp_rename_resource`, `gimp_delete_resource`; built-ins are read-only) and refresh (`gimp_refresh_resources` for brush/pattern/gradient/palette/font/dynamics); resource popups stay interactive
- [x] Gradient inspection/editing: segment read/write (`gimp_get_gradient_segments`, `gimp_set_gradient_segment`), range ops delete/flip/move/replicate/split/blend/redistribute/set-colouring/set-blending (`gimp_gradient_segment_op`), and uniform/custom colour sampling (`gimp_get_gradient_samples`)
- [x] Buffer management: named copy/paste, list, inspect dimensions/type, rename, delete (`gimp_copy_to_buffer`, `gimp_paste_from_buffer`, `gimp_list_buffers`, `gimp_get_buffer`, `gimp_rename_buffer`, `gimp_delete_buffer`; `gimp-buffer-get-bytes` returns a bogus int, so raw bytes stay unavailable)
- [x] Painting context knobs (`gimp_set_context_options`: opacity, antialias, feather+radius, distance metric, diagonal neighbours, gradient repeat/reverse/blend-space, line-width unit) and a push/pop context stack (`gimp_context_stack`); `gimp_get_context` reports all of them

### 9. File formats and export

- [x] Generic export with per-format options: any `file-<format>-export` procedure (PNG, JPEG, TIFF, WebP, HEIF/AVIF, PSD, PDF, GIF, ICO, ICNS, OpenRaster, PS, …)
- [x] Export format discovery (`gimp_list_export_formats`, 60 procedures) and option introspection (`gimp_get_export_options`)
- [x] Save/export as with overwrite, plus export-option introspection
- [x] GIMP brush/pattern/gradient/palette resource formats (GBR/GIH/PAT/XMC) on the export side
- [x] Load-format discovery (`gimp_list_load_formats`, 91 loaders); GIMP 3 load procedures take only (run-mode, file), so per-format load options no longer exist
- [x] Load a file as a layer or as all its layers (`gimp_load_layer`, `gimp_load_layers`)
- [x] Export selection only (`gimp_export_selection`: duplicates, crops to the selection bounds, exports, discards the copy)
- [x] XCF save and layered round-trip (`gimp_save_xcf`, `gimp_load_layers`)
- [x] Read image comment, MIME type, colorspace, EXIF/IPTC tag names, camera fields (`gimp_get_image_metadata`)
- [x] Set an image comment (`gimp_set_image_comment`; clearing is impossible in 3.2)
- [x] Edit EXIF/XMP values (`gimp_set_metadata_tag`, `gimp_clear_metadata_tag`) and preserve them on export (pass `options={"include-exif": True, "include-xmp": True}` to `gimp_export_image`; the format defaults exclude metadata)
- [x] Raw decoding (`gimp_open_raw`): darktable 5.6.2 and rawtherapee 5.13 are installed, but GIMP's own raw loaders (`file-darktable-*-load`, `file-rawtherapee-*-load`) **block in headless `--new-instance` sessions** — both hit the 60s main-loop timeout and darktable leaves a `darktable --gimp` child behind. The tool therefore decodes through `rawtherapee-cli` (or `darktable-cli`) into a temp TIFF and loads that; tested with a real DNG (3466×2306, ~0.45s decode)
- [x] MIME-type and extension mapping per format (`gimp_format_info`; listings carry `mime_types`/`extensions`). GIMP 3.2 exposes no format metadata through GI/PDB, so the table is curated

### 10. Guides, grids, sample points

- [x] Add, delete, list, and find guides (`gimp_add_guide`, `gimp_delete_guide`, `gimp_list_guides`, `gimp_find_guide`)
- [x] Grid get/set: style, spacing, offset, colors (`gimp_get_grid`, `gimp_set_grid`)
- [x] Add, delete, list, and get sample points (`gimp_add_sample_point`, `gimp_delete_sample_point`, `gimp_list_sample_points`, `gimp_get_sample_point`)
- [x] Move a guide in place (`gimp_move_guide`: reads orientation, deletes, re-adds at the new position)
- [ ] Sample point colour and snapping — verified: the only `sample-point` procedures are add/delete/find-next/get-position; there is no colour getter, and no snap procedure exists at all
- [ ] Grid style in the sample-point list — nothing to implement: grid style already comes from `gimp_get_grid`, and snapping has no API

### 11. Parasites, metadata, and color management

- [x] Attach/detach/list parasites on image/item/drawable (`gimp_set_parasite`, `gimp_get_parasite`, `gimp_list_parasites`, `gimp_delete_parasite`)
- [x] Metadata read/save/load (`gimp_get_metadata`, `gimp_save_metadata`, `gimp_load_metadata`: tags, values, XML sidecar)
- [x] Colour profile assign/convert (`gimp_set_color_profile`, `gimp_convert_color_profile`, `gimp_get_color_profile`, `gimp_export_color_profile`)
- [x] Out-of-gamut probe (`gimp_color_out_of_gamut` builds the Babl space from `ColorProfile.get_space(intent)`)
- [ ] Simulate paper/ink — verified: the 5 `simulation` procedures are get/set profile-from-file, intent, and BPC only; no paper/ink simulation
- [x] Dither matrix (`gimp_set_dither_matrix`) and precision conversion (`gimp_set_image_precision`)

### 12. Undo, display, progress, and UI

- [x] Undo enable/disable, undo groups, and undo freeze/thaw (`gimp_set_undo_enabled`, `gimp_undo_group_start`, `gimp_undo_group_end`, `gimp_set_undo_frozen`; `Image.undo_freeze`/`undo_thaw` work, redo has no PDB procedure)
- [x] Display present (`gimp_present_display`); displays are created/deleted by `gimp_create_image`/`gimp_open_file` and `gimp_close_image`, and the window handle is not exposed
- [x] Progress init/update/pulse/text/end (`gimp_progress`); there is no user-facing cancel in GI and the progress window handle is not exposed
- [x] Message handler get/set and message display (`gimp_message`, `gimp_message_handler`)
- [ ] Resource popups — the `*-popup`/`*-set-popup` procedures exist but open modal UI (or register interactive callbacks); they cannot run headlessly, so they stay UI-only
- [ ] Image/item/drawable popup helpers — same as resource popups: `gimp-images-popup`/`gimp-items-popup` are modal UI entry points
- [x] Help topic listing (`gimp_list_help_topics`); the `gimp-help-*` procedures open the online browser and stay reachable through `gimp_execute_pdb`

### 13. Advanced GIMP 3.2 features

- [x] Vector layer fill/stroke/path editing (`gimp_vector_layer_new`, `gimp_set_vector_fill`, `gimp_set_vector_stroke`, `gimp_refresh_vector_layer`; the layer follows its source path, which is reported as `path_id`). Stroke settings cover colour, width, width unit, caps, joins, miter, dash pattern, dash offset; fill/stroke patterns are getter-only (no set-fill-pattern/set-stroke-pattern exists in 3.2)
- [x] Link layer file/MIME handling (`gimp_link_layer_new`, `gimp_link_layer_get`, `gimp_link_layer_set_file`)
- [x] Floating selection workflows (`gimp_get_floating_selection`, `gimp_anchor_floating_selection`, `gimp_remove_floating_selection`; paste promotes or anchors)
- [x] Non-destructive filter stack management (add/bypass/edit/merge without baking)
- [x] Layer masks as editable drawables (`gimp_get_layer_mask` returns the mask id, which the pixel/fill/filter tools accept); `gimp_set_mask_editing` redirects paint tools
- [x] Colour-managed export and soft proofing (`gimp_export_image` with `include-color-profile`, plus the simulation tools); verified: PNG export embeds the Adobe profile and reloads with it
- [x] Multi-layer document workflows (`gimp_save_xcf` + `gimp_load_layers` round-trip is tested); GIMP has no page model, so multi-page is out of scope

## Infrastructure

These are not GIMP features, but they block reliable coverage.

- [ ] PDB array arguments: GIMP 3.2 exposes no GI constructor for `GimpDoubleArray`, `GimpInt32Array`, or `GimpCoreObjectArray` (`Gimp.Array.new` only builds a byte array), so `gimp_execute_pdb` rejects lists for those types and points at `gimp_call_method`
- [x] Generic instance-method invocation (`gimp_call_method`: image/layer/item/channel/path/display/context/gimp/pdb, with live object references)
- [x] Generic resource arguments: `gimp_execute_pdb` resolves brush, gradient, palette, pattern, and font names through `get_by_name` (dynamics has no GI class and stays name-based via `gimp_set_resource`)
- [x] `GimpCoreObjectArray` and `GimpColorArray` return decoding (`Gimp.ValueArray.get_core_object_array` / `get_color_array`)
- [ ] Complete return serialization: colors, files, objects, and object arrays are decoded; primitive PDB arrays (`GimpDoubleArray`/`GimpInt32Array`) cannot be decoded through GI and are now returned as `{type: GBoxed, undecodable: true, hint}` so `gimp_call_method` can be used instead
- [ ] Context isolation for every tool: `gimp_context_save`/`gimp_context_restore` provide the mechanism, but tools do not snapshot/restore automatically
- [x] Display tracking for `gimp_close_image` (ids recorded when the server creates a display, deleted before the image)
- [ ] Cancellation/progress for long-running PDB and Python calls (blocked: GIMP executes commands synchronously in its main loop and exposes no interrupt)
- [x] Plugin crash detection and reconnect: a dropped connection raises a coded `ConnectionError`; read-only commands retry once, mutating commands never retry (tested by `tests/test_client_resilience.py`, `mise run test-client`)
- [x] Structured error codes and tracebacks (`code`: INVALID_REQUEST, UNKNOWN_COMMAND, TIMEOUT, TOOL_ERROR, INTERNAL_ERROR with `error_type`/`traceback`)
- [x] Timeout policy documented (`README.md` Timeouts: server 60s main-loop guard, client 90s default with `GIMP_MCP_TIMEOUT`, no retry on timeout)
- [x] Automated tests: headless integration, selections, crop, text, colour operations, channels, paths, guides/grid/sample points, context/resources, image lifecycle, file loading/XCF/metadata, GEGL filter chains, text layout/outline, palette entries, stroke transforms, layer groups and locks, clipboard and named buffers, parasites, colour profiles and soft proofing, export-selection and format metadata, link layers and floating selections, colour adjustments and pixel access, paint fills, vector layers, paint tools, progress/messages/help, palette and resource management, layer helpers and alignment, context options, item transforms, selection helpers and dithering, text extras and channel attributes, layer modes and colour picking, context save/restore and selected items, metadata IO and tag editing, guide move and mask access, error codes and timeouts, client resilience, primitive-array return flags, resource arguments and refresh, mask/channel drawable edits, generic item info, out-of-gamut probe, stroke method, text rasterization, undo freeze, gradient segments, brush properties, palette columns and export, image status and components, component extraction and shadow buffers, text markup/kerning/box, path copy/stroke edits, buffer inspection and image colormaps, image policies and tattoo state, copy-visible and layer picking, context options and stack, raw decoding, vector layer details, to-top/to-bottom ordering, selection value and named cut, version/changelog, colour-managed export, file formats, invalid inputs (`tests/headless_smoke.py`, `mise run test`, 772 checks)
- [ ] GUI smoke test — out of scope: a GUI instance would spawn windows on the user's desktop; display behaviour stays manually verified. File-thumbnail procedures also return `EXECUTION_ERROR` headless (needs the thumbnailer service), so no thumbnail tool is exposed
- [x] Regression test for the context-feather leak; the `Gimp.Vector2` crash is avoided by construction (flat arrays only) and cannot be exercised without killing the plug-in
- [x] Tool reference documentation (`docs/TOOLS.md`, generated by `tools/generate_tool_reference.py` from the client docstrings; limitations stay in this file and the README)
- [x] Installer/version checks (`install.py` probes gimp/gimp-3.2/gimp-3.0/gimp-2.10 and refuses GIMP 2.x)
- [x] Release/versioning and changelog (`PLUGIN_VERSION`/`__version__` 0.6.0 kept in sync by a suite check; `CHANGELOG.md`; installer prints the version)
- [x] Security note (`README.md` Security: arbitrary code via the escape hatches, no authentication on 127.0.0.1, do not expose the port)

## Known limitations

- `Gimp.Image.select_polygon` crashes the plug-in when given `Gimp.Vector2`; use flat doubles or `gimp_select_polygon`.
- `Gimp.Selection` methods are static and require the image argument.
- `gimp_select_foreground` supports only `MATTING`; trimap quality strongly affects edge quality. It produced jagged edges on the Tigefa head artwork.
- Scissors Select has no scriptable PDB entry.
- `gimp_execute_pdb` cannot construct array arguments: GIMP 3.2 has no GI constructor for `GimpDoubleArray`/`GimpInt32Array`/`GimpCoreObjectArray`, so a JSON list is rejected with guidance to use `gimp_call_method` (whose GI equivalents accept plain Python lists).
- Colors exchanged through the API are linear RGB floats (Gegl semantics), not sRGB bytes: `#808080` reads back as ~0.216, and writes use `color:#rrggbb` references in `gimp_call_method`.
- Text layers: GIMP ignores a text color set before the layer is attached, so `gimp_create_text_layer` inserts first and then styles; with no `color` it uses the context foreground (the interactive tool's behavior).
- `gimp_set_text_font` takes an exact font identifier from `gimp_list_fonts` (e.g. `Adwaita Mono Bold`); a bare family is not always resolvable, and a name that resolves to nothing is rejected.
- `gimp_call_method` invokes arbitrary GI methods — same trust level as `gimp_run_python`; it refuses private (`_`-prefixed) attributes only.
- `gimp_run_python` can call unsafe APIs and crash the plug-in process.
- GIMP 3 exposes no PDB undo/redo procedure, so undo/redo cannot be a first-class tool.
- `gimp_close_image` only closes images whose display the plug-in created; a tab opened by the user must be closed in the GIMP UI.
- `gimp_set_mask_editing` only redirects the interactive paint tools; direct drawable calls (`gimp_fill`, `stroke_selection`) still act on the drawable passed in. A layer without a mask reports `edit_mask: false`.
- `gimp_rotate_layer` and `gimp_flip_layer` refuse an active selection, because GIMP would transform it into a floating selection instead of the layer.
- `Gimp.Image.get_by_id()` returns a wrapper for unknown ids, so every image id is validated against the open-image list.
- `Gegl.Color.new()` silently returns a cyan fallback for unparsable strings; colors are validated against that fallback.
- File export options are passed through to the format procedure's typed properties; value ranges are not validated (e.g. TIFF `compression` is a free-form string, PNG `compression` is a 0-9 int).
- No generic file-export-options support in `gimp_save_image`; use `gimp_export_image` for options.
- Selection→path is not exposed by GIMP 3.2: `Gimp.Image` has no `selection_to_path` and no PDB procedure exists for it.
- `Gimp.Path.stroke_new_from_points()` returns 0 (failure) for valid input in 3.2, so `gimp_add_path_stroke` builds strokes from a moveto plus lineto/cubicto segments.
- A path converts to a selection only through its *closed* strokes; an open polyline yields an empty selection.
- Guides take integer positions: `add_hguide(15.5)` reads back as 15. Guide ids are walked with `find_next_guide`, which enumerates newest-first and terminates at 0.
- Brush hardness and spacing are reported by GIMP as 0-1 fractions ("2. Hardness 050" → 0.5), not percentages.
- Stroke width for `gimp_stroke_selection` and `gimp_stroke_path` follows the **brush size**; `gimp_set_line_options(width)` sets the context value without changing those strokes.
- `Gimp.brushes_get_list()` requires a filter argument (pass `""` for all), while the pattern/gradient/palette/font list functions accept no argument.
- `gimp_fill` sets the context foreground colour as a side effect, so a later stroke paints in that colour unless it is reset.
- `Image.get_thumbnail()` returns a **GdkPixbuf**, not a GimpImage; `save_to_bufferv` yields an `(ok, buffer)` tuple through GI.
- `Gimp.PixbufTransparency` offers KEEP_ALPHA, LARGE_CHECKS, and SMALL_CHECKS (there is no `ALPHA_TRANSPARENCY`).
- `Image.get_resolution()` returns `(ok, x, y)`, and `Image.undo_enable()`/`undo_disable()` take no argument (they are separate toggles, not a boolean setter).
- `gimp_set_image_comment` cannot clear a comment: `clear_comment()` is a no-op on the image and `set_comment("")` writes an XMP `lang="x-default"` stub, so empty comments are rejected.
- `gimp_export_image` (format procedures) does not update the image's file/exported paths; `gimp_save_image` (Gimp.file_save) sets both, and `gimp_get_image_file` reports them.
- `Gimp.MetadataColorspace` exposes `.name` but no `.value_nick`; enum formatting falls back to `.name`.
- `Gimp.Drawable.get_pixel()` reads the **unfiltered** drawable: GEGL filter stacks only affect the visible projection, so verify them by exporting (PNG) rather than sampling the drawable.
- Filter opacity and blend mode are read-only in GIMP 3.2, measured: `DrawableFilter.set_opacity(0.4)` reads back 1.0 and `set_blend_mode(3)` keeps `LayerMode.REPLACE`; there is no `gimp-drawable-filter-set-opacity`, so no opacity/blend tool is exposed.
- `gimp_get_filter_options` probes a temporary 1x1 image to read a filter's config defaults, because a `GimpDrawableFilterConfig` can only be created for an attached drawable.
- Text outline width requires a unit (`set_outline_width(width, unit)`), and the enabled state is the `Gimp.TextOutline` enum (NONE/STROKE_ONLY/STROKE_FILL), not a boolean.
- Palette entry getters return `(ok, value)` tuples through GI (`get_entry_name`, `add_entry`), so the handlers unwrap them; entry colours stay linear RGBA.
- Writing palette entries requires an existing palette resource: create one with PDB `gimp-palette-new` and remove it with `Gimp.Palette.get_by_name(name).delete()` (the smoke suite does exactly that instead of touching a user palette).
- `Path.stroke_scale()` scales about the stroke origin with no origin argument, and `stroke_rotate()` takes `(center_x, center_y, angle)` — the opposite of the PDB argument order.
- `Gimp.Layer` also has `get_children()` (it returns an empty list), so group detection must test `isinstance(layer, Gimp.GroupLayer)`; a plain layer otherwise looks like an empty group.
- `img.reorder_item(layer, group, position)` moves an existing layer into a group; removing and re-inserting is unnecessary. Group merge goes through PDB `gimp-group-layer-merge`, whose single argument is named `group-layer`, not `group`.
- `gimp-edit-copy`/`gimp-edit-cut` take a `drawables` array, which the PDB config cannot construct, so the handlers call the GI functions `Gimp.edit_copy([drawable])` / `Gimp.edit_cut([drawable])`; `Gimp.edit_paste()` returns a list of floating layers and `Gimp.floating_sel_to_layer(layer)` anchors one.
- GIMP 3.2 has no `gimp-buffer-list` and no `gimp-edit-paste-as-new-layer`: list buffers with `Gimp.buffers_get_name_list()`, and paste-as-new-layer is the normal `paste` (a paste creates a layer).
- `Gimp.Parasite.new(name, flags, data)` takes a **signed** byte list: values above 127 overflow, so the handler maps bytes to -128..127 on write and back to 0..255 on read. Flags are plain ints (`Gimp.PARASITE_PERSISTENT` = 1, `Gimp.PARASITE_UNDOABLE` = 2); there is no `Gimp.ParasiteFlags` enum.
- `Image.detach_parasite()` returns True even for a missing name and `get_parasite()` returns None, so the tools check `get_parasite_list()` first to report unknown parasites.
- Assigning GIMP's built-in sRGB profile does not create an embedded profile (`get_color_profile()` stays None); only a non-default profile such as Adobe RGB is stored. The tools report the effective profile separately.
- Profile setters take a `Gio.File`, not a path string, and `Gimp.ColorProfile.new_from_file` does too; `Gimp.export_color_profile` is a 0-argument plug-in callback, so exporting writes `get_icc_profile()` bytes instead. The returned ICC blob has its `acsp` signature at offset 36, not 0.
- `Image.get_simulation_profile()`/`set_simulation_profile()` carry soft-proofing per image (`None` clears it), with `set_simulation_intent()`/`set_simulation_bpc()` alongside.
- GIMP 3.2 exposes no file-format metadata through GI or the PDB (there is no `Gimp.FileFormat`), so MIME types and extensions come from a curated table in the server; unspecified formats report empty lists and `curated: true`.
- `gimp-export-selection` does not exist: the tool duplicates the image, crops the copy to the selection bounds, exports it, and deletes the copy (the source image keeps its selection and dimensions).
- `Gimp.LinkLayer.new(image, file)` takes only the file (the layer name comes from the basename), and `set_file()` returns True even for a missing path, so the tools check existence first; `get_mime_type()` is None for files GIMP does not recognise as images.
- `Gimp.floating_sel_anchor()` merges the floating layer into the drawable it is attached to (the floating layer disappears), while `Gimp.floating_sel_to_layer()` promotes it to a normal layer (what `gimp_paste` uses); `floating_sel_remove()` discards it.
- `gimp-drawable-curves` does not exist in 3.2; the PDB spline procedure takes a `GimpDoubleArray` (unconstructable), so curves go through the GI methods `Drawable.curves_spline(channel, points)` and `curves_explicit(channel, 256 values)`. Histogram statistics (mean/median/…) are in the channel's 0-255 range, not 0-1.
- `Drawable.edit_bucket_fill()` returns True but does **not** fill a fully transparent layer (a zero-alpha seed region is treated as empty); the tool rejects a transparent seed instead of reporting a silent success. It fills opaque content normally.
- `Drawable.edit_stroke_item(item)` strokes with the context paint method and brush size; a soft brush leaves a gradient edge, so assert channel dominance rather than an exact colour. Gradient fill writes alpha 1 even on transparent layers.
- `Gimp.VectorLayer.new(image, path)` takes the path (the layer is named after it); vector layers are drawables, so `get_pixel` renders their fill. There is no `set_fill_pattern` (only `get_fill_pattern`), and `set_stroke_dash_pattern([])`/`refresh()` must be called after a source path edit. Cap/join enums are `Gimp.CapStyle`/`Gimp.JoinStyle`; the dash getter returns `(ok, dashes)`.
- Paint functions are free functions, not PDB procedures: `Gimp.paintbrush(drawable, fade_out, strokes, method, gradient_length)`, `pencil(drawable, strokes)`, `eraser(drawable, strokes, hardness, method)`, `airbrush(drawable, pressure, strokes)`, `smudge(drawable, pressure, strokes)`, `convolve(drawable, pressure, type, strokes)`, `clone(drawable, src, clone_type, src_x, src_y, strokes)`, `heal(drawable, src, src_x, src_y, strokes)`. `Gimp.PaintApplicationMode` is CONSTANT/INCREMENTAL (there is no PRESSURE), and there is no GI entry for ink, mypaint brush, dodge, or burn. An eraser stroke on an RGBA layer clears alpha.
- `Gimp.progress_cancel()` is an internal step-cancel that takes a callback name and returns False, not a user-facing cancel, so no cancel action is exposed. `Gimp.message()` defaults to the CONSOLE handler (MESSAGE_BOX would be interactive), `Gimp.Display.present()` needs a display id (headless sessions create none), and `Gimp.message_set_handler()` changes a process-global handler.
- `Gimp.Palette.new(name)` auto-suffixes a duplicate name (`#1`), so the tools return the actual name. Built-in resources refuse `rename()`/`delete()` with `False` rather than raising, which the tools report as read-only.
- `Gimp.Layer.new_from_visible(image, dest_image, name)` merges the visible projection into a new layer; `new_from_drawable(drawable, dest_image)` copies any drawable. `Drawable.mask_bounds()` reports `non_empty: False` with a full-size box for a fully opaque layer, so `gimp_get_layer_bounds` passes it through as `content_bounds` rather than treating it as empty. There is no drawable crop and `Layer.resize()` only reshapes the box; alignment is computed from the canvas size because `plug-in-align-layers` takes an unconstructable drawables array.
- `context_list_paint_methods()` returns `(ok, names)`, `context_get_line_dash_pattern()` returns `(ok, dashes)`, and `context_set_paint_method()` returns `False` for an unknown name (validated against the list). `context_set_paint_fade_repeat()` takes a `Gimp.RepeatMode` (NONE/SAWTOOTH/TRIANGULAR/TRUNCATE), not a number.
- Item transforms are GI methods with fixed signatures: `transform_shear(OrientationType, magnitude)`, `transform_matrix(9 coeffs)`, `transform_2d(source_x, source_y, scale_x, scale_y, angle, dest_x, dest_y)`, `transform_perspective(x0,y0,…,x3,y3)`. They return the transformed item (the same layer id in practice) and must be refused while a selection is active, or GIMP turns the selection into a floating selection. `set_tattoo` takes a positive int; tattoos are permanent per item.
- `gimp-image-convert-set-dither-matrix` has no image argument: it sets a plug-in-process-wide matrix used by later indexed conversions. The matrix travels as `GBytes` (built with `GLib.Bytes.new`), values must be 1-255, and a 0x0 size with no matrix resets the default. Selection sharpen/flood need a non-empty selection.
- Text has a hint style (`Gimp.TextHintStyle`: FULL/MEDIUM/SLIGHT/NONE) and outline dash offset/direction, but no box mode and no outline dash pattern. `Gimp.Channel.type()` returns the channel's `Gimp.ImageType` (e.g. `GRAY_IMAGE`), not a channel role; channel/layer colour tags use `Gimp.ColorTag` (NONE/RED/ORANGE/YELLOW/GREEN/BLUE/VIOLET/GRAY/BROWN).
- Layer modes are GI setters: `set_mode(Gimp.LayerMode)`, `set_composite_mode(Gimp.LayerCompositeMode)`, `set_composite_space`/`set_blend_space(Gimp.LayerColorSpace)`. `gimp-image-pick-color` takes an unconstructable drawables array, but `Image.pick_color([drawable], x, y, merged, average, radius)` accepts a plain list and returns `(ok, GeglColor)`. The default new-layer mode has a getter only.
- `Gimp.context_set_brush`/`_set_pattern`/`_set_gradient`/`_set_palette`/`_set_font` require resource objects, not names; `gimp_context_restore` resolves names through the same lookup as `gimp_set_resource`. Context save/restore is explicit (not automatic per tool) and a partial restore returns `status: error` with `applied` and `errors` in the result.
- `Gimp.Metadata.save_to_file` needs an existing file and fails otherwise, so the tools write `Metadata.serialize()` XML directly and read it back with `Gimp.Metadata.deserialize`; deserialize silently accepts non-XML, so the loader requires a `<metadata>` element. Metadata tags read through `get_tag_string`/`has_tag` (GExiv2 semantics).
- Metadata tags are edited with GExiv2 `set_tag_string`/`set_tag_long`/`clear_tag` on the image's `Gimp.Metadata`, then re-applied with `set_metadata`. The format exporters default to `include-exif`/`include-xmp`/`include-iptc` **False**, so preserving tags requires those export options.
- Guides have no in-place move: `gimp_move_guide` reads `get_guide_orientation`, deletes the guide, and re-adds it at the new position, so the id changes. GIMP 3.2 has no snapping API at all (no GI or PDB snap procedures). `gimp_get_layer_mask` returns the mask id, which behaves as a drawable for pixel/fill/filter tools.
- PDB procedures returning `GimpDoubleArray`/`GimpInt32Array` yield an opaque `gobject.GBoxed` with no GI decoder; `gimp_execute_pdb` flags it as `undecodable` with a hint to use the GI method (e.g. `Path.stroke_get_points`) through `gimp_call_method`. `gimp_execute_pdb` now resolves `GimpPath`, `GimpGroupLayer`, `GimpLayerMask`, `GimpTextLayer`, `GimpLinkLayer`, and `GimpVectorLayer` arguments from item ids.
- `gimp_execute_pdb` accepts resource arguments as names (`GimpBrush`, `GimpGradient`, `GimpPalette`, `GimpPattern`, `GimpFont`) and resolves them with `get_by_name`; an unknown name is a clean `TOOL_ERROR`. Dynamics resources have no GI class, so they remain name-only through `gimp_set_resource`.
- Client resilience has its own socket-level test (`tests/test_client_resilience.py`, `mise run test-client`): a fake bridge drops the first connection to prove the read-only retry and the no-retry rule for mutating commands. The fake server must close both the `makefile` handle and the socket, or the client waits for its timeout instead of seeing EOF.
- Resource refresh uses the module-level `Gimp.brushes_refresh`/`patterns_refresh`/`gradients_refresh`/`palettes_refresh`/`fonts_refresh`/`dynamics_refresh` functions (there are no per-resource refresh methods).
- `gimp_get_item_info` composes the shared item fields (type via the GI class name, parent, children, locks, colour tag, tattoo, parasites) for any item id; channels and paths need it because `layer_info`/`channel_info` are shape-specific. lock getters exist only on layers, so they are `getattr`-guarded.
- `Gimp.color_is_out_of_gamut(color, space)` needs a Babl space, which comes from `Gimp.ColorProfile.get_space(intent)`; the tool reports both that and `color_is_out_of_self_gamut`. Paper/ink simulation stays unavailable.
- `Gimp.context_get_stroke_method()`/`set_stroke_method()` take `Gimp.StrokeMethod` (LINE/PAINT_METHOD) and are folded into `gimp_paint_method`; the line style itself still has no getter in 3.2.
- Rasterizing a text layer has no direct API: `Layer.new_from_drawable` and clipboard copy/paste both return another `TextLayer`. The tool inserts a transparent canvas-sized layer directly below the text and merges down, so the result is a plain layer at the text's stack position; a mask or link on the text layer is not carried over.
- Text markup and plain text are mutually exclusive: `set_markup()` makes `get_text()` return `None`, while `set_text()` clears the markup. `get_markup()` wraps the string in `<markup>…</markup>`. Base direction uses `Gimp.TextDirection` (LTR/RTL/TTB_*), not a TextBaseDirection type. `TextLayer.resize(w, h)` sets the box but a zero dimension keeps the current box, so both dimensions are required.
- Vector layers: `VectorLayer.get_path()` returns the source path (report it as `path_id`); `set_stroke_dash_offset` and `set_stroke_width_unit` work, while fill/stroke **patterns** have getters only (no `set_fill_pattern`/`set_stroke_pattern` in 3.2).
- Color parsing: list colors accept a 1e-4 roundoff outside 0..1 (GIMP's sRGB<->linear round-trip can land a few ULPs out depending on CPU/Babl) and clamp it; non-finite components and real out-of-range values are rejected. The GitHub ubuntu-26.04 run hit this in `context_restore` with a snapshot containing `1.0000001`/`-1e-8`.
- Selection values: `gimp-selection-value` returns 0-255 (antialiased edges are partial), and requires coordinates inside the canvas. `Gimp.edit_named_cut([drawable], name)` cuts into a named buffer and returns the actual (auto-suffixed) buffer name; it needs no selection and then clears the whole drawable.
- Raw files: GIMP's `file-darktable-*`/`file-rawtherapee-*` load procedures hang in headless sessions (60s timeout; darktable spawns `darktable --gimp file …` and waits for the GUI). `gimp_open_raw` shells out to `rawtherapee-cli -t -o out.tif -c src` (default) or `darktable-cli src out.tif`, then loads the TIFF; the decode runs in a temp dir that is removed afterwards. `rawtherapee-cli` requires `-c` for the input and writes a 16-bit TIFF (47 MB for the 8 MP test sample). The `tests/fixtures/sample.dng` fixture is a 13 KB DNG from exiftool's test-image set.
- Context options: opacity is 0-100; the distance metric is `Gegl.DistanceMetric` (EUCLIDEAN/MANHATTAN/CHEBYSHEV), not a Gimp enum; gradient blend space is `Gimp.GradientBlendColorSpace` (RGB_PERCEPTUAL/RGB_LINEAR/CIE_LAB); `context_push`/`context_pop` nest and restore the whole context (suite: opacity 80 → 40 → pop → 80).
- Visible-projection copy: `Gimp.edit_copy_visible(image)` and `Gimp.edit_named_copy_visible(image, name)` take the image (not a drawable list) and return False/empty name for an empty projection. `Image.pick_correlate_layer(x, y)` returns the layer whose pixels are visible at (x, y) — transparent regions fall through to the layer below — and `None` outside the canvas.
- Image policies: `Image.policy_rotate(interactive)` and `Image.policy_color_profile(interactive)` return True and are no-ops when the image has no orientation/profile metadata. `Image.clean_all()` resets the dirty count to 0 without saving, so the tool warns about that in its docstring. `get/set_tattoo_state` work on the image counter.
- Image colormaps: an indexed image's `get_palette()` is a synthetic `Colormap of Image #N` palette; `Image.set_palette(palette)` copies the entries into the image and keeps that name, and it is a no-op returning `None` for RGB images. Named clipboard buffers auto-suffix duplicate names (`#1`), and `gimp-buffer-get-bytes` returns an integer (its PDB signature declares `gint`), so buffer bytes cannot be read.
- Path extras: `Path.copy()` returns a detached path that must be inserted (name becomes `… copy`); `stroke_get_length(stroke_id, precision)` and `stroke_get_point_at_dist(...)` take a precision argument, and the latter returns a 5-tuple `(ok, x, y, slope, valid)`. Closing a stroke lengthens it. `gimp-file-load-thumbnail` returns `EXECUTION_ERROR` for an XCF saved by a plug-in (no embedded thumbnail), so no thumbnail tool is exposed.
- Shadow buffers: `gimp-drawable-merge-shadow`/`free-shadow` exist and `Drawable.get_shadow_buffer()` returns a `Gegl.Buffer` (always allocated, so its presence does not prove shadow data). The buffer is not a `GimpDrawable`, so `get_pixel` cannot read it. `gimp-drawable-extract-component` reduces the drawable **in place** to the greyscale of the chosen component, indexed by `Gimp.ChannelType` (RED=0…ALPHA=5).
- Image units: `Image.set_unit()` returns `False` and leaves the unit unchanged for PIXEL (id 0) and PERCENT (id 65536); only INCH, MM, and POINT are image units. The GUI `Gimp.Unit` factory is `mm`, not `millimeter`. `Image.set_file()` accepts a path that does not exist and does not clear the dirty flag.
- Palette exporters (`gimp-palette-export-*`) take `(run-mode, dirname GFile, filename string)` and export the **active context palette**, not an argument; `gimp_export_palette` activates the requested palette and restores the previous one. Built-in palettes refuse `set_columns()` with `False`. `Palette.get_colormap()` takes a Babl format object, so the tools use the entry list instead.
- Brushes: `Gimp.Brush.new(name)` creates an editable *generated* brush, but built-in brushes also report `is_generated() == True` — editability is only proven by the setters returning `(False, 0.0)`/`False`. Shape uses `Gimp.BrushGeneratedShape` (CIRCLE/SQUARE/DIAMOND), spacing is an integer percent, and the other property setters return `(ok, value)` tuples.
- Gradient segments: the outer segment endpoints are pinned by the gradient bounds (`set-left-pos`/`set-right-pos` return 0/1 and do not move them on the first/last segment), and only custom gradients are editable (built-ins return `EXECUTION_ERROR`). `replicate` adds copies (1 segment + 2 replicates = 3, not 4). `get_custom_samples` accepts a plain Python list through GI.
- The automated suite is headless only: it starts its own `--new-instance` GIMP, so display/UI behaviour is not covered.

## Suggested priority

1. **P0**: complete except PDB array *arguments*, which GIMP 3.2's GI cannot construct (use `gimp_call_method`); undo/redo has no PDB entry either.
2. **P1**: complete (layer groups, locks, clipboard/buffers, parasites, colour profiles, export-selection, MIME mapping).
3. **P2**: interactive popups and plugin examples (link layers, floating selections, colour adjustments, pixels, paint fills, vector layers, paint tools, the progress/message/help surface, palette/resource management, layer helpers, context options, item transforms, selection helpers, text extras, layer modes, context save/restore, metadata IO/editing, guide move, mask access, colour-managed export, resource refresh, item info, the out-of-gamut probe, text rasterization, gradient segment editing, and brush property editing, and palette columns/export, and image status/component control, component extraction/shadow buffers, text markup/kerning/box, path copy/stroke edits, buffer inspection, image colormaps, image policies/tattoo state, copy-visible/layer picking, context options/stack, raw decoding, vector stroke details, to-top/to-bottom ordering, selection values, and named cut are done).

## PDB coverage appendix

Top-level procedure families in GIMP 3.2.8 (count of procedures):

| Family | Count | Examples |
|---|---:|---|
| `gimp-image-*` | 137 | `gimp-image-scale`, `gimp-image-flatten`, `gimp-image-select-color` |
| `gimp-context-*` | 121 | `gimp-context-set-brush`, `gimp-context-set-sample-threshold-int` |
| `plug-in-*` | 69 | `plug-in-gfig`, `plug-in-borderaverage` |
| `gimp-drawable-*` | 56 | `gimp-drawable-levels`, `gimp-drawable-edit-fill` |
| `gimp-text-layer-*` | 50 | `gimp-text-layer-set-font`, `gimp-text-layer-set-outline-color` |
| `gimp-item-*` | 46 | `gimp-item-transform-scale`, `gimp-item-set-name` |
| `script-fu-*` | 43 | `script-fu-fuzzy-border`, `script-fu-make-brush-elliptical` |
| `gimp-layer-*` | 34 | `gimp-layer-create-mask`, `gimp-layer-scale` |
| `gimp-gradient-*` | 28 | `gimp-gradient-segment-set-right-color` |
| `file-raw-*` | 27 | `file-raw-placeholder-*-load` |
| `gimp-vector-layer-*` | 27 | `gimp-vector-layer-new`, `gimp-vector-layer-set-fill-color` |
| `gimp-path-*` | 22 | `gimp-path-bezier-stroke-lineto`, `gimp-path-new-from-text-layer` |
| `gimp-brush-*` | 18 | `gimp-brush-set-spacing` |
| `gimp-palette-*` | 17 | `gimp-palette-add-entry` |
| `gimp-selection-*` | 14 | `gimp-selection-grow`, `gimp-selection-save` |
| `gimp-resource-*` | 11 | `gimp-resource-delete`, `gimp-resource-rename` |
| `gimp-channel-*` | 10 | `gimp-channel-new-from-component` |
| `gimp-edit-*` | 10 | `gimp-edit-paste`, `gimp-edit-named-copy` |
| `gimp-help-*` | 10 | `gimp-help-using-selections` |
| `python-fu-*` | 10 | `python-fu-eval`, `python-fu-console` |
| `gimp-buffer-*` | 6 | `gimp-buffer-delete`, `gimp-buffer-get-bytes` |
| `gimp-file-*` | 6 | `gimp-file-load-layer`, `gimp-file-create-thumbnail` |
| `gimp-display-*` | 5 | `gimp-display-new`, `gimp-display-present` |
| `gimp-progress-*` | 5 | `gimp-progress-pulse` |
| `gimp-floating-sel-*` | 4 | `gimp-floating-sel-to-layer` |
| `gimp-link-layer-*` | 4 | `gimp-link-layer-new` |
| File format pairs | 2–5 each | `file-jpeg-export`, `file-png-export`, `file-psd-export`, `file-pdf-export` |

To regenerate the full 1,031-name list:

```python
pdb = Gimp.get_pdb()
names = pdb.query_procedures("", "", "", "", "", "", "", "")
open("/tmp/gimp_pdb_names.txt", "w").write("\n".join(names))
```
