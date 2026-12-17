# -*- coding: utf-8 -*-
"""
MODEL KABEL TRANSMISI (PERKIRAAN) DARI TOWER HASIL DETEKSI
===========================================================

Fotogrametri drone hampir tidak merekam kabel, jadi kabel di sini DIMODELKAN,
bukan diukur. Caranya:
  1. Tower diurutkan per jalur (file jalur_kabel.csv, bisa diedit).
  2. Tiap tower diberi titik gantung kabel menurut tipe tower standar
     (SUTT 150 kV / SUTET 500 kV): kawat tanah (GSW) di puncak, 3 lengan
     (crossarm) di kiri-kanan untuk 2 sirkit.
  3. Antar dua tower berurutan dibuat lengkungan CATENARY:
        z(s) = z1 + a * [cosh((s - s0)/a) - cosh(s0/a)]
     a = T/w (tegangan horizontal / berat kabel per meter). Makin besar a,
     makin kencang kabel (andongan/sag makin kecil). sag ~ L^2 / (8a).
  4. Model dicek ke grid point cloud: jarak bebas kabel terendah ke permukaan
     (atap/pohon). Bentang > BENTANG_MAKS tidak dimodelkan.
  5. Ekspor: LAS (kelas 13 = kawat tanah, 14 = konduktor), SHP 3D, KML 3D,
     DXF 3D, CSV per bentang, peta dan profil memanjang.

Semua angka geometri tower (tinggi lengan, lebar lengan, panjang isolator,
parameter catenary) adalah ASUMSI tipe standar. Ubah di bagian PENGATURAN
kalau punya data tipe tower yang sebenarnya.

Cara pakai:
    python model_kabel.py
Hasil ditulis ke D:\\AI TOWER PLN\\hasil_kabel
"""
import os
import sys
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

