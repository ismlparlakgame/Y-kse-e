"""Voleybol cizgi hakemi - ana program.

Kameralardan topu takip eder, yere temas noktasini hesaplar, IN / OUT /
KARARSIZ karari verir, sonucu Unity'ye gonderir ve tekrar videosu kaydeder.

Kullanim:
  python ana.py
  python ana.py --video kam1=kayit1.mp4 kam2=kayit2.mp4   (kamera yerine video dosyasi)

Ekrandayken: Q = cikis

Bir kamera koparsa veya donarsa program durmaz: ekranda ve konsolda uyari
cikar, kamera arka planda yeniden acilmaya calisilir, diger yari calismaya
devam eder. Olaylar kayit/hakem.log dosyasina da yazilir.
"""
import argparse
import collections
import json
import os
import threading
import time
import traceback

import cv2
import numpy as np

from hakem.cikti import RENK, UnityGonderici, tekrar_kaydet
from hakem.gunluk import ayrinti, gunluk_kur, log
from hakem.kalibrasyon import KameraModeli
from hakem.kamera import Kamera
from hakem.karar import karar_ver
from hakem.takip import YariTakip
from hakem.tespit import TopTespit
from hakem.ucgenleme import eslestir_ve_ucgenle, ofset_tahmin_et
from hakem.yorunge import temas_adaylari, temas_hesapla

DURUM_YAZISI = {
    "calisiyor": "",
    "dondu": "GORUNTU GELMIYOR - yeniden baglaniliyor",
    "baglanti_yok": "KAMERA YOK - yeniden baglaniliyor",
    "bitti": "VIDEO BITTI",
}


class HataSayaci:
    """Ayni hatanin konsolu doldurmasini onler: ilkini ve her 100'uncuyu yazar.
    Hatanin ayrintisi (traceback) sadece gunluk dosyasina yazilir."""

    def __init__(self):
        self.sayi = collections.Counter()

    def yaz(self, yer, e):
        self.sayi[yer] += 1
        n = self.sayi[yer]
        if n == 1 or n % 100 == 0:
            log.error(f"HATA ({yer}, {n}. kez): {e}  - program devam ediyor")
            ayrinti.error(traceback.format_exc())


HATALAR = HataSayaci()


class TespitIsci(threading.Thread):
    """Bir kameranin karelerinde top adaylarini arar. Hata olursa durmaz."""

    def __init__(self, kamera, tespit_ayar):
        super().__init__(daemon=True, name=f"{kamera.ad}-tespit")
        self.kamera = kamera
        self.tespit = TopTespit(tespit_ayar)
        self.kareler = collections.deque(maxlen=1000)      # (sira, t, adaylar)
        self.sira = 0
        self.son = None                                     # (t, kare, adaylar)
        self.calisiyor = True

    def run(self):
        son_no = 0
        while self.calisiyor:
            try:
                with self.kamera.yeni_kare:
                    self.kamera.yeni_kare.wait(0.5)
                yeni = [x for x in list(self.kamera.tampon) if x[1] > son_no]
                if len(yeni) > 4:            # geride kaldiysak en yenilere atla
                    yeni = yeni[-4:]
                for t, no, kare in yeni:
                    son_no = no
                    try:
                        adaylar = self.tespit.isle(kare, t)
                    except Exception as e:           # noqa: BLE001
                        HATALAR.yaz(f"{self.kamera.ad} tespit", e)
                        adaylar = []
                    self.sira += 1
                    self.kareler.append((self.sira, t, adaylar))
                    self.son = (t, kare, adaylar)
                if self.kamera.bitti and not yeni:
                    break
            except Exception as e:                   # noqa: BLE001
                HATALAR.yaz(f"{self.kamera.ad} tespit dongusu", e)
                time.sleep(0.2)

    def yeni_kareler(self, son_sira):
        return [x for x in list(self.kareler) if x[0] > son_sira]


