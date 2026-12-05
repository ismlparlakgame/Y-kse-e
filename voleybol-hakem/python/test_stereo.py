"""Kamerasiz dogruluk testi - ESKI 4 kamera (ikili kamera, ucgenleme) modu.

Not: Varsayilan sistem artik 2 telefonla (her dip cizgiye bir telefon) calisir;
onun testi test_simulasyon.py'dir. Bu dosya eski 4 kameralik modu (ayarlar.json
icinde "yarilar") denemek icin saklanmistir.

Sanal sahada iki sanal 30 fps kamera kurar (dip cizgi arkasi + file kosesi),
cizgilerin yakinina dusen yuzlerce atis uretir ve sistemin buldugu temas
noktasini gercegiyle karsilastirir. Gercege yakin olmasi icin:
  - kameralar ayni anda kare cekmez, saatleri arasinda fark vardir
  - piksel gurultusu ve kayip kareler vardir
  - kalibrasyon da gurultulu tiklamalarla yapilir
  - topun hava direnci ve donusu (topspin) vardir

Bolumler:
  1. Yere dusen atislar: temas noktasi hatasi ve IN/OUT dogrulugu
  2. Oyuncu temaslari (manset/plonjon, yerden 0.2-1.0 m) gercek sekmelerle
     karisik: sahte sekme orani, eski ve yeni yontem
  3. Dikkat dagiticilar (oyuncularin kafasi, elleri, ayaklari, lekeler):
     eski (karede tek aday) ve yeni (cok aday + iki kamera + 3B takip) yontem

Calistirma:  python test_stereo.py
"""
import argparse
import collections
import math

import numpy as np

from hakem import saha
from hakem.kalibrasyon import KameraModeli, kalibre_et
from hakem.karar import karar_ver
from hakem.takip import YariTakip
from hakem.ucgenleme import eslestir_ve_ucgenle, ofset_tahmin_et
from hakem.yorunge import temas_adaylari, temas_hesapla

G = np.array([0, 0, -9.81])
SURTUNME = 0.036   # 1/m, voleybol topu icin yaklasik hava direnci katsayisi


def bakan_kamera(konum, hedef, boyut=(1920, 1080), yatay_aci=70.0):
    konum, hedef = np.array(konum, float), np.array(hedef, float)
    ileri = hedef - konum
    ileri /= np.linalg.norm(ileri)
    sag = np.cross(ileri, [0, 0, 1])
    sag /= np.linalg.norm(sag)
    asagi = np.cross(ileri, sag)
    R = np.vstack([sag, asagi, ileri])
    import cv2
    rvec = cv2.Rodrigues(R)[0]
    tvec = -R @ konum
    w, h = boyut
    f = (w / 2) / math.tan(math.radians(yatay_aci) / 2)
    K = [[f, 0, w / 2], [0, f, h / 2], [0, 0, 1]]
    return KameraModeli(K, np.zeros(5), rvec, tvec, boyut)


def gorunur(kam, X):
    uv = kam.projeksiyon(X)
    Xc = (kam.R @ np.asarray(X).reshape(-1, 3).T + kam.tvec).T
    w, h = kam.boyut
    ok = (Xc[:, 2] > 0) & (uv[:, 0] >= 0) & (uv[:, 0] < w) & (uv[:, 1] >= 0) & (uv[:, 1] < h)
    return uv, ok


def _simule(p0, v0, topspin, dt=0.0005, sure_sonra=0.4, oyuncu=None):
    """oyuncu: (yukseklik, fonksiyon). Top bu yukseklige inince oyuncu vurur:
    fonksiyon(v) yeni hizi verir. Donus: zamanlar, konumlar, yer temasi (t, xy),
    oyuncu temasi (t, xyz)."""
    p, v = np.array(p0, float), np.array(v0, float)
    ek = np.array([0, 0, -topspin])
    ts, ps = [0.0], [p.copy()]
    t, temas, o_temas = 0.0, None, None
    while t < 4:
        a = G + ek - SURTUNME * np.linalg.norm(v) * v
        v = v + a * dt
        p = p + v * dt
        t += dt
        if oyuncu is not None and o_temas is None and temas is None and \
                p[2] <= oyuncu[0] and v[2] < 0:
            o_temas = (t, p.copy())
            v = np.asarray(oyuncu[1](v.copy()), float)
        if temas is None and p[2] <= saha.TOP_YARICAP and v[2] < 0:
            temas = (t, p[:2].copy())
            v = np.array([v[0] * 0.75, v[1] * 0.75, -v[2] * 0.65])
            p[2] = saha.TOP_YARICAP
        ts.append(t)
        ps.append(p.copy())
        son = temas or o_temas
        if son is not None and t > son[0] + sure_sonra:
            break
    return np.array(ts), np.array(ps), temas, o_temas


