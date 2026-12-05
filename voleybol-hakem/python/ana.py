"""Voleybol cizgi hakemi - ana program.

Varsayilan kurulum: iki Android telefon (DroidCam ile), her biri bir dip
cizginin uzantisinda. Her telefon KENDI dip cizgisine karar verir (tek
kamera hesabi, hakem/tek_kamera.py). Topu takip eder, yere temas noktasini
hesaplar, IN / OUT / KARARSIZ karari verir, sonucu Unity'ye gonderir ve tekrar
videosu kaydeder. Eski 4 kameralik (iki kamerali yarilar) kurulum da
ayarlar.json'da "cizgiler" yerine "yarilar" yazilirsa calisir.

Kullanim:
  python ana.py
  python ana.py --video kam1=kayit1.mp4 kam2=kayit2.mp4   (kamera yerine video dosyasi)
  python ana.py --ekransiz                                (goruntu penceresi acmadan)

Ekranda (canli goruntu + son 2 dakikanin geri sarmasi):
  SPACE        : durdur / devam (canli)
  sol / sag ok : bir kare geri / ileri (A / D tuslari da olur)
  yukari / asagi ok : 1 saniye ileri / geri (W / S)
  L            : canli goruntuye don
  Q veya ESC   : cikis
Durdurulmusken de kayit ve kararlar arka planda devam eder.

Bir kamera koparsa veya donarsa program durmaz: ekranda ve konsolda uyari
cikar, kamera arka planda yeniden acilmaya calisilir, diger cizgi calismaya
devam eder. Olaylar kayit/hakem.log dosyasina da yazilir.
"""
import argparse
import collections
import datetime
import json
import os
import threading
import time
import traceback

import cv2
import numpy as np

from hakem.cikti import RENK, UnityGonderici, tekrar_kaydet
from hakem.geri_sarma import GeriSarma, KareHalkasi, bellek_tahmini_mb, sure_yazisi
from hakem.gunluk import ayrinti, gunluk_kur, log
from hakem.kalibrasyon import KameraModeli
from hakem.kamera import Kamera
from hakem.karar import cizgi_karari, karar_ver
from hakem.saha import DIP_CIZGILERI, TOP_YARICAP
from hakem.takip2b import KameraTakip
from hakem.tek_kamera import TEK_KAMERA_DOGRULAMA, BoyutOgrenici, TekKamera, temas_ara
from hakem.tespit import TopTespit

DURUM_YAZISI = {
    "calisiyor": "",
    "dondu": "GORUNTU GELMIYOR - yeniden baglaniliyor",
    "baglanti_yok": "KAMERA YOK - yeniden baglaniliyor",
    "bitti": "VIDEO BITTI",
}
PENCERE = "Voleybol Hakem"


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


# ---------------------------------------------------------------------------
# Kamera basina isciler: tespit ve geri sarma kaydi (JPEG)
# ---------------------------------------------------------------------------

class TespitIsci(threading.Thread):
    """Bir kameranin karelerinde top adaylarini arar. Hata olursa durmaz."""

    def __init__(self, kamera, tespit_ayar):
        super().__init__(daemon=True, name=f"{kamera.ad}-tespit")
        self.kamera = kamera
        self.tespit = TopTespit(tespit_ayar)
        self.kareler = collections.deque(maxlen=1000)      # (sira, t, kare_no, adaylar)
        self.sira = 0
        self.son = None                                     # (t, kare_no, kare, adaylar)
        self.atlanan = 0                                    # yetisemeyip atlanan kare
        self.calisiyor = True

    def run(self):
        son_no = 0
        while self.calisiyor:
            try:
                with self.kamera.yeni_kare:
                    self.kamera.yeni_kare.wait(0.5)
                yeni = [x for x in list(self.kamera.tampon) if x[1] > son_no]
                # Hesap anlik yogunlasinca biraz geride kalinabilir; sonra yetisilir.
                # Cok geride kaldiysak (bilgisayar yetismiyor) en yenilere atla.
                if len(yeni) > 20:
                    self.atlanan += len(yeni) - 20
                    yeni = yeni[-20:]
                for t, no, kare in yeni:
                    son_no = no
                    try:
                        adaylar = self.tespit.isle(kare, t)
                    except Exception as e:           # noqa: BLE001
                        HATALAR.yaz(f"{self.kamera.ad} tespit", e)
                        adaylar = []
                    self.sira += 1
                    self.kareler.append((self.sira, t, no, adaylar))
                    self.son = (t, no, kare, adaylar)
                if self.kamera.bitti and not yeni:
                    break
            except Exception as e:                   # noqa: BLE001
                HATALAR.yaz(f"{self.kamera.ad} tespit dongusu", e)
                time.sleep(0.2)

    def yeni_kareler(self, son_sira):
        return [x for x in list(self.kareler) if x[0] > son_sira]


