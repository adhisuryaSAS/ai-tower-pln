"""
TAHAP 06 (OPSIONAL) — Cari tower yang terlewat di sepanjang jalur SUTT.

Ide: tower PLN berbaris dengan jarak ~300-450 m. Kalau sudah ada beberapa tower
berlabel `pln`, kita hubungkan tower-tower yang berdekatan jadi segmen garis,
lalu cari puncak nDSM yang LEBIH RENDAH (> 12 m, tanpa syarat isolasi) yang
berada dekat garis itu (< 30 m). Hasilnya dicek visual lagi (tahap 04-05).

Hasil: <OUT_DIR>/kandidat/koridor_kandidat.csv   (ID: C0000, C0001, ...)
Lanjutkan:
  python src\\s04_chip_ortho.py <OUT_DIR>\\kandidat\\koridor_kandidat.csv <OUT_DIR>\\chips\\koridor 15 0.08
  python src\\s05_mosaik_label.py <OUT_DIR>\\chips\\koridor koridor
  lalu tambahkan baris tower baru (vid,blok,x,y,h_peak,label=pln) ke label_kandidat.csv

Catatan: di data Tangerang, 824 kandidat koridor tidak menghasilkan tower baru.
"""
import numpy as np
import pandas as pd
from scipy import ndimage as ndi
from scipy.spatial import cKDTree
import config as C
from s07_potong_tower import baca_label


def jarak_ke_segmen(q, a, b):
    """Jarak titik-titik q (N x 2) ke segmen a-b."""
    ab = b - a
    t = np.clip(((q - a) @ ab) / (ab @ ab), 0, 1)
    return np.hypot(*(q - (a + np.outer(t, ab))).T)


if __name__ == "__main__":
    tw = baca_label()
    P = tw[["x", "y"]].values
    tree = cKDTree(P)
    # segmen: setiap tower ke 3 tetangga terdekat yang jaraknya < CORR_MAX_LINK
    seg = set()
    for i in range(len(P)):
        dd, jj = tree.query(P[i], k=min(4, len(P)))
        for d, j in zip(dd[1:], jj[1:]):
            if d < C.CORR_MAX_LINK:
                seg.add(tuple(sorted((i, int(j)))))

    rows = []
    for blok in C.BLOK:
        g = np.load(C.out("grids", f"{blok}.npz"))
        x0, y0 = float(g["x0"]), float(g["y0"])
        h = np.load(C.out("grids", f"{blok}_ndsm.npy"))
        h = np.where(g["cnt"] > 0, h, 0)
        hm = ndi.maximum_filter(h, size=21)
        ys, xs = np.nonzero((h == hm) & (h > C.CORR_MIN_H))
        rows += [(blok, x0 + x + .5, y0 + y + .5, float(h[y, x])) for y, x in zip(ys, xs)]
    p = pd.DataFrame(rows, columns=["blok", "x", "y", "h_peak"])

    q = p[["x", "y"]].values
    dmin = np.full(len(q), np.inf)
    for i, j in seg:
        dmin = np.minimum(dmin, jarak_ke_segmen(q, P[i], P[j]))
    dk, _ = tree.query(q)
    k = p[(dmin < C.CORR_BUFFER) & (dk > C.MERGE_R)].sort_values("h_peak", ascending=False)
    k.insert(0, "vid", [f"C{i:04d}" for i in range(len(k))])
    k.to_csv(C.out("kandidat", "koridor_kandidat.csv"), index=False)
    print(f"{len(seg)} segmen jalur, {len(k)} kandidat koridor")
