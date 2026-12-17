"""
===============================================================================
 DETEKSI TOWER TRANSMISI DARI POINT CLOUD & ORTHOPHOTO DRONE  (SATU FILE)
===============================================================================
Satu script untuk mengolah data dari awal sampai akhir:

  TAHAP 1  Grid 1 m          : ringkas LAS berukuran besar -> zmin, zmax, jumlah titik
  TAHAP 2  DTM & nDSM        : model tanah + tinggi objek di atas tanah
  TAHAP 3  Objek tinggi      : cari "objek" tinggi, ramping, terisolasi
  TAHAP 4  Potongan ortho    : gambar orthophoto tiap objek + lembar mosaik
  TAHAP 5  Label tower       : baca label manual (atau label contoh di script ini)
  TAHAP 6  Potong per tower  : point cloud asli +-25 m per tower -> LAS kecil
  TAHAP 7  Atribut           : lokasi, tinggi, lebar kaki, orientasi + kartu gambar
  TAHAP 8  Ekspor            : CSV, GeoJSON, SHP, KML, peta sebaran
  TAHAP 9  Model kabel       : kabel transmisi 3D terukur dari foto drone (kabel_terukur.py) -> LAS, SHP, KML, DXF

CARA PAKAI
  VS Code : buka file ini, pilih interpreter Python 3.11, klik Run (segitiga kanan atas).
            Atur MULAI_TAHAP di bagian PENGATURAN:
              0 = otomatis: tahap yang hasilnya sudah ada dilewati (paling praktis)
              1 = ulang semua dari awal (baca ulang ~80 GB LAS, lama)
              9 = hanya model kabel
  PowerShell:
  python deteksi_tower_pln.py                 # sesuai MULAI_TAHAP
  python deteksi_tower_pln.py --mulai 5       # lanjut dari tahap 5
  python deteksi_tower_pln.py --blok Blok_E   # hanya satu blok (untuk uji coba)

KEBUTUHAN:
  - Python 3.11 + paket: laspy numpy scipy pandas pyproj matplotlib pillow
      python -m pip install laspy numpy scipy pandas pyproj matplotlib pillow
  - QGIS 3.34 (GDAL-nya dipakai untuk membaca ECW dan membuat SHP/KML)

LABEL MANUAL (tahap 5):
  Point cloud fotogrametri tidak bisa membedakan tower dengan pohon, menara masjid,
  atau menara BTS. Jadi setelah tahap 4, buka lembar mosaik di
  <OUT_DIR>\\mosaik\\*.jpg, lalu isi kolom `label` = pln pada
  <OUT_DIR>\\label\\label_objek.csv untuk objek yang merupakan tower PLN
  (rangka baja abu-abu, 4 kaki, persegi). Jalankan lagi dengan --mulai 5.
  Kalau file label belum diisi, script memakai LABEL_CONTOH (26 tower Tangerang)
  yang sudah dicek secara visual.

Data asli TIDAK pernah diubah: script hanya membaca DATA_DIR dan menulis ke OUT_DIR.
===============================================================================
"""
import os
import sys
import csv
import json
import argparse
import subprocess
import tempfile
from pathlib import Path

# =============================================================================
# 1. PENGATURAN  (ubah di sini saja)
# =============================================================================
DATA_DIR = Path(r"D:\AI TOWER PLN")                 # folder .las dan .ecw asli
OUT_DIR = DATA_DIR / "hasil_olah_data"              # folder hasil
ECW_FILE = DATA_DIR / "Tangerang_Ecw.ecw"
BLOK = ["Blok_A_B", "Blok_C_D", "Blok_E"]           # Blok_F_G rusak, tidak dipakai
EPSG = 23834                                        # DGN95 / Indonesia TM-3 zona 48.2
QGIS_ENV_BAT = r"C:\Program Files\QGIS 3.34.13\bin\o4w_env.bat"

MULAI_TAHAP = 0         # 0 = otomatis (lewati tahap yang hasilnya sudah ada), 1-9 = mulai dari tahap itu

GRID_RES = 1.0          # ukuran sel grid (m)
CHUNK = 15_000_000      # titik per potong saat membaca LAS (atur sesuai RAM)

DTM_BLOCK = 5           # zmin diambil per blok 5 x 5 m
DTM_OPEN = 17           # jendela grey opening (x 5 m = 85 m), > bangunan terbesar
DTM_SMOOTH = 7          # perataan akhir DTM

PEAK_WIN = 9            # puncak lokal dalam jendela 9 x 9 m
PEAK_MIN_H = 22.0       # tinggi minimum puncak (m)
RING_IN, RING_OUT = 9, 14   # cincin uji isolasi (m)
ISO_RATIO = 0.5         # P75 tinggi cincin / tinggi puncak harus < 0.5
MIN_CORE_CELLS = 2      # min. sel tinggi di radius 4 m (buang noise)
DEDUP_R = 12.0          # objek < 12 m dianggap sama

CLIP_R = 25.0           # potongan point cloud per tower: kotak +-25 m
MERGE_R = 20.0          # label < 20 m digabung jadi satu tower
GROUND_RING = (12, 25)  # tanah = persentil 5 titik di cincin 12-25 m
TOP_R = 9.0             # puncak = persentil 99.8 titik dalam radius 9 m

# Label contoh: 27 objek yang dicek visual = tower PLN (2 di antaranya tower yang
# sama, digabung otomatis jadi 26). Format: (blok, x, y, tinggi_puncak_nDSM)
LABEL_CONTOH = [
    ("Blok_A_B", 224679.5, 815515.5, 66.01), ("Blok_A_B", 224419.5, 815444.5, 63.80),
    ("Blok_A_B", 221427.5, 813454.5, 62.56), ("Blok_A_B", 224241.5, 815203.5, 39.54),
    ("Blok_A_B", 223492.5, 814551.5, 38.86), ("Blok_C_D", 216984.5, 811765.5, 37.60),
    ("Blok_A_B", 223108.5, 807794.5, 32.88), ("Blok_A_B", 222514.5, 813058.5, 32.09),
    ("Blok_A_B", 223195.5, 814287.5, 31.55), ("Blok_A_B", 223987.5, 814981.5, 30.43),
    ("Blok_A_B", 221938.5, 812010.5, 29.85), ("Blok_A_B", 221829.5, 811802.5, 24.80),
    ("Blok_C_D", 214599.5, 812378.5, 24.73), ("Blok_A_B", 224335.5, 815698.5, 24.61),
    ("Blok_A_B", 221814.5, 811798.5, 23.40), ("Blok_A_B", 222747.5, 809309.5, 23.30),
    ("Blok_A_B", 222648.5, 813286.5, 23.06), ("Blok_A_B", 221007.5, 811883.5, 36.42),
    ("Blok_C_D", 217112.5, 814044.5, 28.24), ("Blok_C_D", 214804.5, 812464.5, 27.38),
    ("Blok_C_D", 212597.5, 812241.5, 25.89), ("Blok_C_D", 212311.5, 812238.5, 23.53),
    ("Blok_C_D", 215763.5, 813658.5, 22.61), ("Blok_C_D", 213416.5, 812256.5, 22.34),
    ("Blok_C_D", 215897.5, 813173.5, 22.29), ("Blok_C_D", 219949.5, 812450.5, 22.81),
    ("Blok_A_B", 223004.5, 813949.5, 24.88),
]


