"""2D çizgi film görsellerini kamera hareketi + efektlerle hareketli klibe çevirir.

Kullanım: python 2d_klip.py <cikti.mp4> [--onizleme SAHNE:KARE]
Gerekenler: numpy, opencv-python-headless, ffmpeg
"""
import sys, math, subprocess, random
import numpy as np, cv2

W, H, FPS = 1280, 720, 24
SAHNE_SN = 5.0
GECIS = 12  # kare
DIR = "2d_gorseller/"
rng = np.random.default_rng(3)


def yukle(ad):
    img = cv2.imread(DIR + ad, cv2.IMREAD_COLOR).astype(np.float32) / 255.0
    return img  # BGR


def kamera(img, t, z0, z1, c0, c1, sallanma=0.0):
    """t: 0..1. z: yakınlaşma, c: merkez (kaynak piksel). 1280x720 çıktı."""
    h, w = img.shape[:2]
    e = t * t * (3 - 2 * t)
    z = z0 + (z1 - z0) * e
    cx = c0[0] + (c1[0] - c0[0]) * e
    cy = c0[1] + (c1[1] - c0[1]) * e
    if sallanma:
        cx += sallanma * math.sin(t * 61) * math.sin(t * 17)
        cy += sallanma * math.cos(t * 53) * math.sin(t * 23)
    s = (W / w) * z
    M = np.float32([[s, 0, W / 2 - s * cx], [0, s, H / 2 - s * cy]])
    return cv2.warpAffine(img, M, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)


