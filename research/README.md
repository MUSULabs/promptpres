---
doc: research/README
version: v1.1
date: 2026-11-24
status: OWNER_APPROVED / ADVISOR_APPROVED
decisions: D-067, D-069
implementation: TARGET DESIGN — nothing in this folder is implemented in the production pipeline; research tools only
owner_approval: approved 2026-11-22
advisor_approval: approved 2026-11-22 (project title unchanged)
---

# research/ — N1/N2 research protocol (Scope Freeze v1.0)

This folder is the **repository authority** for the executable parts of the N1/N2 research: the annotation
schema, the annotation manual version used with the data, the experiment protocol, manifests and label
provenance rules. Project scope, decisions, plan and thesis narrative live in the vault
(`Knowledge/01_Project/SCOPE_FREEZE_V1.md`, `Knowledge/00_Control/DECISIONS.md` D-067).

**CURRENT IMPLEMENTATION** = Spec v2.4 legacy N1 (hand-still spans) and N2 (head yaw/pitch rule) in
`worker/criteria/n1.py`, `n2.py`. **FROZEN TARGET** = the designs in these files. The legacy N1/N2 is not
a production fallback for the target design (see `SCOPE_FREEZE_V1.md` §6).

| File | What it fixes |
|---|---|
| [SCOPE_FREEZE_V1.md](SCOPE_FREEZE_V1.md) | Label spaces, gates, prohibitions (summary; vault is authority for scope) |
| [ANNOTATION_MANUAL_N1_N2_V1.md](ANNOTATION_MANUAL_N1_N2_V1.md) | How people label N1 and N2, decision rules, edge cases |
| [LABEL_PROVENANCE_V1.md](LABEL_PROVENANCE_V1.md) | GOLD_MANUAL vs SILVER_ASSISTED, provenance fields, AI pre-annotation rules |
| [EXPERIMENT_PROTOCOL_V1.md](EXPERIMENT_PROTOCOL_V1.md) | Speaker roles, nested LOSO, baselines, metrics, deployment gate |
| [EXPERT_MICROVALIDATION_V1.md](EXPERT_MICROVALIDATION_V1.md) | IOC addendum + blind forced-choice clip review (10–15 min) |
| [schemas/n1_n2_labels_v1.schema.json](schemas/n1_n2_labels_v1.schema.json) | One annotation record (JSON Schema 2020-12) |
| [manifests/pilot_manifest_TEMPLATE.csv](manifests/pilot_manifest_TEMPLATE.csv) | Column template with one invented row. The real 15-item pilot manifest is **private research data outside git** |
| [tests/](tests/) | All research tests (schema matrix, validator, ELAN and keylog converters, pilot intake, masked media, agreement report, extractor v2, model experiment): `python -m pytest research/tests -q`, also run in CI |
| [validate_labels.py](validate_labels.py) | Phase 2 semantic validator (LABEL_PROVENANCE_V1 §6): time order, media and source times, accepted, consensus, immutability, coverage, audit pairs |
| [labeler/index.html](labeler/index.html) | D-069 offline labeller: load one assigned folder, review N1 then N2 per clip and download a ZIP of individual keylogs (CSP `default-src 'none'`) |
| [keylog_to_records.py](keylog_to_records.py) | D-069: labeller `.json` → JSONL records (same as the ELAN converter), contiguous spans, short spans merged, optional `--manifest` validation and `--times` work minutes |
| [pilot_intake.py](pilot_intake.py) | D-069: checks the three pilot ZIPs (A1–A3, 15 keylogs each, durations vs the private manifest), converts and validates them and writes the private agreement report |
| [elan_to_records.py](elan_to_records.py) | Phase 2: ELAN `.eaf` → JSONL records (GOLD independent), then the validator; also writes the template |
| [elan/n1_n2_template_v1.etf](elan/n1_n2_template_v1.etf) | ELAN template generated from `elan_to_records.py` (tiers and vocabularies = the schema label sets) |
| [features/README.md](features/README.md) | Phase 2 local extractor v2: per-frame feature table on a 10 fps grid, column list, versions (draft, locked before the first outer LOSO run) |
| [model/README.md](model/README.md) | D-069: speaker-disjoint (nested LOSO) experiment runner, baselines and report; verified on synthetic data only (`python -m research.model --smoke`, gates `synthetic_only`); deps `model/requirements.txt` |
| [make_masked_media.py](make_masked_media.py) | Phase 2 custodian tool: cuts `<blind_id>.mp4` copies (no metadata) and writes the private manifest with `source_offset_s` |
| [agreement_report.py](agreement_report.py) | Phase 2: spans → 0.5 s bins, Fleiss/Cohen κ, confusion matrices and class coverage per layer (EXPERIMENT_PROTOCOL_V1 §4.3–§4.5) |
| [forms/expert_items_v1.csv](forms/expert_items_v1.csv) | 16 expert item slots (segments chosen after the pilot) |
| [forms/expert_answer_key_TEMPLATE.csv](forms/expert_answer_key_TEMPLATE.csv) | Column template with one made-up row. The real key is a **private research artifact outside this repository** (git-ignored) |
| [forms/expert_form_spec_v1.md](forms/expert_form_spec_v1.md) | Form layout, Thai instructions, timing, clip access |

