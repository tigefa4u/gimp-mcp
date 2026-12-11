#!/usr/bin/env python3
"""Headless smoke test for the gimp-mcp bridge.

Runs a representative slice of the tool surface over the raw newline-JSON
socket, optionally starting an isolated GIMP (`--new-instance`, no GUI) on a
spare port and shutting it down afterwards. Never touches a live GIMP session.

    python3 tests/headless_smoke.py --start

The plug-in must be installed first (`python3 install.py`). Pixel assertions
need Pillow; without it they are skipped and reported as such.
"""

import argparse
import base64
import re
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time

try:
    from PIL import Image
except ImportError:  # pixel assertions become skips
    Image = None

RESULTS = []


def check(label, condition, detail=""):
    ok = bool(condition)
    RESULTS.append((label, ok, detail))
    print(f"{'ok  ' if ok else 'FAIL'} {label}" + (f"  {detail}" if detail else ""))
    return ok


def skip(label, reason):
    RESULTS.append((label, None, reason))
    print(f"skip {label}  {reason}")


def section(name):
    print(f"\n--- {name} ---")


class Bridge:
    def __init__(self, host, port, timeout=60.0):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.f = self.sock.makefile("rw", encoding="utf-8")

    def call(self, command, **params):
        self.f.write(json.dumps({"command": command, "params": params}) + "\n")
        self.f.flush()
        line = self.f.readline()
        if not line:
            raise RuntimeError(f"{command}: the plug-in closed the connection")
        return json.loads(line)

    def ok(self, command, **params):
        response = self.call(command, **params)
        if response.get("status") != "success":
            raise RuntimeError(f"{command}: {response}")
        return response.get("result")

    def err(self, command, **params):
        response = self.call(command, **params)
        if response.get("status") != "error":
            raise RuntimeError(f"{command} unexpectedly succeeded: {response}")
        return response.get("message", "")

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


# ---------------------------------------------------------------- instance

def gimp_binary(explicit):
    if explicit:
        return explicit
    for name in ("gimp-3.2", "gimp-3.1", "gimp-3.0", "gimp"):
        found = shutil.which(name)
        if found:
            return found
    return None


def port_open(host, port):
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


def start_instance(binary, port, timeout):
    batch = f"(gimp-mcp-server RUN-NONINTERACTIVE {port})"
    command = [binary, "--new-instance", "-i", "--batch-interpreter",
               "plug-in-script-fu-eval", "-b", batch]
    log = tempfile.NamedTemporaryFile(prefix="gimp-mcp-smoke-", suffix=".log", delete=False)
    print("starting: " + " ".join(command))
    proc = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL, start_new_session=True)
    deadline = time.time() + timeout
    while time.time() < deadline:
        if port_open("127.0.0.1", port):
            return proc, log.name
        if proc.poll() is not None and not port_open("127.0.0.1", port):
            with open(log.name, encoding="utf-8", errors="replace") as handle:
                tail = "".join(handle.readlines()[-15:])
            print(f"GIMP exited (status {proc.returncode}) before the bridge opened:\n{tail}")
            return None, log.name
        time.sleep(0.5)
    print(f"timed out after {timeout}s waiting for port {port}")
    return None, log.name


def stop_instance(port):
    """Kill the isolated instance; identified by the port in its batch command."""
    pattern = f"RUN-NONINTERACTIVE {port}"
    pids = subprocess.run(["pgrep", "-f", pattern], capture_output=True, text=True).stdout.split()
    for pid in pids:
        try:
            os.kill(int(pid), signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass
    deadline = time.time() + 10
    while time.time() < deadline and port_open("127.0.0.1", port):
        time.sleep(0.3)
    return not port_open("127.0.0.1", port)


# ---------------------------------------------------------------- pixel proof

def pixel(path, x, y):
    with Image.open(path) as image:
        return image.convert("RGBA").getpixel((x, y))


def pixel_checks(path, expected):
    if Image is None:
        skip("pixel proof", "Pillow is not installed")
        return
    for label, (x, y), color in expected:
        check(f"pixel {label}", pixel(path, x, y) == color, str(pixel(path, x, y)))


# ---------------------------------------------------------------- suites

def test_basics(bridge):
    section("bridge")
    status = bridge.ok("ping")
    check("ping reports GIMP 3.x", str(status.get("gimp_version", "")).startswith("3."),
          str(status.get("gimp_version")))
    check("server is running", status.get("server_running") is True)
    check("images_open is an int", isinstance(status.get("images_open"), int))
    client_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "gimp_mcp_client.py")
    with open(client_path, encoding="utf-8") as handle:
        client_version = re.search(r'^__version__ = "([^"]+)"', handle.read(), re.MULTILINE)
    check("plugin version matches the client", client_version is not None
          and status.get("plugin_version") == client_version.group(1),
          f"{status.get('plugin_version')} vs {client_version.group(1) if client_version else None}")


def test_drawables(bridge, workdir):
    section("image, fill, selections, drawing")
    image = bridge.ok("image_new", width=160, height=120, fill_type="TRANSPARENT")
    image_id, layer_id = image["image_id"], image["layer_id"]
    check("image_new dimensions", (image["width"], image["height"]) == (160, 120))
    check("image_new reports display_id", "display_id" in image, str(image["display_id"]))

    result = bridge.ok("fill", layer_id=layer_id, color="#FF6600")
    check("fill covers the layer", result["filled"] and result["scope"] == "layer")

    result = bridge.ok("select_rectangle", image_id=image_id, x=10, y=10, width=60, height=40)
    check("rectangle bounds are exclusive", result["bounds"] == [10, 10, 70, 50], str(result["bounds"]))
    result = bridge.ok("fill", layer_id=layer_id, color="#00FF00")
    check("fill honours the selection", result["scope"] == "selection")

    result = bridge.ok("fill_polygon", image_id=image_id, points=[[90, 10], [140, 10], [115, 60]],
                       color="#1E6BFF", feather=0.0)
    check("fill_polygon paints and deselects", result["filled"] and result["kept_selection"] is False)

    result = bridge.ok("select_ellipse", image_id=image_id, x=20, y=70, width=60, height=40)
    check("ellipse bounds", result["bounds"] == [20, 70, 80, 110], str(result["bounds"]))
    result = bridge.ok("select_round_rectangle", image_id=image_id, x=20, y=70, width=60, height=40,
                       corner_radius_x=10, corner_radius_y=10)
    check("round rectangle bounds", result["bounds"] == [20, 70, 80, 110], str(result["bounds"]))

    # A feathered polygon must not leak its feather into the next selection.
    bridge.ok("select_polygon", image_id=image_id, points=[[5, 5], [25, 5], [15, 25]], feather=6.0)
    result = bridge.ok("select_rectangle", image_id=image_id, x=10, y=10, width=60, height=40)
    check("feather does not leak into the next selection", result["bounds"] == [10, 10, 70, 50],
          str(result["bounds"]))
    result = bridge.ok("selection_modify", image_id=image_id, operation="GROW", amount=4)
    check("grow selection", result["bounds"] == [6, 6, 74, 54], str(result["bounds"]))
    result = bridge.ok("selection_modify", image_id=image_id, operation="SHRINK", amount=2)
    check("shrink selection", result["bounds"] == [8, 8, 72, 52], str(result["bounds"]))
    bridge.ok("select_none", image_id=image_id)

    result = bridge.ok("select_contiguous", image_id=image_id, x=30, y=20, threshold=0.05)
    check("contiguous select finds the green patch", result["bounds"] == [10, 10, 70, 50],
          str(result["bounds"]))
    result = bridge.ok("select_by_color", image_id=image_id, color="#1E6BFF", threshold=0.05)
    check("select_by_color finds the blue polygon", result["non_empty"] is True, str(result["bounds"]))
    bridge.ok("select_none", image_id=image_id)

    bridge.ok("select_rectangle", image_id=image_id, x=100, y=70, width=40, height=40)
    result = bridge.ok("stroke_selection", image_id=image_id, layer_id=layer_id, width=4, color="#101010")
    check("stroke_selection", result["stroked"] is True)
    bridge.ok("select_none", image_id=image_id)

    out = os.path.join(workdir, "smoke.png")
    bridge.ok("export_image", image_id=image_id, path=out, options={"compression": 9})
    pixel_checks(out, [
        ("background", (5, 115), (255, 102, 0, 255)),
        ("green rectangle", (40, 30), (0, 255, 0, 255)),
        ("blue polygon", (115, 30), (30, 107, 255, 255)),
        ("stroke edge", (100, 90), (16, 16, 16, 255)),
    ])
    return image_id


def test_image_transforms(bridge):
    section("image transforms")
    own = bridge.ok("image_new", width=80, height=60, fill_type="TRANSPARENT")
    image_id = own["image_id"]
    try:
        bridge.ok("fill_polygon", image_id=image_id, points=[[10, 10], [40, 10], [25, 35]], color="#FFFFFF")
        result = bridge.ok("autocrop", image_id=image_id)
        check("autocrop trims to the drawing", (result["width"], result["height"]) == (30, 25), str(result))
        bridge.ok("select_rectangle", image_id=image_id, x=0, y=0, width=20, height=20)
        result = bridge.ok("crop_to_selection", image_id=image_id)
        check("crop to selection", (result["width"], result["height"]) == (20, 20), str(result))
        result = bridge.ok("scale_image", image_id=image_id, width=10, height=10)
        check("scale image", (result["width"], result["height"]) == (10, 10), str(result))
        result = bridge.ok("resize_canvas", image_id=image_id, width=20, height=20, offset_x=5, offset_y=5)
        check("resize canvas", (result["width"], result["height"]) == (20, 20), str(result))
        duplicate = bridge.ok("duplicate_image", image_id=image_id)
        check("duplicate image opens a copy",
              duplicate["image_id"] != image_id and duplicate["source_image_id"] == image_id, str(duplicate))
        bridge.ok("close_image", image_id=duplicate["image_id"])
    finally:
        bridge.ok("close_image", image_id=image_id)


def test_layers(bridge, image_id):
    section("layers, masks, ordering, alpha")
    top = bridge.ok("layer_new", image_id=image_id, name="top", width=160, height=120)["layer_id"]
    result = bridge.ok("layer_duplicate", layer_id=top, name="copy")
    copy_id = result["layer_id"]
    check("duplicate inserts above the source", result["position"] == 0, str(result["position"]))
    check("rename duplicate", bridge.ok("layer_set_name", layer_id=copy_id, name="renamed")["name"] == "renamed")

    check("layer resize", bridge.ok("layer_resize", layer_id=top, width=80, height=60,
                                    offset_x=10, offset_y=5)["width"] == 80)
    check("layer resize to image", bridge.ok("layer_resize_to_image", layer_id=top)["width"] == 160)
    check("layer scale", bridge.ok("layer_scale", layer_id=top, width=80, height=60)["height"] == 60)

    mask = bridge.ok("layer_add_mask", layer_id=copy_id, mask_type="WHITE")
    check("add mask", mask["width"] == 160 and mask["mask_id"])
    check("show mask", bridge.ok("layer_mask_show", layer_id=copy_id, visible=True)["show_mask"] is True)
    check("edit mask", bridge.ok("layer_mask_edit", layer_id=copy_id, editing=False)["edit_mask"] is False)
    check("remove mask", bridge.ok("layer_remove_mask", layer_id=copy_id, mode="DISCARD")["removed"] is True)
    check("mask ops need a mask",
          "has no mask" in bridge.err("layer_mask_show", layer_id=copy_id))

    order_before = [layer["id"] for layer in bridge.ok("layer_list", image_id=image_id)]
    original_position = order_before.index(copy_id)
    lowered = bridge.ok("layer_lower", layer_id=copy_id)
    check("lower moves one step", lowered["position"] == original_position + 1, str(lowered["position"]))
    raised = bridge.ok("layer_raise", layer_id=copy_id)
    check("raise restores the position", raised["position"] == original_position, str(raised["position"]))
    bottom = bridge.ok("layer_lower", layer_id=copy_id, to_end=True)
    count = len(bridge.ok("layer_list", image_id=image_id))
    check("lower to bottom", bottom["position"] == count - 1 and bottom["to_end"] is True,
          str(bottom["position"]))
    topmost = bridge.ok("layer_raise", layer_id=copy_id, to_end=True)
    check("raise to top", topmost["position"] == 0 and topmost["to_end"] is True,
          str(topmost["position"]))
    bridge.ok("layer_reorder", layer_id=copy_id, position=original_position)
    check("reorder bounds checked", "between 0 and" in bridge.err("layer_reorder", layer_id=copy_id, position=99))

    check("remove alpha", bridge.ok("layer_remove_alpha", layer_id=top)["has_alpha"] is False)
    check("add alpha", bridge.ok("layer_add_alpha", layer_id=top)["has_alpha"] is True)
    info = [layer for layer in bridge.ok("layer_list", image_id=image_id) if layer["id"] == top][0]
    check("layer info exposes state",
          {"has_alpha", "has_mask", "show_mask", "edit_mask"} <= set(info), str(sorted(info)))

    count_before = len(bridge.ok("layer_list", image_id=image_id))
    bridge.ok("merge_down", image_id=image_id, layer_id=copy_id)
    count_after = len(bridge.ok("layer_list", image_id=image_id))
    check("merge down reduces the stack", count_after == count_before - 1, f"{count_before} -> {count_after}")
    bridge.ok("layer_new", image_id=image_id, name="second", width=160, height=120)
    check("merge visible", bridge.ok("merge_visible_layers", image_id=image_id)["merged"] is True)
    check("merge visible leaves one layer", len(bridge.ok("layer_list", image_id=image_id)) == 1)


def test_text(bridge, workdir):
    section("text layers")
    own = bridge.ok("image_new", width=400, height=160, fill_type="WHITE")
    image_id = own["image_id"]
    try:
        fonts = bridge.ok("list_fonts")
        check("list_fonts returns families", fonts["count"] > 0, str(fonts["count"]))
        check("list_fonts filter narrows the list",
              bridge.ok("list_fonts", filter="DejaVu")["count"] < fonts["count"])

        created = bridge.ok("text_layer_new", image_id=image_id, text="Hello", font="Sans-serif",
                            size=48, color="#000000", x=20, y=30)
        layer_id = created["layer_id"]
        check("text layer auto-sizes", created["width"] > 0 and created["height"] > 0,
              f"{created['width']}x{created['height']}")
        check("text layer reports its text", created["text"] == "Hello" and created["font"] == "Sans-serif",
              str(created["text"]))
        check("text layer offsets applied", (created["offset_x"], created["offset_y"]) == (20, 30), str(created))
        check("layer list marks text layers",
              [layer.get("is_text") for layer in bridge.ok("layer_list", image_id=image_id)][0] is True)

        wider = bridge.ok("text_set", layer_id=layer_id, text="Hello World")
        check("editing text resizes the layer", wider["width"] > created["width"],
              f"{created['width']} -> {wider['width']}")
        alternative = next(name for name in fonts["fonts"] if name != "Sans-serif")
        smaller = bridge.ok("text_set_font", layer_id=layer_id, font=alternative, size=24)
        check("font and size change", smaller["font"] == alternative and smaller["font_size"] == 24.0,
              f"{smaller['font']} {smaller['font_size']}")
        check("smaller size shrinks the layer", smaller["height"] < wider["height"],
              f"{wider['height']} -> {smaller['height']}")
        colored = bridge.ok("text_set_color", layer_id=layer_id, color="#FF0000")
        check("text color applied", abs(colored["color"][0] - 1.0) < 0.01 and colored["color"][1] < 0.01,
              str([round(v, 3) for v in colored["color"]]))
        centered = bridge.ok("text_set_justification", layer_id=layer_id, justification="CENTER")
        check("justification applied", centered["justification"] == "CENTER", str(centered["justification"]))
        info = bridge.ok("text_info", layer_id=layer_id)
        check("get_text_info matches the layer", info["layer_id"] == layer_id and info["justification"] == "CENTER")
        check("text info exposes layout", {"line_spacing", "letter_spacing", "indent", "language", "antialias"} <= set(info),
              str(sorted(info))[:80])

        layout = bridge.ok("text_set_layout", layer_id=layer_id, line_spacing=6, letter_spacing=2,
                           indent=4, antialias=False)
        check("text layout applied",
              layout["line_spacing"] == 6.0 and layout["letter_spacing"] == 2.0
              and layout["indent"] == 4.0 and layout["antialias"] is False, str(layout["changed"]))
        check("layout language set", "en" in (bridge.ok("text_set_layout", layer_id=layer_id, language="en")["language"] or ""),
              "")
        check("empty layout refused", "Provide line_spacing" in bridge.err("text_set_layout", layer_id=layer_id))

        outline = bridge.ok("text_set_outline", layer_id=layer_id, enabled=True, color="#FF0000", width=3,
                            antialias=True, cap_style="ROUND", join_style="BEVEL", miter_limit=2)
        check("outline enabled", outline["outline"]["enabled"] == "STROKE_ONLY", str(outline["outline"]["enabled"]))
        check("outline width and colour",
              outline["outline"]["width"] == 3.0 and outline["outline"]["color"][0] > 0.99, str(outline["outline"]))
        check("outline caps and joins",
              outline["outline"]["cap_style"] == "ROUND" and outline["outline"]["join_style"] == "BEVEL", "")
        check("bad outline cap refused", "Unknown cap style" in bridge.err(
            "text_set_outline", layer_id=layer_id, cap_style="POINTY"))
        check("empty outline update refused", "Provide enabled" in bridge.err(
            "text_set_outline", layer_id=layer_id))

        out = os.path.join(workdir, "text.png")
        bridge.ok("export_image", image_id=image_id, path=out)
        if Image is None:
            skip("text renders pixels", "Pillow is not installed")
        else:
            with Image.open(out) as rendered:
                counts = rendered.convert("RGB").getcolors(maxcolors=1 << 24) or []
            reds = sum(count for count, value in counts
                       if value[0] > 150 and value[1] < 120 and value[2] < 120)
            check("text renders red pixels", reds > 100, f"{reds} red pixels")

        check("font must exist", "Font not found" in bridge.err(
            "text_set_font", layer_id=layer_id, font="Definitely Not A Font"))
        check("unknown unit refused", "Unknown unit" in bridge.err(
            "text_layer_new", image_id=image_id, text="x", unit="FURLONGS"))
        check("bad justification refused", "Unknown justification" in bridge.err(
            "text_set_justification", layer_id=layer_id, justification="SIDEWAYS"))
        plain = bridge.ok("layer_new", image_id=image_id, name="plain", width=10, height=10)["layer_id"]
        check("text tools reject plain layers", "not a text layer" in bridge.err("text_set", layer_id=plain, text="x"))
    finally:
        bridge.ok("close_image", image_id=image_id)


def test_color(bridge):
    section("context colours and colour operations")
    bridge.ok("set_colors", foreground="#FF0000", background="#0000FF")
    colors = bridge.ok("get_colors")
    check("set_colors updates the foreground", colors["foreground"][0] > 0.99 and colors["foreground"][2] < 0.01,
          str([round(v, 3) for v in colors["foreground"]]))
    check("set_colors updates the background", colors["background"][2] > 0.99,
          str([round(v, 3) for v in colors["background"]]))
    swapped = bridge.ok("swap_colors")
    check("swap_colors exchanges them", swapped["foreground"][2] > 0.99 and swapped["background"][0] > 0.99,
          str(swapped["foreground"]))
    reset = bridge.ok("reset_colors")
    check("reset_colors restores defaults", reset["foreground"][0] < 0.01 and reset["background"][0] > 0.99,
          str(reset))
    check("set_colors needs a colour", "Provide 'foreground'" in bridge.err("set_colors"))

    own = bridge.ok("image_new", width=32, height=32, fill_type="WHITE")
    image_id, layer_id = own["image_id"], own["layer_id"]

    def paint(color):
        bridge.ok("fill", layer_id=layer_id, color=color)

    def pixel():
        return bridge.ok("pdb_call", procedure="gimp-drawable-get-pixel",
                         args={"drawable": layer_id, "x-coord": 16, "y-coord": 16})

    try:
        paint("#303030")
        check("base pixel is dark grey", 0.02 < pixel()[0] < 0.04, str(pixel()))
        check("invert applied", bridge.ok("invert", layer_id=layer_id)["applied"] is True)
        check("invert lightens a dark grey", pixel()[0] > 0.5, str(pixel()))

        paint("#FF0000")
        check("desaturate applied", bridge.ok("desaturate", layer_id=layer_id)["applied"] is True)
        grey = pixel()
        check("desaturate equalises the channels", max(grey[:3]) - min(grey[:3]) < 0.005,
              str([round(v, 3) for v in grey[:3]]))

        paint("#404040")
        before = pixel()[0]
        check("brightness applied", bridge.ok("brightness_contrast", layer_id=layer_id,
                                              brightness=0.5)["applied"] is True)
        check("brightness raises the value", pixel()[0] > before + 0.1, f"{before:.3f} -> {pixel()[0]:.3f}")

        paint("#808080")
        check("colorize applied", bridge.ok("colorize", layer_id=layer_id, hue=210, saturation=60,
                                            lightness=0)["applied"] is True)
        tinted = pixel()
        check("colorize tints blue", tinted[2] > tinted[0], str([round(v, 3) for v in tinted[:3]]))

        paint("#808080")
        check("posterize applied", bridge.ok("posterize", layer_id=layer_id, levels=2)["applied"] is True)
        check("posterize 2 pushes grey to white", pixel()[0] > 0.99, str(pixel()))

        paint("#808080")
        check("threshold applied", bridge.ok("threshold", layer_id=layer_id, low=0.2, high=0.8)["applied"] is True)
        check("threshold inside the range is white", pixel()[0] > 0.99, str(pixel()))
        paint("#808080")
        check("threshold outside the range is black",
              bridge.ok("threshold", layer_id=layer_id, low=0.9, high=1.0)["applied"] is True
              and pixel()[0] < 0.01, str(pixel()))

        check("unknown desaturate mode refused", "Unknown desaturate mode" in bridge.err(
            "desaturate", layer_id=layer_id, mode="SEPIA"))
        check("brightness range enforced", "between -1.0 and 1.0" in bridge.err(
            "brightness_contrast", layer_id=layer_id, brightness=2.0))
        check("posterize range enforced", "between 2 and 256" in bridge.err(
            "posterize", layer_id=layer_id, levels=1))
        check("colorize hue range enforced", "between 0 and 360" in bridge.err(
            "colorize", layer_id=layer_id, hue=400))
        check("threshold order enforced", "must not exceed" in bridge.err(
            "threshold", layer_id=layer_id, low=0.8, high=0.2))
        check("unknown threshold channel refused", "Unknown channel" in bridge.err(
            "threshold", layer_id=layer_id, channel="SEPIA"))
        check("colour ops reject unknown layers", "not found" in bridge.err("invert", layer_id=999999))
    finally:
        bridge.ok("close_image", image_id=image_id)


