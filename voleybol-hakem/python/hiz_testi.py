"""Hiz testi: bu bilgisayar iki telefonu (veya ayarlardaki kameralari) ayni
anda isleyebilir mi? Geri sarma kaydi (JPEG) icin ne kadar islemci ve bellek
gerekir?

Kamera gerekmez. ayarlar.json'daki her kamera icin, o kameranin
cozunurlugunde ve onerilen telefon yerinden bakan sanal goruntuler uretir
(top + dip cizgi yakininda oyuncular) ve gercek sistemdeki gibi her kamera
icin ayri is parcaciklariyla ayni anda isler:
  - kare alma (JPEG cozme; DroidCam goruntusunu almaya benzer yuk)
  - top arama (tespit)
  - geri sarma kaydi (her kare JPEG'e sikistirilir)
  - ekran (iki goruntunun kucultulup yan yana konmasi)
Sonra tek kamera takip + temas hesabinin suresini olcer ve toplam islemci
yukunu, 2 dakikalik geri sarmanin bellek ihtiyacini ve oneriyi yazar.

Kullanim:  python hiz_testi.py              (veya hiz_testi.bat)
           python hiz_testi.py --sure 20     (daha uzun olcum)
"""
import argparse
import collections
import json
import os
import threading
import time

import cv2
import numpy as np

import demo
from hakem.geri_sarma import KareHalkasi, bellek_tahmini_mb
from hakem.saha import DIP_CIZGILERI
from hakem.takip2b import KameraTakip
from hakem.tek_kamera import BoyutOgrenici, TekKamera, temas_ara
from hakem.tespit import TopTespit
from hakem.yerlesim import onerilen_bakis


def kameralar_ve_cizgiler(ayar):
    if "cizgiler" in ayar:
        return [(c["kamera"], c["cizgi"]) for c in ayar["cizgiler"]]
    adlar = sorted({k for y in ayar["yarilar"] for k in y["kameralar"]})
    return [(ad, "A_dip_cizgi" if i % 2 == 0 else "B_dip_cizgi") for i, ad in enumerate(adlar)]


def kareleri_hazirla(cizgi, w, h, n=90):
    """Telefonun gozunden sanal kareler (JPEG): zemin + top + oyuncular."""
    kam = onerilen_bakis(cizgi, 4.0, 2.0, (w, h))[0]
    zemin = demo.zemin_ciz(kam)
    rng = np.random.default_rng(0)
    oyuncular = demo.oyuncular_uret(np.random.default_rng(1), 4)
    y0 = DIP_CIZGILERI[cizgi]["y"]
    ic = DIP_CIZGILERI[cizgi]["ic_yon"]
    jpgler = []
    for i in range(n):
        t = i / 30.0
        k = zemin.copy()
        for X, r, renk, uzama in oyuncular(t):
            demo.nesne_ciz(k, kam, X, r, renk, uzama)
        s = (i % 45) / 45.0
        demo.top_ciz(k, kam, (1 + 7 * s, y0 + ic * (6 - 6 * s), 0.2 + 2.5 * abs(np.sin(3 * s))))
        k = cv2.add(k, rng.integers(0, 10, k.shape, dtype=np.uint8))
        jpgler.append(cv2.imencode(".jpg", k, [cv2.IMWRITE_JPEG_QUALITY, 90])[1])
    return jpgler


class SanalKamera(threading.Thread):
    """Kareleri fps hizinda 'alir' (JPEG cozer) ve tampona koyar."""

    def __init__(self, ad, jpgler, fps, bitis):
        super().__init__(daemon=True)
        self.ad, self.jpgler, self.fps, self.bitis = ad, jpgler, fps, bitis
        self.tampon = collections.deque(maxlen=60)
        self.kosul = threading.Condition()
        self.n = 0
        self.ms = []

    def run(self):
        sonraki = time.perf_counter()
        while time.perf_counter() < self.bitis:
            bas = time.perf_counter()
            kare = cv2.imdecode(self.jpgler[self.n % len(self.jpgler)], cv2.IMREAD_COLOR)
            self.ms.append((time.perf_counter() - bas) * 1000)
            self.n += 1
            with self.kosul:
                self.tampon.append((time.time(), self.n, kare))
                self.kosul.notify_all()
            sonraki += 1.0 / self.fps
            bekle = sonraki - time.perf_counter()
            if bekle > 0:
                time.sleep(bekle)
            else:
                sonraki = time.perf_counter()


def tespit_isi(kam, ayar, sonuc):
    t = TopTespit(ayar)
    son, n, atlanan, ms = 0, 0, 0, []
    while time.perf_counter() < kam.bitis:
        with kam.kosul:
            kam.kosul.wait(0.2)
        yeni = [x for x in list(kam.tampon) if x[1] > son]
        if len(yeni) > 20:
            atlanan += len(yeni) - 20
            yeni = yeni[-20:]
        for _, no, kare in yeni:
            bas = time.perf_counter()
            t.isle(kare)
            ms.append((time.perf_counter() - bas) * 1000)
            son = no
            n += 1
    sonuc["tespit"] = (n, atlanan, float(np.mean(ms)) if ms else 0.0)


