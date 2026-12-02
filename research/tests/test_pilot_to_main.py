import json
from zipfile import ZipFile

import pytest

from research import collector_intake as ci
from research.pilot_to_main import convert
from research.tests.test_collector_intake import make_zip

VIDEO = b"synthetic webm bytes"


def test_pilot_zip_becomes_main_zip_with_the_same_videos(tmp_path):
    source = make_zip(tmp_path, VIDEO, split="pilot")
    before = source.read_bytes()
    target = convert(source, "N08", tmp_path / "out")
    assert source.read_bytes() == before
    data = ci.read_archive(target, allow_test=False)
    assert data["session"]["speaker_id"] == "N08" and data["session"]["split"] == "main"
    assert data["session"]["renamed_from"]["speaker_id"] == "N01"
    assert sorted(data["takes"]) == ["N08_T0_01", "N08_T1_01"]
    with ZipFile(target) as z:
        assert z.read("video/N08_T0_01.webm") == VIDEO
        texts = [z.read(n).decode("utf-8") for n in ("steps.csv", "markers.csv")]
        texts.append(json.dumps({k: v for k, v in json.loads(z.read("session.json")).items() if k != "renamed_from"}))
    assert all("N01" not in text for text in texts)
    assert {row["speaker_id"] for rows in data["steps"].values() for row in rows} == {"N08"}


@pytest.mark.parametrize("split, new_id, message", [
    ("main", "N08", "only a pilot ZIP"),
    ("pilot", "N91", "N01-N30"),
    ("pilot", "N31", "N01-N30"),
])
def test_refuses_main_zips_and_ids_outside_the_main_set(tmp_path, split, new_id, message):
    with pytest.raises(ValueError, match=message):
        convert(make_zip(tmp_path, VIDEO, split=split), new_id, tmp_path / "out")


def test_refuses_to_overwrite(tmp_path):
    source = make_zip(tmp_path, VIDEO, split="pilot")
    convert(source, "N08", tmp_path / "out")
    with pytest.raises(ValueError, match="already exists"):
        convert(source, "N08", tmp_path / "out")
