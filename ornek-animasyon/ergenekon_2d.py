"""Ergenekon'dan çıkış — düz vektör (flat) çizgi film tarzında örnek sahne.

Her şey kodla çiziliyor: atlar dörtnala koşuyor, binicilerin vücudu atla birlikte
sallanıyor, tuğ ve bayrak rüzgârda dalgalanıyor, bozkurt önde koşuyor,
arka plan katman katman (parallax) kayıyor, toz kalkıyor, yazılar animasyonla giriyor.

Kullanım: python ergenekon_2d.py cikti.mp4   |   python ergenekon_2d.py kare.png --kare 120
"""
import sys, math, random, subprocess
import cairo

W, H, FPS, SURE = 1280, 720, 24, 12.0
OUT = (0.22, 0.14, 0.09)          # kontur rengi
LW = 3.0
random.seed(4)


# ---------------- yardımcılar ----------------
def rgb(c, a=1.0):
    return (*c, a)


def fill_stroke(cr, fill, lw=LW, stroke=OUT):
    cr.set_source_rgba(*rgb(fill))
    cr.fill_preserve()
    cr.set_source_rgba(*rgb(stroke))
    cr.set_line_width(lw)
    cr.stroke()


def ellipse(cr, x, y, rx, ry, rot=0.0):
    cr.save()
    cr.translate(x, y)
    cr.rotate(rot)
    cr.scale(rx, ry)
    cr.arc(0, 0, 1, 0, 2 * math.pi)
    cr.restore()


def rrect(cr, x, y, w, h, r):
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
    cr.close_path()


def limb(cr, pts, w, color):
    """Konturlu kalın uzuv: önce kalın koyu, sonra ince renkli çizgi."""
    for lw, c in ((w + LW * 2, OUT), (w, color)):
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.move_to(*pts[0])
        for p in pts[1:]:
            cr.line_to(*p)
        cr.set_source_rgba(*rgb(c))
        cr.set_line_width(lw)
        cr.stroke()


def leg_pts(hip, a1, l1, a2, l2):
    k = (hip[0] + l1 * math.sin(a1), hip[1] + l1 * math.cos(a1))
    f = (k[0] + l2 * math.sin(a1 + a2), k[1] + l2 * math.cos(a1 + a2))
    return [hip, k, f]


def ease_out(t):
    t = min(max(t, 0), 1)
    return 1 - (1 - t) ** 3


# ---------------- renk paleti ----------------
SKY_T, SKY_B = (0.95, 0.88, 0.70), (0.98, 0.93, 0.80)
GROUND = (0.87, 0.79, 0.60)
GROUND_D = (0.80, 0.71, 0.52)
HILL = (0.62, 0.68, 0.56)
MOUNT = (0.55, 0.62, 0.66)
SNOW = (0.96, 0.96, 0.93)
SKIN = (0.96, 0.80, 0.64)
HORSE_COLS = [(0.55, 0.33, 0.18), (0.42, 0.26, 0.15), (0.66, 0.45, 0.25), (0.35, 0.22, 0.14), (0.95, 0.93, 0.88)]
KAFTAN = [(0.72, 0.18, 0.14), (0.16, 0.42, 0.45), (0.80, 0.55, 0.18), (0.55, 0.20, 0.18)]
GOLD = (0.92, 0.72, 0.25)


