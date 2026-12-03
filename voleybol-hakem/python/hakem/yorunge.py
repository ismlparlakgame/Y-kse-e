"""Izdusum: topun 3B yolundan yere temas noktasinin hesaplanmasi.

1. Sekme (yerden sekme) ani bulunur.
2. Sekmeden onceki inis ve sonraki cikis yollarina ayri ayri egri oturtulur.
3. Her iki egri yere (z = top yaricapi) kadar uzatilir.
4. Iki tahmin, guvenilirliklerine gore birlestirilir.
5. Hata payi, olcumlere gurultu eklenip hesap tekrarlanarak bulunur.
6. Sekmenin gercekten YERDEN oldugu fizikle kontrol edilir (oyuncu temasi
   ayiklanir): inis ve cikis egrilerinin kesistigi yukseklik top yaricapina
   yakin olmali, top yukari inisten hizli cikmamali, yatay yonu sert
   degismemeli, temas noktasi saha ve cevresinde olmali.
"""
import math

import numpy as np

from .saha import GENISLIK, TOP_YARICAP, UZUNLUK

G = 9.81


def sekmeleri_bul(t, X, en_fazla_yukseklik=0.6, en_fazla_bosluk=0.25):
    """Topun asagi inerken yukari donmeye basladigi noktalarin indisleri.

    Donusun iki yanindaki kareler arasinda uzun bosluk varsa (top uzun sure
    gorulmemis) sekme sayilmaz: arada ne oldugu bilinmiyor."""
    if len(t) < 5:
        return []
    z = X[:, 2]
    dt = np.diff(t)
    vz = np.diff(z) / np.maximum(dt, 1e-6)
    sonuc = []
    for i in range(1, len(vz)):
        if vz[i - 1] < -0.5 and vz[i] > 0.5 and z[i] < en_fazla_yukseklik and \
                dt[i - 1] <= en_fazla_bosluk and dt[i] <= en_fazla_bosluk:
            sonuc.append(i)
    return sonuc


def temas_adaylari(t, X, en_fazla_yukseklik=0.6, iz_sonu_yukseklik=1.3):
    """Sekmeler + iz yere inerken kesildiyse (top kadrajdan ciktiysa) son nokta.

    Son nokta durumunda temas sadece inis yolu uzatilarak hesaplanir.
    """
    adaylar = sekmeleri_bul(t, X, en_fazla_yukseklik)
    if len(t) >= 4:
        z = X[:, 2]
        vz = np.diff(z[-4:]) / np.maximum(np.diff(t[-4:]), 1e-6)
        son_sekmeden_sonra = not adaylar or t[-1] - t[adaylar[-1]] > 0.3
        if son_sekmeden_sonra and np.all(vz < -1.0) and z[-1] < iz_sonu_yukseklik:
            adaylar.append(len(t) - 1)
    return adaylar


def _uydur(t, X, t0):
    """Her eksen icin ikinci derece egri. Az noktada z ivmesi -g kabul edilir."""
    tt = t - t0
    n = len(tt)
    katsayilar = []
    for eksen in range(3):
        y = X[:, eksen].copy()
        if eksen == 2 and n < 5:
            y = y + 0.5 * G * tt ** 2
            A = np.vstack([np.ones(n), tt]).T
            c = np.linalg.lstsq(A, y, rcond=None)[0]
            katsayilar.append([c[0], c[1], -0.5 * G])
        elif n >= 3:
            A = np.vstack([np.ones(n), tt, tt ** 2]).T
            katsayilar.append(list(np.linalg.lstsq(A, y, rcond=None)[0]))
        else:
            A = np.vstack([np.ones(n), tt]).T
            c = np.linalg.lstsq(A, y, rcond=None)[0]
            katsayilar.append([c[0], c[1], 0.0])
    return np.array(katsayilar)


def _degerlendir(c, tt):
    return c[:, 0] + c[:, 1] * tt + c[:, 2] * tt ** 2


