"""Kamerasiz demo (iki telefon, dip cizgiler).

Sanal bir sahada birkac atis uretir (A ve B dip cizgilerine yakin dusen
toplar), bunlari iki sanal telefondan cekilmis gibi video dosyasina yazar,
sonra ana programi bu videolarla calistirir. Telefonlar onerilen yerde:
dip cizginin uzantisinda, yan cizginin 4 m disinda, 2 m yukseklikte.
Konsolda IN/OUT kararlarini, 'demo/kayit' klasorunde tekrar videolarini
gorursunuz. Ekranli calisirken SPACE ile durdurup oklarla geri sarabilirsiniz.

Dip cizgilerin yakininda hareket eden sanal oyuncular da vardir (govde,
kafa, eller, ayaklar): sistem bunlara ragmen topu bulmalidir. Ekranda ince
gri daireler tum adaylari, kalin sari daire topu gosterir.

Kullanim:  python demo.py              (veya demo.bat)
           python demo.py --oyuncu 0   (oyuncusuz)
           python demo.py --ekransiz   (pencere acmadan)
           python demo.py --cozunurluk 1280x720
"""
import argparse
import json
import os
import subprocess
import sys

import cv2
import numpy as np

from hakem import saha
from hakem.saha import DIP_CIZGILERI
from hakem.yerlesim import onerilen_bakis
from test_simulasyon import dip_atisi, gurultulu_kalibrasyon

KLASOR = "demo"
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


TEN = (120, 160, 215)        # BGR
FORMA = (50, 50, 170)
AYAKKABI = (235, 235, 235)


def oyuncular_uret(rng, n):
    """Sahada gezinen, ziplayan, kollarini sallayan sanal oyuncular.

    Donus: fonksiyon(t) -> [(X, yaricap_m, renk, dikey_uzama)]"""
    oyuncular = []
    for _ in range(n):
        y0 = rng.uniform(1.0, 4.0)                    # dip cizgilerin yakininda
        merkez = np.array([rng.uniform(1.5, 7.5), y0 if rng.random() < 0.5 else saha.UZUNLUK - y0])
        genlik = rng.uniform(0.3, 1.0, 2)
        frekans = rng.uniform(0.08, 0.25, 2)
        faz = rng.uniform(0, 2 * np.pi, 2)
        zipla = (rng.uniform(3, 7), rng.uniform(0, 3))          # her kac sn'de bir, ilk an
        eller = [(rng.normal(0, 1, 3), rng.uniform(0.8, 2.0), rng.uniform(0, 6)) for _ in range(2)]
        oyuncular.append((merkez, genlik, frekans, faz, zipla, eller))

    def nesneler(t):
        sonuc = []
        for merkez, genlik, frekans, faz, (aralik, ilk), eller in oyuncular:
            b = merkez + genlik * np.sin(2 * np.pi * frekans * t + faz)
            tz = (t - ilk) % aralik
            dz = max(0.0, 3.0 * tz - 0.5 * 9.81 * tz * tz) if t > ilk else 0.0
            kafa = np.array([b[0], b[1], 1.75 + dz])
            sonuc.append((kafa - [0, 0, 0.55], 0.24, FORMA, 1.6))           # govde
            sonuc.append((kafa, 0.10, TEN, 1.15))                          # kafa
            for k, (yon, f, fz) in enumerate(eller):
                yon = yon / np.linalg.norm(yon)
                el = kafa + [0.32 if k else -0.32, 0, -0.45] + 0.3 * np.sin(2 * np.pi * f * t + fz) * yon
                sonuc.append((el, 0.05, TEN, 1.0))
            adim = 2 * np.pi * 1.5 * t
            for k in (0, 1):
                kaldir = 0.12 * max(0.0, np.sin(adim + k * np.pi))
                sonuc.append((np.array([b[0] + (0.15 if k else -0.15), b[1], 0.06 + kaldir + dz]),
                              0.07, AYAKKABI, 0.6))
        return sonuc
    return nesneler