class Yari:
    """Ayni yari sahayi goren iki kamera."""

    def __init__(self, ad, kamA, kamB, isciA, isciB, modelA, modelB, hesap_ayar, takip_ayar):
        self.ad = ad
        self.kam = (kamA, kamB)
        self.isci = (isciA, isciB)
        self.model = (modelA, modelB)
        saat = hesap_ayar.get("kamera_saat_farki", "oto")
        self.oto = saat == "oto"
        self.ofset = 0.0 if self.oto else float(saat) / 1000.0
        self.ofset_bulundu = not self.oto
        self.son_ofset_hesap = 0.0
        self.son_olay_t = 0.0
        self.max_px = float(hesap_ayar.get("en_fazla_yeniden_projeksiyon_px", 8))
        self.olcum_hatasi = float(hesap_ayar.get("olcum_hatasi_m", 0.03))
        self.saat_belirsizligi = float(hesap_ayar.get("saat_belirsizligi_ms", 1)) / 1000.0
        self.dogrulama = hesap_ayar.get("sekme_dogrulama", {})
        self.reddedilenler = []        # karar verilmeyen temaslar (oyuncu temasi vb.)
        self.takip = YariTakip(modelA, modelB, takip_ayar, en_fazla_px=self.max_px)
        self.takip.ofset_ayarla(self.ofset, self.ofset_bulundu)
        self.son_sira = [0, 0]
        self.son_durum = ""

    def durum(self):
        """Bos yazi: iki kamera da calisiyor. Degilse sorunun aciklamasi."""
        sorunlu = [k.ad for k in self.kam if k.durum in ("dondu", "baglanti_yok")]
        if not sorunlu:
            return ""
        return f"{', '.join(sorunlu)} calismiyor - bu yaride karar verilemez"

    def izi_al(self, simdi, sure=3.0):
        # Yeni karelerin adaylarini takibe ver: hangi aday top?
        for k in (0, 1):
            for sira, t, adaylar in self.isci[k].yeni_kareler(self.son_sira[k]):
                self.takip.kare_ekle(k, t, [a[:4] for a in adaylar])
                self.son_sira[k] = sira
        self.takip.isle(simdi)
        a = self.takip.secilen(0, simdi - sure, simdi)[:, :3]
        b = self.takip.secilen(1, simdi - sure - 0.2, simdi)[:, :3]
        if self.oto and simdi - self.son_ofset_hesap > 3.0 and len(a) >= 15 and len(b) >= 15:
            self.son_ofset_hesap = simdi
            o = ofset_tahmin_et(self.model[0], a, self.model[1], b)
            if o is not None:
                ilk = not self.ofset_bulundu
                self.ofset = o if ilk else 0.7 * self.ofset + 0.3 * o
                self.ofset_bulundu = True
                self.takip.ofset_ayarla(self.ofset, True)
                if ilk:
                    log.info(f"{self.ad} yarisi: kamera saat farki bulundu: {self.ofset*1000:+.0f} ms")
        t, X, h = eslestir_ve_ucgenle(self.model[0], a, self.model[1], b, self.ofset)
        if len(t) == 0:
            return t, X
        iyi = (h < self.max_px) & (X[:, 2] > -0.3) & (X[:, 2] < 12) & \
              (X[:, 0] > -8) & (X[:, 0] < 17) & (X[:, 1] > -8) & (X[:, 1] < 26)
        return t[iyi], X[iyi]

    def kontrol(self, simdi):
        t, X = self.izi_al(simdi)
        if len(t) < 5:
            return None
        for i in temas_adaylari(t, X):
            tc = t[i]
            if tc <= self.son_olay_t + 0.5:
                continue
            if i == len(t) - 1:
                if simdi - t[-1] < 0.3:      # iz gercekten bitti mi?
                    continue
            elif t[-1] - tc < 0.2 and simdi - t[-1] < 0.3:   # sekme sonrasi veri bekle
                continue
            sonuc = temas_hesapla(t, X, i, olcum_hatasi_m=self.olcum_hatasi,
                                  dogrulama=self.dogrulama,
                                  saat_belirsizligi_s=self.saat_belirsizligi)
            if sonuc is None:
                continue
            self.son_olay_t = tc
            if sonuc["tur"] in ("oyuncu", "saha_disi", "tutarsiz"):
                # Yerden sekme degil: karar verme, sadece kaydet
                self.reddedilenler.append(sonuc)
                continue
            secili = (t > sonuc["zaman"] - 1.0) & (t < sonuc["zaman"] + 0.5)
            return sonuc, t[secili], X[secili]
        return None


