# -*- coding: utf-8 -*-
"""
Bentuk rinci tower dan kabel untuk 3D Tiles: baja siku, penguat tambahan, pondasi, isolator piringan, kabel berkas.
Posisi dan ukuran utama dari kabel_terukur. Penguat kecil, pondasi, piringan, dan jumlah kabel per berkas = perkiraan bentuk umum, bukan hasil ukur.
"""
from __future__ import print_function, division
import numpy as np
import buat_3dtiles as T3

BAHAN = {"baja": (.78, .81, .84), "beton": (.62, .60, .56), "porselen": (.30, .10, .045), "aluminium": (.92, .93, .95), "kawat": (.70, .73, .76), "fiting": (.36, .38, .40)}
T3.BAHAN.update(BAHAN)
unit = lambda v: v / max(np.linalg.norm(v), 1e-9)


class Wadah(object):
    """Kumpulan segitiga per bahan."""
    def __init__(o): o.D = {}
    def tambah(o, nm, b, V, N, I): d = o.D.setdefault(nm, [[], [], [], [], 0]); d[0].append(V); d[1].append(N); d[2].append(I + d[4]); d[3].append(np.full(len(V), b)); d[4] += len(V)
    def bagian(o): return [dict(nama=k, V=np.vstack(d[0]), N=np.vstack(d[1]), I=np.concatenate(d[2]), batch=np.concatenate(d[3])) for k, d in sorted(o.D.items())]
    def siku(o, b, p, q, w, pusat, kaki=False):
        """Baja siku (profil L) dari p ke q, sayap selebar w."""
        d = unit(q - p); m = np.r_[pusat - (p + q)[:2] / 2, 0]; m = m - d * m.dot(d)
        if np.linalg.norm(m) < .05: m = np.cross(d, [0, 0, 1.]) if abs(d[2]) < .9 else np.array([1., 0, 0])
        m = unit(m); s = np.cross(d, m); e = [unit(m + s), unit(m - s)] if kaki else [s, m]
        for i in (0, 1): o.tambah("baja", b, np.array([p, p + e[i] * w, q + e[i] * w, q]), np.repeat([-e[1 - i]], 4, 0), np.array([0, 1, 2, 0, 2, 3]))
    def putar(o, nm, b, p, q, s, r, n=10):
        """Benda putar pada sumbu p-q: jari-jari r di jarak s."""
        d = unit(q - p); u = unit(np.cross(d, [0, 0, 1.] if abs(d[2]) < .9 else [1., 0, 0])); v = np.cross(d, u); a = np.arange(n) * 2 * np.pi / n; R = u * np.cos(a)[:, None] + v * np.sin(a)[:, None]
        V = p + d * s[:, None, None] + R * r[:, None, None]; N = R * np.maximum(np.gradient(s), 1e-3)[:, None, None] - d * np.gradient(r)[:, None, None]; N /= np.linalg.norm(N, axis=2)[..., None]
        i = np.arange(len(s) - 1)[:, None] * n; j = np.arange(n); k = (j + 1) % n; I = np.concatenate([x[..., None] for x in (i + j, i + k, i + n + j, i + k, i + n + k, i + n + j)], -1); o.tambah(nm, b, V.reshape(-1, 3), N.reshape(-1, 3), I.reshape(-1))
    def pipa(o, nm, b, p, r, n=6): V, N, I = T3.tabung(p, r, n); o.tambah(nm, b, V, N, I)


def tower(o, b, G):
    """G = garis K.rangka dalam koordinat lokal (4 kaki dulu, lalu panel badan, lalu lengan)."""
    zt = G[0][0, 2] + 3.; kaki = [g.copy() for g in G[:4]]
    for g in kaki: g[0] += (g[1] - g[0]) * 3. / (g[1, 2] - g[0, 2])
    c = np.mean([g[0, :2] for g in kaki], 0)
    for g in kaki:
        for p, q in zip(g[:-1], g[1:]): o.siku(b, p, q, .30, c, True)
        o.putar("beton", b, g[0] - [0, 0, 1.2], g[0] + [0, 0, .45], np.array([0, .9, .9, 1.65, 1.65]), np.array([.9, .9, .42, .42, 0.]), 12)
    i = 4
    while i + 8 < len(G) and len(G[i + 8]) == 5:
        for k in range(4):
            (a, bm), (am, bk) = G[i + 2 * k], G[i + 2 * k + 1]; h = bk[2] - a[2]; la, lb = np.linalg.norm(am - a), np.linalg.norm(bm - bk); s = la / (la + lb); x = a + (bm - a) * s
            for p, q in ((a, bm), (am, bk)): o.siku(b, p, q, .15, c)
            f = lambda p, q, t: p + (q - p) * t
            if h > 3: o.siku(b, f(a, bk, s), f(am, bm, s), .09, c)
            if h > 4.5:
                for p, q in ((a, bk), (am, bm)): o.siku(b, f(p, x, .5), f(p, q, s / 2), .07, c); o.siku(b, f(q, x, .5), f(q, p, (1 - s) / 2), .07, c)
        r = G[i + 8]
        for p, q in zip(r[:-1], r[1:]): o.siku(b, p, q, .15, c)
        i += 9
        if (i - 4) // 9 % 3 == 0: o.siku(b, r[0], r[2], .09, c); o.siku(b, r[1], r[3], .09, c)
    for g in G[i:]: o.siku(b, g[0], g[-1], .13 if np.linalg.norm(g[0] - g[-1]) > 2.5 else .08, c)


def isolator(o, b, p, kv):
    """Renteng piringan, plus cincin di ujung kabel untuk 500 kV."""
    p, q = (p[0], p[-1]) if p[0][2] > p[-1][2] else (p[-1], p[0]); L = np.linalg.norm(q - p); d = unit(q - p); t = .25; n = max(int((L - 2 * t) / .17), 1); a = t + np.arange(n)[:, None] * (L - 2 * t) / n
    o.pipa("fiting", b, np.array([p, q]), .035); o.putar("porselen", b, p, q, (a + [0, .03, .06, .10]).ravel(), np.tile([.06, .17, .155, .06], n))
    if kv == "500": u = unit(np.cross(d, [0, 0, 1.] if abs(d[2]) < .9 else [1., 0, 0])); v = np.cross(d, u); w = np.linspace(0, 2 * np.pi, 17)[:, None]; o.pipa("fiting", b, q - d * .35 + (u * np.cos(w) + v * np.sin(w)) * .38, .035, 5)


def berkas(o, b, p, kv, jarak=50.):
    """Konduktor: 4 kabel per fasa untuk 500 kV, 2 untuk 150 kV, dengan pengatur jarak tiap 50 m."""
    d = unit((p[-1] - p[0]) * [1, 1, 0]); n = np.array([-d[1], d[0], 0]); h = .225; S = [(h, h), (-h, h), (-h, -h), (h, -h)] if kv == "500" else [(h, 0), (-h, 0)]; T = [n * i + np.array([0, 0, j]) for i, j in S]
    for t in T: o.pipa("aluminium", b, p + t, .08)
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    for x in np.arange(jarak / 2, s[-1], jarak):
        m = np.array([np.interp(x, s, p[:, k]) for k in range(3)])
        for i in range(len(T) if len(T) > 2 else 1): o.pipa("fiting", b, np.array([m + T[i], m + T[(i + 1) % len(T)]]), .07, 5)