def _yere_degme(c, yon):
    """z(tt) = yaricap denkleminin uygun koku. yon=-1: inis, +1: cikis."""
    a, b, k = c[2, 2], c[2, 1], c[2, 0] - TOP_YARICAP
    if abs(a) < 1e-9:
        if abs(b) < 1e-9:
            return None
        kokler = np.array([-k / b])
    else:
        d = b * b - 4 * a * k
        if d < 0:
            return None
        kokler = np.array([(-b - np.sqrt(d)) / (2 * a), (-b + np.sqrt(d)) / (2 * a)])
    egim = b + 2 * a * kokler
    uygun = kokler[np.sign(egim) == yon]
    if len(uygun) == 0:
        return None
    return float(uygun[np.argmin(np.abs(uygun))])


def _turev(c, tt):
    return c[:, 1] + 2 * c[:, 2] * tt


def _kesisim(c1, c2, sinir=0.15):
    """Iki egrinin yuksekliklerinin esit oldugu an (sekme anina en yakin)."""
    d = c1[2] - c2[2]
    a, b, k = d[2], d[1], d[0]
    if abs(a) < 1e-9:
        if abs(b) < 1e-9:
            return None
        kokler = np.array([-k / b])
    else:
        disk = b * b - 4 * a * k
        if disk < 0:
            return None
        kok = math.sqrt(disk)
        kokler = np.array([(-b - kok) / (2 * a), (-b + kok) / (2 * a)])
    kokler = kokler[np.abs(kokler) <= sinir]
    if len(kokler) == 0:
        return None
    return float(kokler[np.argmin(np.abs(kokler))])


# Sekme ozellikleri dizisi: [temas yuksekligi (m), sekme katsayisi (cikis/inis
# dikey hizi), yatay hiz orani, yatay yon degisimi (derece), topun goruldugu
# en alcak yukseklik (m), yere inis dikey hizi (m/s, pozitif), inis yolundaki
# nokta sayisi]. Bilinmeyen: nan
OZELLIK_SAYISI = 7


def _sekme_ozellikleri(c_once, c_sonra, tek_nokta=None):
    """Inis ve cikis egrilerinden sekmenin fiziksel ozellikleri.

    tek_nokta: cikista tek olcum varsa (tt, z). O zaman sadece 'yerden sekseydi
    gereken sekme katsayisi' hesaplanir.
    """
    oz = np.full(OZELLIK_SAYISI, np.nan)
    if c_once is None:
        return oz
    if c_sonra is None:
        tg = _yere_degme(c_once, -1)
        if tg is not None:
            oz[5] = -_turev(c_once, tg)[2]
        if tek_nokta is None:
            return oz
        tg = _yere_degme(c_once, -1)
        if tg is None:
            return oz
        vz_in = _turev(c_once, tg)[2]
        oz[5] = -vz_in
        tau = tek_nokta[0] - tg
        if vz_in < -0.3:
            if tau <= 0.002:
                oz[1] = 9.0           # yere inmeden yukari cikmis: yerden sekme olamaz
            else:
                vz_out = (tek_nokta[1] - TOP_YARICAP + 0.5 * G * tau ** 2) / tau
                oz[1] = vz_out / -vz_in
        return oz
    tt = _kesisim(c_once, c_sonra)
    if tt is None:
        return oz
    oz[0] = _degerlendir(c_once, tt)[2]
    vi, vo = _turev(c_once, tt), _turev(c_sonra, tt)
    oz[5] = -vi[2]
    if vi[2] < -0.3:
        oz[1] = vo[2] / -vi[2]
    hi, ho = float(np.hypot(*vi[:2])), float(np.hypot(*vo[:2]))
    if hi > 2.0:
        oz[2] = ho / hi
        cos = float(np.dot(vi[:2], vo[:2])) / (hi * ho + 1e-9)
        oz[3] = math.degrees(math.acos(max(-1.0, min(1.0, cos))))
    return oz


