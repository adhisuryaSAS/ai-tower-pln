# -*- coding: utf-8 -*-
"""
Ubah model kabel terukur jadi CityGML 2.0.
    python buat_citygml.py                      # kabel + tower
    python buat_citygml.py --tekstur <folder>   # ikut membuat tanah (DTM 5 m) berfoto, jpg X_Y_1.jpg per petak 100 m
Koordinat EPSG:23834 (TM-3 48.2), Z = tinggi elipsoid seperti point cloud.
"""
from __future__ import print_function, division
import io, os, shutil, sys
import numpy as np
import kabel_terukur as K
from buat_3dtiles import tabung, petak, BAHAN, BLOK, HASIL, R_KABEL, R_GSW, R_KAKI, R_SIKU, R_ISO

OUT = os.path.join(K.AKAR, "HASIL_CITYGML")
KEPALA = u"""<?xml version="1.0" encoding="UTF-8"?>
<core:CityModel xmlns:core="http://www.opengis.net/citygml/2.0" xmlns:gen="http://www.opengis.net/citygml/generics/2.0" xmlns:dem="http://www.opengis.net/citygml/relief/2.0" xmlns:app="http://www.opengis.net/citygml/appearance/2.0" xmlns:gml="http://www.opengis.net/gml" xmlns:xlink="http://www.w3.org/1999/xlink" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:schemaLocation="http://www.opengis.net/citygml/generics/2.0 http://schemas.opengis.net/citygml/generics/2.0/generics.xsd http://www.opengis.net/citygml/relief/2.0 http://schemas.opengis.net/citygml/relief/2.0/relief.xsd http://www.opengis.net/citygml/appearance/2.0 http://schemas.opengis.net/citygml/appearance/2.0/appearance.xsd">
<gml:description>Koordinat EPSG:23834, Z = tinggi elipsoid WGS84 (m)</gml:description>
<gml:name>%s</gml:name>
<gml:boundedBy><gml:Envelope srsName="urn:ogc:def:crs:EPSG::23834" srsDimension="3"><gml:lowerCorner>%.3f %.3f %.3f</gml:lowerCorner><gml:upperCorner>%.3f %.3f %.3f</gml:upperCorner></gml:Envelope></gml:boundedBy>
"""


def tulis(nama, judul, P, isi):
    a, b = P.min(0), P.max(0)
    with io.open(os.path.join(OUT, nama), "w", encoding="utf-8") as f:
        f.write(KEPALA % ((judul,) + tuple(a) + tuple(b)))
        for s in isi: f.write(s + u"\n")
        f.write(u"</core:CityModel>\n")


def segitiga(T, fmt="%.3f"):
    """T (n,3,3) -> posList tertutup per segitiga, yang luasnya nol dibuang."""
    T = np.round(T, 3); T = T[np.linalg.norm(np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]), axis=1) > 1e-5]; f = " ".join([fmt] * 12)
    return [f % tuple(r) for r in np.concatenate([T, T[:, :1]], 1).reshape(-1, 12)]


def objek(gid, nama, kelas, atribut, garis, sumbu=None):
    """garis: [(polyline, jari-jari, sisi)] -> GenericCityObject, LoD1 = garis sumbu, LoD2 = bentuk 3D."""
    s = [u'<core:cityObjectMember><gen:GenericCityObject gml:id="%s"><gml:name>%s</gml:name>' % (gid, nama)]
    for k, v in atribut:
        if v is None: continue
        s.append(u'<gen:%sAttribute name="%s"><gen:value>%s</gen:value></gen:%sAttribute>' % (("string", k, v, "string") if not isinstance(v, float) else ("double", k, "%.2f" % v, "double")))
    s.append(u"<gen:class>%s</gen:class>" % kelas)
    if sumbu is not None: s.append(u'<gen:lod1Geometry><gml:MultiCurve srsName="urn:ogc:def:crs:EPSG::23834" srsDimension="3"><gml:curveMember><gml:LineString><gml:posList srsDimension="3">%s</gml:posList></gml:LineString></gml:curveMember></gml:MultiCurve></gen:lod1Geometry>' % " ".join("%.3f" % v for v in sumbu.ravel()))
    s.append(u'<gen:lod2Geometry><gml:MultiSurface gml:id="%s_g" srsName="urn:ogc:def:crs:EPSG::23834" srsDimension="3">' % gid)
    for p, r, n in garis:
        V, _, I = tabung(p, r, n); s += [u'<gml:surfaceMember><gml:Polygon><gml:exterior><gml:LinearRing><gml:posList srsDimension="3">%s</gml:posList></gml:LinearRing></gml:exterior></gml:Polygon></gml:surfaceMember>' % q for q in segitiga(V[I].reshape(-1, 3, 3))]
    s.append(u"</gml:MultiSurface></gen:lod2Geometry></gen:GenericCityObject></core:cityObjectMember>"); return u"\n".join(s)


