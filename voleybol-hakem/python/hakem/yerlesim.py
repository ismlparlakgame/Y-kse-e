"""Telefonlarin onerilen yerlesimi ve sanal kamera.

Her telefon kendi dip cizgisinin uzantisinda, yan cizginin disinda durur
(A cizgisi icin yaklasik x = -4, y = 0; B icin x = -4, y = 18) ve cizgi
boyunca bakar. Kamera merkezi cizginin dikey duzleminde oldugu surece
bakis yonu (biraz sahaya donuk, biraz asagi) serbesttir; bu dosya, cizginin
tamamini (+/- 1 m) ve olabildigince cok kalibrasyon noktasini gosteren
bakis acisini hesaplar.
"""
import math

import cv2
import numpy as np

from .kalibrasyon import KameraModeli
from .saha import DIP_CIZGILERI, cizgi_noktalari


def sanal_kamera(konum, ileri, boyut=(1920, 1080), yatay_aci=70.0):
    """Konumu ve bakis yonu verilen ideal (bozulmasiz) kamera."""
    konum = np.asarray(konum, float)
    ileri = np.asarray(ileri, float)
    ileri = ileri / np.linalg.norm(ileri)
    sag = np.cross(ileri, [0, 0, 1])
    sag /= np.linalg.norm(sag)
    asagi = np.cross(ileri, sag)
    R = np.vstack([sag, asagi, ileri])
    rvec = cv2.Rodrigues(R)[0]
    tvec = -R @ konum
    w, h = boyut
    f = (w / 2) / math.tan(math.radians(yatay_aci) / 2)
    K = [[f, 0, w / 2], [0, f, h / 2], [0, 0, 1]]
    return KameraModeli(K, np.zeros(5), rvec, tvec, boyut)


def telefon_konumu(cizgi_adi, uzaklik=4.0, yukseklik=2.0, yan="sol"):
    """Telefonun konumu: cizginin uzantisinda, yan cizginin `uzaklik` m disinda."""
    y = DIP_CIZGILERI[cizgi_adi]["y"]
    x = -uzaklik if yan == "sol" else 9.0 + uzaklik
    return np.array([x, y, yukseklik])


def _ileri(cizgi_adi, yan, sapma, egim):
    """Cizgi boyunca bakis; sapma: sahaya dogru donus (derece), egim: asagi (derece)."""
    c = DIP_CIZGILERI[cizgi_adi]
    yx = 1.0 if yan == "sol" else -1.0
    a, e = math.radians(sapma), math.radians(egim)
    return np.array([yx * math.cos(e) * math.cos(a), c["ic_yon"] * math.cos(e) * math.sin(a),
                     -math.sin(e)])


def gorunur_mu(kam, X, kenar=0.02):
    X = np.asarray(X, float).reshape(-1, 3)
    Xc = X @ kam.R.T + kam.tvec.ravel()
    uv = kam.projeksiyon(X)
    w, h = kam.boyut
    return (Xc[:, 2] > 0.3) & (uv[:, 0] >= kenar * w) & (uv[:, 0] < (1 - kenar) * w) & \
        (uv[:, 1] >= kenar * h) & (uv[:, 1] < (1 - kenar) * h)


def kapsama_noktalari(cizgi_adi, x_payi=1.0, y_payi=1.0, ucus_yuksekligi=1.2):
    """Gorulmesi gereken bolge: cizgi boyunca (sahanin x_payi disina kadar),
    cizginin +/- y_payi icinde yer, ve cizgi ustunde inis yolu."""
    y = DIP_CIZGILERI[cizgi_adi]["y"]
    pts = [(x, y + dy, 0.0) for x in np.linspace(-x_payi, 9 + x_payi, 23) for dy in (-y_payi, 0, y_payi)]
    pts += [(x, y, ucus_yuksekligi) for x in np.linspace(0, 9, 10)]
    return np.array(pts)


def onerilen_bakis(cizgi_adi, uzaklik=4.0, yukseklik=2.0, boyut=(1920, 1080), yatay_aci=70.0,
                   yan="sol", file_yuksekligi=2.43):
    """Cizgiyi tam gosteren ve en cok kalibrasyon noktasini goren bakis.

    Donus: (kamera, sapma_derece, egim_derece, gorunen_nokta_adlari, kapsama_orani)
    """
    C = telefon_konumu(cizgi_adi, uzaklik, yukseklik, yan)
    bolge = kapsama_noktalari(cizgi_adi)
    ref = cizgi_noktalari(cizgi_adi, file_yuksekligi)
    ref_X = np.array(list(ref.values()))
    en_iyi = None
    for sapma in np.arange(0, 21, 1.0):
        for egim in np.arange(3, 40, 0.5):
            kam = sanal_kamera(C, _ileri(cizgi_adi, yan, sapma, egim), boyut, yatay_aci)
            kapsama = float(gorunur_mu(kam, bolge).mean())
            gor = gorunur_mu(kam, ref_X)
            puan = (round(kapsama, 3), int(gor.sum()), -abs(sapma - 9))
            if en_iyi is None or puan > en_iyi[0]:
                en_iyi = (puan, sapma, egim, kam, [k for k, g in zip(ref, gor) if g], kapsama)
    _, sapma, egim, kam, adlar, kapsama = en_iyi
    return kam, float(sapma), float(egim), adlar, kapsama


def telefon_kamerasi(cizgi_adi, uzaklik=4.0, yukseklik=2.0, boyut=(1920, 1080), yatay_aci=70.0,
                     yan="sol"):
    """Onerilen bakisla kurulmus sanal telefon kamerasi."""
    return onerilen_bakis(cizgi_adi, uzaklik, yukseklik, boyut, yatay_aci, yan)[0]