def test_channels(bridge):
    section("channels")
    own = bridge.ok("image_new", width=60, height=40, fill_type="WHITE")
    image_id = own["image_id"]
    other = bridge.ok("image_new", width=20, height=20, fill_type="WHITE")
    other_id = other["image_id"]
    try:
        check("fresh image has no channels", len(bridge.ok("list_channels", image_id=image_id)) == 0)
        check("saving an empty selection is refused",
              "empty" in bridge.err("save_selection_to_channel", image_id=image_id))

        bridge.ok("select_rectangle", image_id=image_id, x=5, y=5, width=20, height=10)
        saved = bridge.ok("save_selection_to_channel", image_id=image_id, name="from-selection")
        check("selection saved as a channel",
              saved["name"] == "from-selection" and (saved["width"], saved["height"]) == (60, 40), str(saved["id"]))
        check("channel listed", len(bridge.ok("list_channels", image_id=image_id)) == 1)
        check("image_get reports channels", len(bridge.ok("image_get", image_id=image_id)["channels"]) == 1)

        bridge.ok("select_none", image_id=image_id)
        restored = bridge.ok("channel_to_selection", image_id=image_id, channel_id=saved["id"])
        check("channel back to selection", restored["bounds"] == [5, 5, 25, 15], str(restored["bounds"]))
        bridge.ok("select_none", image_id=image_id)

        created = bridge.ok("create_channel", image_id=image_id, name="mask", color="#FF0000")
        check("create_channel defaults to the image size",
              (created["width"], created["height"]) == (60, 40), str(created))
        check("channel colour applied", created["color"][0] > 0.99, str(created["color"]))
        check("show_masked defaults on", created["show_masked"] is True)
        check("new channel is inserted", len(bridge.ok("list_channels", image_id=image_id)) == 2)

        updated = bridge.ok("set_channel_properties", image_id=image_id, channel_id=created["id"],
                            name="renamed", opacity=50, visible=False, show_masked=False, color="#00FF00")
        check("channel properties update",
              updated["name"] == "renamed" and updated["opacity"] == 50.0
              and updated["visible"] is False and updated["show_masked"] is False, str(updated))
        check("channel colour change", updated["color"][1] > 0.99, str(updated["color"]))
        check("channel opacity range enforced", "between 0 and 100" in bridge.err(
            "set_channel_properties", image_id=image_id, channel_id=created["id"], opacity=150))

        copy = bridge.ok("duplicate_channel", image_id=image_id, channel_id=created["id"])
        check("duplicate_channel", copy["id"] != created["id"] and copy["name"] == "renamed copy", str(copy["name"]))
        check("three channels", len(bridge.ok("list_channels", image_id=image_id)) == 3)

        combined = bridge.ok("combine_masks", image_id=image_id, channel1_id=created["id"],
                             channel2_id=saved["id"], operation="ADD")
        check("combine_masks", combined["combined"] is True and combined["operation"] == "ADD", str(combined))

        component = bridge.ok("new_channel_from_component", image_id=image_id, component="RED", name="red")
        check("channel from component", component["component"] == "RED" and component["name"] == "red", str(component))

        removed = bridge.ok("remove_channel", image_id=image_id, channel_id=copy["id"])
        check("remove_channel", removed["removed"] is True)
        check("channel count after removal", len(bridge.ok("list_channels", image_id=image_id)) == 3,
              str(len(bridge.ok("list_channels", image_id=image_id))))

        check("unknown channel refused", "not found" in bridge.err(
            "channel_to_selection", image_id=image_id, channel_id=999999))
        check("unknown component refused", "Unknown component" in bridge.err(
            "new_channel_from_component", image_id=image_id, component="MAGENTA"))
        bridge.ok("create_channel", image_id=other_id, name="foreign")
        foreign = bridge.ok("list_channels", image_id=other_id)[0]["id"]
        check("channel from another image refused", "does not belong" in bridge.err(
            "remove_channel", image_id=image_id, channel_id=foreign))
    finally:
        bridge.ok("close_image", image_id=image_id)
        bridge.ok("close_image", image_id=other_id)


def test_paths(bridge, workdir):
    section("paths")
    own = bridge.ok("image_new", width=64, height=48, fill_type="WHITE")
    image_id, layer_id = own["image_id"], own["layer_id"]
    other = bridge.ok("image_new", width=20, height=20, fill_type="WHITE")
    other_id = other["image_id"]
    try:
        check("fresh image has no paths", len(bridge.ok("list_paths", image_id=image_id)) == 0)
        path = bridge.ok("path_create", image_id=image_id, name="line")
        check("path created and inserted",
              path["name"] == "line" and len(bridge.ok("list_paths", image_id=image_id)) == 1, str(path["id"]))
        check("image_get reports paths", len(bridge.ok("image_get", image_id=image_id)["paths"]) == 1)

        stroke = bridge.ok("path_add_stroke", image_id=image_id, path_id=path["id"],
                           points=[[5, 20], [59, 20]])
        check("stroke added", stroke["stroke_id"] and stroke["points"] == 2 and stroke["strokes"] == [stroke["stroke_id"]],
              str(stroke))
        info = bridge.ok("path_info", image_id=image_id, path_id=path["id"])
        detail = info["stroke_details"][0]
        check("path info reports the stroke", detail["type"] == "BEZIER" and detail["closed"] is False, str(detail["type"]))
        check("stroke length", abs(detail["length"] - 54.0) < 1.0, str(detail["length"]))
        check("stroke points keep the endpoints",
              detail["points"][:2] == [5.0, 20.0] and detail["points"][-2:] == [59.0, 20.0],
              str(detail["points"]))

        # Paint the single-stroke path onto the layer and prove it drew.
        bridge.ok("set_colors", foreground="#000000")
        bridge.ok("set_resource", type="brush", name="2. Hardness 050")
        bridge.ok("set_brush_options", size=2, hardness=1.0)
        painted = bridge.ok("path_stroke_layer", image_id=image_id, path_id=path["id"], layer_id=layer_id)
        check("path stroked onto the layer", painted["stroked"] is True, str(painted))
        line_pixel = bridge.ok("pdb_call", procedure="gimp-drawable-get-pixel",
                               args={"drawable": layer_id, "x-coord": 30, "y-coord": 20})
        off_pixel = bridge.ok("pdb_call", procedure="gimp-drawable-get-pixel",
                              args={"drawable": layer_id, "x-coord": 30, "y-coord": 40})
        check("path stroke painted pixels", line_pixel[0] < 0.2, str([round(v, 3) for v in line_pixel]))
        check("path stroke left the rest alone", off_pixel[0] > 0.9, str([round(v, 3) for v in off_pixel]))

        ellipse = bridge.ok("path_add_ellipse", image_id=image_id, path_id=path["id"],
                            center_x=32, center_y=24, radius_x=8, radius_y=6)
        check("ellipse stroke added", ellipse["stroke_id"] and len(ellipse["strokes"]) == 2, str(ellipse))

        # An open stroke selects nothing; the closed ellipse provides the region.
        selected = bridge.ok("path_to_selection", image_id=image_id, path_id=path["id"])
        check("path to selection uses the closed stroke", selected["bounds"] == [24, 18, 40, 30],
              str(selected["bounds"]))
        bridge.ok("select_none", image_id=image_id)

        ext = bridge.ok("path_extend_stroke", image_id=image_id, path_id=path["id"],
                        stroke_id=stroke["stroke_id"],
                        points=[[5, 20], [20, 40], [59, 20]], mode="CURVE")
        check("curve extension", ext["segments"] == 1 and ext["mode"] == "CURVE", str(ext))
        check("curve mode validation", "CURVE mode" in bridge.err(
            "path_extend_stroke", image_id=image_id, path_id=path["id"], stroke_id=stroke["stroke_id"],
            points=[1, 2, 3, 4], mode="CURVE"))
        detail = bridge.ok("path_info", image_id=image_id, path_id=path["id"])["stroke_details"][0]
        check("curve adds control points", len(detail["points"]) > 12, str(detail["points"]))

        text = bridge.ok("text_layer_new", image_id=image_id, text="Hi", font="Sans-serif", size=24, color="#000000")
        text_path = bridge.ok("path_from_text_layer", image_id=image_id, layer_id=text["layer_id"])
        check("path from text layer", text_path["strokes"] and text_path["id"] != path["id"], str(text_path["id"]))

        svg = os.path.join(workdir, "paths.svg")
        exported = bridge.ok("path_export", image_id=image_id, path=svg)
        check("paths exported to svg", exported["exists"] and exported["bytes"] > 0, str(exported["bytes"]))
        if exported["exists"]:
            with open(svg, encoding="utf-8", errors="replace") as handle:
                body = handle.read()
            check("svg contains path data", "<svg" in body and "path" in body, body[:40])

        imported = bridge.ok("path_import", image_id=other_id, path=svg)
        check("paths imported into another image", imported["count"] >= 1, str(imported["count"]))

        # Stroke geometry transforms (after the paint/export checks above).
        translated = bridge.ok("path_translate_stroke", image_id=image_id, path_id=path["id"],
                               stroke_id=stroke["stroke_id"], x=5, y=5)
        check("stroke translated", translated["stroke"]["points"][:2] == [10.0, 25.0],
              str(translated["stroke"]["points"][:2]))
        # The stroke carries a curve tail from the extension above, so compare
        # against its own length rather than the original straight line.
        before_scale = translated["stroke"]["length"]
        scaled = bridge.ok("path_scale_stroke", image_id=image_id, path_id=path["id"],
                           stroke_id=stroke["stroke_id"], scale_x=2, scale_y=2)
        check("stroke scaled", abs(scaled["stroke"]["length"] - 2 * before_scale) < 1.0,
              f"{before_scale} -> {scaled['stroke']['length']}")
        after_scale = scaled["stroke"]["length"]
        rotated = bridge.ok("path_rotate_stroke", image_id=image_id, path_id=path["id"],
                            stroke_id=stroke["stroke_id"], angle=90, center_x=0, center_y=0)
        check("stroke rotated", rotated["transformed"] is True
              and abs(rotated["stroke"]["length"] - after_scale) < 1.0, str(rotated["stroke"]["length"]))
        flipped = bridge.ok("path_flip_stroke", image_id=image_id, path_id=path["id"],
                            stroke_id=stroke["stroke_id"], direction="HORIZONTAL")
        check("stroke flipped", flipped["transformed"] is True, str(flipped["operation"]))
        reversed_ = bridge.ok("path_reverse_stroke", image_id=image_id, path_id=path["id"],
                              stroke_id=stroke["stroke_id"])
        check("stroke reversed", reversed_["transformed"] is True, str(reversed_["operation"]))
        check("unknown stroke refused", "not found on path" in bridge.err(
            "path_reverse_stroke", image_id=image_id, path_id=path["id"], stroke_id=999999))

        removed = bridge.ok("path_delete", image_id=image_id, path_id=path["id"])
        check("path deleted", removed["removed"] is True)
        check("unknown path refused", "not found" in bridge.err(
            "path_to_selection", image_id=image_id, path_id=999999))
        bridge.ok("path_create", image_id=other_id, name="foreign")
        foreign = bridge.ok("list_paths", image_id=other_id)[0]["id"]
        check("path from another image refused", "does not belong" in bridge.err(
            "path_to_selection", image_id=image_id, path_id=foreign))
    finally:
        bridge.ok("close_image", image_id=image_id)
        bridge.ok("close_image", image_id=other_id)


def test_guides_grid_samples(bridge):
    section("guides, grid, sample points")
    own = bridge.ok("image_new", width=80, height=60, fill_type="WHITE")
    image_id = own["image_id"]
    try:
        horizontal = bridge.ok("guide_add", image_id=image_id, orientation="HORIZONTAL", position=10)
        vertical = bridge.ok("guide_add", image_id=image_id, orientation="VERTICAL", position=20)
        check("horizontal guide added",
              horizontal["orientation"] == "HORIZONTAL" and horizontal["position"] == 10, str(horizontal))
        check("vertical guide added",
              vertical["orientation"] == "VERTICAL" and vertical["position"] == 20, str(vertical))

        guides = bridge.ok("guide_list", image_id=image_id)
        check("both guides listed", len(guides) == 2, str(guides))
        found = bridge.ok("guide_find", image_id=image_id, orientation="VERTICAL")
        check("guide_find filters by orientation",
              len(found) == 1 and found[0]["guide_id"] == vertical["guide_id"], str(found))
        near = bridge.ok("guide_find", image_id=image_id, position=12, tolerance=3)
        check("guide_find honours tolerance", len(near) == 1 and near[0]["position"] == 10, str(near))

        check("guide deleted", bridge.ok("guide_delete", image_id=image_id, guide_id=vertical["guide_id"])["removed"] is True)
        check("guide list shrinks", len(bridge.ok("guide_list", image_id=image_id)) == 1)
        check("unknown guide refused", "not found" in bridge.err(
            "guide_delete", image_id=image_id, guide_id=999999))
        check("bad orientation refused", "Unknown orientation" in bridge.err(
            "guide_add", image_id=image_id, orientation="DIAGONAL", position=5))

        grid = bridge.ok("grid_get", image_id=image_id)
        check("grid defaults", grid["style"] == "SOLID" and (grid["spacing_x"], grid["spacing_y"]) == (10.0, 10.0),
              str(grid))
        updated = bridge.ok("grid_set", image_id=image_id, style="INTERSECTIONS", spacing_x=12, spacing_y=8,
                            offset_x=3, offset_y=4, foreground="#FF0000")
        check("grid style updated", updated["style"] == "INTERSECTIONS", str(updated["style"]))
        check("grid spacing updated", (updated["spacing_x"], updated["spacing_y"]) == (12.0, 8.0), str(updated))
        check("grid offset updated", (updated["offset_x"], updated["offset_y"]) == (3.0, 4.0), str(updated))
        check("grid colour updated", updated["foreground"][0] > 0.99, str(updated["foreground"]))
        check("grid changes reported", "spacing" in updated["changed"], str(updated["changed"]))
        check("empty grid_set refused", "at least one grid property" in bridge.err("grid_set", image_id=image_id))
        check("bad grid style refused", "Unknown grid style" in bridge.err(
            "grid_set", image_id=image_id, style="ZIGZAG"))
        check("grid spacing validated", "must be positive" in bridge.err(
            "grid_set", image_id=image_id, spacing_x=0))

        sample = bridge.ok("sample_add", image_id=image_id, x=20, y=15)
        check("sample point added", (sample["x"], sample["y"]) == (20, 15), str(sample))
        check("sample point listed", len(bridge.ok("sample_list", image_id=image_id)) == 1)
        fetched = bridge.ok("sample_get", image_id=image_id, sample_point_id=sample["sample_point_id"])
        check("sample point fetched", (fetched["x"], fetched["y"]) == (20, 15), str(fetched))
        check("sample point deleted", bridge.ok(
            "sample_delete", image_id=image_id, sample_point_id=sample["sample_point_id"])["removed"] is True)
        check("sample list empty again", len(bridge.ok("sample_list", image_id=image_id)) == 0)
        check("unknown sample refused", "not found" in bridge.err(
            "sample_get", image_id=image_id, sample_point_id=999999))
        check("sample point needs coordinates", "Missing 'x'" in bridge.err("sample_add", image_id=image_id))
    finally:
        bridge.ok("close_image", image_id=image_id)


def test_context(bridge):
    section("context and resources")
    initial = bridge.ok("context_get")
    check("context snapshot has the core fields",
          {"foreground", "background", "brush", "line_width", "interpolation", "sample_threshold"} <= set(initial),
          str(sorted(initial))[:80])
    check("default interpolation is CUBIC", initial["interpolation"] == "CUBIC", initial["interpolation"])
    check("default sample threshold", abs(initial["sample_threshold"] - 1 / 17) < 0.01, str(initial["sample_threshold"]))

    brushes = bridge.ok("list_resources", type="brush")
    check("brush resources listed", brushes["count"] > 0, str(brushes["count"]))
    gradients = bridge.ok("list_resources", type="gradient")
    check("gradient resources listed", gradients["count"] > 0, str(gradients["count"]))
    filtered = bridge.ok("list_resources", type="gradient", filter="FG")
    check("resource filter narrows the list", 0 < filtered["count"] < gradients["count"], str(filtered["count"]))
    check("unknown resource type refused", "type must be" in bridge.err("list_resources", type="dynamics"))

    subject = brushes["names"][0]
    selected = bridge.ok("set_resource", type="brush", name=subject)
    check("brush selected", selected["name"] == subject and selected["context"]["brush"] == subject, str(selected["name"]))
    check("unknown brush refused", "Unknown brush" in bridge.err("set_resource", type="brush", name="No Such Brush"))
    dynamics = initial["dynamics"]
    check("dynamics selected idempotently",
          bridge.ok("set_resource", type="dynamics", name=dynamics)["name"] == dynamics, dynamics)

    sample = bridge.ok("set_sample_options", threshold=0.2, merged=True, criterion="RGB_RED", transparent=False)
    check("sample options applied",
          sample["merged"] is True and sample["criterion"] == "RGB_RED" and sample["transparent"] is False
          and abs(sample["threshold"] - 0.2) < 0.001, str(sample))
    check("sample threshold validated", "between 0.0 and 1.0" in bridge.err("set_sample_options", threshold=2))
    check("sample criterion validated", "Unknown criterion" in bridge.err("set_sample_options", criterion="MAGIC"))
    check("sample options need a value", "Provide threshold" in bridge.err("set_sample_options"))

    check("interpolation set", bridge.ok("set_interpolation", interpolation="NOHALO")["interpolation"] == "NOHALO")
    check("bad interpolation refused", "Unknown interpolation" in bridge.err("set_interpolation", interpolation="LANCZOS"))

    line = bridge.ok("set_line_options", width=10, cap_style="ROUND", join_style="BEVEL", miter_limit=2)
    check("line options applied",
          line["line_width"] == 10.0 and line["line_cap"] == "ROUND" and line["line_join"] == "BEVEL"
          and line["line_miter_limit"] == 2.0, str(line))
    check("line width validated", "must be positive" in bridge.err("set_line_options", width=0))
    check("cap style validated", "Unknown cap style" in bridge.err("set_line_options", cap_style="POINTY"))

    # Stroke width follows the brush size, not context line width.
    own = bridge.ok("image_new", width=80, height=60, fill_type="WHITE")
    image_id, layer_id = own["image_id"], own["layer_id"]
    try:
        bridge.ok("set_colors", foreground="#000000")
        bridge.ok("set_resource", type="brush", name="2. Hardness 050")
        thin_brush = bridge.ok("set_brush_options", size=2, hardness=1.0)
        check("brush size applied", thin_brush["size"] == 2.0 and thin_brush["hardness"] == 1.0, str(thin_brush))
        check("brush size validated", "must be positive" in bridge.err("set_brush_options", size=0))
        check("brush hardness validated", "between 0.0 and 1.0" in bridge.err("set_brush_options", hardness=2))
        check("brush options need a value", "Provide size" in bridge.err("set_brush_options"))

        bridge.ok("select_rectangle", image_id=image_id, x=20, y=20, width=40, height=20)
        bridge.ok("stroke_selection", image_id=image_id, layer_id=layer_id)
        thin = bridge.ok("pdb_call", procedure="gimp-drawable-get-pixel",
                         args={"drawable": layer_id, "x-coord": 18, "y-coord": 30})
        bridge.ok("select_none", image_id=image_id)
        bridge.ok("fill", layer_id=layer_id, color="#FFFFFF")
        # gimp_fill sets the context foreground, so restore black before stroking again.
        bridge.ok("set_colors", foreground="#000000")
        bridge.ok("set_brush_options", size=10)
        bridge.ok("select_rectangle", image_id=image_id, x=20, y=20, width=40, height=20)
        bridge.ok("stroke_selection", image_id=image_id, layer_id=layer_id)
        thick = bridge.ok("pdb_call", procedure="gimp-drawable-get-pixel",
                          args={"drawable": layer_id, "x-coord": 18, "y-coord": 30})
        bridge.ok("select_none", image_id=image_id)
        check("thin brush misses 2px out", thin[0] > 0.9, str([round(v, 3) for v in thin]))
        check("thick brush reaches 2px out", thick[0] < 0.2, str([round(v, 3) for v in thick]))
    finally:
        bridge.ok("close_image", image_id=image_id)

    reset = bridge.ok("context_reset")
    check("context reset restores the interpolation", reset["interpolation"] == "CUBIC", reset["interpolation"])
    check("context reset restores the threshold",
          abs(reset["sample_threshold"] - initial["sample_threshold"]) < 1e-6, str(reset["sample_threshold"]))
    check("context reset restores the line width",
          abs(reset["line_width"] - initial["line_width"]) < 1e-6, str(reset["line_width"]))


