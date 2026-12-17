# -*- coding: utf-8 -*-
"""
Persil ruang 3D jalur transmisi: ruang bebas tiap bentang + tapak tower.
    python buat_kadaster.py
Ukuran ruang bebas: Permen ESDM 13/2025 Lampiran II. Lebar tabel b (sirkuit ganda / empat vertikal), jarak vertikal tabel a (bangunan dan tanaman).
Bentuk: Lampiran I. Bawah = konduktor terendah - C, atas = garis antar puncak tower, samping = sumbu jalur +- lebar.
"""
from __future__ import print_function, division
import io, os, shutil, struct
import numpy as np
import kabel_terukur as K
import buat_3dtiles as T3
import buat_citygml as G

OUT = os.path.join(K.AKAR, "HASIL_KADASTER_3D"); ATURAN = {"500": (17., 9.), "150": (10., 5.)}      # setengah lebar, C (m)
WARNA = {"ruang": (.10, .65, .85), "masuk": (.95, .35, .15), "tapak": (.95, .75, .10)}
KOLOM = [("id", "C", 24), ("jenis", "C", 16), ("jalur", "C", 8), ("dari", "C", 8), ("ke", "C", 8), ("teg_kv", "C", 8), ("lebar_m", "N", 2), ("c_m", "N", 1), ("panjang_m", "N", 1), ("luas_m2", "N", 1), ("volume_m3", "N", 0), ("z_bawah", "N", 2), ("z_atas", "N", 2), ("masuk_m2", "N", 0), ("masuk_maks", "N", 1), ("mutu", "C", 32), ("dasar", "C", 40), ("status_hak", "C", 20)]
BENTUK, MASUK = {}, {}      # dipakai kadaster_per_kelurahan.py
silang = lambda a, b: a[0] * b[1] - a[1] * b[0]


def prisma(B, A):
    """B, A (n,m,3): n penampang, m titik. Di sini dipakai penampang 4 titik (kiri bawah, kanan bawah, kanan atas, kiri atas)."""
    R = B; n = len(R); F = []
    for i in range(n - 1):
        for j in range(4):
            k = (j + 1) % 4; F += [(R[i, j], R[i + 1, j], R[i, k]), (R[i, k], R[i + 1, j], R[i + 1, k])]
    F += [(R[0, 0], R[0, 1], R[0, 2]), (R[0, 0], R[0, 2], R[0, 3]), (R[-1, 0], R[-1, 2], R[-1, 1]), (R[-1, 0], R[-1, 3], R[-1, 2])]
    F = np.array(F); return F if volume(F) > 0 else F[:, ::-1]


def volume(F): o = F[0, 0]; return float(np.einsum("ij,ij->i", F[:, 0] - o, np.cross(F[:, 1] - o, F[:, 2] - o)).sum() / 6)


def luas(P): return float(abs(np.dot(P[:, 0], np.roll(P[:, 1], 1)) - np.dot(P[:, 1], np.roll(P[:, 0], 1))) / 2)


def tertutup(F):
    """Tiap sisi segitiga harus dipakai tepat dua kali dengan arah berlawanan."""
    E = {}; R = np.round(F, 3)
    for t in R:
        for i in range(3):
            a, b = tuple(t[i]), tuple(t[(i + 1) % 3]); E[a, b] = E.get((a, b), 0) + 1
    return all(v == 1 and E.get((b, a)) == 1 for (a, b), v in E.items())


