"""
config.py — SEMUA pengaturan (lokasi file + parameter algoritma) ada di sini.

Ubah nilai di file ini saja, script lain cukup `import config`.
Satuan jarak/tinggi selalu METER (sesuai sistem koordinat TM-3).
"""
from pathlib import Path
import subprocess

# ---------------------------------------------------------------------------
# 1. LOKASI DATA
# ---------------------------------------------------------------------------
# Folder berisi file .las dan .ecw asli (TIDAK pernah ditulis/diubah oleh script)
DATA_DIR = Path(r"D:\AI TOWER PLN")

# Folder hasil. Semua output (grid, kandidat, gambar, tabel) ditulis di sini.
OUT_DIR = DATA_DIR / "hasil_repo"

# Orthomosaic (ECW). Dibaca lewat GDAL milik QGIS karena GDAL biasa
# (pip) umumnya tidak punya driver ECW.
ECW_FILE = DATA_DIR / "Tangerang_Ecw.ecw"

# Daftar blok yang diproses. Nama file LAS = <blok>_Point_Cloud.las
# Blok_F_G sengaja tidak dimasukkan karena filenya rusak (isinya byte nol).
BLOK = ["Blok_A_B", "Blok_C_D", "Blok_E"]

# Sistem koordinat data: DGN95 / Indonesia TM-3 zona 48.2
EPSG = 23834

# Lokasi QGIS (dipakai untuk membaca ECW dan membuat SHP/KML)
QGIS_ENV_BAT = r"C:\Program Files\QGIS 3.34.13\bin\o4w_env.bat"

# ---------------------------------------------------------------------------
# 2. PARAMETER TAHAP 01 — grid ringkasan point cloud
# ---------------------------------------------------------------------------
GRID_RES = 1.0          # ukuran sel grid (m)
CHUNK = 15_000_000      # jumlah titik yang dibaca per potong (atur sesuai RAM)

# ---------------------------------------------------------------------------
# 3. PARAMETER TAHAP 02 — DTM (permukaan tanah) dan nDSM (tinggi di atas tanah)
# ---------------------------------------------------------------------------
DTM_BLOCK = 5           # zmin diambil per blok 5x5 m dulu (lebih cepat & stabil)
DTM_OPEN = 17           # ukuran jendela "grey opening" dalam sel 5 m (17 x 5 = 85 m).
                        # Harus lebih lebar dari bangunan terbesar supaya atap tidak
                        # dianggap tanah.
DTM_SMOOTH = 7          # perataan akhir DTM (sel 5 m)

# ---------------------------------------------------------------------------
# 4. PARAMETER TAHAP 03 — pencarian kandidat "objek tinggi dan ramping"
# ---------------------------------------------------------------------------
PEAK_WIN = 9            # puncak lokal = sel tertinggi dalam jendela 9x9 m
PEAK_MIN_H = 22.0       # tinggi minimum puncak (m). Turunkan untuk SUTT rendah,
                        # tapi kandidat pohon akan jauh lebih banyak.
RING_IN, RING_OUT = 9, 14   # cincin di sekitar puncak (m) untuk cek isolasi
ISO_RATIO = 0.5         # syarat terisolasi: persentil-75 tinggi di cincin
                        # < ISO_RATIO x tinggi puncak
MIN_CORE_CELLS = 2      # minimal 2 sel tinggi di radius 4 m (buang noise 1 titik)
DEDUP_R = 12.0          # kandidat dalam radius ini dianggap objek yang sama

# ---------------------------------------------------------------------------
# 5. PARAMETER TAHAP 06 — pencarian di sepanjang jalur (opsional)
# ---------------------------------------------------------------------------
CORR_MIN_H = 12.0       # ambang tinggi yang lebih rendah khusus di koridor
CORR_BUFFER = 30.0      # lebar setengah koridor (m)
CORR_MAX_LINK = 2500.0  # dua tower dihubungkan kalau jaraknya < ini (m)

# ---------------------------------------------------------------------------
# 6. PARAMETER TAHAP 07-08 — atribut per tower
# ---------------------------------------------------------------------------
CLIP_R = 25.0           # potongan point cloud per tower: kotak +-25 m
MERGE_R = 20.0          # label tower yang berjarak < 20 m digabung (1 tower)
GROUND_RING = (12, 25)  # tanah = persentil 5 titik pada cincin 12-25 m
TOP_R = 9.0             # puncak = persentil 99.8 titik dalam radius 9 m


# ---------------------------------------------------------------------------
# Fungsi bantu
# ---------------------------------------------------------------------------
def las_path(blok: str) -> Path:
    return DATA_DIR / f"{blok}_Point_Cloud.las"


def out(*parts) -> Path:
    """Path di dalam OUT_DIR; folder induknya otomatis dibuat."""
    p = OUT_DIR.joinpath(*parts)
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def run_qgis(cmd: str) -> None:
    """Jalankan perintah (mis. gdal_translate, ogr2ogr, python) di lingkungan QGIS."""
    # Ditulis ke file .bat sementara supaya tanda kutip path ber-spasi tetap utuh.
    # Catatan: o4w_env.bat mengganti PATH/PYTHONHOME dan folder kerja,
    # jadi semua path di `cmd` harus absolut.
    import tempfile, os
    with tempfile.NamedTemporaryFile("w", suffix=".bat", delete=False) as f:
        f.write(f'@echo off\ncall "{QGIS_ENV_BAT}" >nul\n{cmd}\nexit /b %ERRORLEVEL%\n')
        bat = f.name
    try:
        subprocess.run(["cmd", "/c", bat], check=True)
    finally:
        os.remove(bat)
