"""Topun iki kamerada ve zamanda tutarli olarak takibi.

Her karede her kamera birkac aday verir (top, kafa, el, ayakkabi...).

1. Geometri: A kamerasinin adaylari, B kamerasinin ayni ana tasinmis
   adaylariyla eslestirilir. Iki kameranin isinlari kesismiyorsa (yeniden
   projeksiyon hatasi buyuk), 3B nokta mantiksizsa (yerin altinda, sahadan
   cok uzak) veya goruntudeki boyutu 21 cm'lik bir topa uymuyorsa (el kucuk,
   govde buyuk) eslesme atilir. Kalanlar "3B aday"dir.
2. Zaman: 3B adaylar, yercekimi + hava direnci + yerden sekme iceren bir
   Kalman suzgeciyle takip edilir. Top izi, tahmin edilen konuma en yakin
   adayi alir; top birkac kare gorunmese de (oyuncu arkasinda) iz devam eder.
3. Yeni iz: Henuz top izi yoksa her aday icin deneme izi acilir. Birkac
   kare tutarli ve topa yakisir hizda giden deneme izi top kabul edilir; o
   ana kadarki noktalari da geriye donuk olarak eklenir. Top bir oyuncuya
   carpip yon degistirirse yakinda baslayan yeni iz hemen devralir.

Sonuc: her iki kamera icin "top bu aday" secimleri. 3B yol ve temas noktasi
bu secimlerden eskisi gibi (ucgenleme.py, yorunge.py) hesaplanir.
"""
import math

import cv2
import numpy as np

from .saha import TOP_YARICAP

G = 9.81
HAVA = 0.036          # 1/m, hava direnci (voleybol topu)
SEKME_KATSAYISI = 0.65


class _Iz:
    """Tek bir nesnenin 3B Kalman izi: durum [x, y, z, vx, vy, vz]."""

    def __init__(self, t, aday, s_olcum, ivme_gurultu):
        self.x = np.r_[aday["X"], 0.0, 0.0, 0.0]
        self.P = np.diag([s_olcum ** 2] * 3 + [8.0 ** 2] * 3)
        self.t = t
        self.dogum = t
        self.son = t
        self.ilk_X = aday["X"].copy()
        self.isabet = 1
        self.puan_toplam = aday["puan"]
        self.gecmis = [(t, aday)]
        self.q = ivme_gurultu ** 2
        self.nis = []            # tahmine uyum (Mahalanobis^2), son kareler

    @property
    def hiz(self):
        return float(np.linalg.norm(self.x[3:]))

    @property
    def ort_puan(self):
        return self.puan_toplam / self.isabet

    def ilerlet(self, t):
        dt_top = t - self.t
        if dt_top <= 0:
            return
        n = max(1, int(math.ceil(dt_top / 0.034)))
        dt = dt_top / n
        F = np.eye(6)
        F[:3, 3:] = np.eye(3) * dt
        q = self.q
        Q = np.zeros((6, 6))
        Q[:3, :3] = np.eye(3) * q * dt ** 4 / 4
        Q[:3, 3:] = Q[3:, :3] = np.eye(3) * q * dt ** 3 / 2
        Q[3:, 3:] = np.eye(3) * q * dt ** 2
        for _ in range(n):
            p, v = self.x[:3], self.x[3:]
            a = np.array([0.0, 0.0, -G]) - HAVA * np.linalg.norm(v) * v
            p = p + v * dt + 0.5 * a * dt * dt
            v = v + a * dt
            self.P = F @ self.P @ F.T + Q
            if p[2] < TOP_YARICAP and v[2] < 0:       # yerden sekme
                p[2] = TOP_YARICAP + (TOP_YARICAP - p[2]) * SEKME_KATSAYISI
                v = np.array([v[0] * 0.8, v[1] * 0.8, -v[2] * SEKME_KATSAYISI])
                self.P[3:, 3:] += np.diag([1.0, 1.0, 2.0]) ** 2
            self.x = np.r_[p, v]
        self.t = t

    def mesafe(self, X, R):
        """(Mahalanobis^2, metre) mesafesi."""
        y = X - self.x[:3]
        S = self.P[:3, :3] + R
        return float(y @ np.linalg.solve(S, y)), float(np.linalg.norm(y))

    @property
    def uyum(self):
        """Hareketin yercekimli top modeline uyumu: 1 iyi, 0 kotu."""
        if len(self.nis) < 2:
            return 0.5
        return math.exp(-max(0.0, self.ort_nis - 1.0) / 3.0)

    @property
    def ort_nis(self):
        return float(np.mean(self.nis[-8:])) if self.nis else 0.0

    @property
    def top_benzerligi(self):
        """Ne kadar top gibi: puan x hiz x modele uyum."""
        return self.ort_puan * min(1.0, self.hiz / 8.0) * self.uyum

    def guncelle(self, t, aday, R):
        S = self.P[:3, :3] + R
        if self.isabet >= 2:
            y = aday["X"] - self.x[:3]
            self.nis.append(float(y @ np.linalg.solve(S, y)))
            if len(self.nis) > 20:
                del self.nis[:10]
        K = self.P[:, :3] @ np.linalg.inv(S)
        self.x = self.x + K @ (aday["X"] - self.x[:3])
        self.P = self.P - K @ self.P[:3, :]          # (I - K H) P, H = [I 0]
        self.son = t
        self.isabet += 1
        self.puan_toplam += aday["puan"]
        self.gecmis.append((t, aday))
        if len(self.gecmis) > 90:
            del self.gecmis[:30]


