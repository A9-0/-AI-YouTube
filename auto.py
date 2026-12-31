import array, math, glob, base64, difflib, io, wave, json, os, re, subprocess, sys, time, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

WORKER = "https://ai-youtube.mohamedail656t.workers.dev/"
YT = "https://www.googleapis.com/youtube/v3/"
UP = "https://www.googleapis.com/upload/youtube/v3/"
HOURS = [12, 13, 15, 17, 19, 20, 21, 22, 23]
# True: الشخصية تُرسم داخل المشهد وتمثّل الحدث. False: شخصية متحركة تشرح أمام الخلفية
ACT = True
# True: رسوم متحركة 2D (رأس ويدين منفصلين). False: صور الذكاء الاصطناعي
PUPPET = True
SHORT_MAX = 180   # أقصى مدة للشورتس (ثانية)
PART_LEN = 120    # جزء لكل دقيقتين، وأقل عدد جزئين
OUTRO = ("ودي كانت قصة من قصص المتابعين. لو عايز قصتك تظهر، حط لايك واشتراك، "
         "واكتب قصتك في التعليقات، وأول واحد قصته هتظهر.")

def http(url, data=None, headers=None, method=None):
    headers = {"User-Agent": "ai-youtube-bot", **(headers or {})}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            return r.read(), r.headers
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{e.code} {e.read().decode(errors='replace')[:500]}")

def ai(payload):
    for attempt in range(4):
        try:
            d = json.loads(http(WORKER, json.dumps(payload).encode(), {"Content-Type": "application/json"})[0])
            if d.get("writer"):
                print("writer:", d["writer"])
            if d.get("success"):
                return d
            raise RuntimeError(d.get("error"))
        except Exception as e:
            if attempt == 3:
                raise
            print("retry:", e)
            time.sleep(40)

def token():
    body = urllib.parse.urlencode({
        "client_id": os.environ["YT_CLIENT_ID"], "client_secret": os.environ["YT_CLIENT_SECRET"],
        "refresh_token": os.environ["YT_REFRESH_TOKEN"], "grant_type": "refresh_token"}).encode()
    return json.loads(http("https://oauth2.googleapis.com/token", body)[0])["access_token"]

def get(path):
    return json.loads(http(YT + path, headers=AUTH)[0])

def channel_videos():
    ch = get("channels?part=contentDetails&mine=true")["items"][0]
    try:
        items = get("playlistItems?part=contentDetails&maxResults=50&playlistId=" + ch["contentDetails"]["relatedPlaylists"]["uploads"])["items"]
    except RuntimeError as e:
        if not str(e).startswith("404"):
            raise
        items = []
    if not items:
        return []
    return get("videos?part=snippet,statistics,status&id=" + ",".join(i["contentDetails"]["videoId"] for i in items))["items"]