# ---------------- at ----------------
def horse(cr, x, y, s, phase, col, cloth, far=False):
    """Dörtnala koşan at. phase: koşu döngüsü (radyan)."""
    cr.save()
    cr.translate(x, y + 5 * math.sin(phase * 2) * s)  # gövde inip kalkar
    cr.scale(s, s)
    pitch = 0.05 * math.sin(phase * 2 + 0.6)
    cr.rotate(pitch)
    dark = tuple(c * 0.78 for c in col)

    # dörtnala: arka ayaklar çifti ve ön ayaklar çifti hafif kaymalı
    def ang(off, amp=0.75):
        return amp * math.sin(phase + off)

    def bend(off):
        return 0.9 * max(0.0, math.sin(phase + off + 1.3)) + 0.15

    legs_far = [((48, 10), 0.6), ((-44, 12), 3.5)]
    legs_near = [((40, 12), 0.0), ((-50, 14), 2.9)]
    for (hip, off) in legs_far:
        a1 = ang(off) * (-1 if hip[0] > 0 else 1)
        limb(cr, leg_pts(hip, a1, 34, -bend(off) if hip[0] > 0 else bend(off), 34), 9, dark)
        hf = leg_pts(hip, a1, 34, -bend(off) if hip[0] > 0 else bend(off), 34)[-1]
        ellipse(cr, hf[0], hf[1] + 2, 6, 4)
        fill_stroke(cr, (0.18, 0.12, 0.08), 2)

    # kuyruk
    sw = math.sin(phase * 2 + 1.0)
    cr.move_to(-68, -12)
    cr.curve_to(-95, -20 + sw * 6, -105, 5 + sw * 10, -112, 25 + sw * 12)
    cr.curve_to(-100, 18 + sw * 8, -88, 0, -66, -2)
    cr.close_path()
    fill_stroke(cr, tuple(c * 0.55 for c in col), 2.5)

    # gövde
    ellipse(cr, 0, 0, 72, 31)
    fill_stroke(cr, col)
    # boyun
    cr.move_to(38, -18)
    cr.curve_to(55, -50, 68, -70, 80, -78)
    cr.line_to(98, -62)
    cr.curve_to(85, -45, 72, -18, 62, 8)
    cr.close_path()
    fill_stroke(cr, col)
    # yele
    cr.move_to(40, -26)
    for i in range(6):
        t = i / 5
        px, py = 42 + t * 38, -28 - t * 50
        cr.line_to(px - 10 - 4 * math.sin(phase * 2 + i), py + 4)
        cr.line_to(px + 3, py - 4)
    cr.line_to(82, -80)
    cr.line_to(76, -70)
    cr.close_path()
    fill_stroke(cr, tuple(c * 0.45 for c in col), 2)
    # baş
    cr.save()
    cr.translate(96, -66)
    cr.rotate(0.65 + 0.06 * math.sin(phase * 2))
    ellipse(cr, 14, 0, 24, 12)
    fill_stroke(cr, col)
    ellipse(cr, 32, 2, 7, 8)  # burun
    fill_stroke(cr, dark, 2)
    cr.arc(30, 3, 1.6, 0, 6.3)
    cr.set_source_rgba(*rgb(OUT))
    cr.fill()
    cr.arc(4, -4, 2.6, 0, 6.3)  # göz
    cr.set_source_rgba(0.1, 0.06, 0.04, 1)
    cr.fill()
    cr.move_to(-8, -9)  # kulak
    cr.line_to(-4, -26)
    cr.line_to(2, -10)
    cr.close_path()
    fill_stroke(cr, col, 2)
    cr.restore()
    # yular / dizgin
    cr.set_source_rgba(0.35, 0.18, 0.1, 1)
    cr.set_line_width(2)
    cr.move_to(118, -50)
    cr.line_to(70, -40)
    cr.stroke()

    # eyer örtüsü
    cr.move_to(-30, -28)
    cr.line_to(22, -30)
    cr.line_to(28, 4)
    cr.line_to(-34, 6)
    cr.close_path()
    fill_stroke(cr, cloth, 2.5)
    cr.set_source_rgba(*rgb(GOLD))
    cr.set_line_width(3)
    cr.move_to(-33, 0)
    cr.line_to(27, -2)
    cr.stroke()
    # yakın ayaklar
    for (hip, off) in legs_near:
        a1 = ang(off) * (-1 if hip[0] > 0 else 1)
        pts = leg_pts(hip, a1, 36, -bend(off) if hip[0] > 0 else bend(off), 36)
        limb(cr, pts, 10, col)
        ellipse(cr, pts[-1][0], pts[-1][1] + 2, 7, 4.5)
        fill_stroke(cr, (0.18, 0.12, 0.08), 2)
    cr.restore()
    return (x, y + 5 * math.sin(phase * 2) * s, pitch)


