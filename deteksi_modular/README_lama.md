# Deteksi Tower PLN dari Point Cloud & Orthomosaic Drone

Repo ini berisi seluruh kode yang dipakai untuk mendeteksi **lokasi, bentuk, dan
tinggi tower transmisi PLN** dari data fotogrametri drone Tangerang
(`.las` point cloud + `.ecw` orthomosaic). Hasil akhirnya tabel tower
(CSV/GeoJSON/SHP/KML), peta, kartu gambar per tower, dan potongan point cloud per tower.

> Hasil di data Tangerang: **26 tower PLN** (16 di Blok A_B, 10 di Blok C_D, 0 di Blok E).

---

## 1. Gambaran besar (kenapa caranya begini)

Tantangan utama: **tower lattice (rangka besi) sulit direkam fotogrametri.**
Fotogrametri membentuk titik 3D dari kecocokan piksel antar foto. Batang besi yang
tipis dan "tembus pandang" sering gagal dicocokkan, jadi tower di point cloud
sering cuma berupa sebagian badan + sedikit titik di puncak. Kabel hampir tidak
terekam sama sekali.

Akibatnya, deteksi **otomatis murni** dari point cloud tidak bisa membedakan tower
dengan pohon tinggi, kubah/menara masjid, atau menara BTS. Jadi alurnya dibuat
**semi-otomatis**:

```
 LAS (miliaran titik)
   │  s01  ringkas jadi grid 1 m (zmin, zmax, jumlah titik)
   ▼
 Grid ──s02──► DTM (tanah) & nDSM (tinggi di atas tanah)
   │  s03  cari "paku" tinggi, ramping, terisolasi  ──► ~800 kandidat
   ▼
 Kandidat ──s04/s05──► potongan ortho + lembar mosaik ──► LABEL MANUAL (mata manusia)
   │                                          (pln / bukan)
   │  s06 (opsional) cari tower terlewat di sepanjang jalur
   ▼
 Tower terkonfirmasi
   │  s07  potong point cloud asli per tower (.las kecil)
   │  s08  hitung tinggi, lebar kaki, orientasi, lat/lon + kartu gambar
   │  s09  SHP, KML, peta overview
   ▼
 tower_PLN.csv / .geojson / .shp / .kml, peta_tower_PLN.jpg, kartu/Txx.png
```

Komputer melakukan bagian berat (memproses 3,2 miliar titik dan mempersempit
pencarian dari 176 km² jadi ~800 titik). Manusia melakukan bagian yang komputer
belum bisa dengan andal: memastikan apakah objek itu benar tower PLN.

---

## 2. Struktur folder

```
repo_deteksi_tower_pln/
├── README.md              ← file ini
├── requirements.txt       ← paket Python yang dibutuhkan
├── run_all.ps1            ← jalankan semua tahap berurutan
├── deteksi_tower_pln.py   ← VERSI SATU FILE: semua tahap (config + s01–s09) dalam satu script
├── data/
│   └── label_contoh.csv   ← label 26 tower hasil cek visual kami (bisa dipakai ulang)
├── docs/
│   └── PENJELASAN_ALGORITMA.md  ← penjelasan konsep lebih dalam + ide pengembangan
└── src/
    ├── config.py          ← SEMUA path & parameter (ubah di sini saja)
    ├── s01_grid.py        ← LAS → grid 1 m
    ├── s02_dtm_ndsm.py    ← DTM & nDSM
    ├── s03_kandidat.py    ← deteksi kandidat tower
    ├── s04_chip_ortho.py  ← potongan ortho per kandidat (pakai GDAL QGIS)
    ├── s05_mosaik_label.py← lembar mosaik + template label
    ├── s06_koridor.py     ← (opsional) cari tower terlewat di jalur
    ├── s07_potong_tower.py← potong point cloud per tower
    ├── s08_atribut.py     ← atribut + kartu + CSV/GeoJSON
    └── s09_peta_gis.py    ← SHP, KML, peta
```

---

## 3. Persiapan

1. **Python 3.11** + paket:
   ```powershell
   python -m pip install -r requirements.txt
   ```
2. **QGIS 3.34** (sudah terpasang). Dipakai karena GDAL-nya punya driver **ECW**.
   Kalau versi/lokasi QGIS beda, ubah `QGIS_ENV_BAT` di `src/config.py`.
3. Cek `src/config.py`:
   - `DATA_DIR` = folder berisi `.las` dan `.ecw`
   - `OUT_DIR` = folder hasil (default `D:\AI TOWER PLN\hasil_repo`)
   - `BLOK` = daftar blok yang diproses

