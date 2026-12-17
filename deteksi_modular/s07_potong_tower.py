"""
TAHAP 07 — Ambil daftar tower dari file label, lalu potong point cloud mentah
di sekitar setiap tower (kotak +-25 m) dan simpan sebagai LAS kecil.

Kenapa dipotong? Grid 1 m terlalu kasar untuk mengukur bentuk tower. Dengan
potongan LAS kecil kita bisa menghitung tinggi/ukuran dari titik asli, dan
filenya bisa dibuka langsung di CloudCompare / QGIS.

Sumber label (urutan prioritas):
  1. <OUT_DIR>/label/label_kandidat.csv   (hasil label kamu sendiri)
  2. data/label_contoh.csv                (label kami, 26 tower Tangerang)

Hasil:
  <OUT_DIR>/tower/towers.csv          id (T01..), blok, x, y, h_peak
  <OUT_DIR>/tower/clips/T01.las ...   potongan point cloud per tower
"""
import sys
from pathlib import Path
import numpy as np
import pandas as pd
import laspy
import config as C

CONTOH = Path(__file__).resolve().parent.parent / "data" / "label_contoh.csv"


def baca_label() -> pd.DataFrame:
    p = C.out("label", "label_kandidat.csv")
    df = pd.read_csv(p) if p.exists() else pd.DataFrame()
    if df.empty or not (df.get("label", pd.Series(dtype=str)).astype(str).str.lower() == "pln").any():
        print(f"Pakai label contoh: {CONTOH}")
        df = pd.read_csv(CONTOH)
    df = df[df.label.astype(str).str.lower() == "pln"].sort_values("h_peak", ascending=False)

    # Gabungkan label yang < MERGE_R m (satu tower bisa punya 2 puncak, mis. 2 ujung crossarm)
    keep = []
    for _, r in df.iterrows():
        if all(np.hypot(r.x - k.x, r.y - k.y) >= C.MERGE_R for k in keep):
            keep.append(r)
    tw = pd.DataFrame(keep).sort_values("x").reset_index(drop=True)
    tw.insert(0, "id", [f"T{i + 1:02d}" for i in range(len(tw))])
    return tw


def potong(blok: str, tw: pd.DataFrame) -> None:
    t = tw[tw.blok == blok].reset_index(drop=True)
    if t.empty:
        return
    R = C.CLIP_R
    bag = {i: [] for i in range(len(t))}
    with laspy.open(C.las_path(blok)) as rd:
        hdr = rd.header
        xmin, xmax = t.x.min() - R, t.x.max() + R
        ymin, ymax = t.y.min() - R, t.y.max() + R
        for pts in rd.chunk_iterator(C.CHUNK):
            x, y = np.asarray(pts.x), np.asarray(pts.y)
            sekitar = (x > xmin) & (x < xmax) & (y > ymin) & (y < ymax)   # saringan kasar dulu
            if not sekitar.any():
                continue
            pts, x, y = pts[sekitar], x[sekitar], y[sekitar]
            for i, r in t.iterrows():
                m = (np.abs(x - r.x) < R) & (np.abs(y - r.y) < R)
                if m.any():
                    bag[i].append(pts[m].array)
    for i, r in t.iterrows():
        if not bag[i]:
            print(f"  {r.id}: tidak ada titik!")
            continue
        h = laspy.LasHeader(point_format=hdr.point_format, version=hdr.version)
        h.scales, h.offsets = hdr.scales, hdr.offsets
        for v in hdr.vlrs:               # bawa info proyeksi (CRS) dari file asli
            h.vlrs.append(v)
        las = laspy.LasData(h)
        las.points = laspy.ScaleAwarePointRecord(np.concatenate(bag[i]), hdr.point_format,
                                                 hdr.scales, hdr.offsets)
        las.write(C.out("tower", "clips", f"{r.id}.las"))
    print(f"[{blok}] {len(t)} tower dipotong")


if __name__ == "__main__":
    tw = baca_label()
    tw.to_csv(C.out("tower", "towers.csv"), index=False)
    print(f"{len(tw)} tower dari label")
    for b in (sys.argv[1:] or C.BLOK):
        potong(b, tw)
