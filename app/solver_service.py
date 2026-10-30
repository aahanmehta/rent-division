"""Bridge between the database and rent_division.

Builds the bid matrix from Bid rows (people and rooms in position order),
runs the requested rule, re-verifies the answer with check_solution, and
returns a plain JSON-serialisable dict with every index resolved to a name.
"""

import math

from app.models import RULES, House
from rent_division import check_solution, solve


class SolverError(Exception):
    """Anything that prevents a verified result. The message is user-facing."""


def bid_matrix(house: House) -> tuple[list[list[float]], list[str], list[str]]:
    rooms = sorted(house.rooms, key=lambda r: r.position)
    people = sorted(house.participants, key=lambda p: p.position)
    if not people or not rooms:
        raise SolverError("This house has no roommates or no rooms.")

    V: list[list[float]] = []
    for p in people:
        by_room = p.bid_by_room()
        if p.submitted_at is None or any(r.id not in by_room for r in rooms):
            raise SolverError(f"{p.name} hasn't submitted values yet.")
        V.append([float(by_room[r.id]) for r in rooms])
    return V, [p.name for p in people], [r.name for r in rooms]


def compute(house: House, rule: str) -> dict:
    if rule not in RULES:
        raise SolverError(f"Unknown rule {rule!r}.")
    V, people, rooms = bid_matrix(house)
    try:
        sol = solve(V, house.total_rent, rule=rule, room_names=rooms, people_names=people)
        check_solution(sol, brute_force=False)
    except (ValueError, RuntimeError, AssertionError) as exc:
        raise SolverError(
            f"The {rule} solver could not produce a verified split: {exc}"
        ) from exc
    return to_serialisable(sol)


def to_serialisable(sol: dict) -> dict:
    """Replace index keys with names and drop numpy types."""
    rn, pn = list(sol["room_names"]), list(sol["people_names"])
    sigma = {int(i): int(r) for i, r in sol["assignment"].items()}
    prices = {int(r): float(p) for r, p in sol["prices"].items()}
    m = int(sol["m"])

    min_slack = float(sol["min_slack"])
    if not math.isfinite(min_slack):
        min_slack = None  # single person: no pair to compare

    rows = [
        {"person": pn[i], "room": rn[sigma[i]], "rent": prices[sigma[i]]}
        for i in range(m)
    ]
    return {
        "rule": sol["rule"],
        "total_rent": float(sol["k"]),
        "m": m,
        "n": int(sol["n"]),
        "people": pn,
        "rooms": rn,
        "assignment": {pn[i]: rn[r] for i, r in sigma.items()},
        "occupied": [rn[r] for r in sol["occupied"]],
        "leftover": [rn[r] for r in sol["leftover"]],
        "prices": {rn[r]: p for r, p in prices.items()},
        "utilities": {pn[int(i)]: float(u) for i, u in sol["utilities"].items()},
        "slacks": [
            {"person": pn[i], "other": pn[j], "slack": float(s)}
            for (i, j), s in sol["slacks"].items()
        ],
        "min_slack": min_slack,
        "rows": rows,
        "rent_sum": float(sum(prices.values())),
    }
