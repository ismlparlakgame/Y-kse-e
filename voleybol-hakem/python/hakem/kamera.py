"""Kameradan (veya video dosyasindan) zaman damgali kare okuma.

Kamera kopar veya donarsa (kablo cikti, USB sorunu, surucu takildi) program
durmaz: bekci, kameradan bir sureligine kare gelmedigini fark eder, uyari
yazar ve kamerayi belirli araliklarla yeniden acmaya calisir. Diger kameralar
calismaya devam eder.

Telefon (DroidCam) goruntusu Wi-Fi / USB uzerinden gelir: karenin bilgisayara
varis ani, cekildigi andan 5-20 ms (bazen 100 ms) oynar. Telefon ise kareleri
sabit aralikla ceker. ZamanDuzenleyici varis anlarini duzenli bir zaman
izgarasina (t = a + k*T) oturtur, kayip kareleri bosluk olarak bulur ve
hesaplarda bu duzenlenmis zamanlar kullanilir.

Ag aksadiginda DroidCam sanal kamerasi ayni kareyi tekrar verebilir: birebir
ayni kareler atlanir.
"""
import collections
import logging
import os
import platform
import threading
import time

import cv2
import numpy as np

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


DONDURME = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}


def dosya_mi(kaynak):
    return not (isinstance(kaynak, int) or str(kaynak).isdigit() or adres_mi(kaynak))


# ---------------------------------------------------------------------------
# Zaman damgasi duzenleme
# ---------------------------------------------------------------------------

def _saglam_dogru(k, a, T_varsayilan):
    """a ~ c + T*k; buyuk artiklar (gecikme sivrilmesi) atilarak. Donus (c, T, mad).
    c, artiklarin ortancasina gore ayarlanir."""
    sec = np.ones(len(a), bool)
    c, T, mad = float(a[0] - T_varsayilan * k[0]), T_varsayilan, 0.0
    for _ in range(3):
        if sec.sum() < 3 or np.ptp(k[sec]) == 0:
            break
        A = np.column_stack([np.ones(sec.sum()), k[sec]])
        c, T = np.linalg.lstsq(A, a[sec], rcond=None)[0]
        art = a - (c + T * k)
        med = float(np.median(art[sec]))
        mad = float(np.median(np.abs(art[sec] - med))) * 1.4826
        c += med
        sec = np.abs(art - med) <= max(3.0 * mad, 0.002)
    return float(c), float(T), mad