def simule_et(p0, v0, topspin, dt=0.0005, sure_sonra=0.4):
    """Donus: zamanlar, konumlar, gercek temas (t, xy)."""
    ts, ps, temas, _ = _simule(p0, v0, topspin, dt, sure_sonra)
    return ts, ps, temas


def oyuncu_vurusu(rng):
    """Yere degmeden once oyuncunun topa vurmasi (manset, plonjon...).

    Donus: (temas yuksekligi, yeni hiz fonksiyonu, tur adi)
    """
    h = rng.uniform(0.2, 1.0)
    tur = rng.choice(["manset", "plonjon", "sekme_benzeri"])

    def yeni_hiz(v):
        vxy, vz = v[:2], v[2]
        if tur == "manset":         # top yukari, rastgele yone
            aci = rng.uniform(0, 2 * np.pi)
            yatay = rng.uniform(0, 4) * np.array([np.cos(aci), np.sin(aci)])
            return np.append(yatay, rng.uniform(3, 8))
        if tur == "plonjon":        # elden/koldan sekip yukari firlar
            yatay = vxy * rng.uniform(-0.3, 0.6) + rng.normal(0, 1.5, 2)
            return np.append(yatay, -vz * rng.uniform(0.6, 1.5))
        # en zor durum: yerden sekme gibi (ayni yon, daha yavas)
        return np.append(vxy * rng.uniform(0.6, 0.9), -vz * rng.uniform(0.5, 0.85))
    return h, yeni_hiz, tur


def atis_uret(rng, sapma_std=0.12):
    """A yarisinda bir cizginin yakinina dusen bir atis."""
    tur = rng.choice(["sol", "sag", "dip"])
    sapma = rng.normal(0, sapma_std)
    if tur == "sol":
        hedef = np.array([sapma, rng.uniform(1, 8)])
    elif tur == "sag":
        hedef = np.array([9 - sapma, rng.uniform(1, 8)])
    else:
        hedef = np.array([rng.uniform(0.5, 8.5), sapma])
    p0 = np.array([rng.uniform(1, 8), rng.uniform(9.5, 13), rng.uniform(2.6, 3.4)])
    T = rng.uniform(0.45, 1.1)          # ucus suresi: smac ~0.5 s, plase ~1 s
    topspin = rng.uniform(0, 3)
    nisan = hedef.copy()
    for _ in range(6):                  # hava direnci ve donuse ragmen hedefe dusmesi icin
        d = np.append(nisan, saha.TOP_YARICAP) - p0
        v0 = (d - 0.5 * (G + [0, 0, -topspin]) * T ** 2) / T
        _, _, temas = simule_et(p0, v0, topspin)
        if temas is None:
            break
        nisan = nisan + (hedef - temas[1])
    return p0, v0, topspin


def kamera_ornekle(kam, ts, ps, rng, faz, gecikme, piksel_gurultu, kayip, fps=30):
    """Kameranin cektigi karelerdeki top konumu (zaman damgasi ile)."""
    kare_t = np.arange(faz, ts[-1], 1 / fps)
    X = np.array([np.interp(kare_t, ts, ps[:, i]) for i in range(3)]).T
    uv, ok = gorunur(kam, X)
    uv = uv + rng.normal(0, piksel_gurultu, uv.shape)
    ok &= rng.random(len(ok)) > kayip
    damga = kare_t + gecikme + rng.normal(0, 0.002, len(kare_t))
    return np.column_stack([damga, uv])[ok]


