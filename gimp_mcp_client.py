#!/usr/bin/env python3
"""GIMP MCP Client / Server Bridge
Provides a Model Context Protocol (MCP) interface to control GIMP via TCP socket.
Compatible with GIMP 3.x and FastMCP.
"""

import os
import json
import select
import socket
import threading
import logging
from typing import Any, List, Optional
from mcp.server.fastmcp import FastMCP, Context

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger("GimpMCPClient")

__version__ = "0.6.0"

DEFAULT_HOST = os.environ.get("GIMP_MCP_HOST", "127.0.0.1")
DEFAULT_PORT = int(os.environ.get("GIMP_MCP_PORT", "9876"))
# The GIMP plugin guards each command with a 60s main-loop wait; leave margin
# so its TIMEOUT response wins over a client-side timeout. Override with
# GIMP_MCP_TIMEOUT (seconds) for long-running Python/PDB calls.
SOCKET_TIMEOUT = float(os.environ.get("GIMP_MCP_TIMEOUT", "90"))

# Commands that only read GIMP state. If the bridge connection dies before a
# response, these can be retried once without changing the image; mutating
# commands are never retried because they may have already executed.
READ_ONLY_COMMANDS = frozenset({
    "ping", "status",
    "image_list", "image_get", "image_file_get", "image_resolution_get",
    "image_metadata_get", "image_thumbnail",
    "layer_list", "layer_bounds", "layer_thumbnail",
    "list_channels", "list_paths", "list_fonts", "list_filters",
    "list_filter_operations", "list_resources", "list_load_formats",
    "list_export_formats", "list_buffers",
    "channel_info", "path_info", "text_info", "format_info",
    "filter_options", "get_export_options", "get_colors", "get_layer_mask",
    "get_pixel", "histogram", "grid_get", "guide_list", "guide_find",
    "palette_get", "buffer_list", "metadata_get", "parasite_get",
    "parasite_list", "sample_get", "sample_list", "selected_items_get",
    "selected_layers_get", "simulation_get", "color_profile_get",
    "link_layer_get", "vector_layer_get", "floating_sel_get",
    "context_get", "context_save", "pdb_info", "pdb_list", "help_topics",
})


class GimpConnection:
    """Manages persistent or auto-reconnecting TCP socket connection to GIMP plugin."""

    def __init__(self, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT):
        self.host = host
        self.port = port
        self.sock: Optional[socket.socket] = None
        self.file_in = None
        self._lock = threading.Lock()

    def connect(self):
        if self.sock:
            return
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(SOCKET_TIMEOUT)
            sock.connect((self.host, self.port))
            self.sock = sock
            self.file_in = sock.makefile('r', encoding='utf-8')
            logger.info(f"Connected to GIMP at {self.host}:{self.port}")
        except Exception as e:
            self.sock = None
            self.file_in = None
            raise ConnectionError(
                f"Could not connect to GIMP at {self.host}:{self.port}. "
                "Ensure GIMP is running and the MCP Server is started "
                "(Filters > Development > Start MCP Server or Tools > Start MCP Server). "
                f"Underlying error: {e}"
            )

    def close(self):
        if self.sock:
            try:
                self.sock.close()
            except Exception:
                pass
            self.sock = None
            self.file_in = None

    def _drop_if_closed(self):
        """Close a socket the server has shut down, before writing to it."""
        if not self.sock:
            return
        try:
            readable, _, _ = select.select([self.sock], [], [], 0)
        except (OSError, ValueError):
            readable = True
        if readable:
            self.close()

    def send_command(self, command: str, params: Optional[dict] = None,
                     retry: Optional[bool] = None) -> dict:
        # Serialize requests: FastMCP may call tools from several threads, and
        # one socket can only carry one request/response pair at a time.
        if retry is None:
            retry = command in READ_ONLY_COMMANDS
        attempts = 2 if retry else 1
        with self._lock:
            for attempt in range(1, attempts + 1):
                last_attempt = attempt == attempts
                try:
                    self._drop_if_closed()
                    if not self.sock:
                        self.connect()

                    payload = {
                        "command": command,
                        "type": command,  # Backwards compatibility
                        "params": params or {}
                    }
                    msg = json.dumps(payload) + "\n"
                    self.sock.sendall(msg.encode('utf-8'))
                    line = self.file_in.readline()
                    if not line:
                        raise ConnectionError("Server closed connection unexpectedly")
                    return json.loads(line)
                except (socket.timeout, TimeoutError) as e:
                    self.close()
                    if last_attempt:
                        note = (" (read-only command was retried once)" if retry
                                else " (mutating command was not retried)")
                        raise ConnectionError(
                            f"Timed out after {SOCKET_TIMEOUT:.0f}s waiting for GIMP{note}. "
                            "The command may still be running."
                        ) from e
                except ConnectionError as e:
                    self.close()
                    if last_attempt:
                        note = (" (read-only command was retried once)" if retry
                                else " (mutating command was not retried: it may have already executed)")
                        raise ConnectionError(f"Communication error with GIMP: {e}{note}") from e
                except (OSError, ValueError) as e:
                    # Socket errors are retryable for read-only commands; JSON
                    # decode errors are not (the server answered garbage).
                    self.close()
                    if isinstance(e, ValueError) or last_attempt:
                        raise ConnectionError(f"Communication error with GIMP: {e}") from e
            raise ConnectionError("Communication error with GIMP: no response")

# Global connection instance
_gimp_conn: Optional[GimpConnection] = None


def get_connection() -> GimpConnection:
    global _gimp_conn
    if _gimp_conn is None:
        _gimp_conn = GimpConnection()
    return _gimp_conn


def execute_cmd(command: str, params: Optional[dict] = None) -> str:
    """Helper to send command and return formatted JSON string or error."""
    try:
        conn = get_connection()
        res = conn.send_command(command, params)
        if res.get("status") == "success":
            if command == "run_python":
                return json.dumps(
                    {"output": res.get("output", ""), "result": res.get("result")},
                    indent=2,
                )
            return json.dumps(res.get("result", {}), indent=2)
        else:
            error = {"error": res.get("message", "Unknown error")}
            if res.get("code"):
                error["code"] = res["code"]
            return json.dumps(error, indent=2)
    except Exception as e:
        return json.dumps({"error": str(e)}, indent=2)


# Initialize FastMCP Server
mcp = FastMCP("GimpMCP", instructions="Control GNU Image Manipulation Program (GIMP 3.x) via Model Context Protocol.")


@mcp.tool()
def gimp_status() -> str:
    """Check connection status, GIMP version, and open images count.

    Returns:
    - JSON string with GIMP version, server status, and count of open images.
    """
    return execute_cmd("ping")


@mcp.tool()
def gimp_list_images() -> str:
    """List all open images in GIMP with their IDs, dimensions, and names.

    Returns:
    - JSON list of images.
    """
    return execute_cmd("image_list")


@mcp.tool()
def gimp_get_image(image_id: Optional[int] = None) -> str:
    """Get detailed information for a specific image, including layers and dimensions.
    If image_id is omitted, returns info for the first open image.

    Parameters:
    - image_id: The ID of the image (optional)

    Returns:
    - JSON object with image width, height, resolution, and layer hierarchy.
    """
    params = {}
    if image_id is not None:
        params["image_id"] = image_id
    return execute_cmd("image_get", params)


@mcp.tool()
def gimp_create_image(width: int = 800, height: int = 600, fill_type: str = "WHITE") -> str:
    """Create a new image in GIMP with a default background layer.

    Parameters:
    - width: Width of the image in pixels (default 800)
    - height: Height of the image in pixels (default 600)
    - fill_type: Fill background with 'WHITE', 'TRANSPARENT', 'FOREGROUND', or 'BACKGROUND'

    Returns:
    - JSON object with new image_id and layer_id.
    """
    return execute_cmd("image_new", {
        "width": width,
        "height": height,
        "fill_type": fill_type
    })


@mcp.tool()
def gimp_list_layers(image_id: int) -> str:
    """List all layers in an image.

    Parameters:
    - image_id: The ID of the image

    Returns:
    - JSON list of layers with ID, name, dimensions, opacity, and visibility.
    """
    return execute_cmd("layer_list", {"image_id": image_id})


@mcp.tool()
def gimp_create_layer(
    image_id: int,
    name: str = "New Layer",
    width: int = 0,
    height: int = 0,
    opacity: float = 100.0,
    position: int = 0
) -> str:
    """Add a new layer to an image.

    Parameters:
    - image_id: The target image ID
    - name: Layer name (default 'New Layer')
    - width: Layer width (default 0 matches image width)
    - height: Layer height (default 0 matches image height)
    - opacity: Layer opacity from 0.0 to 100.0
    - position: Stack position in the image (0 is top)

    Returns:
    - JSON object with new layer_id.
    """
    params = {
        "image_id": image_id,
        "name": name,
        "opacity": opacity,
        "position": position
    }
    if width > 0:
        params["width"] = width
    if height > 0:
        params["height"] = height
    return execute_cmd("layer_new", params)


@mcp.tool()
def gimp_set_layer_visibility(layer_id: int, visible: bool = True) -> str:
    """Show or hide a layer.

    Parameters:
    - layer_id: The ID of the layer
    - visible: True to show, False to hide

    Returns:
    - Success or error status.
    """
    return execute_cmd("layer_set_visible", {"layer_id": layer_id, "visible": visible})


@mcp.tool()
def gimp_set_layer_opacity(layer_id: int, opacity: float = 100.0) -> str:
    """Set the opacity of a layer.

    Parameters:
    - layer_id: The ID of the layer
    - opacity: Opacity from 0.0 (transparent) to 100.0 (opaque)

    Returns:
    - Success or error status.
    """
    return execute_cmd("layer_set_opacity", {"layer_id": layer_id, "opacity": opacity})


@mcp.tool()
def gimp_remove_layer(image_id: int, layer_id: int) -> str:
    """Delete a layer from an image.

    Parameters:
    - image_id: The ID of the image
    - layer_id: The ID of the layer to remove

    Returns:
    - Success or error status.
    """
    return execute_cmd("layer_remove", {"image_id": image_id, "layer_id": layer_id})


@mcp.tool()
def gimp_select_polygon(image_id: int, points: list, operation: str = "REPLACE", feather: float = 0.0) -> str:
    """Create a polygon selection over an image.

    Parameters:
    - image_id: The ID of the image
    - points: List of [x, y] pairs, or a flat [x1, y1, x2, y2, ...] list
    - operation: Selection operation: 'REPLACE', 'ADD', 'SUBTRACT', or 'INTERSECT'
    - feather: Optional feather radius in pixels

    Returns:
    - JSON object with the selection bounds.
    """
    return execute_cmd("select_polygon", {
        "image_id": image_id,
        "points": points,
        "operation": operation,
        "feather": feather,
    })


@mcp.tool()
def gimp_select_freehand(image_id: int, points: list, operation: str = "REPLACE", feather: float = 0.0, smooth: int = 0) -> str:
    """Create a freehand/lasso selection from a closed path of points.

    Parameters:
    - image_id: The ID of the image
    - points: List of [x, y] pairs, or a flat [x1, y1, x2, y2, ...] list
    - operation: Selection operation: 'REPLACE', 'ADD', 'SUBTRACT', or 'INTERSECT'
    - feather: Optional feather radius in pixels
    - smooth: Number of closed-path smoothing passes (0-5)

    Returns:
    - JSON object with the selection bounds.
    """
    return execute_cmd("select_freehand", {
        "image_id": image_id,
        "points": points,
        "operation": operation,
        "feather": feather,
        "smooth": smooth,
    })


@mcp.tool()
def gimp_select_foreground(image_id: int, layer_id: int, mask_layer_id: int, mode: str = "MATTING") -> str:
    """Extract a foreground selection using a trimap layer.

    Parameters:
    - image_id: The ID of the image
    - layer_id: Source layer to extract from
    - mask_layer_id: Trimap layer; white=foreground, black=background, gray=uncertain
    - mode: Extraction mode, currently 'MATTING'

    Returns:
    - JSON object with the extracted selection bounds.
    """
    return execute_cmd("select_foreground", {
        "image_id": image_id,
        "layer_id": layer_id,
        "mask_layer_id": mask_layer_id,
        "mode": mode,
    })


@mcp.tool()
def gimp_select_none(image_id: int) -> str:
    """Clear the current selection on an image.

    Parameters:
    - image_id: The ID of the image

    Returns:
    - JSON object confirming the selection was cleared.
    """
    return execute_cmd("select_none", {"image_id": image_id})


@mcp.tool()
def gimp_invert_selection(image_id: int) -> str:
    """Invert the current selection on an image.

    Parameters:
    - image_id: The ID of the image

    Returns:
    - JSON object with the inverted selection bounds.
    """
    return execute_cmd("invert_selection", {"image_id": image_id})


@mcp.tool()
def gimp_clear_selection(image_id: int, layer_id: int) -> str:
    """Clear the pixels inside the current selection of a layer.

    Parameters:
    - image_id: The ID of the image
    - layer_id: The ID of the layer to clear

    Returns:
    - JSON object confirming the selected pixels were cleared.
    """
    return execute_cmd("clear_selection", {"image_id": image_id, "layer_id": layer_id})


@mcp.tool()
def gimp_crop_to_selection(image_id: int) -> str:
    """Crop an image to its current selection bounds.

    Parameters:
    - image_id: The ID of the image

    Returns:
    - JSON object with the new image dimensions and crop origin.
    """
    return execute_cmd("crop_to_selection", {"image_id": image_id})


@mcp.tool()
def gimp_autocrop(image_id: int, layer_id: Optional[int] = None, margin: int = 0) -> str:
    """Crop an image to the visible pixels of a layer.

    Parameters:
    - image_id: The ID of the image
    - layer_id: Layer whose alpha bounds define the crop (defaults to the top layer)
    - margin: Extra pixels to keep around the visible bounds

    Returns:
    - JSON object with the new image dimensions and crop origin.
    """
    params = {"image_id": image_id, "margin": margin}
    if layer_id is not None:
        params["layer_id"] = layer_id
    return execute_cmd("autocrop", params)