class TopTakipci:
    """3B adaylardan tek bir top izi secer (bkz. dosya basi)."""

    def __init__(self, ayar=None):
        ayar = ayar or {}
        self.kayip_s = float(ayar.get("kayip_tolerans_s", 0.4))
        self.en_az_hiz = float(ayar.get("en_az_hiz_mps", 4.0))
        self.onay_isabet = int(ayar.get("onay_kare_sayisi", 5))
        self.en_az_puan = float(ayar.get("en_az_puan", 0.4))
        self.en_fazla_nis = float(ayar.get("en_fazla_model_hatasi", 3.0))
        self.ivme_gurultu = float(ayar.get("ivme_gurultusu", 6.0))
        self.en_fazla_deneme = 20
        self.top = None
        self.denemeler = []
        self.s_olcum = 0.06

    def olcum_gurultusu(self, s):
        self.s_olcum = s

    @staticmethod
    def _bos(a, kullanilan):
        """Bu 3B aday, baska bir nesneye verilmis bir 2B adayi kullanmiyor mu?
        (A'daki bir nesne ile B'deki baska bir nesnenin 'hayalet' eslesmesini onler.)"""
        return not (a.get("kimlik", set()) & kullanilan)

    def _sec(self, iz, adaylar, kullanilan, R):
        en_iyi, en_iyi_m = None, 1e9
        for j, a in enumerate(adaylar):
            if not self._bos(a, kullanilan):
                continue
            d2, d = iz.mesafe(a["X"], R)
            if d > 1.5 or (d2 > 16 and d > 0.25):
                continue
            maliyet = d2 - 2.0 * math.log(max(a["puan"], 1e-3))
            if maliyet < en_iyi_m:
                en_iyi, en_iyi_m = j, maliyet
        return en_iyi

    def _top_olabilir(self, iz, t, isabet=None, hiz=None):
        """Top izi olmaya aday mi: yeterince kare, hizli, puani iyi, hareketi
        yercekimli top modeline uyuyor."""
        return (iz.isabet >= (isabet or self.onay_isabet) and t - iz.son < 0.07 and
                iz.hiz >= (hiz or self.en_az_hiz) and iz.ort_puan >= self.en_az_puan and
                iz.ort_nis <= self.en_fazla_nis)

    def adim(self, t, adaylar):
        """Bir kare. Donus: (eklenen, geri_alinan). eklenen: top olarak secilen
        (t, aday) listesi (geriye donuk eklenenler dahil). geri_alinan: yanlis
        nesne oldugu anlasilan eski top izinin noktalari."""
        R = np.eye(3) * self.s_olcum ** 2
        cikti, geri = [], []
        for iz in ([self.top] if self.top else []) + self.denemeler:
            iz.ilerlet(t)
        kullanilan = set()          # nesnelere verilmis 2B adaylar
        if self.top is not None:
            j = self._sec(self.top, adaylar, kullanilan, R)
            if j is not None:
                self.top.guncelle(t, adaylar[j], R)
                kullanilan |= adaylar[j].get("kimlik", set())
                cikti.append((t, adaylar[j]))
        for iz in sorted(self.denemeler, key=lambda i: -i.isabet):
            j = self._sec(iz, adaylar, kullanilan, R)
            if j is not None:
                iz.guncelle(t, adaylar[j], R)
                kullanilan |= adaylar[j].get("kimlik", set())
        # Kimseye ait olmayan adaylar icin yeni deneme izi
        izler = ([self.top] if self.top else []) + self.denemeler
        for j, a in enumerate(adaylar):
            if not self._bos(a, kullanilan) or a["puan"] < 0.2:
                continue
            if any(np.linalg.norm(a["X"] - i.x[:3]) < 0.3 for i in izler):
                continue
            yeni = _Iz(t, a, self.s_olcum, self.ivme_gurultu)
            self.denemeler.append(yeni)
            izler.append(yeni)
            kullanilan |= a.get("kimlik", set())
        self.denemeler = [i for i in self.denemeler if t - i.son <= 0.25]
        if len(self.denemeler) > self.en_fazla_deneme:
            # Yeni dogan izleri koru, eskilerden en az top gibi olanlari at
            self.denemeler.sort(key=lambda i: (t - i.dogum > 0.15, -i.top_benzerligi))
            self.denemeler = self.denemeler[:self.en_fazla_deneme]

        if self.top is not None:
            kayip = t - self.top.son
            if kayip > self.kayip_s:
                self.top = None
            elif kayip > 0.06:
                # Top bir yere carpip yon degistirmis olabilir: son goruldugu
                # yerin yakininda yeni baslamis hizli bir iz varsa o devralir.
                for iz in self.denemeler:
                    if (self._top_olabilir(iz, t, isabet=3, hiz=0.6 * self.en_az_hiz) and
                            iz.dogum - self.top.son < 0.2 and
                            np.linalg.norm(iz.ilk_X - self.top.gecmis[-1][1]["X"]) < 1.2):
                        cikti += self._devral(iz)
                        break
            elif self.top.hiz < 1.0 and t - self.top.dogum > 1.0:
                # Duran bir nesne (elde tutulan top, kafa): top izi sayma
                yavas = [a["X"] for tt, a in self.top.gecmis if t - tt < 0.5]
                if len(yavas) >= 5 and np.ptp(np.array(yavas), axis=0).max() < 0.4:
                    self.top = None
        uygun = [i for i in self.denemeler if self._top_olabilir(i, t)]
        if uygun:
            en_iyi = max(uygun, key=lambda i: i.top_benzerligi)
            if self.top is None:
                cikti += self._devral(en_iyi)
            elif en_iyi.top_benzerligi > 2.0 * self.top.top_benzerligi and \
                    en_iyi.isabet >= self.onay_isabet + 2:
                # Yanlis nesneye (kafa, el) kilitlenmisiz: daha cok top gibi olan
                # devralir, eskisinin noktalari geri alinir
                geri = list(self.top.gecmis)
                cikti += self._devral(en_iyi)
        return cikti, geri

    def _devral(self, iz):
        eski = self.top
        self.top = iz
        self.denemeler = [i for i in self.denemeler if i is not iz]
        if eski is not None and eski.isabet >= 3:
            self.denemeler.append(eski)        # belki o topti: deneme olarak kalsin
        return list(iz.gecmis)


