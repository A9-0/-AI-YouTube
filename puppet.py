import array, math, random, re, subprocess, wave
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H, FPS, S = 720, 1280, 15, 1
SKIN, HAIR, SHIRT, PANTS, SHOE, LINE = "#f8d9bc", "#2c2d27", "#53cee0", "#2f2f2f", "#51351f", "#6b6b6b"
# أسلوب ملف المهارات: خط بنفسجي غامق، ظل ناعم، خلفية مغبشة. False يرجع الشكل القديم
SKILL_STYLE = True
if SKILL_STYLE:
    LINE = "#6b6b6b"  # نفس خط صورة الشخصية
OUTLINE = 4 if SKILL_STYLE else 2
FONTS = ["/usr/share/fonts/truetype/noto/NotoNaskhArabic-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]

def font(size):
    for f in FONTS:
        try:
            return ImageFont.truetype(f, size * S)
        except OSError:
            pass
    return ImageFont.load_default(size * S)

LAND = False  # True: فيديو بالعرض 1280×720
K, X0, Y0 = 0.8, -440, 300  # تصغير المشهد وإزاحته داخل الإطار العرضي

def to_px(x):
    return (x - X0) * K * S if LAND else x * S

class Wide:
    """يحوّل إحداثيات المشهد الطولي إلى الإطار العرضي"""
    def __init__(self, draw, pen):
        self.draw, self.pen = draw, pen
    def pt(self, x, y):
        return ((x + (self.pen.dx - X0) * S) * K, (y - Y0 * S) * K)
    def __getattr__(self, name):
        def call(xy, *args, **kw):
            if name == "text":
                xy = self.pt(*xy)
            elif isinstance(xy[0], (tuple, list)):
                xy = [self.pt(*p) for p in xy]
            else:
                xy = [v for i in range(0, len(xy), 2) for v in self.pt(xy[i], xy[i+1])]
            if kw.get("width"):
                kw["width"] = max(1, int(kw["width"] * K))
            if name == "rounded_rectangle" and args:
                args = (args[0] * K,) + args[1:]
            getattr(self.draw, name)(xy, *args, **kw)
        return call

class Pen:
    def __init__(self):
        self.dx = 0
        self.img = Image.new("RGB", (1280 * S, 720 * S) if LAND else (W * S, H * S))
        self.d = ImageDraw.Draw(self.img, "RGBA")  # RGBA للظلال الشفافة
        if LAND:
            self.d = Wide(self.d, self)
    def p(self, pts): return [(x * S, y * S) for x, y in pts]
    def poly(self, pts, fill, line=LINE):
        self.d.polygon(self.p(pts), fill=fill, outline=line, width=OUTLINE * S if line else 0)
    def blur(self):
        """تغبيش الخلفية قبل رسم الشخصيات (على نسخة مصغرة للسرعة)"""
        small = self.img.reduce(2).filter(ImageFilter.GaussianBlur(1.5))
        self.img.paste(small.resize(self.img.size, Image.BILINEAR))
    def oval(self, x, y, rx, ry, fill, line=LINE):
        self.d.ellipse([(x-rx)*S, (y-ry)*S, (x+rx)*S, (y+ry)*S], fill=fill, outline=line, width=OUTLINE * S if line else 0)
    def box(self, x0, y0, x1, y1, fill, r=8, line=LINE):
        self.d.rounded_rectangle([x0*S, y0*S, x1*S, y1*S], r * S, fill=fill, outline=line, width=OUTLINE * S if line else 0)
    def line(self, pts, fill, w):
        self.d.line(self.p(pts), fill=fill, width=int(w * S), joint="curve")
    def text(self, x, y, s, size, fill="#ffd83a"):
        self.d.text((x*S, y*S), s, font=font(size), fill=fill, anchor="mm", direction="rtl",
                    stroke_width=5 * S, stroke_fill="#1c1608")

HEAD_K, HEAD_UP = 1.0, 0  # حجم الرأس ومقدار رفعه: نسب شخصية كاملة لا طفل صغير

class HeadPen:
    """يرسم الرأس وما عليه أصغر وأعلى، بنفس أوامر Pen"""
    def __init__(self, pen, x, y):
        self.pen, self.x, self.y = pen, x, y
        self.d = self
    def p(self, pts): return [(a * S, b * S) for a, b in pts]
    def xy(self, px, py):
        return self.x + (px - self.x) * HEAD_K, self.y - HEAD_UP + (py - self.y) * HEAD_K
    def pts(self, c):  # إحداثيات مضروبة في S
        flat = [v for q in c for v in (q if isinstance(q, (tuple, list)) else (q,))]
        out = []
        for i in range(0, len(flat), 2):
            a, b = self.xy(flat[i] / S, flat[i+1] / S)
            out.append((a * S, b * S))
        return out
    def oval(self, x, y, rx, ry, fill, line=LINE):
        self.pen.oval(*self.xy(x, y), rx * HEAD_K, ry * HEAD_K, fill, line)
    def box(self, x0, y0, x1, y1, fill, r=8, line=LINE):
        self.pen.box(*self.xy(x0, y0), *self.xy(x1, y1), fill, r * HEAD_K, line)
    def line(self, c, fill=None, w=1, width=None, **kw):
        if width is None:  # خط بإحداثيات عادية
            self.pen.line([self.xy(*q) for q in c], fill, w * HEAD_K)
        else:
            self.pen.d.line(self.pts(c), fill=fill, width=width, **kw)
    def poly(self, c, fill, line=LINE):
        self.pen.poly([self.xy(*q) for q in c], fill, line)
    def polygon(self, c, **kw): self.pen.d.polygon(self.pts(c), **kw)
    def arc(self, c, a, b, **kw): self.pen.d.arc(self.pts(c), a, b, **kw)
    def chord(self, c, a, b, **kw): self.pen.d.chord(self.pts(c), a, b, **kw)
    def ellipse(self, c, **kw): self.pen.d.ellipse(self.pts(c), **kw)

def limb(pen, x, y, angle, bend, pose="open"):
    """ذراع منفصلة عن الجسم: كُم ثم فجوة صغيرة ثم ساعد ويد"""
    def at(px, py, a, d): return px + d * math.cos(a), py + d * math.sin(a)
    def bar(a, p, q, w, fill):
        nx, ny = -math.sin(a) * w, math.cos(a) * w
        pen.poly([(p[0]+nx, p[1]+ny), (q[0]+nx, q[1]+ny), (q[0]-nx, q[1]-ny), (p[0]-nx, p[1]-ny)], fill)
    elbow = at(x, y, angle, 60)
    bar(angle, (x, y), elbow, 16, SHIRT)
    a2 = angle + bend
    start = at(*elbow, a2, 3)
    hand = at(*elbow, a2, 82)
    bar(a2, start, hand, 8, SKIN)
    hx, hy = hand
    pen.oval(hx, hy, 11, 11, SKIN)

AGE = 0    # 0 شاب صغير، 1 ثلاثيني (شنب ودقن)، 2 مسن (شعر أبيض)
KIND = ""  # "" بشر، وإلا نوع الجماد لكل شخصيات القصة
HERO_SHIRT = "#53cee0"
OBJECTS = {"car": "سيارات|عربيات|سياره|عربيه", "pen": "اقلام|قلم", "ball": "كرات|كره", "cup": "اكواب|كوب", "book": "كتب|كتاب"}

def plain(text):
    """بدون تشكيل وبتوحيد الهمزات والتاء المربوطة"""
    text = re.sub(r"[\u064B-\u0652\u0640]", "", text)
    return re.sub("[أإآ]", "ا", text).replace("ة", "ه")

def kind_of(story):
    """هل أبطال القصة جماد؟ مثل: نحن أقلام / في مدينة السيارات"""
    t = plain(story)
    for kind, words in OBJECTS.items():
        if re.search(r"(نحن|كلنا|انا|مدينه|عالم|مملكه|بلده)\s+(مجرد\s+)?(ال)?(" + words + r")(?![\u0621-\u064A])", t):
            return kind
    return ""

def age_of(words):
    """عمر البطل من كلامه عن نفسه فقط"""
    t = plain(words)
    me = r"(عمري|بلغت|وصلت|اصبحت|صرت|دخلت|وانا في|وانا)\s+(\S+\s+){0,2}?"
    if re.search(me + r"(ال)?(ستين|ستون|سبعين|سبعون|ثمانين|ثمانون|عجوز|عجوزا|شيخ|شيخا)", t):
        return 2
    if re.search(me + r"(ال)?(ثلاثين|ثلاثون|اربعين|اربعون|خمسين|خمسون)", t):
        return 1
    return 0

def thing(pen, x, ground, t, mood, action):
    """شخصية من الجماد بنفس أسلوب العينين واليدين المنفصلتين"""
    color, b = SHIRT, 4 * math.sin(t * 3)
    fy = ground - 260 + b  # مستوى الوجه
    if KIND == "car":
        pen.box(x-75, fy-95, x+75, fy+10, color, 40)
        pen.box(x-120, fy-20, x+120, ground-45, color, 36)
        for side in (-1, 1):
            pen.oval(x+side*70, ground-40, 40, 40, "#2b2b2b", None)
            pen.oval(x+side*70, ground-40, 16, 16, "#bbbbbb", None)
        fy, hands = fy-45, fy+90
    else:
        if KIND == "pen":
            pen.box(x-55, fy-110, x+55, ground-95, color, 18)
            pen.poly([(x-55, ground-95), (x+55, ground-95), (x, ground-10)], SKIN)
            pen.poly([(x-18, ground-45), (x+18, ground-45), (x, ground-10)], "#333333", None)
            pen.box(x-58, fy-150, x+58, fy-108, "#f28ba8", 12)
        elif KIND == "ball":
            pen.oval(x, ground-190, 130, 130, color)
            fy = ground - 215 + b
        elif KIND == "cup":
            pen.poly([(x-95, fy-90), (x+95, fy-90), (x+68, ground-40), (x-68, ground-40)], color)
            pen.d.arc([(x+60)*S, (fy-20)*S, (x+140)*S, (fy+90)*S], 270, 90, fill=color, width=20*S)
        else:
            pen.box(x-95, fy-120, x+95, ground-40, color, 10)
            pen.box(x-80, fy-105, x-62, ground-55, "#ffffff", 4, None)
        hands = fy + 70
        for side in (-1, 1): pen.oval(x+side*35, ground-8, 24, 11, "#2b2b2b", None)
    swing = 8 * math.sin(t * 4)
    for side in (-1, 1):
        up = 110 if action == "shock" or (action in ("point", "wave") and side == 1) else 0
        pen.oval(x+side*150, hands-up+swing*side, 17, 17, SKIN)
    for side in (-1, 1):
        pen.oval(x+side*32, fy, 22, 24, "white")
        pen.oval(x+side*32+4*math.sin(t), fy+2, 11, 12, "#222222", None)
        if mood == "angry": pen.line([(x+side*12, fy-26), (x+side*52, fy-40)], "#222222", 6)
    mouth = mouth_open(t, 10)
    if action != "idle" and mouth > 3: pen.oval(x, fy+48, 14, mouth, "#6b2b2b", None)
    else: pen.d.arc([(x-22)*S, (fy+28)*S, (x+22)*S, (fy+56)*S], 30, 150, fill="#222222", width=5*S)

VOICE = None  # قوة الصوت في الإطار الحالي من 0 إلى 1

def voice_levels(path, frames):
    """قوة الصوت لكل إطار من ملف المشهد، لتحريك الفم مع الكلام فقط"""
    with wave.open(path) as f:
        rate, pcm = f.getframerate(), array.array("h", f.readframes(f.getnframes()))
    step = rate / FPS
    rms = []
    for i in range(frames):
        part = pcm[int(i*step):int((i+1)*step)]
        rms.append(math.sqrt(sum(v*v for v in part) / len(part)) if part else 0)
    peak = sorted(rms)[int(len(rms) * 0.95)] or 1
    return [0 if v < max(250, peak * 0.12) else min(1, v / peak) for v in rms]

def mouth_open(t, size):
    if VOICE is None:
        return abs(math.sin(t * 11)) * size
    return (4 + VOICE * size) if VOICE else 0

WALK = 0.0   # 0 واقف، 1 يمشي، 2 يجري
JUMP = 0.0   # ارتفاع القفزة
ARMS = {}    # زوايا الأذرع السابقة لحركة ناعمة
_VIG = None

def vignette(img):
    """تعتيم خفيف للأطراف يعطي عمقاً"""
    global _VIG
    if _VIG is None or _VIG.size != img.size:
        m = Image.new("L", (90, 160), 90)
        ImageDraw.Draw(m).ellipse([-18, -5, 108, 165], fill=0)
        _VIG = m.filter(ImageFilter.GaussianBlur(16)).resize(img.size)
    img.paste((10, 10, 30), mask=_VIG)

def shadow(pen, x, ground, width):
    for grow, a in ((1.25, 28), (1.0, 45)):
        pen.d.ellipse([(x-width*grow)*S, (ground-14*grow)*S, (x+width*grow)*S, (ground+20*grow)*S], fill=(0, 0, 0, a))

def leg(pen, hip, foot, turn):
    """فخذ وساق بمفصل ركبة ينثني ناحية المشي"""
    dx, dy = foot[0] - hip[0], foot[1] - hip[1]
    d = max(1, math.hypot(dx, dy))
    seg = 87.0
    out = math.sqrt(max(0, seg*seg - (min(d, 2*seg)/2)**2)) * abs(turn)
    nx, ny = dy / d, -dx / d  # عمودي على الرجل
    if nx * turn < 0: nx, ny = -nx, -ny
    knee = ((hip[0] + foot[0]) / 2 + nx * out, (hip[1] + foot[1]) / 2 + ny * out)
    def side(a, b):  # العمودي على القطعة
        vx, vy = b[0] - a[0], b[1] - a[1]
        n = max(1, math.hypot(vx, vy))
        return -vy / n, vx / n
    a, c = side(hip, knee), side(knee, foot)
    m = ((a[0] + c[0]) / 2, (a[1] + c[1]) / 2)
    pts = [(hip, a, 26), (knee, m, 21), (foot, c, 17)]
    # رجل واحدة متصلة بلا وصلة ظاهرة عند الركبة
    pen.poly([(p[0]+v[0]*w, p[1]+v[1]*w) for p, v, w in pts] + [(p[0]-v[0]*w, p[1]-v[1]*w) for p, v, w in reversed(pts)], PANTS, LINE)

def character(pen, x, ground, t, mood="", action="talk"):
    shadow(pen, x, ground, 95 - min(45, JUMP * 0.4))
    ground -= JUMP + (7 * WALK * abs(math.sin(t * 9 * WALK)) if WALK and not (PLANT and SHIRT == HERO_SHIRT) else 0)
    if KIND:
        return thing(pen, x, ground, t, mood, action)
    age = AGE if SHIRT == HERO_SHIRT else 0  # العمر للبطل فقط
    bob = 3 * math.sin(t * 3)
    walking = PLANT and SHIRT == HERO_SHIRT
    if walking:
        bob -= (PLANT[2] + PLANT[3]) * 0.35  # ارتفاع خفيف مع كل خطوة
    turn = PLANT[4] if PLANT and SHIRT == HERO_SHIRT else 0.0
    for side in (-1, 1):
        phase = math.sin(t * 9 * max(1, WALK) + (0 if side > 0 else math.pi)) if WALK else 0
        step, lift = 26 * WALK * phase, 18 * WALK * max(0, phase)  # خطوة ورفع القدم
        if PLANT and SHIRT == HERO_SHIRT:
            step, lift = (PLANT[0], PLANT[2]) if side < 0 else (PLANT[1], PLANT[3])
        if JUMP > 5: lift = 30
        leg(pen, (x + side*28, ground - 180 + bob * 0.5), (x + side*40 + step, ground - 9 - lift), turn)
        pen.oval(x + side*44 + step + 9*turn, ground - lift, 26, 11, SHOE, None)
    pen.poly([(x-55, ground-336+bob), (x+55, ground-336+bob), (x+55, ground-174), (x-55, ground-174)], SHIRT)
    pen.d.polygon(pen.p([(x+22, ground-334+bob), (x+53, ground-334+bob), (x+53, ground-176), (x+30, ground-176)]), fill=(0, 0, 0, 30))
    x += 7 * turn  # ميلة خفيفة للأمام
    swing = 0.07 * math.sin(t * 4)
    right, left = 1.33 + swing, math.pi - 1.33 + swing
    if action == "point": right = 0.45 + swing
    if action == "wave": right = -0.8 + 0.4 * math.sin(t * 10)
    if action == "shock": right, left = -0.7, math.pi + 0.7
    if WALK:
        arm = 0.55 * math.sin(t * 9 * max(1, WALK))
        right, left = 1.35 + arm, math.pi - 1.35 + arm
    if walking:
        arm = max(-0.45, min(0.45, (PLANT[0] - PLANT[1]) / 180))
        right, left = 1.35 + arm, math.pi - 1.35 + arm
    if JUMP > 5: right, left = -0.9, math.pi + 0.9
    if action in ("point", "wave") and t < 0.15: right += 0.3  # تمهيد قبل الحركة
    old_r, old_l = ARMS.get(SHIRT, (right, left))
    right, left = old_r + (right - old_r) * 0.25, old_l + (left - old_l) * 0.25
    ARMS[SHIRT] = (right, left)
    limb(pen, x+72, ground-327+bob, right, 0.04, "point" if action == "point" else "fist" if "angry" in mood else "hold" if "scared" in mood else "open")
    limb(pen, x-72, ground-327+bob, left, -0.04, "fist" if "angry" in mood else "open")
    hy = ground - 430 + bob + 2 * math.sin(t * 3 + 1)
    x += 4 * turn
    pen = HeadPen(pen, x, hy)
    fx = 15 * turn  # ملامح الوجه تلف ناحية المشي
    pen.oval(x, hy, 89, 89, SKIN)
    if SKILL_STYLE:  # ظل ناعم ولمعة على الرأس
        pen.d.arc([(x-72)*S, (hy-72)*S, (x+72)*S, (hy+72)*S], 200, 235, fill=(255, 255, 255, 150), width=7*S)
    hair = "#eeeeee" if age == 2 else HAIR
    if age:  # دقن على أسفل الوجه، والفم يرسم فوقها
        beard = "#eeeeee" if age == 2 else "#3a302a"
        pen.d.chord([(x-78)*S, (hy-12)*S, (x+78)*S, (hy+98)*S], 20, 160, fill=beard)
        pen.oval(x, hy+57, 30, 17, SKIN, None)
    lag = 0  # الشعر ثابت على الرأس
    top = [(x + 89*math.cos(math.radians(d)), hy + lag + 89*math.sin(math.radians(d))) for d in range(192, 349, 6)]
    pen.poly(top + [(x+55, hy-37), (x-5, hy-48), (x-60, hy-37)], hair, None)
    if age:
        for side in (-1, 1): pen.poly([(x, hy+38), (x+side*40, hy+40), (x+side*30, hy+52), (x, hy+48)], beard, None)
    look = 7 * turn if turn else 7 if action == "point" else 4 * math.sin(t * 0.9)
    blink = t % 3.2 > 3.05
    for side in (-1, 1):
        ex, ey = x + side*48 + fx, hy + 10
        if blink:
            pen.line([(ex-16, ey), (ex+16, ey)], HAIR, 4)
        else:
            pen.oval(ex, ey, 19, 19, "white")
            pen.oval(ex + look, ey + 1, 11, 11, "#222222", None)  # لون العين ثابت
        if action == "shock" or "wow" in mood or JUMP > 5:  # حواجب مرفوعة
            pen.line([(ex-16, ey-32), (ex, ey-37), (ex+16, ey-32)], HAIR, 5)
        elif "sad" in mood or "scared" in mood:
            pen.line([(ex-16, ey-28-7*side), (ex+16, ey-28+7*side)], HAIR, 5)
        if "happy" in mood:
            pen.oval(ex + side*12, ey+30, 13, 8, (255, 120, 120, 90), None)
        if "tired" in mood:
            pen.box(ex-20, ey-21, ex+20, ey-4, SKIN, 6, None)
            pen.line([(ex-19, ey-4), (ex+19, ey-4)], LINE, 4)
        if "cry" in mood:
            drop = (t * 90 + side * 20) % 60
            pen.oval(ex + side*6, ey+26+drop, 6, 10, "#5ab4ff", None)
        if "angry" in mood:
            pen.line([(ex-18, ey-28-8*side), (ex+18, ey-28+8*side)], HAIR, 5)
    if "scared" in mood:
        pen.oval(x+70, hy-20+(t*30)%25, 7, 11, "#8fd0ff", None)
    mouth = mouth_open(t, 9)
    if action == "shock" and VOICE != 0: pen.oval(x+fx, hy+56, 11, 14, "#6b2b2b", None)
    elif action != "idle" and mouth > 3 and SKILL_STYLE:
        level = VOICE if VOICE is not None else abs(math.sin(t * 11))
        alt = int(t * 6) % 2
        rx, ry = ((13, 3) if alt else (15, 6)) if level < 0.35 else ((9, 11) if alt else (14, 8)) if level < 0.65 else (15, 14)
        pen.oval(x+fx, hy+57, rx, ry, "#6b2b2b", LINE)
        if ry == 3: pen.line([(x+fx-10, hy+56), (x+fx+10, hy+56)], "#ffffff", 3)
    elif action != "idle" and mouth > 3: pen.oval(x+fx, hy+57, 12, mouth, "#6b2b2b", None)
    elif "sad" in mood or "angry" in mood or "scared" in mood: pen.line([(x+fx-20, hy+66), (x+fx, hy+55), (x+fx+20, hy+66)], "#222222", 5)
    else: pen.d.arc([(x+fx-22)*S, (hy+36)*S, (x+fx+22)*S, (hy+64)*S], 30, 150, fill="#222222", width=5*S)

HOOK = ""  # العنوان الثابت أعلى الفيديو

FEELS = []  # [(مكان الشعور في المشهد من 0 إلى 1، "angry and sad")]
FACES = {"angry": "angry", "sad": "sad", "crying": "sad cry", "happy": "happy", "laughs": "happy", "affectionate": "happy",
         "tender": "happy", "proud": "happy", "hopeful": "happy", "grateful": "happy", "relieved": "happy", "excited": "happy wow",
         "scared": "scared", "nervous": "scared", "worried": "scared", "amazed": "wow", "shocked": "wow scared",
         "tired": "tired", "regretful": "sad", "desperate": "sad cry", "longing": "sad", "embarrassed": "tired"}

def set_feels(tagged):
    """يقرأ علامات [angry and sad] من الكلام ويحدد مكانها"""
    parts = re.split(r"\[([a-z ]+)\]", tagged)
    total = sum(map(len, parts[::2])) or 1
    FEELS.clear()
    for i in range(1, len(parts), 2):
        FEELS.append((sum(map(len, parts[:i:2])) / total, parts[i]))

def face_at(progress, default):
    mood = default
    for where, tag in FEELS:
        if where <= progress + 0.02:
            mood = " ".join(FACES.get(x, "") for x in tag.split(" and ")).strip()
    return mood

def speakers(tokens):
    """من يتكلم عند كل كلمة: البطل، الطرف الآخر، أو الراوي"""
    who, out = "", []
    for w in tokens:
        k = re.sub(r"[^\u0621-\u064A]", "", w)
        if re.match(r"^[وف]?(قلت|سألت|صرخت|أجبت|رددت)", k):
            who = "hero"
        elif re.match(r"^[وف]?(قال|سأل|صرخ|أجاب|رد$|ردت)", k):
            who = "other"
        out.append(who)
        if w.endswith((".", "!", "؟")):
            who = ""
    return out

VEIL = ("#b25a7d", "#8f3f62")

def accessory(pen, x, t, style):
    """إكسسوارات مختلفة لكل شخصية مساعدة (نفس حساب مكان الرأس في character)"""
    body = 1060 + 3 * math.sin(t * 3)
    hy = 1060 - 430 + 3 * math.sin(t * 3) + 2 * math.sin(t * 3 + 1)
    body_pen, pen = pen, HeadPen(pen, x, hy)
    if style == "hijab":
        ring = lambda r, a, b, dy=0: [(x + r*math.cos(math.radians(d)), hy + dy + r*math.sin(math.radians(d))) for d in range(a, b, 10 if b > a else -10)]
        dress, veil, fold, trim = SHIRT, VEIL[0], VEIL[1], "#f2d68a"
        # فستان طويل واسع من تحت
        body_pen.poly([(x-50, body-336), (x+50, body-336), (x+62, body-220), (x+88, body-26), (x+45, body-16), (x, body-22),
                       (x-45, body-16), (x-88, body-26), (x-62, body-220)], dress)
        body_pen.d.line(body_pen.p([(x-84, body-44), (x-40, body-36), (x, body-42), (x+40, body-36), (x+84, body-44)]), fill=trim, width=8*S, joint="curve")
        for dx in (-30, 34):
            body_pen.d.line(body_pen.p([(x+dx*0.6, body-190), (x+dx*1.4, body-55)]), fill=(0, 0, 0, 45), width=5*S)
        # طرحة تغطي الرأس والكتفين
        # الجزء المنسدل على الصدر (أسفل الوجه)
        pen.poly([(x-80, hy+52), (x-48, hy+82), (x, hy+92), (x+48, hy+82), (x+80, hy+52), (x+92, hy+90), (x+66, hy+138),
                  (x+22, hy+166), (x-30, hy+152), (x-78, hy+122), (x-92, hy+84)], veil)
        # إطار حول الوجه يغطي الشعر كله
        outer, inner = ring(106, 140, 401), ring(78, 400, 139, 8)
        pen.poly(outer + inner, veil, None)
        pen.d.line(pen.p(ring(79, 135, 406, 8)), fill=trim, width=5*S, joint="curve")
        cover = ring(98, 195, 346) + [(x+72, hy-24), (x+30, hy-38), (x, hy-41), (x-30, hy-38), (x-72, hy-24)]
        pen.poly(cover, veil, None)
        for a, b in (((-70, 100), (-22, 146)), ((64, 104), (30, 150)), ((-88, -20), (-84, 50))):
            pen.d.line(pen.p([(x+a[0], hy+a[1]), (x+b[0], hy+b[1])]), fill=fold, width=4*S)
    elif style == "tie":
        body_pen.poly([(x-12, body-332), (x+12, body-332), (x+18, body-250), (x, body-228), (x-18, body-250)], "#8a2f3b")
        for side in (-1, 1): pen.poly([(x, hy+40), (x+side*34, hy+34), (x+side*24, hy+48)], "#3a2a1a", None)
    elif style == "glasses":
        for side in (-1, 1):
            pen.d.ellipse([(x+side*48-30)*S, (hy-20)*S, (x+side*48+30)*S, (hy+40)*S], outline="#222222", width=5*S)
        pen.line([(x-18, hy+8), (x+18, hy+8)], "#222222", 5)
        for i in range(-3, 4): pen.oval(x+i*24, hy-78+abs(i)*6, 22, 22, "#6b3f22", None)
    elif style == "cap":
        top = [(x + 92*math.cos(math.radians(d)), hy - 28 + 76*math.sin(math.radians(d))) for d in range(180, 361, 10)]
        pen.poly(top, "#e23b3b")
        pen.poly([(x+40, hy-40), (x+138, hy-30), (x+135, hy-14), (x+40, hy-26)], "#b52a2a")
        pen.oval(x, hy-104, 11, 11, "#ffd23e", None)
    elif style == "scarf":
        body_pen.box(x-62, body-348, x+62, body-316, "#f2c230", 12, None)
        body_pen.poly([(x+20, body-325), (x+52, body-325), (x+62, body-240), (x+30, body-240)], "#f2c230", None)
    elif style == "headphones":
        pen.d.arc([(x-102)*S, (hy-102)*S, (x+102)*S, (hy+102)*S], 180, 360, fill="#333a55", width=14*S)
        for side in (-1, 1): pen.box(x+side*92-18, hy-20, x+side*92+18, hy+38, "#ff7043", 14)
    elif style == "hat":
        pen.box(x-66, hy-165, x+66, hy-68, "#7a5230", 16)
        pen.box(x-120, hy-80, x+120, hy-58, "#6a4527", 10)
        pen.box(x-66, hy-100, x+66, hy-80, "#e8c34a", 2, None)
        for side in (-1, 1): pen.poly([(x, hy+38), (x+side*44, hy+30), (x+side*34, hy+48)], "#3a2a1a", None)

STYLES = ("glasses", "cap", "scarf", "headphones", "hat")

PEOPLE = {"mother": ("#2f7f7a", "#b25a7d", "#8f3f62", "hijab"), "grandma": ("#6b5b8f", "#c9c3d6", "#9d95b5", "hijab"),
          "sister": ("#e8a04a", "#5f8fd0", "#3f6fae", "hijab"), "father": ("#5d6d8a", None, None, "tie"),
          "grandpa": ("#8a7a62", None, None, "glasses"), "friend": ("#e8667a", None, None, "cap")}

def person(pen, x, t, who, action="idle", mood="happy"):
    """شخص من العائلة أو صديق بلبس ثابت"""
    global SHIRT, HAIR, VEIL
    old = SHIRT, HAIR, VEIL
    dress, veil, fold, style = PEOPLE[who]
    SHIRT, HAIR = dress, "#dddddd" if who == "grandpa" else "#3b2a20"
    if veil: VEIL = (veil, fold)
    character(pen, x, 1060, t, mood, action)
    accessory(pen, x, t, style)
    SHIRT, HAIR, VEIL = old

FOCUS = []  # [(من، إلى، الشخص)] لقطة على شخص يتكلم عنه الراوي

def friend(pen, x, t, seed, action="idle", woman=False):
    """شخصية مساعدة: لون وإكسسوار ثابتين طوال الفيديو"""
    if woman and not KIND:
        return person(pen, x, t + seed, "mother", action, "")
    global SHIRT, HAIR
    old = SHIRT, HAIR
    SHIRT = ("#e8667a", "#8d6fd1", "#f2a93b", "#4fae6b")[seed % 4]
    HAIR = ("#6b3f22", "#202020", "#8a8a8a", "#a5561f")[seed % 4]
    character(pen, x, 1060, t + seed, "", action)
    if not KIND:
        accessory(pen, x, t + seed, STYLES[seed % len(STYLES)])
    SHIRT, HAIR = old

def wizard(pen, x, t, action="idle"):
    """معلم / ساحر: رداء وقبعة ولحية، برأس ويدين منفصلين"""
    global SHIRT, PANTS
    old = SHIRT, PANTS
    SHIRT, PANTS = "#56378c", "#56378c"
    character(pen, x, 1060, t + 2, "", action)
    y = 1060 - 430 + 3 * math.sin((t + 2) * 3)
    if KIND:
        SHIRT, PANTS = old
        return
    pen.poly([(x-45, y+55), (x+45, y+55), (x, y+150)], "#eeeeee", None)
    pen.poly([(x-105, y-45), (x+105, y-45), (x, y-230)], "#56378c")
    pen.oval(x, y-125, 14, 14, "#ffd23e", None)
    SHIRT, PANTS = old

def effect(pen, kind, x, t):
    """تأثيرات القوى: نار، ثلج، برق، ماء، صخر"""
    if kind == "fire":
        for i in range(12):
            fx, h = 50 + i*57, 130 + 60*math.sin(t*9 + i*2)
            pen.poly([(fx-45, 1050), (fx, 1050-h), (fx+45, 1050)], "#ff8a1f", None)
            pen.poly([(fx-22, 1050), (fx, 1050-h/2), (fx+22, 1050)], "#ffe14a", None)
    elif kind in ("ice", "rock"):
        a, b = ("#cdeeff", "#4f86b8") if kind == "ice" else ("#8a6a4c", "#4a3524")
        grow = min(1, t)
        for i, fx in enumerate((60, 150, 570, 665)):
            h = (260 + i % 2 * 130) * grow
            pen.poly([(fx-45, 1060), (fx-30, 1060-h), (fx+25, 1040-h), (fx+45, 1060)], a, b)
    elif kind == "bolt" and int(t*6) % 4:
        pts = [(520, 190), (430, 380), (500, 400), (400, 620), (460, 640), (x+95, 800)]
        pen.line(pts, "#7db8ff", 22)
        pen.line(pts, "white", 8)
    elif kind == "water":
        for k in range(3):
            r = 150 + k*35
            start = (t*220 + k*120) % 360
            pen.d.arc([(x-r)*S, (820-r/3)*S, (x+r)*S, (820+r/3)*S], start, start+270, fill="#8fd4ff", width=10*S)

_MIST = None

def mist(pen):
    """خلفية ضبابية لمشاهد التدريب"""
    global _MIST
    if _MIST is None or _MIST.size != pen.img.size:
        r = random.Random(7)
        small = Image.new("RGB", (90, 160), "#546b7f")
        d = ImageDraw.Draw(small)
        for _ in range(230):
            x, y, s = r.randrange(90), r.randrange(160), r.randrange(3, 9)
            d.ellipse([x-s, y-s/2, x+s, y+s/2], fill=r.choice(("#8a9dab", "#41566a") if y < 108 else ("#647a70", "#394c48")))
        _MIST = small.filter(ImageFilter.GaussianBlur(2)).resize(pen.img.size)
    pen.img.paste(_MIST)

def orbs(pen, t):
    """دوائر القوى: نار، ماء، نور، أرض، برق"""
    for i, c in enumerate(("#f08a2c", "#4f86e0", "#dffaff", "#8a6a4c", "#e8d93a")):
        a = t*1.5 + i*1.2566
        x, y = 360 + 210*math.cos(a), 390 + 70*math.sin(a)
        pen.oval(x, y, 46, 46, c, "white")
        pen.oval(x-12, y-12, 11, 11, "white", None)

def scenery(pen, kind, t):
    for dx in ((-720, 0, 720) if LAND else (0,)):
        pen.dx = dx
        background(pen, kind, t)
    pen.dx = 0

def background(pen, kind, t):
    def fill(a, b=None, split=850):
        pen.box(-5, -5, W+5, H+5, a, 0, None)
        if b: pen.box(-5, split, W+5, H+5, b, 0, None)
    if kind == "mist":
        mist(pen)
    elif kind in ("river", "forest"):
        for i in range(14):
            k = i / 13
            pen.box(-5, i*40, W+5, i*40+41, (int(163+40*k), int(197+35*k), int(222+25*k)), 0, None)
        for cx in (80, 330, 600):
            pen.oval(cx + 12*math.sin(t*0.4), 340, 190, 95, "#eef0ee", None)
        for px, top in ((180, 370), (530, 320)):
            pen.poly([(px-270, 560), (px, top), (px+270, 560)], "#566881", None)
        pen.poly([(147, 424), (180, 370), (232, 409), (185, 425)], "#e9f0f7", None)
        pen.box(-5, 555, W+5, 640, "#478a42", 0, None)
        pen.box(-5, 640, W+5, 705, "#6b5434", 0, None)
        if kind == "river":
            pen.box(-5, 705, W+5, H+5, "#2b6fb3", 0, None)
            for row in range(15):
                for col in range(9):
                    x, y = col*95 + row % 2*45 + 14*math.sin(t*2+row) - 40, 735 + row*38
                    pen.line([(x, y), (x+22, y-5), (x+45, y)], "#9fd0f2", 4)
        else:
            pen.box(-5, 705, W+5, H+5, "#4f9447", 0, None)
            for x in (50, 140, 610, 690):
                pen.box(x-9, 640, x+9, 800, "#6b4a2c", 3, None)
                pen.poly([(x-65, 700), (x, 500), (x+65, 700)], "#2f6b39", None)
    elif kind == "space":
        fill("#120f33", "#8c8ca3", 930)
        for i in range(70):
            pen.oval((i*173) % W, (i*97) % 850, 3, 3, "white", None)
        pen.oval(150, 260, 80, 80, "#e8855b", None)
        pen.oval(560, 420, 45, 45, "#6fc3df", None)
        for x in (90, 380, 640): pen.oval(x, 1010, 60, 18, "#6f6f86", None)
    elif kind == "sea":
        fill("#bfe3f7", "#e8cf94", 900)
        pen.oval(570, 200, 60, 60, "#ffd23e", None)
        pen.box(-5, 520, W+5, 900, "#2b84c6", 0, None)
        for row in range(7):
            for col in range(8):
                x, y = col*100 + row % 2*50 + 15*math.sin(t*2+row) - 40, 555 + row*48
                pen.line([(x, y), (x+22, y-7), (x+45, y)], "#bfe6ff", 4)
    elif kind == "palace":
        fill("#f3e3c3", "#b98a5e", 880)
        for x in (40, 300, 560):
            pen.box(x, 260, x+120, 620, "#bfe3f7", 60)
            pen.poly([(x-20, 250), (x+30, 250), (x+5, 640), (x-20, 640)], "#a3203a")
        pen.line([(360, 0), (360, 120)], "#c9a227", 6)
        for a in (-80, -40, 0, 40, 80): pen.oval(360+a, 150+abs(a)/4, 13, 18, "#ffe27a")
        pen.box(20, 760, 330, 900, "#7a2f6a", 40)
    elif kind == "grocery":
        fill("#ffe9b8", "#a9744f", 880)
        pen.box(90, 170, 630, 250, "#c2523c", 12)
        pen.text(360, 210, "بقالة", 48, "#ffffff")
        for row in range(3):
            y = 290 + row*140
            pen.box(30, y+90, 690, y+106, "#7a5230", 2, None)
            for i in range(11):
                pen.box(45+i*58, y+30+(i+row) % 3*12, 85+i*58, y+90, ("#e8667a", "#5b7fd1", "#6cb04f", "#f2a93b")[(i+row) % 4], 8)
        pen.box(20, 790, 700, 920, "#c98d52", 10)
    elif kind == "village":
        fill("#bfe3f7", "#c9a26b", 800)
        pen.oval(600, 190, 55, 55, "#ffd23e", None)
        for x, top in ((20, 520), (250, 470), (500, 540)):
            pen.box(x, top, x+190, 800, "#e3c592")
            pen.poly([(x-15, top), (x+95, top-90), (x+205, top)], "#a5561f")
            pen.box(x+70, 690, x+120, 800, "#7a4a2a", 4)
            pen.box(x+20, top+40, x+60, top+90, "#86c5ee", 4)
        pen.box(690, 500, 712, 850, "#7a5230", 4)
        pen.oval(700, 490, 75, 60, "#3f8c45", None)
    elif kind == "restaurant":
        fill("#7a2f3a", "#8a5a3b", 880)
        for x in (130, 360, 590):
            pen.line([(x, 0), (x, 230)], "#333333", 5)
            pen.poly([(x-55, 290), (x-20, 225), (x+20, 225), (x+55, 290)], "#ffd86b")
        for x in (60, 480):
            pen.box(x, 780, x+180, 810, "#ffffff", 8)
            pen.box(x+80, 810, x+100, 960, "#333333", 3)
            pen.oval(x+90, 765, 45, 14, "#f4f7fb")
    elif kind == "classroom":
        fill("#f4e6c8", "#b98a5e", 880)
        pen.box(100, 250, 620, 560, "#2f6b4f", 10)
        pen.text(360, 330, "درس اليوم", 46, "#ffffff")
        pen.line([(170, 430), (540, 430)], "#ffffff", 4)
        pen.oval(640, 170, 48, 48, "#ffffff")
        pen.line([(640, 170), (640, 138)], LINE, 5); pen.line([(640, 170), (662, 180)], LINE, 5)
        for x in (20, 520):
            pen.box(x, 820, x+180, 865, "#c98d52", 6)
            pen.box(x+20, 865, x+38, 990, "#7a5230", 3); pen.box(x+142, 865, x+160, 990, "#7a5230", 3)
            pen.box(x+45, 792, x+125, 820, "#e2574c", 4)
    elif kind == "school":
        fill("#bfe3f7", "#cdb38b", 860)
        pen.box(60, 360, 660, 860, "#f1d9a7")
        pen.poly([(230, 360), (360, 250), (490, 360)], "#c2523c")
        pen.text(360, 415, "المدرسة", 52)
        for x in (100, 240, 420, 560):
            for y in (480, 620): pen.box(x, y, x+70, y+90, "#86c5ee")
        pen.box(310, 700, 410, 860, "#8a5a3b")
        pen.line([(40, 860), (40, 400)], "#777777", 8)
        pen.poly([(40, 400), (130, 425), (40, 455)], "#2e9e5b")
    elif kind == "theater":
        fill("#2a1638", "#9a6a43", 870)
        pen.poly([(230, 0), (320, 0), (520, 900), (80, 900)], (255, 240, 180, 45), None)
        for x in (-20, 600):
            for k in range(3): pen.box(x+k*46, 60, x+k*46+52, 880, ("#a3203a", "#c22b48")[k % 2], 20)
        for i in range(8): pen.oval(45+i*90, 55, 60, 55, "#b0233f")
        for i in range(9): pen.oval(40+i*80, 885, 12, 12, "#ffe27a")
    elif kind == "home":
        fill("#f6d9b8", "#a9744f", 860)
        pen.box(70, 250, 300, 500, "#bfe3f7"); pen.line([(185, 250), (185, 500)], "#8a5a3b", 8); pen.line([(70, 375), (300, 375)], "#8a5a3b", 8)
        pen.box(470, 280, 620, 390, "#fff3d6"); pen.poly([(490, 375), (535, 320), (600, 375)], "#6cb04f", None)
        pen.box(30, 700, 420, 880, "#d9685a", 40); pen.box(10, 780, 90, 900, "#c2523c", 25); pen.box(360, 780, 440, 900, "#c2523c", 25)
        pen.line([(620, 880), (620, 560)], "#6b4a2c", 10); pen.poly([(565, 620), (595, 520), (645, 520), (675, 620)], "#ffd86b")
        pen.oval(360, 1060, 290, 60, "#7a4f8f", None)
    elif kind == "bedroom":
        fill("#4a4a7a", "#7a5a48", 880)
        pen.box(440, 220, 640, 440, "#1d1d45"); pen.oval(580, 280, 32, 32, "#f7eeb0", None)
        pen.box(30, 640, 90, 900, "#8a5a3b"); pen.box(60, 770, 470, 900, "#e9e4f5", 24); pen.box(90, 735, 210, 790, "#ffffff", 26)
        pen.box(220, 760, 470, 900, "#5b7fd1", 18)
    elif kind == "kitchen":
        fill("#d9f0ea", "#b9a084", 880)
        for x in (50, 210, 370): pen.box(x, 220, x+140, 400, "#c98d52")
        pen.box(20, 700, 480, 880, "#e8e8e8"); pen.box(5, 670, 495, 710, "#7a5230")
        pen.box(100, 610, 210, 670, "#777788", 14); pen.box(560, 430, 700, 880, "#f4f7fb", 16)
    elif kind == "hospital":
        fill("#e6f4f8", "#c5d5da", 880)
        pen.box(310, 200, 410, 300, "#ffffff"); pen.box(345, 215, 375, 285, "#d93a3a", 2, None); pen.box(325, 235, 395, 265, "#d93a3a", 2, None)
        pen.box(20, 770, 330, 870, "#ffffff", 20); pen.box(20, 870, 40, 960, "#8899aa", 3); pen.box(310, 870, 330, 960, "#8899aa", 3)
        pen.box(520, 320, 690, 620, "#bfe3f7")
    elif kind == "library":
        fill("#8a5a3b", "#c9a77c", 880)
        for row in range(4):
            y = 260 + row*140
            pen.box(20, y+100, 700, y+116, "#5e3b25", 2, None)
            for i in range(19):
                pen.box(30+i*35, y + (i*37 + row*11) % 30, 60+i*35, y+100, ("#d9685a", "#5b7fd1", "#6cb04f", "#ffd23e")[(i+row) % 4], 3)
    elif kind == "street":
        fill("#bfe3f7", "#8a8a8f", 850)
        for i, (x, top, c) in enumerate(((0, 380, "#e8a87c"), (200, 300, "#d9c58b"), (420, 430, "#b7a0d0"), (580, 340, "#8fc1b5"))):
            pen.box(x, top, x+170, 850, c)
            for wy in range(top+40, 760, 110):
                for wx in (x+25, x+95): pen.box(wx, wy, wx+50, wy+65, "#eef7ff", 4)
        pen.box(-5, 850, W+5, 900, "#c9c2b5", 0, None)
        for x in range(30, W, 180): pen.box(x, 1010, x+90, 1030, "#ffffff", 4, None)
        pen.line([(660, 880), (660, 520)], "#444455", 10); pen.oval(660, 505, 26, 26, "#ffe27a")
    elif kind == "market":
        fill("#bfe3f7", "#d8b98c", 850)
        pen.box(90, 330, 630, 850, "#f1d9a7" if kind == "school" else "#b5764a")
        for i in range(9):
            pen.poly([(90+i*60, 330), (150+i*60, 330), (120+i*60, 400)], ("#e23b3b", "#ffd23e", "#2f77bd")[i % 3])
        pen.text(360, 455, "المدرسة" if kind == "school" else "السوق", 52)
        for x in (130, 450): pen.box(x, 560, x+140, 700, "#86c5ee")
    elif kind == "garden":
        fill("#c9ecff", "#6cb04f", 780)
        for i in range(14):
            x, y = 30 + (i*151) % 660, 800 + (i*83) % 240
            pen.line([(x, y), (x, y+55)], "#2f7d42", 6)
            for a in range(5):
                pen.oval(x+22*math.cos(a*1.26+t), y+22*math.sin(a*1.26+t), 17, 17, ("#ff7aa8", "#ffd23e", "#b58cff")[i % 3], None)
            pen.oval(x, y, 12, 12, "#fff3a0", None)
    elif kind == "night":
        fill("#1d1c48", "#2c2a52", 950)
        r = random.Random(4)
        for _ in range(60):
            n = r.uniform(0, 6)
            pen.oval(r.uniform(0, W), r.uniform(0, 700), *[2 + math.sin(t*2+n)] * 2, "white", None)
        if not pen.dx: pen.oval(590, 180 if not LAND else 420, 65, 65, "#fff2b0", None)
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
    y = {"box": 920, "key": 960, "door": 810, "washer": 850, "button": 925}.get(kind)
    if y is None:
        return  # لا أشياء طائرة
    if kind == "box":
        pen.box(x-90, y-50, x+90, y+80, "#9b6a38")
        pen.box(x-100, y-85, x+100, y-45, "#b98248")
        pen.box(x-18, y-62, x+18, y-20, "#ffd23e")
    elif kind == "key":
        pen.oval(x-60, y, 42, 42, "#ffd23e")
        pen.oval(x-60, y, 18, 18, "#e8d3b8")
        for b in ((x-20, y-12, x+95, y+12), (x+45, y, x+65, y+45), (x+75, y, x+95, y+35)):
            pen.box(*b, "#ffd23e", 3)
    elif kind == "door":
        pen.box(x-95, y-200, x+95, y+190, "#7a4a2a", 6)
        for top in (y-170, y+10): pen.box(x-65, top, x+65, top+150, "#8d5a36", 6)
        pen.oval(x+65, y, 13, 13, "#ffd23e")
    elif kind == "washer":
        pen.box(x-110, y-120, x+110, y+150, "#eef1f4", 18)
        pen.box(x-110, y-120, x+110, y-65, "#cfd5dc", 18)
        pen.oval(x, y+40, 82, 82, "#9aa3ad")
        pen.oval(x, y+40, 64, 64, "#3f86c4")
        for i, c in enumerate(("#e8667a", "#ffd23e", "#4fae6b")):
            a = t*5 + i*2.1
            pen.oval(x+34*math.cos(a), y+40+34*math.sin(a), 17, 17, c, None)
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
BACK = {"mist": "ضباب|تدريب|التدريب", "space": "فضاء|كوكب|صاروخ", "theater": "مسرح|ستارة|جمهور|العرض المسرحي", "classroom": "في الفصل|داخل الفصل|الفصل الدراسي|سبورة|حصة|درس", "school": "مدرسة|المدرسة|معلم|مدرس", "hospital": "مستشفى|طبيب|عيادة", "library": "مكتبة|كتاب|كتب", "kitchen": "مطبخ|طعام|غداء|طبخ", "bedroom": "غرفة النوم|سرير|وسادة|غرفتك|غرفتي", "market": "متجر|محل|دكان|مخبز|بريد", "garden": "حديقة|زهور|ورد|نمل",
        "night": "ليل|ظلام|قمر|نجوم|حلم", "forest": "غابة|شجر|جبل", "river": "نهر|بحر| ماء|الماء|شاطئ",
        "street": "شارع|مدينة|سوق|خارج|طريق|رصيف", "home": "بيت|منزل|دار|الباب|الصالة"}
PROPS = {"washer": "غسالة|غسيل", "box": "صندوق|هدية|علبة", "key": "مفتاح|قفل",
         "door": "الباب| باب|غرفة سرية", "button": " زر|الزر|ضغط", "bulb": "فكرة|اختراع|كهرباء|ضوء|اكتشف"}
EFFECTS = {"fire": "نار|حريق|لهب", "ice": "ثلج|جليد", "bolt": "برق|صاعقة|رعد", "water": "دوامة|أمواج|قوة الماء",
           "rock": "صخور|زلزال"}
ACTIONS = {"shock": "صدم|فجأة|خوف|مرعب|صرخ|انفجر", "wave": "مرحب|أهلا|وداع|تابع|اشترك", "point": "انظر|هذا|هذه|هنا|أشار"}
MOODS = {"sad": "حزن|حزين|بكى|خسر|ندم", "angry": "غضب|غاضب|تحدي"}

def pick(table, text, default):
    for name, words in table.items():
        if any(w in text for w in words.split("|")):
            return name
    return default

PLANT = None  # (إزاحة القدم اليسرى، اليمنى، رفع اليسرى، رفع اليمنى)
SHOTS = {"wide": 1.02, "medium": 1.3, "close": 1.9}

def walk_in(t, start, end, seconds=2.6):
    """مشي ناعم: بداية ونهاية بالتدريج، وخطوات قصيرة، والقدم الثابتة لا تنزلق"""
    a = min(1, t / seconds)
    u = a*a*(3 - 2*a) * 0.5 + a * 0.5 if a < 0.5 else 1 - ((1-a)**2*(3 - 2*(1-a)) * 0.5 + (1-a) * 0.5)
    x = start + (end - start) * u
    if a >= 1:
        return end, None
    n = max(2, round(abs(end - start) / 80))
    stride = (end - start) / n
    q = u * n
    i = min(n-1, int(q))
    f = q - i
    env = max(0, min(1, q * 1.4, (n - q) * 1.4))  # القدمان تنضمان في البداية والنهاية
    stance = stride * (0.5 - f) * env
    swing = stride * (-0.5 + f*f*(3 - 2*f)) * env
    lift = 14 * math.sin(f * math.pi) * env
    turn = math.copysign(max(0, min(1, q * 1.2, (n - q) * 1.2)), stride)  # يلف ناحية المشي ثم يرجع للأمام
    return x, ((stance, swing, 0, lift, turn) if i % 2 == 0 else (swing, stance, lift, 0, turn))

def plan_shot(t, length, progress, index):
    """سلم اللقطات: واسعة للمكان، ثم متوسطة وقريبة، وتتغير كل 3 إلى 6 ثواني"""
    count = max(1, round(length / 4.2))
    k = min(count-1, int(t / (length/count)))
    u = t / (length/count) - k
    kind = "wide" if k == 0 else ("medium", "close", "medium", "wide")[(k-1) % 4]
    if FEELS and k and face_at(progress, "") and kind == "medium" and (k + index) % 2 == 0:
        kind = "close"
    if KIND and kind == "close":
        kind = "medium"
    return k, kind, u

PLAN = []   # خطة المخرج للمشهد: [(البداية من 0 إلى 1، حوار؟، المتكلم "hero"/"other"، المكان)]
CAMS = {}   # مكان الكاميرا يستمر من مشهد للتالي
LAST_BACK = {}

def camera(img, cx, zoom, cy=None, weight=1):
    """قص وتكبير حول نقطة داخل المشهد"""
    w, h = img.size  # cx بالبكسل
    cw, ch = w / zoom, h / zoom
    left = min(max(cx - cw / 2, 0), w - cw)
    top = (h - ch) * 0.62
    if cy is not None:
        top += (min(max(cy - ch * 0.38, 0), h - ch) - top) * weight
    return img.resize((w, h), Image.BILINEAR, box=(left, top, left + cw, top + ch))

SCRIPT = ""  # نص المشهد بعلامات التنصيص: منه نعرف المكان والمتكلم

PLACES = (("street", "رصيف|طريق|شارع|أتوبيس|أمام محل|أمام بابه"), ("village", "قرية|ترابي"),
          ("grocery", "محل|بقال|بقالة|دكان"), ("restaurant", "مطعم"), ("bedroom", "سريره|غرفته"),
          ("sea", "بحر"), ("palace", "البيت الجديد|بيتا كبيرا|قصر"), ("village", "على سور"))
CAST = (("mom", "أمه|أمي|أمك"), ("saber", "عم صابر|العجوز"), ("owner", "صاحب المحل|البقال"),
        ("boss", "رجل الأعمال"), ("girl", "طفلة"))
STYLE_OF = {"mom": "mother", "saber": "grandpa", "owner": "friend", "boss": "father", "girl": "sister"}
REACT = {"angry": "scared", "scared": "sad", "sad cry": "sad", "happy": "happy"}

def found(words, text):
    return list(re.finditer(r"(?<![\u0621-\u064A])[وفبل]{0,2}(?:ال)?(?:" + words + r")(?![\u0621-\u064A])", text))

def timeline(script, place):
    """[(من، المكان، المتكلم، الشخصية الظاهرة)] حسب ترتيب الكلام"""
    text = re.sub(r"[\u064B-\u0652\u0640]", "", script)
    out, recent = [], []
    last_end = 0
    for m in re.finditer(r'"[^"]*"|«[^»]*»|[^"«.!؟?]+[.!؟?]*|.', text):
        part, quoted = m.group(0), m.group(0)[0] in '"«'
        speaker = ""
        if quoted:
            head = text[last_end:m.start()]
            said = re.findall(r"(?:قال|قالت)(\s+[^:]{1,25}|):", head)
            if said:
                fallback = "hero" if said[-1] else next((w for w in reversed(recent) if w), "hero")
                speaker = next((w for w, keys in CAST if found(keys, said[-1])), fallback)
        else:
            if not part.strip(" .،:"):
                continue
            last_end = m.start()
            hits = [(h.end(), -i, name) for i, (name, keys) in enumerate(PLACES) for h in found(keys, part)]
            if hits:
                new = max(hits)[2]
                if not (place == "village" and new in ("palace", "grocery")):
                    place = new
            here = [w for w, keys in CAST if found(keys, part)]
            recent = (recent + [here[-1] if here else ""])[-2:]
        present = speaker if quoted and speaker not in ("", "hero") else next((w for w in reversed(recent) if w), "")
        out.append((m.start() / max(1, len(text)), place, speaker, present))
    return out

NOTIFY = "رن|مكافأة|رصيدك|حسابه البنكي|الشاشة|ضغط على هاتفه|تفعيل"
AMOUNTS = (("ستة عشر", 16), ("ثمانية", 8), ("أربعة", 4), ("دولارين", 2), ("مليون", 1000000), ("ألف", 1000), ("دولار", 1))

def notices(script):
    """[(من 0 إلى 1، نص الإشعار أو فارغ)] لكل جملة سرد"""
    text = re.sub(r"[\u064B-\u0652\u0640]", "", script)
    out = []
    for m in re.finditer(r'"[^"]*"|«[^»]*»|[^"«.!؟?]+[.!؟?]*', text):
        part = m.group(0).strip(" .،")
        if not part or part[0] in '"«' or re.match(r"^(و)?(قال|قالت)", part) or "قالت:" in part:
            continue  # الإشعار يفضل ظاهر أثناء رد الفعل
        hit = found(NOTIFY, part) and "مغلق" not in part
        out.append((m.start() / max(1, len(text)), part if hit else ""))
    return out

def phone(pen, text, age):
    """تليفون ينزل من فوق ويهتز ومعه إشعار"""
    if "خصم" in text: title, color = "خصم من الرصيد", "#e5484d"
    elif "تفعيل" in text: title, color = "تم تفعيل الربح", "#2fb36a"
    elif "دفع" in text: title, color = "تم الدفع", "#3b82f6"
    elif any(w in text for w in ("مكافأة", "دولار", "رصيد")): title, color = "مكافأة", "#2fb36a"
    else: title, color = "إشعار جديد", "#3b82f6"
    amount = next((n for w, n in AMOUNTS if w in text), None)
    w, h = 440, 350
    x = 40 if LAND else (W - w) // 2
    slide = min(1, age / 0.35)
    y = -h + (h + (40 if LAND else 90)) * (1 - (1 - slide) ** 3)
    if 0.35 < age < 0.8:
        x += 7 * math.sin(age * 70)
    d = pen.d
    def box(a, b, c, e, r, fill):
        d.rounded_rectangle([a*S, b*S, c*S, e*S], r*S, fill=fill)
    def write(a, b, s, size, fill):
        d.text((a*S, b*S), s, font=font(size), fill=fill, anchor="mm", direction="rtl")
    box(x+8, y+12, x+w+8, y+h+12, 48, (0, 0, 0, 70))
    box(x, y, x+w, y+h, 48, "#15171c")
    box(x+10, y+10, x+w-10, y+h-10, 40, "#232a44")
    box(x+w/2-55, y+22, x+w/2+55, y+46, 12, "#05060a")
    write(x+66, y+36, "9:41", 17, "white")
    box(x+w-78, y+28, x+w-40, y+44, 4, "white")
    box(x+28, y+66, x+w-28, y+h-32, 26, "#f7f8fb")
    box(x+w-92, y+84, x+w-46, y+130, 12, color)
    write(x+w-69, y+107, "$", 26, "white")
    write(x+170, y+107, title, 28, "#161a22")
    if amount:
        d.text(((x+w/2)*S, (y+188)*S), f"{'-' if 'خصم' in text else ''}${amount:,}", font=font(54), fill=color, anchor="mm")
    lines = wrap(text.split(":")[-1].strip(), 23, w - 90)[:2]
    for i, line in enumerate(lines):
        write(x+w/2, y + (248 if amount else 185) + i*36, line, 23, "#444b5a")

# (اسم الشيء، الكلمات التي تظهره)
ITEMS = (("biscuit", "بسكوت|بسكوتة"), ("juice", "عصير|عصيرا"), ("vase", "مزهرية"), ("blackcar", "سيارة سوداء"),
         ("car", "سيارة|عربية|وسيارة"), ("bus", "أتوبيس"), ("dozer", "جرافات|الجرافات"), ("papers", "أوراق|ورق|الورق|قرض"),
         ("key", "مفتاح|المفتاح"), ("food", "فول|رغيف|رغيفا|الطعام"), ("money", "مليون|ألف|الفلوس|فلوس|أغنى"), ("bags", "ملابس"))
CROWDS = (("attackers", "رجلان"), ("claimants", "ابن عمه|الناس"), ("friend", "صاحبه"), ("neighbors", "جيرانه"),
          ("kids", "أطفالهم|أطفال"), ("villagers", "أهل القرية|الجميع|الشباب|النساء|بينهم"), ("uncle", "خاله"))
LOOKS = {"attackers": ("#33343d", "#2b2b33"), "claimants": ("#8d6fd1", "#f2a93b", "#4fae6b"), "friend": ("#4fae6b",),
         "neighbors": ("#e8667a", "#f2a93b", "#8d6fd1"), "kids": ("#ff7aa8", "#ffd23e", "#5b7fd1"),
         "villagers": ("#8a7a62", "#4fae6b", "#b25a7d"), "uncle": ("#5d6d8a",)}

def extras(script):
    """[(من 0 إلى 1، [أشياء]، مجموعة أشخاص)] لكل جملة، ويستمر أثناء الرد"""
    text = re.sub(r"[\u064B-\u0652\u0640]", "", script)
    out = []
    for m in re.finditer(r'"[^"]*"|«[^»]*»|[^"«.!؟?]+[.!؟?]*', text):
        part = m.group(0)
        if part[0] in '"«' or len(part.strip(" .،:")) < 4 or re.match(r"^\s*(و)?(قال|قالت)", part):
            continue
        items = [n for n, k in ITEMS if found(k, part)]
        if "blackcar" in items and "car" in items:
            items.remove("car")
        if "vase" in items and re.search("انكسر|وقعت", part):
            items[items.index("vase")] = "broken"
        crowd = next((n for n, k in CROWDS if found(k, part)), "")
        out.append((m.start() / max(1, len(text)), items[:2], crowd))
    return out

def item(pen, kind, x, y, t):
    """شيء واحد مرسوم، x,y منتصف قاعدته"""
    if kind == "biscuit":
        pen.oval(x, y-45, 48, 45, "#d99a4e")
        for a, b in ((-18, -60), (15, -55), (-5, -30), (22, -28)): pen.oval(x+a, y+b, 6, 6, "#6b3f22", None)
    elif kind == "juice":
        pen.poly([(x-38, y-110), (x+38, y-110), (x+28, y), (x-28, y)], "#ff9f1c")
        pen.line([(x+5, y-105), (x+35, y-165)], "#e23b3b", 9)
    elif kind in ("vase", "broken"):
        if kind == "vase":
            pen.oval(x, y-55, 45, 55, "#3f86c4"); pen.box(x-20, y-130, x+20, y-95, "#3f86c4", 6)
        else:
            for a, b, c in ((-70, 0, 40), (-15, -8, 55), (45, 0, 38), (80, -4, 25)):
                pen.poly([(x+a-c/2, y+b), (x+a, y+b-c), (x+a+c/2, y+b-8)], "#3f86c4")
    elif kind in ("car", "blackcar", "bus"):
        color = {"car": "#e23b3b", "blackcar": "#1c1d22", "bus": "#f2b134"}[kind]
        x += 6 * math.sin(t * 2)
        if kind == "bus":
            pen.box(x-170, y-230, x+170, y-35, color, 24)
            for i in range(4): pen.box(x-145+i*75, y-200, x-90+i*75, y-130, "#bfe3f7", 8)
        else:
            pen.box(x-85, y-165, x+75, y-85, color, 35); pen.box(x-140, y-105, x+140, y-35, color, 28)
            for a in (-65, 10): pen.box(x+a, y-148, x+a+55, y-105, "#bfe3f7", 10)
        for a in (-85, 85): pen.oval(x+a, y-32, 32, 32, "#222222"); pen.oval(x+a, y-32, 12, 12, "#bbbbbb", None)
    elif kind == "dozer":
        pen.box(x-90, y-190, x+40, y-60, "#f2b134", 10); pen.box(x-70, y-175, x, y-120, "#bfe3f7", 6)
        pen.box(x-130, y-65, x+80, y, "#333333", 30); pen.poly([(x+90, y-130), (x+135, y-130), (x+150, y), (x+90, y)], "#8a8f99")
    elif kind == "papers":
        for a, b in ((-35, -10), (0, -35), (30, -5)):
            pen.box(x+a-35, y+b-95, x+a+35, y+b, "#ffffff", 4)
            for i in range(4): pen.line([(x+a-22, y+b-75+i*18), (x+a+22, y+b-75+i*18)], "#8a8f99", 4)
    elif kind == "key":
        pen.oval(x-40, y-60, 32, 32, "#ffd23e"); pen.oval(x-40, y-60, 12, 12, "#8a6a2c")
        pen.box(x-12, y-70, x+75, y-50, "#ffd23e", 4); pen.box(x+50, y-52, x+75, y-22, "#ffd23e", 3)
    elif kind == "food":
        pen.oval(x, y-20, 80, 28, "#ffffff"); pen.oval(x-15, y-30, 40, 18, "#8a5a2c"); pen.oval(x+40, y-38, 36, 24, "#e3b36b")
    elif kind == "money":
        for i, a in enumerate((-60, 0, 60)):
            for k in range(3 + i % 2 * 2):
                pen.box(x+a-28, y-24-k*20, x+a+28, y-k*20, "#57b96a", 5)
    elif kind == "bags":
        for a, c in ((-45, "#e8667a"), (45, "#5b7fd1")):
            pen.box(x+a-35, y-90, x+a+35, y, c, 8); pen.line([(x+a-15, y-90), (x+a, y-125), (x+a+15, y-90)], "#333333", 7)

def mini(pen, x, y, color, t, mood, kid=False, woman=False):
    """شخص صغير في الخلفية بتعبير على وجهه"""
    k = 0.7 if kid else 1
    y += 3 * math.sin(t * 3 + x)
    pen.oval(x, y, 42*k, 9, (0, 0, 0, 50), None)
    for a in (-18, 18): pen.box(x+(a-9)*k, y-80*k, x+(a+9)*k, y, "#2f2f2f", 5)
    pen.box(x-36*k, y-180*k, x+36*k, y-75*k, color, 14)
    hy = y - 225*k
    if woman: pen.oval(x, hy+8*k, 56*k, 62*k, "#8f3f62")
    pen.oval(x, hy, 46*k, 46*k, SKIN)
    if not woman: pen.d.chord([(x-46*k)*S, (hy-46*k)*S, (x+46*k)*S, (hy+20*k)*S], 185, 355, fill="#2c2d27")
    for side in (-1, 1):
        pen.oval(x+side*17*k, hy, 8*k, 9*k, "#222222", None)
        if mood == "angry": pen.line([(x+side*28*k, hy-22*k), (x+side*7*k, hy-12*k)], "#222222", 5)
        elif mood in ("sad", "scared", "sad cry"): pen.line([(x+side*28*k, hy-14*k), (x+side*7*k, hy-21*k)], "#222222", 4)
    if mood in ("angry", "sad", "scared", "sad cry"):
        pen.line([(x-13*k, hy+26*k), (x, hy+19*k), (x+13*k, hy+26*k)], "#222222", 4)
    else:
        pen.d.arc([(x-16*k)*S, (hy+6*k)*S, (x+16*k)*S, (hy+28*k)*S], 20, 160, fill="#222222", width=4*S)

def group(pen, kind, t, mood):
    colors = LOOKS[kind]
    spots = (600, 110, 680)[:len(colors)]
    if kind == "attackers": mood = "angry"
    if kind in ("kids", "friend", "uncle"): mood = "happy"
    for i, (x, c) in enumerate(zip(spots, colors)):
        mini(pen, x, 1040 - 30*(i == 2), c, t, mood, kid=kind == "kids", woman=kind in ("neighbors", "villagers") and i == 2)

ACTS = (("farm", "يزرع|زرع|يحصد"), ("play", "يلعب|لعب"), ("sleep", "ينام مرتاحا|وينام مرتاحا"),
        ("dream", "يتخيل"), ("carry", "وحمل الشباب|حمل الشباب"), ("hug", "تحضن باب"), ("wall", "سور حجري"),
        ("eat", "وأكل في|وطبق فول"), ("count", "يعد ويحسب"), ("cheer", "وزغردت|زغردت"))

def acts(script):
    """[(من 0 إلى 1، الحركة الجانبية)] لكل جزء من الجملة بين الفواصل"""
    text = re.sub(r"[\u064B-\u0652\u0640]", "", script)
    out = []
    for m in re.finditer(r'"[^"]*"|«[^»]*»|[^"«.!؟?،]+[.!؟?،]*', text):
        part = m.group(0)
        if part[0] in '"«' or len(part.strip(" .،:")) < 4:
            continue
        out.append((m.start() / max(1, len(text)), next((n for n, k in ACTS if found(k, part)), "")))
    return out

def act_back(pen, act, t):
    """ما يُرسم خلف البطل"""
    if act == "farm":
        pen.box(-5, 800, W+5, H+5, "#7a5230", 0, None)
        for row in range(5):
            y = 850 + row*95
            pen.line([(0, y+28), (W, y+28)], "#5e3b22", 14)
            for i in range(8):
                x = 45 + i*92 + row % 2*30
                pen.line([(x, y+20), (x, y-22)], "#3f8c45", 6)
                for side in (-1, 1): pen.oval(x+side*15, y-22, 15, 8, "#57b96a", None)
    elif act == "wall":
        for row in range(3):
            for i in range(7):
                x = i*130 - row % 2*65 - 20
                pen.box(x, 870+row*75, x+125, 940+row*75, "#9a9ea8", 14)
    elif act == "hug":
        pen.box(470, 640, 670, 1040, "#7a4a2a", 8); pen.oval(635, 850, 12, 12, "#ffd23e")
        mini(pen, 500, 1050, "#ff7aa8", t, "sad", kid=True)

def act_front(pen, act, x, t):
    """ما يُرسم أمام البطل"""
    if act == "farm":
        a = math.sin(t * 6)
        tip = (x + 190, 990 + 70*a)
        pen.line([(x+75, 850), tip], "#a5713f", 13)
        pen.poly([(tip[0]-10, tip[1]-10), (tip[0]+55, tip[1]+5), (tip[0]+5, tip[1]+35)], "#8a8f99")
    elif act == "play":
        y = 1080 - 260*abs(math.sin(t * 3))
        pen.oval(360 + 90*math.sin(t*1.5), y, 34, 34, "#e23b3b")
        mini(pen, 90, 1090, "#ffd23e", t, "happy", kid=True); mini(pen, 640, 1090, "#5b7fd1", t+1, "happy", kid=True)
    elif act == "eat":
        pen.box(130, 960, 590, 1000, "#a5713f", 10)
        for a in (170, 530): pen.box(a, 1000, a+22, 1120, "#7a5230", 4)
        item(pen, "food", 360, 965, t)
    elif act == "count":
        for i in range(3):
            pen.oval(x - 40 + i*40, 835 - 12*abs(math.sin(t*4 + i)), 17, 17, "#ffd23e")
    elif act == "cheer":
        for i in range(24):
            y = (t*190 + i*97) % 760 + 200
            pen.box((i*131) % W, y, (i*131) % W + 14, y+20, ("#e23b3b", "#ffd23e", "#2f77bd", "#57b96a")[i % 4], 3, None)
    elif act == "dream":
        for i, (a, b, r) in enumerate(((440, 640, 12), (480, 595, 20))):
            pen.oval(a, b, r, r, "white")
        pen.oval(360, 400, 300, 175, "white")
        pen.box(150, 370, 270, 470, "#f1d9a7"); pen.poly([(135, 370), (210, 300), (285, 370)], "#c2523c")
        item(pen, "car", 430, 480, t)
        item(pen, "food", 380, 350, t)

def sleeping(pen, t):
    pen.box(70, 850, 110, 1110, "#8a5a3b", 8); pen.box(90, 970, 660, 1080, "#e9e4f5", 24)
    pen.box(120, 920, 290, 990, "#ffffff", 30)
    pen.oval(215, 900, 80, 80, SKIN)
    pen.d.chord([135*S, 820*S, 295*S, 940*S], 180, 340, fill=HAIR)
    for side in (-1, 1): pen.line([(215+side*34-15, 905), (215+side*34, 912), (215+side*34+15, 905)], "#222222", 5)
    pen.d.arc([200*S, 920*S, 232*S, 945*S], 20, 160, fill="#222222", width=4*S)
    pen.box(280, 930 + 4*math.sin(t*2), 650, 1080, "#5b7fd1", 45)
    for i in range(3):
        k = (t*0.6 + i/3) % 1
        pen.d.text(((300 + 90*k)*S, (850 - 200*k)*S), "Z", font=font(int(30 + 30*k)), fill="white", anchor="mm")

def render(path, look, words, length, index=0, speech=None, audio=None):
    """look: وصف المشهد، words: الكلام المنطوق. ينتج فيديو صامت طولي"""
    full = re.sub(r"[\u064B-\u0652\u0640]", "", look + " " + words)  # التشكيل لا يؤثر على اختيار المشهد
    place = next((p for _, _, _, p in PLAN if p in BACK), "")
    back = place or pick(BACK, full, "" ) or (LAST_BACK.get(LAND) if index else "") or "room"
    if SCRIPT and index:
        back = LAST_BACK.get(LAND, back)  # القصة المكتوبة: المكان يتغير بالجمل فقط
    LAST_BACK[LAND] = back  # المكان لا يتغير إلا إذا تغيرت القصة
    thing = pick(PROPS, full, "question" if "؟" in words else "")
    action = pick(ACTIONS, full, ("talk", "point", "talk", "wave")[index % 4])
    mood = pick(MOODS, full, "")
    if thing == "button" and "هاتف" in full:
        thing = ""  # الضغط على الهاتف لا يُظهر زرًا أحمر
    if SCRIPT:
        thing = ""
    tokens = words.split()
    said = speakers(tokens)
    groups = [" ".join(tokens[i:i+2]) for i in range(0, len(tokens), 2)] or [""]
    crowd = back in ("classroom", "theater", "school", "market", "garden", "street") or any(w in full for w in ("صديق", "أم", "أب ", "رجل", "بنت", "ولد", "جار"))
    dialogue = any(q and w == "other" for _, q, w, _ in PLAN) if PLAN else "other" in said
    out_w, out_h = (1280, 720) if LAND else (W, H)
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                           "-s", f"{out_w}x{out_h}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
                           "-pix_fmt", "yuv420p", path], stdin=subprocess.PIPE)
    side = 1  # أماكن الشخصيتين ثابتة
    global AGE
    AGE = max(AGE, age_of(words)) if index else age_of(words)
    if not index:
        CAMS.pop(LAND, None)
    cam_x, cam_z = CAMS.get(LAND, (360.0, 1.04))
    global WALK, JUMP, PLANT
    ARMS.clear()
    run = any(w in full for w in ("يجري", "أجري", "جريت", "ركض", "هرب"))
    jump = any(w in full for w in ("قفز", "طرت", "طرنا", "نطيت"))
    if not mood and any(w in full for w in ("فرح", "سعيد", "ضحك", "نجح", "انتصر")):
        mood = "happy"
    global VOICE
    levels = voice_levels(audio, int(length * FPS)) if audio else None
    voiced = sum(1 for v in levels if v) if levels else 0
    spoken_frames = 0
    prev_focus, last_frame, fade_from, fade_left = None, None, None, 0
    line = timeline(SCRIPT, back) if SCRIPT else []
    doing = acts(SCRIPT)
    things = extras(SCRIPT)
    notes = notices(SCRIPT)
    shown_note, note_start = "", 0
    for f in range(int(length * FPS)):
        t = f / FPS
        if levels:
            VOICE = levels[f]
            spoken_frames += bool(VOICE)
        pen = Pen()
        progress = spoken_frames / voiced if voiced else t / (speech or length)
        now = ([s for s in line if s[0] <= progress + 0.01] or line[:1] or [None])[-1]
        if now:
            if now[1] != back and last_frame is not None:
                fade_from, fade_left = last_frame, 8
            back = LAST_BACK[LAND] = now[1]
        scenery(pen, back, t)
        if SKILL_STYLE:
            pen.blur()
        enter = min(1, t / 0.6)
        x = 210 if thing else 360
        PLANT = None
        if run:
            x = -150 + (x + 150) * enter
        elif index == 0:
            x, PLANT = walk_in(t, -150, x)
        if thing:
            prop(pen, thing, 360 + side * 170, 560, t)
        if "القوى" in words:
            pass  # بدون كرات طائرة
        power = "" if SCRIPT else pick(EFFECTS, full, "")  # "بين نارين" ليست حريقًا
        magic = any(w in full for w in ("معلم", "حكيم", "مدرب"))
        if power:
            effect(pen, power, x, t)
        # مدة كل جملة على الشاشة حسب طولها، وعلى زمن الكلام الفعلي
        progress = spoken_frames / voiced if voiced else t / (speech or length)  # الكلام المكتوب يتبع الصوت
        done = min(1, progress) * sum(map(len, groups))
        k, acc = 0, len(groups[0])
        while k < len(groups) - 1 and acc < done:
            k += 1
            acc += len(groups[k])
        who = said[min(len(said)-1, k*2+1)] if said else ""
        hero_act = "idle" if who == "other" else ("point" if who == "hero" else action)
        other_act = "point" if who == "other" else ("shock" if who == "hero" and f % 72 > 48 else "idle")
        quoted = False
        if PLAN:  # المخرج: الفم يتحرك لصاحب الحوار فقط، والسرد تعليق صوتي
            _, quoted, speaker, _ = [p for p in PLAN if p[0] <= progress + 0.01][-1] if progress > 0 else PLAN[0]
            who = speaker if quoted else ""
            gesture = action if action in ("point", "wave") else "talk"
            hero_act = gesture if who == "hero" else "idle"
            other_act = "talk" if who == "other" else "idle"
        act = ([a for w, a in doing if w <= progress + 0.01] or [""])[-1]
        act_back(pen, act, t)
        cur = ([e for e in things if e[0] <= progress + 0.01] or [(0, [], "")])[-1]
        if cur[2] and act not in ("sleep", "carry", "play"):
            group(pen, cur[2], t, face_at(progress, mood))
        big = [i for i in cur[1] if i in ("car", "blackcar", "bus", "dozer")]
        for n, i in enumerate(big):
            item(pen, i, 560 - n*400, 990, t)
        focus = None if line else next((w for a, b, w in FOCUS if a <= progress < b), None)
        present = ""
        if now:
            speaker, present = now[2], now[3]
            who = "hero" if speaker == "hero" else "other" if speaker else ""
            quoted = bool(speaker)
            hero_act = "talk" if who == "hero" else "idle"
            other_act = "talk" if who == "other" else "idle"
            if act in ("sleep", "carry", "play", "dream", "farm"):
                present = ""
            dialogue = bool(present)
        if focus:
            if focus != prev_focus:
                cam_x, cam_z = 360, 1.1
            powerful = any(w in full for w in ("قوة", "قوى", "خارق"))
            if powerful:  # هالة هادئة حول صاحب القوة
                for r in range(5, 0, -1):
                    pen.d.ellipse([(360-60*r)*S, (800-80*r)*S, (360+60*r)*S, (800+80*r)*S], fill=(255, 224, 90, 24))
            voice, VOICE = VOICE, 0  # الراوي يتكلم، فلا يتحرك فم صاحب اللقطة
            person(pen, 360, t, focus, "wave" if powerful else "idle", "happy")
            VOICE = voice
            cam_x += (360 - cam_x) * 0.05
            cam_z += (1.28 - cam_z) * 0.012
        elif prev_focus:
            cam_x, cam_z = 360, 1.06
        if focus != prev_focus and last_frame is not None:
            fade_from, fade_left = last_frame, 10
        prev_focus = focus
        if focus:
            pass
        elif present:
            x, other = 210, 520
            feel = face_at(progress, mood)
            person(pen, other, t, STYLE_OF[present], other_act, feel if who == "other" else REACT.get(feel, ""))
        elif not line and (magic or dialogue or (not PLAN and crowd and not thing)):
            d = -1 if magic else side
            x = 360 - d * 150
            other = 360 + d * 160
            if magic:
                wizard(pen, other, t, other_act)
            else:
                friend(pen, other, t, sum(map(ord, HOOK)), other_act,
                       any(w in full for w in ("قالت", "أمي", "أختي", "فتاة", "جدتي")))
        # حركة البطل: يمشي وهو داخل، يجري أو يقفز حسب الكلام
        WALK = 2.0 if run and t < 2 else 1.0 if PLANT else 0.0
        JUMP = 90 * abs(math.sin((t - 0.4) * 4)) if jump and 0.4 < t < 2.0 else 0.0
        hero_x = x + (45 * math.sin(t * 5) if run and 0.6 < t < 2 else 0)
        if act == "sleep":
            sleeping(pen, t)
        elif act == "carry":
            for i, a in enumerate((150, 360, 570)):
                mini(pen, a, 1190, ("#e8667a", "#4fae6b", "#f2a93b")[i], t*3 + i, "happy")
            character(pen, 360, 1010 - 45*abs(math.sin(t*5)), t, "happy", "shock")
        elif not focus:
            feel = face_at(progress, mood)
            character(pen, hero_x, 1112, t, REACT.get(feel, feel) if present and who == "other" else feel, hero_act)
        WALK = JUMP = 0.0
        for n, i in enumerate(i for i in cur[1] if i not in big):
            item(pen, i, (360, 130)[n] if present else (570, 140)[n], 1125, t)
        act_front(pen, act, hero_x, t)
        # كاميرا ناعمة: حركة صغيرة وبطيئة بلا قطع
        PLANT = None
        feeling = face_at(progress, "")
        target = other if who == "other" else hero_x
        if focus:
            goal_x, goal_z = cam_x, cam_z
        elif quoted or feeling:
            goal_x = 360 + (target - 360) * (0.25 if dialogue else 0.6)
            goal_z = (1.14 if dialogue else 1.3) if feeling else 1.12
        else:
            goal_x, goal_z = 360, 1.04
        cam_x += (goal_x - cam_x) * 0.035
        cam_z += (goal_z - cam_z) * 0.03
        CAMS[LAND] = (cam_x, cam_z)
        face_w = min(1, max(0, (cam_z - 1.04) / 0.45))
        face_y = 682 * S
        if LAND:
            face_y = pen.d.pt(0, face_y)[1]
        frame = camera(pen.img, to_px(cam_x), max(1.02, cam_z), face_y, face_w)
        if fade_left:  # ذوبان ناعم بين اللقطتين
            frame = Image.blend(fade_from, frame, 1 - fade_left / 11)
            fade_left -= 1
        last_frame = frame
        pen.img = frame.copy()
        vignette(pen.img)
        pen.d = ImageDraw.Draw(pen.img, "RGBA")
        note = ([n for a, n in notes if a <= progress + 0.01] or [""])[-1]
        if note != shown_note:
            shown_note, note_start = note, t
        if note:
            phone(pen, note, t - note_start)
        pen.text(*((640, 678) if LAND else (360, 1180 if KIND else 815)), groups[k], 50, "#5ff0ff" if who == "other" else "#ffd51f")
        shown = pen.img.resize((out_w, out_h), Image.LANCZOS).tobytes()
        ff.stdin.write(shown)
    VOICE = None
    ff.stdin.close()
    if ff.wait():
        raise RuntimeError("ffmpeg failed")

