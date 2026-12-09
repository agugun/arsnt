"""Volve from Equinor's share on Databricks (#271): `arsnt samples fetch volve volve-raw --databricks <profile>`.

Equinor shares the Volve data village on the Databricks Marketplace ("Volve Data Village"); a user's
**Get instant access** adds it to their workspace as the catalog equinor_asa_volve_data_village, whose volume
public.volve holds the files. ARSNT reads them with the user's own Databricks login (the Databricks CLI's profile),
through the Files API: no warehouse or cluster runs. Each file is checked against the sha256 ARSNT keeps
(volve_raw.json, VOLVE_FILES) before it's kept; nothing is hosted or redistributed by ARSNT.

Access can lapse without a sign: the Marketplace still says installed while the catalog is empty. Both that and a
missing catalog are told the same way: get instant access to the listing again."""
from __future__ import annotations

import configparser
import hashlib
import json
import os
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

CATALOG = "equinor_asa_volve_data_village"
VOLUME = f"/Volumes/{CATALOG}/public/volve"
# where each data set's files are in the volume (their paths in the catalog are relative to the data set's folder)
FOLDERS = {"volve-raw": "", "volve": "Reservoir_Model-Eclipse_model/Volve_sim_model_PPA-Eclipse Res Model"}
LISTING = "Volve Data Village"
ACCESS = (f"Equinor's Volve share isn't in this Databricks workspace, or your access to it lapsed. In the "
          f"workspace, open Marketplace, find Equinor's \"{LISTING}\" listing and choose Get instant access "
          "(again, if it says installed), then run this again.")
WORKERS = 4
TRIES = 3          # a download the Files API ends early (it can, with no error) or that differs is tried again


class AccessError(Exception):
    """The share isn't reachable with this login: the Marketplace step, or the login itself."""


def source(name: str, rel: str) -> str:
    """The file's path in the volume, from its path relative to the data set's folder."""
    folder = FOLDERS[name]
    return f"{folder}/{rel}" if folder else rel


class Volume:
    """Equinor's volume, read through the Databricks Files API with the CLI profile's login."""

    def __init__(self, profile: str):
        self.profile = profile
        if shutil.which("databricks") is None:
            raise AccessError("the Databricks CLI isn't installed: install it "
                              "(https://docs.databricks.com/dev-tools/cli/install.html), then log in with "
                              f"databricks auth login --profile {profile}")
        cfg = configparser.ConfigParser()
        cfg.read(os.environ.get("DATABRICKS_CONFIG_FILE") or Path.home() / ".databrickscfg")
        if profile not in cfg or not cfg[profile].get("host"):
            raise AccessError(f"no Databricks profile '{profile}' in ~/.databrickscfg: "
                              f"databricks auth login --profile {profile} (with your workspace's address)")
        self.host = cfg[profile]["host"].rstrip("/")
        self._token = self._login()

    def _login(self) -> str:
        r = subprocess.run(["databricks", "auth", "token", "-p", self.profile], capture_output=True, text=True)
        try:
            return json.loads(r.stdout)["access_token"]
        except (ValueError, KeyError):
            said = (r.stderr or r.stdout).strip()[:200]
            raise AccessError(f"the Databricks profile '{self.profile}' can't log in ({said}): "
                              f"databricks auth login --profile {self.profile}") from None

    def _open(self, api: str, path: str):
        url = f"{self.host}{api}{urllib.parse.quote(f'{VOLUME}/{path}'.rstrip('/'))}"
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {self._token}"})
        try:
            return urllib.request.urlopen(req, timeout=120)
        except urllib.error.HTTPError as e:
            said = e.read().decode(errors="replace")[:300]
            if e.code in (401,):
                raise AccessError(f"Databricks refused the login of profile '{self.profile}': "
                                  f"databricks auth login --profile {self.profile}") from None
            if e.code in (403, 404) and any(k in said for k in ("does not exist", "not found", "NOT_FOUND",
                                                                 "PERMISSION_DENIED", "no such")):
                raise FileNotFoundError(path) from None
            raise

    def check(self) -> None:
        """The volume is there: else the Marketplace step (a missing catalog, or one emptied by lapsed access)."""
        try:
            self._open("/api/2.0/fs/directories", "").close()
        except FileNotFoundError:
            raise AccessError(ACCESS) from None

    def read(self, path: str, out) -> None:
        with self._open("/api/2.0/fs/files", path) as r:
            shutil.copyfileobj(r, out, 1 << 20)


def fetch(d, base: Path, volume, say=print) -> dict:
    """Get the data set's (d, a catalog Dataset) missing or changed files from the volume, each checked against its
    sha256 before it's kept. A file cut short or that differs is tried again (TRIES); one that still is, is refused
    by name after the others are fetched."""
    from . import sha256
    name = d.name
    if name not in FOLDERS:
        raise ValueError(f"{name} isn't in Equinor's Volve share")
    volume.check()
    counts, refused, cut, absent = {"present": 0, "downloaded": 0}, [], [], []
    todo = []
    for f in d.files:
        dst = base / f.path
        if dst.is_file() and sha256(dst) == f.sha256:
            counts["present"] += 1
        else:
            todo.append(f)
    if todo:
        say(f"  {name}: {len(todo)} files, {sum(f.size for f in todo) / 1e6:.0f} MB from Equinor's share")

    def one(f):
        src = source(name, Path(f.path).relative_to(d.folder).as_posix())
        dst = base / f.path
        dst.parent.mkdir(parents=True, exist_ok=True)
        part = dst.with_name(dst.name + ".part")
        state = "absent"
        for _ in range(TRIES):
            h = _Hashing(open(part, "wb"), hashlib.sha256())
            try:
                with h.out:
                    volume.read(src, h)
            except FileNotFoundError:
                break
            except OSError:                      # the connection dropped mid-file: the same as a file cut short
                state = "cut"
                continue
            if h.h.hexdigest() == f.sha256:
                part.replace(dst)
                return "downloaded", src
            state = "cut" if f.size and h.n != f.size else "refused"
        part.unlink(missing_ok=True)
        return state, src

    with ThreadPoolExecutor(WORKERS) as pool:
        for state, src in pool.map(one, todo):
            if state == "downloaded":
                counts["downloaded"] += 1
            else:
                {"refused": refused, "cut": cut, "absent": absent}[state].append(src)
    if absent and len(absent) == len(todo) and not counts["downloaded"]:
        raise AccessError(ACCESS)               # an emptied share can still list its volume's root
    if refused or cut or absent:
        raise ValueError("; ".join(
            ([f"the download was cut short {TRIES} times, not kept (run the fetch again: the files fetched stay): "
              f"{', '.join(cut)}"] if cut else [])
            + ([f"Equinor's copy isn't the file ARSNT expects (sha256 differs), not kept: {', '.join(refused)}"]
             if refused else [])
            + ([f"not in Equinor's share: {', '.join(absent)}"] if absent else [])))
    return {"name": name, "status": ", ".join(f"{v} {k}" for k, v in counts.items() if v)}


class _Hashing:
    """A file that hashes what's written to it."""

    def __init__(self, out, h):
        self.out, self.h, self.n = out, h, 0

    def write(self, b):
        self.h.update(b)
        self.n += len(b)
        return self.out.write(b)

