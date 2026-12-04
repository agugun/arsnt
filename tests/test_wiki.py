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

Using it is in the [User Guide](https://claude.ai/artifact/NY3YXVNUeaPvYQz9354zT9). The messages are in
[ARSNT — Troubleshooting](https://claude.ai/artifact/VXCxMWY48BjV9Ks91Gynhq).
"""
TROUBLE = """# ARSNT — Troubleshooting

Dec 4, 2026 · @Someone

When ARSNT refuses, find the message here.

## Messages

| Message | Meaning | What to do |
| --- | --- | --- |
| `VALIDATION_FAILED` | Data broke a validator rule | The agent fixes it |
"""
CASES = """# ARSNT — Test Cases

Dec 4, 2026 · @Someone

Every ARSNT test case on real open data. Errors are in [ARSNT — Troubleshooting](https://claude.ai/artifact/VXCxMWY48BjV9Ks91Gynhq).

## At a glance

| Case | Last result |
| --- | --- |
| TC-01 PVT lab report | 4 of 4 |
"""


def exports(tmp_path, pictures=True):
    src = tmp_path / "src"
    (src / "images").mkdir(parents=True)
    (src / "user-guide.md").write_text(USER)
    (src / "developer-guide.md").write_text(DEV)
    (src / "troubleshooting.md").write_text(TROUBLE)
    (src / "test-cases.md").write_text(CASES)
    if pictures:
        for name in ("geo-qc-report-poro-permx-and-ntg-layer-maps.png", "a-review-session-7-steps.png"):
            (src / "images" / name).write_bytes(b"\x89PNG fake")
    return src


def test_pages_links_pictures_and_headings(tmp_path):
    out = tmp_path / "wiki"
    assert bw.main(["--src", str(exports(tmp_path)), "--out", str(out), "--version", "9.9.9"]) == 0
    names = sorted(p.name for p in out.iterdir())
    assert names == [".sources.json", "Developer-Guide-Overview.md", "Developer-Guide.md", "Home.md",
                     "Test-Cases-At-a-glance.md", "Test-Cases.md",
                     "Troubleshooting-Messages.md", "Troubleshooting.md", "User-Guide-Command-reference.md",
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
    assert side.index("User-Guide-Overview") < side.index("Developer-Guide-Overview") \
        < side.index("Troubleshooting-Messages") < side.index("Test-Cases-At-a-glance")
    # the third guide (#136): its own index page, its section, links to it from the others, and Home
    assert (out / "Troubleshooting.md").read_text().startswith("*Troubleshooting for ARSNT 9.9.9.*")
    assert (out / "User-Guide.md").read_text().startswith("*The User Guide for ARSNT 9.9.9.*")
    assert "VALIDATION_FAILED" in (out / "Troubleshooting-Messages.md").read_text()
    assert "](Troubleshooting)" in (out / "Developer-Guide-Overview.md").read_text()
    assert "[Troubleshooting](Troubleshooting)" in (out / "Home.md").read_text()
    # and the test cases, a fourth: its pages, its link to Troubleshooting, Home
    cases = (out / "Test-Cases.md").read_text()
    assert cases.startswith("*The test cases for ARSNT 9.9.9.*") and "](Troubleshooting)" in cases
    assert "TC-01 PVT lab report" in (out / "Test-Cases-At-a-glance.md").read_text()
    assert "[Test Cases](Test-Cases)" in (out / "Home.md").read_text()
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


def test_unchanged_pictures_are_reused_and_a_failed_build_keeps_the_previous(tmp_path, capsys):
    import json
    src, out = exports(tmp_path), tmp_path / "wiki"
    sources = {"Geo QC report: PORO, PERMX and NTG layer maps": {"kind": "image", "source": "blob/a", "rev": ""},
               "a review session · 7 steps": {"kind": "diagram", "source": "node/w", "rev": "pub 1"}}
    (src / "sources.json").write_text(json.dumps(sources))
    assert bw.main(["--src", str(src), "--out", str(out), "--version", "1.0.0"]) == 0
    manifest = json.loads((out / ".sources.json").read_text())
    assert manifest["a-review-session-7-steps.png"] == {"caption": "a review session · 7 steps", "kind": "diagram",
                                                        "source": "node/w", "rev": "pub 1"}

    for f in (src / "images").iterdir():                               # the next release: nothing fetched
        f.unlink()
    assert bw.main(["--src", str(src), "--out", str(out), "--version", "1.1.0"]) == 0
    assert "(2 unchanged, reused)" in capsys.readouterr().out
    assert (out / "images" / "a-review-session-7-steps.png").read_bytes() == b"\x89PNG fake"

    sources["a review session · 7 steps"]["rev"] = "pub 2"             # the diagram changed: fetch only it
    (src / "sources.json").write_text(json.dumps(sources))
    assert bw.main(["--src", str(src), "--out", str(out), "--version", "1.2.0"]) == 1
    err = capsys.readouterr().err
    assert "a-review-session-7-steps.png" in err and "geo-qc-report" not in err
    assert (out / "_Footer.md").read_text().startswith("ARSNT 1.1.0 ")   # the previous build, untouched
    assert not (tmp_path / "wiki.previous").exists()


def test_wiki_check_wants_docs_for_the_version(tmp_path):
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "release.sh").write_bytes((REPO / "tools" / "release.sh").read_bytes())
    run = lambda v: subprocess.run(["bash", "tools/release.sh", "wiki-check", v], cwd=tmp_path,
                                   capture_output=True, text=True)
    r = run("1.0.0")
    assert r.returncode == 1 and "publish the docs" in r.stderr
    (tmp_path / "docs" / "wiki").mkdir(parents=True)
    (tmp_path / "docs" / "wiki" / "_Footer.md").write_text("ARSNT 1.0.0 · published from the guides\n")
    assert run("1.0.0").returncode == 0
    r = run("1.1.0")
    assert r.returncode == 1 and "documentation of 1.0.0, not 1.1.0" in r.stderr
