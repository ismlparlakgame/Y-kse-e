"""Tek kamerada topun takibi (2B).

Ikinci kamera olmadigi icin iki kamera uyumu (epipolar kontrol) yoktur. Top
su ipuclariyla secilir:

1. Boyut - uzaklik uyumu: her adayin isini, bu kameranin dip cizgisi
   cevresindeki bolgeden (saha + disi + yukseklik) gecer; o bolgedeki
   uzakliklarda 21 cm'lik bir top goruntude belli bir buyuklukte gorunur.
   Cok kucuk / cok buyuk adaylar (uzaktaki lekeler, govde) atilir.
2. Zaman: her aday icin 2B Kalman izi (konum + hiz + ivme, goruntude). Top
   izi tahmin edilen yere en yakin adayi alir; top birkac kare gorunmese de
   iz devam eder.
3. Hiz: goruntudeki hiz, topun boyutundan bulunan uzaklikla m/s'ye cevrilir.
   Yavas nesneler (yuruyen oyuncu, kafa, el) top sayilmaz.
4. Yeni iz: top izi yokken birkac kare tutarli giden, hizli ve top boyutunda
   deneme izi top kabul edilir; o ana kadarki noktalari geriye donuk eklenir.
   Top sektiginde / bir oyuncuya carptiginda yon degistirir: yakinda yeni
   baslayan hizli iz devralir.

Sonuc: kare zamani -> secilen top (u, v, r). 3B yol ve temas noktasi
bu secimlerden hesaplanir (hakem/tek_kamera.py).
"""
import math

import numpy as np

from .saha import TOP_YARICAP


def bolge_kutusu(cizgi_y, ic_yon, x_payi=2.0, ic=9.5, dis=4.0, yukseklik=6.0):
    """Bir dip cizgi cevresinde topun aranacagi kutu: (alt, ust) koseler."""
    y0, y1 = cizgi_y - ic_yon * dis, cizgi_y + ic_yon * ic
    return (np.array([-x_payi, min(y0, y1), 0.0]),
            np.array([9.0 + x_payi, max(y0, y1), yukseklik]))


class BoyutKapisi:
    """Goruntudeki yaricapin, isinin bolgeden gectigi uzakliklara uyumu."""

    def __init__(self, model, kutu, tolerans=1.8):
        self.model = model
        self.K = np.asarray(model.K, float)
        self.Kinv = np.linalg.inv(self.K)
        self.R = model.R
        self.C = model.konum
        self.f = float(self.K[0, 0])
        self.alt, self.ust = kutu
        self.tol = float(tolerans)

    def araliklar(self, uv):
        """Her nokta icin (en kucuk, en buyuk) beklenen yaricap. Isin bolgeye
        girmiyorsa (0, 0)."""
        uv = np.asarray(uv, float).reshape(-1, 2)
        duz = self.model.bozulmayi_gider(uv)
        h = np.column_stack([duz, np.ones(len(duz))]) @ self.Kinv.T
        d = h @ self.R                               # dunya yonu
        d /= np.linalg.norm(d, axis=1, keepdims=True)
        with np.errstate(divide="ignore", invalid="ignore"):
            t1 = (self.alt - self.C) / d
            t2 = (self.ust - self.C) / d
        tmin = np.nanmax(np.minimum(t1, t2), axis=1)
        tmax = np.nanmin(np.maximum(t1, t2), axis=1)
        tmin = np.maximum(tmin, 0.5)
        sonuc = np.zeros((len(uv), 2))
        ok = tmax > tmin
        sonuc[ok, 0] = self.f * TOP_YARICAP / tmax[ok]
        sonuc[ok, 1] = self.f * TOP_YARICAP / tmin[ok]
        return sonuc

    def uygun(self, adaylar):
        """adaylar: K x 4 (u, v, r, puan). Donus: maske ve boyut puani (0..1)."""
        if len(adaylar) == 0:
            return np.zeros(0, bool), np.zeros(0)
        ar = self.araliklar(adaylar[:, :2])
        r = adaylar[:, 2]
        ok = (ar[:, 1] > 0) & (r >= ar[:, 0] / self.tol) & (r <= ar[:, 1] * self.tol)
        return ok, np.where(ok, 1.0, 0.0)


