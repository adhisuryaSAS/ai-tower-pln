"""
TAHAP 01 — Ringkas point cloud raksasa menjadi grid 1 m.

Masalah: 1 file LAS bisa 40 GB / 1,4 miliar titik, tidak muat di RAM 16 GB.
Solusi : baca file sepotong-sepotong (streaming, `chunk_iterator`), lalu untuk
         tiap sel 1x1 m simpan 3 angka saja:
           zmin = titik terendah   (dipakai untuk mencari tanah)
           zmax = titik tertinggi  (dipakai untuk mencari objek tinggi)
           cnt  = jumlah titik     (untuk membuang sel kosong/noise)
Hasil  : <OUT_DIR>/grids/<blok>.npz  (beberapa ratus MB per blok)

Jalankan:  python src\\s01_grid.py              (semua blok)
           python src\\s01_grid.py Blok_E       (satu blok)
"""
import sys
import time
import numpy as np
import laspy
import config as C


def buat_grid(blok: str) -> None:
    src = C.las_path(blok)
    res = C.GRID_RES
    with laspy.open(src) as r:
        h = r.header
        # Pojok kiri-bawah grid dibulatkan ke bawah supaya sel rapi
        x0, y0 = np.floor(h.mins[0]), np.floor(h.mins[1])
        nx = int(np.ceil((h.maxs[0] - x0) / res)) + 1
        ny = int(np.ceil((h.maxs[1] - y0) / res)) + 1
        print(f"[{blok}] {h.point_count:,} titik, grid {nx} x {ny} sel")

        # Disimpan sebagai array 1D (indeks = baris*nx + kolom) supaya cepat
        zmin = np.full(nx * ny, np.inf, np.float32)
        zmax = np.full(nx * ny, -np.inf, np.float32)
        cnt = np.zeros(nx * ny, np.int32)

        t0, done = time.time(), 0
        for pts in r.chunk_iterator(C.CHUNK):
            x = np.asarray(pts.x)
            y = np.asarray(pts.y)
            z = np.asarray(pts.z, dtype=np.float32)
            ix = ((x - x0) / res).astype(np.int64)
            iy = ((y - y0) / res).astype(np.int64)

            # Ada file yang punya titik di luar batas header -> dibuang
            ok = (ix >= 0) & (ix < nx) & (iy >= 0) & (iy < ny) & np.isfinite(z)
            if not ok.all():
                ix, iy, z = ix[ok], iy[ok], z[ok]
            idx = iy * nx + ix

            # ufunc.at = "untuk setiap titik, update sel-nya" (aman untuk indeks dobel)
            np.minimum.at(zmin, idx, z)
            np.maximum.at(zmax, idx, z)
            cnt += np.bincount(idx, minlength=nx * ny).astype(np.int32)

            done += len(pts)
            print(f"  {done / h.point_count * 100:5.1f}%  {time.time() - t0:6.0f} s", flush=True)

    np.savez(C.out("grids", f"{blok}.npz"),
             zmin=zmin.reshape(ny, nx), zmax=zmax.reshape(ny, nx), cnt=cnt.reshape(ny, nx),
             x0=x0, y0=y0, res=res)
    print(f"[{blok}] selesai")


if __name__ == "__main__":
    for b in (sys.argv[1:] or C.BLOK):
        buat_grid(b)
