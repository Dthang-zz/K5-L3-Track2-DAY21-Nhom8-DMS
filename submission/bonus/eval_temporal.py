"""Experiment for bonus B: precision / recall of the temporal checker, with the baseline checker as control.

Run from the repo root (needs the normalized folders on the local machine):
    python -m submission.bonus.eval_temporal --ref work/after --real work/before work/after_v1 work/draft* work/overlap \
        --fixtures work/fx_clean work/fx_corrupt --out submission/bonus/results

Reference = adjudicated labels (work/after). Three experiments:
  E1 real labels   : earlier versions of OUR annotations (first pass, drafts, independent r2) vs the reference.
  E2 seeded defects: one defect injected into a copy of the reference (flicker, boundary shift, 5-frame snapping,
                     split event), T trials per type, fixed seed.
  E3 fixtures      : public clean / corrupt fixtures (no temporal defect) -> false positives only.
Control = baseline `dms_lab check` rules on the same inputs (E1).
"""
from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

from dms_lab.base_checks import run_checks
from dms_lab.config import load_config
from dms_lab.events import runs as bool_runs
from dms_lab.student_extensions.protocol import ExtensionContext
from submission.bonus.x_temporal import EXTENSION, STATE_FIELDS

CFG = load_config(None)
NOVAL = {"unknown", "occluded", None}
FAMILY = {"eye_left": "eye", "eye_right": "eye", "eye": "eye", "mouth": "mouth", "head": "head", "gaze": "gaze",
          "eyes_closed_event": "eye", "eyes_closed": "eye", "yawn_event": "mouth", "yawn": "mouth",
          "phone_event": "gaze", "phone": "gaze"}
EVID = {"eye": ("eyes_closed", "closed", 16), "mouth": ("yawn", "yawn", 30), "gaze": ("phone", "phone", 30)}
TOL = 2          # frames of slack when matching a flag to an error unit
EV_TOL = 3       # event boundary tolerance (as compare)


def read(p):
    p = Path(p)
    return list(csv.DictReader(p.open(newline="", encoding="utf-8"))) if p.exists() else []


def by_clip(states):
    d = defaultdict(dict)
    for r in states:
        d[r["clip_id"]][int(r["source_frame"])] = r
    return d


def val(r, f):
    return None if r is None or r.get("visible_track") != "1" else r.get(f)


def x_flags(states):
    return EXTENSION.run(ExtensionContext(Path("."), CFG, states, [], [], []))


def segments(frames):
    frames = sorted(frames); out = []
    for f in frames:
        if out and f == out[-1][1] + 1:
            out[-1][1] = f
        else:
            out.append([f, f])
    return [tuple(x) for x in out]


def events_from_states(rows):
    """Evidence-based events (what the labels imply), same thresholds as the guideline."""
    out = []
    n = max(rows) + 1
    for fam, (ev, value, need) in EVID.items():
        field = "eye" if fam == "eye" else fam
        seq = [val(rows.get(i), field) == value for i in range(n)]
        for s, e in bool_runs(seq, bool):
            if e - s + 1 >= need and s > 0 and e < n - 1:
                out.append((ev, s, e))
    return out


def error_units(pred, ref):
    """Per clip: (a) state units = frames where pred and ref both definite but different, per family;
    (b) boundary units = state units of <= 10 f touching a reference transition; (c) event units = events implied by
    the labels that are missed / extra / > 3 f off."""
    U = {"state": [], "boundary": [], "event": []}
    P, R = by_clip(pred), by_clip(ref)
    for clip in sorted(set(P) & set(R)):
        p, r = P[clip], R[clip]
        for fam in ("eye", "mouth", "head", "gaze"):
            fields = [f for f, g in FAMILY.items() if g == fam and f in STATE_FIELDS + ("eye",)]
            bad = [i for i in r if any(val(p.get(i), f) not in NOVAL and val(r[i], f) not in NOVAL
                                       and val(p.get(i), f) != val(r[i], f) for f in fields)]
            for s, e in segments(bad):
                U["state"].append((clip, fam, s, e))
                trans = any(val(r.get(j), f) != val(r.get(j - 1), f) for f in fields for j in range(s - 1, e + 3) if j - 1 in r and j in r)
                if e - s + 1 <= 10 and trans:
                    U["boundary"].append((clip, fam, s, e))
        pe, re_ = events_from_states(p), events_from_states(r)
        used = set()
        for ev, s, e in re_:
            m = [k for k, (ev2, s2, e2) in enumerate(pe) if ev2 == ev and min(e, e2) >= max(s, s2)]
            if not m:
                U["event"].append((clip, "FN:" + ev, s, e)); continue
            k = m[0]; used.add(k)
            if abs(pe[k][1] - s) > EV_TOL or abs(pe[k][2] - e) > EV_TOL:
                U["event"].append((clip, "BOUNDARY:" + ev, min(s, pe[k][1]), max(e, pe[k][2])))
        for k, (ev, s, e) in enumerate(pe):
            if k not in used:
                U["event"].append((clip, "FP:" + ev, s, e))
    return U