def _temas_tek(t, X, i_sekme, pencere_once, pencere_sonra):
    t_s = t[i_sekme]
    yer_ustu = X[:, 2] > TOP_YARICAP * 1.15   # yere ezilmis kareleri kullanma
    son_nokta = i_sekme == len(t) - 1     # iz kesildi: sadece inis var
    # Sekme anindaki en alt kare inise mi cikisa mi ait belli degil: kullanma
    once = ((t <= t_s) if son_nokta else (t < t_s)) & (t >= t_s - pencere_once) & yer_ustu
    sonra = (t > t_s) & (t <= t_s + pencere_sonra) & yer_ustu
    if son_nokta and once.sum() >= 4:
        # Son nokta, onceki noktalarin inis egrisinin belirgin ustundeyse top
        # aslinda yere degip geri donmus (sekme kareler arasinda kalmis):
        # bu noktayi inise katma.
        onceki = once.copy()
        onceki[i_sekme] = False
        c = _uydur(t[onceki], X[onceki], t_s)
        if X[i_sekme, 2] - _degerlendir(c, 0.0)[2] > 0.08 and _degerlendir(c, 0.0)[2] < TOP_YARICAP:
            once = onceki
    tahminler = []
    egriler = {}
    for maske, yon in ((once, -1), (sonra, +1)):
        n = int(maske.sum())
        if n < 2 or (yon == -1 and n < 3):
            continue
        c = _uydur(t[maske], X[maske], t_s)
        egriler[yon] = c
        if n < 3:          # cikista 2 nokta: sadece sekme kontrolu icin
            continue
        tt = _yere_degme(c, yon)
        if tt is None or abs(tt) > 0.3:
            continue
        p = _degerlendir(c, tt)
        tahminler.append((t_s + tt, p[:2], n))
    if not tahminler:
        return None
    agirlik = np.array([n for _, _, n in tahminler], dtype=float)
    xy = sum(w * p for (_, p, _), w in zip(tahminler, agirlik)) / agirlik.sum()
    tc = sum(w * tc for (tc, _, _), w in zip(tahminler, agirlik)) / agirlik.sum()
    tek = None
    if -1 in egriler and +1 not in egriler and sonra.sum() == 1:
        j = int(np.argmax(sonra))
        tek = (t[j] - t_s, X[j, 2])
    oz = _sekme_ozellikleri(egriler.get(-1), egriler.get(+1), tek)
    yakin = (t >= t_s - pencere_once) & (t <= t_s + pencere_sonra)
    oz[4] = float(X[yakin, 2].min()) if yakin.any() else np.nan
    oz[6] = float(once.sum())
    c = egriler.get(-1, egriler.get(+1))
    yatay_hiz = float(np.hypot(*_turev(c, tc - t_s)[:2]))
    return float(tc), xy, len(tahminler), oz, yatay_hiz


VARSAYILAN_DOGRULAMA = {
    "acik": True,
    "yukseklik_toleransi_m": 0.05,       # olcum hatasina eklenen taban pay
    "tolerans_katsayisi": 2.5,           # olcum belirsizliginin kac kati tolere edilir
    "kesin_yukseklik_siniri_m": 0.08,    # yerden bundan yuksekte kesisirse en iyi ihtimalle KARARSIZ
    "en_fazla_belirsizlik_m": 0.12,      # temas yuksekligi bundan belirsizse KARARSIZ
    "en_fazla_sekme_katsayisi": 1.0,     # yerden sekmede top inisten hizli cikamaz
    "en_fazla_yon_degisimi_derece": 45,  # yerden sekmede yatay yon pek degismez
    "en_fazla_yatay_oran": 1.4,          # yerden sekmede yatay hiz pek artmaz
    "alan_payi_m": 5.0,                  # saha cevresinde kabul edilen bolge
    "en_az_inis_hizi_mps": 2.0,          # yere bundan yavas inen sey top degil (ayak vb.)
    "en_fazla_hiz_mps": 40.0,            # iki kare arasi bundan hizli sicrama: iz tutarsiz
    "en_fazla_egri_sapmasi_m": 0.15,     # inis noktalarinin egriden ortalama sapmasi
    "en_fazla_hata_payi_m": 0.30,        # temas noktasi bundan belirsizse karar verme
    "en_fazla_gorulmeyen_yukseklik_m": 0.45,  # sadece inis goruldu ve top yere bundan
                                         # fazla yaklasmadan kayboldu: KARARSIZ
}


