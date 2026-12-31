"""Every deck asks for the field vectors ARSNT reads from a run (#362): a deck read from another keeps that deck's
SUMMARY, which may lack them (SPE1's asks for no FOPT), so the reports had nothing to show."""
from arsnt.core import db
from arsnt.deck.render import BALANCE_VECTORS, DEFAULT_SUMMARY, READ_VECTORS, summary_lines


def _asked(lines: list[str]) -> list[str]:
    """The keywords a SUMMARY section's lines ask for, in order."""
    return [ln.split("\n")[0].strip() for ln in lines if ln and not ln.startswith("--")]


def test_a_source_summary_is_kept_and_completed():
    kept = [{"keyword": "FOPR", "raw_text": "FOPR\n"}, {"keyword": "WGOR", "raw_text": "WGOR\n 'PROD' /\n"},
            {"keyword": "fopt", "raw_text": "fopt\n"}]                 # keywords in any case are asked for
    lines = summary_lines({"summary_passthrough": kept})
    assert lines[:3] == ["FOPR", "WGOR\n 'PROD' /", "fopt"]               # the source's, as it had them
    added = _asked(lines[3:])
    assert added == [v for v in READ_VECTORS + BALANCE_VECTORS if v not in ("FOPR", "FOPT")]
    assert "-- the field vectors ARSNT reads from a run (#362)" in lines


def test_a_summary_asking_for_them_all_gets_nothing_added():
    wanted = [*READ_VECTORS, *BALANCE_VECTORS, "WBHP"]
    lines = summary_lines({"summary": wanted})
    assert _asked(lines) == wanted and not any(ln.startswith("--") for ln in lines)


def test_the_default_summary_gets_what_it_lacks():
    asked = _asked(summary_lines({}))
    assert set(READ_VECTORS) <= set(asked) and asked[:len(DEFAULT_SUMMARY)] == DEFAULT_SUMMARY
    assert len(asked) == len(set(asked))                                    # nothing asked for twice


def test_the_readers_read_only_what_every_deck_asks_for():
    from arsnt.forecast import scenarios
    from arsnt.reports import study_report
    assert set(study_report.END_VECTORS) <= set(READ_VECTORS)
    assert scenarios.FIELD_VECTORS is READ_VECTORS


def test_spe1s_run_has_them(cfg, spe1_run):
    """SPE1's SUMMARY asks for FOPR, FGOR, BPR and well vectors only: its run now has the totals too."""
    con = db.connect(cfg.database)
    stored = {r[0] for r in con.execute("SELECT DISTINCT vector FROM results WHERE run_id = ?", (spe1_run,))}
    assert set(READ_VECTORS) <= stored, set(READ_VECTORS) - stored
    deck = con.execute("SELECT f.path FROM runs r JOIN decks d ON d.id = r.deck_id JOIN files f ON f.id = d.deck_file_id "
                       "WHERE r.id = ?", (spe1_run,)).fetchone()[0]
    text = open(deck).read()
    assert "WGOR\n 'PROD' /" in text                                        # the source's own keywords, kept


def test_the_added_vectors_arent_a_difference_from_the_source(cfg, spe1, spe1_deck):
    """Compared with its source deck, SPE1's rebuilt deck differs only by what ARSNT added, which only changes what
    is written: no difference (#362)."""
    from arsnt.core import studies
    from arsnt.data import deck_source
    con = db.connect(cfg.database)
    studies.complete_task(con, spe1["study"], "deck", {"deck_id": spe1_deck}, cfg=cfg)   # its initial state accepted
    c = deck_source.compare_with_source(cfg, con, spe1["study"], deck_only=True)
    assert c["deck"]["passed"], c["spoken_summary"]
    sched = next(s for s in c["deck"]["sections"] if "output_only_differences" in s)
    assert {"FOPT", "FGPT", "FOIP"} <= set(sched["output_only_differences"]), sched


def test_a_scenarios_new_wells_join_the_well_lists():
    """A kept SUMMARY naming its wells one by one names a forecast scenario's new wells too (#363); one asking for all
    wells or a pattern has them already, and field keywords name no wells."""
    kept = [{"keyword": "WBHP", "raw_text": "WBHP\n  'INJ'\n  'PROD'\n/\n"},
            {"keyword": "WOPR", "raw_text": "WOPR\n 'INJ' 'PROD' /\n"},
            {"keyword": "WWCT", "raw_text": "WWCT\n/\n"},
            {"keyword": "WGOR", "raw_text": "WGOR\n 'P*' /\n"},
            {"keyword": "FOPR", "raw_text": "FOPR\n"}]
    lines = summary_lines({"summary_passthrough": kept, "new_wells": ["NEWP"]})
    assert lines[:5] == ["WBHP\n  'INJ'\n  'PROD'\n  'NEWP'\n/", "WOPR\n 'INJ' 'PROD'   'NEWP'\n/", "WWCT\n/",
                         "WGOR\n 'P*' /", "FOPR"]
    assert summary_lines({"summary_passthrough": kept})[:2] == ["WBHP\n  'INJ'\n  'PROD'\n/", "WOPR\n 'INJ' 'PROD' /"]