def susun():
    tw, S, kabel, _, _, _ = K.susun(); B = {}
    for k in kabel: B.setdefault(tuple(sorted((k["dari"], k["ke"]))), []).append(k)
    xy = lambda t: np.array([tw[t]["x"], tw[t]["y"]]); arah = lambda a, b: (xy(b) - xy(a)) / np.hypot(*(xy(b) - xy(a)))
    tet = {}
    for a, b in B: tet.setdefault(a, []).append(b); tet.setdefault(b, []).append(a)
    def lawan(t, u):
        """Tetangga yang menerus lurus dari bentang t-u (pasangan paling lurus di tower t)."""
        v = tet[t]; p = [(arah(t, i).dot(arah(t, j)), i, j) for n, i in enumerate(v) for j in v[n + 1:]]
        if not p: return None
        c, i, j = min(p); return None if u not in (i, j) or c > -.1 else (j if u == i else i)
    H = []
    for (a, b), v in sorted(B.items()):
        a, b = v[0]["dari"], v[0]["ke"]; W, C = ATURAN[tw[a]["kv"]]; d = arah(a, b); n = np.array([-d[1], d[0]]); L = float(np.hypot(*(xy(b) - xy(a)))); t = np.linspace(0, 1, max(int(L / 5), 2) + 1)
        kon = [k for k in v if k["kabel"][:3] != "GSW"]; z = np.min([np.interp(t * L, (k["titik"][:, :2] - xy(a)).dot(d)[::1 if k["dari"] == a else -1], k["titik"][:, 2][::1 if k["dari"] == a else -1]) for k in kon], 0) - C; za = tw[a]["z_puncak"] + (tw[b]["z_puncak"] - tw[a]["z_puncak"]) * t
        def ujung(p, q, w):
            e = arah(p, q); r = lawan(p, q)
            if r is None: return xy(p) + n * w
            m = e + arah(p, r); m = m / np.hypot(*m) if np.hypot(*m) > 1e-6 else n
            return xy(p) + n * w - e * w * silang(n, m) / silang(e, m)
        ki, ka = [ujung(a, b, w)[None] * (1 - t[:, None]) + ujung(b, a, w)[None] * t[:, None] for w in (W, -W)]
        R = np.concatenate([np.c_[p, q][:, None] for p, q in ((ki, z), (ka, z), (ka, za), (ki, za))], 1); F = prisma(R, None); P = np.vstack([ki[[0, -1]], ka[[-1, 0]]])
        # objek yang masuk ruang bebas, 20 m di sekitar tower dilewati
        lo, hi = P.min(0), P.max(0); X, Y = [g.ravel() + .5 for g in np.meshgrid(np.arange(np.floor(lo[0]), hi[0]), np.arange(np.floor(lo[1]), hi[1]))]; s = (X - xy(a)[0]) * d[0] + (Y - xy(a)[1]) * d[1]; q = (X - xy(a)[0]) * n[0] + (Y - xy(a)[1]) * n[1]; m = (s > 20) & (s < L - 20) & (np.abs(q) <= W); zm, dt = K.sampel_grid(os.path.join(T3.HASIL, "grids"), T3.BLOK, X[m], Y[m]); e = zm - np.interp(s[m] / L, t, z); e = np.where(np.isfinite(e), e, -99); mk = e > 0
        jl = "+".join(sorted(set(k["jalur"] for k in v))); mu = sorted((k["mutu"] for k in kon), key=lambda x: ("lemah" in x, "sedang" in x))[-1]
        BENTUK["RB-%s-%s" % (a, b)] = (ki, ka, z, za); MASUK["RB-%s-%s" % (a, b)] = (np.c_[X[m], Y[m]][mk], e[mk])
        H.append((F, P, dict(id="RB-%s-%s" % (a, b), jenis="ruang bebas", jalur=jl, dari=a, ke=b, teg_kv=tw[a]["kv"], lebar_m=2 * W, c_m=C, panjang_m=L, luas_m2=luas(P), volume_m3=volume(F), z_bawah=float(z.min()), z_atas=float(za.max()), masuk_m2=float(mk.sum()), masuk_maks=float(e.max()) if mk.any() else 0., mutu=mu, dasar="Permen ESDM 13/2025 Lampiran I dan II", status_hak="belum ada data"), "masuk" if mk.sum() >= 5 else "ruang"))
    for t in sorted(tw):
        q = tw[t]; u = np.array([np.cos(np.radians(q["arah"])), np.sin(np.radians(q["arah"]))]); n = np.array([-u[1], u[0]]); w = q["kaki"] + 1.; P = np.array([xy(t) + u * i * w + n * j * w for i, j in ((-1, 1), (1, 1), (1, -1), (-1, -1))]); g = lambda i, j, z: np.r_[xy(t) + u * i * w + n * j * w, z]
        R = np.array([[g(i, 1, q["z_tanah"]), g(i, -1, q["z_tanah"]), g(i, -1, q["z_puncak"]), g(i, 1, q["z_puncak"])] for i in (-1, 1)]); F = prisma(R, None)
        BENTUK["TP-" + t] = (P[[0, 1]], P[[3, 2]], np.repeat(q["z_tanah"], 2), np.repeat(q["z_puncak"], 2))
        H.append((F, P, dict(id="TP-" + t, jenis="tapak tower", jalur=q["jalur"], dari=t, ke="", teg_kv=q["kv"], lebar_m=2 * w, c_m=0., panjang_m=2 * w, luas_m2=luas(P), volume_m3=volume(F), z_bawah=q["z_tanah"], z_atas=q["z_puncak"], masuk_m2=0., masuk_maks=0., mutu="ukuran tapak perkiraan", dasar="perkiraan dari lebar kaki tower", status_hak="belum ada data"), "tapak"))
    return H