def dalga(img, sec, y0, genlik=4.0, dalga_boyu=40.0, hiz=2.0):
    """y0'ın altındaki bölgeyi su gibi dalgalandırır."""
    h, w = img.shape[:2]
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    maske = np.clip((ys - y0) / 60.0, 0, 1)
    derinlik = 0.5 + (ys - y0) / max(h - y0, 1)
    dx = genlik * derinlik * np.sin(ys / dalga_boyu + sec * hiz) * maske
    dy = genlik * 0.5 * derinlik * np.sin(xs / (dalga_boyu * 2.3) + sec * hiz * 0.8) * maske
    return cv2.remap(img, xs + dx, ys + dy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


_grid = {}


def parilti(img, merkez, sigma, renk_bgr, guc):
    h, w = img.shape[:2]
    if (h, w) not in _grid:
        _grid[(h, w)] = np.mgrid[0:h, 0:w].astype(np.float32)
    ys, xs = _grid[(h, w)]
    d2 = (xs - merkez[0]) ** 2 + (ys - merkez[1]) ** 2
    g = np.exp(-d2 / (2 * sigma * sigma))[..., None] * guc
    img += g * np.array(renk_bgr, np.float32)
    return img


def nokta(img, x, y, r, renk_bgr, alfa=1.0, bulanik=True):
    """Yumuşak kenarlı parçacık (ekleme modunda)."""
    r = max(r, 0.6)
    k = int(r * 3) + 2
    x0, y0 = int(x) - k, int(y) - k
    h, w = img.shape[:2]
    if x0 < 0 or y0 < 0 or x0 + 2 * k >= w or y0 + 2 * k >= h:
        return
    yy, xx = np.mgrid[0:2 * k, 0:2 * k].astype(np.float32)
    d2 = (xx + x0 - x) ** 2 + (yy + y0 - y) ** 2
    g = np.exp(-d2 / (2 * r * r))[..., None] * alfa
    img[y0:y0 + 2 * k, x0:x0 + 2 * k] += g * np.array(renk_bgr, np.float32)


def opak_nokta(img, x, y, r, renk_bgr, alfa=1.0):
    """Örten parçacık (duman, damla)."""
    k = int(r * 2.2) + 2
    x0, y0 = int(x) - k, int(y) - k
    h, w = img.shape[:2]
    if x0 < 0 or y0 < 0 or x0 + 2 * k >= w or y0 + 2 * k >= h:
        return
    yy, xx = np.mgrid[0:2 * k, 0:2 * k].astype(np.float32)
    d2 = (xx + x0 - x) ** 2 + (yy + y0 - y) ** 2
    a = (np.clip(1 - np.sqrt(d2) / r, 0, 1) ** 0.7)[..., None] * alfa
    bolge = img[y0:y0 + 2 * k, x0:x0 + 2 * k]
    bolge[:] = bolge * (1 - a) + np.array(renk_bgr, np.float32) * a


# ---------------- sahneler ----------------
class Parcaciklar:
    def __init__(self, n, seed):
        r = random.Random(seed)
        self.p = [(r.random(), r.random(), r.random(), r.random()) for _ in range(n)]


def sahne_ulu(src, sec, t):
    img = src.copy()
    # göz kırpma (1.4 sn ve 3.6 sn)
    for tk in (1.4, 3.6):
        k = 1 - abs(sec - tk) / 0.12
        if k > 0:
            for (ex, ey) in ((578, 250), (742, 245)):
                r = 74
                yuk = int(2 * r * min(k * 1.6, 1))
                cy = ey - r + yuk // 2
                cv2.ellipse(img, (ex, cy), (r + 6, max(yuk // 2, 2)), 0, 0, 360, (0.70, 0.87, 0.96), -1, cv2.LINE_AA)
                cv2.ellipse(img, (ex, cy), (r + 6, max(yuk // 2, 2)), 0, 20, 160, (0.08, 0.12, 0.25), 5, cv2.LINE_AA)
    # ateş titremesi
    f = 0.75 + 0.25 * math.sin(sec * 19) * math.sin(sec * 7.1) + 0.06 * math.sin(sec * 43)
    img = parilti(img, (1240, 760), 210, (0.15, 0.45, 1.0), 0.22 * f)
    img = parilti(img, (1240, 790), 60, (0.3, 0.7, 1.0), 0.35 * f)
    # kıvılcımlar
    for a, b, c, d in KIVILCIM.p:
        u = (sec * (0.25 + 0.2 * c) + a) % 1.0
        x = 1240 + (b - 0.5) * 120 + 40 * math.sin(u * 9 + d * 6) * u
        y = 760 - u * 420
        nokta(img, x, y, 3.0 * (1 - u) + 0.8, (0.2, 0.6, 1.0), 1.4 * (1 - u))
    # yıldız parıltısı
    for a, b, c, d in YILDIZ.p:
        x, y = 900 + a * 760, 20 + b * 260
        p = max(0.0, math.sin(sec * (2 + 3 * c) + d * 6)) ** 6
        nokta(img, x, y, 2.5, (1, 1, 1), 1.3 * p)
    return kamera(img, t, 1.0, 1.12, (836, 470), (760, 430))


def sahne_okyanus(src, sec, t):
    img = dalga(src, sec, 400, genlik=5, dalga_boyu=28, hiz=1.6)
    p = 0.5 + 0.5 * math.sin(sec * 2.2)
    img = parilti(img, (842, 515), 120, (0.2, 0.75, 1.0), 0.18 + 0.2 * p)
    img = parilti(img, (842, 515), 30, (0.5, 0.9, 1.0), 0.3 * p)
    # yükselen altın toz
    for a, b, c, d in TOZ.p:
        u = (sec * 0.12 * (0.5 + c) + a) % 1.0
        x = 842 + (b - 0.5) * 260 + 30 * math.sin(u * 6 + d * 6)
        y = 515 - u * 300
        nokta(img, x, y, 1.8, (0.3, 0.8, 1.0), 0.8 * math.sin(math.pi * u))
    return kamera(img, t, 1.0, 1.35, (836, 470), (842, 500))


def sahne_ak_ana(src, sec, t):
    img = dalga(src, sec, 640, genlik=3, dalga_boyu=22, hiz=2.2)
    p = 0.5 + 0.5 * math.sin(sec * 1.8)
    img = parilti(img, (830, 330), 330, (1.0, 0.85, 0.6), 0.10 + 0.08 * p)
    # düşen parlak damlalar
    for a, b, c, d in DAMLA.p:
        u = (sec * (0.22 + 0.15 * c) + a) % 1.0
        x = 380 + b * 920
        y = 60 + u * 650
        opak_nokta(img, x, y, 6 + 4 * d, (0.95, 0.85, 0.45), 0.85 * math.sin(math.pi * u))
        nokta(img, x - 2, y - 3, 2.0, (1, 1, 1), 0.8 * math.sin(math.pi * u))
    return kamera(img, t, 1.18, 1.02, (836, 560), (836, 470))


def sahne_ulgen(src, sec, t):
    img = dalga(src, sec, 790, genlik=3, dalga_boyu=20, hiz=2.0)
    p = 0.5 + 0.5 * math.sin(sec * 2.5)
    img = parilti(img, (840, 330), 360, (0.3, 0.8, 1.0), 0.10 + 0.10 * p)
    # sarmal etrafında dönen altın kıvılcımlar
    for i, (a, b, c, d) in enumerate(ALTIN.p):
        ang = sec * (0.8 + 0.6 * c) + a * 6.283
        rad = 260 + 160 * b
        x = 840 + rad * math.cos(ang)
        y = 300 + rad * 0.55 * math.sin(ang)
        tw = 0.5 + 0.5 * math.sin(sec * 6 + d * 9)
        nokta(img, x, y, 2.5 + 1.5 * d, (0.35, 0.85, 1.0), 1.3 * tw)
    return kamera(img, t, 1.0, 1.15, (836, 470), (820, 380))


def sahne_erlik(src, sec, t):
    img = src.copy()
    p = 0.5 + 0.5 * math.sin(sec * 3.2)
    # gözler kızıl yanar
    img = parilti(img, (822, 192), 38, (0.1, 0.1, 1.0), 0.25 + 0.45 * p)
    img = parilti(img, (836, 380), 520, (0.1, 0.05, 0.7), 0.05 + 0.07 * p)
    # yükselen duman
    for a, b, c, d in DUMAN.p:
        u = (sec * (0.08 + 0.06 * c) + a) % 1.0
        x = 600 + b * 480 + 60 * math.sin(u * 5 + d * 6)
        y = 900 - u * 420
        opak_nokta(img, x, y, 30 + 50 * u, (0.12, 0.10, 0.12), 0.35 * math.sin(math.pi * u))
    # bataklık kabarcıkları
    for a, b, c, d in KABARCIK.p:
        u = (sec * (0.3 + 0.3 * c) + a) % 1.0
        x = 60 + b * 1550
        y = 935 - u * 200
        cv2.circle(img, (int(x), int(y)), int(5 + 7 * d), (0.45, 0.85, 0.35), 2, cv2.LINE_AA)
    return kamera(img, t, 1.05, 1.22, (836, 470), (840, 320), sallanma=3.0)


KIVILCIM = Parcaciklar(40, 1)
YILDIZ = Parcaciklar(18, 2)
TOZ = Parcaciklar(35, 3)
DAMLA = Parcaciklar(14, 4)
ALTIN = Parcaciklar(30, 5)
DUMAN = Parcaciklar(22, 6)
KABARCIK = Parcaciklar(16, 7)

SAHNELER = [
    ("0_ulu.png", sahne_ulu),
    ("1_okyanus.png", sahne_okyanus),
    ("2_ak_ana.png", sahne_ak_ana),
    ("3_ulgen.png", sahne_ulgen),
    ("4_erlik.png", sahne_erlik),
]


def sahne_kareleri(i):
    ad, fn = SAHNELER[i]
    src = yukle(ad)
    n = int(SAHNE_SN * FPS)
    for f in range(n):
        sec = f / FPS
        yield np.clip(fn(src, sec, f / (n - 1)), 0, 1)


def renk_tonu(fr):
    # hafif kenar karartma (vignette)
    if not hasattr(renk_tonu, "v"):
        ys, xs = np.mgrid[0:H, 0:W].astype(np.float32)
        d = np.sqrt(((xs - W / 2) / (W / 2)) ** 2 + ((ys - H / 2) / (H / 2)) ** 2)
        renk_tonu.v = (1 - 0.28 * np.clip(d - 0.55, 0, 1) ** 1.5)[..., None]
    return fr * renk_tonu.v


def main():
    if "--onizleme" in sys.argv:
        s, k = map(int, sys.argv[sys.argv.index("--onizleme") + 1].split(":"))
        for j, fr in enumerate(sahne_kareleri(s)):
            if j == k:
                cv2.imwrite(sys.argv[1], (renk_tonu(fr) * 255).astype(np.uint8))
                return
    out = sys.argv[1]
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
                           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                           "-crf", "17", out], stdin=subprocess.PIPE)
    onceki_son = []
    for i in range(len(SAHNELER)):
        kareler = list(sahne_kareleri(i))
        # yumuşak geçiş
        if onceki_son:
            for j in range(GECIS):
                a = (j + 1) / (GECIS + 1)
                kareler[j] = onceki_son[j] * (1 - a) + kareler[j] * a
        else:
            for j in range(GECIS):  # açılışta karartmadan gelme
                kareler[j] = kareler[j] * ((j + 1) / (GECIS + 1))
        if i == len(SAHNELER) - 1:
            for j in range(GECIS):
                kareler[-GECIS + j] = kareler[-GECIS + j] * (1 - (j + 1) / (GECIS + 1))
            gonder = kareler
        else:
            gonder = kareler[:-GECIS]
            onceki_son = kareler[-GECIS:]
        for fr in gonder:
            ff.stdin.write((np.clip(renk_tonu(fr), 0, 1) * 255).astype(np.uint8).tobytes())
        print("sahne", i, "tamam", flush=True)
    ff.stdin.close()
    ff.wait()


if __name__ == "__main__":
    main()
