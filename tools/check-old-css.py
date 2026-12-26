#!/usr/bin/env python3
# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Older TVs' browsers (Chromium 68 on webOS 5) lack things app/css and app/js
could easily pick up. This fails when
  - a file in app/css uses flex `gap`, `inset` or `aspect-ratio` on something app/old.css
    doesn't handle, or a distance there differs from the one here
  - a file in app/css or app/js uses something newer that has no stand-in at all
  - newer TVs could load old.css, which would put their layout at risk
  - index.html doesn't load every file in app/css, once"""
import os, re, sys

APP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app")
TOO_NEW_CSS = r":is\(|:where\(|:has\(|:focus-visible|clamp\(|[ :(]min\(|[ :(]max\(|color-mix|@layer|@container|\b(translate|scale|rotate):|overflow: clip|accent-color|text-wrap"
TOO_NEW_JS = r"\?\.[a-zA-Z_$(\[]|\?\?|\.replaceAll\(|\.at\(|\.flat(Map)?\(|fromEntries|allSettled|replaceChildren|structuredClone|\.matchAll\("


def read(name):
    with open(os.path.join(APP, name)) as f:
        return f.read()


def rules(css):
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        for s in sel.split(","):
            yield " ".join(s.split()), dict(re.findall(r"([a-z-]+)\s*:\s*([^;]+)", body))


def problems(styles, old_css, scripts, old_js, index):
    """styles, scripts: {name: text} of app/css and app/js"""
    app_css = "\n".join(styles.values())
    old = {}
    for sel, body in rules(old_css):
        old.setdefault(sel, {}).update(body)
    grids = {sel for sel, b in rules(app_css) if b.get("display") == "grid"}
    out = []
    for sel, b in rules(app_css):
        if "inset" in b and old.get(sel, {}).get("top") != b["inset"]:
            out.append(f"{sel}: inset isn't in old.css")
        if "aspect-ratio" in b and "padding-top" not in old.get(sel + "::before", {}):
            out.append(f"{sel}: aspect-ratio isn't in old.css")
        gap = b.get("gap") or b.get("column-gap") or b.get("row-gap")
        last = sel.split()[-1]
        grid = b.get("display") == "grid" or (b.get("display") != "flex" and any(re.sub(r"\..*", "", last) == g or last.startswith(g.split()[-1]) for g in grids))
        if gap and not grid:
            text = re.sub(r"\s+", " ", old_css)
            if "gap" not in old.get(sel, {}):
                out.append(f"{sel}: gap isn't in old.css")
            elif gap != "0" and not re.search(re.escape(sel) + r"( >[^{}]*)?\{[^}]*\b" + re.escape(gap) + r"\b", text):
                out.append(f"{sel}: gap is {gap} in app/css but not in old.css")
    for name, text, new in (*((n, re.sub(r"/\*.*?\*/", "", t, flags=re.S), TOO_NEW_CSS) for n, t in styles.items()),
                            *((n, re.sub(r"^\s*//.*$", "", t, flags=re.M), TOO_NEW_JS) for n, t in scripts.items())):
        out += [f"{name} uses {m[0].strip()!r}, which older TVs don't know" for m in re.finditer(new, text)]
    if "old.css" in index or "old.css" in app_css or 'if (!can("aspect-ratio", "1"))' not in old_js:
        out.append("old.css must only be loaded by old.js, on browsers without aspect-ratio")
    if sorted(re.findall(r'href="css/([^"]+)"', index)) != sorted(styles):
        out.append("index.html must load every file in css/, once")
    return out


if __name__ == "__main__":
    styles, scripts = ({n: read(d + "/" + n) for n in sorted(os.listdir(os.path.join(APP, d)))} for d in ("css", "js"))
    bad = problems(styles, read("old.css"), scripts, read("old.js"), read("index.html"))
    print("\n".join(bad) or "older TVs: ok")
    sys.exit(bool(bad))
