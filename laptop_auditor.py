#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Bhikompair_Checker v2.4 — Owner by BHIKOMPAIR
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
6. Diagnosis & Solusi: menjelaskan TIAP masalah (Event Log, BSOD, Baterai, Disk, Suhu, RAM,
   Driver, Windows) beserta kemungkinan penyebab dan langkah perbaikannya.
"""

import base64
import ctypes
import datetime
import json
import multiprocessing
import os
import platform
import re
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


APP_TITLE = "Bhikompair_Checker v2.4 — Owner by BHIKOMPAIR"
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
    3: "Driver korup atau RAM sistem kurang. Uninstall perangkat lalu Scan for hardware changes.",
    14: "Perangkat butuh restart agar berfungsi. Restart laptop/PC.",
    19: "Konfigurasi registry perangkat rusak. Uninstall perangkat & driver, lalu install ulang driver resmi.",
    24: "Perangkat tidak ada / tidak terdeteksi benar atau driver belum lengkap. Cek fisik & install driver chipset.",
    39: "Windows gagal memuat driver (driver korup/hilang). Install ulang driver resmi vendor.",
    48: "Driver diblokir karena diketahui bermasalah. Unduh versi driver terbaru dari vendor.",
}

# Kode Device Manager yang bukan kerusakan (dinonaktifkan user / perangkat sedang tidak terpasang)
PNP_NON_FAULT_CODES = {22, 45}

SMBIOS_MEM_TYPE = {
    20: "DDR", 21: "DDR2", 24: "DDR3", 26: "DDR4", 27: "LPDDR",
    28: "LPDDR2", 29: "LPDDR3", 30: "LPDDR4", 34: "DDR5", 35: "LPDDR5",
}
# Fallback Win32_PhysicalMemory.MemoryType (BIOS lama sering mengisi SMBIOSMemoryType = 0)
LEGACY_MEM_TYPE = {20: "DDR", 21: "DDR2", 24: "DDR3", 26: "DDR4"}

# Chassis type SMBIOS untuk PC Desktop / Tower / All-in-One / Mini PC
DESKTOP_CHASSIS = {3, 4, 5, 6, 7, 13, 15, 16, 24, 35, 36}

# ---------------- TINGKAT KEPARAHAN (dipakai di Diagnosis & Solusi) ----------------
SEV_KRITIS, SEV_TINDAKAN, SEV_PERHATIAN, SEV_INFO, SEV_OK = 0, 1, 2, 3, 4
SEV_LABEL = {
    SEV_KRITIS: "🔴 KRITIS", SEV_TINDAKAN: "🟠 PERLU TINDAKAN", SEV_PERHATIAN: "🟡 PERHATIAN",
    SEV_INFO: "ℹ INFO", SEV_OK: "✅ OK",
}
CAT_LABEL = {
    "hardware": "Hardware", "driver": "Driver", "windows": "Windows/Software",
    "noise": "Noise (aman diabaikan)", "lainnya": "Lainnya",
}

# ---------------- DATABASE KODE BLUE SCREEN (BugCheck) ----------------
_SOL_RAM = "Tes RAM: tombol 'Tes Fisik RAM (mdsched)' atau MemTest86; lepas-pasang & bersihkan pin RAM, tes satu keping bergantian."
_SOL_DRV = "Update driver chipset, GPU, Wi-Fi & storage dari situs resmi vendor laptop (bukan driver booster)."
_SOL_SFC = "Jalankan sebagai Admin: 'DISM /Online /Cleanup-Image /RestoreHealth' lalu 'sfc /scannow'."
_SOL_DISK = "Cek SMART disk (Tab 2 / CrystalDiskInfo), backup data penting, jalankan 'chkdsk C: /f' (Admin)."
_SOL_HEAT = "Cek suhu saat Stress CPU; bersihkan kipas & heatsink, ganti thermal paste bila > 2 tahun."
_SOL_OC = "Kembalikan BIOS ke default (matikan overclock / undervolt / XMP-EXPO) lalu update BIOS."

BUGCHECK_KB = {
    0x0A: ("IRQL_NOT_LESS_OR_EQUAL", "Driver bermasalah atau RAM tidak stabil.", [_SOL_DRV, _SOL_RAM]),
    0x19: ("BAD_POOL_HEADER", "Driver merusak memori kernel / RAM.", [_SOL_DRV, _SOL_RAM]),
    0x1A: ("MEMORY_MANAGEMENT", "Sangat sering karena RAM rusak / tidak cocok.", [_SOL_RAM, _SOL_OC]),
    0x1E: ("KMODE_EXCEPTION_NOT_HANDLED", "Driver mode-kernel crash.", [_SOL_DRV, _SOL_SFC]),
    0x3B: ("SYSTEM_SERVICE_EXCEPTION", "Driver (sering GPU/antivirus) atau file sistem korup.", [_SOL_DRV, _SOL_SFC]),
    0x50: ("PAGE_FAULT_IN_NONPAGED_AREA", "RAM, driver, atau antivirus pihak ketiga.", [_SOL_RAM, _SOL_DRV]),
    0x77: ("KERNEL_STACK_INPAGE_ERROR", "Gagal membaca data dari disk (disk/kabel bermasalah).", [_SOL_DISK]),
    0x7A: ("KERNEL_DATA_INPAGE_ERROR", "Disk/SSD bad sector, kabel/slot disk, atau RAM.", [_SOL_DISK, _SOL_RAM]),
    0x7B: ("INACCESSIBLE_BOOT_DEVICE", "Windows tidak bisa membaca disk boot (mode AHCI/RAID berubah atau disk rusak).", ["Cek mode SATA (AHCI/RST) di BIOS jangan diubah-ubah.", _SOL_DISK]),
    0x7E: ("SYSTEM_THREAD_EXCEPTION_NOT_HANDLED", "Driver crash.", [_SOL_DRV]),
    0x7F: ("UNEXPECTED_KERNEL_MODE_TRAP", "Hardware: RAM, CPU, atau overheat.", [_SOL_RAM, _SOL_HEAT]),
    0x9F: ("DRIVER_POWER_STATE_FAILURE", "Driver gagal saat sleep/hibernate/bangun.", [_SOL_DRV, "Matikan Fast Startup: Control Panel > Power Options > Choose what the power buttons do."]),
    0xC2: ("BAD_POOL_CALLER", "Driver bermasalah.", [_SOL_DRV]),
    0xC5: ("DRIVER_CORRUPTED_EXPOOL", "Driver merusak memori.", [_SOL_DRV]),
    0xD1: ("DRIVER_IRQL_NOT_LESS_OR_EQUAL", "Driver (sering Wi-Fi/LAN/USB/antivirus).", [_SOL_DRV]),
    0xEA: ("THREAD_STUCK_IN_DEVICE_DRIVER", "Driver/GPU macet.", ["Clean install driver GPU (DDU).", _SOL_HEAT]),
    0xEF: ("CRITICAL_PROCESS_DIED", "File sistem Windows korup atau disk bermasalah.", [_SOL_SFC, _SOL_DISK]),
    0xF4: ("CRITICAL_OBJECT_TERMINATION", "Disk/SSD gagal merespons.", [_SOL_DISK, "Update firmware SSD dengan tool vendor SSD."]),
    0x101: ("CLOCK_WATCHDOG_TIMEOUT", "CPU tidak merespons (overclock/undervolt, BIOS, atau CPU bermasalah).", [_SOL_OC, _SOL_HEAT]),
    0x116: ("VIDEO_TDR_FAILURE", "Driver/GPU berhenti merespons (driver, overheat GPU, atau GPU rusak).", ["Clean install driver GPU (DDU) dari situs NVIDIA/AMD/Intel/vendor laptop.", _SOL_HEAT]),
    0x117: ("VIDEO_TDR_TIMEOUT_DETECTED", "GPU timeout.", ["Clean install driver GPU (DDU).", _SOL_HEAT]),
    0x119: ("VIDEO_SCHEDULER_INTERNAL_ERROR", "Driver GPU / file sistem.", ["Clean install driver GPU (DDU).", _SOL_SFC]),
    0x124: ("WHEA_UNCORRECTABLE_ERROR", "Error HARDWARE fatal: CPU, RAM, overheat, voltase atau overclock.", [_SOL_HEAT, _SOL_OC, _SOL_RAM, "Jika tetap terjadi saat BIOS default & suhu normal: indikasi CPU/motherboard rusak (unit second: sebaiknya hindari)."]),
    0x133: ("DPC_WATCHDOG_VIOLATION", "Driver storage / firmware SSD.", ["Update firmware SSD & driver chipset/Intel RST.", _SOL_DRV]),
    0x139: ("KERNEL_SECURITY_CHECK_FAILURE", "Driver, RAM, atau file sistem korup.", [_SOL_DRV, _SOL_RAM, _SOL_SFC]),
    0x154: ("UNEXPECTED_STORE_EXCEPTION", "Disk/SSD atau antivirus pihak ketiga.", [_SOL_DISK]),
    0x1CA: ("SYNTHETIC_WATCHDOG_TIMEOUT", "Sistem membeku (driver/firmware).", [_SOL_DRV, _SOL_OC]),
}

# ---------------- DATABASE EVENT LOG (Provider, ID) ----------------
# value: (kategori, tingkat, judul, [solusi])
_EV_STORAGE_RESET = ("driver", SEV_TINDAKAN, "Storage tidak merespons & di-reset (SSD/HDD hang sesaat)", [
    "Update firmware SSD (Samsung Magician / WD Dashboard / Crucial Storage Executive / tool vendor).",
    "Update driver chipset & Intel RST/AMD storage dari situs vendor laptop.",
    "Power Options > Change advanced > PCI Express > Link State Power Management = Off.",
    _SOL_DISK,
])
_EV_DCOM = ("noise", SEV_INFO, "DCOM (10016/10010/10005) — error bawaan Windows", [
    "Aman diabaikan. Muncul di hampir semua PC Windows dan bukan tanda kerusakan.",
])
EVENT_KB = {
    ("microsoft-windows-kernel-power", 41): ("hardware", SEV_TINDAKAN, "Kernel-Power 41: mati / restart tidak normal", [
        "Lihat analisis 'Mati Mendadak' (kode BugCheck) di bawah untuk penyebab spesifik."]),
    ("eventlog", 6008): ("hardware", SEV_PERHATIAN, "Shutdown sebelumnya tidak normal (mati mendadak)", [
        "Lihat analisis 'Mati Mendadak' di bawah. Jika sengaja tekan tombol power lama, abaikan."]),
    ("microsoft-windows-wer-systemerrorreporting", 1001): ("hardware", SEV_TINDAKAN, "Blue Screen (BSOD) tercatat", [
        "Lihat kode BugCheck & solusinya pada analisis BSOD."]),
    ("bugcheck", 1001): ("hardware", SEV_TINDAKAN, "Blue Screen (BSOD) tercatat", ["Lihat kode BugCheck & solusinya pada analisis BSOD."]),
    ("microsoft-windows-whea-logger", 17): ("hardware", SEV_PERHATIAN, "WHEA 17: error PCIe terkoreksi (jalur GPU/NVMe/Wi-Fi)", [
        "Update BIOS & driver chipset dari situs vendor.",
        "Power Options > PCI Express > Link State Power Management = Off.",
        "Jika ribuan kali: pasang ulang SSD NVMe/GPU — bisa slot/komponen bermasalah."]),
    ("microsoft-windows-whea-logger", 18): ("hardware", SEV_KRITIS, "WHEA 18: Machine Check FATAL (CPU/Cache/Bus)", [
        _SOL_HEAT, _SOL_OC, "Jika tetap muncul: indikasi CPU/motherboard rusak (unit second: sebaiknya hindari)."]),
    ("microsoft-windows-whea-logger", 19): ("hardware", SEV_PERHATIAN, "WHEA 19: error CPU terkoreksi", [_SOL_OC, _SOL_HEAT]),
    ("microsoft-windows-whea-logger", 47): ("hardware", SEV_TINDAKAN, "WHEA 47: error RAM terkoreksi", [
        _SOL_RAM, "Matikan XMP/EXPO di BIOS. Ganti keping RAM yang terbukti error."]),
    ("microsoft-windows-whea-logger", None): ("hardware", SEV_TINDAKAN, "WHEA: hardware melaporkan error", [_SOL_HEAT, _SOL_OC, _SOL_RAM]),
    ("disk", 7): ("hardware", SEV_KRITIS, "Disk: BAD BLOCK (sektor rusak)", [
        "BACKUP data penting SEKARANG.", _SOL_DISK, "Rencanakan ganti SSD/HDD."]),
    ("disk", 11): ("hardware", SEV_TINDAKAN, "Disk: error controller / koneksi disk", [
        "Cek kabel/port SATA atau slot M.2; untuk disk eksternal ganti kabel/port USB.",
        "Update driver storage/chipset & firmware SSD."]),
    ("disk", 51): ("hardware", SEV_PERHATIAN, "Disk: error saat paging", [_SOL_DISK, "Update firmware SSD."]),
    ("disk", 153): ("hardware", SEV_PERHATIAN, "Disk: operasi I/O diulang (retry)", [_SOL_DISK, "Update firmware SSD & driver storage."]),
    ("disk", 154): ("hardware", SEV_KRITIS, "Disk: I/O gagal karena hardware error", ["BACKUP data SEKARANG.", _SOL_DISK]),
    ("disk", 157): ("noise", SEV_INFO, "Disk dicabut tanpa 'Safely Remove' (flashdisk/HDD eksternal)", ["Aman jika memang mencabut USB."]),
    ("ntfs", 55): ("windows", SEV_TINDAKAN, "NTFS: struktur file system rusak", ["Jalankan 'chkdsk C: /f' sebagai Admin lalu restart.", _SOL_DISK]),
    ("microsoft-windows-ntfs", 55): ("windows", SEV_TINDAKAN, "NTFS: struktur file system rusak", ["Jalankan 'chkdsk C: /f' sebagai Admin lalu restart.", _SOL_DISK]),
    ("ntfs", 98): ("windows", SEV_PERHATIAN, "NTFS: volume perlu diperiksa", ["Jalankan 'chkdsk /f' pada drive terkait (Admin)."]),
    ("microsoft-windows-ntfs", 98): ("windows", SEV_PERHATIAN, "NTFS: volume perlu diperiksa", ["Jalankan 'chkdsk /f' pada drive terkait (Admin)."]),
    ("volmgr", 161): ("windows", SEV_INFO, "Gagal membuat file dump saat crash", ["Set Paging File ke 'System managed size' agar BSOD bisa dianalisis."]),
    ("volmgr", 46): ("windows", SEV_INFO, "Crash dump tidak aktif", ["Set Paging File ke 'System managed size'."]),
    ("microsoft-windows-kernel-processor-power", 37): ("hardware", SEV_PERHATIAN, "CPU di-throttle (diperlambat) oleh firmware", [
        "Sering karena PANAS atau adaptor charger kurang watt / bukan original.",
        _SOL_HEAT, "Sesekali saat mode hemat baterai itu normal."]),
    ("microsoft-windows-resource-exhaustion-detector", 2004): ("hardware", SEV_TINDAKAN, "RAM / virtual memory hampir habis", [
        "Tutup aplikasi berat; cek Task Manager > Memory.",
        "Set Paging File 'System managed size'.", "Tambah/upgrade RAM (lihat Analisis Potensi Upgrade di Tab 1)."]),
    ("display", 4101): ("driver", SEV_TINDAKAN, "Driver GPU berhenti merespons lalu dipulihkan (layar kedip/hitam)", [
        "Clean install driver GPU (DDU) dari situs resmi.", _SOL_HEAT,
        "Jika sering + muncul artefak/garis: indikasi GPU/VRAM bermasalah."]),
    ("nvlddmkm", None): ("driver", SEV_TINDAKAN, "Error driver NVIDIA", ["Clean install driver NVIDIA (DDU).", _SOL_HEAT, "Kembalikan clock GPU ke default."]),
    ("amdkmdag", None): ("driver", SEV_TINDAKAN, "Error driver AMD Radeon", ["Clean install driver AMD (DDU).", _SOL_HEAT]),
    ("amdwddmg", None): ("driver", SEV_TINDAKAN, "Error driver AMD Radeon", ["Clean install driver AMD (DDU).", _SOL_HEAT]),
    ("microsoft-windows-kernel-pnp", 219): ("noise", SEV_INFO, "Driver gagal dimuat saat boot (umumnya WUDFRd/perangkat virtual)", [
        "Biasanya aman. Jika ada perangkat tidak berfungsi, cek bagian Driver/Device Manager."]),
    ("microsoft-windows-kernel-pnp", 411): ("driver", SEV_PERHATIAN, "Masalah saat memulai perangkat", [_SOL_DRV]),
    ("service control manager", None): ("windows", SEV_INFO, "Service Windows/aplikasi gagal start atau crash", [
        "Umumnya masalah software, bukan hardware. Jika service yang sama terus muncul, update/reinstall aplikasinya."]),
    ("microsoft-windows-distributedcom", None): _EV_DCOM,
    ("distributedcom", None): _EV_DCOM,
    ("microsoft-windows-dns-client", 1014): ("noise", SEV_INFO, "DNS timeout", ["Aman jika internet berjalan normal."]),
    ("microsoft-windows-time-service", None): ("noise", SEV_INFO, "Sinkronisasi jam gagal", ["Aman; biasanya terjadi saat offline."]),
    ("microsoft-windows-windowsupdateclient", 20): ("windows", SEV_PERHATIAN, "Instalasi Windows Update gagal", [
        "Restart lalu jalankan Windows Update lagi.",
        "Settings > System > Troubleshoot > Windows Update.", _SOL_SFC,
        "Error 0x80073D02 = aplikasi Store sedang dipakai (aman, akan terpasang nanti)."]),
    ("microsoft-windows-bits-client", 16398): ("windows", SEV_PERHATIAN, "BITS: batas job download penuh (ada updater yang menumpuk job)", [
        "Buka Command Prompt lalu ketik: bitsadmin /reset   (bersihkan job user ini).",
        "Sebagai Admin untuk semua user: bitsadmin /reset /allusers",
        "Update/reinstall aplikasi updater penyebab (sering: Visual Studio Installer, Office, Edge)."]),
    ("microsoft-windows-bits-client", None): ("noise", SEV_INFO, "BITS (layanan download latar)", ["Umumnya aman."]),
    ("microsoft-windows-bitlocker-driver", None): ("windows", SEV_PERHATIAN, "BitLocker: error membaca kunci saat restart", [
        "Pastikan Recovery Key BitLocker tersimpan (aka.ms/myrecoverykey / akun Microsoft).",
        "Unit second: minta penjual mematikan BitLocker / pastikan Anda memegang recovery key, kalau tidak data bisa terkunci."]),
    ("microsoft-windows-windows firewall with advanced security", None): ("noise", SEV_INFO, "Firewall: gagal baca konfigurasi saat boot", ["Umumnya aman."]),
    ("microsoft-windows-wlan-autoconfig", None): ("driver", SEV_INFO, "Wi-Fi putus / koneksi terbatas", [
        "Update driver Wi-Fi; Device Manager > adapter Wi-Fi > Power Management > hilangkan centang hemat daya.",
        "Jika hanya di satu router: masalah ada di router/sinyal."]),
    ("tcpip", 4231): ("windows", SEV_PERHATIAN, "Port jaringan habis (ada aplikasi bocor koneksi)", ["Restart; cek aplikasi dengan 'netstat -ano' yang membuka ribuan koneksi."]),
    ("tcpip", 4266): ("windows", SEV_PERHATIAN, "Port jaringan habis (ada aplikasi bocor koneksi)", ["Restart; cek aplikasi dengan 'netstat -ano' yang membuka ribuan koneksi."]),
    ("tcpip", None): ("noise", SEV_INFO, "Log jaringan TCP/IP", ["Umumnya aman."]),
    ("microsoft-windows-hyper-v-hypervisor", None): ("noise", SEV_INFO, "Info Hyper-V", ["Aman diabaikan."]),
    ("microsoft-windows-deviceassociationservice", None): ("noise", SEV_INFO, "Pairing perangkat gagal", ["Aman diabaikan."]),
    ("microsoft-windows-tpm-wmi", None): ("windows", SEV_PERHATIAN, "TPM/Secure Boot: sertifikat atau kunci perlu diperbarui", [
        "Jalankan Windows Update sampai tuntas & update BIOS/UEFI dari situs vendor.",
        "Sertifikat Secure Boot Microsoft 2011 sudah kedaluwarsa sejak 2026; BIOS lama perlu update."]),
    ("acpi", None): ("driver", SEV_PERHATIAN, "Error ACPI / BIOS", ["Update BIOS & driver chipset dari situs vendor."]),
}
# Prefix provider (driver Wi-Fi / storage pihak ketiga)
EVENT_PREFIX_KB = [
    (("stornvme", "storahci", "iastor"), _EV_STORAGE_RESET),
    (("netwtw", "netwbw", "rtwlan", "athw", "mtkwl", "qcwlan", "bcmwl"), ("noise", SEV_INFO, "Log driver Wi-Fi (umumnya informasi)", [
        "Aman jika Wi-Fi lancar. Jika sering putus: update driver Wi-Fi dari situs vendor."])),
]


def lookup_event(provider: str, eid, level) -> tuple:
    p = (provider or "").lower()
    for key in ((p, eid), (p, None)):
        if key in EVENT_KB:
            return EVENT_KB[key]
    for prefixes, info in EVENT_PREFIX_KB:
        if p.startswith(prefixes):
            return info
    sev = SEV_PERHATIAN if level in (1, 2) else SEV_INFO
    return ("lainnya", sev, "Belum ada di database Bhikompair", [
        f"Cari online: \"{provider} Event ID {eid}\" untuk penjelasan detail."])


def parse_bugcheck(text) -> int | None:
    m = re.search(r"0x[0-9a-fA-F]{1,8}", str(text or ""))
    return int(m.group(0), 16) if m else None


def bugcheck_info(code: int) -> tuple:
    name, cause, sols = BUGCHECK_KB.get(code, (f"0x{code:08X}", "Kode belum ada di database.", [
        f"Cari online: \"bugcheck 0x{code:08X}\" atau analisis file minidump (C:\\Windows\\Minidump) dengan WinDbg/BlueScreenView."]))
    return name, cause, sols


# Event Log 14 hari: dikelompokkan per (Provider, ID) + contoh pesan, kode BugCheck, aplikasi crash,
# dan tanda log pernah dihapus. Group-Object dipakai agar .Message (lambat) hanya dibaca 1x per grup.
PS_EVENT_SCRIPT = r"""
$since = (Get-Date).AddDays(-14)
$sys = @(Get-WinEvent -FilterHashtable @{LogName='System'; Level=1,2,3; StartTime=$since} -MaxEvents 5000 -ErrorAction SilentlyContinue)
$groups = @($sys | Group-Object ProviderName, Id | Sort-Object Count -Descending | Select-Object -First 80 | ForEach-Object {
    $f = $_.Group[0]
    $msg = "$(("$($f.Message)" -split "`r?`n" | Where-Object { $_.Trim() } | Select-Object -First 1))".Trim()
    [PSCustomObject]@{
        Provider = $f.ProviderName; Id = $f.Id; Level = $f.Level; Count = $_.Count
        Last = $f.TimeCreated.ToString('yyyy-MM-dd HH:mm')
        Msg = $msg.Substring(0, [math]::Min(150, $msg.Length))
    }
})
$kp = @($sys | Where-Object { $_.ProviderName -eq 'Microsoft-Windows-Kernel-Power' -and $_.Id -eq 41 })
$bs = @($sys | Where-Object { ($_.ProviderName -eq 'Microsoft-Windows-WER-SystemErrorReporting' -or $_.ProviderName -eq 'BugCheck') -and $_.Id -eq 1001 })
$app = @(Get-WinEvent -FilterHashtable @{LogName='Application'; ProviderName='Application Error','Application Hang'; StartTime=$since} -MaxEvents 2000 -ErrorAction SilentlyContinue)
$oldest = Get-WinEvent -LogName System -MaxEvents 1 -Oldest -ErrorAction SilentlyContinue
[PSCustomObject]@{
    Total = $sys.Count
    Critical = @($sys | Where-Object { $_.Level -eq 1 }).Count
    Errors = @($sys | Where-Object { $_.Level -eq 2 }).Count
    Warnings = @($sys | Where-Object { $_.Level -eq 3 }).Count
    Groups = $groups
    KernelPower41 = $kp.Count
    KP41_Codes = @($kp | ForEach-Object { try { [int64]$_.Properties[0].Value } catch { 0 } })
    BSOD_BugCheck = $bs.Count
    BugChecks = @($bs | Select-Object -First 10 | ForEach-Object { "$($_.TimeCreated.ToString('yyyy-MM-dd HH:mm'))|$($_.Properties[0].Value)" })
    WHEA_HardwareError = @($sys | Where-Object { $_.ProviderName -eq 'Microsoft-Windows-WHEA-Logger' -and $_.Level -le 2 }).Count
    WHEA_Corrected = @($sys | Where-Object { $_.ProviderName -eq 'Microsoft-Windows-WHEA-Logger' -and $_.Level -eq 3 }).Count
    Disk_Error = @($sys | Where-Object { $_.ProviderName -eq 'disk' -and $_.Level -le 2 -and $_.Id -ne 157 }).Count
    App_Crash = @($app | Where-Object { $_.Id -eq 1000 }).Count
    App_Hang = @($app | Where-Object { $_.Id -eq 1002 }).Count
    AppTop = @($app | Group-Object { "$($_.Id)|$($_.Properties[0].Value)|$(if ($_.Id -eq 1000) { $_.Properties[3].Value })" } |
        Sort-Object Count -Descending | Select-Object -First 6 | ForEach-Object { [PSCustomObject]@{ Key = $_.Name; Count = $_.Count } })
    Oldest = if ($oldest) { $oldest.TimeCreated.ToString('yyyy-MM-dd HH:mm') } else { $null }
    OldestDays = if ($oldest) { [math]::Round(((Get-Date) - $oldest.TimeCreated).TotalDays, 1) } else { $null }
    Cleared = @(Get-WinEvent -FilterHashtable @{LogName='System'; Id=104; StartTime=$since} -ErrorAction SilentlyContinue).Count
}
"""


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
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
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
    if not out:
        return None, out
    # Satu error non-fatal di PowerShell (mis. 1 properti WMI kosong) membuat exit code != 0
    # walau JSON tetap lengkap -> tetap coba parse output sebelum dianggap gagal.
    start = min([i for i in (out.find("{"), out.find("[")) if i >= 0], default=-1)
    candidates = [out] + ([out[start:]] if start > 0 else [])
    for cand in candidates:
        try:
            return json.loads(cand), ""
        except json.JSONDecodeError:
            continue
    return None, (out if not ok else "Gagal parse JSON dari PowerShell.")


def ensure_list(data):
    if data is None:
        return []
    return data if isinstance(data, list) else [data]


def to_float(val, default=None):
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def get_firmware_type() -> str:
    """UEFI / Legacy tanpa butuh hak Admin (kernel32!GetFirmwareType)."""
    if not IS_WINDOWS:
        return "Unknown"
    try:
        ft = ctypes.c_uint(0)
        if ctypes.windll.kernel32.GetFirmwareType(ctypes.byref(ft)):
            return {1: "Legacy BIOS", 2: "UEFI"}.get(ft.value, "Unknown")
    except Exception:
        pass
    return "Unknown"


def _cpu_burn(seconds: float) -> int:
    """Dijalankan di proses terpisah agar benar-benar memakai semua core (tidak terkunci GIL)."""
    stop_at = time.time() + seconds
    cnt, x = 0, 1.0001
    while time.time() < stop_at:
        for _ in range(5000):
            x = (x * 1.000001) % 999999.1
        cnt += 5000
    return cnt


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
        self.win.focus_force()  # tanpa ini tombol Spasi/ESC tidak terbaca sampai layar diklik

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
        # takefocus=False: kalau tombol Reset bisa fokus, Tab lalu Spasi akan me-reset hasil tes
        ttk.Button(header, text="Reset", command=self.reset, takefocus=False).pack(side="right")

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
        return "break"  # cegah Tab/Alt/F10 memindahkan fokus atau membuka menu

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
            "diagnosis": [],
        }
        self._busy_lock = threading.Lock()
        self._task_running = False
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
        self.tab_diag = ttk.Frame(self.notebook)

        self.notebook.add(self.tab_second, text="1. Cek Hardware, RAM & Tes Fisik")
        self.notebook.add(self.tab_audit, text="2. Audit Overheat, Disk, Driver & Windows")
        self.notebook.add(self.tab_os, text="3. Arsitektur & Rekomendasi Windows")
        self.notebook.add(self.tab_checklist, text="4. Checklist Transaksi Second")
        self.notebook.add(self.tab_diag, text="5. 🩺 Diagnosis & Solusi")

        self._build_tab_second()
        self._build_tab_audit()
        self._build_tab_os()
        self._build_tab_checklist()
        self._build_tab_diag()

    def _build_tab_diag(self):
        ctrl = ttk.Frame(self.tab_diag, padding=8)
        ctrl.pack(fill="x")
        ttk.Label(
            ctrl, text="Daftar masalah yang ditemukan, kemungkinan penyebab & langkah solusi (urut dari paling parah).",
            font=("Segoe UI", 10, "bold"),
        ).pack(side="left", padx=4)
        ttk.Button(ctrl, text="📊 Buka Battery Report Lengkap", command=self.open_battery_report).pack(side="right", padx=3)
        self.txt_diag = scrolledtext.ScrolledText(self.tab_diag, font=("Consolas", 10), bg="#FFFFFF", fg="#0F172A", padx=10, pady=8)
        self.txt_diag.pack(expand=True, fill="both", padx=10, pady=(0, 10))
        for tag, color in [("s0", "#B91C1C"), ("s1", "#C2410C"), ("s2", "#A16207"), ("s3", "#0369A1"), ("s4", "#15803D")]:
            self.txt_diag.tag_configure(tag, foreground=color, font=("Consolas", 10, "bold"))
        self.txt_diag.insert("end", "Jalankan pemeriksaan (tombol ▶ di atas) untuk melihat diagnosis & solusi tiap masalah.\n")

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
            if busy:
                self.progress.start(12)
            elif not self._task_running:  # jangan hentikan animasi di tengah 'Jalankan Semua'
                self.progress.stop()
        self.root.after(0, _do)

    def _run_task(self, fn, *args):
        """Jalankan scan di thread terpisah; tolak jika scan lain masih berjalan (hindari data tabrakan)."""
        if not self._busy_lock.acquire(blocking=False):
            messagebox.showinfo("Masih Berjalan", "Pemeriksaan lain masih berjalan. Tunggu sampai selesai.")
            return

        def _wrap():
            self._task_running = True
            try:
                fn(*args)
            except Exception as e:
                self._set_status(f"Terjadi error: {e}")
            finally:
                self._task_running = False
                self._busy_lock.release()
                self.root.after(0, self.progress.stop)
        threading.Thread(target=_wrap, daemon=True).start()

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
            "DISM /Online /Cleanup-Image /RestoreHealth  (perbaiki sumber file Windows, butuh internet)\n"
            "sfc /scannow  (perbaiki file sistem)\n\n"
            "Pastikan Bhikompair_Checker dibuka sebagai Administrator agar perintah berjalan penuh. Lanjutkan?",
        ):
            subprocess.Popen(
                'cmd /k "echo [1/2] DISM RestoreHealth... && DISM /Online /Cleanup-Image /RestoreHealth'
                ' & echo. & echo [2/2] SFC /SCANNOW... & sfc /scannow"',
                creationflags=subprocess.CREATE_NEW_CONSOLE,
            )

    def open_battery_report(self):
        if not IS_WINDOWS:
            return
        def _worker():
            path = os.path.join(tempfile.gettempdir(), "Bhikompair_battery_report.html")
            ok, out = run_ps(f'powercfg /batteryreport /output "{path}"', timeout=30)
            if os.path.exists(path):
                webbrowser.open(path)
            else:
                self.root.after(0, lambda: messagebox.showwarning("Battery Report", f"Gagal membuat battery report.\n{out}"))
        threading.Thread(target=_worker, daemon=True).start()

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
            self._set_status("Stress Test CPU berjalan (30 detik, semua core)...", busy=True)
            cores = os.cpu_count() or 4
            t_before = self._read_cpu_temp()
            try:
                # Proses terpisah per core -> beban 100% sungguhan (thread Python terkunci GIL ≈ 1 core saja)
                with multiprocessing.Pool(processes=cores) as pool:
                    results = pool.map(_cpu_burn, [30] * cores)
            except Exception as e:
                self._set_status("Stress Test CPU gagal.", busy=False)
                self.root.after(0, lambda: messagebox.showerror("Stress Test", f"Gagal menjalankan stress test: {e}"))
                return
            t_after = self._read_cpu_temp()
            self._set_status("Stress Test CPU selesai.", busy=False)
            msg = [f"Stress test {cores} proses (semua core) selesai tanpa crash.", f"Total iterasi: {sum(results):,}"]
            if t_before is not None or t_after is not None:
                msg.append(f"Suhu Thermal Zone: sebelum {t_before if t_before is not None else '-'}°C -> sesudah {t_after if t_after is not None else '-'}°C")
                if t_after is not None and t_after >= 90:
                    msg.append("🔥 OVERHEAT saat beban penuh! Bersihkan kipas/heatsink & ganti thermal paste.")
            else:
                msg.append("Sensor suhu dikunci vendor: rasakan hembusan angin kipas (harus kencang & panas, bukan diam).")
            msg.append("Jika laptop mati/restart saat tes: indikasi overheat, adaptor/baterai lemah, atau VRM bermasalah.")
            self.root.after(0, lambda: messagebox.showinfo("Stress Test Selesai", "\n".join(msg)))
        threading.Thread(target=_worker, daemon=True).start()

    def _read_cpu_temp(self):
        ps_therm = """
        $tz = Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature -ErrorAction SilentlyContinue
        if (-not $tz) { $tz = Get-CimInstance Win32_PerfFormattedData_Counters_ThermalZoneInformation -ErrorAction SilentlyContinue }
        @($tz | ForEach-Object {
            $raw = if ($_.CurrentTemperature) { $_.CurrentTemperature } elseif ($_.HighPrecisionTemperature) { $_.HighPrecisionTemperature / 10 } elseif ($_.Temperature) { $_.Temperature } else { $null }
            if ($raw -and $raw -gt 2000) { [math]::Round(($raw / 10) - 273.15, 1) }
            elseif ($raw -and $raw -gt 200) { [math]::Round($raw - 273.15, 1) }
            elseif ($raw) { $raw }
        })
        """
        t_raw, _ = run_ps_json(ps_therm, timeout=15)
        temps = [float(x) for x in ensure_list(t_raw) if isinstance(x, (int, float)) and 15 <= float(x) <= 125]
        return max(temps) if temps else None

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
        c_full_warn = bool(c_vol and (to_float(c_vol.get("UsedPct"), 0) >= 90 or to_float(c_vol.get("FreeGB"), 999) < 15))

        if not disks:
            disk_pts = 15
            reasons.append("Storage: Info SMART terbatas (+15/25)")
        else:
            unhealthy = any(d.get("HealthStatus") not in ("Healthy", "Unknown", "") for d in disks)
            has_ssd = any(d.get("MediaType") in ("SSD", "SCM") or d.get("BusType") == "NVMe" for d in disks)
            has_hdd = any(d.get("MediaType") == "HDD" for d in disks)
            max_wear = max((to_float(d.get("WearPct"), 0) for d in disks), default=0)
            if unhealthy:
                disk_pts = 0
                reasons.append("BAHAYA: Ada disk tidak sehat / SMART Warning (0/25)")
            elif has_hdd and not has_ssd:
                disk_pts = 18
                reasons.append("Masih HDD, disarankan upgrade SSD (+18/25)")
            elif max_wear >= 70:
                disk_pts = 12
                reasons.append(f"SSD mulai aus ({max_wear:.0f}%) (+12/25)")
            else:
                disk_pts = 25

        if c_full_warn:
            disk_pts = max(0, disk_pts - 5)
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

        if not evt:
            stab_pts = 15
            reasons.append("Event log tidak terbaca (+15/25)")
        elif whea > 0 or d_err > 0:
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

        if is_overheat:
            stab_pts = max(0, stab_pts - 10)
            reasons.append(f"OVERHEAT terdeteksi (CPU: {cpu_temp if cpu_temp is not None else '-'}°C, SSD: {ssd_temp if ssd_temp is not None else '-'}°C) (-10)")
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
        # Code 22 (dinonaktifkan) & 45 (tidak tersambung) bukan kerusakan -> tidak mengurangi skor
        err_cnt = sum(1 for d in devs if d.get("ConfigManagerErrorCode") not in PNP_NON_FAULT_CODES)
        has_code43 = any(d.get("ConfigManagerErrorCode") == 43 for d in devs)
        if not drv:
            drv_pts = 10
            reasons.append("Driver tidak terbaca (+10/15)")
        elif has_code43:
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
        usable_gb = to_float(specs.get("TotalRAM_GB"), 0)
        free_ram = to_float(specs.get("FreeRAM_GB"), 0)
        # Pakai kapasitas TERPASANG (jumlah keping). TotalPhysicalMemory selalu < terpasang karena
        # sebagian dipakai iGPU/BIOS, sehingga laptop 8 GB terbaca ~7.7 GB dan dulu dianggap "pas-pasan".
        ram_gb = to_float(specs.get("InstalledRAM_GB"), 0) or usable_gb
        ram_used_pct = round(((usable_gb - free_ram) / usable_gb) * 100, 1) if usable_gb > 0 else 0
        if ram_gb <= 0:
            ram_pts = 0
            max_possible -= 15
            reasons.append("RAM tidak terbaca (kategori RAM tidak dinilai)")
        elif ram_gb >= 7.5:
            ram_pts = 15
        elif ram_gb >= 3.5:
            ram_pts = 10
            reasons.append(f"RAM {ram_gb:g} GB pas-pasan, disarankan 8+ GB (+10/15)")
        else:
            ram_pts = 4
            reasons.append(f"RAM sangat kecil ({ram_gb:g} GB) (+4/15)")

        if ram_gb > 0 and ram_used_pct >= 88 and ram_pts > 3:
            ram_pts -= 3
            reasons.append(f"RAM tidak kuat/hampir penuh ({ram_used_pct}% terpakai saat ini) (-3)")
        score += ram_pts

        if max_possible != 100 and max_possible > 0:
            score = round((score / max_possible) * 100)
        score = max(0, min(100, score))

        if score >= 85:
            verdict, bg, pct_fg = "🟢 SEHAT (Layak Bungkus!)", "#14532D", "#4ADE80"
        elif score >= 65:
            verdict, bg, pct_fg = "🟡 KURANG SEHAT (Masih Oke, Bahan Nego Harga)", "#78350F", "#FACC15"
        elif score >= 40:
            verdict, bg, pct_fg = "🟠 KURANG BANGET (Banyak PR / Butuh Biaya Perbaikan)", "#7C2D12", "#FB923C"
        else:
            verdict, bg, pct_fg = "🔴 INI BAHAYA EUY! (Risiko Tinggi / Sebaiknya Hindari)", "#7F1D1D", "#F87171"

        detail_txt = " | ".join(reasons) if reasons else "Semua komponen utama (Storage, Disk, Suhu, Stabilitas, Driver, Windows, RAM) dalam kondisi prima!"
        if reasons:
            detail_txt += "  ➜ Penjelasan & solusi lengkap: Tab 5 'Diagnosis & Solusi'."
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
        bat_part = str((self.audit_data.get("battery") or {}).get("part_name") or "").strip()

        win = tk.Toplevel(self.root)
        win.title("Bhikompair_Checker — Lookup Online")
        win.geometry("540x370")
        win.configure(bg="#F8FAFC")
        tk.Label(win, text="🌐 Pencarian Informasi & Driver Resmi Online", font=("Segoe UI", 12, "bold"), bg="#F8FAFC").pack(anchor="w", padx=16, pady=(14, 6))
        tk.Label(win, text=f"Perangkat: {manu or '-'} {model or '-'}\nCPU: {cpu or '-'}", bg="#F8FAFC", fg="#475569", justify="left").pack(anchor="w", padx=16, pady=(0, 12))

        for label, url in [
            ("🔎 Cari Halaman Driver Resmi Vendor Unit Ini", f"https://www.google.com/search?q={urllib.parse.quote(f'{manu} {model} official drivers support')}"),
            ("🧠 Cek Maksimal Upgrade RAM & Slot Unit Ini Online", f"https://www.google.com/search?q={urllib.parse.quote(f'{manu} {model} max ram upgrade spec')}"),
            ("⚙ Cek Spesifikasi Lengkap Prosesor (Intel/AMD)", f"https://www.google.com/search?q={urllib.parse.quote(f'{cpu} specifications')}"),
            ("🔋 Cari Baterai Pengganti (sesuai Part Number)", f"https://www.google.com/search?q={urllib.parse.quote(f'baterai {manu} {model} {bat_part} original'.strip())}"),
            ("🪟 Daftar CPU Resmi Didukung Windows 11 (Microsoft)", "https://learn.microsoft.com/en-us/windows-hardware/design/minimum/supported/windows-11-supported-intel-processors"),
        ]:
            ttk.Button(win, text=label, command=lambda u=url: webbrowser.open(u)).pack(fill="x", padx=16, pady=4)

    # ---------------- SCAN 1: HARDWARE, RAM, BATERAI & WIFI ----------------
    def scan_specs_and_battery(self):
        self._run_task(self._scan_one, self._do_scan_specs_and_battery)

    def _scan_one(self, fn):
        fn()
        self._build_diagnosis()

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
            InstalledRAM_GB = [math]::Round((($ram | Measure-Object -Property Capacity -Sum).Sum) / 1GB, 2)
            FreeRAM_GB = [math]::Round($os.FreePhysicalMemory / 1MB, 2)
            TotalSlots = if ($ramArr) { $ramArr.MemoryDevices } else { 0 }
            MaxCapGB = if ($ramArr -and $ramArr.MaxCapacity) { [math]::Round($ramArr.MaxCapacity / 1MB, 0) } else { 0 }
            SerialNumber = $bios.SerialNumber; BIOSVersion = $bios.SMBIOSBIOSVersion
            CPU_Name = $cpu.Name; CPU_Cores = $cpu.NumberOfCores; CPU_Threads = $cpu.NumberOfLogicalProcessors; CPU_MaxClockMHz = $cpu.MaxClockSpeed
            RAM_Sticks = @($ram | ForEach-Object {
                [PSCustomObject]@{
                    Slot = $_.DeviceLocator; CapacityGB = [math]::Round($_.Capacity / 1GB, 2)
                    SpeedMHz = $_.ConfiguredClockSpeed; MemType = $_.SMBIOSMemoryType; LegacyType = $_.MemoryType
                    Manufacturer = "$($_.Manufacturer)".Trim(); PartNumber = "$($_.PartNumber)".Trim()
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
            is_desktop = any(c in DESKTOP_CHASSIS for c in chassis)
            data["IsDesktop"] = is_desktop
            self.audit_data["specs"] = data

            sticks = ensure_list(data.get("RAM_Sticks"))
            used_slots = len(sticks)
            total_slots = max(int(data.get("TotalSlots") or 0), used_slots)
            usable_ram = to_float(data.get("TotalRAM_GB"), 0)
            total_ram = to_float(data.get("InstalledRAM_GB"), 0) or usable_ram  # kapasitas terpasang
            free_ram = to_float(data.get("FreeRAM_GB"), 0)
            max_cap = data.get("MaxCapGB") or 0
            ram_used_pct = round(((usable_ram - free_ram) / usable_ram) * 100, 1) if usable_ram > 0 else 0

            def _fill_ram():
                for row in self.tree_ram.get_children():
                    self.tree_ram.delete(row)
                for s in sticks:
                    mtype = SMBIOS_MEM_TYPE.get(s.get("MemType")) or LEGACY_MEM_TYPE.get(s.get("LegacyType")) or "Tidak terbaca"
                    self.tree_ram.insert("", "end", values=(s.get("Slot"), f"{s.get('CapacityGB')} GB", mtype, f"{s.get('SpeedMHz')} MHz", s.get("Manufacturer"), s.get("PartNumber")))
                for i in range(max(0, total_slots - used_slots)):
                    self.tree_ram.insert("", "end", values=(f"Slot Kosong #{i+1}", "0 GB (Tersedia)", "-", "-", "-", "-"))
            self.root.after(0, _fill_ram)

            self._set_card("hw", f"{data.get('Manufacturer')} {data.get('Model')}\n{data.get('CPU_Cores')}C/{data.get('CPU_Threads')}T", "#0284C7")
            ram_warn = " (BERAT!)" if ram_used_pct >= 88 else ""
            ram_color = "#DC2626" if (total_ram < 3.5 or ram_used_pct >= 90) else ("#D97706" if (total_ram < 7.5 or ram_used_pct >= 80) else "#16A34A")
            self._set_card("ram", f"{total_ram:g} GB (Terpakai {ram_used_pct}%){ram_warn}\nSlot: {used_slots}/{total_slots}", ram_color)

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
                f"  Terpasang      : {total_ram:g} GB (dapat dipakai Windows {usable_ram} GB, sisanya untuk iGPU/sistem)",
                f"  Bebas Saat Ini : {free_ram} GB (Terpakai {ram_used_pct}%)",
                f"  Slot Terpakai  : {used_slots} dari {total_slots} slot (Maks. Board: {max_cap or 'tidak terbaca'} GB)",
            ]
            if ram_used_pct >= 85 or total_ram < 7.5:
                lines.append("  ⚠ PERINGATAN RAM: Kapasitas/beban RAM tergolong berat untuk multitasking modern!")
            lines.append("\n[KARTU GRAFIS (GPU) & LAYAR]")
            for g in ensure_list(data.get("GPUs")):
                lines.append(f"  - {g.get('Name')} | Driver: {g.get('DriverVersion')} | Layar: {g.get('Resolution')}")
            lines.append("\n[ANALISIS POTENSI UPGRADE]")
            if total_slots > used_slots:
                lines.append(f"  - RAM : BISA UPGRADE (Tersedia {total_slots - used_slots} slot kosong, maks. board {max_cap} GB)")
            elif max_cap and total_ram < to_float(max_cap, 0):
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
            has_h = isinstance(hpct, (int, float))
            bcolor = "#16A34A" if has_h and hpct >= 80 else ("#D97706" if has_h and hpct >= 60 else ("#DC2626" if has_h else "#64748B"))
            card_h = f"{hpct}%" if has_h else "Kesehatan N/A"
            self._set_card("bat", f"{card_h} (isi {bat.get('status')})\n{bat.get('verdict')}", bcolor)
            lines += [
                f"  Part / Nama    : {bat.get('part_name') or '-'} ({bat.get('vendor') or 'vendor tidak terbaca'})",
                f"  Isi Saat Ini   : {bat.get('status')} | {bat.get('charge_state')}",
                f"  Design Cap     : {bat.get('design_mwh') or '-'} mWh",
                f"  Full Charge    : {bat.get('full_mwh') or '-'} mWh",
                f"  Battery Health : {card_h} -> {bat.get('verdict')}",
            ]
            if bat.get("cycle_count"):
                lines.append(f"  Cycle Count    : {bat.get('cycle_count')}")
            lines.append("  ➜ Penjelasan & solusi baterai: lihat Tab 5 'Diagnosis & Solusi'.")
        else:
            is_desk = bool((self.audit_data.get("specs") or {}).get("IsDesktop"))
            self._set_card("bat", "PC Desktop (AC)" if is_desk else "Tidak terdeteksi", "#0284C7" if is_desk else "#64748B")
            lines.append("  PC Desktop (menggunakan listrik AC langsung, tanpa baterai)." if is_desk else f"  {bat.get('message')}")

        lines += self._read_wifi_and_network()
        self._write_text(self.txt_specs, "\n".join(lines))
        self._set_status("Scan hardware, RAM, baterai & Wi-Fi selesai.", busy=False)

    def _read_battery_health(self) -> dict:
        # Catatan: kelas root/wmi Battery* butuh Admin; tanpa Admin fallback ke powercfg /batteryreport
        ps_bat = """
        $all = @(Get-CimInstance Win32_Battery -ErrorAction SilentlyContinue)
        if ($all.Count -eq 0) { [PSCustomObject]@{ Present = $false }; return }
        $bat = $all[0]
        $static = @(Get-CimInstance -Namespace root/wmi -ClassName BatteryStaticData -ErrorAction SilentlyContinue)
        $full = @(Get-CimInstance -Namespace root/wmi -ClassName BatteryFullChargedCapacity -ErrorAction SilentlyContinue)
        $cycle = Get-CimInstance -Namespace root/wmi -ClassName BatteryCycleCount -ErrorAction SilentlyContinue | Select-Object -First 1
        [PSCustomObject]@{
            Present = $true; Count = $all.Count; ChargePct = $bat.EstimatedChargeRemaining
            BatteryStatus = $bat.BatteryStatus; Name = "$($bat.Name)".Trim()
            Vendor = if ($static.Count -gt 0) { "$($static[0].ManufactureName)".Trim() } else { '' }
            DesignCap = [int64](($static | Measure-Object -Property DesignedCapacity -Sum).Sum)
            FullCap = [int64](($full | Measure-Object -Property FullChargedCapacity -Sum).Sum)
            CycleCount = if ($cycle) { $cycle.CycleCount } else { $null }
        }
        """
        b, _ = run_ps_json(ps_bat, timeout=20)
        if not b or not b.get("Present"):
            return {"present": False, "message": "Baterai tidak terdeteksi."}
        design, full = int(b.get("DesignCap") or 0), int(b.get("FullCap") or 0)
        cycle = b.get("CycleCount") or None  # 0 = sensor tidak didukung, bukan "0 siklus"
        part_name, vendor = b.get("Name") or "", b.get("Vendor") or ""

        if design <= 0 or full <= 0 or cycle is None:
            try:
                tmp_xml = os.path.join(tempfile.gettempdir(), "bhikompair_bat.xml")
                run_ps(f'powercfg /batteryreport /xml /output "{tmp_xml}"', timeout=20)
                if os.path.exists(tmp_xml):
                    x_design = x_full = 0
                    x_cycle = None
                    for elem in ET.parse(tmp_xml).getroot().iter():
                        tag = elem.tag.split("}")[-1]
                        txt = (elem.text or "").strip()
                        # Jumlahkan bila laptop punya 2 baterai (mis. ThinkPad internal + eksternal)
                        if tag == "DesignCapacity" and txt.isdigit():
                            x_design += int(txt)
                        elif tag == "FullChargeCapacity" and txt.isdigit():
                            x_full += int(txt)
                        elif tag == "CycleCount" and txt.isdigit() and int(txt) > 0:
                            x_cycle = int(txt)
                        elif tag == "Id" and txt and not part_name:
                            part_name = txt
                        elif tag == "Manufacturer" and txt and not vendor:
                            vendor = txt
                    if design <= 0 or full <= 0:
                        design, full = x_design, x_full
                    if cycle is None:
                        cycle = x_cycle
                    try:
                        os.remove(tmp_xml)
                    except OSError:
                        pass
            except Exception:
                pass

        health = round((full / design) * 100, 1) if design > 0 and full > 0 else None
        if health is None:
            verdict = "Tidak terbaca"
        elif health > 105:
            verdict = "DATA TIDAK WAJAR"
        elif health >= 80:
            verdict = "SEHAT"
        elif health >= 60:
            verdict = "MENURUN"
        elif health >= 40:
            verdict = "LEMAH - SIAPKAN GANTI"
        else:
            verdict = "AUS / DROP - WAJIB GANTI"
        status_map = {
            1: "Memakai baterai (discharging)", 2: "Tercolok charger (tidak mengisi)", 3: "Penuh",
            4: "Low", 5: "Critical", 6: "Mengisi", 7: "Mengisi (High)", 8: "Mengisi (Low)",
            9: "Mengisi (Critical)", 10: "Tidak diketahui", 11: "Terisi sebagian",
        }
        return {
            "present": True, "status": f"{b.get('ChargePct')}%", "charge_pct": b.get("ChargePct"),
            "battery_status": b.get("BatteryStatus"),
            "charge_state": status_map.get(b.get("BatteryStatus"), "Tidak diketahui"),
            "count": b.get("Count") or 1, "part_name": part_name, "vendor": vendor,
            "design_mwh": design, "full_mwh": full, "health_pct": health if health is not None else "N/A",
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
        self._run_task(self._scan_one, self._do_scan_damage_and_drivers)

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
        max_cpu_c = self._read_cpu_temp()
        ssd_temps = [t for t in (to_float(d.get("Temperature")) for d in disk_list) if t is not None and 0 < t < 125]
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
            devs = ensure_list(drv.get("Devices"))
            drv_err_cnt = sum(1 for d in devs if d.get("ConfigManagerErrorCode") not in PNP_NON_FAULT_CODES)
            if not devs:
                lines.append("  ✅ Semua perangkat & driver normal (0 error di Device Manager).")
            else:
                lines.append(f"  ⚠ Ditemukan {drv_err_cnt} perangkat bermasalah" + (f" (+{len(devs) - drv_err_cnt} nonaktif/tidak tersambung, bukan kerusakan)" if len(devs) > drv_err_cnt else "") + ":")
                for d in devs:
                    code = d.get("ConfigManagerErrorCode")
                    lines.append(f"     - {d.get('Name')} [Code {code}]")
                    lines.append(f"       Solusi: {PNP_ERROR_SOLUTIONS.get(code, 'Cek update driver resmi dari situs vendor.')}")
        else:
            lines.append(f"  Gagal membaca driver: {err}")

        # 4. Kesehatan Windows (Aktivasi, System File Check, Pending Reboot)
        admin = is_admin()
        # DISM /CheckHealth butuh Admin. Tanpa Admin hasilnya 'Error: 740' yang dulu salah dibaca sebagai "Windows korup".
        dism_line = '(dism /online /cleanup-image /checkhealth 2>&1) -join "`n"' if admin else "'SKIP_NOT_ADMIN'"
        ps_win = f"""
        $lic = Get-CimInstance SoftwareLicensingProduct -Filter "ApplicationID='55c92734-d682-4d71-983e-d6ec3f16059f' AND PartialProductKey IS NOT NULL" -ErrorAction SilentlyContinue |
            Select-Object -First 1 Name, LicenseStatus
        $pending = (Test-Path 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Component Based Servicing\\RebootPending') -or
                   (Test-Path 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\WindowsUpdate\\Auto Update\\RebootRequired')
        $dismOut = {dism_line}
        [PSCustomObject]@{{
            LicenseStatus = if ($lic) {{ $lic.LicenseStatus }} else {{ -1 }}
            PendingReboot = $pending
            DismCheck = $dismOut
        }}
        """
        winh, _ = run_ps_json(ps_win, timeout=90)
        dism_txt = str((winh or {}).get("DismCheck") or "")
        low = dism_txt.lower()
        if not admin:
            dism_state = "butuh_admin"
        elif "no component store corruption" in low:
            dism_state = "sehat"
        elif "repairable" in low or "cannot be repaired" in low or "corrupt" in low:
            dism_state = "korup"
        elif not dism_txt:
            dism_state = "gagal"
        else:
            dism_state = "tidak_diketahui"  # mis. Windows berbahasa lain -> teks tidak dikenali
        dism_corrupt = dism_state == "korup"
        lic_code = (winh or {}).get("LicenseStatus", -1)
        lic_map = {
            0: "Belum Aktivasi (Unlicensed)", 1: "Aktif / Terlisensi", 2: "Masa Tenggang (OOB Grace)",
            3: "Masa Tenggang (Hardware berubah)", 4: "Non-Genuine Grace", 5: "Notifikasi Aktivasi (belum aktif)",
            6: "Extended Grace", -1: "Tidak terbaca",
        }
        lic_str = lic_map.get(lic_code, f"Status {lic_code}")
        self.audit_data["windows_health"] = {
            "license": lic_str, "license_code": lic_code, "dism_corrupt": dism_corrupt, "dism_state": dism_state,
            "pending_reboot": bool((winh or {}).get("PendingReboot")),
        }
        dism_label = {
            "sehat": "✅ Sehat (No component store corruption)",
            "korup": "⚠ TERDETEKSI KORUP (Klik Perbaiki Windows / SFC)",
            "butuh_admin": "⏸ Tidak dicek (jalankan aplikasi sebagai Administrator)",
            "gagal": "Gagal dicek (timeout)",
            "tidak_diketahui": "Hasil DISM tidak dikenali: " + (dism_txt.strip().splitlines() or ["-"])[-1][:80],
        }[dism_state]

        lines.append("\n[4. AUDIT KESEHATAN WINDOWS]")
        lines.append(f"  - Aktivasi Windows    : {lic_str}")
        lines.append(f"  - Integritas Sistem   : {dism_label}")
        lines.append(f"  - Pending Reboot      : {'Ya (Perlu restart untuk selesaikan update)' if (winh or {}).get('PendingReboot') else 'Tidak'}")

        # 5. Event Log 14 Hari: DETAIL per sumber (bukan cuma jumlah) supaya bisa dijelaskan & diberi solusi
        evt, _ = run_ps_json(PS_EVENT_SCRIPT, timeout=120)
        self.audit_data["events"] = evt or {}
        lines.append("\n[5. AUDIT EVENT LOG (14 HARI TERAKHIR)]")
        hw_warn = 0
        if evt:
            kp, bsod, whea, d_err = (int(evt.get(k) or 0) for k in ("KernelPower41", "BSOD_BugCheck", "WHEA_HardwareError", "Disk_Error"))
            app_c, app_h = int(evt.get("App_Crash") or 0), int(evt.get("App_Hang") or 0)
            hw_warn = whea + d_err + bsod
            total = int(evt.get("Total") or 0)
            tally = {}
            for g in ensure_list(evt.get("Groups")):
                cat = lookup_event(g.get("Provider"), g.get("Id"), g.get("Level"))[0]
                tally[cat] = tally.get(cat, 0) + int(g.get("Count") or 0)
            capped = " (dibatasi 5000 terbaru)" if total >= 5000 else ""
            lines += [
                f"  Total event Critical/Error/Warning di log System: {total}{capped} ≈ {total / 14:.0f} per hari",
                f"  (Critical {evt.get('Critical', 0)} | Error {evt.get('Errors', 0)} | Warning {evt.get('Warnings', 0)})",
                "  Komposisi: " + " | ".join(f"{CAT_LABEL[c]}: {tally.get(c, 0)}" for c in ("hardware", "driver", "windows", "noise", "lainnya")),
                "",
                f"  - Kernel-Power 41 (Mati mendadak) : {kp} kali",
                f"  - Blue Screen (BSOD / BugCheck)   : {bsod} kali",
                f"  - WHEA Hardware/RAM Error (fatal) : {whea} kali  (terkoreksi: {evt.get('WHEA_Corrected', 0)})",
                f"  - Disk I/O Error                  : {d_err} kali",
                f"  - Aplikasi Force Close / Hang     : {app_c} / {app_h} kali",
                "",
                "  Rincian sumber event (urut terbanyak):",
            ]
            groups = ensure_list(evt.get("Groups"))
            shown = 0
            for g in groups:
                cat, sev, title, _sols = lookup_event(g.get("Provider"), g.get("Id"), g.get("Level"))
                # Tampilkan 15 teratas + SEMUA yang terkait hardware walau jumlahnya sedikit
                if shown >= 15 and cat != "hardware" and sev > SEV_TINDAKAN:
                    continue
                shown += 1
                lines.append(f"   {SEV_LABEL[sev]:<17} {int(g.get('Count') or 0):>5}x  {g.get('Provider')} (ID {g.get('Id')}) — {title}")
                if g.get("Msg"):
                    lines.append(f"{'':27}Contoh: {g.get('Msg')}")
            if not groups:
                lines.append("   ✅ Tidak ada event Critical/Error/Warning.")
            lines.append("  ➜ Penjelasan & solusi tiap event: lihat Tab 5 'Diagnosis & Solusi'.")
        else:
            lines.append("  Gagal membaca Event Log.")
        self._set_card("drv", f"Driver Err: {drv_err_cnt}\nWin: {'Bermasalah' if dism_corrupt else 'Sehat'} | Log HW: {hw_warn}", "#DC2626" if (drv_err_cnt > 0 or hw_warn > 0 or dism_corrupt) else "#16A34A")
        self._write_text(self.txt_audit, "\n".join(lines))
        self._set_status("Audit lengkap selesai.", busy=False)

    # ---------------- SCAN 3: ARSITEKTUR & REKOMENDASI OS ----------------
    def scan_architecture_and_os(self):
        self._run_task(self._scan_one, self._do_scan_architecture_and_os)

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
        $disks = Get-PhysicalDisk | Select-Object MediaType, BusType
        $ram = Get-CimInstance Win32_PhysicalMemory
        # Secure Boot dari registry (bisa dibaca tanpa Admin; Confirm-SecureBootUEFI butuh Admin)
        $sbReg = (Get-ItemProperty 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\SecureBoot\\State' -ErrorAction SilentlyContinue).UEFISecureBootEnabled
        $sb = if ($sbReg -eq 1) { "Aktif" } elseif ($sbReg -eq 0) { "Nonaktif" } else { "Tidak didukung / Legacy" }
        # TPM: Get-Tpm butuh Admin -> fallback nama perangkat di Device Manager (Security devices)
        $tpmPresent = $false; $tpmVer = ""
        try { $t = Get-Tpm -ErrorAction Stop; $tpmPresent = [bool]$t.TpmPresent } catch {}
        try { $w = Get-CimInstance -Namespace root/cimv2/Security/MicrosoftTpm -ClassName Win32_Tpm -ErrorAction Stop; if ($w) { $tpmPresent = $true; $tpmVer = "$($w.SpecVersion)".Split(',')[0].Trim() } } catch {}
        $pnpTpm = Get-PnpDevice -Class SecurityDevices -PresentOnly -ErrorAction SilentlyContinue | Where-Object { $_.FriendlyName -match 'Trusted Platform Module' } | Select-Object -First 1
        if ($pnpTpm) { $tpmPresent = $true; if (-not $tpmVer -and $pnpTpm.FriendlyName -match '(\\d\\.\\d)') { $tpmVer = $Matches[1] } }
        [PSCustomObject]@{
            SystemType = $cs.SystemType; CPU_Name = $cpu.Name; CPU_ArchCode = $cpu.Architecture
            RAM_GB = [math]::Round($cs.TotalPhysicalMemory / 1GB, 2)
            InstalledRAM_GB = [math]::Round((($ram | Measure-Object -Property Capacity -Sum).Sum) / 1GB, 2)
            Firmware = "$env:firmware_type"
            SecureBoot = $sb; TPM_Present = $tpmPresent; TPM_Version = $tpmVer
            HasSSD = (@($disks | Where-Object { $_.MediaType -eq 'SSD' -or $_.BusType -eq 'NVMe' }).Count -gt 0)
        }
        """
        arch, err = run_ps_json(ps_arch, timeout=40)
        if arch:
            fw = get_firmware_type()  # API Windows, akurat tanpa Admin
            if fw != "Unknown" or not arch.get("Firmware"):
                arch["Firmware"] = fw
        if not arch:
            self._write_text(self.txt_os, f"Gagal membaca arsitektur: {err}")
            self._set_status("Gagal analisis arsitektur.", busy=False)
            return

        self.audit_data["architecture"] = arch
        arch_map = {0: "x86 (32-bit)", 5: "ARM", 9: "x64 (64-bit)", 12: "ARM64 (64-bit)"}
        arch_label = arch_map.get(arch.get("CPU_ArchCode"), f"Code {arch.get('CPU_ArchCode')}")
        ram_gb = to_float(arch.get("InstalledRAM_GB"), 0) or to_float(arch.get("RAM_GB"), 0)
        has_ssd = bool(arch.get("HasSSD"))
        tpm_ver = str(arch.get("TPM_Version") or "")
        # TPM 1.2 tidak memenuhi syarat Windows 11; versi kosong = tidak diketahui (anggap 2.0 jika terdeteksi)
        tpm_ok = bool(arch.get("TPM_Present")) and not tpm_ver.startswith("1.")
        uefi_ok = "uefi" in str(arch.get("Firmware", "")).lower()

        lines += [
            "\n[DATA ARSITEKTUR & KEAMANAN]",
            f"  Arsitektur CPU : {arch_label} ({arch.get('SystemType')})",
            f"  Prosesor       : {arch.get('CPU_Name')}",
            f"  RAM Terpasang  : {ram_gb:g} GB",
            f"  Storage SSD    : {'Ya (SSD)' if has_ssd else 'Tidak / HDD'}",
            f"  Mode Firmware  : {arch.get('Firmware')}",
            f"  Secure Boot    : {arch.get('SecureBoot')}",
            f"  TPM            : {('Aktif (versi ' + (tpm_ver or '2.0?') + ')') if arch.get('TPM_Present') else 'Tidak terdeteksi / Nonaktif di BIOS'}",
        ]

        if "ARM64" in arch_label:
            rec_os, rufus, notes = "Windows 11 ARM64", "GPT / UEFI (ARM64 ISO)", ["Wajib menggunakan ISO Windows ARM64 resmi Microsoft."]
        elif ram_gb < 3.5 or ("32-bit" in arch_label and "64" not in arch_label):
            rec_os, rufus, notes = "Windows 10 32-bit / Linux Ringan", "MBR / Legacy atau GPT", ["RAM < 4 GB tidak ideal untuk Windows 11. Upgrade RAM ke minimal 8 GB terlebih dahulu."]
        elif tpm_ok and uefi_ok and ram_gb >= 7.5 and has_ssd:
            rec_os, rufus, notes = "Windows 11 Home/Pro 64-bit (versi terbaru)", "GPT / UEFI (Non-CSM) di Rufus", [
                "Hardware memenuhi syarat modern (UEFI, TPM 2.0, RAM >= 8 GB, SSD).",
                "Tetap cocokkan CPU dengan daftar CPU resmi Windows 11 (tombol 🌐 Cari Info).",
            ]
        elif ram_gb >= 7.5 and has_ssd and not tpm_ok:
            rec_os, rufus, notes = "Windows 10 Pro/LTSC 64-bit (atau Win 11 Bypass TPM)", "GPT (UEFI) / MBR (Legacy)", ["Cek fitur TPM (Intel PTT / AMD fTPM) di BIOS. Jika tetap tidak ada, Windows 10 LTSC 64-bit paling stabil."]
        else:
            rec_os, rufus, notes = "Windows 10 Home / IoT LTSC 64-bit", ("GPT / UEFI" if uefi_ok else "MBR / Legacy"), ["Disarankan upgrade ke SSD dan/atau RAM 8 GB agar performa Windows lancar."]

        self._set_card("os", f"{rec_os}\nSkema: {rufus.split()[0]}", "#7C3AED")
        lines += ["\n[REKOMENDASI INSTAL ULANG]", f"  ▶ Pilihan Utama : {rec_os}", f"  ▶ Skema Rufus   : {rufus}"] + [f"  • {n}" for n in notes]
        self._write_text(self.txt_os, "\n".join(lines))
        self._set_status("Analisis arsitektur selesai.", busy=False)

    # ---------------- DIAGNOSIS & SOLUSI ----------------
    @staticmethod
    def _finding(sev, area, title, detail=None, solutions=None):
        return {"sev": sev, "area": area, "title": title, "detail": detail or [], "solutions": solutions or []}

    def _diag_battery(self) -> list:
        out = []
        bat = self.audit_data.get("battery") or {}
        specs = self.audit_data.get("specs") or {}
        if not bat:
            return out
        is_desktop = bool(specs.get("IsDesktop"))
        if not bat.get("present"):
            if specs and not is_desktop:
                out.append(self._finding(SEV_TINDAKAN, "Baterai", "Baterai TIDAK terdeteksi di laptop", [
                    "Windows tidak menemukan baterai sama sekali."], [
                    "Cek di BIOS apakah baterai terbaca. Jika di BIOS juga tidak ada -> baterai mati total / konektor lepas.",
                    "Colok charger 30-60 menit (baterai yang 'deep discharge' kadang hidup lagi).",
                    "Power drain: matikan laptop, cabut charger, tahan tombol power 30 detik, lalu nyalakan lagi.",
                    "Jika tetap tidak terbaca: ganti baterai (atau IC charging bermasalah -> bawa ke servis).",
                    "Unit second: tanpa baterai = laptop langsung mati saat charger lepas/listrik padam. Jadikan bahan nego.",
                ]))
            return out

        h = bat.get("health_pct")
        part = bat.get("part_name") or "-"
        cyc = bat.get("cycle_count")
        info = [
            f"Part/Nama baterai: {part} | Vendor: {bat.get('vendor') or '-'}",
            f"Kapasitas pabrik {bat.get('design_mwh') or '-'} mWh -> kapasitas penuh sekarang {bat.get('full_mwh') or '-'} mWh",
        ]
        if cyc:
            info.append(f"Cycle count: {cyc} siklus")
        replace_tips = [
            f"Beli baterai sesuai PART NUMBER '{part}' (tertera juga di label fisik baterai) atau sesuai seri laptop.",
            "Pilih original/OEM; baterai KW sering cepat drop & tidak terbaca benar oleh BIOS.",
            "Tombol 🌐 Cari Info > 'Cari Baterai Pengganti' untuk mencari part yang cocok.",
            "Setelah ganti: charge penuh 100% lalu pakai sampai ~10% sekali untuk kalibrasi.",
        ]
        care_tips = [
            "Aktifkan mode batas isi 80% di aplikasi vendor: Lenovo Vantage (Conservation Mode), MyASUS (Battery Health Charging), "
            "Dell Power Manager/Optimizer, HP Battery Health Manager (BIOS), Acer Care Center, MSI Center.",
            "Hindari pemakaian berat sambil di atas kasur/bantal (panas mempercepat aus baterai).",
            "Jangan sering membiarkan baterai 0% dalam waktu lama.",
        ]
        swell = "Cek fisik: touchpad terangkat / casing bawah renggang = baterai MENGGELEMBUNG -> BAHAYA, hentikan pemakaian & ganti segera."

        if not isinstance(h, (int, float)):
            out.append(self._finding(SEV_INFO, "Baterai", "Kesehatan baterai tidak terbaca", info + [
                "WMI baterai butuh hak Admin dan sebagian vendor mengunci datanya."], [
                "Jalankan aplikasi sebagai Administrator lalu scan ulang.",
                "Klik 'Buka Battery Report Lengkap' (Tab 5) untuk melihat Design vs Full Charge Capacity.",
                "Cek di BIOS / aplikasi vendor (Lenovo Vantage, MyASUS, HP Support Assistant, Dell SupportAssist).",
            ]))
        elif h > 105:
            out.append(self._finding(SEV_PERHATIAN, "Baterai", f"Data kesehatan baterai tidak wajar ({h}%)", info + [
                "Kapasitas penuh lebih besar dari kapasitas pabrik: biasanya baterai KW/aftermarket atau data EC salah."], [
                "Cek label & part number fisik baterai (original atau bukan).",
                "Kalibrasi: charge 100%, pakai sampai mati sendiri, charge lagi 100% tanpa dipakai.",
                "Uji nyata: pakai browsing/video, catat berapa jam sampai 20%.",
            ]))
        elif h >= 80:
            out.append(self._finding(SEV_OK, "Baterai", f"Baterai sehat ({h}%)", info, care_tips[:1]))
        elif h >= 60:
            out.append(self._finding(SEV_PERHATIAN, "Baterai", f"Baterai mulai menurun ({h}% dari kapasitas pabrik)", info + [
                f"Daya tahan kira-kira tinggal {h:.0f}% dibanding saat baru. Belum wajib ganti."], care_tips + [
                "Jika % baterai suka lompat (mis. 30% -> 5%): lakukan kalibrasi (charge 100% -> pakai sampai mati -> charge 100%).",
                "Anggarkan ganti baterai dalam 6-12 bulan ke depan.",
                "Unit second: jadikan bahan nego harga (setara sebagian harga baterai baru).",
            ]))
        elif h >= 40:
            out.append(self._finding(SEV_TINDAKAN, "Baterai", f"Baterai LEMAH ({h}%) — disarankan ganti", info + [
                f"Daya tahan tinggal ~{h:.0f}% dari baru; rawan mati mendadak saat beban berat / persen rendah."],
                replace_tips + [swell, "Sementara belum ganti: pakai sambil dicolok charger & aktifkan batas isi 80%."]))
        else:
            out.append(self._finding(SEV_KRITIS, "Baterai", f"Baterai AUS/DROP parah ({h}%) — WAJIB GANTI", info + [
                "Laptop bisa mati tiba-tiba walau indikator masih menunjukkan sisa persen."],
                [swell] + replace_tips + ["Unit second: potong harga sebesar harga baterai baru + ongkos pasang."]))

        if cyc and cyc >= 800:
            out.append(self._finding(SEV_PERHATIAN, "Baterai", f"Cycle count tinggi ({cyc} siklus)", [
                "Umumnya baterai laptop dirancang ~300-1000 siklus sebelum kapasitas turun signifikan."], [
                "Pantau kesehatan baterai; siapkan dana ganti baterai."]))

        st, pct = bat.get("battery_status"), to_float(bat.get("charge_pct"))
        if st == 2 and pct is not None and pct < 90:
            out.append(self._finding(SEV_PERHATIAN, "Baterai", f"Charger tercolok tapi baterai TIDAK mengisi (tertahan di {pct:.0f}%)", [
                "Windows melaporkan: terhubung AC, tidak sedang mengisi."], [
                "Normal jika mode batas isi aktif (Conservation/Battery Care biasanya berhenti di 55-80%).",
                "Jika tidak memakai mode itu: coba charger original dengan watt sesuai (charger kurang watt / KW sering tidak mengisi).",
                "Cek port DC/USB-C & kabel charger; coba power drain (tahan tombol power 30 detik tanpa charger).",
                "Device Manager > Batteries > uninstall 'Microsoft ACPI-Compliant Control Method Battery' lalu restart.",
                "Jika tetap: baterai rusak atau IC charging motherboard bermasalah -> servis.",
            ]))
        return out

    def _diag_events(self) -> list:
        out = []
        evt = self.audit_data.get("events") or {}
        if not evt:
            return out
        specs = self.audit_data.get("specs") or {}
        bat = self.audit_data.get("battery") or {}
        groups = ensure_list(evt.get("Groups"))
        total = int(evt.get("Total") or 0)

        # --- Ringkasan "event log terlalu banyak" ---
        tally, top_noise = {}, None
        for g in groups:
            cat, sev, title, _ = lookup_event(g.get("Provider"), g.get("Id"), g.get("Level"))
            tally[cat] = tally.get(cat, 0) + int(g.get("Count") or 0)
        if groups:
            top = groups[0]
            top_cat, top_sev, top_title, _ = lookup_event(top.get("Provider"), top.get("Id"), top.get("Level"))
            top_noise = f"{top.get('Provider')} (ID {top.get('Id')}) {top.get('Count')}x = {int(top.get('Count') or 0) * 100 // max(total, 1)}% dari semua event — {top_title}"
        hw_cnt = tally.get("hardware", 0)
        if total >= 300:
            sev = SEV_TINDAKAN if hw_cnt >= 20 else SEV_PERHATIAN
            out.append(self._finding(sev, "Event Log", f"Event log TERLALU BANYAK: {total} event error/warning dalam 14 hari (≈{total / 14:.0f}/hari)", [
                "Komposisi: " + " | ".join(f"{CAT_LABEL[c]} {tally.get(c, 0)}" for c in ("hardware", "driver", "windows", "noise", "lainnya")),
                f"Penyumbang terbesar: {top_noise}" if top_noise else "",
                "Banyaknya event BELUM TENTU berarti rusak — yang penting kategori Hardware. Rincian tiap sumber ada di bawah.",
            ], [
                "Perbaiki penyumbang terbesar dulu (lihat solusi pada item event di bawah) — jumlah event akan turun drastis.",
                "JANGAN 'Clear Log' untuk 'memperbaiki': tidak menyelesaikan apa pun & menghilangkan jejak diagnosis.",
                "Setelah perbaikan, pantau lagi lewat tombol 'Reliability Monitor' (Tab 2) selama beberapa hari.",
            ]))
        elif total > 0:
            out.append(self._finding(SEV_INFO, "Event Log", f"Jumlah event wajar: {total} dalam 14 hari", [
                "Komposisi: " + " | ".join(f"{CAT_LABEL[c]} {tally.get(c, 0)}" for c in ("hardware", "driver", "windows", "noise", "lainnya"))]))

        # --- Item per sumber event (kecuali yang dianalisis khusus di bawah) ---
        special = {("microsoft-windows-kernel-power", 41), ("microsoft-windows-wer-systemerrorreporting", 1001), ("bugcheck", 1001)}
        noise_list = []
        for g in groups:
            prov, eid, cnt = g.get("Provider"), g.get("Id"), int(g.get("Count") or 0)
            if ((prov or "").lower(), eid) in special:
                continue
            cat, sev, title, sols = lookup_event(prov, eid, g.get("Level"))
            if cat == "noise":
                noise_list.append(f"{prov} (ID {eid}) {cnt}x — {title}")
                continue
            if cat == "lainnya" and cnt < 5 and sev >= SEV_PERHATIAN:
                sev = SEV_INFO  # event tak dikenal & jarang -> jangan bikin panik
            if cat == "lainnya" and sev == SEV_INFO and cnt < 5:
                noise_list.append(f"{prov} (ID {eid}) {cnt}x — belum dikenali (jarang muncul)")
                continue
            # Event hardware yang sering -> naikkan tingkat
            if cat == "hardware" and cnt >= 10 and sev > SEV_TINDAKAN:
                sev = SEV_TINDAKAN
            out.append(self._finding(sev, f"Event Log · {CAT_LABEL[cat]}", f"{title}  [{prov} ID {eid}, {cnt}x]", [
                f"Terakhir: {g.get('Last') or '-'}", f"Pesan: {g.get('Msg') or '-'}"], sols))
        if noise_list:
            out.append(self._finding(SEV_INFO, "Event Log · Noise", f"{len(noise_list)} sumber event yang AMAN diabaikan", noise_list[:12], [
                "Tidak perlu tindakan. Event ini muncul di hampir semua PC Windows normal."]))

        # --- Analisis Mati Mendadak (Kernel-Power 41) ---
        codes = [int(c) for c in ensure_list(evt.get("KP41_Codes")) if isinstance(c, (int, float))]
        if codes:
            zero = sum(1 for c in codes if c == 0)
            bsod_codes = sorted({c for c in codes if c != 0})
            detail = [f"Total {len(codes)}x mati/restart tidak normal dalam 14 hari."]
            sols = []
            if zero:
                detail.append(f"{zero}x TANPA Blue Screen (BugcheckCode 0) = daya putus mendadak / hang lalu tombol power ditahan.")
                h = bat.get("health_pct")
                if not specs.get("IsDesktop") and isinstance(h, (int, float)) and h < 60:
                    detail.append(f"⚠ Baterai hanya {h}% -> SANGAT MUNGKIN mati mendadak karena baterai drop.")
                    sols.append("Ganti baterai (lihat item Baterai). Sementara pakai sambil dicolok charger.")
                sols += [
                    "Jika saat itu Anda menahan tombol power karena hang/freeze: cari penyebab hang (driver/disk).",
                    "Laptop: cek charger & port DC; mati saat baterai masih 20-30% = baterai drop.",
                    "PC Desktop: cek PSU (watt cukup, tidak drop), kabel power, stopkontak/UPS.",
                    "Mati saat main game/beban berat: overheat — " + _SOL_HEAT,
                    "Matikan Fast Startup bila mati terjadi saat shutdown/restart.",
                ]
            if bsod_codes:
                names = ", ".join(f"0x{c:X} {bugcheck_info(c)[0]}" for c in bsod_codes[:5])
                detail.append(f"Restart karena Blue Screen dengan kode: {names}")
                sols.append("Lihat item 'Blue Screen' untuk solusi per kode.")
            sev = SEV_KRITIS if len(codes) >= 5 else (SEV_TINDAKAN if len(codes) >= 2 else SEV_PERHATIAN)
            out.append(self._finding(sev, "Stabilitas", f"Mati mendadak / restart tidak normal ({len(codes)}x)", detail, sols))

        # --- Analisis Blue Screen per kode BugCheck ---
        bug_codes = {}
        for item in ensure_list(evt.get("BugChecks")):
            ts, _, raw = str(item).partition("|")
            code = parse_bugcheck(raw)
            if code is not None:
                bug_codes.setdefault(code, []).append(ts)
        for c in codes:
            if c:
                bug_codes.setdefault(c, [])
        for code, times in bug_codes.items():
            name, cause, sols = bugcheck_info(code)
            n = max(len(times), 1)
            out.append(self._finding(SEV_KRITIS if code == 0x124 or n >= 3 else SEV_TINDAKAN, "Blue Screen",
                                     f"BSOD 0x{code:X} {name} ({n}x)", [
                f"Kemungkinan penyebab: {cause}",
                ("Waktu: " + ", ".join(times[:4])) if times else "Tercatat lewat Kernel-Power 41.",
                "File minidump untuk analisis lanjut: C:\\Windows\\Minidump (buka dengan BlueScreenView/WinDbg).",
            ], sols))

        # --- Aplikasi sering crash ---
        apps = ensure_list(evt.get("AppTop"))
        if apps:
            rows, sys_mods = [], 0
            for a in apps:
                parts = str(a.get("Key") or "").split("|")
                eid, app, mod = (parts + ["", "", ""])[:3]
                kind = "crash" if eid == "1000" else "hang"
                rows.append(f"{app} — {a.get('Count')}x {kind}" + (f" (modul: {mod})" if mod else ""))
                if mod.lower() in ("ntdll.dll", "kernelbase.dll", "ucrtbase.dll"):
                    sys_mods += 1
            crash_total = int(evt.get("App_Crash") or 0) + int(evt.get("App_Hang") or 0)
            sols = ["Update aplikasi tersebut ke versi terbaru, atau uninstall lalu install ulang.",
                    "Jika aplikasi bajakan/crack: ganti versi resmi (sering jadi sumber crash & malware)."]
            if sys_mods >= 3:
                sols += ["Banyak aplikasi BERBEDA crash di modul sistem -> curigai RAM/file sistem: " + _SOL_RAM, _SOL_SFC]
            out.append(self._finding(SEV_PERHATIAN if crash_total >= 10 else SEV_INFO, "Aplikasi",
                                     f"Aplikasi crash/hang {crash_total}x dalam 14 hari", rows, sols))

        # --- Log pernah dihapus / masih baru (penting untuk beli second) ---
        cleared = int(evt.get("Cleared") or 0)
        oldest_days = to_float(evt.get("OldestDays"))
        if cleared:
            out.append(self._finding(SEV_PERHATIAN, "Event Log", f"Event Log System pernah DIHAPUS ({cleared}x dalam 14 hari)", [
                f"Event tertua yang tersisa: {evt.get('Oldest') or '-'}"], [
                "Riwayat error lama tidak bisa dinilai. Unit second: tanyakan alasannya ke penjual (bisa untuk menutupi BSOD/mati mendadak).",
                "Lakukan Stress CPU + pakai normal beberapa jam, lalu scan ulang.",
            ]))
        elif oldest_days is not None and oldest_days < 3:
            out.append(self._finding(SEV_INFO, "Event Log", f"Riwayat log masih sangat baru ({oldest_days:g} hari)", [
                f"Event tertua: {evt.get('Oldest')} — kemungkinan baru instal ulang Windows."], [
                "Riwayat kerusakan lama tidak bisa dinilai. Lakukan Stress CPU & tes fisik lebih teliti."]))
        return out

    def _diag_hardware(self) -> list:
        out = []
        disks = self.audit_data.get("storage") or []
        vols = self.audit_data.get("volumes") or []
        for d in disks:
            name, hs = d.get("FriendlyName"), d.get("HealthStatus")
            wear = to_float(d.get("WearPct"))
            if hs not in ("Healthy", "Unknown", "", None):
                out.append(self._finding(SEV_KRITIS, "Storage", f"Disk '{name}' status {hs}", [
                    "Windows/SMART melaporkan disk tidak sehat."], [
                    "BACKUP data penting SEKARANG.", "Cek detail dengan CrystalDiskInfo (Reallocated/Pending Sector).",
                    "Ganti SSD/HDD; unit second: hindari atau potong harga sebesar SSD baru."]))
            if wear is not None and wear >= 70:
                out.append(self._finding(SEV_KRITIS if wear >= 90 else SEV_TINDAKAN, "Storage", f"SSD '{name}' sudah aus {wear:.0f}%", [
                    "Sisa umur tulis SSD makin sedikit."], ["Backup rutin & siapkan SSD pengganti."]))
            if d.get("MediaType") == "HDD":
                out.append(self._finding(SEV_PERHATIAN, "Storage", f"Disk '{name}' masih HDD", [
                    "HDD membuat Windows 10/11 lambat (boot & buka aplikasi)."], [
                    "Upgrade ke SSD (SATA 2.5\" atau NVMe bila ada slot M.2) lalu clone/instal ulang Windows."]))
        for v in vols:
            upct, free = to_float(v.get("UsedPct"), 0), to_float(v.get("FreeGB"), 999)
            if upct >= 90 or free < 15:
                is_c = str(v.get("Drive", "")).upper().startswith("C:")
                out.append(self._finding(SEV_TINDAKAN if is_c else SEV_PERHATIAN, "Storage",
                                         f"Drive {v.get('Drive')} hampir penuh ({upct}% terpakai, sisa {free} GB)", [
                    "Windows butuh ruang kosong untuk update, pagefile & cache; disk penuh = lambat & update gagal."], [
                    "Jalankan 'Disk Cleanup' (cleanmgr) > Clean up system files; aktifkan Storage Sense.",
                    "Hapus isi folder Downloads/%TEMP%; uninstall aplikasi & game yang tidak dipakai.",
                    "Pindahkan foto/video ke drive lain / cloud / HDD eksternal.",
                    "Admin: 'Dism /Online /Cleanup-Image /StartComponentCleanup'; 'powercfg /h off' jika tidak pakai hibernate.",
                ]))

        therm = self.audit_data.get("thermals") or {}
        cpu_t, ssd_t = therm.get("max_cpu_c"), therm.get("max_ssd_c")
        if cpu_t is not None and cpu_t >= 70:
            out.append(self._finding(SEV_KRITIS if cpu_t >= 85 else SEV_PERHATIAN, "Suhu",
                                     f"Suhu CPU/Thermal Zone {cpu_t}°C ({'OVERHEAT' if cpu_t >= 85 else 'hangat'})", [
                "Diukur saat idle/ringan. Overheat membuat laptop lemot (throttle), mati sendiri, & merusak komponen."], [
                "Bersihkan debu kipas & sirip heatsink; pastikan kipas berputar & berbunyi halus.",
                "Ganti thermal paste (repaste) bila > 2 tahun atau suhu idle > 60°C.",
                "Gunakan di permukaan keras/cooling pad; jangan di kasur/bantal.",
                "Cek Task Manager: proses yang memakan CPU tinggi terus (bisa malware/miner).",
            ]))
        if ssd_t is not None and ssd_t >= 70:
            out.append(self._finding(SEV_TINDAKAN, "Suhu", f"Suhu SSD {ssd_t}°C (terlalu panas)", [], [
                "Pasang heatsink/thermal pad SSD NVMe; perbaiki aliran udara; update firmware SSD."]))

        specs = self.audit_data.get("specs") or {}
        if specs:
            usable = to_float(specs.get("TotalRAM_GB"), 0)
            inst = to_float(specs.get("InstalledRAM_GB"), 0) or usable
            free = to_float(specs.get("FreeRAM_GB"), 0)
            used_pct = round((usable - free) / usable * 100, 1) if usable > 0 else 0
            sticks = ensure_list(specs.get("RAM_Sticks"))
            slots = max(int(specs.get("TotalSlots") or 0), len(sticks))
            upgrade = (f"Ada {slots - len(sticks)} slot RAM kosong -> tambah 1 keping (samakan tipe DDR & kecepatan)."
                       if slots > len(sticks) else "Slot penuh/onboard -> tukar keping lebih besar (jika bukan RAM solder).")
            if inst and inst < 7.5:
                out.append(self._finding(SEV_TINDAKAN if inst < 3.5 else SEV_PERHATIAN, "RAM", f"RAM terpasang hanya {inst:g} GB", [
                    "Windows 10/11 + browser modern idealnya minimal 8 GB."], [upgrade, "Kurangi aplikasi startup (Task Manager > Startup apps)."]))
            if used_pct >= 88:
                out.append(self._finding(SEV_PERHATIAN, "RAM", f"RAM sedang hampir penuh ({used_pct}% terpakai)", [
                    "Saat RAM penuh Windows memakai disk (pagefile) -> terasa lemot/nge-lag."], [
                    "Task Manager > Memory: tutup aplikasi/tab browser yang paling boros.",
                    "Matikan aplikasi startup yang tidak perlu.", upgrade]))

        drv = self.audit_data.get("drivers") or {}
        for d in ensure_list(drv.get("Devices")):
            code = d.get("ConfigManagerErrorCode")
            if code in PNP_NON_FAULT_CODES:
                continue
            sev = SEV_KRITIS if code == 43 else SEV_TINDAKAN
            out.append(self._finding(sev, "Driver", f"{d.get('Name') or 'Perangkat tanpa nama'} — Error Code {code}", [
                f"Kelas: {d.get('PNPClass') or '-'} | Status: {d.get('Status') or '-'}"], [
                PNP_ERROR_SOLUTIONS.get(code, "Cek update driver resmi dari situs vendor."),
                "Device Manager > klik kanan perangkat > Uninstall device > Action > Scan for hardware changes.",
                "Unduh driver dari situs resmi vendor laptop (tombol 🌐 Cari Info > Halaman Driver Resmi)."]
                + (["Code 43 berulang setelah driver diganti = indikasi kerusakan hardware (GPU/USB/port)."] if code == 43 else [])))

        winh = self.audit_data.get("windows_health") or {}
        if winh:
            if winh.get("dism_state") == "korup":
                out.append(self._finding(SEV_TINDAKAN, "Windows", "File sistem Windows (component store) KORUP", [], [
                    "Klik tombol '🩺 Perbaiki Windows' (Tab 2) — menjalankan DISM RestoreHealth + SFC.",
                    "Jika gagal: Settings > System > Recovery > 'Fix problems using Windows Update' / instal ulang."]))
            elif winh.get("dism_state") == "butuh_admin":
                out.append(self._finding(SEV_INFO, "Windows", "Integritas file Windows belum dicek", [
                    "DISM butuh hak Administrator."], ["Tutup aplikasi, klik kanan > Run as Administrator, lalu scan ulang."]))
            lic = winh.get("license_code", -1)
            if lic not in (1, -1):
                out.append(self._finding(SEV_PERHATIAN, "Windows", f"Windows belum aktif: {winh.get('license')}", [], [
                    "Settings > System > Activation. Laptop OEM bawaan biasanya aktif otomatis via kunci di BIOS saat online.",
                    "Unit second: tanyakan lisensi ke penjual; hindari aktivator ilegal (KMS crack) karena sering membawa malware."]))
            if winh.get("pending_reboot"):
                out.append(self._finding(SEV_INFO, "Windows", "Ada update yang menunggu restart", [], ["Restart laptop/PC lalu scan ulang."]))
        return out

    def _build_diagnosis(self):
        findings = self._diag_battery() + self._diag_events() + self._diag_hardware()
        if IS_WINDOWS and not is_admin():
            findings.append(self._finding(SEV_INFO, "Aplikasi", "Berjalan di Standard Mode (bukan Administrator)", [
                "Beberapa data terbatas: suhu CPU, detail baterai WMI, DISM, TPM."], [
                "Klik kanan Bhikompair_Checker > Run as Administrator agar hasil audit lengkap."]))
        findings.sort(key=lambda f: f["sev"])
        self.audit_data["diagnosis"] = findings

        counts = {s: sum(1 for f in findings if f["sev"] == s) for s in SEV_LABEL}
        header = [
            "=" * 78, "DIAGNOSIS & SOLUSI — Apa masalahnya, kenapa, dan bagaimana memperbaikinya", "=" * 78,
            "Ringkasan: " + " | ".join(f"{SEV_LABEL[s]}: {counts[s]}" for s in SEV_LABEL), "",
        ]
        segments = [("\n".join(header) + "\n", None)]
        if not findings:
            segments.append(("Belum ada data. Jalankan pemeriksaan terlebih dahulu.\n", None))
        for i, f in enumerate(findings, 1):
            segments.append((f"{i}. [{SEV_LABEL[f['sev']]}] {f['area']} — {f['title']}\n", f"s{f['sev']}"))
            body = [f"     • {d}" for d in f["detail"] if d]
            if f["solutions"]:
                body.append("     Solusi:")
                body += [f"       {n}) {s}" for n, s in enumerate(f["solutions"], 1)]
            segments.append(("\n".join(body) + "\n\n" if body else "\n", None))
        self.audit_data["diagnosis_text"] = "".join(s for s, _ in segments)

        def _render():
            self.txt_diag.delete("1.0", "end")
            for text, tag in segments:
                self.txt_diag.insert("end", text, tag) if tag else self.txt_diag.insert("end", text)
        self.root.after(0, _render)

    # ---------------- RUN ALL & EXPORT ----------------
    def run_all_scans(self):
        def _seq():
            self._set_status("Menjalankan semua pemeriksaan...", busy=True)
            self._do_scan_specs_and_battery()
            self._do_scan_damage_and_drivers()
            self._do_scan_architecture_and_os()
            self._compute_overall_health()
            self._build_diagnosis()
            self._set_status("Semua pemeriksaan selesai! Lihat Skor di atas & Tab 5 'Diagnosis & Solusi'.", busy=False)
            self.root.after(0, lambda: self.notebook.select(self.tab_diag))
        self._run_task(_seq)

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
        diag_txt = self.txt_diag.get("1.0", "end").strip()
        checks = "\n".join(f"[{'X' if v.get() else ' '}] {lbl}" for lbl, v in self.checklist_vars)

        try:
            self._write_report(path, fmt, hs, score_txt, specs_txt, audit_txt, os_txt, diag_txt, checks, notes_txt)
        except OSError as e:
            messagebox.showerror("Export Gagal", f"Tidak bisa menyimpan laporan:\n{e}")
            return
        messagebox.showinfo("Export Berhasil", f"Laporan disimpan ke:\n{path}")

    def _write_report(self, path, fmt, hs, score_txt, specs_txt, audit_txt, os_txt, diag_txt, checks, notes_txt):
        if fmt == "txt":
            header_txt = "Bhikompair_Checker | Owner by BHIKOMPAIR\nWaktu: " + datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n\n".join([header_txt, score_txt, diag_txt, specs_txt, audit_txt, os_txt, "=== CHECKLIST ===\n" + checks, "=== CATATAN ===\n" + notes_txt]))
        else:
            import html as h
            html_doc = f"""<!DOCTYPE html><html lang="id"><head><meta charset="utf-8"><title>Bhikompair_Checker — Laporan Audit</title>
<style>body{{font-family:Segoe UI,sans-serif;background:#f8fafc;color:#0f172a;max-width:960px;margin:24px auto;padding:0 16px}}
.card{{background:#fff;border:1px solid #cbd5e1;border-radius:8px;padding:16px;margin-bottom:16px}}
.score{{background:#0f172a;color:#fff;border-radius:8px;padding:16px;margin-bottom:16px}}
pre{{background:#f1f5f9;padding:12px;border-radius:6px;overflow-x:auto;font-family:Consolas,monospace;font-size:13px}}</style>
</head><body><h1>Bhikompair_Checker — Laporan Audit Perangkat</h1><p><strong>Owner by BHIKOMPAIR</strong> | Waktu: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
<div class="score"><h2>{h.escape(str(hs.get('score', '--')))}% — {h.escape(str(hs.get('verdict', 'Belum diaudit')))}</h2><p>{h.escape(str(hs.get('detail', '-')))}</p></div>
<div class="card"><h2>Diagnosis &amp; Solusi</h2><pre>{h.escape(diag_txt)}</pre></div>
<div class="card"><h2>1. Hardware, RAM, Baterai & Jaringan</h2><pre>{h.escape(specs_txt)}</pre></div>
<div class="card"><h2>2. Audit Overheat, Disk, Driver & Windows</h2><pre>{h.escape(audit_txt)}</pre></div>
<div class="card"><h2>3. Arsitektur & Rekomendasi Windows</h2><pre>{h.escape(os_txt)}</pre></div>
<div class="card"><h2>4. Checklist & Catatan</h2><pre>{h.escape(checks + chr(10)*2 + notes_txt)}</pre></div></body></html>"""
            with open(path, "w", encoding="utf-8") as f:
                f.write(html_doc)


def main():
    multiprocessing.freeze_support()  # wajib untuk Stress CPU multi-proses di versi .exe (PyInstaller)
    root = tk.Tk()
    LaptopAuditorApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()