def overlaps(a0, a1, b0, b1, tol=TOL):
    return min(a1, b1) + tol >= max(a0, b0)


def localized(f0, f1, u0, u1):
    """A flag 'finds' a unit only if it overlaps it AND is not much wider: a flag over the whole clip localizes nothing."""
    ul, fl = u1 - u0 + 1, f1 - f0 + 1
    return overlaps(f0, f1, u0, u1) and fl <= max(3 * ul, ul + 10)


def judge(flags, U):
    """TP/FP per rule + which units are hit. GRID is clip-level: TP if the clip has a boundary or event unit."""
    per = defaultdict(Counter); hit = {k: set() for k in U}
    for fl in flags:
        clip, s, e = fl.clip_id, int(fl.source_frame_start), int(fl.source_frame_end)
        if fl.rule_id == "X_TEMP_COARSE_GRID":
            ok = any(u[0] == clip for u in U["boundary"] + U["event"])
        else:
            fam = FAMILY.get(fl.field, fl.field)
            ok = False
            for k in U:
                for u in U[k]:
                    ufam = FAMILY[u[1].split(":")[1]] if k == "event" else u[1]
                    if u[0] != clip or ufam != fam:
                        continue
                    if fl.rule_id == "X_TEMP_NEAR_THRESHOLD":
                        # the flag asks to re-check the first and the last frame: it localizes its two boundaries
                        found = (k == "event" and overlaps(s, e, u[2], u[3], 0)) or \
                                any(overlaps(b - TOL, b + TOL, u[2], u[3], 0) for b in (s, e))
                    else:
                        found = localized(s, e, u[2], u[3])
                    if found:
                        ok = True; hit[k].add(u)
        per[fl.rule_id]["TP" if ok else "FP"] += 1
    return per, hit