# ---------------- binici ----------------
def rider(cr, hx, hy, pitch, s, phase, kaftan, hat_col, leader=False, beard=True, t=0.0):
    cr.save()
    cr.translate(hx, hy)
    cr.scale(s, s)
    cr.rotate(pitch)
    cr.translate(-4, -34)
    lean = 0.10 + 0.04 * math.sin(phase * 2 + 0.8)
    cr.rotate(lean)
    # bacak ve çizme
    limb(cr, [(0, 0), (16, 22), (12, 46)], 11, tuple(c * 0.8 for c in kaftan))
    ellipse(cr, 16, 48, 9, 5)
    fill_stroke(cr, (0.25, 0.15, 0.1), 2)
    # sadak ve yay (sırtta)
    if not leader:
        cr.save()
        cr.translate(-20, -30)
        cr.rotate(-0.4)
        rrect(cr, -6, -22, 12, 40, 4)
        fill_stroke(cr, (0.45, 0.28, 0.15), 2)
        for i in range(3):
            cr.move_to(-3 + i * 3, -22)
            cr.line_to(-3 + i * 3, -32)
            cr.set_source_rgba(*rgb(OUT))
            cr.set_line_width(2)
            cr.stroke()
        cr.restore()
        cr.arc_negative(-12, -40, 34, 2.2, -2.2 + 6.28)
        cr.set_source_rgba(*rgb(OUT))
        cr.set_line_width(4)
        cr.stroke()
    # gövde (kaftan)
    cr.move_to(-16, 4)
    cr.curve_to(-20, -30, -14, -58, 0, -62)
    cr.curve_to(14, -58, 20, -30, 18, 4)
    cr.close_path()
    fill_stroke(cr, kaftan)
    cr.set_source_rgba(*rgb(GOLD))  # kuşak
    rrect(cr, -17, -12, 35, 7, 3)
    cr.fill()
    cr.move_to(2, -60)  # yaka çizgisi
    cr.line_to(6, -12)
    cr.set_source_rgba(*rgb(GOLD if leader else tuple(c * 0.7 for c in kaftan)))
    cr.set_line_width(3)
    cr.stroke()
    # kol (dizgine)
    arm = 0.15 * math.sin(phase * 2)
    limb(cr, [(4, -50), (24, -32 + arm * 20), (44, -30 + arm * 20)], 10, tuple(c * 0.9 for c in kaftan))
    cr.arc(46, -30 + arm * 20, 5.5, 0, 6.3)
    fill_stroke(cr, SKIN, 2)
    # baş
    hb = 2 * math.sin(phase * 2 + 1.6)
    cr.save()
    cr.translate(2, -80 + hb)
    ellipse(cr, 0, 0, 17, 19)
    fill_stroke(cr, SKIN)
    cr.arc(17, 2, 4, -1.2, 1.2)  # burun
    fill_stroke(cr, SKIN, 2)
    cr.arc(7, -3, 2.3, 0, 6.3)  # göz
    cr.set_source_rgba(0.08, 0.05, 0.03, 1)
    cr.fill()
    cr.move_to(2, -9)  # kaş
    cr.line_to(12, -8)
    cr.set_line_width(3)
    cr.stroke()
    if beard:  # bıyık + sakal
        cr.move_to(4, 9)
        cr.curve_to(10, 6, 16, 7, 20, 11)
        cr.curve_to(14, 11, 10, 12, 4, 12)
        cr.close_path()
        cr.fill()
        cr.move_to(-12, 6)
        cr.curve_to(-8, 22, 6, 30, 14, 22)
        cr.curve_to(14, 16, 6, 16, 0, 12)
        cr.close_path()
        fill_stroke(cr, (0.17, 0.1, 0.07), 2)
    else:
        cr.move_to(5, 9)
        cr.curve_to(10, 6, 16, 7, 19, 10)
        cr.set_line_width(3)
        cr.stroke()
    # börk (sivri kalpak) + kürk kenar
    cr.move_to(-17, -8)
    cr.curve_to(-18, -30, -6, -44, 6 + 4 * math.sin(phase * 2), -46)
    cr.curve_to(10, -36, 16, -20, 17, -8)
    cr.close_path()
    fill_stroke(cr, hat_col)
    rrect(cr, -20, -14, 40, 11, 5)
    fill_stroke(cr, (0.55, 0.42, 0.3) if not leader else (0.95, 0.93, 0.88), 2.5)
    if leader:
        cr.arc(4, -26, 4, 0, 6.3)
        fill_stroke(cr, GOLD, 2)
    cr.restore()

    # lider: tuğ (at kuyruğu sancak) + kurt başlı bayrak
    if leader:
        cr.save()
        cr.translate(-6, -40)
        limb(cr, [(0, 30), (0, -150)], 4, (0.45, 0.3, 0.15))
        # bayrak
        wave = t * 7
        cr.move_to(2, -146)
        pts = []
        for i in range(11):
            u = i / 10
            pts.append((2 - u * 95, -146 + 7 * math.sin(wave - u * 4) * u))
        for i in range(11):
            u = 1 - i / 10
            pts.append((2 - u * 95, -96 + 7 * math.sin(wave - u * 4 + 0.5) * u))
        for p in pts:
            cr.line_to(*p)
        cr.close_path()
        fill_stroke(cr, (0.16, 0.42, 0.45))
        # bayraktaki kurt başı (altın)
        cx, cy = -46, -121 + 6 * math.sin(wave - 2)
        cr.move_to(cx - 12, cy + 10)
        cr.line_to(cx - 10, cy - 8)
        cr.line_to(cx - 4, cy - 3)
        cr.line_to(cx + 4, cy - 12)
        cr.line_to(cx + 6, cy - 2)
        cr.line_to(cx + 16, cy + 4)
        cr.line_to(cx + 4, cy + 8)
        cr.line_to(cx - 2, cy + 14)
        cr.close_path()
        cr.set_source_rgba(*rgb(GOLD))
        cr.fill()
        # tuğ: at kuyruğu püskülü
        cr.arc(0, -152, 6, 0, 6.3)
        fill_stroke(cr, GOLD, 2)
        for i in range(7):
            a = -0.9 + i * 0.3 + 0.15 * math.sin(t * 6 + i)
            cr.move_to(0, -146)
            cr.curve_to(-8, -130, -16 + 10 * math.sin(a), -118, -14 + 18 * math.sin(a), -100)
            cr.set_source_rgba(0.93, 0.92, 0.88, 1)
            cr.set_line_width(4)
            cr.stroke()
        cr.restore()
    cr.restore()


