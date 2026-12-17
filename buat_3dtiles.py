# -*- coding: utf-8 -*-
"""
Ubah model kabel terukur jadi 3D Tiles 1.0 (b3dm/pnts).
    python buat_3dtiles.py                      # kabel + tower + titik tower
    python buat_3dtiles.py --tekstur <folder>   # ikut membuat permukaan berfoto (petak 100 m, jpg X_Y_0.jpg dan X_Y_1.jpg)
Ketinggian 3D Tiles = elipsoid, sama dengan Z point cloud, jadi tidak perlu koreksi geoid.
"""
from __future__ import print_function, division
import io, json, os, struct, sys
import numpy as np
import kabel_terukur as K

AKAR = K.AKAR; OUT = os.path.join(AKAR, "HASIL_3DTILES"); HASIL = os.path.join(AKAR, "hasil_olah_data"); BLOK = ("Blok_A_B", "Blok_C_D")
R_KABEL, R_GSW, R_KAKI, R_SIKU, R_ISO = .18, .11, .16, .07, .22      # jari-jari tampilan (m), sengaja lebih tebal dari aslinya
BAHAN = {"fasa1": (1, .10, .08), "fasa2": (1, .72, .02), "fasa3": (.05, .30, 1), "GSW": (.10, .75, .25), "rangka": (.62, .65, .69), "isolator": (.35, .09, .04), "jumper": (1, .42, .02)}


def ecef(p):
    lo, la = [np.radians(v) for v in K.ke_lonlat(p[:, 0], p[:, 1])]; a = 6378137.; f = 1 / 298.257223563; e2 = f * (2 - f); N = a / np.sqrt(1 - e2 * np.sin(la) ** 2); h = p[:, 2]
    return np.c_[(N + h) * np.cos(la) * np.cos(lo), (N + h) * np.cos(la) * np.sin(lo), (N * (1 - e2) + h) * np.sin(la)]


class Kerangka(object):
    """Kerangka lokal timur-utara-atas di satu titik TM-3."""
    def __init__(o, c):
        c = np.asarray(c, float); o.o = ecef(c[None])[0]; lo, la = [np.radians(float(v[0])) for v in K.ke_lonlat(c[:1], c[1:2])]
        o.M = np.array([[-np.sin(lo), np.cos(lo), 0], [-np.sin(la) * np.cos(lo), -np.sin(la) * np.sin(lo), np.cos(la)], [np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)]])
        o.transform = [float(v) for v in np.r_[np.c_[o.M, np.zeros(3)].ravel(), o.o, 1]]
    def lokal(o, p): return (ecef(p) - o.o).dot(o.M.T)


def kotak(q):
    a, b = q.min(0), q.max(0); c = (a + b) / 2; h = np.maximum((b - a) / 2, .1); return dict(box=[float(v) for v in (c[0], c[1], c[2], h[0], 0, 0, 0, h[1], 0, 0, 0, h[2])])


def tabung(p, r, n=6):
    """Polyline -> tabung bersisi n: titik, normal, indeks."""
    t = np.vstack([p[1:2] - p[:1], p[2:] - p[:-2], p[-1:] - p[-2:-1]]); t = t / np.maximum(np.linalg.norm(t, axis=1), 1e-9)[:, None]
    a = np.where(np.abs(t[:, 2:]) > .9, [[1., 0, 0]], [[0, 0, 1.]]) if len(p) < 3 else np.repeat([[0, 0, 1.]] if abs(t[0, 2]) < .9 else [[1., 0, 0]], len(p), 0)
    u = np.cross(t, a); u /= np.maximum(np.linalg.norm(u, axis=1), 1e-9)[:, None]; v = np.cross(t, u); w = np.arange(n) * 2 * np.pi / n
    N = u[:, None] * np.cos(w)[None, :, None] + v[:, None] * np.sin(w)[None, :, None]; V = p[:, None] + N * r; i = np.arange(len(p) - 1)[:, None] * n; j = np.arange(n); k = (j + 1) % n
    I = np.stack([i + j, i + n + j, i + k, i + k, i + n + j, i + n + k], -1) if hasattr(np, "stack") else np.concatenate([q[..., None] for q in (i + j, i + n + j, i + k, i + k, i + n + j, i + n + k)], -1)
    return V.reshape(-1, 3), N.reshape(-1, 3), I.reshape(-1)