def test_image_lifecycle(bridge, workdir):
    section("image resolution, mode, precision, undo, selection")
    own = bridge.ok("image_new", width=64, height=48, fill_type="WHITE")
    image_id, _layer_id = own["image_id"], own["layer_id"]
    try:
        resolution = bridge.ok("image_resolution_get", image_id=image_id)
        check("default resolution is 300 dpi inches",
              resolution["resolution_x"] == 300.0 and resolution["unit"] == "inches", str(resolution))
        updated = bridge.ok("image_resolution_set", image_id=image_id, x=150, unit="INCH")
        check("resolution updated", updated["resolution_x"] == 150.0 and updated["resolution_y"] == 150.0, str(updated))
        check("resolution validated", "must be positive" in bridge.err(
            "image_resolution_set", image_id=image_id, x=0))

        bridge.ok("layer_new", image_id=image_id, name="small", width=10, height=10)
        bridge.ok("resize_canvas", image_id=image_id, width=200, height=200)
        shrunk = bridge.ok("image_resize_to_layers", image_id=image_id)
        check("resize image to layers", shrunk["width"] == 64 and shrunk["height"] == 48, str(shrunk))

        gray = bridge.ok("image_convert_mode", image_id=image_id, mode="GRAY")
        check("convert to grayscale", gray["converted"] is True and gray["base_type"] == 1, str(gray))
        check("unknown mode refused", "Unknown mode" in bridge.err(
            "image_convert_mode", image_id=image_id, mode="CMYK"))
        rgb = bridge.ok("image_convert_mode", image_id=image_id, mode="RGB")
        check("convert back to RGB", rgb["base_type"] == 0, str(rgb))
        indexed = bridge.ok("image_convert_mode", image_id=image_id, mode="INDEXED", colors=16)
        check("convert to indexed", indexed["converted"] is True and indexed["base_type"] == 2, str(indexed))
        bridge.ok("image_convert_mode", image_id=image_id, mode="RGB")

        precise = bridge.ok("image_set_precision", image_id=image_id, precision="U16")
        check("precision converted", precise["converted"] is True and precise["precision"] == "U16_NON_LINEAR",
              str(precise))
        check("precision validated", "Unknown precision" in bridge.err(
            "image_set_precision", image_id=image_id, precision="QUAD"))
        bridge.ok("image_set_precision", image_id=image_id, precision="U8_NON_LINEAR")
        info = bridge.ok("image_get", image_id=image_id)
        check("image reports status", info["dirty"] is True and info["base_type_name"] == "RGB"
              and info["unit"] == "inches", str({k: info[k] for k in ("dirty", "base_type_name", "unit")}))
        check("image reports no file yet", info["xcf_file"] is None and info["file_path"] is None
              and info["imported_file"] is None, str(info["xcf_file"]))
        check("image components reported", set(info["components"]) >= {"RED", "GREEN", "BLUE"}
              and info["components"]["RED"]["visible"] is True, str(info["components"]))
        marked = bridge.ok("image_file_set", image_id=image_id, path="/tmp/gimp-mcp-mark.xcf")
        check("image file marked", marked["file_path"] == "/tmp/gimp-mcp-mark.xcf", str(marked))
        check("image file read back", bridge.ok("image_get", image_id=image_id)["file_path"]
              == "/tmp/gimp-mcp-mark.xcf")
        check("image file needs a path", "Missing 'path'" in bridge.err(
            "image_file_set", image_id=image_id))
        hidden = bridge.ok("image_component", image_id=image_id, component="RED", visible=False)
        check("component visible toggled", hidden["visible"] is False, str(hidden))
        check("component toggle read back",
              bridge.ok("image_get", image_id=image_id)["components"]["RED"]["visible"] is False)
        bridge.ok("image_component", image_id=image_id, component="RED", visible=True)
        check("component needs a change", "Provide 'active'" in bridge.err(
            "image_component", image_id=image_id, component="RED"))
        check("unknown component refused", "Unknown component" in bridge.err(
            "image_component", image_id=image_id, component="PINK", visible=False))
        for target in ("layers", "paths", "channels"):
            frozen = bridge.ok("image_frozen", image_id=image_id, target=target, frozen=True)
            thawed = bridge.ok("image_frozen", image_id=image_id, target=target, frozen=False)
            check(f"{target} freeze/thaw", frozen["frozen"] is True and thawed["frozen"] is False,
                  str((frozen, thawed)))
        check("unknown freeze target refused", "Unknown freeze target" in bridge.err(
            "image_frozen", image_id=image_id, target="masks", frozen=True))
        check("pixel unit is not an image unit", "not an image unit" in bridge.err(
            "image_resolution_set", image_id=image_id, x=300, y=300, unit="PIXEL"))
        mm = bridge.ok("image_resolution_set", image_id=image_id, x=300, y=300, unit="MM")
        check("resolution unit applied", mm["unit"] == "millimeters", str(mm["unit"]))
        bridge.ok("image_resolution_set", image_id=image_id, x=300, y=300, unit="INCH")

        thumbnail = bridge.ok("image_thumbnail", image_id=image_id, width=32, height=32)
        check("thumbnail rendered", 0 < thumbnail["width"] <= 32 and 0 < thumbnail["height"] <= 32, str(thumbnail["width"]))
        if Image is None:
            skip("thumbnail decodes", "Pillow is not installed")
        else:
            import base64
            import io
            with Image.open(io.BytesIO(base64.b64decode(thumbnail["png_base64"]))) as thumb:
                check("thumbnail decodes as png", thumb.format == "PNG" and thumb.width == thumbnail["width"],
                      f"{thumb.size}")
        check("thumbnail alpha validated", "Unknown alpha mode" in bridge.err(
            "image_thumbnail", image_id=image_id, alpha="NOPE"))

        check("undo group opened", bridge.ok("undo_group_start", image_id=image_id)["started"] is True)
        check("undo group closed", bridge.ok("undo_group_end", image_id=image_id)["ended"] is True)
        check("undo disabled", bridge.ok("undo_enable", image_id=image_id, enabled=False)["undo_enabled"] is False)
        check("undo re-enabled", bridge.ok("undo_enable", image_id=image_id, enabled=True)["undo_enabled"] is True)
        check("undo frozen", bridge.ok("undo_frozen", image_id=image_id, frozen=True)["frozen"] is True)
        check("undo thawed", bridge.ok("undo_frozen", image_id=image_id, frozen=False)["frozen"] is False)

        second = bridge.ok("layer_new", image_id=image_id, name="second", width=20, height=20)["layer_id"]
        selected = bridge.ok("selected_layers_set", image_id=image_id, layer_ids=[second])
        check("selected layers set", selected["layer_ids"] == [second], str(selected))
        current = bridge.ok("selected_layers_get", image_id=image_id)
        check("selected layers read back", len(current) == 1 and current[0]["id"] == second,
              str([layer["name"] for layer in current]))
        check("empty selection refused", "non-empty list" in bridge.err(
            "selected_layers_set", image_id=image_id, layer_ids=[]))
    finally:
        bridge.ok("close_image", image_id=image_id)


def test_files_metadata(bridge, workdir):
    section("loading, XCF, file lookup, metadata")
    layers = bridge.ok("list_load_formats")
    check("load formats listed", layers["count"] >= 80, str(layers["count"]))
    check("png loader present", any(f["format"] == "png" for f in layers["formats"]), "")

    own = bridge.ok("image_new", width=40, height=30, fill_type="WHITE")
    image_id = own["image_id"]
    try:
        bridge.ok("layer_new", image_id=image_id, name="second", width=40, height=30)
        xcf = os.path.join(workdir, "test.xcf")
        saved = bridge.ok("save_xcf", image_id=image_id, path=xcf)
        check("xcf saved with both layers", saved["exists"] and saved["layers"] == 2, str(saved))
        info = bridge.ok("image_file_get", image_id=image_id)
        check("xcf becomes the native file", info["file_path"] == xcf and info["file_exists"] is True, str(info))

        png = os.path.join(workdir, "layer.png")
        # save_image goes through Gimp.file_save, which records file + exported paths.
        bridge.ok("file_save", image_id=image_id, path=png)
        export_info = bridge.ok("image_file_get", image_id=image_id)
        check("saved file is recorded",
              export_info["exported_path"] == png and export_info["exported_exists"] is True, str(export_info))

        target = bridge.ok("image_new", width=20, height=20, fill_type="WHITE")
        target_id = target["image_id"]
        loaded = bridge.ok("load_layer", image_id=target_id, path=png)
        check("load_layer adds a layer", loaded["width"] == 40 and loaded["height"] == 30, str(loaded))
        check("load_layer needs a file", "does not exist" in bridge.err(
            "load_layer", image_id=target_id, path=os.path.join(workdir, "nope.png")))

        many = bridge.ok("load_layers", image_id=target_id, path=xcf)
        check("load_layers imports the XCF layers", many["count"] == 2,
              str([layer["name"] for layer in many["layers"]]))
        bridge.ok("close_image", image_id=target_id)

        metadata = bridge.ok("image_metadata_get", image_id=image_id)
        check("metadata reports mime type", metadata["mime_type"] == "image/jpeg", str(metadata["mime_type"]))
        check("metadata reports exif tags", len(metadata["exif_tags"]) >= 4, str(metadata["exif_tags"][:3]))
        check("metadata colorspace", metadata["colorspace"] == "SRGB", str(metadata["colorspace"]))

        commented = bridge.ok("image_comment_set", image_id=image_id, comment="hello world")
        check("comment applied", commented["comment"] == "hello world", str(commented))
        check("comment read back", bridge.ok("image_metadata_get", image_id=image_id)["comment"] == "hello world")
        check("empty comment refused", "cannot clear an image comment" in bridge.err(
            "image_comment_set", image_id=image_id, comment=""))
    finally:
        bridge.ok("close_image", image_id=image_id)


def test_filters(bridge, workdir):
    section("GEGL filter chain")
    operations = bridge.ok("list_filter_operations", filter="blur")
    check("filter operations listed", operations["count"] > 0, str(operations["count"]))
    check("gaussian blur available",
          any("gaussian-blur" in name for name in operations["operations"]), str(operations["operations"][:3]))

    options = bridge.ok("filter_options", filter_name="gegl:gaussian-blur")
    names = {option["name"]: option for option in options["options"]}
    check("filter options introspected", "std-dev-x" in names and names["std-dev-x"]["type"] == "gdouble",
          f"{options['count']} options")
    check("unknown filter refused", "Unknown filter operation" in bridge.err(
        "filter_options", filter_name="gegl:not-a-filter"))

    own = bridge.ok("image_new", width=40, height=40, fill_type="WHITE")
    image_id, layer_id = own["image_id"], own["layer_id"]
    try:
        bridge.ok("select_rectangle", image_id=image_id, x=10, y=10, width=20, height=20)
        bridge.ok("fill", layer_id=layer_id, color="#000000")
        bridge.ok("select_none", image_id=image_id)

        def pixel():
            return bridge.ok("pdb_call", procedure="gimp-drawable-get-pixel",
                             args={"drawable": layer_id, "x-coord": 8, "y-coord": 20})[0]

        def projected():
            """Sample the visible projection: get_pixel reads the unfiltered drawable."""
            if Image is None:
                return None
            path = os.path.join(workdir, "filter-probe.png")
            bridge.ok("export_image", image_id=image_id, path=path)
            with Image.open(path) as shot:
                return shot.convert("RGB").getpixel((8, 20))[0] / 255.0

        check("edge is white in the drawable", pixel() > 0.9, str(round(pixel(), 3)))

        added = bridge.ok("filter_add", layer_id=layer_id, filter_name="gegl:gaussian-blur",
                          properties={"std-dev-x": 6.0, "std-dev-y": 6.0})
        check("filter attached", added["operation"] == "gegl:gaussian-blur" and added["visible"] is True, str(added))
        check("filter properties applied", added["properties"] == {"std-dev-x": 6.0, "std-dev-y": 6.0}, str(added))
        blurred = projected()
        if blurred is None:
            skip("blur reaches outside the edge", "Pillow is not installed")
        else:
            check("blur reaches outside the edge", 0.05 < blurred < 0.95, str(round(blurred, 3)))
        check("get_pixel still reads the unfiltered drawable", pixel() > 0.9, str(round(pixel(), 3)))

        listed = bridge.ok("list_filters", layer_id=layer_id)
        check("filter listed", len(listed) == 1 and listed[0]["filter_id"] == added["filter_id"],
              str([f["name"] for f in listed]))

        bridge.ok("filter_set_visible", layer_id=layer_id, filter_id=added["filter_id"], visible=False)
        bypassed = projected()
        if bypassed is not None:
            check("bypassing the filter restores the edge", bypassed > 0.9, str(round(bypassed, 3)))
        bridge.ok("filter_set_visible", layer_id=layer_id, filter_id=added["filter_id"], visible=True)

        stronger = bridge.ok("filter_set_properties", layer_id=layer_id, filter_id=added["filter_id"],
                             properties={"std-dev-x": 12.0})
        check("properties updated", stronger["properties"] == {"std-dev-x": 12.0}, str(stronger["properties"]))
        check("unknown filter property refused", "Unknown property" in bridge.err(
            "filter_set_properties", layer_id=layer_id, filter_id=added["filter_id"], properties={"nope": 1}))
        check("bad filter property value refused", "Unknown gegl:gaussian-blur property" in bridge.err(
            "filter_add", layer_id=layer_id, filter_name="gegl:gaussian-blur", properties={"bogus": 1}))

        merged = bridge.ok("filter_merge", layer_id=layer_id)
        check("filters merged away", merged["merged"] is True and merged["remaining"] == 0, str(merged))
        check("merge bakes the blur", 0.05 < pixel() < 0.95, str(round(pixel(), 3)))

        second = bridge.ok("filter_add", layer_id=layer_id, filter_name="gegl:gaussian-blur")
        removed = bridge.ok("filter_remove", layer_id=layer_id, filter_id=second["filter_id"])
        check("filter removed", removed["removed"] is True and removed["remaining"] == 0, str(removed))
        check("unknown filter id refused", "not found" in bridge.err(
            "filter_remove", layer_id=layer_id, filter_id=999999))
    finally:
        bridge.ok("close_image", image_id=image_id)


def test_palettes(bridge):
    section("palette entries")
    name = "gimp-mcp-smoke-palette"
    cleanup = (
        f"p = Gimp.Palette.get_by_name({name!r})\n"
        "if p:\n"
        "    p.delete()\n"
        "result = 'cleaned'"
    )
    bridge.ok("run_python", code=cleanup)
    try:
        created = bridge.ok("pdb_call", procedure="gimp-palette-new", args={"name": name})
        check("palette created", created and created.get("name") == name, str(created))
        empty = bridge.ok("palette_get", palette=name)
        check("new palette is empty", empty["color_count"] == 0, str(empty["color_count"]))

        first = bridge.ok("palette_entry_add", palette=name, color="#112233", name="first")
        check("entry added", first["index"] == 0 and first["name"] == "first", str(first))
        check("entry colour stored", first["color"][0] < first["color"][1] < first["color"][2],
              str([round(v, 4) for v in first["color"]]))
        second = bridge.ok("palette_entry_add", palette=name, color="#AABBCC", name="second")
        check("second entry added", second["index"] == 1, str(second))

        listed = bridge.ok("palette_get", palette=name)
        check("palette lists entries", listed["color_count"] == 2 and len(listed["entries"]) == 2,
              str(listed["color_count"]))
        filtered = bridge.ok("palette_get", palette=name, filter="sec")
        check("palette filter matches names", filtered["count"] == 1 and filtered["entries"][0]["name"] == "second",
              str(filtered["entries"]))
        check("palette filter can be empty", bridge.ok("palette_get", palette=name, filter="zzz")["count"] == 0)

        updated = bridge.ok("palette_entry_set", palette=name, index=0, color="#FF0000", name="renamed")
        check("entry updated", updated["name"] == "renamed" and updated["color"][0] > 0.99,
              str([round(v, 3) for v in updated["color"]]))
        check("empty entry update refused", "Provide 'color'" in bridge.err(
            "palette_entry_set", palette=name, index=0))

        removed = bridge.ok("palette_entry_delete", palette=name, index=1)
        check("entry deleted", removed["deleted"] is True and removed["remaining"] == 1, str(removed))
        check("entry index validated", "between 0 and 0" in bridge.err(
            "palette_entry_delete", palette=name, index=5))
        check("unknown palette refused", "Palette not found" in bridge.err(
            "palette_get", palette="No Such Palette"))
        check("unknown entry refused", "Missing or invalid 'index'" in bridge.err(
            "palette_entry_set", palette=name, color="#FFFFFF"))

        columns = bridge.ok("palette_columns", palette=name, columns=4)
        check("palette columns set", columns["columns"] == 4, str(columns))
        check("palette columns read back", bridge.ok("palette_get", palette=name)["columns"] == 4)
        check("built-in palette columns refused", "read-only" in bridge.err(
            "palette_columns", palette="Default", columns=4))

        before = bridge.ok("context_get")["palette"]
        export_dir = tempfile.mkdtemp()
        css_path = os.path.join(export_dir, "palette.css")
        exported = bridge.ok("palette_export", palette=name, format="css", path=css_path)
        check("palette css exported", os.path.isfile(css_path) and exported["bytes"] > 0, str(exported))
        with open(css_path, encoding="utf-8") as fh:
            css = fh.read()
        check("css carries entry name and colour", "renamed" in css and "rgb(255, 0, 0)" in css,
              css[:80].replace("\n", " "))
        py_path = os.path.join(export_dir, "palette.py")
        bridge.ok("palette_export", palette=name, format="python", path=py_path)
        check("python palette exported", os.path.isfile(py_path)
              and "colors=" in open(py_path, encoding="utf-8").read())
        check("context palette restored", bridge.ok("context_get")["palette"] == before,
              f"{before} -> {bridge.ok('context_get')['palette']}")
        check("unknown palette format refused", "Unknown palette format" in bridge.err(
            "palette_export", palette=name, format="ini", path=os.path.join(export_dir, "x.ini")))
        check("missing export directory refused", "Directory does not exist" in bridge.err(
            "palette_export", palette=name, format="css",
            path=os.path.join(export_dir, "nope", "x.css")))
    finally:
        bridge.ok("run_python", code=cleanup)
    check("test palette cleaned up", "Palette not found" in bridge.err("palette_get", palette=name))


