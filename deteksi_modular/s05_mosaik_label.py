"""
TAHAP 05 — Susun potongan ortho jadi lembar mosaik (8x8) untuk dicek mata,
lalu siapkan file label yang diisi manual.

Hasil:
  <OUT_DIR>/mosaik/<nama>_00.jpg, _01.jpg, ...   (64 kandidat per lembar)
  <OUT_DIR>/label/label_kandidat.csv              (template, kolom label kosong)

CARA MELABEL:
  Buka lembar mosaik, cari kotak yang berisi tower PLN (rangka besi abu-abu,
  4 kaki, persegi). Isi kolom `label` di label_kandidat.csv dengan:
      pln   = tower transmisi PLN
      (biarkan kosong / tulis lain = bukan tower PLN: pohon, gedung, BTS, dll)
  Contoh hasil label kami ada di  data/label_contoh.csv  (26 tower).

Jalankan:  python src\\s05_mosaik_label.py [folder_chip] [nama]
"""
import sys
import glob
import os
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.image as mi
import config as C

KOLOM, PER_LEMBAR = 8, 64


def mosaik(chip_dir, nama):
    fs = sorted(glob.glob(os.path.join(chip_dir, "*.jpg")))
    for k in range(0, len(fs), PER_LEMBAR):
        sub = fs[k:k + PER_LEMBAR]
        baris = (len(sub) + KOLOM - 1) // KOLOM
        fig, ax = plt.subplots(baris, KOLOM, figsize=(KOLOM * 2.6, baris * 2.6))
        for a in ax.flat:
            a.axis("off")
        for a, f in zip(ax.flat, sub):
            im = mi.imread(f)
            a.imshow(im)
            a.plot(im.shape[1] / 2, im.shape[0] / 2, "r+", ms=8)   # tanda pusat kandidat
            a.set_title(os.path.basename(f)[:-4], fontsize=8)
        plt.tight_layout()
        plt.savefig(C.out("mosaik", f"{nama}_{k // PER_LEMBAR:02d}.jpg"), dpi=62)
        plt.close()
    print(f"{len(fs)} gambar -> {(len(fs) + PER_LEMBAR - 1) // PER_LEMBAR} lembar mosaik")


def template_label():
    p = C.out("label", "label_kandidat.csv")
    if p.exists():
        print("label_kandidat.csv sudah ada, tidak ditimpa")
        return
    k = pd.read_csv(C.out("kandidat", "semua_kandidat.csv"))
    k[["vid", "blok", "x", "y", "h_peak"]].assign(label="").to_csv(p, index=False)
    print(f"Template label -> {p}")


if __name__ == "__main__":
    chip_dir = sys.argv[1] if len(sys.argv) > 1 else str(C.OUT_DIR / "chips" / "kandidat")
    nama = sys.argv[2] if len(sys.argv) > 2 else "kandidat"
    mosaik(chip_dir, nama)
    if nama == "kandidat":
        template_label()