# =============================================================================
# 2. FUNGSI BANTU
# =============================================================================
def las_path(blok):
    return DATA_DIR / f"{blok}_Point_Cloud.las"


def out(*parts):
    """Path di dalam OUT_DIR; folder induknya otomatis dibuat."""
    p = OUT_DIR.joinpath(*parts)
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def run_qgis(cmd):
    """Jalankan perintah di lingkungan QGIS (punya GDAL + driver ECW).
    Ditulis ke .bat sementara agar path ber-spasi tetap aman. o4w_env.bat
    mengganti folder kerja, jadi semua path di `cmd` harus absolut."""
    with tempfile.NamedTemporaryFile("w", suffix=".bat", delete=False) as f:
        f.write(f'@echo off\ncall "{QGIS_ENV_BAT}" >nul\n{cmd}\nexit /b %ERRORLEVEL%\n')
        bat = f.name
    try:
        subprocess.run(["cmd", "/c", bat], check=True)
    finally:
        os.remove(bat)


def judul(teks):
    print("\n" + "=" * 70 + f"\n {teks}\n" + "=" * 70, flush=True)


# =============================================================================
# TAHAP 1 - GRID 1 m
# File LAS 40 GB tidak muat di RAM, jadi dibaca per potong (chunk) lalu
# diringkas: tiap sel 1 x 1 m menyimpan zmin, zmax, dan jumlah titik.
# =============================================================================
def tahap1_grid(blok):
    import time
    import numpy as np
    import laspy
    with laspy.open(las_path(blok)) as r:
        h = r.header
        x0, y0 = np.floor(h.mins[0]), np.floor(h.mins[1])
        nx = int(np.ceil((h.maxs[0] - x0) / GRID_RES)) + 1
        ny = int(np.ceil((h.maxs[1] - y0) / GRID_RES)) + 1
        print(f"[{blok}] {h.point_count:,} titik, grid {nx} x {ny} sel")
        zmin = np.full(nx * ny, np.inf, np.float32)
        zmax = np.full(nx * ny, -np.inf, np.float32)
        cnt = np.zeros(nx * ny, np.int32)
        t0, done = time.time(), 0
        for pts in r.chunk_iterator(CHUNK):
            x, y = np.asarray(pts.x), np.asarray(pts.y)
            z = np.asarray(pts.z, dtype=np.float32)
            ix = ((x - x0) / GRID_RES).astype(np.int64)
            iy = ((y - y0) / GRID_RES).astype(np.int64)
            ok = (ix >= 0) & (ix < nx) & (iy >= 0) & (iy < ny) & np.isfinite(z)  # titik di luar header dibuang
            ix, iy, z = ix[ok], iy[ok], z[ok]
            idx = iy * nx + ix                       # nomor sel tiap titik
            np.minimum.at(zmin, idx, z)              # .at aman untuk indeks dobel
            np.maximum.at(zmax, idx, z)
            cnt += np.bincount(idx, minlength=nx * ny).astype(np.int32)
            done += len(pts)
            print(f"  {done / h.point_count * 100:5.1f}%  {time.time() - t0:5.0f} s", flush=True)
    np.savez(out("grids", f"{blok}.npz"), zmin=zmin.reshape(ny, nx), zmax=zmax.reshape(ny, nx),
             cnt=cnt.reshape(ny, nx), x0=x0, y0=y0, res=GRID_RES)


