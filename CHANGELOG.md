# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/) (`MAJOR.MINOR.PATCH`).

The plug-in version is reported by `gimp_status` (`plugin_version`) and defined
in `gimp_mcp_server.py` (`PLUGIN_VERSION`) and `gimp_mcp_client.py`
(`__version__`); keep the two in sync.

## [0.6.0] - 2026-12-11

Expands the typed surface from 252 to **290 MCP tools** (769 headless checks),
closing gaps found by auditing the 1,031 PDB procedures.

### Added

- Agent skill (`skills/gimp-mcp/SKILL.md`) so the repository installs with
  `npx skills add tigefa4u/gimp-mcp`; README documents the command.

- GitHub Actions workflow on `ubuntu-26.04` installing GIMP 3.2.8 from
  `ppa:ubuntuhandbook1/gimp-3` (the 26.04 archive has 3.2.2) and running the
  headless suite plus the client-resilience tests.

- Brush resources: `gimp_get_brush`, `gimp_set_brush`, `gimp_create_brush`
  (generated shape, radius, spikes, hardness, aspect, angle, spacing, bitmap size).
- Gradient editing: `gimp_get_gradient_segments`, `gimp_set_gradient_segment`,
  `gimp_gradient_segment_op` (delete/flip/move/replicate/split/blend/redistribute,
  colouring and blending enums), `gimp_get_gradient_samples`.
- Palettes: `gimp_set_palette_columns`, `gimp_export_palette`
  (CSS/Java/PHP/Python/text, active-palette export with context restore).
- Images: richer `gimp_get_image` (dirty, tattoo state, unit, resolution,
  XCF/import/export paths, components, colormap); `gimp_set_image_file`,
  `gimp_set_component`, `gimp_set_frozen`, `gimp_apply_image_policy`,
  `gimp_clean_image`, `gimp_image_tattoo_state`, `gimp_image_palette`.
- Drawables: `gimp_levels_stretch`, `gimp_extract_component`,
  `gimp_shadow_buffer` (merge/free), `gimp_copy_visible`,
  `gimp_copy_visible_to_buffer`.
- Text: `gimp_set_text_markup`; kerning, base direction, and box sizing via
  `gimp_set_text_layout`; `gimp_rasterize_text_layer`.
- Selection values (`gimp_get_selection_value`) and named cut (`gimp_cut_to_buffer`).
- Layer ordering: `gimp_raise_layer`/`gimp_lower_layer` accept `to_end=True`
  (`raise_item_to_top`/`lower_item_to_bottom`) instead of moving one step.
- Vector layers: `gimp_set_vector_stroke` gains dash offset and width unit;
  vector info reports the source `path_id` and stroke pattern.
- Paths: `gimp_copy_path`, `gimp_remove_path_stroke`,
  `gimp_close_path_stroke`, `gimp_path_stroke_measure` (length, point at distance).
- Layers: `gimp_pick_layer` (layer visible at a coordinate); `gimp_get_item_info`
  reports tree position.
