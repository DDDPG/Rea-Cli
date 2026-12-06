from pathlib import Path
import pytest

from reaper_parser import parse, emit, RPPParseError
from reaper_parser.parser import Element, Line, quote_value, tokenize
from reaper_parser.model import FieldValue
from reaper_parser import schema as rpp_schema
from rac.rpp import patch
from rac.rpp.oracle import _diff_nodes, _norm_mine


def test_b001_adjacent_quote_rejected():
    with pytest.raises(RPPParseError, match="adjacent"):
        tokenize('NAME "foo"bar')


def test_b002_quote_value_rejects_nul_byte():
    with pytest.raises(ValueError, match="NUL"):
        quote_value("bad\x00name")


def test_b003_line_serialize_rejects_corrupt_key():
    for bad_key in ("", "BAD KEY", "<TRACK", ">"):
        line = Line(key=bad_key, values=["1"], raw="", dirty=True)
        with pytest.raises(ValueError):
            line.serialize()


def test_b004_element_serialize_rejects_corrupt_tag():
    for bad_tag in ("", "TRACK BAD", ">", "<NESTED"):
        el = Element(tag=bad_tag, attrs=[], raw_open="", dirty=True)
        with pytest.raises(ValueError):
            el.serialize()


def test_b005_parse_non_rpp_long_string_and_expanduser(tmp_path, monkeypatch):
    with pytest.raises(RPPParseError):
        parse("X" * 600)
    monkeypatch.setenv("HOME", str(tmp_path))
    sample = tmp_path / "home_test.rpp"
    sample.write_text("<REAPER_PROJECT 0.1 7.0 1\n>\n", encoding="utf-8")
    doc = parse(Path("~/home_test.rpp"))
    assert doc.root.tag == "REAPER_PROJECT", "[B005] parse(Path('~/...')) failed expanduser | Hint: call source.expanduser() in _read_source()"


def test_b006_trailing_unclosed_chunk_or_stray_close_rejected():
    for bad in (
        "<REAPER_PROJECT 0.1 7.0 1\n>\n<UNCLOSED\n",
        "<REAPER_PROJECT 0.1 7.0 1\n>\n>\n",
        '<REAPER_PROJECT 0.1 7.0 1\n>\nTAIL "unterminated\n',
    ):
        with pytest.raises(RPPParseError):
            parse(bad)


def test_b007_field_value_rejects_nonfinite_float():
    fv = FieldValue("VOLPAN", 1, "nan", {"semantic_status": "confirmed", "type": "float"}, "track/VOLPAN/0")
    with pytest.raises(ValueError, match="Non-finite"):
        _ = fv.value


def test_b008_view_raw_rejects_negative_or_bool_index():
    doc = parse("<REAPER_PROJECT 0.1 7.0 1\n<TRACK\nVOLPAN 1 0\n>\n>\n")
    tr = doc.project.tracks[0]
    with pytest.raises(IndexError):
        tr.raw("VOLPAN", -1)
    with pytest.raises(TypeError):
        tr.raw("VOLPAN", True)


def test_b009_view_set_raw_rejects_bool_index_and_bad_key():
    doc = parse("<REAPER_PROJECT 0.1 7.0 1\n<TRACK\nNAME a\n>\n>\n")
    tr = doc.project.tracks[0]
    with pytest.raises(TypeError):
        tr.set_raw("NAME", False, "b")
    with pytest.raises(ValueError):
        tr.set_raw("<BAD", 0, "b")


def test_b010_track_pan_setter_creates_volpan_when_missing():
    doc = parse("<REAPER_PROJECT 0.1 7.0 1\n<TRACK\n  NAME Minimal\n>\n>\n")
    doc.project.tracks[0].pan = -0.25
    reparsed = parse(emit(doc))
    tr = reparsed.project.tracks[0]
    assert tr.volume == 1.0 and tr.pan == -0.25, "[B010] Track.pan setter failed on track without VOLPAN | Hint: seed canonical VOLPAN ['1', str(value), '-1', '-1', '1']"


def test_b011_muted_and_bypass_seed_canonical_three_fields():
    doc = parse("<REAPER_PROJECT 0.1 7.0 1\n<TRACK\n<FXCHAIN\nBYPASS 0 0 0\n<JS gain \"\"\n>\nWAK 0 0\n>\n>\n>\n")
    tr = doc.project.tracks[0]
    tr.muted = True
    assert doc.tracks()[0].find_line("MUTESOLO").values == ["1", "0", "0"], "[B011] Track.muted emitted truncated MUTESOLO | Hint: seed ['1', '0', '0']"


