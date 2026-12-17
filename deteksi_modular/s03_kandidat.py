"""
TAHAP 03 — Cari kandidat tower: puncak tinggi yang RAMPING dan TERISOLASI.

Kenapa begini? Di point cloud fotogrametri, tower lattice (rangka besi) sering
cuma terekam sebagian. Yang hampir selalu tampak: sebuah "paku" (spike) tinggi
yang sekelilingnya jauh lebih rendah. Pohon dan gedung biasanya lebar/datar,
jadi sekelilingnya ikut tinggi.

Langkah per blok:
  1. Puncak lokal  : sel yang = nilai maksimum di jendela 9x9 m dan > 22 m.
  2. Buang noise   : minimal 2 sel di radius 4 m yang tingginya > 60% puncak.
  3. Uji isolasi   : persentil-75 tinggi di cincin 9-14 m dibagi tinggi puncak
                     = "ratio". Ratio kecil = ramping/terisolasi.
  4. Gabung blok, buang duplikat (< 12 m), beri ID V0000, V0001, ... urut tinggi.

Hasil: <OUT_DIR>/kandidat/semua_kandidat.csv
       kolom: vid, blok, x, y, h_peak, z_top, z_ground, ring_p75, ratio, ...
"""
import numpy as np
import pandas as pd
from scipy import ndimage as ndi
from scipy.spatial import cKDTree
import config as C


def kandidat_blok(blok: str) -> pd.DataFrame:
    g = np.load(C.out("grids", f"{blok}.npz"))
    cnt, zmax = g["cnt"], g["zmax"]          # muat SEKALI (npz dibaca ulang tiap akses!)
    x0, y0 = float(g["x0"]), float(g["y0"])
    dtm = np.load(C.out("grids", f"{blok}_dtm.npy"))
    h = np.load(C.out("grids", f"{blok}_ndsm.npy"))
    h = np.where(cnt >= 1, h, 0).astype(np.float32)
    ny, nx = h.shape

    # 1. puncak lokal
    hm = ndi.maximum_filter(h, size=C.PEAK_WIN)
    ys, xs = np.nonzero((h == hm) & (h > C.PEAK_MIN_H))

    # cetakan (mask) cincin & inti, dihitung sekali
    R = C.RING_OUT
    yy, xx = np.mgrid[-R:R + 1, -R:R + 1]
    rr = np.hypot(yy, xx)
    ring = (rr >= C.RING_IN) & (rr <= C.RING_OUT)
    core = rr <= 4

    rows = []
    for y, x in zip(ys, xs):
        if y < R or x < R or y >= ny - R or x >= nx - R:
            continue                              # terlalu mepet tepi data
        win = h[y - R:y + R + 1, x - R:x + R + 1]
        pk = float(h[y, x])
        n_core = int((win[core] > 0.6 * pk).sum())
        if n_core < C.MIN_CORE_CELLS:             # 2. noise (burung/titik nyasar)
            continue
        ring_p75 = float(np.percentile(win[ring], 75))
        rows.append(dict(blok=blok, x=x0 + x + .5, y=y0 + y + .5, h_peak=pk,
                         z_top=float(zmax[y, x]), z_ground=float(dtm[y, x]),
                         ring_p75=ring_p75, ratio=ring_p75 / pk, core_cells=n_core))
    df = pd.DataFrame(rows)
    print(f"[{blok}] {len(df)} puncak, {int((df.ratio < C.ISO_RATIO).sum())} terisolasi")
    return df[df.ratio < C.ISO_RATIO]               # 3. uji isolasi


def gabung_dan_dedup(df: pd.DataFrame) -> pd.DataFrame:
    """Kandidat berdekatan (< DEDUP_R) = objek sama; simpan yang tertinggi."""
    df = df.sort_values("h_peak", ascending=False).reset_index(drop=True)
    tree = cKDTree(df[["x", "y"]].values)
    keep = np.ones(len(df), bool)
    for i in range(len(df)):
        if keep[i]:
            for j in tree.query_ball_point(df.loc[i, ["x", "y"]].values, C.DEDUP_R):
                if j > i:
                    keep[j] = False
    df = df[keep].reset_index(drop=True)
    df.insert(0, "vid", [f"V{i:04d}" for i in range(len(df))])
    return df


if __name__ == "__main__":
    semua = pd.concat([kandidat_blok(b) for b in C.BLOK])
    semua = gabung_dan_dedup(semua)
    semua.to_csv(C.out("kandidat", "semua_kandidat.csv"), index=False)
    print(f"Total {len(semua)} kandidat unik -> kandidat/semua_kandidat.csv")
