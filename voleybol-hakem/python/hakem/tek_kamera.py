"""Tek kamera (tek telefon) ile dip cizgi hakemligi: topun 3B yolu ve yere temas.

Telefon dip cizginin uzantisinda, yan cizginin ~4 m disinda durur ve cizgi
boyunca bakar. Kameranin merkezi dip cizginin DIKEY DUZLEMINDE oldugu icin bu
duzlem goruntude tek bir cizgiye duser: topun cizginin hangi tarafinda
oldugu, derinligi bilinmese bile goruntuden okunur. Bu dosya:

1. Secilen top tespitlerinden (t, u, v) kamera isinlarini hesaplar.
2. Sekme adaylarini bulur: topun yukseklik acisinin asagi inip yukari
   donmeye basladigi kareler (2B, tek kamerada).
3. Sekmeden onceki (inis) ve sonraki (cikis) bolume AYRI AYRI 3B balistik
   egri oturtur: yercekimi bilinir, hava direnci yaklasik bilinir, istenirse
   ek bir dikey ivme (top donusu) de bulunur. Egri dogrudan goruntudeki
   noktalara (yeniden projeksiyon hatasi en aza indirilerek, Gauss-Newton /
   Levenberg-Marquardt) oturtulur. Derinligi (olcegi) yercekimi belirler.
4. Iki bolum, ortak bir yere temas noktasinda (z = top yaricapi) birlestirilir
   (ortak oturtma). Hata payi, oturtmanin kovaryansindan bulunur.
5. Ayni oturtma temas yuksekligi serbest birakilarak tekrarlanir: temas
   yerden yukarida ise (oyuncu temasi) bu gorunur (sahte sekme reddi).
6. Ayrica sadece goruntu geometrisiyle (fizik kullanmadan) inis ve cikis
   izlerinin kesistigi nokta bulunur ve topun cizgi duzleminin hangi
   tarafinda yere degdigi hesaplanir. 3B hesap ile uyusmazsa KARARSIZ.
"""
import math

import numpy as np

from .saha import TOP_YARICAP
from .yorunge import OZELLIK_SAYISI, sekme_turu

G = 9.81
HAVA = 0.036            # 1/m, hava direnci (voleybol topu, yaklasik)
ADIM = 1.0 / 240.0      # sn, yol hesabinin zaman adimi

# Tek kameraya gore ayarlanmis sahte sekme toleranslari (ikili kameradan genis)
TEK_KAMERA_DOGRULAMA = {
    "yukseklik_toleransi_m": 0.08,
    "tolerans_katsayisi": 2.5,
    "kesin_yukseklik_siniri_m": 0.10,
    "en_fazla_belirsizlik_m": 0.20,
    "en_fazla_sekme_katsayisi": 1.0,
    "en_fazla_yon_degisimi_derece": 25,
    "en_fazla_yatay_oran": 1.15,
    "alan_payi_m": 5.0,
    "en_az_inis_hizi_mps": 2.0,
    "en_fazla_hata_payi_m": 0.30,
    "en_az_inis_yuksekligi_m": 0.5,
    "en_az_yatay_hiz_mps": 2.0,
}

VARSAYILAN_HESAP = {
    "piksel_hatasi_px": 1.0,        # top merkezinin goruntudeki olcum hatasi
    "zaman_belirsizligi_ms": 1.0,   # duzenlenmis kare zamanlarindaki kalan hata
    "kalibrasyon_hatasi_px": 0.7,   # kalibrasyondan gelen aci hatasi (piksel)
    "kalibrasyon_derinlik_orani": 0.006,  # cizgi boyunca (derinlik) olcek hatasi
    "pencere_once_sn": 0.45,        # sekmeden once kullanilan sure
    "pencere_sonra_sn": 0.30,       # sekmeden sonra kullanilan sure
    "ek_ivme_onsel": [0.5, 1.5],    # ek dikey ivme (m/s2): beklenen, belirsizlik
    "cizgi_yakini_m": 1.5,          # cizgiye bundan uzak temaslara karar verilmez
    "cizgi_x_payi_m": 1.0,          # cizgi boyunca: sahanin bu kadar disina kadar
}


# ---------------------------------------------------------------------------
# Kamera geometrisi
# ---------------------------------------------------------------------------

class TekKamera:
    """Kalibre edilmis kamera icin isin / izdusum yardimcisi (bozulmasiz piksel)."""

    def __init__(self, model):
        self.model = model
        self.K = np.asarray(model.K, float)
        self.Kinv = np.linalg.inv(self.K)
        self.R = model.R
        self.t = model.tvec.ravel()
        self.C = model.konum
        self.f = float(self.K[0, 0])

    def duzelt(self, uv):
        return self.model.bozulmayi_gider(np.asarray(uv, float).reshape(-1, 2))

    def normal(self, uv_duz):
        """Bozulmasiz pikselden normallestirilmis kamera koordinati (a, b)."""
        h = np.column_stack([uv_duz, np.ones(len(uv_duz))]) @ self.Kinv.T
        return h[:, :2] / h[:, 2:3]

    def yon(self, ab):
        """Normallestirilmis (a, b) -> dunya koordinatinda birim isin yonu."""
        ab = np.asarray(ab, float).reshape(-1, 2)
        d = np.column_stack([ab, np.ones(len(ab))]) @ self.R     # R^T * [a b 1]
        return d / np.linalg.norm(d, axis=1, keepdims=True)

    def izdusum(self, X):
        """X: (..., 3) -> bozulmasiz piksel (..., 2)."""
        Xc = X @ self.R.T + self.t
        z = np.maximum(Xc[..., 2:3], 1e-3)
        return Xc[..., :2] / z * self.f + self.K[:2, 2]

    def yere_kesisim(self, d, z=TOP_YARICAP):
        """Isinin z yuksekligindeki duzlemi kestigi nokta (yoksa None)."""
        if d[2] > -1e-4:
            return None
        s = (z - self.C[2]) / d[2]
        return self.C + s * d


