from datetime import datetime, timedelta

import pytest
from conftest import make_row
from sqlalchemy import select

from backend import flags
from backend.db import edits, tags

T = datetime(2026, 12, 29, 12)


def claim(value, rank="normal", **more):
    return {"mainsnak": {"snaktype": "value", "datavalue": {"value": value}}, "rank": rank, **more}


def at(lat, lon, globe="Q2", **more):
    return claim({"latitude": lat, "longitude": lon,
                  "globe": f"http://www.wikidata.org/entity/{globe}"}, **more)


def item(*places, labels=("en",), sitelinks=(), **claims):
    # Wikidata writes empty groups as [], not {}.
    return {"labels": {c: {} for c in labels} or [], "descriptions": [],
            "sitelinks": {s: {} for s in sitelinks} or [],
            "claims": {"P625": list(places), **claims} if places or claims else []}


DELHI, MUMBAI, NEAR_DELHI = (28.6, 77.2), (19.1, 72.9), (28.7, 77.2)


@pytest.mark.parametrize("old, new, action, trusted, expected", [
    (item(at(*DELHI)), item(at(*NEAR_DELHI)), "wbsetclaim-update", False, []),
    (item(at(*DELHI)), item(at(*MUMBAI)), "wbsetclaim-update", True, ["moved"]),
    # Adding a second place is not a move.
    (item(at(*DELHI)), item(at(*DELHI), at(*MUMBAI)), "wbsetclaim-create", False, []),
    (item(at(*DELHI)), item(), "wbremoveclaims-remove", False, ["coordinates-removed"]),
    (item(at(*DELHI, globe="Q405")), item(), "wbremoveclaims-remove", False, []),
    (item(labels=("en", "hi")), item(labels=("en",)), "wbsetlabel-remove", False, ["blanked"]),
    (item(sitelinks=("enwiki",)), item(), "wbsetsitelink-remove", False, ["sitelink-removed"]),
    (item(sitelinks=("enwiki",)), item(), "clientsitelink-remove", False, []),
    (item(at(*DELHI), sitelinks=("enwiki",)), item(labels=()), "wbmergeitems-to", False, []),
    (item(at(*DELHI)), {"redirect": "Q2"}, "wbcreateredirect", False, []),
    # An experienced editor's revert is a repair; anyone else's may not be.
    (item(at(*MUMBAI)), item(at(*DELHI)), "undo", True, []),
    (item(at(*MUMBAI)), item(at(*DELHI)), "undo", False, ["moved"]),
    (None, item(), "wbeditentity-create", False, []),
])
def test_comparing_versions(old, new, action, trusted, expected):
    assert flags.compare(old, new, action, trusted)[0] == expected


def test_distance_and_last_place():
    _, moved, _ = flags.compare(item(at(*DELHI)), item(at(*MUMBAI)), "x", False)
    assert 1100 < moved < 1200
    assert flags.compare(item(at(*DELHI)), item(), "x", False)[2] == DELHI
    assert flags.distance_km((0, 179.9), (0, -179.9)) < 25


def test_countries_come_from_current_statements():
    ended = claim({"id": "Q129286"}, qualifiers={"P582": []})
    assert flags.countries(item(P17=[ended, claim({"id": "Q668"})])) == ["Q668"]
    assert flags.countries(item(P27=[claim({"id": "Q668"}), claim({"id": "Q30"}, "preferred")])) == ["Q30"]
    # Every country is kept where an item names several.
    assert flags.countries(item(P17=[claim({"id": "Q1"}), claim({"id": "Q2"})])) == ["Q1", "Q2"]
    assert flags.countries(item()) == []


def stored_flags(engine):
    with engine.connect() as conn:
        return {r: flags.split(f) for r, f in conn.execute(select(edits.c.rev_id, edits.c.flags)) if f}


def undo(rev, user, undone, **more):
    return make_row(rev, f"/* undo:0||{rev - 1}|{undone} */", user=user, **{"ts": T, **more})


def test_third_revert_in_a_day_is_an_edit_war(store, engine):
    store.save([undo(1, "A", "B", ts=T - timedelta(hours=30)), undo(2, "A", "B"), undo(3, "B", "A")], [], None)
    store.save([undo(4, "A", "B"), make_row(5, ts=T), make_row(6, ts=T, item="Q2")], [], None)
    assert stored_flags(engine) == {4: ["edit-war"], 5: ["edit-war"]}


def test_undoing_yourself_is_not_an_edit_war(store, engine):
    store.save([undo(n, "A", "A") for n in range(1, 6)], [], None)
    assert stored_flags(engine) == {}


def test_bursts_are_only_flagged_for_new_accounts(store, engine):
    def many(start, kind, minutes):
        return [make_row(start + n, user=f"{kind}{minutes}", user_kind=kind, item=f"Q{start + n}",
                         ts=T + timedelta(minutes=minutes * n)) for n in range(22)]
    store.save(many(100, "new", 0)[:15], [], None)
    store.save([*many(100, "new", 0)[15:], *many(200, "registered", 0), *many(300, "new", 5)], [], None)
    assert set(stored_flags(engine)) == {120, 121}


def test_tags_follow_the_edit(store, engine):
    def stored():
        with engine.connect() as conn:
            return set(conn.execute(select(tags.c.tag)).scalars())
    row = make_row(1, "/* wbsetlabel-remove:1|hi */ x", countries=" Q668 Q30 ", flags=" blanked ")
    store.save([row], [], None)
    assert stored() == {"Q668", "Q30", "lang:hi", "flag:blanked", "flag:any"}
    store.update_details([{**row, "countries": None, "flags": None}])
    assert stored() == {"lang:hi"}
    store.delete_old(0, 0)
    assert stored() == set()
