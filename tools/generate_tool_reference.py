#!/usr/bin/env python3
"""Generate docs/TOOLS.md from the @mcp.tool functions in gimp_mcp_client.py.

The client module defines every first-class tool with a decorator and a
docstring; parsing it with ast avoids importing the MCP dependency. Run from
the repo root:

    python3 tools/generate_tool_reference.py
"""

import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLIENT = os.path.join(ROOT, "gimp_mcp_client.py")
OUTPUT = os.path.join(ROOT, "docs", "TOOLS.md")


def signature(node):
    args = node.args
    parts = []
    positional = args.posonlyargs + args.args
    defaults = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)
    for arg, default in zip(positional, defaults):
        text = arg.arg
        if arg.annotation is not None:
            text += ": " + ast.unparse(arg.annotation)
        if default is not None:
            text += " = " + ast.unparse(default)
        parts.append(text)
    if args.vararg is not None:
        parts.append("*" + args.vararg.arg)
    for arg, default in zip(args.kwonlyargs, args.kw_defaults):
        text = arg.arg
        if default is not None:
            text += " = " + ast.unparse(default)
        parts.append(text)
    if args.kwarg is not None:
        parts.append("**" + args.kwarg.arg)
    return "(" + ", ".join(parts) + ")"


def is_tool(node):
    for decorator in node.decorator_list:
        target = decorator.func if isinstance(decorator, ast.Call) else decorator
        if isinstance(target, ast.Attribute) and target.attr == "tool":
            return True
    return False


def main():
    with open(CLIENT, encoding="utf-8") as handle:
        tree = ast.parse(handle.read(), filename=CLIENT)
    tools = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and is_tool(node):
            doc = ast.get_docstring(node) or ""
            tools.append((node.name, signature(node), doc.strip()))
    tools.sort(key=lambda item: item[0])

    lines = [
        "# gimp-mcp tool reference",
        "",
        f"Generated from `gimp_mcp_client.py` by `tools/generate_tool_reference.py`.",
        f"{len(tools)} first-class MCP tools. Every tool returns a JSON object; errors",
        "carry `status: \"error\"` and a `message`.",
        "",
        "The escape hatches `gimp_execute_pdb`, `gimp_call_method`, and",
        "`gimp_run_python` are documented in the README; they are not listed here.",
        "",
        "## Index",
        "",
    ]
    for name, _sig, _doc in tools:
        lines.append(f"- [`{name}`](#{name.lower().replace('_', '-')})")
    lines.append("")
    for name, sig, doc in tools:
        lines.extend([f"## {name}", "", "```python", name + sig, "```", ""])
        lines.append(doc if doc else "_No description._")
        lines.append("")
    os.makedirs(os.path.dirname(OUTPUT), exist_ok=True)
    with open(OUTPUT, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines).rstrip() + "\n")
    print(f"Wrote {len(tools)} tools to {os.path.relpath(OUTPUT, ROOT)}")
    return len(tools)


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
