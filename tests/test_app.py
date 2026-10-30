import re

from conftest import create_house, participant_tokens, payload, solve, submit

PAPER_ROOMS = ["Room 1", "Room 2", "Room 3"]
PAPER_PEOPLE = ["Alice", "Bob", "Charlie"]
PAPER_BIDS = {
    "Alice": [300, 400, 300],
    "Bob": [300, 700, 0],
    "Charlie": [300, 100, 600],
}


def text(html):
    """Collapse whitespace so copy checks don't depend on template line breaks."""
    return " ".join(html.split())


def paper_house(client, rule="maximin"):
    admin = create_house(client, "Paper house", 1000, PAPER_ROOMS, PAPER_PEOPLE, rule)
    tokens = dict(zip(PAPER_PEOPLE, participant_tokens(client, admin)))
    return admin, tokens


def test_more_people_than_rooms_rejected(client):
    r = client.post(
        "/houses",
        data={"name": "Crowded", "total_rent": "1000",
              "rooms": ["A", "B"], "people": ["x", "y", "z"], "rule": "maximin"},
    )
    assert r.status_code == 400
    assert "Room-sharing is not supported yet" in r.text


def test_bid_below_floor_rejected_server_side(client):
    admin, tokens = paper_house(client)
    # 3 people, 3 rooms, rent 1000 -> floor is exactly 1000.
    r = submit(client, tokens["Alice"], [300, 300, 300], follow=False)
    assert r.status_code == 400
    assert "below the minimum" in r.text
    assert "$1,000" in r.text

    r = submit(client, tokens["Alice"], [-50, 600, 500], follow=False)
    assert r.status_code == 400
    assert "zero or more" in r.text

    # Nothing was stored.
    assert "Submitted" not in client.get(f"/h/{admin}").text

    # And exactly the floor is accepted.
    r = submit(client, tokens["Alice"], [300, 400, 300], follow=False)
    assert r.status_code == 303


def test_compute_refused_until_all_submitted(client):
    admin, tokens = paper_house(client)
    submit(client, tokens["Alice"], PAPER_BIDS["Alice"])
    submit(client, tokens["Bob"], PAPER_BIDS["Bob"])

    r = solve(client, admin)
    assert r.status_code == 400
    assert "Charlie" in r.text
    assert payload(admin, "maximin") is None
    assert "disabled" in client.get(f"/h/{admin}").text

    submit(client, tokens["Charlie"], PAPER_BIDS["Charlie"])
    r = solve(client, admin)
    assert r.status_code == 303
    assert r.headers["location"].endswith(f"/r/{admin}")


def test_paper_table1_both_rules(client):
    admin, tokens = paper_house(client, rule="maximin")
    for name, bids in PAPER_BIDS.items():
        submit(client, tokens[name], bids)

    assert solve(client, admin).status_code == 303
    mm = payload(admin, "maximin")
    assert mm["assignment"] == {"Alice": "Room 1", "Bob": "Room 2", "Charlie": "Room 3"}
    rents = [round(r["rent"], 6) for r in mm["rows"]]
    assert rents == [100, 500, 400]
    assert mm["leftover"] == []
    assert abs(mm["rent_sum"] - 1000) < 1e-6

    # "Also compute with lexislack"
    assert solve(client, admin, rule="lexislack").status_code == 303
    ls = payload(admin, "lexislack")
    rents = [round(r["rent"], 6) for r in ls["rows"]]
    assert rents == [200, 450, 350]
    assert abs(ls["min_slack"] - 150) < 1e-6

    html = client.get(f"/r/{admin}").text
    for s in ("$100", "$500", "$400", "$200", "$450", "$350", "$1,000"):
        assert s in html
    assert "shift by up to $150 in total" in html
    assert "exactly indifferent" in html  # maximin has min_slack 0 here
    # Both rules side by side in one table.
    assert html.count("<table") == 1
    assert "Maximin rent" in html and "Lexislack rent" in html


def test_five_people_six_rooms(client):
    rooms = [f"R{i}" for i in range(1, 7)]
    people = ["P1", "P2", "P3", "P4", "P5"]
    # rent 6000, 5 people, 6 rooms -> floor 6960. R6 is nobody's favourite.
    bids = [
        [1500, 1200, 1100, 1000, 1200, 960],
        [1000, 1600, 1200, 1100, 1100, 1000],
        [1100, 1000, 1700, 1200, 1000, 1000],
        [1200, 1100, 1000, 1800, 1000, 900],
        [1000, 1100, 1100, 1000, 1900, 900],
    ]
    admin = create_house(client, "Six rooms", 6000, rooms, people, "lexislack")
    tokens = participant_tokens(client, admin)
    for tok, row in zip(tokens, bids):
        assert submit(client, tok, row, follow=False).status_code == 303

    assert solve(client, admin).status_code == 303
    assert solve(client, admin, rule="maximin").status_code == 303

    for rule in ("lexislack", "maximin"):
        p = payload(admin, rule)
        assert len(p["leftover"]) == 1
        assert p["leftover"] == ["R6"]
        assert len(p["occupied"]) == 5
        assert abs(sum(p["prices"].values()) - 6000) < 1e-6
        assert abs(p["rent_sum"] - 6000) < 1e-6
        assert all(s["slack"] >= -1e-6 for s in p["slacks"])

    html = client.get(f"/r/{admin}").text
    assert "Shared space (no rent)" in html and "R6" in html