class KayitIsci(threading.Thread):
    """Kameranin TUM karelerini JPEG olarak geri sarma halkasina yazar.

    Kareler ~0.25 sn bekletilir; boylece duzenlenmis (ag oynamasindan
    arindirilmis) kare zamani kullanilir ve iki kamera ayni zaman cizgisine
    oturur. JPEG kodlama bu iplikte yapilir, ekran iplginde degil."""

    def __init__(self, kamera, halka, gecikme_sn=0.25):
        super().__init__(daemon=True, name=f"{kamera.ad}-kayit")
        self.kamera = kamera
        self.halka = halka
        self.gecikme = float(gecikme_sn)
        self.kacan = 0                      # kodlamaya yetisilemeyen kare
        self.calisiyor = True

    def run(self):
        son_no = 0
        while self.calisiyor:
            try:
                with self.kamera.yeni_kare:
                    self.kamera.yeni_kare.wait(0.1)
                simdi = time.time()
                bitti = self.kamera.bitti
                tampon = [x for x in list(self.kamera.tampon) if x[1] > son_no]
                hazir = [x for x in tampon if bitti or simdi - x[0] >= self.gecikme]
                if hazir:
                    if son_no and hazir[0][1] > son_no + 1:
                        self.kacan += hazir[0][1] - son_no - 1
                    tz = self.kamera.duzenli_zamanlar([x[1] for x in hazir], [x[0] for x in hazir])
                    for (t, no, kare), t2 in zip(hazir, tz):
                        self.halka.ekle(t2 if np.isfinite(t2) else t, no, kare)
                        son_no = no
                elif bitti and not self.kamera.is_alive():
                    break
            except Exception as e:                   # noqa: BLE001
                HATALAR.yaz(f"{self.kamera.ad} geri sarma kaydi", e)
                time.sleep(0.2)


# ---------------------------------------------------------------------------
# Tek telefonlu dip cizgi hakemi (varsayilan)
# ---------------------------------------------------------------------------

class CizgiHakemi:
    """Bir dip cizgiyi goren tek telefon."""

    def __init__(self, ad, cizgi_adi, kam, isci, model, hesap_ayar, takip_ayar, ogrenici_yolu):
        if cizgi_adi not in DIP_CIZGILERI:
            raise ValueError(f"bilinmeyen cizgi: {cizgi_adi} (A_dip_cizgi / B_dip_cizgi)")
        self.ad = ad
        self.cizgi_adi = cizgi_adi
        self.cizgi = dict(DIP_CIZGILERI[cizgi_adi], ad=cizgi_adi)
        self.kam = (kam,)
        self.isci = isci
        self.model = (model,)
        self.tk = TekKamera(model)
        self.hesap = dict(hesap_ayar.get("tek_kamera", {}))
        self.dogrulama = dict(TEK_KAMERA_DOGRULAMA)
        self.dogrulama.update(hesap_ayar.get("sekme_dogrulama_tek_kamera", {}))
        cz = DIP_CIZGILERI[cizgi_adi]
        self.takip = KameraTakip(model, cz["y"], cz["ic_yon"], takip_ayar)
        self.ogrenici = BoyutOgrenici(yol=ogrenici_yolu)
        self.son_sira = 0
        self.islenen = []
        self.son_olay_t = -1e18
        self.reddedilenler = []
        self.son_durum = ""
        self.top_gecmisi = collections.OrderedDict()   # kare_no -> (u, v, r) (geri sarma icin)

    def durum(self):
        k = self.kam[0]
        if k.durum in ("dondu", "baglanti_yok"):
            return f"{k.ad} calismiyor - {self.ad} cizgisine karar verilemez"
        return ""

    def bilgi(self):
        o = self.ogrenici
        return f"{self.ad}: " + ("boyut ogrenildi" if o.hazir else f"boyut ogreniliyor {len(o.degerler)}/{o.en_az}")

    def izi_al(self, simdi, sure=3.0):
        yeni = self.isci.yeni_kareler(self.son_sira)
        if yeni:
            tz = self.kam[0].duzenli_zamanlar([x[2] for x in yeni], [x[1] for x in yeni])
            for (sira, t, no, adaylar), t2 in zip(yeni, tz):
                if np.isfinite(t2):
                    self.takip.kare_ekle(t2, [a[:4] for a in adaylar], no)
                self.son_sira = sira
        self.takip.isle()
        d = self.takip.secilen(simdi - sure, simdi + 1.0)
        if len(d):
            # Zamanlari en son duzenlemeyle yenile (kare numarasindan)
            t2 = self.kam[0].duzenli_zamanlar(d[:, 4], d[:, 0])
            d[:, 0] = np.where(np.isfinite(t2), t2, d[:, 0])
            d = d[np.argsort(d[:, 0], kind="stable")]
            for row in d[-12:]:
                self.top_gecmisi[int(row[4])] = (float(row[1]), float(row[2]), float(row[3]))
            while len(self.top_gecmisi) > 5000:
                self.top_gecmisi.popitem(last=False)
        return d

    def kontrol(self, simdi):
        """Donus: [(sonuc, d)] karar verilecek temaslar."""
        d = self.izi_al(simdi)
        if len(d) < 6:
            return []
        cikti = []
        for sonuc in temas_ara(self.tk, d, self.cizgi, self.hesap, self.dogrulama, self.ogrenici,
                               t_sonra=self.son_olay_t + 0.3, simdi=simdi, islenen=self.islenen):
            if sonuc["tur"] in ("yer", "belirsiz"):
                self.son_olay_t = sonuc["zaman"]
                cikti.append((sonuc, d))
            else:
                self.reddedilenler.append(sonuc)
        return cikti


