"""Bonus B — Temporal checker (read-only).

Run from the repo root:
    python -m dms_lab.student_extensions.run --module submission.bonus.x_temporal --input work/after --out reports/x_after

Rules (all severity "review": they ask a person to look, they never prove an error):
  X_TEMP_FLICKER          a state changes for 1-2 frames and comes straight back (A -> B -> A).
  X_TEMP_NEAR_THRESHOLD   an evidence run (eye=closed, mouth=yawn, gaze=phone) is within -2..+1 frames of the
                          event threshold, so one wrong boundary frame flips the event decision (15/16, 29/30).
  X_TEMP_COARSE_GRID      the change points of a clip pile up on ONE residue modulo 5 (e.g. 60, 80, 166, 186...): keyframes
                          were placed by stepping 5-10 frames, boundaries are probably late/early. Binomial test against
                          chance 1/5 with Bonferroni x5 over residues.
  X_TEMP_EVIDENCE_GAP     two runs of the same evidence are split by a short (<= 3 f) observable gap; each run is
                          below the threshold but together they would meet it -> event may be wrongly split.

Thresholds come from the toolkit taxonomy (config/taxonomy) and timeutil.min_frames, not hard-coded.
The checker never writes labels; it only returns Issue objects.
"""
from __future__ import annotations

from collections import defaultdict
from math import comb

from dms_lab.report import Issue
from dms_lab.schema import event_defs
from dms_lab.timeutil import min_frames

STATE_FIELDS = ("eye_left", "eye_right", "mouth", "head", "gaze")
CHANGE_FIELDS = STATE_FIELDS + ("eye", "review_reason", "yawn_event", "eyes_closed_event", "phone_event")
NO_VALUE = {"unknown", "occluded", None}

FLICKER_MAX = 2          # frames
NEAR_BELOW, NEAR_ABOVE = 2, 1
GRID_STEP, GRID_MIN_CHANGES, GRID_SHARE, GRID_ALPHA = 5, 6, 0.7, 0.001
GAP_MAX = 3              # frames


def _fps(cfg):
    media = cfg.raw.get("media", {})
    return int(media.get("fps_num", 30)), int(media.get("fps_den", 1))


def _by_clip(states):
    out = defaultdict(list)
    for r in states:
        out[r["clip_id"]].append(r)
    for rows in out.values():
        rows.sort(key=lambda r: int(r["source_frame"]))
    return out


def _val(r, field):
    """Value of a field on a frame; None when the track is outside/not visible."""
    return r.get(field) if r.get("visible_track", "1") == "1" else None


def _runs(rows, field):
    """[(value, i0, i1)] over row indices, consecutive equal values."""
    out = []
    for i, r in enumerate(rows):
        v = _val(r, field)
        if out and out[-1][0] == v:
            out[-1][2] = i
        else:
            out.append([v, i, i])
    return [tuple(x) for x in out]


def _binom_tail(n, k, p):
    return sum(comb(n, j) * p ** j * (1 - p) ** (n - j) for j in range(k, n + 1))


