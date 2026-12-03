"""Olay gunlugu: konsola ve kayit/hakem.log dosyasina yazar.

Dosya 1 MB'yi gecince hakem.log.1, hakem.log.2 ... diye eskileri saklanir
(en fazla 5 eski dosya). Kararlar, uyarilar (kamera koptu, oyuncu temasi...)
ve hatalar buraya yazilir.
"""
import logging
import logging.handlers
import os
import sys

log = logging.getLogger("hakem")
ayrinti = logging.getLogger("hakem_ayrinti")     # sadece dosyaya (hata ayrintilari)


def gunluk_kur(klasor="kayit", dosya_adi="hakem.log", boyut_mb=1.0, yedek=5):
    os.makedirs(klasor, exist_ok=True)
    log.setLevel(logging.INFO)
    ayrinti.setLevel(logging.INFO)
    for lg in (log, ayrinti):
        for h in list(lg.handlers):
            lg.removeHandler(h)
            h.close()
        lg.propagate = False
    konsol = logging.StreamHandler(sys.stdout)
    konsol.setFormatter(logging.Formatter("%(message)s"))
    log.addHandler(konsol)
    yol = os.path.join(klasor, dosya_adi)
    try:
        dosya = logging.handlers.RotatingFileHandler(
            yol, maxBytes=int(boyut_mb * 1024 * 1024), backupCount=yedek, encoding="utf-8")
        dosya.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(threadName)s: %(message)s"))
        log.addHandler(dosya)
        ayrinti.addHandler(dosya)
    except OSError as e:
        log.warning(f"UYARI: gunluk dosyasi acilamadi ({yol}): {e}")
        yol = None
    return yol
