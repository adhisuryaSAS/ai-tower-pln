# AI Tower PLN: Pemetaan 3D Tower & Kabel Transmisi dari Fotogrametri Drone

Alur kerja lengkap untuk memetakan **tower transmisi PLN dan kabelnya dalam 3D** di Kota Tangerang,
lalu menyajikannya sebagai **CityGML 2.0**, **3D Tiles**, dan **kadaster 3D per kelurahan**
(persil ruang bebas kabel dan tapak tower).

> **Sumber data:** foto udara drone **fotogrametri** (point cloud `.las` dan orthomosaic `.ecw`)
> dari **BPN Kota Tangerang, 2024**. Tidak memakai LiDAR: semua titik 3D berasal dari pencocokan
> foto, sehingga rangka tower hanya terekam sebagian dan kabel hampir tidak terekam. Karena itu
> titik gantung kabel diukur dari foto drone mentah, lalu kabel dimodelkan dengan catenary.

## Hasil

| | |
|---|---|
| ![Peta tower](contoh_hasil/peta_tower_PLN.jpg) | ![Peta kabel](contoh_hasil/peta_kabel.jpg) |
| Sebaran tower hasil deteksi | Jalur kabel transmisi 3D |
| ![CityGML](contoh_hasil/tampilan_citygml.jpg) | ![3D Tiles](contoh_hasil/tampilan_3dtiles.jpg) |
| Kabel, tower, dan permukaan tanah (CityGML) | Kadaster 3D per kelurahan (3D Tiles) |

- 26 tower terdeteksi semi-otomatis dari point cloud, ditambah tower yang ditemukan saat menelusuri jalur di orthophoto (TB01 dst.).
- 212 kabel dan 29 tower sebagai objek CityGML (LoD1 garis sumbu, LoD2 bentuk 3D) dan 3D Tiles (b3dm).
- Persil ruang bebas (RB) dan tapak tower (TP) per kelurahan mengacu Permen ESDM 13/2025, siap diunggah ke portal 3D Cadastre.

## Alur kerja

```
Point cloud .las + ortho .ecw  (drone fotogrametri, BPN Kota Tangerang 2024)
  │
  ├─ deteksi_tower_pln.py      tahap 1-8: grid 1 m → DTM/nDSM → kandidat → cek visual → atribut tower
  ├─ kabel_terukur.py          tahap 9: kabel dari titik gantung terukur (data_kabel_terukur/*.csv)
  ├─ buat_3dtiles.py           kabel + tower → 3D Tiles 1.0   (detail_tower.py = bentuk rinci tower)
  ├─ buat_citygml.py           kabel + tower (+ tanah berfoto) → CityGML 2.0
  ├─ buat_kadaster.py          persil ruang bebas tiap bentang + tapak tower
  └─ kadaster_per_kelurahan.py persil dan kabel dipotong per kelurahan → CityGML + zip 3D Tiles
```

## Isi repository

| Path | Isi |
|---|---|
| `deteksi_tower_pln.py` | satu file, tahap 1-9 (memanggil `kabel_terukur.py` di tahap 9) |
| `kabel_terukur.py` | model kabel dari titik gantung hasil ukur foto drone |
| `model_kabel.py` | model kabel cadangan dari geometri tower standar (perkiraan), lihat `docs/MODEL_KABEL_PERKIRAAN.md` |
| `buat_3dtiles.py`, `detail_tower.py` | ekspor 3D Tiles |
| `buat_citygml.py` | ekspor CityGML 2.0 |
| `buat_kadaster.py`, `kadaster_per_kelurahan.py` | kadaster 3D jalur transmisi |
| `data_kabel_terukur/` | tower, simpul (titik gantung), bentang, pengaturan peta/profil |
| `data/` | `label_contoh.csv` (label 26 tower), `jalur_kabel.csv` (urutan tower untuk `model_kabel.py`) |
| `deteksi_modular/` | versi deteksi per tahap (s01-s09) + `run_all.ps1` |
| `docs/` | penjelasan algoritma dan catatan hasil |
| `contoh_hasil/` | gambar dan tabel contoh hasil |

## Cara menjalankan

1. Pasang **Python 3.11** dan **QGIS 3.34 (OSGeo4W)** (GDAL dengan driver ECW).
2. `python -m pip install -r requirements.txt`
3. Taruh isi repo di folder yang sama dengan data mentah. Script membaca path relatif terhadap foldernya sendiri:
   `Blok_*_Point_Cloud.las`, `Tangerang_Ecw.ecw`, `adm_kota-tangerang/adm_kota-tangerang.shp` (batas kelurahan),
   dan `data_kabel_terukur/peta_dasar/*.png` (latar peta, opsional). Atur `DATA_DIR` dan `QGIS_ENV_BAT`
   di bagian PENGATURAN `deteksi_tower_pln.py` bila berbeda.
4. Jalankan berurutan:
   ```powershell
   python deteksi_tower_pln.py            # MULAI_TAHAP=0 melewati tahap yang hasilnya sudah ada
   python kabel_terukur.py --tanpa-gambar # tanpa latar peta_dasar
   python buat_3dtiles.py
   python buat_citygml.py                 # --tekstur <folder> untuk tanah berfoto
   python buat_kadaster.py
   python kadaster_per_kelurahan.py
   ```

Data mentah (point cloud ±80 GB, orthophoto, batas administrasi) dan hasil olahan besar **tidak** disertakan.

## Sistem koordinat

EPSG:23834 (DGN95 / Indonesia TM-3 zona 48.2). Z = tinggi elipsoid WGS84, sama dengan point cloud.
KML dikurangi 17,94 m (geoid EGM96) agar pas di Google Earth.

## Batasan

- Titik gantung konduktor diukur dari foto, tetapi kawat tanah, ukuran badan tower, pondasi, isolator, dan tegangan (150/500 kV) masih perkiraan.
- Kabel dan batang tower digambar lebih tebal dari aslinya agar terlihat.
- Bentang T20-T21, T25-T26, dan T02-TC01 terukur lemah. T03-T04 belum dimodelkan.
- ID persil kadaster sementara (bukan NIB) dan status hak dikosongkan.

## Kolaborator

- Pak Bagus Rhama Hari Prakoso
- Steven Loudy
- Abi Musa Al Asy Ari
- Niken Ayu Lestari

Data: BPN Kota Tangerang, 2024.
