import base64, json, os, re, subprocess, sys, time, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

WORKER = "https://ai-youtube.mohamedail656t.workers.dev/"
YT = "https://www.googleapis.com/youtube/v3/"
UP = "https://www.googleapis.com/upload/youtube/v3/"
HOURS = [13, 17, 20, 22]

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
    stats = {h: [0, 0, 0.0] for h in HOURS}  # used, public, views per day
    taken = set()
    for v in videos:
        st = v["status"]
        public = st["privacyStatus"] == "public"
        when = st.get("publishAt") or (v["snippet"]["publishedAt"] if public else None)
        if not when:
            continue
        t = parse_time(when)
        taken.add(t.date())
        s = stats[min(HOURS, key=lambda h: abs(h - t.hour))]
        s[0] += 1
        if public:
            s[1] += 1
            s[2] += per_day(v)
    if any(s[0] < 2 for s in stats.values()) or len(videos) % 4 == 0:
        hour = min(HOURS, key=lambda h: stats[h][0])
    else:
        hour = max(HOURS, key=lambda h: stats[h][2] / max(1, stats[h][1]))
    now = datetime.now().astimezone()
    day = 0
    while True:
        t = (now + timedelta(days=day)).replace(hour=hour, minute=0, second=0, microsecond=0)
        if t - now > timedelta(hours=2) and t.date() not in taken:
            return t
        day += 1

def scenes_of(script):
    head = re.compile(r"^(?:#+\s*)?(?:المشهد\s*(?:الأول|الاول|الثاني|الثالث|الرابع|الخامس|السادس|\d+)|scene\s*\d+|المقدمة|الخاتمة|المشهد الختامي)", re.I)
    scenes = []
    for line in script.splitlines():
        if head.match(line.replace("*", "").strip()):
            scenes.append("")
        elif scenes:
            scenes[-1] += line + "\n"
    scenes = [s.strip() for s in scenes if s.strip()]
    return (scenes or [p for p in script.split("\n\n") if p.strip()])[:8]

def spoken(text):
    m = re.search(r"(?:الكلام|التعليق الصوتي)[^:：\n]*[:：]([\s\S]*?)(?=\n[^\n]*(?:الحركة|المؤثرات)|$)", text)
    return re.sub(r"\s+", " ", re.sub(r'[*#"«»{}\\]', "", m.group(1) if m else text)).strip()

def save(data_url, path):
    with open(path, "wb") as f:
        f.write(base64.b64decode(data_url.split(",", 1)[1]))

def run(*args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)

def ass(path, lines, size, margin):
    def ts(t):
        return f"{int(t//3600)}:{int(t%3600//60):02}:{t%60:05.2f}"
    with open(path, "w", encoding="utf-8") as f:
        f.write("[Script Info]\nPlayResX: 1280\nPlayResY: 720\n[V4+ Styles]\n"
                "Format: Name,Fontname,Fontsize,PrimaryColour,OutlineColour,Bold,Outline,Alignment,MarginL,MarginR,MarginV,Encoding\n"
                f"Style: D,Noto Naskh Arabic,{size},&H00FFFFFF,&H00000000,1,4,2,60,60,{margin},-1\n"
                "[Events]\nFormat: Start,End,Style,Text\n")
        for a, b, text in lines:
            f.write(f"Dialogue: {ts(a)},{ts(b)},D,{text}\n")

def visual(text):
    m = re.search(r"(?:الوصف البصري|وصف بصري)[^:：\n]*[:：]([\s\S]*?)(?=\n[^\n]*(?:الكلام|التعليق)|$)", text)
    return (m.group(1) if m else text).replace("*", "").strip()