# ---------------- bozkurt ----------------
def wolf(cr, x, y, s, phase, t):
    cr.save()
    cr.translate(x, y + 4 * math.sin(phase * 2) * s)
    cr.scale(s, s)
    G, GD, GL = (0.62, 0.66, 0.70), (0.45, 0.49, 0.54), (0.85, 0.87, 0.89)
    # parıltı
    glow = cairo.RadialGradient(0, -10, 10, 0, -10, 110)
    glow.add_color_stop_rgba(0, 0.8, 0.9, 1.0, 0.35 + 0.1 * math.sin(t * 4))
    glow.add_color_stop_rgba(1, 0.8, 0.9, 1.0, 0)
    cr.set_source(glow)
    cr.arc(0, -10, 110, 0, 6.3)
    cr.fill()

    def legs(near):
        hips = [((34, 6), 0.0), ((-34, 8), 3.0)] if near else [((40, 4), 0.7), ((-28, 6), 3.6)]
        for hip, off in hips:
            a1 = 0.85 * math.sin(phase + off) * (-1 if hip[0] > 0 else 1)
            b = 0.9 * max(0, math.sin(phase + off + 1.2)) + 0.2
            pts = leg_pts(hip, a1, 24, -b if hip[0] > 0 else b, 24)
            limb(cr, pts, 8 if near else 7, G if near else GD)
    legs(False)
    # kuyruk
    sw = math.sin(phase * 2)
    cr.move_to(-48, -10)
    cr.curve_to(-75, -22 + sw * 6, -98, -14 + sw * 10, -104, -4 + sw * 8)
    cr.curve_to(-88, 4, -70, 2, -46, 4)
    cr.close_path()
    fill_stroke(cr, G, 2.5)
    # gövde
    cr.move_to(-50, -4)
    cr.curve_to(-48, -30, 20, -34, 44, -20)
    cr.curve_to(56, -10, 50, 12, 36, 14)
    cr.curve_to(10, 18, -30, 18, -48, 10)
    cr.close_path()
    fill_stroke(cr, G)
    cr.move_to(-20, 12)  # karın açık renk
    cr.curve_to(0, 20, 24, 18, 38, 10)
    cr.set_source_rgba(*rgb(GL))
    cr.set_line_width(6)
    cr.stroke()
    legs(True)
    # baş
    cr.save()
    cr.translate(52, -26)
    cr.rotate(0.12 + 0.05 * math.sin(phase * 2))
    cr.move_to(-14, 10)
    cr.curve_to(-16, -12, 0, -20, 14, -14)
    cr.line_to(40, -4)
    cr.curve_to(42, 2, 38, 8, 30, 8)
    cr.line_to(8, 14)
    cr.close_path()
    fill_stroke(cr, G)
    cr.move_to(-6, -14)  # kulaklar
    cr.line_to(-2, -34)
    cr.line_to(6, -16)
    cr.close_path()
    fill_stroke(cr, GD, 2.5)
    cr.move_to(4, -16)
    cr.line_to(12, -32)
    cr.line_to(14, -14)
    cr.close_path()
    fill_stroke(cr, G, 2.5)
    cr.arc(40, -2, 3.5, 0, 6.3)  # burun
    cr.set_source_rgba(*rgb(OUT))
    cr.fill()
    # parlayan göz
    eg = cairo.RadialGradient(14, -6, 0, 14, -6, 10)
    eg.add_color_stop_rgba(0, 0.9, 0.97, 1.0, 1)
    eg.add_color_stop_rgba(1, 0.5, 0.8, 1.0, 0)
    cr.set_source(eg)
    cr.arc(14, -6, 10, 0, 6.3)
    cr.fill()
    cr.arc(14, -6, 2.6, 0, 6.3)
    cr.set_source_rgba(0.15, 0.35, 0.6, 1)
    cr.fill()
    cr.restore()
    cr.restore()