def gurultulu_kalibrasyon(gercek, rng, tiklama_hatasi=1.5):
    ref = saha.referans_noktalari(2.43)
    dunya = np.array(list(ref.values()))
    uv, ok = gorunur(gercek, dunya)
    uv = uv + rng.normal(0, tiklama_hatasi, uv.shape)
    return kalibre_et(dunya[ok], uv[ok], gercek.boyut, yatay_gorus_acisi_derece=72.0)


def temas_bul(t, X):
    """Ana programdaki gibi temas adaylarini sirayla dener.

    Donus: (eski, yeni). eski: sekme dogrulamasi olmadan ilk aday (eski yontem),
    yeni: yerden sekme olarak kabul edilen (veya belirsiz) ilk aday.
    """
    eski = yeni = None
    for k, i in enumerate(temas_adaylari(t, X)):
        r = temas_hesapla(t, X, i)
        if k == 0:
            eski = r
        if r is not None and r["tur"] in ("yer", "belirsiz"):
            yeni = r
            break
    return eski, yeni


def karar_of(r):
    return karar_ver(r["xy"], r["sigma_m"], yerden_kesin=r.get("tur", "yer") == "yer")


def kararlari_say(kararlar, tahmin, gercek):
    if tahmin["karar"] == "KARARSIZ":
        kararlar["kararsiz"] += 1
    elif tahmin["karar"] == gercek:
        kararlar["dogru"] += 1
    else:
        kararlar["yanlis"] += 1


def kararlari_yaz(baslik, k):
    print(f"{baslik}dogru {k['dogru']}, yanlis {k['yanlis']}, kararsiz {k['kararsiz']}  "
          f"(dogruluk, karar verilenlerde: %{100*k['dogru']/max(1,k['dogru']+k['yanlis']):.1f})")


def iz_hesapla(kamA, kamB, tA, tB, en_fazla_px=6):
    ofset = ofset_tahmin_et(kamA, tA, kamB, tB)
    if ofset is None:
        return None
    t, X, h = eslestir_ve_ucgenle(kamA, tA, kamB, tB, ofset)
    iyi = h < en_fazla_px
    return t[iyi], X[iyi], ofset


def bolum_gercek(a, rng, gercekA, gercekB, kamA, kamB):
    """1. bolum: yere dusen atislarda temas noktasi dogrulugu."""
    print("\n=== 1. Yere dusen atislar (dogruluk) ===")
    hatalar, sigmalar, ofset_hata = [], [], []
    kararlar = {"dogru": 0, "yanlis": 0, "kararsiz": 0}
    eski_k = {"dogru": 0, "yanlis": 0, "kararsiz": 0}
    turler = collections.Counter()
    yanlislar = []
    gecikme_farki = 0.015
    for _ in range(a.atis):
        p0, v0, spin = atis_uret(rng)
        ts, ps, temas = simule_et(p0, v0, spin)
        if temas is None:
            continue
        tA = kamera_ornekle(gercekA, ts, ps, rng, rng.uniform(0, 1 / 30), 0.0, a.piksel, a.kayip)
        tB = kamera_ornekle(gercekB, ts, ps, rng, rng.uniform(0, 1 / 30), gecikme_farki,
                            a.piksel, a.kayip)
        iz = iz_hesapla(kamA, kamB, tA, tB)
        if iz is None:
            continue
        t, X, ofset = iz
        ofset_hata.append(abs(ofset + gecikme_farki) * 1000)
        eski, sonuc = temas_bul(t, X)
        if eski is None:
            continue
        gercek = karar_ver(temas[1], 0.0)["karar"]
        kararlari_say(eski_k, karar_ver(eski["xy"], eski["sigma_m"]), gercek)
        turler[sonuc["tur"] if sonuc is not None else eski["tur"]] += 1
        if sonuc is None:
            continue
        hata = np.linalg.norm(sonuc["xy"] - temas[1])
        hatalar.append(hata)
        sigmalar.append(sonuc["sigma_m"])
        tahmin = karar_of(sonuc)
        kararlari_say(kararlar, tahmin, gercek)
        if tahmin["karar"] not in ("KARARSIZ", gercek):
            yanlislar.append((karar_ver(temas[1], 0.0)["cizgiye_mesafe_cm"], tahmin))

    h = np.array(hatalar) * 100
    n = sum(turler.values())
    print(f"Degerlendirilen atis: {n}")
    print(f"Kamera saat farki tahmini hatasi: ortalama {np.mean(ofset_hata):.1f} ms")
    print(f"Temas noktasi hatasi: medyan {np.median(h):.1f} cm, ortalama {np.mean(h):.1f} cm, "
          f"%90'i {np.percentile(h, 90):.1f} cm'nin altinda, en kotu {h.max():.1f} cm")
    print(f"Sistemin kendi hesapladigi hata payi (ortalama 1 sigma): {np.mean(sigmalar)*100:.1f} cm")
    print(f"Sekme dogrulamasi: yerden sekme kabul {turler['yer']}, belirsiz (KARARSIZ) "
          f"{turler['belirsiz']}, reddedildi {turler['oyuncu'] + turler['saha_disi'] + turler['tutarsiz']}")
    kararlari_yaz("Kararlar: ", kararlar)
    kararlari_yaz("Eski yontem (sekme dogrulamasi yok): ", eski_k)
    for gercek_mesafe, t in yanlislar[:5]:
        print(f"  yanlis: gercek mesafe {gercek_mesafe} cm -> {t}")


