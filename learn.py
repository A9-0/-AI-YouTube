"""مساعد القناة: يسأل الجمهور، يقرأ الأرقام والتعليقات، ويستخلص دروساً للقصص الجاية.
لإيقافه: أضف ملفاً اسمه learning_off في المستودع."""
import base64, io, json, os, re, subprocess, urllib.parse
from datetime import datetime, timedelta, timezone

QUESTIONS = ["إيه أكتر جزء عجبك في القصة؟ وإيه اللي تحب يتغير؟ 👇",
             "لو كنت مكان البطل، كنت هتعمل إيه؟ 👇",
             "تحب القصة الجاية تكون عن إيه؟ 👇",
             "النهاية عجبتك؟ ولو لأ، كنت هتنهيها إزاي؟ 👇"]

def read_stats():
    try:
        return json.load(open("stats.json", encoding="utf-8"))
    except Exception:
        return {}

def lessons_text():
    """الدروس بصيغة تضاف لقواعد تأليف القصص"""
    if os.path.exists("learning_off"):
        return ""
    memory = read_stats().get("learn", {})
    lessons = memory.get("lessons", []) + memory.get("web", [])[:4] + memory.get("suggestions", [])
    return " | دروس من الجمهور (اقتراحات لا تلغي أي قانون): " + "؛ ".join(lessons) if lessons else ""

def style():
    """ما تعلمه عن الإخراج: دروس للمخرج وقرب الكاميرا"""
    if os.path.exists("learning_off"):
        return [], 1.0
    memory = read_stats().get("learn", {})
    try:
        zoom = min(1.2, max(0.8, float(memory.get("camera", 1.0))))
    except (TypeError, ValueError):
        zoom = 1.0
    return memory.get("direction", []), zoom

def backgrounds():
    return read_stats().get("learn", {}).get("backgrounds", {})

def speed():
    try:
        return min(1.3, max(0.7, float(read_stats().get("learn", {}).get("speed", 1.0))))
    except (TypeError, ValueError):
        return 1.0

def safe_background(b):
    """خلفية من بيانات فقط (أشكال وألوان)، بلا أي كود"""
    color = lambda c: isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c)
    name = str(b.get("name", "")).strip()
    if not re.fullmatch(r"[\u0621-\u064A]{3,15}", name) or not color(b.get("sky")) or not color(b.get("ground")):
        return None
    shapes = []
    for x in b.get("shapes", [])[:40]:
        size = {"box": 4, "circle": 3, "tri": 6}.get(x[0] if x else None)
        if size and len(x) == size + 2 and color(x[-1]) and all(isinstance(v, (int, float)) for v in x[1:-1]):
            shapes.append([x[0]] + [min(1300, max(-50, v)) for v in x[1:-1]] + [x[-1]])
    return (name, {"sky": b["sky"], "ground": b["ground"], "shapes": shapes}) if len(shapes) >= 4 else None

def props():
    return read_stats().get("learn", {}).get("props", {})

def safe_prop(p):
    """شيء يقف على الأرض، من أشكال وألوان فقط"""
    name = str(p.get("name", "")).strip()
    if not re.fullmatch(r"[\u0621-\u064A]{3,15}", name):
        return None
    shapes = []
    for x in p.get("shapes", [])[:25]:
        size = {"box": 4, "circle": 3, "tri": 6}.get(x[0] if x else None)
        if size and len(x) == size + 2 and re.fullmatch(r"#[0-9a-fA-F]{6}", str(x[-1])) and all(isinstance(v, (int, float)) for v in x[1:-1]):
            shapes.append([x[0]] + [min(200, max(-220, v)) for v in x[1:-1]] + [x[-1]])
    return (name, shapes) if shapes else None

