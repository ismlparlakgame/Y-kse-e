"""Kamerasiz dogruluk testi - 2 telefon, her dip cizgiye bir telefon.

Sanal sahada iki sanal telefon kurar (A dip cizgisi ve B dip cizgisi; her biri
cizginin uzantisinda, yan cizginin disinda, cizgi boyunca bakiyor), dip
cizgilere yakin dusen atislar uretir ve sistemin buldugu temas noktasini
gercegiyle karsilastirir. Gercege yakin olmasi icin:
  - telefon kareyi sabit aralikla ceker ama kare bilgisayara Wi-Fi / USB
    uzerinden oynayarak (gecikme, ara sira takilma) ve bazen hic ulasmadan
    gelir; zaman damgalari duzenlenerek (ve duzenlenmeden) denenir
  - top tespitinde piksel gurultusu, bulunamayan kareler, boyut gurultusu
  - kalibrasyon gurultulu tiklamalarla yapilir (gorus acisi da tam bilinmez)
  - hava direnci, top donusu ve sekme katsayilari atistan atisa degisir
    (sistem bunlari bilmez)

Bolumler:
  0. Geri sarma (2 dakikalik kayit) mantik testi (hizli, ekran acmaz)
  1. Senaryolar (yerlesim, cozunurluk, USB / Wi-Fi, zaman duzenleme acik/kapali):
     dip cizgiye yakin dusen atislar + cizgiden uzak dusen atislar + oyuncu
     temaslari (yere degmeden, 0.2-1 m) -> temas hatasi, yanlis karar,
     KARARSIZ ve sahte sekme oranlari
  2. Dikkat dagiticilar (cizgi yakinindaki oyuncularin kafasi, elleri,
     ayakkabilari, lekeler): tam takip zinciriyle

Calistirma:  python test_simulasyon.py          (veya test.bat; ~5-10 dk)
             python test_simulasyon.py --hizli  (az atisla, ~2 dk)
"""
import argparse
import collections
import math
import multiprocessing
import os
import time

import numpy as np

from hakem import saha
from hakem.kalibrasyon import kalibre_et
from hakem.kamera import zamanlari_duzenle
from hakem.karar import cizgi_karari, karar_ver
from hakem.saha import DIP_CIZGILERI, cizgi_noktalari
from hakem.takip2b import KameraTakip
from hakem.tek_kamera import BoyutOgrenici, TekKamera, temas_ara
from hakem.yerlesim import gorunur_mu, onerilen_bakis

G = np.array([0, 0, -9.81])
CIZGILER = ("A_dip_cizgi", "B_dip_cizgi")

# Baglanti profilleri: gecikme oynamasi (ms, duzgun dagilim), kayip kare orani,
# takilma (sivrilme) olasiligi ve ortalama ek gecikmesi
BAGLANTI = {
    "usb":  {"oynama_ms": (1, 3), "kayip": 0.01, "sivrilme": 0.0, "sivrilme_ms": 0},
    "wifi": {"oynama_ms": (5, 20), "kayip": 0.04, "sivrilme": 0.03, "sivrilme_ms": 50},
}

# Cizgiye yakin dusmesine ragmen saha disinda (yan cizgi) kalan kose atislari
# icin dogru cevap da IN/OUT'tur (genel saha karari, karar_ver).


# ---------------------------------------------------------------------------
# Fizik ve atislar
# ---------------------------------------------------------------------------