class TemporalChecker:
    name = "X temporal (bonus B)"
    rule_ids = ("X_TEMP_FLICKER", "X_TEMP_NEAR_THRESHOLD", "X_TEMP_COARSE_GRID", "X_TEMP_EVIDENCE_GAP")

    def run(self, ctx):
        fps_num, fps_den = _fps(ctx.cfg)
        evs = {}
        for name, d in event_defs(ctx.cfg).items():
            evs[name] = (d["evidence"]["field"], d["evidence"]["value"], min_frames(d["rule"], fps_num, fps_den))
        issues = []
        for clip, rows in _by_clip(ctx.states).items():
            issues += self.flicker(clip, rows)
            issues += self.near_threshold(clip, rows, evs)
            issues += self.evidence_gap(clip, rows, evs)
            issues += self.coarse_grid(clip, rows)
        return issues

    # ------------------------------------------------------------------ rules
    @staticmethod
    def _sf(rows, i):
        return int(rows[i]["source_frame"])

    def flicker(self, clip, rows):
        out = []
        for f in STATE_FIELDS:
            rs = _runs(rows, f)
            for (a, _, _), (b, i0, i1), (c, _, _) in zip(rs, rs[1:], rs[2:]):
                n = i1 - i0 + 1
                if n <= FLICKER_MAX and a == c and a != b and not ({a, b} & NO_VALUE):
                    out.append(Issue("X_TEMP_FLICKER", "review", clip, self._sf(rows, i0), self._sf(rows, i1), field=f,
                                     observed=f"{a} -> {b} for {n} f -> {a}",
                                     expected="a real change lasts longer; otherwise keep the surrounding value",
                                     evidence_ref=f"states.csv {f} source_frame {self._sf(rows, i0)}..{self._sf(rows, i1)}"))
        return out

    def near_threshold(self, clip, rows, evs):
        out = []
        last = len(rows) - 1
        for ev, (field, value, need) in evs.items():
            for v, i0, i1 in _runs(rows, field):
                n = i1 - i0 + 1
                if v != value or i0 == 0 or i1 == last:      # clip-edge runs are 'partial' -> base rule EVENT_DURATION
                    continue
                if need - NEAR_BELOW <= n <= need + NEAR_ABOVE:
                    decision = "event" if n >= need else "no event"
                    out.append(Issue("X_TEMP_NEAR_THRESHOLD", "review", clip, self._sf(rows, i0), self._sf(rows, i1), field=field,
                                     observed=f"{field}={value} for {n} f (threshold {need} f -> {decision})",
                                     expected=f"verify first/last frame one by one: +-1 frame flips the {ev} event",
                                     evidence_ref=f"frames {self._sf(rows, i0) - 2}..{self._sf(rows, i1) + 2}"))
        return out

    def evidence_gap(self, clip, rows, evs):
        out = []
        for ev, (field, value, need) in evs.items():
            rs = _runs(rows, field)
            for k in range(len(rs) - 2):
                (a, a0, a1), (g, g0, g1), (b, b0, b1) = rs[k], rs[k + 1], rs[k + 2]
                if a != value or b != value or g in NO_VALUE:
                    continue
                gap, na, nb = g1 - g0 + 1, a1 - a0 + 1, b1 - b0 + 1
                if gap <= GAP_MAX and na < need and nb < need and b1 - a0 + 1 >= need:
                    out.append(Issue("X_TEMP_EVIDENCE_GAP", "review", clip, self._sf(rows, g0), self._sf(rows, g1), field=field,
                                     observed=f"{field}={value} {na} f + {g} {gap} f + {value} {nb} f (span {b1 - a0 + 1} f)",
                                     expected=f"if the gap is not real, one {ev} event of {b1 - a0 + 1} f",
                                     evidence_ref=f"frames {self._sf(rows, a0)}..{self._sf(rows, b1)}"))
        return out

    def coarse_grid(self, clip, rows):
        cps = []
        for i in range(1, len(rows)):
            if any(_val(rows[i], f) != _val(rows[i - 1], f) for f in CHANGE_FIELDS):
                cps.append(self._sf(rows, i))
        n = len(cps)
        if n < GRID_MIN_CHANGES:
            return []
        counts = [sum(1 for f in cps if f % GRID_STEP == r) for r in range(GRID_STEP)]
        r = max(range(GRID_STEP), key=counts.__getitem__)
        k = counts[r]
        p = min(1.0, GRID_STEP * _binom_tail(n, k, 1 / GRID_STEP))      # Bonferroni over the 5 residues
        if k / n >= GRID_SHARE and p < GRID_ALPHA:
            return [Issue("X_TEMP_COARSE_GRID", "review", clip, cps[0], cps[-1], field="keyframes",
                          observed=f"{k}/{n} change points have frame % {GRID_STEP} == {r} (chance 1/{GRID_STEP}, p={p:.1e})",
                          expected="boundaries placed frame by frame; re-check every state change at single-frame steps",
                          evidence_ref="change points: " + ",".join(map(str, cps[:30])) + ("..." if n > 30 else ""))]
        return []


EXTENSION = TemporalChecker()