# =============================================================================
# TAHAP 2 - DTM (tanah) & nDSM (tinggi objek di atas tanah)
# Grey opening (erosi lalu dilasi) dengan jendela 85 m menghapus semua benda
# yang lebih sempit dari jendela, menyisakan permukaan tanah. nDSM = zmax - DTM.
# =============================================================================
def tahap2_dtm(blok):
    import numpy as np
    from scipy import ndimage as ndi
    g = np.load(out("grids", f"{blok}.npz"))
    zmin, zmax, cnt = g["zmin"], g["zmax"], g["cnt"]
    ny, nx = zmin.shape
    B = DTM_BLOCK
    zm = np.pad(zmin, ((0, (-ny) % B), (0, (-nx) % B)), constant_values=np.inf)
    z5 = zm.reshape(zm.shape[0] // B, B, zm.shape[1] // B, B).min(axis=(1, 3))   # min per 5 m
    idx = ndi.distance_transform_edt(~np.isfinite(z5), return_distances=False, return_indices=True)
    z5 = z5[tuple(idx)]                                                          # isi sel kosong
    dtm5 = ndi.uniform_filter(ndi.grey_opening(z5, size=(DTM_OPEN, DTM_OPEN)), size=DTM_SMOOTH)
    dtm = np.kron(dtm5, np.ones((B, B), np.float32))[:ny, :nx].astype(np.float32)
    ndsm = np.where(cnt > 0, zmax - dtm, 0).astype(np.float32)
    np.save(out("grids", f"{blok}_dtm.npy"), dtm)
    np.save(out("grids", f"{blok}_ndsm.npy"), ndsm)
    print(f"[{blok}] DTM & nDSM selesai (nDSM maks {ndsm.max():.1f} m)")


# =============================================================================
# TAHAP 3 - OBJEK TINGGI
# Tower lattice di point cloud biasanya tampak sebagai "paku" tinggi yang
# sekelilingnya jauh lebih rendah. Pohon/gedung lebar, sekelilingnya ikut tinggi.
# =============================================================================
def tahap3_objek(blok_list):
    import numpy as np
    import pandas as pd
    from scipy import ndimage as ndi
    from scipy.spatial import cKDTree
    semua = []
    for blok in blok_list:
        g = np.load(out("grids", f"{blok}.npz"))
        cnt, zmax = g["cnt"], g["zmax"]          # muat sekali (npz dibaca ulang tiap akses!)
        x0, y0 = float(g["x0"]), float(g["y0"])
        dtm = np.load(out("grids", f"{blok}_dtm.npy"))
        h = np.where(cnt >= 1, np.load(out("grids", f"{blok}_ndsm.npy")), 0).astype(np.float32)
        ny, nx = h.shape
        ys, xs = np.nonzero((h == ndi.maximum_filter(h, size=PEAK_WIN)) & (h > PEAK_MIN_H))  # puncak lokal
        R = RING_OUT
        yy, xx = np.mgrid[-R:R + 1, -R:R + 1]
        rr = np.hypot(yy, xx)
        ring, core = (rr >= RING_IN) & (rr <= RING_OUT), rr <= 4
        n_puncak = 0
        for y, x in zip(ys, xs):
            if y < R or x < R or y >= ny - R or x >= nx - R:
                continue
            win = h[y - R:y + R + 1, x - R:x + R + 1]
            pk = float(h[y, x])
            n_core = int((win[core] > 0.6 * pk).sum())
            if n_core < MIN_CORE_CELLS:                      # noise 1 titik
                continue
            n_puncak += 1
            p75 = float(np.percentile(win[ring], 75))
            if p75 / pk < ISO_RATIO:                         # uji isolasi
                semua.append(dict(blok=blok, x=x0 + x + .5, y=y0 + y + .5, h_peak=pk,
                                  z_top=float(zmax[y, x]), z_ground=float(dtm[y, x]),
                                  ratio=p75 / pk, core_cells=n_core))
        print(f"[{blok}] {n_puncak} puncak tinggi")
    df = pd.DataFrame(semua).sort_values("h_peak", ascending=False).reset_index(drop=True)
    tree = cKDTree(df[["x", "y"]].values)
    keep = np.ones(len(df), bool)
    for i in range(len(df)):                                 # buang duplikat
        if keep[i]:
            for j in tree.query_ball_point(df.loc[i, ["x", "y"]].values, DEDUP_R):
                if j > i:
                    keep[j] = False
    df = df[keep].reset_index(drop=True)
    df.insert(0, "vid", [f"V{i:04d}" for i in range(len(df))])
    df.to_csv(out("objek", "objek_tinggi.csv"), index=False)
    print(f"Total {len(df)} objek tinggi unik -> objek/objek_tinggi.csv")


# =============================================================================
# TAHAP 4 - POTONGAN ORTHOPHOTO + MOSAIK (untuk validasi visual)
# =============================================================================
def worker_chip(csv_path, out_dir, half, res):
    """Berjalan di Python QGIS (osgeo.gdal + driver ECW). Hanya pakai stdlib + gdal."""
    from osgeo import gdal
    gdal.UseExceptions()
    os.makedirs(out_dir, exist_ok=True)
    ds = gdal.Open(str(ECW_FILE))
    for r in csv.DictReader(open(csv_path)):
        x, y = float(r["x"]), float(r["y"])
        name = r["vid"] + (f"_h{float(r['h_peak']):.0f}" if r.get("h_peak") else "")
        gdal.Translate(os.path.join(out_dir, name + ".jpg"), ds, format="JPEG",
                       projWin=[x - half, y + half, x + half, y - half],   # kiri, atas, kanan, bawah
                       xRes=res, yRes=res, bandList=[1, 2, 3], creationOptions=["QUALITY=85"])


def potong_ortho(csv_path, out_dir, half, res):
    run_qgis(f'python "{os.path.abspath(__file__)}" --worker-chip "{csv_path}" "{out_dir}" {half} {res}')


def tahap4_ortho():
    import glob
    import pandas as pd
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.image as mi
    chip_dir = OUT_DIR / "chips" / "objek"
    potong_ortho(out("objek", "objek_tinggi.csv"), chip_dir, 20, 0.12)
    fs = sorted(glob.glob(str(chip_dir / "*.jpg")))
    for k in range(0, len(fs), 64):                       # lembar mosaik 8 x 8
        sub = fs[k:k + 64]
        rows = (len(sub) + 7) // 8
        fig, ax = plt.subplots(rows, 8, figsize=(20.8, rows * 2.6))
        for a in ax.flat:
            a.axis("off")
        for a, f in zip(ax.flat, sub):
            im = mi.imread(f)
            a.imshow(im)
            a.plot(im.shape[1] / 2, im.shape[0] / 2, "r+", ms=8)
            a.set_title(os.path.basename(f)[:-4], fontsize=8)
        plt.tight_layout()
        plt.savefig(out("mosaik", f"objek_{k // 64:02d}.jpg"), dpi=62)
        plt.close()
    lab = out("label", "label_objek.csv")
    if not lab.exists():
        pd.read_csv(out("objek", "objek_tinggi.csv"))[["vid", "blok", "x", "y", "h_peak"]] \
          .assign(label="").to_csv(lab, index=False)
    print(f"{len(fs)} potongan ortho, mosaik di {OUT_DIR / 'mosaik'}, template label: {lab}")


# =============================================================================
# TAHAP 5 - LABEL TOWER
# =============================================================================
def tahap5_label():
    import numpy as np
    import pandas as pd
    lab = out("label", "label_objek.csv")
    df = pd.read_csv(lab) if lab.exists() else pd.DataFrame(columns=["label"])
    df = df[df["label"].astype(str).str.strip().str.lower() == "pln"]
    if df.empty:
        print("Label manual belum diisi -> memakai LABEL_CONTOH (26 tower Tangerang)")
        df = pd.DataFrame(LABEL_CONTOH, columns=["blok", "x", "y", "h_peak"])
    df = df.sort_values("h_peak", ascending=False)
    keep = []
    for _, r in df.iterrows():                          # gabung label yang < MERGE_R m
        if all(np.hypot(r.x - k.x, r.y - k.y) >= MERGE_R for k in keep):
            keep.append(r)
    tw = pd.DataFrame(keep).sort_values("x").reset_index(drop=True)
    tw.insert(0, "id", [f"T{i + 1:02d}" for i in range(len(tw))])
    tw[["id", "blok", "x", "y", "h_peak"]].to_csv(out("tower", "towers.csv"), index=False)
    print(f"{len(tw)} tower")
    return tw


# =============================================================================
# TAHAP 6 - POTONG POINT CLOUD PER TOWER (LAS kecil, bisa dibuka di CloudCompare)
# =============================================================================
def tahap6_potong(tw, blok_list):
    import numpy as np
    import laspy
    for blok in blok_list:
        t = tw[tw.blok == blok].reset_index(drop=True)
        if t.empty:
            continue
        bag = {i: [] for i in range(len(t))}
        with laspy.open(las_path(blok)) as rd:
            hdr = rd.header
            xmin, xmax = t.x.min() - CLIP_R, t.x.max() + CLIP_R
            ymin, ymax = t.y.min() - CLIP_R, t.y.max() + CLIP_R
            for pts in rd.chunk_iterator(CHUNK):
                x, y = np.asarray(pts.x), np.asarray(pts.y)
                m0 = (x > xmin) & (x < xmax) & (y > ymin) & (y < ymax)    # saringan kasar
                if not m0.any():
                    continue
                pts, x, y = pts[m0], x[m0], y[m0]
                for i, r in t.iterrows():
                    m = (np.abs(x - r.x) < CLIP_R) & (np.abs(y - r.y) < CLIP_R)
                    if m.any():
                        bag[i].append(pts[m].array)
        for i, r in t.iterrows():
            if not bag[i]:
                continue
            h = laspy.LasHeader(point_format=hdr.point_format, version=hdr.version)
            h.scales, h.offsets = hdr.scales, hdr.offsets
            for v in hdr.vlrs:                                            # salin info CRS
                h.vlrs.append(v)
            las = laspy.LasData(h)
            las.points = laspy.ScaleAwarePointRecord(np.concatenate(bag[i]), hdr.point_format,
                                                     hdr.scales, hdr.offsets)
            las.write(out("tower", "clips", f"{r.id}.las"))
        print(f"[{blok}] {len(t)} tower dipotong")


# =============================================================================
# TAHAP 7 - ATRIBUT TOWER + KARTU GAMBAR
# =============================================================================
def persegi_minimum(p):
    """Minimum-area rectangle: coba tiap sisi convex hull sebagai sumbu."""
    import numpy as np
    from scipy.spatial import ConvexHull
    hull = p[ConvexHull(p).vertices]
    best = None
    for i in range(len(hull)):
        e = hull[(i + 1) % len(hull)] - hull[i]
        a = np.arctan2(e[1], e[0])
        q = hull @ np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]]).T
        w, l = np.ptp(q[:, 0]), np.ptp(q[:, 1])
        if best is None or w * l < best[0]:
            best = (w * l, min(w, l), np.degrees(a) % 90)
    return best[1], best[2]                       # lebar, sudut


