#!/usr/bin/env python3
# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Put the website together (stdlib only).

  tools/build-site.py OUT_FOLDER [REPO_FOLDER]

Copies site/, the fonts and the tour, and turns the pages of docs/ listed below
into web pages. REPO_FOLDER holds a release's apps.json, manifest.json and
package (dist/repo after tools/build.sh), which is what the Homebrew Channel
reads. Stops if a link or picture on the site leads nowhere.
"""
import hashlib, html, json, os, re, shutil, sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GITHUB = "https://github.com/parlorcade/parlorcade/blob/main/"
SITE = "https://parlorcade.github.io/parlorcade/"
DOCS = {"troubleshooting": "Fixes for the things most likely to go wrong with Parlorcade on an LG TV.",
        "tested-tvs": "The LG TVs Parlorcade is known to run on, and what a TV needs.",
        "how-it-works": "The parts of Parlorcade on the TV, where files go, and how sync works.",
        "privacy": "What Parlorcade connects to, and what it keeps on the TV."}


def slug(text):
    return re.sub(r"[^\w\- ]", "", re.sub(r"[*`]", "", text).lower()).replace(" ", "-")


def link(url):
    if re.match(r"https?://|#", url):
        return url
    path, _, frag = url.partition("#")
    name = path[:-3] if path.endswith(".md") else None
    if name in DOCS:
        return name + ".html" + ("#" + frag if frag else "")
    return GITHUB + os.path.normpath(os.path.join("docs", path)) + ("#" + frag if frag else "")


def inline(text):
    codes = []
    text = re.sub(r"`([^`]+)`", lambda m: codes.append(m[1]) or f"\0{len(codes) - 1}\0", text)
    text = html.escape(text, quote=False)
    text = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", lambda m: f'<a href="{html.escape(link(m[2]))}">{m[1]}</a>', text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    return re.sub("\0(\\d+)\0", lambda m: f"<code>{html.escape(codes[int(m[1])], quote=False)}</code>", text)


def markdown(src):
    """(title, html, [(id, heading)]) of the Markdown used in docs/: headings,
    paragraphs, flat lists, tables and code blocks."""
    out, title, heads, lines, i = [], "", [], src.splitlines(), 0
    block = re.compile(r"#|```|\||- |\d+\. ")
    while i < len(lines):
        l = lines[i]
        if not l.strip():
            i += 1
        elif l.startswith("```"):
            end = lines.index("```", i + 1)
            out.append("<pre><code>" + html.escape("\n".join(lines[i + 1:end]), quote=False) + "</code></pre>")
            i = end + 1
        elif l.startswith("#"):
            marks, text = l.split(" ", 1)
            if len(marks) == 1:
                title = text
            else:
                if len(marks) == 2:
                    heads.append((slug(text), text))
                out.append(f'<h{len(marks)} id="{slug(text)}">{inline(text)}</h{len(marks)}>')
            i += 1
        elif l.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            head, body = rows[0], rows[2:]
            assert all(len(r) == len(head) for r in body), f"uneven table: {head}"
            out.append('<div class="scroll" tabindex="0"><table' + (' class="wide"' if len(head) > 4 else "") + "><thead><tr>" +
                       "".join(f"<th>{inline(c)}</th>" for c in head) + "</tr></thead><tbody>" +
                       "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in body) + "</tbody></table></div>")
        elif re.match(r"- |\d+\. ", l):
            tag, items = ("ul" if l.startswith("- ") else "ol"), []
            while i < len(lines) and re.match(r"- |\d+\. ", lines[i]):
                items.append(re.sub(r"^(- |\d+\. )", "", lines[i]))
                i += 1
            out.append(f"<{tag}>" + "".join(f"<li>{inline(x)}</li>" for x in items) + f"</{tag}>")
        else:
            text = []
            while i < len(lines) and lines[i].strip() and not (text and block.match(lines[i])):
                text.append(lines[i])
                i += 1
            out.append("<p>" + inline(" ".join(text)) + "</p>")
    return title, "\n".join(out), heads


def check(out):
    """Every local link, picture and #place on the built pages exists."""
    pages = {n: open(os.path.join(out, n), encoding="utf-8").read() for n in os.listdir(out) if n.endswith(".html")}
    bad = []
    for name, text in pages.items():
        ids = re.findall(r'\sid="([^"]+)"', text)
        bad += [f"{name}: id {i} is used twice" for i in set(ids) if ids.count(i) > 1]
        for url in re.findall(r'\s(?:href|src|poster)="([^"]+)"', text):
            url = url[len(SITE):] if url.startswith(SITE) else url
            if re.match(r"https?:|data:", url):
                continue
            path, _, frag = html.unescape(url).partition("#")
            path = path or name
            if not os.path.exists(os.path.join(out, path)):
                bad.append(f"{name}: {url} doesn't exist")
            elif frag and f'id="{frag}"' not in pages.get(path, ""):
                bad.append(f"{name}: {url} has no such place")
    return bad


