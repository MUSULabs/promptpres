import json
from zipfile import ZipFile

import pytest

from research.keylog_to_records import FORMAT
from research.pilot_intake import PILOT_CLIPS, main


def write_pilot(tmp_path):
    ids = [f"ZZ00-{i:02d}" for i in range(1, PILOT_CLIPS + 1)]
    manifest = tmp_path / "manifest.csv"
    columns = "blind_id,masked_media_duration_s,source_offset_s,source_end_s,participant_id,is_team_member,layers\n"
    manifest.write_text(columns + "".join(f"{blind},2,0,2,person{i},false,N1;N2\n" for i, blind in enumerate(ids)),
                        encoding="utf-8")
    archives = []
    for number in (1, 2, 3):
        reviewer = f"A{number}"
        path = tmp_path / f"{reviewer}.zip"
        archives.append(str(path))
        with ZipFile(path, "w") as archive:
            for i, blind in enumerate(ids):
                data = {"format": FORMAT, "annotator_id": reviewer, "blind_id": blind, "media_duration_s": 2.0,
                        "created_at": "2026-01-01T00:00:00Z", "work_seconds": 5,
                        "layers": {"N1_function": [{"t": 0, "label": "GESTURE" if i % 2 else "REST_OR_HOLD"}],
                                   "N2_direction": [{"t": 0, "label": "NOTES" if i % 2 else "CAMERA_REGION"}]}}
                archive.writestr(f"{reviewer}_{blind}.json", json.dumps(data))
    return manifest, archives


def test_complete_pilot_writes_validated_independent_labels_and_report(tmp_path):
    manifest, archives = write_pilot(tmp_path)
    out = tmp_path / "report"
    assert main([*archives, "--manifest", str(manifest), "--out", str(out)]) == 0
    labels = (out / "independent.jsonl").read_text(encoding="utf-8").splitlines()
    hashes = json.loads((out / "record_hashes.json").read_text(encoding="utf-8"))
    assert len(labels) == len(hashes) == 3 * PILOT_CLIPS * 2
    report = (out / "agreement_report.md").read_text(encoding="utf-8")
    assert "pass (≥ 0.70)" in report and "person0" not in report


def test_pilot_requires_all_three_reviewers_before_writing(tmp_path):
    manifest, archives = write_pilot(tmp_path)
    out = tmp_path / "report"
    with pytest.raises(ValueError, match="one complete ZIP each"):
        main([archives[0], archives[0], archives[2], "--manifest", str(manifest), "--out", str(out)])
    assert not out.exists()