def test_export(bridge, image_id, workdir):
    section("export formats")
    formats = bridge.ok("list_export_formats")
    check("export format discovery", formats["count"] >= 50, str(formats["count"]))
    options = bridge.ok("get_export_options", format="png")
    names = {option["name"]: option for option in options["options"]}
    check("png options introspected", "compression" in names and names["compression"]["type"] == "gint")
    check("jpeg alias resolves", bridge.ok("get_export_options", format="jpg")["procedure"] == "file-jpeg-export")

    small = os.path.join(workdir, "c0.png")
    large = os.path.join(workdir, "c9.png")
    bridge.ok("export_image", image_id=image_id, path=small, options={"compression": 0})
    bridge.ok("export_image", image_id=image_id, path=large, options={"compression": 9})
    check("png compression changes output size", os.path.getsize(small) > os.path.getsize(large),
          f"{os.path.getsize(small)} > {os.path.getsize(large)}")
    jpg = os.path.join(workdir, "q.jpg")
    bridge.ok("export_image", image_id=image_id, path=jpg, options={"quality": 0.8})
    check("format inferred from extension", os.path.exists(jpg) and os.path.getsize(jpg) > 0)
    check("unknown option is refused",
          "Unknown png option" in bridge.err("export_image", image_id=image_id, path=small, options={"nope": 1}))
    check("structural option is refused",
          "set by the tool itself" in bridge.err("export_image", image_id=image_id, path=small, options={"image": 1}))
    check("unknown format is refused",
          "No export procedure" in bridge.err("export_image", image_id=image_id, path=os.path.join(workdir, "x.dat"),
                                              format="nope"))


def test_escape_hatches(bridge, image_id):
    section("pdb and method escape hatches")
    live_layer = bridge.ok("layer_list", image_id=image_id)[0]["id"]
    info = bridge.ok("pdb_info", procedure="gimp-image-select-polygon")
    check("pdb_info returns arguments", any(arg["name"] == "segs" for arg in info["arguments"]))

    message = bridge.err("pdb_call", procedure="gimp-image-select-polygon",
                         args={"image": image_id, "operation": 2, "segs": [1, 1, 5, 1, 3, 5]})
    check("array arguments are guided to call_method", "call_method" in message, message[:100])

    result = bridge.ok("call_method", target="image", id=image_id, method="select_polygon",
                       args=[2, [10.0, 10.0, 60.0, 10.0, 35.0, 50.0]])
    check("call_method reaches select_polygon", result in (True, None), str(result))
    bounds = bridge.ok("pdb_call", procedure="gimp-selection-bounds", args={"image": image_id})
    check("call_method selection applied", bounds[0] is True and bounds[1:5] == [10, 10, 60, 50], str(bounds))
    bridge.ok("select_none", image_id=image_id)

    bridge.ok("call_method", target="image", id=image_id, method="set_selected_layers", args=[[f"layer:{live_layer}"]])
    selected = bridge.ok("pdb_call", procedure="gimp-image-get-selected-layers", args={"image": image_id})
    check("object-array return decoded", isinstance(selected, list) and selected and selected[0]["id"] == live_layer,
          str(selected))

    check("color reference parsed",
          bridge.ok("call_method", target="context", method="context_set_foreground",
                    args=["color:#FF8800"]) is True)
    check("unknown method refused", "has no method" in bridge.err(
        "call_method", target="image", id=image_id, method="definitely_not_a_method"))

    path = bridge.ok("path_create", image_id=image_id, name="escape-path")
    bridge.ok("path_add_stroke", image_id=image_id, path_id=path["id"],
              points=[[5, 5], [35, 5]], closed=False)
    info = bridge.ok("path_info", image_id=image_id, path_id=path["id"])
    stroke_id = info["strokes"][0]
    boxed = bridge.ok("pdb_call", procedure="gimp-path-stroke-get-points",
                      args={"path": path["id"], "stroke-id": stroke_id})
    check("primitive PDB arrays are flagged, not dropped",
          isinstance(boxed[1], dict) and boxed[1].get("undecodable") is True
          and "call_method" in boxed[1].get("hint", ""), str(boxed[1]))
    palette_before = bridge.ok("context_get")["palette"]
    set_brush = bridge.ok("pdb_call", procedure="gimp-context-set-brush",
                          args={"brush": "2. Hardness 050"})
    check("pdb_call resolves a brush by name",
          bridge.ok("context_get")["brush"] == "2. Hardness 050", str(set_brush))
    set_palette = bridge.ok("pdb_call", procedure="gimp-context-set-palette",
                            args={"palette": "Bears"})
    check("pdb_call resolves a palette by name",
          bridge.ok("context_get")["palette"] == "Bears", str(set_palette))
    bridge.ok("set_resource", type="palette", name=palette_before)
    check("unknown resource name is a clean error", "Unknown GimpBrush" in bridge.err(
        "pdb_call", procedure="gimp-context-set-brush", args={"brush": "no-such-brush"}))

    via_method = bridge.ok("call_method", target="path", id=path["id"],
                           method="stroke_get_points", args=[stroke_id])
    check("GI method decodes the stroke points",
          isinstance(via_method, list) and any(
              isinstance(part, list) and 5.0 in part for part in via_method),
          str(via_method)[:120])


def test_groups_and_locks(bridge):
    section("layer groups and locks")
    own = bridge.ok("image_new", width=60, height=40, fill_type="WHITE")
    image_id, bottom = own["image_id"], own["layer_id"]
    try:
        group = bridge.ok("group_create", image_id=image_id, name="Group")
        check("group created", group["is_group"] is True and group["children"] == [], str(group))
        check("group sits at top level", group["parent_id"] is None, str(group["parent_id"]))

        child = bridge.ok("layer_new", image_id=image_id, name="child", width=30, height=30)
        moved = bridge.ok("group_insert_layer", image_id=image_id, group_id=group["id"],
                          layer_id=child["layer_id"])
        check("layer moved into group", moved["inserted"] is True and len(moved["children"]) == 1,
              str(moved["children"]))
        check("child reports its group parent", moved["children"][0]["id"] == child["layer_id"]
              and moved["children"][0]["parent_id"] == group["id"], str(moved["children"][0]))
        message = bridge.err("group_insert_layer", image_id=image_id, group_id=group["id"],
                             layer_id=child["layer_id"], position=5)
        check("child position validated", "between 0 and 1" in message, message[:80])

        collapsed = bridge.ok("group_set_expanded", group_id=group["id"], expanded=False)
        check("group collapsed", collapsed["expanded"] is False, str(collapsed))
        check("group expanded again",
              bridge.ok("group_set_expanded", group_id=group["id"], expanded=True)["expanded"] is True)

        locked = bridge.ok("layer_set_locks", layer_id=child["layer_id"],
                           lock_alpha=True, lock_content=True)
        check("locks applied", locked["locks"].get("lock_alpha") is True
              and locked["locks"].get("lock_content") is True, str(locked["locks"]))
        check("empty lock request refused", "Provide lock_alpha" in bridge.err(
            "layer_set_locks", layer_id=child["layer_id"]))
        check("non-group cannot take a child", "not a group layer" in bridge.err(
            "group_insert_layer", image_id=image_id, group_id=bottom, layer_id=child["layer_id"]))

        merged = bridge.ok("group_merge", group_id=group["id"])
        check("group merged", merged["merged_children"] == 1 and merged["id"] != group["id"], str(merged))
        layers = bridge.ok("layer_list", image_id=image_id)
        check("merged group left the stack", all(layer["id"] != group["id"] for layer in layers),
              str([layer["id"] for layer in layers]))
        check("merge kept the other layers", merged["layers"] == 2, str(merged["layers"]))
    finally:
        bridge.ok("close_image", image_id=image_id)


def test_clipboard_and_buffers(bridge):
    section("clipboard and buffers")
    own = bridge.ok("image_new", width=40, height=30, fill_type="WHITE")
    image_id, layer_id = own["image_id"], own["layer_id"]
    buffer_name = "gimp-mcp-smoke-buffer"
    clear = [n for n in bridge.ok("buffer_list")["buffers"] if n.startswith(buffer_name)]
    for stale in clear:
        bridge.ok("buffer_delete", buffer_name=stale)
    pasted_image = None
    try:
        check("copy visible", bridge.ok("copy", image_id=image_id, copy_visible=True)["copied"] is True)
        check("copy needs a layer", "Missing 'layer_id'" in bridge.err(
            "copy", image_id=image_id))
        layer_copy = bridge.ok("copy", image_id=image_id, layer_id=layer_id)
        check("layer copy", layer_copy["copied"] is True, str(layer_copy))

        before = len(bridge.ok("layer_list", image_id=image_id))
        pasted = bridge.ok("paste", layer_id=layer_id)
        check("paste anchors a layer", pasted["anchored"] is True and len(pasted["pasted"]) == 1,
              str(pasted))
        after = bridge.ok("layer_list", image_id=image_id)
        check("paste added a layer", len(after) == before + 1, f"{before} -> {len(after)}")
        check("pasted layer floated then anchored", pasted["pasted"][0]["id"] in
              [layer["id"] for layer in after], str([layer["id"] for layer in after]))

        copied = bridge.ok("buffer_copy", layer_id=layer_id, buffer_name=buffer_name)
        check("named buffer created", copied["buffer"].startswith(buffer_name), str(copied))
        buffers = bridge.ok("buffer_list", filter="smoke-buffer")["buffers"]
        check("buffer listed", copied["buffer"] in buffers, str(buffers))

        from_buffer = bridge.ok("buffer_paste", layer_id=layer_id, buffer_name=copied["buffer"])
        check("buffer paste anchored", from_buffer["anchored"] is True
              and from_buffer["layer"]["id"] is not None, str(from_buffer))
        check("unknown buffer refused", "Unknown buffer" in bridge.err(
            "buffer_paste", layer_id=layer_id, buffer_name="no-such-buffer"))

        renamed = bridge.ok("buffer_rename", buffer_name=copied["buffer"],
                            new_name=buffer_name + "-renamed")
        check("buffer renamed", renamed["renamed_to"] == buffer_name + "-renamed", str(renamed))
        check("rename validated", "Unknown buffer" in bridge.err(
            "buffer_rename", buffer_name="no-such-buffer", new_name="x"))

        deleted = bridge.ok("buffer_delete", buffer_name=renamed["renamed_to"])
        check("buffer deleted", deleted["deleted"] is True, str(deleted))
        check("deleted buffer is gone", renamed["renamed_to"] not in bridge.ok("buffer_list")["buffers"])
        check("delete validated", "Unknown buffer" in bridge.err(
            "buffer_delete", buffer_name="no-such-buffer"))

        bridge.ok("select_rectangle", image_id=image_id, x=5, y=5, width=10, height=10)
        check("cut selection", bridge.ok("cut", layer_id=layer_id)["cut"] is True)

        new_image = bridge.ok("paste_as_new_image")
        pasted_image = new_image["image_id"]
        check("paste as new image", pasted_image and new_image["width"] > 0, str(new_image))
    finally:
        if pasted_image is not None:
            bridge.ok("close_image", image_id=pasted_image)
        for stale in [n for n in bridge.ok("buffer_list")["buffers"] if n.startswith(buffer_name)]:
            bridge.ok("buffer_delete", buffer_name=stale)
        bridge.ok("close_image", image_id=image_id)


def test_parasites(bridge):
    section("parasites")
    own = bridge.ok("image_new", width=30, height=20, fill_type="WHITE")
    image_id, layer_id = own["image_id"], own["layer_id"]
    try:
        text_parasite = bridge.ok("parasite_set", image_id=image_id, name="gimp-mcp-text",
                                  data="hello-data")
        check("text parasite attached", text_parasite["attached"] is True
              and text_parasite["size"] == 10, str(text_parasite))
        read = bridge.ok("parasite_get", image_id=image_id, name="gimp-mcp-text")
        check("text parasite round-trips", read["data_text"] == "hello-data"
              and read["persistent"] is True and read["undoable"] is False, str(read))
        check("image parasite listed", "gimp-mcp-text" in bridge.ok(
            "parasite_list", image_id=image_id)["parasites"])

        binary = bridge.ok("parasite_set", image_id=image_id, name="gimp-mcp-bin",
                           data_base64=base64.b64encode(bytes(range(256))).decode(),
                           persistent=False, undoable=True)
        check("binary parasite attached", binary["attached"] is True and binary["size"] == 256,
              str(binary["size"]))
        bin_read = bridge.ok("parasite_get", image_id=image_id, name="gimp-mcp-bin")
        check("binary data exact", bin_read["data"] == list(range(256)), str(bin_read["size"]))
        check("binary base64 exact",
              bin_read["data_base64"] == base64.b64encode(bytes(range(256))).decode())
        check("flags reported", bin_read["persistent"] is False and bin_read["undoable"] is True,
              str((bin_read["persistent"], bin_read["undoable"])))
        check("binary is not text", bin_read["data_text"] is None, str(bin_read["data_text"]))

        bridge.ok("parasite_set", layer_id=layer_id, name="gimp-mcp-item", data="layer-data")
        item_read = bridge.ok("parasite_get", layer_id=layer_id, name="gimp-mcp-item")
        check("item parasite round-trips", item_read["data_text"] == "layer-data", str(item_read))
        check("item parasites are separate", "gimp-mcp-text" not in bridge.ok(
            "parasite_list", layer_id=layer_id)["parasites"])

        check("missing parasite refused", "not found" in bridge.err(
            "parasite_get", image_id=image_id, name="nope"))
        check("both targets refused", "not both" in bridge.err(
            "parasite_set", image_id=image_id, layer_id=layer_id, name="x", data="x"))
        check("no target refused", "Provide image_id or layer_id" in bridge.err(
            "parasite_list"))
        check("bad base64 refused", "Invalid data_base64" in bridge.err(
            "parasite_set", image_id=image_id, name="x", data_base64="!!!"))
        check("signed bytes accepted", bridge.ok(
            "parasite_set", image_id=image_id, name="gimp-mcp-signed", data=[-1, 0, 127])["size"] == 3)

        deleted = bridge.ok("parasite_delete", image_id=image_id, name="gimp-mcp-text")
        check("parasite detached", deleted["detached"] is True, str(deleted))
        check("detached parasite gone", "gimp-mcp-text" not in bridge.ok(
            "parasite_list", image_id=image_id)["parasites"])
        check("delete validates presence", "not found" in bridge.err(
            "parasite_delete", image_id=image_id, name="gimp-mcp-text"))
    finally:
        for name in ("gimp-mcp-bin", "gimp-mcp-signed"):
            try:
                bridge.ok("parasite_delete", image_id=image_id, name=name)
            except Exception:
                pass
        bridge.ok("close_image", image_id=image_id)


def test_color_profiles(bridge, workdir):
    section("colour profiles and soft proofing")
    own = bridge.ok("image_new", width=20, height=20, fill_type="WHITE")
    image_id = own["image_id"]
    icc_path = os.path.join(workdir, "smoke-srgb.icc")
    try:
        profile = bridge.ok("color_profile_get", image_id=image_id)
        check("image starts without embedded profile", profile["embedded"] is None, str(profile["embedded"]))
        check("effective profile is sRGB", "sRGB" in profile["effective"]["label"], str(profile["effective"]))

        exported = bridge.ok("color_profile_export", image_id=image_id, path=icc_path)
        check("profile exported", exported["size"] > 0 and os.path.exists(icc_path), str(exported))
        header = open(icc_path, "rb").read(40)
        check("exported profile is ICC", header[36:40] == b"acsp" and
              int.from_bytes(header[:4], "big") == exported["size"], str(header[36:40]))

        converted = bridge.ok("color_profile_convert", image_id=image_id, builtin="adobe",
                              intent="RELATIVE_COLORIMETRIC", bpc=True)
        check("converted to Adobe RGB", "Adobe" in converted["effective"]["label"],
              str(converted["effective"]["label"]))
        adobe_path = os.path.join(workdir, "smoke-adobe.icc")
        bridge.ok("color_profile_export", image_id=image_id, path=adobe_path)

        assigned = bridge.ok("color_profile_set", image_id=image_id, path=adobe_path)
        check("profile assigned from file", assigned["embedded"] is not None
              and "Adobe" in assigned["embedded"]["label"], str(assigned["embedded"]))
        check("assign validates the file", "File not found" in bridge.err(
            "color_profile_set", image_id=image_id, path="/nonexistent/smoke.icc"))
        check("assign needs a source", "Provide 'path', 'builtin', or 'clear'" in bridge.err(
            "color_profile_set", image_id=image_id))

        cleared = bridge.ok("color_profile_set", image_id=image_id, clear=True)
        check("profile cleared", cleared["embedded"] is None, str(cleared["embedded"]))
        builtin = bridge.ok("color_profile_set", image_id=image_id, builtin="srgb")
        check("built-in sRGB is not stored as embedded", builtin["embedded"] is None,
              str(builtin["embedded"]))
        check("unknown intent refused", "Unknown intent" in bridge.err(
            "color_profile_convert", image_id=image_id, builtin="adobe", intent="BOGUS"))
        check("unknown builtin refused", "Unknown builtin" in bridge.err(
            "color_profile_convert", image_id=image_id, builtin="bogus"))

        simulation = bridge.ok("simulation_get", image_id=image_id)
        check("no simulation by default", simulation["profile"] is None, str(simulation["profile"]))
        enabled = bridge.ok("simulation_set", image_id=image_id, builtin="srgb",
                            intent="PERCEPTUAL", bpc=True)
        check("simulation profile set", enabled["profile"] is not None
              and "sRGB" in enabled["profile"]["label"], str(enabled["profile"]))
        check("simulation intent set", enabled["intent"] == "PERCEPTUAL", str(enabled["intent"]))
        check("simulation bpc set", enabled["bpc"] is True, str(enabled["bpc"]))
        check("simulation cleared",
              bridge.ok("simulation_set", image_id=image_id, clear=True)["profile"] is None)
        check("simulation validates file", "File not found" in bridge.err(
            "simulation_set", image_id=image_id, path="/nonexistent/smoke.icc"))

        bridge.ok("color_profile_set", image_id=image_id, path=adobe_path)
        profiled_png = os.path.join(workdir, "profiled.png")
        bridge.ok("export_image", image_id=image_id, path=profiled_png,
                  options={"include-color-profile": True})
        loaded = bridge.ok("file_load", path=profiled_png)
        loaded_profile = bridge.ok("color_profile_get", image_id=loaded["image_id"])
        check("colour-managed export embeds the profile",
              loaded_profile["embedded"] is not None
              and "Adobe" in loaded_profile["embedded"]["label"],
              str(loaded_profile["embedded"]))
        bridge.ok("close_image", image_id=loaded["image_id"])
        gamut = bridge.ok("color_out_of_gamut", image_id=image_id, x=5.0, y=5.0)
        check("sRGB colour is inside the sRGB gamut", gamut["out_of_gamut"] is False
              and gamut["source"] == "pixel", str(gamut))
        check("self-gamut probe runs", isinstance(gamut["out_of_self_gamut"], bool),
              str(gamut["out_of_self_gamut"]))
        explicit = bridge.ok("color_out_of_gamut", color="#00FF00", profile_path=adobe_path)
        check("explicit colour uses the given profile", explicit["profile"] is not None
              and "Adobe" in explicit["profile"]["label"], str(explicit["profile"]))
        check("gamut profile file validated", "File not found" in bridge.err(
            "color_out_of_gamut", color="#00FF00", profile_path="/nonexistent/x.icc"))
        check("gamut colour validated", "Unrecognised color" in bridge.err(
            "color_out_of_gamut", color="not-a-color"))
    finally:
        for path in (icc_path, os.path.join(workdir, "smoke-adobe.icc"),
                     os.path.join(workdir, "profiled.png")):
            if os.path.exists(path):
                os.unlink(path)
        bridge.ok("close_image", image_id=image_id)


def test_export_selection_and_mime(bridge, workdir):
    section("export selection and format metadata")
    own = bridge.ok("image_new", width=40, height=30, fill_type="WHITE")
    image_id = own["image_id"]
    out = os.path.join(workdir, "selection.png")
    images_before = len(bridge.ok("image_list"))
    try:
        check("empty selection refused", "Selection is empty" in bridge.err(
            "export_selection", image_id=image_id, path=out))
        bridge.ok("select_rectangle", image_id=image_id, x=10, y=5, width=20, height=15)
        exported = bridge.ok("export_selection", image_id=image_id, path=out)
        check("selection exported", exported["exists"] is True and os.path.getsize(out) > 0, str(exported))
        check("selection bounds reported", exported["selection"] == {"x": 10, "y": 5, "width": 20, "height": 15},
              str(exported["selection"]))
        original = bridge.ok("image_get", image_id=image_id)
        check("source image untouched", (original["width"], original["height"]) == (40, 30),
              str((original["width"], original["height"])))

        loaded = bridge.ok("file_load", path=out)
        loaded_id = loaded["image_id"]
        check("exported selection has selection size", (loaded["width"], loaded["height"]) == (20, 15),
              str((loaded["width"], loaded["height"])))
        bridge.ok("close_image", image_id=loaded_id)
        remaining = len(bridge.ok("image_list"))
        check("temporary duplicate cleaned up", remaining == images_before,
              f"before={images_before} after={remaining}")

        png = bridge.ok("format_info", format="png")
        check("png mime and extensions", png["mime_types"] == ["image/png"]
              and png["extensions"] == [".png"], str(png))
        check("png procedures resolved", png["load_procedure"] == "file-png-load"
              and png["export_procedure"] == "file-png-export", str(png))
        jpeg = bridge.ok("format_info", format="jpg")
        check("format alias resolves", jpeg["format"] == "jpeg"
              and jpeg["mime_types"] == ["image/jpeg"], str(jpeg))
        check("unknown format refused", "Unknown format" in bridge.err("format_info", format="nope"))

        listed = bridge.ok("list_export_formats")["formats"]
        png_entry = [entry for entry in listed if entry["format"] == "png"][0]
        check("export list carries mime metadata", png_entry["mime_types"] == ["image/png"], str(png_entry))
        loads = bridge.ok("list_load_formats")["formats"]
        png_load = [entry for entry in loads if entry["format"] == "png"][0]
        check("load list carries extensions", png_load["extensions"] == [".png"], str(png_load))
    finally:
        if os.path.exists(out):
            os.unlink(out)
        bridge.ok("close_image", image_id=image_id)