@mcp.tool()
def gimp_resize_canvas(image_id: int, width: int, height: int, offset_x: int = 0, offset_y: int = 0) -> str:
    """Resize an image's canvas, moving its layers by the given offsets.

    Parameters:
    - image_id: The ID of the image
    - width: New canvas width
    - height: New canvas height
    - offset_x: Horizontal offset applied to the layers
    - offset_y: Vertical offset applied to the layers

    Returns:
    - JSON object with the new canvas dimensions.
    """
    return execute_cmd("resize_canvas", {
        "image_id": image_id,
        "width": width,
        "height": height,
        "offset_x": offset_x,
        "offset_y": offset_y,
    })


@mcp.tool()
def gimp_open_file(file_path: str) -> str:
    """Open an image file from disk into GIMP.

    Parameters:
    - file_path: Absolute or relative path to the image file

    Returns:
    - JSON object with opened image_id and dimensions.
    """
    return execute_cmd("file_load", {"path": file_path})


@mcp.tool()
def gimp_save_image(image_id: int, file_path: str) -> str:
    """Save or export an image to disk (PNG, JPEG, TIFF, XCF, etc.).

    Parameters:
    - image_id: The ID of the image to save
    - file_path: Target file path on disk

    Returns:
    - JSON object confirming saved path.
    """
    return execute_cmd("file_save", {"image_id": image_id, "path": file_path})


@mcp.tool()
def gimp_apply_filter(drawable_id: int, filter_name: str = "gegl:gaussian-blur",
                      properties: Optional[dict] = None) -> str:
    """Apply a GEGL filter to a drawable/layer.

    Parameters:
    - drawable_id: The ID of the layer/drawable
    - filter_name: GEGL operation name (e.g. 'gegl:gaussian-blur', 'gegl:sepia', 'gegl:pixelize')
    - properties: Dictionary of filter properties (e.g. {'std-dev-x': 5.0, 'std-dev-y': 5.0})

    Returns:
    - Status message.
    """
    return execute_cmd("apply_filter", {
        "drawable_id": drawable_id,
        "filter": filter_name,
        "properties": properties or {},
    })


@mcp.tool()
def gimp_execute_pdb(procedure_name: str, args: Optional[dict] = None) -> str:
    """Execute any procedure from the GIMP Procedural Database (PDB).

    Parameters:
    - procedure_name: Name of the procedure (e.g. 'gimp-image-scale', 'gimp-drawable-invert')
    - args: Dictionary of argument names and values

    Returns:
    - JSON string of procedure return values.
    """
    return execute_cmd("pdb_call", {"procedure": procedure_name, "args": args or {}})


@mcp.tool()
def gimp_search_pdb(filter_text: str = "") -> str:
    """Search available procedures in GIMP's Procedural Database (PDB).

    Parameters:
    - filter_text: Search substring to filter procedures by name (e.g. 'scale', 'blur', 'layer')

    Returns:
    - JSON list of matching procedures and their blurbs.
    """
    return execute_cmd("pdb_list", {"filter": filter_text})


@mcp.tool()
def gimp_get_pdb_info(procedure_name: str) -> str:
    """Get detailed documentation and argument specifications for a PDB procedure.

    Parameters:
    - procedure_name: The procedure name to inspect

    Returns:
    - JSON object with documentation, arguments, and return value types.
    """
    return execute_cmd("pdb_info", {"procedure": procedure_name})


@mcp.tool()
def gimp_run_python(code: str) -> str:
    """Execute custom Python code inside GIMP's environment for advanced tasks.
    In the scope: Gimp, Gegl, GLib, Gio. Set variable 'result' to return data.

    Parameters:
    - code: Python code snippet to execute inside GIMP

    Returns:
    - JSON object with captured stdout output and result value.
    """
    return execute_cmd("run_python", {"code": code})


@mcp.tool()
def gimp_refresh_display() -> str:
    """Flush and update GIMP's display windows so all changes are visible immediately.

    Returns:
    - Success status.
    """
    return execute_cmd("displays_flush")


@mcp.tool()
def gimp_select_rectangle(
    image_id: int,
    x: int,
    y: int,
    width: int,
    height: int,
    operation: str = "REPLACE",
    feather: float = 0.0,
) -> str:
    """Select a rectangular region.
    operation: REPLACE, ADD, SUBTRACT, or INTERSECT. feather softens the edge in pixels.
    """
    return execute_cmd("select_rectangle", {
        "image_id": image_id,
        "x": x,
        "y": y,
        "width": width,
        "height": height,
        "operation": operation,
        "feather": feather,
    })


@mcp.tool()
def gimp_select_ellipse(
    image_id: int,
    x: int,
    y: int,
    width: int,
    height: int,
    operation: str = "REPLACE",
    feather: float = 0.0,
) -> str:
    """Select an ellipse inside the given bounding box.
    operation: REPLACE, ADD, SUBTRACT, or INTERSECT. feather softens the edge in pixels.
    """
    return execute_cmd("select_ellipse", {
        "image_id": image_id,
        "x": x,
        "y": y,
        "width": width,
        "height": height,
        "operation": operation,
        "feather": feather,
    })


@mcp.tool()
def gimp_select_all(image_id: int) -> str:
    """Select the whole canvas."""
    return execute_cmd("select_all", {"image_id": image_id})


@mcp.tool()
def gimp_select_by_color(
    image_id: int,
    color: Any,
    layer_id: Optional[int] = None,
    threshold: Optional[float] = None,
    operation: str = "REPLACE",
) -> str:
    """Select pixels matching a color on a layer (defaults to the top layer).
    color: name, '#rrggbb', or [r, g, b(, a)] in 0.0-1.0.
    threshold: 0.0-1.0 tolerance; omit to use GIMP's current sample threshold.
    """
    params = {"image_id": image_id, "color": color, "operation": operation}
    if layer_id is not None:
        params["layer_id"] = layer_id
    if threshold is not None:
        params["threshold"] = threshold
    return execute_cmd("select_by_color", params)


@mcp.tool()
def gimp_modify_selection(image_id: int, operation: str = "GROW", amount: float = 1.0) -> str:
    """Grow, shrink, border, or feather the current selection.
    operation: GROW, SHRINK, BORDER (whole pixels), or FEATHER (soft pixels).
    """
    return execute_cmd("selection_modify", {
        "image_id": image_id,
        "operation": operation,
        "amount": amount,
    })


@mcp.tool()
def gimp_fill(layer_id: int, color: Any = None, fill_type: str = "FOREGROUND") -> str:
    """Fill a layer: only the selected area when a selection exists, otherwise the whole layer.
    color: name, '#rrggbb', or [r, g, b(, a)]; becomes the foreground color.
    fill_type: FOREGROUND (default), BACKGROUND, WHITE, TRANSPARENT, or PATTERN.
    """
    params = {"layer_id": layer_id, "fill_type": fill_type}
    if color is not None:
        params["color"] = color
    return execute_cmd("fill", params)


@mcp.tool()
def gimp_fill_polygon(
    image_id: int,
    points: list,
    color: Any,
    feather: float = 0.0,
    layer_id: Optional[int] = None,
    operation: str = "REPLACE",
    keep_selection: bool = False,
) -> str:
    """Draw a filled polygon in one call: select the points, then fill them with a color.
    points: list of [x, y] pairs or a flat [x1, y1, x2, y2, ...] list.
    The selection is cleared afterwards unless keep_selection is true.
    """
    params = {
        "image_id": image_id,
        "points": points,
        "color": color,
        "feather": feather,
        "operation": operation,
        "keep_selection": keep_selection,
    }
    if layer_id is not None:
        params["layer_id"] = layer_id
    return execute_cmd("fill_polygon", params)


@mcp.tool()
def gimp_stroke_selection(
    image_id: int,
    layer_id: Optional[int] = None,
    width: float = 2.0,
    color: Any = None,
) -> str:
    """Outline the current selection on a layer (defaults to the top layer).
    width: line width in pixels. color: optional stroke color; omit to keep the foreground color.
    """
    params = {"image_id": image_id, "width": width}
    if layer_id is not None:
        params["layer_id"] = layer_id
    if color is not None:
        params["color"] = color
    return execute_cmd("stroke_selection", params)


@mcp.tool()
def gimp_scale_image(image_id: int, width: int, height: int) -> str:
    """Scale the whole image (all layers) to new pixel dimensions."""
    return execute_cmd("scale_image", {"image_id": image_id, "width": width, "height": height})


@mcp.tool()
def gimp_flatten_image(image_id: int) -> str:
    """Merge every visible layer into one, dropping hidden layers and transparency."""
    return execute_cmd("flatten_image", {"image_id": image_id})


@mcp.tool()
def gimp_apply_image_policy(image_id: int, policy: str, interactive: bool = False) -> str:
    """Apply an import policy: rotate (EXIF orientation) or color-profile conversion."""
    return execute_cmd("image_policy", {"image_id": image_id, "policy": policy,
                                        "interactive": interactive})


@mcp.tool()
def gimp_clean_image(image_id: int) -> str:
    """Reset the image's dirty count to zero WITHOUT saving (gimp-image-clean-all)."""
    return execute_cmd("image_clean", {"image_id": image_id})


@mcp.tool()
def gimp_image_tattoo_state(image_id: int, state: Optional[int] = None) -> str:
    """Read or set the image's tattoo counter."""
    params = {"image_id": image_id}
    if state is not None:
        params["state"] = state
    return execute_cmd("image_tattoo", params)


@mcp.tool()
def gimp_set_image_file(image_id: int, path: str) -> str:
    """Mark the image's file path (what Save uses); does not write anything."""
    return execute_cmd("image_file_set", {"image_id": image_id, "path": path})


@mcp.tool()
def gimp_set_component(image_id: int, component: str,
                       active: Optional[bool] = None,
                       visible: Optional[bool] = None) -> str:
    """Toggle an image component (RED/GREEN/BLUE/GRAY/INDEXED/ALPHA) active or visible."""
    params = {"image_id": image_id, "component": component}
    if active is not None:
        params["active"] = active
    if visible is not None:
        params["visible"] = visible
    return execute_cmd("image_component", params)


@mcp.tool()
def gimp_set_frozen(image_id: int, target: str, frozen: bool = True) -> str:
    """Freeze/thaw the layer, path, or channel list so bulk edits render once."""
    return execute_cmd("image_frozen", {"image_id": image_id, "target": target,
                                        "frozen": frozen})


@mcp.tool()
def gimp_close_image(image_id: int) -> str:
    """Close an image without saving, deleting the displays this server created for it.
    Fails for tabs the user opened, which GIMP 3 does not let a plug-in close.
    """
    return execute_cmd("close_image", {"image_id": image_id})


@mcp.tool()
def gimp_scale_layer(layer_id: int, width: int, height: int, local_origin: bool = False) -> str:
    """Scale a single layer to new pixel dimensions."""
    return execute_cmd("layer_scale", {
        "layer_id": layer_id,
        "width": width,
        "height": height,
        "local_origin": local_origin,
    })


@mcp.tool()
def gimp_resize_layer(layer_id: int, width: int, height: int, offset_x: int = 0, offset_y: int = 0) -> str:
    """Resize a layer to new dimensions, moving its content by the given offsets."""
    return execute_cmd("layer_resize", {
        "layer_id": layer_id,
        "width": width,
        "height": height,
        "offset_x": offset_x,
        "offset_y": offset_y,
    })


@mcp.tool()
def gimp_resize_layer_to_image(layer_id: int) -> str:
    """Resize a layer so it covers the whole image canvas."""
    return execute_cmd("layer_resize_to_image", {"layer_id": layer_id})


@mcp.tool()
def gimp_flip_layer(layer_id: int, direction: str = "HORIZONTAL") -> str:
    """Flip a layer in place. direction: HORIZONTAL or VERTICAL. Clear the selection first."""
    return execute_cmd("layer_flip", {"layer_id": layer_id, "direction": direction})


@mcp.tool()
def gimp_rotate_layer(layer_id: int, degrees: int = 90) -> str:
    """Rotate a layer in place. degrees: 90, 180, or 270. Clear the selection first."""
    return execute_cmd("layer_rotate", {"layer_id": layer_id, "degrees": degrees})


@mcp.tool()
def gimp_offset_layer(layer_id: int, offset_x: int = 0, offset_y: int = 0, wrap: str = "TRANSPARENT", color: Any = None) -> str:
    """Move a layer's content by an offset.
    wrap: TRANSPARENT, WRAP_AROUND, or COLOR (fill the gap with `color`, default black).
    """
    params = {
        "layer_id": layer_id,
        "offset_x": offset_x,
        "offset_y": offset_y,
        "wrap": wrap,
    }
    if color is not None:
        params["color"] = color
    return execute_cmd("layer_offset", params)


@mcp.tool()
def gimp_duplicate_layer(layer_id: int, name: Optional[str] = None) -> str:
    """Duplicate a layer, inserting the copy directly above the source."""
    params = {"layer_id": layer_id}
    if name is not None:
        params["name"] = name
    return execute_cmd("layer_duplicate", params)


@mcp.tool()
def gimp_set_layer_name(layer_id: int, name: str) -> str:
    """Rename a layer."""
    return execute_cmd("layer_set_name", {"layer_id": layer_id, "name": name})


@mcp.tool()
def gimp_add_layer_mask(layer_id: int, mask_type: str = "WHITE") -> str:
    """Add a layer mask.
    mask_type: WHITE, BLACK, ALPHA, ALPHA_TRANSFER, SELECTION, or COPY (CHANNEL is unsupported).
    """
    return execute_cmd("layer_add_mask", {"layer_id": layer_id, "mask_type": mask_type})


