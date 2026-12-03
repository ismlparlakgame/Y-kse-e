"""Goruntude topu bulma.

Hareket eden ve yuvarlak olan nesneler aranir. Istenirse renk filtresi de
uygulanir (voleybol topu sari-mavi). Bir onceki konuma yakin olan aday tercih
edilir.
"""
import math

import cv2
import numpy as np


class TopTespit:
    def __init__(self, ayar=None):
        ayar = ayar or {}
        self.olcek = float(ayar.get("islem_olcegi", 0.5))          # hiz icin kucultme
        self.min_r = float(ayar.get("min_yaricap_px", 4))          # tam boyut pikselde
        self.max_r = float(ayar.get("max_yaricap_px", 60))
        self.min_yuvarlaklik = float(ayar.get("min_yuvarlaklik", 0.55))
        self.renk = ayar.get("renk_filtresi")                       # [[h,s,v],[h,s,v]] listesi
        self.maske_yolu = ayar.get("maske")                         # yok sayilacak bolgeler
        self.bg = cv2.createBackgroundSubtractorMOG2(
            history=int(ayar.get("arka_plan_gecmisi", 200)),
            varThreshold=float(ayar.get("hareket_esigi", 25)), detectShadows=False)
        self.son = None
        self.son_t = None
        self._cekirdek = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        self._maske = None

    def _renk_maskesi(self, hsv):
        m = None
        for alt, ust in self.renk:
            k = cv2.inRange(hsv, np.array(alt, np.uint8), np.array(ust, np.uint8))
            m = k if m is None else cv2.bitwise_or(m, k)
        return cv2.dilate(m, self._cekirdek, iterations=2)

    def isle(self, kare, t=None):
        """Donus: (u, v, r) tam boyut piksel cinsinden veya None."""
        s = self.olcek
        kucuk = cv2.resize(kare, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s != 1 else kare
        bulanik = cv2.GaussianBlur(kucuk, (3, 3), 0)
        m = self.bg.apply(bulanik)
        if self.renk:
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
        en_iyi, en_iyi_skor = None, -1e9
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
            u, v = x / s, y / s
            skor = yuvarlaklik * 2
            if self.son is not None:
                d = math.hypot(u - self.son[0], v - self.son[1])
                skor -= d / 200.0
            if skor > en_iyi_skor:
                en_iyi, en_iyi_skor = (u, v, R), skor
        if en_iyi is not None:
            self.son, self.son_t = en_iyi, t
        elif self.son_t is not None and t is not None and t - self.son_t > 0.3:
            self.son = None
        return en_iyi
