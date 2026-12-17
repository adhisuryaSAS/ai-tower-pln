"""
TAHAP 08 — Hitung atribut tiap tower dari potongan LAS-nya, buat kartu gambar,
lalu tulis tabel CSV + GeoJSON.

Atribut:
  z_tanah   : persentil-5 Z titik di cincin 12-25 m dari tower (tanah sekitar).
              Persentil, bukan minimum, supaya kebal terhadap titik noise di bawah tanah.
  pusat     : rata-rata XY titik bagian atas tower (> 50% tinggi) dalam radius 9 m.
  z_puncak  : persentil-99.8 Z titik dalam radius 9 m dari pusat.
  tinggi_m  : z_puncak - z_tanah.
  lebar_kaki_perkiraan_m / orientasi_deg :
              persegi panjang terkecil (minimum-area rectangle) yang membungkus
              titik badan bawah tower (3 m s/d 35% tinggi). Sisi pendek = lebar,
              sudutnya = orientasi tower terhadap sumbu X (0-90 derajat).
  kelas_tinggi : >= 55 m kemungkinan SUTET 500 kV, 30-55 m kemungkinan SUTT 150 kV,
              < 30 m biasanya puncaknya tidak terekam lengkap (cek manual).
  lon/lat   : konversi EPSG:23834 -> WGS84 (EPSG:4326) dengan pyproj.

Hasil: <OUT_DIR>/tower_PLN.csv, tower_PLN.geojson, kartu/Txx.png
"""
import json
import glob
import numpy as np
import pandas as pd
import laspy
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.image as mi
from scipy.spatial import ConvexHull
from pyproj import Transformer
import config as C


def persegi_minimum(p):
    """Minimum-area rectangle 2D: coba setiap sisi convex hull sebagai sumbu."""
    hull = p[ConvexHull(p).vertices]
    best = None
    for i in range(len(hull)):
        e = hull[(i + 1) % len(hull)] - hull[i]
        a = np.arctan2(e[1], e[0])
        rot = np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]])
        q = hull @ rot.T
        w, l = np.ptp(q[:, 0]), np.ptp(q[:, 1])
        if best is None or w * l < best[0]:
            best = (w * l, min(w, l), max(w, l), np.degrees(a) % 90)
    return best[1:]          # (lebar, panjang, sudut)


def atribut(r, tr):
    las = laspy.read(C.out("tower", "clips", f"{r.id}.las"))
    x, y, z = np.asarray(las.x), np.asarray(las.y), np.asarray(las.z)

    d0 = np.hypot(x - r.x, y - r.y)
    gi, go = C.GROUND_RING
    cincin = (d0 > gi) & (d0 < go)
    zg = float(np.percentile(z[cincin] if cincin.sum() > 100 else z, 5))
    hag = z - zg                                     # tinggi tiap titik di atas tanah

    atas = (d0 < C.TOP_R) & (hag > 0.5 * r.h_peak)
    cx, cy = (x[atas].mean(), y[atas].mean()) if atas.sum() > 10 else (r.x, r.y)
    d = np.hypot(x - cx, y - cy)
    badan = d < C.TOP_R
    ztop = float(np.percentile(z[badan], 99.8))
    H = ztop - zg

    m = (d < 8) & (hag > 3) & (hag < 0.35 * H)
    lebar, _, sudut = persegi_minimum(np.column_stack([x[m], y[m]])) if m.sum() > 20 else (np.nan,) * 3

    lon, lat = tr.transform(cx, cy)
    kelas = ("sangat tinggi (kemungkinan SUTET 500 kV)" if H >= 55 else
             "tinggi (kemungkinan SUTT 150 kV)" if H >= 30 else
             "puncak tidak lengkap di point cloud / SUTT rendah")
    hasil = dict(id=r.id, blok=r.blok, x_tm3=round(cx, 2), y_tm3=round(cy, 2),
                 lon=round(lon, 7), lat=round(lat, 7), z_tanah=round(zg, 2),
                 z_puncak=round(ztop, 2), tinggi_m=round(H, 1),
                 bentuk="lattice baja 4 kaki (persegi)",
                 lebar_kaki_perkiraan_m=round(lebar, 1), orientasi_deg=round(sudut, 1),
                 kelas_tinggi=kelas,
                 catatan="tinggi kemungkinan kurang (puncak lattice tidak terekam penuh)" if H < 30 else "",
                 n_titik=int(badan.sum()))
    kartu(r, x - cx, y - cy, hag, d, H, lat, lon)
    return hasil


def kartu(r, dx, dy, hag, d, H, lat, lon):
    """Gambar: potongan ortho + tampak samping Barat-Timur dan Utara-Selatan."""
    fig, ax = plt.subplots(1, 3, figsize=(15, 5.2))
    chip = glob.glob(str(C.OUT_DIR / "chips" / "tower" / f"{r.id}*.jpg"))
    if chip:
        ax[0].imshow(mi.imread(chip[0]))
        ax[0].set_title("Ortho 50 x 50 m")
    ax[0].axis("off")
    m = d < 15
    for k, (u, lab) in enumerate([(dx, "X / Barat-Timur (m)"), (dy, "Y / Selatan-Utara (m)")], 1):
        ax[k].scatter(u[m], hag[m], s=0.3, c=hag[m], cmap="viridis")
        ax[k].axhline(H, color="r", lw=.8)
        ax[k].set_xlabel(lab)
        ax[k].set_ylabel("tinggi di atas tanah (m)")
        ax[k].set_aspect("equal")
    fig.suptitle(f"{r.id} | tinggi {H:.1f} m | {lat:.6f}, {lon:.6f}")
    plt.tight_layout()
    plt.savefig(C.out("kartu", f"{r.id}.png"), dpi=80)
    plt.close()


if __name__ == "__main__":
    tw = pd.read_csv(C.out("tower", "towers.csv"))
    # potongan ortho per tower untuk kartu (pakai tahap 04)
    import subprocess, sys, os
    here = os.path.dirname(os.path.abspath(__file__))
    tw.assign(vid=tw.id)[["vid", "x", "y"]].to_csv(C.out("tower", "towers_ids.csv"), index=False)
    subprocess.run([sys.executable, os.path.join(here, "s04_chip_ortho.py"),
                    str(C.out("tower", "towers_ids.csv")), str(C.OUT_DIR / "chips" / "tower"),
                    "25", "0.06"], check=True)

    tr = Transformer.from_crs(C.EPSG, 4326, always_xy=True)
    df = pd.DataFrame([atribut(r, tr) for _, r in tw.iterrows()])
    df.to_csv(C.out("tower_PLN.csv"), index=False)

    fitur = []
    for q in df.to_dict("records"):
        prop = {k: (None if isinstance(v, float) and np.isnan(v) else v) for k, v in q.items()}
        fitur.append({"type": "Feature",
                      "geometry": {"type": "Point", "coordinates": [q["lon"], q["lat"]]},
                      "properties": prop})
    json.dump({"type": "FeatureCollection", "features": fitur},
              open(C.out("tower_PLN.geojson"), "w"), indent=1)
    print(df[["id", "blok", "lat", "lon", "tinggi_m", "kelas_tinggi"]].to_string())
