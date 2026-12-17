# Penjelasan Algoritma (untuk belajar)

Dokumen ini menjelaskan konsep di balik setiap tahap, dengan bahasa sederhana,
plus jebakan yang kami temui dan latihan untuk dicoba sendiri.

---

## A. Dasar-dasar data

### Point cloud & file LAS
- Point cloud = kumpulan titik 3D (X, Y, Z), kadang dengan warna (RGB),
  intensitas, dan **klasifikasi** (2 = tanah, 5 = vegetasi tinggi, 6 = bangunan, dst).
- LAS = format biner standar ASPRS. Header berisi jumlah titik, batas (min/max),
  skala, dan proyeksi (CRS). `laspy` membaca header tanpa memuat titik:
  ```python
  with laspy.open(path) as r:
      print(r.header.point_count, r.header.mins, r.header.maxs, r.header.parse_crs())
  ```
- Di data ini Blok_A_B sudah punya klasifikasi (point format 2, ada RGB),
  sedangkan C_D dan E belum (semua kelas 0). Karena itu pipeline **tidak
  bergantung** pada klasifikasi bawaan.

### Sistem koordinat
- EPSG:23834 = **DGN95 / Indonesia TM-3 zona 48.2** (Transverse Mercator, meridian
  tengah 106,5° BT, false easting 200.000, false northing 1.500.000, skala 0,9999).
  Satuannya meter, jadi jarak/luas bisa dihitung langsung.
- Konversi ke lat/lon (WGS84) pakai `pyproj.Transformer.from_crs(23834, 4326, always_xy=True)`.
- File `.prj` = definisi CRS, `.wld` = world file (ukuran piksel & koordinat pojok
  ortho). Ortho di sini 0,0472 m/piksel.

### DTM, DSM, nDSM
- **DSM** (surface): permukaan teratas (atap, pucuk pohon) → di sini `zmax` per sel.
- **DTM** (terrain): permukaan tanah saja.
- **nDSM** = DSM − DTM = tinggi benda di atas tanah. Ini "peta tinggi" yang kita cari puncaknya.

---

## B. Teknik yang dipakai

### 1. Streaming / chunking (s01)
Membaca 1,4 miliar titik sekaligus butuh > 40 GB RAM. Dengan `chunk_iterator(15_000_000)`
kita hanya memegang 15 juta titik (~1 GB) per langkah, lalu "meringkas" ke grid.
Ini pola umum untuk data besar: **baca → ringkas → buang → ulangi**.

### 2. Rasterisasi dengan `ufunc.at`
```python
idx = iy * nx + ix                 # nomor sel untuk setiap titik
np.maximum.at(zmax, idx, z)        # zmax[idx[k]] = max(zmax[idx[k]], z[k]) untuk semua k
```
`zmax[idx] = np.maximum(zmax[idx], z)` **salah** kalau ada indeks dobel (hanya satu
yang tersimpan). `.at` memproses satu per satu dengan benar.

### 3. Morfologi grey opening (s02)
Bayangkan sebuah "piringan" 85 m yang didorong dari bawah ke permukaan zmin.
Piringan tidak bisa masuk ke celah sempit di atas rumah/pohon, jadi permukaan yang
dihasilkan = tanah. Secara matematis: erosi (minimum dalam jendela) lalu dilasi
(maksimum dalam jendela). Pilih ukuran jendela **> benda terbesar yang mau dibuang**.

### 4. Puncak lokal & uji isolasi (s03)
- `maximum_filter(h, 9) == h` → sel yang paling tinggi di sekelilingnya.
- Rasio isolasi memakai **persentil-75**, bukan rata-rata, supaya satu-dua sel tinggi
  di cincin (misal pohon di sebelah tower) tidak merusak penilaian.

### 5. KD-tree (s03, s06)
`scipy.spatial.cKDTree` mencari tetangga terdekat dengan cepat (O(log n)).
Dipakai untuk membuang kandidat duplikat dan menghubungkan tower jadi jalur.

### 6. Statistik robust: persentil
`z_tanah` = persentil-5 dan `z_puncak` = persentil-99,8, bukan min/max, karena
point cloud fotogrametri punya titik noise (di bawah tanah atau melayang).
Satu titik noise bisa mengubah min/max beberapa meter, tapi hampir tidak mengubah persentil.

### 7. Minimum-area rectangle (s08)
Untuk lebar kaki & orientasi: hitung convex hull titik badan bawah, lalu coba
putar sehingga tiap sisi hull sejajar sumbu X; ambil putaran dengan luas kotak
terkecil. Hasilnya lebar, panjang, dan sudut tower.

---

## C. Jebakan yang kami temui

| Masalah | Penyebab | Solusi |
|---|---|---|
| Error `bincount ... negative elements` | Blok_A_B punya titik di luar batas header | saring `ix, iy` di dalam grid (s01) |
| Script deteksi sangat lambat | `g["zmax"][y, x]` pada file `.npz` **membaca ulang seluruh array** setiap kali | muat sekali: `zmax = g["zmax"]` (s03) |
| Potongan point cloud tower "kosong" | label grid "pemenang terakhir" saat kotak tower tumpang tindih | potong per tower dengan mask sendiri-sendiri (s07) |
| `gdal_translate` tidak kenal ECW | GDAL dari pip tanpa SDK ECW | pakai GDAL milik QGIS (`config.run_qgis`) |
| Perintah QGIS gagal karena path ber-spasi | quoting `cmd /c` | tulis perintah ke file `.bat` sementara |
| Blok_F_G tidak terbaca | seluruh file berisi byte nol (copy gagal) | dilewati; perlu copy ulang dari sumber |

---

## D. Latihan

1. Jalankan pipeline hanya untuk **Blok_E** (`python src\s01_grid.py Blok_E`, dst.)
   dan bandingkan jumlah kandidat saat `PEAK_MIN_H` = 18, 22, 26.
2. Ubah `DTM_OPEN` jadi 7 (35 m). Lihat nDSM di sekitar gudang besar: apa yang terjadi?
3. Buka `tower/clips/T26.las` di CloudCompare. Ukur manual tinggi dan lebar crossarm,
   bandingkan dengan `tower_PLN.csv`.
4. Pakai `data/label_contoh.csv` sebagai contoh positif dan kandidat lain sebagai
   negatif, lalu coba latih klasifikasi sederhana (misal `sklearn` RandomForest)
   dari fitur: `h_peak`, `ratio`, `core_cells`. Seberapa akurat?
5. Untuk Blok_A_B yang sudah terklasifikasi, buat DTM dari titik kelas 2 saja dan
   bandingkan dengan DTM hasil opening.
