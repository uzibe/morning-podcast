"""Build one 'מחשבות בוקר' episode: 2 min AI news + 3 min philosopher, Hebrew, local TTS.
Run from F:\\projects\\hebrew-tts-compare\\repos\\BlueTTS:
  uv run --with lameenc python F:/projects/morning-podcast/make_episode.py [--dry]
Scripts are written by `claude -p` (uses the Claude subscription login, no API key).
"""
import argparse, random, subprocess, sys, datetime, html, email.utils
from pathlib import Path

HERE = Path(__file__).resolve().parent
TTS_DIR = Path("F:/projects/hebrew-tts-compare")
sys.path.insert(0, str(TTS_DIR / "runners"))
from common import sentences, concat  # noqa

MALE = ["adam", "daniel", "david", "ethan", "jonathan", "michael"]
FEMALE = ["emma", "lily", "maya", "noa", "sara", "shira", "tamar", "yael"]

STYLE = (
    "כתוב בעברית דיבורית וזורמת, כמו מגיש רדיו. משפטים קצרים. בלי כותרות, בלי כוכביות, בלי רשימות, "
    "בלי סוגריים ובלי אמוג'י - רק טקסט להקראה. כתוב שמות וכל מילה לועזית באותיות עבריות. "
    "מספרים וכתיבת שנים - במילים. אל תמציא ציטוטים או עובדות; אם אינך בטוח - השמט. "
    "פלט: הטקסט להקראה בלבד, בלי הקדמה ובלי הערות."
)

def claude(prompt, tools=None):
    cmd = ["claude", "-p", "--output-format", "text"]
    if tools:
        cmd += ["--allowedTools", tools]
    r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", timeout=900)
    if r.returncode != 0 or not r.stdout.strip():
        raise RuntimeError("claude failed: " + r.stderr[:500])
    return r.stdout.strip()

def pick_philosopher():
    allp = [l.strip() for l in (HERE / "philosophers.txt").read_text(encoding="utf-8").splitlines() if l.strip()]
    used = set(l.strip() for l in (HERE / "used.txt").read_text(encoding="utf-8").splitlines() if l.strip())
    left = [p for p in allp if p not in used]
    if not left:
        raise SystemExit("אזלו הפילוסופים - צריך להוסיף ל-philosophers.txt")
    return random.choice(left)

def synth(text, voice, out_sr=None):
    from blue_onnx import BlueTTS
    base = TTS_DIR / "models" / "notmax123__BlueV3-onnx"
    tts = BlueTTS(onnx_dir=str(base / "onnx"), style_json=str(base / "voices" / f"{voice}.json"))
    parts = [tts.synthesize(s, lang="he") for s in sentences(text)]
    sr = parts[0][1]
    return concat([p[0] for p in parts], sr), sr

def to_mp3(audio, sr, path):
    import numpy as np, lameenc
    pcm = (np.clip(audio, -1, 1) * 32767).astype(np.int16)
    enc = lameenc.Encoder()
    enc.set_bit_rate(64); enc.set_in_sample_rate(sr); enc.set_channels(1); enc.set_quality(2)
    path.write_bytes(enc.encode(pcm.tobytes()) + enc.flush())

def build_feed():
    cfg = dict(l.split("=", 1) for l in (HERE / "config.ini").read_text(encoding="utf-8").splitlines()
               if "=" in l and not l.startswith("#"))
    base = cfg.get("BASE_URL", "").rstrip("/")
    items = []
    for mp3 in sorted((HERE / "docs" / "episodes").glob("*.mp3"), reverse=True):
        d = datetime.datetime.strptime(mp3.stem[:10], "%Y-%m-%d")
        title = (mp3.with_suffix(".txt").read_text(encoding="utf-8").splitlines()[0]
                 if mp3.with_suffix(".txt").exists() else mp3.stem)
        ch = mp3.with_suffix(".chapters")
        desc = html.escape(ch.read_text(encoding="utf-8")).replace("\n", "<br/>") if ch.exists() else ""
        items.append(
            f"<item><title>{html.escape(title)}</title><guid>{mp3.stem}</guid><description>{desc}</description>"
            f"<pubDate>{email.utils.format_datetime(d.replace(hour=7, tzinfo=datetime.timezone.utc))}</pubDate>"
            f'<enclosure url="{base}/episodes/{mp3.name}" length="{mp3.stat().st_size}" type="audio/mpeg"/></item>')
    feed = ('<?xml version="1.0" encoding="UTF-8"?><rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"><channel>'
            f'<title>{html.escape(cfg["SHOW_TITLE"])}</title><link>{base}</link><language>he</language>'
            f'<description>{html.escape(cfg["SHOW_DESC"])}</description>'
            f'<itunes:image href="{base}/cover.png"/><image><url>{base}/cover.png</url><title>{html.escape(cfg["SHOW_TITLE"])}</title><link>{base}</link></image>' + "".join(items) + "</channel></rss>")
    (HERE / "docs" / "feed.xml").write_text(feed, encoding="utf-8")