# ---------------------------------------------------------------------------
# Fizik: yercekimi + hava direnci + ek dikey ivme
# ---------------------------------------------------------------------------

def yol(P0, V0, A, tau):
    """Baslangic durumlarindan (B tane) tau anlarindaki konumlar.

    P0, V0: (B, 3); A: (B,) ek asagi ivme (m/s2, top donusu); tau: (M, B)
    baslangica gore zaman (negatif olabilir: geriye dogru). Donus (M, B, 3).
    """
    P0 = np.atleast_2d(P0)
    V0 = np.atleast_2d(V0)
    B = len(P0)
    tau = np.asarray(tau, float).reshape(-1, B)
    sonuc = np.empty(tau.shape + (3,))
    g = np.zeros((B, 3))
    g[:, 2] = -(G + np.asarray(A, float).reshape(B))
    bidx = np.broadcast_to(np.arange(B), tau.shape)
    for isaret in (1.0, -1.0):
        maske = tau >= 0 if isaret > 0 else tau < 0
        if not maske.any():
            continue
        T = float(np.max(np.abs(tau[maske])))
        if T < 1e-9:
            sonuc[maske] = np.broadcast_to(P0, tau.shape + (3,))[maske]
            continue
        n = max(1, int(math.ceil(T / ADIM)))
        h = isaret * T / n
        izgara = np.empty((n + 2, B, 3))
        p, v = P0.astype(float).copy(), V0.astype(float).copy()
        izgara[0] = p
        for k in range(n + 1):
            a1 = g - HAVA * np.sqrt(np.einsum("ij,ij->i", v, v))[:, None] * v
            vm = v + 0.5 * h * a1
            a2 = g - HAVA * np.sqrt(np.einsum("ij,ij->i", vm, vm))[:, None] * vm
            p = p + h * vm
            v = v + h * a2
            izgara[k + 1] = p
        s = np.abs(tau) / abs(h)
        i = np.clip(np.floor(s).astype(int), 0, n)
        f = (s - i)[..., None]
        deger = izgara[i, bidx] * (1 - f) + izgara[i + 1, bidx] * f
        sonuc[maske] = deger[maske]
    return sonuc


def yol_hiz(p0, v0, a, tau):
    """Tek durum icin tau anlarindaki (konum, hiz). Sayisal turevle hiz."""
    tau = np.asarray(tau, float)
    e = 1e-3
    X = yol(p0, v0, [a], tau[:, None])[:, 0]
    Xe = yol(p0, v0, [a], (tau + e)[:, None])[:, 0]
    return X, (Xe - X) / e


# ---------------------------------------------------------------------------
# Levenberg-Marquardt (sayisal Jacobian, toplu hesap)
# ---------------------------------------------------------------------------

def _lm(artik, theta0, adimlar, en_fazla=20, tol=1e-6):
    """artik(Theta (B, P)) -> (B, R). Donus: theta, J, r (son), basarili."""
    theta = np.asarray(theta0, float).copy()
    P = len(theta)
    adimlar = np.asarray(adimlar, float)
    lam = 1e-3
    r = artik(theta[None])[0]
    maliyet = float(r @ r)
    J = None
    for _ in range(en_fazla):
        Th = np.vstack([theta, theta + np.diag(adimlar)])
        R = artik(Th)
        r = R[0]
        J = ((R[1:] - r) / adimlar[:, None]).T          # (R, P)
        JtJ = J.T @ J
        g = J.T @ r
        iyilesti = False
        for _ in range(8):
            A = JtJ + lam * np.diag(np.diag(JtJ) + 1e-9)
            try:
                d = -np.linalg.solve(A, g)
            except np.linalg.LinAlgError:
                lam *= 10
                continue
            yeni = theta + d
            r2 = artik(yeni[None])[0]
            m2 = float(r2 @ r2)
            if np.isfinite(m2) and m2 < maliyet:
                theta, r, eski = yeni, r2, maliyet
                maliyet = m2
                lam = max(lam / 5, 1e-7)
                iyilesti = True
                break
            lam *= 10
        if not iyilesti or eski - maliyet < tol * (1 + eski):
            break
    Th = np.vstack([theta, theta + np.diag(adimlar)])
    R = artik(Th)
    r = R[0]
    J = ((R[1:] - r) / adimlar[:, None]).T
    return theta, J, r, bool(np.isfinite(r).all())


def _kovaryans(J, r, n_olcum_artik, P):
    """Parametre kovaryansi; artiklar beklenenden buyukse buyutulur."""
    dof = max(1, n_olcum_artik - P)
    olcek = max(1.0, float(r[:n_olcum_artik] @ r[:n_olcum_artik]) / dof)
    try:
        return np.linalg.pinv(J.T @ J) * olcek, olcek
    except np.linalg.LinAlgError:
        return None, olcek


# ---------------------------------------------------------------------------
# Sekme adaylari (2B)
# ---------------------------------------------------------------------------

def yukseklik_acisi(yonler):
    """Isinin yatayla yaptigi acinin tanjanti (asagi negatif)."""
    return yonler[:, 2] / np.hypot(yonler[:, 0], yonler[:, 1])