@mcp.tool()
def gimp_remove_layer_mask(layer_id: int, mode: str = "APPLY") -> str:
    """Remove a layer mask, applying it to the layer (APPLY) or dropping it (DISCARD)."""
    return execute_cmd("layer_remove_mask", {"layer_id": layer_id, "mode": mode})


@mcp.tool()
def gimp_set_mask_visibility(layer_id: int, visible: bool = True) -> str:
    """Show or hide a layer's mask in the canvas."""
    return execute_cmd("layer_mask_show", {"layer_id": layer_id, "visible": visible})


@mcp.tool()
def gimp_set_mask_editing(layer_id: int, editing: bool = True) -> str:
    """Switch the layer's paint target between the layer and its mask."""
    return execute_cmd("layer_mask_edit", {"layer_id": layer_id, "editing": editing})


@mcp.tool()
def gimp_raise_layer(layer_id: int, to_end: bool = False) -> str:
    """Move a layer one step up, or to the top of its level with to_end=True."""
    return execute_cmd("layer_raise", {"layer_id": layer_id, "to_end": to_end})


@mcp.tool()
def gimp_lower_layer(layer_id: int, to_end: bool = False) -> str:
    """Move a layer one step down, or to the bottom of its level with to_end=True."""
    return execute_cmd("layer_lower", {"layer_id": layer_id, "to_end": to_end})


@mcp.tool()
def gimp_reorder_layer(layer_id: int, position: int) -> str:
    """Move a layer to an absolute stack position (0 is the top layer)."""
    return execute_cmd("layer_reorder", {"layer_id": layer_id, "position": position})


@mcp.tool()
def gimp_add_alpha(layer_id: int) -> str:
    """Add an alpha channel to a layer that lacks one."""
    return execute_cmd("layer_add_alpha", {"layer_id": layer_id})


@mcp.tool()
def gimp_remove_alpha(layer_id: int) -> str:
    """Flatten a layer, removing its alpha channel."""
    return execute_cmd("layer_remove_alpha", {"layer_id": layer_id})


@mcp.tool()
def gimp_select_round_rectangle(
    image_id: int,
    x: int,
    y: int,
    width: int,
    height: int,
    corner_radius_x: float = 0.0,
    corner_radius_y: float = 0.0,
    operation: str = "REPLACE",
    feather: float = 0.0,
) -> str:
    """Select a rectangle with rounded corners (radii in pixels)."""
    return execute_cmd("select_round_rectangle", {
        "image_id": image_id,
        "x": x,
        "y": y,
        "width": width,
        "height": height,
        "corner_radius_x": corner_radius_x,
        "corner_radius_y": corner_radius_y,
        "operation": operation,
        "feather": feather,
    })


@mcp.tool()
def gimp_select_contiguous(
    image_id: int,
    x: int,
    y: int,
    layer_id: Optional[int] = None,
    threshold: Optional[float] = None,
    sample_merged: bool = False,
    operation: str = "REPLACE",
    feather: float = 0.0,
) -> str:
    """Select the connected region of similar color at (x, y) — the fuzzy/contiguous select.
    threshold: 0.0-1.0 tolerance; omit to use GIMP's current sample threshold.
    sample_merged: match against all visible layers, not just the given layer.
    """
    params = {
        "image_id": image_id,
        "x": x,
        "y": y,
        "sample_merged": sample_merged,
        "operation": operation,
        "feather": feather,
    }
    if layer_id is not None:
        params["layer_id"] = layer_id
    if threshold is not None:
        params["threshold"] = threshold
    return execute_cmd("select_contiguous", params)


@mcp.tool()
def gimp_merge_visible_layers(image_id: int, merge_type: str = "EXPAND_AS_NECESSARY") -> str:
    """Merge every visible layer into one.
    merge_type: EXPAND_AS_NECESSARY, CLIP_TO_IMAGE, CLIP_TO_BOTTOM_LAYER, or FLATTEN_IMAGE.
    """
    return execute_cmd("merge_visible_layers", {"image_id": image_id, "merge_type": merge_type})


@mcp.tool()
def gimp_merge_down(image_id: int, layer_id: int, merge_type: str = "EXPAND_AS_NECESSARY") -> str:
    """Merge a layer into the one below it."""
    return execute_cmd("merge_down", {
        "image_id": image_id,
        "layer_id": layer_id,
        "merge_type": merge_type,
    })


@mcp.tool()
def gimp_duplicate_image(image_id: int) -> str:
    """Duplicate a whole image (all layers) into a new view."""
    return execute_cmd("duplicate_image", {"image_id": image_id})


@mcp.tool()
def gimp_export_image(
    image_id: int,
    file_path: str,
    format: Optional[str] = None,
    options: Optional[dict] = None,
) -> str:
    """Export an image with explicit file-format options (PNG, JPEG, TIFF, WebP, PSD, PDF, GIF, …).
    format: inferred from the path extension when omitted (jpg/tif/heic aliases accepted).
    options: format procedure properties, e.g. {"compression": 9} or {"quality": 95};
    use gimp_get_export_options to list valid names, types, and defaults.
    """
    params = {"image_id": image_id, "path": file_path, "options": options or {}}
    if format is not None:
        params["format"] = format
    return execute_cmd("export_image", params)


@mcp.tool()
def gimp_list_export_formats() -> str:
    """List every export format GIMP provides, with its PDB procedure name."""
    return execute_cmd("list_export_formats")


@mcp.tool()
def gimp_get_export_options(format: str) -> str:
    """List a format's export options (name, type, default, description) before calling gimp_export_image."""
    return execute_cmd("get_export_options", {"format": format})


@mcp.tool()
def gimp_call_method(
    target: str,
    method: str,
    id: Optional[int] = None,
    args: Optional[list] = None,
    kwargs: Optional[dict] = None,
) -> str:
    """Call any GIMP API method on an object — the escape hatch for procedures whose PDB form needs arrays.
    target: image, layer, item, channel, path, display (with id), or context, gimp, pdb.
    Strings like "layer:12", "image:3", or "color:#ff8800" inside args or kwargs are resolved to live
    objects/colors, so gimp_call_method("image", "set_selected_layers", id=3, args=[["layer:12"]]) works.
    Arbitrary API access: same trust level as gimp_run_python.
    """
    params = {"target": target, "method": method,
              "args": args or [], "kwargs": kwargs or {}}
    if id is not None:
        params["id"] = id
    return execute_cmd("call_method", params)


@mcp.tool()
def gimp_create_text_layer(
    image_id: int,
    text: str,
    font: str = "Sans-serif",
    size: float = 48.0,
    unit: str = "PIXEL",
    color: Any = None,
    x: int = 0,
    y: int = 0,
    name: Optional[str] = None,
    position: int = 0,
) -> str:
    """Add a text layer to an image. The layer auto-sizes to the rendered text.
    font: any family from gimp_list_fonts (e.g. "Sans-serif", "DejaVu Sans").
    unit: PIXEL, INCH, MM, POINT, or PERCENT. color: optional fill color.
    x/y: layer offsets. position: stack position (0 is the top).
    """
    params = {
        "image_id": image_id,
        "text": text,
        "font": font,
        "size": size,
        "unit": unit,
        "x": x,
        "y": y,
        "position": position,
    }
    if color is not None:
        params["color"] = color
    if name is not None:
        params["name"] = name
    return execute_cmd("text_layer_new", params)


@mcp.tool()
def gimp_set_text(layer_id: int, text: str) -> str:
    """Replace the text of a text layer; the layer resizes to fit."""
    return execute_cmd("text_set", {"layer_id": layer_id, "text": text})


@mcp.tool()
def gimp_set_text_font(layer_id: int, font: str, size: Optional[float] = None, unit: str = "PIXEL") -> str:
    """Change a text layer's font family and optionally its size."""
    params = {"layer_id": layer_id, "font": font, "unit": unit}
    if size is not None:
        params["size"] = size
    return execute_cmd("text_set_font", params)


@mcp.tool()
def gimp_set_text_color(layer_id: int, color: Any) -> str:
    """Set a text layer's fill color (name, '#rrggbb', or [r, g, b(, a)] in 0.0-1.0)."""
    return execute_cmd("text_set_color", {"layer_id": layer_id, "color": color})


@mcp.tool()
def gimp_set_text_justification(layer_id: int, justification: str = "LEFT") -> str:
    """Set text alignment: LEFT, CENTER, RIGHT, or FILL."""
    return execute_cmd("text_set_justification", {"layer_id": layer_id, "justification": justification})


@mcp.tool()
def gimp_get_text_info(layer_id: int) -> str:
    """Report a text layer's text, font, size, unit, color, justification, and bounds."""
    return execute_cmd("text_info", {"layer_id": layer_id})


@mcp.tool()
def gimp_set_text_markup(layer_id: int, markup: str) -> str:
    """Set Pango markup on a text layer (replaces plain text; gimp_set_text clears it)."""
    return execute_cmd("text_set_markup", {"layer_id": layer_id, "markup": markup})


@mcp.tool()
def gimp_set_text_layout(layer_id: int,
                         line_spacing: Optional[float] = None,
                         letter_spacing: Optional[float] = None,
                         indent: Optional[float] = None,
                         language: Optional[str] = None,
                         antialias: Optional[bool] = None,
                         kerning: Optional[bool] = None,
                         base_direction: Optional[str] = None,
                         box_width: Optional[float] = None,
                         box_height: Optional[float] = None) -> str:
    """Adjust text layout: spacing, indent, language, antialias, kerning, direction, and box size.

    base_direction accepts LTR/RTL/TTB_*; box_width+box_height resize the text box."""
    params = {"layer_id": layer_id}
    for key, value in (("line_spacing", line_spacing), ("letter_spacing", letter_spacing),
                       ("indent", indent), ("language", language), ("antialias", antialias),
                       ("kerning", kerning), ("base_direction", base_direction),
                       ("box_width", box_width), ("box_height", box_height)):
        if value is not None:
            params[key] = value
    return execute_cmd("text_set_layout", params)


@mcp.tool()
def gimp_set_text_outline(layer_id: int, enabled: Optional[bool] = None, color: Any = None,
                          width: Optional[float] = None, unit: str = "PIXEL",
                          antialias: Optional[bool] = None, cap_style: Optional[str] = None,
                          join_style: Optional[str] = None, miter_limit: Optional[float] = None) -> str:
    """Configure the text outline: enabled, colour, width (with unit), caps, joins, miter limit."""
    params = {"layer_id": layer_id, "unit": unit}
    for key, value in (("enabled", enabled), ("color", color), ("width", width),
                       ("antialias", antialias), ("cap_style", cap_style),
                       ("join_style", join_style), ("miter_limit", miter_limit)):
        if value is not None:
            params[key] = value
    return execute_cmd("text_set_outline", params)


@mcp.tool()
def gimp_list_fonts(filter: Optional[str] = None) -> str:
    """List available font families, optionally filtered by a substring or pattern."""
    params = {}
    if filter:
        params["filter"] = filter
    return execute_cmd("list_fonts", params)


@mcp.tool()
def gimp_get_colors() -> str:
    """Return the context foreground and background colors as linear RGBA lists."""
    return execute_cmd("get_colors")


@mcp.tool()
def gimp_set_colors(foreground: Any = None, background: Any = None) -> str:
    """Set the context foreground and/or background color (name, '#rrggbb', or [r, g, b(, a)])."""
    params = {}
    if foreground is not None:
        params["foreground"] = foreground
    if background is not None:
        params["background"] = background
    return execute_cmd("set_colors", params)


@mcp.tool()
def gimp_swap_colors() -> str:
    """Swap the context foreground and background colors."""
    return execute_cmd("swap_colors")


@mcp.tool()
def gimp_reset_colors() -> str:
    """Reset the context colors to GIMP's defaults (black/white)."""
    return execute_cmd("reset_colors")


@mcp.tool()
def gimp_levels_stretch(layer_id: int) -> str:
    """Auto-stretch intensity levels over the drawable's 0-255 range."""
    return execute_cmd("levels_stretch", {"layer_id": layer_id})


@mcp.tool()
def gimp_extract_component(layer_id: int, component: str,
                           invert: bool = False, linear: bool = False) -> str:
    """Reduce a drawable to one colour component in place (RED/GREEN/BLUE/GRAY/INDEXED/ALPHA)."""
    return execute_cmd("extract_component", {"layer_id": layer_id, "component": component,
                                             "invert": invert, "linear": linear})


@mcp.tool()
def gimp_shadow_buffer(layer_id: int, action: str, undo: bool = True) -> str:
    """Merge the drawable's shadow buffer into it, or free the shadow data.

    The shadow buffer is a Gegl.Buffer (not a GimpDrawable); get_pixel cannot read it."""
    return execute_cmd("shadow_buffer", {"layer_id": layer_id, "action": action, "undo": undo})


@mcp.tool()
def gimp_invert(layer_id: int, linear: bool = False) -> str:
    """Invert a layer. linear=True inverts in linear light instead of sRGB values."""
    return execute_cmd("invert", {"layer_id": layer_id, "linear": linear})


@mcp.tool()
def gimp_desaturate(layer_id: int, mode: str = "LUMINANCE") -> str:
    """Desaturate a layer. mode: LUMINANCE, LUMA, LIGHTNESS, AVERAGE, or VALUE."""
    return execute_cmd("desaturate", {"layer_id": layer_id, "mode": mode})


@mcp.tool()
def gimp_brightness_contrast(layer_id: int, brightness: float = 0.0, contrast: float = 0.0) -> str:
    """Adjust brightness and contrast, each between -1.0 and 1.0."""
    return execute_cmd("brightness_contrast", {
        "layer_id": layer_id,
        "brightness": brightness,
        "contrast": contrast,
    })


