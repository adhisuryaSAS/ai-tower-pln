# -*- coding: utf-8 -*-
"""
Potong persil ruang 3D, kabel, dan tower per kelurahan (batas adm_kota-tangerang) -> CityGML per folder, dan zip 3D Tiles per folder (tileset.json di akar zip, untuk portal 3D Cadastre).
    python kadaster_per_kelurahan.py
Persil dan kabel dipotong tepat di garis batas. Rangka tower tidak dipotong, ikut kelurahan tempat titik tengahnya.
"""
from __future__ import print_function, division
import csv, io, json, os, re, shutil, struct, zipfile
import numpy as np
import kabel_terukur as K
import buat_3dtiles as T3
import buat_citygml as G
import buat_kadaster as D
import detail_tower as DT

OUT = os.path.join(D.OUT, "per_kelurahan"); OUT_T = os.path.join(D.OUT, "per_kelurahan_3dtiles"); ADM = os.path.join(K.AKAR, "adm_kota-tangerang", "adm_kota-tangerang"); LUAR = ("", "Di luar Kota Tangerang", "")
KOLOM = [("id", "C", 0), ("persil_asal", "C", 0), ("kelurahan", "C", 0), ("kecamatan", "C", 0)] + [c for c in D.KOLOM if c[0] != "id"] + [("persen_dari_asal", "N", 1)]


def baca_batas():
    s = open(ADM + ".shp", "rb").read(); x = open(ADM + ".shx", "rb").read(); b = open(ADM + ".dbf", "rb").read(); n, h, l = struct.unpack("<IHH", b[4:12]); o = 1; F = {}
    for i in range(32, h - 32, 32): w = bytearray(b[i + 16:i + 17])[0]; F[b[i:i + 11].split(b"\0")[0].decode("ascii")] = (o, w); o += w
    R = []
    for i in range(n):
        p = struct.unpack(">i", x[100 + 8 * i:104 + 8 * i])[0] * 2 + 8
        if struct.unpack("<i", s[p:p + 4])[0] == 0: continue
        a, m = struct.unpack("<2i", s[p + 36:p + 44]); q = list(struct.unpack("<%di" % a, s[p + 44:p + 44 + 4 * a])) + [m]; V = np.frombuffer(s[p + 44 + 4 * a:p + 44 + 4 * a + 16 * m], "<f8").reshape(-1, 2)
        g = lambda k: b[h + i * l + F[k][0]:h + i * l + sum(F[k])].decode("utf-8").strip(); E = np.vstack([np.hstack([V[q[j]:q[j + 1] - 1], V[q[j] + 1:q[j + 1]]]) for j in range(a)]); R.append(((g("KECAMATAN"), g("NAMOBJ"), g("KABUPATEN")), E))
    return R


def dalam(E, P):
    """Titik P (n,2) di dalam poligon bersisi E (genap-ganjil)."""
    P = np.atleast_2d(P); x, y = P[:, :1], P[:, 1:]; c = (E[:, 1] > y) != (E[:, 3] > y); d = np.where(E[:, 3] == E[:, 1], 1., E[:, 3] - E[:, 1]); return ((c & (x < (E[:, 2] - E[:, 0]) * (y - E[:, 1]) / d + E[:, 0])).sum(1) % 2) == 1


def milik(B, P):
    r = np.full(len(P), -1, int)
    for i, (_, E) in enumerate(B): m = (r < 0) & dalam(E, P); r[m] = i
    return r


def belah(poli, a, b):
    """Belah poligon cembung oleh garis a-b. Titik = (x, y, t)."""
    u = (b - a) / np.hypot(*(b - a)); s = [(p[0] - a[0]) * u[1] - (p[1] - a[1]) * u[0] for p in poli]; s = [0. if abs(v) < 2e-3 else v for v in s]
    if min(s) >= 0 or max(s) <= 0: return [poli]
    L, R = [], []
    for i, p in enumerate(poli):
        q, v, w = poli[(i + 1) % len(poli)], s[i], s[(i + 1) % len(poli)]
        if v >= 0: L.append(p)
        if v <= 0: R.append(p)
        if v * w < 0: c = p + (q - p) * (v / (v - w)); L.append(c); R.append(c)
    return [g for g in (L, R) if len(g) > 2]


