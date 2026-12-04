"""A refusal no command catches itself is one line on stderr and exit 2, not a traceback (#133): `arsnt results open`
for a deck or run the workspace doesn't have."""
import pytest


@pytest.mark.parametrize("argv, said", [(["results", "open", "--deck", "999", "--init"], "deck 999 not found"),
                                        (["results", "open", "--run", "999"], "999")])
def test_a_missing_deck_or_run_is_one_line(cfg, tmp_path, capsys, argv, said):
    from arsnt.cli import main
    toml = tmp_path / "arsnt.toml"
    toml.write_text(f'[paths]\ndatabase = "{cfg.database}"\nfile_store = "{cfg.file_store}"\n')
    with pytest.raises(SystemExit) as e:
        main(["--config", str(toml), *argv])
    out = capsys.readouterr()
    assert e.value.code == 2
    lines = [x for x in (out.err + out.out).strip().splitlines() if x.strip()]
    assert len(lines) == 1 and said in lines[0] and "Traceback" not in out.err, (out.out, out.err)