def sekme_turu(oz, oz_std, xy, ayar=None):
    """Temasin yerden sekme mi, baska bir temas mi oldugunu soyler.

    Donus: (tur, neden). tur: "yer" (karar verilir), "oyuncu" (oyuncu/baska
    temas: karar verilmez), "belirsiz" (yerden oldugu kesin degil: KARARSIZ),
    "saha_disi" (saha cevresinin disinda: karar verilmez), "tutarsiz" (inis
    gorulmedi veya iz tek bir nesneye ait degil: karar verilmez).
    """
    a = dict(VARSAYILAN_DOGRULAMA)
    a.update(ayar or {})
    if not a["acik"]:
        return "yer", ""
    pay = a["alan_payi_m"]
    if not (-pay <= xy[0] <= GENISLIK + pay and -pay <= xy[1] <= UZUNLUK + pay):
        return "saha_disi", f"temas noktasi saha cevresinin disinda ({xy[0]:.1f}, {xy[1]:.1f})"
    k = a["tolerans_katsayisi"]
    if not oz[6] >= 3:
        return "tutarsiz", "topun yere inisi gorulmedi"
    if np.isfinite(oz[5]) and oz[5] < a["en_az_inis_hizi_mps"]:
        return "oyuncu", f"yere cok yavas indi ({oz[5]:.1f} m/s), top degil"

    def std(i):
        s = oz_std[i] if oz_std is not None else np.nan
        return 0.0 if not np.isfinite(s) else float(s)

    if np.isfinite(oz[0]):
        fazla = oz[0] - TOP_YARICAP
        tol = a["yukseklik_toleransi_m"] + k * std(0)
        if fazla > tol:
            return "oyuncu", f"temas yerden {fazla*100:.0f} cm yukarida"
        if fazla > a["kesin_yukseklik_siniri_m"]:
            return "belirsiz", f"temas yerden {fazla*100:.0f} cm yukarida olabilir (olcum belirsiz)"
        if std(0) > a["en_fazla_belirsizlik_m"]:
            return "belirsiz", f"temas yuksekligi belirsiz (+/-{std(0)*100:.0f} cm)"
    elif not np.isfinite(oz[1]) and np.isfinite(oz[4]) and \
            oz[4] - TOP_YARICAP > a["en_fazla_gorulmeyen_yukseklik_m"]:
        return "belirsiz", f"top yere {(oz[4]-TOP_YARICAP)*100:.0f} cm kala kayboldu, temas gorulmedi"
    elif not np.isfinite(oz[5]):
        return "belirsiz", "inis yolu yere ulasmiyor"

    # Diger fiziksel kontroller: (ozellik, sinir, olcum payinin ust siniri, aciklama)
    for i, sinir, tavan, aciklama in (
            (1, a["en_fazla_sekme_katsayisi"], 0.3, "top yukari cok hizli cikti (sekme katsayisi {:.2f})"),
            (3, a["en_fazla_yon_degisimi_derece"], 20.0, "yatay yon {:.0f} derece degisti"),
            (2, a["en_fazla_yatay_oran"], 0.4, "yatay hiz {:.1f} kat artti")):
        if not np.isfinite(oz[i]) or oz[i] <= sinir + min(k * std(i), tavan):
            continue
        if oz[i] > sinir + k * std(i):
            return "oyuncu", aciklama.format(oz[i])
        return "belirsiz", aciklama.format(oz[i]) + " olabilir (olcum belirsiz)"
    return "yer", ""


