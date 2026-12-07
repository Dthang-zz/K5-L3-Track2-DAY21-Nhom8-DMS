"""Tests for the bonus B temporal checker: valid cases must stay silent, invalid cases must be flagged.
Run from the repo root:  python -m pytest submission/bonus -q
"""
from pathlib import Path

import pytest

from dms_lab.config import load_config
from dms_lab.student_extensions.protocol import Extension, ExtensionContext
from submission.bonus.x_temporal import EXTENSION

CFG = load_config(None)
BASE = dict(eye_left="open", eye_right="open", eye="open", mouth="closed", head="front", gaze="road",
            review_reason="none", can_review="false", yawn_event="false", eyes_closed_event="false", phone_event="false")


def clip(n=200, segs=(), outside=(), cid="t-c1"):
    """segs: [(start, end, {field: value})] applied in order; eye_* shortcut 'eyes' sets left/right/eye."""
    rows = [dict(BASE, clip_id=cid, source_frame=str(i), visible_track="1") for i in range(n)]
    for a, b, kv in segs:
        for i in range(a, b + 1):
            kv2 = dict(kv)
            if "eyes" in kv2:
                v = kv2.pop("eyes"); kv2.update(eye_left=v, eye_right=v, eye=v)
            rows[i].update(kv2)
    for i in outside:
        rows[i]["visible_track"] = "0"
    return rows


def flags(states, rule=None):
    out = EXTENSION.run(ExtensionContext(Path("."), CFG, states, [], [], []))
    assert all(i.rule_id.startswith("X_") and i.rule_id in EXTENSION.rule_ids for i in out)
    return [i for i in out if rule is None or i.rule_id == rule]


def test_protocol_and_read_only():
    assert isinstance(EXTENSION, Extension)
    st = clip(segs=[(50, 65, {"eyes": "closed"})])
    snapshot = [dict(r) for r in st]
    flags(st)
    assert st == snapshot                       # never mutates labels


# ---------------------------------------------------------------- valid: must NOT flag
@pytest.mark.parametrize("segs", [
    [],                                                                   # all open, road
    [(40, 43, {"eyes": "closed"})],                                       # 4 f blink: far below threshold
    [(39, 39, {"eyes": "half"}), (40, 64, {"eyes": "closed"}), (65, 65, {"eyes": "half"})],   # 25 f closure
    [(80, 99, {"mouth": "talk"}), (120, 160, {"mouth": "yawn"})],          # talk, 41 f yawn
    [(60, 64, {"head": "left", "gaze": "mirror"})],                       # 5 f glance: real change, not flicker
])
def test_valid_cases_silent(segs):
    assert flags(clip(segs=segs)) == []


def test_closed_eye_with_touching_lids_and_outside_gap_not_flicker():
    st = clip(segs=[(100, 101, {"mouth": "occluded", "review_reason": "occlusion"})], outside=range(30, 32))
    assert flags(st, "X_TEMP_FLICKER") == []    # unknown/occluded/outside are not flicker


def test_partial_edge_run_left_to_base_rule():
    st = clip(n=100, segs=[(85, 99, {"eyes": "closed"})])   # 15 f touching the clip end
    assert flags(st, "X_TEMP_NEAR_THRESHOLD") == []


# ---------------------------------------------------------------- invalid: must flag
@pytest.mark.parametrize("n,flagged", [(13, False), (14, True), (15, True), (16, True), (17, True), (18, False)])
def test_near_threshold_eyes_15_16(n, flagged):
    st = clip(segs=[(50, 50 + n - 1, {"eyes": "closed"})])
    assert bool(flags(st, "X_TEMP_NEAR_THRESHOLD")) == flagged


@pytest.mark.parametrize("n,flagged", [(27, False), (28, True), (29, True), (30, True), (31, True), (32, False)])
def test_near_threshold_yawn_and_phone_29_30(n, flagged):
    st = clip(segs=[(50, 50 + n - 1, {"mouth": "yawn"}), (120, 120 + n - 1, {"gaze": "phone", "head": "down"})])
    got = flags(st, "X_TEMP_NEAR_THRESHOLD")
    assert len(got) == (2 if flagged else 0)


@pytest.mark.parametrize("field,val", [("mouth", "talk"), ("head", "left"), ("gaze", "mirror"), ("eye_left", "half")])
@pytest.mark.parametrize("length", [1, 2])
def test_flicker_detected(field, val, length):
    st = clip(segs=[(70, 70 + length - 1, {field: val})])
    got = flags(st, "X_TEMP_FLICKER")
    assert [(i.field, i.source_frame_start, i.source_frame_end) for i in got] == [(field, 70, 70 + length - 1)]


def test_flicker_three_frames_is_a_change():
    assert flags(clip(segs=[(70, 72, {"mouth": "talk"})]), "X_TEMP_FLICKER") == []


def test_evidence_gap_splits_event():
    st = clip(segs=[(50, 59, {"eyes": "closed"}), (60, 61, {"eyes": "half"}), (62, 69, {"eyes": "closed"})])
    got = flags(st, "X_TEMP_EVIDENCE_GAP")
    assert [(i.source_frame_start, i.source_frame_end) for i in got] == [(60, 61)]


def test_evidence_gap_not_when_gap_unobservable_or_long():
    occl = clip(segs=[(50, 59, {"eyes": "closed"}), (60, 61, {"eyes": "occluded"}), (62, 69, {"eyes": "closed"})])
    long_gap = clip(segs=[(50, 59, {"eyes": "closed"}), (60, 64, {"eyes": "open"}), (65, 74, {"eyes": "closed"})])
    assert flags(occl, "X_TEMP_EVIDENCE_GAP") == [] and flags(long_gap, "X_TEMP_EVIDENCE_GAP") == []


def test_coarse_grid_detects_5_frame_stepping_on_any_residue():
    segs = [(a, a + 9, {"mouth": "talk"}) for a in range(21, 400, 40)]       # changes at 21, 31, 61, 71 ... (== 1 mod 5)
    got = flags(clip(n=480, segs=segs), "X_TEMP_COARSE_GRID")
    assert len(got) == 1 and "% 5 == 1" in got[0].observed


def test_coarse_grid_silent_on_frame_accurate_boundaries():
    starts = [17, 53, 98, 141, 187, 232, 279, 333, 371, 419]                 # mixed residues
    segs = [(a, a + 6 + (a % 4), {"mouth": "talk"}) for a in starts]
    assert flags(clip(n=480, segs=segs), "X_TEMP_COARSE_GRID") == []
