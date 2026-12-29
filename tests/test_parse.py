import pytest
from conftest import make_event

from backend.parse import find_languages, find_revert, find_reverted_user, find_tool, parse_event, user_kind


def test_edit_fields():
    kind, row = parse_event(make_event(
        5, "/* wbsetclaim-create:2||1 */ [[Property:P625]]: 1, 2", patrolled=False))
    assert kind == "edit"
    assert (row["action"], row["property"], row["size_diff"]) == ("wbsetclaim-create", "P625", 5)
    assert row["patrolled"] is False


@pytest.mark.parametrize("change", [
    {"meta": {"domain": "canary"}}, {"wiki": "enwiki"}, {"namespace": 146}, {"type": "categorize"},
])
def test_ignored_events(change):
    assert parse_event(make_event(**change)) is None


def test_new_item_has_no_old_length():
    _, row = parse_event(make_event(type="new", length={"old": None, "new": 90}))
    assert row["is_new_item"] and row["size_diff"] == 90


def test_patrol_log():
    event = make_event(type="log", log_type="patrol", log_params={"curid": "2587466870", "auto": 0})
    assert parse_event(event) == ("patrol", 2587466870)


@pytest.mark.parametrize("comment, expected", [
    ("/* undo:0||2588270765|Vicarage */", ("undo", 2588270765)),
    ("/* restore:0||123|Bob */", ("restore", 123)),
    ("Reverted edits by [[Special:Contributions/~2026-65729-74|~2026-65729-74]] "
     "([[User talk:~2026-65729-74|talk]]) to last revision by [[:User:A|A]]",
     ("rollback", "~2026-65729-74")),
    ("/* wbsetlabel-set:1|en */ undo", None),
])
def test_reverts(comment, expected):
    assert find_revert(comment) == expected


@pytest.mark.parametrize("comment, expected", [
    ("x, [[:toollabs:quickstatements/#/batch/303085|batch #303085]]", ("quickstatements", "303085")),
    ("x ([[:toollabs:editgroups/b/OR/abc123|details]])", ("OR", "abc123")),
    ("x [[:toollabs:mix-n-match|y]]", ("mix-n-match", None)),
    ("x [[:toollabs:qs-dev/batch/94135|batch #94135]]", ("qs-dev", "94135")),
    ("x ([[:toollabs:editgroups/b/wikibase-cli/d4e0/|details]])", ("wikibase-cli", "d4e0")),
    ("plain", (None, None)),
])
def test_tools(comment, expected):
    assert find_tool(comment) == expected


def test_user_kinds():
    assert user_kind("X", True, 1) == "bot"
    assert user_kind("~2026-1", False, None) == "temp"
    assert user_kind("X", False, 49) == "new"
    assert user_kind("X", False, None) == "registered"


@pytest.mark.parametrize("comment, expected", [
    ("/* wbsetlabel-set:1|en */ x", ["en"]),
    ("/* wbsetlabeldescriptionaliases:3|zh-hant */ x", ["zh-hant"]),
    ("/* wbeditentity-update-languages-short:0||en, nl, pt-br */ x", ["en", "nl", "pt-br"]),
    ("/* wbeditentity-update-languages-and-other-short:0||hi */", ["hi"]),
    ("/* wbsetsitelink-add:1|enwiki */ x", []),
    ("/* wbeditentity-update-languages:0||55 */ x", []),
])
def test_languages(comment, expected):
    assert find_languages(comment) == expected


def test_long_language_lists_fit_the_column():
    codes = [f"x{a}{b}" for a in "abcdefghij" for b in "abcdefghij"]
    found = find_languages(f"/* wbeditentity-update-languages-short:0||{', '.join(codes)} */")
    assert found == codes[:len(found)] and len(" ".join(found)) <= 250


def test_reverted_users():
    assert find_reverted_user("/* undo:0||5|Some_User */ why") == "Some User"
    assert find_reverted_user("/* restore:0||5|A */") is None