def tahap7_atribut(tw):
    import json
    import numpy as np
    import pandas as pd
    import laspy
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.image as mi
    from pyproj import Transformer
    tw.assign(vid=tw.id)[["vid", "x", "y"]].to_csv(out("tower", "towers_ids.csv"), index=False)
    potong_ortho(out("tower", "towers_ids.csv"), OUT_DIR / "chips" / "tower", 25, 0.06)
    tr = Transformer.from_crs(EPSG, 4326, always_xy=True)
    rows = []
    for _, r in tw.iterrows():
        las = laspy.read(out("tower", "clips", f"{r.id}.las"))
        x, y, z = np.asarray(las.x), np.asarray(las.y), np.asarray(las.z)
        d0 = np.hypot(x - r.x, y - r.y)
        cincin = (d0 > GROUND_RING[0]) & (d0 < GROUND_RING[1])
        zg = float(np.percentile(z[cincin] if cincin.sum() > 100 else z, 5))    # tanah
        hag = z - zg
        atas = (d0 < TOP_R) & (hag > 0.5 * r.h_peak)
        cx, cy = (x[atas].mean(), y[atas].mean()) if atas.sum() > 10 else (r.x, r.y)
        d = np.hypot(x - cx, y - cy)
        ztop = float(np.percentile(z[d < TOP_R], 99.8))                         # puncak
        H = ztop - zg
        m = (d < 8) & (hag > 3) & (hag < 0.35 * H)
        lebar, sudut = persegi_minimum(np.column_stack([x[m], y[m]])) if m.sum() > 20 else (np.nan, np.nan)
        lon, lat = tr.transform(cx, cy)
        kelas = ("sangat tinggi (kemungkinan SUTET 500 kV)" if H >= 55 else
                 "tinggi (kemungkinan SUTT 150 kV)" if H >= 30 else
                 "puncak tidak lengkap di point cloud / SUTT rendah")
        rows.append(dict(id=r.id, blok=r.blok, x_tm3=round(cx, 2), y_tm3=round(cy, 2),
                         lon=round(lon, 7), lat=round(lat, 7), z_tanah=round(zg, 2),
                         z_puncak=round(ztop, 2), tinggi_m=round(H, 1),
                         bentuk="lattice baja 4 kaki (persegi)",
                         lebar_kaki_perkiraan_m=round(lebar, 1), orientasi_deg=round(sudut, 1),
                         kelas_tinggi=kelas,
                         catatan="tinggi kemungkinan kurang (puncak lattice tidak terekam penuh)" if H < 30 else "",
                         n_titik=int((d < TOP_R).sum())))
        # kartu: ortho + tampak samping BT dan US
        fig, ax = plt.subplots(1, 3, figsize=(10, 5))
        ax[0].imshow(mi.imread(OUT_DIR / "chips" / "tower" / f"{r.id}.jpg"))
        ax[0].axis("off")
        ax[0].set_title("Orthophoto 50 x 50 m")
        mm = d < 15
        ymax = max(H + 4, 30)
        for k, (u, lab) in enumerate([(x - cx, "Samping BT"), (y - cy, "Samping US")], 1):
            ax[k].scatter(u[mm], hag[mm], s=0.3, c=hag[mm], cmap="viridis", vmin=0, vmax=ymax, rasterized=True)
            ax[k].axhline(H, color="#E63946", lw=1.5)
            ax[k].set_xlim(-15, 15)
            ax[k].set_ylim(-2, ymax)
            ax[k].set_title(lab)
        fig.suptitle(f"{r.id} | tinggi {H:.1f} m | {lat:.5f}, {lon:.5f}", fontsize=15, weight="bold")
        plt.tight_layout(rect=[0, 0, 1, 0.95])
        plt.savefig(out("kartu", f"{r.id}.png"), dpi=110)
        plt.close()
    df = pd.DataFrame(rows)
    df.to_csv(out("tower_PLN.csv"), index=False)
    fitur = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [q["lon"], q["lat"]]},
              "properties": {k: (None if isinstance(v, float) and np.isnan(v) else v) for k, v in q.items()}}
             for q in df.to_dict("records")]
    json.dump({"type": "FeatureCollection", "features": fitur}, open(out("tower_PLN.geojson"), "w"), indent=1)
    print(df[["id", "blok", "lat", "lon", "tinggi_m"]].to_string(index=False))
    return df


# =============================================================================
# TAHAP 8 - EKSPOR GIS (SHP, KML) + PETA SEBARAN
# =============================================================================
def tahap8_ekspor():
    import numpy as np
    import pandas as pd
    from PIL import Image
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    o = OUT_DIR
    run_qgis(f'cd /d "{o}" && ogr2ogr -overwrite -f "ESRI Shapefile" tower_PLN_TM3.shp tower_PLN.geojson '
             f'-t_srs EPSG:{EPSG} -lco ENCODING=UTF-8 && ogr2ogr -overwrite -f KML tower_PLN.kml tower_PLN.geojson')
    ortho = out("ortho_5m.tif")
    if not ortho.exists():
        run_qgis(f'gdal_translate -q -of GTiff -tr 5 5 -b 1 -b 2 -b 3 "{ECW_FILE}" "{ortho}" && '
                 f'gdalinfo "{ortho}" > "{ortho}.info.txt"')
    info = open(f"{ortho}.info.txt").read()
    ox, oy = [float(v) for v in info.split("Origin = (")[1].split(")")[0].split(",")]
    im = np.array(Image.open(ortho))
    df = pd.read_csv(o / "tower_PLN.csv")
    warna = np.where(df.tinggi_m >= 55, "red", np.where(df.tinggi_m >= 30, "orange", "yellow"))
    plt.figure(figsize=(26, 12))
    plt.imshow(im, extent=[ox, ox + im.shape[1] * 5, oy - im.shape[0] * 5, oy])
    plt.scatter(df.x_tm3, df.y_tm3, s=90, c=warna, edgecolors="k")
    for _, q in df.iterrows():
        plt.text(q.x_tm3 + 80, q.y_tm3 + 40, f"{q.id} ({q.tinggi_m:.0f} m)", color="white", fontsize=10,
                 weight="bold", bbox=dict(facecolor="black", alpha=.5, pad=1))
    plt.title("Tower PLN terdeteksi (merah >=55 m, oranye 30-55 m, kuning <30 m)")
    plt.savefig(o / "peta_tower_PLN.jpg", dpi=70, bbox_inches="tight")
    print(f"Selesai. Hasil di {o}")


# =============================================================================
# TAHAP 9 - MODEL KABEL TRANSMISI (PERKIRAAN)
# =============================================================================
# Fotogrametri hampir tidak merekam kabel, jadi kabel DIMODELKAN (catenary)
# antar tower berurutan memakai geometri tower standar (ASUMSI, ubah di bawah).
# Urutan tower per jalur ditulis ke <OUT_DIR>\kabel\jalur_kabel.csv: file itu
# boleh diedit lalu jalankan lagi (tahap 9 saja: MULAI_TAHAP = 9).
# -----------------------------------------------------------------------------
# 9a. PENGATURAN KABEL
# =============================================================================
TOWER_CSV = OUT_DIR / "tower_PLN.csv"                     # hasil tahap 8
GRID_DIR = OUT_DIR / "grids"                              # grid 1 m (zmax) + DTM (tahap 1-2)
CLIP_DIR = OUT_DIR / "tower" / "clips"                    # LAS per tower (sumber info CRS)
ORTHO_5M = OUT_DIR / "ortho_5m.tif"
KABEL_DIR = OUT_DIR / "kabel"                             # hasil model kabel