def temas_adaylari_2b(t, E, en_az_hiz=0.04, en_fazla_bosluk=0.25):
    """Yukseklik acisinin inip yukari dondugu kareler + iz inerken bittiyse
    son kare. E: yukseklik acisi tanjanti, t: zaman."""
    if len(t) < 5:
        return []
    dt = np.diff(t)
    dE = np.diff(E) / np.maximum(dt, 1e-6)
    sonuc = []
    for i in range(1, len(dE)):
        if dE[i - 1] < -en_az_hiz and dE[i] > en_az_hiz and \
                dt[i - 1] <= en_fazla_bosluk and dt[i] <= en_fazla_bosluk:
            # iki kare arasinda: daha asagidaki (E kucuk) kare
            sonuc.append(i)
    if len(t) >= 4 and np.all(dE[-3:] < -en_az_hiz):
        if not sonuc or t[-1] - t[sonuc[-1]] > 0.3:
            sonuc.append(len(t) - 1)
    return sonuc


# ---------------------------------------------------------------------------
# Goruntu geometrisiyle (fiziksiz) temas: inis ve cikis izlerinin kesisimi
# ---------------------------------------------------------------------------

def _polinom(t, y, derece, s):
    A = np.vander(t, derece + 1, increasing=True)
    c, *_ = np.linalg.lstsq(A, y, rcond=None)
    art = y - A @ c
    dof = max(1, len(t) - derece - 1)
    olcek = max(1.0, float(art @ art) / (dof * s * s))
    cov = np.linalg.pinv(A.T @ A) * s * s * olcek
    return c, cov


def goruntu_temasi(kam, t, ab, on, sonra, s_norm, deneme=150, tohum=0):
    """Inis ve cikis izlerinin goruntude kesistigi an ve nokta.

    ab: normallestirilmis goruntu koordinatlari. on / sonra: maske. Donus:
    (tv, xy, sigma_xy (2), y orneklerinin std'si) veya None.
    """
    io, js = np.nonzero(on)[0][-6:], np.nonzero(sonra)[0][:6]
    if len(io) < 3 or len(js) < 2:
        return None
    t0 = 0.5 * (t[io[-1]] + t[js[0]])
    egriler = []
    for idx in (io, js):
        tt = t[idx] - t0
        derece = 2 if len(idx) >= 4 else 1
        egriler.append([_polinom(tt, ab[idx, k], derece, s_norm) for k in (0, 1)])
    ara = np.arange(t[io[-1]] - t0 - 0.05, t[js[0]] - t0 + 0.05, 0.0005)
    V = np.vander(ara, 3, increasing=True)

    def tepe(cs):
        (a1, b1), (a2, b2) = cs
        pa1 = V[:, :len(a1)] @ a1
        pb1 = V[:, :len(b1)] @ b1
        pa2 = V[:, :len(a2)] @ a2
        pb2 = V[:, :len(b2)] @ b2
        d = (pa1 - pa2) ** 2 + (pb1 - pb2) ** 2
        k = int(np.argmin(d))
        return ara[k], np.array([0.5 * (pa1[k] + pa2[k]), 0.5 * (pb1[k] + pb2[k])])

    def nokta(cs):
        tv, abv = tepe(cs)
        g = kam.yere_kesisim(kam.yon(abv)[0])
        return tv, g

    tv, g = nokta([[c for c, _ in e] for e in egriler])
    if g is None:
        return None
    rng = np.random.default_rng(tohum)
    ornek = []
    for _ in range(deneme):
        cs = [[rng.multivariate_normal(c, cov) for c, cov in e] for e in egriler]
        _, gg = nokta(cs)
        if gg is not None:
            ornek.append(gg[:2])
    if len(ornek) < deneme // 2:
        return None
    o = np.array(ornek)
    sig = (np.percentile(o, 84, axis=0) - np.percentile(o, 16, axis=0)) / 2
    return t0 + tv, g[:2], sig


# ---------------------------------------------------------------------------
# 3B oturtmalar
# ---------------------------------------------------------------------------

def _dogrusal_hiz(kam, yonler, tau, p0, gecerli=None):
    """p(tau) = p0 + v*tau + g*tau^2/2 iken isinlardan v'yi (dogrusal) bulur."""
    satir, sag = [], []
    for d, ta in zip(yonler, tau):
        e1 = np.cross(d, [0, 0, 1.0])
        if np.linalg.norm(e1) < 1e-6:
            e1 = np.cross(d, [1.0, 0, 0])
        e1 /= np.linalg.norm(e1)
        e2 = np.cross(d, e1)
        q = p0 + np.array([0, 0, -0.5 * G * ta * ta]) - kam.C
        for e in (e1, e2):
            satir.append(e * ta)
            sag.append(-e @ q)
    A, b = np.array(satir), np.array(sag)
    return np.linalg.lstsq(A, b, rcond=None)[0]


def _dogrusal_bolum(kam, yonler, tau):
    """p(tau) = p0 + v*tau + g*tau^2/2: isinlardan (p0, v) dogrusal cozum."""
    satir, sag = [], []
    for d, ta in zip(yonler, tau):
        e1 = np.cross(d, [0, 0, 1.0])
        if np.linalg.norm(e1) < 1e-6:
            e1 = np.cross(d, [1.0, 0, 0])
        e1 /= np.linalg.norm(e1)
        e2 = np.cross(d, e1)
        for e in (e1, e2):
            satir.append(np.r_[e, e * ta])
            sag.append(e @ (kam.C - np.array([0, 0, -0.5 * G * ta * ta])))
    A, b = np.array(satir), np.array(sag)
    x = np.linalg.lstsq(A, b, rcond=None)[0]
    return x[:3], x[3:]


