"""Hiz testi: bu bilgisayar 4 kamerayi ayni anda isleyebilir mi?

Kamera gerekmez. ayarlar.json'daki her kamera icin, o kameranin
cozunurlugunde sanal goruntuler uretir ve gercek sistemdeki gibi her kamera
icin ayri bir is parcacigiyla (MJPEG cozme + top arama) ayni anda isler.
Sonunda her kameranin saniyede kac kare isleyebildigini ve oneriyi yazar.

Kullanim:  python hiz_testi.py   (veya hiz_testi.bat)
"""
import json
import os
import threading
import time

import cv2
import numpy as np

import demo
from hakem.tespit import TopTespit
from hakem.yorunge import temas_adaylari, temas_hesapla
from test_simulasyon import (atis_uret, bakan_kamera, kamera_adaylari, kamera_ornekle,
                             oyuncular_uret, simule_et)
from hakem.takip import YariTakip
from hakem.ucgenleme import eslestir_ve_ucgenle

SURE = 10.0


def kareleri_hazirla(w, h, n=60):
    kam = bakan_kamera((4.5, -5.0, 4.5), (4.5, 3.5, 0.0), (w, h))
    zemin = demo.zemin_ciz(kam)
    rng = np.random.default_rng(0)
    jpgler = []
    for i in range(n):
        k = zemin.copy()
        demo.top_ciz(k, kam, (1 + 7 * i / n, 2 + 5 * i / n, 0.5 + 2 * abs(np.sin(i / 8))))
        k = cv2.add(k, rng.integers(0, 8, k.shape, dtype=np.uint8))
        jpgler.append(cv2.imencode(".jpg", k, [cv2.IMWRITE_JPEG_QUALITY, 85])[1])
    return jpgler


def isci(jpgler, tespit_ayar, sonuc, ad, fps_hedef, bitis):
    t = TopTespit(tespit_ayar)
    n, i = 0, 0
    aralik = 1.0 / fps_hedef
    sonraki = time.perf_counter()
    gecikme = []
    while time.perf_counter() < bitis:
        bas = time.perf_counter()
        kare = cv2.imdecode(jpgler[i % len(jpgler)], cv2.IMREAD_COLOR)
        t.isle(kare)
        gecikme.append(time.perf_counter() - bas)
        n += 1
        i += 1
        sonraki += aralik
        bekle = sonraki - time.perf_counter()
        if bekle > 0:
            time.sleep(bekle)
        else:
            sonraki = time.perf_counter()     # yetisemiyoruz: bekleme yok
    sonuc[ad] = (n, float(np.mean(gecikme)) * 1000)


