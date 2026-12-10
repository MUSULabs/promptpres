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
| [tests/](tests/) | All research tests (schema matrix, validator, ELAN and keylog converters, pilot intake, D-071 collector intake, masked media, agreement report, extractor v2, model experiment): `python -m pytest research/tests -q`, also run in CI |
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
| [collector/index.html](collector/index.html) | D-071 offline recorder (v1.7): up to 30 standing speakers N01–N30 (D-075), scripted takes T0–T3 with timed on-screen cues, review and retake, one ZIP per speaker (CSP `default-src 'none'`); `node research/collector/test.cjs` runs it with Chrome's fake camera |
| [collector_intake.py](collector_intake.py) | D-071: checks a recorder ZIP, converts each clip to 30 fps mp4, appends the private register (outside git) and writes DRAFT cue labels (`cue_derived`, `verified: false`) for people to check |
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
4. เมื่อครบ 15 คลิป กด **ดาวน์โหลด ZIP** เช่น `A2_pilot_N1N2.zip` แล้วส่งทาง Drive จำกัดสิทธิ์ (เฉพาะนำร่อง SC02 ปี 2569 · ชุด D-071 ห้ามใช้ Drive ใช้ USB ตาม D-082) ใน ZIP มี JSON 15 ไฟล์ชื่อ `<รหัสผู้ติดป้าย>_<blind_id>.json` หากต้องทำทีละไฟล์ ให้ใช้ **เปิดคลิปเดียว** และเลือก **ดาวน์โหลด JSON คลิปนี้** จากเมนูคีย์ลัดและตัวเลือกเมื่อยืนยันครบสองรอบ
5. ติดป้ายอย่างอิสระโดยใช้คลิปปิดบัง คู่มือ และลำดับในชุดของตนเอง ห้ามเปิดป้ายของผู้อื่น คลิปต้นฉบับ หรือ manifest และห้ามใช้ผลของระบบหรือ AI ระหว่างติดป้าย

ผู้ดูแลข้อมูลแตก ZIP รายคน ตรวจให้ครบ 15 ไฟล์ตามลำดับที่แจก แล้วแปลงด้วย `python -m research.keylog_to_records <ไฟล์ .json> -o <labels.jsonl> --manifest <manifest ส่วนตัว> --times <เวลา.csv>` จากนั้นรัน `validate_labels.py ... --hashes <ไฟล์ส่วนตัว> --record-hashes` เพื่อล็อกป้ายอิสระ และ `agreement_report.py` สำหรับ κ

ทดสอบหน้าติดป้ายออฟไลน์จากราก repo ด้วย `node research/labeler/test.cjs` ใช้ Playwright จาก `npm ci --prefix web` พร้อม Chrome, ffmpeg และ dependencies Python ของ research

**ทางสำรอง ELAN:** แม่แบบ `elan/n1_n2_template_v1.etf` บันทึก `<รหัส>_<blind_id>.eaf` แล้วแปลงด้วย `python -m research.elan_to_records` (ติดเฉพาะแถวตาม D-069)

## วิธีอัดคลิปชุดใหม่ (ผู้คุมการอัด D-071)

เครื่องอัด v1.5 มีบทอ่าน 45 เรื่อง เพิ่มเรื่อง 31–45 จากโครงงานรุ่นพี่ ใช้ T0 อ่านปกติและ T1–T3 อ่านตามคำสั่ง พิมพ์ใบโน้ต T2 ตามรหัสผู้พูดได้ ฝังบทจาก `reading_scripts.txt` และ `archive_reading_scripts.txt` ด้วย `python research/collector/build_readings.py` จากราก repo สร้างเล่มเสริมด้วย `node research/collector/print_readings.cjs <output.pdf> --archive` [คู่มืออัดสองจอ](../../../Documents/Collection/D071_Collector_Two_Screen_Quick_Guide.md)