def check_repo(out):
    """The app list, its manifest and the package agree with each other."""
    apps, man = (json.load(open(os.path.join(out, f), encoding="utf-8")) for f in ("apps.json", "manifest.json"))
    ipk = os.path.join(out, os.path.basename(man["ipkUrl"]))
    if apps["packages"][0]["manifest"] != man:
        return ["apps.json and manifest.json disagree"]
    about = apps["packages"][0].get("fullDescriptionUrl")  # releases up to 2026.12.7 have none
    if about and not os.path.exists(os.path.join(out, os.path.basename(about))):
        return [f"the Homebrew Channel's description, {about}, is missing"]
    if not os.path.exists(ipk) or hashlib.sha256(open(ipk, "rb").read()).hexdigest() != man["ipkHash"]["sha256"]:
        return ["the package is missing or doesn't match its checksum"]
    return []


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    out, repo = os.path.abspath(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else None
    if os.path.exists(out) and os.listdir(out) and not os.path.exists(os.path.join(out, ".parlorcade-site")):
        sys.exit(f"{out} isn't empty and isn't an earlier build of the site")
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(os.path.join(HERE, "site"), out, ignore=shutil.ignore_patterns("doc.html", ".DS_Store"))
    open(os.path.join(out, ".parlorcade-site"), "w").close()
    os.makedirs(os.path.join(out, "fonts"))
    for f in ("Sora.woff2", "Inter.woff2", "OFL.txt"):
        shutil.copy(os.path.join(HERE, "app", "fonts", f), os.path.join(out, "fonts"))
    shutil.copy(os.path.join(HERE, "docs", "screenshots", "tour.mp4"), out)
    shutil.copy(os.path.join(HERE, "docs", "brand", "social.png"), out)
    shutil.copy(os.path.join(HERE, "app", "largeIcon.png"), os.path.join(out, "icon.png"))
    with open(os.path.join(HERE, "site", "doc.html"), encoding="utf-8") as f:
        page = f.read()
    for name, about in DOCS.items():
        with open(os.path.join(HERE, "docs", name + ".md"), encoding="utf-8") as f:
            title, body, heads = markdown(f.read())
        nav = "".join(f'<li><a href="#{i}">{inline(t)}</a></li>' for i, t in heads)
        text = page
        for k, v in {"TITLE": html.escape(title), "ABOUT": html.escape(about), "NAV": nav, "BODY": body, "FILE": name + ".md"}.items():
            text = text.replace("{{" + k + "}}", v)
        with open(os.path.join(out, name + ".html"), "w", encoding="utf-8") as f:
            f.write(text)
    bad = check(out)
    if repo:
        for f in os.listdir(repo):
            if f in ("apps.json", "manifest.json") or f.endswith(".ipk"):
                shutil.copy(os.path.join(repo, f), out)
        bad += check_repo(out)
    if bad:
        sys.exit("\n".join(bad))
    print(f"site in {out}" + ("" if repo else " (without the Homebrew Channel files)"))


if __name__ == "__main__":
    main()