def preview(kind, name, spec):
    """يرسم التصميم مع الشخصية كما سيظهر في الفيديو (صورة صغيرة base64)"""
    try:
        import PIL
    except ImportError:
        subprocess.run("sudo apt-get install -y python3-pil libraqm0", shell=True, check=True)
    from PIL import Image
    import puppet as P
    frames = (0.15, 0.4, 0.65, 0.85) if kind == "move" else (0,)
    sheet = Image.new("RGB", (360 * len(frames), 640), "white")
    for i, u in enumerate(frames):
        pen = P.Pen()
        P.ARMS.clear()
        if kind == "background":
            P.CUSTOM["preview"] = spec
        P.scenery(pen, "preview" if kind == "background" else "home", 1.0)
        if kind != "background":
            pen.blur()
        if kind == "prop":
            P.PROPS_MADE[name] = spec
            P.draw_made(pen, name, 560)
            P.PROPS_MADE.pop(name, None)
        if kind == "move":
            P.MOVES[name] = spec
            P.MOVE = P.move_at(name, u * 2.6, 0.001)
        P.character(pen, 360, 1112, 1.0, "", "idle")
        P.MOVE = None
        P.MOVES.pop(name, None)
        sheet.paste(pen.img.resize((360, 640)), (i * 360, 0))
    P.CUSTOM.pop("preview", None)
    out = io.BytesIO()
    sheet.save(out, "PNG")
    return base64.b64encode(out.getvalue()).decode()

DAILY_CHECKS = 6  # أقصى فحوصات صور في اليوم، حتى تبقى الحصة للصوت والتأليف

def checks_used(memory):
    return memory.get("checks", {}).get(str(datetime.now().date()), 0)

def perfect(a, kind, name, spec, check, memory):
    """يرى التصميم ويحسنه (محاولتان)، ولا يحفظ إلا ما يحصل على 6 من 10 أو أكثر"""
    best, best_score = None, 0
    for attempt in range(2):
        used = checks_used(memory)
        if used >= DAILY_CHECKS:
            break
        try:
            body = {"action": "critique", "kind": kind, "name": name, "spec": spec, "image": preview(kind, name, spec)}
            memory["checks"] = {str(datetime.now().date()): used + 1}
            reply = json.loads(a.http(a.WORKER, json.dumps(body).encode(), {"Content-Type": "application/json"})[0])["text"]
            found = json.loads(re.search(r"\{[\s\S]*\}", reply).group(0))
            score = float(found.get("score", 0))
        except Exception as e:
            print("learn: check failed:", str(e)[:150])
            return best if best_score >= 6 else None
        print("learn:", kind, name, "try", attempt + 1, "score", score, str(found.get("problem", ""))[:80])
        if score > best_score:
            best, best_score = spec, score
        if score >= 8:
            break
        fixed = check(found.get("fixed") or {})
        if not fixed:
            break
        spec = fixed[1]
    if best_score >= 6:
        return best
    if best is not None:  # تصميم ضعيف: لا نصرف عليه حصة مرة أخرى
        memory["failed"] = (memory.get("failed", []) + [name])[-100:]
    return None

def prepare(a, banned, story, have):
    """قبل صنع الفيديو: يصمم ما تحتاجه القصة ولا يوجد، ويحفظه للمرات القادمة"""
    if os.path.exists("learning_off"):
        return
    try:
        stats = read_stats()
        memory = stats.setdefault("learn", {})
        saved, things = memory.setdefault("backgrounds", {}), memory.setdefault("props", {})
        if checks_used(memory) >= DAILY_CHECKS:
            return  # لا فحص متاح، فلا داعي لطلب تصميمات
        body = {"action": "needs", "story": story, "have": " ".join(list(have) + list(saved) + list(things) + list(memory.get("moves", {})))}
        reply = json.loads(a.http(a.WORKER, json.dumps(body).encode(), {"Content-Type": "application/json"})[0])["text"]
        found = json.loads(re.search(r"\{[\s\S]*\}", reply).group(0))
        acts = memory.setdefault("moves", {})
        def named(check):  # المصلَّح قد لا يعيد الاسم
            return lambda name: lambda fixed: check(dict(fixed, name=name)) if isinstance(fixed, dict) else None
        for key, kind, check, store, limit in (("backgrounds", "background", safe_background, saved, 80),
                                              ("props", "prop", safe_prop, things, 80),
                                              ("moves", "move", safe_move, acts, 60)):
            for item in found.get(key, [])[:1]:
                made = check(item)
                if not made or made[0] in have or made[0] in store or made[0] in memory.get("failed", []) or len(store) >= limit or a.blocked(made[0], banned):
                    continue
                try:
                    good = perfect(a, kind, made[0], made[1], named(check)(made[0]), memory)
                except Exception as e:
                    print("learn: check failed:", str(e)[:150])
                    continue
                if good:
                    store[made[0]] = good
                    print("learn: saved", kind, made[0])
        json.dump(stats, open("stats.json", "w", encoding="utf-8"), ensure_ascii=False)
    except Exception as e:
        print("learn: prepare skipped:", str(e)[:150])

