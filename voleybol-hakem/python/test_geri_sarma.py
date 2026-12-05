"""Geri sarma (2 dakikalik kayit) mantik testi. Ekran acmaz.

Iki sanal kameradan, farkli kare zamanlariyla (faz farki + zaman oynamasi +
kayip kare) kucuk kareler uretir, kare halkalarina ekler ve sunlari kontrol eder:
  - duraklatinca iki kamera ayni anda durur (en yeni ortak an)
  - sol / sag ok: ortak zaman cizgisinde tam bir kare geri / ileri (iki
    kameranin kare zamanlarinin birlesimi, sirasi bozulmadan)
  - her kamerada gosterilen kare o ana en yakin kare (esitlik)
  - sinirlarda durma (en eski / en yeni kareden oteye gidilmez)
  - duraklatilmisken kayit devam eder; en eski kareler silinince duraklatilan
    an en eski kareye kaydirilir
  - bellek hesabi (bayt) tutarli, sure siniri asilmiyor
  - tus kodlari (Windows / Linux ok tuslari, harf yedekleri)

Calistirma:  python test_geri_sarma.py
"""
import sys

import cv2
import numpy as np

from hakem.geri_sarma import (KAYIT_EK_YUKU, TUS_ASAGI, TUS_SAG, TUS_SOL, TUS_YUKARI, GeriSarma,
                              KareHalkasi, sure_yazisi)


def _kare(no, kam):
    k = np.full((72, 128, 3), 40, np.uint8)
    cv2.putText(k, f"{kam}{no}", (4, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
    return k


def _zamanlar(rng, t0, t1, faz, oynama, kayip):
    T = 1 / 30.0
    t = np.arange(t0 + faz, t1, T)
    t = t + rng.normal(0, oynama, len(t))
    t = np.sort(t[rng.random(len(t)) > kayip])
    return t


def main():
    rng = np.random.default_rng(3)
    hatalar = []

    def kontrol(kosul, yazi):
        if not kosul:
            hatalar.append(yazi)

    sure = 4.0
    halkalar = {"kam1": KareHalkasi("kam1", sure, 70), "kam2": KareHalkasi("kam2", sure, 70)}
    zaman = {"kam1": _zamanlar(rng, 0, 10, 0.000, 0.0005, 0.03),
             "kam2": _zamanlar(rng, 0, 10, 0.013, 0.0005, 0.05)}
    for ad, h in halkalar.items():
        for no, t in enumerate(zaman[ad]):
            h.ekle(t, no, _kare(no, ad))
    gs = GeriSarma(halkalar)

    # Sure siniri ve bellek hesabi
    for ad, h in halkalar.items():
        z = h.zamanlar()
        kontrol(z[-1] - z[0] <= sure + 1e-9, f"{ad}: halka {z[-1]-z[0]:.2f} sn tutuyor (sinir {sure})")
        kontrol(np.all(np.diff(z) > 0), f"{ad}: zamanlar sirali degil")
        toplam = sum(len(k[2]) + KAYIT_EK_YUKU for k in h._kayit)
        kontrol(toplam == h.bayt, f"{ad}: bellek hesabi tutarsiz ({toplam} != {h.bayt})")

    # Duraklat: en yeni ortak an
    gs.duraklat()
    alt, ust = gs.sinirlar()
    kontrol(abs(gs.t - min(h.son for h in halkalar.values())) < 1e-9, "duraklatma ani yanlis")

    # Sol ok: birlesik zaman cizgisinde azalan sirada, her adim tam bir kare
    birlesik = np.unique(np.concatenate([h.zamanlar() for h in halkalar.values()]))
    birlesik = birlesik[(birlesik >= alt) & (birlesik <= ust)]
    gorulen = [gs.t]
    for _ in range(len(birlesik) + 5):
        gs.tus(TUS_SOL[0])
        gorulen.append(gs.t)
        ks = gs.kareler(coz=False)
        for ad, (tk, no, _) in ks.items():
            z = halkalar[ad].zamanlar()
            kontrol(abs(tk - gs.t) <= np.min(np.abs(z - gs.t)) + 1e-9,
                    f"{ad}: gosterilen kare en yakin kare degil (t={gs.t:.3f})")
    beklenen = list(birlesik[::-1])
    tekil = [g for i, g in enumerate(gorulen) if i == 0 or g != gorulen[i - 1]]
    kontrol(np.allclose(tekil, beklenen), "sol ok sirasi birlesik zaman cizgisini izlemiyor")
    kontrol(abs(gs.t - alt) < 1e-9, "en eski karede durmadi")
    # Sag ok (Linux kodu) ile geri gel
    for _ in range(len(birlesik) + 5):
        gs.tus(TUS_SAG[1])
    kontrol(abs(gs.t - ust) < 1e-9, "en yeni karede durmadi")
    # 1 saniye atlama (harf yedegi ve Windows kodu)
    t0 = gs.t
    gs.tus(TUS_ASAGI[2])
    kontrol(abs((t0 - gs.t) - 1.0) < 0.04, f"1 sn geri atlama {t0 - gs.t:.3f} sn")
    gs.tus(TUS_YUKARI[0])
    kontrol(abs(gs.t - t0) < 0.04, "1 sn ileri atlama")

    # Duraklatilmisken kayit devam eder: en eski kareye kaydirma
    gs.atla(-10)
    eski_t = gs.t
    for ad, h in halkalar.items():
        n0 = len(zaman[ad])
        for no, t in enumerate(_zamanlar(rng, 10, 12.5, 0.005 if ad == "kam2" else 0, 0.0005, 0.03)):
            h.ekle(t, n0 + no, _kare(n0 + no, ad))
    gs.kareler(coz=False)
    kontrol(gs.t >= gs.sinirlar()[0] - 1e-9 and gs.t > eski_t,
            "eski kareler silinince duraklatilan an kaydirilmadi")
    kontrol(gs.durakli, "kayit eklenince duraklatma bozuldu")
    # Canliya don
    gs.tus(32)
    kontrol(not gs.durakli, "SPACE ile canliya donulmedi")
    # Tekrar videosu icin aralik
    h = halkalar["kam1"]
    ar = h.aralik(h.son - 1.0, h.son)
    kontrol(25 <= len(ar) <= 31 and ar[0][2] is not None and ar[0][2].shape == (72, 128, 3),
            f"aralik: {len(ar)} kare")
    kontrol(sure_yazisi(-37.42) == "-00:37.4", sure_yazisi(-37.42))

    mb = sum(h.bayt for h in halkalar.values()) / 1e6
    if hatalar:
        print("GERI SARMA TESTI: HATA")
        for h in hatalar:
            print("  -", h)
        return 1
    print(f"GERI SARMA TESTI: TAMAM ({len(birlesik)} ortak kare adimi, 2 kamera, "
          f"bellek {mb:.2f} MB / {sure:.0f} sn kucuk kare)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
