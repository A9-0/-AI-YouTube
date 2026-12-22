import math, random, subprocess
from PIL import Image, ImageDraw, ImageFont

W, H, FPS, S = 720, 1280, 24, 2
SKIN, HAIR, SHIRT, PANTS, SHOE, LINE = "#f8d8ba", "#2d2f29", "#52cbe0", "#303030", "#4f3320", "#5b5f66"
FONTS = ["/usr/share/fonts/truetype/noto/NotoNaskhArabic-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]

def font(size):
    for f in FONTS:
        try:
            return ImageFont.truetype(f, size * S)
        except OSError:
            pass
    return ImageFont.load_default(size * S)

class Pen:
    def __init__(self):
        self.img = Image.new("RGB", (W * S, H * S))
        self.d = ImageDraw.Draw(self.img)
    def p(self, pts): return [(x * S, y * S) for x, y in pts]
    def poly(self, pts, fill, line=LINE):
        self.d.polygon(self.p(pts), fill=fill, outline=line, width=2 * S if line else 0)
    def oval(self, x, y, rx, ry, fill, line=LINE):
        self.d.ellipse([(x-rx)*S, (y-ry)*S, (x+rx)*S, (y+ry)*S], fill=fill, outline=line, width=2 * S if line else 0)
    def box(self, x0, y0, x1, y1, fill, r=8, line=LINE):
        self.d.rounded_rectangle([x0*S, y0*S, x1*S, y1*S], r * S, fill=fill, outline=line, width=2 * S if line else 0)
    def line(self, pts, fill, w):
        self.d.line(self.p(pts), fill=fill, width=int(w * S), joint="curve")
    def text(self, x, y, s, size, fill="#ffd83a"):
        self.d.text((x*S, y*S), s, font=font(size), fill=fill, anchor="mm", direction="rtl",
                    stroke_width=4 * S, stroke_fill="#33200a")

def limb(pen, x, y, angle, bend):
    """ذراع منفصلة عن الجسم: كُم ثم فجوة صغيرة ثم ساعد ويد"""
    def at(px, py, a, d): return px + d * math.cos(a), py + d * math.sin(a)
    def bar(a, p, q, w, fill):
        nx, ny = -math.sin(a) * w, math.cos(a) * w
        pen.poly([(p[0]+nx, p[1]+ny), (q[0]+nx, q[1]+ny), (q[0]-nx, q[1]-ny), (p[0]-nx, p[1]-ny)], fill)
    elbow = at(x, y, angle, 62)
    bar(angle, (x, y), elbow, 19, SHIRT)
    a2 = angle + bend
    start = at(*elbow, a2, 16)
    hand = at(*elbow, a2, 88)
    bar(a2, start, hand, 9, SKIN)
    pen.oval(*hand, 12, 12, SKIN)

def character(pen, x, ground, t, mood="", action="talk"):
    y = ground - 440 + 3 * math.sin(t * 3)
    for side in (-1, 1):
        pen.poly([(x+side*2, ground-175), (x+side*58, ground-175), (x+side*54, ground-20), (x+side*28, ground-20), (x+side*2, ground-135)], PANTS)
        pen.oval(x + side*46, ground-12, 27, 12, SHOE, None)
    pen.poly([(x-58, y+132), (x-26, y+124), (x+26, y+124), (x+58, y+132), (x+58, ground-175), (x-58, ground-175)], SHIRT)
    swing = 0.12 * math.sin(t * 4)
    right, bend = 1.35 + swing, -0.15
    left = math.pi - 1.75 + swing
    if action == "point": right, bend = -0.2 + swing / 2, 0
    if action == "wave": right, bend = -0.5, -0.7 + 0.45 * math.sin(t * 10)
    if action == "shock": right, left = -0.8, math.pi + 0.8
    limb(pen, x+86, y+142, right, bend)
    limb(pen, x-86, y+142, left, -bend if action == "shock" else 0.15)
    hy = y + 18 + 3 * math.sin(t * 3 + 1)
    pen.oval(x, hy, 92, 92, SKIN)
    pen.d.chord([(x-92)*S, (hy-92)*S, (x+92)*S, (hy+92)*S], 190, 350, fill=HAIR)
    pen.poly([(x-91, hy-15), (x-50, hy-42), (x, hy-55), (x+50, hy-44), (x+91, hy-17), (x+60, hy-60), (x-60, hy-60)], HAIR, None)
    look = 8 if action == "point" else 5 * math.sin(t * 0.9)
    blink = t % 3.2 > 3.05
    for side in (-1, 1):
        ex, ey = x + side*42, hy + 8
        if blink:
            pen.line([(ex-15, ey), (ex+15, ey)], HAIR, 4)
        else:
            pen.oval(ex, ey, 17, 17, "white")
            pen.oval(ex + look, ey, 11, 11, HAIR, None)
        if mood in ("sad", "angry"):
            tilt = 9 if mood == "angry" else -9
            pen.line([(ex-18, ey-27-tilt*side), (ex+18, ey-27+tilt*side)], HAIR, 5)
    open_ = abs(math.sin(t * 11)) * 11
    if action == "shock": pen.oval(x, hy+52, 13, 17, "#6b2b2b")
    elif action != "idle" and open_ > 3: pen.oval(x, hy+52, 15, open_, "#6b2b2b")
    elif mood == "sad": pen.line([(x-18, hy+58), (x, hy+48), (x+18, hy+58)], HAIR, 4)
    else: pen.line([(x-18, hy+48), (x, hy+57), (x+18, hy+48)], HAIR, 4)

def background(pen, kind, t):
    def fill(a, b=None, split=850):
        pen.box(-5, -5, W+5, H+5, a, 0, None)
        if b: pen.box(-5, split, W+5, H+5, b, 0, None)
    if kind == "night":
        fill("#1d1c48", "#2c2a52", 950)
        r = random.Random(4)
        for _ in range(60):
            n = r.uniform(0, 6)
            pen.oval(r.uniform(0, W), r.uniform(0, 700), *[2 + math.sin(t*2+n)] * 2, "white", None)
        pen.oval(590, 180, 65, 65, "#fff2b0", None)
    elif kind in ("street", "forest", "river"):
        fill("#bfe3f7", "#5a9c45", 800)
        for cx in (130, 480):
            x = (cx + t * 18) % (W + 200) - 100
            for dx, r in ((-45, 30), (0, 45), (45, 30)): pen.oval(x+dx, 200, r, r, "white", None)
        if kind == "forest":
            for x in (60, 190, 560, 690):
                pen.box(x-15, 650, x+15, 850, "#7a5230")
                pen.oval(x, 600, 85, 110, "#2f7d42")
        elif kind == "street":
            for i, x in enumerate((20, 190, 450, 600)):
                top = 430 + i % 2 * 100
                pen.box(x, top, x+130, 800, ("#d9a066", "#b56b5a")[i % 2])
                for wy in range(top+30, 740, 90):
                    for wx in (x+20, x+75): pen.box(wx, wy, wx+35, wy+45, "#aee0ff", 3)
        else:
            pen.box(-5, 920, W+5, H+5, "#2f77bd", 0, None)
            for i in range(40):
                x, y = (i*137 + t*60) % W, 950 + i % 8 * 40
                pen.line([(x, y), (x+25, y-6), (x+50, y)], "#bfe0f5", 3)
    else:
        fill("#e8d3b8", "#98714f", 850)
        pen.box(60, 170, 230, 370, "#86c5ee", 4, "#6b4a2e")
        pen.line([(145, 170), (145, 370)], "#6b4a2e", 8)
        pen.line([(60, 270), (230, 270)], "#6b4a2e", 8)

def prop(pen, kind, x, y, t):
    y += 8 * math.sin(t * 2.5)
    if kind == "box":
        pen.box(x-90, y-50, x+90, y+80, "#9b6a38")
        pen.box(x-100, y-85, x+100, y-45, "#b98248")
        pen.box(x-18, y-62, x+18, y-20, "#ffd23e")
    elif kind == "money":
        for i in range(9):
            a = i * 0.7 + t
            cx, cy = x + 90*math.cos(a)*(i % 3)/2, y + 60*math.sin(a*1.3) - i*6
            pen.oval(cx, cy, 30, 30, "#ffd23e", "#a87a10")
            pen.oval(cx, cy, 18, 18, "#ffe680", None)
    elif kind == "key":
        pen.oval(x-60, y, 42, 42, "#ffd23e")
        pen.oval(x-60, y, 18, 18, "#e8d3b8")
        for b in ((x-20, y-12, x+95, y+12), (x+45, y, x+65, y+45), (x+75, y, x+95, y+35)):
            pen.box(*b, "#ffd23e", 3)
    elif kind == "door":
        pen.box(x-95, y-200, x+95, y+190, "#7a4a2a", 6)
        for top in (y-170, y+10): pen.box(x-65, top, x+65, top+150, "#8d5a36", 6)
        pen.oval(x+65, y, 13, 13, "#ffd23e")
    elif kind == "button":
        pen.box(x-95, y+20, x+95, y+75, "#777d88")
        pen.oval(x, y+10, 68, 38 + 6*math.sin(t*6), "#e23b3b")
    elif kind == "bulb":
        for i in range(12):
            a = i*math.pi/6 + t
            pen.line([(x+105*math.cos(a), y+105*math.sin(a)), (x+145*math.cos(a), y+145*math.sin(a))], "#ffd23e", 8)
        pen.oval(x, y, 80, 80, "#ffe86b")
        pen.box(x-35, y+75, x+35, y+125, "#999999")
    else:
        pen.oval(x, y, 110, 82, "white")
        for i in range(3): pen.oval(x - 80 - i*25, y + 90 + i*30, 17 - i*4, 17 - i*4, "white")
        pen.text(x, y, "؟", 80)

# الكلمات التي تحدد محتوى المشهد
BACK = {"night": "ليل|ظلام|قمر|نجوم|حلم", "forest": "غابة|شجر|جبل", "river": "نهر|بحر|ماء|شاطئ",
        "street": "شارع|مدينة|سوق|خارج|طريق"}
PROPS = {"box": "صندوق|هدية|علبة", "money": "مال|ذهب|كنز|ثروة|ثراء|نقود", "key": "مفتاح|قفل",
         "door": "باب|غرفة سرية", "button": "زر|ضغط", "bulb": "فكرة|اختراع|كهرباء|ضوء|اكتشف"}
ACTIONS = {"shock": "صدم|فجأة|خوف|مرعب|صرخ|انفجر", "wave": "مرحب|أهلا|وداع|تابع|اشترك", "point": "انظر|هذا|هذه|هنا|أشار"}
MOODS = {"sad": "حزن|حزين|بكى|خسر|ندم", "angry": "غضب|غاضب|تحدي"}

def pick(table, text, default):
    for name, words in table.items():
        if any(w in text for w in words.split("|")):
            return name
    return default

def render(path, look, words, length, index=0):
    """look: وصف المشهد، words: الكلام المنطوق. ينتج فيديو صامت طولي"""
    full = look + " " + words
    back = pick(BACK, full, "room")
    thing = pick(PROPS, full, "question" if "؟" in words else "")
    action = pick(ACTIONS, full, ("talk", "point", "talk", "wave")[index % 4])
    mood = pick(MOODS, full, "")
    tokens = words.split()
    chunks = [" ".join(tokens[i:i+5]) for i in range(0, len(tokens), 5)] or [""]
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264",
                           "-pix_fmt", "yuv420p", path], stdin=subprocess.PIPE)
    side = -1 if index % 2 else 1
    for f in range(int(length * FPS)):
        t = f / FPS
        pen = Pen()
        background(pen, back, t)
        enter = min(1, t / 0.6)
        x = 360 - side * 150 if thing else 360
        x = -150 + (x + 150) * enter if index % 3 == 0 else x
        if thing:
            prop(pen, thing, 360 + side * 170, 560, t)
        character(pen, x, 1050, t, mood, action)
        pen.text(360, 1150, chunks[min(len(chunks)-1, int(t / length * len(chunks)))], 40)
        ff.stdin.write(pen.img.resize((W, H), Image.LANCZOS).tobytes())
    ff.stdin.close()
    if ff.wait():
        raise RuntimeError("ffmpeg failed")