class _Iz2B:
    """Goruntude bir nesnenin izi: durum [u, v, du, dv, ddu, ddv] (piksel)."""

    def __init__(self, t, aday, s_olcum, sarsinti):
        self.x = np.r_[aday["X"], 0.0, 0.0, 0.0, 0.0]
        self.P = np.diag([s_olcum ** 2] * 2 + [2000.0 ** 2] * 2 + [3000.0 ** 2] * 2)
        self.t = t
        self.dogum = t
        self.son = t
        self.ilk_X = aday["X"].copy()
        self.isabet = 1
        self.puan_toplam = aday["puan"]
        self.r_toplam = aday["r"]
        self.gecmis = [(t, aday)]
        self.q = sarsinti ** 2
        self.nis = []
        self._hiz = None

    @property
    def hiz_px(self):
        """Goruntudeki hiz (piksel/sn): son ~0.2 sn'deki noktalara dogru
        oturtularak (Kalman hiz tahmini nesne degistiginde cok oynar)."""
        if self._hiz is not None and self._hiz[0] == self.isabet:
            return self._hiz[1]
        son = [(t, a["X"]) for t, a in self.gecmis if self.son - t <= 0.2][-8:]
        if len(son) < 3:
            v = float(np.hypot(self.x[2], self.x[3]))
        else:
            t = np.array([p[0] for p in son])
            X = np.array([p[1] for p in son])
            t = t - t.mean()
            if np.ptp(t) < 1e-3:
                v = 0.0
            else:
                eg = (t @ (X - X.mean(axis=0))) / (t @ t)
                v = float(np.hypot(*eg))
        self._hiz = (self.isabet, v)
        return v

    @property
    def r_ort(self):
        return self.r_toplam / self.isabet

    @property
    def r_son(self):
        """Son birkac karedeki yaricap (top kameraya yaklasirken hizla buyur)."""
        son = [a["r"] for _, a in self.gecmis[-3:]]
        return float(np.mean(son)) if son else self.r_ort

    @property
    def hiz_mps(self):
        """Goruntudeki hiz, top boyutundan bulunan uzaklikla m/s'ye cevrilir."""
        return self.hiz_px * TOP_YARICAP / max(self.r_ort, 0.5)

    @property
    def ort_puan(self):
        return self.puan_toplam / self.isabet

    @property
    def ort_nis(self):
        return float(np.mean(self.nis[-8:])) if self.nis else 0.0

    @property
    def uyum(self):
        if len(self.nis) < 2:
            return 0.5
        return math.exp(-max(0.0, self.ort_nis - 2.0) / 4.0)

    @property
    def top_benzerligi(self):
        return self.ort_puan * min(1.0, self.hiz_mps / 8.0) * self.uyum

    def ilerlet(self, t):
        dt = t - self.t
        if dt <= 0:
            return
        F = np.eye(6)
        F[0, 2] = F[1, 3] = F[2, 4] = F[3, 5] = dt
        F[0, 4] = F[1, 5] = 0.5 * dt * dt
        Q = np.zeros((6, 6))
        q = self.q
        for i in (0, 1):     # sabit ivme + sarsinti gurultusu
            a, b, c = i, i + 2, i + 4
            Q[a, a] = q * dt ** 5 / 20
            Q[a, b] = Q[b, a] = q * dt ** 4 / 8
            Q[a, c] = Q[c, a] = q * dt ** 3 / 6
            Q[b, b] = q * dt ** 3 / 3
            Q[b, c] = Q[c, b] = q * dt ** 2 / 2
            Q[c, c] = q * dt
        self.x = F @ self.x
        self.P = F @ self.P @ F.T + Q
        self.t = t

    def mesafe(self, X, R):
        y = X - self.x[:2]
        S = self.P[:2, :2] + R
        return float(y @ np.linalg.solve(S, y)), float(np.linalg.norm(y))

    def guncelle(self, t, aday, R):
        S = self.P[:2, :2] + R
        y = aday["X"] - self.x[:2]
        if self.isabet >= 3:
            self.nis.append(float(y @ np.linalg.solve(S, y)))
            if len(self.nis) > 20:
                del self.nis[:10]
        K = self.P[:, :2] @ np.linalg.inv(S)
        self.x = self.x + K @ y
        self.P = self.P - K @ self.P[:2, :]
        self.son = t
        self.isabet += 1
        self.puan_toplam += aday["puan"]
        self.r_toplam += aday["r"]
        self.gecmis.append((t, aday))
        if len(self.gecmis) > 90:
            del self.gecmis[:30]