def test_token_never_exposes_other_bids(client):
    admin, tokens = paper_house(client)
    bids = {
        "Alice": ["311.37", "422.41", "266.22"],
        "Bob": ["744.13", "127.94", "127.93"],
        "Charlie": ["155.55", "275.25", "569.20"],
    }
    for name, row in bids.items():
        assert submit(client, tokens[name], row, follow=False).status_code == 303

    others = {n: v for n, v in bids.items() if n != "Bob"}
    for view in ("", "?edit=1"):
        html = client.get(f"/b/{tokens['Bob']}{view}").text
        assert "744.13" in html
        for row in others.values():
            for v in row:
                assert v not in html

    # Still nothing leaks once the split is computed, on either page.
    solve(client, admin)
    for html in (client.get(f"/b/{tokens['Bob']}").text, client.get(f"/r/{admin}").text):
        for row in bids.values():
            for v in row:
                assert v not in html


def test_edit_overwrites_previous_submission(client):
    admin, tokens = paper_house(client)
    submit(client, tokens["Alice"], [300, 400, 300])
    submit(client, tokens["Alice"], [500, 250, 250])
    html = client.get(f"/b/{tokens['Alice']}").text
    assert "$500" in html and "$250" in html and "$400" not in html

    from app import db
    from app.models import Bid, Participant
    with db.SessionLocal() as s:
        p = s.query(Participant).filter_by(token=tokens["Alice"]).one()
        assert sorted(b.value for b in s.query(Bid).filter_by(participant_id=p.id)) == [250, 250, 500]


def test_reopen_clears_results_and_allows_edits(client):
    admin, tokens = paper_house(client)
    for name, bids in PAPER_BIDS.items():
        submit(client, tokens[name], bids)
    solve(client, admin)
    assert payload(admin, "maximin") is not None

    # While solved, bids are frozen and the bid page shows the personal result.
    assert submit(client, tokens["Bob"], [300, 700, 0], follow=False).status_code == 400
    html = client.get(f"/b/{tokens['Bob']}").text
    assert "Your room" in html and "Room 2" in html and "$500" in html

    r = client.post(f"/h/{admin}/reopen", follow_redirects=False)
    assert r.status_code == 303
    assert payload(admin, "maximin") is None
    assert "No results yet" in client.get(f"/r/{admin}").text
    assert submit(client, tokens["Bob"], [300, 700, 0], follow=False).status_code == 303


def test_unknown_tokens_are_404(client):
    assert client.get("/h/nope").status_code == 404
    assert client.get("/b/nope").status_code == 404
    assert client.get("/r/nope").status_code == 404
    assert "No house" in client.get("/h/nope").text


def test_one_compute_produces_both_rules(client):
    admin, tokens = paper_house(client, rule="maximin")
    for name, bids in PAPER_BIDS.items():
        submit(client, tokens[name], bids)

    # A single click on "Compute the split" fills in both rules.
    assert solve(client, admin).status_code == 303
    assert [round(r["rent"], 6) for r in payload(admin, "maximin")["rows"]] == [100, 500, 400]
    assert [round(r["rent"], 6) for r in payload(admin, "lexislack")["rows"]] == [200, 450, 350]

    html = client.get(f"/r/{admin}").text
    assert 'data-show="maximin"' in html and 'data-show="lexislack"' in html
    assert 'data-show="both"' in html
    assert 'id="results-panel" data-default="maximin"' in html
    assert "rule_toggle.js" in html
    # Admin no longer offers a second compute; both are already there.
    assert "Also compute with" not in client.get(f"/h/{admin}").text