@mcp.tool()
def gimp_colorize(layer_id: int, hue: float = 0.0, saturation: float = 0.0, lightness: float = 0.0) -> str:
    """Colorize a layer: hue 0-360, saturation and lightness -100..100."""
    return execute_cmd("colorize", {
        "layer_id": layer_id,
        "hue": hue,
        "saturation": saturation,
        "lightness": lightness,
    })


@mcp.tool()
def gimp_posterize(layer_id: int, levels: int = 4) -> str:
    """Reduce a layer to a number of tonal levels (2-256)."""
    return execute_cmd("posterize", {"layer_id": layer_id, "levels": levels})


@mcp.tool()
def gimp_threshold(layer_id: int, low: float = 0.5, high: float = 1.0, channel: str = "VALUE") -> str:
    """Threshold a layer: values between low and high become white, the rest black (0.0-1.0).
    channel: VALUE, LUMINANCE, RED, GREEN, BLUE, or ALPHA.
    """
    return execute_cmd("threshold", {
        "layer_id": layer_id,
        "low": low,
        "high": high,
        "channel": channel,
    })


@mcp.tool()
def gimp_list_channels(image_id: int) -> str:
    """List an image's channels with name, size, opacity, visibility, and color."""
    return execute_cmd("list_channels", {"image_id": image_id})


@mcp.tool()
def gimp_create_channel(image_id: int, name: str = "Channel", width: Optional[int] = None,
                        height: Optional[int] = None, opacity: float = 100.0, color: Any = None) -> str:
    """Add an empty channel (defaults to the image size and a black color)."""
    params = {"image_id": image_id, "name": name, "opacity": opacity}
    if width is not None:
        params["width"] = width
    if height is not None:
        params["height"] = height
    if color is not None:
        params["color"] = color
    return execute_cmd("create_channel", params)


@mcp.tool()
def gimp_duplicate_channel(image_id: int, channel_id: int, name: Optional[str] = None) -> str:
    """Copy a channel, inserting the copy above the source."""
    params = {"image_id": image_id, "channel_id": channel_id}
    if name is not None:
        params["name"] = name
    return execute_cmd("duplicate_channel", params)


@mcp.tool()
def gimp_remove_channel(image_id: int, channel_id: int) -> str:
    """Delete a channel from an image."""
    return execute_cmd("remove_channel", {"image_id": image_id, "channel_id": channel_id})


@mcp.tool()
def gimp_set_channel_properties(image_id: int, channel_id: int, name: Optional[str] = None,
                                opacity: Optional[float] = None, visible: Optional[bool] = None,
                                show_masked: Optional[bool] = None, color: Any = None) -> str:
    """Update a channel's name, opacity (0-100), visibility, mask overlay, or color."""
    params = {"image_id": image_id, "channel_id": channel_id}
    for key, value in (("name", name), ("opacity", opacity), ("visible", visible),
                       ("show_masked", show_masked), ("color", color)):
        if value is not None:
            params[key] = value
    return execute_cmd("set_channel_properties", params)


@mcp.tool()
def gimp_save_selection_to_channel(image_id: int, name: Optional[str] = None) -> str:
    """Save the current selection into a new channel."""
    params = {"image_id": image_id}
    if name is not None:
        params["name"] = name
    return execute_cmd("save_selection_to_channel", params)


@mcp.tool()
def gimp_channel_to_selection(image_id: int, channel_id: int, operation: str = "REPLACE") -> str:
    """Turn a channel into the image selection (REPLACE/ADD/SUBTRACT/INTERSECT)."""
    return execute_cmd("channel_to_selection", {
        "image_id": image_id,
        "channel_id": channel_id,
        "operation": operation,
    })


@mcp.tool()
def gimp_new_channel_from_component(image_id: int, component: str = "RED", name: str = "Component") -> str:
    """Build a channel from an image component: RED, GREEN, BLUE, ALPHA, GRAY, or INDEXED."""
    return execute_cmd("new_channel_from_component", {
        "image_id": image_id,
        "component": component,
        "name": name,
    })


@mcp.tool()
def gimp_combine_masks(image_id: int, channel1_id: int, channel2_id: int, operation: str = "ADD",
                       offset_x: int = 0, offset_y: int = 0) -> str:
    """Combine channel2 into channel1 with REPLACE/ADD/SUBTRACT/INTERSECT at an offset."""
    return execute_cmd("combine_masks", {
        "image_id": image_id,
        "channel1_id": channel1_id,
        "channel2_id": channel2_id,
        "operation": operation,
        "offset_x": offset_x,
        "offset_y": offset_y,
    })


@mcp.tool()
def gimp_create_path(image_id: int, name: str = "Path") -> str:
    """Create an empty vector path in an image."""
    return execute_cmd("path_create", {"image_id": image_id, "name": name})


@mcp.tool()
def gimp_list_paths(image_id: int) -> str:
    """List an image's paths with name, visibility, and stroke ids."""
    return execute_cmd("list_paths", {"image_id": image_id})


@mcp.tool()
def gimp_copy_path(image_id: int, path_id: int, position: int = 0) -> str:
    """Duplicate a path (the copy is inserted into the image)."""
    return execute_cmd("path_copy", {"image_id": image_id, "path_id": path_id,
                                     "position": position})


@mcp.tool()
def gimp_remove_path_stroke(image_id: int, path_id: int, stroke_id: int) -> str:
    """Remove one stroke from a path."""
    return execute_cmd("path_remove_stroke", {"image_id": image_id, "path_id": path_id,
                                             "stroke_id": stroke_id})


@mcp.tool()
def gimp_close_path_stroke(image_id: int, path_id: int, stroke_id: int,
                           precision: float = 0.001) -> str:
    """Close a path stroke (needed before it contributes to a selection)."""
    return execute_cmd("path_close_stroke", {"image_id": image_id, "path_id": path_id,
                                             "stroke_id": stroke_id, "precision": precision})


@mcp.tool()
def gimp_path_stroke_measure(image_id: int, path_id: int, stroke_id: int,
                             distance: Optional[float] = None,
                             precision: float = 0.001) -> str:
    """Measure a stroke's length, and optionally the point and slope at a distance."""
    params = {"image_id": image_id, "path_id": path_id, "stroke_id": stroke_id,
              "precision": precision}
    if distance is not None:
        params["distance"] = distance
    return execute_cmd("path_stroke_measure", params)


@mcp.tool()
def gimp_delete_path(image_id: int, path_id: int) -> str:
    """Delete a path from an image."""
    return execute_cmd("path_delete", {"image_id": image_id, "path_id": path_id})


@mcp.tool()
def gimp_add_path_stroke(image_id: int, path_id: int, points: list, closed: bool = False) -> str:
    """Add a polyline stroke to a path.
    points: list of [x, y] pairs or a flat [x1, y1, x2, y2, ...] list; a single point starts a
    stroke you can extend with gimp_extend_path_stroke.
    """
    return execute_cmd("path_add_stroke", {
        "image_id": image_id,
        "path_id": path_id,
        "points": points,
        "closed": closed,
    })


@mcp.tool()
def gimp_add_path_ellipse(image_id: int, path_id: int, center_x: float = 0.0, center_y: float = 0.0,
                          radius_x: float = 10.0, radius_y: float = 10.0, angle: float = 0.0) -> str:
    """Add an ellipse stroke to a path (radii in pixels, angle in degrees)."""
    return execute_cmd("path_add_ellipse", {
        "image_id": image_id,
        "path_id": path_id,
        "center_x": center_x,
        "center_y": center_y,
        "radius_x": radius_x,
        "radius_y": radius_y,
        "angle": angle,
    })


@mcp.tool()
def gimp_extend_path_stroke(image_id: int, path_id: int, stroke_id: int, points: list,
                            mode: str = "LINE", closed: bool = False) -> str:
    """Extend an existing stroke.
    mode LINE: points are [x, y] pairs; mode CURVE: [cx1, cy1, cx2, cy2, x, y] sextets.
    """
    return execute_cmd("path_extend_stroke", {
        "image_id": image_id,
        "path_id": path_id,
        "stroke_id": stroke_id,
        "points": points,
        "mode": mode,
        "closed": closed,
    })


@mcp.tool()
def gimp_get_path_info(image_id: int, path_id: int, stroke_id: Optional[int] = None,
                       precision: float = 0.5) -> str:
    """Report a path's strokes with their control points, length, and closure."""
    params = {"image_id": image_id, "path_id": path_id, "precision": precision}
    if stroke_id is not None:
        params["stroke_id"] = stroke_id
    return execute_cmd("path_info", params)


@mcp.tool()
def gimp_path_to_selection(image_id: int, path_id: int, operation: str = "REPLACE") -> str:
    """Convert a path into the image selection (REPLACE/ADD/SUBTRACT/INTERSECT)."""
    return execute_cmd("path_to_selection", {
        "image_id": image_id,
        "path_id": path_id,
        "operation": operation,
    })


@mcp.tool()
def gimp_stroke_path(image_id: int, path_id: int, layer_id: Optional[int] = None) -> str:
    """Paint a path onto a layer with the current brush, foreground color, and line width."""
    params = {"image_id": image_id, "path_id": path_id}
    if layer_id is not None:
        params["layer_id"] = layer_id
    return execute_cmd("path_stroke_layer", params)


@mcp.tool()
def gimp_path_from_text_layer(image_id: int, layer_id: int) -> str:
    """Create a path from a text layer's glyph outlines."""
    return execute_cmd("path_from_text_layer", {"image_id": image_id, "layer_id": layer_id})


@mcp.tool()
def gimp_export_path(image_id: int, file_path: str, path_id: Optional[int] = None) -> str:
    """Export one path (or every path) to an SVG file."""
    params = {"image_id": image_id, "path": file_path}
    if path_id is not None:
        params["path_id"] = path_id
    return execute_cmd("path_export", params)


@mcp.tool()
def gimp_import_paths(image_id: int, file_path: str, merge: bool = True, scale: bool = False) -> str:
    """Import paths from an SVG file into an image."""
    return execute_cmd("path_import", {
        "image_id": image_id,
        "path": file_path,
        "merge": merge,
        "scale": scale,
    })


@mcp.tool()
def gimp_add_guide(image_id: int, orientation: str = "HORIZONTAL", position: int = 0) -> str:
    """Add a guide line: HORIZONTAL or VERTICAL at an integer pixel position."""
    return execute_cmd("guide_add", {
        "image_id": image_id,
        "orientation": orientation,
        "position": position,
    })


@mcp.tool()
def gimp_list_guides(image_id: int) -> str:
    """List an image's guides with their orientation and position."""
    return execute_cmd("guide_list", {"image_id": image_id})


@mcp.tool()
def gimp_delete_guide(image_id: int, guide_id: int) -> str:
    """Delete a guide."""
    return execute_cmd("guide_delete", {"image_id": image_id, "guide_id": guide_id})


@mcp.tool()
def gimp_find_guide(image_id: int, orientation: Optional[str] = None, position: Optional[int] = None,
                    tolerance: int = 0) -> str:
    """Find guides by orientation and/or position (± tolerance)."""
    params = {"image_id": image_id, "tolerance": tolerance}
    if orientation is not None:
        params["orientation"] = orientation
    if position is not None:
        params["position"] = position
    return execute_cmd("guide_find", params)


@mcp.tool()
def gimp_get_grid(image_id: int) -> str:
    """Report the image grid: style, spacing, offset, and colors."""
    return execute_cmd("grid_get", {"image_id": image_id})


@mcp.tool()
def gimp_set_grid(image_id: int, style: Optional[str] = None, spacing_x: Optional[float] = None,
                  spacing_y: Optional[float] = None, offset_x: Optional[float] = None,
                  offset_y: Optional[float] = None, foreground: Any = None, background: Any = None) -> str:
    """Update grid properties. style: SOLID, INTERSECTIONS, DOTS, DOUBLE_DASH, or ON_OFF_DASH."""
    params = {"image_id": image_id}
    for key, value in (("style", style), ("spacing_x", spacing_x), ("spacing_y", spacing_y),
                       ("offset_x", offset_x), ("offset_y", offset_y),
                       ("foreground", foreground), ("background", background)):
        if value is not None:
            params[key] = value
    return execute_cmd("grid_set", params)


@mcp.tool()
def gimp_add_sample_point(image_id: int, x: int = 0, y: int = 0) -> str:
    """Add a color sample point at (x, y)."""
    return execute_cmd("sample_add", {"image_id": image_id, "x": x, "y": y})


@mcp.tool()
def gimp_list_sample_points(image_id: int) -> str:
    """List an image's sample points with their positions."""
    return execute_cmd("sample_list", {"image_id": image_id})


@mcp.tool()
def gimp_get_sample_point(image_id: int, sample_point_id: int) -> str:
    """Report one sample point's position."""
    return execute_cmd("sample_get", {"image_id": image_id, "sample_point_id": sample_point_id})


@mcp.tool()
def gimp_delete_sample_point(image_id: int, sample_point_id: int) -> str:
    """Delete a sample point."""
    return execute_cmd("sample_delete", {"image_id": image_id, "sample_point_id": sample_point_id})


@mcp.tool()
def gimp_get_context() -> str:
    """Snapshot the GIMP context: colours, brush/pattern/gradient/palette/font/dynamics,
    line width/cap/join, sample threshold/merged/criterion/transparent, interpolation, antialias.
    """
    return execute_cmd("context_get")