class TopTakipci2B:
    """Tek kameranin adaylarindan tek bir top izi secer."""

    def __init__(self, ayar=None, olcek=1.0):
        ayar = ayar or {}
        self.kayip_s = float(ayar.get("kayip_tolerans_s", 0.4))
        self.en_az_hiz = float(ayar.get("en_az_hiz_mps", 4.0))
        self.onay_isabet = int(ayar.get("onay_kare_sayisi", 5))
        self.en_az_puan = float(ayar.get("en_az_puan", 0.4))
        self.en_fazla_nis = float(ayar.get("en_fazla_model_hatasi", 6.0))
        self.olcek = float(olcek)                         # cozunurluk / 1280
        self.sarsinti = float(ayar.get("sarsinti_px", 60000.0)) * self.olcek
        self.s_olcum = float(ayar.get("piksel_hatasi_px", 1.5))
        self.en_fazla_deneme = 20
        self.top = None
        self.denemeler = []
        # Parca numarasi: top izi kopup baska bir ize (uzaktaki baska bir nesneye)
        # gecildiginde artar. Sekmede yakindan devralma ayni parcada kalir.
        self.parca = 0

    def _sec(self, iz, adaylar, kullanilan, R):
        en_iyi, en_iyi_m = None, 1e9
        sinir_px = max(120.0 * self.olcek, 6 * iz.r_ort)
        for j, a in enumerate(adaylar):
            if j in kullanilan:
                continue
            d2, d = iz.mesafe(a["X"], R)
            if d > sinir_px or (d2 > 25 and d > 3 * max(iz.r_ort, 3.0)):
                continue
            # boyut da uymali (ayni nesne)
            oran = a["r"] / max(iz.r_son, 0.5)
            if not (0.5 < oran < 2.0):
                continue
            maliyet = d2 - 2.0 * math.log(max(a["puan"], 1e-3)) + 4.0 * math.log(oran) ** 2
            if maliyet < en_iyi_m:
                en_iyi, en_iyi_m = j, maliyet
        return en_iyi

    def _top_olabilir(self, iz, t, isabet=None, hiz=None):
        return (iz.isabet >= (isabet or self.onay_isabet) and t - iz.son < 0.07 and
                iz.hiz_mps >= (hiz or self.en_az_hiz) and iz.ort_puan >= self.en_az_puan and
                iz.ort_nis <= self.en_fazla_nis)

    def adim(self, t, adaylar):
        """Bir kare. adaylar: [{"X": (u,v), "r", "puan", ...}]. Donus (eklenen, geri_alinan)."""
        R = np.eye(2) * self.s_olcum ** 2
        cikti, geri = [], []
        for iz in ([self.top] if self.top else []) + self.denemeler:
            iz.ilerlet(t)
        kullanilan = set()
        if self.top is not None:
            j = self._sec(self.top, adaylar, kullanilan, R)
            if j is not None:
                self.top.guncelle(t, adaylar[j], R)
                kullanilan.add(j)
                cikti.append((t, adaylar[j], self.parca))
        for iz in sorted(self.denemeler, key=lambda i: -i.isabet):
            j = self._sec(iz, adaylar, kullanilan, R)
            if j is not None:
                iz.guncelle(t, adaylar[j], R)
                kullanilan.add(j)
        izler = ([self.top] if self.top else []) + self.denemeler
        for j, a in enumerate(adaylar):
            if j in kullanilan or a["puan"] < 0.2:
                continue
            if any(np.linalg.norm(a["X"] - i.x[:2]) < max(2.0 * a["r"], 6.0) for i in izler):
                continue
            yeni = _Iz2B(t, a, self.s_olcum, self.sarsinti)
            self.denemeler.append(yeni)
            izler.append(yeni)
            kullanilan.add(j)
        self.denemeler = [i for i in self.denemeler if t - i.son <= 0.25]
        if len(self.denemeler) > self.en_fazla_deneme:
            self.denemeler.sort(key=lambda i: (t - i.dogum > 0.15, -i.top_benzerligi))
            self.denemeler = self.denemeler[:self.en_fazla_deneme]

        if self.top is not None:
            kayip = t - self.top.son
            if kayip > self.kayip_s:
                self.top = None
            elif kayip > 0.06:
                # Sekme: top izi bitti, hemen sonra (once degil) son konumun
                # yakininda benzer boyutta hizli yeni bir iz basladi -> ayni top.
                son_X = self.top.gecmis[-1][1]["X"]
                hizli_top = self.top.hiz_mps >= self.en_az_hiz
                for iz in self.denemeler:
                    oran = iz.gecmis[0][1]["r"] / max(self.top.r_son, 0.5)
                    dt = iz.dogum - self.top.son
                    if (hizli_top and
                            self._top_olabilir(iz, t, isabet=3, hiz=0.6 * self.en_az_hiz) and
                            0.5 < oran < 2.0 and -0.035 <= dt < 0.2 and
                            np.linalg.norm(iz.ilk_X - son_X) <
                            4.0 * self.top.r_son + 1.5 * self.top.hiz_px * (max(dt, 0.0) + 0.04)):
                        cikti += self._devral(iz, yakin=True)
                        break
            elif self.top.hiz_mps < 1.0 and t - self.top.dogum > 1.0:
                yavas = [a["X"] for tt, a in self.top.gecmis if t - tt < 0.5]
                if len(yavas) >= 5 and np.ptp(np.array(yavas), axis=0).max() < 4 * self.top.r_ort:
                    self.top = None
        uygun = [i for i in self.denemeler if self._top_olabilir(i, t)]
        if uygun:
            en_iyi = max(uygun, key=lambda i: i.top_benzerligi)
            if self.top is None:
                cikti += self._devral(en_iyi)
            elif en_iyi.top_benzerligi > (1.0 if t - self.top.son > 0.1 else 2.0) * \
                    self.top.top_benzerligi and en_iyi.isabet >= self.onay_isabet + 2:
                geri = list(self.top.gecmis)
                cikti += self._devral(en_iyi)
        return cikti, geri

    def _devral(self, iz, yakin=False):
        eski = self.top
        if not yakin:
            self.parca += 1
        self.top = iz
        self.denemeler = [i for i in self.denemeler if i is not iz]
        if eski is not None and eski.isabet >= 3:
            self.denemeler.append(eski)
        return [(ts, a, self.parca) for ts, a in iz.gecmis]


