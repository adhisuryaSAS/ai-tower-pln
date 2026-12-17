# -*- coding: utf-8 -*-
"""
MODEL KABEL TERUKUR (tahap 9)
Kabel digambar dari titik gantung yang DIUKUR pada foto drone mentah (bukan geometri standar).
Masukan : <DATA_DIR>/data_kabel_terukur/{tower,simpul,bentang}.csv + peta_dasar/*.png
Keluaran: <OUT_DIR>/kabel/  (KML 3D, LAS, SHP, GeoJSON, DXF, CSV, peta, profil)
Hanya perlu numpy + matplotlib. Jalan di Python 3 dan Python 2.7.
    python kabel_terukur.py
"""
from __future__ import print_function, division
import csv, io, json, os, struct, sys
import numpy as np

AKAR = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(AKAR, "data_kabel_terukur")
EPSG = 23834
GEOID = 17.94            # m, EGM96 di Tangerang. Z data = tinggi elipsoid; Google Earth memakai muka laut.
PJ_TARIK, PJ_GANTUNG = 5.5, {"500": 5.3, "150": 3.0}     # panjang rantai isolator (m)
WARNA = {"fasa1": "#ff3b30", "fasa2": "#ffd60a", "fasa3": "#2f8bff", "GSW": "#30d158"}
NAMA_FASA = {"fasa1": "atas", "fasa2": "tengah", "fasa3": "bawah"}


def baca(nama):
    with io.open(os.path.join(DATA, nama), encoding="utf-8") as f:
        t = [b.rstrip("\r\n").split(",") for b in f if b.strip()]
    return [dict(zip(t[0], r)) for r in t[1:]]


def tulis(path, baris):
    if not baris:
        return
    kol = list(baris[0])
    with (open(path, "wb") if sys.version_info[0] < 3 else open(path, "w", newline="")) as f:
        w = csv.DictWriter(f, KOLOM.get(os.path.basename(path), kol))
        w.writeheader(); w.writerows(baris)


KOLOM = {
    "titik_gantung.csv": "jalur tower simpul kabel jenis x y z tinggi_dari_tanah_m".split(),
    "bentang_kabel.csv": "jalur dari ke panjang_m a_catenary_m sag_konduktor_m jarak_bebas_min_m kabel_terdekat x_terdekat y_terdekat kecocokan_foto mutu".split(),
    "tower_jalur.csv": "id jalur x_tm3 y_tm3 z_tanah tinggi_m jenis tegangan_kV".split(),
}


# ---------------------------------------------------------------- permukaan (grid 1 m)
def sampel_grid(grid_dir, blok, x, y, r=0):
    """zmax (maksimum dalam radius r sel) dan dtm di titik x,y."""
    zm = np.full(x.shape, np.nan); dt = np.full(x.shape, np.nan)
    for b in blok:
        f = os.path.join(str(grid_dir), b + ".npz")
        if not os.path.exists(f):
            continue
        n = np.load(f); x0, y0, res = float(n["x0"]), float(n["y0"]), float(n["res"])
        d = np.load(os.path.join(str(grid_dir), b + "_dtm.npy"), mmap_mode="r")
        c = np.floor((x - x0) / res).astype(int); q = np.floor((y - y0) / res).astype(int)
        i = np.where((c >= r) & (q >= r) & (c < d.shape[1] - r) & (q < d.shape[0] - r))[0]
        if not len(i):
            continue
        z = n["zmax"]; v = np.full(len(i), -np.inf)
        for a in range(-r, r + 1):
            for e in range(-r, r + 1):
                if a * a + e * e <= r * r + .5:
                    w = z[q[i] + a, c[i] + e]; w = np.where(np.isfinite(w) & (w > -50), w, -np.inf); v = np.maximum(v, w)
        g = np.isfinite(v); zm[i[g]] = v[g]; dt[i] = np.where(np.isnan(dt[i]), d[q[i], c[i]], dt[i]); del z
    return zm, dt


# ---------------------------------------------------------------- geometri
def catenary(p1, p2, a, ds=1.0):
    p1, p2 = np.asarray(p1, float), np.asarray(p2, float); L = np.hypot(*(p2 - p1)[:2]); h = p2[2] - p1[2]
    s0 = L / 2 - a * np.arcsinh(h / (2 * a * np.sinh(L / (2 * a)))); s = np.linspace(0, L, max(int(L / ds) + 1, 3)); t = s / L
    z = p1[2] + a * (np.cosh((s - s0) / a) - np.cosh(s0 / a))
    return np.c_[p1[0] + (p2[0] - p1[0]) * t, p1[1] + (p2[1] - p1[1]) * t, z], float((p1[2] + h * t - z).max())


