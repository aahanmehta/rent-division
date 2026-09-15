"""
Envy-free rent division with spare rooms.

Setting: m people, n rooms (n >= m), total rent k.
  Step 1: max-weight matching picks the assignment sigma and the m occupied
          rooms. Leftover rooms become common space: no rent, outside envy.
  Step 2: prices for the occupied rooms via one of two rules:
            maximin   - maximize the worst-off person's utility (Spliddit,
                        Gal et al. 2017)
            lexislack - lexicographically maximize the sorted vector of
                        pairwise slacks (Peters, Procaccia & Zhu 2022)
Both rules select from the same envy-free set; they differ in which point
they choose.

Bid rule: each person's bids are nonnegative and sum to at least
  bid_floor(k, m, n) = k + FACTOR * (n - m) * k / m
i.e. the occupied rooms priced like real rents plus each spare room at a
fraction FACTOR of an average room.
"""

from itertools import permutations

import numpy as np
from scipy.optimize import linear_sum_assignment, linprog

FACTOR = 0.8
TOL = 1e-6


# ----------------------------------------------------------------------
# Bid validation
# ----------------------------------------------------------------------
def bid_floor(k, m, n, factor=FACTOR):
    return k + factor * (n - m) * k / m


def validate_bids(V, k, factor=FACTOR):
    """Raise ValueError on any invalid bid matrix."""
    V = np.asarray(V, dtype=float)
    if V.ndim != 2:
        raise ValueError("Bids must be an m x n matrix.")
    m, n = V.shape
    if n < m:
        raise ValueError("Need at least as many rooms as people.")
    if (V < 0).any():
        raise ValueError("Bids must be nonnegative.")
    floor = bid_floor(k, m, n, factor)
    short = [i for i in range(m) if V[i].sum() < floor - TOL]
    if short:
        raise ValueError(
            f"Bids for person(s) {short} sum below the minimum {floor:.2f}."
        )
    return V


# ----------------------------------------------------------------------
# Shared machinery
# ----------------------------------------------------------------------
def _assign(V):
    rows, cols = linear_sum_assignment(V, maximize=True)
    sigma = {int(i): int(r) for i, r in zip(rows, cols)}
    occupied = sorted(sigma.values())
    leftover = [r for r in range(V.shape[1]) if r not in occupied]
    return sigma, occupied, leftover


def _pairs(m):
    return [(i, j) for i in range(m) for j in range(m) if i != j]


def _slack_row(i, j, sigma, pos, m, extra=0):
    """
    Coefficients of the price part of slack_ij, where
      slack_ij = (V_i,sig(i) - V_i,sig(j)) - (p_sig(i) - p_sig(j)).
    Returns a row w over [p_0..p_{m-1}, extras] with w.p = p_sig(i) - p_sig(j).
    """
    row = np.zeros(m + extra)
    row[pos[sigma[i]]] = 1.0
    row[pos[sigma[j]]] = -1.0
    return row


def _slacks(V, sigma, prices):
    m = V.shape[0]
    out = {}
    for i, j in _pairs(m):
        u_own = V[i, sigma[i]] - prices[sigma[i]]
        u_other = V[i, sigma[j]] - prices[sigma[j]]
        out[(i, j)] = float(u_own - u_other)
    return out


def _package(V, k, sigma, occupied, leftover, prices, rule,
             room_names, people_names):
    m, n = V.shape
    slacks = _slacks(V, sigma, prices)
    return {
        "rule": rule,
        "V": V, "k": float(k), "m": m, "n": n,
        "room_names": room_names or [f"Room {r}" for r in range(n)],
        "people_names": people_names or [f"Person {i}" for i in range(m)],
        "assignment": sigma, "occupied": occupied, "leftover": leftover,
        "prices": prices,
        "utilities": {i: float(V[i, sigma[i]] - prices[sigma[i]])
                      for i in range(m)},
        "slacks": slacks,
        # Stays envy-free for any bids within this l1-distance of the
        # reported ones, per person (Peters et al. 2022, Prop. 3.1).
        "min_slack": min(slacks.values()) if slacks else float("inf"),
    }


# ----------------------------------------------------------------------
# Rule 1: maximin
# ----------------------------------------------------------------------
def solve_maximin(V, k, room_names=None, people_names=None):
    V = validate_bids(V, k)
    m, n = V.shape
    sigma, occupied, leftover = _assign(V)
    pos = {r: j for j, r in enumerate(occupied)}

    # variables: p_0..p_{m-1}, t
    nv = m + 1
    c = np.zeros(nv)
    c[-1] = -1.0                                   # maximize t

    A_ub, b_ub = [], []
    for i in range(m):
        row = np.zeros(nv)                         # p_sig(i) + t <= V_i,sig(i)
        row[pos[sigma[i]]] = 1.0
        row[-1] = 1.0
        A_ub.append(row)
        b_ub.append(V[i, sigma[i]])
    for i, j in _pairs(m):                         # slack_ij >= 0
        A_ub.append(_slack_row(i, j, sigma, pos, m, extra=1))
        b_ub.append(V[i, sigma[i]] - V[i, sigma[j]])

    A_eq = np.zeros((1, nv))
    A_eq[0, :m] = 1.0
    res = linprog(c, A_ub=np.array(A_ub), b_ub=np.array(b_ub),
                  A_eq=A_eq, b_eq=[k], bounds=[(None, None)] * nv,
                  method="highs")
    if not res.success:
        raise RuntimeError(f"Maximin LP failed: {res.message}")

    prices = {occupied[j]: float(res.x[j]) for j in range(m)}
    return _package(V, k, sigma, occupied, leftover, prices,
                    "maximin", room_names, people_names)