@mcp.tool()
def gimp_set_context_options(opacity: Optional[float] = None,
                             antialias: Optional[bool] = None,
                             feather: Optional[bool] = None,
                             feather_radius: Optional[float] = None,
                             feather_radius_x: Optional[float] = None,
                             feather_radius_y: Optional[float] = None,
                             distance_metric: Optional[str] = None,
                             diagonal_neighbors: Optional[bool] = None,
                             gradient_repeat_mode: Optional[str] = None,
                             gradient_reverse: Optional[bool] = None,
                             gradient_blend_space: Optional[str] = None,
                             line_width_unit: Optional[str] = None) -> str:
    """Set painting context knobs: opacity, antialias, feather, metrics, gradient fill options."""
    params = {}
    for key, value in (("opacity", opacity), ("antialias", antialias), ("feather", feather),
                       ("feather_radius", feather_radius),
                       ("feather_radius_x", feather_radius_x),
                       ("feather_radius_y", feather_radius_y),
                       ("distance_metric", distance_metric),
                       ("diagonal_neighbors", diagonal_neighbors),
                       ("gradient_repeat_mode", gradient_repeat_mode),
                       ("gradient_reverse", gradient_reverse),
                       ("gradient_blend_space", gradient_blend_space),
                       ("line_width_unit", line_width_unit)):
        if value is not None:
            params[key] = value
    return execute_cmd("context_options", params)


@mcp.tool()
def gimp_context_stack(action: str) -> str:
    """Push or pop the plug-in context stack (push/pop pairs nest)."""
    return execute_cmd("context_stack", {"action": action})


@mcp.tool()
def gimp_reset_context() -> str:
    """Reset the context to GIMP's defaults and return the new snapshot."""
    return execute_cmd("context_reset")


@mcp.tool()
def gimp_set_resource(type: str, name: str) -> str:
    """Select a context resource. type: brush, pattern, gradient, palette, font, or dynamics."""
    return execute_cmd("set_resource", {"type": type, "name": name})


@mcp.tool()
def gimp_list_resources(type: str, filter: Optional[str] = None) -> str:
    """List resource names. type: brush, pattern, gradient, palette, or font."""
    params = {"type": type}
    if filter:
        params["filter"] = filter
    return execute_cmd("list_resources", params)


@mcp.tool()
def gimp_set_sample_options(threshold: Optional[float] = None, merged: Optional[bool] = None,
                            criterion: Optional[str] = None, transparent: Optional[bool] = None) -> str:
    """Adjust color-sampling behaviour (threshold 0-1, merged, criterion, transparent)."""
    params = {}
    for key, value in (("threshold", threshold), ("merged", merged),
                       ("criterion", criterion), ("transparent", transparent)):
        if value is not None:
            params[key] = value
    return execute_cmd("set_sample_options", params)


@mcp.tool()
def gimp_set_interpolation(interpolation: str) -> str:
    """Set the context interpolation: NONE, LINEAR, CUBIC, NOHALO, or LOHALO."""
    return execute_cmd("set_interpolation", {"interpolation": interpolation})


@mcp.tool()
def gimp_set_line_options(width: Optional[float] = None, cap_style: Optional[str] = None,
                          join_style: Optional[str] = None, miter_limit: Optional[float] = None) -> str:
    """Set stroke geometry: width, cap (BUTT/ROUND/SQUARE), join (MITER/ROUND/BEVEL), miter limit."""
    params = {}
    for key, value in (("width", width), ("cap_style", cap_style),
                       ("join_style", join_style), ("miter_limit", miter_limit)):
        if value is not None:
            params[key] = value
    return execute_cmd("set_line_options", params)


@mcp.tool()
def gimp_set_brush_options(size: Optional[float] = None, hardness: Optional[float] = None,
                           spacing: Optional[float] = None, angle: Optional[float] = None,
                           aspect_ratio: Optional[float] = None, force: Optional[float] = None) -> str:
    """Tune the active brush: size, hardness (0.0-1.0), spacing (fraction of brush width), angle,
    aspect ratio, force (0.0-1.0).
    Stroke width for gimp_stroke_selection / gimp_stroke_path follows the brush size.
    """
    params = {}
    for key, value in (("size", size), ("hardness", hardness), ("spacing", spacing),
                       ("angle", angle), ("aspect_ratio", aspect_ratio), ("force", force)):
        if value is not None:
            params[key] = value
    return execute_cmd("set_brush_options", params)


@mcp.tool()
def gimp_get_image_resolution(image_id: int) -> str:
    """Report an image's resolution and unit."""
    return execute_cmd("image_resolution_get", {"image_id": image_id})


@mcp.tool()
def gimp_set_image_resolution(image_id: int, x: float = 300.0, y: Optional[float] = None,
                              unit: Optional[str] = None) -> str:
    """Set print resolution (DPI) and optionally the unit: PIXEL, INCH, MM, POINT, PERCENT."""
    params = {"image_id": image_id, "x": x}
    if y is not None:
        params["y"] = y
    if unit is not None:
        params["unit"] = unit
    return execute_cmd("image_resolution_set", params)


@mcp.tool()
def gimp_resize_image_to_layers(image_id: int) -> str:
    """Resize the canvas to the bounding box of all layers."""
    return execute_cmd("image_resize_to_layers", {"image_id": image_id})


@mcp.tool()
def gimp_convert_image_mode(image_id: int, mode: str = "RGB", dither: str = "NONE",
                            palette_type: str = "GENERATE", colors: int = 256,
                            alpha_dither: bool = False, remove_unused: bool = True) -> str:
    """Convert the image colour mode: RGB, GRAY, or INDEXED.
    For INDEXED: dither NONE/FS/FS_LOWBLEED/FIXED, palette GENERATE/MONO/WEB/CUSTOM, colors 2-256.
    """
    return execute_cmd("image_convert_mode", {
        "image_id": image_id,
        "mode": mode,
        "dither": dither,
        "palette_type": palette_type,
        "colors": colors,
        "alpha_dither": alpha_dither,
        "remove_unused": remove_unused,
    })


@mcp.tool()
def gimp_set_image_precision(image_id: int, precision: str = "U8_NON_LINEAR") -> str:
    """Convert the image precision: U8/U16/U32/HALF/FLOAT/DOUBLE with _NON_LINEAR/_LINEAR/_PERCEPTUAL."""
    return execute_cmd("image_set_precision", {"image_id": image_id, "precision": precision})


@mcp.tool()
def gimp_get_image_thumbnail(image_id: int, width: int = 128, height: int = 128,
                             alpha: str = "KEEP_ALPHA") -> str:
    """Render a thumbnail as base64 PNG data with its dimensions.
    alpha: KEEP_ALPHA, LARGE_CHECKS, or SMALL_CHECKS (checkerboard for transparency).
    """
    return execute_cmd("image_thumbnail", {
        "image_id": image_id,
        "width": width,
        "height": height,
        "alpha": alpha,
    })


@mcp.tool()
def gimp_undo_group_start(image_id: int) -> str:
    """Open an undo group so following edits collapse into one undo step."""
    return execute_cmd("undo_group_start", {"image_id": image_id})


@mcp.tool()
def gimp_undo_group_end(image_id: int) -> str:
    """Close the undo group opened by gimp_undo_group_start."""
    return execute_cmd("undo_group_end", {"image_id": image_id})


@mcp.tool()
def gimp_set_undo_enabled(image_id: int, enabled: bool = True) -> str:
    """Enable or disable the image's undo stack (disable for bulk scripted edits)."""
    return execute_cmd("undo_enable", {"image_id": image_id, "enabled": enabled})


@mcp.tool()
def gimp_set_undo_frozen(image_id: int, frozen: bool = True) -> str:
    """Freeze (stop recording) or thaw the image undo stack; nests with balanced calls."""
    return execute_cmd("undo_frozen", {"image_id": image_id, "frozen": frozen})


@mcp.tool()
def gimp_get_selected_layers(image_id: int) -> str:
    """List the image's selected layers."""
    return execute_cmd("selected_layers_get", {"image_id": image_id})


@mcp.tool()
def gimp_set_selected_layers(image_id: int, layer_ids: list) -> str:
    """Select specific layers (non-empty list of layer ids)."""
    return execute_cmd("selected_layers_set", {"image_id": image_id, "layer_ids": layer_ids})


@mcp.tool()
def gimp_list_load_formats() -> str:
    """List the file formats GIMP can load (91 procedures)."""
    return execute_cmd("list_load_formats")


@mcp.tool()
def gimp_load_layer(image_id: int, file_path: str) -> str:
    """Load a file as a new layer in an existing image."""
    return execute_cmd("load_layer", {"image_id": image_id, "path": file_path})


@mcp.tool()
def gimp_load_layers(image_id: int, file_path: str) -> str:
    """Load every layer of a file (e.g. an XCF) into an existing image."""
    return execute_cmd("load_layers", {"image_id": image_id, "path": file_path})


@mcp.tool()
def gimp_open_raw(path: str, decoder: str = "rawtherapee", timeout: float = 300) -> str:
    """Decode a camera raw through rawtherapee-cli or darktable-cli, then load it in GIMP.

    GIMP's own raw loaders need a running darktable/rawtherapee GUI and block in
    headless sessions, so the CLI route is used instead."""
    return execute_cmd("open_raw", {"path": path, "decoder": decoder, "timeout": timeout})


@mcp.tool()
def gimp_save_xcf(image_id: int, file_path: str) -> str:
    """Save the image as a layered XCF file."""
    return execute_cmd("save_xcf", {"image_id": image_id, "path": file_path})


@mcp.tool()
def gimp_get_image_file(image_id: int) -> str:
    """Report the image's native file and last exported file, with existence checks."""
    return execute_cmd("image_file_get", {"image_id": image_id})


@mcp.tool()
def gimp_get_image_metadata(image_id: int) -> str:
    """Report comment, MIME type, colorspace, EXIF/IPTC tag names, and camera fields."""
    return execute_cmd("image_metadata_get", {"image_id": image_id})


@mcp.tool()
def gimp_set_image_comment(image_id: int, comment: str = "") -> str:
    """Set the image comment; an empty string clears it."""
    return execute_cmd("image_comment_set", {"image_id": image_id, "comment": comment})


@mcp.tool()
def gimp_list_filters(layer_id: int) -> str:
    """List a layer's non-destructive GEGL filters with visibility and opacity."""
    return execute_cmd("list_filters", {"layer_id": layer_id})


@mcp.tool()
def gimp_list_filter_operations(filter: str = "") -> str:
    """List available GEGL filter operations (e.g. filter="blur")."""
    return execute_cmd("list_filter_operations", {"filter": filter})


@mcp.tool()
def gimp_get_filter_options(filter_name: str) -> str:
    """Report a filter's configurable properties with types and defaults."""
    return execute_cmd("filter_options", {"filter_name": filter_name})


@mcp.tool()
def gimp_add_filter(layer_id: int, filter_name: str, properties: Optional[dict] = None,
                    name: Optional[str] = None) -> str:
    """Attach a non-destructive GEGL filter to a layer.
    filter_name: an operation such as "gegl:gaussian-blur" (see gimp_list_filter_operations).
    properties: filter config values, e.g. {"std-dev-x": 6.0}.
    """
    params = {"layer_id": layer_id, "filter_name": filter_name, "properties": properties or {}}
    if name is not None:
        params["name"] = name
    return execute_cmd("filter_add", params)


@mcp.tool()
def gimp_remove_filter(layer_id: int, filter_id: int) -> str:
    """Remove a filter from a layer's stack."""
    return execute_cmd("filter_remove", {"layer_id": layer_id, "filter_id": filter_id})


@mcp.tool()
def gimp_set_filter_visibility(layer_id: int, filter_id: int, visible: bool = True) -> str:
    """Enable or bypass a single filter."""
    return execute_cmd("filter_set_visible", {"layer_id": layer_id, "filter_id": filter_id, "visible": visible})


@mcp.tool()
def gimp_set_filter_properties(layer_id: int, filter_id: int,
                               properties: Optional[dict] = None) -> str:
    """Change an attached filter's properties."""
    return execute_cmd("filter_set_properties", {"layer_id": layer_id, "filter_id": filter_id,
                                                 "properties": properties or {}})


@mcp.tool()
def gimp_merge_filters(layer_id: int) -> str:
    """Apply (bake) every filter on a layer and empty its stack."""
    return execute_cmd("filter_merge", {"layer_id": layer_id})


@mcp.tool()
def gimp_translate_path_stroke(image_id: int, path_id: int, stroke_id: int,
                               x: float = 0.0, y: float = 0.0) -> str:
    """Move one path stroke by (x, y)."""
    return execute_cmd("path_translate_stroke", {
        "image_id": image_id, "path_id": path_id, "stroke_id": stroke_id, "x": x, "y": y,
    })


@mcp.tool()
def gimp_scale_path_stroke(image_id: int, path_id: int, stroke_id: int,
                           scale_x: float = 1.0, scale_y: Optional[float] = None) -> str:
    """Scale one path stroke around its origin."""
    params = {"image_id": image_id, "path_id": path_id, "stroke_id": stroke_id, "scale_x": scale_x}
    if scale_y is not None:
        params["scale_y"] = scale_y
    return execute_cmd("path_scale_stroke", params)


@mcp.tool()
def gimp_rotate_path_stroke(image_id: int, path_id: int, stroke_id: int, angle: float = 90.0,
                            center_x: float = 0.0, center_y: float = 0.0) -> str:
    """Rotate one path stroke by `angle` degrees around (center_x, center_y)."""
    return execute_cmd("path_rotate_stroke", {
        "image_id": image_id, "path_id": path_id, "stroke_id": stroke_id,
        "angle": angle, "center_x": center_x, "center_y": center_y,
    })


@mcp.tool()
def gimp_flip_path_stroke(image_id: int, path_id: int, stroke_id: int,
                          direction: str = "HORIZONTAL", axis: float = 0.0) -> str:
    """Flip one path stroke across an axis (direction HORIZONTAL or VERTICAL)."""
    return execute_cmd("path_flip_stroke", {
        "image_id": image_id, "path_id": path_id, "stroke_id": stroke_id,
        "direction": direction, "axis": axis,
    })