class _Olcumler:
    def __init__(self, t, uv_duz, s_px, r=None):
        self.t = np.asarray(t, float)
        self.uv = np.asarray(uv_duz, float)
        self.s = float(s_px)
        self.r = None if r is None else np.maximum(np.asarray(r, float), 0.5)

    def sec(self, m):
        return _Olcumler(self.t[m], self.uv[m], self.s, None if self.r is None else self.r[m])


def bolum_oturt(kam, olc, t_ref, a_onsel):
    """Tek bolume (inis veya cikis) 3B egri: parametreler [p(3), v(3), a] t_ref aninda."""
    tau = olc.t - t_ref
    yonler = kam.yon(kam.normal(olc.uv))
    try:
        p0, v0 = _dogrusal_bolum(kam, yonler, tau)
    except np.linalg.LinAlgError:
        return None
    if not np.all(np.isfinite(p0)):
        return None
    a0, sa = a_onsel

    def artik(Th):
        X = yol(Th[:, :3], Th[:, 3:6], Th[:, 6], np.repeat(tau[:, None], len(Th), 1))
        uv = kam.izdusum(X)                                   # (M, B, 2)
        r = ((uv - olc.uv[:, None, :]) / olc.s).transpose(1, 0, 2).reshape(len(Th), -1)
        return np.column_stack([r, (Th[:, 6] - a0) / sa])

    th, J, r, ok = _lm(artik, np.r_[p0, v0, a0], [1e-3] * 3 + [1e-3] * 3 + [1e-2])
    if not ok:
        return None
    cov, olcek = _kovaryans(J, r, 2 * len(tau), 7)
    return {"theta": th, "cov": cov, "t_ref": t_ref, "artik_olcek": olcek, "J": J}


def bolum_yere_degme(b, yon, sinir=0.6):
    """Oturtulmus bolumun z = yaricap oldugu an ve nokta. yon=+1: ileri (inis
    bolumu yere iner), -1: geri (cikis bolumu yerden kalkmistir)."""
    th = b["theta"]
    tau = yon * np.arange(0, sinir, 0.002)
    X = yol(th[:3], th[3:6], [th[6]], tau[:, None])[:, 0]
    z = X[:, 2] - TOP_YARICAP
    alt = np.nonzero(z <= 0)[0]
    if len(alt) == 0 or alt[0] == 0:
        return None
    k = alt[0]
    w = z[k - 1] / (z[k - 1] - z[k])
    p = X[k - 1] + w * (X[k] - X[k - 1])
    return b["t_ref"] + tau[k - 1] + w * (tau[k] - tau[k - 1]), p


class _OrtakDuzen:
    """Ortak oturtma parametre duzeni: [x, y, (z), tc, vin(3), (vout(3)), a]."""

    def __init__(self, serbest_z, cikis_var):
        self.serbest_z = serbest_z
        self.cikis_var = cikis_var
        i = 2
        self.iz = None
        if serbest_z:
            self.iz = i
            i += 1
        self.itc = i
        self.ivin = slice(i + 1, i + 4)
        i += 4
        self.ivout = None
        if cikis_var:
            self.ivout = slice(i, i + 3)
            i += 3
        self.ia = i
        self.P = i + 1

    def adimlar(self):
        a = [1e-3, 1e-3] + ([1e-3] if self.serbest_z else []) + [1e-4] + [1e-3] * 3 + \
            ([1e-3] * 3 if self.cikis_var else []) + [1e-2]
        return a

    def p(self, Th):
        z = Th[:, self.iz] if self.serbest_z else np.full(len(Th), TOP_YARICAP)
        return np.column_stack([Th[:, 0], Th[:, 1], z])


def ortak_oturt(kam, on, sonra, theta0, duzen, a_onsel, boyut=None):
    """Inis + cikis tek temas noktasinda birlesik oturtma.

    boyut: (carpan, sigma_log) verilirse topun goruntudeki yaricapi da
    kullanilir (uzaklik ipucu): r_olculen ~ carpan * f * R / derinlik.
    """
    a0, sa = a_onsel

    def artik(Th):
        B = len(Th)
        P = duzen.p(Th)
        tc = Th[:, duzen.itc]
        A = Th[:, duzen.ia]
        parca = []
        bolumler = [(on, Th[:, duzen.ivin])]
        if duzen.cikis_var:
            bolumler.append((sonra, Th[:, duzen.ivout]))
        boy = []
        for o, V in bolumler:
            X = yol(P, V, A, o.t[:, None] - tc[None, :])
            parca.append(((kam.izdusum(X) - o.uv[:, None, :]) / o.s).transpose(1, 0, 2).reshape(B, -1))
            if boyut is not None and o.r is not None:
                derin = np.maximum((X @ kam.R.T + kam.t)[..., 2], 0.3)       # (M, B)
                beklenen = np.log(boyut[0] * kam.f * TOP_YARICAP / derin)
                boy.append(((np.log(o.r)[:, None] - beklenen) / boyut[1]).T)
        parca.append(((A - a0) / sa)[:, None])
        parca += boy
        return np.hstack(parca)

    th, J, r, ok = _lm(artik, theta0, duzen.adimlar())
    if not ok:
        return None
    n = 2 * (len(on.t) + (len(sonra.t) if duzen.cikis_var else 0))
    cov, olcek = _kovaryans(J, r, n, duzen.P)
    return {"theta": th, "cov": cov, "artik": r[:n], "artik_olcek": olcek}


# ---------------------------------------------------------------------------
# Ana hesap
# ---------------------------------------------------------------------------