# ---------------------------------------------------------------------------
# Eski kurulum: ayni yari sahayi goren iki kamera (ucgenleme)
# ---------------------------------------------------------------------------

class Yari:
    """Ayni yari sahayi goren iki kamera (eski 4 kameralik kurulum)."""

    def __init__(self, ad, kamA, kamB, isciA, isciB, modelA, modelB, hesap_ayar, takip_ayar):
        from hakem.takip import YariTakip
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
        self.reddedilenler = []
        self.takip = YariTakip(modelA, modelB, takip_ayar, en_fazla_px=self.max_px)
        self.takip.ofset_ayarla(self.ofset, self.ofset_bulundu)
        self.son_sira = [0, 0]
        self.son_durum = ""
        self.top_gecmisi = collections.OrderedDict()

    def durum(self):
        sorunlu = [k.ad for k in self.kam if k.durum in ("dondu", "baglanti_yok")]
        if not sorunlu:
            return ""
        return f"{', '.join(sorunlu)} calismiyor - bu yaride karar verilemez"

    def bilgi(self):
        return f"{self.ad}: saat farki {self.ofset*1000:+.0f} ms"

    def izi_al(self, simdi, sure=3.0):
        from hakem.ucgenleme import eslestir_ve_ucgenle, ofset_tahmin_et
        for k in (0, 1):
            for sira, t, no, adaylar in self.isci[k].yeni_kareler(self.son_sira[k]):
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
        from hakem.yorunge import temas_adaylari, temas_hesapla
        t, X = self.izi_al(simdi)
        if len(t) < 5:
            return []
        for i in temas_adaylari(t, X):
            tc = t[i]
            if tc <= self.son_olay_t + 0.5:
                continue
            if i == len(t) - 1:
                if simdi - t[-1] < 0.3:
                    continue
            elif t[-1] - tc < 0.2 and simdi - t[-1] < 0.3:
                continue
            sonuc = temas_hesapla(t, X, i, olcum_hatasi_m=self.olcum_hatasi,
                                  dogrulama=self.dogrulama,
                                  saat_belirsizligi_s=self.saat_belirsizligi)
            if sonuc is None:
                continue
            self.son_olay_t = tc
            if sonuc["tur"] in ("oyuncu", "saha_disi", "tutarsiz"):
                self.reddedilenler.append(sonuc)
                continue
            secili = (t > sonuc["zaman"] - 1.0) & (t < sonuc["zaman"] + 0.5)
            sonuc["yorunge_t"], sonuc["yorunge_xyz"] = t[secili], X[secili]
            return [(sonuc, None)]
        return []