@mcp.tool()
def gimp_reverse_path_stroke(image_id: int, path_id: int, stroke_id: int) -> str:
    """Reverse a stroke's direction (useful before stroking text along a path)."""
    return execute_cmd("path_reverse_stroke", {
        "image_id": image_id, "path_id": path_id, "stroke_id": stroke_id,
    })


@mcp.tool()
def gimp_get_palette(palette: str, filter: str = "") -> str:
    """Report a palette's entries (index, name, colour), optionally name-filtered."""
    return execute_cmd("palette_get", {"palette": palette, "filter": filter})


@mcp.tool()
def gimp_add_palette_entry(palette: str, color: Any, name: Optional[str] = None) -> str:
    """Append a colour to a palette and return its index."""
    params = {"palette": palette, "color": color}
    if name is not None:
        params["name"] = name
    return execute_cmd("palette_entry_add", params)


@mcp.tool()
def gimp_set_palette_entry(palette: str, index: int, color: Any = None, name: Optional[str] = None) -> str:
    """Change an existing palette entry's colour and/or name."""
    params = {"palette": palette, "index": index}
    if color is not None:
        params["color"] = color
    if name is not None:
        params["name"] = name
    return execute_cmd("palette_entry_set", params)


@mcp.tool()
def gimp_delete_palette_entry(palette: str, index: int) -> str:
    """Remove a palette entry by index."""
    return execute_cmd("palette_entry_delete", {"palette": palette, "index": index})


@mcp.tool()
def gimp_create_group(image_id: int, name: str = "Group", position: int = 0) -> str:
    """Create an empty layer group at a stack position."""
    return execute_cmd("group_create", {"image_id": image_id, "name": name, "position": position})


@mcp.tool()
def gimp_insert_layer_into_group(image_id: int, group_id: int, layer_id: int, position: int = 0) -> str:
    """Move an existing layer into a group at the given child position."""
    return execute_cmd("group_insert_layer", {
        "image_id": image_id,
        "group_id": group_id,
        "layer_id": layer_id,
        "position": position,
    })


@mcp.tool()
def gimp_set_group_expanded(group_id: int, expanded: bool = True) -> str:
    """Collapse or expand a layer group in the layer list."""
    return execute_cmd("group_set_expanded", {"group_id": group_id, "expanded": expanded})


@mcp.tool()
def gimp_merge_group(group_id: int) -> str:
    """Merge a group's children into a single layer (GIMP's merge group)."""
    return execute_cmd("group_merge", {"group_id": group_id})


@mcp.tool()
def gimp_set_layer_locks(layer_id: int, lock_alpha: Optional[bool] = None,
                         lock_content: Optional[bool] = None, lock_position: Optional[bool] = None,
                         lock_visibility: Optional[bool] = None) -> str:
    """Set a layer's locks: alpha, content, position, visibility."""
    params = {"layer_id": layer_id}
    for key, value in (("lock_alpha", lock_alpha), ("lock_content", lock_content),
                       ("lock_position", lock_position), ("lock_visibility", lock_visibility)):
        if value is not None:
            params[key] = value
    return execute_cmd("layer_set_locks", params)


@mcp.tool()
def gimp_copy(image_id: int, layer_id: Optional[int] = None, copy_visible: bool = False) -> str:
    """Copy a layer's selection (or the whole visible image) to the clipboard."""
    params = {"image_id": image_id, "copy_visible": copy_visible}
    if layer_id is not None:
        params["layer_id"] = layer_id
    return execute_cmd("copy", params)


@mcp.tool()
def gimp_cut(layer_id: int) -> str:
    """Cut the current selection out of a layer into the clipboard."""
    return execute_cmd("cut", {"layer_id": layer_id})


@mcp.tool()
def gimp_paste(layer_id: int, paste_into: bool = False, anchor: bool = True) -> str:
    """Paste the clipboard as a new layer (or into the layer when paste_into)."""
    return execute_cmd("paste", {"layer_id": layer_id, "paste_into": paste_into, "anchor": anchor})


@mcp.tool()
def gimp_paste_as_new_image() -> str:
    """Paste the clipboard into a new image and show it."""
    return execute_cmd("paste_as_new_image", {})


@mcp.tool()
def gimp_get_selection_value(image_id: int, x: int, y: int) -> str:
    """Report whether a pixel is selected (0-255 value) at an image coordinate."""
    return execute_cmd("selection_value", {"image_id": image_id, "x": x, "y": y})


@mcp.tool()
def gimp_cut_to_buffer(layer_id: int, buffer_name: str = "buffer") -> str:
    """Cut the selection (or the whole drawable) into a named buffer."""
    return execute_cmd("cut_to_buffer", {"layer_id": layer_id, "buffer_name": buffer_name})


@mcp.tool()
def gimp_copy_visible(image_id: int) -> str:
    """Copy the merged visible projection of an image to the clipboard."""
    return execute_cmd("copy_visible", {"image_id": image_id})


@mcp.tool()
def gimp_copy_visible_to_buffer(image_id: int, name: str) -> str:
    """Copy the merged visible projection into a named buffer."""
    return execute_cmd("copy_visible_to_buffer", {"image_id": image_id, "name": name})


@mcp.tool()
def gimp_pick_layer(image_id: int, x: int, y: int) -> str:
    """Report the topmost layer visible at an image coordinate."""
    return execute_cmd("pick_layer", {"image_id": image_id, "x": x, "y": y})


@mcp.tool()
def gimp_copy_to_buffer(layer_id: int, buffer_name: str = "buffer") -> str:
    """Copy a layer's selection into a named buffer (GIMP may suffix the name)."""
    return execute_cmd("buffer_copy", {"layer_id": layer_id, "buffer_name": buffer_name})


@mcp.tool()
def gimp_paste_from_buffer(layer_id: int, buffer_name: str, paste_into: bool = False,
                           anchor: bool = True) -> str:
    """Paste a named buffer into a layer as a floating selection, anchored by default."""
    return execute_cmd("buffer_paste", {"layer_id": layer_id, "buffer_name": buffer_name,
                                        "paste_into": paste_into, "anchor": anchor})


@mcp.tool()
def gimp_list_buffers(filter: Optional[str] = None) -> str:
    """List named buffers, optionally filtered by substring."""
    return execute_cmd("buffer_list", {"filter": filter})


@mcp.tool()
def gimp_rename_buffer(buffer_name: str, new_name: str) -> str:
    """Rename a named buffer."""
    return execute_cmd("buffer_rename", {"buffer_name": buffer_name, "new_name": new_name})


@mcp.tool()
def gimp_get_buffer(name: str) -> str:
    """Report a named clipboard buffer's dimensions and image type."""
    return execute_cmd("buffer_get", {"name": name})


@mcp.tool()
def gimp_image_palette(image_id: int, palette: Optional[str] = None) -> str:
    """Read an indexed image's colormap, or copy a named palette into it."""
    params = {"image_id": image_id}
    if palette is not None:
        params["palette"] = palette
    return execute_cmd("image_palette", params)


@mcp.tool()
def gimp_delete_buffer(buffer_name: str) -> str:
    """Delete a named buffer."""
    return execute_cmd("buffer_delete", {"buffer_name": buffer_name})


def _parasite_params(name: str, image_id: Optional[int], layer_id: Optional[int]) -> dict:
    params = {"name": name}
    if image_id is not None:
        params["image_id"] = image_id
    if layer_id is not None:
        params["layer_id"] = layer_id
    return params


@mcp.tool()
def gimp_set_parasite(name: str, image_id: Optional[int] = None, layer_id: Optional[int] = None,
                      data: Optional[str] = None, data_base64: Optional[str] = None,
                      persistent: bool = True, undoable: bool = False) -> str:
    """Attach a parasite to an image or item; data is text, an int list, or base64."""
    params = _parasite_params(name, image_id, layer_id)
    if data is not None:
        params["data"] = data
    if data_base64 is not None:
        params["data_base64"] = data_base64
    params["persistent"] = persistent
    params["undoable"] = undoable
    return execute_cmd("parasite_set", params)


@mcp.tool()
def gimp_get_parasite(name: str, image_id: Optional[int] = None, layer_id: Optional[int] = None) -> str:
    """Read a parasite (data as byte list, base64, and UTF-8 text when valid)."""
    return execute_cmd("parasite_get", _parasite_params(name, image_id, layer_id))


@mcp.tool()
def gimp_list_parasites(image_id: Optional[int] = None, layer_id: Optional[int] = None) -> str:
    """List parasite names attached to an image or item."""
    return execute_cmd("parasite_list", _parasite_params("", image_id, layer_id))


@mcp.tool()
def gimp_delete_parasite(name: str, image_id: Optional[int] = None, layer_id: Optional[int] = None) -> str:
    """Detach a parasite from an image or item."""
    return execute_cmd("parasite_delete", _parasite_params(name, image_id, layer_id))


@mcp.tool()
def gimp_get_color_profile(image_id: int, include_icc: bool = False) -> str:
    """Report the embedded and effective colour profiles of an image."""
    return execute_cmd("color_profile_get", {"image_id": image_id, "include_icc": include_icc})


@mcp.tool()
def gimp_set_color_profile(image_id: int, path: Optional[str] = None,
                           builtin: Optional[str] = None, clear: bool = False) -> str:
    """Assign an ICC profile from a file or builtin (srgb/adobe/linear) without converting."""
    params = {"image_id": image_id, "clear": clear}
    if path is not None:
        params["path"] = path
    if builtin is not None:
        params["builtin"] = builtin
    return execute_cmd("color_profile_set", params)


@mcp.tool()
def gimp_convert_color_profile(image_id: int, path: Optional[str] = None,
                               builtin: Optional[str] = None, intent: str = "PERCEPTUAL",
                               bpc: bool = True) -> str:
    """Convert pixels to another colour profile with a rendering intent."""
    params = {"image_id": image_id, "intent": intent, "bpc": bpc}
    if path is not None:
        params["path"] = path
    if builtin is not None:
        params["builtin"] = builtin
    return execute_cmd("color_profile_convert", params)


@mcp.tool()
def gimp_export_color_profile(image_id: int, path: str, effective: bool = True) -> str:
    """Write an image's ICC profile to a file (effective profile by default)."""
    return execute_cmd("color_profile_export", {"image_id": image_id, "path": path,
                                                "effective": effective})


@mcp.tool()
def gimp_get_simulation(image_id: int) -> str:
    """Report the image's soft-proof simulation profile, intent, and BPC flag."""
    return execute_cmd("simulation_get", {"image_id": image_id})


@mcp.tool()
def gimp_set_simulation(image_id: int, path: Optional[str] = None, builtin: Optional[str] = None,
                        clear: bool = False, intent: Optional[str] = None,
                        bpc: Optional[bool] = None) -> str:
    """Set the soft-proof simulation (profile, intent, black-point compensation)."""
    params = {"image_id": image_id, "clear": clear}
    if path is not None:
        params["path"] = path
    if builtin is not None:
        params["builtin"] = builtin
    if intent is not None:
        params["intent"] = intent
    if bpc is not None:
        params["bpc"] = bpc
    return execute_cmd("simulation_set", params)

@mcp.tool()
def gimp_export_selection(image_id: int, path: str, format: Optional[str] = None,
                          options: Optional[dict] = None) -> str:
    """Export only the selected area (crops a duplicate, exports it, discards the copy)."""
    params = {"image_id": image_id, "path": path}
    if format is not None:
        params["format"] = format
    if options is not None:
        params["options"] = options
    return execute_cmd("export_selection", params)


@mcp.tool()
def gimp_format_info(format: str) -> str:
    """Report a format's MIME types, extensions, and load/export procedures."""
    return execute_cmd("format_info", {"format": format})

@mcp.tool()
def gimp_link_layer_new(image_id: int, path: str, position: int = 0) -> str:
    """Link an external image file as a link layer (kept in sync with the file)."""
    return execute_cmd("link_layer_new", {"image_id": image_id, "path": path,
                                          "position": position})


@mcp.tool()
def gimp_link_layer_get(layer_id: int) -> str:
    """Report a link layer's file, MIME type, and whether the file exists."""
    return execute_cmd("link_layer_get", {"layer_id": layer_id})


@mcp.tool()
def gimp_link_layer_set_file(layer_id: int, path: str) -> str:
    """Point a link layer at a different file."""
    return execute_cmd("link_layer_set_file", {"layer_id": layer_id, "path": path})


@mcp.tool()
def gimp_get_floating_selection(image_id: int) -> str:
    """Report the image's floating selection and the drawable it is attached to."""
    return execute_cmd("floating_sel_get", {"image_id": image_id})


@mcp.tool()
def gimp_anchor_floating_selection(layer_id: int) -> str:
    """Anchor a floating selection, merging it into the layer it is attached to."""
    return execute_cmd("floating_sel_anchor", {"layer_id": layer_id})


@mcp.tool()
def gimp_remove_floating_selection(layer_id: int) -> str:
    """Discard a floating selection without merging it."""
    return execute_cmd("floating_sel_remove", {"layer_id": layer_id})

@mcp.tool()
def gimp_levels(layer_id: int, channel: str = "VALUE", low_input: float = 0.0,
                high_input: float = 1.0, clamp_input: bool = True, gamma: float = 1.0,
                low_output: float = 0.0, high_output: float = 1.0,
                clamp_output: bool = True) -> str:
    """Apply colour levels to a layer (input/output ranges and gamma)."""
    return execute_cmd("levels", {"layer_id": layer_id, "channel": channel,
                                  "low_input": low_input, "high_input": high_input,
                                  "clamp_input": clamp_input, "gamma": gamma,
                                  "low_output": low_output, "high_output": high_output,
                                  "clamp_output": clamp_output})


@mcp.tool()
def gimp_curves(layer_id: int, channel: str = "VALUE",
                points: Optional[list] = None, values: Optional[list] = None) -> str:
    """Apply curves via smooth spline points [x,y,…] or 256 explicit samples."""
    params = {"layer_id": layer_id, "channel": channel}
    if points is not None:
        params["points"] = points
    if values is not None:
        params["values"] = values
    return execute_cmd("curves", params)