def simule(p0, v0, fizik, dt=0.0005, sure_sonra=0.45, oyuncu=None):
    """Topun yolu. fizik: surtunme (1/m), topspin (m/s2), e_dikey, e_yatay.
    oyuncu: (yukseklik, yeni_hiz_fonksiyonu): top bu yukseklige inince oyuncu vurur.
    Donus: zamanlar, konumlar, yer temasi (t, xy) veya None, oyuncu temasi (t, xyz) veya None."""
    p, v = np.array(p0, float), np.array(v0, float)
    ek = np.array([0, 0, -fizik["topspin"]])
    ts, ps = [0.0], [p.copy()]
    t, temas, o_temas = 0.0, None, None
    while t < 4:
        a = G + ek - fizik["surtunme"] * np.linalg.norm(v) * v
        v = v + a * dt
        p = p + v * dt
        t += dt
        if oyuncu is not None and o_temas is None and temas is None and \
                p[2] <= oyuncu[0] and v[2] < 0:
            o_temas = (t, p.copy())
            v = np.asarray(oyuncu[1](v.copy()), float)
        if temas is None and p[2] <= saha.TOP_YARICAP and v[2] < 0:
            temas = (t, p[:2].copy())
            v = np.array([v[0] * fizik["e_yatay"], v[1] * fizik["e_yatay"], -v[2] * fizik["e_dikey"]])
            p[2] = saha.TOP_YARICAP
        ts.append(t)
        ps.append(p.copy())
        son = temas or o_temas
        if son is not None and t > son[0] + sure_sonra:
            break
    return np.array(ts), np.array(ps), temas, o_temas


def oyuncu_vurusu(rng):
    """Yere degmeden once oyuncunun topa vurmasi (manset, plonjon, ayak...)."""
    h = rng.uniform(0.2, 1.0)
    tur = rng.choice(["manset", "plonjon", "sekme_benzeri"])

    def yeni_hiz(v):
        vxy, vz = v[:2], v[2]
        if tur == "manset":
            aci = rng.uniform(0, 2 * np.pi)
            yatay = rng.uniform(0, 4) * np.array([np.cos(aci), np.sin(aci)])
            return np.append(yatay, rng.uniform(3, 8))
        if tur == "plonjon":
            yatay = vxy * rng.uniform(-0.3, 0.6) + rng.normal(0, 1.5, 2)
            return np.append(yatay, -vz * rng.uniform(0.6, 1.5))
        return np.append(vxy * rng.uniform(0.6, 0.9), -vz * rng.uniform(0.5, 0.85))
    return h, yeni_hiz, tur


def rastgele_fizik(rng):
    return {"surtunme": rng.uniform(0.030, 0.042), "topspin": rng.uniform(0, 3),
            "e_dikey": rng.uniform(0.55, 0.75), "e_yatay": rng.uniform(0.65, 0.85)}


def dip_atisi(rng, cizgi_adi, tur="yakin", sapma_std=0.12, oyuncu=None):
    """Bir dip cizginin yakinina (veya uzagina) dusen atis.

    Atis A cizgisine gore uretilir; B icin y -> 18 - y aynalanir.
    tur: "yakin" (cizgi etrafinda sapma_std), "uzak" (cizgiden 1.7-5 m),
    "kose" (yan cizgi ile dip cizginin kesistigi koseye yakin).
    """
    if tur == "uzak":
        d = rng.uniform(1.7, 5.0) * (1 if rng.random() < 0.75 else -0.5)
        hedef = np.array([rng.uniform(0.3, 8.7), d])
    elif tur == "kose":
        hedef = np.array([rng.choice([0.0, 9.0]) + rng.normal(0, 0.15), rng.normal(0, sapma_std)])
    else:
        hedef = np.array([rng.uniform(0.2, 8.8), rng.normal(0, sapma_std)])
    if rng.random() < 0.8:      # karsi sahadan (smac, servis, plase)
        p0 = np.array([rng.uniform(1, 8), rng.uniform(9.5, 13), rng.uniform(2.5, 3.4)])
        T = rng.uniform(0.45, 1.1)
    else:                        # fileye yakin (blok sekmesi, kisa top)
        p0 = np.array([rng.uniform(1, 8), rng.uniform(5.5, 8.5), rng.uniform(2.3, 3.2)])
        T = rng.uniform(0.35, 0.8)
    fizik = rastgele_fizik(rng)
    nisan = hedef.copy()
    for _ in range(6):
        d3 = np.append(nisan, saha.TOP_YARICAP) - p0
        v0 = (d3 - 0.5 * (G + [0, 0, -fizik["topspin"]]) * T ** 2) / T
        ts, ps, temas, _ = simule(p0, v0, fizik)
        if temas is None:
            break
        nisan = nisan + (hedef - temas[1])
    ts, ps, temas, o_temas = simule(p0, v0, fizik, oyuncu=oyuncu)
    if cizgi_adi == "B_dip_cizgi":
        ps = ps.copy()
        ps[:, 1] = saha.UZUNLUK - ps[:, 1]
        if temas is not None:
            temas = (temas[0], np.array([temas[1][0], saha.UZUNLUK - temas[1][1]]))
        if o_temas is not None:
            o = o_temas[1].copy()
            o[1] = saha.UZUNLUK - o[1]
            o_temas = (o_temas[0], o)
    return ts, ps, temas, o_temas