def kena(poli, e):
    """Apakah ruas e memotong isi poligon cembung."""
    P = np.array(poli)[:, :2]; a, d = e[:2], e[2:] - e[:2]; lo, hi = 0., 1.; o = np.sign(D.silang(P[1] - P[0], P[2] - P[1])) or 1.
    for p, q in zip(P, np.roll(P, -1, 0)):
        n = np.array([-(q - p)[1], (q - p)[0]]) * o; n = n / max(np.hypot(*n), 1e-9); c, v = (a - p).dot(n), d.dot(n)
        if abs(v) < 1e-12:
            if c <= 1e-3: return False
        elif v > 0: lo = max(lo, (1e-3 - c) / v)
        else: hi = min(hi, (1e-3 - c) / v)
    return hi > lo


def potong(id_, B):
    """-> {indeks kelurahan: [(F, luas)]}, tiap F satu benda tertutup."""
    ki, ka, z, za = D.BENTUK[id_]; n = len(z); c0 = ki[0].copy(); S = []; ti = lambda p, t: np.r_[p - c0, t]
    al = np.vstack([ki, ka]); lo, hi = al.min(0) - 1, al.max(0) + 1; E = np.vstack([e for _, e in B]); E = E[(np.minimum(E[:, 0], E[:, 2]) < hi[0]) & (np.maximum(E[:, 0], E[:, 2]) > lo[0]) & (np.minimum(E[:, 1], E[:, 3]) < hi[1]) & (np.maximum(E[:, 1], E[:, 3]) > lo[1])] - np.r_[c0, c0]
    for i in range(n - 1):
        pl = [[ti(ki[i], i), ti(ka[i], i), ti(ka[i + 1], i + 1), ti(ki[i + 1], i + 1)]]
        for e in E:
            if np.hypot(*(e[2:] - e[:2])) < 1e-6: continue
            pl = [g for q in pl for g in (belah(q, e[:2], e[2:]) if kena(q, e) else [q])]
        S += pl
    # titik berjarak < 1 cm disatukan, lalu disisipkan ke sisi tetangganya supaya jaring rapat
    T = {}; idx = []
    for g in S:
        v = []
        for p in g:
            j = next((i for i, q in T.items() if abs(q[0] - p[0]) < .01 and abs(q[1] - p[1]) < .01), None)
            if j is None: j = len(T); T[j] = np.r_[np.round(p[:2], 3), p[2]]
            if j not in v: v.append(j)
        q = np.array([T[j][:2] for j in v])
        if len(v) > 2 and 2 * D.luas(q) / np.hypot(*(q - np.roll(q, 1, 0)).T).sum() > .012: idx.append(v)      # irisan setipis toleransi dibuang, celahnya ditutup sisipan di bawah
    V = np.array([T[j] for j in range(len(T))]); pl = []
    for v in idx:
        w = []
        for a, b in zip(v, v[1:] + v[:1]):
            d = V[b, :2] - V[a, :2]; L = np.hypot(*d); s = (V[:, :2] - V[a, :2]).dot(d) / L; q = np.abs((V[:, 0] - V[a, 0]) * d[1] - (V[:, 1] - V[a, 1]) * d[0]) / L; m = np.where((q < .012) & (s > 1e-3) & (s < L - 1e-3))[0]; w += [a] + [int(j) for j in m[np.argsort(s[m])]]
        P = V[w]; w = w if sum(D.silang(P[i], P[(i + 1) % len(P)]) for i in range(len(P))) > 0 else w[::-1]; pl.append(w)
    C = np.array([V[w].mean(0) for w in pl]); pem = milik(B, C[:, :2] + c0); st = np.arange(n); zb = lambda t: np.interp(t, st, z); zt = lambda t: np.interp(t, st, za); H = {}
    for k in sorted(set(pem)):
        sisa = [i for i in range(len(pl)) if pem[i] == k]; sisi = {}
        for i in sisa:
            for a, b in zip(pl[i], pl[i][1:] + pl[i][:1]): sisi[a, b] = i
        lihat = set()
        for i0 in sisa:
            if i0 in lihat: continue
            kel = [i0]; lihat.add(i0)
            for i in kel:
                for a, b in zip(pl[i], pl[i][1:] + pl[i][:1]):
                    j = sisi.get((b, a))
                    if j is not None and j not in lihat: lihat.add(j); kel.append(j)
            F = []; A = 0.; p3 = lambda p, f: np.array([p[0] + c0[0], p[1] + c0[1], f(p[2])])
            for i in kel:
                A += D.luas(V[pl[i]])
                for a, b in zip(pl[i], pl[i][1:] + pl[i][:1]):
                    pa, pb = V[a], V[b]; F += [(p3(C[i], zt), p3(pa, zt), p3(pb, zt)), (p3(C[i], zb), p3(pb, zb), p3(pa, zb))]
                    if sisi.get((b, a)) is None: F += [(p3(pa, zb), p3(pb, zb), p3(pb, zt)), (p3(pa, zb), p3(pb, zt), p3(pa, zt))]
            H.setdefault(k, []).append((np.round(np.array(F), 3), A))
    return H


