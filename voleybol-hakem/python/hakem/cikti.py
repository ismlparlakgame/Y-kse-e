"""Sonuclarin Unity'ye gonderilmesi ve tekrar videolarinin kaydedilmesi."""
import json
import logging
import os
import socket

import cv2
import numpy as np

from .saha import TOP_YARICAP

log = logging.getLogger("hakem")


class UnityGonderici:
    """Olaylari UDP ile JSON olarak gonderir (Unity tarafi ileride dinleyecek)."""

    def __init__(self, adres="127.0.0.1", port=5005):
        self.hedef = (adres, int(port))
        self.sok = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def gonder(self, veri):
        try:
            self.sok.sendto(json.dumps(veri, ensure_ascii=False).encode("utf-8"), self.hedef)
        except OSError as e:
            log.warning(f"[Unity] gonderilemedi: {e}")


RENK = {"IN": (60, 200, 60), "OUT": (60, 60, 230), "KARARSIZ": (0, 200, 255)}


def tekrar_kaydet(yol, kareler, kamera_modeli, yorunge_X, temas_xy, karar, fps=30, yavaslatma=3):
    """Gercek goruntu uzerine topun yolu ve temas noktasi cizilmis yavas video.

    kareler: [(t, kare_no, kare)], yorunge_X: Nx3 (m), temas_xy: (x, y)
    """
    if not kareler:
        return None
    os.makedirs(os.path.dirname(yol) or ".", exist_ok=True)
    h, w = kareler[0][2].shape[:2]
    vw = cv2.VideoWriter(yol, cv2.VideoWriter_fourcc(*"mp4v"), max(1.0, fps / yavaslatma), (w, h))
    yol_px = None
    if yorunge_X is not None and len(yorunge_X):
        yol_px = kamera_modeli.projeksiyon(yorunge_X).astype(np.int32)
    # Yerdeki temas izi: zemin uzerinde kucuk bir daire
    aci = np.linspace(0, 2 * np.pi, 40)
    iz = np.column_stack([temas_xy[0] + 0.035 * np.cos(aci),
                          temas_xy[1] + 0.035 * np.sin(aci), np.zeros_like(aci)])
    iz_px = kamera_modeli.projeksiyon(iz).astype(np.int32)
    merkez = kamera_modeli.projeksiyon([[temas_xy[0], temas_xy[1], TOP_YARICAP]])[0]
    renk = RENK.get(karar["karar"], (255, 255, 255))
    for _, _, kare in kareler:
        k = kare.copy()
        if yol_px is not None:
            cv2.polylines(k, [yol_px.reshape(-1, 1, 2)], False, (0, 255, 255), 2, cv2.LINE_AA)
        cv2.polylines(k, [iz_px.reshape(-1, 1, 2)], True, renk, 2, cv2.LINE_AA)
        cv2.circle(k, tuple(int(a) for a in merkez), 4, renk, -1)
        yazi = f"{karar['karar']}  {karar['cizgiye_mesafe_cm']:+.1f} cm  (+/- {karar['hata_payi_cm']:.1f})"
        cv2.rectangle(k, (10, 10), (10 + 14 * len(yazi), 50), (0, 0, 0), -1)
        cv2.putText(k, yazi, (18, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.9, renk, 2, cv2.LINE_AA)
        vw.write(k)
    vw.release()
    return yol