def susun():
    """Baca data ukur -> tower, kabel (polyline 3D), isolator, jumper."""
    tw = {}
    for r in baca("tower.csv"):
        tw[r["id"]] = dict((k, (v if k in ("id", "jalur", "jenis", "kv") else float(v))) for k, v in r.items())
    S = {}
    for r in baca("simpul.csv"):
        S[r["simpul"], r["kabel"]] = (r["tower"], np.array([float(r[k]) for k in "xyz"]))
    kabel, iso, ujung = [], [], {}
    urut = sorted(set(k for _, k in S))
    for r in baca("bentang.csv"):
        for nm in urut:
            if (r["dari"], nm) not in S or (r["ke"], nm) not in S:
                continue
            (t1, p1), (t2, p2) = S[r["dari"], nm], S[r["ke"], nm]
            a = float(r["a"]) * (1.15 if nm.startswith("GSW") else 1.); p, sag = catenary(p1, p2, a)
            s = np.hypot(p[:, 0] - p[0, 0], p[:, 1] - p[0, 1]); pot = [0., s[-1]]
            if not nm.startswith("GSW"):
                for u, (sim, t) in enumerate(((r["dari"], t1), (r["ke"], t2))):
                    if tw[t]["jenis"] == "tarik":        # rantai tarik searah kabel
                        pot[u] = PJ_TARIK if u == 0 else s[-1] - PJ_TARIK
                        q = np.array([np.interp(pot[u], s, p[:, k]) for k in range(3)])
                        iso.append(dict(tower=t, p=np.array([p[0] if u == 0 else p[-1], q]))); ujung.setdefault((t, sim, nm), []).append(q)
            m = (s > pot[0]) & (s < pot[1]); e = [np.array([[np.interp(v, s, p[:, k]) for k in range(3)]]) for v in pot]
            kabel.append(dict(jalur=r["jalur"], dari=r["dari"].rstrip("le"), ke=r["ke"].rstrip("le"), kabel=nm, jenis="kawat tanah" if nm.startswith("GSW") else "konduktor",
                              titik=np.vstack([e[0], p[m], e[1]]), sag=sag, a=a, L=s[-1], mutu=r["mutu"], cocok=float(r["skor_cocok"])))
    # titik lengan: gantung = di atas kabel sejauh rantai; tarik = di kabel
    lengan = {}
    for (sim, nm), (t, p) in S.items():
        q = p.copy()
        if not nm.startswith("GSW") and tw[t]["jenis"] == "gantung":
            q[2] += PJ_GANTUNG[tw[t]["kv"]]; iso.append(dict(tower=t, p=np.array([q, p])))
        if sim != "TB05e" or not nm.startswith("GSW"):
            lengan.setdefault(t, {})[sim, nm] = q
    # jumper: menyambung dua ujung rantai tarik, melengkung ke bawah lengan
    pas = [((t, sim, nm), (t, sim, nm)) for (t, sim, nm), v in ujung.items() if len(v) == 2]
    for m in "123":
        pas += [(("TB05", "TB05e", "kiri_fasa" + m), ("TB05", "TB05l", "kanan_fasa" + m)), (("TB05", "TB05e", "kanan_fasa" + m), ("TB05", "TB05l", "kiri_fasa" + m))]
    jump = []
    for A, B in pas:
        if A not in ujung or B not in ujung:
            continue
        a, b = ujung[A][0], ujung[B][-1]; t = np.linspace(0, 1, 17)[:, None]; p = a + (b - a) * t
        if A != B and np.hypot(*(a - b)[:2]) > 13:       # sudut barat daya TB05: lewat luar badan tower
            C = np.array([tw[A[0]]["x"], tw[A[0]]["y"]]); d = p[:, :2] - C; n = np.hypot(d[:, 0], d[:, 1]); p[:, :2] = C + d * (np.maximum(n, 11.) / np.maximum(n, .1))[:, None]
        p[:, 2] -= 3.6 * 4 * t[:, 0] * (1 - t[:, 0]); jump.append(dict(tower=A[0], kabel=A[2], p=p))
    return tw, S, kabel, iso, jump, lengan


def rangka(t, L):
    """Garis-garis rangka baja tower dari ukuran badan + titik lengan terukur."""
    C = np.array([t["x"], t["y"]]); u = np.array([np.cos(np.radians(t["arah"])), np.sin(np.radians(t["arah"]))]); n = np.array([-u[1], u[0]])
    zt, zp = t["z_tanah"], t["z_puncak"]; tip = list(L.values()); zl = min(p[2] for p in tip); zw = zl - 5.; b, w, w2 = t["kaki"], t["pinggang"], t["pinggang"] * .62
    hl = lambda z: np.interp(z, [zt - 3, zw, zp], [b, w, w2])
    sd = lambda z: np.array([np.r_[C + u * i * hl(z) + n * j * hl(z), z] for i, j in ((1, 1), (1, -1), (-1, -1), (-1, 1))])
    G = [np.array([sd(zt - 3)[k], sd(zw)[k], sd(zp)[k]]) for k in range(4)]; z = zt; Z = [zt]
    while z < zp - 1:
        z = z + max(1.9 * hl(z), 2.); Z.append(min(z, zp))
    if Z[-1] < zp: Z.append(zp)
    for z1, z2 in zip(Z[:-1], Z[1:]):
        A, B = sd(z1), sd(z2)
        for k in range(4):
            m = (k + 1) % 4; G += [np.array([A[k], B[m]]), np.array([A[m], B[k]])]
        G.append(np.vstack([B, B[:1]]))
    for p in tip:
        d = p[:2] - C; nd = d / np.hypot(*d); r = 1.4 if p[2] < zp - 4 else .9
        naik = min(3.2 if t["kv"] == "500" else 2., zp - p[2]); bawah, atas = sd(p[2]), sd(p[2] + max(naik, .3))
        if p[2] >= zp - 5: bawah, atas = sd(p[2] - 2.6), sd(zp)
        k = np.argsort(-(bawah[:, :2] - C).dot(nd))[:2]
        for Q in (bawah, atas):
            for q in k: G.append(np.array([Q[q], p]))
        for f1, f2 in ((.25, .5), (.5, .75)):
            for q in k: G.append(np.array([bawah[q] + (p - bawah[q]) * f1, atas[q] + (p - atas[q]) * f2])); G.append(np.array([bawah[q] + (p - bawah[q]) * f2, atas[q] + (p - atas[q]) * f2]))
            G.append(np.array([bawah[k[0]] + (p - bawah[k[0]]) * f2, bawah[k[1]] + (p - bawah[k[1]]) * f2]))
        G.append(np.array([bawah[k[0]], bawah[k[1]]]))
    return G