def build_video(scripts, refs, sprite=None):
    parts = []
    for i, scene in enumerate(scripts):
        words = spoken(scene)
        # مع الشخصية المقصوصة: خلفية فقط ثم نحرك الشخصية فوقها
        img = ai({"action": "generate-image", "prompt": ("2D cartoon scene: " + scene)[:1800],
                  "scene": (visual(scene) if sprite else scene)[:1500], "references": [] if sprite else refs, "background": bool(sprite)})
        save(img["image"], f"s{i}.img")
        save(ai({"action": "tts", "text": words[:1500]})["audio"], f"s{i}.wav")
        length = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f"s{i}.wav"])) + 0.5
        w = words.split()
        chunks = [" ".join(w[k:k+8]) for k in range(0, len(w), 8)]
        step = length / max(1, len(chunks))
        ass(f"s{i}.ass", [(k*step, (k+1)*step, c) for k, c in enumerate(chunks)], 46, 40)
        frames = int(length * 30) + 1
        zoom = (f"[0:v]scale=2560:1440:force_original_aspect_ratio=increase,crop=2560:1440,"
                f"zoompan=z='1+0.1*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1280x720:fps=30")
        inputs = ["-i", f"s{i}.img"]
        if sprite:
            inputs += ["-loop", "1", "-framerate", "30", "-i", sprite]
            side = "80" if i % 2 == 0 else "W-w-80"
            start = "-w" if i % 2 == 0 else "W"
            zoom += (f"[bg];[1:v]format=rgba,scale=-2:540,pad=iw+40:ih+40:20:20:color=black@0,"
                     f"rotate='0.03*sin(2*PI*t*1.1)':c=none[c];[bg][c]overlay="
                     f"x='if(lt(t,0.7),{start}+({side}-({start}))*t/0.7,{side})':y='H-h+30-16*abs(sin(2*PI*t*1.6))'")
        run(*inputs, "-i", f"s{i}.wav", "-filter_complex",
            f"{zoom},subtitles=s{i}.ass,format=yuv420p[v];[{2 if sprite else 1}:a]apad[a]",
            "-map", "[v]", "-map", "[a]", "-t", f"{length:.2f}", "-c:v", "libx264", "-c:a", "aac", "-ar", "44100", "-ac", "2", f"p{i}.mp4")
        parts.append(f"file 'p{i}.mp4'")
        print("scene", i + 1, "done")
    open("list.txt", "w").write("\n".join(parts))
    run("-f", "concat", "-safe", "0", "-i", "list.txt", "-c", "copy", "video.mp4")

def reply_comments():
    me = get("channels?part=id&mine=true")["items"][0]["id"]
    threads = get("commentThreads?part=snippet&order=time&maxResults=50&allThreadsRelatedToChannelId=" + me)["items"]
    sent = 0
    for t in threads:
        top = t["snippet"]["topLevelComment"]
        c = top["snippet"]
        age = datetime.now(timezone.utc) - parse_time(c["publishedAt"])
        if t["snippet"]["totalReplyCount"] or c.get("authorChannelId", {}).get("value") == me or age > timedelta(days=1):
            continue
        try:
            title = get("videos?part=snippet&id=" + t["snippet"]["videoId"])["items"][0]["snippet"]["title"]
            text = ai({"action": "reply", "title": title, "comment": c["textDisplay"]})["text"]
            if "SKIP" in text.upper() or "http" in text:
                continue
            http(YT + "comments?part=snippet", json.dumps({"snippet": {"parentId": top["id"], "textOriginal": text[:500]}}).encode(),
                 {**AUTH, "Content-Type": "application/json"})
            sent += 1
        except Exception as e:
            print("reply failed:", e)
        if sent >= 10:
            break
    print("replies:", sent)