def temas_hesapla(t, X, i_sekme, olcum_hatasi_m=0.03, deneme=200,
                  pencere_once=0.35, pencere_sonra=0.25, tohum=0, dogrulama=None,
                  saat_belirsizligi_s=0.001):
    """Yere temas noktasi, hata payi ve temasin turu.

    Donus sozlugu: zaman, xy (m), sigma_m, kaynak sayisi (1: tek yol, 2: inis+cikis),
    tur ("yer" / "oyuncu" / "belirsiz" / "saha_disi"), neden, temas_yuksekligi_m,
    sekme_katsayisi
    """
    t = np.asarray(t, dtype=float)
    X = np.asarray(X, dtype=float)
    ana = _temas_tek(t, X, i_sekme, pencere_once, pencere_sonra)
    if ana is None:
        return None
    tc, xy, kaynak, oz, yatay_hiz = ana
    a = dict(VARSAYILAN_DOGRULAMA)
    a.update(dogrulama or {})

    # Olcum gurultusu: gercek artiklardan veya varsayilandan
    t_s = t[i_sekme]
    m = (t <= t_s) & (t >= t_s - pencere_once) & (X[:, 2] > TOP_YARICAP * 1.15)
    sigma_olcum = olcum_hatasi_m
    if m.sum() >= 6:
        c = _uydur(t[m], X[m], t_s)
        artik = X[m] - np.array([_degerlendir(c, ti - t_s) for ti in t[m]])
        n = m.sum()
        sigma_olcum = max(olcum_hatasi_m * 0.5,
                          float(np.sqrt(np.mean(artik ** 2) * n / (n - 3))))

    # Iz tek bir nesneye mi ait? Top kareler arasinda isinlanamaz ve
    # inis egrisine oturmali. Degilse (farkli nesneler karismis) karar verme.
    yakin = (t >= t_s - pencere_once) & (t <= t_s + pencere_sonra)
    tutarsiz = None
    if yakin.sum() >= 2:
        hiz = np.linalg.norm(np.diff(X[yakin], axis=0), axis=1) / np.maximum(np.diff(t[yakin]), 1e-3)
        if hiz.max() > a["en_fazla_hiz_mps"]:
            tutarsiz = f"iz tutarsiz: {hiz.max():.0f} m/s'lik sicrama (farkli nesneler karismis)"
    if tutarsiz is None and sigma_olcum > a["en_fazla_egri_sapmasi_m"]:
        tutarsiz = f"iz tutarsiz: noktalar inis egrisinden {sigma_olcum*100:.0f} cm sapiyor"
    if tutarsiz is not None and a["acik"]:
        return {"zaman": tc, "xy": xy, "sigma_m": 1.0, "kaynak": kaynak, "tur": "tutarsiz",
                "neden": tutarsiz, "temas_yuksekligi_m": None, "yukseklik_belirsizligi_m": None,
                "sekme_katsayisi": None}

    rng = np.random.default_rng(tohum)
    ornekler, oz_ornek = [], []
    for _ in range(deneme):
        Xg = X + rng.normal(0, sigma_olcum, X.shape)
        r = _temas_tek(t, Xg, i_sekme, pencere_once, pencere_sonra)
        if r is not None:
            ornekler.append(r[1])
            oz_ornek.append(r[3])
    if len(ornekler) < deneme // 4:
        sigma = 0.5
    else:
        o = np.array(ornekler)
        sigma = float(np.sqrt(np.mean(np.sum((o - xy) ** 2, axis=1)) / 2))
    # Kamera saat farki tahmini birkac ms hatali olabilir: hizli topta bu,
    # hareket yonunde bir kayma demektir (gurultu denemesinde gorunmez).
    sigma = float(np.hypot(sigma, yatay_hiz * saat_belirsizligi_s))
    oz_std = None
    if len(oz_ornek) >= deneme // 4:
        oa = np.array(oz_ornek)
        sayi = np.sum(np.isfinite(oa), axis=0)
        oz_std = np.full(OZELLIK_SAYISI, np.nan)
        for i in range(OZELLIK_SAYISI):
            if sayi[i] >= 10:
                v = oa[np.isfinite(oa[:, i]), i]
                # aykiri orneklere dayanikli yayilim (yuzdelik araligindan)
                oz_std[i] = float(np.percentile(v, 84) - np.percentile(v, 16)) / 2
    tur, neden = sekme_turu(oz, oz_std, xy, dogrulama)
    if a["acik"] and tur in ("yer", "belirsiz") and sigma > a["en_fazla_hata_payi_m"]:
        tur, neden = "tutarsiz", f"hata payi cok buyuk ({sigma*100:.0f} cm), olcum guvenilmez"
    return {"zaman": tc, "xy": xy, "sigma_m": sigma, "kaynak": kaynak,
            "tur": tur, "neden": neden,
            "temas_yuksekligi_m": None if not np.isfinite(oz[0]) else round(float(oz[0]), 3),
            "yukseklik_belirsizligi_m": None if oz_std is None or not np.isfinite(oz_std[0])
            else round(float(oz_std[0]), 3),
            "sekme_katsayisi": None if not np.isfinite(oz[1]) else round(float(oz[1]), 2)}
