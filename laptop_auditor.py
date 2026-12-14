#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Bhikompair_Checker v2.3 — Owner by BHIKOMPAIR
=============================================
Aplikasi diagnostik laptop & PC Desktop berbasis Python (Zero external pip dependencies):
1. Skor Kesehatan Keseluruhan (0-100%) + Deteksi Kondisi Mengkhawatirkan:
   - RAM tidak kuat / penuh & indikasi RAM bermasalah (+ Windows Memory Diagnostic)
   - Disk hampir penuh (Drive C: / partisi kritis)
   - Penentuan Overheat (Thermal Zone CPU + Suhu SSD)
   - Windows bermasalah (Aktivasi, System File Check, Error Log, Update)
2. Cek Laptop Bekas & PC Desktop (CPU, RAM per slot + DDR + potensi upgrade, GPU, Layar,
   Baterai via WMI + fallback batteryreport XML, Wi-Fi/Bluetooth/Ping, Tes Fisik)
3. Audit Kerusakan & Driver (Device Manager Error + Solusi, SMART Disk, Event Log)
4. Analisis Arsitektur & Rekomendasi Windows (UEFI/Legacy, TPM 2.0, Secure Boot, GPT/MBR)
5. Lookup Online & Export Laporan HTML/TXT
"""

import base64
import ctypes
import datetime
import json
import os
import platform
import subprocess
import tempfile
import threading
import time
import tkinter as tk
import urllib.parse
import urllib.request
import webbrowser
import xml.etree.ElementTree as ET
from tkinter import filedialog, messagebox, scrolledtext, ttk

try:
    import winsound
except ImportError:
    winsound = None


APP_TITLE = "Bhikompair_Checker v2.3 — Owner by BHIKOMPAIR"
IS_WINDOWS = platform.system().lower() == "windows"

PNP_ERROR_SOLUTIONS = {
    1: "Perangkat belum dikonfigurasi dengan benar. Coba Update Driver atau Restart.",
    10: "Perangkat gagal start (Code 10). Biasanya driver korup, bentrok, atau hardware mulai bermasalah.",
    12: "Kekurangan resource sistem (IRQ/DMA). Nonaktifkan perangkat lain yang tidak terpakai di BIOS.",
    18: "Reinstall driver perangkat ini (Code 18). Uninstall dari Device Manager lalu Scan for hardware changes.",
    22: "Perangkat dinonaktifkan (Disabled). Klik kanan -> Enable device di Device Manager.",
    28: "Driver belum terinstal (Code 28). Unduh driver resmi dari situs vendor laptop.",
    31: "Perangkat tidak berfungsi dengan baik karena Windows gagal memuat driver-nya.",
    43: "Hardware melaporkan masalah (Code 43). Sering terjadi pada GPU/USB rusak atau solderan bermasalah!",
    45: "Perangkat saat ini tidak terhubung ke komputer.",
    52: "Windows tidak dapat memverifikasi tanda tangan digital driver (Driver Signature).",
}

SMBIOS_MEM_TYPE = {
    20: "DDR", 21: "DDR2", 24: "DDR3", 26: "DDR4", 27: "LPDDR",
    28: "LPDDR2", 29: "LPDDR3", 30: "LPDDR4", 34: "DDR5", 35: "LPDDR5",
}


def is_admin() -> bool:
    if not IS_WINDOWS:
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def check_internet(timeout: int = 3) -> bool:
    try:
        urllib.request.urlopen("https://www.google.com", timeout=timeout)
        return True
    except Exception:
        return False


def run_ps(command: str, timeout: int = 25) -> tuple[bool, str]:
    if not IS_WINDOWS:
        return False, "Fitur ini hanya berjalan di sistem operasi Windows."
    try:
        full_cmd = f"[Console]::OutputEncoding = [System.Text.Encoding]::UTF8\n{command}"
        encoded = base64.b64encode(full_cmd.encode("utf-16le")).decode("ascii")
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout, startupinfo=startupinfo,
        )
        out = (proc.stdout or "").strip()
        err = (proc.stderr or "").strip()
        return (True, out) if proc.returncode == 0 else (False, out or err or f"Exit code {proc.returncode}")
    except subprocess.TimeoutExpired:
        return False, "Timeout saat menjalankan query sistem."
    except Exception as e:
        return False, str(e)


def run_ps_json(command: str, timeout: int = 25):
    wrapped = f"& {{\n{command}\n}} | ConvertTo-Json -Depth 4 -Compress"
    ok, out = run_ps(wrapped, timeout=timeout)
    if not ok or not out:
        return None, out
    try:
        return json.loads(out), ""
    except json.JSONDecodeError as e:
        return None, f"Gagal parse JSON: {e}"


def ensure_list(data):
    if data is None:
        return []
    return data if isinstance(data, list) else [data]


class DeadPixelTester:
    COLORS = [
        ("Hitam (Cek Backlight Bleed & Stuck Pixel)", "#000000", "#FFFFFF"),
        ("Putih (Cek Dead Pixel & Noda/Yellowing)", "#FFFFFF", "#000000"),
        ("Merah (Cek Sub-pixel Merah)", "#FF0000", "#FFFFFF"),
        ("Hijau (Cek Sub-pixel Hijau)", "#00FF00", "#000000"),
        ("Biru (Cek Sub-pixel Biru)", "#0000FF", "#FFFFFF"),
        ("Abu-abu 50% (Cek Uniformity/Shadow)", "#808080", "#FFFFFF"),
    ]

    def __init__(self, parent):
        self.win = tk.Toplevel(parent)
        self.win.attributes("-fullscreen", True)
        self.win.attributes("-topmost", True)
        self.win.configure(cursor="none")
        self.index = 0
        self.show_hint = True
        self.label = tk.Label(self.win, text="", font=("Segoe UI", 14, "bold"), padx=20, pady=12)
        self.win.bind("<Button-1>", self.next_color)
        self.win.bind("<space>", self.next_color)
        self.win.bind("<Right>", self.next_color)
        self.win.bind("<Left>", self.prev_color)
        self.win.bind("<Escape>", lambda e: self.win.destroy())
        self.win.bind("h", self.toggle_hint)
        self.win.bind("H", self.toggle_hint)
        self._render()

    def _render(self):
        name, bg, fg = self.COLORS[self.index]
        self.win.configure(bg=bg)
        if self.show_hint:
            self.label.configure(
                text=f"{name}\n[Klik / Spasi: Ganti Warna | H: Sembunyikan Teks | ESC: Keluar]",
                bg=bg, fg=fg,
            )
            self.label.place(relx=0.5, rely=0.05, anchor="n")
        else:
            self.label.place_forget()

    def next_color(self, _=None):
        self.index = (self.index + 1) % len(self.COLORS)
        self._render()

    def prev_color(self, _=None):
        self.index = (self.index - 1) % len(self.COLORS)
        self._render()

    def toggle_hint(self, _=None):
        self.show_hint = not self.show_hint
        self._render()


class KeyboardTester:
    ROWS = [
        ["Escape", "F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9", "F10", "F11", "F12", "Delete"],
        ["grave", "1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "minus", "equal", "BackSpace"],
        ["Tab", "q", "w", "e", "r", "t", "y", "u", "i", "o", "p", "bracketleft", "bracketright", "backslash"],
        ["Caps_Lock", "a", "s", "d", "f", "g", "h", "j", "k", "l", "semicolon", "apostrophe", "Return"],
        ["Shift_L", "z", "x", "c", "v", "b", "n", "m", "comma", "period", "slash", "Shift_R", "Up"],
        ["Control_L", "Win_L", "Alt_L", "space", "Alt_R", "Control_R", "Left", "Down", "Right"],
    ]
    LABELS = {
        "Escape": "ESC", "BackSpace": "BKSP", "Caps_Lock": "CAPS", "Return": "ENTER",
        "Shift_L": "L-SHIFT", "Shift_R": "R-SHIFT", "Control_L": "L-CTRL", "Control_R": "R-CTRL",
        "Alt_L": "L-ALT", "Alt_R": "R-ALT", "Win_L": "WIN", "space": "SPACE",
        "grave": "`", "minus": "-", "equal": "=", "bracketleft": "[", "bracketright": "]",
        "backslash": "\\", "semicolon": ";", "apostrophe": "'", "comma": ",",
        "period": ".", "slash": "/", "Delete": "DEL", "Up": "↑", "Down": "↓", "Left": "←", "Right": "→",
    }

    def __init__(self, parent):
        self.win = tk.Toplevel(parent)
        self.win.title("Keyboard Tester - Tekan Semua Tombol")
        self.win.geometry("920x400")
        self.win.configure(bg="#1E293B")
        self.buttons = {}
        self.pressed_keys = set()

        header = tk.Frame(self.win, bg="#1E293B")
        header.pack(fill="x", padx=15, pady=10)
        tk.Label(
            header, text="Tekan tombol keyboard satu per satu. Tombol hijau = berfungsi normal.",
            fg="#F8FAFC", bg="#1E293B", font=("Segoe UI", 11, "bold"),
        ).pack(side="left")
        ttk.Button(header, text="Reset", command=self.reset).pack(side="right")

        board = tk.Frame(self.win, bg="#1E293B")
        board.pack(expand=True, fill="both", padx=15, pady=10)
        for row in self.ROWS:
            rf = tk.Frame(board, bg="#1E293B")
            rf.pack(fill="x", pady=3)
            for key in row:
                txt = self.LABELS.get(key, key.upper())
                width = 18 if key == "space" else (9 if len(txt) > 3 else 5)
                lbl = tk.Label(
                    rf, text=txt, width=width, height=2, bg="#334155", fg="#E2E8F0",
                    font=("Consolas", 10, "bold"), relief="raised", bd=1,
                )
                lbl.pack(side="left", padx=2, expand=(key == "space"), fill="x" if key == "space" else "none")
                self.buttons[key.lower()] = lbl

        self.last_var = tk.StringVar(value="Tombol terakhir: - | Total unik: 0")
        tk.Label(self.win, textvariable=self.last_var, fg="#94A3B8", bg="#1E293B", font=("Consolas", 10)).pack(pady=(0, 10))
        self.win.bind("<KeyPress>", self.on_key)
        self.win.focus_force()

    def on_key(self, event):
        ks = event.keysym.lower()
        self.pressed_keys.add(ks)
        if ks in self.buttons:
            self.buttons[ks].configure(bg="#16A34A", fg="#FFFFFF")
        self.last_var.set(f"Tombol terakhir: {event.keysym} (code={event.keycode}) | Total unik: {len(self.pressed_keys)}")

    def reset(self):
        self.pressed_keys.clear()
        for lbl in self.buttons.values():
            lbl.configure(bg="#334155", fg="#E2E8F0")
        self.last_var.set("Tombol terakhir: - | Total unik: 0")


class LaptopAuditorApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("1220x840")
        self.root.minsize(1040, 720)
        self.root.configure(bg="#F8FAFC")

        self.audit_data = {
            "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "is_admin": is_admin(),
            "specs": {}, "battery": {}, "drivers": {}, "storage": [],
            "volumes": [], "thermals": {}, "windows_health": {},
            "events": {}, "architecture": {}, "recommendation": {}, "health_score": {},
        }
        self._setup_style()
        self._build_ui()
        threading.Thread(target=self._update_internet_badge, daemon=True).start()

    def _setup_style(self):
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("TNotebook.Tab", padding=[14, 8], font=("Segoe UI", 10, "bold"))
        style.configure("Action.TButton", font=("Segoe UI", 10, "bold"), padding=[14, 7])
        style.configure("Treeview", rowheight=26, font=("Segoe UI", 9))
        style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"), background="#E2E8F0")

    def _build_ui(self):
        # Top Header
        top = tk.Frame(self.root, bg="#0F172A", height=62)
        top.pack(fill="x")
        top.pack_propagate(False)

        tk.Label(
            top, text="💻 Bhikompair_Checker  |  Owner by BHIKOMPAIR", bg="#0F172A", fg="#F8FAFC",
            font=("Segoe UI", 15, "bold"),
        ).pack(side="left", padx=18)

        badge_frame = tk.Frame(top, bg="#0F172A")
        badge_frame.pack(side="right", padx=18)
        self.net_badge = tk.Label(
            badge_frame, text="🌐 Cek Internet...", bg="#334155", fg="#FFFFFF",
            font=("Segoe UI", 9, "bold"), padx=10, pady=4,
        )
        self.net_badge.pack(side="left", padx=6)
        tk.Label(
            badge_frame,
            text="🛡 Admin Mode" if is_admin() else "⚠ Standard Mode",
            bg="#166534" if is_admin() else "#92400E",
            fg="#FFFFFF", font=("Segoe UI", 9, "bold"), padx=10, pady=4,
        ).pack(side="left")

        # Action Bar
        bar = tk.Frame(self.root, bg="#E2E8F0", pady=8, padx=14)
        bar.pack(fill="x")
        ttk.Button(bar, text="▶ Jalankan Semua Pemeriksaan", style="Action.TButton", command=self.run_all_scans).pack(side="left", padx=(0, 8))
        ttk.Button(bar, text="🌐 Cari Info / Driver Online", command=self.open_online_helper).pack(side="left", padx=4)
        ttk.Button(bar, text="💾 Export HTML", command=lambda: self.export_report("html")).pack(side="left", padx=4)
        ttk.Button(bar, text="📄 Export TXT", command=lambda: self.export_report("txt")).pack(side="left", padx=4)

        self.progress = ttk.Progressbar(bar, mode="indeterminate", length=130)
        self.progress.pack(side="right", padx=(8, 0))
        self.status_var = tk.StringVar(value="Siap. Klik 'Jalankan Semua Pemeriksaan' untuk melihat Skor Kesehatan.")
        tk.Label(bar, textvariable=self.status_var, bg="#E2E8F0", fg="#1E293B", font=("Segoe UI", 9, "bold")).pack(side="right", padx=8)

        # Banner Skor Kesehatan Keseluruhan (0-100%)
        self.health_banner = tk.Frame(self.root, bg="#1E293B", padx=16, pady=10)
        self.health_banner.pack(fill="x", padx=16, pady=(10, 4))

        left_hb = tk.Frame(self.health_banner, bg="#1E293B")
        left_hb.pack(side="left", fill="y")
        self.score_pct_var = tk.StringVar(value="--%")
        self.score_lbl_pct = tk.Label(
            left_hb, textvariable=self.score_pct_var, bg="#1E293B", fg="#38BDF8",
            font=("Segoe UI", 26, "bold"), width=5,
        )
        self.score_lbl_pct.pack(side="left", padx=(0, 12))

        mid_hb = tk.Frame(self.health_banner, bg="#1E293B")
        mid_hb.pack(side="left", fill="both", expand=True)
        self.score_verdict_var = tk.StringVar(value="BELUM DIAUDIT — Klik 'Jalankan Semua Pemeriksaan'")
        self.score_lbl_verdict = tk.Label(
            mid_hb, textvariable=self.score_verdict_var, bg="#1E293B", fg="#F8FAFC",
            font=("Segoe UI", 13, "bold"), anchor="w",
        )
        self.score_lbl_verdict.pack(fill="x")
        self.score_detail_var = tk.StringVar(
            value="Mengecek Storage, Kapasitas Disk, Suhu/Overheat, RAM (Beban & Kesehatan), Baterai, Driver, dan Kesehatan Windows."
        )
        self.score_lbl_detail = tk.Label(
            mid_hb, textvariable=self.score_detail_var, bg="#1E293B", fg="#CBD5E1",
            font=("Segoe UI", 9), anchor="w", wraplength=900, justify="left",
        )
        self.score_lbl_detail.pack(fill="x", pady=(2, 0))
        self.hb_frames = [self.health_banner, left_hb, mid_hb]

        # Summary KPI Cards
        cards_wrap = tk.Frame(self.root, bg="#F8FAFC", padx=12, pady=6)
        cards_wrap.pack(fill="x")
        self.card_vars, self.card_frames = {}, {}
        card_defs = [
            ("hw", "Perangkat & Suhu", "Belum di-scan", "#334155"),
            ("ram", "Memori (RAM)", "Belum di-scan", "#334155"),
            ("bat", "Baterai / Daya", "Belum di-scan", "#334155"),
            ("disk", "Storage & Ruang", "Belum di-scan", "#334155"),
            ("drv", "Driver & Windows", "Belum di-scan", "#334155"),
            ("os", "Rekomendasi OS", "Belum di-scan", "#334155"),
        ]
        for idx, (key, title, init_val, color) in enumerate(card_defs):
            cards_wrap.columnconfigure(idx, weight=1)
            f = tk.Frame(cards_wrap, bg="#FFFFFF", highlightbackground="#CBD5E1", highlightthickness=1, padx=10, pady=7)
            f.grid(row=0, column=idx, sticky="nsew", padx=4)
            bar_top = tk.Frame(f, bg=color, height=4)
            bar_top.pack(fill="x", pady=(0, 5))
            tk.Label(f, text=title, bg="#FFFFFF", fg="#64748B", font=("Segoe UI", 8, "bold")).pack(anchor="w")
            val_var = tk.StringVar(value=init_val)
            tk.Label(f, textvariable=val_var, bg="#FFFFFF", fg="#0F172A", font=("Segoe UI", 9, "bold"), wraplength=165, justify="left").pack(anchor="w", pady=(2, 0))
            self.card_vars[key] = val_var
            self.card_frames[key] = bar_top

        # Notebook Tabs
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(expand=True, fill="both", padx=12, pady=(4, 12))

        self.tab_second = ttk.Frame(self.notebook)
        self.tab_audit = ttk.Frame(self.notebook)
        self.tab_os = ttk.Frame(self.notebook)
        self.tab_checklist = ttk.Frame(self.notebook)

        self.notebook.add(self.tab_second, text="1. Cek Hardware, RAM & Tes Fisik")
        self.notebook.add(self.tab_audit, text="2. Audit Overheat, Disk, Driver & Windows")
        self.notebook.add(self.tab_os, text="3. Arsitektur & Rekomendasi Windows")
        self.notebook.add(self.tab_checklist, text="4. Checklist Transaksi Second")

        self._build_tab_second()
        self._build_tab_audit()
        self._build_tab_os()
        self._build_tab_checklist()

    def _build_tab_second(self):
        ctrl = ttk.Frame(self.tab_second, padding=8)
        ctrl.pack(fill="x")
        ttk.Button(ctrl, text="🔍 Scan Hardware & RAM", command=self.scan_specs_and_battery).pack(side="left", padx=3)
        ttk.Button(ctrl, text="🖥 Tes Layar", command=lambda: DeadPixelTester(self.root)).pack(side="left", padx=3)
        ttk.Button(ctrl, text="⌨ Tes Keyboard", command=lambda: KeyboardTester(self.root)).pack(side="left", padx=3)
        ttk.Button(ctrl, text="🔊 Tes Speaker", command=self.test_speaker).pack(side="left", padx=3)
        ttk.Button(ctrl, text="📷 Kamera", command=self.open_camera).pack(side="left", padx=3)
        ttk.Button(ctrl, text="📶 Tes Wi-Fi", command=self.test_wifi_network).pack(side="left", padx=3)
        ttk.Button(ctrl, text="🧪 Tes Fisik RAM (mdsched)", command=lambda: self._launch_win_tool("mdsched.exe")).pack(side="left", padx=3)
        ttk.Button(ctrl, text="⚡ Stress CPU", command=self.run_cpu_stress).pack(side="left", padx=3)

        paned = ttk.PanedWindow(self.tab_second, orient="vertical")
        paned.pack(expand=True, fill="both", padx=10, pady=(0, 10))

        ram_frame = ttk.LabelFrame(paned, text="Detail Slot Memori (RAM)", padding=6)
        cols = ("slot", "kapasitas", "tipe", "speed", "vendor", "part")
        self.tree_ram = ttk.Treeview(ram_frame, columns=cols, show="headings", height=4)
        for col, head, w in [
            ("slot", "Slot / Lokasi", 140), ("kapasitas", "Kapasitas", 105), ("tipe", "Tipe DDR", 100),
            ("speed", "Kecepatan", 110), ("vendor", "Merk / Vendor", 160), ("part", "Part Number", 220),
        ]:
            self.tree_ram.heading(col, text=head)
            self.tree_ram.column(col, width=w, anchor="w")
        self.tree_ram.pack(fill="x")
        paned.add(ram_frame, weight=1)

        spec_frame = ttk.LabelFrame(paned, text="Ringkasan Spesifikasi, Potensi Upgrade, Baterai & Jaringan", padding=6)
        self.txt_specs = scrolledtext.ScrolledText(spec_frame, font=("Consolas", 10), bg="#FFFFFF", fg="#0F172A")
        self.txt_specs.pack(expand=True, fill="both")
        self.txt_specs.insert("end", "Klik 'Scan Hardware & RAM' untuk melihat detail lengkap...\n")
        paned.add(spec_frame, weight=3)

    def _build_tab_audit(self):
        ctrl = ttk.Frame(self.tab_audit, padding=8)
        ctrl.pack(fill="x")
        ttk.Button(ctrl, text="🛠 Jalankan Audit Lengkap", command=self.scan_damage_and_drivers).pack(side="left", padx=3)
        ttk.Button(ctrl, text="⚙ Device Manager", command=lambda: self._launch_win_tool("devmgmt.msc")).pack(side="left", padx=3)
        ttk.Button(ctrl, text="📊 Reliability Monitor", command=lambda: self._launch_win_tool("perfmon /rel")).pack(side="left", padx=3)
        ttk.Button(ctrl, text="🩺 Perbaiki Windows (SFC)", command=self.launch_sfc_repair).pack(side="left", padx=3)

        paned = ttk.PanedWindow(self.tab_audit, orient="vertical")
        paned.pack(expand=True, fill="both", padx=10, pady=(0, 10))

        disk_frame = ttk.LabelFrame(paned, text="Kesehatan Storage (SMART) & Kapasitas Partisi", padding=6)
        dcols = ("name", "type", "size", "health", "temp", "wear")
        self.tree_disk = ttk.Treeview(disk_frame, columns=dcols, show="headings", height=3)
        for col, head, w in [
            ("name", "Nama Disk", 260), ("type", "Tipe / Bus", 130), ("size", "Kapasitas", 95),
            ("health", "Status Kesehatan", 140), ("temp", "Suhu", 80), ("wear", "Keausan (Wear)", 120),
        ]:
            self.tree_disk.heading(col, text=head)
            self.tree_disk.column(col, width=w, anchor="w")
        self.tree_disk.pack(fill="x")
        paned.add(disk_frame, weight=1)

        audit_frame = ttk.LabelFrame(paned, text="Audit Overheat, Disk Penuh, Driver, Kesehatan Windows & Event Log", padding=6)
        self.txt_audit = scrolledtext.ScrolledText(audit_frame, font=("Consolas", 10), bg="#FFFFFF", fg="#0F172A")
        self.txt_audit.pack(expand=True, fill="both")
        self.txt_audit.insert("end", "Klik 'Jalankan Audit Lengkap' untuk mengecek overheat, disk penuh, driver, dan kondisi Windows...\n")
        paned.add(audit_frame, weight=3)

    def _build_tab_os(self):
        ctrl = ttk.Frame(self.tab_os, padding=8)
        ctrl.pack(fill="x")
        ttk.Button(ctrl, text="🧭 Analisis Arsitektur & Rekomendasi OS", command=self.scan_architecture_and_os).pack(side="left", padx=4)
        ttk.Button(ctrl, text="🌐 Unduh ISO Resmi Microsoft", command=lambda: webbrowser.open("https://www.microsoft.com/software-download")).pack(side="left", padx=4)

        self.txt_os = scrolledtext.ScrolledText(self.tab_os, font=("Consolas", 10), bg="#FFFFFF", fg="#0F172A", padx=12, pady=10)
        self.txt_os.pack(expand=True, fill="both", padx=10, pady=(0, 10))
        self.txt_os.insert("end", "Klik 'Analisis Arsitektur & Rekomendasi OS' untuk mengecek UEFI, TPM 2.0, Secure Boot & rekomendasi Windows.\n")

    def _build_tab_checklist(self):
        frame = ttk.Frame(self.tab_checklist, padding=14)
        frame.pack(expand=True, fill="both")
        ttk.Label(frame, text="Checklist Pengecekan Fisik & Transaksi Laptop/PC Second", font=("Segoe UI", 12, "bold")).pack(anchor="w", pady=(0, 8))

        items = [
            "Cek fisik bodi, engsel (untuk laptop), dan baut (bekas bongkaran kasar?).",
            "Cek semua port USB-A, USB-C/Thunderbolt, HDMI, Audio Jack 3.5mm, LAN, dan SD Card Reader.",
            "Cek charger/PSU original (watt sesuai spek, kabel tidak terkelupas, pengisian daya stabil).",
            "Cek touchpad (klik kiri/kanan, scroll 2 jari) dan fingerprint/Face ID jika tersedia.",
            "Cek Wi-Fi (sambungkan ke hotspot HP) dan Bluetooth.",
            "Cek hembusan kipas saat idle & stress test ringan (halus, tidak bergetar/berisik, tidak overheat).",
            "Pastikan BIOS tidak terkunci password & bebas Computrace / MDM kantor.",
            "Cocokkan Serial Number di stiker bodi/dus dengan hasil scan BIOS di Tab 1.",
        ]
        self.checklist_vars = []
        for item in items:
            var = tk.BooleanVar(value=False)
            self.checklist_vars.append((item, var))
            ttk.Checkbutton(frame, text=item, variable=var).pack(anchor="w", pady=4)

        ttk.Label(frame, text="Catatan Tambahan / Data Pelanggan:", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(12, 4))
        self.txt_notes = scrolledtext.ScrolledText(frame, height=6, font=("Segoe UI", 10))
        self.txt_notes.pack(fill="x")

    # ---------------- HELPERS ----------------
    def _update_internet_badge(self):
        ok = check_internet()
        txt = "🌐 Online (Siap Lookup)" if ok else "🔌 Offline Mode"
        bg = "#0284C7" if ok else "#475569"
        self.root.after(0, lambda: self.net_badge.configure(text=txt, bg=bg))

    def _set_card(self, key: str, value: str, color: str = "#0F172A"):
        def _do():
            self.card_vars[key].set(value)
            self.card_frames[key].configure(bg=color)
        self.root.after(0, _do)

    def _set_status(self, msg: str, busy: bool = False):
        def _do():
            self.status_var.set(msg)
            self.progress.start(12) if busy else self.progress.stop()
        self.root.after(0, _do)

    def _write_text(self, widget: scrolledtext.ScrolledText, content: str):
        def _do():
            widget.delete("1.0", "end")
            widget.insert("end", content)
        self.root.after(0, _do)

    def _launch_win_tool(self, cmd: str):
        if IS_WINDOWS:
            subprocess.Popen(cmd, shell=True)

    def launch_sfc_repair(self):
        if not IS_WINDOWS:
            return
        if messagebox.askyesno(
            "Perbaiki File Sistem Windows",
            "Ini akan membuka Command Prompt untuk menjalankan:\n"
            "sfc /scannow\n\n"
            "Pastikan Bhikompair_Checker dibuka sebagai Administrator agar perintah berjalan penuh. Lanjutkan?",
        ):
            subprocess.Popen('cmd /k "echo Menjalankan SFC /SCANNOW... && sfc /scannow"', creationflags=subprocess.CREATE_NEW_CONSOLE)

    def test_speaker(self):
        if winsound:
            threading.Thread(target=lambda: [winsound.Beep(f, 220) for f in (440, 554, 659, 880)], daemon=True).start()
        else:
            self.root.bell()

    def open_camera(self):
        if IS_WINDOWS:
            subprocess.Popen("start microsoft.windows.camera:", shell=True)

    def run_cpu_stress(self):
        def _worker():
            self._set_status("Stress Test CPU berjalan (15 detik)...", busy=True)
            cores = os.cpu_count() or 4
            stop_at = time.time() + 15
            results = [0] * cores

            def _burn(idx):
                cnt, x = 0, 1.0001
                while time.time() < stop_at:
                    x = (x * 1.000001) % 999999.1
                    cnt += 1
                results[idx] = cnt

            threads = [threading.Thread(target=_burn, args=(i,), daemon=True) for i in range(cores)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

            self._set_status("Stress Test CPU selesai.", busy=False)
            self.root.after(0, lambda: messagebox.showinfo("Stress Test Selesai", f"Stress test {cores} thread selesai tanpa crash.\nTotal iterasi: {sum(results):,}"))
        threading.Thread(target=_worker, daemon=True).start()

    # ---------------- OVERALL HEALTH SCORE ----------------
    def _compute_overall_health(self):
        if not IS_WINDOWS:
            return
        score = 0
        reasons = []
        max_possible = 100

        # 1. Storage, SMART & Ruang Disk C: (25 poin)
        disks = self.audit_data.get("storage") or []
        vols = self.audit_data.get("volumes") or []
        c_vol = next((v for v in vols if str(v.get("Drive", "")).upper().startswith("C:")), None)
        c_full_warn = bool(c_vol and (float(c_vol.get("UsedPct", 0)) >= 90 or float(c_vol.get("FreeGB", 999)) < 15))

        if not disks:
            disk_pts = 15
            reasons.append("Storage: Info SMART terbatas (+15/25)")
        else:
            unhealthy = any(d.get("HealthStatus") != "Healthy" for d in disks)
            has_ssd = any(d.get("MediaType") == "SSD" for d in disks)
            max_wear = max((d.get("WearPct") or 0) for d in disks)
            if unhealthy:
                disk_pts = 0
                reasons.append("BAHAYA: Ada disk tidak sehat / SMART Warning (0/25)")
            elif not has_ssd:
                disk_pts = 18
                reasons.append("Masih HDD, disarankan upgrade SSD (+18/25)")
            elif max_wear >= 70:
                disk_pts = 12
                reasons.append(f"SSD mulai aus ({max_wear}%) (+12/25)")
            else:
                disk_pts = 25

        if c_full_warn and disk_pts > 5:
            disk_pts -= 5
            reasons.append(f"Disk C: hampir penuh ({c_vol.get('UsedPct')}%, sisa {c_vol.get('FreeGB')} GB) (-5)")
        score += disk_pts

        # 2. Stabilitas, Suhu Overheat & Hardware Log (25 poin)
        evt = self.audit_data.get("events") or {}
        therm = self.audit_data.get("thermals") or {}
        whea = evt.get("WHEA_HardwareError", 0)
        bsod = evt.get("BSOD_BugCheck", 0)
        d_err = evt.get("Disk_Error", 0)
        kp = evt.get("KernelPower41", 0)
        cpu_temp = therm.get("max_cpu_c")
        ssd_temp = therm.get("max_ssd_c")
        is_overheat = (cpu_temp is not None and cpu_temp >= 85) or (ssd_temp is not None and ssd_temp >= 70)

        if whea > 0 or d_err > 0:
            stab_pts = 0
            reasons.append(f"BAHAYA: Ada Hardware/Disk Error di log ({whea} WHEA, {d_err} Disk) (0/25)")
        elif bsod >= 3:
            stab_pts = 5
            reasons.append(f"Sering Blue Screen ({bsod}x dalam 14 hari) (+5/25)")
        elif bsod > 0:
            stab_pts = 12
            reasons.append(f"Pernah BSOD {bsod}x (+12/25)")
        elif kp >= 3:
            stab_pts = 18
            reasons.append(f"Sering mati mendadak / Kernel-Power 41 ({kp}x) (+18/25)")
        else:
            stab_pts = 25

        if is_overheat and stab_pts > 0:
            stab_pts = max(0, stab_pts - 10)
            reasons.append(f"OVERHEAT terdeteksi (CPU: {cpu_temp}°C, SSD: {ssd_temp}°C) (-10)")
        score += stab_pts

        # 3. Baterai (20 poin - normalisasi untuk PC Desktop)
        bat = self.audit_data.get("battery") or {}
        is_desktop = bool((self.audit_data.get("specs") or {}).get("IsDesktop"))
        if is_desktop and not bat.get("present"):
            max_possible = 80
        elif not bat.get("present"):
            score += 4
            reasons.append("Baterai tidak terdeteksi/rusak (+4/20)")
        else:
            hpct = bat.get("health_pct")
            if not isinstance(hpct, (int, float)):
                score += 12
                reasons.append("Kesehatan baterai tidak terbaca (+12/20)")
            elif hpct >= 80:
                score += 20
            elif hpct >= 60:
                score += 14
                reasons.append(f"Baterai menurun ({hpct}%) (+14/20)")
            elif hpct >= 40:
                score += 8
                reasons.append(f"Baterai lemah ({hpct}%) (+8/20)")
            else:
                score += 2
                reasons.append(f"Baterai drop/aus parah ({hpct}%) (+2/20)")

        # 4. Driver & Kesehatan Windows (15 poin)
        drv = self.audit_data.get("drivers") or {}
        winh = self.audit_data.get("windows_health") or {}
        devs = ensure_list(drv.get("Devices"))
        err_cnt = drv.get("TotalErrors", 0)
        has_code43 = any(d.get("ConfigManagerErrorCode") == 43 for d in devs)
        if has_code43:
            drv_pts = 0
            reasons.append("BAHAYA: Ada Device Error Code 43 / indikasi hardware rusak (0/15)")
        elif err_cnt >= 3:
            drv_pts = 5
            reasons.append(f"Banyak driver bermasalah ({err_cnt} device) (+5/15)")
        elif err_cnt > 0:
            drv_pts = 10
            reasons.append(f"Ada {err_cnt} driver belum terpasang/error (+10/15)")
        else:
            drv_pts = 15

        if winh.get("dism_corrupt"):
            drv_pts = max(0, drv_pts - 5)
            reasons.append("Windows System File terdeteksi bermasalah (perlu SFC/DISM) (-5)")
        score += drv_pts

        # 5. RAM: Kapasitas & Beban Pemakaian (15 poin)
        specs = self.audit_data.get("specs") or {}
        ram_gb = float(specs.get("TotalRAM_GB") or 0)
        free_ram = float(specs.get("FreeRAM_GB") or 0)
        ram_used_pct = round(((ram_gb - free_ram) / ram_gb) * 100, 1) if ram_gb > 0 else 0
        if ram_gb >= 8:
            ram_pts = 15
        elif ram_gb >= 4:
            ram_pts = 10
            reasons.append(f"RAM {ram_gb} GB pas-pasan, disarankan 8+ GB (+10/15)")
        else:
            ram_pts = 4
            reasons.append(f"RAM sangat kecil ({ram_gb} GB) (+4/15)")

        if ram_used_pct >= 88 and ram_pts > 3:
            ram_pts -= 3
            reasons.append(f"RAM tidak kuat/hampir penuh ({ram_used_pct}% terpakai saat ini) (-3)")
        score += ram_pts

        if max_possible != 100:
            score = round((score / max_possible) * 100)

        if score >= 85:
            verdict, bg, pct_fg = "🟢 SEHAT (Layak Bungkus!)", "#14532D", "#4ADE80"
        elif score >= 65:
            verdict, bg, pct_fg = "🟡 KURANG SEHAT (Masih Oke, Bahan Nego Harga)", "#78350F", "#FACC15"
        elif score >= 40:
            verdict, bg, pct_fg = "🟠 KURANG BANGET (Banyak PR / Butuh Biaya Perbaikan)", "#7C2D12", "#FB923C"
        else:
            verdict, bg, pct_fg = "🔴 INI BAHAYA EUY! (Risiko Tinggi / Sebaiknya Hindari)", "#7F1D1D", "#F87171"

        detail_txt = " | ".join(reasons) if reasons else "Semua komponen utama (Storage, Disk, Suhu, Stabilitas, Driver, Windows, RAM) dalam kondisi prima!"
        self.audit_data["health_score"] = {"score": score, "verdict": verdict, "detail": detail_txt}

        def _apply():
            self.score_pct_var.set(f"{score}%")
            self.score_verdict_var.set(verdict)
            self.score_detail_var.set(detail_txt)
            for fr in self.hb_frames:
                fr.configure(bg=bg)
            self.score_lbl_pct.configure(bg=bg, fg=pct_fg)
            self.score_lbl_verdict.configure(bg=bg, fg="#FFFFFF")
            self.score_lbl_detail.configure(bg=bg, fg="#F1F5F9")
        self.root.after(0, _apply)

    # ---------------- INTERNET LOOKUP ----------------
    def open_online_helper(self):
        if not check_internet():
            messagebox.showwarning("Offline", "Tidak terhubung internet. Sambungkan ke Wi-Fi/Hotspot dulu.")
            return
        specs = self.audit_data.get("specs", {})
        manu = str(specs.get("Manufacturer", "")).strip()
        model = str(specs.get("Model", "")).strip()
        cpu = str(specs.get("CPU_Name", "")).strip()

        win = tk.Toplevel(self.root)
        win.title("Bhikompair_Checker — Lookup Online")
        win.geometry("540x320")
        win.configure(bg="#F8FAFC")
        tk.Label(win, text="🌐 Pencarian Informasi & Driver Resmi Online", font=("Segoe UI", 12, "bold"), bg="#F8FAFC").pack(anchor="w", padx=16, pady=(14, 6))
        tk.Label(win, text=f"Perangkat: {manu or '-'} {model or '-'}\nCPU: {cpu or '-'}", bg="#F8FAFC", fg="#475569", justify="left").pack(anchor="w", padx=16, pady=(0, 12))

        for label, url in [
            ("🔎 Cari Halaman Driver Resmi Vendor Unit Ini", f"https://www.google.com/search?q={urllib.parse.quote(f'{manu} {model} official drivers support')}"),
            ("🧠 Cek Maksimal Upgrade RAM & Slot Unit Ini Online", f"https://www.google.com/search?q={urllib.parse.quote(f'{manu} {model} max ram upgrade spec')}"),
            ("⚙ Cek Spesifikasi Lengkap Prosesor (Intel/AMD)", f"https://www.google.com/search?q={urllib.parse.quote(f'{cpu} specifications')}"),
            ("🪟 Daftar CPU Resmi Didukung Windows 11 (Microsoft)", "https://learn.microsoft.com/en-us/windows-hardware/design/minimum/supported/windows-11-supported-intel-processors"),
        ]:
            ttk.Button(win, text=label, command=lambda u=url: webbrowser.open(u)).pack(fill="x", padx=16, pady=4)

    # ---------------- SCAN 1: HARDWARE, RAM, BATERAI & WIFI ----------------
    def scan_specs_and_battery(self):
        threading.Thread(target=self._do_scan_specs_and_battery, daemon=True).start()

    def _do_scan_specs_and_battery(self):
        self._set_status("Memindai CPU, detail slot RAM, baterai & Wi-Fi...", busy=True)
        lines = ["=" * 74, "LAPORAN SPESIFIKASI, MEMORI (RAM), BATERAI & JARINGAN", "=" * 74]

        if not IS_WINDOWS:
            self._set_card("hw", f"{platform.system()} ({platform.machine()})", "#475569")
            self._write_text(self.txt_specs, f"Host: {platform.platform()}\nJalankan di Windows untuk pembacaan WMI lengkap.")
            self._set_status("Selesai (Non-Windows).", busy=False)
            return

        ps_script = """
        $cs = Get-CimInstance Win32_ComputerSystem
        $enc = Get-CimInstance Win32_SystemEnclosure | Select-Object -First 1
        $bios = Get-CimInstance Win32_BIOS
        $cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
        $ram = Get-CimInstance Win32_PhysicalMemory
        $ramArr = Get-CimInstance Win32_PhysicalMemoryArray | Select-Object -First 1
        $gpu = Get-CimInstance Win32_VideoController
        $os = Get-CimInstance Win32_OperatingSystem
        [PSCustomObject]@{
            Manufacturer = $cs.Manufacturer; Model = $cs.Model
            ChassisTypes = if ($enc -and $enc.ChassisTypes) { @($enc.ChassisTypes) } else { @() }
            TotalRAM_GB = [math]::Round($cs.TotalPhysicalMemory / 1GB, 2)
            FreeRAM_GB = [math]::Round($os.FreePhysicalMemory / 1MB, 2)
            TotalSlots = if ($ramArr) { $ramArr.MemoryDevices } else { 0 }
            MaxCapGB = if ($ramArr -and $ramArr.MaxCapacity) { [math]::Round($ramArr.MaxCapacity / 1MB, 0) } else { 0 }
            SerialNumber = $bios.SerialNumber; BIOSVersion = $bios.SMBIOSBIOSVersion
            CPU_Name = $cpu.Name; CPU_Cores = $cpu.NumberOfCores; CPU_Threads = $cpu.NumberOfLogicalProcessors; CPU_MaxClockMHz = $cpu.MaxClockSpeed
            RAM_Sticks = @($ram | ForEach-Object {
                [PSCustomObject]@{
                    Slot = $_.DeviceLocator; CapacityGB = [math]::Round($_.Capacity / 1GB, 2)
                    SpeedMHz = $_.ConfiguredClockSpeed; MemType = $_.SMBIOSMemoryType
                    Manufacturer = $_.Manufacturer; PartNumber = ($_.PartNumber).Trim()
                }
            })
            GPUs = @($gpu | ForEach-Object {
                [PSCustomObject]@{
                    Name = $_.Name; DriverVersion = $_.DriverVersion
                    Resolution = if ($_.CurrentHorizontalResolution) { "$($_.CurrentHorizontalResolution)x$($_.CurrentVerticalResolution) @ $($_.CurrentRefreshRate)Hz" } else { "Standby / Secondary GPU" }
                }
            })
            OS_Caption = $os.Caption; OS_Arch = $os.OSArchitecture
        }
        """
        data, err = run_ps_json(ps_script, timeout=30)
        if data:
            chassis = ensure_list(data.get("ChassisTypes"))
            is_desktop = any(c in {3, 4, 5, 6, 7, 15, 16, 35, 36} for c in chassis)
            data["IsDesktop"] = is_desktop
            self.audit_data["specs"] = data

            sticks = ensure_list(data.get("RAM_Sticks"))
            used_slots = len(sticks)
            total_slots = data.get("TotalSlots") or used_slots
            total_ram = float(data.get("TotalRAM_GB") or 0)
            free_ram = float(data.get("FreeRAM_GB") or 0)
            max_cap = data.get("MaxCapGB", 0)
            ram_used_pct = round(((total_ram - free_ram) / total_ram) * 100, 1) if total_ram > 0 else 0

            def _fill_ram():
                for row in self.tree_ram.get_children():
                    self.tree_ram.delete(row)
                for s in sticks:
                    mtype = SMBIOS_MEM_TYPE.get(s.get("MemType"), f"Type {s.get('MemType')}")
                    self.tree_ram.insert("", "end", values=(s.get("Slot"), f"{s.get('CapacityGB')} GB", mtype, f"{s.get('SpeedMHz')} MHz", s.get("Manufacturer"), s.get("PartNumber")))
                for i in range(max(0, total_slots - used_slots)):
                    self.tree_ram.insert("", "end", values=(f"Slot Kosong #{i+1}", "0 GB (Tersedia)", "-", "-", "-", "-"))
            self.root.after(0, _fill_ram)

            self._set_card("hw", f"{data.get('Manufacturer')} {data.get('Model')}\n{data.get('CPU_Cores')}C/{data.get('CPU_Threads')}T", "#0284C7")
            ram_warn = " (BERAT!)" if ram_used_pct >= 88 else ""
            ram_color = "#DC2626" if (total_ram < 4 or ram_used_pct >= 90) else ("#D97706" if (total_ram < 8 or ram_used_pct >= 80) else "#16A34A")
            self._set_card("ram", f"{total_ram} GB (Terpakai {ram_used_pct}%){ram_warn}\nSlot: {used_slots}/{total_slots}", ram_color)

            dev_label = "PC Desktop / Tower" if is_desktop else "Laptop / Notebook"
            lines += [
                f"\n[PERANGKAT & BIOS]",
                f"  Tipe Perangkat : {dev_label}",
                f"  Merk / Model   : {data.get('Manufacturer')} {data.get('Model')}",
                f"  Serial Number  : {data.get('SerialNumber')}",
                f"  Versi BIOS     : {data.get('BIOSVersion')}",
                f"  OS Terpasang   : {data.get('OS_Caption')} ({data.get('OS_Arch')})",
                f"\n[PROSESOR]",
                f"  CPU            : {data.get('CPU_Name')}",
                f"  Core / Thread  : {data.get('CPU_Cores')} Cores / {data.get('CPU_Threads')} Threads @ {data.get('CPU_MaxClockMHz')} MHz",
                f"\n[MEMORI (RAM) & ANALISIS BEBAN]",
                f"  Total / Bebas  : {total_ram} GB / {free_ram} GB tersedia (Terpakai {ram_used_pct}%)",
                f"  Slot Terpakai  : {used_slots} dari {total_slots} slot (Maks. Board: {max_cap} GB)",
            ]
            if ram_used_pct >= 85 or total_ram < 8:
                lines.append("  ⚠ PERINGATAN RAM: Kapasitas/beban RAM tergolong berat untuk multitasking modern!")
            lines.append("\n[KARTU GRAFIS (GPU) & LAYAR]")
            for g in ensure_list(data.get("GPUs")):
                lines.append(f"  - {g.get('Name')} | Driver: {g.get('DriverVersion')} | Layar: {g.get('Resolution')}")
            lines.append("\n[ANALISIS POTENSI UPGRADE]")
            if total_slots > used_slots:
                lines.append(f"  - RAM : BISA UPGRADE (Tersedia {total_slots - used_slots} slot kosong, maks. board {max_cap} GB)")
            elif max_cap and total_ram < float(max_cap):
                lines.append(f"  - RAM : Slot penuh ({used_slots}/{total_slots}), bisa upgrade dengan tukar keping lebih besar (maks. {max_cap} GB)")
            else:
                lines.append(f"  - RAM : Sudah maksimal / Onboard ({total_ram} GB, {used_slots}/{total_slots} slot)")
        else:
            lines.append(f"\n[ERROR HARDWARE] {err}")

        bat = self._read_battery_health()
        self.audit_data["battery"] = bat
        lines.append("\n[KESEHATAN BATERAI]")
        if bat.get("present"):
            hpct = bat.get("health_pct")
            bcolor = "#16A34A" if isinstance(hpct, (int, float)) and hpct >= 80 else ("#D97706" if isinstance(hpct, (int, float)) and hpct >= 60 else "#DC2626")
            self._set_card("bat", f"{hpct}% ({bat.get('status')})\n{bat.get('verdict')}", bcolor)
            lines += [
                f"  Status         : {bat.get('status')}",
                f"  Design Cap     : {bat.get('design_mwh')} mWh",
                f"  Full Charge    : {bat.get('full_mwh')} mWh",
                f"  Battery Health : {hpct}% -> {bat.get('verdict')}",
            ]
            if bat.get("cycle_count") is not None:
                lines.append(f"  Cycle Count    : {bat.get('cycle_count')}")
        else:
            is_desk = bool((self.audit_data.get("specs") or {}).get("IsDesktop"))
            self._set_card("bat", "PC Desktop (AC)" if is_desk else "Tidak terdeteksi", "#0284C7" if is_desk else "#64748B")
            lines.append("  PC Desktop (menggunakan listrik AC langsung, tanpa baterai)." if is_desk else f"  {bat.get('message')}")

        lines += self._read_wifi_and_network()
        self._write_text(self.txt_specs, "\n".join(lines))
        self._set_status("Scan hardware, RAM, baterai & Wi-Fi selesai.", busy=False)

    def _read_battery_health(self) -> dict:
        ps_bat = """
        $bat = Get-CimInstance Win32_Battery -ErrorAction SilentlyContinue | Select-Object -First 1
        if (-not $bat) { [PSCustomObject]@{ Present = $false }; return }
        $static = Get-CimInstance -Namespace root/wmi -ClassName BatteryStaticData -ErrorAction SilentlyContinue | Select-Object -First 1
        $full = Get-CimInstance -Namespace root/wmi -ClassName BatteryFullChargedCapacity -ErrorAction SilentlyContinue | Select-Object -First 1
        $cycle = Get-CimInstance -Namespace root/wmi -ClassName BatteryCycleCount -ErrorAction SilentlyContinue | Select-Object -First 1
        [PSCustomObject]@{
            Present = $true; ChargePct = $bat.EstimatedChargeRemaining
            DesignCap = if ($static) { $static.DesignedCapacity } else { 0 }
            FullCap = if ($full) { $full.FullChargedCapacity } else { 0 }
            CycleCount = if ($cycle) { $cycle.CycleCount } else { $null }
        }
        """
        b, _ = run_ps_json(ps_bat, timeout=20)
        if not b or not b.get("Present"):
            return {"present": False, "message": "Baterai tidak terdeteksi."}
        design, full = int(b.get("DesignCap") or 0), int(b.get("FullCap") or 0)
        cycle = b.get("CycleCount")

        if design <= 0 or full <= 0:
            try:
                tmp_xml = os.path.join(tempfile.gettempdir(), "bhikompair_bat.xml")
                run_ps(f'powercfg /batteryreport /xml /output "{tmp_xml}"', timeout=20)
                if os.path.exists(tmp_xml):
                    for elem in ET.parse(tmp_xml).getroot().iter():
                        tag = elem.tag.split("}")[-1]
                        if tag == "DesignCapacity" and design <= 0 and elem.text and elem.text.isdigit():
                            design = int(elem.text)
                        elif tag == "FullChargeCapacity" and full <= 0 and elem.text and elem.text.isdigit():
                            full = int(elem.text)
                        elif tag == "CycleCount" and cycle is None and elem.text and elem.text.isdigit():
                            cycle = int(elem.text)
                    try:
                        os.remove(tmp_xml)
                    except OSError:
                        pass
            except Exception:
                pass

        health = round((full / design) * 100, 1) if design > 0 and full > 0 else None
        verdict = "Tidak terbaca" if health is None else ("SEHAT" if health >= 80 else ("MENURUN" if health >= 60 else "AUS / DROP"))
        return {
            "present": True, "status": f"{b.get('ChargePct')}%", "design_mwh": design,
            "full_mwh": full, "health_pct": health if health is not None else "N/A",
            "cycle_count": cycle, "verdict": verdict,
        }

    def _read_wifi_and_network(self) -> list[str]:
        out_lines = ["\n[WI-FI, BLUETOOTH & JARINGAN]"]
        ps_net = """
        $adapters = Get-NetAdapter -ErrorAction SilentlyContinue | Select-Object Name, InterfaceDescription, Status, LinkSpeed
        $bt = Get-PnpDevice -Class Bluetooth -ErrorAction SilentlyContinue | Where-Object { $_.FriendlyName -notmatch 'Enumerator|Service|Protocol|Transport|RFCOMM' } | Select-Object -First 3 FriendlyName, Status
        $wlanIf = (netsh wlan show interfaces) -join "`n"
        $wlanNets = (netsh wlan show networks mode=bssid) -join "`n"
        [PSCustomObject]@{ Adapters = @($adapters); Bluetooth = @($bt); WlanInterface = $wlanIf; WlanNetworks = $wlanNets }
        """
        net, err = run_ps_json(ps_net, timeout=20)
        if not net:
            out_lines.append(f"  Gagal membaca info jaringan: {err}")
            return out_lines
        for ad in ensure_list(net.get("Adapters")):
            out_lines.append(f"  - Adapter [{ad.get('Name')}]: {ad.get('InterfaceDescription')} | {ad.get('Status')} ({ad.get('LinkSpeed')})")
        for bt in ensure_list(net.get("Bluetooth")):
            out_lines.append(f"  - Bluetooth: {bt.get('FriendlyName')} | {bt.get('Status')}")
        wlan_if = str(net.get("WlanInterface") or "")
        for key in ("SSID", "Signal", "Radio type", "State"):
            for ln in wlan_if.splitlines():
                if ln.strip().startswith(key) and "BSSID" not in ln:
                    out_lines.append(f"  - Wi-Fi {ln.strip()}")
                    break
        ssids = [ln.strip() for ln in str(net.get("WlanNetworks") or "").splitlines() if ln.strip().startswith("SSID ") and ":" in ln]
        out_lines.append(f"  - Sinyal Wi-Fi di Sekitar: {len(ssids)} jaringan")
        for s in ssids[:5]:
            out_lines.append(f"      * {s}")
        return out_lines

    def test_wifi_network(self):
        def _worker():
            self._set_status("Menguji adapter Wi-Fi, Bluetooth & ping...", busy=True)
            if not IS_WINDOWS:
                self._set_status("Hanya tersedia di Windows.", busy=False)
                return
            lines = self._read_wifi_and_network()
            ok_ping, ping_out = run_ps("Test-Connection -ComputerName 8.8.8.8 -Count 2 -ErrorAction SilentlyContinue | Select-Object Address, ResponseTime | Format-Table -AutoSize | Out-String", timeout=15)
            lines.append("\n[TES PING INTERNET (8.8.8.8)]")
            lines.append("  " + (ping_out.strip() if ok_ping and ping_out.strip() else "Tidak ada koneksi internet / Ping gagal."))
            self._set_status("Tes Wi-Fi & jaringan selesai.", busy=False)
            self.root.after(0, lambda: messagebox.showinfo("Hasil Cek Wi-Fi & Jaringan", "\n".join(lines)))
        threading.Thread(target=_worker, daemon=True).start()

    # ---------------- SCAN 2: OVERHEAT, DISK PENUH, DRIVER, WINDOWS & EVENT LOG ----------------
    def scan_damage_and_drivers(self):
        threading.Thread(target=self._do_scan_damage_and_drivers, daemon=True).start()

    def _do_scan_damage_and_drivers(self):
        self._set_status("Mengaudit overheat, ruang disk, driver, Windows & event log...", busy=True)
        lines = ["=" * 74, "AUDIT OVERHEAT, DISK PENUH, DRIVER, WINDOWS & LOG SISTEM", "=" * 74]

        if not IS_WINDOWS:
            self._write_text(self.txt_audit, "Audit lengkap hanya tersedia di Windows.")
            self._set_status("Selesai (Non-Windows).", busy=False)
            return

        # 1. Storage SMART & Partisi Hampir Penuh
        ps_disk = """
        $disks = Get-PhysicalDisk | ForEach-Object {
            $rel = $_ | Get-StorageReliabilityCounter -ErrorAction SilentlyContinue
            [PSCustomObject]@{
                FriendlyName = $_.FriendlyName; MediaType = "$($_.MediaType)"; BusType = "$($_.BusType)"
                SizeGB = [math]::Round($_.Size / 1GB, 1); HealthStatus = "$($_.HealthStatus)"
                Temperature = if ($rel) { $rel.Temperature } else { $null }
                WearPct = if ($rel) { $rel.Wear } else { $null }
            }
        }
        $vols = Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3" | ForEach-Object {
            $tot = [math]::Round($_.Size / 1GB, 1)
            $free = [math]::Round($_.FreeSpace / 1GB, 1)
            $pct = if ($_.Size -gt 0) { [math]::Round((($_.Size - $_.FreeSpace) / $_.Size) * 100, 1) } else { 0 }
            [PSCustomObject]@{ Drive = $_.DeviceID; Label = $_.VolumeName; SizeGB = $tot; FreeGB = $free; UsedPct = $pct }
        }
        [PSCustomObject]@{ Disks = @($disks); Volumes = @($vols) }
        """
        st_data, _ = run_ps_json(ps_disk, timeout=25)
        disk_list = ensure_list((st_data or {}).get("Disks"))
        vol_list = ensure_list((st_data or {}).get("Volumes"))
        self.audit_data["storage"] = disk_list
        self.audit_data["volumes"] = vol_list

        def _fill_disk():
            for r in self.tree_disk.get_children():
                self.tree_disk.delete(r)
            for d in disk_list:
                self.tree_disk.insert("", "end", values=(
                    d.get("FriendlyName"), f"{d.get('MediaType')} / {d.get('BusType')}", f"{d.get('SizeGB')} GB",
                    d.get("HealthStatus"), f"{d.get('Temperature')}°C" if d.get("Temperature") is not None else "-",
                    f"{d.get('WearPct')}%" if d.get("WearPct") is not None else "-",
                ))
        self.root.after(0, _fill_disk)

        lines.append("\n[1. KAPASITAS PARTISI & PERINGATAN DISK PENUH]")
        c_warn = False
        for v in vol_list:
            upct, free_gb = float(v.get("UsedPct") or 0), float(v.get("FreeGB") or 0)
            warn = " ⚠ HAMPIR PENUH!" if (upct >= 90 or free_gb < 15) else ""
            if str(v.get("Drive", "")).upper().startswith("C:") and warn:
                c_warn = True
            lines.append(f"  - Drive {v.get('Drive')} ({v.get('Label') or 'Local'}): Terpakai {upct}% | Sisa {free_gb} GB dari {v.get('SizeGB')} GB{warn}")

        all_healthy = all(d.get("HealthStatus") == "Healthy" for d in disk_list) if disk_list else False
        disk_color = "#DC2626" if (not all_healthy or c_warn) else "#16A34A"
        c_info = next((f"C: sisa {v.get('FreeGB')} GB" for v in vol_list if str(v.get("Drive", "")).upper().startswith("C:")), "")
        self._set_card("disk", f"{'Healthy' if all_healthy else 'CEK SMART'} | {c_info}", disk_color if disk_list else "#D97706")

        # 2. Penentuan Overheat (CPU Thermal Zone + SSD Temp)
        ps_therm = """
        $tz = Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature -ErrorAction SilentlyContinue
        if (-not $tz) { $tz = Get-CimInstance Win32_PerfFormattedData_Counters_ThermalZoneInformation -ErrorAction SilentlyContinue }
        $temps = @($tz | ForEach-Object {
            $raw = if ($_.CurrentTemperature) { $_.CurrentTemperature } elseif ($_.Temperature) { $_.Temperature } else { $null }
            if ($raw -and $raw -gt 2000) { [math]::Round(($raw / 10) - 273.15, 1) }
            elseif ($raw -and $raw -gt 200) { [math]::Round($raw - 273.15, 1) }
            elseif ($raw) { $raw }
        })
        @($temps)
        """
        t_raw, _ = run_ps_json(ps_therm, timeout=15)
        cpu_temps = [float(x) for x in ensure_list(t_raw) if isinstance(x, (int, float)) and 15 <= float(x) <= 125]
        ssd_temps = [float(d.get("Temperature")) for d in disk_list if d.get("Temperature") is not None]
        max_cpu_c = max(cpu_temps) if cpu_temps else None
        max_ssd_c = max(ssd_temps) if ssd_temps else None
        self.audit_data["thermals"] = {"max_cpu_c": max_cpu_c, "max_ssd_c": max_ssd_c}

        lines.append("\n[2. PENENTUAN OVERHEAT (SUHU CPU & STORAGE)]")
        if max_cpu_c is not None:
            status_cpu = "🔥 OVERHEAT! (Segera repaste/bersihkan kipas)" if max_cpu_c >= 85 else ("⚠ HANGAT" if max_cpu_c >= 70 else "✅ NORMAL")
            lines.append(f"  - Suhu Thermal Zone CPU : {max_cpu_c}°C -> {status_cpu}")
        else:
            lines.append("  - Suhu Thermal Zone CPU : Sensor dikunci vendor (lakukan Stress CPU & rasakan suhu angin kipas).")
        if max_ssd_c is not None:
            status_ssd = "🔥 SSD OVERHEAT!" if max_ssd_c >= 70 else "✅ NORMAL"
            lines.append(f"  - Suhu Storage (SSD)    : {max_ssd_c}°C -> {status_ssd}")

        # Update card hw dengan suhu jika terbaca
        if max_cpu_c is not None:
            specs = self.audit_data.get("specs") or {}
            hw_title = f"{specs.get('Manufacturer', '')} {specs.get('Model', '')}".strip() or "Unit Terdeteksi"
            self._set_card("hw", f"{hw_title}\nSuhu CPU: {max_cpu_c}°C", "#DC2626" if max_cpu_c >= 85 else "#0284C7")

        # 3. Driver & Device Manager
        ps_drv = """
        $errs = Get-CimInstance Win32_PnPEntity | Where-Object { $_.ConfigManagerErrorCode -ne 0 } |
            Select-Object Name, ConfigManagerErrorCode, Status, PNPClass
        [PSCustomObject]@{ TotalErrors = @($errs).Count; Devices = @($errs) }
        """
        drv, err = run_ps_json(ps_drv, timeout=25)
        self.audit_data["drivers"] = drv or {}
        lines.append("\n[3. AUDIT DRIVER & DEVICE MANAGER]")
        drv_err_cnt = 0
        if drv:
            drv_err_cnt = drv.get("TotalErrors", 0)
            if drv_err_cnt == 0:
                lines.append("  ✅ Semua perangkat & driver normal (0 error di Device Manager).")
            else:
                lines.append(f"  ⚠ Ditemukan {drv_err_cnt} perangkat bermasalah:")
                for d in ensure_list(drv.get("Devices")):
                    code = d.get("ConfigManagerErrorCode")
                    lines.append(f"     - {d.get('Name')} [Code {code}]")
                    lines.append(f"       Solusi: {PNP_ERROR_SOLUTIONS.get(code, 'Cek update driver resmi dari situs vendor.')}")
        else:
            lines.append(f"  Gagal membaca driver: {err}")

        # 4. Kesehatan Windows (Aktivasi, System File Check, Pending Reboot)
        ps_win = """
        $lic = Get-CimInstance SoftwareLicensingProduct -ErrorAction SilentlyContinue |
            Where-Object { $_.PartialProductKey -and $_.Name -like '*Windows*' } | Select-Object -First 1 Name, LicenseStatus
        $pending = Test-Path 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Component Based Servicing\\RebootPending'
        $dismOut = (dism /online /cleanup-image /checkhealth 2>&1) -join "`n"
        [PSCustomObject]@{
            LicenseStatus = if ($lic) { $lic.LicenseStatus } else { -1 }
            PendingReboot = $pending
            DismCheck = $dismOut
        }
        """
        winh, _ = run_ps_json(ps_win, timeout=25)
        dism_txt = str((winh or {}).get("DismCheck") or "")
        dism_corrupt = any(w in dism_txt.lower() for w in ("repairable", "corrupted", "error:"))
        lic_code = (winh or {}).get("LicenseStatus", -1)
        lic_map = {1: "Aktif / Terlisensi", 0: "Belum Aktivasi", 2: "Masa Tenggang", 5: "Notifikasi Aktivasi"}
        lic_str = lic_map.get(lic_code, f"Status {lic_code}")
        self.audit_data["windows_health"] = {"license": lic_str, "dism_corrupt": dism_corrupt, "pending_reboot": bool((winh or {}).get("PendingReboot"))}

        lines.append("\n[4. AUDIT KESEHATAN WINDOWS]")
        lines.append(f"  - Aktivasi Windows    : {lic_str}")
        lines.append(f"  - Integritas Sistem   : {'⚠ TERDETEKSI KORUP (Klik Perbaiki Windows / SFC)' if dism_corrupt else '✅ Sehat (No component store corruption)'}")
        lines.append(f"  - Pending Reboot      : {'Ya (Perlu restart untuk selesaikan update)' if (winh or {}).get('PendingReboot') else 'Tidak'}")

        # 5. Event Log 14 Hari (BSOD, WHEA, RAM, Disk)
        ps_evt = """
        $since = (Get-Date).AddDays(-14)
        [PSCustomObject]@{
            KernelPower41 = @(Get-WinEvent -FilterHashtable @{LogName='System'; Id=41; StartTime=$since} -ErrorAction SilentlyContinue).Count
            BSOD_BugCheck = @(Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName='Microsoft-Windows-WER-SystemErrorReporting'; StartTime=$since} -ErrorAction SilentlyContinue).Count
            WHEA_HardwareError = @(Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName='Microsoft-Windows-WHEA-Logger'; Level=2; StartTime=$since} -ErrorAction SilentlyContinue).Count
            Disk_Error = @(Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName='disk'; Level=2; StartTime=$since} -ErrorAction SilentlyContinue).Count
            App_Crash = @(Get-WinEvent -FilterHashtable @{LogName='Application'; Id=1000; StartTime=$since} -ErrorAction SilentlyContinue).Count
        }
        """
        evt, _ = run_ps_json(ps_evt, timeout=25)
        self.audit_data["events"] = evt or {}
        lines.append("\n[5. AUDIT LOG KERUSAKAN (14 HARI TERAKHIR)]")
        hw_warn = 0
        if evt:
            kp, bsod, whea, d_err, app_c = evt.get("KernelPower41", 0), evt.get("BSOD_BugCheck", 0), evt.get("WHEA_HardwareError", 0), evt.get("Disk_Error", 0), evt.get("App_Crash", 0)
            hw_warn = whea + d_err + bsod
            lines += [
                f"  - Kernel-Power 41 (Mati mendadak) : {kp} kali",
                f"  - Blue Screen (BSOD / BugCheck)   : {bsod} kali",
                f"  - WHEA Hardware/RAM Error         : {whea} kali",
                f"  - Disk I/O Error                  : {d_err} kali",
                f"  - Aplikasi Force Close (ID 1000)  : {app_c} kali",
            ]
        self._set_card("drv", f"Driver Err: {drv_err_cnt}\nWin: {'Bermasalah' if dism_corrupt else 'Sehat'} | Log: {hw_warn}", "#DC2626" if (drv_err_cnt > 0 or hw_warn > 0 or dism_corrupt) else "#16A34A")
        self._write_text(self.txt_audit, "\n".join(lines))
        self._set_status("Audit lengkap selesai.", busy=False)

    # ---------------- SCAN 3: ARSITEKTUR & REKOMENDASI OS ----------------
    def scan_architecture_and_os(self):
        threading.Thread(target=self._do_scan_architecture_and_os, daemon=True).start()

    def _do_scan_architecture_and_os(self):
        self._set_status("Menganalisis arsitektur, UEFI, TPM & rekomendasi Windows...", busy=True)
        lines = ["=" * 74, "ANALISIS ARSITEKTUR & REKOMENDASI INSTAL ULANG WINDOWS", "=" * 74]
        if not IS_WINDOWS:
            self._write_text(self.txt_os, "Analisis arsitektur Windows hanya tersedia di Windows.")
            self._set_status("Selesai (Non-Windows).", busy=False)
            return

        ps_arch = """
        $cs = Get-CimInstance Win32_ComputerSystem
        $cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
        $disks = Get-PhysicalDisk | Select-Object MediaType
        $tpm = Get-Tpm -ErrorAction SilentlyContinue
        $sb = $null
        try { $sb = Confirm-SecureBootUEFI -ErrorAction Stop } catch { $sb = "Unsupported/Legacy" }
        $fw = if ($env:firmware_type) { $env:firmware_type } else { if ($sb -eq "Unsupported/Legacy") { "Legacy BIOS" } else { "UEFI" } }
        [PSCustomObject]@{
            SystemType = $cs.SystemType; CPU_Name = $cpu.Name; CPU_ArchCode = $cpu.Architecture
            RAM_GB = [math]::Round($cs.TotalPhysicalMemory / 1GB, 2); Firmware = $fw
            SecureBoot = "$sb"; TPM_Present = if ($tpm) { $tpm.TpmPresent } else { $false }
            HasSSD = (@($disks | Where-Object { $_.MediaType -eq 'SSD' }).Count -gt 0)
        }
        """
        arch, err = run_ps_json(ps_arch, timeout=25)
        if not arch:
            self._write_text(self.txt_os, f"Gagal membaca arsitektur: {err}")
            self._set_status("Gagal analisis arsitektur.", busy=False)
            return

        self.audit_data["architecture"] = arch
        arch_map = {0: "x86 (32-bit)", 5: "ARM", 9: "x64 (64-bit)", 12: "ARM64 (64-bit)"}
        arch_label = arch_map.get(arch.get("CPU_ArchCode"), f"Code {arch.get('CPU_ArchCode')}")
        ram_gb = float(arch.get("RAM_GB") or 0)
        has_ssd, tpm_ok = bool(arch.get("HasSSD")), bool(arch.get("TPM_Present"))
        uefi_ok = "uefi" in str(arch.get("Firmware", "")).lower()

        lines += [
            "\n[DATA ARSITEKTUR & KEAMANAN]",
            f"  Arsitektur CPU : {arch_label} ({arch.get('SystemType')})",
            f"  Prosesor       : {arch.get('CPU_Name')}",
            f"  RAM Terpasang  : {ram_gb} GB",
            f"  Storage SSD    : {'Ya (SSD)' if has_ssd else 'Tidak / HDD'}",
            f"  Mode Firmware  : {arch.get('Firmware')}",
            f"  Secure Boot    : {arch.get('SecureBoot')}",
            f"  TPM 2.0        : {'Aktif' if tpm_ok else 'Tidak terdeteksi / Nonaktif di BIOS'}",
        ]

        if "ARM64" in arch_label:
            rec_os, rufus, notes = "Windows 11 ARM64", "GPT / UEFI (ARM64 ISO)", ["Wajib menggunakan ISO Windows ARM64 resmi Microsoft."]
        elif ram_gb < 3.5 or ("32-bit" in arch_label and "64" not in arch_label):
            rec_os, rufus, notes = "Windows 10 32-bit / Linux Ringan", "MBR / Legacy atau GPT", ["RAM < 4 GB tidak ideal untuk Windows 11. Upgrade RAM ke minimal 8 GB terlebih dahulu."]
        elif tpm_ok and uefi_ok and ram_gb >= 8 and has_ssd:
            rec_os, rufus, notes = "Windows 11 (24H2) Home/Pro 64-bit", "GPT / UEFI (Non-CSM) di Rufus", ["Hardware memenuhi syarat modern (UEFI, TPM 2.0, RAM >= 8 GB, SSD)."]
        elif ram_gb >= 8 and has_ssd and not tpm_ok:
            rec_os, rufus, notes = "Windows 10 Pro/LTSC 64-bit (atau Win 11 Bypass TPM)", "GPT (UEFI) / MBR (Legacy)", ["Cek fitur TPM (Intel PTT / AMD fTPM) di BIOS. Jika tetap tidak ada, Windows 10 LTSC 64-bit paling stabil."]
        else:
            rec_os, rufus, notes = "Windows 10 Home / IoT LTSC 64-bit", ("GPT / UEFI" if uefi_ok else "MBR / Legacy"), ["Disarankan upgrade ke SSD dan/atau RAM 8 GB agar performa Windows lancar."]

        self._set_card("os", f"{rec_os}\nSkema: {rufus.split()[0]}", "#7C3AED")
        lines += ["\n[REKOMENDASI INSTAL ULANG]", f"  ▶ Pilihan Utama : {rec_os}", f"  ▶ Skema Rufus   : {rufus}"] + [f"  • {n}" for n in notes]
        self._write_text(self.txt_os, "\n".join(lines))
        self._set_status("Analisis arsitektur selesai.", busy=False)

    # ---------------- RUN ALL & EXPORT ----------------
    def run_all_scans(self):
        def _seq():
            self._do_scan_specs_and_battery()
            self._do_scan_damage_and_drivers()
            self._do_scan_architecture_and_os()
            self._compute_overall_health()
            self._set_status("Semua pemeriksaan selesai! Lihat Skor Kesehatan di atas.", busy=False)
        threading.Thread(target=_seq, daemon=True).start()

    def export_report(self, fmt: str):
        ext = ".html" if fmt == "html" else ".txt"
        path = filedialog.asksaveasfilename(
            defaultextension=ext,
            initialfile=f"Bhikompair_Audit_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}{ext}",
            filetypes=[(f"{fmt.upper()} Files", f"*{ext}"), ("All Files", "*.*")],
        )
        if not path:
            return
        hs = self.audit_data.get("health_score") or {}
        score_txt = f"SKOR KESEHATAN: {hs.get('score', '--')}% -> {hs.get('verdict', 'Belum diaudit')}\nCatatan: {hs.get('detail', '-')}"
        specs_txt = self.txt_specs.get("1.0", "end").strip()
        audit_txt = self.txt_audit.get("1.0", "end").strip()
        os_txt = self.txt_os.get("1.0", "end").strip()
        notes_txt = self.txt_notes.get("1.0", "end").strip()
        checks = "\n".join(f"[{'X' if v.get() else ' '}] {lbl}" for lbl, v in self.checklist_vars)

        if fmt == "txt":
            header_txt = "Bhikompair_Checker | Owner by BHIKOMPAIR\nWaktu: " + datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n\n".join([header_txt, score_txt, specs_txt, audit_txt, os_txt, "=== CHECKLIST ===\n" + checks, "=== CATATAN ===\n" + notes_txt]))
        else:
            import html as h
            html_doc = f"""<!DOCTYPE html><html lang="id"><head><meta charset="utf-8"><title>Bhikompair_Checker — Laporan Audit</title>
