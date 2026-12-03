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


def referans_noktalari(file_yuksekligi):
    """Kalibrasyonda tiklanacak, konumu bilinen noktalar."""
    h = file_yuksekligi
    return {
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
    }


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
