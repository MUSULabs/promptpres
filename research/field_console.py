"""Offline Windows console for D-071 capture intake, quality decisions and label returns."""
from __future__ import annotations

import os
import subprocess
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zipfile import BadZipFile

from filelock import Timeout

from promptpres_shared.json_files import read_json
from research import field_handoff, field_handout, field_returns
from research import field_workflow as workflow

THAI_FONTS = ("Leelawadee UI", "Tahoma")  # Segoe UI, the Tk default on Windows, has no Thai letters


def sharp_on_windows():
    """Ask Windows for real pixels; otherwise a 125% display stretches a 96 dpi bitmap of the window."""
    if os.name == "nt":
        try:
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass


def readable(root, ttk):
    from tkinter import font

    family = next((name for name in THAI_FONTS if name in font.families(root)), None)
    for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont", "TkCaptionFont", "TkTooltipFont"):
        named = font.nametofont(name, root)
        named.configure(size=11, **({"family": family} if family else {}))
    font.nametofont("TkHeadingFont", root).configure(weight="bold")
    line = font.nametofont("TkDefaultFont", root).metrics("linespace")
    style = ttk.Style(root)
    style.configure("Treeview", rowheight=line + 10)
    style.configure("TButton", padding=(10, 4))
    style.configure("TNotebook.Tab", padding=(14, 5))
    return root.winfo_fpixels("1i") / 96  # how much larger than a 96 dpi screen


def saved_speakers(private_root: Path) -> dict[str, Path]:
    return {path.parent.name: path for path in sorted((private_root / "field_reading").glob("*/current.json"))}