# Tower yang TIDAK terdeteksi otomatis (puncaknya tidak terekam point cloud),
# tetapi terlihat jelas di orthophoto tepat di jalur. Koordinat dibaca dari ortho
# (perkiraan +- 3 m). Tinggi diasumsikan = tinggi standar tipe jalurnya.
TOWER_TAMBAHAN = [
    # id,    x_tm3,     y_tm3,     keyakinan, catatan
    ("TB01", 222142.0, 812377.0, "tinggi", "lattice terlihat di ortho, 1/3 bentang T14-T15"),
    ("TB02", 222296.0, 812661.0, "rendah", "lattice samar di ortho, 2/3 bentang T14-T15"),
    ("TB03", 222816.0, 813601.0, "tinggi", "lattice berpagar di ortho, tengah T16-T18"),
    ("TB04", 223778.0, 814801.0, "tinggi", "lattice terlihat di ortho, antara T21-T22"),
    ("TB05", 224308.0, 815438.0, "tinggi", "tower besar terlihat di ortho, antara T23-T24"),
    ("TB06", 222841.0, 808943.0, "tinggi", "lattice terlihat di ortho, jalur T17-T19"),
    ("TB07", 222935.0, 808554.0, "tinggi", "lattice terlihat di ortho, jalur T17-T19"),
    ("TB08", 223040.0, 808116.0, "sedang", "lattice terlihat di ortho, jalur T17-T19"),
]

# Urutan tower per jalur (perkiraan dari kelurusan jalur + cek ortho).
JALUR = [
    # jalur, tipe,      keyakinan, urutan tower
    ("A", "SUTT150", "sedang", "T13 T14 TB01 TB02 T15 T16 TB03 T18 T20 T21 TB04 T22 T23 TB05 T24"),
    ("B", "SUTET500", "sedang", "T25 T26"),
    ("C", "SUTT150", "rendah", "T01 T02 T03 T04 T05"),
    ("D", "SUTT150", "sedang", "T17 TB06 TB07 TB08 T19"),
]

# Geometri tower standar (ASUMSI). Tinggi lengan diukur turun dari puncak.
TIPE = {
    "SUTT150": dict(
        tinggi_standar=42.0,             # dipakai kalau tinggi terukur lebih rendah (puncak tak terekam)
        gsw=[(0.0, 0.0)],                # (turun dari puncak, offset samping) kawat tanah
        lengan=[(6.0, 4.0), (11.0, 4.8), (16.0, 4.0)],   # (turun dari puncak, setengah lebar lengan)
        isolator=1.8,                    # panjang isolator gantung (m)
        a_konduktor=2200.0,              # parameter catenary konduktor (m)
        a_gsw=2600.0,
    ),
    "SUTET500": dict(
        tinggi_standar=60.0,
        gsw=[(0.0, -6.0), (0.0, 6.0)],
        lengan=[(10.0, 11.0), (20.0, 13.0), (30.0, 11.0)],
        isolator=4.5,
        a_konduktor=2000.0,
        a_gsw=2400.0,
    ),
}
LANGKAH = 1.0     # jarak sampel titik kabel (m)
BENTANG_MAKS = 600.0   # bentang lebih panjang dari ini tidak dimodelkan (kemungkinan ada tower tak terdeteksi)


# =============================================================================
# 9b. FUNGSI BANTU KABEL
# =============================================================================
class Grid:
    """Membaca grid 1 m (zmax) dan DTM semua blok. Baris 0 = y terkecil."""
    def __init__(self):
        self.g = []
        for b in BLOK:
            z = np.load(GRID_DIR / f"{b}.npz")
            self.g.append(dict(x0=float(z["x0"]), y0=float(z["y0"]), res=float(z["res"]),
                               zmax=z["zmax"], cnt=z["cnt"],
                               dtm=np.load(GRID_DIR / f"{b}_dtm.npy", mmap_mode="r")))

    def ambil(self, x, y):
        """zmax, dtm, ada_titik untuk array x, y (NaN kalau di luar data)."""
        x, y = np.atleast_1d(x), np.atleast_1d(y)
        zmax = np.full(x.shape, np.nan); dtm = np.full(x.shape, np.nan)
        ada = np.zeros(x.shape, bool)
        for g in self.g:
            c = np.floor((x - g["x0"]) / g["res"]).astype(int)
            r = np.floor((y - g["y0"]) / g["res"]).astype(int)
            ok = (~ada) & (c >= 0) & (r >= 0) & (r < g["cnt"].shape[0]) & (c < g["cnt"].shape[1])
            ok[ok] &= g["cnt"][r[ok], c[ok]] > 0
            zmax[ok] = g["zmax"][r[ok], c[ok]]
            dtm[ok] = g["dtm"][r[ok], c[ok]]
            ada |= ok
        return zmax, dtm, ada

    def tanah(self, x, y, rad=6):
        """Tinggi tanah (median DTM) di sekitar satu titik."""
        dx, dy = np.meshgrid(np.arange(-rad, rad + 1), np.arange(-rad, rad + 1))
        _, d, ok = self.ambil(x + dx.ravel(), y + dy.ravel())
        return float(np.nanmedian(d[ok])) if ok.any() else np.nan

    def puncak(self, x, y, rad=8):
        """nDSM maksimum di sekitar titik (untuk info tower tambahan)."""
        dx, dy = np.meshgrid(np.arange(-rad, rad + 1), np.arange(-rad, rad + 1))
        z, d, ok = self.ambil(x + dx.ravel(), y + dy.ravel())
        return float(np.nanmax(z[ok] - d[ok])) if ok.any() else np.nan


def catenary(p1, p2, a, n_langkah):
    """Titik-titik kabel catenary dari p1 ke p2 (x, y, z). a = T/w."""
    p1, p2 = np.asarray(p1, float), np.asarray(p2, float)
    L = np.hypot(*(p2[:2] - p1[:2]))
    h = p2[2] - p1[2]
    # posisi titik terendah s0 (dihitung dari p1) supaya kurva melewati kedua ujung
    s0 = L / 2 - a * np.arcsinh(h / (2 * a * np.sinh(L / (2 * a))))
    s = np.linspace(0, L, max(int(L / n_langkah) + 1, 2))
    z = p1[2] + a * (np.cosh((s - s0) / a) - np.cosh(s0 / a))
    t = s / L
    x = p1[0] + (p2[0] - p1[0]) * t
    y = p1[1] + (p2[1] - p1[1]) * t
    # andongan (sag) = jarak vertikal terbesar antara tali lurus dan kurva
    tali = p1[2] + h * t
    return np.c_[x, y, z], float(np.max(tali - z)), s


# =============================================================================
# 9c. SUSUN TOWER + TITIK GANTUNG
# =============================================================================
def siapkan_tower(grid):
    t = pd.read_csv(TOWER_CSV)
    t = t[["id", "x_tm3", "y_tm3", "z_tanah", "z_puncak", "tinggi_m"]].copy()
    t["sumber"] = "deteksi point cloud"
    t["keyakinan"] = "tinggi"
    rows = []
    for tid, x, y, yakin, cat in TOWER_TAMBAHAN:
        zt = grid.tanah(x, y)
        rows.append(dict(id=tid, x_tm3=x, y_tm3=y, z_tanah=round(zt, 2), z_puncak=np.nan,
                         tinggi_m=np.nan, sumber="tambahan dari ortho: " + cat, keyakinan=yakin,
                         ndsm_maks=round(grid.puncak(x, y), 1)))
    t = pd.concat([t, pd.DataFrame(rows)], ignore_index=True)
    return t.set_index("id")


