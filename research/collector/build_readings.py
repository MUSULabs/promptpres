"""Embed the Thai reading scripts in the offline collector and build the print source."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

DIRECTORY = Path(__file__).resolve().parent
START = "// BEGIN GENERATED THAI READINGS\n"
END = "// END GENERATED THAI READINGS\n"

SHORT = [
    ("ฝูงแกะอยู่บนเนิน", "หมาป่ามาจริงแล้ว"), ("กาคาบก้อนกรวด", "น้ำในเหยือกสูงขึ้น"),
    ("มดเก็บอาหาร", "ลมเริ่มเย็นลง"), ("งานเริ่มกองขึ้น", "ทำทีละแผ่น"), ("น้ำในคลองกำลังขึ้น", "เตรียมถังไว้ก่อน"),
    ("สี่คน คนละหนึ่งชิ้น", "แบ่งให้ได้พอ ๆ กัน"), ("รวมเป็นสามสิบบาท", "ทอนยี่สิบบาท"),
    ("เข็มยาวชี้เลขเก้า", "อีกสิบห้านาที"), ("ชั่งครึ่งกิโล", "รวมเป็นหกสิบบาท"), ("เริ่มตรงขีดศูนย์", "เหลือสิบสองเซนติเมตร"),
    ("น้ำแข็งเริ่มละลาย", "มีหยดข้างแก้ว"), ("คลี่เสื้อให้กว้าง", "ลมผ่านสองด้าน"),
    ("เงาบนผนังใหญ่ขึ้น", "ขยับมือใกล้ผนัง"), ("คลิปติดแม่เหล็ก", "ลองเพิ่มระยะห่าง"), ("สำลีชื้นพอดี", "รากเริ่มงอก"),
    ("หยอดวันละสิบบาท", "จดยอดเงินจริง"), ("มองหาเสาธง", "เลี้ยวหลังตึกเรียน"), ("รอดูรถให้หยุด", "ข้ามตรงทางม้าลาย"),
    ("ต่อจากท้ายแถว", "เตรียมเงินให้พร้อม"), ("จดเลขที่สันเล่ม", "ดูวันครบกำหนด"), ("ถูสบู่ให้ทั่ว", "ล้างฟองออกให้หมด"),
    ("แปรงด้านในด้วย", "ไล่ทีละส่วน"), ("เปิดตารางเรียน", "ใส่สมุดให้ครบ"), ("พับแขนเสื้อเข้า", "วางตัวโปรดไว้หน้า"),
    ("กวาดเข้าหาประตู", "ตรวจใต้โต๊ะอีกที"), ("เพิ่มสีเหลือง", "เติมสีตรงเงา"), ("กดใบให้ทั่ว", "ยกก้านขึ้นตรง ๆ"),
    ("ฟังจังหวะเคาะ", "ตบพร้อมกันอีกที"), ("ยื่นมือรับไม้", "ฟังคำสัญญาณ"), ("หมุนด้วยข้อมือ", "เชือกแตะพื้นแล้ว"),
]


def authored() -> dict:
    blocks = (DIRECTORY / "reading_scripts.txt").read_text(encoding="utf-8").strip().split("\n\n")
    scripts = {}
    for index, block in enumerate(blocks, 1):
        code, *paragraphs, cue = block.splitlines()
        phrases = cue.removeprefix("@").split("|")
        if (code != f"{index:02}" or len(paragraphs) < 5 or sum(map(len, paragraphs)) < 950
                or not cue.startswith("@") or len(phrases) != 4 or any(not line for line in phrases)):
            raise ValueError(f"Invalid or incomplete script {code}")
        scripts[code] = {"paragraphs": paragraphs, "phrases": phrases, "short": SHORT[index - 1]}
    if len(scripts) != len(SHORT):
        raise ValueError("Expected 30 complete scripts")
    archive_blocks = (DIRECTORY / "archive_reading_scripts.txt").read_text(encoding="utf-8").strip().split("\n\n")
    if len(archive_blocks) != 15:
        raise ValueError("Expected 15 archive scripts")
    for index, block in enumerate(archive_blocks, 31):
        code, *paragraphs, cue, rapid, memory = block.splitlines()
        passages = {"phrases": ("@", cue, 4), "short": ("!", rapid, 2), "keywords": ("#", memory, 4)}
        if code != f"{index:02}" or not 5 <= len(paragraphs) <= 6 or sum(map(len, paragraphs)) < 950:
            raise ValueError(f"Invalid or incomplete archive script {code}")
        reading = {"paragraphs": paragraphs}
        for key, (prefix, line, count) in passages.items():
            parts = [part.strip() for part in line.removeprefix(prefix).split("|")]
            if not line.startswith(prefix) or len(parts) != count or not all(parts):
                raise ValueError(f"Invalid {key} for archive script {code}")
            reading[key] = parts
        scripts[code] = reading
    return scripts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    path = DIRECTORY / "index.html"
    source = path.read_text(encoding="utf-8")
    payload = json.dumps(authored(), ensure_ascii=False, indent=2)
    recipe = source[source.index("function readingFor("):source.index("function buildPlan(")]
    version = "D071-reading-v1-" + hashlib.sha256((payload + recipe).encode()).hexdigest()[:12]
    block = f'{START}const READING_VERSION = "{version}";\nconst READINGS = {payload};\n{END}'
    result, count = re.subn(re.escape(START) + r".*?" + re.escape(END), lambda _: block, source, flags=re.DOTALL)
    if count != 1:
        raise ValueError("Expected one generated section in collector/index.html")
    if args.check:
        if result != source:
            raise SystemExit("Reading bank needs to be regenerated")
    elif result != source:
        path.write_text(result, encoding="utf-8", newline="\n")
    print(version)


if __name__ == "__main__":
    main()