class KameraTakip:
    """Bir telefonun (dip cizgi kamerasi) adaylarindan top secimi.

    kare_ekle(t, adaylar, no) ile kareler verilir, isle() ile islenir.
    secilen(t0, t1): N x 6 dizisi (t, u, v, r, kare_no, parca). Ayni parcadaki
    noktalar kesintisiz tek bir izdir (sekme dahil); parca degisirse takipci
    baska bir nesneye gecmistir, temas hesabi parcalari karistirmaz.
    """

    def __init__(self, model, cizgi_y, ic_yon, ayar=None):
        ayar = ayar or {}
        self.model = model
        self.kapi = BoyutKapisi(model, bolge_kutusu(cizgi_y, ic_yon),
                                float(ayar.get("boyut_toleransi", 1.8)))
        self.takipci = TopTakipci2B(ayar, olcek=model.boyut[0] / 1280.0)
        self.bekleyen = []
        self.secim = {}                 # t -> (u, v, r, no, parca)
        self.son_secim = None           # ekranda gostermek icin (t, u, v, r)

    def kare_ekle(self, t, adaylar, no=0):
        a = np.asarray(adaylar, dtype=np.float64).reshape(-1, 4)
        self.bekleyen.append((float(t), a, int(no)))

    def _adaylar(self, t, a, no):
        if len(a) == 0:
            return []
        ok, _ = self.kapi.uygun(a)
        return [{"X": a[k, :2].copy(), "r": float(a[k, 2]), "puan": float(a[k, 3]), "t": t, "no": no}
                for k in np.nonzero(ok)[0]]

    def isle(self):
        islenen = 0
        self.bekleyen.sort(key=lambda x: x[0])
        while self.bekleyen:
            t, a, no = self.bekleyen.pop(0)
            eklenen, geri = self.takipci.adim(t, self._adaylar(t, a, no))
            for ts, h in geri:
                if ts in self.secim and self.secim[ts][:2] == tuple(h["X"]):
                    del self.secim[ts]
            for ts, h, parca in eklenen:
                self.secim[ts] = (float(h["X"][0]), float(h["X"][1]), h["r"], h["no"], parca)
                self.son_secim = (ts, float(h["X"][0]), float(h["X"][1]), h["r"])
            islenen += 1
        if len(self.secim) > 900:
            for tt in sorted(self.secim)[:300]:
                del self.secim[tt]
        return islenen

    def secilen(self, t0=-1e18, t1=1e18):
        d = [(tt, *v) for tt, v in self.secim.items() if t0 <= tt <= t1]
        d.sort()
        return np.array(d, dtype=np.float64).reshape(-1, 6)
