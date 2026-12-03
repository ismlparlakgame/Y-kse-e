"""Kamera kalibrasyonu: tiklanan saha noktalarindan kameranin konumunu ve
odak uzakligini hesaplar."""
import json
import math
import os

import cv2
import numpy as np


class KameraModeli:
    def __init__(self, K, dist, rvec, tvec, boyut, hata_px=None):
        self.K = np.asarray(K, dtype=np.float64)
        self.dist = np.asarray(dist, dtype=np.float64).reshape(-1)
        self.rvec = np.asarray(rvec, dtype=np.float64).reshape(3, 1)
        self.tvec = np.asarray(tvec, dtype=np.float64).reshape(3, 1)
        self.boyut = tuple(boyut)
        self.hata_px = hata_px

    @property
    def R(self):
        return cv2.Rodrigues(self.rvec)[0]

    @property
    def P(self):
        return self.K @ np.hstack([self.R, self.tvec])

    @property
    def konum(self):
        return (-self.R.T @ self.tvec).ravel()

    def projeksiyon(self, X):
        X = np.asarray(X, dtype=np.float64).reshape(-1, 3)
        uv, _ = cv2.projectPoints(X, self.rvec, self.tvec, self.K, self.dist)
        return uv.reshape(-1, 2)

    def bozulmayi_gider(self, uv):
        """Lens bozulmasini giderilmis piksel koordinatlari (P ile kullanilir)."""
        uv = np.asarray(uv, dtype=np.float64).reshape(-1, 1, 2)
        if not np.any(self.dist):
            return uv.reshape(-1, 2)
        return cv2.undistortPoints(uv, self.K, self.dist, P=self.K).reshape(-1, 2)

    def kaydet(self, yol):
        os.makedirs(os.path.dirname(yol) or ".", exist_ok=True)
        with open(yol, "w", encoding="utf-8") as f:
            json.dump({
                "K": self.K.tolist(), "dist": self.dist.tolist(),
                "rvec": self.rvec.ravel().tolist(), "tvec": self.tvec.ravel().tolist(),
                "boyut": list(self.boyut), "hata_px": self.hata_px,
                "kamera_konumu_m": self.konum.round(3).tolist(),
            }, f, indent=2)

    @classmethod
    def yukle(cls, yol):
        with open(yol, encoding="utf-8") as f:
            d = json.load(f)
        return cls(d["K"], d["dist"], d["rvec"], d["tvec"], d["boyut"], d.get("hata_px"))


def kalibre_et(dunya, goruntu, boyut, yatay_gorus_acisi_derece=70.0):
    """dunya: Nx3 (m), goruntu: Nx2 (px), boyut: (genislik, yukseklik).

    En az 6 nokta onerilir. Duzlem disi nokta (file ustu) dogrulugu artirir.
    """
    dunya = np.asarray(dunya, dtype=np.float32).reshape(-1, 3)
    goruntu = np.asarray(goruntu, dtype=np.float32).reshape(-1, 2)
    if len(dunya) < 4:
        raise ValueError("En az 4 nokta gerekli (6+ onerilir).")
    w, h = boyut
    f0 = (w / 2) / math.tan(math.radians(yatay_gorus_acisi_derece) / 2)
    K0 = np.array([[f0, 0, w / 2], [0, f0, h / 2], [0, 0, 1]], dtype=np.float64)
    dist0 = np.zeros(5)

    K, dist = K0, dist0
    if len(dunya) >= 6:
        bayrak = (cv2.CALIB_USE_INTRINSIC_GUESS | cv2.CALIB_FIX_PRINCIPAL_POINT |
                  cv2.CALIB_FIX_ASPECT_RATIO | cv2.CALIB_ZERO_TANGENT_DIST |
                  cv2.CALIB_FIX_K1 | cv2.CALIB_FIX_K2 | cv2.CALIB_FIX_K3)
        if len(dunya) >= 9:
            bayrak &= ~cv2.CALIB_FIX_K1   # yeterli nokta varsa basit lens bozulmasi
        try:
            _, K1, d1, _, _ = cv2.calibrateCamera([dunya], [goruntu], (w, h),
                                                  K0.copy(), dist0.copy(), flags=bayrak)
            if 0.3 * f0 < K1[0, 0] < 3 * f0:
                K, dist = K1, d1.reshape(-1)
        except cv2.error:
            pass

    ok, rvec, tvec = cv2.solvePnP(dunya, goruntu, K, dist, flags=cv2.SOLVEPNP_ITERATIVE)
    if not ok:
        raise RuntimeError("Kamera konumu hesaplanamadi.")
    rvec, tvec = cv2.solvePnPRefineLM(dunya, goruntu, K, dist, rvec, tvec)
    m = KameraModeli(K, dist, rvec, tvec, boyut)
    hata = np.linalg.norm(m.projeksiyon(dunya) - goruntu, axis=1)
    m.hata_px = float(np.sqrt(np.mean(hata ** 2)))
    return m