# ----------------------------------------------------------------------
# Rule 2: lexislack
# ----------------------------------------------------------------------
def _slack_lp(V, k, sigma, pos, m, fixed, objective_pair=None, floor=None):
    """
    If objective_pair is None: maximize L subject to
        slack_ij >= L        for (i,j) not fixed
        slack_ij  = fixed_ij for (i,j) fixed
        sum p = k
    Returns (L*, prices).

    Otherwise: maximize slack_{objective_pair} subject to
        slack_ij >= floor    for (i,j) not fixed
        slack_ij  = fixed_ij for (i,j) fixed
        sum p = k
    Returns (max slack, prices).
    """
    free = [(i, j) for (i, j) in _pairs(m) if (i, j) not in fixed]
    nv = m + (1 if objective_pair is None else 0)

    c = np.zeros(nv)
    if objective_pair is None:
        c[-1] = -1.0
    else:
        i, j = objective_pair
        # maximize slack_ij  <=>  minimize p_sig(i) - p_sig(j)
        c[:m] = _slack_row(i, j, sigma, pos, m)

    A_ub, b_ub, A_eq, b_eq = [], [], [], []
    for i, j in free:
        gap = V[i, sigma[i]] - V[i, sigma[j]]
        row = _slack_row(i, j, sigma, pos, m, extra=nv - m)
        if objective_pair is None:
            row[-1] = 1.0                          # p_i - p_j + L <= gap
            A_ub.append(row); b_ub.append(gap)
        else:
            A_ub.append(row); b_ub.append(gap - floor)   # p_i - p_j <= gap - floor
    for (i, j), val in fixed.items():
        gap = V[i, sigma[i]] - V[i, sigma[j]]
        A_eq.append(_slack_row(i, j, sigma, pos, m, extra=nv - m))
        b_eq.append(gap - val)                     # p_i - p_j = gap - val
    row = np.zeros(nv); row[:m] = 1.0
    A_eq.append(row); b_eq.append(k)

    res = linprog(c,
                  A_ub=np.array(A_ub) if A_ub else None,
                  b_ub=np.array(b_ub) if b_ub else None,
                  A_eq=np.array(A_eq), b_eq=np.array(b_eq),
                  bounds=[(None, None)] * nv, method="highs")
    if not res.success:
        raise RuntimeError(f"Lexislack LP failed: {res.message}")

    prices = {r: float(res.x[pos[r]]) for r in pos}
    if objective_pair is None:
        return float(res.x[-1]), prices
    i, j = objective_pair
    return float((V[i, sigma[i]] - V[i, sigma[j]]) - res.fun), prices


def solve_lexislack(V, k, room_names=None, people_names=None):
    V = validate_bids(V, k)
    m, n = V.shape
    sigma, occupied, leftover = _assign(V)
    pos = {r: j for j, r in enumerate(occupied)}

    fixed = {}
    prices = None
    total_pairs = m * (m - 1)
    eps = TOL * max(1.0, abs(k))
    while len(fixed) < total_pairs:
        L, prices = _slack_lp(V, k, sigma, pos, m, fixed)
        # Fix every free pair whose slack cannot exceed L. The probe floor
        # is relaxed by eps; a tight pair can then rise by O(m*eps), so the
        # acceptance threshold is looser than the relaxation.
        newly = []
        for pair in _pairs(m):
            if pair in fixed:
                continue
            best, _ = _slack_lp(V, k, sigma, pos, m, fixed,
                                objective_pair=pair, floor=L - eps)
            if best <= L + (m + 1) * eps:
                newly.append(pair)
        if not newly:                              # cannot happen in theory
            raise RuntimeError("Lexislack made no progress.")
        for pair in newly:
            fixed[pair] = L

    return _package(V, k, sigma, occupied, leftover, prices,
                    "lexislack", room_names, people_names)


def solve(V, k, rule="maximin", **kw):
    if rule == "maximin":
        return solve_maximin(V, k, **kw)
    if rule == "lexislack":
        return solve_lexislack(V, k, **kw)
    raise ValueError(f"Unknown rule {rule!r}")


# ----------------------------------------------------------------------
# Verification
# ----------------------------------------------------------------------
def check_solution(sol, brute_force=True, tol=TOL):
    """Re-verify every property from scratch. Raises AssertionError."""
    V, k, m, n = sol["V"], sol["k"], sol["m"], sol["n"]
    sigma, prices = sol["assignment"], sol["prices"]

    total = sum(prices.values())
    assert abs(total - k) <= tol * max(1.0, abs(k)), f"prices sum to {total}, not {k}"

    for (i, j), s in sol["slacks"].items():
        assert s >= -tol, f"person {i} envies person {j} by {-s:.4f}"

    if brute_force:
        best = max(sum(V[i, perm[i]] for i in range(m))
                   for perm in permutations(range(n), m))
        got = sum(V[i, sigma[i]] for i in range(m))
        assert got >= best - tol, f"assignment suboptimal: {got} < {best}"

    return True


def report(sol):
    rn, pn = sol["room_names"], sol["people_names"]
    lines = [f"[{sol['rule']}]  rent {sol['k']:.0f}, "
             f"min slack {sol['min_slack']:.2f}"]
    for i, r in sol["assignment"].items():
        lines.append(f"  {pn[i]:>10} -> {rn[r]:<12} "
                     f"pays {sol['prices'][r]:8.2f}   "
                     f"utility {sol['utilities'][i]:8.2f}")
    if sol["leftover"]:
        lines.append("  common space: " + ", ".join(rn[r] for r in sol["leftover"]))
    return "\n".join(lines)
