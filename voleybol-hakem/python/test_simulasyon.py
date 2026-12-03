"""Kamerasiz dogruluk testi.

Sanal sahada iki sanal 30 fps kamera kurar (dip cizgi arkasi + file kosesi),
cizgilerin yakinina dusen yuzlerce atis uretir ve sistemin buldugu temas
noktasini gercegiyle karsilastirir. Gercege yakin olmasi icin:
  - kameralar ayni anda kare cekmez, saatleri arasinda fark vardir
  - piksel gurultusu ve kayip kareler vardir
  - kalibrasyon da gurultulu tiklamalarla yapilir
  - topun hava direnci ve donusu (topspin) vardir

Calistirma:  python test_simulasyon.py   (veya test.bat)
"""
import argparse
import math

import numpy as np

from hakem import saha
from hakem.kalibrasyon import KameraModeli, kalibre_et
from hakem.karar import karar_ver
from hakem.ucgenleme import eslestir_ve_ucgenle, ofset_tahmin_et
from hakem.yorunge import temas_adaylari, temas_hesapla

G = np.array([0, 0, -9.81])
SURTUNME = 0.036   # 1/m, voleybol topu icin yaklasik hava direnci katsayisi


def bakan_kamera(konum, hedef, boyut=(1920, 1080), yatay_aci=70.0):
    konum, hedef = np.array(konum, float), np.array(hedef, float)
    ileri = hedef - konum
    ileri /= np.linalg.norm(ileri)
    sag = np.cross(ileri, [0, 0, 1])
    sag /= np.linalg.norm(sag)
    asagi = np.cross(ileri, sag)
    R = np.vstack([sag, asagi, ileri])
    import cv2
    rvec = cv2.Rodrigues(R)[0]
    tvec = -R @ konum
    w, h = boyut
    f = (w / 2) / math.tan(math.radians(yatay_aci) / 2)
    K = [[f, 0, w / 2], [0, f, h / 2], [0, 0, 1]]
    return KameraModeli(K, np.zeros(5), rvec, tvec, boyut)


def gorunur(kam, X):
    uv = kam.projeksiyon(X)
    Xc = (kam.R @ np.asarray(X).reshape(-1, 3).T + kam.tvec).T
    w, h = kam.boyut
    ok = (Xc[:, 2] > 0) & (uv[:, 0] >= 0) & (uv[:, 0] < w) & (uv[:, 1] >= 0) & (uv[:, 1] < h)
    return uv, ok


def simule_et(p0, v0, topspin, dt=0.0005, sure_sonra=0.4):
    """Donus: zamanlar, konumlar, gercek temas (t, xy)."""
    p, v = np.array(p0, float), np.array(v0, float)
    ek = np.array([0, 0, -topspin])
    ts, ps = [0.0], [p.copy()]
    t, temas = 0.0, None
    while t < 4:
        a = G + ek - SURTUNME * np.linalg.norm(v) * v
        v = v + a * dt
        p = p + v * dt
        t += dt
        if temas is None and p[2] <= saha.TOP_YARICAP and v[2] < 0:
            temas = (t, p[:2].copy())
            v = np.array([v[0] * 0.75, v[1] * 0.75, -v[2] * 0.65])
            p[2] = saha.TOP_YARICAP
        ts.append(t)
        ps.append(p.copy())
        if temas is not None and t > temas[0] + sure_sonra:
            break
    return np.array(ts), np.array(ps), temas


def atis_uret(rng, sapma_std=0.12):
    """A yarisinda bir cizginin yakinina dusen bir atis."""
    tur = rng.choice(["sol", "sag", "dip"])
    sapma = rng.normal(0, sapma_std)
    if tur == "sol":
        hedef = np.array([sapma, rng.uniform(1, 8)])
    elif tur == "sag":
        hedef = np.array([9 - sapma, rng.uniform(1, 8)])
    else:
        hedef = np.array([rng.uniform(0.5, 8.5), sapma])
    p0 = np.array([rng.uniform(1, 8), rng.uniform(9.5, 13), rng.uniform(2.6, 3.4)])
    T = rng.uniform(0.45, 1.1)          # ucus suresi: smac ~0.5 s, plase ~1 s
    topspin = rng.uniform(0, 3)
    nisan = hedef.copy()
    for _ in range(6):                  # hava direnci ve donuse ragmen hedefe dusmesi icin
        d = np.append(nisan, saha.TOP_YARICAP) - p0
        v0 = (d - 0.5 * (G + [0, 0, -topspin]) * T ** 2) / T
        _, _, temas = simule_et(p0, v0, topspin)
        if temas is None:
            break
        nisan = nisan + (hedef - temas[1])
    return p0, v0, topspin


def kamera_ornekle(kam, ts, ps, rng, faz, gecikme, piksel_gurultu, kayip, fps=30):
    """Kameranin cektigi karelerdeki top konumu (zaman damgasi ile)."""
    kare_t = np.arange(faz, ts[-1], 1 / fps)
    X = np.array([np.interp(kare_t, ts, ps[:, i]) for i in range(3)]).T
    uv, ok = gorunur(kam, X)
    uv = uv + rng.normal(0, piksel_gurultu, uv.shape)
    ok &= rng.random(len(ok)) > kayip
    damga = kare_t + gecikme + rng.normal(0, 0.002, len(kare_t))
    return np.column_stack([damga, uv])[ok]