# ---------------- arka plan ----------------
def mountains(cr, offset, base, height, col, seed, step, snow=False, scale=1.0):
    r = random.Random(seed)
    peaks = [(i * step, height * r.uniform(0.6, 1.0)) for i in range(40)]
    span = step * 40
    o = offset % span
    cr.move_to(-10, H)
    for rep in (0, 1):
        for px, ph in peaks:
            x = px - o + rep * span
            if -step * 2 < x < W + step * 2:
                cr.line_to(x - step / 2, base)
                cr.line_to(x, base - ph)
                cr.line_to(x + step / 2, base)
    cr.line_to(W + 10, base)
    cr.line_to(W + 10, H)
    cr.close_path()
    fill_stroke(cr, col, 2.5)
    if snow:
        for rep in (0, 1):
            for px, ph in peaks:
                x = px - o + rep * span
                if -step < x < W + step and ph > height * 0.75:
                    k = 0.28
                    cr.move_to(x, base - ph)
                    cr.line_to(x - step / 2 * k, base - ph + ph * k)
                    cr.line_to(x - step / 8, base - ph + ph * k * 0.7)
                    cr.line_to(x, base - ph + ph * k)
                    cr.line_to(x + step / 2 * k, base - ph + ph * k)
                    cr.close_path()
                    fill_stroke(cr, SNOW, 2)


def hills(cr, offset, base, amp, col, seed):
    r = random.Random(seed)
    ph = [r.uniform(0, 6) for _ in range(3)]
    cr.move_to(0, H)
    for x in range(0, W + 21, 20):
        wx = x + offset
        y = base - amp * (0.5 + 0.3 * math.sin(wx / 210 + ph[0]) + 0.2 * math.sin(wx / 97 + ph[1]))
        cr.line_to(x, y)
    cr.line_to(W, H)
    cr.close_path()
    fill_stroke(cr, col, 2.5)


def tree(cr, x, y, s, col):
    limb(cr, [(x, y), (x, y - 22 * s)], 5 * s, (0.4, 0.27, 0.16))
    ellipse(cr, x, y - 36 * s, 15 * s, 20 * s)
    fill_stroke(cr, col, 2.5)


def ergenekon_mountain(cr, x, t):
    """Eritilmiş demir dağ: ortasında kızıl parlayan geçit."""
    cr.move_to(x - 260, 470)
    cr.line_to(x - 170, 150)
    cr.line_to(x - 110, 210)
    cr.line_to(x - 40, 90)
    cr.line_to(x + 40, 190)
    cr.line_to(x + 110, 120)
    cr.line_to(x + 240, 470)
    cr.close_path()
    fill_stroke(cr, (0.30, 0.30, 0.34))
    # geçit (eriyik)
    g = cairo.LinearGradient(x, 230, x, 470)
    g.add_color_stop_rgba(0, 1.0, 0.75, 0.3, 1)
    g.add_color_stop_rgba(1, 0.85, 0.25, 0.08, 1)
    cr.move_to(x - 30, 470)
    cr.line_to(x - 18, 300)
    cr.line_to(x - 4, 235)
    cr.line_to(x + 12, 300)
    cr.line_to(x + 34, 470)
    cr.close_path()
    cr.set_source(g)
    cr.fill_preserve()
    cr.set_source_rgba(*rgb(OUT))
    cr.set_line_width(2.5)
    cr.stroke()
    gl = cairo.RadialGradient(x, 380, 10, x, 380, 160)
    gl.add_color_stop_rgba(0, 1, 0.6, 0.2, 0.35 + 0.08 * math.sin(t * 5))
    gl.add_color_stop_rgba(1, 1, 0.6, 0.2, 0)
    cr.set_source(gl)
    cr.arc(x, 380, 160, 0, 6.3)
    cr.fill()
    # duman
    for i in range(5):
        u = (t * 0.15 + i / 5) % 1
        ellipse(cr, x - 10 + 30 * math.sin(i + u * 3), 210 - u * 160, 22 + 30 * u, 16 + 20 * u)
        cr.set_source_rgba(0.45, 0.43, 0.45, 0.5 * (1 - u))
        cr.fill()


