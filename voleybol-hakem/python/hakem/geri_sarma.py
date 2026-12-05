"""Canli goruntu + 2 dakikalik geri sarma.

Her telefonun son `sure_sn` saniyesi JPEG olarak (sikistirilmis) bellekte
tutulur. Ham kare cok yer kaplar (1080p'de kare basina ~6 MB, 2 dakikada
~22 GB); JPEG ile 1080p kare ~150-300 KB'tir.

Hakem SPACE ile goruntuyu durdurur; iki kamera AYNI anda durur. Sol / sag ok
ile tam bir kare geri / ileri gidilir: ortak zaman cizgisinde, iki kameradan
hangisinin bir onceki / sonraki karesi varsa oraya gidilir ve her kamera icin
o ana en yakin kare gosterilir (iki goruntu esit kalir). Yukari / asagi ok:
1 saniye ileri / geri. L: canli goruntuye don. Duraklatilmisken de kayit ve
kararlar arka planda devam eder; en eski kareler silindikce duraklatilan an
en eski kareye kaydirilir.
"""
import bisect
import collections
import threading

import cv2
import numpy as np

# Tus kodlari (cv2.waitKeyEx). Windows ok tuslari, Linux/GTK ok tuslari, harf yedekleri.
TUS_SOL = (2424832, 65361, ord("a"), ord("A"))
TUS_SAG = (2555904, 65363, ord("d"), ord("D"))
TUS_YUKARI = (2490368, 65362, ord("w"), ord("W"))
TUS_ASAGI = (2621440, 65364, ord("s"), ord("S"))
TUS_BOSLUK = (32,)
TUS_CANLI = (ord("l"), ord("L"))
TUS_CIKIS = (ord("q"), ord("Q"), 27)

# Kare basina dizi / kayit ek yuku (bayt, yaklasik)
KAYIT_EK_YUKU = 200


class KareHalkasi:
    """Bir kameranin son `sure_sn` saniyelik JPEG kareleri (zamana gore sirali)."""

    def __init__(self, ad, sure_sn=120.0, jpeg_kalitesi=80, olcek=1.0):
        self.ad = ad
        self.sure = float(sure_sn)
        self.kalite = int(jpeg_kalitesi)
        self.olcek = float(olcek)
        self._t = collections.deque()
        self._kayit = collections.deque()       # (t, no, jpeg bayt dizisi)
        self.bayt = 0
        self.kodlama_ms = 0.0                   # son karelerin ortalama kodlama suresi
        self._kilit = threading.Lock()

    def kodla(self, kare):
        if self.olcek != 1.0:
            kare = cv2.resize(kare, None, fx=self.olcek, fy=self.olcek, interpolation=cv2.INTER_AREA)
        ok, jpg = cv2.imencode(".jpg", kare, [cv2.IMWRITE_JPEG_QUALITY, self.kalite])
        return jpg if ok else None

    def ekle(self, t, no, kare=None, jpg=None):
        """Kare (veya hazir JPEG) ekler. Zamanlar artan sirada gelmeli; sira
        disi gelen kare dogru yere yerlestirilir."""
        if jpg is None:
            import time
            bas = time.perf_counter()
            jpg = self.kodla(kare)
            self.kodlama_ms = 0.95 * self.kodlama_ms + 0.05 * (time.perf_counter() - bas) * 1000
            if jpg is None:
                return
        t = float(t)
        with self._kilit:
            if self._t and t < self._t[-1]:
                i = bisect.bisect_left(self._t, t)
                self._t.insert(i, t)
                self._kayit.insert(i, (t, no, jpg))
            else:
                self._t.append(t)
                self._kayit.append((t, no, jpg))
            self.bayt += len(jpg) + KAYIT_EK_YUKU
            sinir = self._t[-1] - self.sure
            while self._t and self._t[0] < sinir:
                self._t.popleft()
                _, _, eski = self._kayit.popleft()
                self.bayt -= len(eski) + KAYIT_EK_YUKU

    def __len__(self):
        return len(self._t)

    @property
    def ilk(self):
        return self._t[0] if self._t else None

    @property
    def son(self):
        return self._t[-1] if self._t else None

    def zamanlar(self):
        with self._kilit:
            return np.array(self._t, dtype=np.float64)

    def en_yakin(self, t, coz=True):
        """t anina en yakin kare: (t_kare, no, kare veya jpeg). Bos ise None."""
        with self._kilit:
            if not self._t:
                return None
            i = bisect.bisect_left(self._t, t)
            if i >= len(self._t) or (i > 0 and t - self._t[i - 1] <= self._t[i] - t):
                i -= 1
            tk, no, jpg = self._kayit[i]
        return tk, no, (cv2.imdecode(jpg, cv2.IMREAD_COLOR) if coz else jpg)

    def aralik(self, t0, t1):
        """[t0, t1] arasindaki kareler: [(t, no, kare)] (tekrar videosu icin)."""
        with self._kilit:
            i0 = bisect.bisect_left(self._t, t0)
            i1 = bisect.bisect_right(self._t, t1)
            secilen = [self._kayit[i] for i in range(i0, i1)]
        sonuc = []
        for t, no, jpg in secilen:
            k = cv2.imdecode(jpg, cv2.IMREAD_COLOR)
            if self.olcek != 1.0 and k is not None:
                k = cv2.resize(k, None, fx=1 / self.olcek, fy=1 / self.olcek)
            sonuc.append((t, no, k))
        return sonuc