def wrap(text, size, width):
    lines, line = [], ""
    for word in text.split():
        trial = (line + " " + word).strip()
        if line and font(size).getlength(trial, direction="rtl") > width * S:
            lines.append(line)
            line = word
        else:
            line = trial
    return lines + [line]

def thumbnail(path, hook, title, look, land=False, part=0):
    """صورة مصغرة: جملة تشد في النص، وتحتها اسم القصة (ورقم الجزء)"""
    global LAND, VOICE, AGE
    LAND, VOICE, AGE = land, None, 0
    ARMS.clear()
    pen = Pen()
    scenery(pen, pick(BACK, re.sub(r"[\u064B-\u0652]", "", look), "night"), 1.0)
    character(pen, -110 if land else 360, 1112 if land else 1200, 0.5, "", "shock")
    if land:
        friend(pen, 830, 0.5, sum(map(ord, HOOK)), "shock")
    pen.d = ImageDraw.Draw(pen.img, "RGBA")
    cx, y, width = (640, 210, 620) if land else (360, 340, 640)
    for line in wrap(hook, 78, width)[:2]:
        pen.text(cx, y, line, 78, "#ffd51f")
        y += 110
    lines = wrap(title, 42, width - 40)[:2]
    pen.d.rounded_rectangle([(cx - width/2)*S, (y - 30)*S, (cx + width/2)*S, (y - 30 + 75*len(lines))*S], 24*S, fill=(20, 33, 61, 220))
    for line in lines:
        pen.text(cx, y + 6, line, 42, "white")
        y += 75
    if part:
        pen.d.rounded_rectangle([(cx - 110)*S, (y - 20)*S, (cx + 110)*S, (y + 55)*S], 20*S, fill=(229, 43, 53, 255))
        pen.d.text((cx*S, (y + 17)*S), f"Part {part}", font=font(44), fill="white", anchor="mm")
    pen.img.resize((1280, 720) if land else (720, 1280), Image.LANCZOS).save(path, quality=88)
    LAND = False