def _ozellikler(th, duzen):
    """Sekme ozellikleri (bkz. yorunge.OZELLIK_SAYISI) parametrelerden."""
    oz = np.full(OZELLIK_SAYISI, np.nan)
    vi = th[duzen.ivin]
    oz[0] = th[duzen.iz] if duzen.serbest_z else TOP_YARICAP
    oz[5] = -vi[2]
    if duzen.cikis_var:
        vo = th[duzen.ivout]
        if vi[2] < -0.3:
            oz[1] = vo[2] / -vi[2]
        hi, ho = float(np.hypot(*vi[:2])), float(np.hypot(*vo[:2]))
        if hi > 2.0:
            oz[2] = ho / hi
            cos = float(np.dot(vi[:2], vo[:2])) / (hi * ho + 1e-9)
            oz[3] = math.degrees(math.acos(max(-1.0, min(1.0, cos))))
    return oz


def _gurultu_guvenli(cov, P):
    if cov is None or not np.all(np.isfinite(cov)):
        return None
    w, V = np.linalg.eigh(0.5 * (cov + cov.T))
    return V * np.sqrt(np.maximum(w, 0))


def cizgi_mesafesi(xy, cizgi):
    """Cizgiye gore isaretli uzaklik (m): pozitif = saha ici yonunde."""
    return cizgi["ic_yon"] * (float(xy[1]) - cizgi["y"])