def titik_gantung(tw, jalur_df):
    """Untuk tiap jalur: daftar tower berurutan + koordinat 3D titik gantung."""
    hasil = []
    for _, j in jalur_df.iterrows():
        ids = j.urutan.split()
        tp = TIPE[j.tipe]
        P = tw.loc[ids, ["x_tm3", "y_tm3"]].values
        for k, tid in enumerate(ids):
            # arah jalur di tower = rata-rata arah bentang masuk & keluar
            d = np.zeros(2)
            if k > 0:
                v = P[k] - P[k - 1]; d += v / np.linalg.norm(v)
            if k < len(ids) - 1:
                v = P[k + 1] - P[k]; d += v / np.linalg.norm(v)
            d /= np.linalg.norm(d)
            n = np.array([-d[1], d[0]])                  # arah lengan (tegak lurus jalur)
            r = tw.loc[tid]
            h_ukur = r.tinggi_m if pd.notna(r.tinggi_m) else 0.0
            H = max(h_ukur, tp["tinggi_standar"])        # puncak tak lengkap -> pakai standar
            zp = r.z_tanah + H
            g = dict(jalur=j.jalur, urut=k, id=tid, x=P[k, 0], y=P[k, 1], z_tanah=r.z_tanah,
                     tinggi_model=H, tinggi_terukur=r.tinggi_m, arah_deg=np.degrees(np.arctan2(d[1], d[0])))
            # kawat tanah
            for m, (turun, off) in enumerate(tp["gsw"]):
                hasil.append(dict(g, kabel=f"GSW{m + 1}", jenis="kawat tanah",
                                  px=P[k, 0] + n[0] * off, py=P[k, 1] + n[1] * off, pz=zp - turun))
            # konduktor: 2 sirkit (kiri/kanan) x 3 fasa (atas/tengah/bawah)
            for sisi, tanda in (("kiri", 1), ("kanan", -1)):
                for m, (turun, lebar) in enumerate(tp["lengan"]):
                    hasil.append(dict(g, kabel=f"{sisi}_fasa{m + 1}", jenis="konduktor",
                                      px=P[k, 0] + n[0] * lebar * tanda, py=P[k, 1] + n[1] * lebar * tanda,
                                      pz=zp - turun - tp["isolator"]))
    return pd.DataFrame(hasil)


# =============================================================================
# 9d. BUAT KABEL + CEK KE POINT CLOUD
# =============================================================================
def buat_kabel(gantung, jalur_df, grid):
    kabel, bentang = [], []
    for _, j in jalur_df.iterrows():
        tp = TIPE[j.tipe]
        gj = gantung[gantung.jalur == j.jalur]
        ids = j.urutan.split()
        for k in range(len(ids) - 1):
            a1, a2 = gj[gj.id == ids[k]].set_index("kabel"), gj[gj.id == ids[k + 1]].set_index("kabel")
            info = dict(jalur=j.jalur, dari=ids[k], ke=ids[k + 1])
            L = np.hypot(*(a2.iloc[0][["x", "y"]].values - a1.iloc[0][["x", "y"]].values))
            if L > BENTANG_MAKS:
                bentang.append(dict(info, panjang_m=round(L, 1), status="tidak dimodelkan: bentang terlalu "
                                    "panjang, kemungkinan ada tower tak terdeteksi atau bukan satu jalur"))
                continue
            terendah, sag_k, sag_g = np.inf, 0, 0
            for nama in a1.index:
                a = tp["a_gsw"] if a1.loc[nama, "jenis"] == "kawat tanah" else tp["a_konduktor"]
                p1 = a1.loc[nama, ["px", "py", "pz"]].values
                p2 = a2.loc[nama, ["px", "py", "pz"]].values
                pts, sag, s = catenary(p1, p2, a, LANGKAH)
                zmax, dtm, ada = grid.ambil(pts[:, 0], pts[:, 1])
                # jarak bebas kabel ke permukaan (atap/pohon), abaikan 15 m dekat tower
                jauh = ada & (s > 15) & (s < s[-1] - 15)
                if a1.loc[nama, "jenis"] == "konduktor":
                    sag_k = max(sag_k, sag)
                    if jauh.any():
                        terendah = min(terendah, float(np.min(pts[jauh, 2] - zmax[jauh])))
                else:
                    sag_g = max(sag_g, sag)
                kabel.append(dict(info, kabel=nama, jenis=a1.loc[nama, "jenis"], titik=pts,
                                  dtm=dtm, sag=sag))
            jb = round(terendah, 1) if np.isfinite(terendah) else np.nan
            bentang.append(dict(info, panjang_m=round(L, 1), sag_konduktor_m=round(sag_k, 2),
                                sag_gsw_m=round(sag_g, 2), jarak_bebas_min_m=jb,
                                status="dimodelkan" + (" (jarak bebas < 3 m: cek tinggi tower/andongan asli)"
                                                       if jb < 3 else "")))
    return kabel, pd.DataFrame(bentang)


# =============================================================================
# 9e. EKSPOR KABEL
# =============================================================================
def ekspor_las(kabel, path):
    import laspy
    P = np.vstack([k["titik"] for k in kabel])
    kelas = np.concatenate([np.full(len(k["titik"]), 13 if k["jenis"] == "kawat tanah" else 14, np.uint8)
                            for k in kabel])
    src = laspy.open(sorted(CLIP_DIR.glob("*.las"))[0]).header
    h = laspy.LasHeader(point_format=0, version="1.2")
    h.scales, h.offsets = src.scales, src.offsets
    for v in src.vlrs:                                  # salin info CRS (GeoKeys)
        h.vlrs.append(v)
    las = laspy.LasData(h)
    las.x, las.y, las.z = P[:, 0], P[:, 1], P[:, 2]
    las.classification = kelas
    las.write(path)


def ekspor_geojson(kabel, path):
    f = []
    for k in kabel:
        xyz = k["titik"][::5]
        if len(xyz) < 2 or not np.allclose(xyz[-1], k["titik"][-1]):
            xyz = np.vstack([xyz, k["titik"][-1]])
        f.append(dict(type="Feature", properties=dict(jalur=k["jalur"], dari=k["dari"], ke=k["ke"],
                                                      kabel=k["kabel"], jenis=k["jenis"], sag_m=round(k["sag"], 2)),
                      geometry=dict(type="LineString", coordinates=np.round(xyz, 2).tolist())))
    json.dump(dict(type="FeatureCollection", features=f,
                   crs=dict(type="name", properties=dict(name=f"urn:ogc:def:crs:EPSG::{EPSG}"))),
              open(path, "w"))


