"""Exact 0/1 knapsack solver -- fastest-CPU entry.

Reads one batch from /input/<id>.in (the only file in /input) and writes one
answer line per case to /output/<id>.out. Input format: first line T, then
per case a line "N W" followed by N lines "weight value". Every answer is the
exact optimal total value.

Per case the solver picks the cheapest exact method for that case's shape:
  * all usable items fit -> their total value;
  * DP over capacity (list-comprehension sweeps, C-speed inner loop);
  * DP over value (min-weight for each value, same sweep shape);
  * meet-in-the-middle for n <= 30 with huge W and V;
  * a dominance-pruned Pareto frontier when both DPs would be big but the
    frontier stays tiny (with a bail-out back to a DP if it ever grows).
Only the Python 3.13 standard library is used; no network, no files besides
the one input batch.
"""

import os
from bisect import bisect_right
from itertools import accumulate
from operator import itemgetter

_IN_DIR = "/input"
_OUT_DIR = "/output"
_INF = 1 << 62


def _dp_cap(items, W):
    # dp[c] = best value with capacity exactly c (at most c, since dp is
    # non-decreasing). Slice assignment with a list comprehension keeps the
    # inner loop at C speed: zip(dp[w:], map(v.__add__, dp)) pairs dp[c]
    # with dp[c-w] + v for c in w..W, and the right-hand side is fully
    # built before the assignment, so the update stays 0/1.
    dp = [0] * (W + 1)
    for w, v in items:
        add = v.__add__
        dp[w:] = [a if a > b else b for a, b in zip(dp[w:], map(add, dp))]
    return dp[W]


def _dp_val(items, V, W):
    # dp[j] = minimum weight achieving total value exactly j.
    dp = [_INF] * (V + 1)
    dp[0] = 0
    for w, v in items:
        add = w.__add__
        dp[v:] = [a if a < b else b for a, b in zip(dp[v:], map(add, dp))]
    cands = [j for j, d in enumerate(dp) if d <= W]
    return cands[-1] if cands else 0


def _enum_pruned(half, W, cap):
    # Subset sums of `half`, dominance-pruned after each item: for equal
    # weights only the best value survives, and a pair survives only when
    # its value beats every lighter pair's. A dominated partial subset can
    # never lead to a better final answer, so pruning is exact. Returns
    # None if the frontier ever grows past `cap` (adversarial data).
    P = [(0, 0)]
    ig0 = itemgetter(0)
    ig1 = itemgetter(1)
    for w, v in half:
        cand = [(pw + w, pv + v) for pw, pv in P if pw + w <= W]
        if not cand:
            continue
        merged = P + cand
        merged.sort(key=ig1, reverse=True)
        merged.sort(key=ig0)
        runmax = list(accumulate([p[1] for p in merged], max))
        prev = [-1] + runmax[:-1]
        P = [m for m, r, pr in zip(merged, runmax, prev)
             if m[1] == r and r > pr]
        if len(P) > cap:
            return None
    return P


def _enum(half, W):
    subs = [(0, 0)]
    for w, v in half:
        subs += [(sw + w, sv + v) for sw, sv in subs if sw + w <= W]
    return subs


def _prune_frontier(subs):
    subs.sort(key=itemgetter(1), reverse=True)
    subs.sort(key=itemgetter(0))
    aw = []
    av = []
    best = -1
    for w, v in subs:
        if v > best:
            best = v
            aw.append(w)
            av.append(v)
    return aw, av


def _mitm(items, W):
    h = len(items) // 2
    left = _enum_pruned(items[:h], W, 2000)
    right = _enum_pruned(items[h:], W, 2000)
    if left is not None and right is not None:
        # Both sides are (weight, value) frontiers, weights ascending and
        # values strictly increasing. Sweep the right frontier from heaviest
        # to lightest, so the remaining capacity only grows and one pointer
        # into the left frontier suffices.
        aw = [p[0] for p in left]
        av = [p[1] for p in left]
        ans = 0
        j = 0
        na = len(aw)
        for k in range(len(right) - 1, -1, -1):
            rem = W - right[k][0]
            while j < na and aw[j] <= rem:
                j += 1
            if j:
                s = right[k][1] + av[j - 1]
                if s > ans:
                    ans = s
        return ans
    # Adversarial frontier: fall back to plain enumeration.
    left = _enum(items[:h], W)
    right = _enum(items[h:], W)
    aw, av = _prune_frontier(left)
    ans = 0
    br = bisect_right
    for w, v in right:
        i = br(aw, W - w) - 1
        if i >= 0:
            s = v + av[i]
            if s > ans:
                ans = s
    return ans


def _frontier(items, W, bail=500):
    # Sparse Pareto frontier over all items (same pruning as the
    # meet-in-the-middle halves). Returns None if the frontier ever grows
    # past `bail`, so the caller can fall back to a DP instead.
    P = _enum_pruned(items, W, bail)
    if P is None:
        return None
    return P[-1][1]


def solve_case(pairs, W):
    # Keep only usable items (weight <= W) with positive value; a zero-value
    # item can never raise the optimum.
    usable = [(w, v) for w, v in pairs if w <= W and v > 0]
    if not usable:
        return 0
    total_w = sum(map(itemgetter(0), usable))
    if total_w <= W:
        return sum(map(itemgetter(1), usable))
    n = len(usable)
    total_v = sum(map(itemgetter(1), usable))
    cost_cap = n * W
    cost_val = n * total_v
    if n <= 30:
        if min(cost_cap, cost_val) > 60000:
            return _mitm(usable, W)
        if cost_cap <= cost_val:
            return _dp_cap(usable, W)
        return _dp_val(usable, total_v, W)
    cheap = cost_cap if cost_cap <= cost_val else cost_val
    if cheap <= 500000:
        if cost_cap <= cost_val:
            return _dp_cap(usable, W)
        return _dp_val(usable, total_v, W)
    # Both DPs are big: try the frontier, but only when the capacity/value
    # ranges are wide enough for a small frontier to beat a dense DP.
    if min(W, total_v) > 3000:
        ans = _frontier(usable, W)
        if ans is not None:
            return ans
    if cost_cap <= cost_val:
        return _dp_cap(usable, W)
    return _dp_val(usable, total_v, W)


def solve_all(nums):
    # nums: flat list of ints, T first, then per case N W and N pairs.
    t = nums[0]
    idx = 1
    out = []
    for _ in range(t):
        n = nums[idx]
        W = nums[idx + 1]
        idx += 2
        if n:
            flat = nums[idx:idx + 2 * n]
            idx += 2 * n
            pairs = zip(flat[0::2], flat[1::2])
        else:
            pairs = ()
        out.append(str(solve_case(pairs, W)))
    return out


def main():
    names = None
    try:
        names = sorted(os.listdir(_IN_DIR))
    except OSError:
        names = []
    names = [nm for nm in names if nm.endswith(".in")]
    if names:
        in_path = os.path.join(_IN_DIR, names[0])
        with open(in_path, "rb") as fh:
            data = fh.read()
        stem = names[0][:-3]
        os.makedirs(_OUT_DIR, exist_ok=True)
        out_path = os.path.join(_OUT_DIR, stem + ".out")
        with open(out_path, "w") as fh:
            fh.write("\n".join(solve_all(list(map(int, data.split())))) + "\n")
    else:
        # Local-testing fallback only: the grader always supplies /input.
        import sys
        data = sys.stdin.buffer.read()
        sys.stdout.write(
            "\n".join(solve_all(list(map(int, data.split())))) + "\n")


if __name__ == "__main__":
    main()