@mcp.tool()
def gimp_hue_saturation(layer_id: int, hue_range: str = "ALL", hue_offset: float = 0.0,
                        lightness: float = 0.0, saturation: float = 0.0,
                        overlap: float = 0.0) -> str:
    """Shift hue, lightness, and saturation for a hue range."""
    return execute_cmd("hue_saturation", {"layer_id": layer_id, "hue_range": hue_range,
                                          "hue_offset": hue_offset, "lightness": lightness,
                                          "saturation": saturation, "overlap": overlap})


@mcp.tool()
def gimp_color_balance(layer_id: int, transfer_mode: str = "MIDTONES",
                       preserve_luminosity: bool = True, cyan_red: float = 0.0,
                       magenta_green: float = 0.0, yellow_blue: float = 0.0) -> str:
    """Colour balance for shadows, midtones, or highlights."""
    return execute_cmd("color_balance", {"layer_id": layer_id, "transfer_mode": transfer_mode,
                                         "preserve_luminosity": preserve_luminosity,
                                         "cyan_red": cyan_red, "magenta_green": magenta_green,
                                         "yellow_blue": yellow_blue})


@mcp.tool()
def gimp_equalize(layer_id: int, mask_only: bool = False) -> str:
    """Equalize a layer's histogram."""
    return execute_cmd("equalize", {"layer_id": layer_id, "mask_only": mask_only})


@mcp.tool()
def gimp_shadows_highlights(layer_id: int, shadows: float = 0.0, highlights: float = 0.0,
                            whitepoint: float = 0.0, radius: float = 50.0,
                            compress: float = 50.0, shadows_ccorrect: float = 0.0,
                            highlights_ccorrect: float = 0.0) -> str:
    """Lighten shadows / recover highlights with colour correction."""
    return execute_cmd("shadows_highlights", {
        "layer_id": layer_id, "shadows": shadows, "highlights": highlights,
        "whitepoint": whitepoint, "radius": radius, "compress": compress,
        "shadows_ccorrect": shadows_ccorrect, "highlights_ccorrect": highlights_ccorrect})


@mcp.tool()
def gimp_get_pixel(layer_id: int, x: int, y: int) -> str:
    """Read one pixel as linear RGBA floats."""
    return execute_cmd("get_pixel", {"layer_id": layer_id, "x": x, "y": y})


@mcp.tool()
def gimp_set_pixel(layer_id: int, x: int, y: int, color: str) -> str:
    """Write one pixel (colour name, #rrggbb, or 0-1 float list)."""
    return execute_cmd("set_pixel", {"layer_id": layer_id, "x": x, "y": y, "color": color})


@mcp.tool()
def gimp_histogram(layer_id: int, channel: str = "VALUE", start: float = 0.0,
                   end: float = 1.0) -> str:
    """Histogram statistics (mean, std-dev, median, pixels, count, percentile)."""
    return execute_cmd("histogram", {"layer_id": layer_id, "channel": channel,
                                     "start": start, "end": end})

@mcp.tool()
def gimp_stroke_item(layer_id: int, item_id: int) -> str:
    """Stroke an item's outline (e.g. a path) onto a layer with the current brush."""
    return execute_cmd("stroke_item", {"layer_id": layer_id, "item_id": item_id})


@mcp.tool()
def gimp_bucket_fill(layer_id: int, fill_type: str = "FOREGROUND",
                     x: Optional[float] = None, y: Optional[float] = None) -> str:
    """Seed-fill a contiguous region (defaults to the layer centre)."""
    params = {"layer_id": layer_id, "fill_type": fill_type}
    if x is not None:
        params["x"] = x
    if y is not None:
        params["y"] = y
    return execute_cmd("bucket_fill", params)


@mcp.tool()
def gimp_gradient_fill(layer_id: int, gradient_type: str = "LINEAR", offset: float = 0.0,
                       x1: Optional[float] = None, y1: Optional[float] = None,
                       x2: Optional[float] = None, y2: Optional[float] = None,
                       supersample: bool = False, max_depth: int = 3,
                       threshold: float = 0.2, dither: bool = True) -> str:
    """Fill a layer with a gradient (defaults to the full diagonal)."""
    params = {"layer_id": layer_id, "gradient_type": gradient_type, "offset": offset,
              "supersample": supersample, "max_depth": max_depth,
              "threshold": threshold, "dither": dither}
    for key, value in (("x1", x1), ("y1", y1), ("x2", x2), ("y2", y2)):
        if value is not None:
            params[key] = value
    return execute_cmd("gradient_fill", params)

@mcp.tool()
def gimp_vector_layer_new(image_id: int, path_id: int, name: Optional[str] = None,
                          position: int = 0) -> str:
    """Create a vector layer from a path (fill/stroke settings are per layer)."""
    params = {"image_id": image_id, "path_id": path_id, "position": position}
    if name is not None:
        params["name"] = name
    return execute_cmd("vector_layer_new", params)


@mcp.tool()
def gimp_get_vector_layer(layer_id: int) -> str:
    """Report a vector layer's fill and stroke settings."""
    return execute_cmd("vector_layer_get", {"layer_id": layer_id})


@mcp.tool()
def gimp_set_vector_fill(layer_id: int, color: Optional[str] = None,
                         enabled: Optional[bool] = None) -> str:
    """Set a vector layer's fill colour and/or fill enablement."""
    params = {"layer_id": layer_id}
    if color is not None:
        params["color"] = color
    if enabled is not None:
        params["enabled"] = enabled
    return execute_cmd("vector_layer_set_fill", params)


@mcp.tool()
def gimp_set_vector_stroke(layer_id: int, color: Optional[str] = None,
                           width: Optional[float] = None, enabled: Optional[bool] = None,
                           cap_style: Optional[str] = None, join_style: Optional[str] = None,
                           miter_limit: Optional[float] = None,
                           dash_pattern: Optional[list] = None,
                           dash_offset: Optional[float] = None,
                           width_unit: Optional[str] = None) -> str:
    """Set a vector layer's stroke colour, width, width unit, caps/joins, miter, dash."""
    params = {"layer_id": layer_id}
    for key, value in (("color", color), ("width", width), ("enabled", enabled),
                       ("cap_style", cap_style), ("join_style", join_style),
                       ("miter_limit", miter_limit), ("dash_pattern", dash_pattern),
                       ("dash_offset", dash_offset), ("width_unit", width_unit)):
        if value is not None:
            params[key] = value
    return execute_cmd("vector_layer_set_stroke", params)


@mcp.tool()
def gimp_refresh_vector_layer(layer_id: int) -> str:
    """Re-render a vector layer after its source path changed."""
    return execute_cmd("vector_layer_refresh", {"layer_id": layer_id})

@mcp.tool()
def gimp_paint(layer_id: int, strokes: list, tool: str = "paintbrush",
               pressure: float = 0.5, method: str = "CONSTANT", fade_out: float = 0.0,
               gradient_length: float = 0.0, hardness: str = "HARD",
               convolve_type: str = "BLUR", clone_type: str = "IMAGE",
               src_layer_id: Optional[int] = None, src_x: float = 0.0,
               src_y: float = 0.0) -> str:
    """Paint a stroke with paintbrush/pencil/eraser/airbrush/smudge/convolve/clone/heal.

    strokes is a flat [x1, y1, x2, y2, …] list; clone and heal need src_layer_id.
    """
    params = {"layer_id": layer_id, "tool": tool, "strokes": strokes,
              "pressure": pressure, "method": method, "fade_out": fade_out,
              "gradient_length": gradient_length, "hardness": hardness,
              "convolve_type": convolve_type, "clone_type": clone_type,
              "src_x": src_x, "src_y": src_y}
    if src_layer_id is not None:
        params["src_layer_id"] = src_layer_id
    return execute_cmd("paint", params)

@mcp.tool()
def gimp_progress(action: str, text: Optional[str] = None,
                  fraction: Optional[float] = None) -> str:
    """Drive GIMP's progress indicator: init, update, pulse, text, or end."""
    params = {"action": action}
    if text is not None:
        params["text"] = text
    if fraction is not None:
        params["fraction"] = fraction
    return execute_cmd("progress", params)


@mcp.tool()
def gimp_message(text: str) -> str:
    """Show a message through GIMP's message handler (console by default)."""
    return execute_cmd("message", {"text": text})


@mcp.tool()
def gimp_message_handler(handler: Optional[str] = None) -> str:
    """Get or set the message handler: CONSOLE, ERROR_CONSOLE, or MESSAGE_BOX."""
    return execute_cmd("message_handler", {"handler": handler})


@mcp.tool()
def gimp_present_display(image_id: int) -> str:
    """Bring an image's display window to the front (needs a GUI session)."""
    return execute_cmd("display_present", {"image_id": image_id})


@mcp.tool()
def gimp_list_help_topics() -> str:
    """List GIMP's help topics (the gimp-help-* procedures)."""
    return execute_cmd("help_topics", {})

@mcp.tool()
def gimp_get_brush(brush: str) -> str:
    """Report a brush's generated shape, radius, spikes, hardness, aspect, angle, spacing, size."""
    return execute_cmd("brush_get", {"brush": brush})


@mcp.tool()
def gimp_set_brush(brush: str,
                   shape: Optional[str] = None,
                   radius: Optional[float] = None,
                   spikes: Optional[int] = None,
                   hardness: Optional[float] = None,
                   aspect_ratio: Optional[float] = None,
                   angle: Optional[float] = None,
                   spacing: Optional[int] = None) -> str:
    """Edit a generated brush's parameters (built-in brushes refuse edits)."""
    params = {"brush": brush}
    for key, value in (("shape", shape), ("radius", radius), ("spikes", spikes),
                       ("hardness", hardness), ("aspect_ratio", aspect_ratio),
                       ("angle", angle), ("spacing", spacing)):
        if value is not None:
            params[key] = value
    return execute_cmd("brush_set", params)


@mcp.tool()
def gimp_create_brush(name: str) -> str:
    """Create a new generated brush resource (edit it with gimp_set_brush)."""
    return execute_cmd("brush_new", {"name": name})


@mcp.tool()
def gimp_get_gradient_segments(gradient: str, index: Optional[int] = None) -> str:
    """List a gradient's segments (positions, endpoint colours, colour model, blending)."""
    params = {"gradient": gradient}
    if index is not None:
        params["index"] = index
    return execute_cmd("gradient_segments", params)


@mcp.tool()
def gimp_set_gradient_segment(gradient: str, index: int,
                              left_pos: Optional[float] = None,
                              middle_pos: Optional[float] = None,
                              right_pos: Optional[float] = None,
                              left_color: Optional[str] = None,
                              right_color: Optional[str] = None,
                              coloring_type: Optional[str] = None,
                              blending_function: Optional[str] = None) -> str:
    """Edit one gradient segment (custom gradients only; built-ins are read-only)."""
    params = {"gradient": gradient, "index": index}
    for key, value in (("left_pos", left_pos), ("middle_pos", middle_pos),
                       ("right_pos", right_pos), ("left_color", left_color),
                       ("right_color", right_color), ("coloring_type", coloring_type),
                       ("blending_function", blending_function)):
        if value is not None:
            params[key] = value
    return execute_cmd("set_gradient_segment", params)


@mcp.tool()
def gimp_gradient_segment_op(gradient: str, op: str,
                             start_segment: int = 0,
                             end_segment: Optional[int] = None,
                             delta: float = 0.1,
                             control_compress: bool = True,
                             replicate_times: int = 1,
                             split_parts: int = 2,
                             coloring_type: str = "RGB",
                             blending_function: str = "LINEAR") -> str:
    """Run a segment-range operation: delete, flip, move, replicate, split-midpoint,
    split-uniform, blend-colors, blend-opacity, redistribute-handles,
    set-coloring-type, or set-blending-function."""
    params = {"gradient": gradient, "op": op, "start_segment": start_segment,
              "end_segment": start_segment if end_segment is None else end_segment,
              "delta": delta, "control_compress": control_compress,
              "replicate_times": replicate_times, "split_parts": split_parts,
              "coloring_type": coloring_type, "blending_function": blending_function}
    return execute_cmd("gradient_segment_op", params)


@mcp.tool()
def gimp_get_gradient_samples(gradient: str, num_samples: int = 16,
                              positions: Optional[List[float]] = None,
                              reverse: bool = False) -> str:
    """Sample gradient colours uniformly (num_samples) or at explicit positions."""
    params = {"gradient": gradient, "num_samples": num_samples, "reverse": reverse}
    if positions is not None:
        params["positions"] = positions
    return execute_cmd("gradient_samples", params)


@mcp.tool()
def gimp_set_palette_columns(palette: str, columns: int) -> str:
    """Set a palette's display column count (built-in palettes are read-only)."""
    return execute_cmd("palette_columns", {"palette": palette, "columns": columns})


@mcp.tool()
def gimp_export_palette(palette: str, format: str, path: str) -> str:
    """Write a palette as css/java/php/python/text to an absolute path.

    The exporter reads the *active* context palette, so the tool activates the
    requested palette and restores the previous one afterwards."""
    return execute_cmd("palette_export", {"palette": palette, "format": format, "path": path})


@mcp.tool()
def gimp_create_palette(name: str) -> str:
    """Create an empty palette resource (GIMP suffixes a duplicate name)."""
    return execute_cmd("palette_create", {"name": name})


@mcp.tool()
def gimp_rename_palette(name: str, new_name: str) -> str:
    """Rename a palette resource."""
    return execute_cmd("palette_rename", {"name": name, "new_name": new_name})


@mcp.tool()
def gimp_delete_palette(name: str) -> str:
    """Delete a palette resource."""
    return execute_cmd("palette_delete", {"name": name})