def potong_kabel(p, B):
    """Polyline -> [(kelurahan, polyline)] dipotong di garis batas."""
    lo, hi = p[:, :2].min(0) - 1, p[:, :2].max(0) + 1; a, b = p[0, :2], p[-1, :2]; d = b - a; L2 = d.dot(d); s = (p[:, :2] - a).dot(d) / L2; T = [0., 1.]
    for _, E in B:
        e = E[(np.minimum(E[:, 0], E[:, 2]) < hi[0]) & (np.maximum(E[:, 0], E[:, 2]) > lo[0]) & (np.minimum(E[:, 1], E[:, 3]) < hi[1]) & (np.maximum(E[:, 1], E[:, 3]) > lo[1])]
        for q in e:
            r = q[2:] - q[:2]; c = D.silang(d, r)
            if abs(c) > 1e-9:
                t, u = D.silang(q[:2] - a, r) / c, D.silang(q[:2] - a, d) / c
                if 0 < t < 1 and 0 <= u <= 1: T.append(t)
    T = sorted(T); T = [T[0]] + [v for u, v in zip(T[:-1], T[1:]) if v - u > 1e-6]; T[-1] = 1.; k = milik(B, a + d * ((np.array(T[:-1]) + T[1:]) / 2)[:, None]); R = []; i = 0
    while i < len(k):
        j = i
        while j + 1 < len(k) and k[j + 1] == k[i]: j += 1
        t = np.r_[T[i], s[(s > T[i] + 1e-9) & (s < T[j + 1] - 1e-9)], T[j + 1]]; R.append((k[i], np.c_[[np.interp(t, s, p[:, c]) for c in range(3)]].T)); i = j + 1
    return R