def temas_hesapla_tek(kam, t, uv, i_sekme, cizgi, ayar=None, dogrulama=None, tohum=0,
                      r=None, boyut_carpani=1.0, olcek_hazir=True):
    """Tek kameradan yere temas.

    kam: TekKamera. t: kare zamanlari (duzenlenmis). uv: top merkezi (ham
    piksel). r: topun goruntudeki yaricapi (piksel, istege bagli). i_sekme:
    aday indisi. cizgi: {"y": 0.0, "ic_yon": +1, "ad": ...}. boyut_carpani:
    tespit edilen yaricapin gercege orani (ogrenilir, bkz. BoyutOgrenici).
    olcek_hazir: boyut carpani henuz ogrenilmediyse False; o zaman temas
    yuksekligine dayanan "oyuncu temasi" karari KARARSIZ'a cevrilir (olcek
    hatali olabilir, gercek sekme reddedilmesin).

    Donus sozlugu (None: hesap yapilamadi):
      zaman, xy, sigma_m (cizgiye dik yonde 1 sigma), sigma_xy, tur, neden,
      temas_yuksekligi_m, yukseklik_belirsizligi_m, sekme_katsayisi,
      goruntu (fiziksiz goruntu hesabi: {"xy", "sigma_m"} veya None),
      boyut_orani (olculen / beklenen yaricap, yere temas varsayimiyla),
      yorunge_t, yorunge_xyz (cizim icin), kaynak (1: sadece inis, 2: inis+cikis)
    """
    h = dict(VARSAYILAN_HESAP)
    h.update(ayar or {})
    dg = dict(TEK_KAMERA_DOGRULAMA)
    dg.update(dogrulama or {})
    a_onsel = tuple(h["ek_ivme_onsel"])
    t = np.asarray(t, float)
    uv_duz = kam.duzelt(uv)
    ab = kam.normal(uv_duz)
    t_s = t[i_sekme]
    son_nokta = i_sekme == len(t) - 1
    on = (t <= t_s) & (t >= t_s - h["pencere_once_sn"])
    sonra = (t > t_s) & (t <= t_s + h["pencere_sonra_sn"])
    if on.sum() < 4:
        return None
    s_px = h["piksel_hatasi_px"]
    s_norm = s_px / kam.f
    tum = _Olcumler(t, uv_duz, s_px, r)

    # 1) Goruntu geometrisi (fiziksiz): inis ve cikis izlerinin kesisimi.
    # Sekme anindaki en alt kare inise mi cikisa mi ait belli degil: once disarida birak.
    gor = None
    if not son_nokta and sonra.sum() >= 2:
        on2 = on.copy()
        on2[i_sekme] = False
        gor = goruntu_temasi(kam, t, ab, on2, sonra, s_norm, tohum=tohum)
        if gor is not None and t_s >= gor[0]:
            on, sonra = on2, sonra.copy()
            sonra[i_sekme] = True

    # 2) Bolumlere ayri ayri 3B egri (her biri kendi yere degme noktasini verir)
    Oon = tum.sec(on)
    b_on = bolum_oturt(kam, Oon, Oon.t[-1], a_onsel)
    if b_on is None:
        return None
    yd_on = bolum_yere_degme(b_on, +1)
    cikis_var = sonra.sum() >= 3
    Osonra = tum.sec(sonra) if sonra.sum() else None
    b_sonra = bolum_oturt(kam, Osonra, Osonra.t[0], a_onsel) if cikis_var else None
    yd_sonra = bolum_yere_degme(b_sonra, -1) if b_sonra is not None else None
    if b_sonra is None:
        cikis_var = False

    # 3) Birlestirme: iki bolum ortak bir yer temas noktasinda (z = yaricap)
    baslangic = []
    if gor is not None:
        baslangic.append((gor[0], np.r_[gor[1], TOP_YARICAP]))
    for yd in (yd_on, yd_sonra):
        if yd is not None:
            baslangic.append(yd)
    if not baslangic:
        return None
    tc0 = float(np.median([a[0] for a in baslangic]))
    p0 = np.median([a[1] for a in baslangic], axis=0)
    p0[2] = TOP_YARICAP
    vin0 = _dogrusal_hiz(kam, kam.yon(kam.normal(Oon.uv)), Oon.t - tc0, p0)
    theta0 = [p0[0], p0[1], tc0, *vin0]
    if cikis_var:
        theta0 += list(_dogrusal_hiz(kam, kam.yon(kam.normal(Osonra.uv)), Osonra.t - tc0, p0))
    theta0.append(a_onsel[0])
    duzen = _OrtakDuzen(False, cikis_var)
    ort = ortak_oturt(kam, Oon, Osonra, np.array(theta0), duzen, a_onsel)
    if ort is None:
        return None
    th = ort["theta"]

    # Uyusmayan (yanlis secilmis) en fazla 2 nokta varsa ayikla ve tekrar oturt
    art = np.abs(ort["artik"]).reshape(-1, 2).max(axis=1)
    sinir = max(5.0, 4.0 * math.sqrt(max(1.0, ort["artik_olcek"])))
    kotu = art > sinir
    if 0 < kotu.sum() <= 2:
        n_on = len(Oon.t)
        if (~kotu[:n_on]).sum() >= 4:
            Oon2 = Oon.sec(~kotu[:n_on])
            Osonra2, duzen2, th2 = Osonra, duzen, th
            if cikis_var:
                Osonra2 = Osonra.sec(~kotu[n_on:])
                if len(Osonra2.t) < 3:
                    duzen2 = _OrtakDuzen(False, False)
                    th2 = np.r_[th[:6], th[-1]]
            o2 = ortak_oturt(kam, Oon2, Osonra2, th2, duzen2, a_onsel)
            if o2 is not None:
                ort, th, Oon, Osonra, duzen = o2, o2["theta"], Oon2, Osonra2, duzen2
                cikis_var = duzen.cikis_var
    tc = float(th[duzen.itc])
    xy = th[:2].copy()
    cov = ort["cov"]
    if cov is None:
        return None

    # Hata payi: oturtma kovaryansi + kalan zaman ve kalibrasyon belirsizligi
    vin = th[duzen.ivin]
    uzaklik = float(np.linalg.norm(np.r_[xy, TOP_YARICAP] - kam.C))
    s_t = h["zaman_belirsizligi_ms"] / 1000.0
    s_kal = uzaklik * h["kalibrasyon_hatasi_px"] / kam.f
    s_derin = abs(xy[0] - kam.C[0]) * h["kalibrasyon_derinlik_orani"]
    s_x = math.sqrt(max(cov[0, 0], 0) + s_kal ** 2 + s_derin ** 2 + (abs(vin[0]) * s_t) ** 2)
    s_y = math.sqrt(max(cov[1, 1], 0) + s_kal ** 2 + (0.5 * abs(vin[1]) * s_t) ** 2)

    # Yere temas varsayimiyla beklenen ve olculen top yaricapi orani
    P_c = np.array([[xy[0], xy[1], TOP_YARICAP]])
    X_on = yol(P_c, vin[None], [th[duzen.ia]], (Oon.t - tc)[:, None])[:, 0]
    boyut_orani = None
    if Oon.r is not None:
        derin = (X_on @ kam.R.T + kam.t)[:, 2]
        boyut_orani = float(np.median(Oon.r * derin / (kam.f * TOP_YARICAP)))

    # 4) Temas yuksekligi serbest: temas yerde mi (yoksa oyuncuda mi)?
    #    Olcegi yercekimi + topun goruntudeki boyutu belirler.
    oz = np.full(OZELLIK_SAYISI, np.nan)
    oz_std = None
    duzen_s = _OrtakDuzen(True, cikis_var)
    boyut = (boyut_carpani, h.get("boyut_sigma_log", 0.15)) if Oon.r is not None else None
    serbest = ortak_oturt(kam, Oon, Osonra, np.r_[th[:2], TOP_YARICAP, th[2:]], duzen_s,
                          a_onsel, boyut=boyut)
    if serbest is not None and serbest["cov"] is not None:
        ths = serbest["theta"]
        oz = _ozellikler(ths, duzen_s)
        L = _gurultu_guvenli(serbest["cov"], duzen_s.P)
        if L is not None:
            rng = np.random.default_rng(tohum + 1)
            ornek = ths[None] + rng.normal(size=(300, duzen_s.P)) @ L.T
            oa = np.array([_ozellikler(o, duzen_s) for o in ornek])
            oz_std = np.full(OZELLIK_SAYISI, np.nan)
            for i in range(OZELLIK_SAYISI):
                v = oa[np.isfinite(oa[:, i]), i]
                if len(v) >= 30:
                    oz_std[i] = float(np.percentile(v, 84) - np.percentile(v, 16)) / 2
    oz[4] = float(X_on[:, 2].min())
    oz[6] = float(len(Oon.t))
    if not cikis_var:
        oz[0] = np.nan          # sadece inis goruldu: temas yuksekligi olculemez

    tur, neden = sekme_turu(oz, oz_std, xy, dg)
    # Olcekten bagimsiz sekme kontrolleri (sekme katsayisi, yon, yatay hiz, inis
    # hizi) tutuyorsa bu temastan boyut carpani ogrenilebilir.
    olcek_ornegi = None
    if cikis_var and boyut_orani is not None and \
            np.isfinite(oz[1]) and oz[1] <= dg["en_fazla_sekme_katsayisi"] and \
            (not np.isfinite(oz[3]) or oz[3] <= dg["en_fazla_yon_degisimi_derece"]) and \
            (not np.isfinite(oz[2]) or oz[2] <= dg["en_fazla_yatay_oran"]) and \
            oz[5] >= dg["en_az_inis_hizi_mps"]:
        olcek_ornegi = boyut_orani
    # Olculemeyen / anlamsiz izler (zipalayan oyuncunun kafasi, yere hic
    # yaklasmayan nesne): karar verilmez, sadece gunluge yazilir.
    if tur == "belirsiz" and oz_std is not None and np.isfinite(oz_std[0]) and oz_std[0] > 1.0:
        tur, neden = "tutarsiz", f"temas yuksekligi olculemedi (+/-{oz_std[0]*100:.0f} cm), top izi degil"
    if tur == "belirsiz" and np.isfinite(oz[4]) and oz[4] - TOP_YARICAP > 1.5:
        tur, neden = "tutarsiz", f"iz yerden {oz[4]:.1f} m yukarida bitti, top inisi degil"
    if not olcek_hazir and tur == "oyuncu" and neden.startswith("temas yerden"):
        tur, neden = "belirsiz", neden + " olabilir (olcek henuz ogreniliyor)"
    if tur == "yer" and np.isfinite(oz[0]) and oz_std is not None and np.isfinite(oz_std[0]):
        alti = TOP_YARICAP - oz[0]
        if alti > dg["yukseklik_toleransi_m"] + dg["tolerans_katsayisi"] * oz_std[0]:
            tur, neden = "belirsiz", f"temas yerin {alti*100:.0f} cm altinda gorunuyor (olcek tutarsiz)"
    a_ek = float(th[duzen.ia])
    s_a = math.sqrt(max(cov[duzen.ia, duzen.ia], 0))
    if tur == "yer" and a_ek - 2 * s_a > h.get("en_fazla_ek_ivme", 5.0):
        tur, neden = "belirsiz", f"yere temas varsayimi tutmuyor (ek ivme {a_ek:.1f} m/s2)"
    if tur in ("yer", "belirsiz") and a_ek + 2 * s_a < -h.get("en_fazla_ek_ivme", 5.0):
        # Yercekimini yok sayan cozum: iz top degil veya baska nesneyle karismis
        tur, neden = "tutarsiz", f"iz yercekimine uymuyor (ek ivme {a_ek:.1f} m/s2)"
    # Dip cizgiye dusen top yatay olarak da hizli gelir. Neredeyse dikey inen
    # nesne (ziplayan oyuncunun kafasi, smacci / servisci) top degildir.
    v_yatay = float(np.hypot(vin[0], vin[1]))
    if tur in ("yer", "belirsiz") and v_yatay < dg.get("en_az_yatay_hiz_mps", 2.0):
        tur, neden = "tutarsiz", f"neredeyse dikey indi (yatay hiz {v_yatay:.1f} m/s), top atisi degil"
    # Gercek atista top sekmeden once yuksekten iner; inis yolu hep alcaksa
    # (ayak, yerde yuvarlanan nesne) bu bir top inisi degildir.
    if tur in ("yer", "belirsiz") and float(X_on[:, 2].max()) < dg.get("en_az_inis_yuksekligi_m", 0.5):
        tur, neden = "tutarsiz", f"inis yolu cok alcak ({X_on[:, 2].max()*100:.0f} cm), top inisi degil"
    if tur in ("yer", "belirsiz") and max(s_x, s_y) > dg["en_fazla_hata_payi_m"]:
        tur, neden = "tutarsiz", f"hata payi cok buyuk ({max(s_x, s_y)*100:.0f} cm)"
    if tur == "yer" and not cikis_var:
        neden = "sadece inis goruldu"
    # Bu kameranin cizgisine yakin mi? Degilse karar verilmez (gunluge yazilir).
    d = cizgi_mesafesi(xy, cizgi)
    if tur != "saha_disi" and (abs(d) > h["cizgi_yakini_m"] or
                                not (-h["cizgi_x_payi_m"] <= xy[0] <= 9.0 + h["cizgi_x_payi_m"])):
        tur, neden = "uzak", f"temas {cizgi.get('ad', 'cizgi')} cizgisinden uzak ({d:+.1f} m)"

    # Cizim icin yol
    t_ciz, X_ciz = Oon.t.copy(), X_on
    if cikis_var:
        X_s = yol(P_c, th[duzen.ivout][None], [th[duzen.ia]], (Osonra.t - tc)[:, None])[:, 0]
        t_ciz, X_ciz = np.r_[Oon.t, Osonra.t], np.vstack([X_on, X_s])
    g_sonuc = None
    if gor is not None:
        g_sonuc = {"xy": [float(gor[1][0]), float(gor[1][1])],
                   "sigma_m": float(math.hypot(gor[2][1], s_kal)),
                   "zaman": float(gor[0])}
    return {
        "zaman": tc, "xy": xy, "sigma_m": s_y, "sigma_xy": [s_x, s_y],
        "kaynak": 2 if cikis_var else 1, "tur": tur, "neden": neden,
        "temas_yuksekligi_m": None if not np.isfinite(oz[0]) else round(float(oz[0]), 3),
        "yukseklik_belirsizligi_m": None if oz_std is None or not np.isfinite(oz_std[0])
        else round(float(oz_std[0]), 3),
        "sekme_katsayisi": None if not np.isfinite(oz[1]) else round(float(oz[1]), 2),
        "goruntu": g_sonuc,
        "ayri": {"inis": None if yd_on is None else [float(v) for v in yd_on[1][:2]],
                 "cikis": None if yd_sonra is None else [float(v) for v in yd_sonra[1][:2]]},
        "boyut_orani": boyut_orani,
        "olcek_ornegi": olcek_ornegi,
        "ek_ivme": a_ek,
        "yorunge_t": t_ciz, "yorunge_xyz": X_ciz,
    }