<style>body{{font-family:Segoe UI,sans-serif;background:#f8fafc;color:#0f172a;max-width:960px;margin:24px auto;padding:0 16px}}
.card{{background:#fff;border:1px solid #cbd5e1;border-radius:8px;padding:16px;margin-bottom:16px}}
.score{{background:#0f172a;color:#fff;border-radius:8px;padding:16px;margin-bottom:16px}}
pre{{background:#f1f5f9;padding:12px;border-radius:6px;overflow-x:auto;font-family:Consolas,monospace;font-size:13px}}</style>
</head><body><h1>Bhikompair_Checker — Laporan Audit Perangkat</h1><p><strong>Owner by BHIKOMPAIR</strong> | Waktu: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
<div class="score"><h2>{h.escape(str(hs.get('score', '--')))}% — {h.escape(str(hs.get('verdict', 'Belum diaudit')))}</h2><p>{h.escape(str(hs.get('detail', '-')))}</p></div>
<div class="card"><h2>1. Hardware, RAM, Baterai & Jaringan</h2><pre>{h.escape(specs_txt)}</pre></div>
<div class="card"><h2>2. Audit Overheat, Disk, Driver & Windows</h2><pre>{h.escape(audit_txt)}</pre></div>
<div class="card"><h2>3. Arsitektur & Rekomendasi Windows</h2><pre>{h.escape(os_txt)}</pre></div>
<div class="card"><h2>4. Checklist & Catatan</h2><pre>{h.escape(checks + chr(10)*2 + notes_txt)}</pre></div></body></html>"""
            with open(path, "w", encoding="utf-8") as f:
                f.write(html_doc)
        messagebox.showinfo("Export Berhasil", f"Laporan disimpan ke:\n{path}")


def main():
    root = tk.Tk()
    LaptopAuditorApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()