def moves():
    return read_stats().get("learn", {}).get("moves", {})

def safe_move(m):
    """حركة من أرقام فقط: زوايا الذراعين ونزول الجسم وميله"""
    name = str(m.get("name", "")).strip()
    if not re.fullmatch(r"[\u0621-\u064A]{3,15}", name) or re.search("سجد|سجود|ركع|ركوع|صلا|يصلي|رقص|يرقص|ضرب|يضرب", name):
        return None
    limits = (("t", 0, 1, 0), ("right", -1.6, 4.7, 1.35), ("left", -1.6, 4.7, 1.8), ("down", 0, 70, 0), ("lean", -40, 40, 0))
    frames = []
    for f in m.get("frames", [])[:8]:
        if isinstance(f, dict) and all(isinstance(f.get(k, d), (int, float)) for k, lo, hi, d in limits):
            frames.append([min(hi, max(lo, f.get(k, d))) for k, lo, hi, d in limits])
    return (name, sorted(frames)) if len(frames) >= 2 else None

def research(a, banned, memory, have):
    """مرة في الأسبوع: بحث في النت ونصائح وخلفيات جديدة"""
    week = datetime.now().strftime("%Y-%W")
    if memory.get("week") == week:
        return
    try:
        reply = a.ai({"action": "research", "have": " ".join(have)})["text"]
        found = json.loads(re.search(r"\{[\s\S]*\}", reply).group(0))
        tips = [str(x).strip()[:160] for x in found.get("tips", [])]
        memory["web"] = [x for x in tips if x and "http" not in x and not a.blocked(x, banned)][:6]
        saved = memory.get("backgrounds", {})
        for item in found.get("backgrounds", [])[:1]:
            made = safe_background(item)
            if not made or made[0] in saved or made[0] in memory.get("failed", []) or len(saved) >= 80 or a.blocked(made[0], banned):
                continue
            check = lambda fixed, name=made[0]: safe_background(dict(fixed, name=name)) if isinstance(fixed, dict) else None
            good = perfect(a, "background", made[0], made[1], check, memory)
            if good:
                saved[made[0]] = good
                print("learn: new background", made[0])
        memory["backgrounds"] = saved
        memory["week"] = week
    except Exception as e:
        print("learn: no research:", str(e)[:150])

REPLIES = {"thanks": "العفو، نورتنا", "praise": "تسلم، نورتنا", "suggestion": "شكراً على اقتراحك"}
HEARTS = "❤♥🧡💛💚💙💜🖤🤍🤎💖💗💕💞💓💘💝🩷🩵"
PRAISE = r"حلو|جميل|روع|ممتاز|عظمه|عظمة|تحفة|تحفه|برافو|احسنت|أحسنت|ابداع|إبداع|ما ?شاء الله"

def emoji_only(text):
    """تعليق بلا أي حروف: "praise" لو فيه قلب، و"ignore" لغيره، وNone لو فيه كلام"""
    if re.search(r"[A-Za-z0-9\u0621-\u064A\u0660-\u0669]", text.replace("<3", "❤")):
        return None
    return "praise" if any(c in HEARTS for c in text) or "<3" in text else "ignore"

