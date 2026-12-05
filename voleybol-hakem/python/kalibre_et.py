"""Kalibrasyon araci.

Her kamera (telefon) icin bir goruntu alinir. Ekranda adi yazan saha
noktasina tiklanir. Gorunmeyen noktalar atlanir (N). Dip cizgi telefonunda
noktalar su sirayla sorulur: o dip cizginin iki kosesi, hucum cizgisi
uclari, orta cizgi uclari, file agi alt kenari, file ust bandi, anten uclari
(hep yan cizginin tam ustunde), karsi hucum cizgisi uclari ve ayarlar.json'daki
"ek_kalibrasyon_noktalari". En az 6 nokta gerekir; yerdeki noktalarin yaninda
file / anten gibi YUKSEKTEKI noktalar da tiklanirsa sonuc daha iyi olur.

Sonunda sahanin cizgileri hesaplanan kamera modeliyle goruntunun uzerine
cizilir (karar verilen dip cizgi kirmizi): cizgiler gercek cizgilerle
ortusuyorsa kalibrasyon dogrudur. Telefonun dip cizginin dikey duzleminden
(cizginin uzantisindan) ne kadar saptigi da yazilir.

Kullanim:
  python kalibre_et.py              (tum kameralar)
  python kalibre_et.py kam2         (sadece kam2)
  python kalibre_et.py kam2 --resim kalibrasyon/kam2.jpg   (kayitli resimden)

Tuslar:
  Sol tik : noktayi isaretle
  N / Bosluk : bu nokta gorunmuyor, atla
  Z : son noktayi geri al
  Enter : bitir ve hesapla
  (sonucta) S: kaydet   R: bastan   Q: bu kamerayi gec
"""
import argparse
import json
import os
import sys

import cv2
import numpy as np

from hakem import saha
from hakem.kalibrasyon import kalibre_et
from hakem.kamera import tek_kare_al
from hakem.saha import DIP_CIZGILERI

KLASOR = "kalibrasyon"


def saha_cizgileri(file_h):
    W, L = saha.GENISLIK, saha.UZUNLUK
    return [
        [(0, 0, 0), (W, 0, 0)], [(0, L, 0), (W, L, 0)],
        [(0, 0, 0), (0, L, 0)], [(W, 0, 0), (W, L, 0)],
        [(0, 9, 0), (W, 9, 0)], [(0, 6, 0), (W, 6, 0)], [(0, 12, 0), (W, 12, 0)],
        [(0, 9, file_h), (W, 9, file_h)], [(0, 9, 0), (0, 9, file_h)], [(W, 9, 0), (W, 9, file_h)],
    ]


def _cizgi(k, model, a, b, renk, kalinlik=2):
    pts = np.linspace(a, b, 80)
    Xc = (model.R @ pts.T + model.tvec).T
    pts = pts[Xc[:, 2] > 0.1]
    if len(pts) < 2:
        return
    uv = model.projeksiyon(pts).astype(np.int32)
    cv2.polylines(k, [uv.reshape(-1, 1, 2)], False, renk, kalinlik, cv2.LINE_AA)


def cizgileri_ciz(kare, model, file_h, renk=(0, 255, 0), dip=None):
    k = kare.copy()
    for a, b in saha_cizgileri(file_h):
        _cizgi(k, model, a, b, renk)
    if dip is not None:              # karar verilen dip cizgi ve uzantisi
        y = DIP_CIZGILERI[dip]["y"]
        _cizgi(k, model, (-3, y, 0), (12, y, 0), (0, 0, 255), 1)
        _cizgi(k, model, (0, y, 0), (9, y, 0), (0, 0, 255), 2)
    return k


def duzlem_sapmasi(model, dip):
    """Kamera merkezinin dip cizginin dikey duzleminden uzakligi (m)."""
    return float(model.konum[1] - DIP_CIZGILERI[dip]["y"])


