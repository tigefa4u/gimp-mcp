# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/) (`MAJOR.MINOR.PATCH`).

The plug-in version is reported by `gimp_status` (`plugin_version`) and defined
in `gimp_mcp_server.py` (`PLUGIN_VERSION`) and `gimp_mcp_client.py`
(`__version__`); keep the two in sync.

## [0.5.0] - 2026-12-10

First consolidated release of the GIMP 3.2 automation surface: **252 typed MCP
tools** over GIMP 3.2.8, with a 729-check headless integration suite.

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