Data asli **tidak pernah diubah**; semua script hanya membaca dari `DATA_DIR`
dan menulis ke `OUT_DIR`.

---

## 4. Cara menjalankan

Dari folder repo:

```powershell
python src\s01_grid.py
python src\s02_dtm_ndsm.py
python src\s03_kandidat.py
python src\s04_chip_ortho.py
python src\s05_mosaik_label.py
```

Lalu **melabel** (lihat bagian 5), kemudian:

```powershell
python src\s07_potong_tower.py
python src\s08_atribut.py
python src\s09_peta_gis.py
```

Atau semua sekaligus: `powershell -ExecutionPolicy Bypass -File run_all.ps1`.
Kalau belum melabel, tahap 07 otomatis memakai `data/label_contoh.csv`.

Setiap script bisa diberi nama blok supaya cuma memproses satu blok, misalnya
`python src\s01_grid.py Blok_E` (berguna untuk belajar/uji coba karena Blok E paling kecil).

### Versi satu file (paling praktis untuk olah data ulang)

`deteksi_tower_pln.py` berisi semua tahap di atas dalam satu script (parameter sama
dengan `src/config.py`, label 26 tower sudah tertanam di dalamnya). Hasil ditulis ke
`D:\AI TOWER PLN\hasil_olah_data`.

```powershell
python deteksi_tower_pln.py                 # semua tahap dari awal sampai akhir
python deteksi_tower_pln.py --mulai 5       # lanjut dari tahap 5 (grid dsb. sudah ada)
python deteksi_tower_pln.py --blok Blok_E   # proses satu blok saja
```

Urutan tahapnya: 1 grid, 2 DTM/nDSM, 3 objek tinggi, 4 potongan ortho + mosaik,
5 label, 6 potong point cloud, 7 atribut + kartu, 8 ekspor GIS + peta. Label manual
diisi di `hasil_olah_data\label\label_objek.csv` (kolom `label` = `pln`); kalau kosong,
dipakai label 26 tower bawaan. Tahap koridor (s06) tidak ikut karena opsional.

---

## 5. Melabel kandidat (langkah manual)

1. Buka `OUT_DIR\mosaik\kandidat_00.jpg`, `_01.jpg`, dst. Tiap kotak = ortho 40×40 m,
   tanda **+ merah** = posisi kandidat, judul = `Vxxxx_hTT` (ID dan tinggi nDSM).
2. Kenali tower PLN:

   | Objek | Ciri di ortho |
   |---|---|
   | **Tower PLN** | rangka besi **abu-abu**, **4 kaki / persegi**, sering ada crossarm (lengan) |
   | Menara BTS | **segitiga** (3 kaki), cat **merah-putih**, ada antena/piringan |
   | Monopole / tiang | garis miring panjang (efek "leaning" ortho) |
   | Pohon | hijau, bulat, tekstur daun |
   | Masjid | kubah bulat / menara kecil di atap |

3. Isi kolom `label` = `pln` di `OUT_DIR\label\label_kandidat.csv` untuk tower PLN.
4. Kalau ragu, buat potongan lebih tajam, misal 6 cm/piksel:
   ```powershell
   python src\s04_chip_ortho.py <csv_berisi_vid_x_y> <folder_out> 25 0.06
   ```

---

## 6. Penjelasan tiap tahap

### s01 — Grid 1 m
File LAS 40 GB tidak muat di RAM 16 GB. Script membaca **15 juta titik per potong**
(`laspy.chunk_iterator`) lalu untuk tiap sel 1×1 m menyimpan `zmin`, `zmax`, `cnt`.
`np.minimum.at` / `np.maximum.at` meng-update sel walaupun banyak titik jatuh di sel
yang sama. Hasilnya beberapa ratus MB per blok, dan semua tahap berikutnya cukup
memakai grid ini (cepat), bukan LAS mentah.

### s02 — DTM dan nDSM
- **DTM** (Digital Terrain Model = tanah): ambil `zmin` per sel 5 m, isi sel kosong,
  lalu **grey opening** 85 m. Opening = erosi (ambil minimum) lalu dilasi (ambil
  maksimum). Benda yang lebih sempit dari jendela (rumah, pohon, tower) hilang,
  tinggal permukaan tanah.
- **nDSM** = `zmax − DTM` = tinggi benda di atas tanah.
- Kelemahan: gudang/pabrik yang lebih lebar dari 85 m bisa ikut dianggap tanah
  (tidak masalah untuk tower karena tower sempit).