# ---------------------------------------------------------------------------
# Telefon akisi: kare zamanlari, ag oynamasi, tespitler
# ---------------------------------------------------------------------------

def telefon_akisi(rng, t_bas, t_bit, baglanti, fps=30.0):
    """Telefonun cektigi karelerin cekim ve varis anlari (kayiplar cikarilmis)."""
    b = BAGLANTI[baglanti]
    T = (1.0 / fps) * (1 + rng.uniform(-0.003, 0.003))
    cekim = np.arange(t_bas + rng.uniform(0, T), t_bit, T)
    n = len(cekim)
    gecikme = 0.07 + rng.uniform(*b["oynama_ms"], n) / 1000.0
    sivri = rng.random(n) < b["sivrilme"]
    gecikme[sivri] += 0.02 + rng.exponential(b["sivrilme_ms"] / 1000.0, sivri.sum())
    varis = np.maximum.accumulate(cekim + gecikme) + np.arange(n) * 1e-7   # sirayla gelir
    ulasti = rng.random(n) > b["kayip"]
    return cekim[ulasti], varis[ulasti]


def gurultulu_kalibrasyon(gercek, cizgi_adi, rng, tiklama_hatasi=1.0, aci_tahmini=72.0):
    """Gorunen noktalara gurultulu tiklamalarla kalibrasyon. 6'dan az standart
    nokta gorunuyorsa kullanicinin yere koydugu isaretler eklenir."""
    y = DIP_CIZGILERI[cizgi_adi]["y"]
    ic = DIP_CIZGILERI[cizgi_adi]["ic_yon"]
    ek = {"isaret_dip_orta": (4.5, y, 0.0), "isaret_ic": (4.5, y + 3 * ic, 0.0),
          "isaret_dis": (4.5, y - 2 * ic, 0.0)}
    ref = cizgi_noktalari(cizgi_adi, 2.43)
    dunya = np.array(list(ref.values()))
    ok = gorunur_mu(gercek, dunya)
    isaret = 0
    if ok.sum() < 6:
        dunya = np.vstack([dunya, np.array(list(ek.values()))])
        ok = gorunur_mu(gercek, dunya)
        isaret = len(ek)
    uv = gercek.projeksiyon(dunya[ok]) + rng.normal(0, tiklama_hatasi, (ok.sum(), 2))
    m = kalibre_et(dunya[ok], uv, gercek.boyut, yatay_gorus_acisi_derece=aci_tahmini)
    return m, int(ok.sum()), isaret


def gozlemler(gercek, ts, ps, rng, baglanti, piksel=1.0, kayip=0.1, duzenle=True):
    """Topun telefondaki tespitleri: (t, u, v, r) dizisi. t duzenlenmis veya ham varis."""
    cekim, varis = telefon_akisi(rng, -3.0, ts[-1] + 0.05, baglanti)
    if duzenle:
        t_kul = zamanlari_duzenle(varis, 1 / 30.0)[0]
    else:
        t_kul = varis.copy()
    icinde = (cekim >= 0) & (cekim <= ts[-1])
    cekim, t_kul = cekim[icinde], t_kul[icinde]
    X = np.array([np.interp(cekim, ts, ps[:, i]) for i in range(3)]).T
    ok = gorunur_mu(gercek, X, kenar=0.0) & (rng.random(len(cekim)) > kayip) & np.isfinite(t_kul)
    uv = gercek.projeksiyon(X) + rng.normal(0, piksel, (len(X), 2))
    derin = (X @ gercek.R.T + gercek.tvec.ravel())[:, 2]
    r = gercek.K[0, 0] * saha.TOP_YARICAP / np.maximum(derin, 0.1) * rng.uniform(0.85, 1.2, len(X))
    d = np.column_stack([t_kul, uv, r])[ok]
    return d[np.argsort(d[:, 0])]