ZIP สถานการณ์ v2 จาก v1.4 และ v1.5 อยู่ใต้ `field_reading/` ชุดทดลองย่อเวลาใช้ `--demo` และออกไปที่ `field_demo_reading/` ทะเบียนใช้ `speech_mode` เป็น `read_baseline` หรือ `read_cued` และบันทึกหมายเลขเรื่องกับรุ่นบท ไฟล์ `session.json` บันทึกรุ่นคลังบท ไฟล์ `steps.csv` บันทึกรหัสประโยคและข้อความที่อ่าน งานที่เริ่มจาก v1.4 เปิดทำต่อจากไฟล์รุ่นนั้น ส่วน ZIP สถานการณ์ v1 ใช้เส้นทางและความหมาย T0 ตามรุ่นที่อัด

ผู้ดูแลเปิด `research/collector/Open_D071_ZIP.cmd` หรือรัน `python -X utf8 -m research.field_handoff N91_D071.zip` จากราก repo ใช้ Python พร้อมชุดไลบรารีใน `research/collector/requirements.txt`, ไฟล์โมเดล MediaPipe ของ research และ FFmpeg/FFprobe บน PATH รายงานและชุดงานอยู่ใน `Data/Research_Private/D071/field/<รหัสผู้พูด>/<sha256 ของ ZIP>/` ไฟล์ `current.json` ระบุเวอร์ชันล่าสุดของผู้พูด การนำเข้าเดิมเปิดผลเดิม ส่วนการอัดแก้เก็บ ZIP ทั้งสองรุ่นและประวัติตำแหน่งเทก เวอร์ชันทดสอบย่อเวลาใช้ `--demo` และออกไปที่ `field_demo/`

หลังตรวจจุดเตือน ให้กด **สร้างชุดแจกงานทุกคน** ในแถว "ทุกผู้พูด" ของโปรแกรมรับไฟล์ (D-082) ได้โฟลเดอร์ละผู้ติดป้ายใน `handout/<วันที่>/` พร้อม `เริ่มที่นี่.html` (โฟลเดอร์ `kits/` และ `cue_review/` ในชุดงานรายผู้พูดเป็นต้นทางของชุดแจกงาน ไม่ต้องแจกเอง) เมื่อรับผลแล้วเปิด `workflow/results/` ของ ZIP ที่เลือกเพื่อดูสถานะและไฟล์วิจัย `independent.jsonl` เก็บป้าย T0 อิสระ `visual_audit.jsonl` เก็บการติดป้ายอิสระบนเทกมีคำสั่ง `cue_reviewed.jsonl` เก็บผลตรวจ T1/T2 `cue_reviewed_audio.jsonl` เก็บผลตรวจ T3 (มีเฉพาะงานก่อน D-081 ตอนนี้ไม่มีงานตรวจป้ายร่าง T3 แล้ว) และ `gt_events.csv` เก็บป้ายเสียงที่จับคู่กับรหัสต้นทางแล้ว `adjudication.json` เก็บจุดที่ผู้ติดป้ายสองคนเห็นต่าง (ชุดตรวจ D-082 รวมตามกติกา ไม่มีผู้ตัดสิน ดู `python -m research.field_audit`) ผลต้นฉบับที่รับไว้ย้อนดูได้จากใบรับไฟล์ในโฟลเดอร์ `returns/` ของผู้พูด