def bellek_tahmini_mb(genislik, yukseklik, fps, sure_sn, jpeg_kalitesi=80, olcek=1.0):
    """Kabaca: 1080p kalite 80 salon goruntusu ~ 0.10-0.15 bayt/piksel."""
    piksel = genislik * yukseklik * olcek * olcek
    bpp = 0.06 + 0.0012 * jpeg_kalitesi          # 80 -> ~0.16 bayt/piksel (ust tahmin)
    return piksel * bpp * fps * sure_sn / 1e6


class GeriSarma:
    """Birden cok kameranin kare halkalari uzerinde ortak zaman cizgisi."""

    def __init__(self, halkalar):
        self.halkalar = dict(halkalar)        # ad -> KareHalkasi
        self.durakli = False
        self.t = None

    def _dolu(self):
        return [h for h in self.halkalar.values() if len(h)]

    def sinirlar(self):
        """(en eski, en yeni) ortak an: her kameranin karesi olan aralik."""
        dolu = self._dolu()
        if not dolu:
            return None
        alt = max(h.ilk for h in dolu)
        ust = min(h.son for h in dolu)
        if alt > ust:                          # bir kamera cok geride (koptu): kesisim yok
            alt = min(h.ilk for h in dolu)
            ust = max(h.son for h in dolu)
        return alt, ust

    def _sinirla(self):
        s = self.sinirlar()
        if s is None or self.t is None:
            return
        self.t = min(max(self.t, s[0]), s[1])

    def duraklat(self):
        s = self.sinirlar()
        if s is None:
            return False
        self.durakli = True
        self.t = s[1]
        return True

    def devam(self):
        self.durakli = False
        self.t = None

    def _tum_zamanlar(self):
        s = self.sinirlar()
        z = [h.zamanlar() for h in self._dolu()]
        if not z:
            return np.empty(0)
        z = np.unique(np.concatenate(z))
        return z[(z >= s[0] - 1e-9) & (z <= s[1] + 1e-9)]

    def adim(self, yon):
        """yon = -1: bir onceki kare, +1: bir sonraki kare (iki kameradan hangisi olursa)."""
        if not self.durakli:
            return
        self._sinirla()
        z = self._tum_zamanlar()
        if len(z) == 0:
            return
        if yon < 0:
            i = bisect.bisect_left(z, self.t - 1e-9) - 1
            self.t = float(z[max(i, 0)])
        else:
            i = bisect.bisect_right(z, self.t + 1e-9)
            self.t = float(z[min(i, len(z) - 1)])

    def atla(self, saniye):
        if not self.durakli:
            return
        self.t += saniye
        self._sinirla()
        z = self._tum_zamanlar()
        if len(z):
            self.t = float(z[np.argmin(np.abs(z - self.t))])

    def kareler(self, coz=True):
        """Gosterilecek an icin her kameranin en yakin karesi: ad -> (t, no, kare)."""
        if self.durakli:
            self._sinirla()
        return {ad: h.en_yakin(self.t, coz) for ad, h in self.halkalar.items()
                if len(h) and self.t is not None}

    def canliya_gore(self):
        """Duraklatilan anin en yeni kareye gore farki (sn, negatif)."""
        s = self.sinirlar()
        if s is None or self.t is None:
            return 0.0
        return self.t - max(h.son for h in self._dolu())

    def tus(self, kod):
        """Tusu isler. Donus: "cikis" veya None."""
        if kod in TUS_CIKIS:
            return "cikis"
        if kod in TUS_BOSLUK:
            if self.durakli:
                self.devam()
            else:
                self.duraklat()
        elif kod in TUS_CANLI:
            self.devam()
        elif kod in TUS_SOL:
            self.adim(-1)
        elif kod in TUS_SAG:
            self.adim(+1)
        elif kod in TUS_YUKARI:
            self.atla(+1.0)
        elif kod in TUS_ASAGI:
            self.atla(-1.0)
        return None

    @property
    def bellek_mb(self):
        return sum(h.bayt for h in self.halkalar.values()) / 1e6


def sure_yazisi(sn):
    """-37.4 -> '-00:37.4'"""
    isaret = "-" if sn < 0 else "+"
    sn = abs(sn)
    return f"{isaret}{int(sn // 60):02d}:{sn % 60:04.1f}"
