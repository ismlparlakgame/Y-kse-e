"""Kameradan (veya video dosyasindan) zaman damgali kare okuma.

Kamera kopar veya donarsa (kablo cikti, USB sorunu, surucu takildi) program
durmaz: bekci, kameradan bir sureligine kare gelmedigini fark eder, uyari
yazar ve kamerayi belirli araliklarla yeniden acmaya calisir. Diger kameralar
calismaya devam eder.
"""
import collections
import logging
import os
import platform
import threading
import time

import cv2

log = logging.getLogger("hakem")


def adres_mi(kaynak):
    """Ag uzerinden canli goruntu (IP Webcam, DroidCam adresi, IP kamera)."""
    return str(kaynak).lower().startswith(("http://", "https://", "rtsp://"))


def kamera_ac(kaynak, genislik=None, yukseklik=None, fps=None, mjpeg=True, pozlama=None):
    """kaynak: kamera numarasi (0, 1, ...), ag adresi (http://.../video) veya
    video dosyasi yolu."""
    if adres_mi(kaynak):
        # Cozunurluk ve fps telefondaki uygulamadan ayarlanir.
        cap = cv2.VideoCapture(str(kaynak))
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        return cap, False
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


def dosya_mi(kaynak):
    return not (isinstance(kaynak, int) or str(kaynak).isdigit() or adres_mi(kaynak))