def kayit_isi(kam, halka, sonuc):
    son, kacan = 0, 0
    while time.perf_counter() < kam.bitis:
        with kam.kosul:
            kam.kosul.wait(0.2)
        yeni = [x for x in list(kam.tampon) if x[1] > son]
        if yeni and son and yeni[0][1] > son + 1:
            kacan += yeni[0][1] - son - 1
        for t, no, kare in yeni:
            halka.ekle(t, no, kare)
            son = no
    sonuc["kayit"] = (len(halka), kacan, halka.kodlama_ms, halka.bayt / max(1, len(halka)))


def ekran_isi(kameralar, bitis, sonuc, genislik=800):
    n, ms = 0, []
    while time.perf_counter() < bitis:
        bas = time.perf_counter()
        paneller = []
        for k in kameralar:
            if k.tampon:
                kare = k.tampon[-1][2]
                o = genislik / kare.shape[1]
                paneller.append(cv2.resize(kare, (genislik, int(kare.shape[0] * o)),
                                           interpolation=cv2.INTER_AREA))
        if paneller:
            h = min(p.shape[0] for p in paneller)
            np.hstack([p[:h] for p in paneller])
        ms.append((time.perf_counter() - bas) * 1000)
        n += 1
        time.sleep(max(0.0, 0.033 - (time.perf_counter() - bas)))
    sonuc["ekran"] = float(np.mean(ms)) if ms else 0.0