def ekspor_kml(kabel, tw, path):
    """KML 3D: ketinggian = tinggi kabel di atas tanah DTM (relativeToGround)."""
    from pyproj import Transformer
    tr = Transformer.from_crs(EPSG, 4326, always_xy=True)
    warna = {"kawat tanah": "ff00ffff", "konduktor": "ff0000ff"}
    baris = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>Model kabel transmisi (perkiraan)</name>']
    for jn, st in warna.items():
        baris.append(f'<Style id="{jn.replace(" ", "_")}"><LineStyle><color>{st}</color><width>2</width></LineStyle></Style>')
    for k in kabel:
        p = k["titik"][::5]
        d = k["dtm"][::5]
        if not np.allclose(p[-1], k["titik"][-1]):
            p = np.vstack([p, k["titik"][-1]]); d = np.r_[d, k["dtm"][-1]]
        d = pd.Series(d).interpolate().bfill().ffill().values
        lon, lat = tr.transform(p[:, 0], p[:, 1])
        alt = p[:, 2] - d
        koord = " ".join(f"{a:.7f},{b:.7f},{c:.1f}" for a, b, c in zip(lon, lat, alt))
        baris.append(f'<Placemark><name>{k["jalur"]} {k["dari"]}-{k["ke"]} {k["kabel"]}</name>'
                   f'<styleUrl>#{k["jenis"].replace(" ", "_")}</styleUrl><LineString><altitudeMode>relativeToGround</altitudeMode>'
                   f'<coordinates>{koord}</coordinates></LineString></Placemark>')
    for tid, r in tw.iterrows():
        lon, lat = tr.transform(r.x, r.y)
        baris.append(f'<Placemark><name>{tid}</name><Point><coordinates>{lon:.7f},{lat:.7f},0</coordinates></Point></Placemark>')
    baris.append("</Document></kml>")
    open(path, "w", encoding="utf-8").write("\n".join(baris))


def ekspor_dxf(kabel, gantung, path):
    """DXF R12: polyline 3D per kabel, layer per jenis; tower sebagai garis vertikal."""
    L = ["0", "SECTION", "2", "ENTITIES"]
    for k in kabel:
        lay = ("KAWAT_TANAH" if k["jenis"] == "kawat tanah" else "KONDUKTOR") + "_" + k["jalur"]
        L += ["0", "POLYLINE", "8", lay, "66", "1", "70", "8"]
        for x, y, z in k["titik"][::2]:
            L += ["0", "VERTEX", "8", lay, "10", f"{x:.3f}", "20", f"{y:.3f}", "30", f"{z:.3f}", "70", "32"]
        x, y, z = k["titik"][-1]
        L += ["0", "VERTEX", "8", lay, "10", f"{x:.3f}", "20", f"{y:.3f}", "30", f"{z:.3f}", "70", "32"]
        L += ["0", "SEQEND"]
    for _, r in gantung.drop_duplicates("id").iterrows():
        L += ["0", "LINE", "8", "TOWER", "10", f"{r.x:.3f}", "20", f"{r.y:.3f}", "30", f"{r.z_tanah:.3f}",
              "11", f"{r.x:.3f}", "21", f"{r.y:.3f}", "31", f"{r.z_tanah + r.tinggi_model:.3f}"]
        L += ["0", "TEXT", "8", "TOWER", "10", f"{r.x + 3:.3f}", "20", f"{r.y:.3f}",
              "30", f"{r.z_tanah + r.tinggi_model:.3f}", "40", "4", "1", r.id]
    L += ["0", "ENDSEC", "0", "EOF"]
    open(path, "w").write("\n".join(L))


# =============================================================================
# 9f. GAMBAR: PETA + PROFIL MEMANJANG
# =============================================================================
def gambar(kabel, gantung, tw, jalur_df, grid):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    warna_j = {"A": "#00e5ff", "B": "#ff3b30", "C": "#ffd60a", "D": "#34c759"}

    # --- peta sebaran ---
    info = open(f"{ORTHO_5M}.info.txt").read()
    ox, oy = [float(v) for v in info.split("Origin = (")[1].split(")")[0].split(",")]
    im = np.array(Image.open(ORTHO_5M))
    xs, ys = tw.x_tm3, tw.y_tm3
    fig, ax = plt.subplots(figsize=(18, 13))
    ax.imshow(im, extent=[ox, ox + im.shape[1] * 5, oy - im.shape[0] * 5, oy])
    for k in kabel:
        if k["kabel"] in ("GSW1",):
            ax.plot(k["titik"][:, 0], k["titik"][:, 1], color=warna_j.get(k["jalur"], "w"), lw=2.2)
    det = tw[tw.sumber == "deteksi point cloud"]
    tam = tw[tw.sumber != "deteksi point cloud"]
    ax.scatter(det.x_tm3, det.y_tm3, s=60, c="white", edgecolors="k", zorder=5, label="tower terdeteksi")
    ax.scatter(tam.x_tm3, tam.y_tm3, s=70, c="magenta", marker="s", edgecolors="k", zorder=5,
               label="tower tambahan (dari ortho)")
    for tid, r in tw.iterrows():
        ax.text(r.x_tm3 + 60, r.y_tm3 + 30, tid, color="white", fontsize=8, weight="bold",
                bbox=dict(facecolor="black", alpha=.5, pad=1))
    for j, c in warna_j.items():
        ax.plot([], [], color=c, lw=3, label=f"jalur {j}")
    ax.set_xlim(xs.min() - 800, xs.max() + 800); ax.set_ylim(ys.min() - 600, ys.max() + 600)
    ax.legend(loc="lower left", fontsize=11)
    ax.set_title("Model kabel transmisi (perkiraan) - DGN95 TM-3 48.2", fontsize=14)
    fig.savefig(KABEL_DIR / "peta_kabel.jpg", dpi=80, bbox_inches="tight"); plt.close(fig)

    # --- profil memanjang per jalur ---
    for _, j in jalur_df.iterrows():
        ids = j.urutan.split()
        P = tw.loc[ids, ["x_tm3", "y_tm3"]].values
        seg = np.hypot(*np.diff(P, axis=0).T); cum = np.r_[0, np.cumsum(seg)]
        fig, ax = plt.subplots(figsize=(max(12, cum[-1] / 180), 5.5))
        # permukaan (zmax) dan tanah (DTM) di sepanjang sumbu jalur
        s_all, zs, zd = [], [], []
        for k in range(len(ids) - 1):
            n = int(seg[k]) + 1
            t = np.linspace(0, 1, n)
            x = P[k, 0] + (P[k + 1, 0] - P[k, 0]) * t; y = P[k, 1] + (P[k + 1, 1] - P[k, 1]) * t
            zm, dt, _ = grid.ambil(x, y)
            s_all.append(cum[k] + t * seg[k]); zs.append(zm); zd.append(dt)
        s_all, zs, zd = np.concatenate(s_all), np.concatenate(zs), np.concatenate(zd)
        ax.fill_between(s_all, zd, zs, color="#bbbbbb", lw=0, label="bangunan/pohon (point cloud)")
        ax.plot(s_all, zd, color="saddlebrown", lw=1, label="tanah (DTM)")
        for k in [q for q in kabel if q["jalur"] == j.jalur]:
            i = ids.index(k["dari"])
            s = cum[i] + np.hypot(k["titik"][:, 0] - P[i, 0], k["titik"][:, 1] - P[i, 1])
            c = "goldenrod" if k["jenis"] == "kawat tanah" else ("red" if "kiri" in k["kabel"] else "blue")
            ax.plot(s, k["titik"][:, 2], color=c, lw=0.8)
        for i, tid in enumerate(ids):
            r = gantung[(gantung.jalur == j.jalur) & (gantung.id == tid)].iloc[0]
            ax.plot([cum[i], cum[i]], [r.z_tanah, r.z_tanah + r.tinggi_model], color="k", lw=2)
            ax.text(cum[i], r.z_tanah + r.tinggi_model + 2, tid, ha="center", fontsize=8,
                    color="magenta" if tid.startswith("TB") else "k")
        ax.plot([], [], color="red", label="konduktor sirkit kiri"); ax.plot([], [], color="blue", label="konduktor sirkit kanan")
        ax.plot([], [], color="goldenrod", label="kawat tanah")
        ax.set_xlabel("jarak sepanjang jalur (m)"); ax.set_ylabel("Z (m)")
        ax.set_title(f"Profil jalur {j.jalur} ({j.tipe}, keyakinan urutan: {j.keyakinan}) - model perkiraan")
        ax.legend(fontsize=8, loc="upper left", bbox_to_anchor=(1.0, 1.0)); ax.grid(alpha=.3)
        fig.savefig(KABEL_DIR / f"profil_jalur_{j.jalur}.png", dpi=90, bbox_inches="tight"); plt.close(fig)

    # --- tampilan 3D jalur A ---
    from mpl_toolkits.mplot3d import Axes3D  # noqa: F401
    fig = plt.figure(figsize=(14, 9)); ax = fig.add_subplot(111, projection="3d")
    for k in [q for q in kabel if q["jalur"] == "A"]:
        c = "goldenrod" if k["jenis"] == "kawat tanah" else ("red" if "kiri" in k["kabel"] else "blue")
        ax.plot(k["titik"][:, 0], k["titik"][:, 1], k["titik"][:, 2], color=c, lw=0.7)
    for _, r in gantung[gantung.jalur == "A"].drop_duplicates("id").iterrows():
        ax.plot([r.x, r.x], [r.y, r.y], [r.z_tanah, r.z_tanah + r.tinggi_model], color="k", lw=2)
    ax.set_box_aspect((1, 1, 0.15)); ax.set_title("Jalur A - model 3D kabel (perkiraan)")
    fig.savefig(KABEL_DIR / "kabel_3d_jalur_A.png", dpi=90, bbox_inches="tight"); plt.close(fig)



