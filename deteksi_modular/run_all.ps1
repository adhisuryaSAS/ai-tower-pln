# Jalankan seluruh alur dari awal sampai akhir.
# Pakai:  powershell -ExecutionPolicy Bypass -File run_all.ps1
# Catatan: tahap 05 (label manual) idealnya kamu kerjakan sendiri. Kalau
#          label_kandidat.csv belum diisi, tahap 07 otomatis memakai
#          data\label_contoh.csv (26 tower hasil cek kami).
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

python s01_grid.py          # ~5-10 menit per blok besar (baca seluruh LAS)
python s02_dtm_ndsm.py      # < 1 menit
python s03_kandidat.py      # ~1 menit
python s04_chip_ortho.py    # potongan ortho semua kandidat (~5 menit)
python s05_mosaik_label.py  # lembar mosaik + template label
# >>> BERHENTI DI SINI kalau mau melabel sendiri, lalu lanjutkan baris di bawah <<<
python s07_potong_tower.py  # ~10 menit (baca ulang LAS)
python s08_atribut.py
python s09_peta_gis.py
# Opsional: python s06_koridor.py  (cari tower terlewat di sepanjang jalur)
