"""IN / OUT / KARARSIZ karari."""
from .saha import DIP_CIZGILERI, GENISLIK, disari_mesafe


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


def cizgi_karari(sonuc, cizgi_adi, iz_yaricap_m=0.035, guven_katsayisi=2.5,
                 goruntu_kontrolu=True, yerden_kesin=True):
    """Tek dip cizgi kamerasinin karari.

    sonuc: hakem.tek_kamera.temas_hesapla_tek ciktisi. cizgi_adi:
    "A_dip_cizgi" veya "B_dip_cizgi".

    1. Mesafe 3B hesaptan: topun izi cizginin ne kadar icinde / disinda.
    2. Yon goruntuden de kontrol edilir: kamera cizginin dikey duzleminde
       oldugu icin topun duzlemin hangi yaninda yere degdigi goruntuden
       okunur. 3B hesapla ters dusuyorsa KARARSIZ.
    3. Bu kamera yan cizgilere karar vermez: top yan cizgiye cok yakinsa
       KARARSIZ, acikca yan cizginin disindaysa OUT.

    cizgiye_mesafe_cm: pozitif = iz cizginin disinda (OUT yonu), negatif = ici.
    """
    c = DIP_CIZGILERI[cizgi_adi]
    x, y = float(sonuc["xy"][0]), float(sonuc["xy"][1])
    s_x, s_y = (sonuc.get("sigma_xy") or [sonuc["sigma_m"]] * 2)[:2]
    marj = c["ic_yon"] * (y - c["y"]) + iz_yaricap_m          # pozitif: IN yonu
    belirsizlik = guven_katsayisi * s_y
    neden = ""
    if not yerden_kesin:
        karar = "KARARSIZ"
    elif abs(marj) <= belirsizlik:
        karar = "KARARSIZ"
        neden = "cizgiye hata payindan yakin"
    else:
        karar = "IN" if marj > 0 else "OUT"
    g = sonuc.get("goruntu")
    g_marj = None
    if g is not None:
        g_marj = c["ic_yon"] * (g["xy"][1] - c["y"]) + iz_yaricap_m
        if goruntu_kontrolu and karar != "KARARSIZ" and (g_marj > 0) != (marj > 0):
            karar = "KARARSIZ"
            neden = "goruntu ile 3B hesap ayni tarafi gostermiyor"
    en_yakin = cizgi_adi
    if karar == "IN":
        # Yan cizgiler: bu kamera derinligi daha az hassas olcer
        x_marj = min(x, GENISLIK - x) + iz_yaricap_m
        if x_marj < -guven_katsayisi * s_x:
            karar = "OUT"
            en_yakin = "sol_yan_cizgi" if x < GENISLIK / 2 else "sag_yan_cizgi"
            neden = "yan cizginin disinda (dip kamerasi tahmini)"
        elif x_marj <= guven_katsayisi * s_x:
            karar = "KARARSIZ"
            neden = "yan cizgiye cok yakin (bu kamera yan cizgiye karar vermez)"
    return {
        "karar": karar,
        "en_yakin_cizgi": en_yakin,
        "cizgiye_mesafe_cm": round(-marj * 100, 1),
        "hata_payi_cm": round(belirsizlik * 100, 1),
        "goruntu_mesafe_cm": None if g_marj is None else round(-g_marj * 100, 1),
        "karar_notu": neden,
    }