def ke_lonlat(x, y):
    """Balik TM-3 48.2 -> lon, lat (WGS84/DGN95), deret Snyder."""
    a = 6378137.; f = 1 / 298.257223563; e2 = f * (2 - f); k0 = .9999; ep = e2 / (1 - e2)
    M = (np.asarray(y, float) - 1500000) / k0; mu = M / (a * (1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256)); e1 = (1 - np.sqrt(1 - e2)) / (1 + np.sqrt(1 - e2))
    p = mu + (3 * e1 / 2 - 27 * e1 ** 3 / 32) * np.sin(2 * mu) + (21 * e1 ** 2 / 16 - 55 * e1 ** 4 / 32) * np.sin(4 * mu) + 151 * e1 ** 3 / 96 * np.sin(6 * mu)
    N = a / np.sqrt(1 - e2 * np.sin(p) ** 2); R = a * (1 - e2) / (1 - e2 * np.sin(p) ** 2) ** 1.5; T = np.tan(p) ** 2; Cc = ep * np.cos(p) ** 2; D = (np.asarray(x, float) - 200000) / (N * k0)
    lat = p - N * np.tan(p) / R * (D ** 2 / 2 - (5 + 3 * T + 10 * Cc - 4 * Cc ** 2 - 9 * ep) * D ** 4 / 24)
    lon = (D - (1 + 2 * T + Cc) * D ** 3 / 6 + (5 - 2 * Cc + 28 * T) * D ** 5 / 120) / np.cos(p)
    return 106.5 + np.degrees(lon), np.degrees(lat)


# ---------------------------------------------------------------- jarak bebas
def cek_jarak(kabel, tw, grid_dir, blok):
    """Jarak 3D terdekat kabel ke permukaan point cloud (radius 8 m); 20 m di sekitar tower dilewati."""
    P = np.vstack([k["titik"] for k in kabel]); idx = np.cumsum([0] + [len(k["titik"]) for k in kabel])
    near = np.zeros(len(P), bool)
    for t in tw.values(): near |= np.hypot(P[:, 0] - t["x"], P[:, 1] - t["y"]) < 20
    best = np.full(len(P), np.inf); off = [(a, b) for a in range(-8, 9) for b in range(-8, 9) if a * a + b * b <= 64]
    X = np.concatenate([np.floor(P[:, 0]) + .5 + a for a, b in off]); Y = np.concatenate([np.floor(P[:, 1]) + .5 + b for a, b in off])
    zm, _ = sampel_grid(grid_dir, blok, X, Y)
    for i in range(len(off)):
        s = slice(i * len(P), (i + 1) * len(P)); h = np.maximum(np.hypot(X[s] - P[:, 0], Y[s] - P[:, 1]) - .5, 0); dz = P[:, 2] - zm[s]
        best = np.fmin(best, np.where(np.isfinite(dz), np.where(dz > 0, np.hypot(h, dz), np.where(h > 0, h, dz)), np.inf))
    best[near | ~np.isfinite(best)] = np.nan   # dekat tower: point cloud berisi rangka tower itu sendiri
    for k, i, j in zip(kabel, idx[:-1], idx[1:]): k["jarak"] = best[i:j]


# ---------------------------------------------------------------- ekspor
def hexkml(c, a="ff"): return a + c[5:7] + c[3:5] + c[1:3]