def _uyari_yaz(k, yazi):
    cv2.rectangle(k, (0, 140), (k.shape[1], 200), (0, 0, 160), -1)
    cv2.putText(k, yazi, (12, 180), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (255, 255, 255), 2)


def ekrani_ciz(iscilar, son_karar, yarilar):
    secimler = {}
    for y in yarilar:
        for k, kam in enumerate(y.kam):
            secimler[kam.ad] = y.takip.son_secim[k]
    parcalar = []
    for ad, isci in iscilar.items():
        kam = isci.kamera
        if isci.son is None:
            k = np.zeros((360, 640, 3), np.uint8)
        else:
            t, kare, adaylar = isci.son
            k = kare.copy()
            for a in adaylar:            # tum adaylar: ince gri
                cv2.circle(k, (int(a[0]), int(a[1])), int(max(a[2], 6)) + 3, (160, 160, 160), 1)
            s = secimler.get(ad)
            if s is not None and abs(s[0] - t) < 0.15:    # top: kalin sari
                cv2.circle(k, (int(s[1]), int(s[2])), int(max(s[3], 6)) + 4, (0, 255, 255), 2)
            k = cv2.resize(k, (640, 360))
        cv2.putText(k, f"{ad}  {kam.olculen_fps:.0f} fps", (10, 25),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        if kam.durum not in ("calisiyor", "baslatiliyor"):
            yazi = DURUM_YAZISI.get(kam.durum, kam.durum)
            if kam.durum != "bitti" and kam.yeniden_baglanma:
                yazi += f" ({kam.yeniden_baglanma})"
            _uyari_yaz(k, yazi)
        parcalar.append(k)
    while len(parcalar) % 2:
        parcalar.append(np.zeros((360, 640, 3), np.uint8))
    satirlar = [np.hstack(parcalar[i:i + 2]) for i in range(0, len(parcalar), 2)]
    ekran = np.vstack(satirlar)
    alt = np.zeros((50, ekran.shape[1], 3), np.uint8)
    parca = []
    for y in yarilar:
        d = y.durum()
        parca.append(f"{y.ad}: " + ("CALISMIYOR" if d else f"saat farki {y.ofset*1000:+.0f} ms"))
    renk = (80, 80, 255) if any(y.durum() for y in yarilar) else (200, 200, 200)
    cv2.putText(alt, "  ".join(parca), (10, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.6, renk, 1)
    if son_karar:
        k = son_karar
        yazi = f"{k['yari']}: {k['karar']}  {k['cizgiye_mesafe_cm']:+.1f} cm (+/-{k['hata_payi_cm']:.1f})"
        cv2.putText(alt, yazi, (ekran.shape[1] - 520, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.9,
                    RENK.get(k["karar"], (255, 255, 255)), 2)
    return np.vstack([ekran, alt])


def tekrar_isi(olay, yari, ayar_tekrar, olay_no):
    """Temastan sonra biraz bekleyip iki kameranin tekrar videosunu kaydeder."""
    try:
        tc = olay["_tc"]
        bekle = tc + ayar_tekrar.get("sonra_sn", 1.0) - time.time()
        if bekle > 0:
            time.sleep(min(bekle, 5.0))
        klasor = ayar_tekrar.get("klasor", "kayit")
        yollar = []
        for kam, model in zip(yari.kam, yari.model):
            try:
                kareler = kam.aralik(tc - ayar_tekrar.get("once_sn", 2.0),
                                     tc + ayar_tekrar.get("sonra_sn", 1.0))
                yol = os.path.join(klasor, f"olay_{olay_no:04d}_{kam.ad}.mp4")
                if tekrar_kaydet(yol, kareler, model, np.array(olay["yorunge_xyz"]),
                                 olay["temas_noktasi"], olay, kam.fps, ayar_tekrar.get("yavaslatma", 3)):
                    yollar.append(yol)
            except Exception as e:                   # noqa: BLE001
                HATALAR.yaz(f"tekrar videosu {kam.ad}", e)
        with open(os.path.join(klasor, f"olay_{olay_no:04d}.json"), "w", encoding="utf-8") as f:
            json.dump({k: v for k, v in olay.items() if not k.startswith("_")}, f,
                      ensure_ascii=False, indent=2)
        log.info(f"   tekrar kaydedildi: {', '.join(yollar) if yollar else '(video yok)'}")
    except Exception as e:                           # noqa: BLE001
        HATALAR.yaz("tekrar kaydi", e)


def karari_isle(y, sonuc, t, X, olay_no, ayar_karar, ayar_tekrar, unity, isler):
    karar = karar_ver(sonuc["xy"], sonuc["sigma_m"],
                      ayar_karar.get("iz_yaricap_m", 0.035),
                      ayar_karar.get("guven_katsayisi", 2.0),
                      yerden_kesin=sonuc["tur"] == "yer")
    olay = {
        "olay": "temas", "no": olay_no, "yari": y.ad,
        "zaman": round(sonuc["zaman"], 3),
        "temas_noktasi": [round(float(v), 4) for v in sonuc["xy"]],
        **karar,
        "temas_turu": sonuc["tur"],
        "temas_notu": sonuc["neden"],
        "temas_yuksekligi_m": sonuc["temas_yuksekligi_m"],
        "sekme_katsayisi": sonuc["sekme_katsayisi"],
        "yorunge": [[round(float(p[0]), 3), round(float(p[1]), 3), round(float(p[2]), 3),
                     round(float(ti - sonuc["zaman"]), 3)] for p, ti in zip(X, t)],
        "yorunge_xyz": X.round(4).tolist(),
        "video": [os.path.join(ayar_tekrar.get("klasor", "kayit"),
                               f"olay_{olay_no:04d}_{k.ad}.mp4") for k in y.kam],
        "_tc": sonuc["zaman"],
    }
    log.info(f"[{olay_no}] {y.ad} yarisi: {karar['karar']}  "
             f"{karar['en_yakin_cizgi']}  {karar['cizgiye_mesafe_cm']:+.1f} cm "
             f"(hata payi +/-{karar['hata_payi_cm']:.1f} cm)  "
             f"nokta x={sonuc['xy'][0]:.3f} y={sonuc['xy'][1]:.3f}"
             + (f"  ({sonuc['neden']})" if sonuc["neden"] else ""))
    unity.gonder({k: v for k, v in olay.items() if not k.startswith("_") and k != "yorunge_xyz"})
    is_ = threading.Thread(target=tekrar_isi, args=(olay, y, ayar_tekrar, olay_no),
                           daemon=True, name=f"tekrar-{olay_no}")
    is_.start()
    isler.append(is_)
    return olay


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ayarlar", default="ayarlar.json")
    ap.add_argument("--video", nargs="*", default=[], help="kamX=dosya.mp4")
    ap.add_argument("--kalibrasyon", default="kalibrasyon", help="kalibrasyon klasoru")
    a = ap.parse_args()
    with open(a.ayarlar, encoding="utf-8") as f:
        ayar = json.load(f)
    videolar = dict(v.split("=", 1) for v in a.video)
    ayar_tekrar = ayar.get("tekrar", {})
    klasor = ayar_tekrar.get("klasor", "kayit")
    gunluk_yolu = gunluk_kur(klasor)
    log.info(f"=== Voleybol hakem basladi (gunluk: {gunluk_yolu}) ===")

    gerekli = sorted({k for y in ayar["yarilar"] for k in y["kameralar"]})
    modeller = {}
    for ad in gerekli:
        yol = os.path.join(a.kalibrasyon, f"{ad}.json")
        if not os.path.exists(yol):
            log.error(f"{ad} icin kalibrasyon yok ({yol}). Once kalibrasyon.bat calistirin.")
            return 1
        modeller[ad] = KameraModeli.yukle(yol)

    gozetim = ayar.get("kamera_gozetimi", {})
    baslangic = time.time() + 0.5
    kameralar, iscilar = {}, {}
    for ad in gerekli:
        k = ayar["kameralar"][ad]
        kaynak = videolar.get(ad, k["kaynak"])
        try:
            kam = Kamera(ad, kaynak, k.get("genislik"), k.get("yukseklik"), k.get("fps", 30),
                         k.get("mjpeg", True), k.get("pozlama"),
                         zaman_ofseti_ms=k.get("zaman_ofseti_ms", 0), baslangic=baslangic,
                         durma_esigi_sn=gozetim.get("durma_esigi_sn", 1.5),
                         yeniden_dene_sn=gozetim.get("yeniden_dene_sn", 3.0))
        except FileNotFoundError as e:
            log.error(f"HATA: {e}")
            return 1
        if kam.durum != "bitti" and tuple(kam.boyut) != tuple(modeller[ad].boyut):
            log.warning(f"Uyari: {ad} cozunurlugu {kam.boyut}, kalibrasyon {modeller[ad].boyut}. "
                        f"Cozunurluk degistiyse yeniden kalibre edin.")
        kameralar[ad] = kam
        iscilar[ad] = TespitIsci(kam, ayar.get("tespit", {}))
    if all(k.bitti for k in kameralar.values()):
        log.error("Hicbir kamera/video acilamadi.")
        return 1
    for ad in gerekli:
        kameralar[ad].start()
        iscilar[ad].start()

    yarilar = []
    for y in ayar["yarilar"]:
        a_, b_ = y["kameralar"]
        yarilar.append(Yari(y["ad"], kameralar[a_], kameralar[b_], iscilar[a_], iscilar[b_],
                            modeller[a_], modeller[b_], ayar.get("hesap", {}), ayar.get("takip", {})))

    unity = UnityGonderici(ayar["unity"]["adres"], ayar["unity"]["port"])
    ayar_karar = ayar.get("karar", {})
    os.makedirs(klasor, exist_ok=True)
    gosterim = ayar.get("gosterim", True)
    son_karar, olay_no, isler = None, 0, []
    bitis_bekleme = None
    log.info("Sistem calisiyor. Cikmak icin goruntu penceresinde Q'ya basin (veya Ctrl+C).")

    try:
        while True:
            simdi = time.time()
            for y in yarilar:
                try:
                    durum = y.durum()
                    if durum != y.son_durum:
                        if durum:
                            log.warning(f"UYARI: {y.ad} yarisi: {durum}")
                        elif y.son_durum:
                            log.info(f"{y.ad} yarisi tekrar calisiyor.")
                        y.son_durum = durum
                    r = y.kontrol(simdi)
                    while y.reddedilenler:
                        red = y.reddedilenler.pop(0)
                        tur = {"oyuncu": "oyuncu temasi", "saha_disi": "saha disi temas"}.get(
                            red["tur"], "tutarsiz iz")
                        log.info(f"[-] {y.ad} yarisi: {tur}, karar verilmedi ({red['neden']})  "
                                 f"nokta x={red['xy'][0]:.2f} y={red['xy'][1]:.2f}")
                    if r is None:
                        continue
                    olay_no += 1
                    son_karar = karari_isle(y, *r, olay_no, ayar_karar, ayar_tekrar, unity, isler)
                except Exception as e:               # noqa: BLE001
                    HATALAR.yaz(f"{y.ad} yarisi hesap", e)

            if gosterim:
                try:
                    cv2.imshow("Voleybol Hakem", ekrani_ciz(iscilar, son_karar, yarilar))
                    if (cv2.waitKey(1) & 0xFF) in (ord("q"), ord("Q")):
                        break
                except cv2.error as e:
                    log.warning(f"UYARI: ekran acilamadi, goruntusuz devam ediliyor ({e})")
                    gosterim = False
            else:
                time.sleep(0.05)

            # Video dosyalari bittiyse kalan hesaplari bitirip cik
            if all(k.bitti for k in kameralar.values()) and \
                    all(not i.is_alive() for i in iscilar.values()):
                if bitis_bekleme is None:
                    bitis_bekleme = time.time() + 1.0     # son temaslar icin biraz daha hesapla
                elif time.time() > bitis_bekleme:
                    break
    except KeyboardInterrupt:
        pass
    for k in kameralar.values():
        k.durdur()
    for i in iscilar.values():
        i.calisiyor = False
    for is_ in isler:                 # tekrar videolarinin yazilmasini bekle
        is_.join(timeout=10)
    if gosterim:
        cv2.destroyAllWindows()
    log.info(f"=== Program kapandi. {olay_no} karar verildi. ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