1. **ก่อนเริ่มผู้พูดแต่ละคน** ให้ผู้พูดลงนามใบยินยอมกระดาษ แล้วผู้ดูแลเก็บใบไว้ (โปรแกรมไม่มีใบยินยอม) ให้ผู้พูดเตรียมหัวข้อ 2–3 นาทีและกระดาษโน้ต 1 แผ่น ผู้พูดยืนห่างกล้องราว 2–3 เมตร กล้องอยู่ระดับอก และจอแล็ปท็อปอยู่ใกล้กล้องเพื่อให้ผู้พูดอ่านคำสั่งได้
2. เปิด Collector รุ่นภาคสนามที่ระบุใน STATUS ด้วย Chrome หรือ Edge เลือกประเภทงานแล้วกรอก**รหัสผู้พูด** (ชุดหลัก N01–N30 ตาม D-075, นำร่อง N91/N92, ทดลองเครื่องใช้รหัสว่างที่ผู้ดูแลแจก) เลือกว่าเป็นสมาชิกทีมหรือไม่ ติ๊กว่าลงนามใบยินยอมแล้ว กด **เลือกโฟลเดอร์เก็บงาน** เพื่อให้บันทึกลงโฟลเดอร์ทันทีหลังยืนยันแต่ละเทก ถ้าไม่เลือก โปรแกรมจะดาวน์โหลดไฟล์แทน
3. หน้า**ตรวจกล้อง**: จัดให้ศีรษะอยู่ในวงบน เข่าอยู่ใกล้เส้นล่าง และมือทั้งสองข้างอยู่ในกรอบเหลือง ทั้งตอนพักมือและตอนยกมือ ดูแถบแสงและเสียง ตารางค่ากล้องควรเป็น 1280×720 30 fps และระบบตัดเสียงสะท้อน ลดเสียงรบกวน และปรับระดับเสียงอัตโนมัติต้อง**ปิด** กด **อัดทดสอบ 20 วินาที** ดูและฟังคลิปทดสอบ แล้วติ๊กยืนยัน
4. หน้า**รายการเทก** มีทั้งหมด 7 เทกตามลำดับ: T0 นำเสนอตามธรรมชาติ 2–3 นาที (ไม่มีคำสั่ง กด **จบเทก** ได้หลัง 2 นาที) แล้วตามด้วย T1 มือ, T2 การมอง และ T3 เสียง ซึ่งอัดเทกละ 2 รอบ ลำดับขั้นในแต่ละรอบสุ่มจากรหัสผู้พูด ทุกขั้นจะมีช่วงพักเตรียมตัว 3 วินาทีก่อน (ช่วงนี้ไม่นำไปใช้เป็นป้าย) และมีเสียงบี๊บตอนเริ่มขั้น T1 และ T2 จบด้วยช่วงสลับเร็ว ระหว่างอัด ถ้าเห็นอะไรผิดปกติให้กด `M` เพื่อทำเครื่องหมายไว้ช่วยค้นหาภายหลัง เครื่องหมายนี้ไม่ใช่ป้าย
5. หลังอัดแต่ละเทก ให้กด **ดูต้นเทก**, **ดูกลางเทก** และ **ดูท้ายเทก** ให้ครบ ถ้าใช้ได้ให้กด **ใช้เทกนี้** ถ้าไม่ได้ให้เลือกเหตุผลแล้วกด **อัดเทกนี้ใหม่** เทกที่อัดใหม่จะได้เลขไฟล์ถัดไป และเหตุผลจะบันทึกไว้ใน `session.json` ถ้าเบราว์เซอร์ปิดหรือเครื่องค้าง ให้เปิดหน้าเดิมด้วยเบราว์เซอร์เดิมแล้วกด **ทำต่อ Nxx** ส่วนเทกที่อัดค้างไว้ต้องอัดใหม่
6. เมื่ออัดครบ ให้กด **ส่งออก ZIP ของผู้พูดนี้** จะได้ไฟล์ `Nxx_D071.zip` ซึ่งมี `video/<รหัส>_<เทก>_<nn>.webm`, `steps.csv` (เวลาเริ่มและจบของทุกขั้นเป็นวินาทีของวิดีโอ), `markers.csv` และ `session.json` (ค่ากล้องและไมค์ที่ใช้จริง) ส่งไฟล์ด้วย USB เท่านั้น (D-082) ห้ามใช้ไดรฟ์และห้ามขึ้น Cloud ของระบบ เมื่อผู้ดูแลรับไฟล์แล้ว ให้กด **ลบข้อมูลผู้พูดนี้ออกจากเบราว์เซอร์**

