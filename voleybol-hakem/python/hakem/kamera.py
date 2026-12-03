"""Kameradan (veya video dosyasindan) zaman damgali kare okuma."""
import collections
import os
import platform
import threading
import time

import cv2


def kamera_ac(kaynak, genislik=None, yukseklik=None, fps=None, mjpeg=True, pozlama=None):
    """kaynak: kamera numarasi (0, 1, ...) veya video dosyasi yolu."""
    if isinstance(kaynak, int) or str(kaynak).isdigit():
        indeks = int(kaynak)
        if platform.system() == "Windows":
            cap = cv2.VideoCapture(indeks, cv2.CAP_DSHOW)
        else:
            cap = cv2.VideoCapture(indeks)
        if mjpeg:
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        if genislik:
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, genislik)
        if yukseklik:
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, yukseklik)
        if fps:
            cap.set(cv2.CAP_PROP_FPS, fps)
        if pozlama is not None:
            # DirectShow'da 0.25 = elle pozlama. Deger genelde -1 .. -13 arasi
            # (kucuk sayi = kisa pozlama, top daha az bulanik ama goruntu daha karanlik).
            cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 0.25)
            cap.set(cv2.CAP_PROP_EXPOSURE, float(pozlama))
        cap.set(cv2.CAP_PROP_AUTOFOCUS, 0)
        return cap, False
    if not os.path.exists(str(kaynak)):
        raise FileNotFoundError(f"Video dosyasi bulunamadi: {kaynak}")
    return cv2.VideoCapture(str(kaynak)), True


class Kamera(threading.Thread):
    """Arka planda surekli kare okur. Son `tampon_sn` saniyelik kareleri tutar."""

    def __init__(self, ad, kaynak, genislik=1280, yukseklik=720, fps=30, mjpeg=True,
                 pozlama=None, tampon_sn=6.0, zaman_ofseti_ms=0.0, baslangic=None):
        super().__init__(daemon=True)
        self.ad = ad
        self.cap, self.dosya = kamera_ac(kaynak, genislik, yukseklik, fps, mjpeg, pozlama)
        if not self.cap.isOpened():
            raise RuntimeError(f"{ad}: kamera/video acilamadi ({kaynak})")
        self.fps = self.cap.get(cv2.CAP_PROP_FPS) or fps or 30
        self.boyut = (int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
                      int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
        self.ofset = zaman_ofseti_ms / 1000.0
        self.tampon = collections.deque(maxlen=int(tampon_sn * max(self.fps, 30) * 1.5))
        self.yeni_kare = threading.Condition()
        self.calisiyor = True
        self.bitti = False
        self.olculen_fps = 0.0
        self._baslangic = baslangic or time.time()
        self.kare_no = 0

    def run(self):
        sayac, t_olcum = 0, time.time()
        while self.calisiyor:
            ok, kare = self.cap.read()
            if not ok:
                if self.dosya:
                    self.bitti = True
                    break
                time.sleep(0.01)
                continue
            if self.dosya:
                # Video dosyasinda zaman, kare numarasindan hesaplanir.
                t = self._baslangic + self.kare_no / self.fps
                bekle = t - time.time()
                if bekle > 0:
                    time.sleep(bekle)
            else:
                t = time.time()
            t += self.ofset
            self.kare_no += 1
            with self.yeni_kare:
                self.tampon.append((t, self.kare_no, kare))
                self.yeni_kare.notify_all()
            sayac += 1
            if time.time() - t_olcum >= 2.0:
                self.olculen_fps = sayac / (time.time() - t_olcum)
                sayac, t_olcum = 0, time.time()
        self.cap.release()

    def son_kare(self):
        return self.tampon[-1] if self.tampon else None

    def aralik(self, t0, t1):
        return [(t, n, k) for t, n, k in list(self.tampon) if t0 <= t <= t1]

    def durdur(self):
        self.calisiyor = False


def tek_kare_al(kaynak, genislik=1280, yukseklik=720, fps=30, mjpeg=True, pozlama=None, bekle=1.0):
    """Kalibrasyon icin tek bir kare. Kameranin isigi ayarlamasi icin biraz bekler."""
    cap, dosya = kamera_ac(kaynak, genislik, yukseklik, fps, mjpeg, pozlama)
    kare = None
    t_bitis = time.time() + (0 if dosya else bekle)
    while True:
        ok, k = cap.read()
        if ok:
            kare = k
        if dosya or time.time() >= t_bitis:
            break
    cap.release()
    if kare is None:
        raise RuntimeError(f"Kare alinamadi: {kaynak}")
    return kare