def yup(q): return np.c_[q[:, 0], q[:, 2], -q[:, 1]].astype("<f4")


def pad(b, n, c=b" "): return b + c * (-len(b) % n)


def glb(bagian, jpg=None):
    """bagian: daftar dict(nama, V, I, batch, N|UV). Satu primitif per bahan."""
    B = []; bv = []; ac = []; pr = []; mt = []
    def tambah(x, tipe, ct, target, mm=False):
        b = pad(x.tobytes(), 4, b"\0"); bv.append(dict(buffer=0, byteOffset=sum(map(len, B)), byteLength=x.nbytes, target=target)); B.append(b)
        a = dict(bufferView=len(bv) - 1, componentType=ct, count=len(x), type=tipe)
        if mm: a.update(min=[float(v) for v in x.min(0)], max=[float(v) for v in x.max(0)])
        ac.append(a); return len(ac) - 1
    for g in bagian:
        at = dict(POSITION=tambah(yup(g["V"]), "VEC3", 5126, 34962, True), _BATCHID=tambah(g["batch"].astype("<f4"), "SCALAR", 5126, 34962))
        if "N" in g: at["NORMAL"] = tambah(yup(g["N"]), "VEC3", 5126, 34962)
        if "UV" in g: at["TEXCOORD_0"] = tambah(g["UV"].astype("<f4"), "VEC2", 5126, 34962)
        pr.append(dict(attributes=at, indices=tambah(g["I"].astype("<u4"), "SCALAR", 5125, 34963), material=len(mt), mode=4))
        if jpg: mt.append(dict(name="ortho", doubleSided=True, pbrMetallicRoughness=dict(baseColorTexture=dict(index=0), metallicFactor=0., roughnessFactor=1.), extensions=dict(KHR_materials_unlit={})))
        else: w = ([float(v) for v in BAHAN[g["nama"]]] + [1.])[:4]; mt.append(dict(name=g["nama"], doubleSided=True, alphaMode="BLEND" if w[3] < 1 else "OPAQUE", pbrMetallicRoughness=dict(baseColorFactor=w, metallicFactor=0., roughnessFactor=.7)))      # warna keempat = tembus pandang
    J = dict(asset=dict(version="2.0", generator="buat_3dtiles.py"), scene=0, scenes=[dict(nodes=[0])], nodes=[dict(mesh=0)], meshes=[dict(primitives=pr)], materials=mt, accessors=ac)
    if jpg:
        bv.append(dict(buffer=0, byteOffset=sum(map(len, B)), byteLength=len(jpg))); B.append(pad(jpg, 4, b"\0"))
        J.update(images=[dict(bufferView=len(bv) - 1, mimeType="image/jpeg")], samplers=[dict(magFilter=9729, minFilter=9987, wrapS=33071, wrapT=33071)], textures=[dict(source=0, sampler=0)], extensionsUsed=["KHR_materials_unlit"])
    b = b"".join(B); J.update(bufferViews=bv, buffers=[dict(byteLength=len(b))]); j = pad(json.dumps(J, separators=(",", ":")).encode("ascii"), 4)
    return struct.pack("<4sII", b"glTF", 2, 28 + len(j) + len(b)) + struct.pack("<I4s", len(j), b"JSON") + j + struct.pack("<I4s", len(b), b"BIN\0") + b