def prf(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    f = 2 * p * r / (p + r) if p and r else (0.0 if p is not None and r is not None else None)
    return {"precision": p, "recall": r, "f1": f}


# ---------------------------------------------------------------------------------------------- E1
def e1_real(ref_dir, real_dirs):
    ref = read(Path(ref_dir) / "states.csv")
    seen, rows = set(), []
    grid_clips = Counter(); review_frames = Counter(); totbase = defaultdict(Counter); hit_union = Counter()
    tot = defaultdict(Counter); totb = Counter(); units = Counter(); hitx = Counter(); hitb = Counter(); hit_local = Counter()
    for d in real_dirs:
        st = read(Path(d) / "states.csv")
        if not st:
            continue
        for clip, cr in sorted(by_clip(st).items()):
            sig = hashlib.sha1(json.dumps([[r[f] for f in sorted(r) if f not in ("explicit",)] for _, r in sorted(cr.items())]).encode()).hexdigest()
            if sig in seen:
                continue                                              # identical clip version already counted
            seen.add(sig)
            sub = [r for _, r in sorted(cr.items())]
            U = error_units(sub, ref)
            fl = x_flags(sub)
            per, hit = judge(fl, U)
            loc = [f for f in fl if f.rule_id != "X_TEMP_COARSE_GRID"]
            _, hit_loc = judge(loc, U)
            grid_clips["flagged"] += any(f.rule_id == "X_TEMP_COARSE_GRID" for f in fl)
            grid_clips["with_boundary_or_event_errors"] += bool(U["boundary"] or U["event"])
            review_frames["x_localized"] += sum(int(f.source_frame_end) - int(f.source_frame_start) + 5 for f in loc)
            review_frames["total"] += len(sub)
            # control: baseline checker on the same clip version (needs a folder -> write a temp normalized copy)
            base = baseline_flags(d, clip)
            perb, hb = judge(base, U)
            for rule, c in perb.items():
                totbase[rule].update(c)
            for k in U:
                units[k] += len(U[k]); hitx[k] += len(hit[k]); hitb[k] += len(hb[k]); hit_local[k] += len(hit_loc[k])
                hit_union[k] += len(hit_loc[k] | hb[k])
            for rule, c in per.items():
                tot[rule].update(c)
            totb.update({"flags": len(base)})
            rows.append({"version": Path(d).name, "clip": clip, "units": {k: len(v) for k, v in U.items()},
                         "x_flags": dict(Counter(f.rule_id for f in fl)), "x_tp_fp": {r: dict(c) for r, c in per.items()},
                         "x_hit": {k: len(v) for k, v in hit.items()}, "baseline_hit": {k: len(v) for k, v in hb.items()},
                         "event_units": [u[1] + f" {u[2]}..{u[3]}" for u in U["event"]]})
    summary = {"clip_versions": len(rows), "units": dict(units),
               "x_recall_localized_rules": {k: (hit_local[k] / units[k] if units[k] else None) for k in units},
               "x_coarse_grid_clip_level": dict(grid_clips),
               "review_frames": dict(review_frames),
               "union_recall_x_plus_baseline": {k: (hit_union[k] / units[k] if units[k] else None) for k in units},
               "baseline_recall": {k: (hitb[k] / units[k] if units[k] else None) for k in units},
               "baseline_tp_fp_by_rule": {r: dict(c) for r, c in totbase.items()},
               "x_precision_by_rule": {r: {"TP": c["TP"], "FP": c["FP"], "precision": c["TP"] / (c["TP"] + c["FP"])}
                                       for r, c in tot.items()}}
    return summary, rows


_BASE_CACHE = {}


def baseline_flags(d, clip):
    """Baseline dms_lab check on one clip of a normalized folder (state/event rules only)."""
    key = str(d)
    if key not in _BASE_CACHE:
        issues, _ = run_checks(Path(d), CFG)
        _BASE_CACHE[key] = [i for i in issues if i.rule_id.startswith(("EVENT", "UNKNOWN", "EYE", "REVIEW", "SCHEMA"))]
    return [i for i in _BASE_CACHE[key] if i.clip_id == clip]


# ---------------------------------------------------------------------------------------------- E2
def set_eye(r, v):
    r.update(eye_left=v, eye_right=v, eye=v)


def e2_seeded(ref_dir, trials, seed):
    rng = random.Random(seed)
    ref = read(Path(ref_dir) / "states.csv")
    base_keys = {(f.rule_id, f.clip_id, f.source_frame_start, f.source_frame_end) for f in x_flags(ref)}
    R = by_clip(ref)
    # event-determining runs of the reference (start, end, family) not touching the clip edge
    ev_runs = []
    for clip, rows in R.items():
        n = len(rows)
        for fam, (ev, value, need) in EVID.items():
            field = "eye" if fam == "eye" else fam
            for s, e in bool_runs([val(rows[i], field) == value for i in range(n)], bool):
                if 0 < s and e < n - 1 and need - 2 <= e - s + 1 <= need + 1:
                    ev_runs.append((clip, fam, s, e))
    res = {}
    for kind in ("flicker", "boundary_shift", "split_event", "snap_5f"):
        cnt = defaultdict(Counter); det = 0; det_new = 0; dec = defaultdict(lambda: [0, 0])
        for t in range(trials):
            st = copy.deepcopy(ref); C = by_clip(st)
            if kind == "flicker":
                clip = rng.choice(sorted(C)); fam = rng.choice(["eye_left", "mouth", "head", "gaze"])
                L = rng.choice([1, 2])
                while True:
                    f0 = rng.randrange(5, 470)
                    win = [val(C[clip][i], fam) for i in range(f0 - 3, f0 + L + 3)]
                    if len(set(win)) == 1 and win[0] not in NOVAL:
                        break
                alt = {"eye_left": ["half", "closed"], "mouth": ["talk", "other_open"], "head": ["left", "right"],
                       "gaze": ["mirror", "other"]}[fam]
                v = rng.choice([a for a in alt if a != win[0]])
                for i in range(f0, f0 + L):
                    C[clip][i][fam] = v
                    if fam == "eye_left":
                        C[clip][i]["eye"] = "unknown"
                gt = [(clip, FAMILY[fam], f0, f0 + L - 1)]
            elif kind == "boundary_shift":
                clip, fam, s, e = rng.choice(ev_runs)
                d = rng.choice([-2, -1, 1, 2]); side = rng.choice(["start", "end"])
                field = "eye" if fam == "eye" else fam
                rows = C[clip]
                if side == "start":
                    frames = range(s + d, s) if d < 0 else range(s, s + d)
                    newv = rows[s][field] if d < 0 else rows[s - 1][field]
                else:
                    frames = range(e + 1, e + 1 + d) if d > 0 else range(e + d + 1, e + 1)
                    newv = rows[e][field] if d > 0 else rows[e + 1][field]
                for i in frames:
                    if fam == "eye":
                        set_eye(rows[i], newv)
                    else:
                        rows[i][field] = newv
                gt = [(clip, fam, min(frames), max(frames))]
                need = EVID[fam][2]; n0 = e - s + 1; n1 = n0 + (-d if side == "start" else d)
                changed = (n0 >= need) != (n1 >= need)
            elif kind == "split_event":
                long_runs = [(c, fam, s, e) for c, fam, s, e in ev_runs if e - s + 1 >= EVID[fam][2]]
                clip, fam, s, e = rng.choice(long_runs)
                L = rng.choice([1, 2]); g0 = rng.randrange(s + 4, e - 4 - L)
                for i in range(g0, g0 + L):
                    if fam == "eye":
                        set_eye(C[clip][i], "half")
                    else:
                        C[clip][i][fam] = {"mouth": "other_open", "gaze": "road"}[fam]
                gt = [(clip, fam, g0, g0 + L - 1)]
            else:  # snap_5f: annotator stepping 5 frames -> every change point of one clip moves to the next k*5+r
                clip = rng.choice(sorted(C)); r0 = rng.randrange(5)
                rows = C[clip]; n = len(rows); orig = [dict(rows[i]) for i in range(n)]
                cps = [i for i in range(1, n) if any(val(orig[i], f) != val(orig[i - 1], f) for f in STATE_FIELDS + ("eye",))]
                snapped = {i: i + ((r0 - i) % 5) for i in cps}
                for i in range(n):
                    src = max([0] + [c for c in cps if snapped[c] <= i])   # value in force at i after snapping
                    for f in STATE_FIELDS + ("eye", "review_reason", "can_review", "yawn_event", "eyes_closed_event", "phone_event"):
                        rows[i][f] = orig[src][f]
                gt = [(clip, "*", 0, n - 1)]
                for fam in ("eye", "mouth", "head", "gaze"):
                    fields = [f for f, g in FAMILY.items() if g == fam and f in STATE_FIELDS + ("eye",)]
                    diff = [i for i in range(n) if any(rows[i][f] != orig[i][f] for f in fields)]
                    gt += [(clip, fam, a0, a1) for a0, a1 in segments(diff)]
            fl = x_flags(st)
            hit = False; hit_new = False
            for f in fl:
                key = (f.rule_id, f.clip_id, f.source_frame_start, f.source_frame_end)
                ok = any(f.clip_id == g[0] and (g[1] == "*" and f.rule_id == "X_TEMP_COARSE_GRID" or
                                                g[1] != "*" and FAMILY.get(f.field, f.field) == g[1] and
                                                overlaps(int(f.source_frame_start), int(f.source_frame_end), g[2], g[3]))
                         for g in gt)
                cnt[f.rule_id]["TP" if ok else "FP"] += 1
                if key not in base_keys:
                    cnt[f.rule_id]["TP_new" if ok else "FP_new"] += 1
                hit |= ok; hit_new |= ok and key not in base_keys
            det += hit; det_new += hit_new
            if kind == "boundary_shift":
                dec[("decision_changed" if changed else "decision_same")][0] += 1
                dec[("decision_changed" if changed else "decision_same")][1] += hit
        res[kind] = {"trials": trials, "detected": det, "recall": det / trials, "detected_by_new_flag": det_new,
                     "flags": {r: dict(c) for r, c in cnt.items()},
                     **({"by_decision": {k: {"trials": v[0], "detected": v[1]} for k, v in dec.items()}} if dec else {})}
    return {"clean_reference_flags": sorted(map(list, base_keys)), "by_defect": res}


# ---------------------------------------------------------------------------------------------- E3
def e3_fixtures(dirs):
    return {Path(d).name: len(x_flags(read(Path(d) / "states.csv"))) for d in dirs if (Path(d) / "states.csv").exists()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", required=True)
    ap.add_argument("--real", nargs="+", default=[])
    ap.add_argument("--fixtures", nargs="*", default=[])
    ap.add_argument("--trials", type=int, default=40)
    ap.add_argument("--seed", type=int, default=21)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    e1, rows = e1_real(a.ref, a.real)
    e2 = e2_seeded(a.ref, a.trials, a.seed)
    e3 = e3_fixtures(a.fixtures)
    res = {"E1_real": e1, "E2_seeded": e2, "E3_fixtures_flags": e3, "seed": a.seed}
    (out / "results.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    (out / "e1_per_clip_version.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    print(json.dumps(res, indent=1)[:6000])


if __name__ == "__main__":
    main()