class Kamera:
    """Arka planda surekli kare okur. Son `tampon_sn` saniyelik kareleri tutar.

    durum: "baslatiliyor", "calisiyor", "baglanti_yok" (acilamadi / koptu),
    "dondu" (kare gelmiyor), "bitti" (video dosyasi sona erdi veya acilamadi).
    """

    def __init__(self, ad, kaynak, genislik=1280, yukseklik=720, fps=30, mjpeg=True,
                 pozlama=None, tampon_sn=6.0, zaman_ofseti_ms=0.0, baslangic=None,
                 durma_esigi_sn=1.5, yeniden_dene_sn=3.0):
        self.ad = ad
        self.kaynak = kaynak
        self.ayar = (genislik, yukseklik, fps, mjpeg, pozlama)
        self.dosya = dosya_mi(kaynak)
        if self.dosya and not os.path.exists(str(kaynak)):
            raise FileNotFoundError(f"{ad}: video dosyasi bulunamadi: {kaynak}")
        self.fps = fps or 30
        self.boyut = (int(genislik or 1280), int(yukseklik or 720))
        self.ofset = zaman_ofseti_ms / 1000.0
        self.tampon = collections.deque(maxlen=int(tampon_sn * max(self.fps, 30) * 1.5))
        self.yeni_kare = threading.Condition()
        self.calisiyor = True
        self.bitti = False
        self.olculen_fps = 0.0
        self._baslangic = baslangic or time.time()
        self.kare_no = 0
        self.durma_esigi = float(durma_esigi_sn)
        self.yeniden_dene = float(yeniden_dene_sn)
        self.durum = "baglanti_yok"
        self.son_kare_saati = None          # bilgisayar saati (donma tespiti icin)
        self.yeniden_baglanma = 0
        self._nesil = 0
        self._son_deneme = time.time()
        self._okuyucular = []
        self._kilit = threading.Lock()

        # Ilk acilis: gercek cozunurluk ve fps'i ogrenmek icin hemen dene.
        self._ilk_cap = None
        try:
            cap, _ = kamera_ac(kaynak, *self.ayar)
            if cap.isOpened():
                self._ilk_cap = cap
                self._ozellikleri_al(cap)
                self.durum = "baslatiliyor"
            else:
                cap.release()
        except Exception as e:                       # noqa: BLE001
            log.warning(f"UYARI: {ad} acilirken hata: {e}")
        if self._ilk_cap is None:
            if self.dosya:
                log.error(f"HATA: {ad}: video acilamadi ({kaynak}). Bu kamera kullanilmayacak.")
                self.bitti = True
                self.durum = "bitti"
            else:
                log.warning(f"UYARI: {ad} (kamera {kaynak}) acilamadi. Arka planda "
                            f"{self.yeniden_dene:.0f} sn'de bir tekrar denenecek.")

    def _ozellikleri_al(self, cap):
        f = cap.get(cv2.CAP_PROP_FPS)
        if f and 1 < f < 500:
            self.fps = f
        w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        if w > 0 and h > 0:
            self.boyut = (w, h)

    def start(self):
        if self.bitti:
            return
        self._okuyucu_baslat(self._ilk_cap)
        self._ilk_cap = None
        if not self.dosya:
            threading.Thread(target=self._bekci, name=f"{self.ad}-bekci", daemon=True).start()

    def is_alive(self):
        return any(o.is_alive() for o in self._okuyucular)

    def _okuyucu_baslat(self, cap=None):
        with self._kilit:
            self._okuyucular = [o for o in self._okuyucular if o.is_alive()]
            if len(self._okuyucular) >= 4:
                # Onceki denemeler hala takili (surucu cevap vermiyor): yenisini acma
                if cap is not None:
                    cap.release()
                return
            o = threading.Thread(target=self._okuyucu, args=(self._nesil, cap),
                                 name=f"{self.ad}-okuyucu{self._nesil}", daemon=True)
            self._okuyucular.append(o)
            o.start()

    def _okuyucu(self, nesil, cap):
        sayac, t_olcum, ardisik_hata = 0, time.time(), 0
        try:
            if cap is None:
                cap, _ = kamera_ac(self.kaynak, *self.ayar)
                if not cap.isOpened():
                    cap.release()
                    return
                self._ozellikleri_al(cap)
            while self.calisiyor and nesil == self._nesil:
                ok, kare = cap.read()
                if nesil != self._nesil:
                    break                       # bu arada yeni bir baglanti acildi
                if not ok or kare is None:
                    if self.dosya:
                        self.bitti = True
                        self.durum = "bitti"
                        log.info(f"{self.ad}: video bitti ({self.kare_no} kare).")
                        break
                    ardisik_hata += 1
                    if ardisik_hata > 100:      # ~1 sn boyunca kare yok: birak, bekci yeniden acsin
                        break
                    time.sleep(0.01)
                    continue
                ardisik_hata = 0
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
                self.son_kare_saati = time.time()
                if self.durum != "calisiyor":
                    if self.durum in ("dondu", "baglanti_yok") and self.kare_no > 1:
                        log.warning(f"{self.ad}: goruntu tekrar geliyor.")
                    self.durum = "calisiyor"
                sayac += 1
                if time.time() - t_olcum >= 2.0:
                    self.olculen_fps = sayac / (time.time() - t_olcum)
                    sayac, t_olcum = 0, time.time()
        except Exception as e:                   # noqa: BLE001
            log.exception(f"HATA: {self.ad} okunurken: {e}")
            if self.dosya:
                self.bitti = True
                self.durum = "bitti"
        finally:
            try:
                if cap is not None:
                    cap.release()
            except Exception:                    # noqa: BLE001
                pass
            with self.yeni_kare:
                self.yeni_kare.notify_all()

    def _bekci(self):
        """Canli kamerada kare gelmezse uyarir ve yeniden baglanmayi dener."""
        while self.calisiyor:
            time.sleep(0.5)
            simdi = time.time()
            son = self.son_kare_saati or self._son_deneme
            if simdi - son <= self.durma_esigi:
                continue
            if self.durum in ("calisiyor", "baslatiliyor"):
                self.durum = "dondu"
                self.olculen_fps = 0.0
                log.warning(f"UYARI: {self.ad}: {simdi - son:.1f} sn'dir goruntu gelmiyor "
                            f"(kablo / USB?). Yeniden baglanilacak.")
            if simdi - self._son_deneme >= self.yeniden_dene:
                self._son_deneme = simdi
                self._nesil += 1               # takili okuyucu varsa birakilir
                self.yeniden_baglanma += 1
                if self.yeniden_baglanma == 1 or self.yeniden_baglanma % 10 == 0:
                    log.info(f"{self.ad}: yeniden baglanma denemesi {self.yeniden_baglanma}")
                self._okuyucu_baslat(None)

    def son_kare(self):
        return self.tampon[-1] if self.tampon else None

    def aralik(self, t0, t1):
        return [(t, n, k) for t, n, k in list(self.tampon) if t0 <= t <= t1]

    def durdur(self):
        self.calisiyor = False
        self._nesil += 1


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
