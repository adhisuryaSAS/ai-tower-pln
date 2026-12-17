# Model kabel transmisi (perkiraan)

Kabel **tidak terekam** di point cloud fotogrametri. Sudah dicek di profil memanjang: di antara tower hanya ada atap dan pohon (tinggi < 20 m), tidak ada titik kabel. Jadi kabel di sini **dimodelkan**, bukan diukur.

## Isi folder
| File | Isi |
|---|---|
| `kabel_model.las` | titik kabel tiap 1 m (kelas 13 = kawat tanah, 14 = konduktor), CRS EPSG:23834. Bisa dibuka bareng point cloud asli di CloudCompare |
| `kabel_model_TM3.shp` / `.geojson` | garis 3D (XYZ) per kabel per bentang |
| `kabel_model_3D.kml` | buka di Google Earth (tinggi = tinggi di atas tanah) |
| `kabel_model_3D.dxf` | polyline 3D untuk CAD (layer KONDUKTOR_x, KAWAT_TANAH_x, TOWER) |
| `bentang_kabel.csv` | per bentang: panjang, andongan (sag), jarak bebas minimum ke atap/pohon, status |
| `tower_jalur.csv` | semua tower + jalurnya + tinggi yang dipakai model |
| `titik_gantung.csv` | koordinat 3D titik gantung kabel di tiap tower |
| `jalur_kabel.csv` | **urutan tower per jalur. Bisa diedit lalu jalankan ulang script** |
| `peta_kabel.jpg`, `profil_jalur_X.png`, `kabel_3d_jalur_A.png` | gambar |

Jalankan ulang: `python "D:\AI TOWER PLN\model_kabel.py"`

## Jalur
- **A** (SUTT 150 kV, timur laut): T13–T14–TB01–TB02–T15–T16–TB03–T18–T20–T21–TB04–T22–T23–TB05–T24. Ujungnya di dekat gardu induk utara T24.
- **B** (SUTET 500 kV): T25–T26
- **C** (SUTT, keyakinan rendah): T01–T02 dan T04–T05. T02–T03 (818 m) dan T03–T04 (1.189 m) terlalu panjang, jadi tidak dimodelkan.
- **D** (SUTT): T17–TB06–TB07–TB08–T19
- Tidak masuk jalur: T06, T07, T08, T09, T10, T11, T12. Urutannya belum bisa dipastikan.

## Tower tambahan (TB01–TB08)
Saat menelusuri jalur di orthophoto, ditemukan **8 tower yang tidak terdeteksi otomatis**. Puncaknya tidak terekam point cloud (nDSM < 22 m), padahal di ortho rangka besinya jelas. Tingginya diasumsikan standar. Ini juga berarti daftar 26 tower **belum lengkap**.

## Asumsi (ubah di bagian PENGATURAN `model_kabel.py`)
- SUTT 150 kV: tinggi tower minimal 42 m (dipakai kalau puncak terukur lebih rendah). 2 sirkit dengan lengan 6/11/16 m di bawah puncak, lebar 4,0/4,8/4,0 m, isolator 1,8 m, 1 kawat tanah. Catenary a = 2.200 m untuk konduktor, 2.600 m untuk kawat tanah.
- SUTET 500 kV: lengan 10/20/30 m di bawah puncak, lebar 11/13/11 m, isolator 4,5 m, 2 kawat tanah. Catenary a = 2.000 m.
- Andongan sebenarnya bergantung pada jenis konduktor, tegangan tarik, dan suhu/beban. Untuk andongan dan jarak bebas yang akurat perlu LiDAR atau data desain PLN.