def run_console(args):  # noqa: C901, PLR0915 (field tool frozen with the D-071 collection (closed 4 Dec 2026): kept as it ran)
    from tkinter import StringVar, Tk, filedialog, messagebox, simpledialog, ttk

    sharp_on_windows()
    root = Tk()
    root.title("D-071 · รับไฟล์และตรวจคุณภาพ")
    scale = readable(root, ttk)
    root.geometry(f"{round(1100 * scale)}x{round(720 * scale)}")
    root.minsize(round(860 * scale), round(560 * scale))
    packet, release = None, None
    executor = ThreadPoolExecutor(max_workers=1)
    pending = None
    body = ttk.Frame(root, padding=16)
    body.pack(fill="both", expand=True)
    status = StringVar(value="เลือกผู้พูดแล้วกด \"เปิด\" หรือนำเข้า ZIP ใหม่จากเครื่องอัด")
    ttk.Label(body, textvariable=status, wraplength=round(1000 * scale)).pack(fill="x", pady=(0, 12))
    toolbar = ttk.Frame(body)
    toolbar.pack(fill="x", pady=(0, 10))
    actions = []

    def button(parent, title, action):
        control = ttk.Button(parent, text=title, command=action)
        control.pack(side="left", padx=(0, 5))
        actions.append(control)
        return control

    def show_folder(path):
        if os.name == "nt":
            os.startfile(path)
        else:
            webbrowser.open(path.resolve().as_uri())

    def run(task, done, text):
        nonlocal pending
        if pending:
            return
        status.set(text)
        for control in actions:
            control.state(["disabled"])
        pending = executor.submit(task)

        def poll():
            nonlocal pending
            if not pending.done():
                root.after(125, poll)
                return
            try:
                result = pending.result()
            except (ValueError, OSError, RuntimeError, KeyError, TypeError, Timeout, BadZipFile,
                    subprocess.CalledProcessError) as error:
                status.set(str(error))
                messagebox.showerror("ดำเนินการไม่สำเร็จ", str(error))
            else:
                done(result)
            finally:
                pending = None
                set_controls()

        root.after(125, poll)

    def load(path):
        with workflow.lock(path):
            field_handoff.repair_feature_paths(path, read_json(path / "status.json")["clips"])
            kit = workflow.refresh(path, args.ffmpeg)
            jobs = field_returns.rebuild_outputs(path)
            return path, kit, workflow.clip_states(path), jobs

    def set_controls():
        for control in actions:
            control.state(["!disabled"])
        if packet is None:
            for control in packet_actions:
                control.state(["disabled"])
        if release is None:
            kits.state(["disabled"])

    def render(result):
        nonlocal packet, release
        packet, release, clips, jobs = result
        state = read_json(packet / "status.json")
        current = read_json(packet.parent / "current.json")
        session = f"{state['speaker_id']} · ZIP {packet.name[:8]}"
        if current["sha256"] != packet.name:
            session += " · ประวัติรุ่นก่อน"
        if state["status"] == "demo":
            session += " · ข้อมูลจำลอง"
        if state["missing_slots"]:
            session += " · ขาด " + ", ".join(state["missing_slots"])
        done = sum(job["status"] == "received" for job in jobs)
        status.set(f"{session} · รับผลแล้ว {done}/{len(jobs)} งาน")
        for view in (quality, work):
            view.delete(*view.get_children())
        qc_name = {"ready": "พร้อมแจก", "review": "รอตรวจ", "retake": "ต้องอัดใหม่"}
        job_name = {"received": "รับแล้ว", "waiting": "รอส่ง", "qc": "รอตรวจคุณภาพ"}
        for row in clips:
            note = row["decision"].get("reason") or (row["findings"][0]["message"] if row["findings"] else "")
            quality.insert("", "end", iid=row["clip_id"], values=(row["clip_id"], qc_name[row["qc_status"]], note),
                           tags=(row["qc_status"],))
        for job in jobs:
            work.insert("", "end", values=(job["reviewer"], job["role"], job["file"], job_name[job["status"]]))

    def import_archive():
        file = filedialog.askopenfilename(title="เลือก ZIP จากเครื่องอัด", filetypes=[("ZIP", "*.zip")])
        if file:
            run(lambda: load(field_handoff.build(Path(file), args.private_root, args)), render,
                "กำลังตรวจภาพ เสียง และเวลาใน ZIP")

    def open_speaker():
        path = speakers.get(speaker.get())
        if path is None:
            return messagebox.showinfo("เปิดงาน", "เลือกผู้พูดจากรายการก่อน")
        try:
            path = path.parent / read_json(path)["sha256"] / "status.json"
        except (ValueError, OSError, KeyError, TypeError):
            return messagebox.showerror("เปิดงานไม่ได้", "อ่านสถานะ ZIP ล่าสุดไม่ได้")
        run(lambda: load(path.parent), render, f"กำลังเปิดงานของ {speaker.get()}")

    def open_saved():
        file = filedialog.askopenfilename(title="เลือก current.json หรือ status.json ของงาน",
                                          initialdir=args.private_root, filetypes=[("สถานะงาน", "*.json")])
        if not file:
            return
        path = Path(file).resolve()
        private = args.private_root.resolve()
        if not path.is_relative_to(private) or path.name not in {"current.json", "status.json"}:
            return messagebox.showerror("เปิดงานไม่ได้", "เลือกสถานะจากโฟลเดอร์ข้อมูล D-071")
        if path.name == "current.json":
            try:
                path = path.parent / read_json(path)["sha256"] / "status.json"
            except (ValueError, OSError, KeyError, TypeError):
                return messagebox.showerror("เปิดงานไม่ได้", "อ่านสถานะ ZIP ล่าสุดไม่ได้")
        if not path.is_file() or not (path.parent / "qc.json").is_file() or not path.resolve().is_relative_to(private):
            return messagebox.showerror("เปิดงานไม่ได้", "ไม่พบข้อมูลของ ZIP ที่เลือก")
        run(lambda: load(path.parent), render, "กำลังเปิดงานที่บันทึกไว้")

    def decide(action):
        selected = quality.selection()
        if not selected:
            return messagebox.showinfo("ตรวจคุณภาพ", "เลือกเทกจากตารางก่อน")
        title = "ยืนยันว่าเปิดดูแล้วและใช้เทกนี้" if action == "use" else "ขออัดเทกนี้ใหม่"
        reason = simpledialog.askstring(title, "ระบุเหตุผล", parent=root)
        if reason and reason.strip():
            def task():
                workflow.decide(packet, selected[0], action, reason, args.ffmpeg)
                return load(packet)

            run(task, render, "กำลังบันทึกผลตรวจ")

    def import_returns():
        files = filedialog.askopenfilenames(title="เลือกผลติดป้ายที่ส่งกลับ",
                                            filetypes=[("ผลติดป้าย", ("*.zip", "*.json", "*.jsonl", "*.csv"))])
        if not files:
            return

        def done(result):
            entries, view = result
            render(view)
            kept = sum(e["status"] == "accepted" for e in entries)
            duplicates = sum(e["status"] == "duplicate" for e in entries)
            errors = [f"{e['file']} · {e['message']}" for e in entries if e["status"] == "rejected"]
            summary = f"รับเพิ่ม {kept} · รับไว้แล้ว {duplicates} · มีข้อผิดพลาด {len(errors)}"
            status.set(status.get() + " · " + summary)
            if errors:
                messagebox.showwarning(summary, "\n".join(errors[:15]))

        def task():
            entries = field_returns.receive(packet, [Path(file) for file in files])
            return entries, load(packet)

        run(task, done, "กำลังตรวจไฟล์ที่ส่งกลับ")

    def build_handout():
        if not messagebox.askyesno("สร้างชุดแจกงานทุกคน",
                                   "รวมงานของ A1 A2 A3 จากผู้พูดทุกคนเป็นโฟลเดอร์ละคน ใช้เวลาหลายนาทีเพราะคัดลอกวิดีโอ "
                                   "ชุดเดิมจะไม่ถูกเขียนทับ ทำต่อไหม"):
            return

        def done(result):
            jobs = " · ".join(f"{who} {n} งาน" for who, n in result["jobs"].items())
            summary = (f"สร้างชุดแจกงานแล้ว · ผู้พูด {result['speakers']} คน · {jobs} · "
                       f"รวม {sum(result['jobs'].values())}/{result['all_jobs']} งาน · ไฟล์ตรง SHA-256 ทุกไฟล์")
            status.set(summary)
            held = "".join(f"\nยังไม่แจก: {item['rater']} {item['file']} ({item['reason']})" for item in result["held"][:10])
            messagebox.showinfo("ชุดแจกงานพร้อมแล้ว", summary + f"\n\nคัดลอกโฟลเดอร์ A2 และ A3 ให้ผู้ติดป้ายตามรหัสของแต่ละคน จาก\n"
                                f"{result['folder']}\nลง USB แล้วให้เปิด เริ่มที่นี่.html · ผู้ดูแลข้อมูลใช้โฟลเดอร์ A1\n"
                                f"ห้ามแจก {result['private_list'].name} (อยู่ข้างโฟลเดอร์วันที่)" + held)
            show_folder(result["folder"])

        run(lambda: field_handout.build(args.private_root, args.ffmpeg), done, "กำลังสร้างชุดแจกงานและตรวจไฟล์ที่คัดลอก")

    def receive_everyone():
        folder = filedialog.askdirectory(title="เลือกโฟลเดอร์ ส่งคืน จาก USB (หรือโฟลเดอร์ที่รวมไฟล์ผลไว้)")
        if not folder:
            return

        def done(result):
            entries, view = result
            if view:
                render(view)
            kept = sum(e["status"] == "accepted" for e in entries)
            duplicates = sum(e["status"] == "duplicate" for e in entries)
            errors = [f"{e.get('speaker', '-')} · {e['file']} · {e['message']}" for e in entries if e["status"] == "rejected"]
            summary = f"รับผลคืนทุกผู้พูด · รับเพิ่ม {kept} · รับไว้แล้ว {duplicates} · มีข้อผิดพลาด {len(errors)}"
            status.set(summary)
            webbrowser.open((args.private_root / "handout" / "สถานะงาน.html").resolve().as_uri())
            if errors:
                messagebox.showwarning(summary, "\n".join(errors[:15]))

        def task():
            entries = field_returns.receive_all(args.private_root / "field_reading", [Path(folder)])
            return entries, load(packet) if packet else None

        run(task, done, "กำลังตรวจไฟล์ที่ส่งกลับของทุกผู้พูด")

    def open_status():
        page = field_returns.write_status(args.private_root / "field_reading")
        webbrowser.open(page.resolve().as_uri())

    def table(parent, columns):
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True, padx=4, pady=4)
        view = ttk.Treeview(frame, columns=[c[0] for c in columns], show="headings", selectmode="browse")
        for key, title, width in columns:
            view.heading(key, text=title, anchor="w")
            view.column(key, width=round(width * scale), minwidth=75, anchor="w")
        scrollbar = ttk.Scrollbar(frame, command=view.yview)
        view.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        view.pack(fill="both", expand=True)
        view.tag_configure("review", background="#fff4cc")  # waiting for the owner's "ใช้เทก"
        view.tag_configure("retake", background="#fde2e1")
        return view

    speakers = saved_speakers(args.private_root)
    ttk.Label(toolbar, text="ผู้พูด").pack(side="left", padx=(0, 5))
    speaker = StringVar(value=next(iter(speakers), ""))
    chooser = ttk.Combobox(toolbar, textvariable=speaker, values=list(speakers), state="readonly", width=6)
    chooser.pack(side="left", padx=(0, 5))
    chooser.bind("<<ComboboxSelected>>", lambda _event: open_speaker())
    button(toolbar, "เปิด", open_speaker)
    ttk.Separator(toolbar, orient="vertical").pack(side="left", fill="y", padx=8)
    button(toolbar, "นำเข้า ZIP จากเครื่องอัด", import_archive)
    button(toolbar, "เปิดจากไฟล์…", open_saved)
    team_bar = ttk.Frame(body)  # D-082: work for every speaker at once
    team_bar.pack(fill="x", pady=(0, 10))
    ttk.Label(team_bar, text="ทุกผู้พูด").pack(side="left", padx=(0, 5))
    button(team_bar, "สร้างชุดแจกงานทุกคน", build_handout)
    button(team_bar, "รับผลคืน (ทุกผู้พูด)", receive_everyone)
    button(team_bar, "สถานะงานติดป้าย", lambda: open_status())
    report = button(toolbar, "เปิดรายงานและจุดตรวจ",
                    lambda: webbrowser.open((packet / "ตรวจคุณภาพ.html").resolve().as_uri()))
    kits = button(toolbar, "เปิดชุดที่พร้อมแจก", lambda: show_folder(release))
    notebook = ttk.Notebook(body)
    notebook.pack(fill="both", expand=True)
    qa_panel, labels_panel = ttk.Frame(notebook), ttk.Frame(notebook)
    notebook.add(qa_panel, text="ตรวจคุณภาพ")
    notebook.add(labels_panel, text="งานติดป้าย")
    qa_actions, label_actions = ttk.Frame(qa_panel, padding=4), ttk.Frame(labels_panel, padding=4)
    qa_actions.pack(fill="x")
    label_actions.pack(fill="x")
    use = button(qa_actions, "ใช้เทกที่เลือก", lambda: decide("use"))
    retake = button(qa_actions, "ขออัดใหม่", lambda: decide("retake"))
    receive = button(label_actions, "เลือกไฟล์ผลติดป้าย", import_returns)
    results = button(label_actions, "เปิดโฟลเดอร์ผลที่รับ", lambda: show_folder(packet / "workflow" / "results"))
    quality = table(qa_panel, [("clip", "เทก", 165), ("state", "สถานะ", 170), ("note", "จุดตรวจ / เหตุผล", 550)])
    work = table(labels_panel, [("who", "ผู้รับงาน", 85), ("role", "งาน", 185), ("file", "ไฟล์ที่ต้องส่ง", 415),
                                ("state", "สถานะ", 120)])
    packet_actions = (report, kits, use, retake, receive, results)
    set_controls()

    def close():
        if pending:
            return messagebox.showinfo("กำลังทำงาน", "รอให้การอ่านหรือบันทึกไฟล์เสร็จก่อนปิด")
        executor.shutdown()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", close)
    root.mainloop()
    return 0
