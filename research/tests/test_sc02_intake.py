import json
from zipfile import ZipFile

import pytest

from research import sc02_intake
from research.keylog_to_records import FORMAT


@pytest.fixture
def supplemental_returns(tmp_path):
    clips = [f"ZZ02-{i:02d}" for i in range(1, 46)]
    manifest = tmp_path / "manifest.csv"
    manifest.write_text(
        "blind_id,masked_media_duration_s,source_offset_s,source_end_s,participant_id,is_team_member,layers\n"
        + "".join(f"{blind},2,30,32,person{i % 15},false,N1;N2\n" for i, blind in enumerate(clips)),
        encoding="utf-8",
    )
    order = tmp_path / "order.csv"
    rows = ["# synthetic assignments", "annotator_id,position,blind_id"]
    archives = []
    for index, reviewer in enumerate(("A1", "A2", "A3")):
        assigned = clips[index:] + clips[:index]
        rows.extend(f"{reviewer},{i},{blind}" for i, blind in enumerate(assigned, 1))
        for batch in range(3):
            path = tmp_path / f"{reviewer}_batch{batch + 1}_SC02_N1N2.zip"
            with ZipFile(path, "w") as archive:
                for blind in assigned[batch * 15:(batch + 1) * 15]:
                    data = {
                        "format": FORMAT, "annotator_id": reviewer, "blind_id": blind,
                        "media_duration_s": 2.0, "manual_version": "ANNOTATION_MANUAL_N1_N2_V1.0",
                        "created_at": "2026-01-01T00:00:00Z", "work_seconds": 20,
                        "layers": {
                            "N1_function": [{"t": 0, "label": "GESTURE"}],
                            "N2_direction": [{"t": 0, "label": "NOTES"}],
                        },
                    }
                    archive.writestr(f"{reviewer}_{blind}.json", json.dumps(data))
            archives.append(path)
    order.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return manifest, order, archives


def test_intake_accepts_9_kits_in_any_order_and_keeps_all_135_keylogs(tmp_path, supplemental_returns):
    manifest, order, archives = supplemental_returns
    out = tmp_path / "supplemental"
    sc02_intake.receive(archives[::-1], manifest, order, out)
    records = [json.loads(line) for line in (out / "independent.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(records) == 270
    assert len({(row["reviewer_id"], row["blind_id"]) for row in records}) == 135
    assert all(row["start_s"] == 0 and row["end_s"] == 2 and row["record_role"] == "independent" for row in records)
    assert all("source_start_s" not in row for row in records)
    assert len(json.loads((out / "record_hashes.json").read_text(encoding="utf-8"))) == 270
    assert "135 keylogs" in (out / "coverage.md").read_text(encoding="utf-8")


@pytest.mark.parametrize(("mode", "message"), [
    ("missing", "all 9"),
    ("duplicate", "duplicate submission"),
    ("unexpected", "complete assigned SC02 kit"),
    ("duration", "playback duration"),
    ("manual", "same manual version"),
])
def test_intake_rejects_bad_submissions_before_output(tmp_path, supplemental_returns, mode, message):
    manifest, order, archives = supplemental_returns
    out = tmp_path / "unused"
    if mode == "missing":
        archives.pop()
    elif mode == "duplicate":
        archives[-1] = archives[0]
    else:
        path = archives[0]
        with ZipFile(path) as archive:
            items = {name: json.loads(archive.read(name)) for name in archive.namelist()}
        name = next(iter(items))
        if mode == "unexpected":
            items["private-not-a-keylog.json"] = items.pop(name)
        elif mode == "duration":
            items[name]["media_duration_s"] = 9.0
        else:
            items[name]["manual_version"] = "ANNOTATION_MANUAL_N1_N2_V0.9"
        with ZipFile(path, "w") as archive:
            for name, data in items.items():
                archive.writestr(name, json.dumps(data))
    with pytest.raises(ValueError, match=message):
        sc02_intake.receive(archives, manifest, order, out)
    assert not out.exists()
