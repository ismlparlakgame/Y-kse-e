"""Voleybol cizgi hakemi - ana program.

Kameralardan topu takip eder, yere temas noktasini hesaplar, IN / OUT /
KARARSIZ karari verir, sonucu Unity'ye gonderir ve tekrar videosu kaydeder.

Kullanim:
  python ana.py
  python ana.py --video kam1=kayit1.mp4 kam2=kayit2.mp4   (kamera yerine video dosyasi)

Ekrandayken: Q = cikis
"""
import argparse
import collections
import json
import os
import threading
import time

import cv2
import numpy as np

from hakem.cikti import RENK, UnityGonderici, tekrar_kaydet
from hakem.kalibrasyon import KameraModeli
from hakem.kamera import Kamera
from hakem.karar import karar_ver
from hakem.tespit import TopTespit
from hakem.ucgenleme import eslestir_ve_ucgenle, ofset_tahmin_et
from hakem.yorunge import temas_adaylari, temas_hesapla


class TespitIsci(threading.Thread):
    """Bir kameranin karelerinde topu arar."""

    def __init__(self, kamera, tespit_ayar):
        super().__init__(daemon=True)
        self.kamera = kamera
        self.tespit = TopTespit(tespit_ayar)
        self.tespitler = collections.deque(maxlen=1000)    # (t, u, v, r)
        self.son = None                                     # (t, kare, sonuc)
        self.calisiyor = True

    def run(self):
        son_no = 0
        while self.calisiyor:
            with self.kamera.yeni_kare:
                self.kamera.yeni_kare.wait(0.5)
            yeni = [x for x in list(self.kamera.tampon) if x[1] > son_no]
            if len(yeni) > 4:            # geride kaldiysak en yenilere atla
                yeni = yeni[-4:]
            for t, no, kare in yeni:
                r = self.tespit.isle(kare, t)
                if r is not None:
                    self.tespitler.append((t, r[0], r[1], r[2]))
                self.son = (t, kare, r)
                son_no = no
            if self.kamera.bitti and not yeni:
                break

    def aralik(self, t0, t1):
        d = [x for x in list(self.tespitler) if t0 <= x[0] <= t1]
        return np.array(d)[:, :3] if d else np.empty((0, 3))


class Yari:
    """Ayni yari sahayi goren iki kamera."""

    def __init__(self, ad, kamA, kamB, isciA, isciB, modelA, modelB, hesap_ayar):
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

    def izi_al(self, simdi, sure=3.0):
        a = self.isci[0].aralik(simdi - sure, simdi)
        b = self.isci[1].aralik(simdi - sure, simdi)
        if self.oto and simdi - self.son_ofset_hesap > 3.0 and len(a) >= 15 and len(b) >= 15:
            self.son_ofset_hesap = simdi
            o = ofset_tahmin_et(self.model[0], a, self.model[1], b)
            if o is not None:
                self.ofset = o if not self.ofset_bulundu else 0.7 * self.ofset + 0.3 * o
                self.ofset_bulundu = True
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
            sonuc = temas_hesapla(t, X, i, olcum_hatasi_m=self.olcum_hatasi)
            if sonuc is None:
                continue
            self.son_olay_t = tc
            secili = (t > sonuc["zaman"] - 1.0) & (t < sonuc["zaman"] + 0.5)
            return sonuc, t[secili], X[secili]
        return None