# ---------------------------------------------------------------------------
# Karar, Unity, tekrar videosu
# ---------------------------------------------------------------------------

def tekrar_isi(olay, hakem, halkalar, ayar_tekrar, olay_no):
    """Temastan sonra biraz bekleyip tekrar videosunu (geri sarma kaydindan) yazar."""
    try:
        tc = olay["_tc"]
        once, sonra = ayar_tekrar.get("once_sn", 2.0), ayar_tekrar.get("sonra_sn", 1.0)
        klasor = ayar_tekrar.get("klasor", "kayit")
        bitis = time.time() + 6.0
        yollar = []
        for kam, model in zip(hakem.kam, hakem.model):
            try:
                halka = halkalar[kam.ad]
                while time.time() < bitis and (halka.son is None or halka.son < tc + sonra) \
                        and not kam.bitti:
                    time.sleep(0.1)
                kareler = halka.aralik(tc - once, tc + sonra)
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


def karari_isle(h, sonuc, olay_no, ayar_karar, ayar_tekrar, unity, halkalar, isler):
    tek = isinstance(h, CizgiHakemi)
    guven = ayar_karar.get("guven_katsayisi", 2.5 if tek else 2.0)
    iz = ayar_karar.get("iz_yaricap_m", 0.035)
    if tek:
        karar = cizgi_karari(sonuc, h.cizgi_adi, iz, guven,
                             ayar_karar.get("goruntu_kontrolu", True),
                             yerden_kesin=sonuc["tur"] == "yer")
    else:
        karar = karar_ver(sonuc["xy"], sonuc["sigma_m"], iz, guven, yerden_kesin=sonuc["tur"] == "yer")
    X = np.asarray(sonuc.get("yorunge_xyz", np.zeros((0, 3))), float).reshape(-1, 3)
    ty = np.asarray(sonuc.get("yorunge_t", np.zeros(len(X))), float)
    olay = {
        "olay": "temas", "no": olay_no, "yari": h.ad,
        "cizgi": h.cizgi_adi if tek else None,
        "kamera": [k.ad for k in h.kam],
        "zaman": round(float(sonuc["zaman"]), 3),
        "temas_noktasi": [round(float(v), 4) for v in sonuc["xy"]],
        **karar,
        "temas_turu": sonuc["tur"],
        "temas_notu": sonuc["neden"],
        "temas_yuksekligi_m": sonuc["temas_yuksekligi_m"],
        "sekme_katsayisi": sonuc["sekme_katsayisi"],
        "yorunge": [[round(float(p[0]), 3), round(float(p[1]), 3), round(float(p[2]), 3),
                     round(float(ti - sonuc["zaman"]), 3)] for p, ti in zip(X, ty)],
        "yorunge_xyz": X.round(4).tolist(),
        "video": [os.path.join(ayar_tekrar.get("klasor", "kayit"),
                               f"olay_{olay_no:04d}_{k.ad}.mp4") for k in h.kam],
        "_tc": float(sonuc["zaman"]),
    }
    notlar = [n for n in (sonuc["neden"], karar.get("karar_notu")) if n]
    log.info(f"[{olay_no}] {h.ad}: {karar['karar']}  "
             f"{karar['en_yakin_cizgi']}  {karar['cizgiye_mesafe_cm']:+.1f} cm "
             f"(hata payi +/-{karar['hata_payi_cm']:.1f} cm)  "
             f"nokta x={sonuc['xy'][0]:.3f} y={sonuc['xy'][1]:.3f}"
             + (f"  ({'; '.join(notlar)})" if notlar else ""))
    unity.gonder({k: v for k, v in olay.items() if not k.startswith("_") and k != "yorunge_xyz"})
    is_ = threading.Thread(target=tekrar_isi, args=(olay, h, halkalar, ayar_tekrar, olay_no),
                           daemon=True, name=f"tekrar-{olay_no}")
    is_.start()
    isler.append(is_)
    return olay