# تشجيع فقط (التعليق كله): يعامل كالمدح، ولا يحتاج ذكاء اصطناعي
SUPPORT = (r"(?:(?:لا (?:تتوقف|توقف)|(?:ما|م) ?(?:توقف|تتوقف|وقف|تقف)ش|استمر(?:وا|ي)?|واصل(?:وا|ي)?|كمل(?:وا|ي)?|اكمل(?:وا|ي)?|"
           r"بالتوفيق|ربنا يوفقك|الله يوفقك|مستنيين(?: الجديد| الجزء الجاي)?|في انتظار الجديد|عاش|الى الامام|للامام)"
           r"(?: يا (?:بطل|معلم|كبير))?(?: و)? ?)+")

def support(text):
    clean = re.sub(r"[\u064B-\u0652\u0640]", "", text)
    clean = re.sub("[أإآ]", "ا", clean).replace("إلى", "الى")
    clean = " ".join(re.sub(r"[^\u0621-\u064A ]", " ", clean).split())
    return bool(re.fullmatch(SUPPORT, clean + " "))

def refine(kind, text):
    """يفرق بين الشكر والمدح: العفو للشكر، وتسلم للمدح"""
    thanked = re.search(r"شكر|تسلم|جزاك|بارك الله|مشكور|thank", text, re.I)
    if kind == "thanks" and not thanked:
        return "praise"
    if kind == "other" and not re.search(NEGATIVE, text):
        return "thanks" if thanked else "praise" if re.search(PRAISE, text) else kind
    return kind

def thread_comments(a, v, item):
    """تعليق المشاهد نفسه، أو إجابات المشاهدين تحت سؤالنا: [(رقم التعليق، رقم السلسلة، بيانات)]"""
    top = item["snippet"]["topLevelComment"]
    mine = v["snippet"].get("channelId")
    if top["snippet"].get("authorChannelId", {}).get("value") != mine:
        return [] if item["snippet"].get("totalReplyCount") else [(top["id"], top["id"], top["snippet"])]
    if not item["snippet"].get("totalReplyCount"):
        return []
    replies = a.get("comments?part=snippet&maxResults=50&textFormat=plainText&parentId=" + top["id"])["items"]
    return [(c["id"], top["id"], c["snippet"]) for c in replies if c["snippet"].get("authorChannelId", {}).get("value") != mine]

NEGATIVE = r"[؟?]|(?<![\u0621-\u064A])(مش|مو|موش|لا|ولا|مفيش|بدون|غير|وحش|وحشة|سيء|سيئ|ممل|زفت|بس|لكن|غبي|غبية|حمار|كلب|تافه|قرف|زبالة)(?![\u0621-\u064A])"

def clear_thanks(text):
    """تعليق كله شكر فقط (أي كلمة زائدة غير معروفة تذهب للتصنيف)"""
    words = re.sub(r"[^\u0621-\u064A ]", " ", re.sub(r"[\u064B-\u0652\u0640]", "", text)).split()
    thanks = {"شكرا", "تسلم", "تسلمي", "جزاك", "جزاكم", "بارك", "مشكور"}
    extra = {"الله", "خيرا", "خير", "فيك", "فيكم", "جدا", "ليك", "لك", "لكم", "يا", "ايدك", "ايديك"}
    return bool(thanks & set(words)) and set(words) <= thanks | extra