def test_link_layers_and_floating(bridge, workdir):
    section("link layers and floating selections")
    own = bridge.ok("image_new", width=40, height=30, fill_type="WHITE")
    image_id, layer_id = own["image_id"], own["layer_id"]
    source = os.path.join(workdir, "link-source.png")
    second = os.path.join(workdir, "link-second.png")
    try:
        bridge.ok("export_image", image_id=image_id, path=source)
        bridge.ok("export_image", image_id=image_id, path=second)

        linked = bridge.ok("link_layer_new", image_id=image_id, path=source)
        check("link layer created", linked["is_link_layer"] is True
              and linked["name"] == "link-source.png", str(linked))
        check("link mime type", linked["mime_type"] == "image/png", str(linked["mime_type"]))
        check("link layer inserted",
              bridge.ok("layer_list", image_id=image_id)[0]["id"] == linked["id"])

        info = bridge.ok("link_layer_get", layer_id=linked["id"])
        check("link file reported", info["file"] == source and info["exists"] is True, str(info))
        check("non-link layer refused", "not a link layer" in bridge.err(
            "link_layer_get", layer_id=layer_id))

        updated = bridge.ok("link_layer_set_file", layer_id=linked["id"], path=second)
        check("link file updated", updated["updated"] is True and updated["file"] == second,
              str(updated))
        check("link validates the file", "File does not exist" in bridge.err(
            "link_layer_set_file", layer_id=linked["id"], path="/nonexistent/link.png"))
        check("link creation validates the file", "File does not exist" in bridge.err(
            "link_layer_new", image_id=image_id, path="/nonexistent/link.png"))

        layers_before_paste = len(bridge.ok("layer_list", image_id=image_id))
        bridge.ok("select_all", image_id=image_id)
        bridge.ok("copy", image_id=image_id, layer_id=layer_id)
        pasted = bridge.ok("paste", layer_id=layer_id, anchor=False)
        floating_id = pasted["pasted"][0]["id"]
        check("paste leaves a floating selection", pasted["anchored"] is False, str(pasted))

        floating = bridge.ok("floating_sel_get", image_id=image_id)
        check("floating selection reported", floating["floating"] is not None
              and floating["floating"]["id"] == floating_id, str(floating["floating"]))
        check("floating selection is attached", floating["attached_to"] == layer_id,
              str(floating["attached_to"]))

        anchored = bridge.ok("floating_sel_anchor", layer_id=floating_id)
        check("floating selection anchored", anchored["anchored"] is True, str(anchored))
        check("no floating selection remains",
              bridge.ok("floating_sel_get", image_id=image_id)["floating"] is None)
        check("anchor merges into the attached layer",
              len(bridge.ok("layer_list", image_id=image_id)) == layers_before_paste,
              str(len(bridge.ok("layer_list", image_id=image_id))))

        pasted = bridge.ok("paste", layer_id=layer_id, anchor=False)
        floating_id = pasted["pasted"][0]["id"]
        removed = bridge.ok("floating_sel_remove", layer_id=floating_id)
        check("floating selection removed", removed["removed"] is True, str(removed))
        check("remove discarded the floating layer",
              len(bridge.ok("layer_list", image_id=image_id)) == layers_before_paste,
              str(len(bridge.ok("layer_list", image_id=image_id))))
        check("plain layer cannot be anchored", "not a floating selection" in bridge.err(
            "floating_sel_anchor", layer_id=layer_id))
        check("plain layer cannot be removed as floating", "not a floating selection" in bridge.err(
            "floating_sel_remove", layer_id=layer_id))
    finally:
        for path in (source, second):
            if os.path.exists(path):
                os.unlink(path)
        bridge.ok("close_image", image_id=image_id)


def test_color_adjustments_and_pixels(bridge):
    section("colour adjustments and pixels")
    own = bridge.ok("image_new", width=20, height=20, fill_type="WHITE")
    image_id, layer_id = own["image_id"], own["layer_id"]
    try:
        bridge.ok("set_pixel", layer_id=layer_id, x=5, y=5, color="#FF0000")
        pixel = bridge.ok("get_pixel", layer_id=layer_id, x=5, y=5)
        rgba = pixel["color"]
        check("pixel write reads back", rgba[0] > 0.99 and rgba[1] < 0.01 and rgba[2] < 0.01,
              str([round(v, 3) for v in rgba]))
        check("pixel bounds validated", "outside the drawable" in bridge.err(
            "get_pixel", layer_id=layer_id, x=500, y=5))
        check("bad pixel colour refused", "Unrecognised color" in bridge.err(
            "set_pixel", layer_id=layer_id, x=1, y=1, color="not-a-color"))

        hist = bridge.ok("histogram", layer_id=layer_id)
        check("histogram statistics", hist["mean"] > 0.9 and hist["pixels"] > 0, str(hist))
        check("histogram channel validated", "Unknown channel" in bridge.err(
            "histogram", layer_id=layer_id, channel="BOGUS"))

        bridge.ok("curves", layer_id=layer_id, values=[0] * 256)
        black = bridge.ok("get_pixel", layer_id=layer_id, x=5, y=5)["color"]
        check("explicit curves applied", max(black[:3]) < 0.001, str([round(v, 3) for v in black]))
        identity = list(range(256))
        check("identity curves accepted", bridge.ok(
            "curves", layer_id=layer_id, values=identity)["applied"] is True)
        check("spline curves accepted", bridge.ok(
            "curves", layer_id=layer_id, points=[0.0, 0.0, 0.5, 0.6, 1.0, 1.0])["applied"] is True)
        check("curves need points or values", "Provide 'points'" in bridge.err(
            "curves", layer_id=layer_id))
        check("curve point pairs validated", "x,y pairs" in bridge.err(
            "curves", layer_id=layer_id, points=[0.0, 0.0, 0.5]))
        check("curve x order validated", "must increase" in bridge.err(
            "curves", layer_id=layer_id, points=[0.6, 0.0, 0.2, 1.0]))

        check("levels applied", bridge.ok(
            "levels", layer_id=layer_id, low_input=0.1, high_input=0.9, gamma=1.5)["applied"] is True)
        check("levels range validated", "low_input must be < high_input" in bridge.err(
            "levels", layer_id=layer_id, low_input=0.9, high_input=0.1))
        check("levels gamma validated", "gamma must be positive" in bridge.err(
            "levels", layer_id=layer_id, gamma=0.0))

        check("hue/saturation applied", bridge.ok(
            "hue_saturation", layer_id=layer_id, hue_offset=45, saturation=20)["applied"] is True)
        check("hue range validated", "Unknown hue range" in bridge.err(
            "hue_saturation", layer_id=layer_id, hue_range="BOGUS"))
        check("hue offset validated", "between -100 and 100" in bridge.err(
            "hue_saturation", layer_id=layer_id, hue_offset=200))

        check("colour balance applied", bridge.ok(
            "color_balance", layer_id=layer_id, transfer_mode="SHADOWS",
            cyan_red=20)["applied"] is True)
        check("transfer mode validated", "Unknown transfer mode" in bridge.err(
            "color_balance", layer_id=layer_id, transfer_mode="BOGUS"))
        check("equalize applied", bridge.ok("equalize", layer_id=layer_id)["applied"] is True)
        check("shadows/highlights applied", bridge.ok(
            "shadows_highlights", layer_id=layer_id, shadows=30, highlights=10,
            radius=40)["applied"] is True)
        check("shadows range validated", "must be between 0 and 100" in bridge.err(
            "shadows_highlights", layer_id=layer_id, shadows=200))
    finally:
        bridge.ok("close_image", image_id=image_id)


def test_paint_fills(bridge):
    section("paint fills")
    own = bridge.ok("image_new", width=40, height=30, fill_type="WHITE")
    image_id, layer_id = own["image_id"], own["layer_id"]
    top = None
    try:
        bridge.ok("set_colors", foreground="#FF0000", background="#0000FF")
        filled = bridge.ok("bucket_fill", layer_id=layer_id, x=5, y=5)
        check("bucket fill applied", filled["applied"] is True and filled["fill_type"] == "FOREGROUND",
              str(filled))
        seed = bridge.ok("get_pixel", layer_id=layer_id, x=5, y=5)["color"]
        check("bucket fill painted foreground", seed[0] > 0.99 and seed[1] < 0.01, str(seed))
        bridge.ok("bucket_fill", layer_id=layer_id, fill_type="WHITE", x=30, y=20)
        far = bridge.ok("get_pixel", layer_id=layer_id, x=30, y=20)["color"]
        check("bucket fill white", min(far[:3]) > 0.99, str(far))
        check("fill type validated", "Unknown fill type" in bridge.err(
            "bucket_fill", layer_id=layer_id, fill_type="BOGUS"))
        check("seed bounds validated", "outside the drawable" in bridge.err(
            "bucket_fill", layer_id=layer_id, x=500, y=5))

        top = bridge.ok("layer_new", image_id=image_id, name="transparent",
                        width=40, height=30)["layer_id"]
        check("transparent seed refused", "Seed pixel is transparent" in bridge.err(
            "bucket_fill", layer_id=top, x=5, y=5))

        gradient = bridge.ok("gradient_fill", layer_id=layer_id)
        check("gradient fill applied", gradient["applied"] is True and gradient["x2"] == 40.0,
              str(gradient))
        start = bridge.ok("get_pixel", layer_id=layer_id, x=1, y=1)["color"]
        end = bridge.ok("get_pixel", layer_id=layer_id, x=38, y=28)["color"]
        check("gradient runs foreground to background", start[0] > start[2] and end[2] > end[0],
              str((start, end)))
        check("gradient type validated", "Unknown gradient type" in bridge.err(
            "gradient_fill", layer_id=layer_id, gradient_type="BOGUS"))
        check("gradient endpoints validated", "Provide all of x1, y1, x2, y2" in bridge.err(
            "gradient_fill", layer_id=layer_id, x1=0, y1=0))
        check("gradient endpoints must differ", "endpoints must differ" in bridge.err(
            "gradient_fill", layer_id=layer_id, x1=5, y1=5, x2=5, y2=5))

        bridge.ok("bucket_fill", layer_id=layer_id, fill_type="WHITE", x=10, y=10)
        bridge.ok("set_colors", foreground="#00FF00")
        bridge.ok("set_brush_options", size=2, hardness=1.0)
        path = bridge.ok("path_create", image_id=image_id, name="smoke-stroke")
        bridge.ok("path_add_stroke", image_id=image_id, path_id=path["id"],
                  points=[[5, 5], [35, 5], [35, 25], [5, 25]], closed=True)
        stroked = bridge.ok("stroke_item", layer_id=layer_id, item_id=path["id"])
        check("stroke item applied", stroked["applied"] is True and stroked["item_id"] == path["id"],
              str(stroked))
        edge = bridge.ok("get_pixel", layer_id=layer_id, x=20, y=5)["color"]
        check("stroke painted the path edge", edge[1] > edge[0] and edge[1] > edge[2], str(edge))
        check("stroke item validates the item", "not found" in bridge.err(
            "stroke_item", layer_id=layer_id, item_id=999999))
    finally:
        bridge.ok("close_image", image_id=image_id)


def test_vector_layers(bridge):
    section("vector layers")
    own = bridge.ok("image_new", width=40, height=30, fill_type="WHITE")
    image_id, layer_id = own["image_id"], own["layer_id"]
    try:
        path = bridge.ok("path_create", image_id=image_id, name="shape")
        bridge.ok("path_add_stroke", image_id=image_id, path_id=path["id"],
                  points=[[5, 5], [35, 5], [35, 25], [5, 25]], closed=True)

        created = bridge.ok("vector_layer_new", image_id=image_id, path_id=path["id"],
                            name="shape-vector")
        check("vector layer created", created["is_vector_layer"] is True
              and created["name"] == "shape-vector", str(created["name"]))
        check("vector defaults", created["fill_enabled"] is True
              and created["stroke_enabled"] is True and created["stroke_width"] == 6.0,
              str((created["fill_enabled"], created["stroke_enabled"], created["stroke_width"])))
        check("vector layer inserted",
              bridge.ok("layer_list", image_id=image_id)[0]["id"] == created["id"])
        check("plain layer is not vector", "not a vector layer" in bridge.err(
            "vector_layer_get", layer_id=layer_id))
        check("vector needs a path", "not found" in bridge.err(
            "vector_layer_new", image_id=image_id, path_id=999999))

        filled = bridge.ok("vector_layer_set_fill", layer_id=created["id"], color="#FF0000")
        check("vector fill colour set", filled["fill_color"][0] > 0.99
              and filled["fill_enabled"] is True, str(filled["fill_color"]))
        pixel = bridge.ok("get_pixel", layer_id=created["id"], x=20, y=15)["color"]
        check("vector renders its fill", pixel[0] > 0.99 and pixel[1] < 0.01, str(pixel))

        stroked = bridge.ok("vector_layer_set_stroke", layer_id=created["id"],
                            color="#0000FF", width=3.0, cap_style="ROUND",
                            join_style="BEVEL", miter_limit=2.0, dash_pattern=[2.0, 1.0])
        check("vector stroke colour", stroked["stroke_color"][2] > 0.99, str(stroked["stroke_color"]))
        check("vector stroke width", stroked["stroke_width"] == 3.0, str(stroked["stroke_width"]))
        check("vector stroke cap/join", stroked["stroke_cap_style"] == "ROUND"
              and stroked["stroke_join_style"] == "BEVEL",
              str((stroked["stroke_cap_style"], stroked["stroke_join_style"])))
        check("vector stroke miter/dash", stroked["stroke_miter_limit"] == 2.0
              and stroked["stroke_dash_pattern"] == [2.0, 1.0], str(stroked["stroke_dash_pattern"]))
        check("vector source path reported", stroked["path_id"] == path["id"], str(stroked["path_id"]))
        moved = bridge.ok("vector_layer_set_stroke", layer_id=created["id"],
                          dash_offset=2.5, width_unit="MM")
        check("vector dash offset set", abs(moved["stroke_dash_offset"] - 2.5) < 1e-6,
              str(moved["stroke_dash_offset"]))
        check("vector width unit set", moved["stroke_width_unit"] == "millimeters",
              str(moved["stroke_width_unit"]))
        check("vector fill pattern readable", "fill_pattern" in moved and "stroke_pattern" in moved,
              str({k: moved[k] for k in ("fill_pattern", "stroke_pattern")}))
        check("vector dash offset validated", "Invalid stroke setting" in bridge.err(
            "vector_layer_set_stroke", layer_id=created["id"], dash_offset="abc"))

        refreshed = bridge.ok("vector_layer_refresh", layer_id=created["id"])
        check("vector refreshed", refreshed["refreshed"] is True, str(refreshed))
        check("vector fill toggle",
              bridge.ok("vector_layer_set_fill", layer_id=created["id"],
                        enabled=False)["fill_enabled"] is False)
        check("empty fill request refused", "Provide 'color'" in bridge.err(
            "vector_layer_set_fill", layer_id=created["id"]))
        check("empty stroke request refused", "Provide color, width" in bridge.err(
            "vector_layer_set_stroke", layer_id=created["id"]))
        check("bad cap style refused", "Unknown cap style" in bridge.err(
            "vector_layer_set_stroke", layer_id=created["id"], cap_style="BOGUS"))
        check("negative width refused", "must not be negative" in bridge.err(
            "vector_layer_set_stroke", layer_id=created["id"], width=-2))
    finally:
        bridge.ok("close_image", image_id=image_id)


def test_paint_tools(bridge):
    section("paint tools")
    own = bridge.ok("image_new", width=40, height=30, fill_type="WHITE")
    image_id, layer_id = own["image_id"], own["layer_id"]
    try:
        bridge.ok("set_colors", foreground="#FF0000")
        bridge.ok("set_brush_options", size=6, hardness=1.0)
        brush = bridge.ok("paint", layer_id=layer_id, tool="paintbrush",
                          strokes=[5, 5, 35, 5])
        check("paintbrush applied", brush["applied"] is True and brush["points"] == 2, str(brush))
        on_stroke = bridge.ok("get_pixel", layer_id=layer_id, x=20, y=5)["color"]
        check("paintbrush stroke visible", on_stroke[0] > 0.9 and on_stroke[1] < 0.1, str(on_stroke))
        off_stroke = bridge.ok("get_pixel", layer_id=layer_id, x=20, y=20)["color"]
        check("paint stays on the stroke", min(off_stroke[:3]) > 0.9, str(off_stroke))

        pencil = bridge.ok("paint", layer_id=layer_id, tool="pencil", strokes=[5, 25, 35, 25])
        check("pencil applied", pencil["applied"] is True, str(pencil))
        pencil_pixel = bridge.ok("get_pixel", layer_id=layer_id, x=20, y=25)["color"]
        check("pencil stroke visible", pencil_pixel[0] > 0.9 and pencil_pixel[1] < 0.1,
              str(pencil_pixel))

        erased = bridge.ok("paint", layer_id=layer_id, tool="eraser", strokes=[5, 25, 35, 25],
                           hardness="HARD")
        check("eraser applied", erased["applied"] is True, str(erased))
        erased_pixel = bridge.ok("get_pixel", layer_id=layer_id, x=20, y=25)["color"]
        check("eraser cleared the stroke", erased_pixel[3] < 0.1, str(erased_pixel))

        for tool in ("airbrush", "smudge", "convolve"):
            result = bridge.ok("paint", layer_id=layer_id, tool=tool, strokes=[10, 15, 30, 15])
            check(f"{tool} applied", result["applied"] is True, str(result))

        clone = bridge.ok("paint", layer_id=layer_id, tool="clone", strokes=[10, 10, 30, 10],
                          src_layer_id=layer_id, src_x=10, src_y=20)
        check("clone applied", clone["applied"] is True, str(clone))
        heal = bridge.ok("paint", layer_id=layer_id, tool="heal", strokes=[10, 20, 30, 20],
                         src_layer_id=layer_id, src_x=10, src_y=10)
        check("heal applied", heal["applied"] is True, str(heal))

        check("unknown tool refused", "Unknown paint tool" in bridge.err(
            "paint", layer_id=layer_id, tool="spray", strokes=[1, 1, 5, 5]))
        check("odd strokes refused", "two x,y points" in bridge.err(
            "paint", layer_id=layer_id, strokes=[1, 2, 3]))
        check("bad method refused", "Unknown paint application mode" in bridge.err(
            "paint", layer_id=layer_id, strokes=[1, 1, 5, 5], method="BOGUS"))
        check("clone needs a source", "src_layer_id" in bridge.err(
            "paint", layer_id=layer_id, tool="clone", strokes=[1, 1, 5, 5]))
    finally:
        bridge.ok("close_image", image_id=image_id)


def test_ui_surface(bridge):
    section("progress, messages, and help")
    own = bridge.ok("image_new", width=20, height=20, fill_type="WHITE")
    image_id = own["image_id"]
    try:
        check("progress init", bridge.ok("progress", action="init", text="smoke")["initialized"] is True)
        check("progress update", bridge.ok("progress", action="update", fraction=0.5)["updated"] is True)
        check("progress pulse", bridge.ok("progress", action="pulse")["pulsed"] is True)
        check("progress text", bridge.ok("progress", action="text", text="half")["text_set"] is True)
        check("progress end", bridge.ok("progress", action="end")["ended"] is True)
        check("progress action validated", "Unknown progress action" in bridge.err(
            "progress", action="bogus"))
        check("progress fraction validated", "between 0.0 and 1.0" in bridge.err(
            "progress", action="update", fraction=2.0))

        check("message delivered", bridge.ok("message", text="gimp-mcp smoke message")["delivered"] is True)
        check("empty message refused", "Missing 'text'" in bridge.err("message", text=""))

        handler = bridge.ok("message_handler")
        check("message handler defaults to console", handler["handler"] == "CONSOLE", str(handler))
        changed = bridge.ok("message_handler", handler="ERROR_CONSOLE")
        check("message handler set", changed["handler"] == "ERROR_CONSOLE", str(changed))
        check("message handler validated", "Unknown message handler" in bridge.err(
            "message_handler", handler="BOGUS"))
        bridge.ok("message_handler", handler="CONSOLE")

        check("present needs a display", "no display" in bridge.err(
            "display_present", image_id=image_id))
        check("present validates the image", "not found" in bridge.err(
            "display_present", image_id=999999))

        topics = bridge.ok("help_topics")
        check("help topics listed", topics["count"] >= 10 and "using-selections" in topics["topics"],
              str(topics["count"]))
    finally:
        bridge.ok("close_image", image_id=image_id)


