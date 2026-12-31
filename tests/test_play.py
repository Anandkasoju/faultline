import runpy
from pathlib import Path

PLAY = Path(__file__).parents[1] / "docs" / "play"
make = runpy.run_path(str(PLAY / "make.py"))


def test_published_game_matches_the_dashboard():
    assert (PLAY / "index.html").read_text() == make["build"]()


def test_each_round_has_one_recall_and_no_repeats():
    rounds = make["rounds"](make["alerts"]())
    assert len(rounds) == 20
    for r in rounds:
        assert [bool(c["recall"]) for c in r["cards"]] == [r["answer"] == 0, r["answer"] == 1]
        assert all(len(c["quotes"]) == 2 for c in r["cards"])
    shown = [c["vehicle"] for r in rounds for c in r["cards"]]
    assert len(shown) == len(set(shown))
