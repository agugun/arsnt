"""ARSNT's sample data (#144): open data sets downloaded from their original sources, checked, and what ARSNT made
from them, rebuilt locally. `arsnt samples list | fetch | derive | where | verify`.

The samples folder is $ARSNT_SAMPLES, else ~/.local/share/arsnt/samples (under $XDG_DATA_HOME when set). Its layout:
  opm-tests/                 SPE1, SPE3, SPE9, SPE10, Norne (a sparse git checkout)
  production/norne/          Norne's monthly history (derived)
  volve/eclipse/ volve/raw/  Volve's deck and its data village extract (from Equinor's share on Databricks, #271,
                             or copied in by hand)
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import urllib.request
import zipfile
from pathlib import Path

from .catalog import BY_NAME, DATASETS, Dataset

REFERENCE = Path(__file__).with_name("reference.json")    # the derived files' digests: what derive must give
USER_AGENT = "arsnt-samples (https://github.com/agugun/arsnt)"


class SamplesError(Exception):
    pass


def root() -> Path:
    env = os.environ.get("ARSNT_SAMPLES")
    if env:
        return Path(env).expanduser()
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "arsnt" / "samples"


def dataset(name: str) -> Dataset:
    if name not in BY_NAME:
        raise SamplesError(f"no sample data set '{name}': {', '.join(BY_NAME)}")
    return BY_NAME[name]


def path(name: str | None = None, base: Path | None = None) -> Path:
    """The folder of a data set (or the samples folder)."""
    base = base or root()
    return base if name is None else base / dataset(name).folder


def env(base: Path | None = None) -> dict[str, str]:
    """The variables the testing/ scripts read, pointing at the samples folder."""
    b = base or root()
    return {"ARSNT_SAMPLES": str(b), "OPM_TESTS": str(b / "opm-tests"), "OPM_TESTS_DIR": str(b / "opm-tests"),
            "NORNE": str(b / "opm-tests/norne"), "SAMPLES": str(b),
            "NORNE_HISTORY": str(b / "production/norne"),
            "VOLVE_DECK": str(b / "volve/eclipse/VOLVE_2016.DATA"), "VOLVE_RAW": str(b / "volve/raw")}


# ------------------------------------------------------------------ digests
def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def digest(p: Path) -> str:
    """sha256 of the file; for a workbook, of its cells (a saved .xlsx differs byte for byte each time: its zip
    entries and properties carry the time it was written)."""
    if p.suffix.lower() != ".xlsx":
        return sha256(p)
    from openpyxl import load_workbook
    wb = load_workbook(p)
    cells = {ws.title: [[None if v is None else repr(v) for v in row] for row in ws.iter_rows(values_only=True)]
             for ws in wb.worksheets}
    return "cells:" + hashlib.sha256(json.dumps(cells, sort_keys=True).encode()).hexdigest()


def reference() -> dict[str, str]:
    return json.loads(REFERENCE.read_text()) if REFERENCE.is_file() else {}


# ------------------------------------------------------------------ fetch
def _download(url: str, dst: Path, want: str) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    part = dst.with_name(dst.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=120) as r, open(part, "wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)
    got = sha256(part)
    if got != want:
        part.unlink()
        raise SamplesError(f"{url}: sha256 {got[:12]}..., expected {want[:12]}...: not kept (the source changed, "
                           f"or the download was cut)")
    part.replace(dst)


def _candidates(src: Path, rel: str, d: Dataset):
    """Where a file may be in a local copy: the samples layout, the data library (subsurface-data-sample/,
    open-data/), or, for Volve, the data village's model folder itself."""
    yield src / rel
    yield src / "subsurface-data-sample" / rel
    if rel.startswith("opm-tests/"):
        yield src / "open-data" / rel
        yield src / rel.removeprefix("opm-tests/")
    yield src / Path(rel).relative_to(d.folder) if rel.startswith(d.folder + "/") else src / rel
    yield src / Path(rel).name


def _from_zip(src: Path, rel: str) -> bytes | None:
    with zipfile.ZipFile(src) as z:
        for n in z.namelist():
            if Path(n).name == Path(rel).name:
                return z.read(n)
    return None


