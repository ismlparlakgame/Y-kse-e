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


def _poz(dunya, goruntu, K, dist):
    """Birkac yontemle kamera konumu; yerin ustunde ve en kucuk hatali olan."""
    en_iyi = None
    yontemler = [cv2.SOLVEPNP_ITERATIVE, cv2.SOLVEPNP_EPNP]
    if hasattr(cv2, "SOLVEPNP_SQPNP"):
        yontemler.append(cv2.SOLVEPNP_SQPNP)
    for y in yontemler:
        try:
            ok, rvec, tvec = cv2.solvePnP(dunya, goruntu, K, dist, flags=y)
            if not ok:
                continue
            rvec, tvec = cv2.solvePnPRefineLM(dunya, goruntu, K, dist, rvec, tvec)
        except cv2.error:
            continue
        R = cv2.Rodrigues(rvec)[0]
        konum = (-R.T @ tvec).ravel()
        Xc = (R @ dunya.T.astype(np.float64) + tvec).T
        if konum[2] <= 0 or np.any(Xc[:, 2] <= 0):
            continue            # yerin altinda / noktalar arkada: ayna cozum
        uv, _ = cv2.projectPoints(dunya, rvec, tvec, K, dist)
        hata = float(np.sqrt(np.mean(np.sum((uv.reshape(-1, 2) - goruntu) ** 2, axis=1))))
        if en_iyi is None or hata < en_iyi[0]:
            en_iyi = (hata, rvec, tvec)
    return en_iyi


def kalibre_et(dunya, goruntu, boyut, yatay_gorus_acisi_derece=70.0):
    """dunya: Nx3 (m), goruntu: Nx2 (px), boyut: (genislik, yukseklik).

    En az 6 nokta onerilir. Duzlem disi nokta (file ustu / alti, anten ucu)
    dogrulugu artirir. Odak uzakligi taranir, her odak icin kamera konumu
    birkac yontemle bulunur (yerin altindaki 'ayna' cozumler atilir), sonra
    odak + konum (9+ noktada basit lens bozulmasi da) birlikte iyilestirilir.
    """
    dunya = np.asarray(dunya, dtype=np.float64).reshape(-1, 3)
    goruntu = np.asarray(goruntu, dtype=np.float64).reshape(-1, 2)
    if len(dunya) < 4:
        raise ValueError("En az 4 nokta gerekli (6+ onerilir).")
    w, h = boyut
    f0 = (w / 2) / math.tan(math.radians(yatay_gorus_acisi_derece) / 2)

    def K_(f):
        return np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1]], dtype=np.float64)

    sifir = np.zeros(5)
    adaylar = [f0] if len(dunya) < 6 else list(f0 * np.exp(np.linspace(-0.45, 0.45, 31)))
    en_iyi = None
    for f in adaylar:
        p = _poz(dunya, goruntu, K_(f), sifir)
        if p is not None and (en_iyi is None or p[0] < en_iyi[0]):
            en_iyi = (p[0], f, p[1], p[2])
    if en_iyi is None:
        raise RuntimeError("Kamera konumu hesaplanamadi.")
    _, f, rvec, tvec = en_iyi
    k1 = 0.0
    if len(dunya) >= 6:
        # Birlikte iyilestirme (Levenberg-Marquardt, sayisal turev)
        bozulma = len(dunya) >= 9
        th = np.r_[f, rvec.ravel(), tvec.ravel(), k1]

        def artik(th):
            d = np.array([th[7] if bozulma else 0.0, 0, 0, 0, 0])
            uv, _ = cv2.projectPoints(dunya, th[1:4], th[4:7], K_(th[0]), d)
            return (uv.reshape(-1, 2) - goruntu).ravel()

        lam = 1e-3
        r = artik(th)
        for _ in range(50):
            adim = np.r_[f * 1e-4, [1e-5] * 3, [1e-4] * 3, 1e-4]
            J = np.column_stack([(artik(th + np.eye(8)[i] * adim[i]) - r) / adim[i] for i in range(8)])
            if not bozulma:
                J[:, 7] = 0
            A = J.T @ J
            g = J.T @ r
            d = -np.linalg.solve(A + lam * np.diag(np.diag(A) + 1e-9), g)
            yeni = th + d
            r2 = artik(yeni)
            if r2 @ r2 < r @ r:
                th, r, lam = yeni, r2, lam / 3
                if np.abs(d[0]) < 1e-4 * f and np.abs(d[1:7]).max() < 1e-7:
                    break
            else:
                lam *= 10
                if lam > 1e8:
                    break
        if 0.5 * f0 < th[0] < 2 * f0 and abs(th[7]) < 0.5:
            f, rvec, tvec = th[0], th[1:4].reshape(3, 1), th[4:7].reshape(3, 1)
            k1 = th[7] if bozulma else 0.0
    m = KameraModeli(K_(f), np.array([k1, 0, 0, 0, 0]), rvec, tvec, boyut)
    hata = np.linalg.norm(m.projeksiyon(dunya) - goruntu, axis=1)
    m.hata_px = float(np.sqrt(np.mean(hata ** 2)))
    return m