class HesapIsci(threading.Thread):
    """Hakemlik hesaplari ekrandan ayri bir iplikte: geri sarma icin
    durdurulmus olsa bile kararlar devam eder, ekran donmaz."""

    def __init__(self, hakemler, ayar_karar, ayar_tekrar, unity, halkalar):
        super().__init__(daemon=True, name="hesap")
        self.hakemler = hakemler
        self.ayar_karar = ayar_karar
        self.ayar_tekrar = ayar_tekrar
        self.unity = unity
        self.halkalar = halkalar
        self.olaylar = []               # verilen kararlar (ekran ve geri sarma icin)
        self.olay_no = 0
        self.isler = []
        self.calisiyor = True

    def run(self):
        while self.calisiyor:
            bas = time.time()
            for h in self.hakemler:
                try:
                    durum = h.durum()
                    if durum != h.son_durum:
                        if durum:
                            log.warning(f"UYARI: {h.ad}: {durum}")
                        elif h.son_durum:
                            log.info(f"{h.ad} tekrar calisiyor.")
                        h.son_durum = durum
                    kararlar = h.kontrol(time.time())
                    while h.reddedilenler:
                        red = h.reddedilenler.pop(0)
                        tur = {"oyuncu": "oyuncu temasi", "saha_disi": "saha disi temas",
                               "uzak": "cizgiden uzak temas"}.get(red["tur"], "tutarsiz iz")
                        log.info(f"[-] {h.ad}: {tur}, karar verilmedi ({red['neden']})  "
                                 f"nokta x={red['xy'][0]:.2f} y={red['xy'][1]:.2f}")
                    for sonuc, _ in kararlar:
                        self.olay_no += 1
                        self.olaylar.append(karari_isle(h, sonuc, self.olay_no, self.ayar_karar,
                                                        self.ayar_tekrar, self.unity, self.halkalar,
                                                        self.isler))
                except Exception as e:               # noqa: BLE001
                    HATALAR.yaz(f"{h.ad} hesap", e)
            bekle = 0.03 - (time.time() - bas)
            if bekle > 0:
                time.sleep(bekle)


# ---------------------------------------------------------------------------
# Ekran
# ---------------------------------------------------------------------------

def _uyari_yaz(k, yazi):
    y = k.shape[0] // 3
    cv2.rectangle(k, (0, y), (k.shape[1], y + 50), (0, 0, 160), -1)
    cv2.putText(k, yazi, (12, y + 33), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)


def _saat(t):
    return datetime.datetime.fromtimestamp(t).strftime("%H:%M:%S.") + f"{int((t % 1) * 1000):03d}"


