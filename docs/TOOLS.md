# gimp-mcp tool reference

Generated from `gimp_mcp_client.py` by `tools/generate_tool_reference.py`.
290 first-class MCP tools. Every tool returns a JSON object; errors
carry `status: "error"` and a `message`.

The escape hatches `gimp_execute_pdb`, `gimp_call_method`, and
`gimp_run_python` are documented in the README; they are not listed here.

## Index

- [`call_api`](#call-api)
- [`gimp_add_alpha`](#gimp-add-alpha)
- [`gimp_add_filter`](#gimp-add-filter)
- [`gimp_add_guide`](#gimp-add-guide)
- [`gimp_add_layer_mask`](#gimp-add-layer-mask)
- [`gimp_add_palette_entry`](#gimp-add-palette-entry)
- [`gimp_add_path_ellipse`](#gimp-add-path-ellipse)
- [`gimp_add_path_stroke`](#gimp-add-path-stroke)
- [`gimp_add_sample_point`](#gimp-add-sample-point)
- [`gimp_align_layer`](#gimp-align-layer)
- [`gimp_anchor_floating_selection`](#gimp-anchor-floating-selection)
- [`gimp_apply_filter`](#gimp-apply-filter)
- [`gimp_apply_image_policy`](#gimp-apply-image-policy)
- [`gimp_autocrop`](#gimp-autocrop)
- [`gimp_brightness_contrast`](#gimp-brightness-contrast)
- [`gimp_bucket_fill`](#gimp-bucket-fill)
- [`gimp_call_method`](#gimp-call-method)
- [`gimp_channel_to_selection`](#gimp-channel-to-selection)
- [`gimp_clean_image`](#gimp-clean-image)
- [`gimp_clear_metadata_tag`](#gimp-clear-metadata-tag)
- [`gimp_clear_selection`](#gimp-clear-selection)
- [`gimp_close_image`](#gimp-close-image)
- [`gimp_close_path_stroke`](#gimp-close-path-stroke)
- [`gimp_color_balance`](#gimp-color-balance)
- [`gimp_color_out_of_gamut`](#gimp-color-out-of-gamut)
- [`gimp_colorize`](#gimp-colorize)
- [`gimp_combine_masks`](#gimp-combine-masks)
- [`gimp_context_restore`](#gimp-context-restore)
- [`gimp_context_save`](#gimp-context-save)
- [`gimp_context_stack`](#gimp-context-stack)
- [`gimp_convert_color_profile`](#gimp-convert-color-profile)
- [`gimp_convert_image_mode`](#gimp-convert-image-mode)
- [`gimp_copy`](#gimp-copy)
- [`gimp_copy_path`](#gimp-copy-path)
- [`gimp_copy_to_buffer`](#gimp-copy-to-buffer)
- [`gimp_copy_visible`](#gimp-copy-visible)
- [`gimp_copy_visible_to_buffer`](#gimp-copy-visible-to-buffer)
- [`gimp_create_brush`](#gimp-create-brush)
- [`gimp_create_channel`](#gimp-create-channel)
- [`gimp_create_group`](#gimp-create-group)
- [`gimp_create_image`](#gimp-create-image)
- [`gimp_create_layer`](#gimp-create-layer)
- [`gimp_create_palette`](#gimp-create-palette)
- [`gimp_create_path`](#gimp-create-path)
- [`gimp_create_text_layer`](#gimp-create-text-layer)
- [`gimp_crop_to_selection`](#gimp-crop-to-selection)
- [`gimp_curves`](#gimp-curves)
- [`gimp_cut`](#gimp-cut)
- [`gimp_cut_to_buffer`](#gimp-cut-to-buffer)
- [`gimp_delete_buffer`](#gimp-delete-buffer)
- [`gimp_delete_guide`](#gimp-delete-guide)
- [`gimp_delete_palette`](#gimp-delete-palette)
- [`gimp_delete_palette_entry`](#gimp-delete-palette-entry)
- [`gimp_delete_parasite`](#gimp-delete-parasite)
- [`gimp_delete_path`](#gimp-delete-path)
- [`gimp_delete_resource`](#gimp-delete-resource)
- [`gimp_delete_sample_point`](#gimp-delete-sample-point)
- [`gimp_desaturate`](#gimp-desaturate)
- [`gimp_duplicate_channel`](#gimp-duplicate-channel)
- [`gimp_duplicate_image`](#gimp-duplicate-image)
- [`gimp_duplicate_layer`](#gimp-duplicate-layer)
- [`gimp_dynamics`](#gimp-dynamics)
- [`gimp_equalize`](#gimp-equalize)
- [`gimp_execute_pdb`](#gimp-execute-pdb)
- [`gimp_export_color_profile`](#gimp-export-color-profile)
- [`gimp_export_image`](#gimp-export-image)
- [`gimp_export_palette`](#gimp-export-palette)
- [`gimp_export_path`](#gimp-export-path)
- [`gimp_export_selection`](#gimp-export-selection)
- [`gimp_extend_path_stroke`](#gimp-extend-path-stroke)
- [`gimp_extract_component`](#gimp-extract-component)
- [`gimp_fill`](#gimp-fill)
- [`gimp_fill_polygon`](#gimp-fill-polygon)
- [`gimp_find_guide`](#gimp-find-guide)
- [`gimp_flatten_image`](#gimp-flatten-image)
- [`gimp_flip_layer`](#gimp-flip-layer)
- [`gimp_flip_path_stroke`](#gimp-flip-path-stroke)
- [`gimp_format_info`](#gimp-format-info)
- [`gimp_get_brush`](#gimp-get-brush)
- [`gimp_get_buffer`](#gimp-get-buffer)
- [`gimp_get_channel_info`](#gimp-get-channel-info)
- [`gimp_get_color_profile`](#gimp-get-color-profile)
- [`gimp_get_colors`](#gimp-get-colors)
- [`gimp_get_context`](#gimp-get-context)
- [`gimp_get_export_options`](#gimp-get-export-options)
- [`gimp_get_filter_options`](#gimp-get-filter-options)
- [`gimp_get_floating_selection`](#gimp-get-floating-selection)
- [`gimp_get_gradient_samples`](#gimp-get-gradient-samples)
- [`gimp_get_gradient_segments`](#gimp-get-gradient-segments)
- [`gimp_get_grid`](#gimp-get-grid)
- [`gimp_get_image`](#gimp-get-image)
- [`gimp_get_image_file`](#gimp-get-image-file)
- [`gimp_get_image_metadata`](#gimp-get-image-metadata)
- [`gimp_get_image_resolution`](#gimp-get-image-resolution)
- [`gimp_get_image_thumbnail`](#gimp-get-image-thumbnail)
- [`gimp_get_item_info`](#gimp-get-item-info)
- [`gimp_get_layer_bounds`](#gimp-get-layer-bounds)
- [`gimp_get_layer_mask`](#gimp-get-layer-mask)
- [`gimp_get_layer_thumbnail`](#gimp-get-layer-thumbnail)
- [`gimp_get_metadata`](#gimp-get-metadata)
- [`gimp_get_palette`](#gimp-get-palette)
- [`gimp_get_parasite`](#gimp-get-parasite)
- [`gimp_get_path_info`](#gimp-get-path-info)
- [`gimp_get_pdb_info`](#gimp-get-pdb-info)
- [`gimp_get_pixel`](#gimp-get-pixel)
- [`gimp_get_sample_point`](#gimp-get-sample-point)
- [`gimp_get_selected_items`](#gimp-get-selected-items)
- [`gimp_get_selected_layers`](#gimp-get-selected-layers)
- [`gimp_get_selection_value`](#gimp-get-selection-value)
- [`gimp_get_simulation`](#gimp-get-simulation)
- [`gimp_get_text_info`](#gimp-get-text-info)
- [`gimp_get_vector_layer`](#gimp-get-vector-layer)
- [`gimp_gradient_fill`](#gimp-gradient-fill)
- [`gimp_gradient_segment_op`](#gimp-gradient-segment-op)
- [`gimp_histogram`](#gimp-histogram)
- [`gimp_hue_saturation`](#gimp-hue-saturation)
- [`gimp_image_palette`](#gimp-image-palette)
- [`gimp_image_tattoo_state`](#gimp-image-tattoo-state)
- [`gimp_import_paths`](#gimp-import-paths)
- [`gimp_insert_layer_into_group`](#gimp-insert-layer-into-group)
- [`gimp_invert`](#gimp-invert)
- [`gimp_invert_selection`](#gimp-invert-selection)
- [`gimp_layer_from_drawable`](#gimp-layer-from-drawable)
- [`gimp_layer_from_visible`](#gimp-layer-from-visible)
- [`gimp_levels`](#gimp-levels)
- [`gimp_levels_stretch`](#gimp-levels-stretch)
- [`gimp_line_dash`](#gimp-line-dash)
- [`gimp_link_layer_get`](#gimp-link-layer-get)
- [`gimp_link_layer_new`](#gimp-link-layer-new)
- [`gimp_link_layer_set_file`](#gimp-link-layer-set-file)
- [`gimp_list_buffers`](#gimp-list-buffers)
- [`gimp_list_channels`](#gimp-list-channels)
- [`gimp_list_export_formats`](#gimp-list-export-formats)
- [`gimp_list_filter_operations`](#gimp-list-filter-operations)
- [`gimp_list_filters`](#gimp-list-filters)
- [`gimp_list_fonts`](#gimp-list-fonts)
- [`gimp_list_guides`](#gimp-list-guides)
- [`gimp_list_help_topics`](#gimp-list-help-topics)
- [`gimp_list_images`](#gimp-list-images)
- [`gimp_list_layers`](#gimp-list-layers)
- [`gimp_list_load_formats`](#gimp-list-load-formats)
- [`gimp_list_parasites`](#gimp-list-parasites)
- [`gimp_list_paths`](#gimp-list-paths)
- [`gimp_list_resources`](#gimp-list-resources)
- [`gimp_list_sample_points`](#gimp-list-sample-points)
- [`gimp_load_layer`](#gimp-load-layer)
- [`gimp_load_layers`](#gimp-load-layers)
- [`gimp_load_metadata`](#gimp-load-metadata)
- [`gimp_lower_layer`](#gimp-lower-layer)
- [`gimp_merge_down`](#gimp-merge-down)
- [`gimp_merge_filters`](#gimp-merge-filters)
- [`gimp_merge_group`](#gimp-merge-group)
- [`gimp_merge_visible_layers`](#gimp-merge-visible-layers)
- [`gimp_message`](#gimp-message)
- [`gimp_message_handler`](#gimp-message-handler)
- [`gimp_modify_selection`](#gimp-modify-selection)
- [`gimp_move_guide`](#gimp-move-guide)
- [`gimp_new_channel_from_component`](#gimp-new-channel-from-component)
- [`gimp_offset_layer`](#gimp-offset-layer)
- [`gimp_open_file`](#gimp-open-file)
- [`gimp_open_raw`](#gimp-open-raw)
- [`gimp_paint`](#gimp-paint)
- [`gimp_paint_method`](#gimp-paint-method)
- [`gimp_paste`](#gimp-paste)
- [`gimp_paste_as_new_image`](#gimp-paste-as-new-image)
- [`gimp_paste_from_buffer`](#gimp-paste-from-buffer)
- [`gimp_path_from_text_layer`](#gimp-path-from-text-layer)
- [`gimp_path_stroke_measure`](#gimp-path-stroke-measure)
- [`gimp_path_to_selection`](#gimp-path-to-selection)
- [`gimp_pick_color`](#gimp-pick-color)
- [`gimp_pick_layer`](#gimp-pick-layer)
- [`gimp_posterize`](#gimp-posterize)
- [`gimp_present_display`](#gimp-present-display)
- [`gimp_progress`](#gimp-progress)
- [`gimp_raise_layer`](#gimp-raise-layer)
- [`gimp_rasterize_text_layer`](#gimp-rasterize-text-layer)
- [`gimp_refresh_display`](#gimp-refresh-display)
- [`gimp_refresh_resources`](#gimp-refresh-resources)
- [`gimp_refresh_vector_layer`](#gimp-refresh-vector-layer)
- [`gimp_remove_alpha`](#gimp-remove-alpha)
- [`gimp_remove_channel`](#gimp-remove-channel)
- [`gimp_remove_filter`](#gimp-remove-filter)
- [`gimp_remove_floating_selection`](#gimp-remove-floating-selection)
- [`gimp_remove_layer`](#gimp-remove-layer)
- [`gimp_remove_layer_mask`](#gimp-remove-layer-mask)
- [`gimp_remove_path_stroke`](#gimp-remove-path-stroke)
- [`gimp_rename_buffer`](#gimp-rename-buffer)
- [`gimp_rename_palette`](#gimp-rename-palette)
- [`gimp_rename_resource`](#gimp-rename-resource)
- [`gimp_reorder_layer`](#gimp-reorder-layer)
- [`gimp_reset_colors`](#gimp-reset-colors)
- [`gimp_reset_context`](#gimp-reset-context)
- [`gimp_resize_canvas`](#gimp-resize-canvas)
- [`gimp_resize_image_to_layers`](#gimp-resize-image-to-layers)
- [`gimp_resize_layer`](#gimp-resize-layer)
- [`gimp_resize_layer_to_image`](#gimp-resize-layer-to-image)
- [`gimp_reverse_path_stroke`](#gimp-reverse-path-stroke)
- [`gimp_rotate_layer`](#gimp-rotate-layer)
- [`gimp_rotate_path_stroke`](#gimp-rotate-path-stroke)
- [`gimp_run_python`](#gimp-run-python)
- [`gimp_save_image`](#gimp-save-image)
- [`gimp_save_metadata`](#gimp-save-metadata)
- [`gimp_save_selection_to_channel`](#gimp-save-selection-to-channel)
- [`gimp_save_xcf`](#gimp-save-xcf)
- [`gimp_scale_image`](#gimp-scale-image)
- [`gimp_scale_layer`](#gimp-scale-layer)
- [`gimp_scale_path_stroke`](#gimp-scale-path-stroke)
- [`gimp_search_pdb`](#gimp-search-pdb)
- [`gimp_select_all`](#gimp-select-all)
- [`gimp_select_by_color`](#gimp-select-by-color)
- [`gimp_select_contiguous`](#gimp-select-contiguous)
- [`gimp_select_ellipse`](#gimp-select-ellipse)
- [`gimp_select_foreground`](#gimp-select-foreground)
- [`gimp_select_freehand`](#gimp-select-freehand)
- [`gimp_select_none`](#gimp-select-none)
- [`gimp_select_polygon`](#gimp-select-polygon)
- [`gimp_select_rectangle`](#gimp-select-rectangle)
- [`gimp_select_round_rectangle`](#gimp-select-round-rectangle)
- [`gimp_selection_flood`](#gimp-selection-flood)
- [`gimp_selection_sharpen`](#gimp-selection-sharpen)
- [`gimp_set_brush`](#gimp-set-brush)
- [`gimp_set_brush_options`](#gimp-set-brush-options)
- [`gimp_set_channel_color_tag`](#gimp-set-channel-color-tag)
- [`gimp_set_channel_properties`](#gimp-set-channel-properties)
- [`gimp_set_color_profile`](#gimp-set-color-profile)
- [`gimp_set_colors`](#gimp-set-colors)
- [`gimp_set_component`](#gimp-set-component)
- [`gimp_set_context_options`](#gimp-set-context-options)
- [`gimp_set_dither_matrix`](#gimp-set-dither-matrix)
- [`gimp_set_filter_properties`](#gimp-set-filter-properties)
- [`gimp_set_filter_visibility`](#gimp-set-filter-visibility)
- [`gimp_set_frozen`](#gimp-set-frozen)
- [`gimp_set_gradient_segment`](#gimp-set-gradient-segment)
- [`gimp_set_grid`](#gimp-set-grid)
- [`gimp_set_group_expanded`](#gimp-set-group-expanded)
- [`gimp_set_image_comment`](#gimp-set-image-comment)
- [`gimp_set_image_file`](#gimp-set-image-file)
- [`gimp_set_image_precision`](#gimp-set-image-precision)
- [`gimp_set_image_resolution`](#gimp-set-image-resolution)
- [`gimp_set_interpolation`](#gimp-set-interpolation)
- [`gimp_set_layer_color_tag`](#gimp-set-layer-color-tag)
- [`gimp_set_layer_locks`](#gimp-set-layer-locks)
- [`gimp_set_layer_mode`](#gimp-set-layer-mode)
- [`gimp_set_layer_name`](#gimp-set-layer-name)
- [`gimp_set_layer_opacity`](#gimp-set-layer-opacity)
- [`gimp_set_layer_visibility`](#gimp-set-layer-visibility)
- [`gimp_set_line_options`](#gimp-set-line-options)
- [`gimp_set_mask_editing`](#gimp-set-mask-editing)
- [`gimp_set_mask_visibility`](#gimp-set-mask-visibility)
- [`gimp_set_metadata_tag`](#gimp-set-metadata-tag)
- [`gimp_set_palette_columns`](#gimp-set-palette-columns)
- [`gimp_set_palette_entry`](#gimp-set-palette-entry)
- [`gimp_set_parasite`](#gimp-set-parasite)
- [`gimp_set_pixel`](#gimp-set-pixel)
- [`gimp_set_resource`](#gimp-set-resource)
- [`gimp_set_sample_options`](#gimp-set-sample-options)
- [`gimp_set_selected_items`](#gimp-set-selected-items)
- [`gimp_set_selected_layers`](#gimp-set-selected-layers)
- [`gimp_set_simulation`](#gimp-set-simulation)
- [`gimp_set_tattoo`](#gimp-set-tattoo)
- [`gimp_set_text`](#gimp-set-text)
- [`gimp_set_text_advanced`](#gimp-set-text-advanced)
- [`gimp_set_text_color`](#gimp-set-text-color)
- [`gimp_set_text_font`](#gimp-set-text-font)
- [`gimp_set_text_justification`](#gimp-set-text-justification)
- [`gimp_set_text_layout`](#gimp-set-text-layout)
- [`gimp_set_text_markup`](#gimp-set-text-markup)
- [`gimp_set_text_outline`](#gimp-set-text-outline)
- [`gimp_set_undo_enabled`](#gimp-set-undo-enabled)
- [`gimp_set_undo_frozen`](#gimp-set-undo-frozen)
- [`gimp_set_vector_fill`](#gimp-set-vector-fill)
- [`gimp_set_vector_stroke`](#gimp-set-vector-stroke)
- [`gimp_shadow_buffer`](#gimp-shadow-buffer)
- [`gimp_shadows_highlights`](#gimp-shadows-highlights)
- [`gimp_status`](#gimp-status)
- [`gimp_stroke_item`](#gimp-stroke-item)
- [`gimp_stroke_path`](#gimp-stroke-path)
- [`gimp_stroke_selection`](#gimp-stroke-selection)
- [`gimp_swap_colors`](#gimp-swap-colors)
- [`gimp_threshold`](#gimp-threshold)
- [`gimp_transform_2d`](#gimp-transform-2d)
- [`gimp_transform_matrix`](#gimp-transform-matrix)
- [`gimp_transform_options`](#gimp-transform-options)
- [`gimp_transform_perspective`](#gimp-transform-perspective)
- [`gimp_transform_shear`](#gimp-transform-shear)
- [`gimp_translate_path_stroke`](#gimp-translate-path-stroke)
- [`gimp_translate_selection`](#gimp-translate-selection)
- [`gimp_undo_group_end`](#gimp-undo-group-end)
- [`gimp_undo_group_start`](#gimp-undo-group-start)
- [`gimp_vector_layer_new`](#gimp-vector-layer-new)

## call_api

```python
call_api(ctx: Context, api_path: str, args: Optional[list] = None, kwargs: Optional[dict] = None)
```

Call any GIMP API method dynamically (legacy compatibility).

Parameters:
- api_path: The path to the API method
- args: List of positional arguments
- kwargs: Dictionary of keyword arguments

## gimp_add_alpha

```python
gimp_add_alpha(layer_id: int)
```

Add an alpha channel to a layer that lacks one.

## gimp_add_filter

```python
gimp_add_filter(layer_id: int, filter_name: str, properties: Optional[dict] = None, name: Optional[str] = None)
```

Attach a non-destructive GEGL filter to a layer.
filter_name: an operation such as "gegl:gaussian-blur" (see gimp_list_filter_operations).
properties: filter config values, e.g. {"std-dev-x": 6.0}.

## gimp_add_guide

```python
gimp_add_guide(image_id: int, orientation: str = 'HORIZONTAL', position: int = 0)
```

Add a guide line: HORIZONTAL or VERTICAL at an integer pixel position.

## gimp_add_layer_mask

```python
gimp_add_layer_mask(layer_id: int, mask_type: str = 'WHITE')
```

Add a layer mask.
mask_type: WHITE, BLACK, ALPHA, ALPHA_TRANSFER, SELECTION, or COPY (CHANNEL is unsupported).

## gimp_add_palette_entry

```python
gimp_add_palette_entry(palette: str, color: Any, name: Optional[str] = None)
```

Append a colour to a palette and return its index.

## gimp_add_path_ellipse

```python
gimp_add_path_ellipse(image_id: int, path_id: int, center_x: float = 0.0, center_y: float = 0.0, radius_x: float = 10.0, radius_y: float = 10.0, angle: float = 0.0)
```

Add an ellipse stroke to a path (radii in pixels, angle in degrees).

## gimp_add_path_stroke

```python
gimp_add_path_stroke(image_id: int, path_id: int, points: list, closed: bool = False)
```

Add a polyline stroke to a path.
points: list of [x, y] pairs or a flat [x1, y1, x2, y2, ...] list; a single point starts a
stroke you can extend with gimp_extend_path_stroke.

## gimp_add_sample_point

```python
gimp_add_sample_point(image_id: int, x: int = 0, y: int = 0)
```

Add a color sample point at (x, y).

## gimp_align_layer

```python
gimp_align_layer(layer_id: int, horizontal: str = 'none', vertical: str = 'none')
```

Align a layer to the image canvas: left/center/right, top/middle/bottom.

## gimp_anchor_floating_selection

```python
gimp_anchor_floating_selection(layer_id: int)
```

Anchor a floating selection, merging it into the layer it is attached to.

## gimp_apply_filter

```python
gimp_apply_filter(drawable_id: int, filter_name: str = 'gegl:gaussian-blur', properties: Optional[dict] = None)
```

Apply a GEGL filter to a drawable/layer.

Parameters:
- drawable_id: The ID of the layer/drawable
- filter_name: GEGL operation name (e.g. 'gegl:gaussian-blur', 'gegl:sepia', 'gegl:pixelize')
- properties: Dictionary of filter properties (e.g. {'std-dev-x': 5.0, 'std-dev-y': 5.0})

Returns:
- Status message.

## gimp_apply_image_policy

```python
gimp_apply_image_policy(image_id: int, policy: str, interactive: bool = False)
```

Apply an import policy: rotate (EXIF orientation) or color-profile conversion.

## gimp_autocrop

```python
gimp_autocrop(image_id: int, layer_id: Optional[int] = None, margin: int = 0)
```

Crop an image to the visible pixels of a layer.

Parameters:
- image_id: The ID of the image
- layer_id: Layer whose alpha bounds define the crop (defaults to the top layer)
- margin: Extra pixels to keep around the visible bounds

Returns:
- JSON object with the new image dimensions and crop origin.

## gimp_brightness_contrast

```python
gimp_brightness_contrast(layer_id: int, brightness: float = 0.0, contrast: float = 0.0)
```

Adjust brightness and contrast, each between -1.0 and 1.0.

## gimp_bucket_fill

```python
gimp_bucket_fill(layer_id: int, fill_type: str = 'FOREGROUND', x: Optional[float] = None, y: Optional[float] = None)
```

Seed-fill a contiguous region (defaults to the layer centre).

## gimp_call_method

```python
gimp_call_method(target: str, method: str, id: Optional[int] = None, args: Optional[list] = None, kwargs: Optional[dict] = None)
```

Call any GIMP API method on an object — the escape hatch for procedures whose PDB form needs arrays.
target: image, layer, item, channel, path, display (with id), or context, gimp, pdb.
Strings like "layer:12", "image:3", or "color:#ff8800" inside args or kwargs are resolved to live
objects/colors, so gimp_call_method("image", "set_selected_layers", id=3, args=[["layer:12"]]) works.
Arbitrary API access: same trust level as gimp_run_python.

## gimp_channel_to_selection

```python
gimp_channel_to_selection(image_id: int, channel_id: int, operation: str = 'REPLACE')
```

Turn a channel into the image selection (REPLACE/ADD/SUBTRACT/INTERSECT).

## gimp_clean_image

```python
gimp_clean_image(image_id: int)
```

Reset the image's dirty count to zero WITHOUT saving (gimp-image-clean-all).

## gimp_clear_metadata_tag

```python
gimp_clear_metadata_tag(image_id: int, tag: str)
```

Remove a tag from the image metadata.

## gimp_clear_selection

```python
gimp_clear_selection(image_id: int, layer_id: int)
```

Clear the pixels inside the current selection of a layer.

Parameters:
- image_id: The ID of the image
- layer_id: The ID of the layer to clear

Returns:
- JSON object confirming the selected pixels were cleared.

## gimp_close_image

```python
gimp_close_image(image_id: int)
```

Close an image without saving, deleting the displays this server created for it.
Fails for tabs the user opened, which GIMP 3 does not let a plug-in close.

## gimp_close_path_stroke

```python
gimp_close_path_stroke(image_id: int, path_id: int, stroke_id: int, precision: float = 0.001)
```

Close a path stroke (needed before it contributes to a selection).

## gimp_color_balance

```python
gimp_color_balance(layer_id: int, transfer_mode: str = 'MIDTONES', preserve_luminosity: bool = True, cyan_red: float = 0.0, magenta_green: float = 0.0, yellow_blue: float = 0.0)
```

Colour balance for shadows, midtones, or highlights.

## gimp_color_out_of_gamut

```python
gimp_color_out_of_gamut(color: Optional[str] = None, image_id: Optional[int] = None, x: Optional[float] = None, y: Optional[float] = None, profile_path: Optional[str] = None, intent: str = 'PERCEPTUAL')
```

Check whether a colour (or image pixel) falls outside a profile's gamut.

## gimp_colorize

```python
gimp_colorize(layer_id: int, hue: float = 0.0, saturation: float = 0.0, lightness: float = 0.0)
```

Colorize a layer: hue 0-360, saturation and lightness -100..100.

## gimp_combine_masks

```python
gimp_combine_masks(image_id: int, channel1_id: int, channel2_id: int, operation: str = 'ADD', offset_x: int = 0, offset_y: int = 0)
```

Combine channel2 into channel1 with REPLACE/ADD/SUBTRACT/INTERSECT at an offset.

## gimp_context_restore

```python
gimp_context_restore(state: dict)
```

Restore a context snapshot from gimp_context_save (reports partial failures).

## gimp_context_save

```python
gimp_context_save()
```

Snapshot the full tool context (colours, resources, line, sampling, paint).

## gimp_context_stack

```python
gimp_context_stack(action: str)
```

Push or pop the plug-in context stack (push/pop pairs nest).

## gimp_convert_color_profile

```python
gimp_convert_color_profile(image_id: int, path: Optional[str] = None, builtin: Optional[str] = None, intent: str = 'PERCEPTUAL', bpc: bool = True)
```

Convert pixels to another colour profile with a rendering intent.

## gimp_convert_image_mode

```python
gimp_convert_image_mode(image_id: int, mode: str = 'RGB', dither: str = 'NONE', palette_type: str = 'GENERATE', colors: int = 256, alpha_dither: bool = False, remove_unused: bool = True)
```

Convert the image colour mode: RGB, GRAY, or INDEXED.
For INDEXED: dither NONE/FS/FS_LOWBLEED/FIXED, palette GENERATE/MONO/WEB/CUSTOM, colors 2-256.

## gimp_copy

```python
gimp_copy(image_id: int, layer_id: Optional[int] = None, copy_visible: bool = False)
```

Copy a layer's selection (or the whole visible image) to the clipboard.

## gimp_copy_path

```python
gimp_copy_path(image_id: int, path_id: int, position: int = 0)
```

Duplicate a path (the copy is inserted into the image).

## gimp_copy_to_buffer

```python
gimp_copy_to_buffer(layer_id: int, buffer_name: str = 'buffer')
```

Copy a layer's selection into a named buffer (GIMP may suffix the name).

## gimp_copy_visible

```python
gimp_copy_visible(image_id: int)
```

Copy the merged visible projection of an image to the clipboard.

## gimp_copy_visible_to_buffer

```python
gimp_copy_visible_to_buffer(image_id: int, name: str)
```

Copy the merged visible projection into a named buffer.

## gimp_create_brush

```python
gimp_create_brush(name: str)
```

Create a new generated brush resource (edit it with gimp_set_brush).

## gimp_create_channel

```python
gimp_create_channel(image_id: int, name: str = 'Channel', width: Optional[int] = None, height: Optional[int] = None, opacity: float = 100.0, color: Any = None)
```

Add an empty channel (defaults to the image size and a black color).

## gimp_create_group

```python
gimp_create_group(image_id: int, name: str = 'Group', position: int = 0)
```

Create an empty layer group at a stack position.

## gimp_create_image

```python
gimp_create_image(width: int = 800, height: int = 600, fill_type: str = 'WHITE')
```

Create a new image in GIMP with a default background layer.

Parameters:
- width: Width of the image in pixels (default 800)
- height: Height of the image in pixels (default 600)
- fill_type: Fill background with 'WHITE', 'TRANSPARENT', 'FOREGROUND', or 'BACKGROUND'

Returns:
- JSON object with new image_id and layer_id.

## gimp_create_layer

```python
gimp_create_layer(image_id: int, name: str = 'New Layer', width: int = 0, height: int = 0, opacity: float = 100.0, position: int = 0)
```

Add a new layer to an image.

Parameters:
- image_id: The target image ID
- name: Layer name (default 'New Layer')
- width: Layer width (default 0 matches image width)
- height: Layer height (default 0 matches image height)
- opacity: Layer opacity from 0.0 to 100.0
- position: Stack position in the image (0 is top)

Returns:
- JSON object with new layer_id.

## gimp_create_palette

```python
gimp_create_palette(name: str)
```

Create an empty palette resource (GIMP suffixes a duplicate name).

## gimp_create_path

```python
gimp_create_path(image_id: int, name: str = 'Path')
```

Create an empty vector path in an image.

## gimp_create_text_layer

```python
gimp_create_text_layer(image_id: int, text: str, font: str = 'Sans-serif', size: float = 48.0, unit: str = 'PIXEL', color: Any = None, x: int = 0, y: int = 0, name: Optional[str] = None, position: int = 0)
```

Add a text layer to an image. The layer auto-sizes to the rendered text.
font: any family from gimp_list_fonts (e.g. "Sans-serif", "DejaVu Sans").
unit: PIXEL, INCH, MM, POINT, or PERCENT. color: optional fill color.
x/y: layer offsets. position: stack position (0 is the top).

## gimp_crop_to_selection

```python
gimp_crop_to_selection(image_id: int)
```

Crop an image to its current selection bounds.

Parameters:
- image_id: The ID of the image

Returns:
- JSON object with the new image dimensions and crop origin.

## gimp_curves

```python
gimp_curves(layer_id: int, channel: str = 'VALUE', points: Optional[list] = None, values: Optional[list] = None)
```

Apply curves via smooth spline points [x,y,…] or 256 explicit samples.

## gimp_cut

```python
gimp_cut(layer_id: int)
```

Cut the current selection out of a layer into the clipboard.

## gimp_cut_to_buffer

```python
gimp_cut_to_buffer(layer_id: int, buffer_name: str = 'buffer')
```

Cut the selection (or the whole drawable) into a named buffer.

## gimp_delete_buffer

```python
gimp_delete_buffer(buffer_name: str)
```

Delete a named buffer.

## gimp_delete_guide

```python
gimp_delete_guide(image_id: int, guide_id: int)
```

Delete a guide.

## gimp_delete_palette

```python
gimp_delete_palette(name: str)
```

Delete a palette resource.

## gimp_delete_palette_entry

```python
gimp_delete_palette_entry(palette: str, index: int)
```

Remove a palette entry by index.

## gimp_delete_parasite

```python
gimp_delete_parasite(name: str, image_id: Optional[int] = None, layer_id: Optional[int] = None)
```

Detach a parasite from an image or item.

## gimp_delete_path

```python
gimp_delete_path(image_id: int, path_id: int)
```

Delete a path from an image.

## gimp_delete_resource

```python
gimp_delete_resource(kind: str, name: str)
```

Delete a resource (palette/brush/gradient/pattern/font).

## gimp_delete_sample_point

```python
gimp_delete_sample_point(image_id: int, sample_point_id: int)
```

Delete a sample point.

## gimp_desaturate

```python
gimp_desaturate(layer_id: int, mode: str = 'LUMINANCE')
```

Desaturate a layer. mode: LUMINANCE, LUMA, LIGHTNESS, AVERAGE, or VALUE.

## gimp_duplicate_channel

```python
gimp_duplicate_channel(image_id: int, channel_id: int, name: Optional[str] = None)
```

Copy a channel, inserting the copy above the source.

## gimp_duplicate_image

```python
gimp_duplicate_image(image_id: int)
```

Duplicate a whole image (all layers) into a new view.

## gimp_duplicate_layer

```python
gimp_duplicate_layer(layer_id: int, name: Optional[str] = None)
```

Duplicate a layer, inserting the copy directly above the source.

## gimp_dynamics

```python
gimp_dynamics(enabled: Optional[bool] = None, emulate: Optional[bool] = None, name: Optional[str] = None, fade_length: Optional[float] = None, fade_repeat: Optional[str] = None)
```

Get or set brush dynamics enable/emulate/name and paint fade options.

## gimp_equalize

```python
gimp_equalize(layer_id: int, mask_only: bool = False)
```

Equalize a layer's histogram.

## gimp_execute_pdb

```python
gimp_execute_pdb(procedure_name: str, args: Optional[dict] = None)
```

Execute any procedure from the GIMP Procedural Database (PDB).

Parameters:
- procedure_name: Name of the procedure (e.g. 'gimp-image-scale', 'gimp-drawable-invert')
- args: Dictionary of argument names and values

Returns:
- JSON string of procedure return values.

## gimp_export_color_profile

```python
gimp_export_color_profile(image_id: int, path: str, effective: bool = True)
```

Write an image's ICC profile to a file (effective profile by default).

## gimp_export_image

```python
gimp_export_image(image_id: int, file_path: str, format: Optional[str] = None, options: Optional[dict] = None)
```

Export an image with explicit file-format options (PNG, JPEG, TIFF, WebP, PSD, PDF, GIF, …).
format: inferred from the path extension when omitted (jpg/tif/heic aliases accepted).
options: format procedure properties, e.g. {"compression": 9} or {"quality": 95};
use gimp_get_export_options to list valid names, types, and defaults.

## gimp_export_palette

```python
gimp_export_palette(palette: str, format: str, path: str)
```

Write a palette as css/java/php/python/text to an absolute path.

The exporter reads the *active* context palette, so the tool activates the
requested palette and restores the previous one afterwards.

## gimp_export_path

```python
gimp_export_path(image_id: int, file_path: str, path_id: Optional[int] = None)
```

Export one path (or every path) to an SVG file.

## gimp_export_selection

```python
gimp_export_selection(image_id: int, path: str, format: Optional[str] = None, options: Optional[dict] = None)
```

Export only the selected area (crops a duplicate, exports it, discards the copy).

## gimp_extend_path_stroke

```python
gimp_extend_path_stroke(image_id: int, path_id: int, stroke_id: int, points: list, mode: str = 'LINE', closed: bool = False)
```

Extend an existing stroke.
mode LINE: points are [x, y] pairs; mode CURVE: [cx1, cy1, cx2, cy2, x, y] sextets.

## gimp_extract_component

```python
gimp_extract_component(layer_id: int, component: str, invert: bool = False, linear: bool = False)
```

Reduce a drawable to one colour component in place (RED/GREEN/BLUE/GRAY/INDEXED/ALPHA).

## gimp_fill

```python
gimp_fill(layer_id: int, color: Any = None, fill_type: str = 'FOREGROUND')
```

Fill a layer: only the selected area when a selection exists, otherwise the whole layer.
color: name, '#rrggbb', or [r, g, b(, a)]; becomes the foreground color.
fill_type: FOREGROUND (default), BACKGROUND, WHITE, TRANSPARENT, or PATTERN.

## gimp_fill_polygon

```python
gimp_fill_polygon(image_id: int, points: list, color: Any, feather: float = 0.0, layer_id: Optional[int] = None, operation: str = 'REPLACE', keep_selection: bool = False)
```

Draw a filled polygon in one call: select the points, then fill them with a color.
points: list of [x, y] pairs or a flat [x1, y1, x2, y2, ...] list.
The selection is cleared afterwards unless keep_selection is true.

## gimp_find_guide

```python
gimp_find_guide(image_id: int, orientation: Optional[str] = None, position: Optional[int] = None, tolerance: int = 0)
```

Find guides by orientation and/or position (± tolerance).

## gimp_flatten_image

```python
gimp_flatten_image(image_id: int)
```

Merge every visible layer into one, dropping hidden layers and transparency.

## gimp_flip_layer

```python
gimp_flip_layer(layer_id: int, direction: str = 'HORIZONTAL')
```

Flip a layer in place. direction: HORIZONTAL or VERTICAL. Clear the selection first.

## gimp_flip_path_stroke

```python
gimp_flip_path_stroke(image_id: int, path_id: int, stroke_id: int, direction: str = 'HORIZONTAL', axis: float = 0.0)
```

Flip one path stroke across an axis (direction HORIZONTAL or VERTICAL).

## gimp_format_info

```python
gimp_format_info(format: str)
```

Report a format's MIME types, extensions, and load/export procedures.

## gimp_get_brush

```python
gimp_get_brush(brush: str)
```

Report a brush's generated shape, radius, spikes, hardness, aspect, angle, spacing, size.

## gimp_get_buffer

```python
gimp_get_buffer(name: str)
```

Report a named clipboard buffer's dimensions and image type.

## gimp_get_channel_info

```python
gimp_get_channel_info(channel_id: int, width: int = 32, height: int = 32)
```

Report a channel's attributes plus a base64 PNG thumbnail.

## gimp_get_color_profile

```python
gimp_get_color_profile(image_id: int, include_icc: bool = False)
```

Report the embedded and effective colour profiles of an image.

## gimp_get_colors

```python
gimp_get_colors()
```

Return the context foreground and background colors as linear RGBA lists.

## gimp_get_context

```python
gimp_get_context()
```

Snapshot the GIMP context: colours, brush/pattern/gradient/palette/font/dynamics,
line width/cap/join, sample threshold/merged/criterion/transparent, interpolation, antialias.

## gimp_get_export_options

```python
gimp_get_export_options(format: str)
```

List a format's export options (name, type, default, description) before calling gimp_export_image.

## gimp_get_filter_options

```python
gimp_get_filter_options(filter_name: str)
```

Report a filter's configurable properties with types and defaults.

## gimp_get_floating_selection

```python
gimp_get_floating_selection(image_id: int)
```

Report the image's floating selection and the drawable it is attached to.

## gimp_get_gradient_samples

```python
gimp_get_gradient_samples(gradient: str, num_samples: int = 16, positions: Optional[List[float]] = None, reverse: bool = False)
```

Sample gradient colours uniformly (num_samples) or at explicit positions.

## gimp_get_gradient_segments

```python
gimp_get_gradient_segments(gradient: str, index: Optional[int] = None)
```

List a gradient's segments (positions, endpoint colours, colour model, blending).

## gimp_get_grid

```python
gimp_get_grid(image_id: int)
```

Report the image grid: style, spacing, offset, and colors.

## gimp_get_image

```python
gimp_get_image(image_id: Optional[int] = None)
```

Get detailed information for a specific image, including layers and dimensions.
If image_id is omitted, returns info for the first open image.

Parameters:
- image_id: The ID of the image (optional)

Returns:
- JSON object with image width, height, resolution, and layer hierarchy.

## gimp_get_image_file

```python
gimp_get_image_file(image_id: int)
```

Report the image's native file and last exported file, with existence checks.

## gimp_get_image_metadata

```python
gimp_get_image_metadata(image_id: int)
```

Report comment, MIME type, colorspace, EXIF/IPTC tag names, and camera fields.

## gimp_get_image_resolution

```python
gimp_get_image_resolution(image_id: int)
```

Report an image's resolution and unit.

## gimp_get_image_thumbnail

```python
gimp_get_image_thumbnail(image_id: int, width: int = 128, height: int = 128, alpha: str = 'KEEP_ALPHA')
```

Render a thumbnail as base64 PNG data with its dimensions.
alpha: KEEP_ALPHA, LARGE_CHECKS, or SMALL_CHECKS (checkerboard for transparency).

## gimp_get_item_info

```python
gimp_get_item_info(item_id: int)
```

Report any item's type, parent, children, locks, colour tag, tattoo, parasites.

## gimp_get_layer_bounds

```python
gimp_get_layer_bounds(layer_id: int)
```

Report a layer's size, offsets, and content bounds.

## gimp_get_layer_mask

```python
gimp_get_layer_mask(layer_id: int)
```

Report a layer's mask id and geometry; feed the id to drawable tools.

## gimp_get_layer_thumbnail

```python
gimp_get_layer_thumbnail(layer_id: int, width: int = 64, height: int = 64, alpha: str = 'KEEP_ALPHA')
```

Render a layer thumbnail as a base64 PNG.

## gimp_get_metadata

```python
gimp_get_metadata(image_id: int, tag: Optional[str] = None, include_xml: bool = True)
```

Read image metadata: EXIF/IPTC/XMP tag names, one tag value, or the XML.

## gimp_get_palette

```python
gimp_get_palette(palette: str, filter: str = '')
```

Report a palette's entries (index, name, colour), optionally name-filtered.

## gimp_get_parasite

```python
gimp_get_parasite(name: str, image_id: Optional[int] = None, layer_id: Optional[int] = None)
```

Read a parasite (data as byte list, base64, and UTF-8 text when valid).

## gimp_get_path_info

```python
gimp_get_path_info(image_id: int, path_id: int, stroke_id: Optional[int] = None, precision: float = 0.5)
```

Report a path's strokes with their control points, length, and closure.

## gimp_get_pdb_info

```python
gimp_get_pdb_info(procedure_name: str)
```

Get detailed documentation and argument specifications for a PDB procedure.

Parameters:
- procedure_name: The procedure name to inspect

Returns:
- JSON object with documentation, arguments, and return value types.

## gimp_get_pixel

```python
gimp_get_pixel(layer_id: int, x: int, y: int)
```

Read one pixel as linear RGBA floats.

## gimp_get_sample_point

```python
gimp_get_sample_point(image_id: int, sample_point_id: int)
```

Report one sample point's position.

## gimp_get_selected_items

```python
gimp_get_selected_items(image_id: int)
```

Report selected layer, channel, path, and drawable ids.

## gimp_get_selected_layers

```python
gimp_get_selected_layers(image_id: int)
```

List the image's selected layers.

## gimp_get_selection_value

```python
gimp_get_selection_value(image_id: int, x: int, y: int)
```

Report whether a pixel is selected (0-255 value) at an image coordinate.

## gimp_get_simulation

```python
gimp_get_simulation(image_id: int)
```

Report the image's soft-proof simulation profile, intent, and BPC flag.

## gimp_get_text_info

```python
gimp_get_text_info(layer_id: int)
```

Report a text layer's text, font, size, unit, color, justification, and bounds.

## gimp_get_vector_layer

```python
gimp_get_vector_layer(layer_id: int)
```

Report a vector layer's fill and stroke settings.

## gimp_gradient_fill

```python
gimp_gradient_fill(layer_id: int, gradient_type: str = 'LINEAR', offset: float = 0.0, x1: Optional[float] = None, y1: Optional[float] = None, x2: Optional[float] = None, y2: Optional[float] = None, supersample: bool = False, max_depth: int = 3, threshold: float = 0.2, dither: bool = True)
```

Fill a layer with a gradient (defaults to the full diagonal).

## gimp_gradient_segment_op

```python
gimp_gradient_segment_op(gradient: str, op: str, start_segment: int = 0, end_segment: Optional[int] = None, delta: float = 0.1, control_compress: bool = True, replicate_times: int = 1, split_parts: int = 2, coloring_type: str = 'RGB', blending_function: str = 'LINEAR')
```

Run a segment-range operation: delete, flip, move, replicate, split-midpoint,
split-uniform, blend-colors, blend-opacity, redistribute-handles,
set-coloring-type, or set-blending-function.

## gimp_histogram

```python
gimp_histogram(layer_id: int, channel: str = 'VALUE', start: float = 0.0, end: float = 1.0)
```

Histogram statistics (mean, std-dev, median, pixels, count, percentile).

## gimp_hue_saturation

```python
gimp_hue_saturation(layer_id: int, hue_range: str = 'ALL', hue_offset: float = 0.0, lightness: float = 0.0, saturation: float = 0.0, overlap: float = 0.0)
```

Shift hue, lightness, and saturation for a hue range.

## gimp_image_palette

```python
gimp_image_palette(image_id: int, palette: Optional[str] = None)
```

Read an indexed image's colormap, or copy a named palette into it.

## gimp_image_tattoo_state

```python
gimp_image_tattoo_state(image_id: int, state: Optional[int] = None)
```

Read or set the image's tattoo counter.

## gimp_import_paths

```python
gimp_import_paths(image_id: int, file_path: str, merge: bool = True, scale: bool = False)
```

Import paths from an SVG file into an image.

## gimp_insert_layer_into_group

```python
gimp_insert_layer_into_group(image_id: int, group_id: int, layer_id: int, position: int = 0)
```

Move an existing layer into a group at the given child position.

## gimp_invert

```python
gimp_invert(layer_id: int, linear: bool = False)
```

Invert a layer. linear=True inverts in linear light instead of sRGB values.

## gimp_invert_selection

```python
gimp_invert_selection(image_id: int)
```

Invert the current selection on an image.

Parameters:
- image_id: The ID of the image

Returns:
- JSON object with the inverted selection bounds.

## gimp_layer_from_drawable

```python
gimp_layer_from_drawable(layer_id: int, image_id: Optional[int] = None, name: Optional[str] = None, position: int = 0)
```

Copy a drawable into a new layer (same image by default).

## gimp_layer_from_visible

```python
gimp_layer_from_visible(image_id: int, name: Optional[str] = None, position: int = 0)
```

Create a layer from the image's visible projection (merged copy).

## gimp_levels

```python
gimp_levels(layer_id: int, channel: str = 'VALUE', low_input: float = 0.0, high_input: float = 1.0, clamp_input: bool = True, gamma: float = 1.0, low_output: float = 0.0, high_output: float = 1.0, clamp_output: bool = True)
```

Apply colour levels to a layer (input/output ranges and gamma).

## gimp_levels_stretch

```python
gimp_levels_stretch(layer_id: int)
```

Auto-stretch intensity levels over the drawable's 0-255 range.

## gimp_line_dash

```python
gimp_line_dash(pattern: Optional[list] = None, offset: Optional[float] = None)
```

Get or set the context line dash pattern and dash offset.

## gimp_link_layer_get

```python
gimp_link_layer_get(layer_id: int)
```

Report a link layer's file, MIME type, and whether the file exists.

## gimp_link_layer_new

```python
gimp_link_layer_new(image_id: int, path: str, position: int = 0)
```

Link an external image file as a link layer (kept in sync with the file).

## gimp_link_layer_set_file

```python
gimp_link_layer_set_file(layer_id: int, path: str)
```

Point a link layer at a different file.

## gimp_list_buffers

```python
gimp_list_buffers(filter: Optional[str] = None)
```

List named buffers, optionally filtered by substring.

## gimp_list_channels

```python
gimp_list_channels(image_id: int)
```

List an image's channels with name, size, opacity, visibility, and color.

## gimp_list_export_formats

```python
gimp_list_export_formats()
```

List every export format GIMP provides, with its PDB procedure name.

## gimp_list_filter_operations

```python
gimp_list_filter_operations(filter: str = '')
```

List available GEGL filter operations (e.g. filter="blur").

## gimp_list_filters

```python
gimp_list_filters(layer_id: int)
```

List a layer's non-destructive GEGL filters with visibility and opacity.

## gimp_list_fonts

```python
gimp_list_fonts(filter: Optional[str] = None)
```

List available font families, optionally filtered by a substring or pattern.

## gimp_list_guides

```python
gimp_list_guides(image_id: int)
```

List an image's guides with their orientation and position.

## gimp_list_help_topics

```python
gimp_list_help_topics()
```

List GIMP's help topics (the gimp-help-* procedures).

## gimp_list_images

```python
gimp_list_images()
```

List all open images in GIMP with their IDs, dimensions, and names.

Returns:
- JSON list of images.

## gimp_list_layers

```python
gimp_list_layers(image_id: int)
```

List all layers in an image.

Parameters:
- image_id: The ID of the image

Returns:
- JSON list of layers with ID, name, dimensions, opacity, and visibility.

## gimp_list_load_formats

```python
gimp_list_load_formats()
```

List the file formats GIMP can load (91 procedures).

## gimp_list_parasites

```python
gimp_list_parasites(image_id: Optional[int] = None, layer_id: Optional[int] = None)
```

List parasite names attached to an image or item.

## gimp_list_paths

```python
gimp_list_paths(image_id: int)
```

List an image's paths with name, visibility, and stroke ids.

## gimp_list_resources

```python
gimp_list_resources(type: str, filter: Optional[str] = None)
```

List resource names. type: brush, pattern, gradient, palette, or font.

## gimp_list_sample_points

```python
gimp_list_sample_points(image_id: int)
```

List an image's sample points with their positions.

## gimp_load_layer

```python
gimp_load_layer(image_id: int, file_path: str)
```

Load a file as a new layer in an existing image.

## gimp_load_layers

```python
gimp_load_layers(image_id: int, file_path: str)
```

Load every layer of a file (e.g. an XCF) into an existing image.

## gimp_load_metadata

```python
gimp_load_metadata(image_id: int, path: str)
```

Read metadata XML from a file and apply it to the image.

## gimp_lower_layer

```python
gimp_lower_layer(layer_id: int, to_end: bool = False)
```

Move a layer one step down, or to the bottom of its level with to_end=True.

## gimp_merge_down

```python
gimp_merge_down(image_id: int, layer_id: int, merge_type: str = 'EXPAND_AS_NECESSARY')
```

Merge a layer into the one below it.

## gimp_merge_filters

```python
gimp_merge_filters(layer_id: int)
```

Apply (bake) every filter on a layer and empty its stack.

## gimp_merge_group

```python
gimp_merge_group(group_id: int)
```

Merge a group's children into a single layer (GIMP's merge group).

## gimp_merge_visible_layers

```python
gimp_merge_visible_layers(image_id: int, merge_type: str = 'EXPAND_AS_NECESSARY')
```

Merge every visible layer into one.
merge_type: EXPAND_AS_NECESSARY, CLIP_TO_IMAGE, CLIP_TO_BOTTOM_LAYER, or FLATTEN_IMAGE.

## gimp_message

```python
gimp_message(text: str)
```

Show a message through GIMP's message handler (console by default).

## gimp_message_handler

```python
gimp_message_handler(handler: Optional[str] = None)
```

Get or set the message handler: CONSOLE, ERROR_CONSOLE, or MESSAGE_BOX.

## gimp_modify_selection

```python
gimp_modify_selection(image_id: int, operation: str = 'GROW', amount: float = 1.0)
```

Grow, shrink, border, or feather the current selection.
operation: GROW, SHRINK, BORDER (whole pixels), or FEATHER (soft pixels).

## gimp_move_guide

```python
gimp_move_guide(image_id: int, guide_id: int, position: int)
```

Move a guide by recreating it at a new position (GIMP has no move call).

## gimp_new_channel_from_component

```python
gimp_new_channel_from_component(image_id: int, component: str = 'RED', name: str = 'Component')
```

Build a channel from an image component: RED, GREEN, BLUE, ALPHA, GRAY, or INDEXED.

## gimp_offset_layer

```python
gimp_offset_layer(layer_id: int, offset_x: int = 0, offset_y: int = 0, wrap: str = 'TRANSPARENT', color: Any = None)
```

Move a layer's content by an offset.
wrap: TRANSPARENT, WRAP_AROUND, or COLOR (fill the gap with `color`, default black).

## gimp_open_file

```python
gimp_open_file(file_path: str)
```

Open an image file from disk into GIMP.

Parameters:
- file_path: Absolute or relative path to the image file

Returns:
- JSON object with opened image_id and dimensions.

## gimp_open_raw

```python
gimp_open_raw(path: str, decoder: str = 'rawtherapee', timeout: float = 300)
```

Decode a camera raw through rawtherapee-cli or darktable-cli, then load it in GIMP.

GIMP's own raw loaders need a running darktable/rawtherapee GUI and block in
headless sessions, so the CLI route is used instead.

## gimp_paint

```python
gimp_paint(layer_id: int, strokes: list, tool: str = 'paintbrush', pressure: float = 0.5, method: str = 'CONSTANT', fade_out: float = 0.0, gradient_length: float = 0.0, hardness: str = 'HARD', convolve_type: str = 'BLUR', clone_type: str = 'IMAGE', src_layer_id: Optional[int] = None, src_x: float = 0.0, src_y: float = 0.0)
```

Paint a stroke with paintbrush/pencil/eraser/airbrush/smudge/convolve/clone/heal.

strokes is a flat [x1, y1, x2, y2, …] list; clone and heal need src_layer_id.

## gimp_paint_method

```python
gimp_paint_method(method: Optional[str] = None, stroke_method: Optional[str] = None)
```

Get or set the paint method and stroke method (LINE/PAINT_METHOD).

## gimp_paste

```python
gimp_paste(layer_id: int, paste_into: bool = False, anchor: bool = True)
```

Paste the clipboard as a new layer (or into the layer when paste_into).

## gimp_paste_as_new_image

```python
gimp_paste_as_new_image()
```

Paste the clipboard into a new image and show it.

## gimp_paste_from_buffer

```python
gimp_paste_from_buffer(layer_id: int, buffer_name: str, paste_into: bool = False, anchor: bool = True)
```

Paste a named buffer into a layer as a floating selection, anchored by default.

## gimp_path_from_text_layer

```python
gimp_path_from_text_layer(image_id: int, layer_id: int)
```

Create a path from a text layer's glyph outlines.

## gimp_path_stroke_measure

```python
gimp_path_stroke_measure(image_id: int, path_id: int, stroke_id: int, distance: Optional[float] = None, precision: float = 0.001)
```

Measure a stroke's length, and optionally the point and slope at a distance.

## gimp_path_to_selection

```python
gimp_path_to_selection(image_id: int, path_id: int, operation: str = 'REPLACE')
```

Convert a path into the image selection (REPLACE/ADD/SUBTRACT/INTERSECT).

## gimp_pick_color

```python
gimp_pick_color(image_id: int, x: float, y: float, layer_id: Optional[int] = None, sample_merged: bool = True, sample_average: bool = False, average_radius: float = 0.0)
```

Sample a colour at a pixel position (optionally averaged or merged).

## gimp_pick_layer

```python
gimp_pick_layer(image_id: int, x: int, y: int)
```

Report the topmost layer visible at an image coordinate.

## gimp_posterize

```python
gimp_posterize(layer_id: int, levels: int = 4)
```

Reduce a layer to a number of tonal levels (2-256).

## gimp_present_display

```python
gimp_present_display(image_id: int)
```

Bring an image's display window to the front (needs a GUI session).

## gimp_progress

```python
gimp_progress(action: str, text: Optional[str] = None, fraction: Optional[float] = None)
```

Drive GIMP's progress indicator: init, update, pulse, text, or end.

## gimp_raise_layer

```python
gimp_raise_layer(layer_id: int, to_end: bool = False)
```

Move a layer one step up, or to the top of its level with to_end=True.

## gimp_rasterize_text_layer

```python
gimp_rasterize_text_layer(layer_id: int)
```

Bake a text layer into a plain raster layer (glyphs only, canvas-sized).

## gimp_refresh_display

```python
gimp_refresh_display()
```

Flush and update GIMP's display windows so all changes are visible immediately.

Returns:
- Success status.

## gimp_refresh_resources

```python
gimp_refresh_resources(kind: Optional[str] = None)
```

Rescan brush/pattern/gradient/palette/font/dynamics resources (all when omitted).

## gimp_refresh_vector_layer

```python
gimp_refresh_vector_layer(layer_id: int)
```

Re-render a vector layer after its source path changed.

## gimp_remove_alpha

```python
gimp_remove_alpha(layer_id: int)
```

Flatten a layer, removing its alpha channel.

## gimp_remove_channel

```python
gimp_remove_channel(image_id: int, channel_id: int)
```

Delete a channel from an image.

## gimp_remove_filter

```python
gimp_remove_filter(layer_id: int, filter_id: int)
```

Remove a filter from a layer's stack.

## gimp_remove_floating_selection

```python
gimp_remove_floating_selection(layer_id: int)
```

Discard a floating selection without merging it.

## gimp_remove_layer

```python
gimp_remove_layer(image_id: int, layer_id: int)
```

Delete a layer from an image.

Parameters:
- image_id: The ID of the image
- layer_id: The ID of the layer to remove

Returns:
- Success or error status.

## gimp_remove_layer_mask

```python
gimp_remove_layer_mask(layer_id: int, mode: str = 'APPLY')
```

Remove a layer mask, applying it to the layer (APPLY) or dropping it (DISCARD).

## gimp_remove_path_stroke

```python
gimp_remove_path_stroke(image_id: int, path_id: int, stroke_id: int)
```

Remove one stroke from a path.

## gimp_rename_buffer

```python
gimp_rename_buffer(buffer_name: str, new_name: str)
```

Rename a named buffer.

## gimp_rename_palette

```python
gimp_rename_palette(name: str, new_name: str)
```

Rename a palette resource.

## gimp_rename_resource

```python
gimp_rename_resource(kind: str, name: str, new_name: str)
```

Rename a resource (palette/brush/gradient/pattern/font).

## gimp_reorder_layer

```python
gimp_reorder_layer(layer_id: int, position: int)
```

Move a layer to an absolute stack position (0 is the top layer).

## gimp_reset_colors

```python
gimp_reset_colors()
```

Reset the context colors to GIMP's defaults (black/white).

## gimp_reset_context

```python
gimp_reset_context()
```

Reset the context to GIMP's defaults and return the new snapshot.

## gimp_resize_canvas

```python
gimp_resize_canvas(image_id: int, width: int, height: int, offset_x: int = 0, offset_y: int = 0)
```

Resize an image's canvas, moving its layers by the given offsets.

Parameters:
- image_id: The ID of the image
- width: New canvas width
- height: New canvas height
- offset_x: Horizontal offset applied to the layers
- offset_y: Vertical offset applied to the layers

Returns:
- JSON object with the new canvas dimensions.

## gimp_resize_image_to_layers

```python
gimp_resize_image_to_layers(image_id: int)
```

Resize the canvas to the bounding box of all layers.

## gimp_resize_layer

```python
gimp_resize_layer(layer_id: int, width: int, height: int, offset_x: int = 0, offset_y: int = 0)
```

Resize a layer to new dimensions, moving its content by the given offsets.

## gimp_resize_layer_to_image

```python
gimp_resize_layer_to_image(layer_id: int)
```

Resize a layer so it covers the whole image canvas.

## gimp_reverse_path_stroke

```python
gimp_reverse_path_stroke(image_id: int, path_id: int, stroke_id: int)
```

Reverse a stroke's direction (useful before stroking text along a path).

## gimp_rotate_layer

```python
gimp_rotate_layer(layer_id: int, degrees: int = 90)
```

Rotate a layer in place. degrees: 90, 180, or 270. Clear the selection first.

## gimp_rotate_path_stroke

```python
gimp_rotate_path_stroke(image_id: int, path_id: int, stroke_id: int, angle: float = 90.0, center_x: float = 0.0, center_y: float = 0.0)
```

Rotate one path stroke by `angle` degrees around (center_x, center_y).

## gimp_run_python

```python
gimp_run_python(code: str)
```

Execute custom Python code inside GIMP's environment for advanced tasks.
In the scope: Gimp, Gegl, GLib, Gio. Set variable 'result' to return data.

Parameters:
- code: Python code snippet to execute inside GIMP

Returns:
- JSON object with captured stdout output and result value.

## gimp_save_image

```python
gimp_save_image(image_id: int, file_path: str)
```

Save or export an image to disk (PNG, JPEG, TIFF, XCF, etc.).

Parameters:
- image_id: The ID of the image to save
- file_path: Target file path on disk

Returns:
- JSON object confirming saved path.

## gimp_save_metadata

```python
gimp_save_metadata(image_id: int, path: str)
```

Write the image metadata as XML (GIMP serialize format).

## gimp_save_selection_to_channel

```python
gimp_save_selection_to_channel(image_id: int, name: Optional[str] = None)
```

Save the current selection into a new channel.

## gimp_save_xcf

```python
gimp_save_xcf(image_id: int, file_path: str)
```

Save the image as a layered XCF file.

## gimp_scale_image

```python
gimp_scale_image(image_id: int, width: int, height: int)
```

Scale the whole image (all layers) to new pixel dimensions.

## gimp_scale_layer

```python
gimp_scale_layer(layer_id: int, width: int, height: int, local_origin: bool = False)
```

Scale a single layer to new pixel dimensions.

## gimp_scale_path_stroke

```python
gimp_scale_path_stroke(image_id: int, path_id: int, stroke_id: int, scale_x: float = 1.0, scale_y: Optional[float] = None)
```

Scale one path stroke around its origin.

## gimp_search_pdb

```python
gimp_search_pdb(filter_text: str = '')
```

Search available procedures in GIMP's Procedural Database (PDB).

Parameters:
- filter_text: Search substring to filter procedures by name (e.g. 'scale', 'blur', 'layer')

Returns:
- JSON list of matching procedures and their blurbs.

## gimp_select_all

```python
gimp_select_all(image_id: int)
```

Select the whole canvas.

## gimp_select_by_color

```python
gimp_select_by_color(image_id: int, color: Any, layer_id: Optional[int] = None, threshold: Optional[float] = None, operation: str = 'REPLACE')
```

Select pixels matching a color on a layer (defaults to the top layer).
color: name, '#rrggbb', or [r, g, b(, a)] in 0.0-1.0.
threshold: 0.0-1.0 tolerance; omit to use GIMP's current sample threshold.

## gimp_select_contiguous

```python
gimp_select_contiguous(image_id: int, x: int, y: int, layer_id: Optional[int] = None, threshold: Optional[float] = None, sample_merged: bool = False, operation: str = 'REPLACE', feather: float = 0.0)
```

Select the connected region of similar color at (x, y) — the fuzzy/contiguous select.
threshold: 0.0-1.0 tolerance; omit to use GIMP's current sample threshold.
sample_merged: match against all visible layers, not just the given layer.

## gimp_select_ellipse

```python
gimp_select_ellipse(image_id: int, x: int, y: int, width: int, height: int, operation: str = 'REPLACE', feather: float = 0.0)
```

Select an ellipse inside the given bounding box.
operation: REPLACE, ADD, SUBTRACT, or INTERSECT. feather softens the edge in pixels.

## gimp_select_foreground

```python
gimp_select_foreground(image_id: int, layer_id: int, mask_layer_id: int, mode: str = 'MATTING')
```

Extract a foreground selection using a trimap layer.

Parameters:
- image_id: The ID of the image
- layer_id: Source layer to extract from
- mask_layer_id: Trimap layer; white=foreground, black=background, gray=uncertain
- mode: Extraction mode, currently 'MATTING'

Returns:
- JSON object with the extracted selection bounds.

## gimp_select_freehand

```python
gimp_select_freehand(image_id: int, points: list, operation: str = 'REPLACE', feather: float = 0.0, smooth: int = 0)
```

Create a freehand/lasso selection from a closed path of points.

Parameters:
- image_id: The ID of the image
- points: List of [x, y] pairs, or a flat [x1, y1, x2, y2, ...] list
- operation: Selection operation: 'REPLACE', 'ADD', 'SUBTRACT', or 'INTERSECT'
- feather: Optional feather radius in pixels
- smooth: Number of closed-path smoothing passes (0-5)

Returns:
- JSON object with the selection bounds.

## gimp_select_none

```python
gimp_select_none(image_id: int)
```

Clear the current selection on an image.

Parameters:
- image_id: The ID of the image

Returns:
- JSON object confirming the selection was cleared.

## gimp_select_polygon

```python
gimp_select_polygon(image_id: int, points: list, operation: str = 'REPLACE', feather: float = 0.0)
```

Create a polygon selection over an image.

Parameters:
- image_id: The ID of the image
- points: List of [x, y] pairs, or a flat [x1, y1, x2, y2, ...] list
- operation: Selection operation: 'REPLACE', 'ADD', 'SUBTRACT', or 'INTERSECT'
- feather: Optional feather radius in pixels

Returns:
- JSON object with the selection bounds.

## gimp_select_rectangle

```python
gimp_select_rectangle(image_id: int, x: int, y: int, width: int, height: int, operation: str = 'REPLACE', feather: float = 0.0)
```

Select a rectangular region.
operation: REPLACE, ADD, SUBTRACT, or INTERSECT. feather softens the edge in pixels.

## gimp_select_round_rectangle

```python
gimp_select_round_rectangle(image_id: int, x: int, y: int, width: int, height: int, corner_radius_x: float = 0.0, corner_radius_y: float = 0.0, operation: str = 'REPLACE', feather: float = 0.0)
```

Select a rectangle with rounded corners (radii in pixels).

## gimp_selection_flood

```python
gimp_selection_flood(image_id: int)
```

Fill holes in the selection mask.

## gimp_selection_sharpen

```python
gimp_selection_sharpen(image_id: int)
```

Sharpen the selection mask, removing its anti-aliasing.

## gimp_set_brush

```python
gimp_set_brush(brush: str, shape: Optional[str] = None, radius: Optional[float] = None, spikes: Optional[int] = None, hardness: Optional[float] = None, aspect_ratio: Optional[float] = None, angle: Optional[float] = None, spacing: Optional[int] = None)
```

Edit a generated brush's parameters (built-in brushes refuse edits).

## gimp_set_brush_options

```python
gimp_set_brush_options(size: Optional[float] = None, hardness: Optional[float] = None, spacing: Optional[float] = None, angle: Optional[float] = None, aspect_ratio: Optional[float] = None, force: Optional[float] = None)
```

Tune the active brush: size, hardness (0.0-1.0), spacing (fraction of brush width), angle,
aspect ratio, force (0.0-1.0).
Stroke width for gimp_stroke_selection / gimp_stroke_path follows the brush size.

## gimp_set_channel_color_tag

```python
gimp_set_channel_color_tag(channel_id: int, tag: str)
```

Set a channel's colour tag (NONE/RED/ORANGE/YELLOW/GREEN/BLUE/VIOLET/GRAY/BROWN).

## gimp_set_channel_properties

```python
gimp_set_channel_properties(image_id: int, channel_id: int, name: Optional[str] = None, opacity: Optional[float] = None, visible: Optional[bool] = None, show_masked: Optional[bool] = None, color: Any = None)
```

Update a channel's name, opacity (0-100), visibility, mask overlay, or color.

## gimp_set_color_profile

```python
gimp_set_color_profile(image_id: int, path: Optional[str] = None, builtin: Optional[str] = None, clear: bool = False)
```

Assign an ICC profile from a file or builtin (srgb/adobe/linear) without converting.

## gimp_set_colors

```python
gimp_set_colors(foreground: Any = None, background: Any = None)
```

Set the context foreground and/or background color (name, '#rrggbb', or [r, g, b(, a)]).

## gimp_set_component

```python
gimp_set_component(image_id: int, component: str, active: Optional[bool] = None, visible: Optional[bool] = None)
```

Toggle an image component (RED/GREEN/BLUE/GRAY/INDEXED/ALPHA) active or visible.

## gimp_set_context_options

```python
gimp_set_context_options(opacity: Optional[float] = None, antialias: Optional[bool] = None, feather: Optional[bool] = None, feather_radius: Optional[float] = None, feather_radius_x: Optional[float] = None, feather_radius_y: Optional[float] = None, distance_metric: Optional[str] = None, diagonal_neighbors: Optional[bool] = None, gradient_repeat_mode: Optional[str] = None, gradient_reverse: Optional[bool] = None, gradient_blend_space: Optional[str] = None, line_width_unit: Optional[str] = None)
```

Set painting context knobs: opacity, antialias, feather, metrics, gradient fill options.

## gimp_set_dither_matrix

```python
gimp_set_dither_matrix(width: int, height: int, matrix: Optional[list] = None)
```

Set the dither matrix used when converting to indexed mode (0,0 resets).

## gimp_set_filter_properties

```python
gimp_set_filter_properties(layer_id: int, filter_id: int, properties: Optional[dict] = None)
```

Change an attached filter's properties.

## gimp_set_filter_visibility

```python
gimp_set_filter_visibility(layer_id: int, filter_id: int, visible: bool = True)
```

Enable or bypass a single filter.

## gimp_set_frozen

```python
gimp_set_frozen(image_id: int, target: str, frozen: bool = True)
```

Freeze/thaw the layer, path, or channel list so bulk edits render once.

## gimp_set_gradient_segment

```python
gimp_set_gradient_segment(gradient: str, index: int, left_pos: Optional[float] = None, middle_pos: Optional[float] = None, right_pos: Optional[float] = None, left_color: Optional[str] = None, right_color: Optional[str] = None, coloring_type: Optional[str] = None, blending_function: Optional[str] = None)
```

Edit one gradient segment (custom gradients only; built-ins are read-only).

## gimp_set_grid

```python
gimp_set_grid(image_id: int, style: Optional[str] = None, spacing_x: Optional[float] = None, spacing_y: Optional[float] = None, offset_x: Optional[float] = None, offset_y: Optional[float] = None, foreground: Any = None, background: Any = None)
```

Update grid properties. style: SOLID, INTERSECTIONS, DOTS, DOUBLE_DASH, or ON_OFF_DASH.

## gimp_set_group_expanded

```python
gimp_set_group_expanded(group_id: int, expanded: bool = True)
```

Collapse or expand a layer group in the layer list.

## gimp_set_image_comment

```python
gimp_set_image_comment(image_id: int, comment: str = '')
```

Set the image comment; an empty string clears it.

## gimp_set_image_file

```python
gimp_set_image_file(image_id: int, path: str)
```

Mark the image's file path (what Save uses); does not write anything.

## gimp_set_image_precision

```python
gimp_set_image_precision(image_id: int, precision: str = 'U8_NON_LINEAR')
```

Convert the image precision: U8/U16/U32/HALF/FLOAT/DOUBLE with _NON_LINEAR/_LINEAR/_PERCEPTUAL.

## gimp_set_image_resolution

```python
gimp_set_image_resolution(image_id: int, x: float = 300.0, y: Optional[float] = None, unit: Optional[str] = None)
```

Set print resolution (DPI) and optionally the unit: PIXEL, INCH, MM, POINT, PERCENT.

## gimp_set_interpolation

```python
gimp_set_interpolation(interpolation: str)
```

Set the context interpolation: NONE, LINEAR, CUBIC, NOHALO, or LOHALO.

## gimp_set_layer_color_tag

```python
gimp_set_layer_color_tag(layer_id: int, tag: str)
```

Set a layer's colour tag.

## gimp_set_layer_locks

```python
gimp_set_layer_locks(layer_id: int, lock_alpha: Optional[bool] = None, lock_content: Optional[bool] = None, lock_position: Optional[bool] = None, lock_visibility: Optional[bool] = None)
```

Set a layer's locks: alpha, content, position, visibility.

## gimp_set_layer_mode

```python
gimp_set_layer_mode(layer_id: int, mode: Optional[str] = None, composite_mode: Optional[str] = None, composite_space: Optional[str] = None, blend_space: Optional[str] = None)
```

Set a layer's blend mode, composite mode, or composite/blend colour space.

## gimp_set_layer_name

```python
gimp_set_layer_name(layer_id: int, name: str)
```

Rename a layer.

## gimp_set_layer_opacity

```python
gimp_set_layer_opacity(layer_id: int, opacity: float = 100.0)
```

Set the opacity of a layer.

Parameters:
- layer_id: The ID of the layer
- opacity: Opacity from 0.0 (transparent) to 100.0 (opaque)

Returns:
- Success or error status.

## gimp_set_layer_visibility

```python
gimp_set_layer_visibility(layer_id: int, visible: bool = True)
```

Show or hide a layer.

Parameters:
- layer_id: The ID of the layer
- visible: True to show, False to hide

Returns:
- Success or error status.

## gimp_set_line_options

```python
gimp_set_line_options(width: Optional[float] = None, cap_style: Optional[str] = None, join_style: Optional[str] = None, miter_limit: Optional[float] = None)
```

Set stroke geometry: width, cap (BUTT/ROUND/SQUARE), join (MITER/ROUND/BEVEL), miter limit.

## gimp_set_mask_editing

```python
gimp_set_mask_editing(layer_id: int, editing: bool = True)
```

Switch the layer's paint target between the layer and its mask.

## gimp_set_mask_visibility

```python
gimp_set_mask_visibility(layer_id: int, visible: bool = True)
```

Show or hide a layer's mask in the canvas.

## gimp_set_metadata_tag

```python
gimp_set_metadata_tag(image_id: int, tag: str, value: str | int, kind: str = 'string')
```

Set an EXIF/IPTC/XMP tag on the image metadata (kind: string or long).

## gimp_set_palette_columns

```python
gimp_set_palette_columns(palette: str, columns: int)
```

Set a palette's display column count (built-in palettes are read-only).

## gimp_set_palette_entry

```python
gimp_set_palette_entry(palette: str, index: int, color: Any = None, name: Optional[str] = None)
```

Change an existing palette entry's colour and/or name.

## gimp_set_parasite

```python
gimp_set_parasite(name: str, image_id: Optional[int] = None, layer_id: Optional[int] = None, data: Optional[str] = None, data_base64: Optional[str] = None, persistent: bool = True, undoable: bool = False)
```

Attach a parasite to an image or item; data is text, an int list, or base64.

## gimp_set_pixel

```python
gimp_set_pixel(layer_id: int, x: int, y: int, color: str)
```

Write one pixel (colour name, #rrggbb, or 0-1 float list).

## gimp_set_resource

```python
gimp_set_resource(type: str, name: str)
```

Select a context resource. type: brush, pattern, gradient, palette, font, or dynamics.

## gimp_set_sample_options

```python
gimp_set_sample_options(threshold: Optional[float] = None, merged: Optional[bool] = None, criterion: Optional[str] = None, transparent: Optional[bool] = None)
```

Adjust color-sampling behaviour (threshold 0-1, merged, criterion, transparent).

## gimp_set_selected_items

```python
gimp_set_selected_items(image_id: int, channel_ids: Optional[list] = None, path_ids: Optional[list] = None)
```

Select channels and/or paths by id (layers use gimp_set_selected_layers).

## gimp_set_selected_layers

```python
gimp_set_selected_layers(image_id: int, layer_ids: list)
```

Select specific layers (non-empty list of layer ids).

## gimp_set_simulation

```python
gimp_set_simulation(image_id: int, path: Optional[str] = None, builtin: Optional[str] = None, clear: bool = False, intent: Optional[str] = None, bpc: Optional[bool] = None)
```

Set the soft-proof simulation (profile, intent, black-point compensation).

## gimp_set_tattoo

```python
gimp_set_tattoo(layer_id: int, tattoo: int)
```

Set an item's permanent tattoo (a positive integer identifier).

## gimp_set_text

```python
gimp_set_text(layer_id: int, text: str)
```

Replace the text of a text layer; the layer resizes to fit.

## gimp_set_text_advanced

```python
gimp_set_text_advanced(layer_id: int, hint_style: Optional[str] = None, outline_dash_offset: Optional[float] = None, outline_direction: Optional[str] = None)
```

Set a text layer's hint style, outline dash offset, or outline direction.

## gimp_set_text_color

```python
gimp_set_text_color(layer_id: int, color: Any)
```

Set a text layer's fill color (name, '#rrggbb', or [r, g, b(, a)] in 0.0-1.0).

## gimp_set_text_font

```python
gimp_set_text_font(layer_id: int, font: str, size: Optional[float] = None, unit: str = 'PIXEL')
```

Change a text layer's font family and optionally its size.

## gimp_set_text_justification

```python
gimp_set_text_justification(layer_id: int, justification: str = 'LEFT')
```

Set text alignment: LEFT, CENTER, RIGHT, or FILL.

## gimp_set_text_layout

```python
gimp_set_text_layout(layer_id: int, line_spacing: Optional[float] = None, letter_spacing: Optional[float] = None, indent: Optional[float] = None, language: Optional[str] = None, antialias: Optional[bool] = None, kerning: Optional[bool] = None, base_direction: Optional[str] = None, box_width: Optional[float] = None, box_height: Optional[float] = None)
```

Adjust text layout: spacing, indent, language, antialias, kerning, direction, and box size.

base_direction accepts LTR/RTL/TTB_*; box_width+box_height resize the text box.

## gimp_set_text_markup

```python
gimp_set_text_markup(layer_id: int, markup: str)
```

Set Pango markup on a text layer (replaces plain text; gimp_set_text clears it).

## gimp_set_text_outline

```python
gimp_set_text_outline(layer_id: int, enabled: Optional[bool] = None, color: Any = None, width: Optional[float] = None, unit: str = 'PIXEL', antialias: Optional[bool] = None, cap_style: Optional[str] = None, join_style: Optional[str] = None, miter_limit: Optional[float] = None)
```

Configure the text outline: enabled, colour, width (with unit), caps, joins, miter limit.

## gimp_set_undo_enabled

```python
gimp_set_undo_enabled(image_id: int, enabled: bool = True)
```

Enable or disable the image's undo stack (disable for bulk scripted edits).

## gimp_set_undo_frozen

```python
gimp_set_undo_frozen(image_id: int, frozen: bool = True)
```

Freeze (stop recording) or thaw the image undo stack; nests with balanced calls.

## gimp_set_vector_fill

```python
gimp_set_vector_fill(layer_id: int, color: Optional[str] = None, enabled: Optional[bool] = None)
```

Set a vector layer's fill colour and/or fill enablement.

## gimp_set_vector_stroke

```python
gimp_set_vector_stroke(layer_id: int, color: Optional[str] = None, width: Optional[float] = None, enabled: Optional[bool] = None, cap_style: Optional[str] = None, join_style: Optional[str] = None, miter_limit: Optional[float] = None, dash_pattern: Optional[list] = None, dash_offset: Optional[float] = None, width_unit: Optional[str] = None)
```

Set a vector layer's stroke colour, width, width unit, caps/joins, miter, dash.

## gimp_shadow_buffer

```python
gimp_shadow_buffer(layer_id: int, action: str, undo: bool = True)
```

Merge the drawable's shadow buffer into it, or free the shadow data.

The shadow buffer is a Gegl.Buffer (not a GimpDrawable); get_pixel cannot read it.

## gimp_shadows_highlights

```python
gimp_shadows_highlights(layer_id: int, shadows: float = 0.0, highlights: float = 0.0, whitepoint: float = 0.0, radius: float = 50.0, compress: float = 50.0, shadows_ccorrect: float = 0.0, highlights_ccorrect: float = 0.0)
```

Lighten shadows / recover highlights with colour correction.

## gimp_status

```python
gimp_status()
```

Check connection status, GIMP version, and open images count.

Returns:
- JSON string with GIMP version, server status, and count of open images.

## gimp_stroke_item

```python
gimp_stroke_item(layer_id: int, item_id: int)
```

Stroke an item's outline (e.g. a path) onto a layer with the current brush.

## gimp_stroke_path

```python
gimp_stroke_path(image_id: int, path_id: int, layer_id: Optional[int] = None)
```

Paint a path onto a layer with the current brush, foreground color, and line width.

## gimp_stroke_selection

```python
gimp_stroke_selection(image_id: int, layer_id: Optional[int] = None, width: float = 2.0, color: Any = None)
```

Outline the current selection on a layer (defaults to the top layer).
width: line width in pixels. color: optional stroke color; omit to keep the foreground color.

## gimp_swap_colors

```python
gimp_swap_colors()
```

Swap the context foreground and background colors.

## gimp_threshold

```python
gimp_threshold(layer_id: int, low: float = 0.5, high: float = 1.0, channel: str = 'VALUE')
```

Threshold a layer: values between low and high become white, the rest black (0.0-1.0).
channel: VALUE, LUMINANCE, RED, GREEN, BLUE, or ALPHA.

## gimp_transform_2d

```python
gimp_transform_2d(layer_id: int, source_x: float, source_y: float, scale_x: float, scale_y: float, angle: float, dest_x: float, dest_y: float)
```

Scale/rotate a layer about a source point into a destination point.

## gimp_transform_matrix

```python
gimp_transform_matrix(layer_id: int, coeffs: list)
```

Apply a 3x3 transformation matrix to a layer (9 numbers).

## gimp_transform_options

```python
gimp_transform_options(direction: Optional[str] = None, resize: Optional[str] = None)
```

Get or set transform direction (FORWARD/BACKWARD) and resize mode.

## gimp_transform_perspective

```python
gimp_transform_perspective(layer_id: int, corners: list)
```

Apply a perspective transform from 4 corner pairs (8 numbers).

## gimp_transform_shear

```python
gimp_transform_shear(layer_id: int, magnitude: float, shear_type: str = 'HORIZONTAL')
```

Shear a layer horizontally or vertically.

## gimp_translate_path_stroke

```python
gimp_translate_path_stroke(image_id: int, path_id: int, stroke_id: int, x: float = 0.0, y: float = 0.0)
```

Move one path stroke by (x, y).

## gimp_translate_selection

```python
gimp_translate_selection(image_id: int, offx: int, offy: int)
```

Move the current selection by an integer offset.

## gimp_undo_group_end

```python
gimp_undo_group_end(image_id: int)
```

Close the undo group opened by gimp_undo_group_start.

## gimp_undo_group_start

```python
gimp_undo_group_start(image_id: int)
```

Open an undo group so following edits collapse into one undo step.

## gimp_vector_layer_new

```python
gimp_vector_layer_new(image_id: int, path_id: int, name: Optional[str] = None, position: int = 0)
```

Create a vector layer from a path (fill/stroke settings are per layer).
