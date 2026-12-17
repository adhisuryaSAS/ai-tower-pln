"""
TAHAP 04 — Potong orthomosaic (ECW) di sekitar setiap kandidat -> gambar JPG kecil.

Gunanya untuk VERIFIKASI VISUAL: dari atas, tower PLN terlihat jelas sebagai
rangka besi abu-abu berkaki 4 (persegi), sedangkan menara BTS biasanya segitiga
merah-putih, pohon hijau bulat, dsb.

ECW hanya bisa dibaca GDAL milik QGIS, jadi script ini memanggil dirinya sendiri
di lingkungan Python QGIS (mode --worker).

Jalankan:
  python src\\s04_chip_ortho.py                       (default: semua_kandidat.csv)
  python src\\s04_chip_ortho.py <csv> <folder_out> <setengah_lebar_m> <resolusi_m>
CSV wajib punya kolom: vid, x, y  (h_peak opsional, ikut ditulis di nama file)
"""
import sys
import csv
import os


def worker(csv_path, out_dir, half, res):
    # --- bagian ini berjalan di Python QGIS (punya osgeo.gdal + driver ECW) ---
    from osgeo import gdal
    import config as C
    gdal.UseExceptions()
    os.makedirs(out_dir, exist_ok=True)
    ds = gdal.Open(str(C.ECW_FILE))
    n = 0
    for r in csv.DictReader(open(csv_path)):
        x, y = float(r["x"]), float(r["y"])
        name = r["vid"] + (f"_h{float(r['h_peak']):.0f}" if r.get("h_peak") else "")
        # projWin = [kiri, atas, kanan, bawah] dalam koordinat peta
        gdal.Translate(os.path.join(out_dir, name + ".jpg"), ds, format="JPEG",
                       projWin=[x - half, y + half, x + half, y - half],
                       xRes=res, yRes=res, bandList=[1, 2, 3],
                       creationOptions=["QUALITY=85"])
        n += 1
    print(f"{n} potongan ortho -> {out_dir}")


if __name__ == "__main__":
    if "--worker" in sys.argv:
        a = sys.argv[sys.argv.index("--worker") + 1:]
        worker(a[0], a[1], float(a[2]), float(a[3]))
    else:
        import config as C
        csv_path = sys.argv[1] if len(sys.argv) > 1 else str(C.out("kandidat", "semua_kandidat.csv"))
        out_dir = sys.argv[2] if len(sys.argv) > 2 else str(C.out("chips", "kandidat", "x").parent)
        half = sys.argv[3] if len(sys.argv) > 3 else "20"
        res = sys.argv[4] if len(sys.argv) > 4 else "0.12"
        here = os.path.dirname(os.path.abspath(__file__))
        # PYTHONPATH supaya Python QGIS bisa `import config`
        C.run_qgis(f'set PYTHONPATH={here} && python "{os.path.abspath(__file__)}" '
                   f'--worker "{csv_path}" "{out_dir}" {half} {res}')