def test_rule_switch_changes_default_view_and_personal_result(client):
    admin, tokens = paper_house(client, rule="maximin")
    for name, bids in PAPER_BIDS.items():
        submit(client, tokens[name], bids)
    solve(client, admin)

    # Bob pays 500 under maximin.
    assert "$500" in client.get(f"/b/{tokens['Bob']}").text

    r = client.post(f"/h/{admin}/rule", data={"rule": "lexislack"}, follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"].endswith(f"/h/{admin}")

    # ...and 450 under lexislack, without recomputing anything.
    bob = client.get(f"/b/{tokens['Bob']}").text
    assert "$450" in bob and "$500" not in bob
    assert "Lexislack" in bob

    results = client.get(f"/r/{admin}").text
    assert 'data-default="lexislack"' in results
    # Lexislack is now the leftmost column and carries the house-rule marker.
    assert results.index("Lexislack rent") < results.index("Maximin rent")
    assert "Lexislack (this house's rule)" in results

    assert client.post(f"/h/{admin}/rule", data={"rule": "nonsense"}).status_code == 400


def test_rule_switch_works_before_any_bids(client):
    admin, _ = paper_house(client, rule="maximin")
    assert client.post(f"/h/{admin}/rule", data={"rule": "lexislack"},
                       follow_redirects=False).status_code == 303
    html = client.get(f"/h/{admin}").text
    assert re.search(r'Lexislack\s*<span class="badge ok">In use</span>', html)
    assert not re.search(r'Maximin\s*<span class="badge ok">In use</span>', html)


def test_how_it_works_page_documents_the_rules(client):
    html = client.get("/how-it-works").text
    # The spare-room minimum is the formula people trip over, so it must be
    # stated, but as an aside: it only applies with more rooms than people.
    aside = re.search(r"<aside[^>]*>(.*?)</aside>", html, re.S)
    assert aside and "More rooms than people?" in aside.group(1)
    assert "minimum = rent + 0.5" in aside.group(1)
    for rule in ("Maximin", "Lexislack"):
        assert rule in html
    # Reachable from the landing page and from every page's header.
    assert "/how-it-works" in client.get("/").text


def test_how_it_works_is_linked_from_results(client):
    admin, tokens = paper_house(client)
    for name, vals in PAPER_BIDS.items():
        submit(client, tokens[name], vals)
    solve(client, admin)
    assert "/how-it-works" in client.get(f"/r/{admin}").text


def test_how_it_works_is_linked_exactly_once_per_page(client):
    for path in ("/", "/how-it-works"):
        html = client.get(path).text
        body = html.split("<body", 1)[1]
        assert body.count('/how-it-works"') == 1, f"{path} links it twice"


def test_lexislack_is_the_default_rule(client):
    form = client.get("/new").text
    assert re.search(r'value="lexislack"\s*checked', form)
    assert not re.search(r'value="maximin"\s*checked', form)

    # A house created without naming a rule gets lexislack.
    r = client.post("/houses", data={"name": "Default", "total_rent": "1000",
                                     "rooms": PAPER_ROOMS, "people": PAPER_PEOPLE},
                    follow_redirects=False)
    assert r.status_code == 303
    admin = r.headers["location"].rsplit("/h/", 1)[1]
    assert re.search(r'Lexislack\s*<span class="badge ok">In use</span>',
                     client.get(f"/h/{admin}").text)


def test_bid_page_asks_for_values(client):
    _, tokens = paper_house(client)
    html = text(client.get(f"/b/{tokens['Alice']}").text)
    assert "Write down what you would value each room at" in html
    assert "fair rent" not in html
    # As many rooms as people: the minimum is just the rent, and spare
    # rooms never come up.
    assert "at least $1,000, the total rent" in html
    assert "shared space" not in html


def test_spare_room_explained_only_when_there_is_one(client):
    admin = create_house(client, "Spare", 3000, ["A", "B", "C", "D"],
                         ["x", "y", "z"], "lexislack")
    html = text(client.get(f"/b/{participant_tokens(client, admin)[0]}").text)
    # Floor is 3000 + 0.5 * 1 * 1000.
    assert "more rooms than people" in html
    assert "at least $3,500." in html
    assert "the rent plus $500 for the spare room" in html
    assert "More rooms than people" in client.get(f"/h/{admin}").text


def test_old_houses_use_the_current_spare_room_factor(client):
    # Houses created before the switch to 50% stored 0.8; it must be ignored.
    admin = create_house(client, "Old", 3000, ["A", "B", "C", "D"],
                         ["x", "y", "z"], "lexislack")
    from app import db
    from app.models import House
    with db.SessionLocal() as s:
        s.query(House).filter_by(admin_token=admin).one().factor = 0.8
        s.commit()
    html = text(client.get(f"/b/{participant_tokens(client, admin)[0]}").text)
    assert "at least $3,500." in html


def test_how_it_works_example_is_real_output(client):
    """The worked example on How it works and the landing page is quoted
    from the solver; recompute it so the copy can't drift from the math."""
    rooms = ["Big bedroom", "Middle room", "Box room"]
    admin = create_house(client, "Example", 3000, rooms, PAPER_PEOPLE, "lexislack")
    values = [[1400, 900, 700], [1100, 1200, 700], [1000, 1000, 1000]]
    for tok, row in zip(participant_tokens(client, admin), values):
        submit(client, tok, row)
    assert solve(client, admin).status_code == 303

    lex, mm = payload(admin, "lexislack"), payload(admin, "maximin")
    assert lex["assignment"] == dict(zip(PAPER_PEOPLE, rooms))
    assert [round(r["rent"], 6) for r in lex["rows"]] == [1200, 1025, 775]
    assert [round(r["rent"], 6) for r in mm["rows"]] == [1200, 1000, 800]
    assert abs(lex["min_slack"] - 250) < 1e-6
    assert abs(mm["min_slack"] - 200) < 1e-6

    how = text(client.get("/how-it-works").text)
    assert "charges Alice $1,200, Bob $1,025 and Charlie $775" in how
    assert "charge $1,200, $1,000 and $800 instead" in how
    assert "$250 in the example, against $200 under Maximin" in how
    landing = client.get("/").text
    for rent in ("$1,200", "$1,025", "$775"):
        assert rent in landing