**This repository holds protocol, schema and templates only. Real mappings, manifests, labels and answer keys are private research data kept outside git** (vault `Data/Research_Private/`, git-ignored; `.gitignore` also catches real files under `research/manifests/` and `research/labels/`). Review bundles must not contain real clip IDs, participant IDs, scenario mappings, media paths, behavioural audit notes or expected difficulty.

CSV files start with `#` metadata lines; read them with `pandas.read_csv(path, comment="#")`.
No video, label or answer from a real clip may be committed here (CLAUDE.md rule 7); the CSVs hold IDs and
rules only.

## วิธีติดป้าย (ผู้ติดป้าย A1–A3, D-069)

1. เปิด `labeler.html` ในชุดด้วย Chrome แล้วกด **เปิดโฟลเดอร์ชุดงาน** เลือกโฟลเดอร์ A1, A2 หรือ A3 ของตนเอง หน้าเว็บอ่านไฟล์ลำดับและเปิดคลิปแรกที่ยังทำไม่ครบ กด **ลองคลิปฝึก** เพื่อฝึกกับ `PRACTICE-01` แยกจากชุดจริง
2. ดูคลิปสองรอบตาม[คู่มือ](ANNOTATION_MANUAL_N1_N2_V1.md) กดป้ายแรกที่วินาที 0 แล้วคลิกป้ายหรือกด `1`–`4` ตอนพฤติกรรมเปลี่ยน กด **จบรอบมือ** เพื่อเริ่มรอบการมองที่วินาที 0 แล้วกด **ตรวจแล้ว** เพื่อไปคลิปถัดไป
3. `A` คือไม่แน่ใจ (`ambiguous`) และ `H` คือเริ่มหรือจบการถือโน้ต ใช้ **ดูและแก้ขอบเวลา** เพื่อย้อนตรวจ หรือ `Ctrl+Z` เพื่อย้อนการแก้ล่าสุด เมื่อกลับมา ให้เปิดหน้าเดิมด้วยเบราว์เซอร์เดิมแล้วเลือกชุดอีกครั้ง
4. เมื่อครบ 15 คลิป กด **ดาวน์โหลด ZIP** เช่น `A2_pilot_N1N2.zip` แล้วส่งทาง Drive จำกัดสิทธิ์ ใน ZIP มี JSON 15 ไฟล์ชื่อ `<รหัสผู้ติดป้าย>_<blind_id>.json` หากต้องทำทีละไฟล์ ให้ใช้ **เปิดคลิปเดียว** และเลือก **ดาวน์โหลด JSON คลิปนี้** จากเมนูคีย์ลัดและตัวเลือกเมื่อยืนยันครบสองรอบ
5. ติดป้ายอย่างอิสระโดยใช้คลิปปิดบัง คู่มือ และลำดับในชุดของตนเอง ห้ามเปิดป้ายของผู้อื่น คลิปต้นฉบับ หรือ manifest และห้ามใช้ผลของระบบหรือ AI ระหว่างติดป้าย

ผู้ดูแลข้อมูลแตก ZIP รายคน ตรวจให้ครบ 15 ไฟล์ตามลำดับที่แจก แล้วแปลงด้วย `python -m research.keylog_to_records <ไฟล์ .json> -o <labels.jsonl> --manifest <manifest ส่วนตัว> --times <เวลา.csv>` จากนั้นรัน `validate_labels.py ... --hashes <ไฟล์ส่วนตัว> --record-hashes` เพื่อล็อกป้ายอิสระ และ `agreement_report.py` สำหรับ κ

ทดสอบหน้าติดป้ายออฟไลน์จากราก repo ด้วย `node research/labeler/test.cjs` ใช้ Playwright จาก `npm ci --prefix web` พร้อม Chrome, ffmpeg และ dependencies Python ของ research

**ทางสำรอง ELAN:** แม่แบบ `elan/n1_n2_template_v1.etf` บันทึก `<รหัส>_<blind_id>.eaf` แล้วแปลงด้วย `python -m research.elan_to_records` (ติดเฉพาะแถวตาม D-069)