# ---------------- arayüz ----------------
def font(cr, size, serif=True):
    cr.select_font_face("DejaVu Serif" if serif else "DejaVu Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    cr.set_font_size(size)


def panel(cr, x, y, w, h):
    rrect(cr, x + 4, y + 5, w, h, 8)
    cr.set_source_rgba(0.3, 0.2, 0.1, 0.25)
    cr.fill()
    rrect(cr, x, y, w, h, 8)
    fill_stroke(cr, (0.98, 0.94, 0.84), 3)


def caption(cr, t, words, hi):
    """Alt yazı kutusu (pop-in)."""
    k = ease_out(t / 0.35)
    font(cr, 34, serif=False)
    parts = [(w, i in hi) for i, w in enumerate(words)]
    widths = [cr.text_extents(w + " ").x_advance for w, _ in parts]
    tw = sum(widths)
    cx, cy = W / 2, 662
    cr.save()
    cr.translate(cx, cy)
    cr.scale(0.6 + 0.4 * k, 0.6 + 0.4 * k)
    panel(cr, -tw / 2 - 26, -32, tw + 40, 58)
    x = -tw / 2 - 4
    for (w, h_), ww in zip(parts, widths):
        if h_:
            rrect(cr, x - 6, -25, ww - 4, 44, 6)
            cr.set_source_rgba(0.98, 0.78, 0.25, 1)
            cr.fill()
        cr.move_to(x, 10)
        cr.set_source_rgba(0.12, 0.08, 0.05, k)
        cr.show_text(w)
        x += ww
    cr.restore()


def ui(cr, t, wolf_xy):
    # başlık bandı
    k = ease_out(t / 0.6)
    cr.save()
    cr.translate(-300 * (1 - k), 0)
    panel(cr, 24, 22, 478, 56)
    font(cr, 30)
    cr.move_to(46, 62)
    cr.set_source_rgba(0.25, 0.15, 0.08, 1)
    cr.show_text("ERGENEKON'DAN ÇIKIŞ")
    cr.restore()
    # mini harita
    k2 = ease_out((t - 0.3) / 0.6)
    cr.save()
    cr.translate(330 * (1 - k2), 0)
    panel(cr, W - 360, 22, 336, 112)
    font(cr, 17)
    cr.set_source_rgba(0.25, 0.15, 0.08, 1)
    cr.move_to(W - 340, 52)
    cr.show_text("BOZKIRA DÖNÜŞ")
    font(cr, 13, serif=False)
    cr.move_to(W - 340, 112)
    cr.show_text("ERGENEKON")
    cr.move_to(W - 100, 112)
    cr.show_text("BOZKIR")
    cr.set_source_rgba(0.75, 0.6, 0.35, 1)
    cr.set_line_width(4)
    cr.move_to(W - 330, 88)
    cr.line_to(W - 50, 88)
    cr.stroke()
    prog = min(t / SURE, 1)
    cr.set_source_rgba(0.72, 0.2, 0.14, 1)
    cr.move_to(W - 330, 88)
    cr.line_to(W - 330 + 280 * prog, 88)
    cr.stroke()
    cr.arc(W - 330 + 280 * prog, 88, 7, 0, 6.3)
    fill_stroke(cr, (0.72, 0.2, 0.14), 2)
    cr.restore()
    # bozkurt etiketi
    if t > 3.0:
        k3 = ease_out((t - 3.0) / 0.4)
        wx, wy = wolf_xy
        lx, ly = wx - 40, 300
        cr.set_source_rgba(0.72, 0.2, 0.14, k3)
        cr.set_line_width(2.5)
        cr.move_to(wx + 10, ly + 30)
        cr.line_to(wx + 10, ly + 30 + 150 * k3)
        cr.stroke()
        cr.save()
        cr.translate(lx, ly)
        cr.scale(k3, k3)
        panel(cr, -40, -8, 180, 40)
        font(cr, 20)
        cr.set_source_rgba(0.72, 0.2, 0.14, 1)
        cr.move_to(-24, 20)
        cr.show_text("BOZKURT")
        cr.restore()


def border(cr):
    cr.set_source_rgba(0.62, 0.48, 0.25, 1)
    cr.set_line_width(10)
    cr.rectangle(5, 5, W - 10, H - 10)
    cr.stroke()
    cr.set_source_rgba(0.85, 0.7, 0.35, 1)
    cr.set_line_width(2)
    cr.rectangle(14, 14, W - 28, H - 28)
    cr.stroke()


# ---------------- sahne ----------------
DUST = [(random.random(), random.random(), random.random()) for _ in range(60)]
TUFTS = [(random.uniform(0, 3000), random.uniform(500, 700), random.random()) for _ in range(70)]
FLOWERS = [(random.uniform(0, 3000), random.uniform(520, 700), random.choice([(0.9, 0.3, 0.3), (0.95, 0.8, 0.3), (0.95, 0.95, 0.95)])) for _ in range(50)]
TREES = [(random.uniform(0, 2600), random.uniform(0.8, 1.2)) for _ in range(14)]

RIDERS = [  # x, y, ölçek, faz farkı, at rengi, kaftan, kalpak
    (330, 470, 0.70, 1.9, 3, 1, (0.55, 0.2, 0.15)),
    (560, 478, 0.72, 0.7, 2, 2, (0.7, 0.2, 0.15)),
    (190, 548, 0.86, 2.6, 1, 3, (0.16, 0.42, 0.45)),
    (450, 560, 0.88, 1.2, 0, 0, (0.75, 0.55, 0.2)),
]
LEADER = (760, 572, 0.95, 0.0, 4)


def frame(cr, t):
    run = t * 260  # dünya kayma hızı (px/sn)
    # gökyüzü
    g = cairo.LinearGradient(0, 0, 0, 480)
    g.add_color_stop_rgb(0, *SKY_T)
    g.add_color_stop_rgb(1, *SKY_B)
    cr.set_source(g)
    cr.paint()
    sun = cairo.RadialGradient(1000, 150, 20, 1000, 150, 120)
    sun.add_color_stop_rgba(0, 1, 0.97, 0.85, 1)
    sun.add_color_stop_rgba(0.45, 1, 0.95, 0.8, 0.9)
    sun.add_color_stop_rgba(1, 1, 0.95, 0.8, 0)
    cr.set_source(sun)
    cr.arc(1000, 150, 120, 0, 6.3)
    cr.fill()
    # bulutlar
    for i in range(4):
        cx = (i * 380 + 200 - run * 0.05) % (W + 300) - 150
        cy = 90 + (i % 2) * 70
        for dx, r_ in ((0, 26), (30, 34), (64, 24)):
            ellipse(cr, cx + dx, cy, r_ * 1.4, r_ * 0.8)
            cr.set_source_rgba(1, 0.98, 0.93, 0.85)
            cr.fill()
    # uzak karlı dağlar
    mountains(cr, run * 0.08, 430, 210, MOUNT, 1, 150, snow=True)
    # Ergenekon dağı (geride kalıyor)
    ergenekon_mountain(cr, 200 - run * 0.35, t)
    # orta tepeler + ağaçlar
    hills(cr, run * 0.35, 470, 90, HILL, 2)
    for tx, ts in TREES:
        x = (tx - run * 0.35) % 2600 - 100
        if -50 < x < W + 50:
            tree(cr, x, 440 + 10 * math.sin(tx), ts, (0.42, 0.56, 0.40))
    # zemin
    cr.rectangle(0, 470, W, H - 470)
    cr.set_source_rgba(*rgb(GROUND))
    cr.fill()
    cr.move_to(0, 470)
    cr.line_to(W, 470)
    cr.set_source_rgba(*rgb(OUT))
    cr.set_line_width(2.5)
    cr.stroke()
    for x0 in range(-200, W + 200, 160):  # zemin şeritleri
        x = x0 - (run * 0.7) % 160
        cr.move_to(x, 520)
        cr.line_to(x + 90, 520)
        cr.set_source_rgba(*rgb(GROUND_D))
        cr.set_line_width(3)
        cr.stroke()
    # bahar çiçekleri ve otlar (yakın, hızlı kayar)
    for fx, fy, c in FLOWERS:
        x = (fx - run * (0.6 + (fy - 500) / 400)) % 3000 - 100
        if -10 < x < W + 10:
            cr.arc(x, fy, 4, 0, 6.3)
            fill_stroke(cr, c, 1.5)
    for tx, ty, tr in TUFTS:
        x = (tx - run * (0.6 + (ty - 500) / 400)) % 3000 - 100
        if -20 < x < W + 20:
            cr.set_source_rgba(0.45, 0.55, 0.3, 1)
            cr.set_line_width(2.5)
            for a in (-0.5, 0, 0.5):
                cr.move_to(x, ty)
                cr.line_to(x + 14 * math.sin(a), ty - 16 * math.cos(a))
            cr.stroke()

    # karakterler (arkadan öne)
    chars = []
    for (x, y, s, off, hc, kc, hat) in RIDERS:
        chars.append((y, "rider", (x, y, s, off, hc, kc, hat)))
    chars.append((LEADER[1], "leader", LEADER))
    chars.sort(key=lambda c: c[0])
    gal = t * 2 * math.pi * 2.1  # dörtnala frekansı
    for _, kind, d in chars:
        if kind == "rider":
            x, y, s, off, hc, kc, hat = d
            x += 12 * math.sin(t * 0.7 + off)
            hx, hy, p = horse(cr, x, y, s, gal + off, HORSE_COLS[hc], KAFTAN[(kc + 1) % 4])
            rider(cr, hx, hy, p, s, gal + off, KAFTAN[kc], hat, t=t)
            dust(cr, x - 70 * s, y + 70 * s, t, off, s)
        else:
            x, y, s, off, hc = d
            hx, hy, p = horse(cr, x, y, s, gal + off, HORSE_COLS[hc], (0.16, 0.42, 0.45))
            rider(cr, hx, hy, p, s, gal + off, (0.97, 0.95, 0.90), (0.95, 0.93, 0.88), leader=True, t=t)
            dust(cr, x - 70 * s, y + 70 * s, t, off, s)
    # bozkurt önde
    wx = 1045 + 25 * math.sin(t * 0.9)
    wy = 610
    wolf(cr, wx, wy, 1.15, t * 2 * math.pi * 2.6, t)
    dust(cr, wx - 60, wy + 40, t, 5.0, 0.7)

    # yazılar
    ui(cr, t, (wx, wy))
    if t < 4.0:
        caption(cr, t - 0.5, ["Dört", "yüz", "yıl", "sonra..."], {0, 1, 2})
    elif t < 8.0:
        caption(cr, t - 4.0, ["Bozkurt", "yolu", "gösteriyor"], {0})
    else:
        caption(cr, t - 8.0, ["Bozkıra", "dönüş", "başladı"], {1})
    border(cr)
    # açılış/kapanış karartma
    fade = min(1, t / 0.5, (SURE - t) / 0.5)
    if fade < 1:
        cr.set_source_rgba(0, 0, 0, 1 - max(fade, 0))
        cr.paint()


def dust(cr, x, y, t, off, s):
    for i, (a, b, c) in enumerate(DUST[:10]):
        u = (t * 1.4 + a + off) % 1.0
        px = x - u * 90 * s
        py = y - u * 30 * s * (0.5 + b)
        r = (6 + 14 * u) * s
        cr.arc(px, py, r, 0, 6.3)
        cr.set_source_rgba(0.82, 0.72, 0.52, 0.55 * (1 - u))
        cr.fill()


def main():
    surf = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H)
    cr = cairo.Context(surf)
    cr.set_antialias(cairo.ANTIALIAS_BEST)
    if "--kare" in sys.argv:
        f = int(sys.argv[sys.argv.index("--kare") + 1])
        frame(cr, f / FPS)
        surf.write_to_png(sys.argv[1])
        return
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{W}x{H}",
                           "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16", sys.argv[1]],
                          stdin=subprocess.PIPE)
    for f in range(int(SURE * FPS)):
        cr.save()
        frame(cr, f / FPS)
        cr.restore()
        surf.flush()
        ff.stdin.write(bytes(surf.get_data()))
    ff.stdin.close()
    ff.wait()


if __name__ == "__main__":
    main()