@mcp.tool()
def gimp_rename_resource(kind: str, name: str, new_name: str) -> str:
    """Rename a resource (palette/brush/gradient/pattern/font)."""
    return execute_cmd("resource_rename", {"kind": kind, "name": name, "new_name": new_name})


@mcp.tool()
def gimp_delete_resource(kind: str, name: str) -> str:
    """Delete a resource (palette/brush/gradient/pattern/font)."""
    return execute_cmd("resource_delete", {"kind": kind, "name": name})

@mcp.tool()
def gimp_refresh_resources(kind: Optional[str] = None) -> str:
    """Rescan brush/pattern/gradient/palette/font/dynamics resources (all when omitted)."""
    return execute_cmd("resource_refresh", {"kind": kind})

@mcp.tool()
def gimp_get_item_info(item_id: int) -> str:
    """Report any item's type, parent, children, locks, colour tag, tattoo, parasites."""
    return execute_cmd("item_info", {"item_id": item_id})

@mcp.tool()
def gimp_color_out_of_gamut(color: Optional[str] = None, image_id: Optional[int] = None,
                            x: Optional[float] = None, y: Optional[float] = None,
                            profile_path: Optional[str] = None,
                            intent: str = "PERCEPTUAL") -> str:
    """Check whether a colour (or image pixel) falls outside a profile's gamut."""
    params = {"intent": intent}
    if color is not None:
        params["color"] = color
    if image_id is not None:
        params["image_id"] = image_id
    if x is not None:
        params["x"] = x
    if y is not None:
        params["y"] = y
    if profile_path is not None:
        params["profile_path"] = profile_path
    return execute_cmd("color_out_of_gamut", params)

@mcp.tool()
def gimp_rasterize_text_layer(layer_id: int) -> str:
    """Bake a text layer into a plain raster layer (glyphs only, canvas-sized)."""
    return execute_cmd("rasterize_text_layer", {"layer_id": layer_id})

@mcp.tool()
def gimp_layer_from_visible(image_id: int, name: Optional[str] = None,
                            position: int = 0) -> str:
    """Create a layer from the image's visible projection (merged copy)."""
    params = {"image_id": image_id, "position": position}
    if name is not None:
        params["name"] = name
    return execute_cmd("layer_from_visible", params)


@mcp.tool()
def gimp_layer_from_drawable(layer_id: int, image_id: Optional[int] = None,
                             name: Optional[str] = None, position: int = 0) -> str:
    """Copy a drawable into a new layer (same image by default)."""
    params = {"layer_id": layer_id, "position": position}
    if image_id is not None:
        params["image_id"] = image_id
    if name is not None:
        params["name"] = name
    return execute_cmd("layer_from_drawable", params)


@mcp.tool()
def gimp_get_layer_thumbnail(layer_id: int, width: int = 64, height: int = 64,
                             alpha: str = "KEEP_ALPHA") -> str:
    """Render a layer thumbnail as a base64 PNG."""
    return execute_cmd("layer_thumbnail", {"layer_id": layer_id, "width": width,
                                           "height": height, "alpha": alpha})


@mcp.tool()
def gimp_get_layer_bounds(layer_id: int) -> str:
    """Report a layer's size, offsets, and content bounds."""
    return execute_cmd("layer_bounds", {"layer_id": layer_id})


@mcp.tool()
def gimp_translate_selection(image_id: int, offx: int, offy: int) -> str:
    """Move the current selection by an integer offset."""
    return execute_cmd("selection_translate", {"image_id": image_id, "offx": offx, "offy": offy})


@mcp.tool()
def gimp_align_layer(layer_id: int, horizontal: str = "none",
                     vertical: str = "none") -> str:
    """Align a layer to the image canvas: left/center/right, top/middle/bottom."""
    return execute_cmd("align_layer", {"layer_id": layer_id, "horizontal": horizontal,
                                       "vertical": vertical})

@mcp.tool()
def gimp_paint_method(method: Optional[str] = None,
                      stroke_method: Optional[str] = None) -> str:
    """Get or set the paint method and stroke method (LINE/PAINT_METHOD)."""
    params = {}
    if method is not None:
        params["method"] = method
    if stroke_method is not None:
        params["stroke_method"] = stroke_method
    return execute_cmd("paint_method", params)


@mcp.tool()
def gimp_line_dash(pattern: Optional[list] = None, offset: Optional[float] = None) -> str:
    """Get or set the context line dash pattern and dash offset."""
    params = {}
    if pattern is not None:
        params["pattern"] = pattern
    if offset is not None:
        params["offset"] = offset
    return execute_cmd("line_dash", params)


@mcp.tool()
def gimp_transform_options(direction: Optional[str] = None,
                           resize: Optional[str] = None) -> str:
    """Get or set transform direction (FORWARD/BACKWARD) and resize mode."""
    params = {}
    if direction is not None:
        params["direction"] = direction
    if resize is not None:
        params["resize"] = resize
    return execute_cmd("transform_options", params)


@mcp.tool()
def gimp_dynamics(enabled: Optional[bool] = None, emulate: Optional[bool] = None,
                  name: Optional[str] = None, fade_length: Optional[float] = None,
                  fade_repeat: Optional[str] = None) -> str:
    """Get or set brush dynamics enable/emulate/name and paint fade options."""
    params = {}
    for key, value in (("enabled", enabled), ("emulate", emulate), ("name", name),
                       ("fade_length", fade_length), ("fade_repeat", fade_repeat)):
        if value is not None:
            params[key] = value
    return execute_cmd("dynamics", params)

@mcp.tool()
def gimp_transform_shear(layer_id: int, magnitude: float,
                         shear_type: str = "HORIZONTAL") -> str:
    """Shear a layer horizontally or vertically."""
    return execute_cmd("transform_shear", {"layer_id": layer_id, "magnitude": magnitude,
                                           "shear_type": shear_type})


@mcp.tool()
def gimp_transform_matrix(layer_id: int, coeffs: list) -> str:
    """Apply a 3x3 transformation matrix to a layer (9 numbers)."""
    return execute_cmd("transform_matrix", {"layer_id": layer_id, "coeffs": coeffs})


@mcp.tool()
def gimp_transform_2d(layer_id: int, source_x: float, source_y: float, scale_x: float,
                      scale_y: float, angle: float, dest_x: float, dest_y: float) -> str:
    """Scale/rotate a layer about a source point into a destination point."""
    return execute_cmd("transform_2d", {"layer_id": layer_id, "source_x": source_x,
                                        "source_y": source_y, "scale_x": scale_x,
                                        "scale_y": scale_y, "angle": angle,
                                        "dest_x": dest_x, "dest_y": dest_y})


@mcp.tool()
def gimp_transform_perspective(layer_id: int, corners: list) -> str:
    """Apply a perspective transform from 4 corner pairs (8 numbers)."""
    return execute_cmd("transform_perspective", {"layer_id": layer_id, "corners": corners})


@mcp.tool()
def gimp_set_tattoo(layer_id: int, tattoo: int) -> str:
    """Set an item's permanent tattoo (a positive integer identifier)."""
    return execute_cmd("set_tattoo", {"layer_id": layer_id, "tattoo": tattoo})

@mcp.tool()
def gimp_selection_sharpen(image_id: int) -> str:
    """Sharpen the selection mask, removing its anti-aliasing."""
    return execute_cmd("selection_sharpen", {"image_id": image_id})


@mcp.tool()
def gimp_selection_flood(image_id: int) -> str:
    """Fill holes in the selection mask."""
    return execute_cmd("selection_flood", {"image_id": image_id})


@mcp.tool()
def gimp_set_dither_matrix(width: int, height: int, matrix: Optional[list] = None) -> str:
    """Set the dither matrix used when converting to indexed mode (0,0 resets)."""
    params = {"width": width, "height": height}
    if matrix is not None:
        params["matrix"] = matrix
    return execute_cmd("set_dither_matrix", params)

@mcp.tool()
def gimp_set_text_advanced(layer_id: int, hint_style: Optional[str] = None,
                           outline_dash_offset: Optional[float] = None,
                           outline_direction: Optional[str] = None) -> str:
    """Set a text layer's hint style, outline dash offset, or outline direction."""
    params = {"layer_id": layer_id}
    for key, value in (("hint_style", hint_style),
                       ("outline_dash_offset", outline_dash_offset),
                       ("outline_direction", outline_direction)):
        if value is not None:
            params[key] = value
    return execute_cmd("text_set_advanced", params)


@mcp.tool()
def gimp_get_channel_info(channel_id: int, width: int = 32, height: int = 32) -> str:
    """Report a channel's attributes plus a base64 PNG thumbnail."""
    return execute_cmd("channel_info", {"channel_id": channel_id, "width": width,
                                        "height": height})


@mcp.tool()
def gimp_set_channel_color_tag(channel_id: int, tag: str) -> str:
    """Set a channel's colour tag (NONE/RED/ORANGE/YELLOW/GREEN/BLUE/VIOLET/GRAY/BROWN)."""
    return execute_cmd("set_channel_color_tag", {"channel_id": channel_id, "tag": tag})


@mcp.tool()
def gimp_set_layer_color_tag(layer_id: int, tag: str) -> str:
    """Set a layer's colour tag."""
    return execute_cmd("set_layer_color_tag", {"layer_id": layer_id, "tag": tag})

@mcp.tool()
def gimp_set_layer_mode(layer_id: int, mode: Optional[str] = None,
                        composite_mode: Optional[str] = None,
                        composite_space: Optional[str] = None,
                        blend_space: Optional[str] = None) -> str:
    """Set a layer's blend mode, composite mode, or composite/blend colour space."""
    params = {"layer_id": layer_id}
    for key, value in (("mode", mode), ("composite_mode", composite_mode),
                       ("composite_space", composite_space), ("blend_space", blend_space)):
        if value is not None:
            params[key] = value
    return execute_cmd("set_layer_mode", params)


@mcp.tool()
def gimp_pick_color(image_id: int, x: float, y: float, layer_id: Optional[int] = None,
                    sample_merged: bool = True, sample_average: bool = False,
                    average_radius: float = 0.0) -> str:
    """Sample a colour at a pixel position (optionally averaged or merged)."""
    params = {"image_id": image_id, "x": x, "y": y, "sample_merged": sample_merged,
              "sample_average": sample_average, "average_radius": average_radius}
    if layer_id is not None:
        params["layer_id"] = layer_id
    return execute_cmd("pick_color", params)

@mcp.tool()
def gimp_context_save() -> str:
    """Snapshot the full tool context (colours, resources, line, sampling, paint)."""
    return execute_cmd("context_save", {})


@mcp.tool()
def gimp_context_restore(state: dict) -> str:
    """Restore a context snapshot from gimp_context_save (reports partial failures)."""
    return execute_cmd("context_restore", {"state": state})


@mcp.tool()
def gimp_get_selected_items(image_id: int) -> str:
    """Report selected layer, channel, path, and drawable ids."""
    return execute_cmd("selected_items_get", {"image_id": image_id})


@mcp.tool()
def gimp_set_selected_items(image_id: int, channel_ids: Optional[list] = None,
                            path_ids: Optional[list] = None) -> str:
    """Select channels and/or paths by id (layers use gimp_set_selected_layers)."""
    params = {"image_id": image_id}
    if channel_ids is not None:
        params["channel_ids"] = channel_ids
    if path_ids is not None:
        params["path_ids"] = path_ids
    return execute_cmd("selected_items_set", params)

@mcp.tool()
def gimp_get_metadata(image_id: int, tag: Optional[str] = None,
                      include_xml: bool = True) -> str:
    """Read image metadata: EXIF/IPTC/XMP tag names, one tag value, or the XML."""
    params = {"image_id": image_id, "include_xml": include_xml}
    if tag is not None:
        params["tag"] = tag
    return execute_cmd("metadata_get", params)


@mcp.tool()
def gimp_save_metadata(image_id: int, path: str) -> str:
    """Write the image metadata as XML (GIMP serialize format)."""
    return execute_cmd("metadata_save", {"image_id": image_id, "path": path})


@mcp.tool()
def gimp_load_metadata(image_id: int, path: str) -> str:
    """Read metadata XML from a file and apply it to the image."""
    return execute_cmd("metadata_load", {"image_id": image_id, "path": path})

@mcp.tool()
def gimp_set_metadata_tag(image_id: int, tag: str, value: str | int,
                          kind: str = "string") -> str:
    """Set an EXIF/IPTC/XMP tag on the image metadata (kind: string or long)."""
    return execute_cmd("metadata_set_tag", {"image_id": image_id, "tag": tag,
                                            "value": value, "kind": kind})


@mcp.tool()
def gimp_clear_metadata_tag(image_id: int, tag: str) -> str:
    """Remove a tag from the image metadata."""
    return execute_cmd("metadata_clear_tag", {"image_id": image_id, "tag": tag})

@mcp.tool()
def gimp_move_guide(image_id: int, guide_id: int, position: int) -> str:
    """Move a guide by recreating it at a new position (GIMP has no move call)."""
    return execute_cmd("move_guide", {"image_id": image_id, "guide_id": guide_id,
                                      "position": position})


@mcp.tool()
def gimp_get_layer_mask(layer_id: int) -> str:
    """Report a layer's mask id and geometry; feed the id to drawable tools."""
    return execute_cmd("get_layer_mask", {"layer_id": layer_id})


# Backward compatibility tool
@mcp.tool()
def call_api(ctx: Context, api_path: str, args: Optional[list] = None,
             kwargs: Optional[dict] = None) -> str:
    """Call any GIMP API method dynamically (legacy compatibility).

    Parameters:
    - api_path: The path to the API method
    - args: List of positional arguments
    - kwargs: Dictionary of keyword arguments
    """
    return execute_cmd("call_api", {"api_path": api_path,
                                    "args": args or [], "kwargs": kwargs or {}})


def main():
    mcp.run()


if __name__ == "__main__":
    main()