def main():
    global AUTH
    AUTH = {"Authorization": "Bearer " + token()}
    if "comments" in sys.argv:
        return reply_comments()
    cfg = json.load(open("settings.json", encoding="utf-8"))
    r = cfg["rules"]
    rules = f"المسموح: {r.get('allowed','')} | الممنوع: {r.get('forbidden','')} | قواعد: {r.get('extra','')}"
    banned = [x.strip() for x in re.split(r"[\n,،;؛]+", r.get("forbidden", "")) if x.strip()]
    AUTH = {"Authorization": "Bearer " + token()}
    videos = channel_videos()
    print("channel:", get("channels?part=statistics&mine=true")["items"][0]["statistics"])
    for v in sorted(videos, key=per_day, reverse=True)[:3]:
        print("top:", v["snippet"]["title"], v["statistics"].get("viewCount", 0))
    ranked = [v["snippet"]["title"] for v in sorted((v for v in videos if v["status"]["privacyStatus"] == "public"), key=per_day, reverse=True)]
    trending = []
    try:
        after = (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
        q = urllib.parse.quote("قصص حقيقية مشوقة")
        trending = [x["snippet"]["title"] for x in get(f"search?part=snippet&type=video&order=viewCount&maxResults=15&relevanceLanguage=ar&q={q}&publishedAfter={after}")["items"]]
    except Exception as e:
        print("trending skipped:", e)
    ideas = ai({"action": "ideas", "rules": rules, "old": [v["snippet"]["title"] for v in videos][:30],
                "best": ranked[:5], "weak": ranked[-3:] if len(ranked) > 7 else [], "trending": trending})["text"]
    ideas = [re.sub(r"^[\d\-.\s)]+", "", x.replace("*", "")).strip()[:400] for x in ideas.splitlines()]
    script = None
    for topic in [x for x in ideas if x and not any(b.lower() in x.lower() for b in banned)][:3]:
        draft = ai({"topic": topic, "style": cfg["style"], "duration": cfg["duration"], "rules": rules})["script"]
        if ai({"action": "review", "rules": rules, "script": draft})["pass"]:
            script = draft
            break
        print("rejected by review:", topic)
    if not script:
        raise SystemExit("لا يوجد سيناريو اجتاز القوانين، لن يُنشر شيء.")
    sprite = None
    if cfg.get("sprite"):
        sprite = "sprite.png"
        save(cfg["sprite"], sprite)
    build_video(scenes_of(script), cfg["references"], sprite)

    meta = ai({"action": "metadata", "script": script})["text"].strip().split("\n")
    title = re.sub(r"[*#<>{}\\]|العنوان\s*:", "", meta[0]).strip()[:100] or topic[:100]
    desc = "\n".join(meta[1:]).replace("<", "").replace(">", "").strip()[:4500]
    ass("t.ass", [(0, 5, title)], 80, 60)
    base = "[0:v]scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720"
    if sprite:
        base += "[bg];[1:v]scale=-2:560[c];[bg][c]overlay=60:H-h"
    run("-i", "s0.img", *(["-i", sprite] if sprite else []), "-filter_complex", base + ",subtitles=t.ass", "-frames:v", "1", "-q:v", "4", "thumb.jpg")

    AUTH = {"Authorization": "Bearer " + token()}
    when = next_slot(channel_videos())
    body = {"snippet": {"title": title, "description": desc},
            "status": {"privacyStatus": "private", "publishAt": when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                       "selfDeclaredMadeForKids": bool(cfg.get("kids")), "containsSyntheticMedia": True}}
    _, headers = http(UP + "videos?uploadType=resumable&part=snippet,status", json.dumps(body).encode(),
                      {**AUTH, "Content-Type": "application/json"})
    out, _ = http(headers["Location"], open("video.mp4", "rb").read(), {**AUTH, "Content-Type": "video/mp4"}, "PUT")
    vid = json.loads(out)["id"]
    print("uploaded", vid, "publishes at", when)
    try:
        http(UP + "thumbnails/set?uploadType=media&videoId=" + vid, open("thumb.jpg", "rb").read(), {**AUTH, "Content-Type": "image/jpeg"})
    except Exception as e:
        print("thumbnail failed:", e)

if __name__ == "__main__":
    main()