def temas_bul(kam, d, cizgi_adi, hesap, ogrenici):
    """Ana programdaki gibi sekme adaylarini sirayla dener; boyut carpanini ogrenir.

    Donus: (ilk kabul edilen sonuc veya None, reddedilen sonuclar)."""
    cizgi = dict(DIP_CIZGILERI[cizgi_adi], ad=cizgi_adi)
    red = []
    for r in temas_ara(kam, d, cizgi, hesap, ogrenici=ogrenici):
        if r["tur"] in ("yer", "belirsiz"):
            return r, red
        red.append(r)
    return None, red


def karar_al(r, cizgi_adi, karar_ayar):
    return cizgi_karari(r, cizgi_adi, karar_ayar["iz_yaricap_m"], karar_ayar["guven_katsayisi"],
                        karar_ayar.get("goruntu_kontrolu", True), yerden_kesin=r["tur"] == "yer")


# ---------------------------------------------------------------------------
# Senaryo
# ---------------------------------------------------------------------------

KARAR_AYAR = {"iz_yaricap_m": 0.035, "guven_katsayisi": 2.5, "goruntu_kontrolu": True}


def senaryo_calistir(sen):
    """Bir senaryo: yakin + uzak + oyuncu temasli atislar. Sonuc sozlugu dondurur."""
    rng = np.random.default_rng(sen["tohum"])
    boyut = sen["boyut"]
    kameralar, kalib = {}, {}
    for c in CIZGILER:
        gercek = onerilen_bakis(c, sen["uzaklik"], sen["yukseklik"], boyut, sen.get("aci", 70.0))[0]
        model, n_nokta, isaret = gurultulu_kalibrasyon(gercek, c, rng)
        kameralar[c] = (gercek, TekKamera(model))
        kalib[c] = (n_nokta, isaret, model.hata_px,
                    float(np.linalg.norm(model.konum - gercek.konum)))
    ogrenici = {c: BoyutOgrenici() for c in CIZGILER}
    s = collections.Counter()
    hata, hata_g, sigma, zler = [], [], [], []
    yanlislar = []
    plan = ["yakin"] * sen["yakin"] + ["kose"] * sen["kose"] + ["uzak"] * sen["uzak"] + \
        ["oyuncu"] * sen["oyuncu"]
    rng.shuffle(plan)
    sure = 0.0
    for k, tur in enumerate(plan):
        c = CIZGILER[k % 2]
        gercek, kam = kameralar[c]
        vurus = None
        if tur == "oyuncu":
            vurus = oyuncu_vurusu(rng) if rng.random() < 0.6 else None
            ts, ps, temas, o_temas = dip_atisi(rng, c, "yakin", 0.6, None if vurus is None else vurus[:2])
            if vurus is not None and o_temas is None:
                continue
            if vurus is not None:
                temas = None
        else:
            ts, ps, temas, o_temas = dip_atisi(rng, c, tur)
            if temas is None:
                continue
        d = gozlemler(gercek, ts, ps, rng, sen["baglanti"], sen.get("piksel", 1.0),
                      sen.get("kayip", 0.1), sen["duzenle"])
        bas = time.perf_counter()
        r, red = temas_bul(kam, d, c, sen.get("hesap"), ogrenici[c])
        sure += time.perf_counter() - bas
        if vurus is not None:           # oyuncu temasi: yere degmedi
            s["oyuncu_n"] += 1
            if r is not None:
                s["oyuncu_sahte_sekme"] += 1
                if karar_al(r, c, KARAR_AYAR)["karar"] != "KARARSIZ":
                    s["oyuncu_inout"] += 1
                    if os.environ.get("HAKEM_AYRINTI"):
                        print("OYUNCU IN/OUT", vurus[0], vurus[2], r["temas_yuksekligi_m"],
                              r["yukseklik_belirsizligi_m"], r["sekme_katsayisi"], r["neden"])
            continue
        gercek_karar = karar_ver(temas[1], 0.0)["karar"]
        cz = DIP_CIZGILERI[c]
        mesafe = cz["ic_yon"] * (temas[1][1] - cz["y"])
        yakin = abs(mesafe) <= 1.5 and -1.0 <= temas[1][0] <= 10.0
        grup = "oyuncu_gercek" if tur == "oyuncu" else ("yakin" if yakin else "uzak")
        if tur in ("yakin", "kose") and not yakin:
            grup = "uzak"
        s[grup + "_n"] += 1
        if r is None:
            s[grup + "_bulunamadi"] += 1
            if any(x["tur"] == "uzak" for x in red):
                s[grup + "_uzak_sayildi"] += 1
            s[grup + "_red_" + (red[-1]["tur"] if red else ("az_nokta" if len(d) < 6 else "aday_yok"))] += 1
            if os.environ.get("HAKEM_AYRINTI") and red:
                print(c, red[-1]["tur"], red[-1]["neden"], red[-1]["temas_yuksekligi_m"], red[-1]["yukseklik_belirsizligi_m"])
            continue
        kr = karar_al(r, c, KARAR_AYAR)
        if grup == "yakin":
            hata.append(abs(r["xy"][1] - temas[1][1]))
            sigma.append(r["sigma_m"])
            zler.append(abs(r["xy"][1] - temas[1][1]) / r["sigma_m"])
            if r["goruntu"] is not None:
                hata_g.append(abs(r["goruntu"]["xy"][1] - temas[1][1]))
        if kr["karar"] == "KARARSIZ":
            s[grup + "_kararsiz"] += 1
            if "goruntu" in kr["karar_notu"]:
                s[grup + "_kararsiz_goruntu"] += 1
        elif kr["karar"] == gercek_karar:
            s[grup + "_dogru"] += 1
        else:
            s[grup + "_yanlis"] += 1
            yanlislar.append((round(mesafe * 100, 1), round(float(temas[1][0]), 2), kr["karar"],
                              kr["cizgiye_mesafe_cm"], kr["hata_payi_cm"], r["neden"]))
    return {"ad": sen["ad"], "s": dict(s), "hata": hata, "hata_g": hata_g, "sigma": sigma, "z": zler,
            "yanlislar": yanlislar, "kalib": kalib, "sure": sure,
            "carpan": {c: ogrenici[c].carpan for c in CIZGILER}}