# =============================================================================
# 1. PENGATURAN
# =============================================================================
DATA_DIR = Path(r"D:\AI TOWER PLN")
TOWER_CSV = DATA_DIR / "hasil_deteksi_tower" / "tower_PLN.csv"   # 26 tower hasil deteksi
GRID_DIR = DATA_DIR / "hasil_olah_data" / "grids"                 # grid 1 m (zmax) + DTM
CLIP_LAS = DATA_DIR / "hasil_olah_data" / "tower" / "clips" / "T01.las"  # sumber info CRS
ORTHO_5M = DATA_DIR / "hasil_olah_data" / "ortho_5m.tif"
OUT = DATA_DIR / "hasil_kabel"
QGIS_ENV_BAT = r"C:\Program Files\QGIS 3.34.13\bin\o4w_env.bat"
EPSG = 23834
BLOK = ["Blok_A_B", "Blok_C_D", "Blok_E"]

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
# 2. FUNGSI BANTU
# =============================================================================
def run_qgis(cmd):
    """Jalankan perintah di lingkungan QGIS (GDAL/ogr2ogr) lewat .bat sementara."""
    with tempfile.NamedTemporaryFile("w", suffix=".bat", delete=False) as f:
        f.write(f'@echo off\ncall "{QGIS_ENV_BAT}" >nul\n{cmd}\nexit /b %ERRORLEVEL%\n')
        bat = f.name
    try:
        subprocess.run(["cmd", "/c", bat], check=True)
    finally:
        os.remove(bat)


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
# 3. SUSUN TOWER + TITIK GANTUNG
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
# 4. BUAT KABEL + CEK KE POINT CLOUD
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
# 5. EKSPOR
# =============================================================================
def ekspor_las(kabel, path):
    import laspy
    P = np.vstack([k["titik"] for k in kabel])
    kelas = np.concatenate([np.full(len(k["titik"]), 13 if k["jenis"] == "kawat tanah" else 14, np.uint8)
                            for k in kabel])
    src = laspy.open(CLIP_LAS).header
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
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>Model kabel transmisi (perkiraan)</name>']
    for jn, st in warna.items():
        out.append(f'<Style id="{jn.replace(" ", "_")}"><LineStyle><color>{st}</color><width>2</width></LineStyle></Style>')
    for k in kabel:
        p = k["titik"][::5]
        d = k["dtm"][::5]
        if not np.allclose(p[-1], k["titik"][-1]):
            p = np.vstack([p, k["titik"][-1]]); d = np.r_[d, k["dtm"][-1]]
        d = pd.Series(d).interpolate().bfill().ffill().values
        lon, lat = tr.transform(p[:, 0], p[:, 1])
        alt = p[:, 2] - d
        koord = " ".join(f"{a:.7f},{b:.7f},{c:.1f}" for a, b, c in zip(lon, lat, alt))
        out.append(f'<Placemark><name>{k["jalur"]} {k["dari"]}-{k["ke"]} {k["kabel"]}</name>'
                   f'<styleUrl>#{k["jenis"].replace(" ", "_")}</styleUrl><LineString><altitudeMode>relativeToGround</altitudeMode>'
                   f'<coordinates>{koord}</coordinates></LineString></Placemark>')
    for tid, r in tw.iterrows():
        lon, lat = tr.transform(r.x, r.y)
        out.append(f'<Placemark><name>{tid}</name><Point><coordinates>{lon:.7f},{lat:.7f},0</coordinates></Point></Placemark>')
    out.append("</Document></kml>")
    open(path, "w", encoding="utf-8").write("\n".join(out))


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
# 6. GAMBAR: PETA + PROFIL MEMANJANG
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
    fig.savefig(OUT / "peta_kabel.jpg", dpi=80, bbox_inches="tight"); plt.close(fig)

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
        fig.savefig(OUT / f"profil_jalur_{j.jalur}.png", dpi=90, bbox_inches="tight"); plt.close(fig)

    # --- tampilan 3D jalur A ---
    from mpl_toolkits.mplot3d import Axes3D  # noqa: F401
    fig = plt.figure(figsize=(14, 9)); ax = fig.add_subplot(111, projection="3d")
    for k in [q for q in kabel if q["jalur"] == "A"]:
        c = "goldenrod" if k["jenis"] == "kawat tanah" else ("red" if "kiri" in k["kabel"] else "blue")
        ax.plot(k["titik"][:, 0], k["titik"][:, 1], k["titik"][:, 2], color=c, lw=0.7)
    for _, r in gantung[gantung.jalur == "A"].drop_duplicates("id").iterrows():
        ax.plot([r.x, r.x], [r.y, r.y], [r.z_tanah, r.z_tanah + r.tinggi_model], color="k", lw=2)
    ax.set_box_aspect((1, 1, 0.15)); ax.set_title("Jalur A - model 3D kabel (perkiraan)")
    fig.savefig(OUT / "kabel_3d_jalur_A.png", dpi=90, bbox_inches="tight"); plt.close(fig)


# =============================================================================
# 7. PROGRAM UTAMA
# =============================================================================
def main():
    OUT.mkdir(parents=True, exist_ok=True)
    grid = Grid()
    tw = siapkan_tower(grid)

    # file jalur: kalau sudah ada (mungkin sudah diedit), pakai itu
    f_jalur = OUT / "jalur_kabel.csv"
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
    tw_out.to_csv(OUT / "tower_jalur.csv", index=False)
    gantung.drop(columns=["urut"]).round(2).to_csv(OUT / "titik_gantung.csv", index=False)
    bentang.to_csv(OUT / "bentang_kabel.csv", index=False)

    ekspor_las(kabel, OUT / "kabel_model.las")
    ekspor_geojson(kabel, OUT / "kabel_model.geojson")
    run_qgis(f'cd /d "{OUT}" && ogr2ogr -overwrite -f "ESRI Shapefile" kabel_model_TM3.shp kabel_model.geojson '
             f'-a_srs EPSG:{EPSG} -dim XYZ -lco ENCODING=UTF-8')
    ekspor_kml(kabel, gantung.drop_duplicates("id").set_index("id"), OUT / "kabel_model_3D.kml")
    ekspor_dxf(kabel, gantung, OUT / "kabel_model_3D.dxf")
    gambar(kabel, gantung, tw[tw.index.isin(jl.keys()) | (tw.sumber == "deteksi point cloud")], jalur_df, grid)

    print(bentang.to_string())
    print(f"\n{len(kabel)} kabel, {len(bentang)} bentang. Hasil di {OUT}")


if __name__ == "__main__":
    main()