def bolum_oyuncu(a, rng, gercekA, gercekB, kamA, kamB):
    """2. bolum: oyuncu temaslari (manset, plonjon) ile gercek sekmeler karisik."""
    print(f"\n=== 2. Oyuncu temaslari + gercek sekmeler karisik ({a.oyuncu} atis) ===")
    dilimler = [(0.2, 0.3), (0.3, 0.45), (0.45, 0.6), (0.6, 1.0)]
    say = {d: collections.Counter() for d in dilimler}
    gercek_say = collections.Counter()
    for _ in range(a.oyuncu):
        p0, v0, spin = atis_uret(rng, sapma_std=1.5)    # sahanin her yerine
        oyuncu = rng.random() < 0.6
        vurus = oyuncu_vurusu(rng) if oyuncu else None
        ts, ps, temas, o_temas = _simule(p0, v0, spin,
                                         oyuncu=None if vurus is None else vurus[:2])
        if (temas is None) == (o_temas is None):
            continue
        tA = kamera_ornekle(gercekA, ts, ps, rng, rng.uniform(0, 1 / 30), 0.0, a.piksel, a.kayip)
        tB = kamera_ornekle(gercekB, ts, ps, rng, rng.uniform(0, 1 / 30), 0.015, a.piksel, a.kayip)
        iz = iz_hesapla(kamA, kamB, tA, tB)
        if iz is None:
            continue
        eski, yeni = temas_bul(iz[0], iz[1])
        if o_temas is not None:
            d = next(d for d in dilimler if d[0] <= vurus[0] <= d[1])
            c = say[d]
            c["n"] += 1
            if eski is not None:
                c["eski"] += 1
                c["eski_inout"] += karar_ver(eski["xy"], eski["sigma_m"])["karar"] != "KARARSIZ"
            if yeni is not None:
                c["yeni"] += 1
                c["yeni_inout"] += karar_of(yeni)["karar"] != "KARARSIZ"
        else:
            gercek_say["n"] += 1
            if eski is not None:
                gercek_say["eski"] += 1
            if yeni is not None:
                gercek_say["yeni"] += 1
                gercek_say["yeni_" + yeni["tur"]] += 1
                k = karar_of(yeni)["karar"]
                if k != "KARARSIZ":
                    gercek_say["karar"] += 1
                    gercek_say["yanlis"] += k != karar_ver(temas[1], 0.0)["karar"]

    toplam = collections.Counter()
    for c in say.values():
        toplam.update(c)
    n = max(1, toplam["n"])
    print(f"Oyuncu temasi (yere degmeden): {toplam['n']}")
    print(f"  Eski yontem: sahte sekme {toplam['eski']} (%{100*toplam['eski']/n:.0f}), "
          f"bunlardan IN/OUT karari verilen {toplam['eski_inout']} (%{100*toplam['eski_inout']/n:.0f})")
    print(f"  Yeni yontem: sahte sekme {toplam['yeni']} (%{100*toplam['yeni']/n:.0f}), "
          f"bunlardan IN/OUT karari verilen {toplam['yeni_inout']} (%{100*toplam['yeni_inout']/n:.0f}), "
          f"geri kalani KARARSIZ")
    for d in dilimler:
        c = say[d]
        print(f"    temas yuksekligi {d[0]:.2f}-{d[1]:.2f} m: {c['n']:3d} temas, sahte sekme "
              f"eski {c['eski']:3d}, yeni {c['yeni']:3d} (IN/OUT {c['yeni_inout']})")
    g = gercek_say
    print(f"Gercek yere sekme: {g['n']}, eski yontem buldu {g['eski']}, yeni yontem kabul etti "
          f"{g['yeni_yer']} + belirsiz {g['yeni_belirsiz']}; IN/OUT karari {g['karar']}, yanlis {g['yanlis']}")