def ekspor_kml(path, tw, kabel, iso, jump, rk):
    def ko(p):
        lo, la = ke_lonlat(p[:, 0], p[:, 1]); return " ".join("%.8f,%.8f,%.2f" % q for q in zip(lo, la, p[:, 2] - GEOID))
    ls = lambda p: "<LineString><altitudeMode>absolute</altitudeMode><coordinates>%s</coordinates></LineString>" % ko(p)
    B = ['<?xml version="1.0" encoding="UTF-8"?>', '<kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>Kabel transmisi terukur - Tangerang</name><open>1</open>']
    for k, c, w in [(q, WARNA[q], 2.6) for q in ("fasa1", "fasa2", "fasa3")] + [("GSW", WARNA["GSW"], 1.4), ("tower", "#d9dde2", 1.3), ("isolator", "#7a2e12", 5), ("jumper", "#ff9f0a", 1.8), ("dekat", "#ff00ff", 4)]:
        B.append('<Style id="%s"><LineStyle><color>%s</color><width>%s</width></LineStyle><IconStyle><scale>0</scale></IconStyle><LabelStyle><scale>.9</scale></LabelStyle></Style>' % (k, hexkml(c), w))
    for j in sorted(set(k["jalur"] for k in kabel)):
        B.append("<Folder><name>Jalur %s</name>" % j); T = []
        for k in kabel:
            if k["jalur"] == j:
                for q in (k["dari"], k["ke"]):
                    if q not in T: T.append(q)
        for d, e in sorted(set((k["dari"], k["ke"]) for k in kabel if k["jalur"] == j), key=lambda q: (T.index(q[0]), T.index(q[1]))):
            B.append("<Folder><name>%s - %s</name>" % (d, e))
            for k in kabel:
                if (k["jalur"], k["dari"], k["ke"]) == (j, d, e):
                    g = np.nanmin(k["jarak"]) if np.isfinite(k["jarak"]).any() else np.nan; p = k["titik"]; p = np.vstack([p[:-1:4], p[-1:]])
                    ket = "Panjang bentang %.0f m, andongan %.1f m, jarak terdekat ke objek %s, %s" % (k["L"], k["sag"], "%.1f m" % g if g == g else "-", k["mutu"])
                    B.append("<Placemark><name>%s</name><description>%s</description><styleUrl>#%s</styleUrl>%s</Placemark>" % (k["kabel"].replace("_", " "), ket, "GSW" if k["jenis"] == "kawat tanah" else k["kabel"].split("_")[1], ls(p)))
            B.append("</Folder>")
        B.append("</Folder>")
    B.append("<Folder><name>Tower</name>")
    for t in sorted(tw):
        q = tw[t]; B.append("<Folder><name>%s</name>" % t)
        lo, la = ke_lonlat(q["x"], q["y"])
        B.append('<Placemark><name>%s</name><description>Tinggi %.0f m, tower %s</description><styleUrl>#tower</styleUrl><Point><altitudeMode>absolute</altitudeMode><coordinates>%.8f,%.8f,%.1f</coordinates></Point></Placemark>' % (t, q["z_puncak"] - q["z_tanah"], q["jenis"], lo, la, q["z_puncak"] + 4 - GEOID))
        for nm, st, G in (("rangka", "tower", rk[t]), ("isolator", "isolator", [i["p"] for i in iso if i["tower"] == t]), ("jumper", "jumper", [i["p"] for i in jump if i["tower"] == t])):
            if G: B.append("<Placemark><name>%s</name><styleUrl>#%s</styleUrl><MultiGeometry>%s</MultiGeometry></Placemark>" % (nm, st, "".join(ls(g) for g in G)))
        B.append("</Folder>")
    B.append("</Folder></Document></kml>")
    with io.open(path, "w", encoding="utf-8") as f: f.write(u"\n".join(b if not isinstance(b, bytes) else b.decode("utf-8") for b in B))


def rapat(p, d):
    s = np.r_[0, np.cumsum(np.sqrt((np.diff(p, axis=0) ** 2).sum(1)))]; v = np.linspace(0, s[-1], max(int(s[-1] / d) + 1, 2)); return np.c_[[np.interp(v, s, p[:, k]) for k in range(3)]].T


def ekspor_las(path, contoh, kabel, iso, jump, rk):
    """LAS 1.2 format 0. Kelas: 14 konduktor (+jumper), 13 kawat tanah, 15 tower, 16 isolator."""
    D = [(rapat(k["titik"], .25), 13 if k["jenis"] == "kawat tanah" else 14) for k in kabel] + [(rapat(j["p"], .25), 14) for j in jump] + [(rapat(i["p"], .15), 16) for i in iso] + [(rapat(g, .25), 15) for v in rk.values() for g in v]
    P = np.vstack([d[0] for d in D]); C = np.concatenate([np.full(len(d[0]), d[1], "u1") for d in D])
    with open(contoh, "rb") as f:
        h = bytearray(f.read(227)); hs, = struct.unpack("<H", h[94:96]); n, = struct.unpack("<I", h[100:104]); f.seek(hs); v = b""
        for _ in range(n): a = f.read(54); v += a + f.read(struct.unpack("<H", a[20:22])[0])
    o = np.floor(P.min(0)); I = np.round((P - o) / .001).astype("<i4"); N = len(P)
    H = b"LASF" + struct.pack("<HH", 0, 0) + b"\0" * 16 + struct.pack("<BB", 1, 2) + b"MODEL".ljust(32, b"\0") + b"kabel_terukur.py".ljust(32, b"\0") + struct.pack("<HHHIIBHI5I", 1, 2026, 227, 227 + len(v), n, 0, 20, N, N, 0, 0, 0, 0)
    mx, mn = P.max(0), P.min(0); H += struct.pack("<12d", .001, .001, .001, o[0], o[1], o[2], mx[0], mn[0], mx[1], mn[1], mx[2], mn[2])
    r = np.zeros(N, dtype=[("x", "<i4"), ("y", "<i4"), ("z", "<i4"), ("i", "<u2"), ("f", "u1"), ("c", "u1"), ("a", "i1"), ("u", "u1"), ("s", "<u2")])
    r["x"], r["y"], r["z"], r["f"], r["c"] = I[:, 0], I[:, 1], I[:, 2], 9, C
    with open(path, "wb") as f: f.write(H + v + r.tobytes() if hasattr(r, "tobytes") else H + v + r.tostring())