def shp(nama, H, tipe):
    """tipe 5 = poligon 2D, 31 = multipatch."""
    rec = []; kotak = []
    for F, P, A, _ in H:
        if tipe == 5:
            p = np.vstack([P, P[:1]]); p = p[::-1] if sum(silang(p[i], p[i + 1]) for i in range(4)) > 0 else p; V = np.c_[p, np.zeros(5)]
            rec.append(struct.pack("<i4d2ii", 5, p[:, 0].min(), p[:, 1].min(), p[:, 0].max(), p[:, 1].max(), 1, 5, 0) + p.astype("<f8").tobytes())
        else:
            V = F.reshape(-1, 3); k = len(F); rec.append(struct.pack("<i4d2i", 31, V[:, 0].min(), V[:, 1].min(), V[:, 0].max(), V[:, 1].max(), k, len(V)) + (np.arange(k) * 3).astype("<i4").tobytes() + np.zeros(k, "<i4").tobytes() + V[:, :2].astype("<f8").tobytes() + struct.pack("<2d", V[:, 2].min(), V[:, 2].max()) + V[:, 2].astype("<f8").tobytes() + struct.pack("<2d", 0, 0) + np.zeros(len(V), "<f8").tobytes())
        kotak.append(np.r_[V.min(0), V.max(0)])
    b = np.array(kotak); bb = [b[:, 0].min(), b[:, 1].min(), b[:, 3].max(), b[:, 4].max(), b[:, 2].min(), b[:, 5].max(), 0, 0]; kep = lambda n: struct.pack(">7i", 9994, 0, 0, 0, 0, 0, n // 2) + struct.pack("<2i8d", 1000, tipe, *bb); off = 50; x = b""; s = b""
    for i, r in enumerate(rec): x += struct.pack(">2i", off, len(r) // 2); s += struct.pack(">2i", i + 1, len(r) // 2) + r; off += 4 + len(r) // 2
    d = os.path.join(OUT, nama); open(d + ".shp", "wb").write(kep(100 + len(s)) + s); open(d + ".shx", "wb").write(kep(100 + len(x)) + x)
    lb = [(n, t, w if t == "C" else 14, 0 if t == "C" else w) for n, t, w in KOLOM]; r = b""
    for _, _, A, _ in H: r += b" " + b"".join(((A[n][:w]).ljust(w) if t == "C" else ("%.*f" % (c, A[n])).rjust(w)).encode("ascii") for n, t, w, c in lb)
    open(d + ".dbf", "wb").write(struct.pack("<4BIHH20x", 3, 126, 12, 16, len(H), 33 + 32 * len(lb), 1 + sum(v[2] for v in lb)) + b"".join(struct.pack("<11sc4xBB14x", n.encode("ascii"), t.encode("ascii"), w, c) for n, t, w, c in lb) + b"\r" + r + b"\x1a"); open(d + ".cpg", "w").write("UTF-8"); shutil.copyfile([os.path.join(K.DATA, f) for f in os.listdir(K.DATA) if f.endswith(".prj")][0], d + ".prj")


def citygml(H, nama="persil_ruang_3d.gml", judul="Persil ruang 3D jalur transmisi", kolom=KOLOM, out=None):
    G.OUT = out or OUT; isi = []; W = {}
    for F, P, A, w in H:
        g = A["id"]; W.setdefault(w, []).append(g); s = [u'<core:cityObjectMember><gen:GenericCityObject gml:id="%s"><gml:name>%s</gml:name>' % (g, g)]
        for n, t, _ in kolom:
            if A[n] != "": s.append((u'<gen:stringAttribute name="%s"><gen:value>%s</gen:value></gen:stringAttribute>' if t == "C" else u'<gen:doubleAttribute name="%s"><gen:value>%.2f</gen:value></gen:doubleAttribute>') % (n, A[n]))
        s.append(u'<gen:class>persil ruang</gen:class><gen:function>%s</gen:function><gen:lod1Geometry><gml:Solid srsName="urn:ogc:def:crs:EPSG::23834" srsDimension="3"><gml:exterior><gml:CompositeSurface gml:id="%s_g">' % (A["jenis"], g)); s += [u'<gml:surfaceMember><gml:Polygon><gml:exterior><gml:LinearRing><gml:posList srsDimension="3">%s</gml:posList></gml:LinearRing></gml:exterior></gml:Polygon></gml:surfaceMember>' % p for p in G.segitiga(F)]
        s.append(u"</gml:CompositeSurface></gml:exterior></gml:Solid></gen:lod1Geometry></gen:GenericCityObject></core:cityObjectMember>"); isi.append(u"\n".join(s))
    isi.append(u"<app:appearanceMember><app:Appearance><app:theme>persil</app:theme>"); isi += [u"<app:surfaceDataMember><app:X3DMaterial><gml:name>%s</gml:name><app:diffuseColor>%.2f %.2f %.2f</app:diffuseColor><app:transparency>0.6</app:transparency>%s</app:X3DMaterial></app:surfaceDataMember>" % ((n,) + WARNA[n] + ("".join("<app:target>#%s_g</app:target>" % g for g in v),)) for n, v in sorted(W.items())]; isi.append(u"</app:Appearance></app:appearanceMember>")
    G.tulis(nama, judul, np.vstack([F.reshape(-1, 3) for F, _, _, _ in H]), isi)


def tiles(H, d=None, tembus=1.):
    T3.BAHAN.update((n, w + (tembus if n != "tapak" or tembus == 1 else tembus / 3,)) for n, w in WARNA.items()); d = d or T3.folder("kadaster"); anak = []
    for F, P, A, w in H:
        V = F.reshape(-1, 3); k = T3.Kerangka(V.mean(0)); q = k.lokal(V); N = np.cross(q[1::3] - q[::3], q[2::3] - q[::3]); N /= np.maximum(np.linalg.norm(N, axis=1), 1e-9)[:, None]; f = A["id"] + ".b3dm"; a = dict((n, round(v, 2) if isinstance(v, float) else v) for n, v in A.items()); a.update(nama=A["id"], kelas=w)
        T3.b3dm(os.path.join(d, f), T3.glb([dict(nama=w, V=q, N=np.repeat(N, 3, 0), I=np.arange(len(q)), batch=np.zeros(len(q)))]), [a]); anak.append(dict(boundingVolume=T3.kotak(q), transform=k.transform, geometricError=0, content=dict(uri=f)))
    T3.simpan(os.path.join(d, "tileset.json"), dict(boundingVolume=T3.wilayah(np.vstack([F.reshape(-1, 3) for F, _, _, _ in H])), geometricError=400, refine="ADD", children=anak), 2000)


if __name__ == "__main__":
    if not os.path.isdir(OUT): os.makedirs(OUT)
    H = susun()
    for F, P, A, w in H:
        if not tertutup(F): print("TIDAK TERTUTUP", A["id"])
        if w != "tapak": print("%-13s %-4s %3s kV lebar %2.0f L %5.0f luas %6.0f m2 volume %8.0f m3 masuk %4.0f m2 maks %4.1f m  %s" % (A["id"], A["jalur"], A["teg_kv"], A["lebar_m"], A["panjang_m"], A["luas_m2"], A["volume_m3"], A["masuk_m2"], A["masuk_maks"], A["mutu"]))
    shp("persil_ruang_3d", H, 31); shp("persil_proyeksi_2d", H, 5); citygml(H); tiles(H); print(len(H), "persil")
