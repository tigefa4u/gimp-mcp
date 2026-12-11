#!/usr/bin/env python3
"""GIMP MCP Server Plugin (GIMP 3.x compatible)
Runs inside GIMP as a native GIMP 3 plug-in and provides a TCP socket server
for the external Model Context Protocol (MCP) bridge.
"""

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, Gegl, GLib, Gio, GObject

import os
import sys
import base64
import json
import socket
import threading
import queue
import io
import math
import shutil
import subprocess
import tempfile
import time
import traceback
import logging

PLUGIN_VERSION = "0.6.0"

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger("GimpMCPServerPlugin")


class MCPServer:
    """Socket server running inside GIMP to handle external MCP commands."""

    def __init__(self, host="127.0.0.1", port=9876, log_cb=None):
        self.host = host
        self.port = port
        self.log_cb = log_cb
        self.sock = None
        self.is_running = False
        self.server_thread = None
        # image id -> display ids this plug-in created for it. GIMP can only
        # close an image through the PDB once every display of it is gone, and
        # only displays created by a plug-in may be deleted.
        self._displays = {}

    def log(self, msg):
        logger.info(msg)
        if self.log_cb:
            try:
                GLib.idle_add(self.log_cb, str(msg))
            except Exception:
                pass

    def start(self):
        """Starts socket listener in background thread."""
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.sock.bind((self.host, self.port))
            self.sock.listen(5)
            self.sock.settimeout(1.0)
            self.is_running = True
            self.log(f"GIMP MCP Server listening on {self.host}:{self.port}")

            self.server_thread = threading.Thread(target=self._accept_loop, daemon=True)
            self.server_thread.start()
            return True
        except Exception as e:
            self.log(f"Failed to start socket server: {e}")
            self.stop()
            return False

    def stop(self):
        """Stops the socket server."""
        self.is_running = False
        if self.sock:
            try:
                self.sock.close()
            except Exception:
                pass
            self.sock = None
        self.log("GIMP MCP Server stopped")

    def _accept_loop(self):
        while self.is_running:
            try:
                client_sock, addr = self.sock.accept()
            except socket.timeout:
                continue
            except Exception as e:
                if self.is_running:
                    self.log(f"Accept error: {e}")
                break

            self.log(f"Client connected from {addr}")
            t = threading.Thread(target=self._handle_client, args=(client_sock,), daemon=True)
            t.start()

    def _handle_client(self, client_sock):
        try:
            # Wrap socket in line reader for newline-delimited JSON
            f_in = client_sock.makefile('r', encoding='utf-8')
            while self.is_running:
                line = f_in.readline()
                if not line:
                    break
                line = line.strip()
                if not line:
                    continue

                try:
                    req = json.loads(line)
                except Exception as e:
                    err_resp = {"status": "error", "message": f"Invalid JSON request: {e}"}
                    client_sock.sendall((json.dumps(err_resp) + "\n").encode('utf-8'))
                    continue

                resp = self._dispatch_to_main_thread(req)
                try:
                    resp_bytes = (json.dumps(resp) + "\n").encode('utf-8')
                except (TypeError, ValueError) as e:
                    # A handler returning an unserializable value must not cost
                    # the client its connection.
                    self.log(f"Response is not JSON-serializable: {e}")
                    resp_bytes = (json.dumps({
                        "status": "error",
                        "message": f"Response is not JSON-serializable: {e}",
                    }) + "\n").encode('utf-8')
                client_sock.sendall(resp_bytes)
        except Exception as e:
            self.log(f"Client handler exception: {e}")
        finally:
            try:
                client_sock.close()
            except Exception:
                pass
            self.log("Client disconnected")

    def _dispatch_to_main_thread(self, request):
        """Thread-safely dispatch command execution to GIMP's GLib main loop."""
        res_queue = queue.Queue()

        def _worker():
            try:
                result = self._process_command(request)
                res_queue.put(result)
            except Exception as e:
                res_queue.put({
                    "status": "error",
                    "code": "INTERNAL_ERROR",
                    "error_type": type(e).__name__,
                    "message": str(e),
                    "traceback": traceback.format_exc(),
                })
            return False  # GLib.idle_add callback returns False so it doesn't repeat

        GLib.idle_add(_worker)
        try:
            return res_queue.get(timeout=60.0)
        except queue.Empty:
            return {"status": "error", "code": "TIMEOUT",
                    "message": "Command timed out waiting for GIMP main loop"}

    def _process_command(self, request):
        # Support both 'command' and 'type' keys
        cmd = request.get("command") or request.get("type")
        params = request.get("params", {})
        if not cmd:
            return {"status": "error", "code": "INVALID_REQUEST", "message": "No command specified"}

        self.log(f"Handling command: {cmd}")

        handlers = {
            "ping": self._cmd_ping,
            "status": self._cmd_ping,
            "image_list": self._cmd_image_list,
            "image_get": self._cmd_image_get,
            "image_file_set": self._cmd_set_image_file,
            "image_component": self._cmd_set_component,
            "image_frozen": self._cmd_set_frozen,
            "levels_stretch": self._cmd_levels_stretch,
            "extract_component": self._cmd_extract_component,
            "shadow_buffer": self._cmd_shadow_buffer,
            "image_new": self._cmd_image_new,
            "layer_list": self._cmd_layer_list,
            "layer_new": self._cmd_layer_new,
            "layer_remove": self._cmd_layer_remove,
            "layer_set_visible": self._cmd_layer_set_visible,
            "layer_set_opacity": self._cmd_layer_set_opacity,
            "layer_scale": self._cmd_scale_layer,
            "layer_resize": self._cmd_resize_layer,
            "layer_resize_to_image": self._cmd_resize_layer_to_image,
            "layer_flip": self._cmd_flip_layer,
            "layer_rotate": self._cmd_rotate_layer,
            "layer_offset": self._cmd_offset_layer,
            "layer_duplicate": self._cmd_duplicate_layer,
            "layer_set_name": self._cmd_set_layer_name,
            "layer_add_mask": self._cmd_add_layer_mask,
            "layer_remove_mask": self._cmd_remove_layer_mask,
            "layer_mask_show": self._cmd_set_mask_visibility,
            "layer_mask_edit": self._cmd_set_mask_editing,
            "layer_raise": self._cmd_raise_layer,
            "layer_lower": self._cmd_lower_layer,
            "layer_reorder": self._cmd_reorder_layer,
            "layer_add_alpha": self._cmd_add_alpha,
            "layer_remove_alpha": self._cmd_remove_alpha,
            "layer_set_locks": self._cmd_layer_set_locks,
            "group_create": self._cmd_group_create,
            "group_insert_layer": self._cmd_group_insert_layer,
            "group_set_expanded": self._cmd_group_set_expanded,
            "group_merge": self._cmd_group_merge,
            "copy": self._cmd_edit_copy,
            "cut": self._cmd_edit_cut,
            "cut_to_buffer": self._cmd_cut_to_buffer,
            "selection_value": self._cmd_selection_value,
            "paste": self._cmd_edit_paste,
            "paste_as_new_image": self._cmd_edit_paste_as_new_image,
            "buffer_copy": self._cmd_buffer_copy,
            "buffer_paste": self._cmd_buffer_paste,
            "buffer_list": self._cmd_buffer_list,
            "buffer_rename": self._cmd_buffer_rename,
            "buffer_delete": self._cmd_buffer_delete,
            "parasite_set": self._cmd_parasite_set,
            "parasite_get": self._cmd_parasite_get,
            "parasite_list": self._cmd_parasite_list,
            "parasite_delete": self._cmd_parasite_delete,
            "color_profile_get": self._cmd_color_profile_get,
            "color_profile_set": self._cmd_color_profile_set,
            "color_profile_convert": self._cmd_color_profile_convert,
            "color_profile_export": self._cmd_color_profile_export,
            "simulation_get": self._cmd_simulation_get,
            "simulation_set": self._cmd_simulation_set,
            "export_selection": self._cmd_export_selection,
            "format_info": self._cmd_format_info,
            "link_layer_new": self._cmd_link_layer_new,
            "link_layer_get": self._cmd_link_layer_get,
            "link_layer_set_file": self._cmd_link_layer_set_file,
            "floating_sel_get": self._cmd_floating_sel_get,
            "floating_sel_anchor": self._cmd_floating_sel_anchor,
            "floating_sel_remove": self._cmd_floating_sel_remove,
            "levels": self._cmd_levels,
            "curves": self._cmd_curves,
            "hue_saturation": self._cmd_hue_saturation,
            "color_balance": self._cmd_color_balance,
            "equalize": self._cmd_equalize,
            "shadows_highlights": self._cmd_shadows_highlights,
            "get_pixel": self._cmd_get_pixel,
            "set_pixel": self._cmd_set_pixel,
            "histogram": self._cmd_histogram,
            "stroke_item": self._cmd_stroke_item,
            "bucket_fill": self._cmd_bucket_fill,
            "gradient_fill": self._cmd_gradient_fill,
            "vector_layer_new": self._cmd_vector_layer_new,
            "vector_layer_get": self._cmd_vector_layer_get,
            "vector_layer_set_fill": self._cmd_vector_layer_set_fill,
            "vector_layer_set_stroke": self._cmd_vector_layer_set_stroke,
            "vector_layer_refresh": self._cmd_vector_layer_refresh,
            "paint": self._cmd_paint,
            "progress": self._cmd_progress,
            "message": self._cmd_message,
            "message_handler": self._cmd_message_handler,
            "display_present": self._cmd_display_present,
            "help_topics": self._cmd_list_help_topics,
            "palette_create": self._cmd_palette_create,
            "palette_rename": self._cmd_palette_rename,
            "palette_delete": self._cmd_palette_delete,
            "palette_columns": self._cmd_set_palette_columns,
            "palette_export": self._cmd_export_palette,
            "resource_rename": self._cmd_resource_rename,
            "resource_delete": self._cmd_resource_delete,
            "resource_refresh": self._cmd_resource_refresh,
            "item_info": self._cmd_item_info,
            "copy_visible": self._cmd_copy_visible,
            "copy_visible_to_buffer": self._cmd_copy_visible_to_buffer,
            "pick_layer": self._cmd_pick_layer,
            "color_out_of_gamut": self._cmd_color_out_of_gamut,
            "rasterize_text_layer": self._cmd_rasterize_text_layer,
            "layer_from_visible": self._cmd_layer_from_visible,
            "layer_from_drawable": self._cmd_layer_from_drawable,
            "layer_thumbnail": self._cmd_layer_thumbnail,
            "layer_bounds": self._cmd_layer_bounds,
            "selection_translate": self._cmd_selection_translate,
            "align_layer": self._cmd_align_layer,
            "paint_method": self._cmd_paint_method,
            "line_dash": self._cmd_line_dash,
            "transform_options": self._cmd_transform_options,
            "dynamics": self._cmd_dynamics,
            "transform_shear": self._cmd_transform_shear,
            "transform_matrix": self._cmd_transform_matrix,
            "transform_2d": self._cmd_transform_2d,
            "transform_perspective": self._cmd_transform_perspective,
            "set_tattoo": self._cmd_set_tattoo,
            "selection_sharpen": self._cmd_selection_sharpen,
            "selection_flood": self._cmd_selection_flood,
            "set_dither_matrix": self._cmd_set_dither_matrix,
            "text_set_advanced": self._cmd_text_set_advanced,
            "channel_info": self._cmd_channel_info,
            "set_channel_color_tag": self._cmd_set_channel_color_tag,
            "set_layer_color_tag": self._cmd_set_layer_color_tag,
            "set_layer_mode": self._cmd_set_layer_mode,
            "pick_color": self._cmd_pick_color,
            "context_save": self._cmd_context_save,
            "context_restore": self._cmd_context_restore,
            "selected_items_get": self._cmd_selected_items_get,
            "selected_items_set": self._cmd_selected_items_set,
            "metadata_get": self._cmd_metadata_get,
            "metadata_save": self._cmd_metadata_save,
            "metadata_load": self._cmd_metadata_load,
            "metadata_set_tag": self._cmd_metadata_set_tag,
            "metadata_clear_tag": self._cmd_metadata_clear_tag,
            "move_guide": self._cmd_move_guide,
            "get_layer_mask": self._cmd_get_layer_mask,
            "text_layer_new": self._cmd_text_layer_new,
            "text_set": self._cmd_text_set,
            "text_set_font": self._cmd_text_set_font,
            "text_set_color": self._cmd_text_set_color,
            "text_set_justification": self._cmd_text_set_justification,
            "text_info": self._cmd_text_info,
            "text_set_layout": self._cmd_text_set_layout,
            "text_set_markup": self._cmd_text_set_markup,
            "text_set_outline": self._cmd_text_set_outline,
            "list_fonts": self._cmd_list_fonts,
            "get_colors": self._cmd_get_colors,
            "set_colors": self._cmd_set_colors,
            "swap_colors": self._cmd_swap_colors,
            "reset_colors": self._cmd_reset_colors,
            "invert": self._cmd_invert,
            "desaturate": self._cmd_desaturate,
            "brightness_contrast": self._cmd_brightness_contrast,
            "colorize": self._cmd_colorize,
            "posterize": self._cmd_posterize,
            "threshold": self._cmd_threshold,
            "list_channels": self._cmd_list_channels,
            "create_channel": self._cmd_create_channel,
            "duplicate_channel": self._cmd_duplicate_channel,
            "remove_channel": self._cmd_remove_channel,
            "set_channel_properties": self._cmd_set_channel_properties,
            "save_selection_to_channel": self._cmd_save_selection_to_channel,
            "channel_to_selection": self._cmd_channel_to_selection,
            "new_channel_from_component": self._cmd_new_channel_from_component,
            "combine_masks": self._cmd_combine_masks,
            "path_create": self._cmd_create_path,
            "list_paths": self._cmd_list_paths,
            "path_delete": self._cmd_delete_path,
            "path_add_stroke": self._cmd_path_add_stroke,
            "path_add_ellipse": self._cmd_path_add_ellipse,
            "path_extend_stroke": self._cmd_path_extend_stroke,
            "path_info": self._cmd_path_info,
            "path_to_selection": self._cmd_path_to_selection,
            "path_stroke_layer": self._cmd_path_stroke_layer,
            "path_translate_stroke": self._cmd_path_translate_stroke,
            "path_scale_stroke": self._cmd_path_scale_stroke,
            "path_rotate_stroke": self._cmd_path_rotate_stroke,
            "path_flip_stroke": self._cmd_path_flip_stroke,
            "path_reverse_stroke": self._cmd_path_reverse_stroke,
            "path_from_text_layer": self._cmd_path_from_text_layer,
            "path_export": self._cmd_path_export,
            "path_import": self._cmd_path_import,
            "path_copy": self._cmd_copy_path,
            "path_remove_stroke": self._cmd_remove_path_stroke,
            "path_close_stroke": self._cmd_close_path_stroke,
            "path_stroke_measure": self._cmd_path_stroke_measure,
            "buffer_get": self._cmd_get_buffer,
            "image_palette": self._cmd_image_palette,
            "image_policy": self._cmd_apply_image_policy,
            "image_clean": self._cmd_clean_image,
            "image_tattoo": self._cmd_image_tattoo_state,
            "guide_add": self._cmd_guide_add,
            "guide_list": self._cmd_guide_list,
            "guide_delete": self._cmd_guide_delete,
            "guide_find": self._cmd_guide_find,
            "grid_get": self._cmd_grid_get,
            "grid_set": self._cmd_grid_set,
            "sample_add": self._cmd_sample_add,
            "sample_list": self._cmd_sample_list,
            "sample_get": self._cmd_sample_get,
            "sample_delete": self._cmd_sample_delete,
            "context_get": self._cmd_context_get,
            "context_reset": self._cmd_context_reset,
            "context_options": self._cmd_set_context_options,
            "context_stack": self._cmd_context_stack,
            "set_resource": self._cmd_set_resource,
            "gradient_segments": self._cmd_gradient_segments,
            "set_gradient_segment": self._cmd_set_gradient_segment,
            "gradient_segment_op": self._cmd_gradient_segment_op,
            "gradient_samples": self._cmd_gradient_samples,
            "brush_get": self._cmd_get_brush,
            "brush_set": self._cmd_set_brush,
            "brush_new": self._cmd_create_brush,
            "list_resources": self._cmd_list_resources,
            "palette_get": self._cmd_get_palette,
            "palette_entry_add": self._cmd_add_palette_entry,
            "palette_entry_set": self._cmd_set_palette_entry,
            "palette_entry_delete": self._cmd_delete_palette_entry,
            "set_sample_options": self._cmd_set_sample_options,
            "set_interpolation": self._cmd_set_interpolation,
            "set_line_options": self._cmd_set_line_options,
            "set_brush_options": self._cmd_set_brush_options,
            "image_resolution_get": self._cmd_get_image_resolution,
            "image_resolution_set": self._cmd_set_image_resolution,
            "image_resize_to_layers": self._cmd_resize_image_to_layers,
            "image_convert_mode": self._cmd_convert_image_mode,
            "image_set_precision": self._cmd_set_image_precision,
            "image_thumbnail": self._cmd_get_image_thumbnail,
            "undo_group_start": self._cmd_undo_group_start,
            "undo_group_end": self._cmd_undo_group_end,
            "undo_enable": self._cmd_set_undo_enabled,
            "undo_frozen": self._cmd_set_undo_frozen,
            "selected_layers_get": self._cmd_get_selected_layers,
            "selected_layers_set": self._cmd_set_selected_layers,
            "list_load_formats": self._cmd_list_load_formats,
            "load_layer": self._cmd_load_layer,
            "load_layers": self._cmd_load_layers,
            "save_xcf": self._cmd_save_xcf,
            "image_file_get": self._cmd_get_image_file,
            "image_metadata_get": self._cmd_get_image_metadata,
            "image_comment_set": self._cmd_set_image_comment,
            "list_filters": self._cmd_list_filters,
            "list_filter_operations": self._cmd_list_filter_operations,
            "filter_options": self._cmd_get_filter_options,
            "filter_add": self._cmd_add_filter,
            "filter_remove": self._cmd_remove_filter,
            "filter_set_visible": self._cmd_set_filter_visibility,
            "filter_set_properties": self._cmd_set_filter_properties,
            "filter_merge": self._cmd_merge_filters,
            "select_polygon": self._cmd_select_polygon,
            "select_freehand": self._cmd_select_freehand,
            "select_foreground": self._cmd_select_foreground,
            "select_rectangle": self._cmd_select_rectangle,
            "select_ellipse": self._cmd_select_ellipse,
            "select_round_rectangle": self._cmd_select_round_rectangle,
            "select_all": self._cmd_select_all,
            "select_by_color": self._cmd_select_by_color,
            "select_contiguous": self._cmd_select_contiguous,
            "selection_modify": self._cmd_selection_modify,
            "select_none": self._cmd_select_none,
            "invert_selection": self._cmd_invert_selection,
            "clear_selection": self._cmd_clear_selection,
            "fill": self._cmd_fill,
            "fill_polygon": self._cmd_fill_polygon,
            "stroke_selection": self._cmd_stroke_selection,
            "crop_to_selection": self._cmd_crop_to_selection,
            "autocrop": self._cmd_autocrop,
            "resize_canvas": self._cmd_resize_canvas,
            "scale_image": self._cmd_scale_image,
            "flatten_image": self._cmd_flatten_image,
            "merge_visible_layers": self._cmd_merge_visible_layers,
            "merge_down": self._cmd_merge_down,
            "duplicate_image": self._cmd_duplicate_image,
            "close_image": self._cmd_close_image,
            "file_load": self._cmd_file_load,
            "open_raw": self._cmd_open_raw,
            "file_save": self._cmd_file_save,
            "export_image": self._cmd_export_image,
            "list_export_formats": self._cmd_list_export_formats,
            "get_export_options": self._cmd_get_export_options,
            "apply_filter": self._cmd_apply_filter,
            "pdb_call": self._cmd_pdb_call,
            "pdb_list": self._cmd_pdb_list,
            "pdb_info": self._cmd_pdb_info,
            "run_python": self._cmd_run_python,
            "displays_flush": self._cmd_displays_flush,
            "call_method": self._cmd_call_method,
            "call_api": self._cmd_call_api,
        }

        handler = handlers.get(cmd)
        if not handler:
            return {"status": "error", "code": "UNKNOWN_COMMAND",
                    "message": f"Unknown command: {cmd}"}

        try:
            result = handler(params)
        except Exception as e:
            return {
                "status": "error",
                "code": "INTERNAL_ERROR",
                "error_type": type(e).__name__,
                "message": f"{type(e).__name__}: {e}",
                "traceback": traceback.format_exc(),
            }
        if isinstance(result, dict) and result.get("status") == "error" and "code" not in result:
            result["code"] = "TOOL_ERROR"
        return result

    # ------------------ Command Handlers ------------------

    def _display_image(self, img):
        """Show a new or loaded image in GIMP's UI when one is available.
        Returns the created display id (or None in headless sessions)."""
        try:
            if Gimp.default_display() is not None:
                display = Gimp.Display.new(img)
                if display is not None:
                    self._displays.setdefault(img.get_id(), []).append(display.get_id())
                    return display.get_id()
        except Exception as e:
            self.log(f"Could not display image {img.get_id()}: {e}")
        return None

    def _cmd_ping(self, params):
        return {
            "status": "success",
            "result": {
                "gimp_version": Gimp.version(),
                "plugin_version": PLUGIN_VERSION,
                "server_running": self.is_running,
                "images_open": len(Gimp.get_images())
            }
        }

    def _cmd_image_list(self, params):
        images = Gimp.get_images()
        out = []
        for img in images:
            out.append({
                "id": img.get_id(),
                "name": img.get_name(),
                "width": img.get_width(),
                "height": img.get_height(),
                "base_type": int(img.get_base_type()),
                "precision": int(img.get_precision()),
            })
        return {"status": "success", "result": out, "count": len(out)}

    def _cmd_image_get(self, params):
        image_id = params.get("image_id")
        if image_id is not None:
            img = self._get_open_image(int(image_id))
        else:
            images = Gimp.get_images()
            img = images[0] if images else None

        if not img:
            return {"status": "error", "message": "Image not found"}

        f = img.get_file()
        file_path = f.get_path() if f else None
        layers = [self._layer_info(layer) for layer in img.get_layers()]
        channels = [self._channel_info(channel) for channel in img.get_channels()]
        paths = [self._path_info(path) for path in img.get_paths()]

        def path_of(file_obj):
            return file_obj.get_path() if file_obj else None

        components = {}
        for name in ("RED", "GREEN", "BLUE", "GRAY", "INDEXED", "ALPHA"):
            channel_type = getattr(Gimp.ChannelType, name)
            try:
                components[name] = {
                    "active": bool(img.get_component_active(channel_type)),
                    "visible": bool(img.get_component_visible(channel_type)),
                }
            except Exception:
                pass

        return {
            "status": "success",
            "result": {
                "id": img.get_id(),
                "name": img.get_name(),
                "width": img.get_width(),
                "height": img.get_height(),
                "file_path": file_path,
                "xcf_file": path_of(img.get_xcf_file()),
                "imported_file": path_of(img.get_imported_file()),
                "exported_file": path_of(img.get_exported_file()),
                "dirty": bool(img.is_dirty()),
                "base_type": int(img.get_base_type()),
                "base_type_name": self._enum_name(img.get_base_type()),
                "precision": int(img.get_precision()),
                "precision_name": self._enum_name(img.get_precision()),
                "unit": img.get_unit().get_name(),
                "resolution": self._image_resolution(img),
                "palette": img.get_palette().get_name() if img.get_palette() else None,
                "tattoo_state": int(img.get_tattoo_state()),
                "components": components,
                "layers": layers,
                "channels": channels,
                "paths": paths,
                "default_new_layer_mode": self._enum_name(img.get_default_new_layer_mode()),
            }
        }

    def _cmd_set_image_file(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        path = params.get("path")
        if not isinstance(path, str) or not path:
            return {"status": "error", "message": "Missing 'path'"}
        ok = img.set_file(Gio.File.new_for_path(os.path.abspath(path)))
        if not ok:
            return {"status": "error", "message": f"Could not set the image file to {path!r}"}
        current = img.get_file()
        return {"status": "success",
                "result": {"file_path": current.get_path() if current else None,
                           "dirty": bool(img.is_dirty())}}

    def _cmd_set_component(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        name = params.get("component")
        if not isinstance(name, str) or not name:
            return {"status": "error", "message": "Missing 'component'"}
        try:
            channel_type = self._context_enum(name, Gimp.ChannelType, "component")
        except ValueError as e:
            return {"status": "error", "message": str(e)}
        active = params.get("active")
        visible = params.get("visible")
        if active is None and visible is None:
            return {"status": "error", "message": "Provide 'active' and/or 'visible'"}
        if active is not None:
            img.set_component_active(channel_type, bool(active))
        if visible is not None:
            img.set_component_visible(channel_type, bool(visible))
        Gimp.displays_flush()
        return {"status": "success",
                "result": {"component": str(name).upper(),
                           "active": bool(img.get_component_active(channel_type)),
                           "visible": bool(img.get_component_visible(channel_type))}}

    def _cmd_set_frozen(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        target = str(params.get("target", "") or "").lower()
        actions = {"layers": ("freeze_layers", "thaw_layers"),
                   "paths": ("freeze_paths", "thaw_paths"),
                   "channels": ("freeze_channels", "thaw_channels")}
        if target not in actions:
            return {"status": "error",
                    "message": f"Unknown freeze target {target!r} (use {', '.join(actions)})"}
        if "frozen" not in params:
            return {"status": "error", "message": "Missing 'frozen'"}
        frozen = bool(params["frozen"])
        ok = getattr(img, actions[target][0 if frozen else 1])()
        return {"status": "success", "result": {"target": target, "frozen": frozen,
                                                "changed": bool(ok)}}

    def _cmd_image_new(self, params):
        width = int(params.get("width", 800))
        height = int(params.get("height", 600))
        base_type = int(params.get("type", Gimp.ImageBaseType.RGB))
        fill_type = params.get("fill_type", "WHITE")

        img = Gimp.Image.new(width, height, base_type)
        img_type = Gimp.ImageType.RGBA_IMAGE if base_type == Gimp.ImageBaseType.RGB else Gimp.ImageType.GRAYA_IMAGE
        layer = Gimp.Layer.new(img, "Background", width, height, img_type, 100.0, Gimp.LayerMode.NORMAL)
        img.insert_layer(layer, None, 0)

        fill_enum_map = {
            "FOREGROUND": Gimp.FillType.FOREGROUND,
            "BACKGROUND": Gimp.FillType.BACKGROUND,
            "WHITE": Gimp.FillType.WHITE,
            "TRANSPARENT": Gimp.FillType.TRANSPARENT,
        }
        f_enum = fill_enum_map.get(str(fill_type).upper(), Gimp.FillType.WHITE)
        layer.edit_fill(f_enum)

        self._display_image(img)
        Gimp.displays_flush()
        display_id = self._displays.get(img.get_id(), [None])[-1]
        return {
            "status": "success",
            "result": {
                "image_id": img.get_id(),
                "layer_id": layer.get_id(),
                "width": width,
                "height": height,
                "display_id": display_id,
            }
        }

    def _cmd_layer_list(self, params):
        image_id = params.get("image_id")
        if image_id is None:
            return {"status": "error", "message": "Missing 'image_id'"}
        img = self._get_open_image(int(image_id))
        if not img:
            return {"status": "error", "message": f"Image {image_id} not found"}

        layers = [self._layer_info(layer) for layer in img.get_layers()]
        return {"status": "success", "result": layers}

    def _is_group(self, layer):
        return isinstance(layer, Gimp.GroupLayer)

    def _layer_info(self, layer):
        mask = layer.get_mask()
        info = {
            "id": layer.get_id(),
            "name": layer.get_name(),
            "width": layer.get_width(),
            "height": layer.get_height(),
            "opacity": layer.get_opacity(),
            "visible": layer.get_visible(),
            "has_alpha": layer.has_alpha(),
            "has_mask": mask is not None,
            "show_mask": layer.get_show_mask(),
            "edit_mask": layer.get_edit_mask(),
        }
        try:
            info["color_tag"] = self._enum_name(layer.get_color_tag())
        except Exception:
            pass
        for key, getter in (("mode", "get_mode"), ("composite_mode", "get_composite_mode"),
                            ("composite_space", "get_composite_space"),
                            ("blend_space", "get_blend_space")):
            method = getattr(layer, getter, None)
            if method is not None:
                try:
                    info[key] = self._enum_name(method())
                except Exception:
                    pass
        parent = layer.get_parent() if hasattr(layer, "get_parent") else None
        info["parent_id"] = parent.get_id() if parent is not None else None
        if self._is_group(layer):
            info["is_group"] = True
            info["expanded"] = bool(layer.get_expanded())
            info["children"] = [
                {"id": child.get_id(), "name": child.get_name(), "is_group": self._is_group(child)}
                for child in layer.get_children()
            ]
        else:
            info["is_group"] = False
        for lock in ("alpha", "content", "position", "visibility"):
            getter = getattr(layer, f"get_lock_{lock}", None)
            if getter is not None:
                try:
                    info[f"lock_{lock}"] = bool(getter())
                except Exception:
                    pass
        info["is_text"] = hasattr(layer, "get_text")
        if info["is_text"]:
            info["text"] = layer.get_text()
        return info

    def _cmd_layer_new(self, params):
        image_id = params.get("image_id")
        if image_id is None:
            return {"status": "error", "message": "Missing 'image_id'"}
        img = self._get_open_image(int(image_id))
        if not img:
            return {"status": "error", "message": f"Image {image_id} not found"}

        name = params.get("name", "New Layer")
        width = int(params.get("width", img.get_width()))
        height = int(params.get("height", img.get_height()))
        layer_type = int(params.get("type", Gimp.ImageType.RGBA_IMAGE))
        opacity = float(params.get("opacity", 100.0))
        mode = int(params.get("mode", Gimp.LayerMode.NORMAL))
        position = int(params.get("position", 0))

        layer = Gimp.Layer.new(img, name, width, height, layer_type, opacity, mode)
        img.insert_layer(layer, None, position)
        Gimp.displays_flush()

        return {
            "status": "success",
            "result": {
                "layer_id": layer.get_id(),
                "name": layer.get_name(),
                "width": layer.get_width(),
                "height": layer.get_height()
            }
        }

    def _cmd_layer_remove(self, params):
        image_id = params.get("image_id")
        layer_id = params.get("layer_id")
        if image_id is None or layer_id is None:
            return {"status": "error", "message": "Missing image_id or layer_id"}
        img = Gimp.Image.get_by_id(int(image_id))
        layer = Gimp.Item.get_by_id(int(layer_id))
        if not img or not layer:
            return {"status": "error", "message": "Image or layer not found"}

        layer_img = layer.get_image()
        if not layer_img or layer_img.get_id() != img.get_id():
            return {
                "status": "error",
                "message": f"Layer {layer_id} does not belong to image {image_id}",
            }

        img.remove_layer(layer)
        Gimp.displays_flush()
        return {"status": "success"}

    def _cmd_layer_set_visible(self, params):
        layer_id = params.get("layer_id")
        visible = bool(params.get("visible", True))
        layer = Gimp.Item.get_by_id(int(layer_id))
        if not layer:
            return {"status": "error", "message": "Layer not found"}
        layer.set_visible(visible)
        Gimp.displays_flush()
        return {"status": "success"}

    def _cmd_layer_set_opacity(self, params):
        layer_id = params.get("layer_id")
        opacity = float(params.get("opacity", 100.0))
        layer = Gimp.Item.get_by_id(int(layer_id))
        if not layer or not hasattr(layer, "set_opacity"):
            return {"status": "error", "message": "Layer not found"}
        layer.set_opacity(opacity)
        Gimp.displays_flush()
        return {"status": "success"}

    def _cmd_scale_layer(self, params):
        layer_id = params.get("layer_id")
        if layer_id is None:
            return {"status": "error", "message": "Missing 'layer_id'"}
        layer = Gimp.Item.get_by_id(int(layer_id))
        if not layer or not hasattr(layer, "scale"):
            return {"status": "error", "message": f"Layer {layer_id} not found"}
        try:
            width = int(params["width"])
            height = int(params["height"])
            local_origin = bool(params.get("local_origin", False))
        except KeyError as e:
            return {"status": "error", "message": f"Missing {e}"}
        except (TypeError, ValueError):
            return {"status": "error", "message": "width and height must be integers"}
        if width <= 0 or height <= 0:
            return {"status": "error", "message": "width and height must be positive"}

        ok = layer.scale(width, height, local_origin)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "scaled": bool(ok),
                "layer_id": layer.get_id(),
                "width": layer.get_width(),
                "height": layer.get_height(),
                "local_origin": local_origin,
            },
        }

    def _cmd_resize_layer(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        try:
            width = int(params["width"])
            height = int(params["height"])
            offset_x = int(params.get("offset_x", 0))
            offset_y = int(params.get("offset_y", 0))
        except KeyError as e:
            return {"status": "error", "message": f"Missing {e}"}
        except (TypeError, ValueError):
            return {"status": "error", "message": "width, height, offset_x, and offset_y must be integers"}
        if width <= 0 or height <= 0:
            return {"status": "error", "message": "width and height must be positive"}

        ok = layer.resize(width, height, offset_x, offset_y)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "resized": bool(ok),
                "layer_id": layer.get_id(),
                "width": layer.get_width(),
                "height": layer.get_height(),
                "offset_x": offset_x,
                "offset_y": offset_y,
            },
        }

    def _cmd_resize_layer_to_image(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        ok = layer.resize_to_image_size()
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "resized": bool(ok),
                "layer_id": layer.get_id(),
                "width": layer.get_width(),
                "height": layer.get_height(),
            },
        }

    def _cmd_flip_layer(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        direction = str(params.get("direction", "HORIZONTAL")).upper()
        try:
            orientation = getattr(Gimp.OrientationType, direction)
        except AttributeError:
            return {"status": "error", "message": f"Unknown direction: {direction} (use HORIZONTAL or VERTICAL)"}
        if not Gimp.Selection.is_empty(layer.get_image()):
            return {
                "status": "error",
                "message": "Clear the selection first: GIMP would flip it as a floating selection.",
            }

        try:
            flipped = layer.transform_flip_simple(orientation, True, 0.0)
        except Exception as e:
            return {"status": "error", "message": f"Flip failed: {e}"}
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "flipped": True,
                "direction": direction,
                "layer_id": layer.get_id(),
                "result_item_id": flipped.get_id() if flipped is not None else None,
            },
        }

    def _cmd_rotate_layer(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        try:
            degrees = int(params.get("degrees", 90))
        except (TypeError, ValueError):
            return {"status": "error", "message": "degrees must be 90, 180, or 270"}
        rotation = {90: "DEGREES90", 180: "DEGREES180", 270: "DEGREES270"}.get(abs(degrees))
        if not rotation:
            return {"status": "error", "message": "degrees must be 90, 180, or 270"}
        if not Gimp.Selection.is_empty(layer.get_image()):
            return {
                "status": "error",
                "message": "Clear the selection first: GIMP would rotate it as a floating selection.",
            }

        try:
            rotated = layer.transform_rotate_simple(getattr(Gimp.RotationType, rotation), True, 0.0, 0.0)
        except Exception as e:
            return {"status": "error", "message": f"Rotate failed: {e}"}
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "rotated": True,
                "degrees": degrees,
                "layer_id": layer.get_id(),
                "width": layer.get_width(),
                "height": layer.get_height(),
                "result_item_id": rotated.get_id() if rotated is not None else None,
            },
        }

    def _cmd_offset_layer(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        try:
            offset_x = int(params.get("offset_x", params.get("x", 0)))
            offset_y = int(params.get("offset_y", params.get("y", 0)))
        except (TypeError, ValueError):
            return {"status": "error", "message": "offset_x and offset_y must be integers"}
        wrap = str(params.get("wrap", "TRANSPARENT")).upper()
        try:
            offset_type = getattr(Gimp.OffsetType, wrap)
            fill_color = self._parse_color(params["color"]) if params.get("color") is not None else Gegl.Color.new("black")
        except AttributeError:
            return {"status": "error", "message": f"Unknown wrap mode: {wrap} (use TRANSPARENT, WRAP_AROUND, or COLOR)"}
        except ValueError as e:
            return {"status": "error", "message": str(e)}
        # Gimp.Drawable.offset(wrap_around, fill_type, color, offset_x, offset_y)
        wrap_around = wrap == "WRAP_AROUND"

        ok = layer.offset(wrap_around, offset_type, fill_color, offset_x, offset_y)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "offset": bool(ok),
                "layer_id": layer.get_id(),
                "offset_x": offset_x,
                "offset_y": offset_y,
                "wrap": wrap,
            },
        }

    def _cmd_duplicate_layer(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        img = layer.get_image()
        try:
            res = self._pdb_run("gimp-layer-copy", layer=layer)
            copy = res.index(1)
        except Exception as e:
            return {"status": "error", "message": f"Duplicate failed: {e}"}

        name = params.get("name")
        if name:
            copy.set_name(str(name))
        position = 0
        for index, candidate in enumerate(img.get_layers()):
            if candidate.get_id() == layer.get_id():
                position = index
                break
        img.insert_layer(copy, None, position)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "layer_id": copy.get_id(),
                "name": copy.get_name(),
                "width": copy.get_width(),
                "height": copy.get_height(),
                "position": position,
                "source_layer_id": layer.get_id(),
            },
        }

    def _cmd_set_layer_name(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        name = params.get("name")
        if not isinstance(name, str) or not name.strip():
            return {"status": "error", "message": "name must be a non-empty string"}
        layer.set_name(name)
        Gimp.displays_flush()
        return {"status": "success", "result": {"layer_id": layer.get_id(), "name": layer.get_name()}}

    def _cmd_add_layer_mask(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        if layer.get_mask() is not None:
            return {"status": "error", "message": f"Layer {layer.get_id()} already has a mask"}
        mask_name = str(params.get("mask_type", "WHITE")).upper()
        if mask_name == "CHANNEL":
            return {"status": "error", "message": "CHANNEL masks need a channel source and are not supported yet"}
        try:
            mask_type = getattr(Gimp.AddMaskType, mask_name)
        except AttributeError:
            return {
                "status": "error",
                "message": f"Unknown mask type: {mask_name} (use WHITE, BLACK, ALPHA, ALPHA_TRANSFER, SELECTION, or COPY)",
            }
        try:
            mask = layer.create_mask(mask_type)
            if not mask or not layer.add_mask(mask):
                return {"status": "error", "message": f"Could not add a {mask_name} mask to layer {layer.get_id()}"}
        except Exception as e:
            return {"status": "error", "message": f"Add mask failed: {e}"}
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "layer_id": layer.get_id(),
                "mask_id": mask.get_id(),
                "mask_type": mask_name,
                "width": mask.get_width(),
                "height": mask.get_height(),
            },
        }

    def _cmd_remove_layer_mask(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        mask = layer.get_mask()
        if mask is None:
            return {"status": "error", "message": f"Layer {layer.get_id()} has no mask"}
        mode_name = str(params.get("mode", "APPLY")).upper()
        try:
            mode = getattr(Gimp.MaskApplyMode, mode_name)
        except AttributeError:
            return {"status": "error", "message": f"Unknown mask mode: {mode_name} (use APPLY or DISCARD)"}
        ok = layer.remove_mask(mode)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "removed": bool(ok),
                "mode": mode_name,
                "layer_id": layer.get_id(),
                "mask_left": layer.get_mask() is not None,
            },
        }

    def _cmd_set_mask_visibility(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        if layer.get_mask() is None:
            return {"status": "error", "message": f"Layer {layer.get_id()} has no mask"}
        if "visible" not in params:
            return {"status": "error", "message": "Missing 'visible'"}
        layer.set_show_mask(bool(params["visible"]))
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {"layer_id": layer.get_id(), "show_mask": layer.get_show_mask()},
        }

    def _cmd_set_mask_editing(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        if layer.get_mask() is None:
            return {"status": "error", "message": f"Layer {layer.get_id()} has no mask"}
        if "editing" not in params:
            return {"status": "error", "message": "Missing 'editing'"}
        layer.set_edit_mask(bool(params["editing"]))
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {"layer_id": layer.get_id(), "edit_mask": layer.get_edit_mask()},
        }

    def _layer_position(self, img, layer):
        for index, candidate in enumerate(img.get_layers()):
            if candidate.get_id() == layer.get_id():
                return index
        return None

    def _layer_order(self, img):
        return [candidate.get_name() for candidate in img.get_layers()]

    def _cmd_raise_layer(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        img = layer.get_image()
        ok = img.raise_item_to_top(layer) if bool(params.get("to_end", False)) else img.raise_item(layer)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "raised": bool(ok),
                "to_end": bool(params.get("to_end", False)),
                "layer_id": layer.get_id(),
                "position": self._layer_position(img, layer),
                "order": self._layer_order(img),
            },
        }

    def _cmd_lower_layer(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        img = layer.get_image()
        ok = img.lower_item_to_bottom(layer) if bool(params.get("to_end", False)) else img.lower_item(layer)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "lowered": bool(ok),
                "to_end": bool(params.get("to_end", False)),
                "layer_id": layer.get_id(),
                "position": self._layer_position(img, layer),
                "order": self._layer_order(img),
            },
        }

    def _cmd_reorder_layer(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        try:
            position = int(params["position"])
        except KeyError:
            return {"status": "error", "message": "Missing 'position'"}
        except (TypeError, ValueError):
            return {"status": "error", "message": "position must be an integer"}
        img = layer.get_image()
        count = len(img.get_layers())
        if position < 0 or position >= count:
            return {"status": "error", "message": f"position must be between 0 and {count - 1}"}

        ok = img.reorder_item(layer, None, position)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "reordered": bool(ok),
                "layer_id": layer.get_id(),
                "position": self._layer_position(img, layer),
                "order": self._layer_order(img),
            },
        }

    def _cmd_add_alpha(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        if layer.has_alpha():
            return {"status": "success", "result": {"layer_id": layer.get_id(), "has_alpha": True, "changed": False}}
        ok = layer.add_alpha()
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "layer_id": layer.get_id(),
                "has_alpha": layer.has_alpha(),
                "changed": bool(ok),
            },
        }

    def _cmd_remove_alpha(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        if not layer.has_alpha():
            return {"status": "success", "result": {"layer_id": layer.get_id(), "has_alpha": False, "changed": False}}
        ok = layer.flatten()
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "layer_id": layer.get_id(),
                "has_alpha": layer.has_alpha(),
                "changed": bool(ok),
            },
        }

    # Text layers -------------------------------------------------------------

    _UNIT_FACTORIES = {
        "PIXEL": "pixel", "PIXELS": "pixel", "PX": "pixel",
        "INCH": "inch", "INCHES": "inch",
        "MM": "mm", "MILLIMETER": "mm", "MILLIMETERS": "mm",
        "POINT": "point", "POINTS": "point",
        "PERCENT": "percent",
    }

    def _unit(self, name):
        key = str(name or "PIXEL").upper()
        factory = self._UNIT_FACTORIES.get(key)
        if not factory or not hasattr(Gimp.Unit, factory):
            raise ValueError(f"Unknown unit {name!r}; use PIXEL, INCH, MM, POINT, or PERCENT")
        return getattr(Gimp.Unit, factory)()

    def _font(self, name):
        if not name:
            raise ValueError("Missing 'font'")
        font = Gimp.Font.get_by_name(str(name))
        if not font:
            raise ValueError(f"Font not found: {name!r} (see list_fonts)")
        return font

    def _text_layer(self, layer_id):
        layer, err = self._layer_by_id(layer_id)
        if err:
            return None, err
        if not hasattr(layer, "get_text"):
            return None, {"status": "error", "message": f"Layer {layer.get_id()} is not a text layer"}
        return layer, None

    def _enum_name(self, value):
        nick = getattr(value, "value_nick", None)
        if not nick:
            # Some GI enums (e.g. Gimp.MetadataColorspace) expose only .name.
            nick = getattr(value, "value_name", None) or getattr(value, "name", None)
        # Nicknames use hyphens ("rgb-red"); normalize to the member name
        # ("RGB_RED") so output matches what the tools accept as input.
        return nick.upper().replace("-", "_") if nick else str(value)

    def _cmd_text_layer_new(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        text = params.get("text")
        if not isinstance(text, str) or not text:
            return {"status": "error", "message": "Missing or empty 'text'"}
        try:
            size = float(params.get("size", 48.0))
            unit = self._unit(params.get("unit", "PIXEL"))
            font = self._font(params.get("font", "Sans-serif"))
        except (TypeError, ValueError) as e:
            return {"status": "error", "message": str(e)}
        if size <= 0:
            return {"status": "error", "message": "size must be positive"}

        color = None
        if params.get("color") is not None:
            try:
                color = self._parse_color(params["color"])
            except ValueError as e:
                return {"status": "error", "message": str(e)}
        try:
            offset_x = int(params.get("x", 0))
            offset_y = int(params.get("y", 0))
            position = int(params.get("position", 0))
        except (TypeError, ValueError):
            return {"status": "error", "message": "x, y, and position must be integers"}

        try:
            layer = Gimp.TextLayer.new(img, text, font, size, unit)
        except Exception as e:
            return {"status": "error", "message": f"Could not create the text layer: {e}"}
        if not layer:
            return {"status": "error", "message": "Could not create the text layer"}

        img.insert_layer(layer, None, max(0, position))
        # GIMP drops a text color that is set before the layer is attached, so
        # configure the layer after inserting it. Unset color = context foreground,
        # matching the interactive text tool.
        if color is None:
            color = Gimp.context_get_foreground()
        layer.set_color(color)
        if params.get("name"):
            layer.set_name(str(params["name"]))
        layer.set_offsets(offset_x, offset_y)
        Gimp.displays_flush()
        return {"status": "success", "result": self._text_info(layer, img)}

    def _text_info(self, layer, img):
        size, unit = layer.get_font_size()
        offsets = layer.get_offsets()
        color = layer.get_color()
        rgba = color.get_rgba() if color is not None else None
        return {
            "layer_id": layer.get_id(),
            "image_id": img.get_id(),
            "name": layer.get_name(),
            "text": layer.get_text(),
            "markup": layer.get_markup() if hasattr(layer, "get_markup") else None,
            "kerning": layer.get_kerning() if hasattr(layer, "get_kerning") else None,
            "base_direction": self._enum_name(layer.get_base_direction())
            if hasattr(layer, "get_base_direction") else None,
            "font": layer.get_font().get_name() if layer.get_font() else None,
            "font_size": size,
            "unit": unit.get_name() if unit is not None and hasattr(unit, "get_name") else None,
            "color": [rgba.red, rgba.green, rgba.blue, rgba.alpha] if rgba else None,
            "justification": self._enum_name(layer.get_justification()) if hasattr(layer, "get_justification") else None,
            "line_spacing": layer.get_line_spacing() if hasattr(layer, "get_line_spacing") else None,
            "letter_spacing": layer.get_letter_spacing() if hasattr(layer, "get_letter_spacing") else None,
            "indent": layer.get_indent() if hasattr(layer, "get_indent") else None,
            "language": layer.get_language() if hasattr(layer, "get_language") else None,
            "antialias": layer.get_antialias() if hasattr(layer, "get_antialias") else None,
            "outline": self._text_outline_info(layer) if hasattr(layer, "get_outline") else None,
            "hint_style": self._enum_name(layer.get_hint_style()) if hasattr(layer, "get_hint_style") else None,
            "outline_dash_offset": layer.get_outline_dash_offset() if hasattr(layer, "get_outline_dash_offset") else None,
            "outline_direction": self._enum_name(layer.get_outline_direction()) if hasattr(layer, "get_outline_direction") else None,
            "width": layer.get_width(),
            "height": layer.get_height(),
            "offset_x": offsets[1],
            "offset_y": offsets[2],
        }

    def _cmd_text_set(self, params):
        layer, err = self._text_layer(params.get("layer_id"))
        if err:
            return err
        text = params.get("text")
        if not isinstance(text, str):
            return {"status": "error", "message": "Missing 'text'"}
        layer.set_text(text)
        Gimp.displays_flush()
        return {"status": "success", "result": self._text_info(layer, layer.get_image())}

    def _cmd_text_set_markup(self, params):
        layer, err = self._text_layer(params.get("layer_id"))
        if err:
            return err
        markup = params.get("markup")
        if not isinstance(markup, str) or not markup:
            return {"status": "error", "message": "Missing or empty 'markup'"}
        try:
            ok = layer.set_markup(markup)
        except Exception as e:
            return {"status": "error", "message": f"Could not set markup: {e}"}
        if not ok:
            return {"status": "error", "message": "GIMP rejected the markup"}
        Gimp.displays_flush()
        return {"status": "success", "result": self._text_info(layer, layer.get_image())}

    def _cmd_text_set_font(self, params):
        layer, err = self._text_layer(params.get("layer_id"))
        if err:
            return err
        try:
            font = self._font(params.get("font"))
            size = params.get("size")
            if size is not None:
                size = float(size)
                if size <= 0:
                    raise ValueError("size must be positive")
                unit = self._unit(params.get("unit", "PIXEL"))
        except (TypeError, ValueError) as e:
            return {"status": "error", "message": str(e)}

        layer.set_font(font)
        if size is not None:
            layer.set_font_size(size, unit)
        Gimp.displays_flush()
        return {"status": "success", "result": self._text_info(layer, layer.get_image())}

    def _cmd_text_set_color(self, params):
        layer, err = self._text_layer(params.get("layer_id"))
        if err:
            return err
        try:
            color = self._parse_color(params.get("color"))
        except ValueError as e:
            return {"status": "error", "message": str(e)}
        layer.set_color(color)
        Gimp.displays_flush()
        return {"status": "success", "result": self._text_info(layer, layer.get_image())}

    def _cmd_text_set_justification(self, params):
        layer, err = self._text_layer(params.get("layer_id"))
        if err:
            return err
        name = str(params.get("justification", "LEFT")).upper()
        try:
            justification = getattr(Gimp.TextJustification, name)
        except AttributeError:
            return {"status": "error", "message": f"Unknown justification {name!r} (use LEFT, CENTER, RIGHT, or FILL)"}
        layer.set_justification(justification)
        Gimp.displays_flush()
        return {"status": "success", "result": self._text_info(layer, layer.get_image())}

    def _cmd_text_info(self, params):
        layer, err = self._text_layer(params.get("layer_id"))
        if err:
            return err
        return {"status": "success", "result": self._text_info(layer, layer.get_image())}

    def _cmd_list_fonts(self, params):
        pattern = params.get("filter") or params.get("pattern")
        fonts = Gimp.fonts_get_list(str(pattern) if pattern else None)
        names = sorted(font.get_name() if hasattr(font, "get_name") else str(font) for font in (fonts or []))
        return {
            "status": "success",
            "result": {"fonts": names[:500], "count": len(names), "filter": pattern},
        }

    # Colours -----------------------------------------------------------------

    def _context_colors(self):
        foreground = Gimp.context_get_foreground().get_rgba()
        background = Gimp.context_get_background().get_rgba()
        return {
            "foreground": [foreground.red, foreground.green, foreground.blue, foreground.alpha],
            "background": [background.red, background.green, background.blue, background.alpha],
        }

    def _cmd_get_colors(self, params):
        return {"status": "success", "result": self._context_colors()}

    def _cmd_set_colors(self, params):
        changed = {}
        try:
            if params.get("foreground") is not None:
                Gimp.context_set_foreground(self._parse_color(params["foreground"]))
                changed["foreground"] = True
            if params.get("background") is not None:
                Gimp.context_set_background(self._parse_color(params["background"]))
                changed["background"] = True
        except ValueError as e:
            return {"status": "error", "message": str(e)}
        if not changed:
            return {"status": "error", "message": "Provide 'foreground' and/or 'background'"}
        result = self._context_colors()
        result["changed"] = changed
        return {"status": "success", "result": result}

    def _cmd_swap_colors(self, params):
        Gimp.context_swap_colors()
        return {"status": "success", "result": self._context_colors()}

    def _cmd_reset_colors(self, params):
        Gimp.context_set_default_colors()
        return {"status": "success", "result": self._context_colors()}

    def _drawable_from(self, params):
        layer_id = params.get("layer_id")
        if layer_id is None:
            layer_id = params.get("drawable_id")
        return self._layer_by_id(layer_id)

    def _color_op(self, params, name, apply):
        drawable, err = self._drawable_from(params)
        if err:
            return err
        try:
            ok = apply(drawable)
        except Exception as e:
            return {"status": "error", "message": f"{name} failed: {e}"}
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {"applied": bool(ok), "operation": name, "layer_id": drawable.get_id()},
        }

    def _cmd_invert(self, params):
        linear = bool(params.get("linear", False))
        return self._color_op(params, "invert", lambda drawable: drawable.invert(linear))

    def _cmd_desaturate(self, params):
        mode_name = str(params.get("mode", "LUMINANCE")).upper()
        try:
            mode = getattr(Gimp.DesaturateMode, mode_name)
        except AttributeError:
            modes = ", ".join(n for n in dir(Gimp.DesaturateMode) if n.isupper())
            return {"status": "error", "message": f"Unknown desaturate mode {mode_name!r} (use {modes})"}
        return self._color_op(params, "desaturate", lambda drawable: drawable.desaturate(mode))

    def _cmd_brightness_contrast(self, params):
        try:
            brightness = float(params.get("brightness", 0.0))
            contrast = float(params.get("contrast", 0.0))
        except (TypeError, ValueError):
            return {"status": "error", "message": "brightness and contrast must be numbers"}
        if not (-1.0 <= brightness <= 1.0) or not (-1.0 <= contrast <= 1.0):
            return {"status": "error", "message": "brightness and contrast must be between -1.0 and 1.0"}
        return self._color_op(
            params, "brightness_contrast",
            lambda drawable: drawable.brightness_contrast(brightness, contrast),
        )

    def _cmd_colorize(self, params):
        try:
            hue = float(params.get("hue", 0.0))
            saturation = float(params.get("saturation", 0.0))
            lightness = float(params.get("lightness", 0.0))
        except (TypeError, ValueError):
            return {"status": "error", "message": "hue, saturation, and lightness must be numbers"}
        if not 0.0 <= hue <= 360.0:
            return {"status": "error", "message": "hue must be between 0 and 360"}
        if not (-100.0 <= saturation <= 100.0) or not (-100.0 <= lightness <= 100.0):
            return {"status": "error", "message": "saturation and lightness must be between -100 and 100"}
        return self._color_op(
            params, "colorize",
            lambda drawable: drawable.colorize_hsl(hue, saturation, lightness),
        )

    def _cmd_posterize(self, params):
        try:
            levels = int(params.get("levels", 4))
        except (TypeError, ValueError):
            return {"status": "error", "message": "levels must be an integer"}
        if not 2 <= levels <= 256:
            return {"status": "error", "message": "levels must be between 2 and 256"}
        return self._color_op(params, "posterize", lambda drawable: drawable.posterize(levels))

    def _cmd_threshold(self, params):
        channel_name = str(params.get("channel", "VALUE")).upper()
        try:
            channel = getattr(Gimp.HistogramChannel, channel_name)
        except AttributeError:
            channels = ", ".join(n for n in dir(Gimp.HistogramChannel) if n.isupper())
            return {"status": "error", "message": f"Unknown channel {channel_name!r} (use {channels})"}
        try:
            low = float(params.get("low", 0.5))
            high = float(params.get("high", 1.0))
        except (TypeError, ValueError):
            return {"status": "error", "message": "low and high must be numbers"}
        if not (0.0 <= low <= 1.0) or not (0.0 <= high <= 1.0):
            return {"status": "error", "message": "low and high must be between 0.0 and 1.0"}
        if low > high:
            return {"status": "error", "message": "low must not exceed high"}
        return self._color_op(
            params, "threshold",
            lambda drawable: drawable.threshold(channel, low, high),
        )

    # Channels ----------------------------------------------------------------

    def _channel_info(self, channel):
        color = channel.get_color()
        rgba = color.get_rgba() if color is not None else None
        return {
            "id": channel.get_id(),
            "name": channel.get_name(),
            "width": channel.get_width(),
            "height": channel.get_height(),
            "opacity": channel.get_opacity(),
            "visible": channel.get_visible(),
            "show_masked": channel.get_show_masked(),
            "color": [rgba.red, rgba.green, rgba.blue, rgba.alpha] if rgba else None,
            "color_tag": self._enum_name(channel.get_color_tag()),
            "tattoo": channel.get_tattoo(),
            "type": self._enum_name(channel.type()),
        }

    def _channel_of_image(self, img, channel_id):
        if channel_id is None:
            return None, {"status": "error", "message": "Missing 'channel_id'"}
        try:
            channel = Gimp.Item.get_by_id(int(channel_id))
        except (TypeError, ValueError):
            return None, {"status": "error", "message": f"Invalid channel_id: {channel_id!r}"}
        if not channel or not hasattr(channel, "get_show_masked"):
            return None, {"status": "error", "message": f"Channel {channel_id} not found"}
        image = channel.get_image()
        if not image or image.get_id() != img.get_id():
            return None, {"status": "error", "message": f"Channel {channel_id} does not belong to image {img.get_id()}"}
        return channel, None

    def _cmd_list_channels(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        channels = [self._channel_info(channel) for channel in img.get_channels()]
        return {"status": "success", "result": channels, "count": len(channels)}

    def _cmd_create_channel(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        name = str(params.get("name", "Channel"))
        try:
            width = int(params.get("width", img.get_width()))
            height = int(params.get("height", img.get_height()))
            opacity = float(params.get("opacity", 100.0))
            color = self._parse_color(params["color"]) if params.get("color") is not None else Gegl.Color.new("black")
        except (TypeError, ValueError) as e:
            return {"status": "error", "message": str(e)}
        if width <= 0 or height <= 0:
            return {"status": "error", "message": "width and height must be positive"}

        channel = Gimp.Channel.new(img, name, width, height, opacity, color)
        if not channel:
            return {"status": "error", "message": "Could not create the channel"}
        # New channels are detached until inserted, like layers.
        if not any(candidate.get_id() == channel.get_id() for candidate in img.get_channels()):
            img.insert_channel(channel, None, 0)
        Gimp.displays_flush()
        return {"status": "success", "result": self._channel_info(channel)}

    def _cmd_duplicate_channel(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        channel, err = self._channel_of_image(img, params.get("channel_id"))
        if err:
            return err
        copy = channel.copy()
        if not copy:
            return {"status": "error", "message": "Could not duplicate the channel"}
        if params.get("name"):
            copy.set_name(str(params["name"]))
        position = 0
        for index, candidate in enumerate(img.get_channels()):
            if candidate.get_id() == channel.get_id():
                position = index
                break
        img.insert_channel(copy, None, position)
        Gimp.displays_flush()
        return {"status": "success", "result": self._channel_info(copy)}

    def _cmd_remove_channel(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        channel, err = self._channel_of_image(img, params.get("channel_id"))
        if err:
            return err
        removed = img.remove_channel(channel)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {"removed": bool(removed), "channel_id": channel.get_id()},
        }

    def _cmd_set_channel_properties(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        channel, err = self._channel_of_image(img, params.get("channel_id"))
        if err:
            return err
        try:
            if params.get("name") is not None:
                channel.set_name(str(params["name"]))
            if params.get("opacity") is not None:
                opacity = float(params["opacity"])
                if not 0.0 <= opacity <= 100.0:
                    return {"status": "error", "message": "opacity must be between 0 and 100"}
                channel.set_opacity(opacity)
            if params.get("visible") is not None:
                channel.set_visible(bool(params["visible"]))
            if params.get("show_masked") is not None:
                channel.set_show_masked(bool(params["show_masked"]))
            if params.get("color") is not None:
                channel.set_color(self._parse_color(params["color"]))
        except (TypeError, ValueError) as e:
            return {"status": "error", "message": str(e)}
        Gimp.displays_flush()
        return {"status": "success", "result": self._channel_info(channel)}

    def _cmd_save_selection_to_channel(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        if Gimp.Selection.is_empty(img):
            return {"status": "error", "message": "Selection is empty; nothing to save"}
        channel = Gimp.Selection.save(img)
        if not channel:
            return {"status": "error", "message": "Could not save the selection to a channel"}
        if params.get("name"):
            channel.set_name(str(params["name"]))
        Gimp.displays_flush()
        return {"status": "success", "result": self._channel_info(channel)}

    def _cmd_channel_to_selection(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        channel, err = self._channel_of_image(img, params.get("channel_id"))
        if err:
            return err
        try:
            op = self._parse_op(params.get("operation", "REPLACE"))
        except (TypeError, ValueError, AttributeError) as e:
            return {"status": "error", "message": f"Unknown selection operation: {e}"}
        ok = img.select_item(op, channel)
        non_empty, x1, y1, x2, y2 = self._selection_bounds(img)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "selected": bool(ok),
                "channel_id": channel.get_id(),
                "non_empty": non_empty,
                "bounds": [x1, y1, x2, y2] if non_empty else None,
            },
        }

    def _cmd_new_channel_from_component(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        component_name = str(params.get("component", "RED")).upper()
        try:
            component = getattr(Gimp.ChannelType, component_name)
        except AttributeError:
            components = ", ".join(n for n in dir(Gimp.ChannelType) if n.isupper())
            return {"status": "error", "message": f"Unknown component {component_name!r} (use {components})"}
        channel = Gimp.Channel.new_from_component(img, component, str(params.get("name", "Component")))
        if not channel:
            return {"status": "error", "message": f"Could not build a channel from {component_name}"}
        if not any(candidate.get_id() == channel.get_id() for candidate in img.get_channels()):
            img.insert_channel(channel, None, 0)
        Gimp.displays_flush()
        result = self._channel_info(channel)
        result["component"] = component_name
        return {"status": "success", "result": result}

    def _cmd_combine_masks(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        channel1, err = self._channel_of_image(img, params.get("channel1_id"))
        if err:
            return err
        channel2, err = self._channel_of_image(img, params.get("channel2_id"))
        if err:
            return err
        try:
            op = self._parse_op(params.get("operation", "ADD"))
            offset_x = int(params.get("offset_x", 0))
            offset_y = int(params.get("offset_y", 0))
        except (TypeError, ValueError, AttributeError) as e:
            return {"status": "error", "message": f"Invalid combine arguments: {e}"}
        try:
            ok = channel1.combine_masks(channel2, op, offset_x, offset_y)
        except Exception as e:
            return {"status": "error", "message": f"Combine failed: {e}"}
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "combined": bool(ok),
                "channel1_id": channel1.get_id(),
                "channel2_id": channel2.get_id(),
                "operation": self._enum_name(op),
            },
        }

    # Paths -------------------------------------------------------------------

    def _path_strokes(self, path):
        try:
            return list(path.get_strokes() or [])
        except Exception:
            return []

    def _path_info(self, path):
        info = {
            "id": path.get_id(),
            "name": path.get_name(),
            "visible": path.get_visible(),
            "strokes": self._path_strokes(path),
        }
        if hasattr(path, "get_locked"):
            info["locked"] = path.get_locked()
        return info

    def _path_of_image(self, img, path_id):
        if path_id is None:
            return None, {"status": "error", "message": "Missing 'path_id'"}
        try:
            path = Gimp.Item.get_by_id(int(path_id))
        except (TypeError, ValueError):
            return None, {"status": "error", "message": f"Invalid path_id: {path_id!r}"}
        if not path or not hasattr(path, "get_strokes"):
            return None, {"status": "error", "message": f"Path {path_id} not found"}
        if not any(candidate.get_id() == path.get_id() for candidate in img.get_paths()):
            return None, {"status": "error", "message": f"Path {path_id} does not belong to image {img.get_id()}"}
        return path, None

    def _resolve_path_params(self, params):
        img, err = self._resolve_image(params)
        if err:
            return None, None, err
        path, err = self._path_of_image(img, params.get("path_id"))
        if err:
            return None, None, err
        return img, path, None

    def _stroke_id(self, params):
        if params.get("stroke_id") is None:
            return None, {"status": "error", "message": "Missing 'stroke_id'"}
        try:
            return int(params["stroke_id"]), None
        except (TypeError, ValueError):
            return None, {"status": "error", "message": "stroke_id must be an integer"}

    def _cmd_copy_path(self, params):
        img, path, err = self._resolve_path_params(params)
        if err:
            return err
        copy = path.copy()
        if not copy:
            return {"status": "error", "message": "Could not copy the path"}
        img.insert_path(copy, None, int(params.get("position", 0)))
        Gimp.displays_flush()
        return {"status": "success",
                "result": {"source_path_id": path.get_id(), "path_id": copy.get_id(),
                           "name": copy.get_name(), "strokes": self._path_strokes(copy)}}

    def _cmd_remove_path_stroke(self, params):
        img, path, err = self._resolve_path_params(params)
        if err:
            return err
        stroke_id, err = self._stroke_id(params)
        if err:
            return err
        try:
            ok = path.remove_stroke(stroke_id)
        except Exception as e:
            return {"status": "error", "message": f"Could not remove the stroke: {e}"}
        if not ok:
            return {"status": "error", "message": f"Stroke {stroke_id} was not removed"}
        Gimp.displays_flush()
        return {"status": "success",
                "result": {"path_id": path.get_id(), "removed": stroke_id,
                           "strokes": self._path_strokes(path)}}

    def _cmd_close_path_stroke(self, params):
        img, path, err = self._resolve_path_params(params)
        if err:
            return err
        stroke_id, err = self._stroke_id(params)
        if err:
            return err
        try:
            ok = path.stroke_close(stroke_id)
        except Exception as e:
            return {"status": "error", "message": f"Could not close the stroke: {e}"}
        if not ok:
            return {"status": "error", "message": f"Stroke {stroke_id} was not closed"}
        Gimp.displays_flush()
        return {"status": "success",
                "result": {"path_id": path.get_id(), "stroke_id": stroke_id, "closed": True,
                           "length": self._stroke_length(path, stroke_id,
                                                         float(params.get("precision", 0.001)))}}

    def _stroke_length(self, path, stroke_id, precision=0.001):
        try:
            return float(path.stroke_get_length(stroke_id, precision))
        except Exception:
            return None

    def _cmd_path_stroke_measure(self, params):
        img, path, err = self._resolve_path_params(params)
        if err:
            return err
        stroke_id, err = self._stroke_id(params)
        if err:
            return err
        try:
            precision = float(params.get("precision", 0.001))
        except (TypeError, ValueError):
            return {"status": "error", "message": "precision must be a number"}
        if precision <= 0:
            return {"status": "error", "message": "precision must be positive"}
        result = {"path_id": path.get_id(), "stroke_id": stroke_id,
                  "length": self._stroke_length(path, stroke_id, precision)}
        if params.get("distance") is not None:
            try:
                distance = float(params["distance"])
            except (TypeError, ValueError):
                return {"status": "error", "message": "distance must be a number"}
            if distance < 0:
                return {"status": "error", "message": "distance must not be negative"}
            try:
                ok, x, y, slope, valid = path.stroke_get_point_at_dist(
                    stroke_id, distance, precision)
            except Exception as e:
                return {"status": "error", "message": f"Could not measure the stroke: {e}"}
            result["point"] = {"distance": distance, "x": x, "y": y, "slope": slope,
                               "valid": bool(valid)}
        return {"status": "success", "result": result}

    def _cmd_get_buffer(self, params):
        name = params.get("name")
        if not isinstance(name, str) or not name:
            return {"status": "error", "message": "Missing 'name'"}
        available = list(Gimp.buffers_get_name_list(None) or [])
        if name not in available:
            return {"status": "error", "message": f"Buffer {name!r} not found"}
        try:
            width = self._pdb_run("gimp-buffer-get-width", **{"buffer-name": name}).index(1)
            height = self._pdb_run("gimp-buffer-get-height", **{"buffer-name": name}).index(1)
            image_type = self._pdb_run("gimp-buffer-get-image-type",
                                       **{"buffer-name": name}).index(1)
        except RuntimeError as e:
            return {"status": "error", "message": f"Could not read buffer: {e}"}
        return {"status": "success",
                "result": {"name": name, "width": int(width), "height": int(height),
                           "image_type": self._enum_name(image_type)}}

    def _cmd_image_palette(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err

        def summary(palette):
            colors = []
            if palette is not None:
                try:
                    colors = [[c.get_rgba().red, c.get_rgba().green, c.get_rgba().blue,
                               c.get_rgba().alpha] for c in palette.get_colors()]
                except Exception:
                    colors = []
            return {"palette": palette.get_name() if palette else None,
                    "color_count": palette.get_color_count() if palette else 0,
                    "columns": palette.get_columns() if palette else 0,
                    "colors": colors[:256],
                    "indexed": int(img.get_base_type()) == int(Gimp.ImageBaseType.INDEXED)}

        if params.get("palette") is None:
            return {"status": "success", "result": summary(img.get_palette())}
        try:
            palette = self._palette(params["palette"])
        except ValueError as e:
            return {"status": "error", "message": str(e)}
        if int(img.get_base_type()) != int(Gimp.ImageBaseType.INDEXED):
            return {"status": "error",
                    "message": "Only indexed images carry a colormap; convert the image first"}
        applied = img.set_palette(palette)
        if applied is None:
            return {"status": "error", "message": "GIMP rejected the palette"}
        Gimp.displays_flush()
        return {"status": "success", "result": summary(applied)}

    def _cmd_apply_image_policy(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        policy = str(params.get("policy", "") or "").lower().replace("_", "-")
        actions = {"rotate": img.policy_rotate,
                   "color-profile": img.policy_color_profile}
        if policy not in actions:
            return {"status": "error",
                    "message": f"Unknown policy {policy!r} (use rotate or color-profile)"}
        interactive = bool(params.get("interactive", False))
        try:
            ok = actions[policy](interactive)
        except Exception as e:
            return {"status": "error", "message": f"Policy {policy} failed: {e}"}
        Gimp.displays_flush()
        return {"status": "success",
                "result": {"policy": policy, "interactive": interactive, "applied": bool(ok),
                           "width": img.get_width(), "height": img.get_height()}}

    def _cmd_clean_image(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        ok = img.clean_all()
        return {"status": "success", "result": {"cleaned": bool(ok), "dirty": bool(img.is_dirty())}}

    def _cmd_image_tattoo_state(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        if params.get("state") is None:
            return {"status": "success", "result": {"tattoo_state": int(img.get_tattoo_state())}}
        try:
            state = int(params["state"])
        except (TypeError, ValueError):
            return {"status": "error", "message": "state must be an integer"}
        if state < 0:
            return {"status": "error", "message": "state must not be negative"}
        if not img.set_tattoo_state(state):
            return {"status": "error", "message": "GIMP rejected the tattoo state"}
        return {"status": "success", "result": {"tattoo_state": int(img.get_tattoo_state())}}

    def _cmd_create_path(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        path = Gimp.Path.new(img, str(params.get("name", "Path")))
        if not path:
            return {"status": "error", "message": "Could not create the path"}
        # New paths are detached until inserted, like layers and channels.
        if not any(candidate.get_id() == path.get_id() for candidate in img.get_paths()):
            img.insert_path(path, None, 0)
        Gimp.displays_flush()
        return {"status": "success", "result": self._path_info(path)}

    def _cmd_list_paths(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        paths = [self._path_info(path) for path in img.get_paths()]
        return {"status": "success", "result": paths, "count": len(paths)}

    def _cmd_delete_path(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        path, err = self._path_of_image(img, params.get("path_id"))
        if err:
            return err
        removed = img.remove_path(path)
        Gimp.displays_flush()
        return {"status": "success", "result": {"removed": bool(removed), "path_id": path.get_id()}}

    def _cmd_path_add_stroke(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        path, err = self._path_of_image(img, params.get("path_id"))
        if err:
            return err
        try:
            flat = self._flat_points(params.get("points"))
        except (TypeError, ValueError) as e:
            return {"status": "error", "message": f"Invalid points: {e}"}
        if len(flat) < 2:
            return {"status": "error", "message": "at least one [x, y] point is required"}
        closed = bool(params.get("closed", False))
        points = [[flat[index], flat[index + 1]] for index in range(0, len(flat), 2)]
        try:
            # stroke_new_from_points() returns 0 for valid input in GIMP 3.2, so
            # strokes are built from a moveto plus explicit segments.
            stroke_id = path.bezier_stroke_new_moveto(points[0][0], points[0][1])
            for x, y in points[1:]:
                path.bezier_stroke_lineto(stroke_id, x, y)
            if closed:
                path.stroke_close(stroke_id)
        except Exception as e:
            return {"status": "error", "message": f"Could not add the stroke: {e}"}
        if not stroke_id:
            return {"status": "error", "message": "Could not add the stroke"}
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "path_id": path.get_id(),
                "stroke_id": stroke_id,
                "closed": closed,
                "points": len(flat) // 2,
                "strokes": self._path_strokes(path),
            },
        }

    def _cmd_path_add_ellipse(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        path, err = self._path_of_image(img, params.get("path_id"))
        if err:
            return err
        try:
            center_x = float(params.get("center_x", 0))
            center_y = float(params.get("center_y", 0))
            radius_x = float(params["radius_x"])
            radius_y = float(params["radius_y"])
            angle = float(params.get("angle", 0.0))
        except KeyError as e:
            return {"status": "error", "message": f"Missing {e}"}
        except (TypeError, ValueError):
            return {"status": "error", "message": "center, radii, and angle must be numbers"}
        if radius_x <= 0 or radius_y <= 0:
            return {"status": "error", "message": "radii must be positive"}
        try:
            stroke_id = path.bezier_stroke_new_ellipse(center_x, center_y, radius_x, radius_y, angle)
        except Exception as e:
            return {"status": "error", "message": f"Could not add the ellipse: {e}"}
        if not stroke_id:
            return {"status": "error", "message": "Could not add the ellipse"}
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "path_id": path.get_id(),
                "stroke_id": stroke_id,
                "center_x": center_x,
                "center_y": center_y,
                "radius_x": radius_x,
                "radius_y": radius_y,
                "strokes": self._path_strokes(path),
            },
        }

    def _cmd_path_extend_stroke(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        path, err = self._path_of_image(img, params.get("path_id"))
        if err:
            return err
        try:
            stroke_id = int(params["stroke_id"])
        except KeyError:
            return {"status": "error", "message": "Missing 'stroke_id'"}
        except (TypeError, ValueError):
            return {"status": "error", "message": "stroke_id must be an integer"}
        try:
            flat = self._flat_points(params.get("points"))
        except (TypeError, ValueError):
            # CURVE mode passes sextets, which _flat_points rejects as non-pairs.
            try:
                flat = [float(value) for value in (params.get("points") or [])]
            except (TypeError, ValueError):
                return {"status": "error", "message": "points must be a flat list of numbers for CURVE mode"}
        mode = str(params.get("mode", "LINE")).upper()
        closed = bool(params.get("closed", False))

        if mode == "LINE":
            if len(flat) < 2 or len(flat) % 2:
                return {"status": "error", "message": "LINE mode needs [x, y] pairs"}
            segments = [[flat[i], flat[i + 1]] for i in range(0, len(flat), 2)]
        elif mode == "CURVE":
            if len(flat) % 6:
                return {"status": "error", "message": "CURVE mode needs [cx1, cy1, cx2, cy2, x, y] groups"}
            segments = [flat[i:i + 6] for i in range(0, len(flat), 6)]
        else:
            return {"status": "error", "message": f"Unknown mode {mode!r} (use LINE or CURVE)"}

        try:
            for segment in segments:
                if mode == "LINE":
                    path.bezier_stroke_lineto(stroke_id, segment[0], segment[1])
                else:
                    path.bezier_stroke_cubicto(stroke_id, *segment)
            if closed:
                path.stroke_close(stroke_id)
        except Exception as e:
            return {"status": "error", "message": f"Could not extend the stroke: {e}"}
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "path_id": path.get_id(),
                "stroke_id": stroke_id,
                "mode": mode,
                "segments": len(segments),
                "closed": closed,
            },
        }

    def _cmd_path_info(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        path, err = self._path_of_image(img, params.get("path_id"))
        if err:
            return err
        try:
            precision = float(params.get("precision", 0.5))
        except (TypeError, ValueError):
            return {"status": "error", "message": "precision must be a number"}

        stroke_ids = self._path_strokes(path)
        if params.get("stroke_id") is not None:
            try:
                stroke_ids = [int(params["stroke_id"])]
            except (TypeError, ValueError):
                return {"status": "error", "message": "stroke_id must be an integer"}

        strokes = []
        for stroke_id in stroke_ids:
            try:
                strokes.append(self._stroke_detail(path, stroke_id, precision))
            except Exception as e:
                strokes.append({"stroke_id": stroke_id, "error": str(e)})
        result = self._path_info(path)
        result["precision"] = precision
        result["stroke_details"] = strokes
        return {"status": "success", "result": result}

    def _stroke_detail(self, path, stroke_id, precision=0.5):
        stroke_type, points, closed = path.stroke_get_points(stroke_id)
        length = path.stroke_get_length(stroke_id, precision)
        return {
            "stroke_id": stroke_id,
            "type": self._enum_name(stroke_type),
            "closed": bool(closed),
            "points": [round(float(value), 3) for value in points],
            "length": round(float(length), 3),
        }

    def _stroke_of_path(self, img, params):
        path, err = self._path_of_image(img, params.get("path_id"))
        if err:
            return None, None, err
        stroke_id = params.get("stroke_id")
        if stroke_id is None:
            return None, None, {"status": "error", "message": "Missing 'stroke_id'"}
        try:
            stroke_id = int(stroke_id)
        except (TypeError, ValueError):
            return None, None, {"status": "error", "message": "stroke_id must be an integer"}
        if stroke_id not in self._path_strokes(path):
            return None, None, {
                "status": "error",
                "message": f"Stroke {stroke_id} not found on path {path.get_id()}",
            }
        return path, stroke_id, None

    def _path_stroke_transform(self, params, apply, name):
        img, err = self._resolve_image(params)
        if err:
            return err
        path, stroke_id, err = self._stroke_of_path(img, params)
        if err:
            return err
        try:
            ok = apply(path, stroke_id)
        except Exception as e:
            return {"status": "error", "message": f"{name} failed: {e}"}
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "transformed": bool(ok),
                "operation": name,
                "stroke": self._stroke_detail(path, stroke_id),
            },
        }

    def _cmd_path_translate_stroke(self, params):
        try:
            off_x = float(params.get("x", params.get("offset_x", 0)))
            off_y = float(params.get("y", params.get("offset_y", 0)))
        except (TypeError, ValueError):
            return {"status": "error", "message": "x and y must be numbers"}
        return self._path_stroke_transform(
            params, lambda path, stroke_id: path.stroke_translate(stroke_id, off_x, off_y),
            "translate",
        )

    def _cmd_path_scale_stroke(self, params):
        try:
            scale_x = float(params.get("scale_x", 1.0))
            scale_y = float(params.get("scale_y", scale_x))
        except (TypeError, ValueError):
            return {"status": "error", "message": "scale_x and scale_y must be numbers"}
        if scale_x <= 0 or scale_y <= 0:
            return {"status": "error", "message": "scale factors must be positive"}
        return self._path_stroke_transform(
            params, lambda path, stroke_id: path.stroke_scale(stroke_id, scale_x, scale_y),
            "scale",
        )

    def _cmd_path_rotate_stroke(self, params):
        try:
            angle = float(params.get("angle", 90.0))
            center_x = float(params.get("center_x", 0.0))
            center_y = float(params.get("center_y", 0.0))
        except (TypeError, ValueError):
            return {"status": "error", "message": "angle, center_x, and center_y must be numbers"}
        return self._path_stroke_transform(
            params,
            lambda path, stroke_id: path.stroke_rotate(stroke_id, center_x, center_y, angle),
            "rotate",
        )

    def _cmd_path_flip_stroke(self, params):
        direction = str(params.get("direction", "HORIZONTAL")).upper()
        try:
            orientation = getattr(Gimp.OrientationType, direction)
        except AttributeError:
            return {"status": "error", "message": f"Unknown direction {direction!r} (use HORIZONTAL or VERTICAL)"}
        try:
            axis = float(params.get("axis", 0.0))
        except (TypeError, ValueError):
            return {"status": "error", "message": "axis must be a number"}
        return self._path_stroke_transform(
            params, lambda path, stroke_id: path.stroke_flip(stroke_id, orientation, axis),
            "flip",
        )

    def _cmd_path_reverse_stroke(self, params):
        return self._path_stroke_transform(
            params, lambda path, stroke_id: path.stroke_reverse(stroke_id), "reverse",
        )

    def _cmd_path_to_selection(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        path, err = self._path_of_image(img, params.get("path_id"))
        if err:
            return err
        try:
            op = self._parse_op(params.get("operation", "REPLACE"))
        except (TypeError, ValueError, AttributeError) as e:
            return {"status": "error", "message": f"Unknown selection operation: {e}"}
        ok = img.select_item(op, path)
        non_empty, x1, y1, x2, y2 = self._selection_bounds(img)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "selected": bool(ok),
                "path_id": path.get_id(),
                "non_empty": non_empty,
                "bounds": [x1, y1, x2, y2] if non_empty else None,
            },
        }

    def _cmd_path_stroke_layer(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        drawable, err = self._layer_of_image(img, params.get("layer_id") or params.get("drawable_id"), required=False)
        if err:
            return err
        path, err = self._path_of_image(img, params.get("path_id"))
        if err:
            return err
        try:
            ok = drawable.edit_stroke_item(path)
        except Exception as e:
            return {"status": "error", "message": f"Stroke failed: {e}"}
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "stroked": bool(ok),
                "layer_id": drawable.get_id(),
                "path_id": path.get_id(),
            },
        }

    def _cmd_path_from_text_layer(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        layer, err = self._layer_of_image(img, params.get("layer_id"), required=True)
        if err:
            return err
        if not hasattr(layer, "get_text"):
            return {"status": "error", "message": f"Layer {layer.get_id()} is not a text layer"}
        try:
            path = Gimp.Path.new_from_text_layer(img, layer)
        except Exception as e:
            return {"status": "error", "message": f"Could not build a path from the text layer: {e}"}
        if not path:
            return {"status": "error", "message": "Could not build a path from the text layer"}
        if not any(candidate.get_id() == path.get_id() for candidate in img.get_paths()):
            img.insert_path(path, None, 0)
        Gimp.displays_flush()
        return {"status": "success", "result": self._path_info(path)}

    def _cmd_path_export(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        file_path = params.get("path") or params.get("file_path")
        if not file_path:
            return {"status": "error", "message": "Missing 'path'"}
        file_path = os.path.abspath(os.path.expanduser(str(file_path)))
        parent_dir = os.path.dirname(file_path)
        if parent_dir and not os.path.exists(parent_dir):
            os.makedirs(parent_dir, exist_ok=True)

        path = None
        if params.get("path_id") is not None:
            path, err = self._path_of_image(img, params["path_id"])
            if err:
                return err
        try:
            ok = img.export_path_to_file(Gio.File.new_for_path(file_path), path)
        except Exception as e:
            return {"status": "error", "message": f"Export failed: {e}"}
        if not ok:
            return {"status": "error", "message": f"Could not export the path(s) to {file_path}"}
        return {
            "status": "success",
            "result": {
                "exported": True,
                "file_path": file_path,
                "path_id": path.get_id() if path else None,
                "exists": os.path.exists(file_path),
                "bytes": os.path.getsize(file_path) if os.path.exists(file_path) else 0,
            },
        }

    def _cmd_path_import(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        file_path = params.get("path") or params.get("file_path")
        if not file_path:
            return {"status": "error", "message": "Missing 'path'"}
        file_path = os.path.abspath(os.path.expanduser(str(file_path)))
        if not os.path.exists(file_path):
            return {"status": "error", "message": f"File does not exist: {file_path}"}
        try:
            outcome = img.import_paths_from_file(
                Gio.File.new_for_path(file_path),
                bool(params.get("merge", True)),
                bool(params.get("scale", False)),
            )
        except Exception as e:
            return {"status": "error", "message": f"Import failed: {e}"}
        if isinstance(outcome, tuple):
            ok, imported = outcome
        else:
            ok, imported = outcome, None
        if not ok:
            return {"status": "error", "message": f"Could not import paths from {file_path}"}
        paths = [self._path_info(path) for path in (imported or img.get_paths())]
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {"imported": True, "file_path": file_path, "paths": paths, "count": len(paths)},
        }

    # Guides, grids, sample points --------------------------------------------

    def _guide_info(self, img, guide_id):
        return {
            "guide_id": int(guide_id),
            "orientation": self._enum_name(img.get_guide_orientation(int(guide_id))),
            "position": int(img.get_guide_position(int(guide_id))),
        }

    def _guide_ids(self, img):
        guides = []
        current = 0
        for _ in range(1000):
            current = img.find_next_guide(current)
            if not current:
                break
            guides.append(current)
        return guides

    def _sample_ids(self, img):
        samples = []
        current = 0
        for _ in range(1000):
            current = img.find_next_sample_point(current)
            if not current:
                break
            samples.append(current)
        return samples

    def _cmd_guide_add(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        orientation = str(params.get("orientation", "HORIZONTAL")).upper()
        try:
            position = int(params.get("position", 0))
        except (TypeError, ValueError):
            return {"status": "error", "message": "position must be an integer"}
        if orientation == "HORIZONTAL":
            guide_id = img.add_hguide(position)
        elif orientation == "VERTICAL":
            guide_id = img.add_vguide(position)
        else:
            return {"status": "error", "message": f"Unknown orientation {orientation!r} (use HORIZONTAL or VERTICAL)"}
        if not guide_id:
            return {"status": "error", "message": "Could not add the guide"}
        Gimp.displays_flush()
        return {"status": "success", "result": self._guide_info(img, guide_id)}

    def _cmd_guide_list(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        guides = [self._guide_info(img, guide_id) for guide_id in self._guide_ids(img)]
        return {"status": "success", "result": guides, "count": len(guides)}

    def _cmd_guide_delete(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        guide_id = params.get("guide_id")
        if guide_id is None:
            return {"status": "error", "message": "Missing 'guide_id'"}
        try:
            guide_id = int(guide_id)
        except (TypeError, ValueError):
            return {"status": "error", "message": "guide_id must be an integer"}
        if guide_id not in self._guide_ids(img):
            return {"status": "error", "message": f"Guide {guide_id} not found in image {img.get_id()}"}
        removed = img.delete_guide(guide_id)
        Gimp.displays_flush()
        return {"status": "success", "result": {"removed": bool(removed), "guide_id": guide_id}}

    def _cmd_guide_find(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        orientation = params.get("orientation")
        if orientation is not None:
            orientation = str(orientation).upper()
            if orientation not in ("HORIZONTAL", "VERTICAL"):
                return {"status": "error", "message": f"Unknown orientation {orientation!r} (use HORIZONTAL or VERTICAL)"}
        try:
            position = None if params.get("position") is None else int(params["position"])
            tolerance = int(params.get("tolerance", 0))
        except (TypeError, ValueError):
            return {"status": "error", "message": "position and tolerance must be integers"}

        matches = []
        for guide_id in self._guide_ids(img):
            info = self._guide_info(img, guide_id)
            if orientation and info["orientation"] != orientation:
                continue
            if position is not None and abs(info["position"] - position) > tolerance:
                continue
            matches.append(info)
        return {"status": "success", "result": matches, "count": len(matches)}

    def _cmd_grid_get(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        spacing = img.grid_get_spacing()
        offset = img.grid_get_offset()
        foreground = img.grid_get_foreground_color().get_rgba()
        background = img.grid_get_background_color().get_rgba()
        return {
            "status": "success",
            "result": {
                "style": self._enum_name(img.grid_get_style()),
                "spacing_x": spacing[1],
                "spacing_y": spacing[2],
                "offset_x": offset[1],
                "offset_y": offset[2],
                "foreground": [foreground.red, foreground.green, foreground.blue, foreground.alpha],
                "background": [background.red, background.green, background.blue, background.alpha],
            },
        }

    def _cmd_grid_set(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        changed = {}
        try:
            if params.get("style") is not None:
                style_name = str(params["style"]).upper()
                try:
                    style = getattr(Gimp.GridStyle, style_name)
                except AttributeError:
                    styles = ", ".join(n for n in dir(Gimp.GridStyle) if n.isupper())
                    return {"status": "error", "message": f"Unknown grid style {style_name!r} (use {styles})"}
                img.grid_set_style(style)
                changed["style"] = style_name
            if params.get("spacing_x") is not None or params.get("spacing_y") is not None:
                current = img.grid_get_spacing()
                spacing_x = float(params.get("spacing_x", current[1]))
                spacing_y = float(params.get("spacing_y", current[2]))
                if spacing_x <= 0 or spacing_y <= 0:
                    return {"status": "error", "message": "grid spacing must be positive"}
                img.grid_set_spacing(spacing_x, spacing_y)
                changed["spacing"] = [spacing_x, spacing_y]
            if params.get("offset_x") is not None or params.get("offset_y") is not None:
                current = img.grid_get_offset()
                offset_x = float(params.get("offset_x", current[1]))
                offset_y = float(params.get("offset_y", current[2]))
                img.grid_set_offset(offset_x, offset_y)
                changed["offset"] = [offset_x, offset_y]
            if params.get("foreground") is not None:
                img.grid_set_foreground_color(self._parse_color(params["foreground"]))
                changed["foreground"] = True
            if params.get("background") is not None:
                img.grid_set_background_color(self._parse_color(params["background"]))
                changed["background"] = True
        except (TypeError, ValueError) as e:
            return {"status": "error", "message": str(e)}
        if not changed:
            return {"status": "error", "message": "Provide at least one grid property"}
        Gimp.displays_flush()
        result = self._cmd_grid_get(params)["result"]
        result["changed"] = changed
        return {"status": "success", "result": result}

    def _cmd_sample_add(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        try:
            x = int(params["x"])
            y = int(params["y"])
        except KeyError as e:
            return {"status": "error", "message": f"Missing {e}"}
        except (TypeError, ValueError):
            return {"status": "error", "message": "x and y must be integers"}
        sample_id = img.add_sample_point(x, y)
        if not sample_id:
            return {"status": "error", "message": "Could not add the sample point"}
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": self._sample_info(img, sample_id),
        }

    def _sample_info(self, img, sample_id):
        position = img.get_sample_point_position(int(sample_id))
        return {"sample_point_id": int(sample_id), "x": position[0], "y": position[1]}

    def _cmd_sample_list(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        samples = [self._sample_info(img, sample_id) for sample_id in self._sample_ids(img)]
        return {"status": "success", "result": samples, "count": len(samples)}

    def _cmd_sample_get(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        sample_id = params.get("sample_point_id")
        if sample_id is None:
            return {"status": "error", "message": "Missing 'sample_point_id'"}
        try:
            sample_id = int(sample_id)
        except (TypeError, ValueError):
            return {"status": "error", "message": "sample_point_id must be an integer"}
        if sample_id not in self._sample_ids(img):
            return {"status": "error", "message": f"Sample point {sample_id} not found in image {img.get_id()}"}
        return {"status": "success", "result": self._sample_info(img, sample_id)}

    def _cmd_sample_delete(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        sample_id = params.get("sample_point_id")
        if sample_id is None:
            return {"status": "error", "message": "Missing 'sample_point_id'"}
        try:
            sample_id = int(sample_id)
        except (TypeError, ValueError):
            return {"status": "error", "message": "sample_point_id must be an integer"}
        if sample_id not in self._sample_ids(img):
            return {"status": "error", "message": f"Sample point {sample_id} not found in image {img.get_id()}"}
        removed = img.delete_sample_point(sample_id)
        Gimp.displays_flush()
        return {"status": "success", "result": {"removed": bool(removed), "sample_point_id": sample_id}}

    # Context and resources ---------------------------------------------------

    def _context_snapshot(self):
        foreground = Gimp.context_get_foreground().get_rgba()
        background = Gimp.context_get_background().get_rgba()
        return {
            "foreground": [foreground.red, foreground.green, foreground.blue, foreground.alpha],
            "background": [background.red, background.green, background.blue, background.alpha],
            "brush": Gimp.context_get_brush().get_name(),
            "brush_size": Gimp.context_get_brush_size(),
            "brush_hardness": Gimp.context_get_brush_hardness(),
            "brush_spacing": Gimp.context_get_brush_spacing(),
            "pattern": Gimp.context_get_pattern().get_name(),
            "gradient": Gimp.context_get_gradient().get_name(),
            "palette": Gimp.context_get_palette().get_name(),
            "font": Gimp.context_get_font().get_name(),
            "dynamics": Gimp.context_get_dynamics_name(),
            "line_width": Gimp.context_get_line_width(),
            "line_cap": self._enum_name(Gimp.context_get_line_cap_style()),
            "line_join": self._enum_name(Gimp.context_get_line_join_style()),
            "line_miter_limit": Gimp.context_get_line_miter_limit(),
            "sample_threshold": Gimp.context_get_sample_threshold(),
            "sample_merged": Gimp.context_get_sample_merged(),
            "sample_criterion": self._enum_name(Gimp.context_get_sample_criterion()),
            "sample_transparent": Gimp.context_get_sample_transparent(),
            "interpolation": self._enum_name(Gimp.context_get_interpolation()),
            "antialias": Gimp.context_get_antialias(),
            "feather": Gimp.context_get_feather(),
            "feather_radius": Gimp.context_get_feather_radius()[1],
            "feather_radius_y": Gimp.context_get_feather_radius()[2],
            "opacity": Gimp.context_get_opacity(),
            "distance_metric": self._enum_name(Gimp.context_get_distance_metric()),
            "diagonal_neighbors": Gimp.context_get_diagonal_neighbors(),
            "gradient_repeat_mode": self._enum_name(Gimp.context_get_gradient_repeat_mode()),
            "gradient_reverse": Gimp.context_get_gradient_reverse(),
            "gradient_blend_space": self._enum_name(Gimp.context_get_gradient_blend_color_space()),
            "line_width_unit": Gimp.context_get_line_width_unit().get_name(),
        }

    def _cmd_set_context_options(self, params):
        changed = {}
        try:
            if params.get("opacity") is not None:
                opacity = float(params["opacity"])
                if not 0.0 <= opacity <= 100.0:
                    return {"status": "error", "message": "opacity must be in 0-100"}
                Gimp.context_set_opacity(opacity)
                changed["opacity"] = Gimp.context_get_opacity()
            if params.get("antialias") is not None:
                Gimp.context_set_antialias(bool(params["antialias"]))
                changed["antialias"] = Gimp.context_get_antialias()
            if params.get("feather") is not None:
                Gimp.context_set_feather(bool(params["feather"]))
                changed["feather"] = Gimp.context_get_feather()
            if params.get("feather_radius") is not None:
                radius = float(params["feather_radius"])
                if radius < 0:
                    return {"status": "error", "message": "feather_radius must not be negative"}
                Gimp.context_set_feather_radius(radius, radius)
                changed["feather_radius"] = radius
            if params.get("feather_radius_x") is not None or params.get("feather_radius_y") is not None:
                radius_x = float(params.get("feather_radius_x",
                                           params.get("feather_radius_y", 0.0)))
                radius_y = float(params.get("feather_radius_y",
                                           params.get("feather_radius_x", 0.0)))
                if radius_x < 0 or radius_y < 0:
                    return {"status": "error", "message": "feather radius must not be negative"}
                Gimp.context_set_feather_radius(radius_x, radius_y)
                changed["feather_radius"] = [radius_x, radius_y]
            if params.get("distance_metric") is not None:
                metric = self._context_enum(params["distance_metric"], Gegl.DistanceMetric,
                                            "distance metric")
                Gimp.context_set_distance_metric(metric)
                changed["distance_metric"] = self._enum_name(Gimp.context_get_distance_metric())
            if params.get("diagonal_neighbors") is not None:
                Gimp.context_set_diagonal_neighbors(bool(params["diagonal_neighbors"]))
                changed["diagonal_neighbors"] = Gimp.context_get_diagonal_neighbors()
            if params.get("gradient_repeat_mode") is not None:
                repeat = self._context_enum(params["gradient_repeat_mode"], Gimp.RepeatMode,
                                            "gradient repeat mode")
                Gimp.context_set_gradient_repeat_mode(repeat)
                changed["gradient_repeat_mode"] = self._enum_name(
                    Gimp.context_get_gradient_repeat_mode())
            if params.get("gradient_reverse") is not None:
                Gimp.context_set_gradient_reverse(bool(params["gradient_reverse"]))
                changed["gradient_reverse"] = Gimp.context_get_gradient_reverse()
            if params.get("gradient_blend_space") is not None:
                space = self._context_enum(params["gradient_blend_space"],
                                           Gimp.GradientBlendColorSpace, "gradient blend space")
                Gimp.context_set_gradient_blend_color_space(space)
                changed["gradient_blend_space"] = self._enum_name(
                    Gimp.context_get_gradient_blend_color_space())
            if params.get("line_width_unit") is not None:
                unit = self._unit(params["line_width_unit"])
                Gimp.context_set_line_width_unit(unit)
                changed["line_width_unit"] = Gimp.context_get_line_width_unit().get_name()
        except ValueError as e:
            return {"status": "error", "message": str(e)}
        if not changed:
            return {"status": "error", "message": "Provide at least one context option"}
        return {"status": "success",
                "result": {"changed": changed, "context": self._context_snapshot()}}

    def _cmd_context_stack(self, params):
        action = str(params.get("action", "") or "").lower()
        if action not in ("push", "pop"):
            return {"status": "error", "message": f"Unknown context stack action {action!r} (use push or pop)"}
        ok = Gimp.context_push() if action == "push" else Gimp.context_pop()
        return {"status": "success",
                "result": {"action": action, "changed": bool(ok),
                           "context": self._context_snapshot()}}

    def _cmd_context_get(self, params):
        return {"status": "success", "result": self._context_snapshot()}

    def _cmd_context_reset(self, params):
        Gimp.context_set_defaults()
        return {"status": "success", "result": self._context_snapshot()}

    _RESOURCE_TYPES = ("brush", "pattern", "gradient", "palette", "font")

    def _cmd_set_resource(self, params):
        resource_type = str(params.get("type", "")).lower()
        name = params.get("name")
        if not name:
            return {"status": "error", "message": "Missing 'name'"}
        name = str(name)
        if resource_type == "dynamics":
            Gimp.context_set_dynamics_name(name)
            selected = Gimp.context_get_dynamics_name()
            if selected != name:
                return {"status": "error", "message": f"Unknown {resource_type} {name!r} (read back {selected!r})"}
            result = {"type": resource_type, "name": selected}
        elif resource_type in self._RESOURCE_TYPES:
            resource_class = getattr(Gimp, resource_type.capitalize())
            resource = resource_class.get_by_name(name)
            if not resource:
                return {
                    "status": "error",
                    "message": f"Unknown {resource_type} {name!r} (see list_resources)",
                }
            getattr(Gimp, f"context_set_{resource_type}")(resource)
            result = {"type": resource_type, "name": resource.get_name()}
        else:
            return {
                "status": "error",
                "message": f"Unknown resource type {resource_type!r} (use {', '.join(self._RESOURCE_TYPES + ('dynamics',))})",
            }
        result["context"] = self._context_snapshot()
        return {"status": "success", "result": result}

    def _cmd_list_resources(self, params):
        resource_type = str(params.get("type", "")).lower()
        pattern = params.get("filter") or params.get("pattern")
        filter_value = str(pattern) if pattern else ""
        if resource_type == "font" or resource_type == "fonts":
            names = [font.get_name() for font in (Gimp.fonts_get_list(filter_value) or [])]
        elif resource_type in ("brush", "brushes"):
            names = [b.get_name() for b in (Gimp.brushes_get_list(filter_value) or [])]
        elif resource_type in ("pattern", "patterns"):
            names = [p.get_name() for p in (Gimp.patterns_get_list(filter_value) or [])]
        elif resource_type in ("gradient", "gradients"):
            names = [g.get_name() for g in (Gimp.gradients_get_list(filter_value) or [])]
        elif resource_type in ("palette", "palettes"):
            names = [p.get_name() for p in (Gimp.palettes_get_list(filter_value) or [])]
        else:
            return {
                "status": "error",
                "message": "type must be brush, pattern, gradient, palette, or font (dynamics cannot be listed in GIMP 3.2)",
            }
        names = sorted(names)
        return {"status": "success", "result": {"type": resource_type, "names": names[:500], "count": len(names)}}

    def _cmd_set_sample_options(self, params):
        changed = {}
        try:
            if params.get("threshold") is not None:
                threshold = float(params["threshold"])
                if not 0.0 <= threshold <= 1.0:
                    return {"status": "error", "message": "threshold must be between 0.0 and 1.0"}
                Gimp.context_set_sample_threshold(threshold)
                changed["threshold"] = threshold
            if params.get("merged") is not None:
                Gimp.context_set_sample_merged(bool(params["merged"]))
                changed["merged"] = bool(params["merged"])
            if params.get("criterion") is not None:
                criterion_name = str(params["criterion"]).upper()
                try:
                    criterion = getattr(Gimp.SelectCriterion, criterion_name)
                except AttributeError:
                    criteria = ", ".join(n for n in dir(Gimp.SelectCriterion) if n.isupper())
                    return {"status": "error", "message": f"Unknown criterion {criterion_name!r} (use {criteria})"}
                Gimp.context_set_sample_criterion(criterion)
                changed["criterion"] = criterion_name
            if params.get("transparent") is not None:
                Gimp.context_set_sample_transparent(bool(params["transparent"]))
                changed["transparent"] = bool(params["transparent"])
        except (TypeError, ValueError) as e:
            return {"status": "error", "message": str(e)}
        if not changed:
            return {"status": "error", "message": "Provide threshold, merged, criterion, or transparent"}
        snapshot = self._context_snapshot()
        return {"status": "success", "result": {
            "changed": changed,
            "threshold": snapshot["sample_threshold"],
            "merged": snapshot["sample_merged"],
            "criterion": snapshot["sample_criterion"],
            "transparent": snapshot["sample_transparent"],
        }}

    def _cmd_set_interpolation(self, params):
        name = str(params.get("interpolation") or params.get("name") or "").upper()
        try:
            interpolation = getattr(Gimp.InterpolationType, name)
        except AttributeError:
            modes = ", ".join(n for n in dir(Gimp.InterpolationType) if n.isupper())
            return {"status": "error", "message": f"Unknown interpolation {name!r} (use {modes})"}
        Gimp.context_set_interpolation(interpolation)
        return {
            "status": "success",
            "result": {"interpolation": self._enum_name(Gimp.context_get_interpolation())},
        }

    def _cmd_set_line_options(self, params):
        changed = {}
        try:
            if params.get("width") is not None:
                width = float(params["width"])
                if width <= 0:
                    return {"status": "error", "message": "width must be positive"}
                Gimp.context_set_line_width(width)
                changed["width"] = width
            if params.get("cap_style") is not None:
                cap_name = str(params["cap_style"]).upper()
                try:
                    cap = getattr(Gimp.CapStyle, cap_name)
                except AttributeError:
                    caps = ", ".join(n for n in dir(Gimp.CapStyle) if n.isupper())
                    return {"status": "error", "message": f"Unknown cap style {cap_name!r} (use {caps})"}
                Gimp.context_set_line_cap_style(cap)
                changed["cap_style"] = cap_name
            if params.get("join_style") is not None:
                join_name = str(params["join_style"]).upper()
                try:
                    join = getattr(Gimp.JoinStyle, join_name)
                except AttributeError:
                    joins = ", ".join(n for n in dir(Gimp.JoinStyle) if n.isupper())
                    return {"status": "error", "message": f"Unknown join style {join_name!r} (use {joins})"}
                Gimp.context_set_line_join_style(join)
                changed["join_style"] = join_name
            if params.get("miter_limit") is not None:
                miter = float(params["miter_limit"])
                if miter < 1.0:
                    return {"status": "error", "message": "miter_limit must be at least 1.0"}
                Gimp.context_set_line_miter_limit(miter)
                changed["miter_limit"] = miter
        except (TypeError, ValueError) as e:
            return {"status": "error", "message": str(e)}
        if not changed:
            return {"status": "error", "message": "Provide width, cap_style, join_style, or miter_limit"}
        snapshot = self._context_snapshot()
        return {"status": "success", "result": {
            "changed": changed,
            "line_width": snapshot["line_width"],
            "line_cap": snapshot["line_cap"],
            "line_join": snapshot["line_join"],
            "line_miter_limit": snapshot["line_miter_limit"],
        }}

    def _cmd_set_brush_options(self, params):
        changed = {}
        try:
            if params.get("size") is not None:
                size = float(params["size"])
                if size <= 0:
                    return {"status": "error", "message": "size must be positive"}
                Gimp.context_set_brush_size(size)
                changed["size"] = size
            if params.get("hardness") is not None:
                # GIMP 3 reports brush hardness as a 0-1 fraction, not a percentage.
                hardness = float(params["hardness"])
                if not 0.0 <= hardness <= 1.0:
                    return {"status": "error", "message": "hardness must be between 0.0 and 1.0"}
                Gimp.context_set_brush_hardness(hardness)
                changed["hardness"] = hardness
            if params.get("spacing") is not None:
                spacing = float(params["spacing"])
                if spacing < 0:
                    return {"status": "error", "message": "spacing must not be negative"}
                Gimp.context_set_brush_spacing(spacing)
                changed["spacing"] = spacing
            if params.get("angle") is not None:
                angle = float(params["angle"])
                Gimp.context_set_brush_angle(angle)
                changed["angle"] = angle
            if params.get("aspect_ratio") is not None:
                aspect_ratio = float(params["aspect_ratio"])
                if aspect_ratio <= 0:
                    return {"status": "error", "message": "aspect_ratio must be positive"}
                Gimp.context_set_brush_aspect_ratio(aspect_ratio)
                changed["aspect_ratio"] = aspect_ratio
            if params.get("force") is not None:
                force = float(params["force"])
                if not 0.0 <= force <= 1.0:
                    return {"status": "error", "message": "force must be between 0.0 and 1.0"}
                Gimp.context_set_brush_force(force)
                changed["force"] = force
        except (TypeError, ValueError) as e:
            return {"status": "error", "message": str(e)}
        if not changed:
            return {"status": "error", "message": "Provide size, hardness, spacing, angle, aspect_ratio, or force"}
        snapshot = self._context_snapshot()
        return {"status": "success", "result": {
            "changed": changed,
            "brush": snapshot["brush"],
            "size": snapshot["brush_size"],
            "hardness": snapshot["brush_hardness"],
            "spacing": snapshot["brush_spacing"],
        }}

    # Image resolution, mode, precision, undo groups --------------------------

    def _image_resolution(self, img):
        ok, xresolution, yresolution = img.get_resolution()
        unit = img.get_unit()
        return {
            "resolution_x": xresolution,
            "resolution_y": yresolution,
            "unit": unit.get_name() if hasattr(unit, "get_name") else str(unit),
        }

    def _cmd_get_image_resolution(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        return {"status": "success", "result": self._image_resolution(img)}

    def _cmd_set_image_resolution(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        try:
            xresolution = float(params.get("x", params.get("xresolution", 300.0)))
            yresolution = float(params.get("y", params.get("yresolution", xresolution)))
            unit = self._unit(params["unit"]) if params.get("unit") is not None else None
        except (TypeError, ValueError) as e:
            return {"status": "error", "message": str(e)}
        if xresolution <= 0 or yresolution <= 0:
            return {"status": "error", "message": "resolution must be positive"}
        img.set_resolution(xresolution, yresolution)
        if unit is not None:
            img.set_unit(unit)
            # set_unit() returns False and leaves the previous unit in place for
            # pixel/percent units, so only a readback proves the change.
            applied = img.get_unit()
            if applied.get_id() != unit.get_id():
                return {"status": "error",
                        "message": f"Image units accept INCH, MM, or POINT; "
                                   f"{unit.get_name()!r} is not an image unit "
                                   f"(resolution numbers were applied, unit is {applied.get_name()!r})"}
        Gimp.displays_flush()
        return {"status": "success", "result": self._image_resolution(img)}

    def _cmd_resize_image_to_layers(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        ok = img.resize_to_layers()
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "resized": bool(ok),
                "width": img.get_width(),
                "height": img.get_height(),
            },
        }

    def _cmd_convert_image_mode(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        mode = str(params.get("mode", "RGB")).upper()
        try:
            if mode in ("RGB", "RGB8"):
                ok = img.convert_rgb()
            elif mode in ("GRAY", "GRAYSCALE", "GREY"):
                ok = img.convert_grayscale()
            elif mode == "INDEXED":
                dither_name = str(params.get("dither", "NONE")).upper()
                palette_name = str(params.get("palette_type", "GENERATE")).upper()
                try:
                    dither = getattr(Gimp.ConvertDitherType, dither_name)
                except AttributeError:
                    dithers = ", ".join(n for n in dir(Gimp.ConvertDitherType) if n.isupper())
                    return {"status": "error", "message": f"Unknown dither {dither_name!r} (use {dithers})"}
                try:
                    palette_type = getattr(Gimp.ConvertPaletteType, palette_name)
                except AttributeError:
                    palettes = ", ".join(n for n in dir(Gimp.ConvertPaletteType) if n.isupper())
                    return {"status": "error", "message": f"Unknown palette type {palette_name!r} (use {palettes})"}
                colors = int(params.get("colors", 256))
                if not 2 <= colors <= 256:
                    return {"status": "error", "message": "colors must be between 2 and 256"}
                ok = img.convert_indexed(
                    dither, palette_type, colors,
                    bool(params.get("alpha_dither", False)),
                    bool(params.get("remove_unused", True)),
                    str(params.get("palette", "") or ""),
                )
            else:
                return {"status": "error", "message": f"Unknown mode {mode!r} (use RGB, GRAY, or INDEXED)"}
        except (TypeError, ValueError) as e:
            return {"status": "error", "message": str(e)}
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "converted": bool(ok),
                "mode": mode,
                "base_type": int(img.get_base_type()),
                "width": img.get_width(),
                "height": img.get_height(),
            },
        }

    def _cmd_set_image_precision(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        name = str(params.get("precision", "")).upper()
        try:
            precision = getattr(Gimp.Precision, name)
        except AttributeError:
            # "U8" alone is ambiguous in GIMP 3; accept the common shorthand.
            shorthand = {"U8": "U8_NON_LINEAR", "U16": "U16_NON_LINEAR", "HALF": "HALF_NON_LINEAR",
                         "FLOAT": "FLOAT_NON_LINEAR", "DOUBLE": "DOUBLE_NON_LINEAR"}
            if name in shorthand:
                precision = getattr(Gimp.Precision, shorthand[name])
            else:
                values = ", ".join(n for n in dir(Gimp.Precision) if n.isupper())
                return {"status": "error", "message": f"Unknown precision {name!r} (use {values})"}
        ok = img.convert_precision(precision)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "converted": bool(ok),
                "precision": self._enum_name(img.get_precision()),
                "width": img.get_width(),
                "height": img.get_height(),
            },
        }

    def _pixbuf_png(self, pixbuf):
        """Encode a GdkPixbuf as PNG bytes (save_to_bufferv yields (ok, buffer))."""
        outcome = pixbuf.save_to_bufferv("png", [], [])
        if isinstance(outcome, tuple):
            ok, data = outcome[0], outcome[1] if len(outcome) > 1 else b""
            if not ok:
                raise RuntimeError("Could not encode the pixbuf as PNG")
        else:
            data = outcome
        if not isinstance(data, (bytes, bytearray)):
            data = bytes(data)
        return data

    def _cmd_get_image_thumbnail(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        try:
            width = int(params.get("width", 128))
            height = int(params.get("height", 128))
        except (TypeError, ValueError):
            return {"status": "error", "message": "width and height must be integers"}
        if width <= 0 or height <= 0:
            return {"status": "error", "message": "width and height must be positive"}
        alpha_name = str(params.get("alpha", "KEEP_ALPHA")).upper()
        try:
            from gi.repository import GdkPixbuf  # noqa: F401 - availability probe
        except ImportError:
            return {"status": "error", "message": "GdkPixbuf is not available in this GIMP build"}
        try:
            alpha = getattr(Gimp.PixbufTransparency, alpha_name)
        except AttributeError:
            values = ", ".join(n for n in dir(Gimp.PixbufTransparency) if n.isupper())
            return {"status": "error", "message": f"Unknown alpha mode {alpha_name!r} (use {values})"}
        try:
            pixbuf = img.get_thumbnail(width, height, alpha)
            if pixbuf is None:
                return {"status": "error", "message": "Could not build a thumbnail"}
            data = self._pixbuf_png(pixbuf)
        except Exception as e:
            return {"status": "error", "message": f"Thumbnail failed: {e}"}
        return {
            "status": "success",
            "result": {
                "width": pixbuf.get_width(),
                "height": pixbuf.get_height(),
                "bytes": len(data),
                "format": "png",
                "png_base64": base64.b64encode(data).decode("ascii"),
            },
        }

    def _cmd_undo_group_start(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        ok = img.undo_group_start()
        return {"status": "success", "result": {"started": bool(ok)}}

    def _cmd_undo_group_end(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        ok = img.undo_group_end()
        return {"status": "success", "result": {"ended": bool(ok)}}

    def _cmd_set_undo_enabled(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        if "enabled" not in params:
            return {"status": "error", "message": "Missing 'enabled'"}
        if bool(params["enabled"]):
            img.undo_enable()
        else:
            img.undo_disable()
        return {
            "status": "success",
            "result": {"undo_enabled": bool(img.undo_is_enabled())},
        }

    def _cmd_set_undo_frozen(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        if "frozen" not in params:
            return {"status": "error", "message": "Missing 'frozen'"}
        frozen = bool(params["frozen"])
        ok = img.undo_freeze() if frozen else img.undo_thaw()
        return {
            "status": "success",
            "result": {"frozen": frozen, "changed": bool(ok),
                       "undo_enabled": bool(img.undo_is_enabled())},
        }

    def _cmd_get_selected_layers(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        layers = [self._layer_info(layer) for layer in img.get_selected_layers()]
        return {"status": "success", "result": layers, "count": len(layers)}

    def _cmd_set_selected_layers(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        layer_ids = params.get("layer_ids")
        if not isinstance(layer_ids, (list, tuple)) or not layer_ids:
            return {"status": "error", "message": "'layer_ids' must be a non-empty list"}
        layers = []
        for layer_id in layer_ids:
            layer, err = self._layer_of_image(img, layer_id, required=True)
            if err:
                return err
            layers.append(layer)
        ok = img.set_selected_layers(layers)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "selected": bool(ok),
                "layer_ids": [layer.get_id() for layer in img.get_selected_layers()],
            },
        }

    # Loading, XCF, file lookup, metadata -------------------------------------

    def _cmd_list_load_formats(self, params):
        names = [
            name
            for name in Gimp.get_pdb().query_procedures("", "", "", "", "", "", "", "")
            if name.startswith("file-") and name.endswith("-load")
        ]
        formats = sorted(name[len("file-"):-len("-load")] for name in names)
        def entry(name):
            key = self._EXPORT_FORMAT_ALIASES.get(name, name)
            mime_types, extensions = self._FORMAT_META.get(key, ([], []))
            return {"format": name, "procedure": f"file-{name}-load",
                    "mime_types": list(mime_types), "extensions": list(extensions)}
        return {
            "status": "success",
            "result": {
                "formats": [entry(name) for name in formats],
                "count": len(formats),
                "note": "GIMP 3 loader procedures take only (run-mode, file); open_file / load_layer detect the format themselves",
            },
        }

    def _cmd_load_layer(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        file_path = params.get("path") or params.get("file_path")
        if not file_path:
            return {"status": "error", "message": "Missing 'path'"}
        file_path = os.path.abspath(os.path.expanduser(str(file_path)))
        if not os.path.exists(file_path):
            return {"status": "error", "message": f"File does not exist: {file_path}"}
        try:
            res = self._pdb_run(
                "gimp-file-load-layer",
                **{"run-mode": Gimp.RunMode.NONINTERACTIVE, "image": img,
                   "file": Gio.File.new_for_path(file_path)},
            )
            layer = res.index(1)
        except Exception as e:
            return {"status": "error", "message": f"Could not load a layer from {file_path}: {e}"}
        if not layer:
            return {"status": "error", "message": f"{file_path} produced no layer"}
        Gimp.displays_flush()
        return {"status": "success", "result": self._layer_info(layer)}

    def _cmd_load_layers(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        file_path = params.get("path") or params.get("file_path")
        if not file_path:
            return {"status": "error", "message": "Missing 'path'"}
        file_path = os.path.abspath(os.path.expanduser(str(file_path)))
        if not os.path.exists(file_path):
            return {"status": "error", "message": f"File does not exist: {file_path}"}
        try:
            res = self._pdb_run(
                "gimp-file-load-layers",
                **{"run-mode": Gimp.RunMode.NONINTERACTIVE, "image": img,
                   "file": Gio.File.new_for_path(file_path)},
            )
            layers = self._pdb_return_list(res, 1)
        except Exception as e:
            return {"status": "error", "message": f"Could not load layers from {file_path}: {e}"}
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "layers": [self._layer_info(layer) for layer in layers],
                "count": len(layers),
                "file_path": file_path,
            },
        }

    def _cmd_save_xcf(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        file_path = params.get("path") or params.get("file_path")
        if not file_path:
            return {"status": "error", "message": "Missing 'path'"}
        file_path = os.path.abspath(os.path.expanduser(str(file_path)))
        parent_dir = os.path.dirname(file_path)
        if parent_dir and not os.path.exists(parent_dir):
            os.makedirs(parent_dir, exist_ok=True)
        try:
            # Gimp.file_save writes the layered XCF and records it as the image's
            # native file, which gimp-xcf-save does not do.
            saved = Gimp.file_save(Gimp.RunMode.NONINTERACTIVE, img, Gio.File.new_for_path(file_path))
        except Exception as e:
            return {"status": "error", "message": f"XCF save failed: {e}"}
        if not saved:
            return {"status": "error", "message": f"Could not save the XCF to {file_path}"}
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "saved": True,
                "file_path": file_path,
                "exists": os.path.exists(file_path),
                "bytes": os.path.getsize(file_path) if os.path.exists(file_path) else 0,
                "layers": len(img.get_layers()),
            },
        }

    def _cmd_get_image_file(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        native = img.get_file()
        exported = img.get_exported_file()
        native_path = native.get_path() if native is not None else None
        exported_path = exported.get_path() if exported is not None else None
        return {
            "status": "success",
            "result": {
                "file_path": native_path,
                "file_exists": bool(native_path and os.path.exists(native_path)),
                "exported_path": exported_path,
                "exported_exists": bool(exported_path and os.path.exists(exported_path)),
            },
        }

    def _metadata_summary(self, img):
        metadata = img.get_metadata()
        if metadata is None:
            return None
        def safe(getter):
            try:
                return getter()
            except Exception:
                return None
        colorspace = safe(metadata.get_colorspace)
        summary = {
            "comment": safe(metadata.get_comment),
            "mime_type": safe(metadata.get_mime_type),
            "colorspace": self._enum_name(colorspace) if colorspace is not None else None,
            "exif_tags": sorted(safe(metadata.get_exif_tags) or []),
            "iptc_tags": sorted(safe(metadata.get_iptc_tags) or []),
        }
        for name in ("get_pixel_width", "get_pixel_height", "get_iso_speed", "get_exposure_time",
                     "get_fnumber", "get_orientation"):
            summary[name[len("get_"):]] = safe(getattr(metadata, name, lambda: None))
        return summary

    def _cmd_get_image_metadata(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        summary = self._metadata_summary(img)
        if summary is None:
            return {"status": "error", "message": "Image has no metadata object"}
        return {"status": "success", "result": summary}

    def _cmd_set_image_comment(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        if "comment" not in params:
            return {"status": "error", "message": "Missing 'comment'"}
        metadata = img.get_metadata()
        if metadata is None:
            return {"status": "error", "message": "Image has no metadata object"}
        comment = "" if params["comment"] is None else str(params["comment"])
        if not comment:
            # clear_comment() and set_comment("") both fail to remove it in 3.2
            # (the latter writes an XMP stub), so refuse instead of lying.
            return {
                "status": "error",
                "message": "GIMP 3.2 cannot clear an image comment; pass a non-empty 'comment'",
            }
        try:
            metadata.set_comment(comment)
            img.set_metadata(metadata)
        except Exception as e:
            return {"status": "error", "message": f"Could not set the comment: {e}"}
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {"comment": self._metadata_summary(img).get("comment")},
        }

    def _pdb_return_list(self, res, index):
        """Decode a boxed object-array return into a list of GI objects."""
        try:
            return list(res.get_core_object_array(index))
        except Exception:
            value = res.index(index)
            if value is None:
                return []
            try:
                return list(value)
            except TypeError:
                return [value]

    # GEGL filter chains (non-destructive) ------------------------------------

    def _filter_info(self, drawable_filter):
        return {
            "filter_id": drawable_filter.get_id(),
            "name": drawable_filter.get_name(),
            "operation": drawable_filter.get_operation_name(),
            "visible": drawable_filter.get_visible(),
            "opacity": drawable_filter.get_opacity(),
            "blend_mode": self._enum_name(drawable_filter.get_blend_mode())
            if hasattr(drawable_filter, "get_blend_mode") else None,
        }

    def _filter_of_layer(self, layer, filter_id):
        if filter_id is None:
            return None, {"status": "error", "message": "Missing 'filter_id'"}
        try:
            target = int(filter_id)
        except (TypeError, ValueError):
            return None, {"status": "error", "message": "filter_id must be an integer"}
        for drawable_filter in layer.get_filters():
            if drawable_filter.get_id() == target:
                return drawable_filter, None
        return None, {"status": "error", "message": f"Filter {target} not found on layer {layer.get_id()}"}

    def _cmd_list_filters(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        filters = [self._filter_info(f) for f in layer.get_filters()]
        return {"status": "success", "result": filters, "count": len(filters)}

    def _cmd_list_filter_operations(self, params):
        try:
            res = self._pdb_run("gimp-drawable-filter-operation-get-available")
            names = res.index(1) or []
        except Exception as e:
            return {"status": "error", "message": f"Could not list filter operations: {e}"}
        names = sorted(str(name) for name in names)
        needle = str(params.get("filter", "") or "").lower()
        if needle:
            names = [name for name in names if needle in name.lower()]
        return {"status": "success", "result": {"operations": names[:200], "count": len(names)}}

    def _cmd_get_filter_options(self, params):
        operation = params.get("filter_name") or params.get("operation")
        if not operation:
            return {"status": "error", "message": "Missing 'filter_name'"}
        operation = str(operation)
        probe = Gimp.Image.new(1, 1, Gimp.ImageBaseType.RGB)
        layer = Gimp.Layer.new(probe, "probe", 1, 1, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
        probe.insert_layer(layer, None, 0)
        try:
            drawable_filter = Gimp.DrawableFilter.new(layer, operation, "probe")
        except Exception as e:
            try:
                probe.delete()
            except Exception:
                pass
            return {"status": "error", "message": f"Unknown filter operation {operation!r}: {e}"}
        try:
            config = drawable_filter.get_config()
            options = []
            for spec in config.list_properties():
                try:
                    default = self._serialize_val(config.get_property(spec.name))
                except Exception:
                    default = None
                options.append({
                    "name": spec.name,
                    "type": spec.value_type.name,
                    "blurb": spec.get_blurb() or "",
                    "default": default,
                })
        finally:
            try:
                drawable_filter.delete()
                probe.delete()
            except Exception:
                pass
        return {
            "status": "success",
            "result": {"operation": operation, "options": options, "count": len(options)},
        }

    def _cmd_add_filter(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        operation = params.get("filter_name") or params.get("operation")
        if not operation:
            return {"status": "error", "message": "Missing 'filter_name'"}
        name = str(params.get("name", str(operation).split(":")[-1]))
        properties = params.get("properties") or {}
        if not isinstance(properties, dict):
            return {"status": "error", "message": "'properties' must be an object"}
        try:
            drawable_filter = Gimp.DrawableFilter.new(layer, str(operation), name)
        except Exception as e:
            return {"status": "error", "message": f"Could not create filter {operation!r}: {e}"}
        config = drawable_filter.get_config()
        supported = [spec.name for spec in config.list_properties()]
        applied = {}
        for key, value in properties.items():
            spec = config.find_property(key)
            if spec is None:
                try:
                    drawable_filter.delete()
                except Exception:
                    pass
                return {
                    "status": "error",
                    "message": f"Unknown {operation} property {key!r}; supported: {', '.join(supported)}",
                }
            try:
                config.set_property(key, self._convert_arg(value, spec.value_type.name))
            except Exception as e:
                try:
                    drawable_filter.delete()
                except Exception:
                    pass
                return {"status": "error", "message": f"Invalid value for {key}: {e}"}
            applied[key] = value
        try:
            layer.append_filter(drawable_filter)
        except Exception as e:
            return {"status": "error", "message": f"Could not attach the filter: {e}"}
        Gimp.displays_flush()
        result = self._filter_info(drawable_filter)
        result["properties"] = applied
        return {"status": "success", "result": result}

    def _cmd_remove_filter(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        drawable_filter, err = self._filter_of_layer(layer, params.get("filter_id"))
        if err:
            return err
        drawable_filter.delete()
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {"removed": True, "filter_id": params.get("filter_id"),
                       "remaining": len(layer.get_filters())},
        }

    def _cmd_set_filter_visibility(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        drawable_filter, err = self._filter_of_layer(layer, params.get("filter_id"))
        if err:
            return err
        if "visible" not in params:
            return {"status": "error", "message": "Missing 'visible'"}
        drawable_filter.set_visible(bool(params["visible"]))
        Gimp.displays_flush()
        return {"status": "success", "result": self._filter_info(drawable_filter)}

    def _cmd_set_filter_properties(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        drawable_filter, err = self._filter_of_layer(layer, params.get("filter_id"))
        if err:
            return err
        properties = params.get("properties") or {}
        if not isinstance(properties, dict) or not properties:
            return {"status": "error", "message": "'properties' must be a non-empty object"}
        config = drawable_filter.get_config()
        supported = [spec.name for spec in config.list_properties()]
        for key, value in properties.items():
            spec = config.find_property(key)
            if spec is None:
                return {
                    "status": "error",
                    "message": f"Unknown property {key!r}; supported: {', '.join(supported)}",
                }
            try:
                config.set_property(key, self._convert_arg(value, spec.value_type.name))
            except Exception as e:
                return {"status": "error", "message": f"Invalid value for {key}: {e}"}
        Gimp.displays_flush()
        result = self._filter_info(drawable_filter)
        result["properties"] = properties
        return {"status": "success", "result": result}

    def _cmd_merge_filters(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        count = len(layer.get_filters())
        ok = layer.merge_filters()
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {"merged": bool(ok), "filters": count, "remaining": len(layer.get_filters())},
        }

    def _text_outline_info(self, layer):
        width, unit = layer.get_outline_width()
        color = layer.get_outline_color()
        rgba = color.get_rgba() if color is not None else None
        return {
            "enabled": self._enum_name(layer.get_outline()),
            "width": width,
            "unit": unit.get_name() if unit is not None and hasattr(unit, "get_name") else None,
            "color": [rgba.red, rgba.green, rgba.blue, rgba.alpha] if rgba else None,
            "antialias": layer.get_outline_antialias() if hasattr(layer, "get_outline_antialias") else None,
            "cap_style": self._enum_name(layer.get_outline_cap_style()),
            "join_style": self._enum_name(layer.get_outline_join_style()),
            "miter_limit": layer.get_outline_miter_limit(),
        }

    def _cmd_text_set_layout(self, params):
        layer, err = self._text_layer(params.get("layer_id"))
        if err:
            return err
        changed = {}
        try:
            if params.get("line_spacing") is not None:
                value = float(params["line_spacing"])
                layer.set_line_spacing(value)
                changed["line_spacing"] = value
            if params.get("letter_spacing") is not None:
                value = float(params["letter_spacing"])
                layer.set_letter_spacing(value)
                changed["letter_spacing"] = value
            if params.get("indent") is not None:
                value = float(params["indent"])
                layer.set_indent(value)
                changed["indent"] = value
            if params.get("language") is not None:
                language = str(params["language"])
                if not language:
                    return {"status": "error", "message": "language must not be empty"}
                layer.set_language(language)
                changed["language"] = language
            if params.get("antialias") is not None:
                layer.set_antialias(bool(params["antialias"]))
                changed["antialias"] = bool(params["antialias"])
            if params.get("kerning") is not None:
                layer.set_kerning(bool(params["kerning"]))
                changed["kerning"] = bool(params["kerning"])
            if params.get("base_direction") is not None:
                direction = self._context_enum(params["base_direction"], Gimp.TextDirection,
                                               "base direction")
                layer.set_base_direction(direction)
                changed["base_direction"] = self._enum_name(direction)
            if params.get("box_width") is not None or params.get("box_height") is not None:
                if params.get("box_width") is None or params.get("box_height") is None:
                    raise ValueError("box_width and box_height must be given together")
                width = float(params["box_width"])
                height = float(params["box_height"])
                if width <= 0 or height <= 0:
                    raise ValueError("box_size must be positive")
                if not layer.resize(width, height):
                    return {"status": "error", "message": "Could not resize the text box"}
                changed["box_size"] = [layer.get_width(), layer.get_height()]
        except (TypeError, ValueError) as e:
            return {"status": "error", "message": str(e)}
        if not changed:
            return {"status": "error",
                    "message": "Provide line_spacing, letter_spacing, indent, language, antialias, "
                               "kerning, base_direction, or box_width/box_height"}
        Gimp.displays_flush()
        result = self._text_info(layer, layer.get_image())
        result["changed"] = changed
        return {"status": "success", "result": result}

    def _cmd_text_set_outline(self, params):
        layer, err = self._text_layer(params.get("layer_id"))
        if err:
            return err
        changed = {}
        try:
            if params.get("enabled") is not None:
                layer.set_outline(bool(params["enabled"]))
                changed["enabled"] = bool(params["enabled"])
            if params.get("color") is not None:
                layer.set_outline_color(self._parse_color(params["color"]))
                changed["color"] = True
            if params.get("width") is not None:
                width = float(params["width"])
                if width < 0:
                    return {"status": "error", "message": "width must not be negative"}
                unit = self._unit(params.get("unit", "PIXEL"))
                layer.set_outline_width(width, unit)
                changed["width"] = width
            if params.get("antialias") is not None:
                layer.set_outline_antialias(bool(params["antialias"]))
                changed["antialias"] = bool(params["antialias"])
            if params.get("cap_style") is not None:
                cap_name = str(params["cap_style"]).upper()
                try:
                    cap = getattr(Gimp.CapStyle, cap_name)
                except AttributeError:
                    caps = ", ".join(n for n in dir(Gimp.CapStyle) if n.isupper())
                    return {"status": "error", "message": f"Unknown cap style {cap_name!r} (use {caps})"}
                layer.set_outline_cap_style(cap)
                changed["cap_style"] = cap_name
            if params.get("join_style") is not None:
                join_name = str(params["join_style"]).upper()
                try:
                    join = getattr(Gimp.JoinStyle, join_name)
                except AttributeError:
                    joins = ", ".join(n for n in dir(Gimp.JoinStyle) if n.isupper())
                    return {"status": "error", "message": f"Unknown join style {join_name!r} (use {joins})"}
                layer.set_outline_join_style(join)
                changed["join_style"] = join_name
            if params.get("miter_limit") is not None:
                miter = float(params["miter_limit"])
                if miter < 1.0:
                    return {"status": "error", "message": "miter_limit must be at least 1.0"}
                layer.set_outline_miter_limit(miter)
                changed["miter_limit"] = miter
        except (TypeError, ValueError) as e:
            return {"status": "error", "message": str(e)}
        if not changed:
            return {"status": "error", "message": "Provide enabled, color, width, antialias, cap_style, join_style, or miter_limit"}
        Gimp.displays_flush()
        result = self._text_info(layer, layer.get_image())
        result["changed"] = changed
        return {"status": "success", "result": result}

    # Palette entries ---------------------------------------------------------

    def _palette(self, name):
        if not name:
            raise ValueError("Missing 'palette'")
        palette = Gimp.Palette.get_by_name(str(name))
        if not palette:
            raise ValueError(f"Palette not found: {name!r} (see list_resources)")
        return palette

    def _palette_entry(self, palette, index):
        # get_entry_name() returns (ok, name) through GI; get_entry_color() a color.
        name = palette.get_entry_name(index)
        if isinstance(name, tuple):
            name = name[1] if len(name) > 1 else name[0]
        color = palette.get_entry_color(index)
        if isinstance(color, tuple):
            color = color[-1]
        rgba = color.get_rgba()
        return {
            "index": index,
            "name": name,
            "color": [rgba.red, rgba.green, rgba.blue, rgba.alpha],
        }

    def _palette_index(self, params):
        try:
            palette = self._palette(params.get("palette"))
        except ValueError as e:
            return None, None, {"status": "error", "message": str(e)}
        index = params.get("index", params.get("entry"))
        try:
            index = int(index)
        except (TypeError, ValueError):
            return None, None, {"status": "error", "message": "Missing or invalid 'index'"}
        if not 0 <= index < palette.get_color_count():
            return None, None, {
                "status": "error",
                "message": f"index must be between 0 and {palette.get_color_count() - 1}",
            }
        return palette, index, None

    def _cmd_get_palette(self, params):
        try:
            palette = self._palette(params.get("palette"))
        except ValueError as e:
            return {"status": "error", "message": str(e)}
        total = palette.get_color_count()
        needle = str(params.get("filter", "") or "").lower()
        entries = []
        for index in range(total):
            entry = self._palette_entry(palette, index)
            if needle and needle not in (entry["name"] or "").lower():
                continue
            entries.append(entry)
            if len(entries) >= 500:
                break
        return {
            "status": "success",
            "result": {
                "name": palette.get_name(),
                "color_count": total,
                "columns": palette.get_columns(),
                "entries": entries,
                "count": len(entries),
            },
        }

    def _cmd_add_palette_entry(self, params):
        try:
            palette = self._palette(params.get("palette"))
            color = self._parse_color(params.get("color"))
        except ValueError as e:
            return {"status": "error", "message": str(e)}
        name = str(params.get("name") or f"Color {palette.get_color_count() + 1}")
        try:
            created = palette.add_entry(name, color)
        except Exception as e:
            return {"status": "error", "message": f"Could not add the palette entry: {e}"}
        # add_entry() returns (ok, entry_num) through GI.
        index = created[-1] if isinstance(created, tuple) else created
        return {"status": "success", "result": self._palette_entry(palette, index)}

    def _cmd_set_palette_entry(self, params):
        palette, index, err = self._palette_index(params)
        if err:
            return err
        changed = {}
        try:
            if params.get("color") is not None:
                palette.set_entry_color(index, self._parse_color(params["color"]))
                changed["color"] = True
            if params.get("name") is not None:
                name = str(params["name"])
                if not name:
                    return {"status": "error", "message": "name must not be empty"}
                palette.set_entry_name(index, name)
                changed["name"] = name
        except ValueError as e:
            return {"status": "error", "message": str(e)}
        if not changed:
            return {"status": "error", "message": "Provide 'color' and/or 'name'"}
        result = self._palette_entry(palette, index)
        result["changed"] = changed
        return {"status": "success", "result": result}

    def _cmd_delete_palette_entry(self, params):
        palette, index, err = self._palette_index(params)
        if err:
            return err
        try:
            palette.delete_entry(index)
        except Exception as e:
            return {"status": "error", "message": f"Could not delete the palette entry: {e}"}
        return {
            "status": "success",
            "result": {"deleted": True, "index": index, "remaining": palette.get_color_count()},
        }

    # Layer groups and locks ------------------------------------------------

    def _cmd_group_create(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        group = Gimp.GroupLayer.new(img, str(params.get("name", "Group")))
        if not group:
            return {"status": "error", "message": "Could not create the group layer"}
        try:
            position = int(params.get("position", 0))
        except (TypeError, ValueError):
            return {"status": "error", "message": "position must be an integer"}
        img.insert_layer(group, None, max(0, position))
        Gimp.displays_flush()
        return {"status": "success", "result": self._layer_info(group)}

    def _cmd_group_insert_layer(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        group, err = self._layer_of_image(img, params.get("group_id"), required=True)
        if err:
            return err
        if not self._is_group(group):
            return {"status": "error", "message": f"Layer {group.get_id()} is not a group layer"}
        layer, err = self._layer_of_image(img, params.get("layer_id"), required=True)
        if err:
            return err
        if layer.get_id() == group.get_id():
            return {"status": "error", "message": "A group cannot contain itself"}
        try:
            position = int(params.get("position", 0))
        except (TypeError, ValueError):
            return {"status": "error", "message": "position must be an integer"}
        child_count = len(group.get_children())
        if not 0 <= position <= child_count:
            return {
                "status": "error",
                "message": f"position must be between 0 and {child_count}",
            }
        ok = img.reorder_item(layer, group, position)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "inserted": bool(ok),
                "layer_id": layer.get_id(),
                "group_id": group.get_id(),
                "children": [self._layer_info(child) for child in group.get_children()],
            },
        }

    def _cmd_group_set_expanded(self, params):
        group, err = self._layer_by_id(params.get("group_id"))
        if err:
            return err
        if not self._is_group(group):
            return {"status": "error", "message": f"Layer {group.get_id()} is not a group layer"}
        if "expanded" not in params:
            return {"status": "error", "message": "Missing 'expanded'"}
        group.set_expanded(bool(params["expanded"]))
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {"group_id": group.get_id(), "expanded": bool(group.get_expanded())},
        }

    def _cmd_group_merge(self, params):
        group, err = self._layer_by_id(params.get("group_id"))
        if err:
            return err
        if not self._is_group(group):
            return {"status": "error", "message": f"Layer {group.get_id()} is not a group layer"}
        img = group.get_image()
        child_count = len(group.get_children())
        try:
            res = self._pdb_run("gimp-group-layer-merge", **{"group-layer": group})
            merged = res.index(1)
        except Exception as e:
            return {"status": "error", "message": f"Group merge failed: {e}"}
        if not merged:
            return {"status": "error", "message": "Group merge produced no layer"}
        Gimp.displays_flush()
        result = self._layer_info(merged)
        result["group_id"] = group.get_id()
        result["merged_children"] = child_count
        result["layers"] = len(img.get_layers())
        return {"status": "success", "result": result}

    def _cmd_layer_set_locks(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        changed = {}
        for lock in ("alpha", "content", "position", "visibility"):
            key = f"lock_{lock}"
            if params.get(key) is None:
                continue
            setter = getattr(layer, f"set_lock_{lock}", None)
            if setter is None:
                return {"status": "error", "message": f"Layer {layer.get_id()} has no {lock} lock"}
            setter(bool(params[key]))
            changed[key] = bool(params[key])
        if not changed:
            return {
                "status": "error",
                "message": "Provide lock_alpha, lock_content, lock_position, and/or lock_visibility",
            }
        Gimp.displays_flush()
        return {"status": "success", "result": {"layer_id": layer.get_id(), "changed": changed,
                                                "locks": {k: v for k, v in self._layer_info(layer).items()
                                                          if k.startswith("lock_")}}}

    # Clipboard and buffers -------------------------------------------------

    def _cmd_edit_copy(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        if params.get("copy_visible"):
            copied = Gimp.edit_copy_visible(img)
            return {"status": "success", "result": {"copied": bool(copied), "source": "visible"}}
        layer, err = self._layer_of_image(img, params.get("layer_id"), required=True)
        if err:
            return err
        copied = Gimp.edit_copy([layer])
        return {
            "status": "success",
            "result": {"copied": bool(copied), "layer_id": layer.get_id()},
        }

    def _cmd_edit_cut(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        try:
            cut = Gimp.edit_cut([layer])
        except Exception as e:
            return {"status": "error", "message": f"Cut failed: {e}"}
        Gimp.displays_flush()
        return {"status": "success", "result": {"cut": bool(cut), "layer_id": layer.get_id()}}

    def _cmd_selection_value(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        try:
            x = int(params.get("x"))
            y = int(params.get("y"))
        except (TypeError, ValueError):
            return {"status": "error", "message": "x and y must be integers"}
        if not 0 <= x < img.get_width() or not 0 <= y < img.get_height():
            return {"status": "error",
                    "message": f"({x}, {y}) is outside the image ({img.get_width()}x{img.get_height()})"}
        try:
            value = int(self._pdb_run("gimp-selection-value", image=img, x=x, y=y).index(1))
        except RuntimeError as e:
            return {"status": "error", "message": f"Could not read the selection: {e}"}
        return {"status": "success",
                "result": {"x": x, "y": y, "value": value, "selected": value > 0}}

    def _cmd_cut_to_buffer(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        name = params.get("buffer_name")
        if not isinstance(name, str) or not name:
            return {"status": "error", "message": "Missing 'buffer_name'"}
        try:
            actual = Gimp.edit_named_cut([layer], name)
        except Exception as e:
            return {"status": "error", "message": f"Cut to buffer failed: {e}"}
        if not actual:
            return {"status": "error", "message": "Nothing was cut"}
        Gimp.displays_flush()
        return {"status": "success",
                "result": {"buffer": actual, "layer_id": layer.get_id()}}

    def _cmd_edit_paste(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        try:
            pasted = Gimp.edit_paste(layer, bool(params.get("paste_into", False)))
        except Exception as e:
            return {"status": "error", "message": f"Paste failed: {e}"}
        layers = list(pasted or [])
        if not layers:
            return {"status": "error", "message": "Clipboard is empty"}
        anchored = False
        if params.get("anchor", True):
            for item in layers:
                if item.is_floating_sel():
                    anchored = Gimp.floating_sel_to_layer(item) or anchored
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "pasted": [self._layer_info(item) for item in layers],
                "anchored": anchored,
                "paste_into": bool(params.get("paste_into", False)),
            },
        }

    def _cmd_edit_paste_as_new_image(self, params):
        try:
            img = Gimp.edit_paste_as_new_image()
        except Exception as e:
            return {"status": "error", "message": f"Paste as new image failed: {e}"}
        if not img:
            return {"status": "error", "message": "Clipboard is empty"}
        display_id = self._display_image(img)
        return {
            "status": "success",
            "result": {
                "image_id": img.get_id(),
                "name": img.get_name(),
                "width": img.get_width(),
                "height": img.get_height(),
                "display_id": display_id,
            },
        }

    def _buffer_names(self):
        return list(Gimp.buffers_get_name_list(None) or [])

    def _cmd_buffer_copy(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        name = str(params.get("buffer_name") or "buffer")
        try:
            actual = Gimp.edit_named_copy([layer], name)
        except Exception as e:
            return {"status": "error", "message": f"Copy to buffer failed: {e}"}
        return {
            "status": "success",
            "result": {"buffer": actual, "layer_id": layer.get_id()},
        }

    def _cmd_buffer_paste(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        name = params.get("buffer_name")
        if not name:
            return {"status": "error", "message": "Missing 'buffer_name'"}
        if str(name) not in self._buffer_names():
            return {"status": "error", "message": f"Unknown buffer: {name}",
                    "available": self._buffer_names()}
        try:
            pasted = Gimp.edit_named_paste(layer, str(name), bool(params.get("paste_into", False)))
        except Exception as e:
            return {"status": "error", "message": f"Paste from buffer failed: {e}"}
        if not pasted:
            return {"status": "error", "message": f"Paste from buffer {name} produced no layer"}
        anchored = False
        if params.get("anchor", True) and pasted.is_floating_sel():
            anchored = bool(Gimp.floating_sel_to_layer(pasted))
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {"layer": self._layer_info(pasted), "buffer": name, "anchored": anchored},
        }

    def _cmd_buffer_list(self, params):
        names = self._buffer_names()
        prefix = params.get("filter")
        if prefix:
            names = [n for n in names if str(prefix).lower() in n.lower()]
        return {"status": "success", "result": {"count": len(names), "buffers": names}}

    def _cmd_buffer_rename(self, params):
        name = params.get("buffer_name")
        new_name = params.get("new_name")
        if not name or not new_name:
            return {"status": "error", "message": "Provide 'buffer_name' and 'new_name'"}
        if str(name) not in self._buffer_names():
            return {"status": "error", "message": f"Unknown buffer: {name}"}
        try:
            actual = Gimp.buffer_rename(str(name), str(new_name))
        except Exception as e:
            return {"status": "error", "message": f"Rename failed: {e}"}
        return {"status": "success", "result": {"renamed_to": actual}}

    def _cmd_buffer_delete(self, params):
        name = params.get("buffer_name")
        if not name:
            return {"status": "error", "message": "Missing 'buffer_name'"}
        if str(name) not in self._buffer_names():
            return {"status": "error", "message": f"Unknown buffer: {name}"}
        deleted = Gimp.buffer_delete(str(name))
        return {"status": "success", "result": {"deleted": bool(deleted), "buffer": name}}

    # Parasites -------------------------------------------------------------

    def _parasite_target(self, params):
        image_id = params.get("image_id")
        item_id = params.get("layer_id")
        if image_id is not None and item_id is not None:
            return None, {"status": "error", "message": "Provide either image_id or layer_id, not both"}
        if item_id is not None:
            try:
                item = Gimp.Item.get_by_id(int(item_id))
            except (TypeError, ValueError):
                return None, {"status": "error", "message": f"Invalid layer_id: {item_id!r}"}
            if not item:
                return None, {"status": "error", "message": f"Item {item_id} not found"}
            return item, None
        if image_id is None:
            return None, {"status": "error", "message": "Provide image_id or layer_id"}
        return self._resolve_image(params)

    def _parasite_payload(self, params):
        raw = b""
        if params.get("data_base64"):
            try:
                raw = base64.b64decode(str(params["data_base64"]), validate=True)
            except Exception as e:
                raise ValueError(f"Invalid data_base64: {e}")
        elif params.get("data") is not None:
            data = params["data"]
            if isinstance(data, str):
                raw = data.encode("utf-8")
            elif isinstance(data, list):
                try:
                    raw = bytes(int(v) & 0xFF for v in data)
                except (TypeError, ValueError):
                    raise ValueError("data list must contain integers")
            else:
                raise ValueError("data must be a string, an integer list, or use data_base64")
        # GI marshals parasite data as signed bytes (-128..127).
        return [b if b < 128 else b - 256 for b in raw], raw

    def _parasite_info(self, parasite):
        raw = bytes(v & 0xFF for v in (parasite.get_data() or []))
        flags = int(parasite.get_flags())
        info = {
            "name": parasite.get_name(),
            "flags": flags,
            "persistent": bool(flags & int(Gimp.PARASITE_PERSISTENT)),
            "undoable": bool(flags & int(Gimp.PARASITE_UNDOABLE)),
            "size": len(raw),
            "data": list(raw),
            "data_base64": base64.b64encode(raw).decode("ascii"),
        }
        try:
            info["data_text"] = raw.decode("utf-8")
        except UnicodeDecodeError:
            info["data_text"] = None
        return info

    def _cmd_parasite_set(self, params):
        target, err = self._parasite_target(params)
        if err:
            return err
        name = params.get("name")
        if not name:
            return {"status": "error", "message": "Missing 'name'"}
        try:
            payload, raw = self._parasite_payload(params)
        except ValueError as e:
            return {"status": "error", "message": str(e)}
        flags = 0
        if params.get("persistent", True):
            flags |= int(Gimp.PARASITE_PERSISTENT)
        if params.get("undoable", False):
            flags |= int(Gimp.PARASITE_UNDOABLE)
        parasite = Gimp.Parasite.new(str(name), flags, payload)
        if not parasite:
            return {"status": "error", "message": "Could not create the parasite"}
        attached = target.attach_parasite(parasite)
        stored = target.get_parasite(str(name))
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "attached": bool(attached),
                "size": len(raw),
                "parasite": self._parasite_info(stored) if stored else None,
            },
        }

    def _cmd_parasite_get(self, params):
        target, err = self._parasite_target(params)
        if err:
            return err
        name = params.get("name")
        if not name:
            return {"status": "error", "message": "Missing 'name'"}
        parasite = target.get_parasite(str(name))
        if not parasite:
            return {"status": "error", "message": f"Parasite {name} not found",
                    "available": list(target.get_parasite_list() or [])}
        return {"status": "success", "result": self._parasite_info(parasite)}

    def _cmd_parasite_list(self, params):
        target, err = self._parasite_target(params)
        if err:
            return err
        names = list(target.get_parasite_list() or [])
        return {"status": "success", "result": {"count": len(names), "parasites": names}}

    def _cmd_parasite_delete(self, params):
        target, err = self._parasite_target(params)
        if err:
            return err
        name = params.get("name")
        if not name:
            return {"status": "error", "message": "Missing 'name'"}
        if str(name) not in list(target.get_parasite_list() or []):
            return {"status": "error", "message": f"Parasite {name} not found",
                    "available": list(target.get_parasite_list() or [])}
        detached = target.detach_parasite(str(name))
        Gimp.displays_flush()
        return {"status": "success", "result": {"detached": bool(detached), "name": name}}

    # Colour management -----------------------------------------------------

    def _color_intent(self, value, default="PERCEPTUAL"):
        if value is None:
            value = default
        if isinstance(value, int):
            return value
        name = str(value).upper().replace("-", "_").replace(" ", "_")
        try:
            return int(getattr(Gimp.ColorRenderingIntent, name))
        except AttributeError:
            raise ValueError(
                f"Unknown intent {value}; use PERCEPTUAL, RELATIVE_COLORIMETRIC, "
                "SATURATION, or ABSOLUTE_COLORIMETRIC")

    def _builtin_profile(self, name):
        key = str(name).lower().replace("-", "").replace("_", "")
        if key in ("srgb", "rgbsrgb"):
            return Gimp.ColorProfile.new_rgb_srgb()
        if key == "adobe":
            return Gimp.ColorProfile.new_rgb_adobe()
        if key in ("linear", "srgblinear", "rgbsrgblinear"):
            return Gimp.ColorProfile.new_rgb_srgb_linear()
        raise ValueError("Unknown builtin profile; use srgb, adobe, or linear")

    def _color_profile_info(self, profile, include_icc=False):
        if profile is None:
            return None
        icc = Gimp.ColorProfile.get_icc_profile(profile) or b""
        info = {
            "label": Gimp.ColorProfile.get_label(profile),
            "description": Gimp.ColorProfile.get_description(profile),
            "icc_size": len(icc),
        }
        for field, getter in (("space", "get_space"), ("format", "get_format")):
            try:
                value = getattr(Gimp.ColorProfile, getter)(profile)
                info[field] = getattr(value, "name", str(value))
            except Exception:
                pass
        if include_icc:
            info["icc_base64"] = base64.b64encode(icc).decode("ascii")
        return info

    def _cmd_color_profile_get(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        include_icc = bool(params.get("include_icc", False))
        embedded = img.get_color_profile()
        effective = img.get_effective_color_profile()
        return {
            "status": "success",
            "result": {
                "image_id": img.get_id(),
                "embedded": self._color_profile_info(embedded, include_icc),
                "effective": self._color_profile_info(effective, include_icc),
            },
        }

    def _cmd_color_profile_set(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        try:
            if params.get("clear"):
                ok = img.set_color_profile(None)
            elif params.get("path"):
                path = str(params["path"])
                if not os.path.exists(path):
                    return {"status": "error", "message": f"File not found: {path}"}
                ok = img.set_color_profile_from_file(Gio.File.new_for_path(path))
            elif params.get("builtin"):
                ok = img.set_color_profile(self._builtin_profile(params["builtin"]))
            else:
                return {"status": "error", "message": "Provide 'path', 'builtin', or 'clear'"}
        except (ValueError, TypeError) as e:
            return {"status": "error", "message": str(e)}
        if not ok:
            return {"status": "error", "message": "Assigning the colour profile failed"}
        return {
            "status": "success",
            "result": {
                "assigned": True,
                "embedded": self._color_profile_info(img.get_color_profile()),
                "effective": self._color_profile_info(img.get_effective_color_profile()),
            },
        }

    def _cmd_color_profile_convert(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        try:
            intent = self._color_intent(params.get("intent"))
            bpc = bool(params.get("bpc", True))
            if params.get("path"):
                path = str(params["path"])
                if not os.path.exists(path):
                    return {"status": "error", "message": f"File not found: {path}"}
                ok = img.convert_color_profile_from_file(Gio.File.new_for_path(path), intent, bpc)
            elif params.get("builtin"):
                ok = img.convert_color_profile(self._builtin_profile(params["builtin"]), intent, bpc)
            else:
                return {"status": "error", "message": "Provide 'path' or 'builtin'"}
        except (ValueError, TypeError) as e:
            return {"status": "error", "message": str(e)}
        if not ok:
            return {"status": "error", "message": "Colour conversion failed"}
        return {
            "status": "success",
            "result": {
                "converted": True,
                "embedded": self._color_profile_info(img.get_color_profile()),
                "effective": self._color_profile_info(img.get_effective_color_profile()),
            },
        }

    def _cmd_color_profile_export(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        path = params.get("path")
        if not path:
            return {"status": "error", "message": "Missing 'path'"}
        profile = img.get_effective_color_profile() if params.get("effective", True) \
            else img.get_color_profile()
        if profile is None:
            return {"status": "error", "message": "Image has no embedded colour profile"}
        icc = Gimp.ColorProfile.get_icc_profile(profile) or b""
        if not icc:
            return {"status": "error", "message": "Profile has no ICC data"}
        with open(str(path), "wb") as fh:
            fh.write(icc)
        return {
            "status": "success",
            "result": {
                "path": str(path),
                "size": len(icc),
                "label": Gimp.ColorProfile.get_label(profile),
            },
        }

    def _cmd_simulation_get(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        intent = img.get_simulation_intent()
        return {
            "status": "success",
            "result": {
                "image_id": img.get_id(),
                "profile": self._color_profile_info(img.get_simulation_profile()),
                "intent": getattr(intent, "name", str(intent)),
                "bpc": bool(img.get_simulation_bpc()),
            },
        }

    def _cmd_simulation_set(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        try:
            if params.get("clear"):
                img.set_simulation_profile(None)
            elif params.get("path"):
                path = str(params["path"])
                if not os.path.exists(path):
                    return {"status": "error", "message": f"File not found: {path}"}
                img.set_simulation_profile_from_file(Gio.File.new_for_path(path))
            elif params.get("builtin"):
                img.set_simulation_profile(self._builtin_profile(params["builtin"]))
            if params.get("intent") is not None:
                img.set_simulation_intent(self._color_intent(params["intent"]))
            if params.get("bpc") is not None:
                img.set_simulation_bpc(bool(params["bpc"]))
        except (ValueError, TypeError) as e:
            return {"status": "error", "message": str(e)}
        intent = img.get_simulation_intent()
        return {
            "status": "success",
            "result": {
                "image_id": img.get_id(),
                "profile": self._color_profile_info(img.get_simulation_profile()),
                "intent": getattr(intent, "name", str(intent)),
                "bpc": bool(img.get_simulation_bpc()),
            },
        }

    # Link layers and floating selections ------------------------------------

    def _is_link_layer(self, layer):
        try:
            return bool(Gimp.Item.is_link_layer(layer))
        except Exception:
            return False

    def _cmd_link_layer_new(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        path = params.get("path")
        if not path:
            return {"status": "error", "message": "Missing 'path'"}
        path = os.path.abspath(os.path.expanduser(str(path)))
        if not os.path.exists(path):
            return {"status": "error", "message": f"File does not exist: {path}"}
        try:
            layer = Gimp.LinkLayer.new(img, Gio.File.new_for_path(path))
        except Exception as e:
            return {"status": "error", "message": f"Could not create the link layer: {e}"}
        if not layer:
            return {"status": "error", "message": f"Could not link {path} (unsupported file?)"}
        try:
            position = int(params.get("position", 0))
        except (TypeError, ValueError):
            return {"status": "error", "message": "position must be an integer"}
        img.insert_layer(layer, None, max(0, position))
        Gimp.displays_flush()
        result = self._layer_info(layer)
        result.update({"file": layer.get_file().get_path(),
                       "mime_type": layer.get_mime_type(),
                       "is_link_layer": True})
        return {"status": "success", "result": result}

    def _cmd_link_layer_get(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        if not self._is_link_layer(layer):
            return {"status": "error", "message": f"Layer {layer.get_id()} is not a link layer"}
        gfile = layer.get_file()
        path = gfile.get_path() if gfile else None
        return {
            "status": "success",
            "result": {
                "layer_id": layer.get_id(),
                "name": layer.get_name(),
                "file": path,
                "exists": bool(path and os.path.exists(path)),
                "mime_type": layer.get_mime_type(),
            },
        }

    def _cmd_link_layer_set_file(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        if not self._is_link_layer(layer):
            return {"status": "error", "message": f"Layer {layer.get_id()} is not a link layer"}
        path = params.get("path")
        if not path:
            return {"status": "error", "message": "Missing 'path'"}
        path = os.path.abspath(os.path.expanduser(str(path)))
        if not os.path.exists(path):
            return {"status": "error", "message": f"File does not exist: {path}"}
        ok = layer.set_file(Gio.File.new_for_path(path))
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "updated": bool(ok),
                "file": layer.get_file().get_path() if layer.get_file() else None,
                "mime_type": layer.get_mime_type(),
            },
        }

    def _cmd_floating_sel_get(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        floating = img.get_floating_sel()
        attached = img.floating_sel_attached_to()
        return {
            "status": "success",
            "result": {
                "image_id": img.get_id(),
                "floating": self._layer_info(floating) if floating else None,
                "attached_to": attached.get_id() if attached else None,
            },
        }

    def _cmd_floating_sel_anchor(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        if not layer.is_floating_sel():
            return {"status": "error",
                    "message": f"Layer {layer.get_id()} is not a floating selection"}
        ok = Gimp.floating_sel_anchor(layer)
        if not ok:
            return {"status": "error", "message": "Anchoring the floating selection failed"}
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {"anchored": True, "layer_id": layer.get_id(),
                       "name": layer.get_name()},
        }

    def _cmd_floating_sel_remove(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        if not layer.is_floating_sel():
            return {"status": "error",
                    "message": f"Layer {layer.get_id()} is not a floating selection"}
        layer_id = layer.get_id()
        ok = Gimp.floating_sel_remove(layer)
        if not ok:
            return {"status": "error", "message": "Removing the floating selection failed"}
        Gimp.displays_flush()
        return {"status": "success", "result": {"removed": True, "layer_id": layer_id}}

    # Colour adjustments and pixels -----------------------------------------

    def _histogram_channel(self, value, default="VALUE"):
        name = str(value if value is not None else default).upper().replace("-", "_")
        try:
            return getattr(Gimp.HistogramChannel, name)
        except AttributeError:
            channels = ", ".join(n for n in dir(Gimp.HistogramChannel) if n.isupper())
            raise ValueError(f"Unknown channel {value!r} (use {channels})")

    def _hue_range(self, value, default="ALL"):
        name = str(value if value is not None else default).upper().replace("-", "_")
        try:
            return getattr(Gimp.HueRange, name)
        except AttributeError:
            ranges = ", ".join(n for n in dir(Gimp.HueRange) if n.isupper())
            raise ValueError(f"Unknown hue range {value!r} (use {ranges})")

    def _transfer_mode(self, value, default="MIDTONES"):
        name = str(value if value is not None else default).upper().replace("-", "_")
        try:
            return getattr(Gimp.TransferMode, name)
        except AttributeError:
            modes = ", ".join(n for n in dir(Gimp.TransferMode) if n.isupper())
            raise ValueError(f"Unknown transfer mode {value!r} (use {modes})")

    def _cmd_levels(self, params):
        try:
            channel = int(self._histogram_channel(params.get("channel")))
            low_input = float(params.get("low_input", 0.0))
            high_input = float(params.get("high_input", 1.0))
            gamma = float(params.get("gamma", 1.0))
            low_output = float(params.get("low_output", 0.0))
            high_output = float(params.get("high_output", 1.0))
        except (TypeError, ValueError) as e:
            return {"status": "error", "message": str(e)}
        if not 0.0 <= low_input < high_input <= 1.0:
            return {"status": "error", "message": "low_input must be < high_input, both within 0.0-1.0"}
        if not 0.0 <= low_output <= high_output <= 1.0:
            return {"status": "error", "message": "low_output must be <= high_output, both within 0.0-1.0"}
        if gamma <= 0.0:
            return {"status": "error", "message": "gamma must be positive"}
        return self._color_op(params, "levels", lambda drawable: self._pdb_run(
            "gimp-drawable-levels",
            drawable=drawable,
            **{"channel": channel, "low-input": low_input, "high-input": high_input,
               "clamp-input": bool(params.get("clamp_input", True)), "gamma": gamma,
               "low-output": low_output, "high-output": high_output,
               "clamp-output": bool(params.get("clamp_output", True))},
        ))

    def _cmd_curves(self, params):
        try:
            channel = self._histogram_channel(params.get("channel"))
        except ValueError as e:
            return {"status": "error", "message": str(e)}
        points = params.get("points")
        values = params.get("values")
        if points is None and values is None:
            return {"status": "error", "message": "Provide 'points' (spline pairs) or 'values' (256 samples)"}
        if points is not None:
            if not isinstance(points, list):
                return {"status": "error", "message": "'points' must be a flat [x, y, x, y, …] list"}
            try:
                pts = [float(v) for v in points]
            except (TypeError, ValueError):
                return {"status": "error", "message": "points must contain numbers"}
            if len(pts) < 4 or len(pts) % 2:
                return {"status": "error", "message": "points must be x,y pairs (two pairs minimum)"}
            xs = pts[0::2]
            if any(b <= a for a, b in zip(xs, xs[1:])):
                return {"status": "error", "message": "points x values must increase"}
            if any(v < 0.0 or v > 1.0 for v in pts):
                return {"status": "error", "message": "points must be within 0.0-1.0"}
            return self._color_op(params, "curves", lambda d: d.curves_spline(channel, pts))
        if not isinstance(values, list) or len(values) != 256:
            return {"status": "error", "message": "'values' must be 256 numbers (0-255)"}
        try:
            samples = [max(0, min(255, int(v))) for v in values]
        except (TypeError, ValueError):
            return {"status": "error", "message": "'values' must contain numbers"}
        return self._color_op(params, "curves", lambda d: d.curves_explicit(channel, samples))

    def _cmd_hue_saturation(self, params):
        try:
            hue_range = int(self._hue_range(params.get("hue_range")))
            hue_offset = float(params.get("hue_offset", 0.0))
            lightness = float(params.get("lightness", 0.0))
            saturation = float(params.get("saturation", 0.0))
            overlap = float(params.get("overlap", 0.0))
        except (TypeError, ValueError) as e:
            return {"status": "error", "message": str(e)}
        for label, value in (("hue_offset", hue_offset), ("lightness", lightness),
                             ("saturation", saturation)):
            if not -100.0 <= value <= 100.0:
                return {"status": "error", "message": f"{label} must be between -100 and 100"}
        if not 0.0 <= overlap <= 1.0:
            return {"status": "error", "message": "overlap must be between 0.0 and 1.0"}
        return self._color_op(params, "hue_saturation", lambda drawable: self._pdb_run(
            "gimp-drawable-hue-saturation",
            drawable=drawable,
            **{"hue-range": hue_range, "hue-offset": hue_offset, "lightness": lightness,
               "saturation": saturation, "overlap": overlap},
        ))

    def _cmd_color_balance(self, params):
        try:
            transfer = int(self._transfer_mode(params.get("transfer_mode")))
            cyan_red = float(params.get("cyan_red", 0.0))
            magenta_green = float(params.get("magenta_green", 0.0))
            yellow_blue = float(params.get("yellow_blue", 0.0))
        except (TypeError, ValueError) as e:
            return {"status": "error", "message": str(e)}
        for label, value in (("cyan_red", cyan_red), ("magenta_green", magenta_green),
                             ("yellow_blue", yellow_blue)):
            if not -100.0 <= value <= 100.0:
                return {"status": "error", "message": f"{label} must be between -100 and 100"}
        return self._color_op(params, "color_balance", lambda drawable: self._pdb_run(
            "gimp-drawable-color-balance",
            drawable=drawable,
            **{"transfer-mode": transfer,
               "preserve-lum": bool(params.get("preserve_luminosity", True)),
               "cyan-red": cyan_red, "magenta-green": magenta_green,
               "yellow-blue": yellow_blue},
        ))

    def _cmd_equalize(self, params):
        return self._color_op(params, "equalize", lambda drawable: self._pdb_run(
            "gimp-drawable-equalize",
            drawable=drawable,
            **{"mask-only": bool(params.get("mask_only", False))},
        ))

    def _cmd_shadows_highlights(self, params):
        try:
            shadows = float(params.get("shadows", 0.0))
            highlights = float(params.get("highlights", 0.0))
            whitepoint = float(params.get("whitepoint", 0.0))
            radius = float(params.get("radius", 50.0))
            compress = float(params.get("compress", 50.0))
            shadows_ccorrect = float(params.get("shadows_ccorrect", 0.0))
            highlights_ccorrect = float(params.get("highlights_ccorrect", 0.0))
        except (TypeError, ValueError) as e:
            return {"status": "error", "message": str(e)}
        for label, value in (("shadows", shadows), ("highlights", highlights),
                             ("whitepoint", whitepoint), ("compress", compress),
                             ("shadows_ccorrect", shadows_ccorrect),
                             ("highlights_ccorrect", highlights_ccorrect)):
            if not 0.0 <= value <= 100.0:
                return {"status": "error", "message": f"{label} must be between 0 and 100"}
        if radius < 0.0:
            return {"status": "error", "message": "radius must not be negative"}
        return self._color_op(params, "shadows_highlights", lambda drawable: self._pdb_run(
            "gimp-drawable-shadows-highlights",
            drawable=drawable,
            **{"shadows": shadows, "highlights": highlights, "whitepoint": whitepoint,
               "radius": radius, "compress": compress,
               "shadows-ccorrect": shadows_ccorrect,
               "highlights-ccorrect": highlights_ccorrect},
        ))

    def _cmd_get_pixel(self, params):
        drawable, err = self._drawable_from(params)
        if err:
            return err
        try:
            x = int(params.get("x"))
            y = int(params.get("y"))
        except (TypeError, ValueError):
            return {"status": "error", "message": "x and y must be integers"}
        if not 0 <= x < drawable.get_width() or not 0 <= y < drawable.get_height():
            return {"status": "error",
                    "message": f"({x}, {y}) is outside the drawable ({drawable.get_width()}x{drawable.get_height()})"}
        try:
            res = self._pdb_run("gimp-drawable-get-pixel", drawable=drawable,
                                **{"x-coord": x, "y-coord": y})
            color = res.index(1)
        except Exception as e:
            return {"status": "error", "message": f"get_pixel failed: {e}"}
        return {
            "status": "success",
            "result": {"layer_id": drawable.get_id(), "x": x, "y": y,
                       "color": self._serialize_val(color)},
        }

    def _cmd_set_pixel(self, params):
        drawable, err = self._drawable_from(params)
        if err:
            return err
        try:
            x = int(params.get("x"))
            y = int(params.get("y"))
        except (TypeError, ValueError):
            return {"status": "error", "message": "x and y must be integers"}
        if "color" not in params:
            return {"status": "error", "message": "Missing 'color'"}
        try:
            color = self._parse_color(params["color"])
        except ValueError as e:
            return {"status": "error", "message": str(e)}
        if not 0 <= x < drawable.get_width() or not 0 <= y < drawable.get_height():
            return {"status": "error",
                    "message": f"({x}, {y}) is outside the drawable ({drawable.get_width()}x{drawable.get_height()})"}
        try:
            self._pdb_run("gimp-drawable-set-pixel", drawable=drawable,
                          **{"x-coord": x, "y-coord": y, "color": color})
        except Exception as e:
            return {"status": "error", "message": f"set_pixel failed: {e}"}
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {"layer_id": drawable.get_id(), "x": x, "y": y,
                       "color": self._serialize_val(color)},
        }

    def _cmd_histogram(self, params):
        drawable, err = self._drawable_from(params)
        if err:
            return err
        try:
            channel = int(self._histogram_channel(params.get("channel")))
            start = float(params.get("start", 0.0))
            end = float(params.get("end", 1.0))
        except (TypeError, ValueError) as e:
            return {"status": "error", "message": str(e)}
        if not 0.0 <= start < end <= 1.0:
            return {"status": "error", "message": "start must be < end, both within 0.0-1.0"}
        try:
            res = self._pdb_run("gimp-drawable-histogram", drawable=drawable,
                                **{"channel": channel, "start-range": start, "end-range": end})
        except Exception as e:
            return {"status": "error", "message": f"histogram failed: {e}"}
        mean, std_dev, median, pixels, count, percentile = (res.index(i) for i in range(1, 7))
        return {
            "status": "success",
            "result": {
                "layer_id": drawable.get_id(),
                "channel": getattr(self._histogram_channel(params.get("channel")), "name", None),
                "mean": mean, "std_dev": std_dev, "median": median,
                "pixels": pixels, "count": count, "percentile": percentile,
            },
        }

    # Colour adjustments end -------------------------------------------------

    # Paint fills ------------------------------------------------------------

    def _fill_type(self, value, default="FOREGROUND"):
        name = str(value if value is not None else default).upper().replace("-", "_")
        try:
            return getattr(Gimp.FillType, name)
        except AttributeError:
            types = ", ".join(n for n in dir(Gimp.FillType) if n.isupper())
            raise ValueError(f"Unknown fill type {value!r} (use {types})")

    def _gradient_type(self, value, default="LINEAR"):
        name = str(value if value is not None else default).upper().replace("-", "_")
        try:
            return getattr(Gimp.GradientType, name)
        except AttributeError:
            types = ", ".join(n for n in dir(Gimp.GradientType) if n.isupper())
            raise ValueError(f"Unknown gradient type {value!r} (use {types})")

    def _cmd_stroke_item(self, params):
        drawable, err = self._drawable_from(params)
        if err:
            return err
        item, err = self._layer_by_id(params.get("item_id") if params.get("item_id") is not None
                                      else params.get("path_id"))
        if err:
            return err
        try:
            ok = drawable.edit_stroke_item(item)
        except Exception as e:
            return {"status": "error", "message": f"stroke_item failed: {e}"}
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {"applied": bool(ok), "layer_id": drawable.get_id(),
                       "item_id": item.get_id()},
        }

    def _cmd_bucket_fill(self, params):
        drawable, err = self._drawable_from(params)
        if err:
            return err
        try:
            fill_type = self._fill_type(params.get("fill_type"))
        except ValueError as e:
            return {"status": "error", "message": str(e)}
        try:
            x = float(params.get("x", drawable.get_width() / 2.0))
            y = float(params.get("y", drawable.get_height() / 2.0))
        except (TypeError, ValueError):
            return {"status": "error", "message": "x and y must be numbers"}
        if not 0.0 <= x < drawable.get_width() or not 0.0 <= y < drawable.get_height():
            return {"status": "error",
                    "message": f"({x}, {y}) is outside the drawable "
                               f"({drawable.get_width()}x{drawable.get_height()})"}
        if drawable.has_alpha():
            try:
                seed = drawable.get_pixel(int(x), int(y)).get_rgba()
                if seed.alpha < 0.001:
                    return {"status": "error",
                            "message": "Seed pixel is transparent; GIMP's bucket fill does not fill "
                                       "fully transparent regions. Fill an opaque layer or select content first."}
            except Exception:
                pass
        try:
            ok = drawable.edit_bucket_fill(fill_type, x, y)
        except Exception as e:
            return {"status": "error", "message": f"bucket_fill failed: {e}"}
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {"applied": bool(ok), "layer_id": drawable.get_id(),
                       "x": x, "y": y, "fill_type": getattr(fill_type, "name", str(fill_type))},
        }

    def _cmd_gradient_fill(self, params):
        drawable, err = self._drawable_from(params)
        if err:
            return err
        try:
            gradient_type = self._gradient_type(params.get("gradient_type"))
            offset = float(params.get("offset", 0.0))
            max_depth = int(params.get("max_depth", 3))
            threshold = float(params.get("threshold", 0.2))
        except (TypeError, ValueError) as e:
            return {"status": "error", "message": str(e)}
        if not 0.0 <= offset <= 1.0:
            return {"status": "error", "message": "offset must be between 0.0 and 1.0"}
        if max_depth < 1:
            return {"status": "error", "message": "max_depth must be at least 1"}
        if not 0.0 <= threshold <= 1.0:
            return {"status": "error", "message": "threshold must be between 0.0 and 1.0"}
        coords = [params.get(key) for key in ("x1", "y1", "x2", "y2")]
        if any(value is not None for value in coords):
            if any(value is None for value in coords):
                return {"status": "error", "message": "Provide all of x1, y1, x2, y2 or none"}
            try:
                x1, y1, x2, y2 = (float(value) for value in coords)
            except (TypeError, ValueError):
                return {"status": "error", "message": "x1, y1, x2, y2 must be numbers"}
            if (x1, y1) == (x2, y2):
                return {"status": "error", "message": "The gradient endpoints must differ"}
        else:
            x1, y1 = 0.0, 0.0
            x2, y2 = float(drawable.get_width()), float(drawable.get_height())
        try:
            ok = drawable.edit_gradient_fill(
                gradient_type, offset,
                bool(params.get("supersample", False)), max_depth, threshold,
                bool(params.get("dither", True)), x1, y1, x2, y2)
        except Exception as e:
            return {"status": "error", "message": f"gradient_fill failed: {e}"}
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "applied": bool(ok), "layer_id": drawable.get_id(),
                "gradient_type": getattr(gradient_type, "name", str(gradient_type)),
                "x1": x1, "y1": y1, "x2": x2, "y2": y2, "offset": offset,
            },
        }

    # Vector layers ----------------------------------------------------------

    def _is_vector_layer(self, layer):
        try:
            return bool(Gimp.Item.is_vector_layer(layer))
        except Exception:
            return isinstance(layer, Gimp.VectorLayer)

    def _vector_info(self, layer):
        info = self._layer_info(layer)
        fill = layer.get_fill_color()
        stroke = layer.get_stroke_color()
        dash_ok, dashes = layer.get_stroke_dash_pattern()
        source_path = layer.get_path()
        stroke_unit = layer.get_stroke_width_unit()
        info.update({
            "is_vector_layer": True,
            "path_id": source_path.get_id() if source_path else None,
            "stroke_dash_offset": layer.get_stroke_dash_offset(),
            "stroke_width_unit": stroke_unit.get_name() if stroke_unit else None,
            "fill_enabled": bool(layer.get_enable_fill()),
            "fill_color": self._serialize_val(fill) if fill else None,
            "stroke_enabled": bool(layer.get_enable_stroke()),
            "stroke_color": self._serialize_val(stroke) if stroke else None,
            "stroke_width": layer.get_stroke_width(),
            "stroke_cap_style": getattr(layer.get_stroke_cap_style(), "name", str(layer.get_stroke_cap_style())),
            "stroke_join_style": getattr(layer.get_stroke_join_style(), "name", str(layer.get_stroke_join_style())),
            "stroke_miter_limit": layer.get_stroke_miter_limit(),
            "stroke_dash_pattern": list(dashes) if dash_ok else [],
        })
        pattern = layer.get_fill_pattern()
        info["fill_pattern"] = pattern.get_name() if pattern else None
        stroke_pattern = layer.get_stroke_pattern()
        info["stroke_pattern"] = stroke_pattern.get_name() if stroke_pattern else None
        return info

    def _vector_layer(self, layer_id):
        layer, err = self._layer_by_id(layer_id)
        if err:
            return None, err
        if not self._is_vector_layer(layer):
            return None, {"status": "error",
                          "message": f"Layer {layer.get_id()} is not a vector layer"}
        return layer, None

    def _cmd_vector_layer_new(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        path, err = self._path_of_image(img, params.get("path_id"))
        if err:
            return err
        try:
            layer = Gimp.VectorLayer.new(img, path)
        except Exception as e:
            return {"status": "error", "message": f"Could not create the vector layer: {e}"}
        if not layer:
            return {"status": "error", "message": "Could not create the vector layer from the path"}
        if params.get("name"):
            layer.set_name(str(params["name"]))
        try:
            position = int(params.get("position", 0))
        except (TypeError, ValueError):
            return {"status": "error", "message": "position must be an integer"}
        img.insert_layer(layer, None, max(0, position))
        Gimp.displays_flush()
        return {"status": "success", "result": self._vector_info(layer)}

    def _cmd_vector_layer_get(self, params):
        layer, err = self._vector_layer(params.get("layer_id"))
        if err:
            return err
        return {"status": "success", "result": self._vector_info(layer)}

    def _cmd_vector_layer_set_fill(self, params):
        layer, err = self._vector_layer(params.get("layer_id"))
        if err:
            return err
        changed = {}
        if params.get("color") is not None:
            try:
                color = self._parse_color(params["color"])
            except ValueError as e:
                return {"status": "error", "message": str(e)}
            if not layer.set_fill_color(color):
                return {"status": "error", "message": "Setting the fill colour failed"}
            changed["color"] = self._serialize_val(color)
        if params.get("enabled") is not None:
            layer.set_enable_fill(bool(params["enabled"]))
            changed["enabled"] = bool(params["enabled"])
        if not changed:
            return {"status": "error", "message": "Provide 'color' and/or 'enabled'"}
        layer.refresh()
        Gimp.displays_flush()
        return {"status": "success", "result": self._vector_info(layer)}

    def _cmd_vector_layer_set_stroke(self, params):
        layer, err = self._vector_layer(params.get("layer_id"))
        if err:
            return err
        changed = {}
        try:
            if params.get("color") is not None:
                color = self._parse_color(params["color"])
                if not layer.set_stroke_color(color):
                    return {"status": "error", "message": "Setting the stroke colour failed"}
                changed["color"] = self._serialize_val(color)
            if params.get("width") is not None:
                width = float(params["width"])
                if width < 0:
                    return {"status": "error", "message": "width must not be negative"}
                layer.set_stroke_width(width)
                changed["width"] = width
            if params.get("miter_limit") is not None:
                miter = float(params["miter_limit"])
                if miter <= 0:
                    return {"status": "error", "message": "miter_limit must be positive"}
                layer.set_stroke_miter_limit(miter)
                changed["miter_limit"] = miter
            if params.get("cap_style") is not None:
                name = str(params["cap_style"]).upper().replace("-", "_")
                try:
                    cap = getattr(Gimp.CapStyle, name)
                except AttributeError:
                    styles = ", ".join(n for n in dir(Gimp.CapStyle) if n.isupper())
                    return {"status": "error", "message": f"Unknown cap style {params['cap_style']!r} (use {styles})"}
                layer.set_stroke_cap_style(cap)
                changed["cap_style"] = cap.name
            if params.get("join_style") is not None:
                name = str(params["join_style"]).upper().replace("-", "_")
                try:
                    join = getattr(Gimp.JoinStyle, name)
                except AttributeError:
                    styles = ", ".join(n for n in dir(Gimp.JoinStyle) if n.isupper())
                    return {"status": "error", "message": f"Unknown join style {params['join_style']!r} (use {styles})"}
                layer.set_stroke_join_style(join)
                changed["join_style"] = join.name
            if params.get("dash_pattern") is not None:
                dashes = [float(value) for value in params["dash_pattern"]]
                if any(value < 0 for value in dashes):
                    return {"status": "error", "message": "dash_pattern values must not be negative"}
                layer.set_stroke_dash_pattern(dashes)
                changed["dash_pattern"] = dashes
            if params.get("dash_offset") is not None:
                offset = float(params["dash_offset"])
                if not layer.set_stroke_dash_offset(offset):
                    return {"status": "error", "message": "Setting the dash offset failed"}
                changed["dash_offset"] = layer.get_stroke_dash_offset()
            if params.get("width_unit") is not None:
                unit = self._unit(params["width_unit"])
                if not layer.set_stroke_width_unit(unit):
                    return {"status": "error", "message": "Setting the stroke width unit failed"}
                changed["width_unit"] = layer.get_stroke_width_unit().get_name()
            if params.get("enabled") is not None:
                layer.set_enable_stroke(bool(params["enabled"]))
                changed["enabled"] = bool(params["enabled"])
        except (TypeError, ValueError) as e:
            return {"status": "error", "message": f"Invalid stroke setting: {e}"}
        if not changed:
            return {"status": "error",
                    "message": "Provide color, width, enabled, cap_style, join_style, "
                               "miter_limit, dash_pattern, dash_offset, or width_unit"}
        layer.refresh()
        Gimp.displays_flush()
        return {"status": "success", "result": self._vector_info(layer)}

    def _cmd_vector_layer_refresh(self, params):
        layer, err = self._vector_layer(params.get("layer_id"))
        if err:
            return err
        ok = layer.refresh()
        Gimp.displays_flush()
        return {"status": "success", "result": {"refreshed": bool(ok), "layer_id": layer.get_id()}}

    # Paint tools ------------------------------------------------------------

    def _paint_strokes(self, params):
        strokes = params.get("strokes")
        if not isinstance(strokes, list):
            raise ValueError("'strokes' must be a flat [x1, y1, x2, y2, …] list")
        try:
            flat = [float(value) for value in strokes]
        except (TypeError, ValueError):
            raise ValueError("strokes must contain numbers")
        if len(flat) < 4 or len(flat) % 2:
            raise ValueError("strokes need at least two x,y points")
        return flat

    def _paint_enum(self, value, enum_cls, default, label):
        name = str(value if value is not None else default).upper().replace("-", "_")
        try:
            return getattr(enum_cls, name)
        except AttributeError:
            options = ", ".join(n for n in dir(enum_cls) if n.isupper())
            raise ValueError(f"Unknown {label} {value!r} (use {options})")

    def _cmd_paint(self, params):
        drawable, err = self._drawable_from(params)
        if err:
            return err
        tool = str(params.get("tool", "paintbrush")).lower().replace("-", "_")
        try:
            strokes = self._paint_strokes(params)
            method = self._paint_enum(params.get("method"), Gimp.PaintApplicationMode,
                                      "CONSTANT", "paint application mode")
            pressure = float(params.get("pressure", 0.5))
        except (TypeError, ValueError) as e:
            return {"status": "error", "message": str(e)}
        if not 0.0 <= pressure <= 1.0:
            return {"status": "error", "message": "pressure must be between 0.0 and 1.0"}
        try:
            if tool == "paintbrush":
                fade = float(params.get("fade_out", 0.0))
                gradient_length = float(params.get("gradient_length", 0.0))
                if not 0.0 <= fade <= 1.0:
                    return {"status": "error", "message": "fade_out must be between 0.0 and 1.0"}
                if gradient_length < 0.0:
                    return {"status": "error", "message": "gradient_length must not be negative"}
                ok = Gimp.paintbrush(drawable, fade, strokes, method, gradient_length)
            elif tool == "pencil":
                ok = Gimp.pencil(drawable, strokes)
            elif tool == "eraser":
                hardness = self._paint_enum(params.get("hardness"), Gimp.BrushApplicationMode,
                                            "HARD", "eraser hardness")
                ok = Gimp.eraser(drawable, strokes, hardness, method)
            elif tool == "airbrush":
                ok = Gimp.airbrush(drawable, pressure, strokes)
            elif tool == "smudge":
                ok = Gimp.smudge(drawable, pressure, strokes)
            elif tool == "convolve":
                convolve_type = self._paint_enum(params.get("convolve_type"), Gimp.ConvolveType,
                                                 "BLUR", "convolve type")
                ok = Gimp.convolve(drawable, pressure, convolve_type, strokes)
            elif tool in ("clone", "heal"):
                src_id = params.get("src_layer_id")
                if src_id is None:
                    return {"status": "error",
                            "message": f"{tool} needs 'src_layer_id' (the source drawable)"}
                src, err = self._drawable_from({"layer_id": src_id})
                if err:
                    return err
                try:
                    src_x = float(params.get("src_x", 0.0))
                    src_y = float(params.get("src_y", 0.0))
                except (TypeError, ValueError):
                    return {"status": "error", "message": "src_x and src_y must be numbers"}
                if tool == "clone":
                    clone_type = self._paint_enum(params.get("clone_type"), Gimp.CloneType,
                                                  "IMAGE", "clone type")
                    ok = Gimp.clone(drawable, src, clone_type, src_x, src_y, strokes)
                else:
                    ok = Gimp.heal(drawable, src, src_x, src_y, strokes)
            else:
                return {"status": "error",
                        "message": f"Unknown paint tool {tool!r}; use paintbrush, pencil, eraser, "
                                   "airbrush, smudge, convolve, clone, or heal"}
        except ValueError as e:
            return {"status": "error", "message": str(e)}
        except Exception as e:
            return {"status": "error", "message": f"{tool} failed: {e}"}
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {"applied": bool(ok), "tool": tool, "layer_id": drawable.get_id(),
                       "points": len(strokes) // 2},
        }

    # UI surface -------------------------------------------------------------

    def _cmd_progress(self, params):
        action = str(params.get("action", "")).lower()
        try:
            if action == "init":
                text = params.get("text")
                if not text:
                    return {"status": "error", "message": "progress init needs 'text'"}
                return {"status": "success", "result": {"initialized": bool(Gimp.progress_init(str(text)))}}
            if action == "update":
                fraction = float(params.get("fraction"))
                if not 0.0 <= fraction <= 1.0:
                    return {"status": "error", "message": "fraction must be between 0.0 and 1.0"}
                return {"status": "success", "result": {"updated": bool(Gimp.progress_update(fraction))}}
            if action == "pulse":
                return {"status": "success", "result": {"pulsed": bool(Gimp.progress_pulse())}}
            if action == "text":
                text = params.get("text")
                if text is None:
                    return {"status": "error", "message": "progress text needs 'text'"}
                return {"status": "success", "result": {"text_set": bool(Gimp.progress_set_text(str(text)))}}
            if action == "end":
                return {"status": "success", "result": {"ended": bool(Gimp.progress_end())}}
        except (TypeError, ValueError):
            return {"status": "error", "message": "fraction and text must be valid values"}
        return {"status": "error",
                "message": f"Unknown progress action {action!r}; use init, update, pulse, text, or end"}

    def _cmd_message(self, params):
        text = params.get("text")
        if not text:
            return {"status": "error", "message": "Missing 'text'"}
        try:
            delivered = Gimp.message(str(text))
        except Exception as e:
            return {"status": "error", "message": f"Message failed: {e}"}
        return {"status": "success", "result": {"delivered": bool(delivered)}}

    def _cmd_message_handler(self, params):
        if params.get("handler") is None:
            current = Gimp.message_get_handler()
            return {"status": "success",
                    "result": {"handler": getattr(current, "name", str(current))}}
        name = str(params["handler"]).upper().replace("-", "_")
        try:
            handler = getattr(Gimp.MessageHandlerType, name)
        except AttributeError:
            options = ", ".join(n for n in dir(Gimp.MessageHandlerType) if n.isupper())
            return {"status": "error", "message": f"Unknown message handler {params['handler']!r} (use {options})"}
        Gimp.message_set_handler(handler)
        current = Gimp.message_get_handler()
        return {"status": "success",
                "result": {"handler": getattr(current, "name", str(current))}}

    def _cmd_display_present(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        display_ids = list(self._displays.get(img.get_id()) or [])
        if not display_ids:
            return {"status": "error",
                    "message": f"Image {img.get_id()} has no display in this session "
                               "(headless sessions create none)"}
        display = Gimp.Display.get_by_id(display_ids[-1])
        if not display:
            return {"status": "error", "message": f"Display {display_ids[-1]} is gone"}
        ok = display.present()
        return {"status": "success",
                "result": {"presented": bool(ok), "display_id": display_ids[-1]}}

    def _cmd_list_help_topics(self, params):
        names = [
            name
            for name in Gimp.get_pdb().query_procedures("", "", "", "", "", "", "", "")
            if name == "gimp-help" or name.startswith("gimp-help-")
        ]
        topics = sorted(name[len("gimp-help-"):] if name != "gimp-help" else "main" for name in names)
        return {"status": "success", "result": {"topics": topics, "count": len(topics)}}

    # Resource management ----------------------------------------------------

    _RESOURCE_CLASSES = {
        "palette": lambda: Gimp.Palette,
        "brush": lambda: Gimp.Brush,
        "gradient": lambda: Gimp.Gradient,
        "pattern": lambda: Gimp.Pattern,
        "font": lambda: Gimp.Font,
    }

    def _resource_kind(self, kind):
        key = str(kind or "").lower()
        if key not in self._RESOURCE_CLASSES:
            options = ", ".join(sorted(self._RESOURCE_CLASSES))
            raise ValueError(f"Unknown resource kind {kind!r} (use {options})")
        return key, self._RESOURCE_CLASSES[key]()

    def _find_resource(self, kind, name):
        key, cls = self._resource_kind(kind)
        getter = getattr(cls, "get_by_name", None)
        if getter is None:
            return None, {"status": "error", "message": f"{key} resources cannot be looked up by name"}
        resource = getter(str(name))
        if not resource:
            return None, {"status": "error", "message": f"{key} {name!r} not found"}
        return resource, None

    _PALETTE_EXPORTERS = {
        "css": "gimp-palette-export-css",
        "java": "gimp-palette-export-java",
        "php": "gimp-palette-export-php",
        "python": "gimp-palette-export-python",
        "text": "gimp-palette-export-text",
    }

    def _cmd_set_palette_columns(self, params):
        try:
            palette = self._palette(params.get("palette"))
        except ValueError as e:
            return {"status": "error", "message": str(e)}
        if params.get("columns") is None:
            return {"status": "error", "message": "Missing 'columns'"}
        try:
            columns = int(params["columns"])
        except (TypeError, ValueError):
            return {"status": "error", "message": "columns must be an integer"}
        if columns < 1:
            return {"status": "error", "message": "columns must be positive"}
        if not palette.set_columns(columns):
            return {"status": "error",
                    "message": f"Cannot set columns on palette {palette.get_name()!r} "
                               "(built-in palettes are read-only)"}
        return {"status": "success",
                "result": {"name": palette.get_name(), "columns": palette.get_columns()}}

    def _cmd_export_palette(self, params):
        try:
            palette = self._palette(params.get("palette"))
        except ValueError as e:
            return {"status": "error", "message": str(e)}
        fmt = str(params.get("format", "") or "").lower()
        if fmt not in self._PALETTE_EXPORTERS:
            return {"status": "error",
                    "message": f"Unknown palette format {fmt!r} "
                               f"(use {', '.join(sorted(self._PALETTE_EXPORTERS))})"}
        path = params.get("path")
        if not isinstance(path, str) or not path:
            return {"status": "error", "message": "Missing 'path'"}
        path = os.path.abspath(path)
        directory = os.path.dirname(path)
        if not os.path.isdir(directory):
            return {"status": "error", "message": f"Directory does not exist: {directory}"}
        if os.path.isdir(path):
            return {"status": "error", "message": f"'{path}' is a directory"}
        previous = Gimp.context_get_palette()
        try:
            if not Gimp.context_set_palette(palette):
                return {"status": "error",
                        "message": f"Could not activate palette {palette.get_name()!r}"}
            try:
                self._pdb_run(self._PALETTE_EXPORTERS[fmt],
                              **{"run-mode": Gimp.RunMode.NONINTERACTIVE,
                                 "dirname": Gio.File.new_for_path(directory),
                                 "string": os.path.basename(path)})
            except RuntimeError as e:
                return {"status": "error", "message": f"Palette export failed: {e}"}
        finally:
            if previous is not None:
                Gimp.context_set_palette(previous)
        if not os.path.isfile(path):
            return {"status": "error", "message": f"The exporter wrote no file at {path}"}
        return {"status": "success",
                "result": {"palette": palette.get_name(), "format": fmt, "path": path,
                           "bytes": os.path.getsize(path)}}

    def _cmd_palette_create(self, params):
        name = params.get("name")
        if not name:
            return {"status": "error", "message": "Missing 'name'"}
        try:
            palette = Gimp.Palette.new(str(name))
        except Exception as e:
            return {"status": "error", "message": f"Could not create the palette: {e}"}
        if not palette:
            return {"status": "error", "message": "Could not create the palette"}
        return {
            "status": "success",
            "result": {"name": palette.get_name(), "color_count": palette.get_color_count(),
                       "requested_name": str(name)},
        }

    def _cmd_palette_rename(self, params):
        name = params.get("name")
        new_name = params.get("new_name")
        if not name or not new_name:
            return {"status": "error", "message": "Provide 'name' and 'new_name'"}
        palette, err = self._find_resource("palette", name)
        if err:
            return err
        if not palette.rename(str(new_name)):
            return {"status": "error",
                    "message": f"Cannot rename palette {name!r} (it may be read-only)"}
        return {"status": "success", "result": {"name": palette.get_name()}}

    def _cmd_palette_delete(self, params):
        name = params.get("name")
        if not name:
            return {"status": "error", "message": "Missing 'name'"}
        palette, err = self._find_resource("palette", name)
        if err:
            return err
        if not palette.delete():
            return {"status": "error",
                    "message": f"Cannot delete palette {name!r} (it may be read-only)"}
        return {"status": "success", "result": {"deleted": True, "name": name}}

    def _cmd_resource_rename(self, params):
        kind = params.get("kind")
        name = params.get("name")
        new_name = params.get("new_name")
        if not name or not new_name:
            return {"status": "error", "message": "Provide 'name' and 'new_name'"}
        try:
            resource, err = self._find_resource(kind, name)
        except ValueError as e:
            return {"status": "error", "message": str(e)}
        if err:
            return err
        if not resource.rename(str(new_name)):
            return {"status": "error",
                    "message": f"Cannot rename {kind} {name!r} (built-in resources are read-only)"}
        return {"status": "success", "result": {"kind": str(kind).lower(),
                                                "name": resource.get_name()}}

    def _cmd_resource_delete(self, params):
        kind = params.get("kind")
        name = params.get("name")
        if not name:
            return {"status": "error", "message": "Missing 'name'"}
        try:
            resource, err = self._find_resource(kind, name)
        except ValueError as e:
            return {"status": "error", "message": str(e)}
        if err:
            return err
        if not resource.delete():
            return {"status": "error",
                    "message": f"Cannot delete {kind} {name!r} (built-in resources are read-only)"}
        return {"status": "success", "result": {"kind": str(kind).lower(),
                                                "name": name, "deleted": True}}

    # Layer helpers ----------------------------------------------------------

    def _cmd_layer_from_visible(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        try:
            layer = Gimp.Layer.new_from_visible(img, img, params.get("name"))
        except Exception as e:
            return {"status": "error", "message": f"Could not build a layer from the visible image: {e}"}
        if not layer:
            return {"status": "error", "message": "Could not build a layer from the visible image"}
        try:
            position = int(params.get("position", 0))
        except (TypeError, ValueError):
            return {"status": "error", "message": "position must be an integer"}
        img.insert_layer(layer, None, max(0, position))
        Gimp.displays_flush()
        return {"status": "success", "result": self._layer_info(layer)}

    def _cmd_layer_from_drawable(self, params):
        drawable, err = self._drawable_from(params)
        if err:
            return err
        dest = drawable.get_image()
        if params.get("image_id") is not None:
            dest, err = self._resolve_image(params)
            if err:
                return err
        try:
            layer = Gimp.Layer.new_from_drawable(drawable, dest)
        except Exception as e:
            return {"status": "error", "message": f"Could not copy the drawable into a layer: {e}"}
        if not layer:
            return {"status": "error", "message": "Could not copy the drawable into a layer"}
        try:
            position = int(params.get("position", 0))
        except (TypeError, ValueError):
            return {"status": "error", "message": "position must be an integer"}
        dest.insert_layer(layer, None, max(0, position))
        if params.get("name"):
            layer.set_name(str(params["name"]))
        Gimp.displays_flush()
        return {"status": "success", "result": self._layer_info(layer)}

    def _cmd_layer_thumbnail(self, params):
        drawable, err = self._drawable_from(params)
        if err:
            return err
        try:
            width = int(params.get("width", 64))
            height = int(params.get("height", 64))
        except (TypeError, ValueError):
            return {"status": "error", "message": "width and height must be integers"}
        if width <= 0 or height <= 0:
            return {"status": "error", "message": "width and height must be positive"}
        alpha_name = str(params.get("alpha", "KEEP_ALPHA")).upper()
        try:
            alpha = getattr(Gimp.PixbufTransparency, alpha_name)
        except AttributeError:
            values = ", ".join(n for n in dir(Gimp.PixbufTransparency) if n.isupper())
            return {"status": "error", "message": f"Unknown alpha mode {alpha_name!r} (use {values})"}
        try:
            pixbuf = drawable.get_thumbnail(width, height, alpha)
            if pixbuf is None:
                return {"status": "error", "message": "Could not build a layer thumbnail"}
            data = self._pixbuf_png(pixbuf)
        except Exception as e:
            return {"status": "error", "message": f"Layer thumbnail failed: {e}"}
        return {
            "status": "success",
            "result": {
                "layer_id": drawable.get_id(),
                "width": pixbuf.get_width(),
                "height": pixbuf.get_height(),
                "bytes": len(data),
                "format": "png",
                "png_base64": base64.b64encode(data).decode("ascii"),
            },
        }

    def _cmd_layer_bounds(self, params):
        drawable, err = self._drawable_from(params)
        if err:
            return err
        offs = drawable.get_offsets()
        try:
            offset_x = int(offs[1])
            offset_y = int(offs[2]) if len(offs) > 2 else 0
        except (TypeError, IndexError):
            offset_x, offset_y = 0, 0
        result = {
            "layer_id": drawable.get_id(),
            "width": drawable.get_width(),
            "height": drawable.get_height(),
            "offset_x": offset_x,
            "offset_y": offset_y,
        }
        try:
            bounds = drawable.mask_bounds()
            if bounds:
                non_empty, x1, y1, x2, y2 = (list(bounds) + [False, 0, 0, 0, 0])[:5]
                result["content_bounds"] = {"non_empty": bool(non_empty), "x1": x1, "y1": y1,
                                            "x2": x2, "y2": y2}
        except Exception:
            pass
        return {"status": "success", "result": result}

    def _cmd_selection_translate(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        try:
            offx = int(params.get("offx"))
            offy = int(params.get("offy"))
        except (TypeError, ValueError):
            return {"status": "error", "message": "offx and offy must be integers"}
        try:
            ok = Gimp.Selection.translate(img, offx, offy)
        except Exception as e:
            return {"status": "error", "message": f"Selection translate failed: {e}"}
        non_empty, x1, y1, x2, y2 = self._selection_bounds(img)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {"translated": bool(ok), "non_empty": non_empty,
                       "bounds": [x1, y1, x2, y2] if non_empty else None},
        }

    def _cmd_align_layer(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        img = layer.get_image()
        horizontal = str(params.get("horizontal", "none")).lower()
        vertical = str(params.get("vertical", "none")).lower()
        if horizontal not in ("none", "left", "center", "right"):
            return {"status": "error", "message": "horizontal must be none, left, center, or right"}
        if vertical not in ("none", "top", "middle", "bottom"):
            return {"status": "error", "message": "vertical must be none, top, middle, or bottom"}
        current = layer.get_offsets()
        offset_x = current[1] if isinstance(current, tuple) else 0
        offset_y = current[2] if isinstance(current, tuple) and len(current) > 2 else 0
        if horizontal == "left":
            offset_x = 0
        elif horizontal == "center":
            offset_x = (img.get_width() - layer.get_width()) // 2
        elif horizontal == "right":
            offset_x = img.get_width() - layer.get_width()
        if vertical == "top":
            offset_y = 0
        elif vertical == "middle":
            offset_y = (img.get_height() - layer.get_height()) // 2
        elif vertical == "bottom":
            offset_y = img.get_height() - layer.get_height()
        layer.set_offsets(offset_x, offset_y)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {"layer_id": layer.get_id(), "offset_x": offset_x, "offset_y": offset_y},
        }

    # Context options --------------------------------------------------------

    def _context_enum(self, value, enum_cls, label):
        name = str(value).upper().replace("-", "_").replace(" ", "_")
        try:
            return getattr(enum_cls, name)
        except AttributeError:
            options = ", ".join(n for n in dir(enum_cls) if n.isupper())
            raise ValueError(f"Unknown {label} {value!r} (use {options})")

    def _cmd_paint_method(self, params):
        changed = {}
        if params.get("method") is not None:
            listing = Gimp.context_list_paint_methods()
            available = list(listing[1]) if isinstance(listing, tuple) and len(listing) > 1 else list(listing or [])
            method = str(params["method"])
            if method not in available:
                return {"status": "error",
                        "message": f"Unknown paint method {method!r} (use {', '.join(available)})"}
            if not Gimp.context_set_paint_method(method):
                return {"status": "error", "message": f"Could not set paint method {method}"}
            changed["method"] = Gimp.context_get_paint_method()
        if params.get("stroke_method") is not None:
            try:
                stroke = self._context_enum(params["stroke_method"], Gimp.StrokeMethod,
                                            "stroke method")
            except ValueError as e:
                return {"status": "error", "message": str(e)}
            if not Gimp.context_set_stroke_method(stroke):
                return {"status": "error", "message": "Could not set the stroke method"}
            changed["stroke_method"] = self._enum_name(Gimp.context_get_stroke_method())
        return {
            "status": "success",
            "result": {
                "method": Gimp.context_get_paint_method(),
                "stroke_method": self._enum_name(Gimp.context_get_stroke_method()),
                "changed": changed,
            },
        }

    def _cmd_line_dash(self, params):
        changed = {}
        try:
            if params.get("pattern") is not None:
                pattern = [float(value) for value in params["pattern"]]
                if any(value < 0 for value in pattern):
                    return {"status": "error", "message": "dash pattern values must not be negative"}
                if not Gimp.context_set_line_dash_pattern(pattern):
                    return {"status": "error", "message": "Could not set the dash pattern"}
                changed["pattern"] = pattern
            if params.get("offset") is not None:
                offset = float(params["offset"])
                if offset < 0:
                    return {"status": "error", "message": "dash offset must not be negative"}
                if not Gimp.context_set_line_dash_offset(offset):
                    return {"status": "error", "message": "Could not set the dash offset"}
                changed["offset"] = offset
        except (TypeError, ValueError):
            return {"status": "error", "message": "pattern must be numbers and offset a number"}
        dash = Gimp.context_get_line_dash_pattern()
        dashes = list(dash[1]) if isinstance(dash, tuple) and len(dash) > 1 else list(dash or [])
        return {
            "status": "success",
            "result": {"pattern": dashes, "offset": Gimp.context_get_line_dash_offset(),
                       "changed": changed},
        }

    def _cmd_transform_options(self, params):
        changed = {}
        try:
            if params.get("direction") is not None:
                direction = self._context_enum(params["direction"], Gimp.TransformDirection,
                                               "transform direction")
                if not Gimp.context_set_transform_direction(direction):
                    return {"status": "error", "message": "Could not set the transform direction"}
                changed["direction"] = direction.name
            if params.get("resize") is not None:
                resize = self._context_enum(params["resize"], Gimp.TransformResize,
                                            "transform resize")
                if not Gimp.context_set_transform_resize(resize):
                    return {"status": "error", "message": "Could not set the transform resize mode"}
                changed["resize"] = resize.name
        except ValueError as e:
            return {"status": "error", "message": str(e)}
        direction = Gimp.context_get_transform_direction()
        resize = Gimp.context_get_transform_resize()
        return {
            "status": "success",
            "result": {"direction": getattr(direction, "name", str(direction)),
                       "resize": getattr(resize, "name", str(resize)), "changed": changed},
        }

    def _cmd_dynamics(self, params):
        changed = {}
        try:
            if params.get("enabled") is not None:
                Gimp.context_enable_dynamics(bool(params["enabled"]))
                changed["enabled"] = bool(params["enabled"])
            if params.get("emulate") is not None:
                Gimp.context_set_emulate_brush_dynamics(bool(params["emulate"]))
                changed["emulate"] = bool(params["emulate"])
            if params.get("name") is not None:
                names = list(Gimp.dynamics_get_name_list() or [])
                if str(params["name"]) not in names:
                    return {"status": "error",
                            "message": f"Unknown dynamics {params['name']!r}; use gimp_list_resources for names"}
                Gimp.context_set_dynamics_name(str(params["name"]))
                changed["name"] = str(params["name"])
            if params.get("fade_length") is not None:
                length = float(params["fade_length"])
                if length < 0:
                    return {"status": "error", "message": "fade_length must not be negative"}
                Gimp.context_set_paint_fade_length(length)
                changed["fade_length"] = length
            if params.get("fade_repeat") is not None:
                repeat = self._context_enum(params["fade_repeat"], Gimp.RepeatMode, "repeat mode")
                Gimp.context_set_paint_fade_repeat(repeat)
                changed["fade_repeat"] = repeat.name
        except (TypeError, ValueError) as e:
            return {"status": "error", "message": str(e)}
        repeat = Gimp.context_get_paint_fade_repeat()
        return {
            "status": "success",
            "result": {
                "enabled": bool(Gimp.context_are_dynamics_enabled()),
                "emulate": bool(Gimp.context_get_emulate_brush_dynamics()),
                "name": Gimp.context_get_dynamics_name(),
                "fade_length": Gimp.context_get_paint_fade_length(),
                "fade_repeat": getattr(repeat, "name", str(repeat)),
                "changed": changed,
            },
        }

    # Item transforms ---------------------------------------------------------

    def _apply_item_transform(self, params, apply, label):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        if not Gimp.Selection.is_empty(layer.get_image()):
            return {"status": "error",
                    "message": f"Clear the selection first: GIMP would {label} it as a floating selection."}
        try:
            transformed = apply(layer)
        except Exception as e:
            return {"status": "error", "message": f"{label.capitalize()} failed: {e}"}
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "transformed": True,
                "layer_id": layer.get_id(),
                "result_item_id": transformed.get_id() if transformed is not None else None,
            },
        }

    def _cmd_transform_shear(self, params):
        direction = str(params.get("shear_type", "HORIZONTAL")).upper()
        try:
            orientation = getattr(Gimp.OrientationType, direction)
        except AttributeError:
            return {"status": "error", "message": "shear_type must be HORIZONTAL or VERTICAL"}
        try:
            magnitude = float(params.get("magnitude"))
        except (TypeError, ValueError):
            return {"status": "error", "message": "magnitude must be a number"}
        return self._apply_item_transform(
            params, lambda layer: layer.transform_shear(orientation, magnitude), "shear")

    def _cmd_transform_matrix(self, params):
        coeffs = params.get("coeffs")
        if not isinstance(coeffs, list) or len(coeffs) != 9:
            return {"status": "error",
                    "message": "coeffs must be 9 numbers: [0,0], [0,1], [0,2], [1,0], [1,1], [1,2], [2,0], [2,1], [2,2]"}
        try:
            values = [float(value) for value in coeffs]
        except (TypeError, ValueError):
            return {"status": "error", "message": "coeffs must contain numbers"}
        return self._apply_item_transform(
            params, lambda layer: layer.transform_matrix(*values), "matrix transform")

    def _cmd_transform_2d(self, params):
        try:
            values = [float(params.get(key)) for key in
                      ("source_x", "source_y", "scale_x", "scale_y", "angle", "dest_x", "dest_y")]
        except (TypeError, ValueError):
            return {"status": "error",
                    "message": "source_x, source_y, scale_x, scale_y, angle, dest_x, dest_y must be numbers"}
        if values[2] == 0.0 or values[3] == 0.0:
            return {"status": "error", "message": "scale_x and scale_y must not be zero"}
        return self._apply_item_transform(
            params, lambda layer: layer.transform_2d(*values), "2D transform")

    def _cmd_transform_perspective(self, params):
        corners = params.get("corners")
        if not isinstance(corners, list) or len(corners) != 8:
            return {"status": "error",
                    "message": "corners must be 8 numbers: x0,y0, x1,y1, x2,y2, x3,y3"}
        try:
            values = [float(value) for value in corners]
        except (TypeError, ValueError):
            return {"status": "error", "message": "corners must contain numbers"}
        return self._apply_item_transform(
            params, lambda layer: layer.transform_perspective(*values), "perspective transform")

    def _cmd_set_tattoo(self, params):
        item_id = params.get("layer_id")
        if item_id is None:
            item_id = params.get("item_id")
        try:
            item = Gimp.Item.get_by_id(int(item_id))
        except (TypeError, ValueError):
            return {"status": "error", "message": f"Invalid item id: {item_id!r}"}
        if not item:
            return {"status": "error", "message": f"Item {item_id} not found"}
        try:
            tattoo = int(params.get("tattoo"))
        except (TypeError, ValueError):
            return {"status": "error", "message": "tattoo must be a positive integer"}
        if tattoo <= 0:
            return {"status": "error", "message": "tattoo must be a positive integer"}
        if not item.set_tattoo(tattoo):
            return {"status": "error", "message": "Could not set the tattoo"}
        return {"status": "success", "result": {"item_id": item.get_id(), "tattoo": item.get_tattoo()}}

    # Selection helpers and dithering ----------------------------------------

    def _cmd_selection_sharpen(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        if Gimp.Selection.is_empty(img):
            return {"status": "error", "message": "Selection is empty"}
        try:
            self._pdb_run("gimp-selection-sharpen", image=img)
        except Exception as e:
            return {"status": "error", "message": f"Selection sharpen failed: {e}"}
        Gimp.displays_flush()
        return {"status": "success", "result": {"sharpened": True, "image_id": img.get_id()}}

    def _cmd_selection_flood(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        if Gimp.Selection.is_empty(img):
            return {"status": "error", "message": "Selection is empty"}
        try:
            self._pdb_run("gimp-selection-flood", image=img)
        except Exception as e:
            return {"status": "error", "message": f"Selection flood failed: {e}"}
        Gimp.displays_flush()
        return {"status": "success", "result": {"flooded": True, "image_id": img.get_id()}}

    def _cmd_set_dither_matrix(self, params):
        try:
            width = int(params.get("width", 0))
            height = int(params.get("height", 0))
        except (TypeError, ValueError):
            return {"status": "error", "message": "width and height must be integers"}
        matrix = params.get("matrix") or []
        if width == 0 or height == 0:
            if matrix:
                return {"status": "error",
                        "message": "matrix must be empty when width or height is 0 (reset)"}
            data = b""
            values = []
        else:
            if width < 1 or height < 1:
                return {"status": "error", "message": "width and height must not be negative"}
            if not isinstance(matrix, list) or len(matrix) != width * height:
                return {"status": "error",
                        "message": f"matrix needs width*height ({width * height}) values"}
            try:
                values = [int(value) for value in matrix]
            except (TypeError, ValueError):
                return {"status": "error", "message": "matrix values must be integers"}
            if any(value < 1 or value > 255 for value in values):
                return {"status": "error", "message": "matrix values must be between 1 and 255"}
            data = bytes(values)
        try:
            self._pdb_run("gimp-image-convert-set-dither-matrix", width=width, height=height,
                          matrix=GLib.Bytes.new(data))
        except Exception as e:
            return {"status": "error", "message": f"Could not set the dither matrix: {e}"}
        return {
            "status": "success",
            "result": {"width": width, "height": height, "values": len(values),
                       "reset": width == 0 or height == 0},
        }

    # Text extras and channel attributes -------------------------------------

    def _channel_by_id(self, channel_id):
        if channel_id is None:
            return None, {"status": "error", "message": "Missing 'channel_id'"}
        try:
            channel = Gimp.Item.get_by_id(int(channel_id))
        except (TypeError, ValueError):
            return None, {"status": "error", "message": f"Invalid channel_id: {channel_id!r}"}
        if not channel or not hasattr(channel, "get_show_masked"):
            return None, {"status": "error", "message": f"Channel {channel_id} not found"}
        return channel, None

    def _cmd_text_set_advanced(self, params):
        layer, err = self._text_layer(params.get("layer_id"))
        if err:
            return err
        changed = {}
        try:
            if params.get("hint_style") is not None:
                style = self._context_enum(params["hint_style"], Gimp.TextHintStyle, "hint style")
                if not layer.set_hint_style(style):
                    return {"status": "error", "message": "Could not set the hint style"}
                changed["hint_style"] = style.name
            if params.get("outline_dash_offset") is not None:
                offset = float(params["outline_dash_offset"])
                if offset < 0:
                    return {"status": "error", "message": "outline_dash_offset must not be negative"}
                layer.set_outline_dash_offset(offset)
                changed["outline_dash_offset"] = offset
            if params.get("outline_direction") is not None:
                direction = self._context_enum(params["outline_direction"],
                                               Gimp.TextOutlineDirection, "outline direction")
                if not layer.set_outline_direction(direction):
                    return {"status": "error", "message": "Could not set the outline direction"}
                changed["outline_direction"] = direction.name
        except (TypeError, ValueError) as e:
            return {"status": "error", "message": str(e)}
        if not changed:
            return {"status": "error",
                    "message": "Provide hint_style, outline_dash_offset, and/or outline_direction"}
        Gimp.displays_flush()
        result = self._text_info(layer, layer.get_image())
        result["changed"] = changed
        return {"status": "success", "result": result}

    def _cmd_channel_info(self, params):
        channel, err = self._channel_by_id(params.get("channel_id"))
        if err:
            return err
        try:
            width = int(params.get("width", 32))
            height = int(params.get("height", 32))
        except (TypeError, ValueError):
            return {"status": "error", "message": "width and height must be integers"}
        if width <= 0 or height <= 0:
            return {"status": "error", "message": "width and height must be positive"}
        result = self._channel_info(channel)
        try:
            pixbuf = channel.get_thumbnail(width, height, Gimp.PixbufTransparency.KEEP_ALPHA)
            if pixbuf is not None:
                result["thumbnail"] = {
                    "width": pixbuf.get_width(), "height": pixbuf.get_height(),
                    "png_base64": base64.b64encode(self._pixbuf_png(pixbuf)).decode("ascii"),
                }
        except Exception:
            pass
        return {"status": "success", "result": result}

    def _cmd_set_channel_color_tag(self, params):
        channel, err = self._channel_by_id(params.get("channel_id"))
        if err:
            return err
        try:
            tag = self._context_enum(params.get("tag"), Gimp.ColorTag, "color tag")
        except ValueError as e:
            return {"status": "error", "message": str(e)}
        if not channel.set_color_tag(tag):
            return {"status": "error", "message": "Could not set the channel color tag"}
        return {"status": "success",
                "result": {"channel_id": channel.get_id(), "color_tag": tag.name}}

    def _cmd_set_layer_color_tag(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        try:
            tag = self._context_enum(params.get("tag"), Gimp.ColorTag, "color tag")
        except ValueError as e:
            return {"status": "error", "message": str(e)}
        if not layer.set_color_tag(tag):
            return {"status": "error", "message": "Could not set the layer color tag"}
        return {"status": "success", "result": {"layer_id": layer.get_id(), "color_tag": tag.name}}

    # Layer modes and colour picking -----------------------------------------

    def _cmd_set_layer_mode(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        changed = {}
        try:
            if params.get("mode") is not None:
                mode = self._context_enum(params["mode"], Gimp.LayerMode, "blend mode")
                if not layer.set_mode(mode):
                    return {"status": "error", "message": "Could not set the blend mode"}
                changed["mode"] = mode.name
            if params.get("composite_mode") is not None:
                composite = self._context_enum(params["composite_mode"],
                                               Gimp.LayerCompositeMode, "composite mode")
                if not layer.set_composite_mode(composite):
                    return {"status": "error", "message": "Could not set the composite mode"}
                changed["composite_mode"] = composite.name
            if params.get("composite_space") is not None:
                space = self._context_enum(params["composite_space"],
                                           Gimp.LayerColorSpace, "composite color space")
                if not layer.set_composite_space(space):
                    return {"status": "error", "message": "Could not set the composite color space"}
                changed["composite_space"] = space.name
            if params.get("blend_space") is not None:
                space = self._context_enum(params["blend_space"],
                                           Gimp.LayerColorSpace, "blend color space")
                if not layer.set_blend_space(space):
                    return {"status": "error", "message": "Could not set the blend color space"}
                changed["blend_space"] = space.name
        except ValueError as e:
            return {"status": "error", "message": str(e)}
        if not changed:
            return {"status": "error",
                    "message": "Provide mode, composite_mode, composite_space, and/or blend_space"}
        Gimp.displays_flush()
        result = self._layer_info(layer)
        result["changed"] = changed
        return {"status": "success", "result": result}

    def _cmd_pick_color(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        try:
            x = float(params.get("x"))
            y = float(params.get("y"))
            radius = float(params.get("average_radius", 0.0))
        except (TypeError, ValueError):
            return {"status": "error", "message": "x, y, and average_radius must be numbers"}
        if not 0.0 <= x < img.get_width() or not 0.0 <= y < img.get_height():
            return {"status": "error",
                    "message": f"({x}, {y}) is outside the image ({img.get_width()}x{img.get_height()})"}
        if radius < 0.0:
            return {"status": "error", "message": "average_radius must not be negative"}
        if params.get("layer_id") is not None:
            drawable, err = self._drawable_from(params)
            if err:
                return err
            drawables = [drawable]
        else:
            drawables = list(img.get_selected_layers()) or list(img.get_layers()[:1])
            if not drawables:
                return {"status": "error", "message": "Image has no layers to sample from"}
        try:
            ok, color = img.pick_color(
                drawables, x, y, bool(params.get("sample_merged", True)),
                bool(params.get("sample_average", False)), radius)
        except Exception as e:
            return {"status": "error", "message": f"pick_color failed: {e}"}
        if not ok:
            return {"status": "error", "message": "Could not pick a color at that position"}
        return {
            "status": "success",
            "result": {"x": x, "y": y, "color": self._serialize_val(color),
                       "sample_merged": bool(params.get("sample_merged", True))},
        }

    # Context save/restore and selected items ---------------------------------

    def _cmd_context_save(self, params):
        snapshot = self._context_snapshot()
        for key, getter in (("brush_angle", "context_get_brush_angle"),
                            ("brush_aspect", "context_get_brush_aspect"),
                            ("brush_force", "context_get_brush_force")):
            method = getattr(Gimp, getter, None)
            if method is not None:
                try:
                    snapshot[key] = method()
                except Exception:
                    pass
        snapshot["paint_method"] = Gimp.context_get_paint_method()
        snapshot["dynamics_enabled"] = bool(Gimp.context_are_dynamics_enabled())
        snapshot["emulate_dynamics"] = bool(Gimp.context_get_emulate_brush_dynamics())
        snapshot["fade_length"] = Gimp.context_get_paint_fade_length()
        snapshot["fade_repeat"] = self._enum_name(Gimp.context_get_paint_fade_repeat())
        snapshot["transform_direction"] = self._enum_name(Gimp.context_get_transform_direction())
        snapshot["transform_resize"] = self._enum_name(Gimp.context_get_transform_resize())
        dash = Gimp.context_get_line_dash_pattern()
        snapshot["line_dash"] = list(dash[1]) if isinstance(dash, tuple) and len(dash) > 1 else list(dash or [])
        snapshot["line_dash_offset"] = Gimp.context_get_line_dash_offset()
        return {"status": "success", "result": snapshot}

    def _cmd_context_restore(self, params):
        state = params.get("state")
        if not isinstance(state, dict):
            return {"status": "error", "message": "'state' must be an object from gimp_context_save"}
        applied, errors = [], []

        def attempt(label, action):
            try:
                result = action()
                if result is False:
                    errors.append(f"{label}: rejected by GIMP")
                else:
                    applied.append(label)
            except Exception as e:
                errors.append(f"{label}: {e}")

        def color(value):
            return self._parse_color(value)

        if state.get("foreground") is not None:
            attempt("foreground", lambda: Gimp.context_set_foreground(color(state["foreground"])))
        if state.get("background") is not None:
            attempt("background", lambda: Gimp.context_set_background(color(state["background"])))
        for key in ("brush", "pattern", "gradient", "palette", "font"):
            if state.get(key):
                def apply_resource(key=key):
                    outcome = self._cmd_set_resource({"type": key, "name": str(state[key])})
                    if outcome.get("status") != "success":
                        raise RuntimeError(outcome.get("message", "rejected"))
                    return True
                attempt(key, apply_resource)
        if state.get("dynamics"):
            attempt("dynamics", lambda: Gimp.context_set_dynamics_name(str(state["dynamics"])))
        for key, setter in (("brush_size", "context_set_brush_size"),
                            ("brush_hardness", "context_set_brush_hardness"),
                            ("brush_spacing", "context_set_brush_spacing"),
                            ("brush_angle", "context_set_brush_angle"),
                            ("brush_aspect", "context_set_brush_aspect"),
                            ("brush_force", "context_set_brush_force"),
                            ("line_width", "context_set_line_width"),
                            ("line_miter_limit", "context_set_line_miter_limit"),
                            ("sample_threshold", "context_set_sample_threshold"),
                            ("line_dash_offset", "context_set_line_dash_offset")):
            if state.get(key) is not None:
                attempt(key, lambda key=key, setter=setter: getattr(Gimp, setter)(float(state[key])))
        if state.get("line_cap"):
            attempt("line_cap", lambda: Gimp.context_set_line_cap_style(
                self._context_enum(state["line_cap"], Gimp.CapStyle, "line cap style")))
        if state.get("line_join"):
            attempt("line_join", lambda: Gimp.context_set_line_join_style(
                self._context_enum(state["line_join"], Gimp.JoinStyle, "line join style")))
        if state.get("sample_criterion"):
            attempt("sample_criterion", lambda: Gimp.context_set_sample_criterion(
                self._context_enum(state["sample_criterion"], Gimp.SelectCriterion, "sample criterion")))
        if state.get("interpolation"):
            attempt("interpolation", lambda: Gimp.context_set_interpolation(
                self._context_enum(state["interpolation"], Gimp.InterpolationType, "interpolation")))
        if state.get("transform_direction"):
            attempt("transform_direction", lambda: Gimp.context_set_transform_direction(
                self._context_enum(state["transform_direction"], Gimp.TransformDirection, "transform direction")))
        if state.get("transform_resize"):
            attempt("transform_resize", lambda: Gimp.context_set_transform_resize(
                self._context_enum(state["transform_resize"], Gimp.TransformResize, "transform resize")))
        for key, setter in (("sample_merged", "context_set_sample_merged"),
                            ("sample_transparent", "context_set_sample_transparent"),
                            ("antialias", "context_set_antialias"),
                            ("feather", "context_set_feather")):
            if state.get(key) is not None:
                attempt(key, lambda key=key, setter=setter: getattr(Gimp, setter)(bool(state[key])))
        if state.get("feather_radius") is not None:
            attempt("feather_radius", lambda: Gimp.context_set_feather_radius(
                float(state["feather_radius"]), float(state["feather_radius"])))
        if state.get("paint_method"):
            attempt("paint_method", lambda: Gimp.context_set_paint_method(str(state["paint_method"])))
        if state.get("dynamics_enabled") is not None:
            attempt("dynamics_enabled", lambda: Gimp.context_enable_dynamics(bool(state["dynamics_enabled"])))
        if state.get("emulate_dynamics") is not None:
            attempt("emulate_dynamics", lambda: Gimp.context_set_emulate_brush_dynamics(
                bool(state["emulate_dynamics"])))
        if state.get("fade_length") is not None:
            attempt("fade_length", lambda: Gimp.context_set_paint_fade_length(float(state["fade_length"])))
        if state.get("fade_repeat"):
            attempt("fade_repeat", lambda: Gimp.context_set_paint_fade_repeat(
                self._context_enum(state["fade_repeat"], Gimp.RepeatMode, "repeat mode")))
        if isinstance(state.get("line_dash"), list):
            attempt("line_dash", lambda: Gimp.context_set_line_dash_pattern(
                [float(value) for value in state["line_dash"]]))
        Gimp.displays_flush()
        payload = {"applied": applied, "errors": errors}
        if errors:
            return {"status": "error", "message": "Partial restore: " + "; ".join(errors),
                    "result": payload}
        return {"status": "success", "result": payload}

    def _cmd_selected_items_get(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err

        def ids(items):
            return [item.get_id() for item in (items or [])]

        return {
            "status": "success",
            "result": {
                "image_id": img.get_id(),
                "layers": ids(img.get_selected_layers()),
                "channels": ids(img.get_selected_channels()),
                "paths": ids(img.get_selected_paths()),
                "drawables": ids(img.get_selected_drawables()),
            },
        }

    def _cmd_selected_items_set(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        changed = {}
        for key, setter in (("channel_ids", "set_selected_channels"),
                            ("path_ids", "set_selected_paths")):
            if params.get(key) is None:
                continue
            values = params[key]
            if not isinstance(values, list):
                return {"status": "error", "message": f"'{key}' must be a list of ids"}
            items = []
            for value in values:
                try:
                    item = Gimp.Item.get_by_id(int(value))
                except (TypeError, ValueError):
                    return {"status": "error", "message": f"Invalid id in {key}: {value!r}"}
                if not item:
                    return {"status": "error", "message": f"Item {value} not found"}
                owner = item.get_image()
                if not owner or owner.get_id() != img.get_id():
                    return {"status": "error", "message": f"Item {value} does not belong to image {img.get_id()}"}
                items.append(item)
            if not getattr(img, setter)(items):
                return {"status": "error", "message": f"GIMP rejected the new {key}"}
            changed[key] = [item.get_id() for item in items]
        if not changed:
            return {"status": "error", "message": "Provide 'channel_ids' and/or 'path_ids'"}
        Gimp.displays_flush()
        result = self._cmd_selected_items_get({"image_id": img.get_id()})["result"]
        result["changed"] = changed
        return {"status": "success", "result": result}

    # Metadata ---------------------------------------------------------------

    def _metadata_tags(self, meta):
        def names(getter):
            try:
                return sorted(str(tag) for tag in (getattr(meta, getter)() or []))
            except Exception:
                return []
        return {
            "has_exif": bool(meta.has_exif()),
            "has_iptc": bool(meta.has_iptc()),
            "exif_tags": names("get_exif_tags"),
            "iptc_tags": names("get_iptc_tags"),
            "xmp_tags": names("get_xmp_tags"),
        }

    def _cmd_metadata_get(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        meta = img.get_metadata()
        if meta is None:
            return {"status": "error", "message": "Image has no metadata"}
        if params.get("tag"):
            tag = str(params["tag"])
            if not meta.has_tag(tag):
                return {"status": "error", "message": f"Metadata tag {tag!r} not found"}
            value = meta.get_tag_string(tag)
            result = {"tag": tag, "value": value}
            try:
                result["type"] = meta.get_tag_type(tag)
            except Exception:
                pass
            return {"status": "success", "result": result}
        result = self._metadata_tags(meta)
        result["xml"] = meta.serialize() if params.get("include_xml", True) else None
        return {"status": "success", "result": result}

    def _cmd_metadata_save(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        path = params.get("path")
        if not path:
            return {"status": "error", "message": "Missing 'path'"}
        meta = img.get_metadata()
        if meta is None:
            return {"status": "error", "message": "Image has no metadata"}
        try:
            xml = meta.serialize()
        except Exception as e:
            return {"status": "error", "message": f"Could not serialize metadata: {e}"}
        path = os.path.abspath(os.path.expanduser(str(path)))
        parent = os.path.dirname(path)
        if parent and not os.path.exists(parent):
            os.makedirs(parent, exist_ok=True)
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(xml)
        except OSError as e:
            return {"status": "error", "message": f"Could not write {path}: {e}"}
        return {"status": "success", "result": {"path": path, "bytes": len(xml.encode("utf-8"))}}

    def _cmd_metadata_load(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        path = params.get("path")
        if not path:
            return {"status": "error", "message": "Missing 'path'"}
        path = os.path.abspath(os.path.expanduser(str(path)))
        if not os.path.exists(path):
            return {"status": "error", "message": f"File not found: {path}"}
        try:
            with open(path, encoding="utf-8") as handle:
                xml = handle.read()
            if "<metadata" not in xml:
                return {"status": "error",
                        "message": f"Not a metadata XML document: {path} (expected GIMP serialize output)"}
            meta = Gimp.Metadata.deserialize(xml)
        except Exception as e:
            return {"status": "error", "message": f"Could not parse metadata: {e}"}
        if meta is None:
            return {"status": "error", "message": "Could not deserialize metadata"}
        try:
            img.set_metadata(meta)
        except Exception as e:
            return {"status": "error", "message": f"Could not apply metadata: {e}"}
        current = img.get_metadata()
        result = self._metadata_tags(current) if current is not None else {"has_exif": False, "has_iptc": False}
        result["loaded_from"] = path
        return {"status": "success", "result": result}

    def _cmd_metadata_set_tag(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        tag = params.get("tag")
        value = params.get("value")
        if not tag or value is None:
            return {"status": "error", "message": "Provide 'tag' and 'value'"}
        meta = img.get_metadata()
        if meta is None:
            return {"status": "error", "message": "Image has no metadata"}
        kind = str(params.get("kind", "string")).lower()
        try:
            if kind == "long":
                ok = meta.set_tag_long(str(tag), int(value))
            elif kind in ("string", "text"):
                ok = meta.set_tag_string(str(tag), str(value))
            else:
                return {"status": "error", "message": "kind must be 'string' or 'long'"}
        except Exception as e:
            return {"status": "error", "message": f"Could not set tag {tag}: {e}"}
        if not ok:
            return {"status": "error",
                    "message": f"GIMP rejected tag {tag!r} (unknown tag or invalid value)"}
        img.set_metadata(meta)
        return {"status": "success",
                "result": {"tag": str(tag), "value": meta.get_tag_string(str(tag)), "kind": kind}}

    def _cmd_metadata_clear_tag(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        tag = params.get("tag")
        if not tag:
            return {"status": "error", "message": "Missing 'tag'"}
        meta = img.get_metadata()
        if meta is None:
            return {"status": "error", "message": "Image has no metadata"}
        if not meta.has_tag(str(tag)):
            return {"status": "error", "message": f"Metadata tag {tag!r} not found"}
        try:
            meta.clear_tag(str(tag))
        except Exception as e:
            return {"status": "error", "message": f"Could not clear tag {tag}: {e}"}
        img.set_metadata(meta)
        return {"status": "success", "result": {"tag": str(tag), "cleared": True}}

    # Guide move and layer mask access ---------------------------------------

    def _cmd_move_guide(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        guide_id = params.get("guide_id")
        if guide_id is None:
            return {"status": "error", "message": "Missing 'guide_id'"}
        try:
            guide_id = int(guide_id)
        except (TypeError, ValueError):
            return {"status": "error", "message": "guide_id must be an integer"}
        if guide_id not in self._guide_ids(img):
            return {"status": "error", "message": f"Guide {guide_id} not found in image {img.get_id()}"}
        try:
            position = int(params.get("position"))
        except (TypeError, ValueError):
            return {"status": "error", "message": "position must be an integer"}
        orientation = self._enum_name(img.get_guide_orientation(guide_id))
        if not img.delete_guide(guide_id):
            return {"status": "error", "message": f"Could not remove guide {guide_id}"}
        if orientation == "HORIZONTAL":
            new_id = img.add_hguide(position)
        elif orientation == "VERTICAL":
            new_id = img.add_vguide(position)
        else:
            return {"status": "error", "message": f"Unknown guide orientation {orientation}"}
        if not new_id:
            return {"status": "error", "message": "Could not add the moved guide"}
        Gimp.displays_flush()
        info = self._guide_info(img, new_id)
        info["previous_id"] = guide_id
        return {"status": "success", "result": info}

    def _cmd_get_layer_mask(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        mask = layer.get_mask() if hasattr(layer, "get_mask") else None
        if mask is None:
            return {"status": "error", "message": f"Layer {layer.get_id()} has no mask"}
        result = {
            "layer_id": layer.get_id(),
            "mask_id": mask.get_id(),
            "width": mask.get_width(),
            "height": mask.get_height(),
            "visible": mask.get_visible(),
            "edit_mask": layer.get_edit_mask(),
            "show_mask": layer.get_show_mask(),
        }
        try:
            pixbuf = mask.get_thumbnail(32, 32, Gimp.PixbufTransparency.KEEP_ALPHA)
            if pixbuf is not None:
                result["thumbnail"] = {
                    "width": pixbuf.get_width(), "height": pixbuf.get_height(),
                    "png_base64": base64.b64encode(self._pixbuf_png(pixbuf)).decode("ascii"),
                }
        except Exception:
            pass
        return {"status": "success", "result": result}

    def _cmd_resource_refresh(self, params):
        refresh = {
            "brush": Gimp.brushes_refresh,
            "pattern": Gimp.patterns_refresh,
            "gradient": Gimp.gradients_refresh,
            "palette": Gimp.palettes_refresh,
            "font": Gimp.fonts_refresh,
            "dynamics": Gimp.dynamics_refresh,
        }
        kind = params.get("kind")
        if kind is None:
            results = {}
            for name, fn in refresh.items():
                try:
                    results[name] = bool(fn())
                except Exception as e:
                    results[name] = f"error: {e}"
            return {"status": "success", "result": {"refreshed": results}}
        key = str(kind).lower()
        if key not in refresh:
            return {"status": "error",
                    "message": f"Unknown resource kind {kind!r} (use {', '.join(sorted(refresh))})"}
        try:
            ok = bool(refresh[key]())
        except Exception as e:
            return {"status": "error", "message": f"Could not refresh {key}: {e}"}
        return {"status": "success", "result": {"kind": key, "refreshed": ok}}

    def _cmd_copy_visible(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        try:
            non_empty = Gimp.edit_copy_visible(img)
        except Exception as e:
            return {"status": "error", "message": f"Copy visible failed: {e}"}
        if not non_empty:
            return {"status": "error", "message": "The visible projection is empty"}
        return {"status": "success", "result": {"image_id": img.get_id(), "copied": True}}

    def _cmd_copy_visible_to_buffer(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        name = params.get("name")
        if not isinstance(name, str) or not name:
            return {"status": "error", "message": "Missing 'name'"}
        try:
            actual = Gimp.edit_named_copy_visible(img, name)
        except Exception as e:
            return {"status": "error", "message": f"Copy visible to buffer failed: {e}"}
        if not actual:
            return {"status": "error", "message": "The visible projection is empty"}
        return {"status": "success", "result": {"buffer": actual, "image_id": img.get_id()}}

    def _cmd_pick_layer(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        try:
            x = int(params.get("x"))
            y = int(params.get("y"))
        except (TypeError, ValueError):
            return {"status": "error", "message": "x and y must be integers"}
        if not 0 <= x < img.get_width() or not 0 <= y < img.get_height():
            return {"status": "error",
                    "message": f"({x}, {y}) is outside the image ({img.get_width()}x{img.get_height()})"}
        layer = img.pick_correlate_layer(x, y)
        if layer is None:
            return {"status": "error", "message": f"No layer is visible at ({x}, {y})"}
        info = self._layer_info(layer)
        info["picked_at"] = {"x": x, "y": y}
        return {"status": "success", "result": info}

    def _cmd_item_info(self, params):
        item_id = params.get("item_id")
        if item_id is None:
            item_id = params.get("layer_id")
        if item_id is None:
            return {"status": "error", "message": "Missing 'item_id'"}
        try:
            item = Gimp.Item.get_by_id(int(item_id))
        except (TypeError, ValueError):
            return {"status": "error", "message": f"Invalid item_id: {item_id!r}"}
        if not item:
            return {"status": "error", "message": f"Item {item_id} not found"}
        info = {
            "id": item.get_id(),
            "name": item.get_name(),
            "type": item.__class__.__name__,
            "visible": item.get_visible(),
        }
        image = item.get_image()
        info["image_id"] = image.get_id() if image else None
        parent = item.get_parent()
        info["parent_id"] = parent.get_id() if parent is not None else None
        if image is not None:
            try:
                info["position"] = int(image.get_item_position(item))
            except Exception:
                pass
        if hasattr(item, "get_children"):
            try:
                info["children"] = [child.get_id() for child in item.get_children()]
            except Exception:
                pass
        for lock in ("alpha", "content", "position", "visibility"):
            getter = getattr(item, f"get_lock_{lock}", None)
            if getter is not None:
                try:
                    info[f"lock_{lock}"] = bool(getter())
                except Exception:
                    pass
        for field, getter in (("color_tag", "get_color_tag"), ("tattoo", "get_tattoo")):
            method = getattr(item, getter, None)
            if method is not None:
                try:
                    value = method()
                    info[field] = self._enum_name(value) if field == "color_tag" else value
                except Exception:
                    pass
        try:
            info["parasites"] = list(item.get_parasite_list() or [])
        except Exception:
            info["parasites"] = []
        for field, getter in (("width", "get_width"), ("height", "get_height")):
            method = getattr(item, getter, None)
            if method is not None:
                try:
                    info[field] = method()
                except Exception:
                    pass
        return {"status": "success", "result": info}

    def _cmd_color_out_of_gamut(self, params):
        try:
            intent = self._color_intent(params.get("intent"))
        except ValueError as e:
            return {"status": "error", "message": str(e)}
        if params.get("color") is not None:
            try:
                color = self._parse_color(params["color"])
            except ValueError as e:
                return {"status": "error", "message": str(e)}
            source = "explicit"
            profile = None
        elif params.get("image_id") is not None:
            img, err = self._resolve_image(params)
            if err:
                return err
            try:
                x = float(params.get("x"))
                y = float(params.get("y"))
            except (TypeError, ValueError):
                return {"status": "error", "message": "x and y must be numbers"}
            if not 0.0 <= x < img.get_width() or not 0.0 <= y < img.get_height():
                return {"status": "error",
                        "message": f"({x}, {y}) is outside the image ({img.get_width()}x{img.get_height()})"}
            drawables = list(img.get_selected_layers()) or list(img.get_layers()[:1])
            if not drawables:
                return {"status": "error", "message": "Image has no layers to sample from"}
            try:
                ok, color = img.pick_color(drawables, x, y, True, False, 0.0)
            except Exception as e:
                return {"status": "error", "message": f"pick_color failed: {e}"}
            if not ok:
                return {"status": "error", "message": "Could not pick a color at that position"}
            profile = img.get_effective_color_profile()
            source = "pixel"
        else:
            return {"status": "error", "message": "Provide 'color' or 'image_id' with x and y"}
        if params.get("profile_path"):
            path = os.path.abspath(os.path.expanduser(str(params["profile_path"])))
            if not os.path.exists(path):
                return {"status": "error", "message": f"File not found: {path}"}
            try:
                profile = Gimp.ColorProfile.new_from_file(Gio.File.new_for_path(path))
            except Exception as e:
                return {"status": "error", "message": f"Could not load profile: {e}"}
            if profile is None:
                return {"status": "error", "message": f"Unrecognised profile: {path}"}
        if profile is None:
            return {"status": "error",
                    "message": "No profile to test against; pass 'profile_path' or sample an image"}
        try:
            space = profile.get_space(intent)
            out_of_gamut = bool(Gimp.color_is_out_of_gamut(color, space))
            self_gamut = bool(Gimp.color_is_out_of_self_gamut(color))
        except Exception as e:
            return {"status": "error", "message": f"Gamut check failed: {e}"}
        return {
            "status": "success",
            "result": {
                "color": self._serialize_val(color),
                "profile": self._color_profile_info(profile),
                "intent": self._enum_name(Gimp.ColorRenderingIntent(intent)),
                "out_of_gamut": out_of_gamut,
                "out_of_self_gamut": self_gamut,
                "source": source,
            },
        }

    def _cmd_rasterize_text_layer(self, params):
        layer, err = self._layer_by_id(params.get("layer_id"))
        if err:
            return err
        img = layer.get_image()
        if not isinstance(layer, Gimp.TextLayer):
            return {"status": "error", "message": f"Layer {layer.get_id()} is not a text layer"}
        name = layer.get_name()
        opacity = layer.get_opacity()
        mode = layer.get_mode()
        visible = layer.get_visible()
        layers = img.get_layers()
        index = next((i for i, item in enumerate(layers) if item.get_id() == layer.get_id()), None)
        if index is None:
            return {"status": "error", "message": "Could not locate the text layer in the stack"}
        carrier = Gimp.Layer.new(img, "raster", img.get_width(), img.get_height(),
                                 Gimp.ImageType.RGBA_IMAGE, opacity, mode)
        if not carrier:
            return {"status": "error", "message": "Could not create the raster carrier layer"}
        carrier.set_visible(visible)
        img.insert_layer(carrier, None, index + 1)
        try:
            merged = img.merge_down(layer, Gimp.MergeType.CLIP_TO_IMAGE)
        except Exception as e:
            return {"status": "error", "message": f"Rasterizing failed: {e}"}
        if not merged:
            return {"status": "error", "message": "Rasterizing produced no layer"}
        merged.set_name(name)
        Gimp.displays_flush()
        info = self._layer_info(merged)
        info["rasterized"] = True
        info["replaced_layer_id"] = layer.get_id()
        return {"status": "success", "result": info}

    def _cmd_select_polygon(self, params):
        image_id = params.get("image_id")
        if image_id is None:
            return {"status": "error", "message": "Missing 'image_id'"}
        img = self._get_open_image(int(image_id))
        if not img:
            return {"status": "error", "message": f"Image {image_id} not found"}

        points = params.get("points")
        if not isinstance(points, (list, tuple)):
            return {"status": "error", "message": "Missing or invalid 'points'"}
        try:
            if points and all(isinstance(p, (list, tuple)) for p in points):
                flat = []
                for point in points:
                    if len(point) != 2:
                        raise ValueError("each point must be [x, y]")
                    flat.extend((float(point[0]), float(point[1])))
            else:
                flat = [float(value) for value in points]
        except (TypeError, ValueError) as e:
            return {"status": "error", "message": f"Invalid polygon points: {e}"}
        if len(flat) < 6 or len(flat) % 2:
            return {"status": "error", "message": "Polygon needs at least 3 [x, y] points"}

        operation = params.get("operation", "REPLACE")
        try:
            op = self._parse_op(operation)
        except (TypeError, ValueError, AttributeError):
            return {"status": "error", "message": f"Unknown selection operation: {operation}"}

        try:
            # GIMP 3's select_polygon also reads the context feather state.
            # Tool callers expect the feather parameter to be authoritative,
            # so clear any value left behind by earlier run_python/PDB calls.
            self._reset_feather()
            # GIMP 3's GI signature says "segs:list", but the C API takes a
            # flat gdouble array. A list of Gimp.Vector2 crashes the plug-in.
            ok = img.select_polygon(op, flat)
            feather = float(params.get("feather", 0.0))
            if feather > 0:
                Gimp.Selection.feather(img, feather)
            bounds = Gimp.Selection.bounds(img)
        except Exception as e:
            return {"status": "error", "message": f"Polygon selection failed: {e}"}

        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "selected": bool(ok),
                "non_empty": bool(bounds[1]),
                "bounds": [int(bounds[2]), int(bounds[3]), int(bounds[4]), int(bounds[5])],
            },
        }

    def _flat_points(self, points):
        if not isinstance(points, (list, tuple)):
            raise ValueError("points must be a list")
        if points and all(isinstance(p, (list, tuple)) for p in points):
            flat = []
            for point in points:
                if len(point) != 2:
                    raise ValueError("each point must be [x, y]")
                flat.extend((float(point[0]), float(point[1])))
        else:
            flat = [float(value) for value in points]
        if len(flat) % 2:
            raise ValueError("points must come in x/y pairs")
        return flat

    def _parse_points(self, points):
        flat = self._flat_points(points)
        if len(flat) < 6:
            raise ValueError("at least 3 points are required")
        return flat

    def _cmd_select_freehand(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        try:
            flat = self._parse_points(params.get("points"))
            smooth = max(0, min(5, int(params.get("smooth", 0))))
        except (TypeError, ValueError) as e:
            return {"status": "error", "message": f"Invalid freehand points: {e}"}

        if smooth:
            points = [(flat[i], flat[i + 1]) for i in range(0, len(flat), 2)]
            for _ in range(smooth):
                smoothed = []
                count = len(points)
                for i, point in enumerate(points):
                    nxt = points[(i + 1) % count]
                    smoothed.append((point[0] * 0.75 + nxt[0] * 0.25, point[1] * 0.75 + nxt[1] * 0.25))
                    smoothed.append((point[0] * 0.25 + nxt[0] * 0.75, point[1] * 0.25 + nxt[1] * 0.75))
                points = smoothed
            flat = [coord for point in points for coord in point]

        operation = params.get("operation", "REPLACE")
        try:
            op = self._parse_op(operation)
        except (TypeError, ValueError, AttributeError):
            return {"status": "error", "message": f"Unknown selection operation: {operation}"}

        try:
            self._reset_feather()
            ok = img.select_polygon(op, flat)
            feather = float(params.get("feather", 0.0))
            if feather > 0:
                Gimp.Selection.feather(img, feather)
            bounds = Gimp.Selection.bounds(img)
        except Exception as e:
            return {"status": "error", "message": f"Freehand selection failed: {e}"}

        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "selected": bool(ok),
                "non_empty": bool(bounds[1]),
                "bounds": [int(bounds[2]), int(bounds[3]), int(bounds[4]), int(bounds[5])],
                "points": len(flat) // 2,
                "smooth": smooth,
            },
        }

    def _cmd_select_foreground(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        layer_id = params.get("layer_id")
        mask_id = params.get("mask_layer_id")
        if layer_id is None or mask_id is None:
            return {"status": "error", "message": "Missing 'layer_id' or 'mask_layer_id'"}

        layer = Gimp.Item.get_by_id(int(layer_id))
        mask = Gimp.Item.get_by_id(int(mask_id))
        if not layer or not mask:
            return {"status": "error", "message": "Source layer or trimap not found"}
        for name, item in (("layer", layer), ("mask_layer", mask)):
            item_img = item.get_image()
            if not item_img or item_img.get_id() != img.get_id():
                return {"status": "error", "message": f"{name} does not belong to image {img.get_id()}"}
        if not hasattr(layer, "foreground_extract"):
            return {"status": "error", "message": "Source layer is not a drawable"}

        mode_name = str(params.get("mode", "MATTING")).upper()
        try:
            mode = getattr(Gimp.ForegroundExtractMode, mode_name)
        except AttributeError:
            return {"status": "error", "message": f"Unknown foreground extract mode: {mode_name}"}

        try:
            ok = layer.foreground_extract(mode, mask)
            bounds = Gimp.Selection.bounds(img)
        except Exception as e:
            return {"status": "error", "message": f"Foreground extraction failed: {e}"}

        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "extracted": bool(ok),
                "non_empty": bool(bounds[1]),
                "bounds": [int(bounds[2]), int(bounds[3]), int(bounds[4]), int(bounds[5])],
            },
        }

    def _get_open_image(self, image_id):
        # Gimp.Image.get_by_id() hands back a wrapper for any number, even one
        # that was never an image, so only the open-image list is authoritative.
        for img in Gimp.get_images():
            if img.get_id() == image_id:
                return img
        return None

    def _resolve_image(self, params):
        image_id = params.get("image_id")
        if image_id is None:
            return None, {"status": "error", "message": "Missing 'image_id'"}
        try:
            img = self._get_open_image(int(image_id))
        except (TypeError, ValueError):
            return None, {"status": "error", "message": f"Invalid image_id: {image_id!r}"}
        if not img:
            return None, {"status": "error", "message": f"Image {image_id} not found"}
        return img, None

    def _selection_bounds(self, img):
        bounds = Gimp.Selection.bounds(img)
        return bool(bounds[1]), int(bounds[2]), int(bounds[3]), int(bounds[4]), int(bounds[5])

    # Gegl.Color.new() does not fail on malformed strings; it returns this
    # fallback instead, so a parsed color is only trusted when it differs.
    _COLOR_PARSE_FALLBACK = (0.0, 1.0, 1.0, 0.67)

    def _parse_op(self, value):
        if isinstance(value, Gimp.ChannelOps):
            return value
        if isinstance(value, int):
            return Gimp.ChannelOps(value)
        return getattr(Gimp.ChannelOps, str(value).upper())

    def _parse_color(self, value):
        if isinstance(value, Gegl.Color):
            return value
        if isinstance(value, str):
            color = Gegl.Color.new(value)
            rgba = color.get_rgba()
            parsed = (rgba.red, rgba.green, rgba.blue, rgba.alpha)
            if all(abs(a - b) < 1e-6 for a, b in zip(parsed, self._COLOR_PARSE_FALLBACK)):
                raise ValueError(f"Unrecognised color: {value!r}")
            return color
        if isinstance(value, (list, tuple)) and len(value) in (3, 4):
            rgba = [float(v) for v in value]
            if len(rgba) == 3:
                rgba.append(1.0)
            if not all(math.isfinite(v) for v in rgba):
                raise ValueError("color components must be finite")
            # GIMP's sRGB<->linear round-trip can land a few ULPs outside 0..1
            # depending on CPU/Babl; reject only real mistakes, clamp roundoff.
            if any(v < -1e-4 or v > 1.0 + 1e-4 for v in rgba):
                raise ValueError("color components must be in 0.0-1.0")
            rgba = [min(1.0, max(0.0, v)) for v in rgba]
            color = Gegl.Color.new("black")
            color.set_rgba(*rgba)
            return color
        raise ValueError("color must be a name, '#rrggbb', or [r, g, b(, a)] in 0.0-1.0")

    def _layer_of_image(self, img, layer_id, required=True):
        if layer_id is None:
            if required:
                return None, {"status": "error", "message": "Missing 'layer_id'"}
            layers = img.get_layers()
            if not layers:
                return None, {"status": "error", "message": "Image has no layers"}
            return layers[0], None
        layer = Gimp.Item.get_by_id(int(layer_id))
        if not layer:
            return None, {"status": "error", "message": f"Layer {layer_id} not found"}
        layer_img = layer.get_image()
        if not layer_img or layer_img.get_id() != img.get_id():
            return None, {"status": "error", "message": f"Layer {layer_id} does not belong to image {img.get_id()}"}
        return layer, None

    def _reset_feather(self):
        # GIMP 3's select_polygon reads the context feather state.
        Gimp.context_set_feather(False)
        Gimp.context_set_feather_radius(0.0, 0.0)

    def _image_is_open(self, image_id):
        return any(img.get_id() == image_id for img in Gimp.get_images())

    def _layer_by_id(self, layer_id):
        if layer_id is None:
            return None, {"status": "error", "message": "Missing 'layer_id'"}
        try:
            layer = Gimp.Item.get_by_id(int(layer_id))
        except (TypeError, ValueError):
            return None, {"status": "error", "message": f"Invalid layer_id: {layer_id!r}"}
        if not layer or not hasattr(layer, "get_image"):
            return None, {"status": "error", "message": f"Layer {layer_id} not found"}
        img = layer.get_image()
        if not img:
            return None, {"status": "error", "message": f"Layer {layer_id} is not attached to an image"}
        return layer, None

    def _pdb_run(self, proc_name, **props):
        proc = Gimp.get_pdb().lookup_procedure(proc_name)
        if not proc:
            raise RuntimeError(f"Procedure not found: {proc_name}")
        cfg = proc.create_config()
        for key, value in props.items():
            cfg.set_property(key, value)
        res = proc.run(cfg)
        status = res.index(0)
        if status != Gimp.PDBStatusType.SUCCESS:
            try:
                status_name = Gimp.PDBStatusType(status).value_nick
            except (TypeError, ValueError):
                status_name = "unknown"
            raise RuntimeError(f"{proc_name} failed with status {status} ({status_name})")
        return res

    _GRADIENT_SEGMENT_GETS = (
        ("left_pos", "gimp-gradient-segment-get-left-pos"),
        ("middle_pos", "gimp-gradient-segment-get-middle-pos"),
        ("right_pos", "gimp-gradient-segment-get-right-pos"),
        ("left_color", "gimp-gradient-segment-get-left-color"),
        ("right_color", "gimp-gradient-segment-get-right-color"),
        ("coloring_type", "gimp-gradient-segment-get-coloring-type"),
        ("blending_function", "gimp-gradient-segment-get-blending-function"),
    )

    _GRADIENT_OPS = {
        "delete": ("gimp-gradient-segment-range-delete", ()),
        "flip": ("gimp-gradient-segment-range-flip", ()),
        "blend-colors": ("gimp-gradient-segment-range-blend-colors", ()),
        "blend-opacity": ("gimp-gradient-segment-range-blend-opacity", ()),
        "split-midpoint": ("gimp-gradient-segment-range-split-midpoint", ()),
        "redistribute-handles": ("gimp-gradient-segment-range-redistribute-handles", ()),
        "move": ("gimp-gradient-segment-range-move", ("delta", "control_compress")),
        "replicate": ("gimp-gradient-segment-range-replicate", ("replicate_times",)),
        "split-uniform": ("gimp-gradient-segment-range-split-uniform", ("split_parts",)),
        "set-coloring-type": ("gimp-gradient-segment-range-set-coloring-type", ("coloring_type",)),
        "set-blending-function": ("gimp-gradient-segment-range-set-blending-function", ("blending_function",)),
    }

    def _gradient_from(self, params):
        name = params.get("gradient")
        if not isinstance(name, str) or not name:
            return None, {"status": "error", "message": "Missing 'gradient' name"}
        grad = Gimp.Gradient.get_by_name(name)
        if not grad:
            return None, {"status": "error", "message": f"Gradient {name!r} not found"}
        return grad, None

    def _gradient_segment_info(self, grad, index):
        info = {"index": index}
        for key, proc in self._GRADIENT_SEGMENT_GETS:
            value = self._pdb_run(proc, gradient=grad, segment=index).index(1)
            if key.endswith("_color"):
                value = self._serialize_val(value)
            elif key in ("coloring_type", "blending_function"):
                value = self._enum_name(value)
            info[key] = value
        return info

    def _cmd_gradient_segments(self, params):
        grad, err = self._gradient_from(params)
        if err:
            return err
        count = int(grad.get_number_of_segments())
        try:
            if params.get("index") is not None:
                index = int(params["index"])
                if not 0 <= index < count:
                    return {"status": "error",
                            "message": f"Segment {index} is out of range (0-{count - 1})"}
                return {"status": "success",
                        "result": {"gradient": grad.get_name(), "segment": self._gradient_segment_info(grad, index)}}
            segments = [self._gradient_segment_info(grad, i) for i in range(count)]
        except (TypeError, ValueError) as e:
            return {"status": "error", "message": f"Invalid segment index: {e}"}
        return {"status": "success",
                "result": {"gradient": grad.get_name(), "count": count, "segments": segments}}

    def _cmd_set_gradient_segment(self, params):
        grad, err = self._gradient_from(params)
        if err:
            return err
        if params.get("index") is None:
            return {"status": "error", "message": "Missing 'index'"}
        try:
            index = int(params["index"])
        except (TypeError, ValueError):
            return {"status": "error", "message": "index must be an integer"}
        count = int(grad.get_number_of_segments())
        if not 0 <= index < count:
            return {"status": "error", "message": f"Segment {index} is out of range (0-{count - 1})"}

        applied = {}
        try:
            for key, proc in (("left_pos", "gimp-gradient-segment-set-left-pos"),
                              ("middle_pos", "gimp-gradient-segment-set-middle-pos"),
                              ("right_pos", "gimp-gradient-segment-set-right-pos")):
                if params.get(key) is not None:
                    res = self._pdb_run(proc, gradient=grad, segment=index, pos=float(params[key]))
                    applied[key] = float(res.index(1))
            for key, proc in (("left_color", "gimp-gradient-segment-set-left-color"),
                              ("right_color", "gimp-gradient-segment-set-right-color")):
                if params.get(key) is not None:
                    self._pdb_run(proc, gradient=grad, segment=index,
                                  color=self._parse_color(params[key]))
                    applied[key] = True
            for key, proc, enum_cls, label in (
                    ("coloring_type", "gimp-gradient-segment-range-set-coloring-type",
                     Gimp.GradientSegmentColor, "coloring type"),
                    ("blending_function", "gimp-gradient-segment-range-set-blending-function",
                     Gimp.GradientSegmentType, "blending function")):
                if params.get(key) is not None:
                    value = self._context_enum(params[key], enum_cls, label)
                    self._pdb_run(proc, gradient=grad, **{"start-segment": index,
                                                          "end-segment": index, key: value})
                    applied[key] = self._enum_name(value)
        except ValueError as e:
            return {"status": "error", "message": str(e)}
        except RuntimeError as e:
            return {"status": "error",
                    "message": f"Could not edit gradient {grad.get_name()!r}: {e}"
                               " (built-in gradients are read-only)"}
        return {"status": "success",
                "result": {"applied": applied, "segment": self._gradient_segment_info(grad, index)}}

    def _cmd_gradient_segment_op(self, params):
        grad, err = self._gradient_from(params)
        if err:
            return err
        op = str(params.get("op", ""))
        if op not in self._GRADIENT_OPS:
            return {"status": "error",
                    "message": f"Unknown op {op!r} (use {', '.join(sorted(self._GRADIENT_OPS))})"}
        proc, op_args = self._GRADIENT_OPS[op]
        try:
            start = int(params.get("start_segment", 0))
            end = int(params.get("end_segment", start))
        except (TypeError, ValueError):
            return {"status": "error", "message": "start_segment and end_segment must be integers"}
        count = int(grad.get_number_of_segments())
        if not 0 <= start <= end < count:
            return {"status": "error",
                    "message": f"Segment range {start}-{end} is out of range (0-{count - 1})"}
        props = {"gradient": grad, "start-segment": start, "end-segment": end}
        try:
            if op == "move":
                props["delta"] = float(params.get("delta", 0.1))
                props["control-compress"] = bool(params.get("control_compress", True))
            elif op == "replicate":
                props["replicate-times"] = int(params.get("replicate_times", 1))
            elif op == "split-uniform":
                props["split-parts"] = int(params.get("split_parts", 2))
            elif op == "set-coloring-type":
                props["coloring-type"] = self._context_enum(
                    params.get("coloring_type", "RGB"), Gimp.GradientSegmentColor, "coloring type")
            elif op == "set-blending-function":
                props["blending-function"] = self._context_enum(
                    params.get("blending_function", "LINEAR"), Gimp.GradientSegmentType,
                    "blending function")
            res = self._pdb_run(proc, **props)
        except ValueError as e:
            return {"status": "error", "message": str(e)}
        except TypeError as e:
            return {"status": "error", "message": f"Invalid op argument: {e}"}
        except RuntimeError as e:
            return {"status": "error",
                    "message": f"Could not edit gradient {grad.get_name()!r}: {e}"
                               " (built-in gradients are read-only)"}
        result = {"op": op, "gradient": grad.get_name(),
                  "count": int(grad.get_number_of_segments())}
        if op == "move":
            result["final_delta"] = float(res.index(1))
        return {"status": "success", "result": result}

    def _cmd_gradient_samples(self, params):
        grad, err = self._gradient_from(params)
        if err:
            return err
        reverse = bool(params.get("reverse", False))
        try:
            if params.get("positions") is not None:
                positions = [float(p) for p in params["positions"]]
                if not positions:
                    return {"status": "error", "message": "'positions' must not be empty"}
                if any(p < 0.0 or p > 1.0 for p in positions):
                    return {"status": "error", "message": "positions must be in 0.0-1.0"}
                colors = grad.get_custom_samples(positions, reverse)
                mode = {"positions": positions}
            else:
                num = int(params.get("num_samples", 16))
                if num < 1:
                    return {"status": "error", "message": "num_samples must be positive"}
                colors = grad.get_uniform_samples(num, reverse)
                mode = {"num_samples": num}
        except (TypeError, ValueError) as e:
            return {"status": "error", "message": f"Invalid sample request: {e}"}
        return {"status": "success",
                "result": {"gradient": grad.get_name(), "mode": mode, "reverse": reverse,
                           "colors": [self._serialize_val(color) for color in colors]}}

    def _brush_from(self, params):
        name = params.get("brush")
        if not isinstance(name, str) or not name:
            return None, {"status": "error", "message": "Missing 'brush' name"}
        brush = Gimp.Brush.get_by_name(name)
        if not brush:
            return None, {"status": "error", "message": f"Brush {name!r} not found"}
        return brush, None

    def _brush_info(self, brush):
        info = {"name": brush.get_name(), "generated": bool(brush.is_generated())}
        for key, getter in (("shape", brush.get_shape), ("radius", brush.get_radius),
                            ("spikes", brush.get_spikes), ("hardness", brush.get_hardness),
                            ("aspect_ratio", brush.get_aspect_ratio),
                            ("angle", brush.get_angle)):
            result = getter()
            value = result[1] if isinstance(result, tuple) else result
            if key == "shape":
                value = self._enum_name(value)
            info[key] = value
        info["spacing"] = int(brush.get_spacing())
        try:
            res = self._pdb_run("gimp-brush-get-info", brush=brush)
            info["width"], info["height"] = int(res.index(1)), int(res.index(2))
            info["mask_bpp"], info["color_bpp"] = int(res.index(3)), int(res.index(4))
        except RuntimeError:
            pass
        return info

    def _cmd_get_brush(self, params):
        brush, err = self._brush_from(params)
        if err:
            return err
        return {"status": "success", "result": self._brush_info(brush)}

    def _cmd_set_brush(self, params):
        brush, err = self._brush_from(params)
        if err:
            return err
        applied, failed = {}, {}
        try:
            if params.get("shape") is not None:
                shape = self._context_enum(params["shape"], Gimp.BrushGeneratedShape, "brush shape")
                result = brush.set_shape(shape)
                applied["shape"] = self._enum_name(result[1] if isinstance(result, tuple) else result)
            if params.get("radius") is not None:
                result = brush.set_radius(float(params["radius"]))
                ok = result[0] if isinstance(result, tuple) else result
                if ok:
                    applied["radius"] = result[1]
                else:
                    failed["radius"] = "the brush refuses edits (built-in)"
            if params.get("spikes") is not None:
                result = brush.set_spikes(int(params["spikes"]))
                ok = result[0] if isinstance(result, tuple) else result
                if ok:
                    applied["spikes"] = result[1]
                else:
                    failed["spikes"] = "the brush refuses edits (built-in)"
            if params.get("hardness") is not None:
                result = brush.set_hardness(float(params["hardness"]))
                ok = result[0] if isinstance(result, tuple) else result
                if ok:
                    applied["hardness"] = result[1]
                else:
                    failed["hardness"] = "the brush refuses edits (built-in)"
            if params.get("aspect_ratio") is not None:
                result = brush.set_aspect_ratio(float(params["aspect_ratio"]))
                ok = result[0] if isinstance(result, tuple) else result
                if ok:
                    applied["aspect_ratio"] = result[1]
                else:
                    failed["aspect_ratio"] = "the brush refuses edits (built-in)"
            if params.get("angle") is not None:
                result = brush.set_angle(float(params["angle"]))
                ok = result[0] if isinstance(result, tuple) else result
                if ok:
                    applied["angle"] = result[1]
                else:
                    failed["angle"] = "the brush refuses edits (built-in)"
            if params.get("spacing") is not None:
                result = brush.set_spacing(int(params["spacing"]))
                ok = result[0] if isinstance(result, tuple) else result
                if ok:
                    applied["spacing"] = int(brush.get_spacing())
                else:
                    failed["spacing"] = "the brush refuses edits (built-in)"
        except ValueError as e:
            return {"status": "error", "message": str(e)}
        except TypeError as e:
            return {"status": "error", "message": f"Invalid brush property: {e}"}
        return {"status": "success",
                "result": {"applied": applied, "failed": failed, "brush": self._brush_info(brush)}}

    def _cmd_create_brush(self, params):
        name = params.get("name")
        if not isinstance(name, str) or not name:
            return {"status": "error", "message": "Missing or empty 'name'"}
        brush = Gimp.Brush.new(name)
        if not brush:
            return {"status": "error", "message": f"Could not create brush {name!r}"}
        Gimp.brushes_refresh()
        return {"status": "success", "result": self._brush_info(brush)}

    def _cmd_levels_stretch(self, params):
        drawable, err = self._drawable_from(params)
        if err:
            return err
        try:
            self._pdb_run("gimp-drawable-levels-stretch", drawable=drawable)
        except RuntimeError as e:
            return {"status": "error", "message": f"Levels stretch failed: {e}"}
        Gimp.displays_flush()
        return {"status": "success",
                "result": {"layer_id": drawable.get_id(), "applied": True, "operation": "levels-stretch"}}

    def _cmd_extract_component(self, params):
        drawable, err = self._drawable_from(params)
        if err:
            return err
        name = params.get("component")
        if not isinstance(name, str) or not name:
            return {"status": "error", "message": "Missing 'component'"}
        try:
            component = self._context_enum(name, Gimp.ChannelType, "component")
        except ValueError as e:
            return {"status": "error", "message": str(e)}
        try:
            self._pdb_run("gimp-drawable-extract-component", drawable=drawable,
                          component=int(component),
                          invert=bool(params.get("invert", False)),
                          linear=bool(params.get("linear", False)))
        except RuntimeError as e:
            return {"status": "error", "message": f"Component extraction failed: {e}"}
        Gimp.displays_flush()
        return {"status": "success",
                "result": {"layer_id": drawable.get_id(), "component": str(name).upper(),
                           "invert": bool(params.get("invert", False)),
                           "linear": bool(params.get("linear", False)),
                           "has_alpha": drawable.has_alpha()}}

    def _cmd_shadow_buffer(self, params):
        drawable, err = self._drawable_from(params)
        if err:
            return err
        action = str(params.get("action", "") or "").lower()
        if action not in ("merge", "free"):
            return {"status": "error", "message": f"Unknown shadow action {action!r} (use merge or free)"}
        try:
            if action == "merge":
                ok = drawable.merge_shadow(bool(params.get("undo", True)))
            else:
                ok = drawable.free_shadow()
        except Exception as e:
            return {"status": "error", "message": f"Shadow {action} failed: {e}"}
        buffer = drawable.get_shadow_buffer()
        extent = buffer.get_extent() if buffer is not None else None
        Gimp.displays_flush()
        return {"status": "success",
                "result": {"layer_id": drawable.get_id(), "action": action,
                           "changed": bool(ok),
                           "shadow_buffer": "GeglBuffer" if buffer is not None else None,
                           "extent": {"x": extent.x, "y": extent.y,
                                       "width": extent.width, "height": extent.height}
                           if extent is not None else None}}

    def _cmd_select_none(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        ok = Gimp.Selection.none(img)
        Gimp.displays_flush()
        return {"status": "success", "result": {"cleared": bool(ok)}}

    def _cmd_invert_selection(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        ok = Gimp.Selection.invert(img)
        non_empty, x1, y1, x2, y2 = self._selection_bounds(img)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "inverted": bool(ok),
                "non_empty": non_empty,
                "bounds": [x1, y1, x2, y2] if non_empty else None,
            },
        }

    def _cmd_select_rectangle(self, params):
        return self._cmd_select_shape(params, "rectangle")

    def _cmd_select_ellipse(self, params):
        return self._cmd_select_shape(params, "ellipse")

    def _cmd_select_shape(self, params, kind):
        img, err = self._resolve_image(params)
        if err:
            return err
        try:
            x = int(params["x"])
            y = int(params["y"])
            width = int(params["width"])
            height = int(params["height"])
            op = self._parse_op(params.get("operation", "REPLACE"))
            feather = max(0.0, float(params.get("feather", 0.0)))
        except KeyError as e:
            return {"status": "error", "message": f"Missing {e}"}
        except (TypeError, ValueError, AttributeError) as e:
            return {"status": "error", "message": f"Invalid {kind} selection: {e}"}
        if width <= 0 or height <= 0:
            return {"status": "error", "message": "width and height must be positive"}

        self._reset_feather()
        select = img.select_rectangle if kind == "rectangle" else img.select_ellipse
        try:
            ok = select(op, x, y, width, height)
            if feather > 0:
                Gimp.Selection.feather(img, feather)
        except Exception as e:
            return {"status": "error", "message": f"{kind.title()} selection failed: {e}"}

        non_empty, x1, y1, x2, y2 = self._selection_bounds(img)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "shape": kind,
                "selected": bool(ok),
                "non_empty": non_empty,
                "bounds": [x1, y1, x2, y2] if non_empty else None,
            },
        }

    def _cmd_select_round_rectangle(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        try:
            x = int(params["x"])
            y = int(params["y"])
            width = int(params["width"])
            height = int(params["height"])
            radius_x = float(params.get("corner_radius_x", params.get("radius", 0)))
            radius_y = float(params.get("corner_radius_y", params.get("radius", 0)))
            op = self._parse_op(params.get("operation", "REPLACE"))
            feather = max(0.0, float(params.get("feather", 0.0)))
        except KeyError as e:
            return {"status": "error", "message": f"Missing {e}"}
        except (TypeError, ValueError, AttributeError) as e:
            return {"status": "error", "message": f"Invalid rounded rectangle selection: {e}"}
        if width <= 0 or height <= 0:
            return {"status": "error", "message": "width and height must be positive"}
        if radius_x < 0 or radius_y < 0:
            return {"status": "error", "message": "corner radii must not be negative"}

        self._reset_feather()
        try:
            ok = img.select_round_rectangle(op, x, y, width, height, radius_x, radius_y)
            if feather > 0:
                Gimp.Selection.feather(img, feather)
        except Exception as e:
            return {"status": "error", "message": f"Rounded rectangle selection failed: {e}"}

        non_empty, x1, y1, x2, y2 = self._selection_bounds(img)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "shape": "round_rectangle",
                "selected": bool(ok),
                "corner_radius_x": radius_x,
                "corner_radius_y": radius_y,
                "non_empty": non_empty,
                "bounds": [x1, y1, x2, y2] if non_empty else None,
            },
        }

    def _cmd_select_contiguous(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        layer, err = self._layer_of_image(img, params.get("layer_id"), required=False)
        if err:
            return err
        try:
            x = int(params["x"])
            y = int(params["y"])
            op = self._parse_op(params.get("operation", "REPLACE"))
            feather = max(0.0, float(params.get("feather", 0.0)))
            threshold = params.get("threshold")
            if threshold is not None:
                threshold = min(1.0, max(0.0, float(threshold)))
        except KeyError as e:
            return {"status": "error", "message": f"Missing {e}"}
        except (TypeError, ValueError, AttributeError) as e:
            return {"status": "error", "message": f"Invalid contiguous selection: {e}"}

        previous_threshold = Gimp.context_get_sample_threshold()
        previous_merged = Gimp.context_get_sample_merged()
        try:
            if threshold is not None:
                Gimp.context_set_sample_threshold(threshold)
            Gimp.context_set_sample_merged(bool(params.get("sample_merged", False)))
            self._reset_feather()
            self._pdb_run(
                "gimp-image-select-contiguous-color",
                image=img, operation=op, drawable=layer, x=x, y=y,
            )
            if feather > 0:
                Gimp.Selection.feather(img, feather)
        except Exception as e:
            return {"status": "error", "message": f"Contiguous selection failed: {e}"}
        finally:
            Gimp.context_set_sample_threshold(previous_threshold)
            Gimp.context_set_sample_merged(previous_merged)

        non_empty, x1, y1, x2, y2 = self._selection_bounds(img)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "selected": True,
                "x": x,
                "y": y,
                "threshold": threshold,
                "sample_merged": bool(params.get("sample_merged", False)),
                "non_empty": non_empty,
                "bounds": [x1, y1, x2, y2] if non_empty else None,
            },
        }

    def _cmd_select_all(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        ok = Gimp.Selection.all(img)
        non_empty, x1, y1, x2, y2 = self._selection_bounds(img)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "selected": bool(ok),
                "non_empty": non_empty,
                "bounds": [x1, y1, x2, y2] if non_empty else None,
            },
        }

    def _cmd_select_by_color(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        layer, err = self._layer_of_image(img, params.get("layer_id"), required=False)
        if err:
            return err
        try:
            color = self._parse_color(params.get("color"))
            op = self._parse_op(params.get("operation", "REPLACE"))
            threshold = float(params.get("threshold", Gimp.context_get_sample_threshold()))
        except (TypeError, ValueError, AttributeError) as e:
            return {"status": "error", "message": f"Invalid color selection: {e}"}
        threshold = min(1.0, max(0.0, threshold))

        previous = Gimp.context_get_sample_threshold()
        Gimp.context_set_sample_threshold(threshold)
        try:
            ok = img.select_color(op, layer, color)
        except Exception as e:
            return {"status": "error", "message": f"Color selection failed: {e}"}
        finally:
            Gimp.context_set_sample_threshold(previous)

        non_empty, x1, y1, x2, y2 = self._selection_bounds(img)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "selected": bool(ok),
                "threshold": threshold,
                "non_empty": non_empty,
                "bounds": [x1, y1, x2, y2] if non_empty else None,
            },
        }

    def _cmd_selection_modify(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        operation = str(params.get("operation", "GROW")).upper()
        try:
            amount = float(params.get("amount", 1))
        except (TypeError, ValueError):
            return {"status": "error", "message": "amount must be a number"}
        if amount <= 0:
            return {"status": "error", "message": "amount must be positive"}

        modifiers = {
            "GROW": (Gimp.Selection.grow, True),
            "SHRINK": (Gimp.Selection.shrink, True),
            "BORDER": (Gimp.Selection.border, True),
            "FEATHER": (Gimp.Selection.feather, False),
        }
        if operation not in modifiers:
            return {
                "status": "error",
                "message": f"Unknown selection operation: {operation} (use GROW, SHRINK, BORDER, or FEATHER)",
            }
        modifier, wants_int = modifiers[operation]
        try:
            ok = modifier(img, int(round(amount)) if wants_int else amount)
        except Exception as e:
            return {"status": "error", "message": f"{operation.title()} selection failed: {e}"}

        non_empty, x1, y1, x2, y2 = self._selection_bounds(img)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "operation": operation,
                "amount": amount,
                "modified": bool(ok),
                "non_empty": non_empty,
                "bounds": [x1, y1, x2, y2] if non_empty else None,
            },
        }

    def _cmd_clear_selection(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        layer_id = params.get("layer_id")
        if layer_id is None:
            return {"status": "error", "message": "Missing 'layer_id'"}
        layer = Gimp.Item.get_by_id(int(layer_id))
        if not layer:
            return {"status": "error", "message": f"Layer {layer_id} not found"}
        layer_img = layer.get_image()
        if not layer_img or layer_img.get_id() != img.get_id():
            return {"status": "error", "message": f"Layer {layer_id} does not belong to image {img.get_id()}"}
        if Gimp.Selection.is_empty(img):
            return {"status": "error", "message": "No active selection"}
        layer.edit_clear()
        Gimp.displays_flush()
        return {"status": "success", "result": {"cleared": True}}

    def _cmd_fill(self, params):
        drawable_id = params.get("layer_id")
        if drawable_id is None:
            return {"status": "error", "message": "Missing 'layer_id'"}
        drawable = Gimp.Item.get_by_id(int(drawable_id))
        if not drawable or not hasattr(drawable, "edit_fill"):
            return {"status": "error", "message": f"Drawable {drawable_id} not found"}
        img = drawable.get_image()
        if not img:
            return {"status": "error", "message": f"Drawable {drawable_id} is not attached to an image"}

        try:
            if params.get("color") is not None:
                Gimp.context_set_foreground(self._parse_color(params["color"]))
            fill_name = str(params.get("fill_type", "FOREGROUND")).upper()
            fill_type = getattr(Gimp.FillType, fill_name)
        except (TypeError, ValueError, AttributeError) as e:
            return {"status": "error", "message": f"Invalid fill arguments: {e}"}

        in_selection = not Gimp.Selection.is_empty(img)
        try:
            ok = drawable.edit_fill(fill_type)
        except Exception as e:
            return {"status": "error", "message": f"Fill failed: {e}"}

        result = {
            "filled": bool(ok),
            "scope": "selection" if in_selection else "layer",
            "fill_type": fill_name,
        }
        if in_selection:
            non_empty, x1, y1, x2, y2 = self._selection_bounds(img)
            result["bounds"] = [x1, y1, x2, y2] if non_empty else None
        Gimp.displays_flush()
        return {"status": "success", "result": result}

    def _cmd_fill_polygon(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        layer, err = self._layer_of_image(img, params.get("layer_id"), required=False)
        if err:
            return err
        if params.get("color") is None:
            return {"status": "error", "message": "Missing 'color'"}
        try:
            flat = self._parse_points(params.get("points"))
            op = self._parse_op(params.get("operation", "REPLACE"))
            feather = max(0.0, float(params.get("feather", 0.0)))
            color = self._parse_color(params["color"])
        except (TypeError, ValueError, AttributeError) as e:
            return {"status": "error", "message": f"Invalid polygon fill: {e}"}

        keep = bool(params.get("keep_selection", False))
        self._reset_feather()
        Gimp.context_set_foreground(color)
        try:
            selected = img.select_polygon(op, flat)
            if feather > 0:
                Gimp.Selection.feather(img, feather)
            filled = layer.edit_fill(Gimp.FillType.FOREGROUND)
        except Exception as e:
            return {"status": "error", "message": f"Polygon fill failed: {e}"}

        non_empty, x1, y1, x2, y2 = self._selection_bounds(img)
        if not keep:
            Gimp.Selection.none(img)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "selected": bool(selected),
                "filled": bool(filled),
                "layer_id": layer.get_id(),
                "non_empty": non_empty,
                "bounds": [x1, y1, x2, y2] if non_empty else None,
                "feather": feather,
                "kept_selection": keep,
            },
        }

    def _cmd_stroke_selection(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        if Gimp.Selection.is_empty(img):
            return {"status": "error", "message": "Selection is empty"}
        layer, err = self._layer_of_image(img, params.get("layer_id"), required=False)
        if err:
            return err
        try:
            width = float(params.get("width", 2.0))
        except (TypeError, ValueError):
            return {"status": "error", "message": "width must be a number"}
        if width <= 0:
            return {"status": "error", "message": "width must be positive"}
        try:
            if params.get("color") is not None:
                Gimp.context_set_foreground(self._parse_color(params["color"]))
        except (TypeError, ValueError) as e:
            return {"status": "error", "message": f"Invalid stroke color: {e}"}

        proc = Gimp.get_pdb().lookup_procedure("gimp-drawable-edit-stroke-selection")
        if not proc:
            return {"status": "error", "message": "gimp-drawable-edit-stroke-selection is not available"}

        previous_width = Gimp.context_get_line_width()
        Gimp.context_set_line_width(width)
        try:
            cfg = proc.create_config()
            cfg.set_property("drawable", layer)
            res = proc.run(cfg)
            ok = res.index(0) == Gimp.PDBStatusType.SUCCESS
        except Exception as e:
            return {"status": "error", "message": f"Stroke failed: {e}"}
        finally:
            Gimp.context_set_line_width(previous_width)

        non_empty, x1, y1, x2, y2 = self._selection_bounds(img)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "stroked": bool(ok),
                "width": width,
                "non_empty": non_empty,
                "bounds": [x1, y1, x2, y2] if non_empty else None,
            },
        }

    def _cmd_crop_to_selection(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        non_empty, x1, y1, x2, y2 = self._selection_bounds(img)
        if not non_empty:
            return {"status": "error", "message": "Selection is empty"}
        width, height = x2 - x1, y2 - y1
        if width <= 0 or height <= 0:
            return {"status": "error", "message": "Selection has no area"}
        ok = img.crop(width, height, x1, y1)
        Gimp.Selection.none(img)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {"cropped": bool(ok), "width": width, "height": height, "x": x1, "y": y1},
        }

    def _cmd_autocrop(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        layer_id = params.get("layer_id")
        if layer_id is None:
            layers = img.get_layers()
            if not layers:
                return {"status": "error", "message": "Image has no layers"}
            layer = layers[0]
        else:
            layer = Gimp.Item.get_by_id(int(layer_id))
            if not layer:
                return {"status": "error", "message": f"Layer {layer_id} not found"}
            layer_img = layer.get_image()
            if not layer_img or layer_img.get_id() != img.get_id():
                return {"status": "error", "message": f"Layer {layer_id} does not belong to image {img.get_id()}"}

        try:
            margin = max(0, int(params.get("margin", 0)))
        except (TypeError, ValueError):
            return {"status": "error", "message": "margin must be an integer"}

        img.select_item(Gimp.ChannelOps.REPLACE, layer)
        non_empty, x1, y1, x2, y2 = self._selection_bounds(img)
        if not non_empty:
            Gimp.Selection.none(img)
            return {"status": "error", "message": "Layer has no visible pixels"}
        x1 = max(0, x1 - margin)
        y1 = max(0, y1 - margin)
        x2 = min(img.get_width(), x2 + margin)
        y2 = min(img.get_height(), y2 + margin)
        width, height = x2 - x1, y2 - y1
        ok = img.crop(width, height, x1, y1)
        Gimp.Selection.none(img)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "cropped": bool(ok),
                "width": width,
                "height": height,
                "x": x1,
                "y": y1,
                "margin": margin,
            },
        }

    def _cmd_resize_canvas(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        try:
            width = int(params["width"])
            height = int(params["height"])
            offset_x = int(params.get("offset_x", 0))
            offset_y = int(params.get("offset_y", 0))
        except (KeyError, TypeError, ValueError):
            return {"status": "error", "message": "width and height must be integers"}
        if width <= 0 or height <= 0:
            return {"status": "error", "message": "width and height must be positive"}
        ok = img.resize(width, height, offset_x, offset_y)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "resized": bool(ok),
                "width": width,
                "height": height,
                "offset_x": offset_x,
                "offset_y": offset_y,
            },
        }

    def _cmd_scale_image(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        try:
            width = int(params["width"])
            height = int(params["height"])
        except KeyError as e:
            return {"status": "error", "message": f"Missing {e}"}
        except (TypeError, ValueError):
            return {"status": "error", "message": "width and height must be integers"}
        if width <= 0 or height <= 0:
            return {"status": "error", "message": "width and height must be positive"}

        ok = img.scale(width, height)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "scaled": bool(ok),
                "width": img.get_width(),
                "height": img.get_height(),
            },
        }

    def _cmd_flatten_image(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        try:
            layer = img.flatten()
        except Exception as e:
            return {"status": "error", "message": f"Flatten failed: {e}"}
        if not layer:
            return {"status": "error", "message": "Flatten failed"}
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "flattened": True,
                "layer_id": layer.get_id(),
                "name": layer.get_name(),
                "width": img.get_width(),
                "height": img.get_height(),
            },
        }

    def _cmd_merge_visible_layers(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        merge_name = str(params.get("merge_type", "EXPAND_AS_NECESSARY")).upper()
        try:
            merge_type = getattr(Gimp.MergeType, merge_name)
        except AttributeError:
            return {
                "status": "error",
                "message": f"Unknown merge type: {merge_name} (use EXPAND_AS_NECESSARY, CLIP_TO_IMAGE, CLIP_TO_BOTTOM_LAYER, or FLATTEN_IMAGE)",
            }
        try:
            merged = img.merge_visible_layers(merge_type)
        except Exception as e:
            return {"status": "error", "message": f"Merge failed: {e}"}
        if not merged:
            return {"status": "error", "message": "Merge produced no layer"}
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "merged": True,
                "layer_id": merged.get_id(),
                "name": merged.get_name(),
                "width": merged.get_width(),
                "height": merged.get_height(),
                "merge_type": merge_name,
            },
        }

    def _cmd_merge_down(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        layer, err = self._layer_of_image(img, params.get("layer_id"), required=True)
        if err:
            return err
        merge_name = str(params.get("merge_type", "EXPAND_AS_NECESSARY")).upper()
        try:
            merge_type = getattr(Gimp.MergeType, merge_name)
        except AttributeError:
            return {
                "status": "error",
                "message": f"Unknown merge type: {merge_name} (use EXPAND_AS_NECESSARY, CLIP_TO_IMAGE, CLIP_TO_BOTTOM_LAYER, or FLATTEN_IMAGE)",
            }
        try:
            merged = img.merge_down(layer, merge_type)
        except Exception as e:
            return {"status": "error", "message": f"Merge down failed: {e}"}
        if not merged:
            return {"status": "error", "message": "Merge down produced no layer (is there a layer below?)"}
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "merged": True,
                "layer_id": merged.get_id(),
                "name": merged.get_name(),
                "width": merged.get_width(),
                "height": merged.get_height(),
                "merge_type": merge_name,
            },
        }

    def _cmd_duplicate_image(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        try:
            copy = img.duplicate()
        except Exception as e:
            return {"status": "error", "message": f"Duplicate failed: {e}"}
        if not copy:
            return {"status": "error", "message": "Duplicate failed"}
        display_id = self._display_image(copy)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "image_id": copy.get_id(),
                "name": copy.get_name(),
                "width": copy.get_width(),
                "height": copy.get_height(),
                "display_id": display_id,
                "source_image_id": img.get_id(),
            },
        }

    def _cmd_close_image(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        image_id = img.get_id()

        # GIMP only deletes an image once no display shows it, and only displays
        # created by a plug-in may be deleted. Display ids are not discoverable,
        # so they are tracked when this server creates them.
        deleted = []
        for display_id in self._displays.pop(image_id, []):
            try:
                display = Gimp.Display.get_by_id(int(display_id))
                if display is not None and display.is_valid():
                    display.delete()
                    deleted.append(int(display_id))
            except Exception as e:
                self.log(f"Could not delete display {display_id}: {e}")
        Gimp.displays_flush()

        if self._image_is_open(image_id):
            try:
                Gimp.Image.get_by_id(image_id).delete()
            except Exception as e:
                self.log(f"Could not delete image {image_id}: {e}")
            Gimp.displays_flush()

        if self._image_is_open(image_id):
            return {
                "status": "error",
                "message": (
                    f"Image {image_id} is still open. GIMP 3 only lets a plug-in delete an image "
                    "whose displays it created, so a tab opened by the user has to be closed in "
                    "the GIMP UI."
                ),
            }
        return {"status": "success", "result": {"closed": True, "deleted_displays": deleted}}

    def _cmd_file_load(self, params):
        file_path = params.get("path")
        if not file_path:
            return {"status": "error", "message": "Missing file 'path'"}
        file_path = os.path.abspath(os.path.expanduser(file_path))
        if not os.path.exists(file_path):
            return {"status": "error", "message": f"File does not exist: {file_path}"}

        gfile = Gio.File.new_for_path(file_path)
        img = Gimp.file_load(Gimp.RunMode.NONINTERACTIVE, gfile)
        if not img:
            return {"status": "error", "message": f"Failed to load image: {file_path}"}

        display_id = self._display_image(img)
        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "image_id": img.get_id(),
                "width": img.get_width(),
                "height": img.get_height(),
                "name": img.get_name(),
                "display_id": display_id,
            }
        }

    _RAW_DECODERS = {
        "rawtherapee": ("rawtherapee-cli", ("-t", "-o", "{out}", "-c", "{src}")),
        "darktable": ("darktable-cli", ("{src}", "{out}")),
    }

    def _cmd_open_raw(self, params):
        file_path = params.get("path")
        if not isinstance(file_path, str) or not file_path:
            return {"status": "error", "message": "Missing file 'path'"}
        file_path = os.path.abspath(os.path.expanduser(file_path))
        if not os.path.exists(file_path):
            return {"status": "error", "message": f"File does not exist: {file_path}"}
        decoder = str(params.get("decoder", "rawtherapee") or "").lower()
        if decoder not in self._RAW_DECODERS:
            return {"status": "error",
                    "message": f"Unknown raw decoder {decoder!r} "
                               f"(use {', '.join(sorted(self._RAW_DECODERS))})"}
        binary_name, template = self._RAW_DECODERS[decoder]
        binary = shutil.which(binary_name)
        if not binary:
            return {"status": "error",
                    "message": f"{binary_name} is not installed; GIMP's own raw loaders "
                               f"block in headless mode, so a CLI decoder is required"}
        try:
            timeout = float(params.get("timeout", 300))
        except (TypeError, ValueError):
            return {"status": "error", "message": "timeout must be a number"}
        if not 10 <= timeout <= 3600:
            return {"status": "error", "message": "timeout must be between 10 and 3600 seconds"}

        workdir = tempfile.mkdtemp(prefix="gimp-mcp-raw-")
        output = os.path.join(workdir, "decoded.tif")
        command = [binary] + [part.format(src=file_path, out=output) for part in template]
        started = time.time()
        try:
            completed = subprocess.run(command, cwd=workdir, capture_output=True,
                                       text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            shutil.rmtree(workdir, ignore_errors=True)
            return {"status": "error",
                    "message": f"{decoder} decode timed out after {timeout:g}s"}
        except OSError as e:
            shutil.rmtree(workdir, ignore_errors=True)
            return {"status": "error", "message": f"Could not run {binary_name}: {e}"}
        if completed.returncode != 0 or not os.path.isfile(output) or os.path.getsize(output) == 0:
            shutil.rmtree(workdir, ignore_errors=True)
            detail = (completed.stderr or completed.stdout or "").strip().splitlines()
            tail = " | ".join(detail[-3:])[:500]
            return {"status": "error",
                    "message": f"{decoder} decode failed (exit {completed.returncode})"
                               + (f": {tail}" if tail else "")}
        decode_seconds = round(time.time() - started, 2)
        tiff_bytes = os.path.getsize(output)
        try:
            loaded = self._cmd_file_load({"path": output})
        finally:
            shutil.rmtree(workdir, ignore_errors=True)
        if loaded.get("status") != "success":
            return loaded
        result = loaded["result"]
        result.update({"raw_path": file_path, "decoder": decoder,
                       "decode_seconds": decode_seconds, "tiff_bytes": tiff_bytes})
        return {"status": "success", "result": result}

    def _cmd_file_save(self, params):
        image_id = params.get("image_id")
        file_path = params.get("path")
        if image_id is None or not file_path:
            return {"status": "error", "message": "Missing image_id or path"}
        img = self._get_open_image(int(image_id))
        if not img:
            return {"status": "error", "message": f"Image {image_id} not found"}

        file_path = os.path.abspath(os.path.expanduser(file_path))
        parent_dir = os.path.dirname(file_path)
        if parent_dir and not os.path.exists(parent_dir):
            os.makedirs(parent_dir, exist_ok=True)

        gfile = Gio.File.new_for_path(file_path)
        ok = Gimp.file_save(Gimp.RunMode.NONINTERACTIVE, img, gfile)
        if not ok:
            return {"status": "error", "message": f"Failed to save image to {file_path}"}

        return {"status": "success", "result": {"path": file_path}}

    # File format procedures name themselves file-<format>-export.
    _EXPORT_FORMAT_ALIASES = {
        "jpg": "jpeg",
        "jpe": "jpeg",
        "tif": "tiff",
        "heic": "heif",
        "avif": "heif-av1",
    }

    # GIMP 3.2 exposes no file-format metadata through GI or the PDB (no
    # Gimp.FileFormat), so MIME types and extensions are curated here.
    _FORMAT_META = {
        "png": (["image/png"], [".png"]),
        "jpeg": (["image/jpeg"], [".jpg", ".jpeg", ".jpe"]),
        "tiff": (["image/tiff"], [".tif", ".tiff"]),
        "webp": (["image/webp"], [".webp"]),
        "gif": (["image/gif"], [".gif"]),
        "bmp": (["image/bmp"], [".bmp"]),
        "ico": (["image/x-icon"], [".ico"]),
        "icns": (["image/x-icns"], [".icns"]),
        "psd": (["image/vnd.adobe.photoshop"], [".psd"]),
        "pdf": (["application/pdf"], [".pdf"]),
        "svg": (["image/svg+xml"], [".svg"]),
        "xcf": (["image/x-xcf"], [".xcf"]),
        "heif": (["image/heif", "image/heic"], [".heif", ".heic"]),
        "heif-av1": (["image/avif"], [".avif"]),
        "ora": (["image/openraster"], [".ora"]),
        "tga": (["image/x-tga"], [".tga"]),
        "dds": (["image/x-dds"], [".dds"]),
        "exr": (["image/x-exr"], [".exr"]),
        "hdr": (["image/vnd.radiance"], [".hdr"]),
        "ps": (["application/postscript"], [".ps"]),
        "eps": (["application/postscript"], [".eps"]),
        "ppm": (["image/x-portable-pixmap"], [".ppm"]),
        "pgm": (["image/x-portable-graymap"], [".pgm"]),
        "pbm": (["image/x-portable-bitmap"], [".pbm"]),
        "pnm": (["image/x-portable-anymap"], [".pnm"]),
        "raw": (["image/x-dcraw"], [".raw"]),
        "fli": (["video/x-flic"], [".fli", ".flc"]),
        "gbr": (["image/x-gimp-brush"], [".gbr"]),
        "gih": (["image/x-gimp-brush-animated"], [".gih"]),
        "pat": (["image/x-gimp-pattern"], [".pat"]),
        "xmc": (["image/x-gimp-palette"], [".xmc"]),
    }
    _EXPORT_STRUCTURAL_ARGS = ("run-mode", "image", "file", "options")

    def _export_procedure(self, fmt):
        fmt = str(fmt).lower().lstrip(".")
        fmt = self._EXPORT_FORMAT_ALIASES.get(fmt, fmt)
        pdb = Gimp.get_pdb()
        exact = f"file-{fmt}-export"
        if pdb.procedure_exists(exact):
            return exact
        matches = [
            name
            for name in pdb.query_procedures("", "", "", "", "", "", "", "")
            if name.startswith(f"file-{fmt}") and name.endswith("-export")
        ]
        if len(matches) == 1:
            return matches[0]
        return None

    def _format_names(self):
        return [
            name[len("file-"):-len("-export")]
            for name in Gimp.get_pdb().query_procedures("", "", "", "", "", "", "", "")
            if name.startswith("file-") and name.endswith("-export")
        ]

    def _cmd_list_export_formats(self, params):
        formats = sorted(self._format_names())
        def entry(name):
            key = self._EXPORT_FORMAT_ALIASES.get(name, name)
            mime_types, extensions = self._FORMAT_META.get(key, ([], []))
            return {"format": name, "procedure": f"file-{name}-export",
                    "mime_types": list(mime_types), "extensions": list(extensions)}
        return {
            "status": "success",
            "result": {
                "formats": [entry(name) for name in formats],
                "count": len(formats),
            },
        }

    def _cmd_get_export_options(self, params):
        fmt = params.get("format")
        if not fmt:
            return {"status": "error", "message": "Missing 'format'"}
        try:
            proc_name = self._export_procedure(fmt)
        except Exception as e:
            return {"status": "error", "message": f"Could not look up {fmt}: {e}"}
        if not proc_name:
            return {
                "status": "error",
                "message": f"No export procedure for format {fmt!r}; see list_export_formats for the available ones",
            }
        proc = Gimp.get_pdb().lookup_procedure(proc_name)
        cfg = proc.create_config()
        options = []
        for arg in proc.get_arguments():
            if arg.name in self._EXPORT_STRUCTURAL_ARGS:
                continue
            try:
                default = self._serialize_val(cfg.get_property(arg.name))
            except Exception:
                default = None
            options.append({
                "name": arg.name,
                "type": arg.value_type.name,
                "blurb": arg.get_blurb() or "",
                "default": default,
            })
        return {
            "status": "success",
            "result": {
                "format": str(fmt).lower().lstrip("."),
                "procedure": proc_name,
                "options": options,
                "count": len(options),
            },
        }

    def _export_to_path(self, img, file_path, fmt=None, options=None):
        file_path = os.path.abspath(os.path.expanduser(str(file_path)))
        parent_dir = os.path.dirname(file_path)
        if parent_dir and not os.path.exists(parent_dir):
            os.makedirs(parent_dir, exist_ok=True)

        if not fmt:
            fmt = os.path.splitext(file_path)[1]
            if not fmt:
                return {"status": "error", "message": "Cannot infer a format from the path; pass 'format'"}
        fmt = str(fmt).lower().lstrip(".")

        proc_name = self._export_procedure(fmt)
        if not proc_name:
            available = ", ".join(sorted(self._format_names()))
            return {
                "status": "error",
                "message": f"No export procedure for format {fmt!r}. Available: {available}",
            }

        options = options or {}
        if not isinstance(options, dict):
            return {"status": "error", "message": "'options' must be an object of procedure properties"}

        proc = Gimp.get_pdb().lookup_procedure(proc_name)
        cfg = proc.create_config()
        try:
            cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
            cfg.set_property("image", img)
            cfg.set_property("file", Gio.File.new_for_path(file_path))
        except Exception as e:
            return {"status": "error", "message": f"Could not configure {proc_name}: {e}"}

        supported = [a.name for a in proc.get_arguments() if a.name not in self._EXPORT_STRUCTURAL_ARGS]
        applied = {}
        for key, value in options.items():
            if key in self._EXPORT_STRUCTURAL_ARGS:
                return {
                    "status": "error",
                    "message": f"'{key}' is set by the tool itself; pass image_id and path instead",
                }
            if key not in supported:
                return {
                    "status": "error",
                    "message": f"Unknown {fmt} option {key!r}; supported: {', '.join(supported)}",
                }
            spec = cfg.find_property(key)
            try:
                cfg.set_property(key, self._convert_arg(value, spec.value_type.name))
            except Exception as e:
                return {"status": "error", "message": f"Invalid value for {key}: {e}"}
            applied[key] = value

        try:
            res = proc.run(cfg)
        except Exception as e:
            return {"status": "error", "message": f"Export failed: {e}"}
        status = res.index(0)
        if status != Gimp.PDBStatusType.SUCCESS:
            try:
                status_name = Gimp.PDBStatusType(status).value_nick
            except (TypeError, ValueError):
                status_name = "unknown"
            return {"status": "error", "message": f"{proc_name} failed with status {status} ({status_name})"}

        Gimp.displays_flush()
        return {
            "status": "success",
            "result": {
                "path": file_path,
                "format": fmt,
                "procedure": proc_name,
                "options": applied,
                "exists": os.path.exists(file_path),
            },
        }

    def _cmd_export_image(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        file_path = params.get("path") or params.get("file_path")
        if not file_path:
            return {"status": "error", "message": "Missing 'path'"}
        return self._export_to_path(img, file_path, params.get("format"), params.get("options"))

    def _cmd_export_selection(self, params):
        img, err = self._resolve_image(params)
        if err:
            return err
        file_path = params.get("path") or params.get("file_path")
        if not file_path:
            return {"status": "error", "message": "Missing 'path'"}
        non_empty, x1, y1, x2, y2 = self._selection_bounds(img)
        if not non_empty:
            return {"status": "error", "message": "Selection is empty"}
        width, height = x2 - x1, y2 - y1
        if width <= 0 or height <= 0:
            return {"status": "error", "message": "Selection has no area"}
        copy = img.duplicate()
        if not copy:
            return {"status": "error", "message": "Could not duplicate the image for export"}
        try:
            if not copy.crop(width, height, x1, y1):
                return {"status": "error", "message": "Could not crop the duplicate to the selection"}
            result = self._export_to_path(copy, file_path, params.get("format"), params.get("options"))
        finally:
            try:
                copy.delete()
            except Exception:
                pass
        if result.get("status") == "success":
            result["result"]["selection"] = {"x": x1, "y": y1, "width": width, "height": height}
        return result

    def _cmd_format_info(self, params):
        fmt = params.get("format")
        if not fmt:
            return {"status": "error", "message": "Missing 'format'"}
        key = str(fmt).lower().lstrip(".")
        key = self._EXPORT_FORMAT_ALIASES.get(key, key)
        mime_types, extensions = self._FORMAT_META.get(key, ([], []))
        load_proc = f"file-{key}-load" if Gimp.get_pdb().procedure_exists(f"file-{key}-load") else None
        export_proc = self._export_procedure(key)
        if not load_proc and not export_proc:
            return {
                "status": "error",
                "message": f"Unknown format {fmt!r}; see list_export_formats and list_load_formats",
            }
        return {
            "status": "success",
            "result": {
                "format": key,
                "mime_types": list(mime_types),
                "extensions": list(extensions),
                "load_procedure": load_proc,
                "export_procedure": export_proc,
                "curated": not mime_types,
            },
        }

    def _cmd_apply_filter(self, params):
        drawable_id = params.get("drawable_id") or params.get("layer_id")
        filter_name = params.get("filter") or params.get("operation", "gegl:gaussian-blur")
        props = params.get("properties", {})

        if drawable_id is None:
            return {"status": "error", "message": "Missing 'drawable_id'"}
        drawable = Gimp.Item.get_by_id(int(drawable_id))
        if not drawable:
            return {"status": "error", "message": f"Drawable {drawable_id} not found"}

        try:
            filt = Gimp.DrawableFilter.new(drawable, filter_name, "")
            cfg = filt.get_config()
            for k, v in props.items():
                if cfg.find_property(k):
                    cfg.set_property(k, v)
            drawable.merge_filter(filt)
            Gimp.displays_flush()
            return {"status": "success", "result": f"Filter {filter_name} applied"}
        except Exception as e:
            return {"status": "error", "message": f"Filter application failed: {e}"}

    def _cmd_pdb_call(self, params):
        proc_name = params.get("procedure")
        if not proc_name:
            return {"status": "error", "message": "Missing 'procedure'"}

        pdb = Gimp.get_pdb()
        if not pdb.procedure_exists(proc_name):
            return {"status": "error", "message": f"Procedure not found: {proc_name}"}

        proc = pdb.lookup_procedure(proc_name)
        cfg = proc.create_config()
        args = params.get("args", {})

        # GIMP 3.2's GI exposes no constructor for its array boxed types, so a PDB
        # argument of one of those types cannot be built from a JSON list. Point at
        # the equivalent method instead of failing inside set_property.
        array_types = ("GimpDoubleArray", "GimpInt32Array", "GimpCoreObjectArray", "GimpValueArray")

        # Set properties based on argument specs
        for arg in proc.get_arguments():
            arg_name = arg.name
            type_name = arg.value_type.name
            if arg_name in args:
                val = args[arg_name]
                if type_name in array_types and isinstance(val, (list, tuple)):
                    return {
                        "status": "error",
                        "message": (
                            f"'{arg_name}' is a {type_name}, which GIMP 3.2 cannot construct from a list. "
                            "Use call_method with the Python equivalent instead, e.g. "
                            "target='image', method='select_polygon', args=[operation, [x1, y1, ...]] or "
                            "method='set_selected_layers', args=[['layer:12']]."
                        ),
                    }
                try:
                    converted = self._convert_arg(val, type_name)
                except ValueError as e:
                    return {"status": "error", "message": str(e)}
                cfg.set_property(arg_name, converted)

        res = proc.run(cfg)
        status = res.index(0)

        # Check status (Gimp.PDBStatusType.SUCCESS is 3)
        if status != Gimp.PDBStatusType.SUCCESS:
            try:
                status_name = Gimp.PDBStatusType(status).value_nick
            except (TypeError, ValueError):
                status_name = "unknown"
            err_msg = f"Procedure {proc_name} failed with status {status} ({status_name})"
            if res.length() > 1:
                err_msg += f": {res.index(1)}"
            return {"status": "error", "message": err_msg}

        specs = proc.get_return_values()
        ret_vals = []
        for i in range(1, res.length()):
            type_name = specs[i - 1].value_type.name if i - 1 < len(specs) else ""
            ret_vals.append(self._pdb_return_value(res, i, type_name))

        Gimp.displays_flush()
        return {
            "status": "success",
            "result": ret_vals[0] if len(ret_vals) == 1 else ret_vals
        }

    def _pdb_return_value(self, res, index, type_name):
        # Gimp.ValueArray can decode its boxed array elements into plain lists.
        if type_name == "GimpCoreObjectArray":
            try:
                return [self._serialize_val(obj) for obj in res.get_core_object_array(index)]
            except Exception as e:
                self.log(f"Could not decode {type_name} result: {e}")
        elif type_name == "GimpColorArray":
            try:
                return [self._serialize_val(color) for color in res.get_color_array(index)]
            except Exception as e:
                self.log(f"Could not decode {type_name} result: {e}")
        return self._serialize_val(res.index(index))

    def _convert_arg(self, val, type_name):
        if val is None:
            return None
        if type_name in ("gint", "guint", "glong", "gulong", "gint64", "guint64"):
            return int(val)
        elif type_name in ("gdouble", "gfloat"):
            return float(val)
        elif type_name == "gboolean":
            return bool(val)
        elif type_name == "gchararray":
            return str(val)
        elif type_name == "GimpImage":
            return Gimp.Image.get_by_id(int(val)) if isinstance(val, (int, str)) else val
        elif type_name in ("GimpDrawable", "GimpLayer", "GimpChannel", "GimpItem",
                           "GimpPath", "GimpGroupLayer", "GimpLayerMask", "GimpTextLayer",
                           "GimpLinkLayer", "GimpVectorLayer"):
            return Gimp.Item.get_by_id(int(val)) if isinstance(val, (int, str)) else val
        elif type_name in ("GimpBrush", "GimpGradient", "GimpPalette", "GimpPattern", "GimpFont"):
            if isinstance(val, str):
                classes = {
                    "GimpBrush": Gimp.Brush,
                    "GimpGradient": Gimp.Gradient,
                    "GimpPalette": Gimp.Palette,
                    "GimpPattern": Gimp.Pattern,
                    "GimpFont": Gimp.Font,
                }
                resource = classes[type_name].get_by_name(val)
                if not resource:
                    raise ValueError(f"Unknown {type_name} {val!r} (see gimp_list_resources)")
                return resource
            return val
        elif type_name == "GFile":
            return Gio.File.new_for_path(str(val))
        elif type_name == "GeglColor":
            return self._parse_color(val)
        return val

    def _serialize_val(self, val):
        if val is None:
            return None
        if isinstance(val, (int, float, str, bool)):
            return val
        if isinstance(val, dict):
            return {str(k): self._serialize_val(v) for k, v in val.items()}
        if isinstance(val, (list, tuple, set)):
            return [self._serialize_val(v) for v in val]
        if hasattr(val, "get_id"):
            info = {"id": val.get_id(), "type": val.__class__.__name__}
            if hasattr(val, "get_name"):
                info["name"] = val.get_name()
            return info
        if hasattr(val, "get_rgba"):
            return list(val.get_rgba())
        if hasattr(val, "get_path"):
            return val.get_path()
        if type(val).__name__ == "GBoxed" or type(val).__module__ == "gobject":
            # Primitive PDB arrays (GimpDoubleArray/GimpInt32Array) come back as
            # opaque boxed values with no GI decoder; point at the GI method.
            return {
                "type": type(val).__name__,
                "undecodable": True,
                "hint": "PDB primitive arrays cannot be decoded through GI; "
                        "use the equivalent GI method via gimp_call_method",
            }
        try:
            return str(val)
        except Exception:
            # Some non-introspected boxed types cannot even be represented;
            # report the type instead of failing.
            return {"type": val.__class__.__name__}

    def _cmd_pdb_list(self, params):
        filter_str = params.get("filter", "").lower()
        pdb = Gimp.get_pdb()
        procs = pdb.query_procedures("", "", "", "", "", "", "", "")
        result = []
        for name in procs:
            if filter_str and filter_str not in name.lower():
                continue
            proc = pdb.lookup_procedure(name)
            if not proc:
                continue
            result.append({
                "name": name,
                "blurb": proc.get_blurb() or "",
                "arguments": [p.name for p in proc.get_arguments()],
                "return_values": [p.name for p in proc.get_return_values()]
            })
            if len(result) >= 100:  # Cap at 100 matches to prevent overflow
                break
        return {"status": "success", "result": result, "count": len(result)}

    def _cmd_pdb_info(self, params):
        proc_name = params.get("procedure")
        if not proc_name:
            return {"status": "error", "message": "Missing 'procedure'"}
        pdb = Gimp.get_pdb()
        if not pdb.procedure_exists(proc_name):
            return {"status": "error", "message": f"Procedure not found: {proc_name}"}
        proc = pdb.lookup_procedure(proc_name)
        return {
            "status": "success",
            "result": {
                "name": proc.get_name(),
                "blurb": proc.get_blurb() or "",
                "help": proc.get_help() or "",
                "arguments": [
                    {"name": p.name, "type": p.value_type.name, "blurb": p.get_blurb() or ""}
                    for p in proc.get_arguments()
                ],
                "return_values": [
                    {"name": p.name, "type": p.value_type.name, "blurb": p.get_blurb() or ""}
                    for p in proc.get_return_values()
                ]
            }
        }

    def _cmd_run_python(self, params):
        code = params.get("code")
        if not code:
            return {"status": "error", "message": "Missing 'code'"}

        buf = io.StringIO()
        old_stdout = sys.stdout
        sys.stdout = buf

        locs = {
            "Gimp": Gimp,
            "Gegl": Gegl,
            "GLib": GLib,
            "Gio": Gio,
            "result": None,
        }

        try:
            exec(code, locs)
            sys.stdout = old_stdout
            output = buf.getvalue()
            res = locs.get("result")
            Gimp.displays_flush()
            return {
                "status": "success",
                "output": output,
                "result": self._serialize_val(res)
            }
        except Exception as e:
            sys.stdout = old_stdout
            return {
                "status": "error",
                "message": str(e),
                "traceback": traceback.format_exc()
            }

    def _cmd_displays_flush(self, params):
        Gimp.displays_flush()
        return {"status": "success"}

    def _cmd_call_api(self, params):
        """Backward-compatibility handler for call_api."""
        api_path = params.get("api_path", "")
        args = params.get("args", [])
        kwargs = params.get("kwargs", {})

        # Handle well-known paths
        if api_path in ("Gimp.list_images", "Gimp.get_images"):
            return self._cmd_image_list({})
        elif api_path == "Gimp.displays_flush":
            return self._cmd_displays_flush({})

        # Try dynamic lookup
        try:
            target = Gimp
            for part in api_path.split("."):
                if part == "Gimp":
                    continue
                target = getattr(target, part)

            result = target(*args, **kwargs)
            return {"status": "success", "result": self._serialize_val(result)}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    # Strings shaped kind:id inside call_method args resolve to live objects.
    _REF_TARGETS = ("image", "layer", "item", "channel", "path", "display")
    _CALL_TARGETS = _REF_TARGETS + ("context", "gimp", "pdb")

    def _resolve_target_object(self, kind, ident):
        if kind == "image":
            return self._get_open_image(ident)
        if kind == "display":
            display = Gimp.Display.get_by_id(ident)
            if display is not None and display.is_valid():
                return display
            return None
        return Gimp.Item.get_by_id(ident)

    def _resolve_value(self, value):
        if isinstance(value, str):
            kind, sep, ident = value.partition(":")
            if sep and kind == "color":
                return self._parse_color(ident)
            if sep and ident.isdigit() and kind in self._REF_TARGETS:
                obj = self._resolve_target_object(kind, int(ident))
                if obj is None:
                    raise ValueError(f"No {kind} with id {ident}")
                return obj
            return value
        if isinstance(value, list):
            return [self._resolve_value(item) for item in value]
        if isinstance(value, dict):
            return {key: self._resolve_value(item) for key, item in value.items()}
        return value

    def _cmd_call_method(self, params):
        target = str(params.get("target", "")).lower()
        method = params.get("method")
        if not isinstance(method, str) or not method or method.startswith("_"):
            return {"status": "error", "message": "Missing or invalid 'method'"}

        target_id = params.get("id")
        try:
            if target in ("context", "gimp"):
                if target == "context" and not method.startswith("context_"):
                    return {"status": "error", "message": "The context target only calls context_* functions"}
                obj = Gimp
            elif target == "pdb":
                obj = Gimp.get_pdb()
            elif target in self._REF_TARGETS:
                if target_id is None:
                    return {"status": "error", "message": f"Missing 'id' for target {target}"}
                obj = self._resolve_target_object(target, int(target_id))
                if obj is None:
                    return {"status": "error", "message": f"No {target} with id {target_id}"}
            else:
                return {
                    "status": "error",
                    "message": f"Unknown target {target!r}; use one of {', '.join(self._CALL_TARGETS)}",
                }
        except (TypeError, ValueError) as e:
            return {"status": "error", "message": f"Invalid id: {e}"}

        if not hasattr(obj, method):
            return {"status": "error", "message": f"{target} has no method {method!r}"}

        args = params.get("args") or []
        kwargs = params.get("kwargs") or {}
        if not isinstance(args, (list, tuple)):
            return {"status": "error", "message": "'args' must be a list"}
        if not isinstance(kwargs, dict):
            return {"status": "error", "message": "'kwargs' must be an object"}
        try:
            resolved_args = [self._resolve_value(value) for value in args]
            resolved_kwargs = {key: self._resolve_value(value) for key, value in kwargs.items()}
        except ValueError as e:
            return {"status": "error", "message": str(e)}

        try:
            result = getattr(obj, method)(*resolved_args, **resolved_kwargs)
        except Exception as e:
            return {"status": "error", "message": f"{method} failed: {e}"}
        Gimp.displays_flush()
        return {"status": "success", "result": self._serialize_val(result)}


class MCPPlugin(Gimp.PlugIn):
    _server = None

    def do_set_i18n(self, procname):
        return False

    def do_query_procedures(self):
        return ["gimp-mcp-server"]

    def do_create_procedure(self, name):
        procedure = Gimp.Procedure.new(
            self, name, Gimp.PDBProcType.PLUGIN, self.run, None
        )
        procedure.set_menu_label("Start MCP Server")
        procedure.set_documentation(
            "Starts an MCP socket server to control GIMP externally via AI models",
            "Starts a local TCP socket server on port 9876 that enables external AI/MCP clients to inspect and edit images",
            name,
        )
        procedure.set_attribution("GIMP-MCP", "GIMP-MCP", "2024-2026")
        procedure.add_menu_path("<Image>/Filters/Development/")
        procedure.add_menu_path("<Image>/Tools/")

        procedure.add_enum_argument(
            "run-mode", "Run mode", "The run mode",
            Gimp.RunMode, Gimp.RunMode.INTERACTIVE,
            GObject.ParamFlags.READWRITE
        )
        procedure.add_int_argument(
            "port", "Port", "Port to listen on",
            1024, 65535, 9876,
            GObject.ParamFlags.READWRITE
        )
        return procedure

    def run(self, procedure, config, data):
        run_mode = Gimp.RunMode.INTERACTIVE
        port = 9876

        if config:
            if config.find_property("run-mode"):
                run_mode = config.get_property("run-mode")
            if config.find_property("port"):
                port = config.get_property("port")

        env_port = os.environ.get("GIMP_MCP_PORT")
        if env_port and env_port.isdigit():
            port = int(env_port)

        # Check if already running
        if self._server and self._server.is_running:
            return procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, GLib.Error())

        gi.require_version('Gtk', '3.0')
        from gi.repository import Gtk

        has_gui = False
        if run_mode == Gimp.RunMode.INTERACTIVE:
            try:
                gi.require_version('GimpUi', '3.0')
                from gi.repository import GimpUi
                GimpUi.init("gimp_mcp_server.py")
                has_gui, _ = Gtk.init_check()
            except Exception:
                has_gui = False

        if has_gui:
            started = self._run_gui(procedure, port)
        else:
            started = self._run_headless(procedure, port)

        if not started:
            return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error())
        return procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, GLib.Error())

    def _run_gui(self, procedure, port):
        from gi.repository import Gtk, Pango

        window = Gtk.Window(title="GIMP MCP Server")
        window.set_default_size(440, 280)
        window.set_position(Gtk.WindowPosition.CENTER)

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        vbox.set_border_width(12)
        window.add(vbox)

        # Status header
        status_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        icon = Gtk.Image.new_from_icon_name("network-server", Gtk.IconSize.LARGE_TOOLBAR)
        status_box.pack_start(icon, False, False, 0)

        status_label = Gtk.Label()
        status_box.pack_start(status_label, False, False, 0)
        vbox.pack_start(status_box, False, False, 0)

        # Activity log view
        log_frame = Gtk.Frame(label="Activity Log")
        log_view = Gtk.TextView()
        log_view.set_editable(False)
        log_view.set_cursor_visible(False)
        log_view.modify_font(Pango.FontDescription("monospace 9"))
        text_buf = log_view.get_buffer()

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_min_content_height(140)
        scrolled.add(log_view)
        log_frame.add(scrolled)
        vbox.pack_start(log_frame, True, True, 0)

        def append_log(text):
            end_iter = text_buf.get_end_iter()
            text_buf.insert(end_iter, text + "\n")
            log_view.scroll_to_iter(text_buf.get_end_iter(), 0.0, False, 0.0, 0.0)

        # Server instance
        self._server = MCPServer(port=port, log_cb=append_log)
        started = self._server.start()
        if started:
            status_label.set_markup(f"<b>GIMP MCP Server is active</b>\nListening on 127.0.0.1:{port}")
        else:
            status_label.set_markup(
                f"<b>Failed to start GIMP MCP Server</b>\nPort {port} may already be in use.\nSee the activity log."
            )

        # Stop button
        btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        btn_stop = Gtk.Button(label="Stop Server")
        btn_box.pack_end(btn_stop, False, False, 0)
        vbox.pack_start(btn_box, False, False, 0)

        def on_close(*args):
            if self._server:
                self._server.stop()
                self._server = None
            Gtk.main_quit()

        btn_stop.connect("clicked", on_close)
        window.connect("delete-event", on_close)

        window.show_all()
        Gtk.main()
        return started

    def _run_headless(self, procedure, port):
        self._server = MCPServer(port=port)
        if not self._server.start():
            self._server = None
            return False
        loop = GLib.MainLoop()
        try:
            loop.run()
        except KeyboardInterrupt:
            pass
        finally:
            if self._server:
                self._server.stop()
                self._server = None
        return True


Gimp.main(MCPPlugin.__gtype__, sys.argv)