def nesne_ciz(img, kam, X, yaricap, renk, uzama):
    Xc = kam.R @ np.asarray(X).reshape(3, 1) + kam.tvec
    if Xc[2, 0] <= 0.2:
        return
    u, v = kam.projeksiyon(X)[0]
    r = kam.K[0, 0] * yaricap / Xc[2, 0]
    if -3 * r < u < img.shape[1] + 3 * r and -3 * r < v < img.shape[0] + 3 * r:
        cv2.ellipse(img, (int(round(u)), int(round(v))), (max(2, int(r)), max(2, int(r * uzama))),
                    0, 0, 360, renk, -1, cv2.LINE_AA)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--atis", type=int, default=20)
    ap.add_argument("--tohum", type=int, default=7)
    ap.add_argument("--sadece-uret", action="store_true")
    ap.add_argument("--ekransiz", action="store_true")
    ap.add_argument("--cozunurluk", default="1920x1080", help="ornek: 1920x1080, 1280x720")
    ap.add_argument("--oyuncu", type=int, default=4, help="dip cizgiler yakinindaki sanal oyuncu sayisi")
    a = ap.parse_args()
    BOYUT = tuple(int(v) for v in a.cozunurluk.lower().split("x"))
    rng = np.random.default_rng(a.tohum)
    os.makedirs(os.path.join(KLASOR, "kalibrasyon"), exist_ok=True)
    for alt in ("kalibrasyon", "kayit"):                       # eski demo ciktilarini sil
        yol = os.path.join(KLASOR, alt)
        if os.path.isdir(yol):
            for f in os.listdir(yol):
                if os.path.isfile(os.path.join(yol, f)):
                    os.remove(os.path.join(yol, f))

    # Telefonlar: kam1 A dip cizgisi (x=-4, y=0, z=2), kam2 B dip cizgisi (x=-4, y=18, z=2)
    cizgiler = {"kam1": "A_dip_cizgi", "kam2": "B_dip_cizgi"}
    kameralar = {}
    for ad, c in cizgiler.items():
        kameralar[ad] = onerilen_bakis(c, 4.0, 2.0, BOYUT)[0]
        # Kalibrasyon: gorunen noktalara 1 piksel hatali tiklama (gercekteki gibi)
        model, n, _ = gurultulu_kalibrasyon(kameralar[ad], c, rng)
        model.kaydet(os.path.join(KLASOR, "kalibrasyon", f"{ad}.json"))
        print(f"{ad} ({c}): {n} kalibrasyon noktasi, kamera konumu hatasi "
              f"{np.linalg.norm(model.konum - kameralar[ad].konum)*100:.0f} cm")
    faz = {"kam1": 0.0, "kam2": rng.uniform(0.005, 0.03)}     # telefonlar ayni anda cekmiyor

    # Atislari arka arkaya diz: her atis arasinda 1 sn bosluk. Cogu cizgiye
    # yakin (+/- 25 cm), bazilari cizgiden uzak (karar verilmemeli).
    olaylar, parcalar, t_bas = [], [], 1.5
    for i in range(a.atis):
        c = cizgiler["kam1" if i % 2 == 0 else "kam2"]
        tur = "uzak" if rng.random() < 0.2 else "yakin"
        ts, ps, temas, _ = dip_atisi(rng, c, tur, sapma_std=0.25)
        if temas is None:
            continue
        ts = ts[ts <= temas[0] + 0.6]
        ps = ps[:len(ts)]
        parcalar.append((t_bas, ts, ps))
        cz = DIP_CIZGILERI[c]
        marj = cz["ic_yon"] * (temas[1][1] - cz["y"]) + 0.035
        olaylar.append({"zaman": t_bas + temas[0], "cizgi": c, "xy": temas[1].round(4).tolist(),
                        "karar": ("IN" if marj > 0 else "OUT") if tur == "yakin" else "(uzak)",
                        "cizgiye_mesafe_cm": round(-marj * 100, 1)})
        t_bas += ts[-1] + 1.0
    sure = t_bas + 0.5
    oyuncular = oyuncular_uret(np.random.default_rng(a.tohum + 100), a.oyuncu) if a.oyuncu else None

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
            cizilecek = []        # (uzaklik, cizim) - uzaktakiler once cizilir
            for t0, ts, ps in parcalar:
                if t0 <= t <= t0 + ts[-1]:
                    p = np.array([np.interp(t - t0, ts, ps[:, i]) for i in range(3)])
                    cizilecek.append((np.linalg.norm(p - kam.konum), lambda p=p: top_ciz(img, kam, p)))
            if oyuncular is not None:
                for X, r, renk, uzama in oyuncular(t):
                    cizilecek.append((np.linalg.norm(X - kam.konum),
                                      lambda X=X, r=r, renk=renk, u=uzama: nesne_ciz(img, kam, X, r, renk, u)))
            for _, ciz in sorted(cizilecek, key=lambda c: -c[0]):
                ciz()
            img = cv2.add(img, rng.integers(0, 6, img.shape, dtype=np.uint8))   # sensor gurultusu
            vw.write(img)
            n += 1
        vw.release()
        yollar[ad] = yol
    print("Gercek temas noktalari (videonun basindan itibaren):")
    for i, o in enumerate(olaylar, 1):
        print(f"  {i}. atis  t={o['zaman']:.2f} s  {o['cizgi']:12s} {o['karar']:7s} "
              f"cizgiye {o['cizgiye_mesafe_cm']:+.1f} cm  x={o['xy'][0]:.3f} y={o['xy'][1]:.3f}")
    with open(os.path.join(KLASOR, "gercek_temaslar.json"), "w", encoding="utf-8") as f:
        json.dump(olaylar, f, ensure_ascii=False, indent=2)

    ayar = json.load(open("ayarlar.json", encoding="utf-8"))
    ayar["kameralar"] = {ad: {"kaynak": yollar[ad], "yatay_gorus_acisi": 70} for ad in kameralar}
    ayar["cizgiler"] = [{"ad": "A_dip", "kamera": "kam1", "cizgi": "A_dip_cizgi"},
                        {"ad": "B_dip", "kamera": "kam2", "cizgi": "B_dip_cizgi"}]
    ayar.pop("yarilar", None)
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