def _copy_in(src: Path, d: Dataset, f, base: Path) -> str:
    dst = base / f.path
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_file() and src.suffix.lower() == ".zip":
        data = _from_zip(src, f.path)
        if data is None:
            raise SamplesError(f"{Path(f.path).name} isn't in {src}")
        if hashlib.sha256(data).hexdigest() != f.sha256:
            raise SamplesError(f"{Path(f.path).name} in {src} isn't the file ARSNT expects (sha256 differs)")
        dst.write_bytes(data)
        return "copied"
    for c in _candidates(src, f.path, d):
        if c.is_file():
            if sha256(c) != f.sha256:
                raise SamplesError(f"{c} isn't the file ARSNT expects (sha256 differs)")
            if c.resolve() != dst.resolve():
                shutil.copy2(c, dst)
            return "copied"
    raise SamplesError(f"{Path(f.path).name} isn't in {src}")


def _git_fetch(d: Dataset, base: Path, src: Path | None, paths: list[str] | None = None) -> str:
    """The git data set at its commit: its sparse folders, or with paths (relative to it) only those files (#273)."""
    g = d.git
    dst = base / d.folder
    if src is not None:
        for c in (src / "opm-tests", src / "open-data/opm-tests", src):
            if paths and all((c / p).is_file() for p in paths):
                for p in paths:
                    if (dst / p).resolve() != (c / p).resolve():
                        (dst / p).parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy(c / p, dst / p)
                return "copied"
            if all((c / s).is_dir() for s in g["sparse"]):
                for s in g["sparse"]:
                    if (dst / s).resolve() != (c / s).resolve():
                        shutil.copytree(c / s, dst / s, dirs_exist_ok=True)
                return "copied"
        raise SamplesError(f"no opm-tests folders ({', '.join(g['sparse'])}) in {src}")
    old = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "arsnt/open-data/opm-tests"
    if not dst.exists() and old.is_dir() and not old.is_symlink():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(old), str(dst))         # before 0.6.0, tools/fetch_open_data.sh put it there
        old.symlink_to(dst)
    run = lambda *a: subprocess.run(["git", "-C", str(dst), *a], check=True, capture_output=True, text=True)
    if (dst / ".git").is_dir():
        head = subprocess.run(["git", "-C", str(dst), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        if head == g["commit"] and (all((dst / p).is_file() for p in paths) if paths else
                                    all((dst / s).is_dir() for s in g["sparse"])):
            return "present"                    # else a folder was added to the checkout (spe3, spe10: #267)
    else:
        dst.mkdir(parents=True, exist_ok=True)
        run("init", "-q")
        run("remote", "add", "origin", g["url"])
    if paths:   # only these files (#273), beside whatever the checkout already holds: a file pattern each
        old = []
        if (dst / ".git/info/sparse-checkout").is_file():
            cone = subprocess.run(["git", "-C", str(dst), "config", "--get", "core.sparseCheckoutCone"],
                                  capture_output=True, text=True).stdout.strip() == "true"
            listed = subprocess.run(["git", "-C", str(dst), "sparse-checkout", "list"], capture_output=True,
                                    text=True).stdout.split()
            old = [f"/{x.strip('/')}/" for x in listed] if cone else listed
        run("sparse-checkout", "set", "--no-cone", *sorted(set(old) | {f"/{p}" for p in paths}))
    else:
        run("sparse-checkout", "set", *g["sparse"])
    run("fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", g["commit"])
    run("-c", "advice.detachedHead=false", "checkout", "-q", "FETCH_HEAD")
    return "downloaded"


def _unzip(d: Dataset, base: Path) -> None:
    for arc, folder in d.unzip.items():
        target = base / folder
        if target.is_dir() and any(target.iterdir()):
            continue
        with zipfile.ZipFile(base / arc) as z:
            z.extractall(base / folder)


def fetch(name: str, base: Path | None = None, src: Path | None = None, say=print,
          paths: list[str] | None = None, databricks=None) -> dict:
    """Get one data set into the samples folder: from its source, or from a local copy (src). Files already there
    and correct are kept. paths: of a git data set, only these files (relative to it: a sample's, #273).
    databricks: for volve and volve-raw, Equinor's share read with this Databricks CLI profile (#271), or a
    stand-in volume (the tests)."""
    base = base or root()
    d = dataset(name)
    if databricks is not None:
        from . import databricks as DB
        if name not in DB.FOLDERS:
            raise SamplesError(f"--databricks is for {' and '.join(DB.FOLDERS)} (Equinor's Volve share), not {name}")
        try:
            vol = DB.Volume(databricks) if isinstance(databricks, str) else databricks
            return DB.fetch(d, base, vol, say)
        except (DB.AccessError, ValueError) as e:
            raise SamplesError(f"{name}: {e}") from None
    if d.kind == "derived":
        return {"name": name, "status": "derived: run arsnt samples derive"}
    if d.kind == "git":
        st = _git_fetch(d, base, src, paths)
        want = [f for f in d.files if not paths or f.path.split("/", 1)[1] in paths]
        bad = [f.path for f in want if not (base / f.path).is_file() or sha256(base / f.path) != f.sha256]
        bad += [p for p in paths or [] if not (base / d.folder / p).is_file()]
        if bad:
            raise SamplesError(f"opm-tests: {', '.join(bad)} not as expected")
        return {"name": name, "status": st}
    if d.kind == "manual" and src is None:
        missing = [f for f in d.files if not (base / f.path).is_file()]
        if missing:
            raise SamplesError(f"{name} needs your Databricks login or a copy you have. {d.note}")
    counts = {"present": 0, "downloaded": 0, "copied": 0}
    for f in d.files:
        dst = base / f.path
        if dst.is_file() and sha256(dst) == f.sha256:
            counts["present"] += 1
            continue
        if src is not None:
            counts[_copy_in(src, d, f, base)] += 1
        else:
            say(f"  downloading {f.url} ({f.size / 1e6:.1f} MB)")
            _download(f.url, dst, f.sha256)
            counts["downloaded"] += 1
    _unzip(d, base)
    return {"name": name, "status": ", ".join(f"{v} {k}" for k, v in counts.items() if v)}


# ------------------------------------------------------------------ derive and verify
def derive(name: str, base: Path | None = None) -> dict:
    from .derived import DERIVE
    base = base or root()
    d = dataset(name)
    if name not in DERIVE:
        return {"name": name, "files": []}
    for need in (name,) * (d.kind != "derived") + d.needs:
        n = dataset(need)
        missing = [f.path for f in n.files if not (base / f.path).is_file()]
        if missing or (n.derived and need != name and any(not (base / p).is_file() for p in n.derived)):
            raise SamplesError(f"{name} needs {need}: arsnt samples fetch {need}"
                               + (" (and derive)" if n.derived and need != name else ""))
    files = DERIVE[name](base)
    ref = reference()
    differ = [str(p.relative_to(base)) for p in files if str(p.relative_to(base)) in ref
              and digest(p) != ref[str(p.relative_to(base))]]
    return {"name": name, "files": [str(p.relative_to(base)) for p in files], "differ": differ}


def missing(name: str, base: Path | None = None) -> list[str]:
    """The data set's files that aren't there (a quick look: no checksums; verify checks them)."""
    base = base or root()
    d = dataset(name)
    return [r for r in (*(f.path for f in d.files), *d.derived) if not (base / r).is_file()]


def status(name: str, base: Path | None = None) -> dict:
    """What is there: each file present, missing, or not as expected."""
    base = base or root()
    d = dataset(name)
    ref = reference()
    out = {"name": name, "missing": [], "changed": [], "ok": 0}
    for f in d.files:
        p = base / f.path
        if not p.is_file():
            out["missing"].append(f.path)
        elif sha256(p) != f.sha256:
            out["changed"].append(f.path)
        else:
            out["ok"] += 1
    for rel in d.derived:
        p = base / rel
        if not p.is_file():
            out["missing"].append(rel)
        elif rel in ref and digest(p) != ref[rel]:
            out["changed"].append(rel)
        else:
            out["ok"] += 1
    if d.kind == "git" and (base / d.folder / ".git").is_dir():
        head = subprocess.run(["git", "-C", str(base / d.folder), "rev-parse", "HEAD"], capture_output=True,
                              text=True).stdout.strip()
        if head != d.git["commit"]:
            out["changed"].append(f"{d.folder} at commit {head[:10]}, not {d.git['commit'][:10]}")
        # a file edited (or deleted) after the checkout, not only a different commit (#272); new files don't count:
        # a case copies only the files its deck reads
        edits = subprocess.run(["git", "-C", str(base / d.folder), "status", "--porcelain", "--untracked-files=no",
                                "--", *d.git.get("sparse", [])], capture_output=True, text=True).stdout.splitlines()
        out["changed"] += [f"{d.folder}/{e[3:]} edited after the checkout" for e in edits if e.strip()]
    out["state"] = ("complete" if not out["missing"] and not out["changed"] else
                    "changed" if out["changed"] else "missing" if not out["ok"] else "partial")
    return out


def all_names() -> list[str]:
    return [d.name for d in DATASETS]


def order(names: list[str]) -> list[str]:
    """Data sets in an order where each comes after those it needs."""
    done: list[str] = []

    def visit(n):
        for m in dataset(n).needs:
            visit(m)
        if n not in done:
            done.append(n)
    for n in names:
        visit(n)
    return done