def senaryolar(n_yakin, n_kose, n_uzak, n_oyuncu, tohum=1):
    temel = {"uzaklik": 4.0, "yukseklik": 2.0, "boyut": (1920, 1080), "baglanti": "wifi",
             "duzenle": True}
    liste = []

    def ekle(ad, **deg):
        sen = dict(temel, **deg)
        sen.update(ad=ad, yakin=n_yakin, kose=n_kose, uzak=n_uzak, oyuncu=n_oyuncu,
                   tohum=tohum + 17 * len(liste))
        liste.append(sen)

    ekle("TEMEL: 4 m, 2 m, 1080p, Wi-Fi, zaman duzenli")
    ekle("4 m, 1.5 m yukseklik", yukseklik=1.5)
    ekle("4 m, 3 m yukseklik", yukseklik=3.0)
    ekle("3 m, 1.5 m yukseklik", uzaklik=3.0, yukseklik=1.5)
    ekle("3 m, 2 m yukseklik (+isaret)", uzaklik=3.0, yukseklik=2.0)
    ekle("3 m, 3 m yukseklik (+isaret)", uzaklik=3.0, yukseklik=3.0)
    ekle("720p", boyut=(1280, 720))
    ekle("480p (DroidCam ucretsiz)", boyut=(640, 480))
    ekle("Wi-Fi, zaman duzenleme KAPALI", duzenle=False)
    ekle("USB, zaman duzenli", baglanti="usb")
    ekle("USB, zaman duzenleme KAPALI", baglanti="usb", duzenle=False)
    ekle("480p, Wi-Fi, duzenleme KAPALI", boyut=(640, 480), duzenle=False)
    return liste