def main():
    with open("ayarlar.json", encoding="utf-8") as f:
        ayar = json.load(f)
    kameralar = sorted({k for y in ayar["yarilar"] for k in y["kameralar"]})
    print(f"Islemci cekirdek sayisi: {os.cpu_count()}")
    print("Sanal goruntuler hazirlaniyor...")
    veriler = {}
    for ad in kameralar:
        k = ayar["kameralar"][ad]
        w, h, fps = k.get("genislik", 1280), k.get("yukseklik", 720), k.get("fps", 30)
        veriler[ad] = (kareleri_hazirla(w, h), w, h, fps)

    print(f"{len(kameralar)} kamera ayni anda {SURE:.0f} saniye isleniyor...\n")
    sonuc = {}
    bitis = time.perf_counter() + SURE
    isler = [threading.Thread(target=isci, args=(v[0], ayar.get("tespit", {}), sonuc, ad, v[3], bitis))
             for ad, v in veriler.items()]
    for t in isler:
        t.start()
    for t in isler:
        t.join()

    yetersiz = []
    for ad in kameralar:
        n, ms = sonuc[ad]
        _, w, h, fps = veriler[ad]
        olculen = n / SURE
        durum = "TAMAM" if olculen >= fps * 0.95 else "YETERSIZ"
        if durum != "TAMAM":
            yetersiz.append(ad)
        print(f"  {ad}  {w}x{h}  hedef {fps} fps -> islenen {olculen:5.1f} fps  "
              f"(kare basina {ms:.1f} ms)  {durum}")

    # Top takibi (iki kamera uyumu + 3B takip), oyuncularin kafa/el/ayaklari varken
    rng = np.random.default_rng(5)
    gA = bakan_kamera((4.5, -5, 4.5), (4.5, 3.5, 0))
    gB = bakan_kamera((-3, 11, 4), (4.5, 4, 0))
    takip_sure, kare_sayisi = 0.0, 0
    for _ in range(6):
        p0, v0, s_ = atis_uret(rng)
        ts, ps, _ = simule_et(p0, v0, s_)
        nes = oyuncular_uret(rng)
        kA = kamera_adaylari(gA, ts, ps, nes, rng, 0.0, 0.0, 1.0, 0.1)
        kB = kamera_adaylari(gB, ts, ps, nes, rng, 0.012, 0.0, 1.0, 0.1)
        yt = YariTakip(gA, gB, {})
        yt.ofset_ayarla(0.0, True)
        for t, a in kB:
            yt.kare_ekle(1, t, np.column_stack([a[:, :3], 0.5 + 0.5 * np.clip((a[:, 3] - 0.55) / 0.45, 0, 1)]))
        for t, a in kA:
            yt.kare_ekle(0, t, np.column_stack([a[:, :3], 0.5 + 0.5 * np.clip((a[:, 3] - 0.55) / 0.45, 0, 1)]))
        bas = time.perf_counter()
        kare_sayisi += yt.isle()
        takip_sure += time.perf_counter() - bas
    takip_ms = 1000 * takip_sure / max(1, kare_sayisi)
    yari_sayisi = len(ayar["yarilar"])
    print(f"\nTop takibi (iki kamera uyumu + 3B takip): kare basina {takip_ms:.1f} ms, "
          f"{yari_sayisi} yari icin")

    yuk = sum(sonuc[ad][1] * veriler[ad][3] for ad in kameralar) / 1000.0
    yuk += takip_ms * 30 * yari_sayisi / 1000.0
    cekirdek = os.cpu_count() or 1
    print(f"\nToplam yuk: yaklasik {yuk:.1f} cekirdek dolu ({cekirdek} cekirdekten, %{100*yuk/cekirdek:.0f})")

    # 3B hesap ve karar suresi
    rng = np.random.default_rng(3)
    gA = bakan_kamera((4.5, -5, 4.5), (4.5, 3.5, 0))
    gB = bakan_kamera((-3, 11, 4), (4.5, 4, 0))
    sureler = []
    while len(sureler) < 5:
        p0, v0, s = atis_uret(rng)
        ts, ps, _ = simule_et(p0, v0, s)
        tA = kamera_ornekle(gA, ts, ps, rng, 0, 0, 1, 0.1)
        tB = kamera_ornekle(gB, ts, ps, rng, 0.01, 0, 1, 0.1)
        bas = time.perf_counter()
        t, X, _ = eslestir_ve_ucgenle(gA, tA, gB, tB, 0)
        c = temas_adaylari(t, X)
        if c and temas_hesapla(t, X, c[0]) is not None:
            sureler.append(time.perf_counter() - bas)
    print(f"\n3B hesap + karar suresi: {np.mean(sureler)*1000:.0f} ms (her sekmede bir kez)")

    print()
    if not yetersiz:
        print("SONUC: Bu bilgisayar ayarlardaki kameralari anlik isleyebilir.")
        if yuk / cekirdek > 0.6:
            print("Uyari: islemci %60'tan fazla dolu. Canli ekran (gosterim) ve Unity de")
            print("       calisacagi icin zorlanabilir. Dip kameralarini 1280x720 yapmayi veya")
            print("       'gosterim': false yapmayi dusunun.")
        else:
            print("Islemcide canli ekran ve Unity icin yeterli pay var.")
    else:
        print("SONUC: Bilgisayar yetismiyor: " + ", ".join(yetersiz))
        print("Oneriler (ayarlar.json):")
        print("  1. Dip cizgi arkasi kameralarini 1280x720 yapin (yuk neredeyse yariya iner).")
        print("  2. 'tespit' -> 'islem_olcegi' degerini 0.4 yapin.")
        print("  3. 'gosterim': false yapin.")
        print("  Degisiklikten sonra bu testi tekrar calistirin.")


if __name__ == "__main__":
    main()
