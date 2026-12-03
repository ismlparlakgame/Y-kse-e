"""Goruntude top adaylarini bulma.

Hareket eden ve yuvarlak olan nesneler aranir. Her karede tek bir "en iyi"
nesne degil, birkac ADAY dondurulur (top, kafa, el, ayakkabi olabilir).
Hangisinin top oldugu iki kameranin uyumuna ve topun hareketine bakilarak
sonra secilir (hakem/takip.py).

Her adayin bir puani vardir (0..1): yuvarlaklik ve (istenirse) renk.
Renk istege baglidir:
  "renk_filtresi": null        -> renge bakilmaz
  "renk_filtresi": "voleybol"  -> sari-mavi voleybol topu (Mikasa V200W gibi)
  "renk_filtresi": [[[h,s,v],[h,s,v]], ...]  -> elle HSV araliklari
  "renk_kullanimi": "puan"     -> renk sadece puani artirir (varsayilan)
  "renk_kullanimi": "zorunlu"  -> sadece bu renkteki pikseller aranir
"""
import math

import cv2
import numpy as np

# OpenCV HSV: H 0..180, S ve V 0..255
RENK_HAZIR = {
    "voleybol": [[[18, 90, 90], [38, 255, 255]],     # sari
                 [[95, 80, 40], [130, 255, 255]]],   # mavi
    "sari_mavi": [[[18, 90, 90], [38, 255, 255]],
                  [[95, 80, 40], [130, 255, 255]]],
}


class TopTespit:
    def __init__(self, ayar=None):
        ayar = ayar or {}
        self.olcek = float(ayar.get("islem_olcegi", 0.5))          # hiz icin kucultme
        self.min_r = float(ayar.get("min_yaricap_px", 4))          # tam boyut pikselde
        self.max_r = float(ayar.get("max_yaricap_px", 60))
        self.min_yuvarlaklik = float(ayar.get("min_yuvarlaklik", 0.55))
        self.aday_sayisi = int(ayar.get("aday_sayisi", 8))          # karede en fazla aday
        renk = ayar.get("renk_filtresi")
        if isinstance(renk, str):
            renk = RENK_HAZIR.get(renk.lower())
        self.renk = renk                                            # [[h,s,v],[h,s,v]] listesi
        self.renk_zorunlu = str(ayar.get("renk_kullanimi", "puan")).lower() == "zorunlu"
        self.maske_yolu = ayar.get("maske")                         # yok sayilacak bolgeler
        self.bg = cv2.createBackgroundSubtractorMOG2(
            history=int(ayar.get("arka_plan_gecmisi", 200)),
            varThreshold=float(ayar.get("hareket_esigi", 25)), detectShadows=False)
        self._cekirdek = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        self._maske = None

    def _renk_maskesi(self, hsv, genislet=True):
        m = None
        for alt, ust in self.renk:
            k = cv2.inRange(hsv, np.array(alt, np.uint8), np.array(ust, np.uint8))
            m = k if m is None else cv2.bitwise_or(m, k)
        return cv2.dilate(m, self._cekirdek, iterations=2) if genislet else m

    def _renk_orani(self, kucuk, kontur, x, y, w, h):
        """Kontur icindeki piksellerin ne kadari top renginde (0..1)."""
        parca = kucuk[y:y + h, x:x + w]
        if parca.size == 0:
            return 0.0
        renkli = self._renk_maskesi(cv2.cvtColor(parca, cv2.COLOR_BGR2HSV), genislet=False)
        ic = np.zeros((h, w), np.uint8)
        cv2.drawContours(ic, [kontur - np.array([x, y], np.int32)], -1, 255, -1)
        n = cv2.countNonZero(ic)
        return cv2.countNonZero(cv2.bitwise_and(renkli, ic)) / n if n else 0.0

    def isle(self, kare, t=None):
        """Donus: adaylar listesi [(u, v, r, puan), ...] (tam boyut piksel),
        puana gore buyukten kucuge. Aday yoksa bos liste."""
        s = self.olcek
        kucuk = cv2.resize(kare, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s != 1 else kare
        bulanik = cv2.GaussianBlur(kucuk, (3, 3), 0)
        m = self.bg.apply(bulanik)
        if self.renk and self.renk_zorunlu:
            m = cv2.bitwise_and(m, self._renk_maskesi(cv2.cvtColor(bulanik, cv2.COLOR_BGR2HSV)))
        if self.maske_yolu:
            if self._maske is None or self._maske.shape[:2] != m.shape[:2]:
                mk = cv2.imread(self.maske_yolu, cv2.IMREAD_GRAYSCALE)
                self._maske = None if mk is None else cv2.resize(mk, (m.shape[1], m.shape[0]))
            if self._maske is not None:
                m = cv2.bitwise_and(m, self._maske)
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, self._cekirdek)
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, self._cekirdek, iterations=2)

        konturlar, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        adaylar = []
        for c in konturlar:
            alan = cv2.contourArea(c)
            if alan < 3:
                continue
            (x, y), r = cv2.minEnclosingCircle(c)
            R = r / s
            if not (self.min_r <= R <= self.max_r):
                continue
            yuvarlaklik = alan / (math.pi * r * r + 1e-6)
            if yuvarlaklik < self.min_yuvarlaklik:
                continue
            M = cv2.moments(c)
            if M["m00"] > 0:      # alt-piksel merkez
                x, y = M["m10"] / M["m00"], M["m01"] / M["m00"]
            yuv = min(1.0, (yuvarlaklik - self.min_yuvarlaklik) / max(1e-6, 1 - self.min_yuvarlaklik))
            puan = 0.5 + 0.5 * yuv
            if self.renk and not self.renk_zorunlu:
                puan = 0.5 * puan + 0.5 * self._renk_orani(kucuk, c, *cv2.boundingRect(c))
            adaylar.append((x / s, y / s, R, puan))
        adaylar.sort(key=lambda a: -a[3])
        return adaylar[:self.aday_sayisi]