def hesap_suresi(boyut):
    """Tek kamera takip (kare basina) ve temas hesabi (temas basina) suresi."""
    import test_simulasyon as ts
    rng = np.random.default_rng(4)
    cizgi = "A_dip_cizgi"
    gercek = onerilen_bakis(cizgi, 4.0, 2.0, boyut)[0]
    model = ts.gurultulu_kalibrasyon(gercek, cizgi, rng)[0]
    cz = DIP_CIZGILERI[cizgi]
    takip_s, kare_n, temas_s, temas_n = 0.0, 0, 0.0, 0
    for _ in range(6):
        t_, p_, temas, _ = ts.dip_atisi(rng, cizgi, "yakin")
        if temas is None:
            continue
        kareler = ts.kare_adaylari(gercek, t_, p_, ts.cizgi_oyunculari(rng, cizgi), rng, "wifi")
        tk = KameraTakip(model, cz["y"], cz["ic_yon"], {})
        bas = time.perf_counter()
        for t, no, a in kareler:
            tk.kare_ekle(t, a, no)
        kare_n += tk.isle()
        takip_s += time.perf_counter() - bas
        bas = time.perf_counter()
        r = temas_ara(TekKamera(model), tk.secilen(), dict(cz, ad=cizgi), ogrenici=BoyutOgrenici())
        temas_s += time.perf_counter() - bas
        temas_n += max(1, len(r))
    return 1000 * takip_s / max(1, kare_n), 1000 * temas_s / max(1, temas_n)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sure", type=float, default=15.0, help="olcum suresi (sn)")
    ap.add_argument("--ayarlar", default="ayarlar.json")
    ap.add_argument("--kayitsiz", action="store_true", help="geri sarma kaydi olmadan olc (karsilastirma)")
    a = ap.parse_args()
    with open(a.ayarlar, encoding="utf-8") as f:
        ayar = json.load(f)
    gs = ayar.get("geri_sarma", {})
    sure_gs = float(gs.get("sure_sn", 120))
    kalite, olcek = int(gs.get("jpeg_kalitesi", 80)), float(gs.get("olcek", 1.0))
    liste = kameralar_ve_cizgiler(ayar)
    cekirdek = os.cpu_count() or 1
    print(f"Islemci cekirdek sayisi: {cekirdek}")
    print("Sanal telefon goruntuleri hazirlaniyor...")
    veriler = {}
    for ad, cizgi in liste:
        k = ayar["kameralar"][ad]
        w, h, fps = k.get("genislik", 1920), k.get("yukseklik", 1080), k.get("fps", 30)
        veriler[ad] = (kareleri_hazirla(cizgi, w, h), w, h, fps)

    print(f"{len(liste)} kamera ayni anda {a.sure:.0f} saniye isleniyor "
          f"(kare alma + top arama + geri sarma kaydi + ekran)...\n")
    bitis = time.perf_counter() + a.sure
    kameralar, sonuclar, isler = [], {}, []
    for ad, (jpgler, w, h, fps) in veriler.items():
        kam = SanalKamera(ad, jpgler, fps, bitis)
        kameralar.append(kam)
        sonuclar[ad] = {}
        halka = KareHalkasi(ad, sure_gs, kalite, olcek)
        isler += [kam,
                  threading.Thread(target=tespit_isi, args=(kam, ayar.get("tespit", {}), sonuclar[ad]),
                                   daemon=True)]
        if not a.kayitsiz:
            isler.append(threading.Thread(target=kayit_isi, args=(kam, halka, sonuclar[ad]), daemon=True))
    ekran_sonuc = {}
    isler.append(threading.Thread(target=ekran_isi, args=(kameralar, bitis, ekran_sonuc,
                                                          ayar.get("ekran", {}).get("panel_genisligi", 800)),
                                  daemon=True))
    cpu0, duvar0 = time.process_time(), time.perf_counter()
    for t in isler:
        t.start()
    for t in isler:
        t.join(timeout=a.sure + 10)
    cpu = time.process_time() - cpu0
    duvar = time.perf_counter() - duvar0
    olculen_yuk = cpu / duvar             # dolu cekirdek sayisi (tum is parcaciklari)

    yetersiz = []
    toplam_mb_olculen, toplam_mb_tahmin = 0.0, 0.0
    for ad, (_, w, h, fps) in veriler.items():
        s = sonuclar[ad]
        n, atlanan, tespit_ms = s.get("tespit", (0, 0, 0.0))
        nk, kacan, kod_ms, bayt_kare = s.get("kayit", (0, 0, 0.0, 0.0))
        kam = next(k for k in kameralar if k.ad == ad)
        alinan = kam.n / duvar
        islenen = n / duvar
        durum = "TAMAM" if islenen >= 0.95 * fps and atlanan == 0 else "YETERSIZ"
        if durum != "TAMAM" or kacan:
            yetersiz.append(ad)
        mb_olculen = bayt_kare * fps * sure_gs / 1e6
        mb_tahmin = bellek_tahmini_mb(w, h, fps, sure_gs, kalite, olcek)
        toplam_mb_olculen += mb_olculen
        toplam_mb_tahmin += mb_tahmin
        print(f"  {ad}  {w}x{h}  hedef {fps} fps -> alinan {alinan:5.1f}, top arama {islenen:5.1f} fps "
              f"(kare basina {tespit_ms:.1f} ms, atlanan {atlanan})  {durum}")
        print(f"        kare alma (JPEG cozme) {np.mean(kam.ms):.1f} ms, geri sarma JPEG kodlama "
              f"{kod_ms:.1f} ms/kare (kacan {kacan}), JPEG {bayt_kare/1000:.0f} KB/kare")
    print(f"  ekran (iki goruntuyu kucultup birlestirme): {ekran_sonuc.get('ekran', 0):.1f} ms/cizim")

    takip_ms, temas_ms = hesap_suresi((veriler[liste[0][0]][1], veriler[liste[0][0]][2]))
    n_kam = len(liste)
    fps0 = veriler[liste[0][0]][3]
    hesap_yuk = (takip_ms * fps0 * n_kam + temas_ms * n_kam / 3.0) / 1000.0   # ~3 sn'de bir temas
    print(f"\nTek kamera top takibi: kare basina {takip_ms:.2f} ms; temas + karar hesabi: "
          f"{temas_ms:.0f} ms (her temas adayinda bir kez)")
    toplam = olculen_yuk + hesap_yuk
    print(f"\nOlculen islemci yuku: {olculen_yuk:.2f} cekirdek (kare alma + top arama + JPEG + ekran)")
    print(f"Hesap (takip + temas) eklenince: yaklasik {toplam:.2f} cekirdek dolu "
          f"({cekirdek} cekirdekten, %{100 * toplam / cekirdek:.0f})")
    print("Not: DroidCam'in Windows programi da telefon goruntusunu cozmek icin ayrica islemci kullanir.")

    print(f"\nGeri sarma ({sure_gs:.0f} sn, JPEG kalite {kalite}, olcek {olcek}): bu sanal goruntulerle "
          f"~{toplam_mb_olculen:.0f} MB; gercek salon goruntusunde tahmini ~{toplam_mb_tahmin:.0f} MB "
          f"(gercek goruntu daha az sikisir). Program calisirken gercek deger ekranin sag ustunde yazar.")

    print()
    if not yetersiz:
        print("SONUC: Bu bilgisayar ayarlardaki kameralari anlik isleyebilir.")
        if toplam / cekirdek > 0.6:
            print("Uyari: islemci %60'tan fazla dolu. Unity de calisacagi icin zorlanabilir.")
            print("  Gerekirse (ayarlar.json): 'geri_sarma' -> 'olcek': 0.5 (kayit kucuk, kodlama hizlanir)")
            print("  veya telefonlari 1280x720 yapin (yeniden kalibrasyon gerekir).")
        else:
            print("Islemcide Unity ve diger programlar icin yeterli pay var.")
    else:
        print("SONUC: Bilgisayar yetismiyor: " + ", ".join(yetersiz))
        print("Oneriler (ayarlar.json), sirayla deneyin:")
        print("  1. 'geri_sarma' -> 'olcek': 0.5 (geri sarma kaydi yarim boyutta; yuk azalir).")
        print("  2. 'tespit' -> 'islem_olcegi': 0.4.")
        print("  3. Telefonlari 1280x720 yapin (DroidCam'de ve ayarlar.json'da; yeniden kalibrasyon).")
        print("  Degisiklikten sonra bu testi tekrar calistirin.")


if __name__ == "__main__":
    main()
