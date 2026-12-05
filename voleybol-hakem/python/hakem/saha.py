"""Voleybol sahasinin olculeri ve cizgilere mesafe hesabi.

Koordinat sistemi (metre):
  x: sahanin genisligi boyunca, 0 .. 9
  y: sahanin uzunlugu boyunca, 0 .. 18  (file y = 9'da)
  z: yukari
A yarisi y = 0..9, B yarisi y = 9..18.
Cizgiler sahaya dahildir: 9 x 18 olcusu cizgilerin dis kenarina kadardir.
"""
import numpy as np

GENISLIK = 9.0
UZUNLUK = 18.0
FILE_Y = 9.0
HUCUM_CIZGISI = 3.0      # fileden uzaklik
TOP_YARICAP = 0.105      # m (cevre 65-67 cm)


FILE_GENISLIGI = 1.0     # file agi (ust banttan alt banda), m
ANTEN_USTU = 0.80        # anten, file ustunden bu kadar yukari cikar, m

# Dip cizgiler: y konumu ve saha icinin yonu (+1: y artarken saha ici)
DIP_CIZGILERI = {
    "A_dip_cizgi": {"y": 0.0, "ic_yon": +1},
    "B_dip_cizgi": {"y": UZUNLUK, "ic_yon": -1},
}


def referans_noktalari(file_yuksekligi, ek=None):
    """Kalibrasyonda tiklanacak, konumu bilinen noktalar.

    ek: kullanicinin yere koydugu isaretler {"ad": [x, y, z]} (ayarlar.json ->
    "ek_kalibrasyon_noktalari").
    """
    h = file_yuksekligi
    noktalar = {
        "A_dip_sol":      (0.0, 0.0, 0.0),
        "A_dip_sag":      (9.0, 0.0, 0.0),
        "A_hucum_sol":    (0.0, 6.0, 0.0),
        "A_hucum_sag":    (9.0, 6.0, 0.0),
        "orta_sol":       (0.0, 9.0, 0.0),
        "orta_sag":       (9.0, 9.0, 0.0),
        "B_hucum_sol":    (0.0, 12.0, 0.0),
        "B_hucum_sag":    (9.0, 12.0, 0.0),
        "B_dip_sol":      (0.0, 18.0, 0.0),
        "B_dip_sag":      (9.0, 18.0, 0.0),
        "file_ust_sol":   (0.0, 9.0, h),
        "file_ust_sag":   (9.0, 9.0, h),
        # File agi alt kenari ve anten ucu (yan cizginin tam ustunde)
        "file_alt_sol":   (0.0, 9.0, h - FILE_GENISLIGI),
        "file_alt_sag":   (9.0, 9.0, h - FILE_GENISLIGI),
        "anten_ust_sol":  (0.0, 9.0, h + ANTEN_USTU),
        "anten_ust_sag":  (9.0, 9.0, h + ANTEN_USTU),
    }
    for ad, xyz in (ek or {}).items():
        noktalar[ad] = tuple(float(v) for v in xyz)
    return noktalar


def cizgi_noktalari(cizgi_adi, file_yuksekligi, ek=None):
    """Bir dip cizgi telefonundan gorunmesi muhtemel noktalar, tiklama sirasiyla.

    Telefon cizginin uzantisinda (yan cizginin disinda) durdugu icin once o
    dip cizginin koseleri, sonra uzak yan cizgi boyunca hucum ve orta cizgi
    uclari, file ve anten gelir. Telefon hangi yanda olursa olsun iki yanin
    noktalari da sorulur; gorunmeyenler atlanir.
    """
    ref = referans_noktalari(file_yuksekligi, ek)
    y = "A" if cizgi_adi.startswith("A") else "B"
    sira = [f"{y}_dip_sol", f"{y}_dip_sag", f"{y}_hucum_sol", f"{y}_hucum_sag",
            "orta_sol", "orta_sag", "file_alt_sol", "file_alt_sag",
            "file_ust_sol", "file_ust_sag", "anten_ust_sol", "anten_ust_sag",
            f"{'B' if y == 'A' else 'A'}_hucum_sol", f"{'B' if y == 'A' else 'A'}_hucum_sag"]
    sira += [k for k in (ek or {})]
    return {k: ref[k] for k in sira}


def disari_mesafe(x, y):
    """Noktanin saha sinirinin ne kadar disinda oldugu (m).

    Pozitif: disarida, negatif: iceride (en yakin sinira uzaklik).
    Ayrica en yakin cizginin adini dondurur.
    """
    kenarlar = {
        "sol_yan_cizgi": -x,
        "sag_yan_cizgi": x - GENISLIK,
        "A_dip_cizgi": -y,
        "B_dip_cizgi": y - UZUNLUK,
    }
    en_yakin = max(kenarlar, key=kenarlar.get)
    dx = max(-x, 0.0, x - GENISLIK)
    dy = max(-y, 0.0, y - UZUNLUK)
    if dx > 0 or dy > 0:
        return float(np.hypot(dx, dy)), en_yakin
    return float(kenarlar[en_yakin]), en_yakin
