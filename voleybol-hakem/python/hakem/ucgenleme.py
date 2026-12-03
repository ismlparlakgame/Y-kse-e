"""Iki kameradan topun 3B konumunun hesaplanmasi.

Ucuz webcam'ler ayni anda kare cekmez. B kamerasindaki top konumu, A
kamerasinin kare zamanina dogrusal olarak tasinir (interpolasyon). Iki kamera
arasindaki saat farki da otomatik tahmin edilebilir.
"""
import cv2
import numpy as np


def _interpolasyon(t, tb, uvb, en_fazla_bosluk):
    """tb zamanlarindaki uvb noktalarini t anina tasir. Bulunamazsa None."""
    i = np.searchsorted(tb, t)
    if i == 0 or i >= len(tb):
        return None
    t0, t1 = tb[i - 1], tb[i]
    if t1 - t0 > en_fazla_bosluk:
        return None
    a = (t - t0) / (t1 - t0)
    return (1 - a) * uvb[i - 1] + a * uvb[i]


def eslestir_ve_ucgenle(kamA, tespA, kamB, tespB, ofset_s=0.0, en_fazla_bosluk=0.07):
    """tespX: (t, u, v) dizisi (N x 3). ofset_s: B saatine eklenecek duzeltme.

    Donus: t (N), X (N x 3), yeniden projeksiyon hatasi px (N)
    """
    if len(tespA) < 2 or len(tespB) < 2:
        return np.empty(0), np.empty((0, 3)), np.empty(0)
    tespA = np.asarray(tespA, dtype=np.float64)
    tespB = np.asarray(tespB, dtype=np.float64)
    tb = tespB[:, 0] + ofset_s
    uvA = kamA.bozulmayi_gider(tespA[:, 1:3])
    uvB_tum = kamB.bozulmayi_gider(tespB[:, 1:3])

    ts, pa, pb = [], [], []
    for k, t in enumerate(tespA[:, 0]):
        q = _interpolasyon(t, tb, uvB_tum, en_fazla_bosluk)
        if q is not None:
            ts.append(t)
            pa.append(uvA[k])
            pb.append(q)
    if not ts:
        return np.empty(0), np.empty((0, 3)), np.empty(0)
    pa, pb = np.array(pa), np.array(pb)
    Xh = cv2.triangulatePoints(kamA.P, kamB.P, pa.T, pb.T)
    X = (Xh[:3] / Xh[3]).T

    def rp(P, X, uv):
        Xh1 = np.hstack([X, np.ones((len(X), 1))]) @ P.T
        return np.linalg.norm(Xh1[:, :2] / Xh1[:, 2:3] - uv, axis=1)

    hata = np.maximum(rp(kamA.P, X, pa), rp(kamB.P, X, pb))
    return np.array(ts), X, hata


def ofset_tahmin_et(kamA, tespA, kamB, tespB, aralik_s=0.05, adim_s=0.001, belirginlik=0.6):
    """Iki kamera saat farkini, yeniden projeksiyon hatasini en aza indirerek bulur.

    Yeterli veri yoksa None dondurur. Hata egrisinde belirgin bir en kucuk
    nokta yoksa da None dondurur: bu, izlenen seyin yavas hareket ettigini
    (top degil, ornegin bir oyuncunun kafasi) gosterir ve saat farki
    ondan bulunamaz.
    """
    en_iyi, en_iyi_skor, skorlar = None, np.inf, []
    for ofset in np.arange(-aralik_s, aralik_s + 1e-9, adim_s):
        t, X, h = eslestir_ve_ucgenle(kamA, tespA, kamB, tespB, ofset)
        if len(h) < 12:
            continue
        skor = np.median(h)
        skorlar.append(skor)
        if skor < en_iyi_skor:
            en_iyi, en_iyi_skor = float(ofset), skor
    if en_iyi is None or en_iyi_skor > belirginlik * np.median(skorlar):
        return None
    return en_iyi