# ---------------------------------------------------------------------------
# 3. bolum: oyuncularin kafasi, elleri, ayaklari ve rastgele lekeler (dikkat
# dagiticilar) goruntudeyken topun bulunmasi
# ---------------------------------------------------------------------------

def oyuncular_uret(rng, n=3):
    """Sahada hareket eden oyuncular. Donus: fonksiyon(t) -> [(X, yaricap_m, tur)]"""
    oyuncular = []
    for _ in range(n):
        b0 = np.array([rng.uniform(0.5, 8.5), rng.uniform(0.5, 8.5)])
        aci = rng.uniform(0, 2 * np.pi)
        v = rng.uniform(0, 3) * np.array([np.cos(aci), np.sin(aci)])
        ziplama = rng.uniform(0, 1.5) if rng.random() < 0.4 else None
        eller = [(rng.normal(0, 1, 3), rng.uniform(1, 2), rng.uniform(0, 6)) for _ in range(2)]
        adim = (rng.uniform(1.5, 2.5), rng.uniform(0, 6))
        oyuncular.append((b0, v, ziplama, eller, adim))

    def nesneler(t):
        sonuc = []
        for b0, v, ziplama, eller, (f_adim, faz_adim) in oyuncular:
            b = b0 + v * t
            dz = 0.0
            if ziplama is not None and t > ziplama:
                dz = max(0.0, 3.0 * (t - ziplama) - 0.5 * 9.81 * (t - ziplama) ** 2)
            kafa = np.array([b[0], b[1], 1.75 + dz])
            sonuc.append((kafa, 0.10, "kafa"))
            for k, (yon, f, faz) in enumerate(eller):
                yon = yon / np.linalg.norm(yon)
                el = kafa + [0.3 if k else -0.3, 0, -0.5] + 0.3 * np.sin(2 * np.pi * f * t + faz) * yon
                sonuc.append((el, 0.05, "el"))
            for k in (0, 1):
                kaldir = 0.12 * max(0.0, np.sin(2 * np.pi * f_adim * t + faz_adim + k * np.pi))
                sonuc.append((np.array([b[0] + (0.15 if k else -0.15), b[1], 0.06 + kaldir + dz]),
                              0.08, "ayak"))
        return sonuc
    return nesneler


YUVARLAKLIK = {"top": (0.70, 0.95), "kafa": (0.65, 0.95), "el": (0.55, 0.85),
               "ayak": (0.55, 0.70), "leke": (0.55, 0.90)}