def yuzde(a, b):
    return 100.0 * a / max(1, b)


def tablo_yaz(sonuclar):
    print("\n=== 1. Senaryolar (her atista tek telefon karar verir) ===")
    print("Temas hatasi: cizgiye DIK yondeki hata (cm), cizgiye 1.5 m'den yakin atislarda.")
    print("Kararsiz %: cizgiye yakin atislarin yuzdesi. Sahte sekme: oyuncu temasinin")
    print("yerden sekme sanilmasi; IN/OUT: bunlardan karar verilen (asil tehlike).\n")
    bas = (f"{'senaryo':38s} {'medyan':>6s} {'%90':>5s} {'yanlis':>6s} {'kararsiz':>8s} "
           f"{'bulun.':>6s} {'uzak->karar':>11s} {'sahte sekme':>11s} {'oyuncu IN/OUT':>13s}")
    print(bas)
    print("-" * len(bas))
    for r in sonuclar:
        s = collections.Counter(r["s"])
        h = np.array(r["hata"]) * 100
        n = s["yakin_n"]
        uzak_karar = s["uzak_dogru"] + s["uzak_yanlis"] + s["uzak_kararsiz"]
        print(f"{r['ad']:38s} {np.median(h) if len(h) else float('nan'):6.1f} "
              f"{np.percentile(h, 90) if len(h) else float('nan'):5.1f} "
              f"{s['yakin_yanlis']:3d}/{n:<3d}{yuzde(s['yakin_kararsiz'], n):7.0f}% "
              f"{yuzde(n - s['yakin_bulunamadi'], n):5.0f}% "
              f"{uzak_karar:4d}/{s['uzak_n']:<4d}   "
              f"{yuzde(s['oyuncu_sahte_sekme'], s['oyuncu_n']):6.0f}%     "
              f"{s['oyuncu_inout']:3d}/{s['oyuncu_n']:<3d}")
    print()
    for r in sonuclar:
        s = collections.Counter(r["s"])
        hg = np.array(r["hata_g"]) * 100
        k = r["kalib"]
        kal = ", ".join(f"{c[0]}: {v[0]} nokta{' (+%d isaret)' % v[1] if v[1] else ''} "
                        f"{v[2]:.1f} px, konum {v[3]*100:.0f} cm" for c, v in k.items())
        print(f"{r['ad']}")
        print(f"   kalibrasyon: {kal}")
        print(f"   dogru {s['yakin_dogru']}, yanlis {s['yakin_yanlis']}, kararsiz {s['yakin_kararsiz']} "
              f"(goruntu/3B uyusmazligi {s['yakin_kararsiz_goruntu']}), temas bulunamadi "
              f"{s['yakin_bulunamadi']} | goruntu hesabi medyan {np.median(hg) if len(hg) else 0:.1f} cm | "
              f"ortalama hata payi (1 sigma) {np.mean(r['sigma'])*100 if r['sigma'] else 0:.1f} cm, "
              f"hata/sigma en fazla {max(r['z']) if r['z'] else 0:.2f} | "
              f"gercek sekme (oyuncu bolumu) kabul {s['oyuncu_gercek_n'] - s['oyuncu_gercek_bulunamadi']}"
              f"/{s['oyuncu_gercek_n']} | boyut carpani {r['carpan']['A_dip_cizgi']:.2f} | "
              f"hesap {1000*r['sure']/max(1, sum(v for kk, v in s.items() if kk.endswith('_n'))):.0f} ms/atis")
        red = {k[len("yakin_red_"):]: v for k, v in s.items() if k.startswith("yakin_red_")}
        if red:
            print(f"   temas bulunamayan cizgi yakini atislarin nedeni: {red}")
        for y in r["yanlislar"][:4]:
            print(f"   YANLIS: gercek mesafe {y[0]} cm, x={y[1]} -> {y[2]} {y[3]} cm (+/-{y[4]}) {y[5]}")