class BoyutOgrenici:
    """Tespit edilen top yaricapinin, yere temas varsayimiyla beklenen
    yaricapa oranini ogrenir. Bu oran hem tespitin top boyutu hatasini
    (hareket bulanikligi topu biraz buyuk gosterir) hem de kalibrasyonun
    olcek hatasini kapsar. Olcekten bagimsiz kontrolleri gecen (yerden sekme
    gibi gorunen) temaslardan ogrenilir. Araya karisan oyuncu temaslari
    orani hep buyuttugu icin dagilimin alt kismi kullanilir. Dosyaya kaydedilir.
    """

    def __init__(self, baslangic=1.0, en_az=4, en_fazla=40, yol=None):
        self.degerler = []
        self.baslangic = float(baslangic)
        self.en_az = en_az
        self.en_fazla = en_fazla
        self.yol = yol
        if yol:
            try:
                import json
                with open(yol, encoding="utf-8") as f:
                    self.degerler = [float(v) for v in json.load(f).get("oranlar", [])][-en_fazla:]
            except (OSError, ValueError):
                pass

    def ekle(self, oran):
        if oran is None or not (0.5 < oran < 2.5):
            return
        self.degerler.append(float(oran))
        del self.degerler[:-self.en_fazla]
        if self.yol:
            try:
                import json
                with open(self.yol, "w", encoding="utf-8") as f:
                    json.dump({"oranlar": self.degerler, "carpan": self.carpan}, f)
            except OSError:
                pass

    @property
    def hazir(self):
        return len(self.degerler) >= self.en_az

    @property
    def carpan(self):
        """Oyuncu temaslari orani hep BUYUTUR (top yere zorlaninca uzak sanilir);
        bu yuzden dagilimin alt kismi kullanilir: en kucuk degerlerin %25'lik
        diliminden en fazla %12 buyuk olanlarin ortancasi."""
        if not self.hazir:
            return self.baslangic
        v = np.sort(self.degerler)
        alt = np.percentile(v, 25)
        return float(np.median(v[v <= alt * 1.12]))


