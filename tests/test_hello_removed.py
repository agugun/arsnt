"""`arsnt hello` and `arsnt review approve-hello`, removed in 1.1.0 (#299): a message until 2.0.0 (#301)."""
import pytest

from arsnt.cli import main


@pytest.mark.parametrize("argv", [["hello"], ["hello", "--json"], ["hello", "--clean"], ["review", "approve-hello"],
                                  ["--config", "/nowhere/arsnt.toml", "hello"]])
def test_it_says_what_to_use_instead(argv, capsys):
    with pytest.raises(SystemExit) as e:
        main(argv)
    out = capsys.readouterr()
    assert e.value.code == 2 and out.out == ""
    assert "removed in ARSNT 1.1.0" in out.err
    assert "arsnt doctor" in out.err and "arsnt study init MyFirstStudy --sample spe1" in out.err


@pytest.mark.parametrize("argv, listed", [(["--help"], "doctor"), (["review", "--help"], "accept-init")])
def test_the_help_does_not_list_it(argv, listed, capsys):
    with pytest.raises(SystemExit) as e:
        main(argv)
    out = capsys.readouterr().out
    assert e.value.code == 0 and listed in out and "hello" not in out
