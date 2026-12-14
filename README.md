# Bhikompair_Checker (v2.4) — Owner by BHIKOMPAIR

**Bhikompair_Checker** adalah aplikasi diagnostik desktop berbasis Python (tanpa dependensi library eksternal) untuk membantu pengecekan laptop *second*, PC Desktop, audit kerusakan sistem, deteksi kondisi mengkhawatirkan, serta analisis arsitektur untuk rekomendasi instal ulang Windows.

---

## 1. Fitur Utama

1. **Banner Skor Kesehatan Keseluruhan (0–100%)**: Memberikan penilaian instan kondisi laptop atau PC Desktop berdasarkan gabungan kesehatan storage, ruang disk, suhu/overheat, stabilitas sistem, baterai, driver, kesehatan Windows, dan kapasitas/beban RAM.
2. **Cek Laptop Second & PC Desktop (Tab 1)**:
   - Deteksi otomatis tipe perangkat (**Laptop / Notebook** vs **PC Desktop / Tower**).
   - Informasi merk, model, Serial Number BIOS, versi BIOS, CPU (*cores/threads/clock*), dan GPU + resolusi/refresh rate layar.
   - Tabel detail RAM per slot (kapasitas, tipe DDR3/DDR4/DDR5/LPDDR, kecepatan MHz, vendor, *part number*, slot kosong, kapasitas maksimal board, serta analisis **RAM tidak kuat / beban pemakaian** dan **potensi upgrade**).
   - Kesehatan baterai (*Design Capacity* vs *Full Charge Capacity* via WMI + *fallback* `powercfg /batteryreport`, persentase kesehatan, dan *Cycle Count*).
   - Pemeriksaan **Wi-Fi, Bluetooth & Jaringan** (adapter, kekuatan sinyal, jumlah SSID sekitar, dan tes *ping*).
   - Alat uji fisik bawaan: **Tes Layar (Dead Pixel & Backlight Bleed)**, **Tes Keyboard**, **Tes Speaker**, **Buka Kamera**, **Tes Fisik RAM (`mdsched.exe`)**, dan **Stress Test CPU (15 detik)**.
3. **Audit Overheat, Disk Penuh, Driver & Windows (Tab 2)**:
   - Tabel kesehatan disk (`Healthy` / `Warning`, tipe SSD/HDD, Bus NVMe/SATA, suhu, dan *wear level*).
   - Pemeriksaan kapasitas partisi untuk mendeteksi **Disk C: hampir penuh** (≥ 90% terpakai atau sisa < 15 GB).
   - **Penentuan Overheat** berdasarkan suhu *Thermal Zone CPU* (≥ 85°C) dan *suhu SSD* (≥ 70°C).
   - Pemeriksaan error Device Manager (`ConfigManagerErrorCode`) lengkap dengan penjelasan solusi offline (*Code 10, 28, 43*, dll.).
   - **Audit Kesehatan Windows** (status aktivasi lisensi, *Pending Reboot*, dan integritas file sistem via `dism /checkhealth`), dilengkapi tombol **Perbaiki Windows (`sfc /scannow`)**.
   - Pemindaian **System & Application Event Log 14 hari terakhir** (*BSOD*, *Kernel-Power 41*, *WHEA Hardware/RAM Error*, *Disk I/O Error*, dan *App Crash*).
4. **Analisis Arsitektur & Rekomendasi Windows (Tab 3)**:
   - Membaca arsitektur CPU (`x64`, `ARM64`, `x86`), mode firmware (`UEFI` vs `Legacy BIOS`), `Secure Boot`, `TPM 2.0`, RAM, dan status SSD untuk menentukan versi Windows terbaik serta skema partisi Rufus (`GPT` atau `MBR`).
5. **Lookup Online (Tombol 🌐 Cari Info / Driver Online)**: Membuka pencarian cepat halaman driver resmi vendor, spesifikasi maksimal upgrade RAM, dan detail prosesor sesuai model yang terbaca otomatis.
6. **Diagnosis & Solusi (Tab 5) — baru di v2.4**: setiap masalah dijelaskan *apa*, *kemungkinan penyebab*, dan *langkah solusi*, diurutkan dari 🔴 KRITIS sampai ✅ OK:
   - **Event Log terlalu banyak**: dipilah per sumber (Hardware / Driver / Windows / *noise* yang aman diabaikan), lengkap dengan penyumbang terbesar dan solusinya.
   - **Blue Screen**: kode BugCheck (mis. `0x124 WHEA_UNCORRECTABLE_ERROR`) beserta arti & solusinya.
   - **Mati mendadak (Kernel-Power 41)**: dibedakan antara BSOD dan daya putus; dikaitkan dengan baterai drop bila kesehatan baterai rendah.
   - **Baterai**: tingkat keausan, *cycle count*, *part number* untuk membeli baterai pengganti, charger tercolok tapi tidak mengisi, serta tips perawatan.
   - Tanda **Event Log pernah dihapus** (penting saat membeli unit second).
7. **Checklist Transaksi & Export Laporan (Tab 4)**: Checklist pemeriksaan fisik manual dan export hasil audit ke format **HTML** atau **TXT** dengan identitas **Bhikompair_Checker | Owner by BHIKOMPAIR**.

---

## 2. Rubrik Penilaian Skor Kesehatan

| Rentang Skor | Status | Arti & Rekomendasi Tindakan |
| :--- | :--- | :--- |
| **85% – 100%** | **SEHAT** | Kondisi prima dan layak beli (*Layak Bungkus!*). |
| **65% – 84%** | **KURANG SEHAT** | Masih layak pakai, tetapi ada catatan (misal baterai menurun atau masih HDD) yang bisa dijadikan bahan negosiasi harga. |
| **40% – 64%** | **KURANG BANGET** | Banyak pekerjaan rumah atau komponen yang perlu diganti/diservis. Hitung ulang biaya perbaikan sebelum membeli. |
| **0% – 39%** | **INI BAHAYA EUY!** | Risiko tinggi (misalnya terdeteksi *WHEA Hardware Error*, disk bermasalah, overheat parah, atau *Device Error Code 43*). Sebaiknya hindari. |

*(Pada PC Desktop tanpa baterai, bobot skor otomatis dinormalisasi dari 80 poin ke 100% sehingga PC yang sehat tetap dapat meraih 100%.)*

---

## 3. Cara Menyiapkan Versi Portable (`.exe` Tanpa Python)

1. Simpan `laptop_auditor.py` dan `build_portable_exe.bat` dalam **satu folder yang sama**.
2. Klik dua kali `build_portable_exe.bat` (jika Python belum terpasang, ketik `Y` untuk instal otomatis via `winget`).
3. Salin file **`dist\LaptopAuditor.exe`** ke flashdisk untuk dijalankan di laptop/PC mana saja tanpa perlu instal Python.

---

## 4. Cara Menggunakan di Lapangan

1. Klik kanan **`LaptopAuditor.exe`** → **Run as Administrator**.
2. Klik **▶ Jalankan Semua Pemeriksaan** untuk melihat **Skor Kesehatan (%)** dan peringatan dini.
3. Lakukan tes fisik (**Layar**, **Keyboard**, **Speaker**, **Wi-Fi**, **Stress CPU**) di Tab 1.
4. Periksa Tab 2 & Tab 3 untuk audit kerusakan tersembunyi serta rekomendasi instal ulang Windows.
5. Buka **Tab 5 (Diagnosis & Solusi)** untuk penjelasan setiap masalah beserta cara memperbaikinya.
6. Lengkapi Tab 4 lalu klik **💾 Export HTML** atau **📄 Export TXT** untuk menyimpan laporan.