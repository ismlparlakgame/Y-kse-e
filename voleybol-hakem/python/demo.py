"""Kamerasiz demo.

Sanal bir sahada birkac atis uretir, bunlari iki sanal kameradan (A yarisi:
dip cizgi arkasi + file kosesi) cekilmis gibi video dosyasina yazar, sonra ana
programi bu videolarla calistirir. Ekranda topun takibini, konsolda IN/OUT
kararlarini, 'demo/kayit' klasorunde tekrar videolarini gorursunuz.

Kullanim:  python demo.py   (veya demo.bat)
"""
import argparse
import json
import os
import subprocess
import sys

import cv2
import numpy as np

from hakem import saha
from hakem.karar import karar_ver
from test_simulasyon import atis_uret, bakan_kamera, simule_et

KLASOR = "demo"
BOYUT = (1280, 720)
FPS = 30


def zemin_ciz(kam):
    """Saha zeminini ve cizgileri (5 cm genislikte) kameranin gozunden cizer."""
    w, h = kam.boyut
    img = np.full((h, w, 3), (60, 90, 150), np.uint8)              # salon zemini
    def poligon(koseler, renk):
        P = np.array(koseler, float)
        Xc = (kam.R @ P.T + kam.tvec).T
        if np.any(Xc[:, 2] <= 0.1):
            return
        cv2.fillPoly(img, [kam.projeksiyon(P).astype(np.int32)], renk, cv2.LINE_AA)

    def dikdortgen(x0, y0, x1, y1, renk, z=0.0, parca=0.5):
        # Kameranin arkasina uzanan parcalar atlanabilsin diye kucuk parcalara bol
        xs = np.arange(x0, x1, parca).tolist() + [x1]
        ys = np.arange(y0, y1, parca).tolist() + [y1]
        for i in range(len(xs) - 1):
            for j in range(len(ys) - 1):
                poligon([(xs[i], ys[j], z), (xs[i + 1], ys[j], z),
                         (xs[i + 1], ys[j + 1], z), (xs[i], ys[j + 1], z)], renk)

    dikdortgen(0, 0, 9, 18, (40, 120, 200))   # saha ici
    c = 0.05
    for x0, y0, x1, y1 in [(0, 0, 9, c), (0, 18 - c, 9, 18), (0, 0, c, 18), (9 - c, 0, 9, 18),
                           (0, 9 - c / 2, 9, 9 + c / 2), (0, 6 - c, 9, 6), (0, 12, 9, 12 + c)]:
        dikdortgen(x0, y0, x1, y1, (235, 235, 235))
    poligon([(0, 9, 1.43), (9, 9, 1.43), (9, 9, 2.43), (0, 9, 2.43)], (30, 30, 30))   # file
    return img


def top_ciz(img, kam, p):
    Xc = kam.R @ np.asarray(p).reshape(3, 1) + kam.tvec
    if Xc[2, 0] <= 0.2:
        return
    u, v = kam.projeksiyon(p)[0]
    r = kam.K[0, 0] * saha.TOP_YARICAP / Xc[2, 0]
    if -r < u < img.shape[1] + r and -r < v < img.shape[0] + r:
        cv2.circle(img, (int(round(u)), int(round(v))), max(2, int(round(r))), (40, 210, 240), -1, cv2.LINE_AA)
        cv2.ellipse(img, (int(round(u)), int(round(v))), (max(2, int(r)), max(1, int(r * 0.35))), 30,
                    0, 360, (160, 70, 20), -1, cv2.LINE_AA)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--atis", type=int, default=8)
    ap.add_argument("--tohum", type=int, default=7)
    ap.add_argument("--sadece-uret", action="store_true")
    ap.add_argument("--ekransiz", action="store_true")
    a = ap.parse_args()
    rng = np.random.default_rng(a.tohum)
    os.makedirs(os.path.join(KLASOR, "kalibrasyon"), exist_ok=True)

    kameralar = {
        "kam1": bakan_kamera((4.5, -5.0, 4.5), (4.5, 3.5, 0.0), BOYUT),
        "kam2": bakan_kamera((-3.0, 11.0, 4.0), (4.5, 4.0, 0.0), BOYUT),
    }
    faz = {"kam1": 0.0, "kam2": rng.uniform(0.005, 0.03)}     # kameralar ayni anda cekmiyor
    for ad, k in kameralar.items():
        k.kaydet(os.path.join(KLASOR, "kalibrasyon", f"{ad}.json"))

    # Atislari arka arkaya diz: her atis arasinda 1 sn bosluk
    olaylar, parcalar, t_bas = [], [], 1.0
    for _ in range(a.atis):
        p0, v0, spin = atis_uret(rng, sapma_std=0.25)
        ts, ps, temas = simule_et(p0, v0, spin, sure_sonra=0.6)
        if temas is None:
            continue
        parcalar.append((t_bas, ts, ps))
        gercek = karar_ver(temas[1], 0.0)
        olaylar.append({"zaman": t_bas + temas[0], "xy": temas[1].round(4).tolist(), **gercek})
        t_bas += ts[-1] + 1.0
    sure = t_bas + 0.5

    yollar = {}
    for ad, kam in kameralar.items():
        zemin = zemin_ciz(kam)
        yol = os.path.join(KLASOR, f"{ad}.mp4")
        vw = cv2.VideoWriter(yol, cv2.VideoWriter_fourcc(*"mp4v"), FPS, BOYUT)
        n = 0
        while True:
            t = faz[ad] + n / FPS
            if t > sure:
                break
            img = zemin.copy()
            for t0, ts, ps in parcalar:
                if t0 <= t <= t0 + ts[-1]:
                    p = np.array([np.interp(t - t0, ts, ps[:, i]) for i in range(3)])
                    top_ciz(img, kam, p)
            img = cv2.add(img, rng.integers(0, 6, img.shape, dtype=np.uint8))   # sensor gurultusu
            vw.write(img)
            n += 1
        vw.release()
        yollar[ad] = yol
    print("Gercek temas noktalari (videonun basindan itibaren):")
    for i, o in enumerate(olaylar, 1):
        print(f"  {i}. atis  t={o['zaman']:.2f} s  {o['karar']:3s}  {o['en_yakin_cizgi']}  "
              f"cizgiye {o['cizgiye_mesafe_cm']:+.1f} cm  x={o['xy'][0]:.3f} y={o['xy'][1]:.3f}")
    with open(os.path.join(KLASOR, "gercek_temaslar.json"), "w", encoding="utf-8") as f:
        json.dump(olaylar, f, ensure_ascii=False, indent=2)

    ayar = json.load(open("ayarlar.json", encoding="utf-8"))
    ayar["kameralar"] = {ad: {"kaynak": yollar[ad], "yatay_gorus_acisi": 70} for ad in kameralar}
    ayar["yarilar"] = [{"ad": "A", "kameralar": ["kam1", "kam2"]}]
    ayar["tekrar"]["klasor"] = os.path.join(KLASOR, "kayit")
    ayar["gosterim"] = not a.ekransiz
    with open(os.path.join(KLASOR, "ayarlar_demo.json"), "w", encoding="utf-8") as f:
        json.dump(ayar, f, ensure_ascii=False, indent=2)
    if a.sadece_uret:
        return 0
    print("\nSistem videolarla calistiriliyor...\n")
    return subprocess.call([sys.executable, "ana.py", "--ayarlar", os.path.join(KLASOR, "ayarlar_demo.json"),
                            "--kalibrasyon", os.path.join(KLASOR, "kalibrasyon")])


if __name__ == "__main__":
    raise SystemExit(main())