def zamanlari_duzenle(varis, T0, pencere=30):
    """Varis anlarini duzenli izgaraya oturtur.

    varis: sirali varis anlari (sn). T0: beklenen kare araligi (1/fps).
    Donus: (duzenli_zamanlar, T, k (izgara indisleri), sapma_mad (sn), duzenli_mi)
    Izgara yeri belirsiz kalan kareler icin zaman NaN'dir.

    Yontem: kareler sirayla, son `pencere` karenin saglam dogrusundan
    (varis ~ c + T*k) tahmin edilen en yakin izgara yerine (k) atanir. k bir
    adimdan fazla artarsa arada kare kaybolmustur. Gecikme sivrilmesi (ag
    takilmasi) bir kareyi sadece geciktirir: sonraki kare zamaninda gelirse
    geciken kareye, sonrakinin hemen onundeki izgara yeri verilir. Sonunda
    tum kareler icin tek bir saglam dogru oturtulur: t_i = c + T*k_i.
    """
    a = np.asarray(varis, dtype=np.float64)
    n = len(a)
    if n < 8:
        return a.copy(), T0, np.arange(n), 0.0, False
    fark = np.diff(a)
    uygun = fark[(fark > 0.5 * T0) & (fark < 1.5 * T0)]
    T = float(np.median(uygun)) if len(uygun) >= 5 else T0
    T_med = T
    # Baslangic: ilk kareler arasinda kayip yok sayilir, ortanca ile hizalanir
    m = min(n, 10)
    k = np.zeros(n, dtype=np.int64)
    c = float(np.median(a[:m] - T * np.arange(m)))
    k[:m] = np.round((a[:m] - c) / T).astype(np.int64)
    for i in range(m, n):
        j0 = max(0, i - pencere)
        c, T_y, _ = _saglam_dogru(k[j0:i], a[j0:i], T)
        if abs(T_y / T_med - 1) < 0.03:
            T = T_y
        k[i] = int(round((a[i] - c) / T))
    for i in range(n - 2, -1, -1):       # geciken kare sonrakinin yerini alamaz
        if k[i] >= k[i + 1]:
            k[i] = k[i + 1] - 1
    for i in range(1, n):                # sira bozulduysa ileri dogru duzelt
        if k[i] <= k[i - 1]:
            k[i] = k[i - 1] + 1
    c, T_y, mad = _saglam_dogru(k, a, T)
    if abs(T_y / T_med - 1) < 0.03:
        T = T_y
    t = c + T * k
    # Cok geciken ve yaninda kayip kare olan karenin izgara yeri belirsizdir
    # (gecikti mi, yoksa kaybolan karenin yerinde mi?): NaN ile isaretlenir,
    # hesaplarda kullanilmaz.
    gec = (a - t) > max(5 * mad, 0.025)
    adim = np.diff(k) > 1                 # adim[i]: i ile i+1 arasinda kayip kare
    i = 0
    while i < n:
        if not gec[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and gec[j + 1]:
            j += 1
        # geciken kare grubu [i, j]: once veya sonra bosluk varsa yerleri belirsiz
        if (i > 0 and adim[i - 1]) or (j < n - 1 and adim[j]) or adim[i:j].any():
            t[i:j + 1] = np.nan
        i = j + 1
    return t, T, k, mad, bool(mad < 0.25 * T)


class ZamanDuzenleyici:
    """Bir kameranin varis anlarini tutar, istendiginde duzenlenmis zaman verir.

    Hesap son `pencere_sn` saniyelik kareler uzerinden yapilir ve en fazla
    `yenileme_sn`'de bir tekrarlanir. Kare akisi duzensizse (isik azken telefon
    fps'i dusurur) ham zamanlar kullanilir ve bir kez uyari yazilir.
    """

    def __init__(self, fps=30.0, pencere_sn=6.0, yenileme_sn=0.2, acik=True, ad=""):
        self.T0 = 1.0 / float(fps or 30.0)
        self.kayit = collections.deque(maxlen=int(pencere_sn / self.T0 * 1.5) + 10)
        self.acik = acik
        self.ad = ad
        self.yenileme = yenileme_sn
        self._kilit = threading.Lock()
        self._harita = {}
        self._son_hesap = -1e18
        self.T = self.T0
        self.sapma_ms = 0.0
        self.duzenli = True
        self.kayip_kare = 0
        self._uyarildi = False

    def fps_ayarla(self, fps):
        if fps and 1 < fps < 500:
            self.T0 = 1.0 / fps

    def ekle(self, no, varis):
        with self._kilit:
            self.kayit.append((int(no), float(varis)))

    def _hesapla(self):
        kayit = list(self.kayit)
        if len(kayit) < 8:
            self._harita = {no: t for no, t in kayit}
            return
        nolar = np.array([k[0] for k in kayit])
        varis = np.array([k[1] for k in kayit])
        t, T, k, mad, duzenli = zamanlari_duzenle(varis, self.T0)
        self.T, self.sapma_ms, self.duzenli = T, mad * 1000, duzenli
        self.kayip_kare = int(k[-1] - k[0] + 1 - len(k))
        if not duzenli:
            if not self._uyarildi:
                log.warning(f"UYARI: {self.ad}: kare araligi duzensiz (sapma {mad*1000:.0f} ms). "
                            f"Isik az olabilir (telefon fps dusurur). Ham zamanlar kullaniliyor.")
                self._uyarildi = True
            t = varis
        self._harita = dict(zip(nolar.tolist(), t.tolist()))

    def zamanlar(self, nolar, varislar):
        """Kare numaralari icin duzenlenmis zamanlar (bulunamayan: ham varis)."""
        if not self.acik:
            return np.asarray(varislar, dtype=np.float64)
        with self._kilit:
            simdi = time.time()
            if simdi - self._son_hesap > self.yenileme:
                self._hesapla()
                self._son_hesap = simdi
            h = self._harita
        return np.array([h.get(int(n), float(v)) for n, v in zip(nolar, varislar)], dtype=np.float64)

    def durum_yazisi(self):
        return (f"kare araligi {self.T*1000:.2f} ms, varis oynamasi {self.sapma_ms:.1f} ms, "
                f"kayip kare {self.kayip_kare}")


class Kamera:
    """Arka planda surekli kare okur. Son `tampon_sn` saniyelik kareleri tutar.

    durum: "baslatiliyor", "calisiyor", "baglanti_yok" (acilamadi / koptu),
    "dondu" (kare gelmiyor), "bitti" (video dosyasi sona erdi veya acilamadi).
    """

    def __init__(self, ad, kaynak, genislik=1280, yukseklik=720, fps=30, mjpeg=True,
                 pozlama=None, tampon_sn=1.5, zaman_ofseti_ms=0.0, baslangic=None,
                 durma_esigi_sn=1.5, yeniden_dene_sn=3.0, dondur=0, zaman_duzenle=True,
                 tekrar_kare_atla=True):
        self.ad = ad
        self.kaynak = kaynak
        self.ayar = (genislik, yukseklik, fps, mjpeg, pozlama)
        self.dosya = dosya_mi(kaynak)
        if self.dosya and not os.path.exists(str(kaynak)):
            raise FileNotFoundError(f"{ad}: video dosyasi bulunamadi: {kaynak}")
        self.fps = fps or 30
        self.boyut = (int(genislik or 1280), int(yukseklik or 720))
        self.dondur = int(dondur or 0) % 360
        if self.dondur in (90, 270):
            self.boyut = self.boyut[::-1]
        self.zaman = ZamanDuzenleyici(self.fps, acik=zaman_duzenle and not self.dosya, ad=ad)
        self.tekrar_kare_atla = tekrar_kare_atla
        self.tekrar_kare = 0              # atlanan (birebir ayni) kare sayisi
        self._onceki_ornek = None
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
            self.zaman.fps_ayarla(f)
        w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        if w > 0 and h > 0:
            self.boyut = (h, w) if self.dondur in (90, 270) else (w, h)

    def _tekrar_mi(self, kare):
        """Ag takilinca sanal kamera ayni kareyi tekrar verebilir."""
        if not self.tekrar_kare_atla or self.dosya:
            return False
        ornek = kare[::16, ::16].copy()
        ayni = self._onceki_ornek is not None and ornek.shape == self._onceki_ornek.shape and \
            np.array_equal(ornek, self._onceki_ornek)
        self._onceki_ornek = ornek
        return ayni

    def duzenli_zamanlar(self, nolar, varislar):
        """Kare numaralarina gore duzenlenmis (ag oynamasindan arindirilmis) zamanlar."""
        return self.zaman.zamanlar(nolar, varislar)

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
                if self._tekrar_mi(kare):
                    self.tekrar_kare += 1
                    self.son_kare_saati = time.time()
                    continue
                if self.dondur:
                    kare = cv2.rotate(kare, DONDURME[self.dondur])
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
                self.zaman.ekle(self.kare_no, t)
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


def tek_kare_al(kaynak, genislik=1280, yukseklik=720, fps=30, mjpeg=True, pozlama=None, bekle=1.0,
                dondur=0):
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
    d = int(dondur or 0) % 360
    return cv2.rotate(kare, DONDURME[d]) if d in DONDURME else kare