def ekspor_shp(dasar, kabel, prj):
    """Shapefile PolyLineZ."""
    R = []; X = np.vstack([k["titik"] for k in kabel])
    for k in kabel:
        p = k["titik"]; n = len(p); mn, mx = p.min(0), p.max(0)
        R.append(struct.pack("<i4dii i".replace(" ", ""), 13, mn[0], mn[1], mx[0], mx[1], 1, n, 0) + p[:, :2].astype("<f8").tobytes() + struct.pack("<2d", mn[2], mx[2]) + p[:, 2].astype("<f8").tobytes() + struct.pack("<2d", 0, 0) + np.zeros(n, "<f8").tobytes())
    hd = lambda L: struct.pack(">7i", 9994, 0, 0, 0, 0, 0, L // 2) + struct.pack("<2i8d", 1000, 13, X[:, 0].min(), X[:, 1].min(), X[:, 0].max(), X[:, 1].max(), X[:, 2].min(), X[:, 2].max(), 0, 0)
    a = open(dasar + ".shp", "wb"); b = open(dasar + ".shx", "wb"); a.write(hd(100 + sum(8 + len(r) for r in R))); b.write(hd(100 + 8 * len(R))); o = 100
    for i, r in enumerate(R): a.write(struct.pack(">2i", i + 1, len(r) // 2) + r); b.write(struct.pack(">2i", o // 2, len(r) // 2)); o += 8 + len(r)
    a.close(); b.close()
    F = [("jalur", "C", 4, 0), ("dari", "C", 6, 0), ("ke", "C", 6, 0), ("kabel", "C", 12, 0), ("jenis", "C", 12, 0), ("panjang_m", "N", 9, 1), ("sag_m", "N", 7, 2), ("a_m", "N", 8, 0), ("bebas_m", "N", 7, 1), ("mutu", "C", 40, 0)]
    with open(dasar + ".dbf", "wb") as f:
        f.write(struct.pack("<4BIHH20x", 3, 126, 12, 16, len(kabel), 33 + 32 * len(F), 1 + sum(q[2] for q in F)))
        for q in F: f.write(struct.pack("<11sc4xBB14x", q[0].encode(), q[1].encode(), q[2], q[3]))
        f.write(b"\r")
        for k in kabel:
            g = np.nanmin(k["jarak"]) if np.isfinite(k["jarak"]).any() else np.nan
            v = [k["jalur"], k["dari"], k["ke"], k["kabel"], k["jenis"], "%.1f" % k["L"], "%.2f" % k["sag"], "%.0f" % k["a"], "%.1f" % g if g == g else "", k["mutu"]]
            f.write(b" " + b"".join((s.rjust(q[2]) if q[1] == "N" else s.ljust(q[2]))[:q[2]].encode("ascii") for s, q in zip(v, F)))
        f.write(b"\x1a")
    open(dasar + ".cpg", "w").write("UTF-8"); open(dasar + ".prj", "w").write(prj)


def ekspor_geojson(path, kabel):
    f = [dict(type="Feature", properties=dict(jalur=k["jalur"], dari=k["dari"], ke=k["ke"], kabel=k["kabel"], jenis=k["jenis"], sag_m=round(k["sag"], 2), mutu=k["mutu"]),
              geometry=dict(type="LineString", coordinates=[[round(float(c), 2) for c in q] for q in np.vstack([k["titik"][:-1:3], k["titik"][-1:]])])) for k in kabel]
    json.dump(dict(type="FeatureCollection", crs=dict(type="name", properties=dict(name="urn:ogc:def:crs:EPSG::%d" % EPSG)), features=f), open(path, "w"))


def ekspor_dxf(path, tw, kabel, iso, jump, rk):
    L = ["0", "SECTION", "2", "TABLES", "0", "TABLE", "2", "LAYER", "70", "8"]
    for n, c in (("KONDUKTOR_FASA1", 1), ("KONDUKTOR_FASA2", 2), ("KONDUKTOR_FASA3", 5), ("KAWAT_TANAH", 3), ("TOWER", 8), ("ISOLATOR", 30), ("JUMPER", 40), ("LABEL", 7)): L += ["0", "LAYER", "2", n, "70", "0", "62", str(c), "6", "CONTINUOUS"]
    L += ["0", "ENDTAB", "0", "ENDSEC", "0", "SECTION", "2", "ENTITIES"]
    def pl(p, lay):
        L.extend(["0", "POLYLINE", "8", lay, "66", "1", "70", "8"])
        for q in p: L.extend(["0", "VERTEX", "8", lay, "10", "%.3f" % q[0], "20", "%.3f" % q[1], "30", "%.3f" % q[2], "70", "32"])
        L.extend(["0", "SEQEND"])
    for k in kabel: pl(np.vstack([k["titik"][:-1:3], k["titik"][-1:]]), "KAWAT_TANAH" if k["jenis"] == "kawat tanah" else "KONDUKTOR_" + k["kabel"].split("_")[1].upper())
    for i in iso: pl(i["p"], "ISOLATOR")
    for i in jump: pl(i["p"], "JUMPER")
    for t in sorted(tw):
        for g in rk[t]:
            for a, b in zip(g[:-1], g[1:]): L += ["0", "LINE", "8", "TOWER"] + [w for c, v in zip(("10", "20", "30", "11", "21", "31"), list(a) + list(b)) for w in (c, "%.3f" % v)]
        L += ["0", "TEXT", "8", "LABEL", "10", "%.3f" % (tw[t]["x"] + 3), "20", "%.3f" % tw[t]["y"], "30", "%.3f" % (tw[t]["z_puncak"] + 3), "40", "4", "1", t]
    L += ["0", "ENDSEC", "0", "EOF"]; open(path, "w").write("\n".join(L))


# ---------------------------------------------------------------- gambar
def gambar(out, tw, kabel, iso, jump, rk, grid_dir, blok):
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection
    pd_ = os.path.join(DATA, "peta_dasar"); wr = lambda k: WARNA["GSW"] if k["jenis"] == "kawat tanah" else WARNA[k["kabel"].split("_")[1]]
    def legenda(ax, **kw):
        for q in ("fasa1", "fasa2", "fasa3"): ax.plot([], [], color=WARNA[q], lw=2.5, label="konduktor " + NAMA_FASA[q])
        ax.plot([], [], color=WARNA["GSW"], lw=1.5, label="kawat tanah"); return ax.legend(**kw)
    # --- peta
    for r in baca("peta_dasar.csv"):
        f = os.path.join(pd_, r["lembar"] + ".png")
        if not os.path.exists(f): continue
        x0, y0, x1, y1 = [float(r[q]) for q in ("x0", "y0", "x1", "y1")]; im = plt.imread(f)[..., :3]; semua = r["lembar"] == "SEMUA"; W = 15.; fig = plt.figure(figsize=(W, W * (y1 - y0) / (x1 - x0) + .9)); ax = fig.add_axes([.06, .05, .925, .89])
        ax.imshow(im * .78 if im.max() <= 1 else im / 255. * .78, extent=(x0, x1, y0, y1), interpolation="bilinear"); del im
        for k in kabel:
            if semua and k["kabel"] != "kiri_fasa1": continue
            p = k["titik"]; ax.plot(p[:, 0], p[:, 1], color="#00e5ff" if semua else wr(k), lw=3 if semua else (1. if k["jenis"] == "kawat tanah" else 1.5), solid_capstyle="round")
        if not semua:
            for j in jump: ax.plot(j["p"][:, 0], j["p"][:, 1], color="#ff9f0a", lw=1)
            for t in rk: ax.add_collection(LineCollection([g[:, :2] for g in rk[t]], colors="w", linewidths=.45))
        for t, q in tw.items():
            if x0 < q["x"] < x1 and y0 < q["y"] < y1:
                if semua: ax.plot(q["x"], q["y"], "o", ms=6, mfc="w", mec="k")
                d = (x1 - x0) * (.008 if semua else .018); kiri = semua and t in ("TB05", "TB09", "T24"); ax.text(q["x"] + (-d if kiri else d), q["y"] - (0 if semua else d), t if semua else "%s  (%.0f m)" % (t, q["z_puncak"] - q["z_tanah"]), color="w", ha="right" if kiri else "left", va="center", fontsize=8 if semua else 12, weight="bold", bbox=dict(facecolor="k", alpha=.6, pad=2, lw=0))
        bt = {}
        if not semua:
            for k in kabel:
                if k["kabel"] == "kiri_fasa1": bt.setdefault((k["dari"], k["ke"]), k)
            for (a, b), k in bt.items():
                m = .5 * np.array([tw[a]["x"] + tw[b]["x"], tw[a]["y"] + tw[b]["y"]])
                if x0 < m[0] < x1 and y0 < m[1] < y1: ax.text(m[0], m[1], "%.0f m" % np.hypot(tw[a]["x"] - tw[b]["x"], tw[a]["y"] - tw[b]["y"]), color="k", fontsize=9, ha="center", va="center", bbox=dict(facecolor="w", alpha=.75, pad=1.5, lw=0))
        ax.set_xlim(x0, x1); ax.set_ylim(y0, y1); ax.set_aspect("equal"); ax.ticklabel_format(useOffset=False, style="plain")
        u = 10 ** np.floor(np.log10((x1 - x0) / 4.)); ax.plot([x1 - u * 1.4 - (x1 - x0) * .02, x1 - u * .4 - (x1 - x0) * .02], [y0 + (y1 - y0) * .03] * 2, "w-", lw=5); ax.text(x1 - u * .9 - (x1 - x0) * .02, y0 + (y1 - y0) * .04, "%d m" % u, color="w", ha="center", fontsize=12, weight="bold")
        ax.set_title(r["judul"] + " - DGN95 TM-3 zona 48.2", fontsize=14, weight="bold")
        if not semua: legenda(ax, loc=r["legenda"], fontsize=10, framealpha=.85)
        fig.savefig(os.path.join(out, "peta_kabel.png" if semua else "peta_detail_%s.png" % r["lembar"]), dpi=110); plt.close(fig)
    # --- profil
    for r in baca("profil.csv"):
        ids = r["urutan"].split(); C = np.array([[tw[t]["x"], tw[t]["y"]] for t in ids]); seg = np.hypot(*np.diff(C, axis=0).T); cum = np.r_[0, np.cumsum(seg)]
        fig, (ax, a2) = plt.subplots(2, 1, figsize=(max(13, cum[-1] / 140.), 9), sharex=True, gridspec_kw=dict(height_ratios=[3.2, 1], hspace=.07))
        S, ZM, ZD = [], [], []
        for i in range(len(ids) - 1):
            s = np.arange(0, seg[i], 1.); u = (C[i + 1] - C[i]) / seg[i]; n = np.array([-u[1], u[0]]); v = []
            for o in range(-14, 15, 2):
                q = C[i] + np.outer(s, u) + n * o; z, d = sampel_grid(grid_dir, blok, q[:, 0], q[:, 1]); v.append(z)
                if o == 0: ZD.append(d)
            for t in tw.values():                       # rangka tower di point cloud tidak ikut digambar sebagai objek
                g = np.hypot(*(C[i] + np.outer(s, u) - np.array([t["x"], t["y"]])).T) < 17; v = [np.where(g, np.nan, w) for w in v]
            S.append(cum[i] + s); ZM.append(np.nanmax(np.vstack(v + [ZD[-1]]), 0))
        S, ZM, ZD = np.concatenate(S), np.concatenate(ZM), np.concatenate(ZD); g = np.isfinite(ZD); dasar = np.nanmin(ZD) - 6
        ax.fill_between(S[g], ZD[g], ZM[g], color="#5f9e62", lw=0, alpha=.8); ax.fill_between(S[g], dasar, ZD[g], color="#c9a77c", lw=0)
        for i in range(len(ids) - 1):
            u = (C[i + 1] - C[i]) / seg[i]
            for k in kabel:
                if (k["dari"], k["ke"]) in ((ids[i], ids[i + 1]), (ids[i + 1], ids[i])) and k["jalur"] in r["jalur"].split("+"):
                    s = cum[i] + (k["titik"][:, :2] - C[i]).dot(u); ax.plot(s, k["titik"][:, 2], color=wr(k) if k["kabel"] .split("_")[-1] != "fasa2" else "#d19a00", lw=1.1, ls="-" if "kanan" not in k["kabel"] else "--")
                    if k["jenis"] == "konduktor": a2.plot(s, k["jarak"], color=wr(k) if k["kabel"].split("_")[-1] != "fasa2" else "#d19a00", lw=.9)
        for i, t in enumerate(ids):
            u = C[min(i + 1, len(ids) - 1)] - C[max(i - 1, 0)]; u = u / np.hypot(*u)
            ax.add_collection(LineCollection([np.c_[cum[i] + (h[:, :2] - C[i]).dot(u), h[:, 2]] for h in rk[t]], colors="#333333", linewidths=.35))
            ax.text(cum[i], tw[t]["z_puncak"] + 2, "%s\n%.0f m" % (t, tw[t]["z_puncak"] - tw[t]["z_tanah"]), ha="center", fontsize=9, weight="bold")
        for i in range(len(ids) - 1): ax.text(cum[i] + seg[i] / 2, dasar + 1.2, "%.0f m" % seg[i], ha="center", fontsize=8.5, color="#5a3d1a")
        ax.set_xlim(-25, cum[-1] + 25); ax.set_ylim(dasar, max(tw[t]["z_puncak"] for t in ids) + 22); ax.set_ylabel("Z elipsoid (m)"); ax.grid(alpha=.25)
        for c, l in ((WARNA["fasa1"], "konduktor atas"), ("#d19a00", "konduktor tengah"), (WARNA["fasa3"], "konduktor bawah"), (WARNA["GSW"], "kawat tanah (perkiraan)"), ("#5f9e62", "pohon / bangunan"), ("#c9a77c", "tanah")): ax.plot([], [], color=c, lw=3, label=l)
        ax.legend(fontsize=8.5, ncol=6, loc="upper center", bbox_to_anchor=(.5, 1.0)); ax.set_title(r["judul"] + "   (garis utuh = sisi kiri, putus-putus = sisi kanan)", fontsize=13, weight="bold")
        a2.set_ylabel("jarak kabel ke\nobjek terdekat (m)"); a2.set_xlabel("jarak sepanjang jalur (m)"); a2.axhline(0, color="k", lw=1); a2.set_ylim(0, 60); a2.grid(alpha=.25)
        fig.savefig(os.path.join(out, "profil_jalur_%s.png" % r["nama"]), dpi=100, bbox_inches="tight"); plt.close(fig)
    # --- 3D perspektif sederhana (tanpa tumpang tindih sumbu)
    for r in baca("pandangan.csv"):
        c = np.array([float(r[q]) for q in ("x", "y", "z")]); az, el, jr, fo = [float(r[q]) for q in ("azimut", "elevasi", "jarak", "fokus")]; az, el = np.radians(az), np.radians(el)
        f = -np.array([np.sin(az) * np.cos(el), np.cos(az) * np.cos(el), np.sin(el)]); e = c - f * jr; R = np.cross(f, [0, 0, 1]); R /= np.linalg.norm(R); U = np.cross(R, f); rj = float(r["radius"])
        def pj(p): d = p - e; w = d.dot(f); return np.c_[d.dot(R) / w, d.dot(U) / w] * fo, w
        fig = plt.figure(figsize=(16, 9), facecolor="#0e1726"); ax = fig.add_axes([0, 0, 1, 1]); ax.set_axis_off()
        n = max(1, int(rj / 260)); gx, gy = np.meshgrid(np.arange(c[0] - rj, c[0] + rj, n), np.arange(c[1] - rj, c[1] + rj, n)); zm, dt = sampel_grid(grid_dir, blok, gx.ravel(), gy.ravel()); ok = np.isfinite(dt); z = np.where(np.isfinite(zm), np.maximum(zm, dt), dt)
        for t in tw.values(): m = np.hypot(gx.ravel() - t["x"], gy.ravel() - t["y"]) < 14; z = np.where(m, dt, z)
        P = np.c_[gx.ravel(), gy.ravel(), z][ok]; H = (z - dt)[ok]; q, w = pj(P); o = np.argsort(-w); o = o[w[o] > 20]
        h = np.clip(H / 18., 0, 1)[:, None]; kl = np.array([.20, .24, .27]) * (1 - h) + np.array([.42, .72, .42]) * h; kb = np.clip((w - w.min()) / (w.max() - w.min() + 1) * .55, 0, .6)[:, None]; kl = kl * (1 - kb) + np.array([.055, .09, .15]) * kb
        ax.scatter(q[o, 0], q[o, 1], c=kl[o], s=np.clip((fo * n / w[o] * 792 * 1.5) ** 2, 1.5, 400), lw=0, marker="s")
        def ln(G, col, lw):
            G = [g for g in G if np.hypot(*(g[:, :2].mean(0) - c[:2])) < rj * 1.3]; Q = [pj(g) for g in G]; ax.add_collection(LineCollection([a for a, w in Q if w.min() > 20], colors=col, linewidths=lw))
        for t in tw: ln(rk[t], "#cfd6df", .6)
        ln([i["p"] for i in iso], "#b5532a", 2.6); ln([i["p"] for i in jump], "#ff9f0a", 1.2)
        for nm, col in WARNA.items(): ln([k["titik"] for k in kabel if nm in k["kabel"]], col, 1.8 if nm != "GSW" else 1.)
        for t, b in tw.items():
            if np.hypot(b["x"] - c[0], b["y"] - c[1]) < rj * 1.05:
                a, w = pj(np.array([[b["x"], b["y"], b["z_puncak"] + 5]]))
                if w[0] > 20: ax.text(a[0, 0], a[0, 1], t, color="w", fontsize=10, ha="center", weight="bold")
        ax.set_xlim(-.8, .8); ax.set_ylim(-.45, .45); ax.text(.02, .95, r["judul"], transform=ax.transAxes, color="w", fontsize=17, weight="bold")
        fig.savefig(os.path.join(out, "kabel_3d_%s.png" % r["nama"]), dpi=110, facecolor=fig.get_facecolor()); plt.close(fig)


# ---------------------------------------------------------------- utama
def jalankan(out_dir, blok=("Blok_A_B", "Blok_C_D", "Blok_E"), tanpa_gambar=False):
    out = os.path.join(str(out_dir), "kabel"); grid = os.path.join(str(out_dir), "grids")
    if not os.path.isdir(out): os.makedirs(out)
    tw, S, kabel, iso, jump, lengan = susun(); rk = dict((t, rangka(tw[t], lengan[t])) for t in tw)
    cek_jarak(kabel, tw, grid, blok)
    bt, rs = [], {}
    for k in kabel: rs.setdefault((k["jalur"], k["dari"], k["ke"]), []).append(k)
    for (j, a, b), v in sorted(rs.items()):
        v = [k for k in v if k["jenis"] == "konduktor"]; m = [(np.nanmin(k["jarak"]), k) for k in v if np.isfinite(k["jarak"]).any()]; g, kk = min(m, key=lambda q: q[0]) if m else (np.nan, None); p = kk["titik"][np.nanargmin(kk["jarak"])] if kk else [np.nan] * 3
        bt.append(dict(jalur=j, dari=a, ke=b, panjang_m="%.1f" % v[0]["L"], a_catenary_m="%.0f" % v[0]["a"], sag_konduktor_m="%.2f" % max(k["sag"] for k in v), jarak_bebas_min_m="%.1f" % g, kabel_terdekat=kk["kabel"] if kk else "", x_terdekat="%.1f" % p[0], y_terdekat="%.1f" % p[1], kecocokan_foto="%.2f" % v[0]["cocok"], mutu=v[0]["mutu"]))
        print("%-3s %-5s-%-5s L %5.0f m  sag %5.1f m  jarak terdekat %5.1f m (%s)  %s" % (j, a, b, v[0]["L"], max(k["sag"] for k in v), g, kk["kabel"] if kk else "", v[0]["mutu"]))
    tulis(os.path.join(out, "bentang_kabel.csv"), bt)
    tulis(os.path.join(out, "titik_gantung.csv"), [dict(jalur=tw[t]["jalur"], tower=t, simpul=s, kabel=k, jenis="kawat tanah" if k.startswith("GSW") else "konduktor", x="%.2f" % p[0], y="%.2f" % p[1], z="%.2f" % p[2], tinggi_dari_tanah_m="%.1f" % (p[2] - tw[t]["z_tanah"])) for (s, k), (t, p) in sorted(S.items(), key=lambda q: q[0])])
    tulis(os.path.join(out, "tower_jalur.csv"), [dict(id=t, jalur=q["jalur"], x_tm3="%.2f" % q["x"], y_tm3="%.2f" % q["y"], z_tanah="%.2f" % q["z_tanah"], tinggi_m="%.1f" % (q["z_puncak"] - q["z_tanah"]), jenis=q["jenis"], tegangan_kV=q["kv"] + " (perkiraan)") for t, q in sorted(tw.items())])
    ekspor_kml(os.path.join(out, "kabel_model_3D.kml"), tw, kabel, iso, jump, rk)
    cl = os.path.join(str(out_dir), "tower", "clips"); ekspor_las(os.path.join(out, "kabel_model.las"), os.path.join(cl, sorted(f for f in os.listdir(cl) if f.lower().endswith(".las"))[0]), kabel, iso, jump, rk)
    ekspor_shp(os.path.join(out, "kabel_model_TM3"), kabel, open(os.path.join(DATA, "tm3_48_2.prj")).read())
    ekspor_geojson(os.path.join(out, "kabel_model.geojson"), kabel); ekspor_dxf(os.path.join(out, "kabel_model_3D.dxf"), tw, kabel, iso, jump, rk)
    if not tanpa_gambar: gambar(out, tw, kabel, iso, jump, rk, grid, blok)
    print("%d kabel, %d bentang, %d tower. Hasil di %s" % (len(kabel), len(bt), len(tw), out))


if __name__ == "__main__":
    jalankan(os.path.join(AKAR, "hasil_olah_data"), tanpa_gambar="--tanpa-gambar" in sys.argv)