def _olay_ciz(k, olay, model, olcek):
    """Bir kararin temas noktasini ve topun yolunu kare uzerine cizer."""
    renk = RENK.get(olay["karar"], (255, 255, 255))
    X = np.asarray(olay.get("yorunge_xyz") or [], float).reshape(-1, 3)
    if len(X) >= 2:
        p = (model.projeksiyon(X) * olcek).astype(np.int32)
        cv2.polylines(k, [p.reshape(-1, 1, 2)], False, (0, 255, 255), 1, cv2.LINE_AA)
    x, y = olay["temas_noktasi"]
    aci = np.linspace(0, 2 * np.pi, 30)
    iz = np.column_stack([x + 0.035 * np.cos(aci), y + 0.035 * np.sin(aci), np.zeros_like(aci)])
    cv2.polylines(k, [(model.projeksiyon(iz) * olcek).astype(np.int32).reshape(-1, 1, 2)], True,
                  renk, 2, cv2.LINE_AA)
    m = model.projeksiyon([[x, y, TOP_YARICAP]])[0] * olcek
    cv2.putText(k, f"{olay['karar']} {olay['cizgiye_mesafe_cm']:+.1f}cm",
                (int(m[0]) + 8, int(m[1]) - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.55, renk, 2)


def panel_ciz(ad, kare, genislik, kam, adaylar=None, top=None, olaylar=(), model=None, ust_yazi="",
              tam_genislik=None):
    """Bir kameranin goruntusu: kucultulmus kare + isaretler. tam_genislik:
    isaret koordinatlarinin ait oldugu (kalibrasyon) goruntu genisligi."""
    yuk = int(round(genislik * 9 / 16))
    if kare is None:
        k = np.zeros((yuk, genislik, 3), np.uint8)
        o = 1.0
    else:
        oi = genislik / kare.shape[1]
        o = genislik / float(tam_genislik or kare.shape[1])
        k = cv2.resize(kare, (genislik, int(round(kare.shape[0] * oi))), interpolation=cv2.INTER_AREA)
        if k.shape[0] != yuk:                         # 4:3 goruntu: alta siyah bant / kirp
            tam = np.zeros((yuk, genislik, 3), np.uint8)
            h = min(yuk, k.shape[0])
            tam[:h] = k[:h]
            k = tam
    for a in adaylar or []:                           # tum adaylar: ince gri
        cv2.circle(k, (int(a[0] * o), int(a[1] * o)), int(max(a[2] * o, 4)) + 2, (160, 160, 160), 1)
    if top is not None:                               # top: kalin sari
        cv2.circle(k, (int(top[0] * o), int(top[1] * o)), int(max(top[2] * o, 4)) + 3, (0, 255, 255), 2)
    if model is not None:
        for olay in olaylar:
            try:
                _olay_ciz(k, olay, model, o)
            except Exception:                         # noqa: BLE001
                pass
    yazi = f"{ad}  {kam.olculen_fps:.0f} fps" if kam is not None else ad
    cv2.putText(k, yazi, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 2)
    if ust_yazi:
        cv2.putText(k, ust_yazi, (10, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2)
    if kam is not None and kam.durum not in ("calisiyor", "baslatiliyor"):
        u = DURUM_YAZISI.get(kam.durum, kam.durum)
        if kam.durum != "bitti" and kam.yeniden_baglanma:
            u += f" ({kam.yeniden_baglanma})"
        _uyari_yaz(k, u)
    return k


class Ekran:
    """Canli goruntu + geri sarma."""

    def __init__(self, kameralar, iscilar, hakemler, modeller, halkalar, hesap, panel_genisligi=800):
        self.kameralar = kameralar
        self.iscilar = iscilar
        self.hakemler = hakemler
        self.modeller = modeller
        self.halkalar = halkalar
        self.hesap = hesap
        self.gs = GeriSarma(halkalar)
        self.genislik = int(panel_genisligi)
        self.hakem_of = {k.ad: h for h in hakemler for k in h.kam}

    def _top(self, ad, no):
        h = self.hakem_of.get(ad)
        return None if h is None else h.top_gecmisi.get(int(no))

    def _olaylar(self, ad, t, pencere):
        return [o for o in list(self.hesap.olaylar)
                if ad in o["kamera"] and abs(o["_tc"] - t) <= pencere]

    def ciz(self):
        paneller = []
        simdi = time.time()
        if self.gs.durakli:
            kareler = self.gs.kareler(coz=True)
            fark = self.gs.canliya_gore()
            for ad, kam in self.kameralar.items():
                k = kareler.get(ad)
                if k is None:
                    paneller.append(panel_ciz(ad, None, self.genislik, kam, ust_yazi="kayit yok"))
                    continue
                tk, no, img = k
                paneller.append(panel_ciz(ad, img, self.genislik, kam, top=self._top(ad, no),
                                          olaylar=self._olaylar(ad, tk, 0.6), model=self.modeller.get(ad),
                                          ust_yazi=f"kare {_saat(tk)}", tam_genislik=kam.boyut[0]))
            ust = f"DURAKLATILDI  {sure_yazisi(fark)}   (canliya gore)"
        else:
            for ad, kam in self.kameralar.items():
                isci = self.iscilar[ad]
                if isci.son is None:
                    paneller.append(panel_ciz(ad, None, self.genislik, kam))
                    continue
                t, no, kare, adaylar = isci.son
                h = self.hakem_of.get(ad)
                top = None
                if h is not None and isinstance(h, CizgiHakemi):
                    s = h.takip.son_secim
                    if s is not None and abs(s[0] - t) < 0.25:
                        top = s[1:4]
                paneller.append(panel_ciz(ad, kare, self.genislik, kam, adaylar, top,
                                          self._olaylar(ad, simdi, 3.0), self.modeller.get(ad)))
            ust = "CANLI"
        while len(paneller) % 2:
            paneller.append(np.zeros_like(paneller[0]))
        satirlar = [np.hstack(paneller[i:i + 2]) for i in range(0, len(paneller), 2)]
        ekran = np.vstack(satirlar)
        W = ekran.shape[1]
        bas = np.zeros((34, W, 3), np.uint8)
        renk = (0, 200, 255) if self.gs.durakli else (120, 220, 120)
        cv2.putText(bas, ust, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, renk, 2)
        mb = self.gs.bellek_mb
        s = self.gs.sinirlar()
        kayit = f"kayit {s[1] - s[0]:.0f} sn, {mb:.0f} MB" if s else "kayit bos"
        cv2.putText(bas, kayit, (W - 260, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (200, 200, 200), 1)
        alt = np.zeros((64, W, 3), np.uint8)
        parca = []
        for h in self.hakemler:
            parca.append(f"{h.ad}: CALISMIYOR" if h.durum() else h.bilgi())
        renk = (80, 80, 255) if any(h.durum() for h in self.hakemler) else (200, 200, 200)
        cv2.putText(alt, "   ".join(parca), (10, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.5, renk, 1)
        cv2.putText(alt, "SPACE: durdur/devam  <- ->: 1 kare  yukari/asagi: 1 sn  L: canli  Q: cikis",
                    (10, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (170, 170, 170), 1)
        if self.hesap.olaylar:
            o = self.hesap.olaylar[-1]
            yazi = f"{o['yari']}: {o['karar']}  {o['cizgiye_mesafe_cm']:+.1f} cm (+/-{o['hata_payi_cm']:.1f})"
            cv2.putText(alt, yazi, (max(10, W - 470), 50), cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                        RENK.get(o["karar"], (255, 255, 255)), 2)
        return np.vstack([bas, ekran, alt])


# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ayarlar", default="ayarlar.json")
    ap.add_argument("--video", nargs="*", default=[], help="kamX=dosya.mp4")
    ap.add_argument("--kalibrasyon", default="kalibrasyon", help="kalibrasyon klasoru")
    ap.add_argument("--ekransiz", action="store_true", help="goruntu penceresi acma")
    a = ap.parse_args()
    with open(a.ayarlar, encoding="utf-8") as f:
        ayar = json.load(f)
    videolar = dict(v.split("=", 1) for v in a.video)
    ayar_tekrar = ayar.get("tekrar", {})
    klasor = ayar_tekrar.get("klasor", "kayit")
    gunluk_yolu = gunluk_kur(klasor)
    log.info(f"=== Voleybol hakem basladi (gunluk: {gunluk_yolu}) ===")

    tek = "cizgiler" in ayar
    if tek:
        gerekli = sorted({c["kamera"] for c in ayar["cizgiler"]})
        log.info("Kurulum: dip cizgi basina bir telefon ("
                 + ", ".join(f"{c['ad']}={c['kamera']}" for c in ayar["cizgiler"]) + ")")
    else:
        gerekli = sorted({k for y in ayar["yarilar"] for k in y["kameralar"]})
        log.info("Kurulum: eski 4 kameralik (yari basina iki kamera)")
    modeller = {}
    for ad in gerekli:
        yol = os.path.join(a.kalibrasyon, f"{ad}.json")
        if not os.path.exists(yol):
            log.error(f"{ad} icin kalibrasyon yok ({yol}). Once kalibrasyon.bat calistirin.")
            return 1
        modeller[ad] = KameraModeli.yukle(yol)

    gozetim = ayar.get("kamera_gozetimi", {})
    gs_ayar = ayar.get("geri_sarma", {})
    once, sonra = ayar_tekrar.get("once_sn", 2.0), ayar_tekrar.get("sonra_sn", 1.0)
    sure = max(float(gs_ayar.get("sure_sn", 120)), once + sonra + 2.0)
    baslangic = time.time() + 0.5
    kameralar, iscilar, halkalar, kayitcilar = {}, {}, {}, {}
    toplam_mb = 0.0
    for ad in gerekli:
        k = ayar["kameralar"][ad]
        kaynak = videolar.get(ad, k["kaynak"])
        try:
            kam = Kamera(ad, kaynak, k.get("genislik"), k.get("yukseklik"), k.get("fps", 30),
                         k.get("mjpeg", True), k.get("pozlama"),
                         tampon_sn=1.5 if tek else 6.0,
                         zaman_ofseti_ms=k.get("zaman_ofseti_ms", 0), baslangic=baslangic,
                         durma_esigi_sn=gozetim.get("durma_esigi_sn", 1.5),
                         yeniden_dene_sn=gozetim.get("yeniden_dene_sn", 3.0),
                         dondur=k.get("dondur", 0), zaman_duzenle=k.get("zaman_duzenle", True))
        except FileNotFoundError as e:
            log.error(f"HATA: {e}")
            return 1
        if kam.durum != "bitti" and tuple(kam.boyut) != tuple(modeller[ad].boyut):
            log.warning(f"Uyari: {ad} cozunurlugu {kam.boyut}, kalibrasyon {modeller[ad].boyut}. "
                        f"Cozunurluk degistiyse yeniden kalibre edin.")
        kameralar[ad] = kam
        iscilar[ad] = TespitIsci(kam, ayar.get("tespit", {}))
        halkalar[ad] = KareHalkasi(ad, sure, gs_ayar.get("jpeg_kalitesi", 80), gs_ayar.get("olcek", 1.0))
        kayitcilar[ad] = KayitIsci(kam, halkalar[ad])
        toplam_mb += bellek_tahmini_mb(kam.boyut[0], kam.boyut[1], kam.fps, sure,
                                       gs_ayar.get("jpeg_kalitesi", 80), gs_ayar.get("olcek", 1.0))
    if all(k.bitti for k in kameralar.values()):
        log.error("Hicbir kamera/video acilamadi.")
        return 1
    log.info(f"Geri sarma: {len(kameralar)} kamera x {sure:.0f} sn, JPEG kalite "
             f"{gs_ayar.get('jpeg_kalitesi', 80)}, olcek {gs_ayar.get('olcek', 1.0)} -> tahmini bellek "
             f"~{toplam_mb:.0f} MB (goruntuye gore degisir; ekranda gercek deger yazar)")
    for ad in gerekli:
        kameralar[ad].start()
        iscilar[ad].start()
        kayitcilar[ad].start()

    hakemler = []
    if tek:
        os.makedirs(a.kalibrasyon, exist_ok=True)
        for c in ayar["cizgiler"]:
            ad = c["kamera"]
            hakemler.append(CizgiHakemi(c["ad"], c["cizgi"], kameralar[ad], iscilar[ad], modeller[ad],
                                        ayar.get("hesap", {}), ayar.get("takip", {}),
                                        os.path.join(a.kalibrasyon, f"{ad}_boyut.json")))
    else:
        for y in ayar["yarilar"]:
            a_, b_ = y["kameralar"]
            hakemler.append(Yari(y["ad"], kameralar[a_], kameralar[b_], iscilar[a_], iscilar[b_],
                                 modeller[a_], modeller[b_], ayar.get("hesap", {}), ayar.get("takip", {})))

    unity = UnityGonderici(ayar["unity"]["adres"], ayar["unity"]["port"])
    os.makedirs(klasor, exist_ok=True)
    hesap = HesapIsci(hakemler, ayar.get("karar", {}), ayar_tekrar, unity, halkalar)
    hesap.start()
    gosterim = ayar.get("gosterim", True) and not a.ekransiz
    ekran = Ekran(kameralar, iscilar, hakemler, modeller, halkalar, hesap,
                  ayar.get("ekran", {}).get("panel_genisligi", 800)) if gosterim else None
    bitis_bekleme = None
    log.info("Sistem calisiyor. Cikmak icin goruntu penceresinde Q'ya basin (veya Ctrl+C).")

    try:
        while True:
            if gosterim:
                try:
                    cv2.imshow(PENCERE, ekran.ciz())
                    tus = cv2.waitKeyEx(15)
                    if tus != -1 and ekran.gs.tus(tus) == "cikis":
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
                    bitis_bekleme = time.time() + 1.5     # son temaslar icin biraz daha hesapla
                elif time.time() > bitis_bekleme:
                    break
    except KeyboardInterrupt:
        pass
    hesap.calisiyor = False
    hesap.join(timeout=5)
    for k in kameralar.values():
        k.durdur()
    for i in list(iscilar.values()) + list(kayitcilar.values()):
        i.calisiyor = False
    for is_ in hesap.isler:           # tekrar videolarinin yazilmasini bekle
        is_.join(timeout=15)
    if gosterim:
        cv2.destroyAllWindows()
    for ad, i in iscilar.items():
        if i.atlanan:
            log.info(f"{ad}: tespit yetisemedigi icin {i.atlanan} kare atlandi (bilgisayar yavas).")
    for ad, k in kayitcilar.items():
        if k.kacan:
            log.info(f"{ad}: geri sarma kaydina yetisilemeyen {k.kacan} kare.")
    log.info(f"=== Program kapandi. {hesap.olay_no} karar verildi. ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
