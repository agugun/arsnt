#!/usr/bin/env python3
"""Build the GitHub wiki pages (docs/wiki/) from the Markdown exports of the ARSNT guides.

The guides are written in Claude Docs; the wiki is where they are published, at each release. A Claude session
exports each guide to Markdown and saves its pictures (the publish-docs skill), then this script turns them into
wiki pages:

  - each guide becomes an index page (its title, lead and table of contents) and one page per `##` section, the
    section's headings moved up one level;
  - `[embedded content: <caption>]` and `[image: <alt>]`, the placeholders the export leaves for diagrams and
    pictures, become `![<caption>](images/<slug>.png)`; every picture must be in the images folder;
  - links to a guide in Claude Docs become links to its wiki page; the export's byline becomes the version line;
  - Home, _Sidebar and _Footer are written for the whole wiki;
  - `.sources.json` records where each picture came from (its image or diagram id and version), so the next build
    reuses an unchanged picture from the previous docs/wiki/ instead of fetching it again.

Usage: tools/wiki/build_wiki.py --src <exports dir> --out docs/wiki --version 0.4.0
  <exports dir>/user-guide.md, developer-guide.md, troubleshooting.md, test-cases.md, <exports dir>/images/<slug>.png
  <exports dir>/sources.json (optional): {"<caption>": {"kind": "image"|"diagram", "source": "<id>", "rev": "<version>"}}
    for every picture in the guides; a picture whose source and rev match the previous build's needs no file in
    images/, and the build lists only the pictures to fetch.
Standard library only. The output is replaced whole (docs/wiki/ holds nothing else).
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import unicodedata
from pathlib import Path

# the guides, in sidebar order: (export file stem, wiki page prefix, title, its index page's opening words,
# its Claude Docs id)
GUIDES = (
    ("user-guide", "User-Guide", "User Guide", "The User Guide", "NY3YXVNUeaPvYQz9354zT9"),
    ("developer-guide", "Developer-Guide", "Developer Guide", "The Developer Guide", "YJTQpNy3WAjp16oEix3enY"),
    ("troubleshooting", "Troubleshooting", "Troubleshooting", "Troubleshooting", "VXCxMWY48BjV9Ks91Gynhq"),
    ("test-cases", "Test-Cases", "Test Cases", "The test cases", "PrccNBZ4Nm9dKjkJGcBKJq"),
)
MANIFEST = ".sources.json"
PLACEHOLDER = re.compile(r"&#91;(embedded content|image): (.+?)\\\]")
BYLINE = re.compile(r"^[A-Z][a-z]{2} \d{1,2}, \d{4} · @.*$")


def slug(text: str) -> str:
    """A file-name slug: ASCII letters, digits and hyphens."""
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    t = re.sub(r"[^A-Za-z0-9]+", "-", t).strip("-").lower()
    return t[:80].rstrip("-") or "page"


def page_name(prefix: str, heading: str) -> str:
    """A wiki page name (its file name without .md; GitHub shows the hyphens as spaces)."""
    words = re.sub(r"[^A-Za-z0-9]+", " ", unicodedata.normalize("NFKD", heading).encode("ascii", "ignore").decode())
    return prefix + "-" + "-".join(w for w in words.split())


def split_sections(md: str) -> tuple[str, str, list[tuple[str, str]]]:
    """(title, the part before the first ## section, [(section heading, body)]), outside code fences."""
    title, lead, sections = "", [], []
    current, body, fence = None, [], False
    for line in md.splitlines():
        if line.startswith("```"):
            fence = not fence
        if not fence and line.startswith("# ") and not title:
            title = line[2:].strip()
            continue
        if not fence and line.startswith("## "):
            if current is not None:
                sections.append((current, "\n".join(body).strip("\n")))
            current, body = line[3:].strip(), []
            continue
        (lead if current is None else body).append(line)
    if current is not None:
        sections.append((current, "\n".join(body).strip("\n")))
    return title, "\n".join(lead).strip("\n"), sections


def promote(body: str) -> str:
    """Move every heading up one level (### -> ##), outside code fences: the page title is the old ##."""
    out, fence = [], False
    for line in body.splitlines():
        if line.startswith("```"):
            fence = not fence
        if not fence and re.match(r"^#{3,6} ", line):
            line = line[1:]
        out.append(line)
    return "\n".join(out)


class Builder:
    def __init__(self, src: Path, out: Path, version: str):
        self.src, self.out, self.version = src, out, version
        self.images_used: set[str] = set()
        self.missing: list[str] = []
        self.reused: list[str] = []
        sources = src / "sources.json"
        self.sources: dict = json.loads(sources.read_text()) if sources.is_file() else {}
        self.manifest: dict = {}
        self.previous: dict = {}
        self.previous_dir: Path | None = None

    def pictures(self, text: str) -> str:
        def repl(m: re.Match) -> str:
            kind, caption = m.group(1), m.group(2).replace("\\_", "_")
            name = slug(caption) + ".png"
            known = self.sources.get(caption, {})
            entry = {"caption": caption, "kind": "diagram" if kind == "embedded content" else "image",
                     "source": known.get("source"), "rev": known.get("rev")}
            if (self.src / "images" / name).is_file():
                pass
            elif self.reusable(name, entry):
                self.reused.append(name)
            else:
                self.missing.append(f"{name}  ({kind}: {caption})")
            self.manifest[name] = entry
            self.images_used.add(name)
            return f"![{caption}](images/{name})"
        return PLACEHOLDER.sub(repl, text)

    def reusable(self, name: str, entry: dict) -> bool:
        """The previous build has this picture from the same source and version."""
        old = self.previous.get(name, {})
        return bool(entry["source"]) and self.previous_dir is not None \
            and (self.previous_dir / "images" / name).is_file() \
            and (old.get("source"), old.get("rev")) == (entry["source"], entry["rev"])

    def links(self, text: str) -> str:
        for _, prefix, _, _, doc_id in GUIDES:
            text = re.sub(rf"\]\(https://claude\.ai/(?:code/)?artifact/(?:[^)/]*-)?{doc_id}\)", f"]({prefix})", text)
        return text

    def clean(self, text: str) -> str:
        lines = [ln for ln in text.splitlines() if not BYLINE.match(ln.strip())]
        return self.links(self.pictures("\n".join(lines))).strip("\n") + "\n"

    def build(self) -> list[tuple[str, str, list[tuple[str, str]]]]:
        if self.out.exists():
            # keep the previous build's pictures and manifest until the new build has picked what it reuses
            prev = self.out.parent / (self.out.name + ".previous")
            if prev.exists():
                shutil.rmtree(prev)
            self.out.rename(prev)
            self.previous_dir = prev
            if (prev / MANIFEST).is_file():
                self.previous = json.loads((prev / MANIFEST).read_text())
        (self.out / "images").mkdir(parents=True)
        toc = []
        for stem, prefix, short, opening, _ in GUIDES:
            src = self.src / f"{stem}.md"
            if not src.is_file():
                raise SystemExit(f"missing export: {src}")
            title, lead, sections = split_sections(src.read_text())
            pages = []
            for heading, body in sections:
                name = page_name(prefix, heading)
                pages.append((name, heading))
                (self.out / f"{name}.md").write_text(self.clean(promote(body)))
            lead = self.clean(lead).strip()
            index = [f"*{opening} for ARSNT {self.version}.*", ""] + ([lead, ""] if lead else []) + ["## Contents", ""]
            index += [f"- [{heading}]({name})" for name, heading in pages]
            (self.out / f"{prefix}.md").write_text("\n".join(index) + "\n")
            toc.append((prefix, short, pages))
        for name in sorted(self.images_used):
            if (self.src / "images" / name).is_file():
                shutil.copy2(self.src / "images" / name, self.out / "images" / name)
            elif name in self.reused:
                shutil.copy2(self.previous_dir / "images" / name, self.out / "images" / name)
        (self.out / MANIFEST).write_text(json.dumps(self.manifest, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
        self.home(toc)
        self.sidebar(toc)
        (self.out / "_Footer.md").write_text(
            f"ARSNT {self.version} · published from the guides at each release; edit the guides, not these pages.\n")
        return toc

    def home(self, toc) -> None:
        lines = [
            f"# ARSNT {self.version}",
            "",
            "ARSNT runs the reservoir simulation workflow, from raw field data to a validated, simulated and "
            "history-matched model, on free and open-source software and its own custom logic, with agentic AI as "
            "the integrator and orchestrator. You make the engineering decisions.",
            "",
            "- **[User Guide](User-Guide)**: for the reservoir engineer. What ARSNT does, installing and checking it, "
            "and working through a study in Claude and from the terminal, with every command.",
            "- **[Developer Guide](Developer-Guide)**: for developing and running it. Architecture, development "
            "setup, tests, releases, installation details and monitoring.",
            "- **[Troubleshooting](Troubleshooting)**: for both. The messages ARSNT gives when it refuses or "
            "something doesn't work, what each means, and what to do.",
            "- **[Test Cases](Test-Cases)**: how ARSNT is tested on real open data. Each case's process, data "
            "sources, checks and results, and the engine scenarios.",
            "",
            f"This wiki is the documentation of release {self.version}. The code, the CHANGELOG and the releases are in "
            "the [repository](https://github.com/agugun/arsnt).",
        ]
        (self.out / "Home.md").write_text("\n".join(lines) + "\n")

    def sidebar(self, toc) -> None:
        lines = ["**[Home](Home)**", ""]
        for prefix, short, pages in toc:
            lines += [f"**[{short}]({prefix})**", ""]
            lines += [f"- [{heading}]({name})" for name, heading in pages]
            lines.append("")
        (self.out / "_Sidebar.md").write_text("\n".join(lines))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--src", required=True, type=Path, help="folder with the exports and images/")
    p.add_argument("--out", required=True, type=Path, help="the wiki folder to (re)write, e.g. docs/wiki")
    p.add_argument("--version", required=True, help="the release the pages describe, e.g. 0.4.0")
    a = p.parse_args(argv)
    b = Builder(a.src, a.out, a.version)
    toc = b.build()
    if b.missing:
        # leave the previous build as it was
        shutil.rmtree(a.out)
        if b.previous_dir is not None:
            b.previous_dir.rename(a.out)
        print("missing pictures (save each under <src>/images/ by this name):", file=sys.stderr)
        for m in b.missing:
            print("  " + m, file=sys.stderr)
        return 1
    if b.previous_dir is not None:
        shutil.rmtree(b.previous_dir)
    pages = sum(len(p) for _, _, p in toc)
    print(f"wiki: {pages} section pages, {len(toc)} guide pages, Home, sidebar, footer, "
          f"{len(b.images_used)} pictures ({len(b.reused)} unchanged, reused) -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