def tahap9_kabel():
    # Kalau ada data kabel hasil ukur foto drone, pakai itu. Model geometri standar di bawah hanya cadangan.
    if (DATA_DIR / "data_kabel_terukur" / "simpul.csv").exists():
        sys.path.insert(0, str(DATA_DIR))
        import kabel_terukur
        kabel_terukur.jalankan(OUT_DIR, BLOK)
        return
    global np, pd
    import numpy as np
    import pandas as pd
    KABEL_DIR.mkdir(parents=True, exist_ok=True)
    grid = Grid()
    tw = siapkan_tower(grid)

    # file jalur: kalau sudah ada (mungkin sudah diedit), pakai itu
    f_jalur = KABEL_DIR / "jalur_kabel.csv"
    if not f_jalur.exists():
        pd.DataFrame(JALUR, columns=["jalur", "tipe", "keyakinan", "urutan"]).to_csv(f_jalur, index=False)
    jalur_df = pd.read_csv(f_jalur)

    gantung = titik_gantung(tw, jalur_df)
    kabel, bentang = buat_kabel(gantung, jalur_df, grid)

    tw_out = tw.reset_index()
    jl = {t: r.jalur for _, r in jalur_df.iterrows() for t in r.urutan.split()}
    tw_out["jalur"] = tw_out.id.map(jl).fillna("-")
    hm = gantung.drop_duplicates("id").set_index("id").tinggi_model
    tw_out["tinggi_model_m"] = tw_out.id.map(hm)
    tw_out.to_csv(KABEL_DIR / "tower_jalur.csv", index=False)
    gantung.drop(columns=["urut"]).round(2).to_csv(KABEL_DIR / "titik_gantung.csv", index=False)
    bentang.to_csv(KABEL_DIR / "bentang_kabel.csv", index=False)

    ekspor_las(kabel, KABEL_DIR / "kabel_model.las")
    ekspor_geojson(kabel, KABEL_DIR / "kabel_model.geojson")
    run_qgis(f'cd /d "{KABEL_DIR}" && ogr2ogr -overwrite -f "ESRI Shapefile" kabel_model_TM3.shp kabel_model.geojson '
             f'-a_srs EPSG:{EPSG} -dim XYZ -lco ENCODING=UTF-8')
    ekspor_kml(kabel, gantung.drop_duplicates("id").set_index("id"), KABEL_DIR / "kabel_model_3D.kml")
    ekspor_dxf(kabel, gantung, KABEL_DIR / "kabel_model_3D.dxf")
    gambar(kabel, gantung, tw[tw.index.isin(jl.keys()) | (tw.sumber == "deteksi point cloud")], jalur_df, grid)

    print(bentang.to_string())
    print(f"\n{len(kabel)} kabel, {len(bentang)} bentang. Hasil di {KABEL_DIR}")




# =============================================================================
# PROGRAM UTAMA
# =============================================================================
def main():
    ap = argparse.ArgumentParser(description="Deteksi tower transmisi + model kabel dari data drone")
    ap.add_argument("--mulai", type=int, default=MULAI_TAHAP,
                    help="0 = otomatis, 1-9 = mulai dari tahap ke-N")
    ap.add_argument("--blok", nargs="*", default=BLOK, help="blok yang diproses")
    a = ap.parse_args()
    auto = a.mulai == 0
    m = 1 if auto else a.mulai

    def perlu(tahap, sudah_ada):
        """Tahap dijalankan kalau: mode manual & tahap >= mulai, atau mode otomatis & hasil belum ada."""
        return (not auto and m <= tahap) or (auto and not sudah_ada)

    if perlu(1, all((OUT_DIR / "grids" / f"{b}.npz").exists() for b in a.blok)):
        judul("TAHAP 1  Grid 1 m")
        for b in a.blok:
            if auto and (OUT_DIR / "grids" / f"{b}.npz").exists():
                continue
            tahap1_grid(b)
    if perlu(2, all((OUT_DIR / "grids" / f"{b}_ndsm.npy").exists() for b in a.blok)):
        judul("TAHAP 2  DTM & nDSM")
        for b in a.blok:
            tahap2_dtm(b)
    if perlu(3, (OUT_DIR / "objek" / "objek_tinggi.csv").exists()):
        judul("TAHAP 3  Objek tinggi")
        tahap3_objek(a.blok)
    if perlu(4, (OUT_DIR / "label" / "label_objek.csv").exists()):
        judul("TAHAP 4  Potongan orthophoto & mosaik")
        tahap4_ortho()
    if auto or m <= 8:
        judul("TAHAP 5  Label tower")
        tw = tahap5_label()
        klip = OUT_DIR / "tower" / "clips"
        if perlu(6, all((klip / f"{t}.las").exists() for t in tw.id)):
            judul("TAHAP 6  Potong point cloud per tower")
            tahap6_potong(tw, a.blok)
        judul("TAHAP 7  Atribut tower")
        tahap7_atribut(tw)
        judul("TAHAP 8  Ekspor GIS & peta")
        tahap8_ekspor()
    judul("TAHAP 9  Model kabel transmisi")
    tahap9_kabel()


if __name__ == "__main__":
    if "--worker-chip" in sys.argv:              # dipanggil dari dalam lingkungan QGIS
        w = sys.argv[sys.argv.index("--worker-chip") + 1:]
        worker_chip(w[0], w[1], float(w[2]), float(w[3]))
    else:
        main()