def buyutec(k, x, y, boyut=40, kat=4):
    h, w = k.shape[:2]
    x0, y0 = max(0, x - boyut), max(0, y - boyut)
    parca = k[y0:min(h, y + boyut), x0:min(w, x + boyut)]
    if parca.size == 0:
        return
    b = cv2.resize(parca, None, fx=kat, fy=kat, interpolation=cv2.INTER_NEAREST)
    bh, bw = b.shape[:2]
    cv2.line(b, (bw // 2, 0), (bw // 2, bh), (0, 0, 255), 1)
    cv2.line(b, (0, bh // 2), (bw, bh // 2), (0, 0, 255), 1)
    k[0:bh, w - bw:w] = b


def kamerayi_kalibre_et(ad, kare, ayar_kam, file_h, dip=None, ek=None):
    ref = saha.cizgi_noktalari(dip, file_h, ek) if dip else saha.referans_noktalari(file_h, ek)
    adlar = list(ref)
    pencere = f"Kalibrasyon - {ad}"
    cv2.namedWindow(pencere, cv2.WINDOW_NORMAL)
    durum = {"fare": (0, 0), "tik": None}

    def fare(olay, x, y, *_):
        durum["fare"] = (x, y)
        if olay == cv2.EVENT_LBUTTONDOWN:
            durum["tik"] = (x, y)

    cv2.setMouseCallback(pencere, fare)
    while True:
        secilen = {}          # ad -> (u, v)
        sira = 0
        while sira < len(adlar):
            k = kare.copy()
            for n, (u, v) in secilen.items():
                cv2.circle(k, (int(u), int(v)), 6, (0, 255, 0), 2)
                cv2.putText(k, n, (int(u) + 8, int(v) - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
            yazi = f"Tikla: {adlar[sira]}   (N: gorunmuyor, Z: geri al, Enter: bitir)  [{len(secilen)} nokta]"
            if dip:
                yazi = f"{dip}  " + yazi
            cv2.rectangle(k, (0, 0), (k.shape[1], 36), (0, 0, 0), -1)
            cv2.putText(k, yazi, (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
            buyutec(k, *durum["fare"])
            cv2.imshow(pencere, k)
            tus = cv2.waitKey(20) & 0xFF
            if durum["tik"] is not None:
                secilen[adlar[sira]] = durum["tik"]
                durum["tik"] = None
                sira += 1
            elif tus in (ord("n"), ord("N"), ord(" ")):
                sira += 1
            elif tus in (ord("z"), ord("Z")) and sira > 0:
                sira -= 1
                secilen.pop(adlar[sira], None)
            elif tus in (13, 10):
                break
            elif tus == 27:
                cv2.destroyWindow(pencere)
                return None

        if len(secilen) < 6:
            print(f"{ad}: en az 6 nokta gerekli, {len(secilen)} secildi. Tekrar deneyin.")
            print("  Yeterli nokta gorunmuyorsa yere bant ile isaret koyup olcun ve ayarlar.json'da")
            print('  "ek_kalibrasyon_noktalari" altina yazin (OKUBENI: Kalibrasyon).')
            continue
        if all(abs(ref[n][2]) < 1e-6 for n in secilen):
            print(f"{ad}: Uyari: tum noktalar yerde. File / anten noktalari da tiklanirsa sonuc daha iyi olur.")
        dunya = [ref[n] for n in secilen]
        goruntu = list(secilen.values())
        h, w = kare.shape[:2]
        model = kalibre_et(dunya, goruntu, (w, h), ayar_kam.get("yatay_gorus_acisi", 70))
        k = cizgileri_ciz(kare, model, file_h, dip=dip)
        for n, X in ref.items():                 # tum noktalarin hesaplanan yeri
            Xc = model.R @ np.asarray(X, float) + model.tvec.ravel()
            if Xc[2] > 0.1:
                u, v = model.projeksiyon([X])[0]
                cv2.drawMarker(k, (int(u), int(v)), (255, 0, 255) if n in secilen else (255, 255, 0),
                               cv2.MARKER_CROSS, 14, 2)
        yazi = (f"Hata: {model.hata_px:.1f} px  Kamera: x={model.konum[0]:.1f} y={model.konum[1]:.1f} "
                f"z={model.konum[2]:.1f} m   S: kaydet  R: bastan  Q: gec")
        cv2.rectangle(k, (0, 0), (k.shape[1], 36), (0, 0, 0), -1)
        cv2.putText(k, yazi, (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
        print(f"{ad}: {len(secilen)} nokta, ortalama hata {model.hata_px:.2f} px, "
              f"kamera konumu {np.round(model.konum, 2)} m")
        if model.hata_px > 3:
            print("  Uyari: hata yuksek. Noktalari daha dikkatli tiklamayi deneyin.")
        if dip:
            sap = duzlem_sapmasi(model, dip)
            yan = -model.konum[0] if model.konum[0] < 4.5 else model.konum[0] - 9.0
            print(f"  {dip}: telefon cizginin uzantisindan {sap*100:+.0f} cm sapmis, yan cizginin "
                  f"{yan:.1f} m disinda, {model.konum[2]:.1f} m yukseklikte.")
            if abs(sap) > 0.15:
                print("  Uyari: telefon dip cizginin tam uzantisinda degil (15 cm'den fazla). Goruntu")
                print("  kontrolu zayiflar. Telefonu cizginin uzantisina tasiyip yeniden kalibre edin.")
        while True:
            cv2.imshow(pencere, k)
            tus = cv2.waitKey(50) & 0xFF
            if tus in (ord("s"), ord("S")):
                cv2.destroyWindow(pencere)
                return model
            if tus in (ord("r"), ord("R")):
                break
            if tus in (ord("q"), ord("Q"), 27):
                cv2.destroyWindow(pencere)
                return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("kameralar", nargs="*")
    ap.add_argument("--resim", help="kamera yerine bu resmi kullan")
    ap.add_argument("--ayarlar", default="ayarlar.json")
    a = ap.parse_args()
    with open(a.ayarlar, encoding="utf-8") as f:
        ayar = json.load(f)
    file_h = ayar.get("file_yuksekligi_m", 2.43)
    ek = ayar.get("ek_kalibrasyon_noktalari") or {}
    dip_of = {c["kamera"]: c["cizgi"] for c in ayar.get("cizgiler", [])}
    adlar = a.kameralar or list(ayar["kameralar"])
    os.makedirs(KLASOR, exist_ok=True)
    for ad in adlar:
        if ad not in ayar["kameralar"]:
            print(f"Bilinmeyen kamera: {ad}")
            continue
        k = ayar["kameralar"][ad]
        try:
            if a.resim:
                kare = cv2.imread(a.resim)
                if kare is None:
                    raise RuntimeError(f"Resim okunamadi: {a.resim}")
            else:
                print(f"{ad}: goruntu aliniyor ({k.get('aciklama', '')})...")
                kare = tek_kare_al(k["kaynak"], k.get("genislik"), k.get("yukseklik"),
                                   k.get("fps"), k.get("mjpeg", True), k.get("pozlama"),
                                   dondur=k.get("dondur", 0))
                cv2.imwrite(os.path.join(KLASOR, f"{ad}.jpg"), kare)
        except Exception as e:
            print(f"{ad}: {e}")
            continue
        model = kamerayi_kalibre_et(ad, kare, k, file_h, dip_of.get(ad), ek)
        if model is not None:
            yol = os.path.join(KLASOR, f"{ad}.json")
            model.kaydet(yol)
            print(f"{ad}: kaydedildi -> {yol}")
    cv2.destroyAllWindows()


if __name__ == "__main__":
    sys.exit(main())