### s03 — Kandidat "paku"
1. **Puncak lokal**: sel tertinggi di jendela 9×9 m dan > 22 m.
2. **Anti-noise**: minimal 2 sel di radius 4 m yang tingginya > 60% puncak.
3. **Isolasi**: `ratio = P75(tinggi di cincin 9–14 m) / tinggi puncak`. Tower → sekitarnya
   rendah → ratio kecil. Gedung/pohon besar → ratio besar. Ambang 0,5.
4. Gabung semua blok, buang duplikat (< 12 m), beri ID `V0000…` urut tinggi.

Di data ini: 7.014 puncak → 909 terisolasi → **787 kandidat unik**.

### s04/s05 — Verifikasi visual
Potong ortho ECW (4,7 cm/piksel) di tiap kandidat dan susun jadi mosaik 8×8.
Dari 787 kandidat, 27 label = tower PLN (2 di antaranya tower yang sama → 26 tower).

### s06 — Koridor (opsional)
Hubungkan tower berlabel yang berdekatan (< 2,5 km) jadi segmen, lalu cari puncak
> 12 m (tanpa syarat isolasi) dalam 30 m dari segmen. Di data ini 824 kandidat
koridor dicek dan **tidak ada tower baru**, artinya tower yang terlewat
kemungkinan memang hampir tidak terekam di point cloud.

### s07 — Potong point cloud per tower
Untuk tiap tower, ambil semua titik asli dalam kotak ±25 m dan tulis jadi
`tower/clips/Txx.las` (CRS ikut tersalin). File ini bisa dibuka di CloudCompare.

### s08 — Atribut
| Kolom | Cara hitung |
|---|---|
| `z_tanah` | persentil-5 Z di cincin 12–25 m (tahan noise) |
| `x_tm3, y_tm3` | rata-rata XY titik bagian atas tower |
| `z_puncak` | persentil-99,8 Z dalam radius 9 m |
| `tinggi_m` | `z_puncak − z_tanah` |
| `lebar_kaki_perkiraan_m`, `orientasi_deg` | *minimum-area rectangle* dari titik badan bawah (3 m s/d 35% tinggi) |
| `lon, lat` | `pyproj` EPSG:23834 → WGS84 |
| `kelas_tinggi` | ≥55 m: kemungkinan SUTET 500 kV; 30–55 m: kemungkinan SUTT 150 kV; <30 m: puncak kemungkinan tidak lengkap |

Kartu `kartu/Txx.png` = ortho + tampak samping Barat–Timur dan Selatan–Utara.
Dari tampak samping ini **bentuk** tower (badan meruncing, posisi crossarm) bisa dilihat.

### s09 — GIS & peta
`ogr2ogr` (dari QGIS) mengubah GeoJSON menjadi Shapefile (TM-3) dan KML (WGS84).
Peta overview memakai ortho yang diperkecil jadi 5 m/piksel.

---

## 7. Keterbatasan (penting untuk dipahami)

- **Tinggi < 30 m kemungkinan terlalu rendah**: puncak atau crossarm tidak terekam.
  Untuk tinggi yang akurat perlu cek manual di CloudCompare atau survei lapangan.
- **Recall terbatas**: tower yang di nDSM < 22 m dan tidak terisolasi bisa terlewat.
  Jalur timur laut (T13–T26) berjarak ±300 m dan terlihat lengkap; jalur barat
  (T01–T10) jaraknya jauh lebih renggang, jadi kemungkinan ada yang terlewat.
- **Z data kemungkinan tinggi elipsoid**, bukan MSL. Tinggi tower (selisih) tidak
  terpengaruh, tapi `z_tanah` / `z_puncak` jangan dibaca sebagai elevasi MSL.
- **Kelas tegangan hanya perkiraan** dari tinggi.
- `Blok_F_G_Point_Cloud.las` rusak (seluruh isinya byte nol), tidak diproses.

---

## 8. Ide pengembangan (untuk belajar lanjut)

Lihat `docs/PENJELASAN_ALGORITMA.md`. Ringkasnya:
1. **Deteksi di ortho dengan deep learning** (YOLO/Faster R-CNN): 26 tower + ratusan
   contoh "bukan tower" di repo ini bisa jadi data latih awal.
2. **Klasifikasi ground yang lebih baik** dengan CSF (`cloth_simulation_filter`, sudah terpasang).
3. **Ekstraksi kabel**: kalau ada data LiDAR, kabel bisa dideteksi dan jalur
   tower bisa ditarik otomatis (kabel = garis lurus melayang di antara tower).
4. **Pengukuran detail tower** (lebar crossarm, jumlah sirkit) dari potongan LAS
   dengan RANSAC garis/bidang.