def test_resource_management(bridge):
    section("palette and resource management")
    base = "gimp-mcp-res-palette"
    def drop(name):
        try:
            bridge.ok("palette_delete", name=name)
        except Exception:
            pass
    for suffix in ("", " #1", " #2", "-r", "-r2"):
        drop(base + suffix)
    created_name = None
    try:
        created = bridge.ok("palette_create", name=base)
        created_name = created["name"]
        check("palette created", created_name.startswith(base) and created["color_count"] == 0,
              str(created))
        check("new palette is empty", bridge.ok("palette_get", palette=created_name)["color_count"] == 0)

        renamed = bridge.ok("palette_rename", name=created_name, new_name=base + "-r")
        check("palette renamed", renamed["name"] == base + "-r", str(renamed))
        created_name = renamed["name"]
        check("renamed palette readable",
              bridge.ok("palette_get", palette=created_name)["color_count"] == 0)
        check("rename validates presence", "not found" in bridge.err(
            "palette_rename", name="gimp-mcp-res-missing", new_name="x"))

        generic = bridge.ok("resource_rename", kind="palette", name=created_name,
                            new_name=base + "-r2")
        check("generic rename works", generic["name"] == base + "-r2", str(generic))
        created_name = generic["name"]

        check("built-in brush cannot be renamed", "read-only" in bridge.err(
            "resource_rename", kind="brush", name="2. Hardness 050", new_name="x"))
        check("built-in brush cannot be deleted", "read-only" in bridge.err(
            "resource_delete", kind="brush", name="2. Hardness 050"))
        check("unknown kind refused", "Unknown resource kind" in bridge.err(
            "resource_delete", kind="bogus", name="x"))
        check("missing resource refused", "not found" in bridge.err(
            "resource_delete", kind="pattern", name="no-such-pattern"))

        deleted = bridge.ok("resource_delete", kind="palette", name=created_name)
        check("resource deleted", deleted["deleted"] is True, str(deleted))
        created_name = None
        check("deleted palette is gone", "not found" in bridge.err(
            "palette_delete", name=base + "-r2"))
    finally:
        if created_name:
            drop(created_name)


def test_layer_helpers(bridge):
    section("layer helpers, thumbnails, alignment")
    own = bridge.ok("image_new", width=40, height=30, fill_type="WHITE")
    image_id, layer_id = own["image_id"], own["layer_id"]
    try:
        merged = bridge.ok("layer_from_visible", image_id=image_id, name="visible-merge")
        check("layer from visible", merged["name"] == "visible-merge"
              and merged["width"] == 40 and merged["height"] == 30, str(merged))
        copied = bridge.ok("layer_from_drawable", layer_id=layer_id, name="drawable-copy")
        check("layer from drawable", copied["name"] == "drawable-copy"
              and copied["width"] == 40 and copied["height"] == 30, str(copied))
        check("new layers inserted",
              [layer["name"] for layer in bridge.ok("layer_list", image_id=image_id)][:2]
              == ["drawable-copy", "visible-merge"],
              str([layer["name"] for layer in bridge.ok("layer_list", image_id=image_id)]))

        thumb = bridge.ok("layer_thumbnail", layer_id=layer_id, width=32, height=24)
        check("layer thumbnail", thumb["width"] == 32 and thumb["height"] == 24
              and thumb["bytes"] > 0, str(thumb["width"]))
        check("thumbnail is PNG", base64.b64decode(thumb["png_base64"])[:8] == b"\x89PNG\r\n\x1a\n")
        check("thumbnail alpha validated", "Unknown alpha mode" in bridge.err(
            "layer_thumbnail", layer_id=layer_id, alpha="BOGUS"))

        bounds = bridge.ok("layer_bounds", layer_id=layer_id)
        check("layer bounds", bounds["offset_x"] == 0 and bounds["offset_y"] == 0
              and bounds["width"] == 40, str(bounds))
        check("content bounds reported", "content_bounds" in bounds, str(bounds.get("content_bounds")))

        aligned = bridge.ok("align_layer", layer_id=copied["id"], horizontal="right",
                            vertical="bottom")
        check("layer aligned right/bottom", aligned["offset_x"] == 0 and aligned["offset_y"] == 0,
              str(aligned))
        small = bridge.ok("layer_new", image_id=image_id, name="small", width=20, height=10)
        aligned = bridge.ok("align_layer", layer_id=small["layer_id"], horizontal="right",
                            vertical="bottom")
        check("alignment uses canvas size", aligned["offset_x"] == 20 and aligned["offset_y"] == 20,
              str(aligned))
        check("alignment validates the axis", "horizontal must be" in bridge.err(
            "align_layer", layer_id=small["layer_id"], horizontal="diagonal"))

        bridge.ok("select_rectangle", image_id=image_id, x=5, y=5, width=10, height=10)
        moved = bridge.ok("selection_translate", image_id=image_id, offx=7, offy=3)
        check("selection value inside", bridge.ok(
            "selection_value", image_id=image_id, x=12, y=12)["selected"] is True)
        check("selection value outside", bridge.ok(
            "selection_value", image_id=image_id, x=1, y=1)["selected"] is False)
        check("selection value bounds checked", "outside the image" in bridge.err(
            "selection_value", image_id=image_id, x=999, y=1))
        check("selection translated", moved["bounds"] == [12, 8, 22, 18], str(moved["bounds"]))
        check("translation validates integers", "offx and offy must be integers" in bridge.err(
            "selection_translate", image_id=image_id, offx="x", offy=0))
    finally:
        bridge.ok("close_image", image_id=image_id)


def test_context_options(bridge):
    section("paint method, dash, transform, dynamics")
    try:
        current = bridge.ok("paint_method")
        check("paint method reported", current["method"].startswith("gimp-"), str(current))
        changed = bridge.ok("paint_method", method="gimp-pencil")
        check("paint method set", changed["method"] == "gimp-pencil", str(changed))
        bridge.ok("paint_method", method="gimp-paintbrush")
        check("bad paint method refused", "Unknown paint method" in bridge.err(
            "paint_method", method="gimp-bogus"))
        stroke = bridge.ok("paint_method", stroke_method="LINE")
        check("stroke method set", stroke["stroke_method"] == "LINE", str(stroke))
        bridge.ok("paint_method", stroke_method="PAINT_METHOD")
        check("stroke method read back", bridge.ok("paint_method")["stroke_method"] == "PAINT_METHOD")
        check("stroke method validated", "Unknown stroke method" in bridge.err(
            "paint_method", stroke_method="BOGUS"))

        dash = bridge.ok("line_dash", pattern=[4.0, 2.0], offset=1.5)
        check("dash pattern set", dash["pattern"] == [4.0, 2.0] and dash["offset"] == 1.5, str(dash))
        check("dash pattern read", bridge.ok("line_dash")["pattern"] == [4.0, 2.0])
        check("negative dash refused", "must not be negative" in bridge.err(
            "line_dash", pattern=[-1.0]))

        transform = bridge.ok("transform_options", direction="BACKWARD", resize="CLIP")
        check("transform options set", transform["direction"] == "BACKWARD"
              and transform["resize"] == "CLIP", str(transform))
        bridge.ok("transform_options", direction="FORWARD", resize="ADJUST")
        check("transform direction validated", "Unknown transform direction" in bridge.err(
            "transform_options", direction="SIDEWAYS"))

        dynamics = bridge.ok("dynamics")
        check("dynamics reported", dynamics["name"] and isinstance(dynamics["enabled"], bool),
              str(dynamics))
        updated = bridge.ok("dynamics", enabled=True, emulate=True, fade_length=25.0,
                            fade_repeat="SAWTOOTH")
        check("dynamics set", updated["emulate"] is True and updated["fade_length"] == 25.0
              and updated["fade_repeat"] == "SAWTOOTH", str(updated))
        bridge.ok("dynamics", emulate=False, fade_length=100.0, fade_repeat="NONE")
        check("dynamics name validated", "Unknown dynamics" in bridge.err(
            "dynamics", name="no-such-dynamics"))
        check("repeat mode validated", "Unknown repeat mode" in bridge.err(
            "dynamics", fade_repeat="BOGUS"))
    finally:
        bridge.ok("paint_method", method="gimp-paintbrush")
        bridge.ok("transform_options", direction="FORWARD", resize="ADJUST")
        bridge.ok("dynamics", emulate=False, fade_length=100.0, fade_repeat="NONE")


def test_item_transforms(bridge):
    section("shear, matrix, 2D, and perspective transforms")
    own = bridge.ok("image_new", width=40, height=30, fill_type="WHITE")
    image_id, layer_id = own["image_id"], own["layer_id"]
    try:
        sheared = bridge.ok("transform_shear", layer_id=layer_id, magnitude=0.2,
                            shear_type="HORIZONTAL")
        check("shear applied", sheared["transformed"] is True
              and sheared["result_item_id"] is not None, str(sheared))
        check("shear type validated", "shear_type must be" in bridge.err(
            "transform_shear", layer_id=layer_id, magnitude=0.2, shear_type="DIAGONAL"))

        identity = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]
        matrix = bridge.ok("transform_matrix", layer_id=layer_id, coeffs=identity)
        check("identity matrix applied", matrix["transformed"] is True, str(matrix))
        check("matrix needs 9 coefficients", "9 numbers" in bridge.err(
            "transform_matrix", layer_id=layer_id, coeffs=[1.0, 0.0]))

        two_d = bridge.ok("transform_2d", layer_id=layer_id, source_x=10.0, source_y=10.0,
                          scale_x=1.0, scale_y=1.0, angle=0.0, dest_x=10.0, dest_y=10.0)
        check("2D transform applied", two_d["transformed"] is True, str(two_d))
        check("2D scale validated", "must not be zero" in bridge.err(
            "transform_2d", layer_id=layer_id, source_x=0, source_y=0, scale_x=0,
            scale_y=1, angle=0, dest_x=0, dest_y=0))

        corners = [0.0, 0.0, 40.0, 0.0, 40.0, 30.0, 0.0, 30.0]
        perspective = bridge.ok("transform_perspective", layer_id=layer_id, corners=corners)
        check("perspective applied", perspective["transformed"] is True, str(perspective))
        check("perspective needs 8 numbers", "8 numbers" in bridge.err(
            "transform_perspective", layer_id=layer_id, corners=[0.0, 0.0]))

        tattoo = bridge.ok("set_tattoo", layer_id=layer_id, tattoo=54321)
        check("tattoo set", tattoo["tattoo"] == 54321, str(tattoo))
        check("tattoo validated", "positive integer" in bridge.err(
            "set_tattoo", layer_id=layer_id, tattoo=0))

        bridge.ok("select_rectangle", image_id=image_id, x=0, y=0, width=5, height=5)
        check("transform refuses an active selection", "Clear the selection first" in bridge.err(
            "transform_shear", layer_id=layer_id, magnitude=0.1))
        bridge.ok("select_none", image_id=image_id)
    finally:
        bridge.ok("close_image", image_id=image_id)


def test_selection_helpers_and_dither(bridge):
    section("selection sharpen/flood and dither matrix")
    own = bridge.ok("image_new", width=40, height=30, fill_type="WHITE")
    image_id = own["image_id"]
    try:
        check("sharpen needs a selection", "Selection is empty" in bridge.err(
            "selection_sharpen", image_id=image_id))
        bridge.ok("select_rectangle", image_id=image_id, x=5, y=5, width=15, height=15)
        check("selection sharpened", bridge.ok(
            "selection_sharpen", image_id=image_id)["sharpened"] is True)
        bridge.ok("select_rectangle", image_id=image_id, x=20, y=5, width=15, height=15,
                  operation="ADD")
        bridge.ok("select_rectangle", image_id=image_id, x=24, y=9, width=6, height=6,
                  operation="SUBTRACT")
        check("selection flooded", bridge.ok(
            "selection_flood", image_id=image_id)["flooded"] is True)

        applied = bridge.ok("set_dither_matrix", width=2, height=2, matrix=[1, 2, 3, 4])
        check("dither matrix set", applied["width"] == 2 and applied["values"] == 4, str(applied))
        check("dither count validated", "needs width*height" in bridge.err(
            "set_dither_matrix", width=2, height=2, matrix=[1, 2, 3]))
        check("dither range validated", "between 1 and 255" in bridge.err(
            "set_dither_matrix", width=1, height=1, matrix=[0]))
        reset = bridge.ok("set_dither_matrix", width=0, height=0)
        check("dither matrix reset", reset["reset"] is True, str(reset))
    finally:
        bridge.ok("close_image", image_id=image_id)


def test_text_advanced_and_channel_attrs(bridge):
    section("text extras and channel attributes")
    own = bridge.ok("image_new", width=40, height=30, fill_type="WHITE")
    image_id, layer_id = own["image_id"], own["layer_id"]
    try:
        text = bridge.ok("text_layer_new", image_id=image_id, text="Hi", size=20)
        text_id = text["layer_id"]
        info = bridge.ok("text_info", layer_id=text_id)
        check("text info reports hint style", info["hint_style"] in ("FULL", "MEDIUM", "SLIGHT", "NONE"),
              str(info["hint_style"]))
        advanced = bridge.ok("text_set_advanced", layer_id=text_id, hint_style="NONE",
                             outline_dash_offset=2.5, outline_direction="OUTER")
        check("text extras set", advanced["hint_style"] == "NONE"
              and advanced["outline_dash_offset"] == 2.5
              and advanced["outline_direction"] == "OUTER", str(advanced.get("changed")))
        check("hint style validated", "Unknown hint style" in bridge.err(
            "text_set_advanced", layer_id=text_id, hint_style="BOGUS"))
        check("empty text request refused", "Provide hint_style" in bridge.err(
            "text_set_advanced", layer_id=text_id))

        channel = bridge.ok("create_channel", image_id=image_id, name="smoke-channel",
                            width=10, height=10)
        info = bridge.ok("channel_info", channel_id=channel["id"])
        check("channel info attributes", info["color_tag"] == "NONE"
              and isinstance(info["tattoo"], int) and info["type"], str(info))
        check("channel thumbnail", info.get("thumbnail", {}).get("png_base64", "")[:4] != "",
              str(info.get("thumbnail", {}).get("width")))
        check("channel info validates id", "not found" in bridge.err(
            "channel_info", channel_id=999999))

        tagged = bridge.ok("set_channel_color_tag", channel_id=channel["id"], tag="BLUE")
        check("channel tag set", tagged["color_tag"] == "BLUE", str(tagged))
        check("channel tag reflected",
              bridge.ok("channel_info", channel_id=channel["id"])["color_tag"] == "BLUE")
        check("channel tag validated", "Unknown color tag" in bridge.err(
            "set_channel_color_tag", channel_id=channel["id"], tag="BOGUS"))

        layer_tag = bridge.ok("set_layer_color_tag", layer_id=layer_id, tag="ORANGE")
        check("layer tag set", layer_tag["color_tag"] == "ORANGE", str(layer_tag))
        listed = [layer for layer in bridge.ok("layer_list", image_id=image_id)
                  if layer["id"] == layer_id][0]
        check("layer tag in layer info", listed["color_tag"] == "ORANGE", str(listed.get("color_tag")))
        check("layer tag validated", "Unknown color tag" in bridge.err(
            "set_layer_color_tag", layer_id=layer_id, tag="BOGUS"))
    finally:
        bridge.ok("close_image", image_id=image_id)


def test_layer_modes_and_pick_color(bridge):
    section("layer modes and colour picking")
    own = bridge.ok("image_new", width=20, height=20, fill_type="WHITE")
    image_id, layer_id = own["image_id"], own["layer_id"]
    try:
        merged = bridge.ok("set_layer_mode", layer_id=layer_id, mode="MULTIPLY",
                           composite_mode="UNION", composite_space="RGB_LINEAR",
                           blend_space="RGB_PERCEPTUAL")
        check("layer modes set", merged["mode"] == "MULTIPLY"
              and merged["composite_mode"] == "UNION"
              and merged["composite_space"] == "RGB_LINEAR"
              and merged["blend_space"] == "RGB_PERCEPTUAL", str(merged.get("changed")))
        listed = [layer for layer in bridge.ok("layer_list", image_id=image_id)
                  if layer["id"] == layer_id][0]
        check("layer modes in layer info", listed["mode"] == "MULTIPLY"
              and listed["blend_space"] == "RGB_PERCEPTUAL", str(listed.get("mode")))
        check("blend mode validated", "Unknown blend mode" in bridge.err(
            "set_layer_mode", layer_id=layer_id, mode="BOGUS"))
        check("empty mode request refused", "Provide mode" in bridge.err(
            "set_layer_mode", layer_id=layer_id))

        info = bridge.ok("image_get", image_id=image_id)
        check("default new layer mode reported", info["default_new_layer_mode"] == "NORMAL",
              str(info.get("default_new_layer_mode")))

        bridge.ok("set_pixel", layer_id=layer_id, x=5, y=5, color="#FF0000")
        picked = bridge.ok("pick_color", image_id=image_id, x=5.0, y=5.0)
        check("pick colour at pixel", picked["color"][0] > 0.99 and picked["color"][1] < 0.01,
              str([round(v, 3) for v in picked["color"]]))
        white = bridge.ok("pick_color", image_id=image_id, x=15.0, y=15.0)
        check("pick colour elsewhere", min(white["color"][:3]) > 0.99,
              str([round(v, 3) for v in white["color"]]))
        check("pick colour bounds validated", "outside the image" in bridge.err(
            "pick_color", image_id=image_id, x=500.0, y=5.0))
        check("pick colour radius validated", "must not be negative" in bridge.err(
            "pick_color", image_id=image_id, x=5.0, y=5.0, average_radius=-1.0))
    finally:
        bridge.ok("close_image", image_id=image_id)


def test_context_save_restore_and_selected_items(bridge):
    section("context save/restore and selected items")
    own = bridge.ok("image_new", width=20, height=20, fill_type="WHITE")
    image_id, _layer_id = own["image_id"], own["layer_id"]
    other = None
    try:
        saved = bridge.ok("context_save")
        check("context snapshot complete", saved["paint_method"] and saved["transform_direction"]
              and "line_dash" in saved, str(list(saved)[:6]))

        bridge.ok("set_colors", foreground="#00FF00", background="#0000FF")
        bridge.ok("set_brush_options", size=13, hardness=0.9)
        bridge.ok("set_interpolation", interpolation="NONE")
        bridge.ok("transform_options", direction="BACKWARD", resize="CLIP")
        bridge.ok("line_dash", pattern=[3.0, 1.0], offset=1.0)

        restored = bridge.ok("context_restore", state=saved)
        check("context restored", restored["errors"] == [] and "foreground" in restored["applied"],
              str(restored["errors"]))
        context = bridge.ok("context_get")
        foreground = saved["foreground"]
        check("colours restored", all(abs(a - b) < 1e-4 for a, b in zip(context["foreground"], foreground)),
              str([round(v, 3) for v in context["foreground"]]))
        check("brush size restored", abs(context["brush_size"] - saved["brush_size"]) < 1e-4,
              str(context["brush_size"]))
        check("interpolation restored", context["interpolation"] == saved["interpolation"],
              str(context["interpolation"]))
        after = bridge.ok("context_save")
        check("transform direction restored",
              after["transform_direction"] == saved["transform_direction"],
              str(after["transform_direction"]))
        check("dash restored", after["line_dash"] == saved["line_dash"], str(after["line_dash"]))
        check("restore requires a state", "'state' must be an object" in bridge.err(
            "context_restore", state=[1, 2]))
        # Some CPUs/Babl versions land a few ULPs outside 0..1 after an sRGB
        # round-trip; fixture from the GitHub ubuntu-26.04 failure.
        noisy = bridge.ok("context_restore", state={
            "foreground": [1.0000001, 0.0, 0.0, 1.0],
            "background": [-0.0000001, 0.0, 1.0, 1.0]})
        check("roundoff colours accepted", noisy["errors"] == [] and "foreground" in noisy["applied"],
              str(noisy["errors"]))
        check("roundoff clamped", all(0.0 <= v <= 1.0 for v in bridge.ok("context_get")["foreground"]),
              str(bridge.ok("context_get")["foreground"]))
        check("far out-of-range colour refused", "must be in 0.0-1.0" in bridge.err(
            "context_restore", state={"foreground": [1.5, 0.0, 0.0, 1.0]}))

        partial = bridge.call("context_restore", state={"brush": "no-such-brush", "antialias": True})
        check("partial restore reports errors", partial["status"] == "error"
              and "brush" in partial["message"] and partial["result"]["applied"] == ["antialias"],
              str(partial.get("message")))

        channel = bridge.ok("create_channel", image_id=image_id, name="sel-channel",
                            width=10, height=10)
        path = bridge.ok("path_create", image_id=image_id, name="sel-path")
        bridge.ok("path_add_stroke", image_id=image_id, path_id=path["id"],
                  points=[[1, 1], [5, 5]], closed=False)
        selected = bridge.ok("selected_items_set", image_id=image_id,
                             channel_ids=[channel["id"]], path_ids=[path["id"]])
        check("selected items set", selected["channels"] == [channel["id"]]
              and selected["paths"] == [path["id"]], str(selected))
        read = bridge.ok("selected_items_get", image_id=image_id)
        check("selected items read", read["channels"] == [channel["id"]]
              and read["paths"] == [path["id"]], str(read))
        check("selected items validate ids", "not found" in bridge.err(
            "selected_items_set", image_id=image_id, channel_ids=[999999]))
        check("selected items need input", "Provide 'channel_ids'" in bridge.err(
            "selected_items_set", image_id=image_id))

        other = bridge.ok("image_new", width=10, height=10, fill_type="WHITE")
        foreign = bridge.ok("create_channel", image_id=other["image_id"], name="foreign",
                            width=5, height=5)
        check("foreign item refused", "does not belong to image" in bridge.err(
            "selected_items_set", image_id=image_id, channel_ids=[foreign["id"]]))
    finally:
        if other is not None:
            bridge.ok("close_image", image_id=other["image_id"])
        bridge.ok("close_image", image_id=image_id)


