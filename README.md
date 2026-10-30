# Rent Division

Spliddit-style envy-free rent splitting for roommates, with spare rooms.

One person creates a **house** (rooms, roommates, total rent). Every roommate
gets a private link where they say what each room is worth to them. Nobody sees
anyone else's bids. Once everyone has submitted, the creator computes the split:
each person gets a room and a rent, and nobody would rather have someone else's
room at someone else's rent. Extra rooms become common space with no rent.

The math lives in `rent_division.py`. The web app wraps it.

## Run it

Python 3.11 or newer.

```sh
# with uv
uv venv --python 3.11 .venv
uv pip install --python .venv/bin/python -r requirements.txt

# or with plain pip
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt

# start the server
.venv/bin/uvicorn app.main:app --reload
```

Open <http://127.0.0.1:8000>. Data is stored in `rent_division.db` next to this
file; set `RENT_DIVISION_DB` to another SQLAlchemy URL to change that.

Tests:

```sh
.venv/bin/pytest
```

## Pages

| Page | Who | What |
|---|---|---|
| `/` | anyone | landing page |
| `/new` | creator | create a house |
| `/h/{admin_token}` | creator | private links for every roommate, compute, switch rule, reopen |
| `/b/{token}` | one roommate | submit or edit bids; after solving, their own room and rent |
| `/r/{admin_token}` | the house | rooms and rents only, never bids, with a rule toggle |

The results link contains the admin token, as specified, so anyone who has it
can also reopen bidding from the admin page.

## Switching between the two rules

Computing runs **both** rules and stores both results, so the comparison is
always available without recomputing. On the results page a toggle switches
between Lexislack, Maximin, and both side by side; the choice is remembered in
the browser. New houses use Lexislack unless the creator picks Maximin. On the
admin page the creator can change the house's rule at any time, before or after
computing. That rule decides which rents each roommate sees on their own page
and which view the results page opens on.

If one rule fails to solve, the other is still stored and the admin page says
which one is missing and offers a retry.

## How the math works

Each roommate submits a bid for every room: what that room is worth to them per
month. Bids must be zero or more and add up to at least the **bid floor**,
`k + 0.5 · (n − m) · k / m` for rent `k`, `m` people and `n` rooms. That is the
rent itself plus 50% of an average room for each spare room, so that a
person's bids on the occupied rooms are likely to cover the rent and nobody
ends up paying more for a room than they bid on it (likely, not guaranteed).
Every house uses the current `FACTOR`; the `houses.factor` column is unused
and kept only so existing databases need no migration. The floor is a minimum
rather than an exact total because envy comparisons depend only on the
differences between a
person's own bids; the total just needs to be on the same scale as the rent so
that utilities are comparable across people, and forcing an exact sum would
make people understate rooms they genuinely value. **Step 1** then finds the
assignment of people to rooms that maximizes the sum of the winners' bids (a
maximum-weight matching). The `n − m` rooms nobody is assigned become common
space: they carry no rent and sit outside every envy comparison.

**Step 2** prices the occupied rooms. Among all price vectors that sum to the
rent and leave nobody envious (each person's bid-minus-rent for their own room
is at least what they would get from anyone else's room), two rules pick a
point. **Maximin**, Spliddit's rule (Gal, Mash, Procaccia and Zick, 2017),
maximizes the utility of the worst-off person. **Lexislack**, the robust rule
(Peters, Procaccia and Zhu, NeurIPS 2022), maximizes the smallest pairwise
slack, then the next smallest, and so on, so the split survives the largest
possible change in anyone's bids. Both are linear programs; lexislack solves a
few hundred small ones for a typical house. The result page reports the
minimum slack as the amount by which any one person's bids could shift
without creating envy. Negative rents are legitimate: an unpopular room can be
priced below zero, with the others covering the difference.

## Deploying

Deployed on [Render](https://render.com) from `render.yaml`, with Postgres
hosted on [Neon](https://neon.tech). Both are free tiers, which is why state
lives in Postgres rather than SQLite: Render's free instances have no
persistent disk, so a SQLite file would be wiped on every deploy and restart.
Free instances also sleep after ~15 minutes idle, so the first request after a
quiet spell takes ~30 seconds.

Set `RENT_DIVISION_DB` in the Render dashboard to the Neon connection string;
it is marked `sync: false` so it is never committed. `app.db.normalize_url`
rewrites `postgres://` and `postgresql://` to `postgresql+psycopg://`, since
SQLAlchemy otherwise resolves those to psycopg2, which is not installed.
Connections use `pool_pre_ping` because Neon drops idle connections when it
scales to zero.

`--proxy-headers` matters: the private roommate links are built from the
incoming request, and without it Render's TLS proxy would produce `http://`
links.

Locally, SQLite is still the default and needs no setup. To run the suite
against Postgres the way production runs:

```sh
brew install postgresql@16 && brew services start postgresql@16
createdb rentdiv_test
TEST_DATABASE_URL="postgresql://$(whoami)@localhost:5432/rentdiv_test" .venv/bin/pytest
```