def test_b012_second_take_resolves_shared_item_take_metadata():
    doc = parse(
        "<REAPER_PROJECT 0.1 7.48 1\n<TRACK\n<ITEM\nPOSITION 0\nLENGTH 1\nPLAYRATE 1 1 0 -1 0 0.0025\n<SOURCE WAVE\nFILE a.wav\n>\nTAKE SEL\nPLAYRATE 1.5 1 0 -1 0 0.0025\n<SOURCE WAVE\nFILE b.wav\n>\n>\n>\n>\n"
    )
    takes = doc.project.tracks[0].items[0].takes
    meta1 = takes[0]._meta("PLAYRATE", 1)
    meta2 = takes[1]._meta("PLAYRATE", 1)
    assert meta1 is not None and meta2 is not None and meta2["type"] == meta1["type"], (
        "[B012] Take 2 lost PLAYRATE schema metadata | Hint: fall back to 'item' context for _TAKE_ALLOWED_TOKENS in Take._meta()"
    )


def test_b013_schema_load_returns_isolated_copy():
    mutated = rpp_schema.load()
    mutated["meta"]["schema_version"] = "corrupted"
    mutated["keys"].clear()
    fresh = rpp_schema.load()
    assert fresh["meta"]["schema_version"] != "corrupted" and len(fresh["keys"]) > 100, (
        "[B013] Mutating schema.load() corrupted global cache | Hint: return deepcopy from load()/key_meta()/field_meta()"
    )


def test_b014_guid_regex_enforces_uuid_shape():
    err = rpp_schema.validate_value("item", "IGUID", 1, "{---}")
    ok = rpp_schema.validate_value("item", "IGUID", 1, "{12345678-1234-1234-1234-123456789ABC}")
    assert err is not None and ok is None, f"[B014] Malformed GUID '{{---}}' accepted ({err=}, {ok=}) | Hint: enforce {{8-4-4-4-12}} hex UUID regex"


def test_b015_patch_set_value_rejects_negative_and_bool_index():
    doc = parse("<REAPER_PROJECT 0.1 7.0 1\n<TRACK\nNAME vox\n>\n>\n")
    line = doc.tracks()[0].find_line("NAME")
    with pytest.raises(IndexError):
        patch.set_value(doc, line, -1, "bad")
    with pytest.raises(TypeError):
        patch.set_value(doc, line, True, "bad")


def test_b016_patch_volume_and_pan_domain_bounds():
    doc = parse("<REAPER_PROJECT 0.1 7.0 1\n<TRACK\n>\n>\n")
    tr = doc.tracks()[0]
    for bad_vol in (-0.1, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            patch.set_track_volume(doc, tr, bad_vol)
    for bad_pan in (-1.5, 1.5, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            patch.set_track_pan(doc, tr, bad_pan)


def test_b017_patch_item_timing_bounds():
    doc = parse("<REAPER_PROJECT 0.1 7.0 1\n<TRACK\n<ITEM\nPOSITION 0\nLENGTH 1\n>\n>\n>\n")
    item = doc.tracks()[0].find_chunk("ITEM")
    for bad_pos in (-1.0, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            patch.set_item_position(doc, item, bad_pos)
    for bad_len in (0.0, -2.0, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            patch.set_item_length(doc, item, bad_len)


def test_b018_b019_marker_ops_preserve_same_id_regions():
    doc = parse('<REAPER_PROJECT 0.1 7.0 1\n  MARKER 1 0 "Region A" 1 0 1 B {11111111-1111-1111-1111-111111111111} 0\n  MARKER 1 8 "" 1\n>\n')
    patch.set_marker(doc, 1, 2.0, "Cue 1")
    markers = doc.markers()
    assert len(markers) == 3 and markers[0].values[2] == "Region A" and markers[2].values[2] == "Cue 1", (
        "[B018] set_marker overwrote region sharing ID 1 | Hint: check isrgn bit (values[3] & 1 == 0) in set_marker()"
    )
    assert patch.delete_marker(doc, 1) is True
    remaining = doc.markers()
    assert len(remaining) == 2 and all(m.values[3] == "1" for m in remaining), (
        "[B019] delete_marker deleted region sharing ID 1 | Hint: only remove non-region MARKER lines in delete_marker()"
    )


def test_b020_oracle_diff_three_token_line_not_treated_as_chunk():
    doc_a = parse("<REAPER_PROJECT 0.1 7.0 1\n  SAMPLERATE 44100 0\n>\n")
    doc_b = parse("<REAPER_PROJECT 0.1 7.0 1\n  SAMPLERATE 48000 0\n>\n")
    diffs = _diff_nodes(_norm_mine(doc_a.root), _norm_mine(doc_b.root), "root")
    assert len(diffs) == 1 and "attrs" not in diffs[0] and "44100" in diffs[0] and "48000" in diffs[0], (
        f"[B020] oracle _diff_nodes misidentified 3-token Line as Element chunk: {diffs} | Hint: tag Element tuples with '__chunk__' sentinel"
    )
