"""tools/wiki: the guides' Markdown exports become wiki pages, and publish_wiki.sh makes the wiki exactly them."""
import importlib.util
import os
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("build_wiki", REPO / "tools" / "wiki" / "build_wiki.py")
bw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bw)

USER = """# ARSNT — User Guide

Dec 2, 2026 · @Someone

## Overview

The design is in [ARSNT — Developer Guide](https://claude.ai/artifact/YJTQpNy3WAjp16oEix3enY).

### Reservoir simulation

&#91;image: Geo QC report: PORO, PERMX and NTG layer maps\\]

## Command reference

```bash
## not a heading inside a fence
arsnt doctor
```

#### arsnt doctor

&#91;embedded content: a review session · 7 steps\\]
"""
DEV = """# ARSNT — Developer Guide

## Overview

Using it is in the [User Guide](https://claude.ai/artifact/NY3YXVNUeaPvYQz9354zT9).
"""


def exports(tmp_path, pictures=True):
    src = tmp_path / "src"
    (src / "images").mkdir(parents=True)
    (src / "user-guide.md").write_text(USER)
    (src / "developer-guide.md").write_text(DEV)
    if pictures:
        for name in ("geo-qc-report-poro-permx-and-ntg-layer-maps.png", "a-review-session-7-steps.png"):
            (src / "images" / name).write_bytes(b"\x89PNG fake")
    return src


def test_pages_links_pictures_and_headings(tmp_path):
    out = tmp_path / "wiki"
    assert bw.main(["--src", str(exports(tmp_path)), "--out", str(out), "--version", "9.9.9"]) == 0
    names = sorted(p.name for p in out.iterdir())
    assert names == ["Developer-Guide-Overview.md", "Developer-Guide.md", "Home.md", "User-Guide-Command-reference.md",
                     "User-Guide-Overview.md", "User-Guide.md", "_Footer.md", "_Sidebar.md", "images"]
    overview = (out / "User-Guide-Overview.md").read_text()
    assert "](Developer-Guide)" in overview and "claude.ai" not in overview
    assert "## Reservoir simulation" in overview                       # ### moved up under the page title
    assert "![Geo QC report: PORO, PERMX and NTG layer maps](images/geo-qc-report-poro-permx-and-ntg-layer-maps.png)" \
        in overview
    ref = (out / "User-Guide-Command-reference.md").read_text()
    assert "## not a heading inside a fence" in ref and "### arsnt doctor" in ref
    assert "](images/a-review-session-7-steps.png)" in ref
    assert "@Someone" not in (out / "User-Guide.md").read_text()      # the byline is dropped
    assert "](User-Guide)" in (out / "Developer-Guide-Overview.md").read_text()
    side = (out / "_Sidebar.md").read_text()
    assert side.index("User-Guide-Overview") < side.index("Developer-Guide-Overview")
    assert (out / "_Footer.md").read_text().startswith("ARSNT 9.9.9 ")
    assert sorted(p.name for p in (out / "images").iterdir()) == ["a-review-session-7-steps.png",
                                                                 "geo-qc-report-poro-permx-and-ntg-layer-maps.png"]


def test_a_missing_picture_fails_and_names_the_file(tmp_path, capsys):
    rc = bw.main(["--src", str(exports(tmp_path, pictures=False)), "--out", str(tmp_path / "w"), "--version", "1.0.0"])
    assert rc == 1
    assert "a-review-session-7-steps.png" in capsys.readouterr().err


def git(*a, cwd):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd, check=True, capture_output=True)


def test_publish_makes_the_wiki_exactly_the_folder(tmp_path):
    remote = tmp_path / "wiki.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "master", str(remote)], check=True)
    seed = tmp_path / "seed"
    git("clone", "-q", str(remote), str(seed), cwd=tmp_path)
    (seed / "Home.md").write_text("first page\n")
    (seed / "Old-Page.md").write_text("gone after publishing\n")
    git("add", "-A", cwd=seed)
    git("commit", "-qm", "first", cwd=seed)
    git("push", "-q", "origin", "HEAD", cwd=seed)

    out = tmp_path / "wiki"
    bw.main(["--src", str(exports(tmp_path)), "--out", str(out), "--version", "9.9.9"])
    env = dict(os.environ, GITHUB_REPOSITORY="o/r", WIKI_REMOTE=str(remote), WIKI_VERSION="v9.9.9")
    run = lambda: subprocess.run(["bash", str(REPO / "tools/wiki/publish_wiki.sh"), str(out)], env=env,
                                 capture_output=True, text=True)
    r = run()
    assert r.returncode == 0, r.stderr
    check = tmp_path / "check"
    git("clone", "-q", str(remote), str(check), cwd=tmp_path)
    assert not (check / "Old-Page.md").exists() and (check / "User-Guide-Overview.md").exists()
    assert (check / "images" / "a-review-session-7-steps.png").exists()
    assert "wiki unchanged" in run().stdout                           # publishing the same again changes nothing

    r = subprocess.run(["bash", str(REPO / "tools/wiki/publish_wiki.sh"), str(tmp_path / "nothing")], env=env,
                       capture_output=True, text=True)
    assert r.returncode == 1 and "build the wiki first" in r.stderr