ผู้ดูแลข้อมูลรับ ZIP ด้วย `python -m research.collector_intake Nxx_D071.zip` จากราก repo สคริปต์จะตรวจชื่อไฟล์ ใบยินยอม และ sha256 แปลงคลิปเป็น mp4 30 fps แล้วเขียนลงโฟลเดอร์ส่วนตัว `Data/Research_Private/D071/` ของ vault ซึ่งอยู่นอก git ได้แก่ `media/`, `sessions/`, ทะเบียน `register.csv` (1 แถวต่อคลิป) และ `drafts/Nxx_cue_draft.jsonl` ไฟล์สุดท้ายนี้เป็น**ป้ายร่าง**จากเวลาคำสั่ง โดยตัด 0.5 วินาทีแรกหลังคำสั่งและไม่รวมช่วงพัก ป้ายร่างทุกแถวมีค่า `label_source: cue_derived` และ `verified: false` เพราะบอกเพียงว่าผู้พูดถูกสั่งให้ทำอะไร ไม่ใช่สิ่งที่คนดูเห็นจริง จึงต้องให้คนตรวจแก้ก่อนนำไปใช้ ป้ายของ T3 ส่วนใหญ่มี `scope: contains` ซึ่งหมายถึงเสียงเกิดขึ้นที่ใดที่หนึ่งในขั้นนั้น จึงต้องให้คนระบุเวลาที่แน่นอนเอง ส่วน T0 ไม่มีป้ายร่าง และต้องติดป้ายอิสระ

ทดสอบด้วย `node research/collector/test.cjs` ซึ่งใช้กล้องและไมค์จำลองของ Chrome กับ `?time_scale=0.05` (โหมดย่อเวลา หน้าเว็บขึ้นแถบแดง และสคริปต์รับ ZIP แบบนี้เฉพาะเมื่อใส่ `--allow-test`) และ `python -m pytest research/tests/test_collector_intake.py -q`

## ตรวจ ZIP practice จากอุปกรณ์จริง

ปุ่มอัดทดสอบ 20 วินาทีใช้ดูภาพและฟังเสียงในหน้าโปรแกรม เพื่อให้ตรวจ ZIP ได้ ให้เปิดเซสชัน `practice` แล้วกดรับเทก T1 อย่างน้อยหนึ่งเทกก่อนส่งออก ใช้รหัสทดสอบที่ไม่ซ้ำกับผู้พูดจริง เปรียบเทียบรุ่นจากบันทึกภาคสนาม และใช้ปลายทางใหม่ใต้ `Data/Research_Private/D071/hardware-test/` หรือโฟลเดอร์นอก Git

```text
python -m research.practice_check <practice.zip> --out <private-output> --expect-tool-version <tool-version>
```

ผล `practice_report.md` แสดงค่าตั้งกล้องและไมค์ตอนเริ่มแต่ละเทกจากเวลาใน `session.json` พร้อมขนาดและเฟรมเรต MP4 หลังแปลง ป้าย DRAFT_CUE และผลวัดหน้า ตา ข้อมือ และเสียงตามค่าคัด SC02 ให้เปิดคลิปจริงซ้ำเพื่อยืนยันกรอบภาพและเสียงเบา รหัสออก 0 คือผ่านค่าอ้างอิง 1 คือมีค่าต้องทบทวน และ 2 คือตรวจ ZIP ไม่สำเร็จ หากนำเข้าไม่สำเร็จสามารถแก้ไฟล์แล้วลองใช้ปลายทางเดิมได้

## รับป้ายและตรวจแก้ D-071

จากรากโค้ด ใช้สาม ZIP ชุด pilot เดิมสำหรับรายงาน κ ส่วน SC02 เสริมใช้เก้า ZIP จาก A1–A3 ชุดละ 15 คลิป ชื่อไฟล์ชุดเสริมมีเลข batch ส่งออกจากโฟลเดอร์ที่ชื่อ `A1_batch1` เป็นต้น

```text
python -m research.pilot_intake <three-pilot-zips> --manifest <private-pilot_v2.csv> --out <new-private-output>
python -m research.sc02_intake <nine-sc02-zips> --manifest <private-sc02_set_v1.csv> --order <private-sc02_set_v1_annotator_order.csv> --out <new-private-output>
```