def ekrani_ciz(iscilar, son_karar, yarilar):
    parcalar = []
    for ad, isci in iscilar.items():
        if isci.son is None:
            k = np.zeros((360, 640, 3), np.uint8)
        else:
            _, kare, r = isci.son
            k = kare.copy()
            if r is not None:
                cv2.circle(k, (int(r[0]), int(r[1])), int(max(r[2], 6)) + 4, (0, 255, 255), 2)
            k = cv2.resize(k, (640, 360))
        cv2.putText(k, f"{ad}  {isci.kamera.olculen_fps:.0f} fps", (10, 25),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        parcalar.append(k)
    while len(parcalar) % 2:
        parcalar.append(np.zeros((360, 640, 3), np.uint8))
    satirlar = [np.hstack(parcalar[i:i + 2]) for i in range(0, len(parcalar), 2)]
    ekran = np.vstack(satirlar)
    alt = np.zeros((50, ekran.shape[1], 3), np.uint8)
    saat = "  ".join(f"{y.ad}: saat farki {y.ofset*1000:+.0f} ms" for y in yarilar)
    cv2.putText(alt, saat, (10, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (200, 200, 200), 1)
    if son_karar:
        k = son_karar
        yazi = f"{k['yari']}: {k['karar']}  {k['cizgiye_mesafe_cm']:+.1f} cm (+/-{k['hata_payi_cm']:.1f})"
        cv2.putText(alt, yazi, (ekran.shape[1] - 520, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.9,
                    RENK.get(k["karar"], (255, 255, 255)), 2)
    return np.vstack([ekran, alt])


def tekrar_isi(olay, yari, ayar_tekrar, olay_no):
    """Temastan sonra biraz bekleyip iki kameranin tekrar videosunu kaydeder."""
    tc = olay["_tc"]
    bekle = tc + ayar_tekrar.get("sonra_sn", 1.0) - time.time()
    if bekle > 0:
        time.sleep(bekle)
    klasor = ayar_tekrar.get("klasor", "kayit")
    yollar = []
    for kam, model in zip(yari.kam, yari.model):
        kareler = kam.aralik(tc - ayar_tekrar.get("once_sn", 2.0), tc + ayar_tekrar.get("sonra_sn", 1.0))
        yol = os.path.join(klasor, f"olay_{olay_no:04d}_{kam.ad}.mp4")
        if tekrar_kaydet(yol, kareler, model, np.array(olay["yorunge_xyz"]),
                         olay["temas_noktasi"], olay, kam.fps, ayar_tekrar.get("yavaslatma", 3)):
            yollar.append(yol)
    with open(os.path.join(klasor, f"olay_{olay_no:04d}.json"), "w", encoding="utf-8") as f:
        json.dump({k: v for k, v in olay.items() if not k.startswith("_")}, f, ensure_ascii=False, indent=2)
    print(f"   tekrar kaydedildi: {', '.join(yollar)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ayarlar", default="ayarlar.json")
    ap.add_argument("--video", nargs="*", default=[], help="kamX=dosya.mp4")
    ap.add_argument("--kalibrasyon", default="kalibrasyon", help="kalibrasyon klasoru")
    a = ap.parse_args()
    with open(a.ayarlar, encoding="utf-8") as f:
        ayar = json.load(f)
    videolar = dict(v.split("=", 1) for v in a.video)

    gerekli = sorted({k for y in ayar["yarilar"] for k in y["kameralar"]})
    modeller = {}
    for ad in gerekli:
        yol = os.path.join(a.kalibrasyon, f"{ad}.json")
        if not os.path.exists(yol):
            print(f"{ad} icin kalibrasyon yok ({yol}). Once kalibrasyon.bat calistirin.")
            return 1
        modeller[ad] = KameraModeli.yukle(yol)

    baslangic = time.time() + 0.5
    kameralar, iscilar = {}, {}
    for ad in gerekli:
        k = ayar["kameralar"][ad]
        kaynak = videolar.get(ad, k["kaynak"])
        try:
            kam = Kamera(ad, kaynak, k.get("genislik"), k.get("yukseklik"), k.get("fps", 30),
                         k.get("mjpeg", True), k.get("pozlama"),
                         zaman_ofseti_ms=k.get("zaman_ofseti_ms", 0), baslangic=baslangic)
        except Exception as e:
            print(e)
            return 1
        if tuple(kam.boyut) != tuple(modeller[ad].boyut):
            print(f"Uyari: {ad} cozunurlugu {kam.boyut}, kalibrasyon {modeller[ad].boyut}. "
                  f"Cozunurluk degistiyse yeniden kalibre edin.")
        kameralar[ad] = kam
        iscilar[ad] = TespitIsci(kam, ayar.get("tespit", {}))
    for ad in gerekli:
        kameralar[ad].start()
        iscilar[ad].start()

    yarilar = []
    for y in ayar["yarilar"]:
        a_, b_ = y["kameralar"]
        yarilar.append(Yari(y["ad"], kameralar[a_], kameralar[b_], iscilar[a_], iscilar[b_],
                            modeller[a_], modeller[b_], ayar.get("hesap", {})))

    unity = UnityGonderici(ayar["unity"]["adres"], ayar["unity"]["port"])
    ayar_karar = ayar.get("karar", {})
    ayar_tekrar = ayar.get("tekrar", {})
    os.makedirs(ayar_tekrar.get("klasor", "kayit"), exist_ok=True)
    gosterim = ayar.get("gosterim", True)
    son_karar, olay_no = None, 0
    print("Sistem calisiyor. Cikmak icin goruntu penceresinde Q'ya basin (veya Ctrl+C).")

    try:
        while True:
            simdi = time.time()
            for y in yarilar:
                r = y.kontrol(simdi)
                if r is None:
                    continue
                sonuc, t, X = r
                karar = karar_ver(sonuc["xy"], sonuc["sigma_m"],
                                  ayar_karar.get("iz_yaricap_m", 0.035),
                                  ayar_karar.get("guven_katsayisi", 2.0))
                olay_no += 1
                olay = {
                    "olay": "temas", "no": olay_no, "yari": y.ad,
                    "zaman": round(sonuc["zaman"], 3),
                    "temas_noktasi": [round(float(v), 4) for v in sonuc["xy"]],
                    **karar,
                    "yorunge": [[round(float(p[0]), 3), round(float(p[1]), 3), round(float(p[2]), 3),
                                 round(float(ti - sonuc["zaman"]), 3)] for p, ti in zip(X, t)],
                    "yorunge_xyz": X.round(4).tolist(),
                    "video": [os.path.join(ayar_tekrar.get("klasor", "kayit"),
                                           f"olay_{olay_no:04d}_{k.ad}.mp4") for k in y.kam],
                    "_tc": sonuc["zaman"],
                }
                son_karar = olay
                print(f"[{olay_no}] {y.ad} yarisi: {karar['karar']}  "
                      f"{karar['en_yakin_cizgi']}  {karar['cizgiye_mesafe_cm']:+.1f} cm "
                      f"(hata payi +/-{karar['hata_payi_cm']:.1f} cm)  "
                      f"nokta x={sonuc['xy'][0]:.3f} y={sonuc['xy'][1]:.3f}")
                unity.gonder({k: v for k, v in olay.items() if not k.startswith("_") and k != "yorunge_xyz"})
                threading.Thread(target=tekrar_isi, args=(olay, y, ayar_tekrar, olay_no),
                                 daemon=True).start()

            if gosterim:
                cv2.imshow("Voleybol Hakem", ekrani_ciz(iscilar, son_karar, yarilar))
                if (cv2.waitKey(1) & 0xFF) in (ord("q"), ord("Q")):
                    break
            else:
                time.sleep(0.05)
            if all(k.bitti for k in kameralar.values()) and \
                    all(not i.is_alive() for i in iscilar.values()):
                time.sleep(2.5)     # kayit islerinin bitmesini bekle
                break
    except KeyboardInterrupt:
        pass
    for k in kameralar.values():
        k.durdur()
    for i in iscilar.values():
        i.calisiyor = False
    time.sleep(0.3)
    if gosterim:
        cv2.destroyAllWindows()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