def send_telegram(mp3, caption):
    """Post the episode to a Telegram channel via the bot. Skipped if .env has no token."""
    import os, urllib.request, uuid
    env = {}
    f = HERE / ".env"
    if f.exists():
        env = dict(l.split("=", 1) for l in f.read_text(encoding="utf-8").splitlines() if "=" in l and not l.startswith("#"))
    token, chat = env.get("TELEGRAM_BOT_TOKEN", "").strip(), env.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat:
        print("telegram: skipped (no .env)"); return
    b = uuid.uuid4().hex
    def field(n, v): return (f'--{b}\r\nContent-Disposition: form-data; name="{n}"\r\n\r\n{v}\r\n').encode("utf-8")
    body = field("chat_id", chat) + field("caption", caption) + field("title", caption.splitlines()[0]) + (
        f'--{b}\r\nContent-Disposition: form-data; name="audio"; filename="{mp3.name}"\r\nContent-Type: audio/mpeg\r\n\r\n'.encode()
        + mp3.read_bytes() + f"\r\n--{b}--\r\n".encode())
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendAudio", data=body,
                                 headers={"Content-Type": f"multipart/form-data; boundary={b}"})
    print("telegram:", urllib.request.urlopen(req, timeout=120).status)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--dry", action="store_true", help="scripts only, no audio")
    a = ap.parse_args()
    today = datetime.date.today().isoformat()
    phil = pick_philosopher()
    print("philosopher:", phil, flush=True)

    news = claude(
        f"היום {today}. חפש ברשת עדכונים, תכונות וכלים חדשים מהשבוע האחרון (מקורות: בלוגים והערות גרסה רשמיים של "
        "Anthropic ו-Claude Code, מיקרוסופט Copilot, Autodesk Revit, וגם ComfyUI) ובחר 2 עד 3 הרלוונטיים ביותר. "
        "המאזין הוא מעצב אדריכלי, לא מתכנת. הוא משתמש ב-Claude Code, ב-Microsoft Copilot Pro בעבודה, "
        "ב-Revit, וב-ComfyUI לוויזואליזציה. "
        "אל תדווח על חדשות עסקיות, התפטרויות, גיוסים, השקעות או תחרות בין חברות - רק כלים, תכונות ושימושים. "
        "על כל פריט: משפט אחד של מה חדש ולמה זה רלוונטי לו, ואז טיפ או עצה מעשית וקונקרטית איך להשתמש בזה היום. על כל כלי, מודל או שירות שאתה מזכיר, אמר במפורש אם הוא חינמי או בתשלום או במנוי, ואם אפשר להריץ אותו מקומית על המחשב. וגם אם מותר להשתמש בו לצרכים פרטיים בלבד או גם מסחריים (לפי הרישיון או תנאי השימוש). אם אינך בטוח במחיר - אמור שלא ברור. אם אינך יודע מה הרישיון - אמור שלא ברור, ואל תנחש. המאזין רוצה להריץ דברים מקומית. "
        "כלול גם, אם יצאו לאחרונה, מודלים חינמיים חדשים שאפשר להוריד ולהריץ ב-ComfyUI (למשל מודלי תמונה, וידאו או LoRA) - ציין מה המודל עושה ובמה הוא טוב. יש לך יד חופשית: אם יצאה גרסה חדשה או כלי חדש בעולם הבינה המלאכותית שעשוי לעניין אותו, גם מחוץ לרשימה, אפשר לכלול אותו. אם אין שום דבר חדש ורלוונטי, תן טיפים שימושיים לכלים האלה. בסוף הוסף רעיון יצירתי אחד לפרויקט שהוא יכול לבנות עם בינה מלאכותית, למשל עם Claude Code, בהתבסס על דברים חדשים שיצאו, ואם אפשר - רעיון שיכול להכניס קצת כסף. היה יצירתי ומקורי, וכל יום תן רעיון אחר. "
        "כתוב תסריט להקראה של כשתי דקות (כ-200 מילים): בלי פתיחה של 'בוקר טוב' (הפתיחה כבר נאמרה), ישר הטיפים, וסיום קצר. " + STYLE,
        tools="WebSearch,WebFetch")
    phil_txt = claude(
        f"כתוב תסריט להקראה של שלוש דקות (כ-300 מילים בלבד) על הפילוסוף {phil}. "
        "אל תכלול ביוגרפיה, תולדות חיים, מקום או תאריך לידה - התחל ישר במשנתו. "
        "פתח במשפט אחד עם שמו, ואז רעיונותיו המרכזיים, בדגש על שאלת משמעות החיים. "
        "סיים בשאלה אחת למחשבה לאורך היום. " + STYLE)
    days = ["שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת", "ראשון"]
    wd = days[datetime.date.today().weekday()]
    intro = claude(
        f"היום הוא יום {wd}, התאריך {datetime.date.today().day}.{datetime.date.today().month}.{datetime.date.today().year}. "
        "חפש ברשת את תחזית מזג האוויר להיום באזור המרכז בישראל (טמפרטורות, גשם או שמש). "
        "כתוב פתיחה קצרה להקראה של כ-35 מילים: 'בוקר טוב', אחר כך היום בשבוע והתאריך (ביום בשבוע השתמש בדיוק במה שנתתי), "
        "ואחר כך משפט או שניים על מזג האוויר במרכז. אל תמציא נתונים; אם לא מצאת תחזית, כתוב רק את היום והתאריך. " + STYLE,
        tools="WebSearch,WebFetch")
    (HERE / "work" / f"{today}_intro.txt").write_text(intro, encoding="utf-8")
    market = claude(
        f"היום {today}. חפש ברשת מה קרה בשוק ההון בימים האחרונים: המדדים המרכזיים בוול סטריט ובתל אביב, "
        "תנועות בולטות, וכל אירוע כלכלי חשוב (ריבית, נתוני אינפלציה, דוחות מרכזיים). "
        "דווח עובדות בלבד. אל תיתן המלצות קנייה או מכירה, אל תחזה לאן השוק הולך, ואל תיתן עצות השקעה. "
        "כתוב תסריט להקראה של דקה עד דקה וחצי (כ-130 מילים), בלי פתיחה של 'בוקר טוב'. " + STYLE,
        tools="WebSearch,WebFetch")
    (HERE / "work" / f"{today}_market.txt").write_text(market, encoding="utf-8")
    (HERE / "work" / f"{today}_news.txt").write_text(news, encoding="utf-8")
    (HERE / "work" / f"{today}_phil.txt").write_text(phil_txt, encoding="utf-8")
    print("news words:", len(news.split()), "phil words:", len(phil_txt.split()), flush=True)
    if a.dry:
        return

    news_male = random.choice([True, False])
    pool = MALE if news_male else FEMALE
    v_news = random.choice(pool)
    v_mkt = random.choice([v for v in pool if v != v_news])
    v_phil = random.choice(FEMALE if news_male else MALE)
    print("voices:", v_news, v_mkt, v_phil, flush=True)
    segs = []
    segs += [("פתיחה ומזג אוויר", intro, v_news), ("עדכון טכנולוגיה", news, v_news), ("שוק ההון", market, v_mkt),
             (f"פילוסופיה - {phil}", phil_txt, v_phil)]
    import numpy as np
    parts, lines, t, sr = [], [], 0.0, None
    for label, text, voice in segs:
        a, sr_i = synth(text, voice)
        sr = sr or sr_i
        lines.append(f"{int(t) // 60:02d}:{int(t) % 60:02d} {label}")
        gap = np.zeros(int(sr * 1.0), dtype=np.float32)
        parts += [a, gap]
        t += len(a) / sr + 1.0
    audio = np.concatenate(parts[:-1])
    chapters = "\n".join(lines)
    out = HERE / "docs" / "episodes" / f"{today}.mp3"
    to_mp3(audio, sr, out)
    out.with_suffix(".chapters").write_text(chapters, encoding="utf-8")
    scripts = "\n\n".join(x[1] for x in segs)
    out.with_suffix(".txt").write_text(f"{today} - {phil}\n\n{scripts}\n", encoding="utf-8")
    with open(HERE / "used.txt", "a", encoding="utf-8") as f:
        f.write(phil + "\n")
    build_feed()
    send_telegram(out, f"מחשבות בוקר - {today}\n{chapters}")
    print("saved", out, f"{len(audio)/sr/60:.1f} min")

main()