def judge_parts(a, videos, memory):
    """هل الأجزاء تنجح؟ يقارن آخر 60 يوماً، ولو أضعف بوضوح يوقفها. تعود للتجربة حين تقل بياناتها"""
    now = datetime.now(timezone.utc)
    recent = [v for v in videos if v["status"]["privacyStatus"] == "public"
              and timedelta(days=2) < now - a.parse_time(v["snippet"]["publishedAt"]) < timedelta(days=60)]
    groups = [sorted(a.per_day(v) for v in recent if ("| الجزء" in v["snippet"]["title"]) == is_part) for is_part in (True, False)]
    if min(map(len, groups)) < 5:
        ok = True
    else:
        parts, full = (g[len(g) // 2] for g in groups)
        ok = parts >= full * 0.7
    if ok != memory.get("parts", True):
        print("learn: parts", "enabled again" if ok else "stopped: they get fewer views")
    memory["parts"] = ok

def parts_allowed():
    return os.path.exists("learning_off") or read_stats().get("learn", {}).get("parts", True)

def answer(a, banned, videos, memory):
    """بدون مبالغة (حتى 3 في اليوم): الشكر يرد بالعفو، والاقتراح بشكراً، وطالب المساعدة يُترك لصاحب القناة"""
    done, count, calls = memory.get("replied", []), 0, 0
    # الفيديوهات المنشورة فقط: المجدولة لسه خاصة
    public = [v for v in videos if v["status"]["privacyStatus"] == "public"]
    for v in public[:10]:
        try:
            items = a.get("commentThreads?part=snippet&maxResults=20&order=time&textFormat=plainText&videoId=" + v["id"])["items"]
        except Exception as e:
            print("learn: cannot read comments:", str(e)[:120])
            continue  # فشل فيديو واحد لا يوقف الباقي
        try:
            found_comments = [c for item in items for c in thread_comments(a, v, item)]
        except Exception as e:
            print("learn: cannot read replies:", str(e)[:120])
            continue
        for cid, parent, snippet in found_comments:
            if cid in done:
                continue
            try:
                text = snippet["textDisplay"]
                emoji = emoji_only(text)
                if emoji:
                    found = {"type": emoji}
                elif support(text):
                    found, emoji = {"type": "praise"}, "praise"
                elif clear_thanks(text):
                    found = {"type": "thanks"}  # شكر واضح: لا يحتاج ذكاء اصطناعي
                elif calls >= 5:
                    continue
                else:
                    calls += 1
                    raw = a.ai({"action": "comment", "comment": text})["text"]
                    found = json.loads(re.search(r"\{[\s\S]*\}", raw).group(0))
                kind = found.get("type")
                if not emoji:
                    kind = refine(kind, text)
                if kind == "help":
                    # لا نحفظ نص التعليق لأن الملف قد يكون عاماً، بل رابطه فقط
                    link = f"https://youtube.com/watch?v={v['id']}&lc={cid}"
                    memory["needs_you"] = (memory.get("needs_you", []) + [link])[-20:]
                    print("learn: needs your reply:", link)
                elif kind == "suggestion" and found.get("suitable") is True:
                    lesson = str(found.get("lesson", "")).strip()[:120]
                    if lesson and "http" not in lesson and not a.blocked(lesson, banned):
                        memory["suggestions"] = (memory.get("suggestions", []) + [lesson])[-5:]
                if kind in REPLIES:
                    if count >= 3:
                        continue  # يبقى للغد
                    body = {"snippet": {"parentId": parent, "textOriginal": REPLIES[kind]}}
                    a.http(a.YT + "comments?part=snippet", json.dumps(body).encode(), {**a.AUTH, "Content-Type": "application/json"})
                    count += 1
                    print("learn: replied to", kind)
                done.append(cid)
            except Exception as e:
                print("learn: reply failed:", str(e)[:150])
                break
    memory["replied"] = done[-300:]

def ask_audience(a, videos, asked, question=""):
    """تعليق فيه سؤال على الفيديوهات المنشورة (مرة واحدة لكل فيديو)"""
    new = [v for v in videos if v["id"] not in asked and v["status"]["privacyStatus"] == "public"
           and datetime.now(timezone.utc) - a.parse_time(v["snippet"]["publishedAt"]) < timedelta(days=7)]
    for v in new[:4]:
        body = {"snippet": {"videoId": v["id"], "topLevelComment": {"snippet": {
            "textOriginal": question or QUESTIONS[len(asked) % len(QUESTIONS)]}}}}
        try:
            a.http(a.YT + "commentThreads?part=snippet", json.dumps(body).encode(),
                   {**a.AUTH, "Content-Type": "application/json"})
            asked.append(v["id"])
            print("learn: question posted on", v["id"])
        except Exception as e:
            print("learn: cannot comment:", str(e)[:200])
            break

def comments_of(a, vid):
    try:
        data = a.get("commentThreads?part=snippet&order=relevance&maxResults=20&textFormat=plainText&videoId=" + vid)
    except Exception as e:
        print("learn: cannot read comments:", str(e)[:150])
        return []
    out = []
    for item in data.get("items", []):
        top = item["snippet"]["topLevelComment"]["snippet"]
        text = top["textDisplay"].strip()
        mine = top.get("authorChannelId", {}).get("value") == item["snippet"].get("channelId")
        if text and not mine and text not in QUESTIONS:
            out.append(text[:200])
        elif mine and item["snippet"].get("totalReplyCount"):
            try:
                replies = a.get("comments?part=snippet&maxResults=20&textFormat=plainText&parentId=" + item["snippet"]["topLevelComment"]["id"])["items"]
                out += [c["snippet"]["textDisplay"].strip()[:200] for c in replies
                        if c["snippet"].get("authorChannelId", {}).get("value") != item["snippet"].get("channelId")]
            except Exception as e:
                print("learn: cannot read replies:", str(e)[:120])
    return out

def analytics(a):
    """المشاركات ونسبة المشاهدة (تحتاج صلاحية YouTube Analytics، وبدونها نكمل)"""
    today = datetime.now(timezone.utc).date()
    query = urllib.parse.urlencode({"ids": "channel==MINE", "startDate": str(today - timedelta(days=60)),
        "endDate": str(today), "dimensions": "video", "sort": "-views", "maxResults": 50,
        "metrics": "views,shares,averageViewPercentage,subscribersGained"})
    try:
        data = json.loads(a.http("https://youtubeanalytics.googleapis.com/v2/reports?" + query, headers=a.AUTH)[0])
        names = [c["name"] for c in data["columnHeaders"]]
        return {row[0]: dict(zip(names[1:], row[1:])) for row in data.get("rows", [])}
    except Exception as e:
        print("learn: no analytics:", str(e)[:150])
        return {}

SETTINGS = ("lessons", "direction", "camera", "speed")

def measure(videos, extra, metric):
    """وسيط نسبة المشاهدة، أو نسبة الإعجاب لو الإحصائيات غير متاحة. None لو البيانات قليلة"""
    values = []
    for v in videos:
        if metric == "watched":
            x = extra.get(v["id"], {}).get("averageViewPercentage")
            if x is not None:
                values.append(float(x))
        else:
            s = v.get("statistics", {})
            views = int(s.get("viewCount", 0))
            if views >= 30:
                values.append(int(s.get("likeCount", 0)) / views)
    values.sort()
    return (values[(len(values) - 1) // 2] + values[len(values) // 2]) / 2 if len(values) >= 5 else None

def verify(a, videos, extra, memory):
    """يقارن الفيديوهات المنشورة بعد الدرس بما قبله، ويرجع القديم لو النتيجة أسوأ. True لو التجربة مستمرة"""
    trial = memory.get("trial")
    if not trial:
        return False
    now = datetime.now(timezone.utc)
    since = datetime.fromisoformat(trial["since"])
    new = [v for v in videos if v["status"]["privacyStatus"] == "public"
           and a.parse_time(v["snippet"]["publishedAt"]) > since + timedelta(days=1)
           and now - a.parse_time(v["snippet"]["publishedAt"]) > timedelta(days=2)]
    result = measure(new, extra, trial["metric"])
    if result is None:
        if now - since < timedelta(days=21):
            return True
        print("learn: trial ended without enough data, keeping settings")
    elif result < trial["base"] * 0.9:
        memory.update(trial["old"])
        print("learn: lessons made it worse, restored the old ones")
    else:
        print("learn: lessons confirmed")
    memory.pop("trial")
    return False

def save_memory(stats, memory):
    stats["learn"] = memory
    json.dump(stats, open("stats.json", "w", encoding="utf-8"), ensure_ascii=False)

def run(a, banned):
    """a: وحدة auto. تعمل مرة في اليوم، ولا توقف النشر إذا فشلت"""
    if os.path.exists("learning_off"):
        return
    stats = read_stats()
    memory = stats.get("learn", {})
    today = str(datetime.now().date())
    if memory.get("day") == today:
        return
    memory["day"] = today  # محاولة واحدة في اليوم، حتى لو فشلت
    videos = a.channel_videos()
    asked = memory.get("asked", [])
    research(a, banned, memory, list(memory.get("backgrounds", {})) + ["بيت", "شارع", "مدرسة", "فصل", "مسرح", "سوق", "مطبخ",
             "مستشفى", "مكتبة", "بحر", "مصعد", "معمل", "زنزانة", "سماء", "قرية", "صحراء", "غابة", "حديقة", "ليل", "نهر"])
    question = str(memory.get("question", ""))[:120]
    ask_audience(a, videos, asked, "" if a.blocked(question, banned) or "http" in question else question)
    answer(a, banned, videos, memory)
    judge_parts(a, videos, memory)
    memory["asked"] = asked[-200:]
    save_memory(stats, memory)
    extra = analytics(a)
    if verify(a, videos, extra, memory):
        save_memory(stats, memory)
        return  # نختبر الدروس الحالية قبل تعلم جديدة، بدون أي طلب ذكاء اصطناعي
    if str(datetime.now().date() - timedelta(days=3)) < memory.get("learned", ""):
        save_memory(stats, memory)
        return
    public = sorted((v for v in videos if v["status"]["privacyStatus"] == "public"),
                    key=lambda v: v["snippet"]["publishedAt"], reverse=True)[:20]
    rows = []
    for v in public:
        s, x = v.get("statistics", {}), extra.get(v["id"], {})
        rows.append({"title": v["snippet"]["title"], "views_per_day": round(a.per_day(v), 1),
                     "likes": s.get("likeCount", 0), "comments_count": s.get("commentCount", 0),
                     "shares": x.get("shares"), "watched_percent": x.get("averageViewPercentage"),
                     "comments": comments_of(a, v["id"])[:8]})
    if len(rows) >= 3:
        old = {k: memory[k] for k in SETTINGS if k in memory}
        old.setdefault("camera", 1.0)
        old.setdefault("speed", 1.0)
        old.setdefault("lessons", [])
        old.setdefault("direction", [])
        reply = a.ai({"action": "learn", "videos": rows, "old": {k: memory.get(k) for k in ("lessons", "direction", "camera")}})["text"]
        found = json.loads(re.search(r"\{[\s\S]*\}", reply).group(0))
        lessons = [str(x).strip()[:160] for x in found.get("lessons", [])]
        lessons = [x for x in lessons if x and not a.blocked(x, banned)][:8]
        if lessons:
            memory["lessons"] = lessons
        direction = [str(x).strip()[:160] for x in found.get("direction", [])]
        direction = [x for x in direction if x and not a.blocked(x, banned)][:6]
        if direction:
            memory["direction"] = direction
        memory["camera"] = found.get("camera", memory.get("camera", 1.0))
        memory["speed"] = found.get("speed", memory.get("speed", 1.0))
        memory["question"] = str(found.get("question", ""))[:120]
        memory["report"] = str(found.get("report", ""))[:1200]
        memory["learned"] = today
        metric = "watched" if measure(public, extra, "watched") is not None else "likes"
        base = measure(public, extra, metric)
        if base is not None and any(memory.get(k) != old[k] for k in SETTINGS):
            memory["trial"] = {"since": datetime.now(timezone.utc).isoformat(), "old": old, "base": base, "metric": metric}
        print("learn report:", memory["report"])
        for x in memory["lessons"] if lessons else []:
            print("lesson:", x)
    save_memory(stats, memory)