def test_metadata_io(bridge, workdir):
    section("metadata read, save, and load")
    own = bridge.ok("image_new", width=10, height=10, fill_type="WHITE")
    image_id = own["image_id"]
    second = None
    meta_path = os.path.join(workdir, "meta-sidecar.xml")
    bad_path = os.path.join(workdir, "meta-broken.xml")
    try:
        meta = bridge.ok("metadata_get", image_id=image_id)
        check("metadata tags listed", meta["has_exif"] is True
              and "Exif.Image.ImageWidth" in meta["exif_tags"], str(meta["exif_tags"][:3]))
        check("metadata xml serialized", meta["xml"].startswith("<?xml"), meta["xml"][:30])
        tag = bridge.ok("metadata_get", image_id=image_id, tag="Exif.Image.ImageWidth")
        check("metadata tag value", tag["value"] == "10", str(tag))
        check("unknown tag refused", "not found" in bridge.err(
            "metadata_get", image_id=image_id, tag="Exif.Image.DoesNotExist"))

        saved = bridge.ok("metadata_save", image_id=image_id, path=meta_path)
        check("metadata saved", saved["bytes"] > 0 and os.path.exists(meta_path), str(saved))
        with open(meta_path, encoding="utf-8") as handle:
            check("sidecar is xml", handle.read(5) == "<?xml")

        second = bridge.ok("image_new", width=7, height=9, fill_type="WHITE")
        loaded = bridge.ok("metadata_load", image_id=second["image_id"], path=meta_path)
        check("metadata loaded", loaded["has_exif"] is True
              and len(loaded["exif_tags"]) > 0, str(loaded["exif_tags"][:3]))
        check("load validates the file", "File not found" in bridge.err(
            "metadata_load", image_id=second["image_id"], path="/nonexistent/meta.xml"))

        with open(bad_path, "w", encoding="utf-8") as handle:
            handle.write("not xml at all")
        check("broken metadata refused", "metadata XML document" in bridge.err(
            "metadata_load", image_id=second["image_id"], path=bad_path))
    finally:
        for path in (meta_path, bad_path):
            if os.path.exists(path):
                os.unlink(path)
        if second is not None:
            bridge.ok("close_image", image_id=second["image_id"])
        bridge.ok("close_image", image_id=image_id)


def test_metadata_editing(bridge, workdir):
    section("metadata tag editing and export preservation")
    own = bridge.ok("image_new", width=10, height=10, fill_type="WHITE")
    image_id = own["image_id"]
    loaded_id = None
    jpg = os.path.join(workdir, "meta-artist.jpg")
    try:
        set_tag = bridge.ok("metadata_set_tag", image_id=image_id,
                            tag="Exif.Image.Artist", value="gimp-mcp-test")
        check("metadata tag set", set_tag["value"] == "gimp-mcp-test", str(set_tag))
        read = bridge.ok("metadata_get", image_id=image_id, tag="Exif.Image.Artist")
        check("metadata tag stored", read["value"] == "gimp-mcp-test", str(read))
        check("unknown tag refused", "rejected" in bridge.err(
            "metadata_set_tag", image_id=image_id, tag="Not.A.Tag", value="x"))
        check("kind validated", "kind must be" in bridge.err(
            "metadata_set_tag", image_id=image_id, tag="Exif.Image.Artist", value="x", kind="blob"))

        bridge.ok("export_image", image_id=image_id, path=jpg,
                  options={"include-exif": True, "include-xmp": True})
        loaded = bridge.ok("file_load", path=jpg)
        loaded_id = loaded["image_id"]
        preserved = bridge.ok("metadata_get", image_id=loaded_id, tag="Exif.Image.Artist")
        check("EXIF preserved on export", preserved["value"] == "gimp-mcp-test", str(preserved))

        bridge.ok("metadata_clear_tag", image_id=image_id, tag="Exif.Image.Artist")
        check("metadata tag cleared", "not found" in bridge.err(
            "metadata_get", image_id=image_id, tag="Exif.Image.Artist"))
        check("clear validates presence", "not found" in bridge.err(
            "metadata_clear_tag", image_id=image_id, tag="Exif.Image.Artist"))
        check("missing tag refused", "Provide 'tag'" in bridge.err(
            "metadata_set_tag", image_id=image_id, value="x"))
    finally:
        if os.path.exists(jpg):
            os.unlink(jpg)
        if loaded_id is not None:
            bridge.ok("close_image", image_id=loaded_id)
        bridge.ok("close_image", image_id=image_id)


def test_guide_move_and_mask_access(bridge):
    section("guide move and layer mask access")
    own = bridge.ok("image_new", width=40, height=30, fill_type="WHITE")
    image_id, layer_id = own["image_id"], own["layer_id"]
    try:
        added = bridge.ok("guide_add", image_id=image_id, orientation="HORIZONTAL", position=10)
        moved = bridge.ok("move_guide", image_id=image_id, guide_id=added["guide_id"],
                          position=25)
        check("guide moved", moved["orientation"] == "HORIZONTAL" and moved["position"] == 25
              and moved["guide_id"] != added["guide_id"], str(moved))
        guides = bridge.ok("guide_list", image_id=image_id)
        check("old guide replaced", len(guides) == 1 and guides[0]["guide_id"] == moved["guide_id"],
              str(guides))
        check("unknown guide refused", "not found" in bridge.err(
            "move_guide", image_id=image_id, guide_id=999999, position=5))
        vertical = bridge.ok("guide_add", image_id=image_id, orientation="VERTICAL", position=8)
        moved_v = bridge.ok("move_guide", image_id=image_id, guide_id=vertical["guide_id"],
                            position=12)
        check("vertical guide moved", moved_v["orientation"] == "VERTICAL"
              and moved_v["position"] == 12, str(moved_v))

        mask_layer = bridge.ok("layer_add_mask", layer_id=layer_id, mask_type="WHITE")
        check("mask added", mask_layer["mask_id"] > 0 and mask_layer["mask_type"] == "WHITE",
              str(mask_layer))
        mask = bridge.ok("get_layer_mask", layer_id=layer_id)
        check("mask info", mask["layer_id"] == layer_id and mask["mask_id"] > 0
              and mask["width"] == 40, str(mask))
        check("mask thumbnail", mask.get("thumbnail", {}).get("png_base64", "")[:4] == "iVBO",
              str(mask.get("thumbnail", {}).get("width")))
        plain = bridge.ok("layer_new", image_id=image_id, name="no-mask", width=10, height=10)
        check("no mask refused", "has no mask" in bridge.err(
            "get_layer_mask", layer_id=plain["layer_id"]))
    finally:
        bridge.ok("close_image", image_id=image_id)


def test_resource_refresh(bridge):
    section("resource refresh")
    all_kinds = bridge.ok("resource_refresh")
    check("all resource kinds refreshed", all(value is True for value in all_kinds["refreshed"].values()),
          str(all_kinds["refreshed"]))
    palette = bridge.ok("resource_refresh", kind="palette")
    check("single resource kind refreshed", palette["kind"] == "palette"
          and palette["refreshed"] is True, str(palette))
    check("refresh kind validated", "Unknown resource kind" in bridge.err(
        "resource_refresh", kind="bogus"))


def test_masks_and_channels_as_drawables(bridge):
    section("selection masks and channels as drawables")
    own = bridge.ok("image_new", width=20, height=20, fill_type="WHITE")
    image_id, layer_id = own["image_id"], own["layer_id"]
    try:
        mask = bridge.ok("layer_add_mask", layer_id=layer_id, mask_type="WHITE")
        bridge.ok("set_pixel", layer_id=mask["mask_id"], x=3, y=3, color="#000000")
        pixel = bridge.ok("get_pixel", layer_id=mask["mask_id"], x=3, y=3)["color"]
        check("mask pixel write/read", max(pixel[:3]) < 0.01, str(pixel))
        bridge.ok("fill", layer_id=mask["mask_id"], color="#808080")
        pixel = bridge.ok("get_pixel", layer_id=mask["mask_id"], x=3, y=3)["color"]
        check("mask fill applies", abs(pixel[0] - 0.2157) < 0.01, str([round(v, 3) for v in pixel]))

        channel = bridge.ok("create_channel", image_id=image_id, name="drawable-channel",
                            width=10, height=10)
        bridge.ok("set_pixel", layer_id=channel["id"], x=2, y=2, color="#FFFFFF")
        pixel = bridge.ok("get_pixel", layer_id=channel["id"], x=2, y=2)["color"]
        check("channel pixel write/read", min(pixel[:3]) > 0.99, str(pixel))
        bridge.ok("fill", layer_id=channel["id"], color="#FF0000")
        pixel = bridge.ok("get_pixel", layer_id=channel["id"], x=2, y=2)["color"]
        check("channel fill applies", pixel[0] > 0.2 and pixel[0] < 0.25,
              str([round(v, 3) for v in pixel]))
        info = bridge.ok("channel_info", channel_id=channel["id"])
        check("edited channel still reported", info["id"] == channel["id"], str(info["id"]))
    finally:
        bridge.ok("close_image", image_id=image_id)


def test_item_info(bridge):
    section("generic item info")
    own = bridge.ok("image_new", width=20, height=20, fill_type="WHITE")
    image_id, layer_id = own["image_id"], own["layer_id"]
    try:
        bridge.ok("parasite_set", layer_id=layer_id, name="item-info-par", data="x")
        bridge.ok("layer_set_locks", layer_id=layer_id, lock_alpha=True)
        info = bridge.ok("item_info", item_id=layer_id)
        check("layer item info", info["type"] == "Layer" and info["id"] == layer_id
              and info["parent_id"] is None, str(info))
        check("locks reported", info["lock_alpha"] is True and info["lock_content"] is False,
              str({k: v for k, v in info.items() if k.startswith("lock_")}))
        check("parasites reported", info["parasites"] == ["item-info-par"], str(info["parasites"]))
        check("colour tag reported", info["color_tag"] == "NONE", str(info.get("color_tag")))

        channel = bridge.ok("create_channel", image_id=image_id, name="info-channel",
                            width=5, height=5)
        channel_info = bridge.ok("item_info", item_id=channel["id"])
        check("channel item info", channel_info["type"] == "Channel"
              and channel_info["name"] == "info-channel", str(channel_info["type"]))
        path = bridge.ok("path_create", image_id=image_id, name="info-path")
        path_info = bridge.ok("item_info", item_id=path["id"])
        check("path item info", path_info["type"] == "Path"
              and path_info["name"] == "info-path", str(path_info["type"]))
        check("unknown item refused", "not found" in bridge.err("item_info", item_id=999999))
        check("missing id refused", "Missing 'item_id'" in bridge.err("item_info"))
    finally:
        bridge.ok("close_image", image_id=image_id)


def test_rasterize_text(bridge):
    section("rasterize text layer")
    own = bridge.ok("image_new", width=80, height=40, fill_type="WHITE")
    image_id = own["image_id"]
    try:
        text = bridge.ok("text_layer_new", image_id=image_id, text="Hi", size=24)
        text_id = text["layer_id"]
        baked = bridge.ok("rasterize_text_layer", layer_id=text_id)
        check("text rasterized to a plain layer", baked["is_text"] is False
              and baked["id"] != text_id, str(baked["type"] if "type" in baked else baked["id"]))
        check("rasterized layer keeps the name", baked["name"] == "Hi", str(baked["name"]))
        check("original text layer removed",
              all(layer["id"] != text_id for layer in bridge.ok("layer_list", image_id=image_id)))
        glyphs = 0
        for x in range(2, 60, 4):
            for y in range(2, 38, 4):
                pixel = bridge.ok("get_pixel", layer_id=baked["id"], x=x, y=y)["color"]
                if pixel[3] > 0.1:
                    glyphs += 1
        check("rasterized glyph pixels exist", glyphs > 0, str(glyphs))
        check("non-text layer refused", "not a text layer" in bridge.err(
            "rasterize_text_layer", layer_id=own["layer_id"]))
    finally:
        bridge.ok("close_image", image_id=image_id)


def test_gradient_segments(bridge):
    section("gradient segments")
    name = bridge.ok("run_python",
                     code='result = Gimp.Gradient.new("mcp-seg-test").get_name()')
    try:
        one = bridge.ok("gradient_segments", gradient=name)
        check("new gradient has one segment", one["count"] == 1, str(one["count"]))
        seg = bridge.ok("gradient_segments", gradient=name, index=0)["segment"]
        check("segment fields", all(key in seg for key in (
            "left_pos", "middle_pos", "right_pos", "left_color", "right_color",
            "coloring_type", "blending_function")), str(sorted(seg)))
        moved = bridge.ok("set_gradient_segment", gradient=name, index=0,
                          middle_pos=0.3)["segment"]
        check("segment midpoint set", abs(moved["middle_pos"] - 0.3) < 1e-6, str(moved))
        pinned = bridge.ok("set_gradient_segment", gradient=name, index=0,
                           left_pos=0.4, right_pos=0.6)["segment"]
        check("outer endpoints stay pinned", pinned["left_pos"] == 0.0
              and pinned["right_pos"] == 1.0, str(pinned))
        colored = bridge.ok("set_gradient_segment", gradient=name, index=0,
                            left_color="#ff0000", coloring_type="HSV_CCW")["segment"]
        check("endpoint colour set", colored["left_color"][0] > 0.9
              and colored["left_color"][1] < 0.01, str(colored["left_color"]))
        check("coloring type set", colored["coloring_type"] == "HSV_CCW", str(colored["coloring_type"]))
        check("blending function set", bridge.ok(
            "set_gradient_segment", gradient=name, index=0,
            blending_function="SINE")["segment"]["blending_function"] == "SINE")
        split = bridge.ok("gradient_segment_op", gradient=name, op="split-uniform",
                          start_segment=0, end_segment=0, split_parts=2)
        check("split-uniform doubles segments", split["count"] == 2, str(split["count"]))
        rep = bridge.ok("gradient_segment_op", gradient=name, op="replicate",
                        start_segment=0, end_segment=0, replicate_times=2)
        check("replicate adds copies", rep["count"] == 3, str(rep["count"]))
        check("delete shrinks segments", bridge.ok(
            "gradient_segment_op", gradient=name, op="delete",
            start_segment=2, end_segment=2)["count"] == 2)
        moved_range = bridge.ok("gradient_segment_op", gradient=name, op="move",
                                start_segment=0, end_segment=1, delta=0.05)
        check("move reports final delta", isinstance(moved_range["final_delta"], float),
              str(moved_range))
        check("unknown op refused", "Unknown op" in bridge.err(
            "gradient_segment_op", gradient=name, op="bogus"))
        check("segment index validated", "out of range" in bridge.err(
            "gradient_segments", gradient=name, index=9))
        custom = bridge.ok("gradient_samples", gradient=name, positions=[0.0, 0.5, 1.0])
        check("custom samples", len(custom["colors"]) == 3 and custom["mode"]["positions"] == [0.0, 0.5, 1.0])
        uniform = bridge.ok("gradient_samples", gradient=name, num_samples=5)
        check("uniform samples", len(uniform["colors"]) == 5, str(len(uniform["colors"])))
        check("built-in gradient read-only", "read-only" in bridge.err(
            "set_gradient_segment", gradient="FG to BG (RGB)", index=0, left_pos=0.3))
        check("unknown gradient refused", "not found" in bridge.err(
            "gradient_segments", gradient="no such gradient"))
    finally:
        bridge.ok("run_python", code=f'result = Gimp.Gradient.get_by_name({name!r}).delete()')


def test_brush_properties(bridge):
    section("brush properties")
    brush = bridge.ok("brush_new", name="mcp-brush-suite")
    name = brush["name"]
    try:
        check("new brush is generated", brush["generated"] is True, str(brush))
        check("brush defaults", (brush["shape"], brush["radius"], brush["spikes"]) == ("CIRCLE", 5.0, 2)
              and abs(brush["hardness"] - 0.5) < 1e-6, str(brush))
        edited = bridge.ok("brush_set", brush=name, shape="DIAMOND", radius=12.5, spikes=4,
                           hardness=0.8, aspect_ratio=1.5, angle=30.0, spacing=35)
        check("brush edits applied", not edited["failed"], str(edited["failed"]))
        got = bridge.ok("brush_get", brush=name)
        check("brush radius read back", abs(got["radius"] - 12.5) < 1e-6, str(got["radius"]))
        check("brush shape read back", got["shape"] == "DIAMOND", str(got["shape"]))
        check("brush spikes read back", got["spikes"] == 4, str(got["spikes"]))
        check("brush hardness read back", abs(got["hardness"] - 0.8) < 1e-3, str(got["hardness"]))
        check("brush aspect read back", abs(got["aspect_ratio"] - 1.5) < 1e-6, str(got["aspect_ratio"]))
        check("brush angle read back", abs(got["angle"] - 30.0) < 1e-6, str(got["angle"]))
        check("brush spacing read back", got["spacing"] == 35, str(got["spacing"]))
        check("brush size reported", got["width"] > 0 and got["height"] > 0 and got["mask_bpp"] > 0,
              str(got))
        builtin = bridge.ok("brush_set", brush="2. Hardness 050", radius=9.0)
        check("built-in brush refuses edits", "radius" in builtin["failed"], str(builtin["failed"]))
        check("built-in radius unchanged", builtin["brush"]["radius"] != 9.0, str(builtin["brush"]["radius"]))
        check("bad brush shape refused", "Unknown brush shape" in bridge.err(
            "brush_set", brush=name, shape="TRIANGLE"))
        check("unknown brush refused", "not found" in bridge.err("brush_get", brush="no such brush"))
    finally:
        bridge.ok("resource_delete", kind="brush", name=name)


def test_extract_and_levels(bridge):
    section("component extraction, auto levels, shadow buffer")
    own = bridge.ok("image_new", width=40, height=30, fill_type="WHITE")
    image_id = own["image_id"]
    try:
        layer = bridge.ok("layer_new", image_id=image_id, name="paint", width=40, height=30)
        layer_id = layer["layer_id"]
        bridge.ok("fill", layer_id=layer_id, fill_type="TRANSPARENT")
        bridge.ok("set_colors", foreground="#ff0000")
        bridge.ok("select_rectangle", image_id=image_id, x=0, y=0, width=20, height=30)
        bridge.ok("fill", layer_id=layer_id, fill_type="FOREGROUND")
        bridge.ok("set_colors", foreground="#0000ff")
        bridge.ok("select_rectangle", image_id=image_id, x=20, y=0, width=20, height=30)
        bridge.ok("fill", layer_id=layer_id, fill_type="FOREGROUND")
        bridge.ok("select_none", image_id=image_id)

        extracted = bridge.ok("extract_component", layer_id=layer_id, component="RED")
        check("red component extracted", extracted["component"] == "RED", str(extracted))
        red = bridge.ok("get_pixel", layer_id=layer_id, x=5, y=5)["color"]
        blue = bridge.ok("get_pixel", layer_id=layer_id, x=30, y=5)["color"]
        check("red region becomes white", red[0] > 0.99 and red[1] > 0.99 and red[2] > 0.99,
              str([round(v, 2) for v in red]))
        check("blue region becomes black", max(blue[:3]) < 0.01,
              str([round(v, 2) for v in blue]))
        check("unknown component refused", "Unknown component" in bridge.err(
            "extract_component", layer_id=layer_id, component="PINK"))

        # Auto levels over a two-value image: darkest -> ~0, lightest -> ~1.
        bridge.ok("fill", layer_id=layer_id, fill_type="WHITE")
        bridge.ok("set_colors", foreground="#303030")
        bridge.ok("select_rectangle", image_id=image_id, x=0, y=0, width=20, height=30)
        bridge.ok("fill", layer_id=layer_id, fill_type="FOREGROUND")
        bridge.ok("select_none", image_id=image_id)
        stretched = bridge.ok("levels_stretch", layer_id=layer_id)
        check("levels stretch applied", stretched["applied"] is True, str(stretched))
        dark = bridge.ok("get_pixel", layer_id=layer_id, x=5, y=5)["color"]
        light = bridge.ok("get_pixel", layer_id=layer_id, x=30, y=5)["color"]
        check("stretch darkens the low end", dark[0] < 0.05, str([round(v, 3) for v in dark]))
        check("stretch raises the high end", light[0] > 0.9, str([round(v, 2) for v in light]))

        merged = bridge.ok("shadow_buffer", layer_id=layer_id, action="merge")
        check("shadow merged", merged["changed"] is True and merged["shadow_buffer"] == "GeglBuffer",
              str(merged))
        freed = bridge.ok("shadow_buffer", layer_id=layer_id, action="free")
        check("shadow freed", freed["changed"] is True and freed["action"] == "free", str(freed))
        check("unknown shadow action refused", "Unknown shadow action" in bridge.err(
            "shadow_buffer", layer_id=layer_id, action="borrow"))
    finally:
        bridge.ok("close_image", image_id=image_id)