def b3dm(path, isi, atribut):
    """atribut: daftar dict, satu per batch."""
    n = len(atribut); f = json.dumps(dict(BATCH_LENGTH=n), separators=(",", ":")).encode("ascii"); f += b" " * (-(28 + len(f)) % 8)
    t = pad(json.dumps(dict((k, [a[k] for a in atribut]) for k in atribut[0]), separators=(",", ":")).encode("ascii"), 8) if n else b""; isi = pad(isi, 8, b"\0")
    with open(path, "wb") as h: h.write(struct.pack("<4s6I", b"b3dm", 1, 28 + len(f) + len(t) + len(isi), len(f), 0, len(t), 0) + f + t + isi)


def simpan(path, root, ge):
    with io.open(path, "w", encoding="ascii") as f: f.write(json.dumps(dict(asset=dict(version="1.0", gltfUpAxis="Y"), geometricError=ge, root=root), indent=1).encode("ascii").decode("ascii"))


def wilayah(P):
    """Bounding region dari titik TM-3."""
    lo, la = K.ke_lonlat(P[:, 0], P[:, 1]); d = 2e-7; return dict(region=[float(np.radians(lo.min()) - d), float(np.radians(la.min()) - d), float(np.radians(lo.max()) + d), float(np.radians(la.max()) + d), float(P[:, 2].min() - 2), float(P[:, 2].max() + 2)])


def gabung(L):
    """[(nama, batch, polyline lokal, jari-jari, sisi)] -> bagian per bahan."""
    D = {}
    for nm, b, p, r, n in L:
        V, N, I = tabung(p, r, n); d = D.setdefault(nm, [[], [], [], [], 0]); d[0].append(V); d[1].append(N); d[2].append(I + d[4]); d[3].append(np.full(len(V), b)); d[4] += len(V)
    return [dict(nama=k, V=np.vstack(d[0]), N=np.vstack(d[1]), I=np.concatenate(d[2]), batch=np.concatenate(d[3])) for k, d in sorted(D.items())]


def folder(n):
    d = os.path.join(OUT, n)
    if not os.path.isdir(d): os.makedirs(d)
    return d


def kabel_tower():
    tw, S, kabel, iso, jump, lengan = K.susun(); K.cek_jarak(kabel, tw, os.path.join(HASIL, "grids"), BLOK); rk = dict((t, K.rangka(tw[t], lengan[t])) for t in tw); d = folder("kabel_tower"); anak = []; semua = []
    kunci = sorted(set((k["jalur"], k["dari"], k["ke"]) for k in kabel))
    for j, a, b in kunci:
        v = [k for k in kabel if (k["jalur"], k["dari"], k["ke"]) == (j, a, b)]; P = np.vstack([k["titik"] for k in v]); F = Kerangka(P.mean(0)); L = []; A = []
        for i, k in enumerate(v):
            p = k["titik"]; p = np.vstack([p[:-1:4], p[-1:]]); g = k["kabel"][:3] == "GSW"; L.append(("GSW" if g else k["kabel"].split("_")[1], i, F.lokal(p), R_GSW if g else R_KABEL, 6))
            q = np.nanmin(k["jarak"]) if np.isfinite(k["jarak"]).any() else None
            A.append(dict(nama=k["kabel"], jenis=k["jenis"], jalur=j, dari=a, ke=b, panjang_m=round(float(k["L"]), 1), andongan_m=round(float(k["sag"]), 2), jarak_terdekat_m=None if q is None else round(float(q), 1), mutu="perkiraan" if g else k["mutu"]))
        B = gabung(L); f = "kabel_%s_%s_%s.b3dm" % (j, a, b); b3dm(os.path.join(d, f), glb(B), A); anak.append(dict(boundingVolume=kotak(np.vstack([g["V"] for g in B])), transform=F.transform, geometricError=0, content=dict(uri=f))); semua.append(P)
    for t in sorted(tw):
        q = tw[t]; P = np.vstack(rk[t]); F = Kerangka([q["x"], q["y"], q["z_tanah"]]); L = [("rangka", 0, F.lokal(g), R_KAKI if i < 4 else R_SIKU, 4) for i, g in enumerate(rk[t])]
        L += [("isolator", 1, F.lokal(i["p"]), R_ISO, 6) for i in iso if i["tower"] == t] + [("jumper", 2, F.lokal(i["p"]), R_KABEL * .8, 6) for i in jump if i["tower"] == t]
        A = [dict(nama=t + " " + n, jenis=n, tower=t, jalur=q["jalur"], tipe=q["jenis"], tinggi_m=round(q["z_puncak"] - q["z_tanah"], 1), x_tm3=round(q["x"], 2), y_tm3=round(q["y"], 2), z_tanah=round(q["z_tanah"], 2)) for n in ("rangka", "isolator", "jumper")]
        B = gabung(L); f = "tower_%s.b3dm" % t; b3dm(os.path.join(d, f), glb(B), A); anak.append(dict(boundingVolume=kotak(np.vstack([g["V"] for g in B])), transform=F.transform, geometricError=0, content=dict(uri=f))); semua.append(P)
    bv = wilayah(np.vstack(semua)); simpan(os.path.join(d, "tileset.json"), dict(boundingVolume=bv, geometricError=400, refine="ADD", children=anak), 2000); print("kabel_tower", len(anak), "petak"); return bv


