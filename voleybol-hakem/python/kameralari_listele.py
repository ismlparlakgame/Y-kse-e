"""Bilgisayara bagli kameralari bulur, numaralarini ve calisabildikleri
cozunurluk / fps degerlerini gosterir. Her kameradan bir ornek resim kaydeder
(kamera_0.jpg, kamera_1.jpg ...), boylece hangi numaranin hangi kamera
oldugunu gorebilirsiniz.
"""
import os
import time

import cv2

from hakem.kamera import kamera_ac

DENENECEK = [(1920, 1080), (1280, 720), (640, 480), (320, 240)]


def fps_olc(cap, sure=1.5):
    for _ in range(5):
        cap.read()
    n, t0 = 0, time.time()
    while time.time() - t0 < sure:
        ok, _ = cap.read()
        if ok:
            n += 1
    return n / (time.time() - t0)


def main():
    os.makedirs("kamera_ornekleri", exist_ok=True)
    bulunan = 0
    for i in range(8):
        cap, _ = kamera_ac(i, mjpeg=True)
        if not cap.isOpened() or not cap.read()[0]:
            cap.release()
            continue
        bulunan += 1
        print(f"\nKamera {i}:")
        cap.release()
        for w, h in DENENECEK:
            for fps_iste in (60, 30):
                cap, _ = kamera_ac(i, w, h, fps_iste, mjpeg=True)
                ok, kare = cap.read()
                if not ok:
                    cap.release()
                    continue
                gw, gh = kare.shape[1], kare.shape[0]
                if (gw, gh) != (w, h):
                    cap.release()
                    break
                olculen = fps_olc(cap)
                cap.release()
                print(f"  {gw}x{gh}  istenen {fps_iste} fps -> olculen {olculen:.1f} fps")
                if (w, h) == DENENECEK[0] or not os.path.exists(f"kamera_ornekleri/kamera_{i}.jpg"):
                    cv2.imwrite(f"kamera_ornekleri/kamera_{i}.jpg", kare)
                if olculen < fps_iste * 0.8:
                    continue
                break
    if not bulunan:
        print("Hic kamera bulunamadi. Kablolari ve suruculeri kontrol edin.")
    else:
        print("\nOrnek resimler 'kamera_ornekleri' klasorunde.")
        print("Olculen fps, odadaki isiga baglidir: karanlikta kameralar fps'i dusurur.")
        print("Bu numaralari ayarlar.json icindeki \"kaynak\" alanlarina yazin.")


if __name__ == "__main__":
    main()