def kamera_adaylari(kam, ts, ps, nesneler, rng, faz, gecikme, piksel_gurultu, kayip, fps=30):
    """Her kare icin goruntudeki adaylar: (damga, N x 5 [u, v, r, yuvarlaklik, top_mu])."""
    kare_t = np.arange(faz, ts[-1], 1 / fps)
    Xtop = np.array([np.interp(kare_t, ts, ps[:, i]) for i in range(3)]).T
    w, h = kam.boyut
    f = kam.K[0, 0]
    kareler = []
    for k, t in enumerate(kare_t):
        liste = [(Xtop[k], saha.TOP_YARICAP, "top")] if rng.random() > kayip else []
        if nesneler is not None:
            liste += [n for n in nesneler(t) if rng.random() < 0.8]
        satirlar = []
        for X, yaricap, tur in liste:
            Xc = kam.R @ X + kam.tvec.ravel()
            if Xc[2] <= 0.3:
                continue
            u, v = kam.projeksiyon(X)[0] + rng.normal(0, piksel_gurultu, 2)
            if not (0 <= u < w and 0 <= v < h):
                continue
            r = f * yaricap / Xc[2] * rng.uniform(0.85, 1.2)
            satirlar.append((u, v, r, rng.uniform(*YUVARLAKLIK[tur]), tur == "top"))
        if nesneler is not None:
            for _ in range(rng.poisson(0.7)):        # rastgele lekeler (isik, golge...)
                satirlar.append((rng.uniform(0, w), rng.uniform(0, h), rng.uniform(4, 25),
                                 rng.uniform(*YUVARLAKLIK["leke"]), False))
        satirlar = [s for s in satirlar if 4 <= s[2] <= 60]
        damga = t + gecikme + rng.normal(0, 0.002)
        kareler.append((damga, np.array(satirlar, dtype=float).reshape(-1, 5)))
    return kareler


def eski_secim(kareler):
    """Eski tespit: her karede tek aday (yuvarlak + bir onceki konuma yakin)."""
    sonuc, son, son_t = [], None, None
    for t, a in kareler:
        if len(a) == 0:
            if son_t is not None and t - son_t > 0.3:
                son = None
            continue
        skor = a[:, 3] * 2
        if son is not None:
            skor = skor - np.hypot(a[:, 0] - son[0], a[:, 1] - son[1]) / 200.0
        b = a[np.argmax(skor)]
        son, son_t = b[:2], t
        sonuc.append((t, b[0], b[1]))
    return np.array(sonuc).reshape(-1, 3)


def yeni_secim_iz(kamA, kamB, karelerA, karelerB, aday_sayisi=8):
    """Yeni yontem: karede birkac aday + iki kamera uyumu + 3B takip."""
    def adaylar(a):
        puan = 0.5 + 0.5 * np.clip((a[:, 3] - 0.55) / 0.45, 0, 1)
        sira = np.argsort(-puan)[:aday_sayisi]
        return np.column_stack([a[sira, :3], puan[sira]])

    def calistir(ofset, bulundu):
        yt = YariTakip(kamA, kamB, {}, en_fazla_px=8)
        yt.ofset_ayarla(ofset, bulundu)
        for t, a in karelerB:
            yt.kare_ekle(1, t, adaylar(a))
        for t, a in karelerA:
            yt.kare_ekle(0, t, adaylar(a))
        yt.isle()
        return yt.secilen(0)[:, :3], yt.secilen(1)[:, :3]

    a, b = calistir(0.0, False)            # saat farki henuz bilinmiyor
    if len(a) < 12 or len(b) < 12:
        return None
    ofset = ofset_tahmin_et(kamA, a, kamB, b)
    if ofset is None:
        return None
    a, b = calistir(ofset, True)           # calisan sistemdeki gibi: saat farki biliniyor
    t, X, h = eslestir_ve_ucgenle(kamA, a, kamB, b, ofset)
    iyi = h < 6
    return t[iyi], X[iyi], ofset