def test_text_extras(bridge):
    section("text markup, direction, box")
    own = bridge.ok("image_new", width=200, height=100)
    image_id = own["image_id"]
    try:
        text = bridge.ok("text_layer_new", image_id=image_id, text="Hello world", size=24)
        layer_id = text["layer_id"]
        upper = bridge.ok("text_set_layout", layer_id=layer_id, kerning=True,
                          base_direction="RTL")
        check("kerning set", upper["kerning"] is True, str(upper.get("kerning")))
        check("base direction set", upper["base_direction"] == "RTL", str(upper.get("base_direction")))
        boxed = bridge.ok("text_set_layout", layer_id=layer_id, box_width=120, box_height=40)
        check("text box applied", boxed["changed"].get("box_size") == [120, 40], str(boxed.get("changed")))
        check("box size read back", (bridge.ok("text_info", layer_id=layer_id)["width"],
                                     bridge.ok("text_info", layer_id=layer_id)["height"]) == (120, 40))
        check("box needs both dimensions", "together" in bridge.err(
            "text_set_layout", layer_id=layer_id, box_width=50))
        check("box size validated", "must be positive" in bridge.err(
            "text_set_layout", layer_id=layer_id, box_width=10, box_height=0))
        check("bad direction refused", "Unknown base direction" in bridge.err(
            "text_set_layout", layer_id=layer_id, base_direction="DIAGONAL"))

        marked = bridge.ok("text_set_markup", layer_id=layer_id,
                           markup="<b>Hello</b> <i>world</i>")
        check("markup applied", "<b>Hello</b>" in (marked["markup"] or ""), str(marked["markup"]))
        plain = bridge.ok("text_set", layer_id=layer_id, text="plain again")
        check("plain text clears markup", plain["markup"] is None and plain["text"] == "plain again",
              str((plain["text"], plain["markup"])))
        check("empty markup refused", "Missing or empty 'markup'" in bridge.err(
            "text_set_markup", layer_id=layer_id, markup=""))
    finally:
        bridge.ok("close_image", image_id=image_id)


def test_path_extras(bridge):
    section("path copy and stroke edits")
    own = bridge.ok("image_new", width=60, height=60)
    image_id = own["image_id"]
    try:
        path = bridge.ok("path_create", image_id=image_id, name="mcp-path-extra")
        path_id = path["id"]
        stroke = bridge.ok("path_add_stroke", image_id=image_id, path_id=path_id,
                           points=[0.0, 0.0, 10.0, 0.0, 10.0, 10.0, 20.0, 10.0])
        stroke_id = stroke["stroke_id"]
        measured = bridge.ok("path_stroke_measure", image_id=image_id, path_id=path_id,
                             stroke_id=stroke_id)
        check("stroke length measured", abs(measured["length"] - 30.0) < 0.01, str(measured["length"]))
        point = bridge.ok("path_stroke_measure", image_id=image_id, path_id=path_id,
                          stroke_id=stroke_id, distance=5.0)["point"]
        check("point at distance", point["valid"] is True and abs(point["x"] - 5.0) < 0.01,
              str(point))
        closed = bridge.ok("path_close_stroke", image_id=image_id, path_id=path_id,
                           stroke_id=stroke_id)
        check("stroke closed", closed["closed"] is True and closed["length"] > measured["length"],
              str(closed["length"]))

        copied = bridge.ok("path_copy", image_id=image_id, path_id=path_id)
        check("path copied", copied["path_id"] != path_id and copied["name"].startswith("mcp-path-extra"),
              str(copied))
        names = [p["name"] for p in bridge.ok("list_paths", image_id=image_id)]
        check("copy inserted into image", sum(1 for n in names if n.startswith("mcp-path-extra")) == 2,
              str(names))
        removed = bridge.ok("path_remove_stroke", image_id=image_id,
                            path_id=copied["path_id"], stroke_id=copied["strokes"][0])
        check("stroke removed from copy", removed["strokes"] == [], str(removed))
        check("unknown stroke refused", "not removed" in bridge.err(
            "path_remove_stroke", image_id=image_id, path_id=path_id, stroke_id=99))
        check("missing stroke id refused", "Missing 'stroke_id'" in bridge.err(
            "path_stroke_measure", image_id=image_id, path_id=path_id))
        check("negative distance refused", "must not be negative" in bridge.err(
            "path_stroke_measure", image_id=image_id, path_id=path_id,
            stroke_id=stroke_id, distance=-1.0))
    finally:
        bridge.ok("close_image", image_id=image_id)


def test_buffer_and_image_palette(bridge):
    section("buffer inspection and image colormap")
    own = bridge.ok("image_new", width=30, height=20, fill_type="WHITE")
    image_id = own["image_id"]
    layer_id = own["layer_id"]
    try:
        bridge.ok("select_all", image_id=image_id)
        cut = bridge.ok("cut_to_buffer", layer_id=layer_id, buffer_name="mcp-cut-buf")
        check("cut to buffer", cut["buffer"].startswith("mcp-cut-buf"), str(cut))
        check("cut buffer readable", bridge.ok("buffer_get", name=cut["buffer"])["width"] == 30)
        copied = bridge.ok("buffer_copy", layer_id=layer_id, buffer_name="mcp-buf-info")
        buffer_name = copied["buffer"]
        info = bridge.ok("buffer_get", name=buffer_name)
        check("buffer size reported", (info["width"], info["height"]) == (30, 20), str(info))
        check("buffer type reported", info["image_type"].endswith("IMAGE"), str(info["image_type"]))
        check("unknown buffer refused", "not found" in bridge.err("buffer_get", name="no-such-buffer"))

        check("rgb image has no colormap", bridge.ok("image_palette", image_id=image_id)["palette"] is None)
        check("rgb palette set refused", "Only indexed" in bridge.err(
            "image_palette", image_id=image_id, palette="Default"))
        bridge.ok("image_convert_mode", image_id=image_id, mode="INDEXED")
        colormap = bridge.ok("image_palette", image_id=image_id)
        check("indexed image has a colormap", colormap["palette"] is not None
              and colormap["indexed"] is True, str(colormap))
        applied = bridge.ok("image_palette", image_id=image_id, palette="Default")
        check("palette copied into image", applied["color_count"] == 23, str(applied["color_count"]))
        check("palette colours listed", len(applied["colors"]) == applied["color_count"])
        check("image reports its palette",
              bridge.ok("image_get", image_id=image_id)["palette"] is not None)
    finally:
        bridge.ok("close_image", image_id=image_id)


def test_image_policies(bridge):
    section("image policies, tattoo state, clean flag")
    own = bridge.ok("image_new", width=20, height=10, fill_type="WHITE")
    image_id = own["image_id"]
    try:
        rotated = bridge.ok("image_policy", image_id=image_id, policy="ROTATE")
        check("rotate policy applied", rotated["applied"] is True
              and (rotated["width"], rotated["height"]) == (20, 10), str(rotated))
        profiled = bridge.ok("image_policy", image_id=image_id, policy="color-profile")
        check("color-profile policy applied", profiled["applied"] is True, str(profiled))
        check("unknown policy refused", "Unknown policy" in bridge.err(
            "image_policy", image_id=image_id, policy="sharpness"))

        tattoo = bridge.ok("image_tattoo", image_id=image_id)
        check("tattoo state reported", isinstance(tattoo["tattoo_state"], int), str(tattoo))
        check("tattoo state set", bridge.ok("image_tattoo", image_id=image_id,
                                            state=42)["tattoo_state"] == 42)
        check("tattoo state in image_get",
              bridge.ok("image_get", image_id=image_id)["tattoo_state"] == 42)
        check("negative tattoo refused", "not be negative" in bridge.err(
            "image_tattoo", image_id=image_id, state=-1))

        bridge.ok("fill", layer_id=own["layer_id"], fill_type="WHITE")
        check("image dirty before clean", bridge.ok("image_get", image_id=image_id)["dirty"] is True)
        cleaned = bridge.ok("image_clean", image_id=image_id)
        check("image cleaned", cleaned["cleaned"] is True and cleaned["dirty"] is False, str(cleaned))
        check("clean flag read back", bridge.ok("image_get", image_id=image_id)["dirty"] is False)
    finally:
        bridge.ok("close_image", image_id=image_id)


def test_copy_visible_and_pick(bridge):
    section("copy visible and layer picking")
    own = bridge.ok("image_new", width=25, height=15, fill_type="WHITE")
    image_id = own["image_id"]
    base_id = own["layer_id"]
    try:
        top = bridge.ok("layer_new", image_id=image_id, name="top", width=25, height=15)
        top_id = top["layer_id"]
        bridge.ok("fill", layer_id=top_id, fill_type="TRANSPARENT")

        picked = bridge.ok("pick_layer", image_id=image_id, x=5, y=5)
        check("pick layer returns the opaque layer", picked["id"] == base_id, str(picked["id"]))
        check("item position reported",
              bridge.ok("item_info", item_id=top_id)["position"] == 0,
              str(bridge.ok("item_info", item_id=top_id)))
        check("pick outside refused", "outside the image" in bridge.err(
            "pick_layer", image_id=image_id, x=99, y=5))
        check("pick non-integer refused", "must be integers" in bridge.err(
            "pick_layer", image_id=image_id, x="a", y=5))

        copied = bridge.ok("copy_visible", image_id=image_id)
        check("visible projection copied", copied["copied"] is True, str(copied))
        pasted = bridge.ok("paste_as_new_image", image_id=image_id)
        check("copied projection pastes as image", (pasted["width"], pasted["height"]) == (25, 15),
              str(pasted))
        bridge.ok("close_image", image_id=pasted["image_id"])

        buffer = bridge.ok("copy_visible_to_buffer", image_id=image_id, name="mcp-visible")
        check("visible projection in buffer", buffer["buffer"].startswith("mcp-visible"), str(buffer))
        size = bridge.ok("buffer_get", name=buffer["buffer"])
        check("visible buffer size", (size["width"], size["height"]) == (25, 15), str(size))
        check("copy visible needs a name", "Missing 'name'" in bridge.err(
            "copy_visible_to_buffer", image_id=image_id))
    finally:
        bridge.ok("close_image", image_id=image_id)


def test_context_knobs(bridge):
    section("context options and stack")
    before = bridge.ok("context_get")
    try:
        changed = bridge.ok("context_options", opacity=80, antialias=True, feather=True,
                            feather_radius_x=3, feather_radius_y=4,
                            distance_metric="MANHATTAN", diagonal_neighbors=True,
                            gradient_repeat_mode="TRIANGULAR", gradient_reverse=True,
                            gradient_blend_space="CIE_LAB", line_width_unit="MM")
        check("context opacity applied", abs(changed["context"]["opacity"] - 80) < 1e-6,
              str(changed["context"]["opacity"]))
        check("feather applied", changed["context"]["feather"] is True
              and abs(changed["context"]["feather_radius"] - 3) < 1e-6
              and abs(changed["context"]["feather_radius_y"] - 4) < 1e-6, str(changed["context"]))
        check("distance metric applied", changed["context"]["distance_metric"] == "MANHATTAN",
              str(changed["context"]["distance_metric"]))
        check("diagonal neighbours applied", changed["context"]["diagonal_neighbors"] is True)
        check("gradient repeat applied", changed["context"]["gradient_repeat_mode"] == "TRIANGULAR",
              str(changed["context"]["gradient_repeat_mode"]))
        check("gradient reverse applied", changed["context"]["gradient_reverse"] is True)
        check("gradient blend space applied", changed["context"]["gradient_blend_space"] == "CIE_LAB",
              str(changed["context"]["gradient_blend_space"]))
        check("line width unit applied", changed["context"]["line_width_unit"] == "millimeters",
              str(changed["context"]["line_width_unit"]))
        check("opacity range validated", "0-100" in bridge.err("context_options", opacity=150))
        check("bad metric refused", "Unknown distance metric" in bridge.err(
            "context_options", distance_metric="TAXI"))
        check("empty options refused", "at least one context option" in bridge.err("context_options"))

        bridge.ok("context_stack", action="push")
        bridge.ok("context_options", opacity=40)
        popped = bridge.ok("context_stack", action="pop")
        check("context stack restored opacity", abs(popped["context"]["opacity"] - 80) < 1e-6,
              str(popped["context"]["opacity"]))
        check("unknown stack action refused", "Unknown context stack action" in bridge.err(
            "context_stack", action="swap"))
    finally:
        bridge.ok("context_options", opacity=before["opacity"], feather=False,
                  feather_radius=before["feather_radius"], distance_metric="EUCLIDEAN",
                  diagonal_neighbors=False, gradient_repeat_mode="NONE",
                  gradient_reverse=False, gradient_blend_space="RGB_PERCEPTUAL",
                  line_width_unit="INCH")


def test_raw_load(bridge):
    section("raw decoding")
    fixture = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "sample.dng")
    if not shutil.which("rawtherapee-cli"):
        skip("raw decode", "rawtherapee-cli not installed")
        return
    try:
        loaded = bridge.ok("open_raw", path=fixture, decoder="rawtherapee")
        check("raw decoded and loaded", loaded["width"] >= 3000 and loaded["height"] >= 2000,
              str((loaded["width"], loaded["height"])))
        check("raw decoder reported", loaded["decoder"] == "rawtherapee"
              and loaded["raw_path"].endswith("sample.dng"), str(loaded))
        check("decode metrics reported", loaded["tiff_bytes"] > 0 and loaded["decode_seconds"] >= 0,
              str((loaded["tiff_bytes"], loaded["decode_seconds"])))
        bridge.ok("close_image", image_id=loaded["image_id"])
        check("unknown decoder refused", "Unknown raw decoder" in bridge.err(
            "open_raw", path=fixture, decoder="libraw"))
        check("missing raw refused", "does not exist" in bridge.err(
            "open_raw", path=os.path.join(os.path.dirname(fixture), "missing.dng")))
        check("raw timeout validated", "between 10 and 3600" in bridge.err(
            "open_raw", path=fixture, timeout=1))
    except Exception:
        raise
    finally:
        pass


def test_invalid(bridge):
    section("invalid input")
    own = bridge.ok("image_new", width=40, height=30, fill_type="WHITE")
    image_id, layer_id = own["image_id"], own["layer_id"]
    try:
        check("bad color refused", "Unrecognised color" in bridge.err("fill", layer_id=layer_id, color="not-a-color"))
        check("zero size refused",
              "positive" in bridge.err("select_rectangle", image_id=image_id, x=0, y=0, width=0, height=5))
        check("unknown image refused", "not found" in bridge.err("scale_image", image_id=999999, width=10, height=10))
        check("unknown layer refused", "not found" in bridge.err("layer_raise", layer_id=999999))
        message = bridge.err("select_rectangle", image_id=image_id, x=0, y=0, width=5, height=5, operation="BOGUS")
        check("bad operation refused", "BOGUS" in message and "selection" in message, message[:80])

        no_command = bridge.call("")
        check("missing command is coded", no_command.get("code") == "INVALID_REQUEST", str(no_command))
        unknown = bridge.call("definitely_not_a_command")
        check("unknown command is coded", unknown.get("code") == "UNKNOWN_COMMAND", str(unknown))
        tool_error = bridge.call("get_pixel", layer_id=999999, x=0, y=0)
        check("handler errors are coded", tool_error.get("code") == "TOOL_ERROR", str(tool_error))
    finally:
        bridge.ok("close_image", image_id=image_id)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9877)
    parser.add_argument("--start", action="store_true", help="start and stop an isolated headless GIMP")
    parser.add_argument("--gimp", help="GIMP binary (default: first gimp-3.x in PATH)")
    parser.add_argument("--timeout", type=int, default=60, help="seconds to wait for the bridge")
    parser.add_argument("--keep", action="store_true", help="leave the started instance running")
    args = parser.parse_args()

    instance = None
    log_path = None
    if args.start:
        binary = gimp_binary(args.gimp)
        if not binary:
            print("GIMP 3.x not found in PATH; pass --gimp or start the bridge yourself")
            return 2
        instance, log_path = start_instance(binary, args.port, args.timeout)
        if not instance:
            return 2
    elif not port_open(args.host, args.port):
        print(f"nothing listening on {args.host}:{args.port}; pass --start")
        return 2

    image_id = None
    workdir = tempfile.mkdtemp(prefix="gimp-mcp-smoke-")
    try:
        bridge = Bridge(args.host, args.port, timeout=max(60, args.timeout))
        test_basics(bridge)
        image_id = test_drawables(bridge, workdir)
        test_image_transforms(bridge)
        test_text(bridge, workdir)
        test_color(bridge)
        test_channels(bridge)
        test_paths(bridge, workdir)
        test_guides_grid_samples(bridge)
        test_context(bridge)
        test_image_lifecycle(bridge, workdir)
        test_files_metadata(bridge, workdir)
        test_filters(bridge, workdir)
        test_palettes(bridge)
        test_groups_and_locks(bridge)
        test_clipboard_and_buffers(bridge)
        test_parasites(bridge)
        test_color_profiles(bridge, workdir)
        test_export_selection_and_mime(bridge, workdir)
        test_link_layers_and_floating(bridge, workdir)
        test_color_adjustments_and_pixels(bridge)
        test_paint_fills(bridge)
        test_vector_layers(bridge)
        test_paint_tools(bridge)
        test_ui_surface(bridge)
        test_resource_management(bridge)
        test_layer_helpers(bridge)
        test_item_transforms(bridge)
        test_selection_helpers_and_dither(bridge)
        test_text_advanced_and_channel_attrs(bridge)
        test_layer_modes_and_pick_color(bridge)
        test_context_save_restore_and_selected_items(bridge)
        test_metadata_io(bridge, workdir)
        test_metadata_editing(bridge, workdir)
        test_guide_move_and_mask_access(bridge)
        test_resource_refresh(bridge)
        test_masks_and_channels_as_drawables(bridge)
        test_item_info(bridge)
        test_rasterize_text(bridge)
        test_gradient_segments(bridge)
        test_brush_properties(bridge)
        test_extract_and_levels(bridge)
        test_text_extras(bridge)
        test_path_extras(bridge)
        test_buffer_and_image_palette(bridge)
        test_image_policies(bridge)
        test_copy_visible_and_pick(bridge)
        test_context_options(bridge)
        test_context_knobs(bridge)
        test_raw_load(bridge)
        test_layers(bridge, image_id)
        test_export(bridge, image_id, workdir)
        test_escape_hatches(bridge, image_id)
        test_invalid(bridge)
        bridge.close()
    except Exception as exc:  # noqa: BLE001 - surface the failing call, keep the summary
        check("suite completed", False, f"{type(exc).__name__}: {exc}")
    finally:
        if image_id is not None:
            try:
                Bridge(args.host, args.port).call("close_image", image_id=image_id)
            except Exception:
                pass
        if instance and not args.keep:
            if stop_instance(args.port):
                print("\nstopped the isolated GIMP instance")
            else:
                print(f"\nWARNING: port {args.port} is still open; see {log_path}")
        shutil.rmtree(workdir, ignore_errors=True)

    failed = [label for label, ok, _ in RESULTS if ok is False]
    skipped = [label for label, ok, _ in RESULTS if ok is None]
    total = len([1 for _, ok, _ in RESULTS if ok is not None])
    print(f"\n{total - len(failed)}/{total} checks passed"
          + (f", {len(skipped)} skipped" if skipped else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