def gurultulu_kalibrasyon(gercek, rng, tiklama_hatasi=1.5):
    ref = saha.referans_noktalari(2.43)
    dunya = np.array(list(ref.values()))
    uv, ok = gorunur(gercek, dunya)
    uv = uv + rng.normal(0, tiklama_hatasi, uv.shape)
    return kalibre_et(dunya[ok], uv[ok], gercek.boyut, yatay_gorus_acisi_derece=72.0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--atis", type=int, default=300)
    ap.add_argument("--piksel", type=float, default=1.0, help="top tespitindeki piksel hatasi")
    ap.add_argument("--kayip", type=float, default=0.1, help="topun bulunamadigi kare orani")
    ap.add_argument("--tohum", type=int, default=1)
    a = ap.parse_args()
    rng = np.random.default_rng(a.tohum)

    gercekA = bakan_kamera((4.5, -5.0, 4.5), (4.5, 3.5, 0.0))     # dip cizgi arkasi
    gercekB = bakan_kamera((-3.0, 11.0, 4.0), (4.5, 4.0, 0.0))    # file kosesi (disarida)
    kamA = gurultulu_kalibrasyon(gercekA, rng)
    kamB = gurultulu_kalibrasyon(gercekB, rng)
    print(f"Kalibrasyon hatasi: A {kamA.hata_px:.2f} px, B {kamB.hata_px:.2f} px")
    print(f"Kamera konum hatasi: A {np.linalg.norm(kamA.konum - gercekA.konum)*100:.1f} cm, "
          f"B {np.linalg.norm(kamB.konum - gercekB.konum)*100:.1f} cm")

    hatalar, sigmalar, kararlar, ofset_hata = [], [], {"dogru": 0, "yanlis": 0, "kararsiz": 0}, []
    yanlislar = []
    gecikme_farki = 0.015
    for _ in range(a.atis):
        p0, v0, spin = atis_uret(rng)
        ts, ps, temas = simule_et(p0, v0, spin)
        if temas is None:
            continue
        tA = kamera_ornekle(gercekA, ts, ps, rng, rng.uniform(0, 1 / 30), 0.0, a.piksel, a.kayip)
        tB = kamera_ornekle(gercekB, ts, ps, rng, rng.uniform(0, 1 / 30), gecikme_farki,
                            a.piksel, a.kayip)
        ofset = ofset_tahmin_et(kamA, tA, kamB, tB)
        if ofset is None:
            continue
        ofset_hata.append(abs(ofset + gecikme_farki) * 1000)
        t, X, h = eslestir_ve_ucgenle(kamA, tA, kamB, tB, ofset)
        iyi = h < 6
        t, X = t[iyi], X[iyi]
        sekmeler = temas_adaylari(t, X)
        if not sekmeler:
            continue
        sonuc = temas_hesapla(t, X, sekmeler[0])
        if sonuc is None:
            continue
        hata = np.linalg.norm(sonuc["xy"] - temas[1])
        hatalar.append(hata)
        sigmalar.append(sonuc["sigma_m"])
        tahmin = karar_ver(sonuc["xy"], sonuc["sigma_m"])
        gercek = karar_ver(temas[1], 0.0)["karar"]
        if tahmin["karar"] == "KARARSIZ":
            kararlar["kararsiz"] += 1
        elif tahmin["karar"] == gercek:
            kararlar["dogru"] += 1
        else:
            kararlar["yanlis"] += 1
            yanlislar.append((karar_ver(temas[1], 0.0)["cizgiye_mesafe_cm"], tahmin))

    h = np.array(hatalar) * 100
    n = len(h)
    print(f"\nDegerlendirilen atis: {n}")
    print(f"Kamera saat farki tahmini hatasi: ortalama {np.mean(ofset_hata):.1f} ms")
    print(f"Temas noktasi hatasi: medyan {np.median(h):.1f} cm, ortalama {np.mean(h):.1f} cm, "
          f"%90'i {np.percentile(h, 90):.1f} cm'nin altinda, en kotu {h.max():.1f} cm")
    print(f"Sistemin kendi hesapladigi hata payi (ortalama 1 sigma): {np.mean(sigmalar)*100:.1f} cm")
    print(f"Kararlar: dogru {kararlar['dogru']}, yanlis {kararlar['yanlis']}, "
          f"kararsiz {kararlar['kararsiz']}  (dogruluk, karar verilenlerde: "
          f"%{100*kararlar['dogru']/max(1,kararlar['dogru']+kararlar['yanlis']):.1f})")
    for gercek_mesafe, t in yanlislar[:5]:
        print(f"  yanlis: gercek mesafe {gercek_mesafe} cm -> {t}")


if __name__ == "__main__":
    main()