def parcalar(d):
    """Secilen top noktalarini kesintisiz parcalara boler. d: N x 4..6
    (t, u, v, r[, kare_no, parca]). Parca sutunu yoksa hepsi tek parcadir.
    Donus: [indeks dizisi] (zaman sirali)."""
    if len(d) == 0:
        return []
    if d.shape[1] < 6:
        return [np.arange(len(d))]
    p = d[:, 5]
    sinir = np.nonzero(np.diff(p) != 0)[0] + 1
    return [b for b in np.split(np.arange(len(d)), sinir) if len(b)]


def temas_ara(kam, d, cizgi, hesap=None, dogrulama=None, ogrenici=None, t_sonra=-1e18,
              en_az_nokta=6, simdi=None, bekle_sn=0.3, islenen=None):
    """Secilen top noktalarinda yere temas arar (parca parca, zaman sirasiyla).

    d: N x 4..6 (t, u, v, r[, kare_no, parca]). t_sonra: bu andan onceki
    temas adaylari atlanir (zaten karar verilmis olanlar). ogrenici:
    BoyutOgrenici (olcek orneklerini toplar).
    Canli kullanim icin: simdi (su anki zaman) verilirse, temastan sonra en az
    bekle_sn saniyelik veri gelmeden (veya iz bitmeden) aday hesaplanmaz.
    islenen: daha once hesaplanan aday zamanlari listesi (tekrar hesaplanmaz,
    bu fonksiyon listeye ekler).
    Donus: [sonuc] - her temas adayi icin temas_hesapla_tek sonucu (zaman
    sirali; "yer"/"belirsiz" olanlar hakemlik icin, digerleri gunluk icin).
    """
    sonuclar = []
    if len(d) < en_az_nokta:
        return sonuclar
    carpan = ogrenici.carpan if ogrenici is not None else 1.0
    hazir = ogrenici.hazir if ogrenici is not None else True
    for idx in parcalar(d):
        if len(idx) < en_az_nokta:
            continue
        p = d[idx]
        E = yukseklik_acisi(kam.yon(kam.normal(kam.duzelt(p[:, 1:3]))))
        son = float(p[-1, 0])
        for i in temas_adaylari_2b(p[:, 0], E):
            tc = float(p[i, 0])
            if tc <= t_sonra:
                continue
            if islenen is not None and any(abs(tc - x) < 0.12 for x in islenen):
                continue
            if simdi is not None:
                if i == len(p) - 1:
                    if simdi - son < bekle_sn:          # iz gercekten bitti mi?
                        continue
                elif son - tc < bekle_sn and simdi - son < bekle_sn:   # sekme sonrasi veri bekle
                    continue
            if islenen is not None:
                islenen.append(tc)
                del islenen[:-50]
            r = temas_hesapla_tek(kam, p[:, 0], p[:, 1:3], i, cizgi, hesap, dogrulama,
                                  r=p[:, 3], boyut_carpani=carpan, olcek_hazir=hazir)
            if r is None:
                continue
            if ogrenici is not None and r["tur"] not in ("tutarsiz", "saha_disi", "uzak") and \
                    r["sigma_m"] <= 0.05:
                ogrenici.ekle(r["olcek_ornegi"])
                carpan, hazir = ogrenici.carpan, ogrenici.hazir
            r["aday_zamani"] = tc
            sonuclar.append(r)
    sonuclar.sort(key=lambda r: r["aday_zamani"])
    return sonuclar