- Buffers: `gimp_get_buffer` (dimensions, image type).
- Raw decoding: `gimp_open_raw` decodes through `rawtherapee-cli`/`darktable-cli`
  (GIMP's own raw loaders block in headless sessions) and loads the TIFF.
- Context: `gimp_set_context_options` (opacity, antialias, feather, distance
  metric, diagonal neighbours, gradient repeat/reverse/blend space, line-width
  unit), `gimp_context_stack` (push/pop), `gimp_set_undo_frozen`,
  stroke-method support in `gimp_paint_method`.

### Added

- pre-commit configuration (`.pre-commit-config.yaml`) with pre-commit-hooks and
  ruff, a correctness-only `ruff.toml`, and `mise run lint` / `lint-update`
  tasks; pre-commit.ci is configured to autofix PRs and update hooks monthly.

### Fixed

- Color lists now tolerate a 1e-4 roundoff outside 0..1 and clamp it; the
  ubuntu-26.04 CI run failed `context_restore` because GIMP's sRGB<->linear
  round-trip produced `1.0000001` on that CPU. Non-finite and genuinely
  out-of-range components are still rejected.

- Client tool signatures no longer use shared mutable `{}`/`[]` defaults
  (`gimp_apply_filter`, `gimp_execute_pdb`, `gimp_call_method`, `gimp_add_filter`,
  `gimp_set_filter_properties`, `call_api`, `gimp_export_image`); values are
  normalised inside the wrappers. `gimp_layer_bounds` no longer unpacks an
  unused status value or risk an `IndexError` on a malformed offsets tuple.

- `gimp_set_image_resolution(unit="MM")` was rejected because the unit table
  pointed at a non-existent `Gimp.Unit.millimeter` (the factory is `mm`).
- The resolution tool silently ignored `unit` when GIMP refused it (PIXEL and
  PERCENT are not image units); the applied unit is now verified by readback
  and an error is reported.

## [0.5.0] - 2026-12-10

First consolidated release of the GIMP 3.2 automation surface: **252 typed MCP
tools** over GIMP 3.2.8, with a 749-check headless integration suite.

### Added

- Image lifecycle: create/open/save/export/close, resolution, colour mode and
  precision, dither matrix, thumbnails, colour picking, undo groups.
- Layers and items: scale/resize/rotate/flip/offset, shear/matrix/2D/perspective
  transforms, masks (including mask ids as editable drawables), groups, link
  layers, vector layers, floating selections, thumbnails/bounds, alignment,
  colour tags, tattoos, blend/composite modes and spaces, locks.
- Drawables: fills (solid/pattern/bucket/gradient), strokes (selection/item/path),
  invert, brightness/contrast, levels, curves, hue/saturation, colour balance,
  equalize, shadows/highlights, pixel read/write, histogram, GEGL filter chains,
  paint tools (brush/pencil/eraser/airbrush/smudge/convolve/clone/heal).
- Selections: rectangle/ellipse/rounded/freehand/foreground/by-colour/contiguous,
  grow/shrink/border/feather/sharpen/flood, translate, channel round-trips.
- Paths: bezier construction, geometry, translate/scale/rotate/flip/reverse,
  path→selection, stroke with paint, import/export, text→path.
- Text: creation, text/font/colour/justification, layout (spacing, indent,
  language, antialias), hint style, outline (colour/width/caps/joins/miter,
  dash offset, direction), text info.
- Context and resources: colours, brush/pattern/gradient/palette/font selection,
  sampling, interpolation, line options, paint method, dash, transform options,
  dynamics and paint fade, palette creation/rename/delete, resource rename/delete/refresh,
  full context save/restore.
- Clipboard and buffers: copy/cut/paste, paste as new image, named buffers.
- File formats: 60 exporters with typed options, 91 loaders, XCF save,
  export-selection, format MIME/extension metadata.
- Metadata: comment, EXIF/IPTC/XMP tag read/edit, XML sidecar save/load,
  colour profile assign/convert/export, soft-proof simulation, out-of-gamut probe.
- Parasites, guides/grid/sample points, display present, progress, messages,
  help topics.
- Infrastructure: typed error codes and tracebacks, configurable client timeout,
  read-only retry on a dropped bridge connection,
  generated tool reference (`docs/TOOLS.md`), installer GIMP-version checks,
  security note.

### Known gaps

- No redo, undo freeze/thaw, drawable crop, selection→path, text-along-path,
  filter opacity/blend, paint tools for ink/mypaint/dodge/burn, sample-point
  colour, snapping preferences, or raw-image thumbnails: GIMP 3.2 exposes no API.
- PDB array arguments cannot be constructed through GI; `gimp_call_method`
  accepts plain lists instead. Primitive PDB arrays returned by procedures are
  opaque `GBoxed` values and are flagged as undecodable.
- Interactive popups and GUI-only workflows are not scriptable; the suite runs
  headless so display behaviour is verified manually.

[0.5.0]: https://github.com/tigefa4u/gimp-mcp/releases/tag/v0.5.0