def bolum_engel(a, rng, gercekA, gercekB, kamA, kamB):
    print(f"\n=== 3. Dikkat dagiticilar: 3 oyuncunun kafasi, elleri, ayaklari + lekeler "
          f"({a.engel} atis) ===")
    yontemler = ["eski, engelsiz", "eski, engelli", "yeni, engelsiz", "yeni, engelli"]
    st = {y: {"dogru": 0, "yanlis": 0, "kararsiz": 0, "kacan": 0, "hata": [], "nokta": 0,
              "dogru_nokta": 0} for y in yontemler}
    for _ in range(a.engel):
        p0, v0, spin = atis_uret(rng)
        ts, ps, temas = simule_et(p0, v0, spin)
        if temas is None:
            continue
        nesneler = oyuncular_uret(rng)
        fA, fB = rng.uniform(0, 1 / 30), rng.uniform(0, 1 / 30)
        tohum = int(rng.integers(1 << 30))
        gercek = karar_ver(temas[1], 0.0)["karar"]
        for y in yontemler:
            r2 = np.random.default_rng(tohum)       # ayni atis, ayni gurultu
            engel = nesneler if "engelli" in y else None
            kA_ = kamera_adaylari(gercekA, ts, ps, engel, r2, fA, 0.0, a.piksel, a.kayip)
            kB_ = kamera_adaylari(gercekB, ts, ps, engel, r2, fB, 0.015, a.piksel, a.kayip)
            if y.startswith("eski"):
                iz = iz_hesapla(kamA, kamB, eski_secim(kA_), eski_secim(kB_))
            else:
                iz = yeni_secim_iz(kamA, kamB, kA_, kB_)
            s = st[y]
            if iz is None or len(iz[0]) < 5:
                s["kacan"] += 1
                continue
            t, X, _ = iz
            dogru = np.array([np.interp(t, ts, ps[:, i]) for i in range(3)]).T
            s["nokta"] += len(t)
            s["dogru_nokta"] += int(np.sum(np.linalg.norm(X - dogru, axis=1) < 0.3))
            _, sonuc = temas_bul(t, X)
            if sonuc is None:
                s["kacan"] += 1
                continue
            s["hata"].append(np.linalg.norm(sonuc["xy"] - temas[1]) * 100)
            kararlari_say(s, karar_of(sonuc), gercek)
    for y in yontemler:
        s = st[y]
        h = f"{np.median(s['hata']):5.1f}" if s["hata"] else "    -"
        print(f"  {y:15s}: dogru {s['dogru']:3d}, yanlis {s['yanlis']:2d}, kararsiz {s['kararsiz']:3d}, "
              f"temas bulunamadi {s['kacan']:3d} | temas hatasi medyan {h} cm | "
              f"3B noktalarin %{100*s['dogru_nokta']/max(1,s['nokta']):.0f}'i gercekten top")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--atis", type=int, default=300, help="1. bolum: yere dusen atis sayisi")
    ap.add_argument("--oyuncu", type=int, default=200,
                    help="2. bolum: oyuncu temasi + gercek sekme karisik atis sayisi (0 = atla)")
    ap.add_argument("--engel", type=int, default=100,
                    help="3. bolum: oyuncu kafasi/eli gibi dikkat dagiticili atis sayisi (0 = atla)")
    ap.add_argument("--piksel", type=float, default=1.0, help="top tespitindeki piksel hatasi")
    ap.add_argument("--kayip", type=float, default=0.1, help="topun bulunamadigi kare orani")
    ap.add_argument("--tohum", type=int, default=1)
    a = ap.parse_args()
    rng = np.random.default_rng(a.tohum)

    gercekA = bakan_kamera((4.5, -6.0, 5.0), (4.5, 4.0, 0.0))     # dip cizgi arkasi
    gercekB = bakan_kamera((-4.0, 12.0, 4.0), (3.5, 4.5, 0.0))    # file kosesi (disarida)
    kamA = gurultulu_kalibrasyon(gercekA, rng)
    kamB = gurultulu_kalibrasyon(gercekB, rng)
    print(f"Kalibrasyon hatasi: A {kamA.hata_px:.2f} px, B {kamB.hata_px:.2f} px")
    print(f"Kamera konum hatasi: A {np.linalg.norm(kamA.konum - gercekA.konum)*100:.1f} cm, "
          f"B {np.linalg.norm(kamB.konum - gercekB.konum)*100:.1f} cm")

    if a.atis > 0:
        bolum_gercek(a, rng, gercekA, gercekB, kamA, kamB)
    if a.oyuncu > 0:
        bolum_oyuncu(a, np.random.default_rng(a.tohum + 1000), gercekA, gercekB, kamA, kamB)
    if a.engel > 0:
        bolum_engel(a, np.random.default_rng(a.tohum + 2000), gercekA, gercekB, kamA, kamB)


if __name__ == "__main__":
    main()