def kabel_tower():
    tw, S, kabel, iso, jump, lengan = K.susun(); K.cek_jarak(kabel, tw, os.path.join(HASIL, "grids"), BLOK); isi = []; warna = {}; semua = []
    for k in kabel:
        p = k["titik"]; g = k["kabel"][:3] == "GSW"; gid = "kabel_%s_%s_%s_%s" % (k["jalur"], k["dari"], k["ke"], k["kabel"]); q = np.nanmin(k["jarak"]) if np.isfinite(k["jarak"]).any() else None
        isi.append(objek(gid, k["kabel"], k["jenis"], [("jalur", k["jalur"]), ("dari_tower", k["dari"]), ("ke_tower", k["ke"]), ("panjang_bentang_m", float(k["L"])), ("andongan_m", float(k["sag"])), ("jarak_terdekat_m", None if q is None else float(q)), ("mutu", "perkiraan" if g else k["mutu"])],
                         [(np.vstack([p[:-1:8], p[-1:]]), R_GSW if g else R_KABEL, 4)], p)); warna.setdefault("GSW" if g else k["kabel"].split("_")[1], []).append(gid); semua.append(p)
    for t in sorted(tw):
        q = tw[t]; R = K.rangka(q, lengan[t]); semua.append(np.vstack(R))
        for n, G in (("rangka", [(g, R_KAKI if i < 4 else R_SIKU, 3) for i, g in enumerate(R)]), ("isolator", [(i["p"], R_ISO, 4) for i in iso if i["tower"] == t]), ("jumper", [(i["p"], R_KABEL * .8, 4) for i in jump if i["tower"] == t])):
            if not G: continue
            gid = "tower_%s_%s" % (t, n); warna.setdefault(n, []).append(gid)
            isi.append(objek(gid, "%s %s" % (t, n), "tower" if n == "rangka" else n, [("tower", t), ("jalur", q["jalur"]), ("tipe", q["jenis"]), ("tegangan", q["kv"] + " kV (perkiraan)"), ("tinggi_m", q["z_puncak"] - q["z_tanah"]), ("z_tanah_m", q["z_tanah"])], G))
    isi.append(u"<app:appearanceMember><app:Appearance><app:theme>warna</app:theme>"); isi += [u"<app:surfaceDataMember><app:X3DMaterial><gml:name>%s</gml:name><app:diffuseColor>%s</app:diffuseColor>%s</app:X3DMaterial></app:surfaceDataMember>" % (n, "%.2f %.2f %.2f" % BAHAN[n], "".join('<app:target>#%s_g</app:target>' % g for g in v)) for n, v in sorted(warna.items())]; isi.append(u"</app:Appearance></app:appearanceMember>")
    tulis("kabel_tower.gml", "Kabel dan tower transmisi", np.vstack(semua), isi); print("kabel_tower.gml: %d kabel, %d tower, %d objek" % (len(kabel), len(tw), sum(map(len, warna.values()))))


def tanah(tek):
    Q, _ = petak(); d = os.path.join(OUT, "tekstur"); X = np.arange(0, 101, 5.); m = len(X); A = []; B = []; semua = []
    if not os.path.isdir(d): os.makedirs(d)
    a = (np.arange(m - 1)[:, None] * m + np.arange(m - 1)[None]).ravel(); I = np.c_[a, a + 1, a + m, a + 1, a + m + 1, a + m].reshape(-1, 3); UV = np.c_[np.tile(X / 100, m), np.repeat(X / 100, m)]; tc = ["%.2f %.2f %.2f %.2f %.2f %.2f %.2f %.2f" % tuple(UV[np.r_[i, i[0]]].ravel()) for i in I]
    for x, y in Q:
        gx = np.tile(x + .5 + X, m); gy = np.repeat(y + .5 + X, m); z = K.sampel_grid(os.path.join(HASIL, "grids"), BLOK, gx, gy)[1]; ok = np.isfinite(z) & (np.abs(z) < 400)
        if ok.mean() < .3: continue
        P = np.c_[gx, gy, np.where(ok, z, np.median(z[ok]))]; n = "t_%d_%d" % (x, y); semua.append(P); T = P[I]
        pl = ["%.1f %.1f %.2f %.1f %.1f %.2f %.1f %.1f %.2f %.1f %.1f %.2f" % tuple(r) for r in np.concatenate([T, T[:, :1]], 1).reshape(-1, 12)]
        A.append(u'<dem:reliefComponent><dem:TINRelief gml:id="%s"><dem:lod>2</dem:lod><dem:tin><gml:TriangulatedSurface gml:id="%s_s" srsName="urn:ogc:def:crs:EPSG::23834" srsDimension="3"><gml:trianglePatches>' % (n, n) + u"\n".join(u'<gml:Triangle><gml:exterior><gml:LinearRing gml:id="%s_%d"><gml:posList srsDimension="3">%s</gml:posList></gml:LinearRing></gml:exterior></gml:Triangle>' % (n, i, v) for i, v in enumerate(pl)) + u"</gml:trianglePatches></gml:TriangulatedSurface></dem:tin></dem:TINRelief></dem:reliefComponent>")
        B.append(u'<app:surfaceDataMember><app:ParameterizedTexture><app:imageURI>tekstur/%s.jpg</app:imageURI><app:mimeType>image/jpeg</app:mimeType><app:wrapMode>clamp</app:wrapMode><app:target uri="#%s_s"><app:TexCoordList>' % (n, n) + u"\n".join(u'<app:textureCoordinates ring="#%s_%d">%s</app:textureCoordinates>' % (n, i, v) for i, v in enumerate(tc)) + u"</app:TexCoordList></app:target></app:ParameterizedTexture></app:surfaceDataMember>")
        shutil.copyfile(os.path.join(tek, "%d_%d_1.jpg" % (x, y)), os.path.join(d, n + ".jpg"))
    tulis("permukaan_tanah.gml", "Permukaan tanah sepanjang jalur", np.vstack(semua), [u'<core:cityObjectMember><dem:ReliefFeature gml:id="tanah"><gml:name>Permukaan tanah</gml:name><dem:lod>2</dem:lod>'] + A + [u"</dem:ReliefFeature></core:cityObjectMember>", u"<app:appearanceMember><app:Appearance><app:theme>foto</app:theme>"] + B + [u"</app:Appearance></app:appearanceMember>"]); print("permukaan_tanah.gml: %d petak" % len(A))


if __name__ == "__main__":
    if not os.path.isdir(OUT): os.makedirs(OUT)
    kabel_tower()
    if "--tekstur" in sys.argv: tanah(sys.argv[sys.argv.index("--tekstur") + 1])
