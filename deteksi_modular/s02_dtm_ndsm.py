"""
TAHAP 02 — Buat DTM (model tanah) dan nDSM (tinggi objek di atas tanah).

Ide:
  * Point cloud fotogrametri belum terklasifikasi (ground/non-ground), jadi tanah
    kita tebak dari zmin grid.
  * "Grey opening" (erosi lalu dilasi, morfologi citra) dengan jendela ~85 m
    menghapus semua benda yang lebih sempit dari jendela (rumah, pohon, tower)
    dan menyisakan permukaan tanah yang halus.
  * nDSM = zmax - DTM  -> tinggi benda di atas tanah tiap sel.

Hasil: <OUT_DIR>/grids/<blok>_dtm.npy  dan  <blok>_ndsm.npy  (float32, sel 1 m)
"""
import sys
import numpy as np
from scipy import ndimage as ndi
import config as C


def dtm_ndsm(blok: str) -> None:
    g = np.load(C.out("grids", f"{blok}.npz"))
    zmin, zmax, cnt = g["zmin"], g["zmax"], g["cnt"]
    ny, nx = zmin.shape
    B = C.DTM_BLOCK

    # 1) zmin per blok 5x5 m (padding dulu supaya ukuran habis dibagi 5)
    zm = np.pad(zmin, ((0, (-ny) % B), (0, (-nx) % B)), constant_values=np.inf)
    z5 = zm.reshape(zm.shape[0] // B, B, zm.shape[1] // B, B).min(axis=(1, 3))

    # 2) Sel tanpa data (inf) diisi nilai sel valid terdekat
    kosong = ~np.isfinite(z5)
    idx = ndi.distance_transform_edt(kosong, return_distances=False, return_indices=True)
    z5 = z5[tuple(idx)]

    # 3) Grey opening -> buang objek, sisakan tanah; lalu haluskan
    dtm5 = ndi.grey_opening(z5, size=(C.DTM_OPEN, C.DTM_OPEN))
    dtm5 = ndi.uniform_filter(dtm5, size=C.DTM_SMOOTH)

    # 4) Kembalikan ke resolusi 1 m (setiap sel 5 m diulang 5x5)
    dtm = np.kron(dtm5, np.ones((B, B), np.float32))[:ny, :nx].astype(np.float32)
    ndsm = np.where(cnt > 0, zmax - dtm, 0).astype(np.float32)

    np.save(C.out("grids", f"{blok}_dtm.npy"), dtm)
    np.save(C.out("grids", f"{blok}_ndsm.npy"), ndsm)
    print(f"[{blok}] DTM & nDSM tersimpan. nDSM maks = {ndsm.max():.1f} m")


if __name__ == "__main__":
    for b in (sys.argv[1:] or C.BLOK):
        dtm_ndsm(b)
