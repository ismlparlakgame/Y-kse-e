"""IN / OUT / KARARSIZ karari."""
from .saha import disari_mesafe


def karar_ver(xy, sigma_m, iz_yaricap_m=0.035, guven_katsayisi=2.0, yerden_kesin=True):
    """xy: topun merkezinin yere temas noktasi.

    yerden_kesin=False: temasin yerden oldugu kesin degil (oyuncu temasi
    olabilir). Bu durumda karar her zaman KARARSIZ olur.

    Top yere degdiginde ezilir ve yerde yaklasik iz_yaricap_m yaricapli bir iz
    birakir. Bu izin herhangi bir kismi cizgiye degerse top IN sayilir.

    cizgiye_mesafe_cm: pozitif = iz cizginin disinda kaldi (OUT yonu),
                       negatif = iz cizgiye degdi / iceride (IN yonu).
    """
    d, cizgi = disari_mesafe(float(xy[0]), float(xy[1]))
    marj = d - iz_yaricap_m
    belirsizlik = guven_katsayisi * sigma_m
    if abs(marj) <= belirsizlik or not yerden_kesin:
        karar = "KARARSIZ"
    else:
        karar = "OUT" if marj > 0 else "IN"
    return {
        "karar": karar,
        "en_yakin_cizgi": cizgi,
        "cizgiye_mesafe_cm": round(marj * 100, 1),
        "hata_payi_cm": round(belirsizlik * 100, 1),
    }
