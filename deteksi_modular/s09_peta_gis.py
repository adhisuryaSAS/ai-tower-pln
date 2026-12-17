"""
TAHAP 09 — Ekspor GIS (Shapefile + KML) dan peta overview.

  * tower_PLN_TM3.shp : koordinat EPSG:23834, untuk QGIS/ArcGIS
  * tower_PLN.kml     : WGS84, bisa dibuka di Google Earth
  * peta_tower_PLN.jpg: semua tower di atas ortho resolusi 5 m
      merah  >= 55 m, oranye 30-55 m, kuning < 30 m

ogr2ogr & gdal_translate dijalankan lewat lingkungan QGIS (config.run_qgis).
"""
import numpy as np
import pandas as pd
from PIL import Image
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import config as C

if __name__ == "__main__":
    o = C.OUT_DIR
    C.run_qgis(f'cd /d "{o}" && ogr2ogr -overwrite -f "ESRI Shapefile" tower_PLN_TM3.shp '
               f'tower_PLN.geojson -t_srs EPSG:{C.EPSG} -lco ENCODING=UTF-8 && '
               f'ogr2ogr -overwrite -f KML tower_PLN.kml tower_PLN.geojson')

    ortho = C.out("ortho_5m.tif")
    if not ortho.exists():   # ortho kecil (5 m/piksel) khusus untuk latar peta
        C.run_qgis(f'gdal_translate -q -of GTiff -tr 5 5 -b 1 -b 2 -b 3 "{C.ECW_FILE}" "{ortho}"')
        C.run_qgis(f'gdalinfo "{ortho}" > "{ortho}.info.txt"')
    info = open(f"{ortho}.info.txt").read()
    ox, oy = [float(v) for v in info.split("Origin = (")[1].split(")")[0].split(",")]

    im = np.array(Image.open(ortho))
    ext = [ox, ox + im.shape[1] * 5, oy - im.shape[0] * 5, oy]
    df = pd.read_csv(o / "tower_PLN.csv")
    warna = np.where(df.tinggi_m >= 55, "red", np.where(df.tinggi_m >= 30, "orange", "yellow"))

    plt.figure(figsize=(26, 12))
    plt.imshow(im, extent=ext)
    plt.scatter(df.x_tm3, df.y_tm3, s=90, c=warna, edgecolors="k")
    for _, q in df.iterrows():
        plt.text(q.x_tm3 + 80, q.y_tm3 + 40, f"{q.id} ({q.tinggi_m:.0f} m)", color="white",
                 fontsize=10, weight="bold", bbox=dict(facecolor="black", alpha=.5, pad=1))
    plt.title("Tower PLN terdeteksi (merah >=55 m, oranye 30-55 m, kuning <30 m)")
    plt.savefig(o / "peta_tower_PLN.jpg", dpi=70, bbox_inches="tight")
    print("SHP, KML, dan peta selesai")