# ---------------------------------------------------------------------------
# 2. Dikkat dagiticilar: tam takip zinciri (2B takip + temas)
# ---------------------------------------------------------------------------

YUVARLAKLIK = {"top": (0.70, 0.95), "kafa": (0.65, 0.95), "el": (0.55, 0.85),
               "ayak": (0.55, 0.70), "leke": (0.55, 0.90)}


def cizgi_oyunculari(rng, cizgi_adi, n=3):
    """Dip cizgi yakininda hareket eden oyuncular (arka hat oyunculari, karsilayan)."""
    c = DIP_CIZGILERI[cizgi_adi]
    oyuncular = []
    for _ in range(n):
        b0 = np.array([rng.uniform(0.5, 8.5), c["y"] + c["ic_yon"] * rng.uniform(0.3, 4.0)])
        aci = rng.uniform(0, 2 * np.pi)
        v = rng.uniform(0, 2.5) * np.array([np.cos(aci), np.sin(aci)])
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


def kare_adaylari(gercek, ts, ps, nesneler, rng, baglanti, piksel=1.0, kayip=0.1, duzenle=True):
    """Her ulasan kare icin goruntudeki adaylar: [(t, no, K x 4 [u, v, r, puan])]."""
    cekim, varis = telefon_akisi(rng, -3.0, ts[-1] + 0.05, baglanti)
    t_kul = zamanlari_duzenle(varis, 1 / 30.0)[0] if duzenle else varis.copy()
    w, h = gercek.boyut
    f = gercek.K[0, 0]
    kareler = []
    for no, (tc, tk) in enumerate(zip(cekim, t_kul)):
        if tc < -0.5 or not np.isfinite(tk):
            continue
        liste = []
        if 0 <= tc <= ts[-1] and rng.random() > kayip:
            liste.append((np.array([np.interp(tc, ts, ps[:, i]) for i in range(3)]), saha.TOP_YARICAP, "top"))
        if nesneler is not None:
            liste += [n for n in nesneler(max(tc, 0.0)) if rng.random() < 0.8]
        satir = []
        for X, yaricap, tur in liste:
            Xc = gercek.R @ X + gercek.tvec.ravel()
            if Xc[2] <= 0.3:
                continue
            u, v = gercek.projeksiyon(X)[0] + rng.normal(0, piksel, 2)
            if not (0 <= u < w and 0 <= v < h):
                continue
            r = f * yaricap / Xc[2] * rng.uniform(0.85, 1.2)
            yuv = rng.uniform(*YUVARLAKLIK[tur])
            satir.append((u, v, r, 0.5 + 0.5 * np.clip((yuv - 0.55) / 0.45, 0, 1)))
        if nesneler is not None:
            for _ in range(rng.poisson(0.7)):
                yuv = rng.uniform(*YUVARLAKLIK["leke"])
                satir.append((rng.uniform(0, w), rng.uniform(0, h), rng.uniform(3, 25) * w / 1920,
                              0.5 + 0.5 * np.clip((yuv - 0.55) / 0.45, 0, 1)))
        satir = [s_ for s_ in satir if 2 <= s_[2] <= 90]
        kareler.append((float(tk), no, np.array(satir, float).reshape(-1, 4)))
    kareler.sort(key=lambda x: x[0])
    return kareler