def bungkus(d, nama):
    """Isi folder d -> <nama>.zip tanpa subfolder, lalu d dihapus."""
    with zipfile.ZipFile(nama + ".zip", "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(os.listdir(d), key=lambda f: (f != "tileset.json", f)): z.write(os.path.join(d, f), f)
    shutil.rmtree(d)


def tiles_kabel(L, d):
    """Semua kabel dan tower satu kelurahan -> satu b3dm."""
    P = np.vstack([g[0] for q in L for g in q[3][4]]); F = T3.Kerangka(P.mean(0)); kol = sorted(set(a for q in L for a, _ in q[3][3])); A = []
    for q in L: a = dict(q[3][3]); A.append(dict([(k, round(a[k], 2) if isinstance(a.get(k), float) else a.get(k)) for k in kol], nama=q[3][1], jenis=q[3][2], id=q[1]))
    W = DT.Wadah()
    for i, q in enumerate(L):
        a = dict(q[3][3]); kv = a["tegangan"][:3] if "tegangan" in a else ("150" if a["jalur"][0] == "C" else "500"); g = [F.lokal(v[0]) for v in q[3][4]]; p = F.lokal(q[2])
        if q[0] == "rangka": DT.tower(W, i, g)
        elif q[0] == "isolator": [DT.isolator(W, i, v, kv) for v in g]
        elif q[0] == "jumper": [DT.berkas(W, i, v, kv, 4.) for v in g]
        elif q[0] == "GSW": W.pipa("kawat", i, np.vstack([p[:-1:3], p[-1:]]), .09)
        else: DT.berkas(W, i, np.vstack([p[:-1:3], p[-1:]]), kv)
    B = W.bagian(); T3.b3dm(os.path.join(d, "kabel_tower.b3dm"), T3.glb(B), A)
    return [dict(boundingVolume=T3.kotak(np.vstack([b["V"] for b in B])), transform=F.transform, geometricError=0, content=dict(uri="kabel_tower.b3dm"))], T3.wilayah(P)

if __name__ == "__main__":
    B = baca_batas(); H = D.susun(); kel = {}; cek = []; bersih = lambda s: re.sub("[^A-Za-z0-9]+", "_", s).strip("_")
    nm = lambda k: B[k][0] if k >= 0 else LUAR
    for F0, _, A, w in H:
        R = potong(A["id"], B); v0 = D.volume(F0); cek.append((A["id"], sum(D.volume(F) for v in R.values() for F, _ in v) / v0 - 1)); XY, e = D.MASUK.get(A["id"], (np.zeros((0, 2)), np.zeros(0))); mk = milik(B, XY) if len(XY) else np.zeros(0)
        for k, v in R.items():
            for i, (F, a) in enumerate(v):
                if a < .5: print("serpihan dilewati", A["id"], nm(k)[1], "%.2f m2" % a); continue
                c = nm(k); q = dict(A); m = mk == k if i == 0 else np.zeros(len(mk), bool); vol = D.volume(F)
                q.update(id="%s_%s%s" % (A["id"], bersih(c[1]), "_%d" % (i + 1) if len(v) > 1 else ""), persil_asal=A["id"], kelurahan=c[1], kecamatan=c[0], luas_m2=a, volume_m3=vol, z_bawah=float(F[..., 2].min()), z_atas=float(F[..., 2].max()), masuk_m2=float(m.sum()), masuk_maks=float(e[m].max()) if m.any() else 0., persen_dari_asal=100 * vol / v0)
                g = G.segitiga(F); r = np.array([s.split() for s in g], float).reshape(-1, 4, 3)[:, :3]
                if not D.tertutup(r): print("TIDAK TERTUTUP", q["id"])
                kel.setdefault(k, dict(P=[], K=[]))["P"].append((F, None, q, w if w == "tapak" else ("masuk" if q["masuk_m2"] >= 5 else "ruang")))
    print("selisih volume terbesar %.5f %%" % (100 * max(abs(v) for _, v in cek)))
    tw, S, kabel, iso, jump, lengan = K.susun(); K.cek_jarak(kabel, tw, os.path.join(T3.HASIL, "grids"), T3.BLOK); pj = 0.
    for k in kabel:
        g = k["kabel"][:3] == "GSW"; R = potong_kabel(k["titik"], B)
        for i, (j, p) in enumerate(R):
            c = nm(j); pot = float(np.hypot(*(p[-1] - p[0])[:2])); pj += pot
            if pot < .05: continue
            gid = "kabel_%s_%s_%s_%s%s" % (k["jalur"], k["dari"], k["ke"], k["kabel"], "_%d" % (i + 1) if len(R) > 1 else "")
            kel.setdefault(j, dict(P=[], K=[]))["K"].append(("GSW" if g else k["kabel"].split("_")[1], gid, p, (gid, k["kabel"], k["jenis"], [("kelurahan", c[1]), ("kecamatan", c[0]), ("jalur", k["jalur"]), ("dari_tower", k["dari"]), ("ke_tower", k["ke"]), ("panjang_bentang_m", float(k["L"])), ("panjang_di_kelurahan_m", pot), ("andongan_m", float(k["sag"])), ("mutu", "perkiraan" if g else k["mutu"])], [(np.vstack([p[:-1:8], p[-1:]]), D.T3.R_GSW if g else D.T3.R_KABEL, 4)], p)))
    print("panjang kabel: potongan %.1f m, asal %.1f m" % (pj, sum(np.hypot(*(k["titik"][-1] - k["titik"][0])[:2]) for k in kabel))); tk = dict(zip(sorted(tw), milik(B, np.array([[tw[t]["x"], tw[t]["y"]] for t in sorted(tw)]))))
    for t, j in tk.items():
        q = tw[t]; c = nm(j); R = K.rangka(q, lengan[t])
        for n, L in (("rangka", [(g, D.T3.R_KAKI if i < 4 else D.T3.R_SIKU, 3) for i, g in enumerate(R)]), ("isolator", [(i["p"], D.T3.R_ISO, 4) for i in iso if i["tower"] == t]), ("jumper", [(i["p"], D.T3.R_KABEL * .8, 4) for i in jump if i["tower"] == t])):
            if L: gid = "tower_%s_%s" % (t, n); kel.setdefault(j, dict(P=[], K=[]))["K"].append((n, gid, np.vstack([g[0] for g in L]), (gid, "%s %s" % (t, n), "tower" if n == "rangka" else n, [("tower", t), ("kelurahan", c[1]), ("kecamatan", c[0]), ("jalur", q["jalur"]), ("tipe", q["jenis"]), ("tegangan", q["kv"] + " kV (perkiraan)"), ("tinggi_m", q["z_puncak"] - q["z_tanah"])], L)))
    ring = []
    for k, v in sorted(kel.items(), key=lambda q: nm(q[0])):
        c = nm(k); n = bersih(c[1]); d = os.path.join(OUT, "_".join(s for s in (bersih(c[0]), n) if s))
        if not os.path.isdir(d): os.makedirs(d)
        if v["P"]: D.citygml(v["P"], "persil_ruang_3d_%s.gml" % n, "Persil ruang 3D %s" % c[1], KOLOM, d)
        if v["K"]:
            W = {}; G.OUT = d
            for w, g, _, _ in v["K"]: W.setdefault(w, []).append(g)
            G.tulis("kabel_tower_%s.gml" % n, "Kabel dan tower %s" % c[1], np.vstack([q[2] for q in v["K"]]), [G.objek(*q[3]) for q in v["K"]] + [u"<app:appearanceMember><app:Appearance><app:theme>warna</app:theme>"] + [u"<app:surfaceDataMember><app:X3DMaterial><gml:name>%s</gml:name><app:diffuseColor>%.2f %.2f %.2f</app:diffuseColor>%s</app:X3DMaterial></app:surfaceDataMember>" % ((w,) + T3.BAHAN[w] + ("".join("<app:target>#%s_g</app:target>" % g for g in s),)) for w, s in sorted(W.items())] + [u"</app:Appearance></app:appearanceMember>"])
        e = os.path.join(OUT_T, os.path.basename(d))
        t = os.path.join(e, "tmp"); os.makedirs(t); D.tiles(v["P"], t, .16); f = os.path.join(t, "tileset.json"); J = json.load(open(f)); anak, bv = tiles_kabel(v["K"], t); J = J["root"]; r = np.array([J["boundingVolume"]["region"], bv["region"]])
        J["boundingVolume"]["region"] = [float(q) for q in np.r_[r[:, :2].min(0), r[:, 2:4].max(0), r[:, 4].min(), r[:, 5].max()]]; J["children"] = anak + J["children"]; T3.simpan(f, J, 2000); bungkus(t, os.path.join(e, n))
        rb = [q for _, _, q, _ in v["P"] if q["jenis"] == "ruang bebas"]; ring.append([c[0], c[1], c[2], len(rb), "%.0f" % sum(q["luas_m2"] for q in rb), "%.0f" % sum(q["volume_m3"] for q in rb), " ".join(sorted(t for t in tk if tk[t] == k))]); print("%-18s %-20s %-16s persil %2d luas %6s volume %8s tower %s" % tuple(ring[-1]))
    with open(os.path.join(OUT, "ringkasan.csv"), "wb") as f: w = csv.writer(f); w.writerow(["kecamatan", "kelurahan", "kabupaten_kota", "jumlah_persil_ruang_bebas", "luas_ruang_bebas_m2", "volume_ruang_bebas_m3", "tower"]); w.writerows(ring)
