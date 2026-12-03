"""Izdusum: topun 3B yolundan yere temas noktasinin hesaplanmasi.

1. Sekme (yerden sekme) ani bulunur.
2. Sekmeden onceki inis ve sonraki cikis yollarina ayri ayri egri oturtulur.
3. Her iki egri yere (z = top yaricapi) kadar uzatilir.
4. Iki tahmin, guvenilirliklerine gore birlestirilir.
5. Hata payi, olcumlere gurultu eklenip hesap tekrarlanarak bulunur.
"""
import numpy as np

from .saha import TOP_YARICAP

G = 9.81


def sekmeleri_bul(t, X, en_fazla_yukseklik=0.6):
    """Topun asagi inerken yukari donmeye basladigi noktalarin indisleri."""
    if len(t) < 5:
        return []
    z = X[:, 2]
    vz = np.diff(z) / np.maximum(np.diff(t), 1e-6)
    sonuc = []
    for i in range(1, len(vz)):
        if vz[i - 1] < -0.5 and vz[i] > 0.5 and z[i] < en_fazla_yukseklik:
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


def _temas_tek(t, X, i_sekme, pencere_once, pencere_sonra):
    t_s = t[i_sekme]
    yer_ustu = X[:, 2] > TOP_YARICAP * 1.15   # yere ezilmis kareleri kullanma
    son_nokta = i_sekme == len(t) - 1     # iz kesildi: sadece inis var
    # Sekme anindaki en alt kare inise mi cikisa mi ait belli degil: kullanma
    once = ((t <= t_s) if son_nokta else (t < t_s)) & (t >= t_s - pencere_once) & yer_ustu
    sonra = (t > t_s) & (t <= t_s + pencere_sonra) & yer_ustu
    tahminler = []
    for maske, yon in ((once, -1), (sonra, +1)):
        if maske.sum() < 3:
            continue
        c = _uydur(t[maske], X[maske], t_s)
        tt = _yere_degme(c, yon)
        if tt is None or abs(tt) > 0.3:
            continue
        p = _degerlendir(c, tt)
        tahminler.append((t_s + tt, p[:2], maske.sum()))
    if not tahminler:
        return None
    agirlik = np.array([n for _, _, n in tahminler], dtype=float)
    xy = sum(w * p for (_, p, _), w in zip(tahminler, agirlik)) / agirlik.sum()
    tc = sum(w * tc for (tc, _, _), w in zip(tahminler, agirlik)) / agirlik.sum()
    return float(tc), xy, len(tahminler)


def temas_hesapla(t, X, i_sekme, olcum_hatasi_m=0.03, deneme=200,
                  pencere_once=0.35, pencere_sonra=0.25, tohum=0):
    """Yere temas noktasi ve hata payi.

    Donus sozlugu: zaman, xy (m), sigma_m, kaynak sayisi (1: tek yol, 2: inis+cikis)
    """
    t = np.asarray(t, dtype=float)
    X = np.asarray(X, dtype=float)
    ana = _temas_tek(t, X, i_sekme, pencere_once, pencere_sonra)
    if ana is None:
        return None
    tc, xy, kaynak = ana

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

    rng = np.random.default_rng(tohum)
    ornekler = []
    for _ in range(deneme):
        Xg = X + rng.normal(0, sigma_olcum, X.shape)
        r = _temas_tek(t, Xg, i_sekme, pencere_once, pencere_sonra)
        if r is not None:
            ornekler.append(r[1])
    if len(ornekler) < deneme // 4:
        sigma = 0.5
    else:
        o = np.array(ornekler)
        sigma = float(np.sqrt(np.mean(np.sum((o - xy) ** 2, axis=1)) / 2))
    return {"zaman": tc, "xy": xy, "sigma_m": sigma, "kaynak": kaynak}