def bolum_engel(n_atis, tohum=5, boyut=(1920, 1080)):
    print(f"\n=== 2. Dikkat dagiticilar: cizgi yakininda 3 oyuncunun kafasi, elleri, ayakkabilari "
          f"+ lekeler ({n_atis} atis, {boyut[1]}p, Wi-Fi) ===")
    rng = np.random.default_rng(tohum)
    kameralar, ogrenici = {}, {}
    for c in CIZGILER:
        gercek = onerilen_bakis(c, 4.0, 2.0, boyut)[0]
        kameralar[c] = (gercek, gurultulu_kalibrasyon(gercek, c, rng)[0])
        ogrenici[c] = BoyutOgrenici()
    st = {y: collections.Counter() for y in ("engelsiz", "engelli")}
    hatalar = {y: [] for y in st}
    for k in range(n_atis):
        c = CIZGILER[k % 2]
        gercek, model = kameralar[c]
        ts, ps, temas, _ = dip_atisi(rng, c, "yakin")
        if temas is None:
            continue
        nes = cizgi_oyunculari(rng, c)
        tohum2 = int(rng.integers(1 << 30))
        gercek_karar = karar_ver(temas[1], 0.0)["karar"]
        for y in st:
            r2 = np.random.default_rng(tohum2)
            kareler = kare_adaylari(gercek, ts, ps, nes if y == "engelli" else None, r2, "wifi")
            cz = DIP_CIZGILERI[c]
            takip = KameraTakip(model, cz["y"], cz["ic_yon"], {})
            for t, no, a in kareler:
                takip.kare_ekle(t, a, no)
            takip.isle()
            sec = takip.secilen()
            d = sec
            r, _ = temas_bul(TekKamera(model), d, c, None, ogrenici[c])
            s = st[y]
            s["n"] += 1
            if r is None:
                s["bulunamadi"] += 1
                continue
            hatalar[y].append(abs(r["xy"][1] - temas[1][1]) * 100)
            kr = karar_al(r, c, KARAR_AYAR)
            if kr["karar"] == "KARARSIZ":
                s["kararsiz"] += 1
            elif kr["karar"] == gercek_karar:
                s["dogru"] += 1
            else:
                s["yanlis"] += 1
    for y, s in st.items():
        h = hatalar[y]
        print(f"  {y:9s}: dogru {s['dogru']:3d}, yanlis {s['yanlis']:2d}, kararsiz {s['kararsiz']:3d}, "
              f"temas bulunamadi {s['bulunamadi']:3d} / {s['n']} | temas hatasi medyan "
              f"{np.median(h) if h else float('nan'):.1f} cm")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yakin", type=int, default=120, help="senaryo basina cizgiye yakin atis")
    ap.add_argument("--kose", type=int, default=10, help="senaryo basina kose atisi")
    ap.add_argument("--uzak", type=int, default=20, help="senaryo basina cizgiden uzak atis")
    ap.add_argument("--oyuncu", type=int, default=50, help="senaryo basina oyuncu temasi karisik atis")
    ap.add_argument("--engel", type=int, default=60, help="dikkat dagiticili atis (0 = atla)")
    ap.add_argument("--hizli", action="store_true", help="az atisla hizli deneme")
    ap.add_argument("--senaryo", default="", help="sadece adinda bu yazi gecen senaryolar")
    ap.add_argument("--is", dest="isler", type=int, default=0, help="paralel is sayisi (0 = cekirdek sayisi)")
    ap.add_argument("--tohum", type=int, default=1)
    a = ap.parse_args()
    if a.hizli:
        a.yakin, a.kose, a.uzak, a.oyuncu, a.engel = 40, 4, 8, 16, 20

    import test_geri_sarma
    print("=== 0. Geri sarma (2 dakikalik kayit) mantik testi ===")
    test_geri_sarma.main()

    liste = [s for s in senaryolar(a.yakin, a.kose, a.uzak, a.oyuncu, a.tohum)
             if a.senaryo.lower() in s["ad"].lower()]
    bas = time.time()
    n_is = a.isler or os.cpu_count() or 1
    print(f"\n{len(liste)} senaryo hesaplaniyor ({n_is} paralel is)...")
    if n_is > 1 and len(liste) > 1:
        with multiprocessing.Pool(min(n_is, len(liste))) as havuz:
            sonuclar = havuz.map(senaryo_calistir, liste)
    else:
        sonuclar = [senaryo_calistir(s) for s in liste]
    tablo_yaz(sonuclar)
    if a.engel > 0:
        bolum_engel(a.engel, a.tohum + 2000)
    print(f"\nToplam sure: {time.time() - bas:.0f} sn")


if __name__ == "__main__":
    main()