def parse_time(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone()

def per_day(v):
    age = (datetime.now(timezone.utc) - parse_time(v["snippet"]["publishedAt"])).total_seconds() / 86400
    return int(v.get("statistics", {}).get("viewCount", 0)) / max(1, age)

def next_slot(videos):
    taken, stats = {}, {h: [] for h in HOURS}
    for v in videos:
        st = v["status"]
        public = st["privacyStatus"] == "public"
        when = st.get("publishAt") or (v["snippet"]["publishedAt"] if public else None)
        if not when:
            continue
        t = parse_time(when)
        taken.setdefault(t.date(), set()).add(t.hour)
        if public:
            stats[min(HOURS, key=lambda h: abs(h - t.hour))].append(per_day(v))
    # الساعات غير المجربة أولاً، ثم الأعلى مشاهدة، مع تجربة ساعة أخرى أحياناً
    order = sorted(HOURS, key=lambda h: (len(stats[h]) >= 2, -sum(stats[h]) / max(1, len(stats[h]))))
    if len(videos) % 5 == 0:
        order.sort(key=lambda h: len(stats[h]))
    now = datetime.now().astimezone()
    day = 0
    while True:
        date = (now + timedelta(days=day)).date()
        used = taken.get(date, set())
        if len(used) < 5:  # 4 قصيرة + الطويل الأسبوعي
            for hour in order:
                t = (now + timedelta(days=day)).replace(hour=hour, minute=0, second=0, microsecond=0)
                if t - now > timedelta(hours=2) and all(abs(hour - u) >= 2 for u in used):
                    return t
        day += 1

def scenes_of(script):
    head = re.compile(r"^(?:#+\s*)?(?:المشهد\s*(?:الأول|الاول|الثاني|الثالث|الرابع|الخامس|السادس|السابع|الثامن|التاسع|العاشر|\d+)|scene\s*\d+|المقدمة|الخاتمة|المشهد الختامي)", re.I)
    scenes = []
    for line in script.splitlines():
        if head.match(line.replace("*", "").strip()):
            scenes.append("")
        elif scenes:
            scenes[-1] += line + "\n"
    scenes = [s.strip() for s in scenes if s.strip()]
    return (scenes or [p for p in script.split("\n\n") if p.strip()])[:14]

# مشاعر تُكتب بين قوسين مثل [غضب]: تغيّر إحساس الصوت ولا تُنطق
EMOTIONS = {"غضب": "angry", "هدوء": "calm", "حب": "affectionate", "حزن": "sad", "فرح": "happy",
            "خوف": "scared", "حماس": "excited", "همس": "whispers", "ضحك": "laughs", "بكاء": "crying",
            "دهشة": "amazed", "توتر": "nervous", "حنان": "tender", "تعب": "tired", "صدمة": "shocked",
            "ندم": "regretful", "يأس": "desperate", "أمل": "hopeful", "فخر": "proud", "خجل": "embarrassed",
            "قلق": "worried", "اشتياق": "longing", "امتنان": "grateful", "ارتياح": "relieved",
            "حيرة": "confused", "سخرية": "sarcastic", "جدية": "serious"}

# مؤثرات صوتية (بدون موسيقى) تتولد بالكود: الكلمة -> الصوت
SFX = {"thud": "وقع|وقعت|سقط|سقطت|يسقط|تسقط|انهار|ينهار", "knock": "طرق|يطرق|تطرق|طرقت|دقات",
       "crack": "انكسر|ينكسر|تكسر|تشقق|يتشقق|تحطم|تتحطم", "rain": "مطر|المطر|تمطر", "thunder": "رعد|برق|انفجر|ينفجر",
       "bell": "جرس|الجرس|المنبه|يرن|صفارة|الإنذار", "steps": "يجري|تجري|مشى|يمشي|تمشي|خطوات"}

def make_sfx(kind):
    rate = 24000
    r = random.Random(kind)
    seconds = {"thud": 0.5, "knock": 0.9, "crack": 0.5, "rain": 2.5, "thunder": 1.8, "bell": 1.2, "steps": 1.6}[kind]
    out, low = array.array("h"), 0.0
    for n in range(int(rate * seconds)):
        t = n / rate
        noise = r.uniform(-1, 1)
        low += 0.04 * (noise - low)
        if kind == "thud": v = math.sin(2*math.pi*70*t) * math.exp(-t*10) + low * 2 * math.exp(-t*14)
        elif kind == "knock": v = math.sin(2*math.pi*180*t) * math.exp(-(t % 0.28)*45) * (t < 0.8)
        elif kind == "crack": v = noise * math.exp(-(t % 0.11)*60) * math.exp(-t*5)
        elif kind == "rain": v = (noise - low) * 0.18 * min(1, t*4, (seconds-t)*2)
        elif kind == "thunder": v = low * 4 * math.exp(-t*1.8) * min(1, t*30)
        elif kind == "bell": v = (math.sin(2*math.pi*880*t) + 0.5*math.sin(2*math.pi*1320*t)) * 0.6 * math.exp(-t*3)
        else: v = low * 5 * math.exp(-(t % 0.4)*30)
        out.append(int(max(-1, min(1, v)) * 14000))
    with wave.open(f"fx_{kind}.wav", "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(rate); f.writeframes(out.tobytes())
    return f"fx_{kind}.wav"

def effects(words, seconds):
    """المؤثرات المطلوبة للمشهد وتوقيتها حسب مكان الكلمة (بحد أقصى 3)"""
    text = re.sub(r"[\u064B-\u0652\u0640]", "", words)
    found = []
    for kind, keys in SFX.items():
        m = re.search(r"(?<![\u0621-\u064A])[وف]?(?:" + keys + r")(?![\u0621-\u064A])", text)
        if m:
            found.append((seconds * m.start() / max(1, len(text)), kind))
    return sorted(found)[:3]

MOOD_NOW = []

SAY = r"(?:قال|قالت|يقول|تقول|تقولين|قلت|يسأل|تسأل|تسألها|يسألك|تجيب|يجيب|يطرق)"

def units_of(scene):
    """يقسم المشهد إلى جمل سرد وجمل حوار: [(النص مع المشاعر، حوار؟)]"""
    text = spoken(scene, True, True)
    out = []
    for i, part in enumerate(re.split(r'(«[^»]*»|"[^"]*")', text)):
        if i % 2:
            out.append([part.strip('«»" '), True])
            continue
        for x in re.split(r"(?<=[.!؟?…])\s+", part):
            x = x.strip(" .،")
            if not x:
                continue
            m = re.match(r"(.*?" + SAY + r"[^:]{0,30}:)\s*(.+)$", x)
            if m:
                out += [[m.group(1), False], [m.group(2), True]]
            else:
                out.append([x if x[-1] in ":!؟?…" else x + ".", False])
    return [u for u in out if re.sub(r"\[[a-z ]+\]", "", u[0]).strip(" .،")]

# أمر المخرج [مكان: مطبخ] يغير الخلفية ولا يُنطق
PLACES = {"بيت": "home", "شارع": "street", "مدينة": "street", "سوق": "market", "متجر": "market", "غرفة نوم": "bedroom",
          "مطبخ": "kitchen", "مستشفى": "hospital", "مكتبة": "library", "فصل": "classroom", "مدرسة": "school",
          "مسرح": "theater", "حديقة": "garden", "غابة": "forest", "ليل": "night", "نهر": "river", "بحر": "sea",
          "مصعد": "elevator", "معمل": "lab", "زنزانة": "cell", "سماء": "sky", "قرية": "village", "صحراء": "desert", "فضاء": "space"}
PLACE_TAG = r"[\[\]]\s*مكان\s*:\s*([^\[\]\n]{2,20}?)\s*[\[\]]"

def direct(scripts):
    """المخرج: يقرر المتكلم والإحساس والمكان، وإذا تعذر يعمل بقواعد بسيطة"""
    scenes = [units_of(s) for s in scripts]
    import learn
    PLACES.update({name: name for name in learn.backgrounds()})
    here, places = "", []  # المكان يستمر حتى يأمر المخرج بغيره
    for s in scripts:
        found = [PLACES.get(x.strip(), "") for x in re.findall(PLACE_TAG, s)]
        places.append(found[0] if found else here)
        here = found[-1] if found else here
    flat = [u for sc in scenes for u in sc]
    notes = {}
    try:
        listing = "\n".join(f"{n}. {'(حوار) ' if q else ''}{t}" for n, (t, q) in enumerate(flat, 1))
        import learn
        body = json.dumps({"action": "direct", "text": listing, "lessons": learn.style()[0], "places": list(learn.backgrounds())}).encode()
        reply = json.loads(http(WORKER, body, {"Content-Type": "application/json"})[0])["text"]
        for x in json.loads(re.search(r"\[[\s\S]*\]", reply).group(0)):
            notes[int(x["n"])] = x
        print("director: ok", len(notes))
    except Exception as e:
        print("director: rules only", e)
    n, last, before, result = 0, "other", "", []
    for sc, forced in zip(scenes, places):
        total = sum(len(t) for t, _ in sc) or 1
        done, plan, texts = 0, [], []
        for text, quoted in sc:
            n += 1
            note = notes.get(n, {})
            who = note.get("who") if note.get("who") in ("hero", "other") else ""
            if quoted:
                who = who or ("hero" if re.search("قلت|تقولين|تسألين", before)
                              else "other" if re.search(r"قالت|تجيب|العجوز|الرجل", before)
                              else "other" if last == "hero" else "hero")
                last = who
            else:
                before = text
            tag = EMOTIONS.get(str(note.get("feeling", "")))
            plan.append((done / total, quoted, who or "hero", forced or str(note.get("place", ""))))
            done += len(text)
            texts.append(f"[{tag}] {text}" if tag and "[" not in text else text)
        result.append((" ".join(texts), plan, focus_of(sc)))
    return result

# لقطة على من يتكلم عنه الراوي حتى لو لم يكن مع البطل
RELATIVES = {"mother": "أمي|أمه|أمها|أمك|الأم|والدتي|والدته|ماما", "father": "أبي|أبوه|أبوها|أبوك|أباه|الأب|والدي|والده|بابا",
             "grandma": "جدتي|جدته|جدتها|جدتك|الجدة", "grandpa": "جدي|جده|جدك|الجد",
             "sister": "أختي|أخته|أختها|أختك", "friend": "صديقي|صديقه|صديقك|صاحبي|أخي|أخوه|أخوها|أخوك"}

def focus_of(scene_units):
    total = sum(len(t) for t, _ in scene_units) or 1
    done, out = 0, []
    for text, quoted in scene_units:
        plain = re.sub(r"[\u064B-\u0652\u0640]|\[[a-z ]+\]", "", text)
        if not quoted:
            for who, words in RELATIVES.items():
                if re.search(r"(?<![\u0621-\u064A])[وفل]?(?:" + words + r")(?![\u0621-\u064A])", plain):
                    out.append((done / total, (done + len(text)) / total, who))
                    break
        done += len(text)
    return out

def mix_scene(i, words, speech, length):
    """صوت المشهد: الكلام + المؤثرات"""
    fx = effects(words, speech)
    # لا أصوات لامعة (جرس) في المشاهد المتوترة أو الحزينة
    if set(MOOD_NOW) & {"angry", "scared", "sad", "worried", "desperate", "shocked"}:
        fx = [f for f in fx if f[1] != "bell"]
    inputs, chain = [], "[1:a]aresample=44100,apad[v]"
    for n, (when, kind) in enumerate(fx):
        inputs += ["-i", make_sfx(kind)]
        chain += f";[{n+2}:a]aresample=44100,volume=0.5,adelay={int(when*1000)}:all=1[f{n}]"
    chain += ";[v]" + "".join(f"[f{n}]" for n in range(len(fx))) + f"amix=inputs={len(fx)+1}:duration=first:normalize=0[a]"
    run("-i", f"a{i}.mp4", "-i", f"s{i}.wav", *inputs, "-filter_complex", chain, "-map", "0:v", "-map", "[a]",
        "-t", f"{length:.2f}", "-c:v", "copy", "-c:a", "aac", "-ar", "44100", "-ac", "2", f"p{i}.mp4")

def spoken(text, tags=False, quotes=False):
    """الكلام الذي يُقال فقط: بدون مؤثرات أو حركات أو وصف"""
    stop = r"الحركة|المؤثرات|مؤثرات|وصف|الكاميرا|عنوان المشهد|المشهد\s*\S+\s*[:：]?\s*$|^\s*[\d.\-)*# ]*(الصوت|صوت)\b"
    m = re.findall(r"(?:الكلام|التعليق الصوتي)[^:：\n]*[:：]([\s\S]*?)(?=\n[^\n]*(?:الحركة|المؤثرات|وصف|الكاميرا)|\n\s*[\d.\-)*# ]*المشهد|$)", text)
    body = "\n".join(m) if m else text

    def emotion(m):
        words = re.split(r"\s*\+\s*|\s+و\s*", re.sub(r"[\u064B-\u0652]", "", m.group(1)).strip())
        mixed = " and ".join(EMOTIONS[w] for w in words if w in EMOTIONS)
        return f" §{mixed}§ " if tags and mixed else " "
    # القوسان قد يظهران معكوسين بعد قراءة ملف PDF
    body = re.sub(r"[\[\]]([^\[\]\n]{1,40})[\[\]]", emotion, body)
    body = re.sub(r"\([^)]*\)|\[[^\]]*\]|（[^）]*）", " ", body)
    body = re.sub(r"\*[^*\n]{0,60}(صوت|مؤثر|موسيقى)[^*\n]{0,60}\*", " ", body)
    lines = [x for x in body.splitlines() if not re.search(stop, x.strip())]
    out = re.sub(r"\s+", " ", re.sub(r"[*#{}\\]" if quotes else r'[*#"«»{}\\]', "", " ".join(lines))).strip()
    return re.sub(r"§([^§]+)§", r"[\1]", out)

def save(data_url, path):
    with open(path, "wb") as f:
        f.write(base64.b64decode(data_url.split(",", 1)[1]))

def run(*args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)

def ass(path, lines, size, margin, W=1280, H=720):
    def ts(t):
        return f"{int(t//3600)}:{int(t%3600//60):02}:{t%60:05.2f}"
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"[Script Info]\nPlayResX: {W}\nPlayResY: {H}\n[V4+ Styles]\n"
                "Format: Name,Fontname,Fontsize,PrimaryColour,OutlineColour,Bold,Outline,Alignment,MarginL,MarginR,MarginV,Encoding\n"
                f"Style: D,Noto Naskh Arabic,{size},&H00FFFFFF,&H00000000,1,4,2,60,60,{margin},-1\n"
                "[Events]\nFormat: Start,End,Style,Text\n")
        for a, b, text in lines:
            f.write(f"Dialogue: {ts(a)},{ts(b)},D,{text}\n")

def visual(text):
    m = re.search(r"(?:الوصف البصري|وصف بصري)[^:：\n]*[:：]([\s\S]*?)(?=\n[^\n]*(?:الكلام|التعليق)|$)", text)
    return (m.group(1) if m else text).replace("*", "").strip()

def voices(texts):
    batches, size = [[]], 0
    for t in texts:
        if batches[-1] and size + len(t) + 2 > 9000:
            batches.append([])
            size = 0
        batches[-1].append(t)
        size += len(t) + 2
    lengths = []
    for batch in batches:
        lengths += voice_batch(batch, len(lengths))
    return lengths

def voice_batch(texts, first):
    # طلب صوت واحد للفيديو كله (الحد المجاني قليل)، ثم نقسمه عند أهدأ نقطة
    raw = base64.b64decode(ai({"action": "tts", "text": "\n\n".join(texts)})["audio"].split(",", 1)[1])
    if raw[:4] == b"RIFF":
        with wave.open(io.BytesIO(raw)) as f:
            rate, raw = f.getframerate(), f.readframes(f.getnframes())
    else:
        rate = 24000
    pcm = array.array("h", raw[:len(raw) // 2 * 2])
    # نبحث عن كل السكتات، ثم نختار لكل مشهد أطول سكتة قريبة من مكانها المتوقع
    step = rate // 20
    energy = [sum(map(abs, pcm[k:k + step])) / step for k in range(0, len(pcm), step)]
    limit = max(200, sorted(energy)[int(len(energy) * 0.9)] * 0.08)
    pauses, start = [], None
    for i, e in enumerate(energy + [limit + 1]):
        if e <= limit and start is None:
            start = i
        elif e > limit and start is not None:
            if i - start >= 3:
                pauses.append(((start + i) * step // 2, (i - start) / 20))
            start = None
    total, done, cuts = sum(map(len, texts)), 0, [0]
    for t in texts[:-1]:
        done += len(t)
        guess = len(pcm) * done // total
        near = [p for p in pauses if p[0] > cuts[-1] + rate and abs(p[0] - guess) < 5 * rate]
        best = max(near, key=lambda p: p[1] - 0.12 * abs(p[0] - guess) / rate, default=None)
        cuts.append(best[0] if best else min(max(guess, cuts[-1] + rate), len(pcm)))
    cuts.append(len(pcm))
    for i, (x, y) in enumerate(zip(cuts, cuts[1:])):
        with wave.open(f"s{first + i}.wav", "wb") as f:
            f.setnchannels(1); f.setsampwidth(2); f.setframerate(rate); f.writeframes(pcm[x:y].tobytes())
    return [(y - x) / rate for x, y in zip(cuts, cuts[1:])]

STORY_TITLE = ""  # العنوان يحدد إن كان الأبطال أشياء

def build_video(scripts, refs, sprite=None):
    for old in glob.glob("p[0-9]*.mp4") + glob.glob("q[0-9]*.mp4") + glob.glob("vertical.mp4"):
        os.remove(old)  # بقايا الفيديو السابق
    if PUPPET:  # يصمم ما ينقص هذه القصة قبل الإخراج
        import learn
        learn.prepare(sys.modules[__name__], [], " ".join(spoken(s) for s in scripts), list(PLACES) + ["باب", "صندوق", "مفتاح", "غسالة", "زر"])
    cuts = direct(scripts) if PUPPET else []
    speech = voices([cuts[i][0] if cuts else spoken(s, True) for i, s in enumerate(scripts)])
    lengths = [x + 0.5 for x in speech]
    pad = max(0, 60 - sum(lengths)) / len(lengths)
    lengths = [x + pad for x in lengths]
    short = sum(lengths) <= SHORT_MAX
    W, H = (720, 1280) if short else (1280, 720)
    parts = []
    if PUPPET:
        try:
            import PIL
        except ImportError:
            subprocess.run("sudo apt-get install -y python3-pil libraqm0", shell=True, check=True)
        import puppet
        puppet.KIND = puppet.kind_of(STORY_TITLE + " " + " ".join(scripts))  # بشر أو جماد
        puppet.HOOK = " ".join(re.split(r"[.!؟?،…]", spoken(scripts[0]))[0].split()[:4])
    for i, scene in enumerate(scripts):
        words = spoken(scene)
        if PUPPET:
            puppet.LAND = not short  # الطويل بالعرض
            puppet.set_feels(cuts[i][0])
            puppet.PLAN = cuts[i][1]
            import learn
            puppet.ZOOM = learn.style()[1]  # قرب الكاميرا المتعلَّم
            puppet.SPEED = learn.speed()
            puppet.PROPS_MADE.update(learn.props())
            puppet.MOVES.update(learn.moves())
            for name, spec in learn.backgrounds().items():
                puppet.CUSTOM[name] = spec
                puppet.BACK.setdefault(name, name)
            puppet.FOCUS = cuts[i][2]
            MOOD_NOW[:] = [w for _, tag in puppet.FEELS for w in tag.split(" and ")]
            puppet.render(f"a{i}.mp4", visual(scene), words, lengths[i], i, speech[i], audio=f"s{i}.wav")
            mix_scene(i, words, speech[i], lengths[i])
            parts.append(f"file 'p{i}.mp4'")
            if not short:
                # نسخة طولية من نفس المشهد للشورتس
                puppet.LAND = False
                puppet.render(f"v{i}.mp4", visual(scene), words, lengths[i], i, speech[i], audio=f"s{i}.wav")
                run("-i", f"v{i}.mp4", "-i", f"p{i}.mp4", "-map", "0:v", "-map", "1:a", "-c", "copy", f"q{i}.mp4")
            print("scene", i + 1, "done")
            continue
        # مع الشخصية المقصوصة: خلفية فقط ثم نحرك الشخصية فوقها
        img = ai({"action": "generate-image", "prompt": ("2D cartoon scene: " + scene)[:1800],
                  "scene": visual(scene)[:1500], "references": [] if sprite else refs, "background": bool(sprite)})
        save(img["image"], f"s{i}.img")
        length = lengths[i]
        w = words.split()
        chunks = [" ".join(w[k:k+8]) for k in range(0, len(w), 8)]
        step = length / max(1, len(chunks))
        ass(f"s{i}.ass", [(k*step, (k+1)*step, c) for k, c in enumerate(chunks)], 46, 220 if short else 40, W, H)
        frames = int(length * 30) + 1
        zoom = (f"[0:v]scale={W*2}:{H*2}:force_original_aspect_ratio=increase,crop={W*2}:{H*2},"
                f"zoompan=z='1+0.1*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps=30")
        inputs = ["-i", f"s{i}.img"]
        if sprite:
            inputs += ["-loop", "1", "-framerate", "30", "-i", sprite]
            side = "80" if i % 2 == 0 else "W-w-80"
            start = "-w" if i % 2 == 0 else "W"
            zoom += (f"[bg];[1:v]format=rgba,scale=-2:540,pad=iw+40:ih+40:20:20:color=black@0,"
                     f"rotate='0.04*sin(2*PI*t*1.1)':c=none,"
                     f"scale=w=iw:h='trunc(ih*(1+0.025*sin(2*PI*t*3))/2)*2':eval=frame[c];[bg][c]overlay="
                     f"x='if(lt(t,0.7),{start}+({side}-({start}))*t/0.7,{side})':y='H-h+30-if(lt(t,0.7),60,18)*abs(sin(2*PI*t*1.6))'")
        run(*inputs, "-i", f"s{i}.wav", "-filter_complex",
            f"{zoom},subtitles=s{i}.ass,format=yuv420p[v];[{2 if sprite else 1}:a]apad[a]",
            "-map", "[v]", "-map", "[a]", "-t", f"{length:.2f}", "-c:v", "libx264", "-c:a", "aac", "-ar", "44100", "-ac", "2", f"p{i}.mp4")
        parts.append(f"file 'p{i}.mp4'")
        print("scene", i + 1, "done")
    open("list.txt", "w").write("\n".join(parts))
    run("-f", "concat", "-safe", "0", "-i", "list.txt", "-c", "copy", "video.mp4")
    if PUPPET and not short:
        open("tall.txt", "w").write("\n".join(f"file 'q{i}.mp4'" for i in range(len(scripts))))
        run("-f", "concat", "-safe", "0", "-i", "tall.txt", "-c", "copy", "vertical.mp4")
    for name in ("video.mp4", "vertical.mp4"):  # مستوى الصوت القياسي
        if os.path.exists(name):
            run("-i", name, "-c:v", "copy", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:a", "aac", "-ar", "44100", "loud.mp4")
            os.replace("loud.mp4", name)
    return short

def load(path, default):
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else default

def write_stats():
    s = get("channels?part=statistics&mine=true")["items"][0]["statistics"]
    top = sorted(channel_videos(), key=per_day, reverse=True)[:5]
    learned = load("stats.json", {}).get("learn", {})  # ذاكرة المساعد تبقى
    json.dump({"learn": learned, "subscribers": s.get("subscriberCount", 0), "views": s.get("viewCount", 0), "videos": s.get("videoCount", 0),
               "top": [{"title": v["snippet"]["title"], "views": v["statistics"].get("viewCount", 0)} for v in top],
               "updated": datetime.now().strftime("%Y-%m-%d %H:%M")}, open("stats.json", "w", encoding="utf-8"), ensure_ascii=False)

def keywords(text):
    """الكلمات المهمة بعد توحيد الحروف وحذف التشكيل وأدوات الربط"""
    text = re.sub(r"[\u064B-\u0652\u0640]", "", text)
    text = re.sub("[أإآ]", "ا", text).replace("ة", "ه").replace("ى", "ي")
    skip = {"الذي", "التي", "هذا", "هذه", "يجد", "يكتشف", "بطل", "البطل", "قصه", "عندما", "لكن", "فجاه"}
    words = (re.sub(r"^[وف]?(ال|لل)", "", w) for w in re.findall(r"[\u0621-\u064A]+", text))
    return {w for w in words if len(w) > 2 and w not in skip}

def repeated(topic, old):
    new = keywords(topic)
    for o in old:
        seen = keywords(o)
        if difflib.SequenceMatcher(None, topic, o).ratio() > 0.6:
            return True
        if new and seen and len(new & seen) / min(len(new), len(seen)) >= 0.5 and len(new & seen) >= 2:
            return True
    return False

# أنواع القصص بالتناوب، ضمن المسموح في قوانين القناة
# أنواع المغامرات الخيالية: الوصف ثم كلمات تعرّف بها على نجاح كل نوع في القناة
GENRES = {
    "بطل له قدرة خارقة غير معتادة يتعلم استخدامها ويواجه بها خطراً": "قوة|قوى|خارق",
    "اختيار مصيري غامض يواجهه البطل وله عواقب مفاجئة": "هل |المفتاح|الباب|تختار|ستنظر",
    "رحلة مغامرة إلى أرض خيالية لإنقاذ صديق": "رحلة|مغامرة|جزيرة|غابة|أرض",
    "تحدٍّ أو مسابقة قوى بين أبطال ونتيجته مفاجئة": "تحدي|مسابقة|معركة|الفائز",
    "لغز خيالي في مدينة عجيبة لها قانون غريب": "لغز|سر|مدينة|اختفى",
    # أسلوب العوالم العجيبة: شيء صغير أو جماد يتكلم ويطلب المساعدة، ويبدأ بـ(في بلدتنا...)
    "عالم عجيب دافئ: أشياء أو كائنات صغيرة تتكلم ولها بلدة خاصة، والبطل يزورها ويحل مشكلتها": "بلدة|مدينة|النمل|الأشياء|مدرستنا|حديقة",
    # أسلوب المواقف الدرامية: عائلة أو مسابقة فيها توتر متصاعد ومفاجأة
    "موقف مشوق مع العائلة أو في مسابقة: التوتر يزيد خطوة بخطوة ثم مفاجأة، بدون إهانة للوالدين": "أمي|أبي|أخي|أطفال|الأخير|الفائز",
}
HASHTAGS = "#a9animation #مغامرات #قصص #انيميشن"

def pick_genre(videos):
    """يختار الأنواع الأعلى مشاهدة وتفاعلاً أكثر، مع تجربة الباقي"""
    def score(v):
        st = v.get("statistics", {})
        return per_day(v) * (1 + 20 * (int(st.get("likeCount", 0)) + int(st.get("commentCount", 0))) / max(1, int(st.get("viewCount", 0))))
    scores = {}
    for name, words in GENRES.items():
        found = [score(v) for v in videos if re.search(words, v["snippet"]["title"])]
        scores[name] = sum(found) / len(found) if found else 0
    base = sum(scores.values()) / len(scores) or 1
    return random.choices(list(scores), [max(scores[n], base * 0.4) for n in scores])[0]

import random

# تقسيم الفيديو الطويل إلى أجزاء شورتس متساوية: أقل من 6 دقائق جزئين، و6 دقائق 3 أجزاء، وهكذا
def clip_ranges(total, quiet=()):
    count = max(2, int((total + 1) // PART_LEN))  # +1 لفروق الثواني
    cuts = [0]
    for n in range(1, count):
        aim = total * n / count
        room = max(0, min(3, (SHORT_MAX - 1 - total / count) / 2))  # حتى لا يزيد جزء عن الحد فيتقص
        near = [q for q in quiet if abs(q - aim) <= room]  # القص عند سكتة قريبة
        cuts.append(min(near, key=lambda q: abs(q - aim)) if near else aim)
    return list(zip(cuts, cuts[1:] + [total]))

def silences(path):
    log = subprocess.run(["ffmpeg", "-hide_banner", "-i", path, "-vn", "-af", "silencedetect=noise=-35dB:d=0.25", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    return [float(x) - 0.12 for x in re.findall(r"silence_end: ([\d.]+)", log)]

def upload_clips(title, desc, kids, hook="", look="", start_at=None):
    global AUTH
    source = "vertical.mp4" if os.path.exists("vertical.mp4") else "video.mp4"
    total = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", source]))
    for n, (start, end) in enumerate(clip_ranges(total, silences(source)), 1):
        try:
            run("-ss", f"{start:.2f}", "-t", f"{min(end - start, SHORT_MAX - 1):.2f}", "-i", "vertical.mp4" if os.path.exists("vertical.mp4") else "video.mp4",
                *([] if os.path.exists("vertical.mp4") else ["-vf", "crop=406:720,scale=720:1280"]), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "clip.mp4")
            AUTH = {"Authorization": "Bearer " + token()}
            when = start_at + timedelta(hours=2 * n) if start_at else next_slot(channel_videos())
            body = {"snippet": {"title": f"{title[:80]} | الجزء {n}", "description": desc + " #shorts"},
                    "status": {"privacyStatus": "private", "publishAt": when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                               "selfDeclaredMadeForKids": kids, "containsSyntheticMedia": True}}
            _, headers = http(UP + "videos?uploadType=resumable&part=snippet,status", json.dumps(body).encode(),
                              {**AUTH, "Content-Type": "application/json"})
            _clip, _ = http(headers["Location"], open("clip.mp4", "rb").read(), {**AUTH, "Content-Type": "video/mp4"}, "PUT")
            print("clip", n, "publishes at", when)
            if PUPPET:
                import puppet
                puppet.thumbnail("clip.jpg", hook, title, look, part=n)
                vid = json.loads(_clip)["id"]
                http(UP + "thumbnails/set?uploadType=media&videoId=" + vid, open("clip.jpg", "rb").read(), {**AUTH, "Content-Type": "image/jpeg"})
        except Exception as e:
            print("clip", n, "failed:", e)

# فلتر ثابت لا يعتمد على الذكاء الاصطناعي: أي كلمة منها تمنع النشر
BLOCKED = ("سحر|سحرة|ساحر|ساحرة|شعوذة|مشعوذ|تعويذة|عراف|عرافة|تنجيم|برجك|الأبراج الفلكية|صنم|أصنام|آلهة|إلهة|خمر|خمرة|قمار|مخدرات|"
           "عشيق|عشيقة|حبيبتي|قبلني|عاري|عارية|انتحار|انتحر|ذبح|دماء|جثة|كفر|شيطاني")

def blocked(text, extra=()):
    text = re.sub(r"[\u064B-\u0652\u0640]", "", text)
    for word in BLOCKED.split("|") + [x for x in extra if x]:
        m = re.search(r"(?<![\u0621-\u064A])[وفبل]?(?:ال|لل)?" + re.escape(word) + r"(?![\u0621-\u064A])", text)
        if m:
            return m.group(0)
    return None

STRICT = ("راجع السلامة فقط. ارفض إذا وُجدت مخالفة حقيقية: سحر أو ادعاء غيب أو خلق أو شرك أو استهزاء بالدين، رومانسية أو عري، "
          "ألفاظ بذيئة، عنف دموي أو مؤذٍ، عقوق الوالدين، محتوى مملوك لغير القناة. "
          "لا ترفض بسبب نوع القصة أو أسلوبها أو جودتها، والخيال العادي (مدن عجيبة، أشياء تتكلم، قدرات خارقة) مسموح")

# بنك القصص: stories.txt ، كل قصة تبدأ بسطر "=== العنوان" (والطويلة "=== طويل: العنوان")
def next_story(history, long):
    if not os.path.exists("stories.txt"):
        return None
    text = open("stories.txt", encoding="utf-8-sig").read().replace("\u200b", "")
    for block in re.split(r"(?m)^\s*===", text)[1:]:
        head, _, body = block.partition("\n")
        is_long = head.strip().startswith("طويل")
        title = re.sub(r"^\s*طويل\s*[:：]?", "", head).strip()[:100]
        if title and body.strip() and is_long == long and title not in history:
            return title, to_scenes(body)
    return None

def to_scenes(body):
    body = re.sub(r"\([^)]*\)", "", body)  # وصف النبرة لا يُنطق
    lines = [x.strip() for x in body.splitlines() if x.strip() and not re.match(r"^(الجزء|المشهد)\s+\S+\s*[:：]?$", x.strip())]
    size = max(1, -(-len(lines) // 14))
    return "\n".join(f"المشهد {n + 1}\nالكلام: " + " ".join(lines[i:i + size]) for n, i in enumerate(range(0, len(lines), size)))

# قصص مرفوعة من الصفحة: inbox/followers و inbox/books
def queue(kind):
    for path in sorted(glob.glob(f"inbox/{kind}/*.json")):
        data = load(path, {})
        for n, story in enumerate(data.get("stories", [])):
            yield path, data, n, story

def scenes_text(body, outro=""):
    """يقسم القصة كما هي إلى مشاهد من جمل كاملة، بدون إعادة كتابتها"""
    scenes, part = [], ""
    for sentence in re.split(r"(?<=[.!؟?…])\s+|\n+", body):
        part = (part + " " + sentence).strip()
        if len(part.split()) >= 40:
            scenes.append(part)
            part = ""
    scenes += [x for x in (part, outro) if x]
    return "\n".join(f"المشهد {n + 1}\nالكلام: {x}" for n, x in enumerate(scenes))

def finish(path, data, n):
    """يحذف القصة من الطابور بعد معالجتها"""
    del data["stories"][n]
    if data["stories"]:
        json.dump(data, open(path, "w", encoding="utf-8"), ensure_ascii=False)
    else:
        os.remove(path)

def next_saturday(videos):
    """أول سبت فاضي الساعة 6 مساءً بتوقيت مصر"""
    taken = {parse_time(v["status"].get("publishAt") or v["snippet"]["publishedAt"]).replace(minute=0, second=0, microsecond=0)
             for v in videos}
    now = datetime.now().astimezone()
    day = now.date() + timedelta(days=(5 - now.weekday()) % 7)
    while True:
        t = datetime(day.year, day.month, day.day, 18).astimezone()
        if t > now + timedelta(hours=1) and t not in taken:
            return t
        day += timedelta(days=7)

def publish_queued(kind, cfg, banned, history):
    """ينشر أول قصة صالحة من الطابور. يرجع True لو نشر"""
    global AUTH
    item = next(queue(kind), None)
    while item:
        path, data, n, story = item
        title, body = story["title"].strip()[:90], story["text"].strip()
        if body[:300] in history or (kind == "books" and title in history):  # اتنشرت قبل كده
            print("already published, skipped:", title)
            finish(path, data, n)
            item = next(queue(kind), None)
            continue
        word = blocked(title + " " + body, banned)
        if word or not ai({"action": "review", "rules": STRICT + f" | الممنوع: {cfg['rules'].get('forbidden', '')}", "script": body})["pass"]:
            print("story rejected:", title, word or "")
            os.makedirs("inbox/rejected", exist_ok=True)
            json.dump(story, open(f"inbox/rejected/{os.path.basename(path)[:-5]}-{int(time.time())}.json", "w", encoding="utf-8"), ensure_ascii=False)
            finish(path, data, n)
            item = next(queue(kind), None)
            continue
        AUTH = {"Authorization": "Bearer " + token()}
        videos = channel_videos()
        when = next_saturday(videos) if kind == "followers" else None
        script = scenes_text(body, OUTRO if kind == "followers" else "")
        publish(cfg, script, title, title, banned, history, videos, [], when, [body[:300]])
        finish(path, data, n)
        return True
        
    return False

def optional(payload):
    """مرحلة تحسين اختيارية: لو فشلت نكمل بدونها"""
    try:
        return ai(payload)
    except Exception as e:
        print(payload["action"], "skipped:", str(e)[:200])
        return {}

def main():
    global AUTH
    AUTH = {"Authorization": "Bearer " + token()}
    write_stats()
    if "stats" in sys.argv:
        return
    history = load("history.json", [])
    cfg = json.load(open("settings.json", encoding="utf-8"))
    r = cfg["rules"]
    rules = f"المسموح: {r.get('allowed','')} | الممنوع: {r.get('forbidden','')} | قواعد: {r.get('extra','')}"
    try:
        import learn
        rules += learn.lessons_text()
    except Exception as e:
        print("lessons skipped:", e)
    banned = [x.strip() for x in re.split(r"[\n,،;؛]+", r.get("forbidden", "")) if x.strip()]
    try:  # المساعد يتعلم من الفيديوهات المنشورة، وفشله لا يوقف النشر
        import learn
        learn.run(sys.modules[__name__], banned)
    except Exception as e:
        print("learn failed:", e)
    while publish_queued("followers", cfg, banned, history):  # قصص المتابعين فوراً
        pass
    if "followers" in sys.argv:
        return
    long = "long" in sys.argv  # الطويل: مغامرة من 3 أجزاء
    if not long and publish_queued("books", cfg, banned, history):  # قصص ملف PDF قبل التأليف، ما عدا ميعاد الطويل
        return
    AUTH = {"Authorization": "Bearer " + token()}
    videos = channel_videos()
    genre = "مغامرة خيالية من 3 أجزاء" if long else pick_genre(videos)
    print("genre:", genre)
    rules += f" | نوع هذه المرة إجباري: {genre}. غيّر الشخصيات والمكان والبداية والنهاية عن العناوين السابقة"
    rules += (" | حكاية خيالية للمتعة فقط (لا علوم ولا اختراعات ولا معلومات). يحدث فيها أشياء عجيبة: مدينة كل أهلها سيارات أو يلعبون لعبة غريبة | يحكيها البطل بنفسه للناس: بداية مشوقة من أول جملة، مشكلة، تصاعد، مواجهة، ونهاية عادلة سعيدة"
              " | التزام بالآداب الإسلامية: ممنوع السحر والسحرة والشعوذة وادعاء علم الغيب والآلهة والشرك والسخرية من الدين، وممنوع الرومانسية والعري والألفاظ البذيئة. القوى خيال بطولي فقط")
    rules += " | أسلوب قصة القوة الخارقة فقط (حماس ومغامرة) وليس أحداثها: ممنوع تكرار العمر 13 وقوى العناصر الخمس والمتنمر والمعلم المقنع والضباب. اخترع قدرة وعالماً وشخصيات ومشكلة ونهاية جديدة"
    rules += (" | سياسة يوتيوب: محتوى أصلي لا ينسخ غيره، بدون شخصيات أو أفلام أو أغانٍ مملوكة، بدون أخبار أو نصائح طبية أو مالية"
              " أو أشخاص حقيقيين، بدون عنف مؤذٍ أو محتوى صادم، العنوان يطابق القصة ولا يضلل، ولكل قصة أحداث ودرس أو فكرة خاصة بها")
    rules += (" | لا تكتب وصف النبرة بين أقواس داخل الكلام | قصة تفاعلية وليست سرداً: أغلب الكلام حوار بين البطل وشخصية أخرى، يبدأ كلام البطل بـ(قلت:) وكلام غيره بـ(قال:)، وفي كل مشهد فعل يحدث ورد فعل عليه، وتنتهي بسؤال قصير للمشاهد")
    if long:
        rules += " | القصة 3 أجزاء متساوية: (1) البطل يكتشف المشكلة، (2) يتعلم ويستعد، (3) المواجهة والنهاية. كل جزء ينتهي بموقف يشوق للتالي"
    print("channel:", get("channels?part=statistics&mine=true")["items"][0]["statistics"])
    for v in sorted(videos, key=per_day, reverse=True)[:3]:
        print("top:", v["snippet"]["title"], v["statistics"].get("viewCount", 0))
    ranked = [v["snippet"]["title"] for v in sorted((v for v in videos if v["status"]["privacyStatus"] == "public"), key=per_day, reverse=True)]
    trending, script, own = [], None, None
    story = next_story(history, long)
    if story:
        # قصتك أولاً، وتمر على نفس فلتر الكلمات والمراجعة الصارمة
        topic, draft = story
        word = blocked(topic + " " + draft, banned)
        if not word and ai({"action": "review", "rules": STRICT + f" | الممنوع: {r.get('forbidden', '')}", "script": draft})["pass"]:
            script, own = draft, topic
            print("story from bank:", topic)
        else:
            raise SystemExit(f"قصتك «{topic}» لم تجتز القوانين {word or ''}، عدّلها أو احذفها من stories.txt")
    else:
        trending = []
        try:
            after = (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
            q = urllib.parse.quote("قصص خيالية مغامرات انيميشن")
            trending = [x["snippet"]["title"] for x in get(f"search?part=snippet&type=video&order=viewCount&maxResults=15&relevanceLanguage=ar&q={q}&publishedAfter={after}")["items"]]
        except Exception as e:
            print("trending skipped:", e)
        ideas = ai({"action": "ideas", "rules": rules, "old": (history + [v["snippet"]["title"] for v in videos])[-60:],
                    "best": ranked[:5], "weak": ranked[-3:] if len(ranked) > 7 else [], "trending": trending})["text"]
        ideas = [re.sub(r"^[\d\-.\s)]+", "", x.replace("*", "")).strip()[:400] for x in ideas.splitlines()]
        script, backup = None, None
        for topic in [x for x in ideas if x and not repeated(x, history + [v["snippet"]["title"] for v in videos]) and not any(b.lower() in x.lower() for b in banned)][:3]:
            outline = optional({"action": "outline", "topic": topic, "rules": rules}).get("text", "")
            draft = ai({"topic": topic, "style": genre, "duration": 240 if "long" in sys.argv else 110, "rules": rules, "outline": outline})["script"]
            edited = optional({"action": "polish", "script": draft, "rules": rules})
            score = edited.get("score")
            if edited.get("script") and len(edited["script"]) > len(draft) * 0.7:
                draft = edited["script"]
            print("story score:", score)
            count = sum(len(spoken(x).split()) for x in scenes_of(draft))
            if long and count < 340:  # أقل من 3 دقائق تقريباً
                print("too short for long video:", count, "words")
                continue
            word = blocked(draft, banned)
            if word:
                print("blocked word:", word)
                continue
            # مراجعة سلامة بعد فلتر الكلمات
            safety = STRICT + f" | الممنوع: {r.get('forbidden', '')} | {r.get('extra', '')}"
            if ai({"action": "review", "rules": safety, "script": draft})["pass"]:
                if score is None or score >= 7:
                    script = draft
                    break
                if not backup or score > backup[0]:
                    backup = (score, draft, topic)  # نحتفظ بأفضل قصة ضعيفة
                continue
            print("rejected by review:", topic)
        if not script and backup:
            _, script, topic = backup
    if not script:
        raise SystemExit("لا يوجد سيناريو اجتاز القوانين، لن يُنشر شيء.")
    publish(cfg, script, topic, own, banned, history, videos, trending)

def publish(cfg, script, topic, own, banned, history, videos, trending, when=None, extra=()):
    """يصمم الفيديو ويرفعه. when: موعد محدد، extra: نص يحفظ في السجل"""
    global AUTH
    sprite = None
    if cfg.get("sprite") and not ACT:
        sprite = "sprite.png"
        save(cfg["sprite"], sprite)
    global STORY_TITLE
    STORY_TITLE = topic
    short = build_video(scenes_of(script), cfg["references"], sprite)
    if PUPPET:
        sprite = None

    meta = ai({"action": "metadata", "script": script, "tags": sorted(set(re.findall(r"#\w+", " ".join(trending))))[:15]})["text"].strip().split("\n")
    title = re.sub(r"[*#<>{}\\]|العنوان\s*:", "", meta[0]).strip()[:100] or topic[:100]
    title = own or title
    if not own and repeated(title, history + [v["snippet"]["title"] for v in videos]):
        raise SystemExit("العنوان مكرر، لن يُنشر شيء: " + title)
    if blocked(title, banned):
        raise SystemExit("العنوان مخالف، لن يُنشر شيء.")
    desc = HASHTAGS + (" #shorts" if short else "")  # الوصف هاشتاجات فقط بدون شرح القصة
    hook, look = "", visual(scenes_of(script)[0])
    if PUPPET:
        import puppet
        hook = optional({"action": "hook", "script": script[:4000], "title": title}).get("text", "")
        hook = re.sub(r'[*#"«»\n]', " ", hook).strip()
        if not hook or len(hook.split()) > 6 or blocked(hook, banned):
            hook = " ".join(re.split(r"[.!؟?،…]", spoken(scenes_of(script)[0]))[0].split()[:4])
        puppet.thumbnail("thumb.jpg", hook, title, look, land=not short)
    else:
        ass("t.ass", [(0, 5, title)], 80, 60)
        base = "[0:v]scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720"
        if sprite:
            base += "[bg];[1:v]scale=-2:560[c];[bg][c]overlay=60:H-h"
        run("-i", "s0.img", *(["-i", sprite] if sprite else []), "-filter_complex", base + ",subtitles=t.ass", "-frames:v", "1", "-q:v", "4", "thumb.jpg")

    AUTH = {"Authorization": "Bearer " + token()}
    chosen = when
    when = when or next_slot(channel_videos())
    body = {"snippet": {"title": title, "description": desc},
            "status": {"privacyStatus": "private", "publishAt": when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                       "selfDeclaredMadeForKids": bool(cfg.get("kids")), "containsSyntheticMedia": True}}
    _, headers = http(UP + "videos?uploadType=resumable&part=snippet,status", json.dumps(body).encode(),
                      {**AUTH, "Content-Type": "application/json"})
    out, _ = http(headers["Location"], open("video.mp4", "rb").read(), {**AUTH, "Content-Type": "video/mp4"}, "PUT")
    vid = json.loads(out)["id"]
    print("uploaded", vid, "publishes at", when)
    history += [topic, title, *extra]
    json.dump(history, open("history.json", "w", encoding="utf-8"), ensure_ascii=False)
    try:
        http(UP + "thumbnails/set?uploadType=media&videoId=" + vid, open("thumb.jpg", "rb").read(), {**AUTH, "Content-Type": "image/jpeg"})
    except Exception as e:
        print("thumbnail failed:", e)
    import learn
    if not short and learn.parts_allowed():  # المساعد يوقف الأجزاء لو كانت تخسر مشاهدات
        upload_clips(title, desc, bool(cfg.get("kids")), hook, look, chosen)

if __name__ == "__main__":
    main()