def titik_tower():
    """Point cloud asli tiap tower (LAS potongan tahap 6) -> pnts."""
    src = os.path.join(HASIL, "tower", "clips"); d = folder("titik_tower"); anak = []; semua = []
    for f in sorted(x for x in os.listdir(src) if x.lower().endswith(".las")):
        b = open(os.path.join(src, f), "rb").read(); off, = struct.unpack("<I", b[96:100]); fm = bytearray(b[104:105])[0]; rl, n = struct.unpack("<HI", b[105:111]); s = struct.unpack("<6d", b[131:179]); c = {2: 20, 3: 28}.get(fm & 63)
        d0 = [("p", "<i4", 3), ("z", "V%d" % (rl - 12))] if c is None else [("p", "<i4", 3), ("a", "V%d" % (c - 12)), ("rgb", "<u2", 3)] + ([("z", "V%d" % (rl - c - 6))] if rl > c + 6 else []); r = np.frombuffer(b[off:off + rl * n], np.dtype(d0))[::max(1, n // 200000)]
        P = r["p"] * np.array(s[:3]) + np.array(s[3:]); C = r["rgb"] if c else np.full((len(r), 3), 190, "<u2"); C = (C // 256 if C.max() > 255 else C).astype("u1"); F = Kerangka(P.mean(0)); q = F.lokal(P).astype("<f4")
        j = json.dumps(dict(POINTS_LENGTH=len(q), POSITION=dict(byteOffset=0), RGB=dict(byteOffset=12 * len(q)))).encode("ascii"); j += b" " * (-(28 + len(j)) % 8); h = pad(q.tobytes() + C.tobytes(), 8, b"\0"); nm = os.path.splitext(f)[0] + ".pnts"
        with open(os.path.join(d, nm), "wb") as o: o.write(struct.pack("<4s6I", b"pnts", 1, 28 + len(j) + len(h), len(j), len(h), 0, 0) + j + h)
        anak.append(dict(boundingVolume=kotak(q), transform=F.transform, geometricError=0, content=dict(uri=nm))); semua.append(np.array([P.min(0), P.max(0)]))
    bv = wilayah(np.vstack(semua)); simpan(os.path.join(d, "tileset.json"), dict(boundingVolume=bv, geometricError=60, refine="ADD", children=anak), 2000); print("titik_tower", len(anak)); return bv


def petak():
    """Petak 100 m dalam koridor 75 m dari sumbu jalur."""
    tw, S, kabel, _, _, _ = K.susun(); Q = set()
    for k in kabel:
        for x, y, _ in k["titik"][::10]:
            for a in range(-75, 76, 25):
                for b in range(-75, 76, 25): Q.add((int((x + a) // 100) * 100, int((y + b) // 100) * 100))
    return sorted(Q), tw


def permukaan(tek):
    Q, tw = petak(); d = folder("permukaan"); anak = []; semua = []; gd = os.path.join(HASIL, "grids"); X = np.arange(101.)
    gx = np.concatenate([np.tile(x + .5 + X, 101) for x, y in Q]); gy = np.concatenate([np.repeat(y + .5 + X, 101) for x, y in Q]); zm, dt = K.sampel_grid(gd, BLOK, gx, gy); z = np.where(np.isfinite(zm), np.where(zm > dt, zm, dt), dt)
    for t in tw.values(): m = np.hypot(gx - t["x"], gy - t["y"]) < 13; z[m] = dt[m]
    for i, (x, y) in enumerate(Q):
        Z = z[i * 10201:(i + 1) * 10201]; D = dt[i * 10201:(i + 1) * 10201]; ok = np.isfinite(Z) & (np.abs(Z) < 400)
        if ok.mean() < .3: continue
        Z = np.where(ok, Z, np.median(D[np.isfinite(D)])); P = np.c_[gx[i * 10201:(i + 1) * 10201], gy[i * 10201:(i + 1) * 10201], Z]; F = Kerangka([x + 50.5, y + 50.5, float(np.median(Z))]); V = F.lokal(P); UV = np.c_[np.tile(X / 100, 101), np.repeat(1 - X / 100, 101)]; nm = []
        for l, st in ((0, 1), (1, 4)):
            s = np.arange(0, 101, st); m = len(s); g = (s[:, None] * 101 + s[None]).ravel(); a = (np.arange(m - 1)[:, None] * m + np.arange(m - 1)[None]).ravel(); I = np.c_[a, a + 1, a + m, a + 1, a + m + 1, a + m].ravel(); f = "p_%d_%d_%s.b3dm" % (x, y, "detail" if l == 0 else "ringan")
            with open(os.path.join(tek, "%d_%d_%d.jpg" % (x, y, l)), "rb") as h: jpg = h.read()
            b3dm(os.path.join(d, f), glb([dict(nama="ortho", V=V[g], UV=UV[g], I=I, batch=np.zeros(m * m))], jpg), [dict(nama="permukaan")]); nm.append(f)
        bv = kotak(V); anak.append(dict(boundingVolume=bv, transform=F.transform, geometricError=8, refine="REPLACE", content=dict(uri=nm[1]), children=[dict(boundingVolume=bv, geometricError=0, content=dict(uri=nm[0]))])); semua.append(np.array([P.min(0), P.max(0)]))
    bv = wilayah(np.vstack(semua)); simpan(os.path.join(d, "tileset.json"), dict(boundingVolume=bv, geometricError=400, refine="ADD", children=anak), 2000); print("permukaan", len(anak), "petak"); return bv


if __name__ == "__main__":
    if "--daftar-petak" in sys.argv:
        for q in petak()[0]: print("%d,%d" % q)
        sys.exit()
    B = {"kabel_tower": kabel_tower()}
    B["titik_tower"] = titik_tower()
    if "--tekstur" in sys.argv: B["permukaan"] = permukaan(sys.argv[sys.argv.index("--tekstur") + 1])
    # tileset gabungan: kabel + tower + permukaan
    u = [n for n in ("permukaan", "kabel_tower") if os.path.exists(os.path.join(OUT, n, "tileset.json"))]
    for n in u:
        if n not in B: B[n] = json.load(open(os.path.join(OUT, n, "tileset.json")))["root"]["boundingVolume"]
    r = np.array([B[n]["region"] for n in u]); bv = dict(region=[float(v) for v in np.r_[r[:, :2].min(0), r[:, 2:4].max(0), r[:, 4].min(), r[:, 5].max()]])
    simpan(os.path.join(OUT, "tileset.json"), dict(boundingVolume=bv, geometricError=1000, refine="ADD", children=[dict(boundingVolume=B[n], geometricError=400, content=dict(uri=n + "/tileset.json")) for n in u]), 4000)
