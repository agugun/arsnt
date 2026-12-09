"""#240, #267: the study skill knows the sample data: listing, fetching (with --derive) and starting the Norne sample
study, with commands that exist as written."""
import argparse
from pathlib import Path

import pytest

from arsnt import cli
from arsnt.samples.catalog import BY_NAME
from arsnt.samples.studies import SAMPLE_STUDIES

SKILL = Path(cli.__file__).parent / "skills" / "study" / "SKILL.md"


def section(text, title):
    return text.split(f"## {title}\n", 1)[1].split("\n## ", 1)[0]


SAMPLES = " ".join(section(SKILL.read_text(), "Learn with the samples").split())      # unwrapped


class Parsed(Exception):
    pass


def parse(argv, monkeypatch):
    """What arsnt's own parser makes of argv (SystemExit 2 if it doesn't know it); nothing runs."""
    real = argparse.ArgumentParser.parse_args

    def stop(self, args=None, namespace=None):
        raise Parsed(real(self, args, namespace))
    monkeypatch.setattr(argparse.ArgumentParser, "parse_args", stop)
    with pytest.raises(Parsed) as e:
        cli.main(argv)
    return e.value.args[0]


def test_the_skill_names_the_sample_commands():
    for cmd in ("arsnt samples list", "arsnt samples list -v", "arsnt samples fetch <names> --derive",
                "arsnt samples verify", "--from", "arsnt study init <name> --sample norne", "arsnt data from-deck <name> NORNE_ATW2013.DATA"):
        assert cmd in SAMPLES, cmd
    assert "Never accept or approve for them" in SAMPLES                          # it stops at the decisions
    assert "approve" in SAMPLES and "initial state" in SAMPLES
    assert "sample" in SKILL.read_text().split("---")[1]                          # and its description says so


def test_the_data_sets_it_names_are_the_sample_studies():
    assert list(SAMPLE_STUDIES) == ["spe1", "spe9", "norne", "spe10"]            # #273; #267: Troll West gone
    for k, s in SAMPLE_STUDIES.items():
        assert all(n in BY_NAME for n in s["needs"]) and k.upper() in SAMPLES.upper(), k    # it names each one
    assert "arsnt samples studies" in SAMPLES and "--sample` alone starts SPE1" in SAMPLES
    assert "volve" in BY_NAME and "volve-raw" in BY_NAME and "`volve-raw`" in SAMPLES
    assert "Troll West study is gone" in SAMPLES


@pytest.mark.parametrize("argv", [
    ["samples", "list"], ["samples", "list", "-v"], ["samples", "verify"],
    ["samples", "fetch", "opm-tests", "norne-history", "--derive"],
    ["samples", "fetch", "volve", "--from", "/media/usb/volve.zip"],
    ["study", "init", "NORNE", "--sample", "norne"],
    ["data", "from-deck", "NORNE", "NORNE_ATW2013.DATA", "--complete"],
], ids=lambda a: " ".join(a[:2]) + (" " + a[-1] if a[-1].startswith("-") else ""))
def test_the_commands_exist(argv, monkeypatch):
    args = parse(argv, monkeypatch)
    assert args.fn is not None
    if "--sample" in argv:
        assert args.sample in SAMPLE_STUDIES