class YariTakip:
    """Bir yari sahayi goren iki kameranin adaylarindan top secimi.

    kare_ekle(0 veya 1, t, adaylar) ile kareler verilir, isle() ile islenir.
    secilen(kamera, t0, t1) secilen top tespitlerini (t, u, v) dondurur.
    """

    def __init__(self, kamA, kamB, ayar=None, en_fazla_px=8.0, en_fazla_bosluk=0.07):
        ayar = ayar or {}
        self.kam = (kamA, kamB)
        self.takipci = TopTakipci(ayar)
        self.en_fazla_px = float(en_fazla_px)
        self.en_fazla_bosluk = en_fazla_bosluk
        self.boyut_tol = float(ayar.get("boyut_toleransi", 2.5))
        self.ofset = 0.0
        self.ofset_bulundu = False
        self.A = []          # (t, adaylar dizisi Kx4) islenmeyi bekleyen
        self.B = []          # (t, adaylar dizisi Kx4) son ~1 sn
        self.secim = ({}, {})            # kamera -> {t: (u, v, r)}
        self.son_secim = [None, None]    # ekranda gostermek icin (t, u, v, r)
        self.son_islenen = -1e18

    def ofset_ayarla(self, ofset, bulundu=True):
        self.ofset = float(ofset)
        self.ofset_bulundu = bulundu

    def kare_ekle(self, k, t, adaylar):
        a = np.asarray(adaylar, dtype=np.float64).reshape(-1, 4)
        (self.A if k == 0 else self.B).append((float(t), a))

    def _b_cevresi(self, t):
        """B kamerasinin t anini cevreleyen kare ciftleri (indeks).

        Top B'de bir karede bulunamadiysa o kare atlanip bir oncekiyle/sonrakiyle
        de denenir (eski yontemdeki gibi en fazla 0.07 sn arayla).
        Donus: (ciftler, B_henuz_gelmedi)
        """
        tb = [b[0] + self.ofset for b in self.B]
        i = int(np.searchsorted(tb, t))
        if i == 0 or i >= len(tb):
            return [], i >= len(tb)
        ciftler = []
        for i0, i1 in ((i - 1, i), (i - 2, i), (i - 1, i + 1)):
            if i0 >= 0 and i1 < len(tb) and tb[i1] - tb[i0] <= self.en_fazla_bosluk and \
                    len(self.B[i0][1]) and len(self.B[i1][1]):
                ciftler.append((i0, i1))
        return ciftler, False

    def _hipotezler(self, t, aA, i0, i1):
        """A adaylari x (B'nin iki karesinden ara degerlenmis adaylari) -> 3B adaylar."""
        kamA, kamB = self.kam
        (t0, b0), (t1, b1) = self.B[i0], self.B[i1]
        if len(aA) == 0 or len(b0) == 0 or len(b1) == 0:
            return []
        t0, t1 = t0 + self.ofset, t1 + self.ofset
        w = (t - t0) / (t1 - t0)
        # B'de ayni nesnenin iki karedeki halleri: makul hareket mesafesi icinde
        # (her adayin diger karedeki en yakini; boylece aday sayisi az kalir)
        kapi = 0.25 * kamB.boyut[0]
        d = np.linalg.norm(b0[:, None, :2] - b1[None, :, :2], axis=2)
        ciftler = {(i, int(np.argmin(d[i]))) for i in range(len(b0))} | \
                  {(int(np.argmin(d[:, j])), j) for j in range(len(b1))}
        ciftler = sorted(c for c in ciftler if d[c] < kapi)
        if not ciftler:
            return []
        j0 = np.array([c[0] for c in ciftler])
        j1 = np.array([c[1] for c in ciftler])
        bq = (1 - w) * b0[j0] + w * b1[j1]              # u, v, r, puan
        iA, iB = np.meshgrid(np.arange(len(aA)), np.arange(len(bq)), indexing="ij")
        iA, iB = iA.ravel(), iB.ravel()
        pa = kamA.bozulmayi_gider(aA[iA, :2])
        pb = kamB.bozulmayi_gider(bq[iB, :2])
        Xh = cv2.triangulatePoints(kamA.P, kamB.P, pa.T, pb.T)
        X = (Xh[:3] / Xh[3]).T

        def proj(kam, X, uv):
            Xc = X @ kam.R.T + kam.tvec.ravel()
            x = np.hstack([X, np.ones((len(X), 1))]) @ kam.P.T
            return np.linalg.norm(x[:, :2] / x[:, 2:3] - uv, axis=1), Xc[:, 2]

        hA, zA = proj(kamA, X, pa)
        hB, zB = proj(kamB, X, pb)
        hata = np.maximum(hA, hB)
        sinir = self.en_fazla_px if self.ofset_bulundu else max(4 * self.en_fazla_px, 30.0)
        iyi = (hata < sinir) & (zA > 0.5) & (zB > 0.5) & \
              (X[:, 2] > -0.3) & (X[:, 2] < 8) & (X[:, 0] > -8) & (X[:, 0] < 17) & \
              (X[:, 1] > -8) & (X[:, 1] < 26)
        sonuc = []
        for k in np.nonzero(iyi)[0]:
            # Boyut uyumu: goruntudeki yaricap, o uzakliktaki 21 cm'lik topunkiyle
            rA_b = kamA.K[0, 0] * TOP_YARICAP / zA[k]
            rB_b = kamB.K[0, 0] * TOP_YARICAP / zB[k]
            oranA = aA[iA[k], 2] / rA_b
            oranB = bq[iB[k], 2] / rB_b
            if not (1 / self.boyut_tol < oranA < self.boyut_tol and
                    1 / self.boyut_tol < oranB < self.boyut_tol):
                continue
            boyut = math.exp(-(math.log(oranA) ** 2 + math.log(oranB) ** 2) / (2 * 0.45 ** 2))
            puan = 0.5 * (aA[iA[k], 3] + bq[iB[k], 3]) * boyut * (1 - 0.5 * hata[k] / sinir)
            b = iB[k]
            sonuc.append({"X": X[k], "puan": puan, "hata": float(hata[k]),
                          "kimlik": {("A", int(iA[k])), ("B", self.B[i0][0], int(j0[b])),
                                     ("B", self.B[i1][0], int(j1[b]))},
                          "A": (t, *aA[iA[k], :3]),
                          "B": ((self.B[i0][0], *b0[j0[b], :3]), (self.B[i1][0], *b1[j1[b], :3]))})
        return sonuc

    @staticmethod
    def _tekillestir(hip, en_fazla=24):
        """Ayni nesneden cikan cok yakin 3B adaylardan en iyisini birakir."""
        hip.sort(key=lambda h: -h["puan"])
        secilen = []
        for h in hip:
            if all(np.linalg.norm(h["X"] - s["X"]) > 0.15 for s in secilen):
                secilen.append(h)
        return secilen[:en_fazla]

    def isle(self, simdi=float("inf")):
        """Islenebilecek A karelerini isler (B kamerasi o ani gecmis olmali)."""
        islenen = 0
        while self.A:
            t, aA = self.A[0]
            ciftler, b_bekle = self._b_cevresi(t)
            if b_bekle and simdi - t < 0.5:
                break           # B kamerasinin bu ani gecen karesi henuz gelmedi
            self.A.pop(0)
            if t <= self.son_islenen:
                continue
            self.son_islenen = t
            hip = []
            for i0, i1 in ciftler:
                hip += self._hipotezler(t, aA, i0, i1)
            hip = self._tekillestir(hip)
            self.takipci.olcum_gurultusu(0.06 if self.ofset_bulundu else 0.2)
            eklenen, geri = self.takipci.adim(t, hip)
            for ts, h in geri:
                if self.secim[0].get(h["A"][0]) == h["A"][1:]:
                    del self.secim[0][h["A"][0]]
                for b in h["B"]:
                    if self.secim[1].get(b[0]) == b[1:]:
                        del self.secim[1][b[0]]
            for ts, h in eklenen:
                self.secim[0][h["A"][0]] = h["A"][1:]
                for b in h["B"]:
                    self.secim[1][b[0]] = b[1:]
                self.son_secim = [h["A"], h["B"][1]]
            islenen += 1
        # Eski verileri at
        if self.B:
            sinir_t = self.B[-1][0] - 1.5
            while len(self.B) > 2 and self.B[1][0] < sinir_t and \
                    (not self.A or self.B[1][0] + self.ofset < self.A[0][0] - 0.2):
                self.B.pop(0)
        for k in (0, 1):
            if len(self.secim[k]) > 600:
                for tt in sorted(self.secim[k])[:200]:
                    del self.secim[k][tt]
        return islenen

    def secilen(self, k, t0=-1e18, t1=1e18):
        """Kamera k icin secilen top tespitleri: N x 4 dizisi (t, u, v, r)."""
        d = [(tt, *v) for tt, v in self.secim[k].items() if t0 <= tt <= t1]
        d.sort()
        return np.array(d, dtype=np.float64).reshape(-1, 4)