เก็บผล SC02 เสริมในปลายทางใหม่ใต้ `Data/Research_Private/D071/sc02-annotations/` หรือโฟลเดอร์นอก Git สคริปต์ยืนยันความตรงกับชุดที่แจกและเก็บผลอิสระครบ 135 keylogs การเลือกคู่และตัดสิน consensus ใช้โปรโตคอลของทีมในขั้นถัดไป

- D-082: `python -m research.field_handout --private-root <Data/Research_Private/D071>` รวมงานของทุกผู้พูดเป็นโฟลเดอร์ละผู้ติดป้ายใต้ `handout/<วันที่>/` (ตรวจ SHA-256 ไม่เขียนทับ) พร้อมแอปติดป้าย [workbench](workbench/index.html) เป็น `เริ่มที่นี่.html` และรายการงาน `ข้อมูลงาน.json` (5 ธ.ค.: เลือกโฟลเดอร์ครั้งเดียว ทำทั้ง 3 งาน บันทึกผลลง `ส่งคืน/` เอง ทดสอบด้วย `node research/workbench/test.cjs` · ภาพหน้าจอจากคลิปสังเคราะห์ `node research/handout_guide/make_screens.cjs`) · `field_returns.receive_all` รับโฟลเดอร์ `ส่งคืน` ของทุกคนในครั้งเดียว · `python -m research.field_audit --field-root … --out …/D071/audit/v1` รวมป้าย A2/A3 ของชุดตรวจ T0 และรายงานเทียบ · ปุ่มทั้งหมดอยู่ในหน้าต่าง `Open_D071_ZIP.cmd` แถว "ทุกผู้พูด"
- ใน [labeler](labeler/index.html) เลือก **ตรวจแก้ป้ายร่าง** แล้วเลือกโฟลเดอร์งานครั้งเดียว (รายการคลิปมีสถานะ รหัสผู้ตรวจล็อกตามชื่อโฟลเดอร์ งานค้างบันทึกในเบราว์เซอร์ · ทางสำรองเลือก MP4 และ JSONL ทีละคู่) ป้าย `DRAFT_CUE` จาก intake ช่วง `contains` ต้องกรอกเวลาจริง สำหรับ N1 แก้ช่อง **ถือโน้ต** แยกจากป้ายและเวลาได้ ช่วงมือและการมองที่ภาพตรงคำสั่งกด **ยืนยันทุกช่วงที่ดูวิดีโอครบแล้ว** ได้ทีเดียวเมื่อเล่นช่วงนั้นแล้วอย่างน้อย 90% (D-081) ผล `CUE_REVIEWED` เก็บ `original_draft` และ `final_flags`
- เปิด [ตัวติดป้าย S3](listen/index.html) ด้วย Chrome หรือ Edge แล้วเลือกโฟลเดอร์ `2_ฟังเสียง_<รหัส>` ครั้งเดียว (รหัสผู้ติดป้ายจากชื่อโฟลเดอร์ งานค้างบันทึกในเบราว์เซอร์ D-082) หรือเลือกไฟล์ที่มีแทร็กเสียงกับรหัสผู้ติดป้ายทีละไฟล์ ถ้าชื่อไฟล์เป็นรหัสของโครงการ หน้าจะยึดรหัสนั้น ถ้าเป็นชื่ออื่น ให้กรอกรหัสคลิปก่อนเริ่มติดป้าย หลังบันทึกครั้งแรกหรือกดยืนยันว่าฟังครบ หน้าจะล็อกรหัสทั้งสอง ถ้าต้องแก้รหัสที่กรอก ให้เปิดไฟล์อีกครั้ง หากฟังครบแล้วไม่พบเสียงเติม ให้ส่งออกแถวเวลาว่างใน `gt_events.csv`
- รันทดสอบหน้าติดป้ายด้วย `node research/labeler/test.cjs` `node research/listen/test.cjs` และ `node research/workbench/test.cjs`
