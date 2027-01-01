#!/usr/bin/env python3
"""A/L Dashboard cloud: FastAPI web dashboard (Telegram Mini App) + Telegram bot webhook.
Storage: Supabase (table app_data). Hosting: Vercel.
ENV: BOT_TOKEN, SUPABASE_URL, SUPABASE_KEY (service_role), PUBLIC_URL (https://xxx.vercel.app)
optional: BOT_TZ (Asia/Colombo), GEMINI_API_KEY (+GEMINI_MODEL) or ANTHROPIC_API_KEY, OWNER_IDS (comma separated telegram ids)
"""
import re
import os, io, re, json, hmac, hashlib, html, uuid, random, logging, base64, math, time as _t
from contextlib import asynccontextmanager
from datetime import datetime, date, time, timedelta
from urllib.parse import parse_qsl
from zoneinfo import ZoneInfo
import httpx
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from telegram import (Update, InlineKeyboardButton as B, InlineKeyboardMarkup as M, KeyboardButton,
                      ReplyKeyboardMarkup, WebAppInfo, MenuButtonWebApp, BotCommand)
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram.ext import (Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters)

TOKEN = os.environ.get("BOT_TOKEN", "")
SB = os.environ.get("SUPABASE_URL", "").rstrip("/")
KEY = os.environ.get("SUPABASE_KEY", "")
PUBLIC = os.environ.get("PUBLIC_URL", "").rstrip("/")
if not PUBLIC and os.environ.get("VERCEL_URL"):
    PUBLIC = "https://" + os.environ["VERCEL_URL"].lstrip("/")
TZ = ZoneInfo(os.environ.get("BOT_TZ", "Asia/Colombo"))
OWNERS = {int(x) for x in os.environ.get("OWNER_IDS", "").replace(" ", "").split(",") if x.isdigit()}
AI_MODEL = os.environ.get("AI_MODEL", "claude-sonnet-5-5")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("al"); H = ParseMode.HTML
HC: httpx.AsyncClient | None = None
BOT_APP: Application | None = None
HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "assets")
if not os.path.isdir(ASSETS): ASSETS = os.path.dirname(os.path.abspath(__file__))
BRAND, TAGLINE = "OmegaVX", "BEYOND LIMITS"
SIN_DAYS = ["සඳුදා", "අඟහරුවාදා", "බදාදා", "බ්‍රහස්පතින්දා", "සිකුරාදා", "සෙනසුරාදා", "ඉරිදා"]
DEFSYL = json.load(open(os.path.join(HERE, "defsyl.json"), encoding="utf8"))
MK_DEF = {"Physics": {"DU Paper": [], "SR Paper": [], "Past Papers": []}, "Chemistry": {"CD Paper": [], "Past Papers": []},
          "Pure": {"RD Paper": [], "Aja Paper": [], "Past Papers": []}, "Applied": {"Aja Paper": [], "RD Paper": [], "Past Papers": []}}

async def get_hc() -> httpx.AsyncClient:
    global HC
    if HC is None or HC.is_closed:
        HC = httpx.AsyncClient(timeout=20)
    return HC

def build_bot_app() -> Application:
    bot = Application.builder().token(TOKEN).updater(None).build()
    for n, f in dict(start=cmd_start, menu=cmd_menu, exam=cmd_exam, goal=cmd_goal, remind=cmd_remind, log=cmd_log, ai=cmd_ai, cancel=cmd_cancel,
                     note=cmd_note, quiz=cmd_quiz, help=cmd_help).items():
        bot.add_handler(CommandHandler(n, f))
    for n, pg in dict(today="today", habits="habits", study="study", focus="focus", report="report", level="stats", revise="revise", notes="notes",
                      quote="quote", settings="settings", planner="planner", papers="papers", marks="marks", mistakes="mist", dreams="dreams").items():
        bot.add_handler(CommandHandler(n, page_cmd(pg)))
    bot.add_handler(MessageHandler(filters.ALL & ~filters.StatusUpdate.ALL, auto_react, block=False), group=-1)
    bot.add_handler(CallbackQueryHandler(on_cb))
    bot.add_handler(CommandHandler("analyse", cmd_analyse))
    bot.add_handler(CommandHandler("month", cmd_month))
    bot.add_handler(CommandHandler("chart", cmd_chart))
    bot.add_handler(__import__("telegram.ext").ext.CallbackQueryHandler(on_extra, pattern="^x:"), group=-1)
    bot.add_handler(__import__("telegram.ext").ext.CallbackQueryHandler(on_month, pattern="^mm:"), group=-1)
    bot.add_handler(CommandHandler("months", cmd_months))
    bot.add_handler(CommandHandler("addpaper", cmd_addpaper))
    bot.add_handler(CommandHandler("papers", cmd_papers))
    bot.add_handler(CommandHandler("mark", cmd_mark))
    bot.add_handler(CommandHandler("zstat", cmd_zstat))
    bot.add_handler(CommandHandler("z", cmd_z))
    bot.add_handler(CommandHandler("resetmarks", cmd_resetmarks))
    bot.add_handler(CommandHandler("zclass", cmd_zclass))
    bot.add_handler(CommandHandler("plan", cmd_book))
    bot.add_handler(CommandHandler("sleep", cmd_book))
    bot.add_handler(CommandHandler("win", cmd_book))
    bot.add_handler(CommandHandler("wgoal", cmd_book))
    bot.add_handler(CommandHandler("doubt", cmd_book))
    bot.add_handler(CommandHandler("formula", cmd_book))
    bot.add_handler(CommandHandler("mistake", cmd_book))
    bot.add_handler(CommandHandler("setup", cmd_setup))
    bot.add_handler(CommandHandler("refresh", cmd_refresh))
    bot.add_handler(MessageHandler(filters.Document.ALL & filters.CaptionRegex(r"^/v "), cmd_vault))
    bot.add_handler(CommandHandler("v", cmd_vault))
    bot.add_handler(MessageHandler(filters.Sticker.ALL & filters.ChatType.PRIVATE, on_sticker))
    bot.add_handler(CommandHandler("do", cmd_do))
    bot.add_handler(CommandHandler("night", cmd_disc))
    bot.add_handler(CommandHandler("morning", cmd_disc))
    bot.add_handler(CommandHandler("urge", cmd_disc))
    bot.add_handler(CommandHandler("slip", cmd_disc))
    bot.add_handler(CommandHandler("quit", cmd_disc))
    bot.add_handler(CommandHandler("disc", cmd_disc))
    bot.add_handler(__import__("telegram.ext").ext.CallbackQueryHandler(on_confirm, pattern="^y:"), group=-1)
    bot.add_handler(CommandHandler("rise", cmd_rise))
    bot.add_handler(CommandHandler("day", cmd_day))
    bot.add_handler(MessageHandler(filters.PHOTO, on_photo))
    bot.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    return bot

async def get_bot_app() -> Application:
    global BOT_APP
    if BOT_APP is None:
        BOT_APP = build_bot_app()
        await BOT_APP.initialize()
        await BOT_APP.start()
        try:
            await BOT_APP.bot.set_my_commands([BotCommand(*x) for x in NEW_CMDS] + [BotCommand(c_, d_) for c_, d_ in (
                ("menu", "🏠 Main menu + countdown"), ("today", "📋 Today summary"), ("habits", "✅ Daily habits"), ("study", "📚 Study log"), ("focus", "⏱️ Focus timer"),
                ("report", "📊 Weekly report"), ("level", "🏆 Level & badges"), ("revise", "🔁 Revise mistakes"), ("notes", "📒 Notes"), ("quote", "💬 Motivation"),
                ("quiz", "🧪 AI quiz"), ("ai", "🤖 Ask AI"), ("settings", "⚙️ Settings"), ("help", "📖 All commands"))])
            if PUBLIC:
                await BOT_APP.bot.set_chat_menu_button(menu_button=__import__("telegram").MenuButtonCommands())
                await BOT_APP.bot.set_webhook(url=PUBLIC + "/webhook", secret_token=os.environ.get("WEBHOOK_SECRET") or None)
        except Exception as e:
            log.warning("bot init: %s", e)
    return BOT_APP

# ============================================================ Supabase (REST)
def _h(extra=None): return {"apikey": KEY, "Authorization": f"Bearer {KEY}", **(extra or {})}
async def db_load(uid):
    hc = await get_hc()
    r = await hc.get(f"{SB}/rest/v1/app_data", params={"tg_id": f"eq.{uid}", "select": "k,v"}, headers=_h())
    r.raise_for_status(); return {x["k"]: x["v"] for x in r.json()}
async def db_put(uid, items):
    if not items: return
    hc = await get_hc()
    rows = [{"tg_id": uid, "k": k, "v": v, "updated_at": datetime.utcnow().isoformat() + "Z"} for k, v in items.items()]
    r = await hc.post(f"{SB}/rest/v1/app_data", params={"on_conflict": "tg_id,k"}, content=json.dumps(rows),
                      headers=_h({"Content-Type": "application/json", "Prefer": "resolution=merge-duplicates,return=minimal"}))
    r.raise_for_status()
async def db_metas():
    hc = await get_hc()
    r = await hc.get(f"{SB}/rest/v1/app_data", params={"k": "eq._meta", "select": "tg_id,v"}, headers=_h())
    r.raise_for_status(); return {x["tg_id"]: x["v"] for x in r.json()}

# ============================================================ Telegram Mini App auth
def verify(init: str) -> int:
    d = dict(parse_qsl(init, keep_blank_values=True)); h = d.pop("hash", "")
    chk = "\n".join(f"{k}={v}" for k, v in sorted(d.items()))
    sec = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
    if not h or not hmac.compare_digest(hmac.new(sec, chk.encode(), hashlib.sha256).hexdigest(), h): raise ValueError("bad hash")
    if _t.time() - int(d.get("auth_date", "0")) > 3 * 86400: raise ValueError("expired")
    uid = int(json.loads(d["user"])["id"])
    if OWNERS and uid not in OWNERS: raise ValueError("not allowed")
    return uid

# ============================================================ dashboard data (same keys as the web app)
SK, MK, PK = "ghostAppElite_V3_StandardBlue", "ghostMarks_V3", "ghostUltimateDb_V4"
SUBJ = {"Physics": "Physics", "Chemistry": "Chemistry", "Pure": "Pure Maths", "Applied": "Applied Maths", "General": "General"}
STUDY = ["Physics", "Chemistry", "Pure", "Applied"]
HAB_DEF = [["h1", "Wake up at 5:30 AM, no excuses"], ["h2", "1 timed past paper session"], ["h3", "1.5 hours of AI & Python skill work"],
           ["h4", "Zero dopamine and distractions"], ["h5", "English journaling at night"], ["h6", "Review yesterday's mistakes"]]
RM = [("Foundation", "Now"), ("Programming basics", "Next 90 days"), ("Math for ML", "Year 1-2"), ("University degree", "Year 2-5"),
      ("Data engineering", "Year 3-5"), ("Machine learning", "Year 4+"), ("AI scientist", "Goal")]
DR = [("🥇", "A/L 1st"), ("🎓", "Faculty of CSE"), ("✈️", "Australia"), ("🤖", "AI scientist"), ("⛓️", "Blockchain & investing"),
      ("💰", "Financial freedom"), ("🏠", "Luxury life")]
QUOTES = ["Discipline is choosing between what you want now and what you want most.", "Dream big, work hard, and stay focused. Success will follow.",
          "I never give up.", "Own every single day.", "දිනලා විතරක් ඉවර කරන්න.", "Small steps every day beat big plans never started.",
          "හිතන්න එපා, පටන් ගන්න.", "ඔයාට පුළුවන්. ඒක මතක තියාගන්න.", "අද කරන්නේ නැත්නම් හෙට ඒක තවත් අමාරුයි.",
          "වෙහෙස එක දවසක්, ජයග්‍රහණය ජීවිත කාලයක්.", "සෑම දිනයක්ම ඔබේ ඉලක්කයට තව එක පියවරක්.",
          "Don't stop when you're tired. Stop when you're done.", "Be stronger than your excuses.", "Discipline equals freedom.",
          "Your future self is watching you right now.", "Beyond limits. 🚀"]
AI_SYS = ("You are OmegaVX Coach, a friendly study coach and tutor for a Sri Lankan A/L student (Combined Maths, Physics, Chemistry, plus Python/AI). "
          "ALWAYS reply in Sinhala (technical terms may stay in English). Be concise, explain step by step, encourage discipline. "
          "Reply in plain text for Telegram: no markdown symbols like ** or #, short paragraphs, light emoji use. "
          "If the student sends a photo of a question, read it carefully and solve it step by step.")

def now(): return datetime.now(TZ)
def today(): return now().date()
def ds(d): return d.isoformat()
def esc(x): return html.escape(str(x))
def uid8(): return uuid.uuid4().hex[:8]
def habs(D): return [[h.get("id"), h.get("t", "")] if isinstance(h, dict) else h for h in (D.get("habits") or HAB_DEF)]
def hlog(D): return D.setdefault("hlog", {})
def day_pct(D, d):
    ids = [h[0] for h in habs(D)]
    return len([i for i in hlog(D).get(d, []) if i in ids]) / len(ids) if ids else 0
def streak(D):
    d, st = today(), 0
    if day_pct(D, ds(d)) < .7: d -= timedelta(1)
    while st < 400 and day_pct(D, ds(d)) >= .7: st += 1; d -= timedelta(1)
    return st
def study_on(D, d):
    day = (D.get(SK) or {}).get(f"{d.year}-{d.month - 1}", {}).get(str(d.day), {})
    return sum(sum((day.get(t) or {}).values()) for t in ("SelfStudy", "Classes"))
def month_hours(D):
    t = today(); mo = (D.get(SK) or {}).get(f"{t.year}-{t.month - 1}", {})
    return sum(sum(sum((v.get(x) or {}).values()) for x in ("SelfStudy", "Classes")) for v in mo.values())
def add_study(D, subj, h, kind="SelfStudy"):
    t = today(); sdb = D.setdefault(SK, {}); day = sdb.setdefault(f"{t.year}-{t.month - 1}", {}).setdefault(str(t.day), {})
    s = day.setdefault(kind, {}); s[subj] = round(s.get(subj, 0) + h, 2)
def best_mark(D):
    b = 0
    for ser in (D.get(MK) or {}).values():
        for rows in ser.values():
            for r in rows:
                try: b = max(b, float(r.get("final") or 0))
                except Exception: pass
    return b
def mdb(D):
    if MK not in D: D[MK] = json.loads(json.dumps(MK_DEF))
    return D[MK]
def pdb(D):
    if PK not in D: D[PK] = json.loads(json.dumps(DEFSYL))
    p = D[PK]
    for k in STUDY:
        e = p.setdefault(k, {"topics": [], "papers": {}})
        if not e.get("topics"): e["topics"] = json.loads(json.dumps(DEFSYL[k]["topics"]))
        if not e.get("papers"): e["papers"] = {str(y): [False] * 10 for y in range(2025, 1999, -1)}
    return p
def cnt(rounds): return sum(1 for r in rounds if r)
def dleft(s): return (date.fromisoformat(s) - today()).days
def when(s):
    if not s: return "no date"
    n = dleft(s); return f"overdue {-n}d" if n < 0 else "TODAY" if n == 0 else "tomorrow" if n == 1 else f"{n} days left"
def is_exam(t): return bool(re.search(r"exam|test|paper|mock|quiz", t, re.I))
def exam_dt(D):
    try: return datetime.combine(date.fromisoformat(D.get("exam", "2027-08-02")), time(8, 30), tzinfo=TZ)
    except Exception: return datetime(2027, 8, 2, 8, 30, tzinfo=TZ)
def pdate(s):
    s = s.strip().lower(); t = today()
    if s in ("", "-", "none"): return ""
    if s == "today": return ds(t)
    if s in ("tomorrow", "tmrw"): return ds(t + timedelta(1))
    if re.fullmatch(r"\+\d+", s): return ds(t + timedelta(int(s)))
    for f in ("%Y-%m-%d", "%m-%d", "%d/%m"):
        try:
            d = datetime.strptime(s, f).date()
            if f != "%Y-%m-%d":
                d = d.replace(year=t.year)
                if d < t: d = d.replace(year=t.year + 1)
            return ds(d)
        except ValueError: pass
    raise ValueError
def skey(s):
    s = s.strip().lower()
    for k, v in SUBJ.items():
        if s in (k.lower(), v.lower()) or v.lower().startswith(s): return k
    return "General"
def bar(p, n=10):
    f = max(0, min(n, round(p * n))); return "█" * f + "░" * (n - f)

# ============================================================ extra stats helpers
def subj_hours(D, d):
    day = (D.get(SK) or {}).get(f"{d.year}-{d.month - 1}", {}).get(str(d.day), {}); out = {}
    for kind in ("SelfStudy", "Classes"):
        for k, h in (day.get(kind) or {}).items():
            if isinstance(h, (int, float)): out[k] = out.get(k, 0) + h
    return out
def total_study(D):
    tot = 0
    for mo in (D.get(SK) or {}).values():
        if not isinstance(mo, dict): continue
        for day in mo.values():
            if isinstance(day, dict):
                for kind in ("SelfStudy", "Classes"):
                    tot += sum(h for h in (day.get(kind) or {}).values() if isinstance(h, (int, float)))
    return tot
def paper_rounds(D):
    db = pdb(D); return sum(cnt(r) for k in STUDY for r in db[k]["papers"].values())
def xp_level(D):
    xp = int(total_study(D) * 10 + int(D.get("bestStreak", 0)) * 20 + paper_rounds(D) * 2 + sum(1 for m in D.get("mist", []) if m.get("r")) * 5)
    lv = int(math.sqrt(xp / 50)) + 1; lo, hi = 50 * (lv - 1) ** 2, 50 * lv ** 2
    return xp, lv, (xp - lo) / (hi - lo), hi

# ============================================================ countdown banner (picture) — OmegaVX style
_FB = set(); _FC = {}; _IC = {}
def _font(size, bold=True):
    k = (size, bold)
    if k in _FC: return _FC[k]
    cands = [os.path.join(ASSETS, "bold.ttf" if bold else "regular.ttf")] + (
        ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"] if bold else
        ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"])
    f = None
    for p in cands:
        try: f = ImageFont.truetype(p, size); break
        except Exception: pass
    if f is None: f = ImageFont.load_default(size); _FB.add(k)
    _FC[k] = f; return f
def _txt(dr, xy, s, size, fill, anchor="mm", bold=True, spacing=0):
    f = _font(size, bold); sw = max(1, size // 40) if (size, bold) in _FB and bold else 0
    if spacing:
        w = sum(dr.textlength(c, font=f) + spacing for c in s) - spacing; x = xy[0] - w / 2 if anchor[0] == "m" else xy[0]
        for c in s: dr.text((x, xy[1]), c, font=f, fill=fill, anchor="l" + anchor[1]); x += dr.textlength(c, font=f) + spacing
        return
    dr.text(xy, s, font=f, fill=fill, anchor=anchor, stroke_width=sw, stroke_fill=fill)
def _rr(im, box, r, fill, outline=None, width=0, blur=0, shift=(0, 0)):
    ov = Image.new("RGBA", im.size, (0, 0, 0, 0)); b = (box[0] + shift[0], box[1] + shift[1], box[2] + shift[0], box[3] + shift[1])
    ImageDraw.Draw(ov).rounded_rectangle(b, r, fill=fill, outline=outline, width=width)
    if blur: ov = ov.filter(ImageFilter.GaussianBlur(blur))
    return Image.alpha_composite(im, ov)
def _bg(W, Hh):
    k = ("bg", W, Hh)
    if k in _IC: return _IC[k].copy()
    im = Image.new("RGB", (W, Hh)); dr = ImageDraw.Draw(im)
    for y in range(Hh):
        t = y / Hh; dr.line([(0, y), (W, y)], fill=(int(14 + 16 * t), int(8 + 4 * t), int(30 + 30 * t)))
    glow = Image.new("RGB", (W, Hh), (0, 0, 0)); ImageDraw.Draw(glow).ellipse((W * .05, Hh * .1, W * .95, Hh * .8), fill=(120, 45, 210))
    im = Image.blend(im, glow.filter(ImageFilter.GaussianBlur(130)), .38).convert("RGBA")
    rnd = random.Random(7); ov = Image.new("RGBA", (W, Hh), (0, 0, 0, 0)); od = ImageDraw.Draw(ov)
    for _ in range(int(W * Hh / 9000)):
        x, y = rnd.randrange(0, W, 20), rnd.randrange(0, Hh, 20); pts = [(x, y)]
        for _ in range(rnd.randint(2, 4)):
            if rnd.random() < .5: x += rnd.choice([-1, 1]) * rnd.randrange(40, 200, 20)
            else: y += rnd.choice([-1, 1]) * rnd.randrange(40, 200, 20)
            pts.append((x, y))
        od.line(pts, fill=(168, 85, 247, 60), width=3); e = pts[-1]; od.ellipse((e[0] - 6, e[1] - 6, e[0] + 6, e[1] + 6), outline=(196, 140, 255, 110), width=3)
    im = Image.alpha_composite(im, ov); _IC[k] = im; return im.copy()
def _logo(d):
    k = ("logo", d)
    if k not in _IC:
        try: lg = Image.open(os.path.join(ASSETS, "omegavx.png")).convert("RGB").crop((200, 150, 440, 390)).resize((d, d), Image.LANCZOS)
        except Exception:
            lg = Image.new("RGB", (d, d), (20, 10, 40)); _txt(ImageDraw.Draw(lg), (d // 2, d // 2), "Ω", d // 2, (192, 132, 252))
        m = Image.new("L", (d * 4, d * 4), 0); ImageDraw.Draw(m).ellipse((0, 0, d * 4 - 1, d * 4 - 1), fill=255); m = m.resize((d, d), Image.LANCZOS)
        out = Image.new("RGBA", (d, d), (0, 0, 0, 0)); out.paste(lg, (0, 0), m); _IC[k] = out
    return _IC[k]
def _jpg(im):
    b = io.BytesIO(); im.convert("RGB").save(b, "JPEG", quality=92); b.seek(0); b.name = "omegavx.jpg"; return b

def _bg_light(W, Hh):
    k = ("bgl", W, Hh)
    if k in _IC: return _IC[k].copy()
    im = Image.new("RGB", (W, Hh)); dr = ImageDraw.Draw(im)
    for y in range(Hh):
        t = y / Hh; dr.line([(0, y), (W, y)], fill=(int(247 - 12 * t), int(244 - 16 * t), int(255 - 4 * t)))
    im = im.convert("RGBA"); rnd = random.Random(11); ov = Image.new("RGBA", (W, Hh), (0, 0, 0, 0)); od = ImageDraw.Draw(ov)
    for _ in range(int(W * Hh / 11000)):
        x, y = rnd.randrange(0, W, 20), rnd.randrange(0, Hh, 20); pts = [(x, y)]
        for _ in range(rnd.randint(2, 3)):
            if rnd.random() < .5: x += rnd.choice([-1, 1]) * rnd.randrange(40, 160, 20)
            else: y += rnd.choice([-1, 1]) * rnd.randrange(40, 160, 20)
            pts.append((x, y))
        od.line(pts, fill=(139, 92, 246, 26), width=3); e = pts[-1]; od.ellipse((e[0] - 6, e[1] - 6, e[0] + 6, e[1] + 6), outline=(139, 92, 246, 40), width=3)
    im = Image.alpha_composite(im, ov); _IC[k] = im; return im.copy()

def banner(D):
    ex = exam_dt(D); sec = max(0, int((ex - now()).total_seconds())); days = sec // 86400
    vals = [("MONTHS", days // 30), ("WEEKS", days // 7), ("HOURS", sec // 3600 % 24), ("MINS", sec // 60 % 60)]
    W, Hh = 1000, 860; CX = W // 2; im = _bg_light(W, Hh); card = (110, 200, W - 110, 650)
    im = _rr(im, card, 64, (90, 60, 160, 70), blur=30, shift=(0, 24)); im = _rr(im, card, 64, (255, 255, 255, 255))
    dr = ImageDraw.Draw(im); n = str(days); _txt(dr, (CX, 425), n, 310 if len(n) <= 3 else 240, (28, 25, 40)); _txt(dr, (CX, 580), "DAYS LEFT", 34, (130, 126, 150), spacing=6, bold=False)
    pill = (250, 140, W - 250, 250)
    im = _rr(im, pill, 55, (90, 60, 160, 60), blur=14, shift=(0, 8)); im = _rr(im, pill, 55, (255, 255, 255, 255), outline=(235, 230, 250, 255), width=2)
    im.alpha_composite(_logo(84), (270, 153)); dr = ImageDraw.Draw(im)
    _txt(dr, (386, 180), BRAND, 44, (28, 25, 40), anchor="lm"); _txt(dr, (388, 224), TAGLINE, 18, (124, 58, 237), anchor="lm", spacing=5)
    _txt(dr, (CX, 735), f"A/L {ex.year}  •  {ex.strftime('%d %b %Y').upper()}", 28, (90, 85, 115), bold=False)
    _txt(dr, (CX, 783), f"POWERED BY {BRAND.upper()}", 18, (139, 92, 246), spacing=5)
    return _jpg(im), days, vals

def weekly_img(D):
    W, Hh = 1000, 700; im = _bg(W, Hh); t = today(); goal = 15.0
    days = [t - timedelta(i) for i in range(6, -1, -1)]; vals = [study_on(D, d) for d in days]; mx = max(goal, max(vals), 1) * 1.2
    im = _rr(im, (40, 120, W - 40, Hh - 40), 44, (255, 255, 255, 245)); dr = ImageDraw.Draw(im)
    lg = _logo(64); im.alpha_composite(lg, (44, 30)); dr = ImageDraw.Draw(im)
    _txt(dr, (126, 52), "WEEKLY STUDY REPORT", 36, (255, 255, 255), anchor="lm"); _txt(dr, (126, 92), f"{BRAND}  •  total {sum(vals):.1f}h", 22, (196, 181, 253), anchor="lm", bold=False)
    base, top, x0 = 560, 205, 100; hh = base - top; sl = (W - 200) / 7
    gy = base - goal / mx * hh
    for xx in range(x0, W - 100, 24): dr.line([(xx, gy), (xx + 12, gy)], fill=(245, 158, 11), width=3)
    _txt(dr, (W - 100, gy - 16), f"goal {goal:g}h", 20, (217, 119, 6), anchor="rm")
    for i, (d, v) in enumerate(zip(days, vals)):
        cx = x0 + sl * i + sl / 2; bh = max(4, v / mx * hh); col = (124, 58, 237) if v >= goal else (167, 139, 250)
        dr.rounded_rectangle((cx - 34, base - bh, cx + 34, base), 12, fill=col)
        _txt(dr, (cx, base - bh - 20), f"{v:.1f}", 24, (40, 30, 70)); _txt(dr, (cx, base + 30), d.strftime("%a"), 24, (110, 100, 140), bold=False)
        _txt(dr, (cx, base + 58), d.strftime("%m-%d"), 17, (160, 150, 185), bold=False)
    dr.line([(x0, base), (W - 100, base)], fill=(210, 200, 235), width=3)
    return _jpg(im)

# ============================================================ pages (text, keyboard)
def grid(rows, per=3): return [rows[i:i + per] for i in range(0, len(rows), per)]
def home_btn(): return [B("🏠 Home", callback_data="go:home")]
def menu_kb():
    marks = [("📈 Marks Analyse", "analyse"), ("✍️ Marks දාන්න", "markhelp"), ("🎯 Z-Score", "z"), ("📝 Paper නම්", "papers"),
             ("📊 Progress", "month"), ("📅 මාස Charts", "months"), ("📤 අද Report", "day"), ("🔄 Refresh", "refresh")]
    pages = [("📅 Plan", "planner"), ("🗓️ 90 Days", "plan"), ("🧠 Mistakes", "mist"), ("📝 Past Papers", "papers"), ("🎯 Targets", "targets"),
             ("🔁 Revise", "revise"), ("📒 Notes", "notes"), ("⚙️ Settings", "settings")]
    return M(grid([B(l, callback_data="x:" + c) for l, c in marks]) + grid([B(l, callback_data="go:" + p) for l, p in pages]))

BOTTOM = {"📋 Today": "today", "✅ Habits": "habits", "📚 Study": "study", "⏱️ Focus": "focus", "📊 Report": "report",
          "🏆 Level": "stats", "🤖 AI": "ai", "💬 Motivation": "quote"}
def reply_kb(meta):
    web = KeyboardButton("🧑‍💻 Web APP ✅", web_app=WebAppInfo(PUBLIC + "/")) if PUBLIC else KeyboardButton("🧑‍💻 Web APP ✅")
    K = KeyboardButton
    return ReplyKeyboardMarkup([[K("🕐 Count Down 🍀"), web],
                                [K("📋 Today"), K("✅ Habits"), K("📚 Study")],
                                [K("⏱️ Focus"), K("📊 Report"), K("🏆 Level")],
                                [K("🤖 AI"), K("💬 Motivation")],
                                [K("🔔 Notifications: ON" if meta.get("notif", True) else "🔕 Notifications: OFF")]],
                               resize_keyboard=True, input_field_placeholder="ප්‍රශ්නයක් ටයිප් කරන්න, AI උත්තර දෙයි 🤖")

def home_caption(D):
    n = now(); g = "🌅 Good Morning" if n.hour < 12 else "☀️ Good Afternoon" if n.hour < 17 else "🌙 Good Evening"
    nm = esc((D.get("_meta") or {}).get("name") or ""); g += (f", <b>{nm}</b>" if nm else "") + " 🌄"
    ex = exam_dt(D); sec = max(0, int((ex - n).total_seconds())); d = sec // 86400; t = ds(today()); pct = round(max(0, min(1, 1 - d / 365)) * 100)
    out = [g, "", "💬 <b>Daily Quote</b>", f"<i>{esc(random.choice(QUOTES))}</i>", "",
           f"🎓 {ex.year} A/L විභාගයට තව,", f"🔥 මාස <b>{d // 30}</b>", f"📚 සති <b>{d // 7}</b>", f"🔴 දින <b>{d}</b>",
           f"⏳ පැය <b>{sec // 3600 % 24}</b>", f"⚡ මිනිත්තු <b>{sec // 60 % 60}</b>", "",
           f"🚀 {bar(pct / 100, 12)} <b>{pct}%</b>", f"📅 අද Date: {t} · {SIN_DAYS[today().weekday()]}", "",
           f"📖 {bar(study_on(D, today()) / (15.0), 8)} {study_on(D, today()):.1f}/{15.0:g}h · ✅ {round(day_pct(D, t) * 100)}% · 🔥 {streak(D)}"]
    op = sorted([x for x in D.get("tasks", []) if not x.get("done")], key=lambda x: x.get("d") or "9")[:3]
    for x in op: out.append(f"{'🎓' if is_exam(x['t']) else '📌'} {esc(x['t'][:30])} · {when(x.get('d'))}")
    out += ["", f"⚡ <i>Powered by {BRAND}</i> 🚀"]
    return "\n".join(out)

def p_habits(D, arg=None):
    t = ds(today()); dn = set(hlog(D).get(t, [])); hs = habs(D); p = day_pct(D, t)
    kb = [[B(("✅ " if h[0] in dn else "⬜ ") + h[1][:45], callback_data=f"hb:{h[0]}")] for h in hs]
    return f"✅ <b>Daily discipline</b>\n{bar(p)} <b>{round(p * 100)}%</b>\n🔥 Streak {streak(D)}", M(kb + [home_btn()])

def p_planner(D, arg=None):
    L = sorted(D.get("tasks", []), key=lambda x: (x.get("done"), x.get("d") or "9")); op = [x for x in L if not x.get("done")]
    txt = f"📅 <b>Planner</b>  open {len(op)}\n"; kb = []
    for x in L[:12]:
        txt += f"\n{'✔' if x.get('done') else ('🎓' if is_exam(x['t']) else '📌')} {esc(x['t'])} — <i>{SUBJ.get(x.get('s'), 'General')} · {when(x.get('d'))}</i>"
        kb.append([B(("↩️ " if x.get("done") else "✔ ") + x["t"][:24], callback_data=f"tk:{x['id']}"), B("🗑", callback_data=f"tx:{x['id']}")])
    if not L: txt += "\nNo tasks yet."
    txt += "\n\n➕ Add: <code>title | date | subject</code>\nexample: <code>Physics mock exam | 2026-11-02 | physics</code>"
    return txt, M(kb + [[B("➕ Add task / exam", callback_data="ta")], home_btn()])

def p_study(D, arg=None):
    t = today(); lines = [f"{(t - timedelta(i)).strftime('%m-%d')} {bar(study_on(D, t - timedelta(i)) / (15.0), 8)} {study_on(D, t - timedelta(i)):.1f}h" for i in range(6, -1, -1)]
    txt = (f"📚 <b>Study log</b>\nToday <b>{study_on(D, t):.1f}h</b> · Month <b>{month_hours(D):.1f}h</b>\n\n<code>" + "\n".join(lines) +
           "</code>\n\nTap a subject, then send hours (e.g. <code>1.5</code> or <code>2 class</code>)")
    return txt, M(grid([B(SUBJ[k], callback_data=f"lg:{k}") for k in STUDY], 2) + [home_btn()])

def p_mist(D, arg=None):
    L = sorted(D.get("mist", []), key=lambda m: bool(m.get("r")))[:8]
    txt = f"🧠 <b>Mistakes</b>  {len(D.get('mist', []))} total\n"; kb = []
    for m in L:
        txt += f"\n{'✔' if m.get('r') else '•'} <b>{esc(m['q'])}</b> [{SUBJ.get(m.get('s'), '')}]\n   ❌ {esc(m.get('w', '-'))}\n   ✅ {esc(m.get('c', '-'))}\n"
        kb.append([B(("↩️ " if m.get("r") else "✔ ") + m["q"][:22], callback_data=f"ms:{m['id']}"), B("🗑", callback_data=f"mx:{m['id']}")])
    if not L: txt += "\nNo mistakes yet."
    return txt, M(kb + [[B("➕ Add", callback_data="ma")], home_btn()])

def p_focus(D, arg=None, fs="Physics", active=None):
    txt = f"⏱️ <b>Focus timer</b>\nSubject: <b>{SUBJ[fs]}</b>\nFinished sessions are added to your study log automatically."
    if active: txt += f"\n\n🔴 Running: {SUBJ[active['s']]} {active['m']} min"
    kb = grid([B(("● " if k == fs else "") + SUBJ[k], callback_data=f"fs:{k}") for k in STUDY], 2)
    kb.append([B(f"▶ {m} min", callback_data=f"fg:{m}") for m in (25, 45, 60, 90)])
    if active: kb.append([B("⏹ Cancel", callback_data="fc")])
    return txt, M(kb + [home_btn()])

def p_targets(D, arg=None):
    tg = D.get("tgt") or {"short": [], "long": []}; txt = "🎯 <b>Targets</b>\n"; kb = []
    for w, lab in (("short", "⚡ Short-term"), ("long", "🌟 Long-term")):
        txt += f"\n<b>{lab}</b>\n" + ("\n".join(f"{x.get('em', '🎯')} {esc(x.get('t', ''))}" for x in tg.get(w, [])) or "—") + "\n"
        kb.append([B(f"➕ {w}", callback_data=f"tga:{w}")])
    return txt, M(kb + [home_btn()])

def p_papers(D, arg=None):
    db = pdb(D); txt = "📝 <b>Past papers & Syllabus</b>\n"; kb = []
    for k in STUDY:
        sub = [s for t in db[k]["topics"] for s in t.get("subTopics", [])]; done = sum(cnt(s.get("rounds", [])) for s in sub); mx = 10 * len(sub)
        pp = sum(cnt(r) for r in db[k]["papers"].values())
        txt += f"\n<b>{SUBJ[k]}</b>  {bar(done / mx if mx else 0)} {round(done / mx * 100) if mx else 0}% · paper rounds {pp}"
        kb.append([B(f"📄 {SUBJ[k]} Papers", callback_data=f"pp:{k}"), B(f"📚 {SUBJ[k]} Syllabus", callback_data=f"sy:{k}")])
    return txt, M(kb + [home_btn()])

def p_marks(D, arg=None):
    txt = f"📈 <b>ලකුණු</b> (target 95)\n🏆 Best paper mark: <b>{best_mark(D):g}</b>\n"
    for k in STUDY:
        vals = []
        for rows in mdb(D).get(k, {}).values():
            for r in rows:
                try: vals.append(float(r.get("final") or 0))
                except Exception: pass
        if vals: txt += f"\n• {SUBJ[k]}: best {max(vals):g} · avg {sum(vals) / len(vals):.0f} ({len(vals)} papers)"
    return txt + "\n\nවිෂයක් තෝරලා ලකුණු ඇතුළත් කරන්න 👇", M(grid([B("➕ " + SUBJ[k], callback_data=f"mk:{k}") for k in STUDY], 2) + [home_btn()])

def p_plan(D, arg=None):
    pl = D.get("plan") or {}; st = pl.get("start") or ds(today()); s = date.fromisoformat(st); t = today(); k = (t - s).days + 1; cells = []
    for i in range(90):
        d = s + timedelta(i); p = day_pct(D, ds(d)); cells.append("⬜" if d > t else "🟩" if p >= .7 else "🟨" if p > 0 else "🟥")
    g = "\n".join("".join(cells[i:i + 10]) for i in range(0, 90, 10))
    return (f"🗓️ <b>දින 90 tracker</b>  Day <b>{min(max(k, 1), 90)}/90</b>  (start {st})\n{g}\n🟩 ≥70%  🟨 some  🟥 missed\n🔥 Streak {streak(D)}",
            M([[B("🚀 අද සිට අලුතින් පටන් ගන්න", callback_data="s90")], home_btn()]))

def p_ls(D, arg=None):
    ls = D.get("ls") or {"weak": ["", "", "", ""], "mind": ["I am turning past failure into power.", "", ""]}
    txt = ("💡 <b>දුර්වලතා & Mindset</b>\n\n<b>Weak points</b>\n" + "\n".join(f"{i + 1}. {esc(x) or '—'}" for i, x in enumerate(ls["weak"])) +
           "\n\n<b>Mindset</b>\n" + "\n".join(f"{i + 1}. {esc(x) or '—'}" for i, x in enumerate(ls["mind"])))
    return txt, M([[B("✏️ සංස්කරණය", callback_data="lse")], home_btn()])

def p_roadmap(D, arg=None):
    rd = D.get("rd", [0]); txt = "🧭 <b>Roadmap</b> (tap when reached)\n" + "\n".join(f"{'✅' if i in rd else '⬜'} {a} <i>{b}</i>" for i, (a, b) in enumerate(RM))
    return txt, M(grid([B(("✅ " if i in rd else "") + RM[i][0][:16], callback_data=f"rd:{i}") for i in range(7)], 2) + [home_btn()])

def p_dreams(D, arg=None):
    w = D.get("won", []); txt = f"🌠 <b>Dream board</b> {len(w)}/{len(DR)} won\n<i>MIND IT!</i>\n" + "\n".join(f"{e} {t}{' 🏆' if i in w else ''}" for i, (e, t) in enumerate(DR))
    return txt, M(grid([B(("🏆 " if i in w else DR[i][0] + " ") + DR[i][1][:16], callback_data=f"dr:{i}") for i in range(7)], 2) + [home_btn()])

def quiz_prompt(k):
    return (f"Ask me ONE challenging A/L {SUBJ.get(k, k)} MCQ (Sri Lankan syllabus) with 4 options A-D. Do NOT reveal the answer yet. "
            "After I reply, tell me if I'm right and explain briefly.")

def p_ai(D, arg=None):
    if not ai_on(): return "🤖 Study AI is off (Vercel Environment Variables වල <code>GEMINI_API_KEY</code> දාන්න).", M([home_btn()])
    kb = grid([B("🧪 " + SUBJ[k] + " quiz", callback_data=f"aq:{k}") for k in STUDY], 2) + [[B("💪 Motivate me", callback_data="am")], home_btn()]
    return ("🤖 <b>Study AI</b>\nමොකක් හරි ටයිප් කරන්න (Sinhala / Singlish / English) — AI තනිවම උත්තර දෙයි.\n"
            "📷 ප්‍රශ්නයක photo එකක් එවන්නත් පුළුවන්, step by step විසඳනවා.\n🧪 Quiz එකක් ඕන නම් පහළින් තෝරන්න 👇"), M(kb)

def p_today(D, arg=None):
    t = today(); k = ds(t); goal = 15.0; sh = subj_hours(D, t); tot = study_on(D, t)
    hs = habs(D); dn = set(hlog(D).get(k, [])); miss = [h for h in hs if h[0] not in dn]; fl = (D.get("focus") or {}).get(k, {"n": 0, "m": 0})
    txt = f"📋 <b>අද</b> · {k} · {SIN_DAYS[t.weekday()]}\n\n📖 {bar(tot / goal)} <b>{tot:.1f}/{goal:g}h</b>\n"
    txt += ("  " + " · ".join(f"{SUBJ[s]} {h:.1f}h" for s, h in sh.items() if h) + "\n") if sh else ""
    txt += f"⏱️ Focus: {fl['n']} sessions · {fl['m']} min\n\n✅ Habits <b>{len(hs) - len(miss)}/{len(hs)}</b> {bar(day_pct(D, k), 8)}\n"
    txt += "".join(f"⬜ {esc(h[1][:40])}\n" for h in miss[:4])
    due = sorted([x for x in D.get("tasks", []) if not x.get("done") and x.get("d") and dleft(x["d"]) <= 2], key=lambda x: x["d"])
    if due: txt += "\n⚠️ <b>Due soon</b>\n" + "\n".join(f"{'🎓' if is_exam(x['t']) else '📌'} {esc(x['t'][:34])} — {when(x['d'])}" for x in due[:4]) + "\n"
    txt += f"\n🔥 Streak <b>{streak(D)}</b>"
    return txt, M([[B("✅ Habits", callback_data="go:habits"), B("📚 Log study", callback_data="go:study"), B("⏱️ Focus", callback_data="go:focus")], home_btn()])

def report_text(D):
    t = today(); days = [t - timedelta(i) for i in range(6, -1, -1)]; vals = [study_on(D, d) for d in days]; goal = 15.0
    sub = {}
    for d in days:
        for k_, h in subj_hours(D, d).items(): sub[k_] = sub.get(k_, 0) + h
    bi = max(range(7), key=lambda i: vals[i]); hp = sum(day_pct(D, ds(d)) for d in days) / 7
    out = [f"📊 <b>Weekly report</b>  {days[0].strftime('%m-%d')} → {days[-1].strftime('%m-%d')}", "",
           f"⏱️ Total <b>{sum(vals):.1f}h</b> · avg <b>{sum(vals) / 7:.1f}h</b>/day",
           f"🏅 Best day: {days[bi].strftime('%a')} ({vals[bi]:.1f}h)", f"🎯 Goal hit: <b>{sum(1 for v in vals if v >= goal)}/7</b> days",
           f"✅ Habits avg: <b>{round(hp * 100)}%</b>"]
    if sub: out.append("📚 " + " · ".join(f"{SUBJ.get(k_, k_)} {h:.1f}h" for k_, h in sorted(sub.items(), key=lambda x: -x[1])))
    out += [f"🔥 Streak <b>{streak(D)}</b>", "", f"⚡ <i>{BRAND}</i>"]
    return "\n".join(out)

def p_stats(D, arg=None):
    xp, lv, frac, nxt = xp_level(D); th = total_study(D); bs = max(int(D.get("bestStreak", 0)), streak(D)); pr = paper_rounds(D); rs = sum(1 for m in D.get("mist", []) if m.get("r"))
    bm = best_mark(D)
    B_ = [("🔥 7-day streak", bs >= 7), ("🔥 30-day streak", bs >= 30), ("⏱️ 50 study hours", th >= 50), ("⏱️ 100 study hours", th >= 100), ("⏱️ 300 study hours", th >= 300),
          ("📝 25 paper rounds", pr >= 25), ("📝 100 paper rounds", pr >= 100), ("🧠 10 mistakes fixed", rs >= 10), ("🎯 paper mark 75+", bm >= 75), ("🏆 paper mark 90+", bm >= 90)]
    txt = (f"🏆 <b>Level {lv}</b> · {xp} XP\n{bar(frac, 12)} → {nxt} XP\n\n⏱️ Total study <b>{th:.1f}h</b>\n🔥 Best streak <b>{bs}</b> days\n📝 Paper rounds <b>{pr}</b>\n🧠 Mistakes fixed <b>{rs}</b>\n\n<b>Badges</b>\n"
           + "\n".join(("✅ " if ok_ else "🔒 ") + n for n, ok_ in B_))
    return txt, M([home_btn()])

def p_settings(D, arg=None):
    m = D.get("_meta") or {}; g = 15.0; n = m.get("notif", True); am = m.get("am", "05:30"); pm = m.get("pm", "21:30")
    txt = (f"⚙️ <b>Settings</b>\n\n🔔 Notifications: <b>{'ON' if n else 'OFF'}</b>\n🌅 Morning: <b>{am}</b>\n🌙 Night: <b>{pm}</b>\n🎯 Daily goal: <b>{g:g}h</b>\n"
           f"🎓 Exam: <b>{D.get('exam', '2027-08-02')}</b>  <i>(/exam 2027-08-02)</i>")
    kb = [[B("🔔 Notifications: " + ("ON ✅" if n else "OFF 🔕"), callback_data="cs:n")],
          [B(("● " if abs(g - x) < .01 else "🎯 ") + f"{x}h", callback_data=f"cs:g:{x}") for x in (15,)],
          [B(("● " if am == a else "🌅 ") + a, callback_data="cs:a:" + a.replace(":", "")) for a in ("04:30", "05:00", "05:30", "06:00")],
          [B(("● " if pm == a else "🌙 ") + a, callback_data="cs:p:" + a.replace(":", "")) for a in ("21:00", "21:30", "22:00", "23:00")]]
    return txt, M(kb + [home_btn()])

def p_quote(D, arg=None):
    return f"💬 <b>Motivation</b>\n\n<i>{esc(random.choice(QUOTES))}</i>\n\n🔴 විභාගයට තව දින <b>{max(0, (exam_dt(D) - now()).days)}</b>", \
        M([[B("🔄 තව එකක්", callback_data="go:quote"), B("🤖 AI Motivation", callback_data="am")], home_btn()])

def p_notes(D, arg=None):
    L = D.get("notes", [])[:8]; txt = f"📒 <b>Notes</b>  {len(D.get('notes', []))} total\n"; kb = []
    for n in L:
        txt += f"\n• {esc(n.get('t', '')[:200])} <i>({n.get('d', '')})</i>"; kb.append([B("🗑 " + n.get("t", "")[:26], callback_data=f"nx:{n['id']}")])
    if not L: txt += "\nNo notes yet. <code>/note ඔයාගේ note එක</code> හෝ පහළ බොත්තම."
    return txt, M(kb + [[B("➕ Add note", callback_data="na")], home_btn()])

def p_revise(D, arg=None):
    L = [m for m in D.get("mist", []) if not m.get("r")]
    if not L: return "🔁 <b>Revise</b>\nRevise කරන්න වැරදි නැහැ 🎉", M([[B("➕ වැරදි එකතු කරන්න", callback_data="ma")], home_btn()])
    m = random.choice(L)
    return (f"🔁 <b>Revise</b> ({len(L)} open)\n\n<b>{esc(m['q'])}</b> [{SUBJ.get(m.get('s'), '')}]\n❌ {esc(m.get('w', '-'))}\n\n✅ <tg-spoiler>{esc(m.get('c', '-'))}</tg-spoiler>\n\n"
            "<i>Spoiler tap කරලා පිළිතුර බලන්න</i>"), M([[B("✔ ඉගෙනගත්තා", callback_data=f"rs:{m['id']}"), B("⏭ ඊළඟ", callback_data="go:revise")], home_btn()])

PAGES = dict(plan=p_plan, ls=p_ls, habits=p_habits, planner=p_planner, study=p_study, mist=p_mist, targets=p_targets, papers=p_papers,
             marks=p_marks, roadmap=p_roadmap, dreams=p_dreams, ai=p_ai, today=p_today, stats=p_stats, settings=p_settings, quote=p_quote,
             notes=p_notes, revise=p_revise)

def render(name, D, ctx=None):
    if name == "home": return home_caption(D), menu_kb(), banner(D)[0]
    if name == "report": return report_text(D), M([[B("📋 Today", callback_data="go:today"), B("🏆 Level", callback_data="go:stats")], home_btn()]), weekly_img(D)
    if name == "focus":
        tx, kb = p_focus(D, fs=(ctx.user_data.get("fsub", "Physics") if ctx else "Physics"), active=(D.get("_meta") or {}).get("focus")); return tx, kb, None
    tx, kb = PAGES[name](D); return tx, kb, None
async def send_page(chat, ctx, D, name):
    tx, kb, img = render(name, D, ctx)
    if img: return await ctx.bot.send_photo(chat, img, caption=tx, parse_mode=H, reply_markup=kb)
    return await ctx.bot.send_message(chat, tx, parse_mode=H, reply_markup=kb)

# ============================================================ bot plumbing
def primary():
    p = os.environ.get("PRIMARY_ID", "").strip()
    return int(p) if p.isdigit() and int(p) in OWNERS else min(OWNERS)

async def ctx_data(update):
    u = update.effective_user
    if OWNERS and u.id not in OWNERS:
        await update.effective_message.reply_text("🔒 Private bot."); return None, None
    uid = primary() if u.id in OWNERS else u.id
    return uid, await db_load(uid)
async def meta_get(uid, D=None):
    D = D if D is not None else await db_load(uid); return D.get("_meta") or {}
async def meta_set(uid, chat, **kw):
    m = await meta_get(uid); m.update(chat=chat, **kw); await db_put(uid, {"_meta": m}); return m

async def send_home(chat, bot, D, uid=None):
    img, _, _ = banner(D)
    await bot.send_photo(chat, img, caption=home_caption(D), parse_mode=H, reply_markup=menu_kb())

async def cmd_start(update, ctx):
    uid, D = await ctx_data(update)
    if not uid: return
    meta = await meta_set(uid, update.effective_chat.id, name=(update.effective_user.first_name or "")[:30], **({} if D.get("_meta") else dict(am="05:30", pm="21:30", notif=True)))
    D["_meta"] = meta
    await update.effective_message.reply_text(
        f"👋 ආයුබෝවන් <b>{esc(update.effective_user.first_name or '')}</b>! <b>{BRAND} Coach</b> වෙත සාදරයෙන් පිළිගන්නවා 🚀\n\n"
        "🌐 Bot එකයි Web App එකයි එකම data පාවිච්චි කරනවා — එකක වෙනස්කම් අනිත් එකේ auto update වෙනවා.\n"
        "🤖 පහළින් මොකක් හරි ටයිප් කරන්න, AI තනිවම උත්තර දෙනවා (📷 photo එකකුත් එවන්න පුළුවන්).", parse_mode=H, reply_markup=reply_kb(meta))
    await send_home(update.effective_chat.id, ctx.bot, D, uid)
async def cmd_menu(update, ctx):
    uid, D = await ctx_data(update)
    if uid: await send_home(update.effective_chat.id, ctx.bot, D, uid)
async def cmd_exam(update, ctx):
    uid, D = await ctx_data(update)
    if not uid: return
    try: date.fromisoformat(ctx.args[0]); await db_put(uid, {"exam": ctx.args[0]}); D["exam"] = ctx.args[0]; await send_home(update.effective_chat.id, ctx.bot, D, uid)
    except Exception: await update.effective_message.reply_text("Usage: /exam 2027-08-02")
async def cmd_goal(update, ctx):
    uid, D = await ctx_data(update)
    if not uid: return
    await update.effective_message.reply_text("🎯 Daily target: 15h"); return
async def cmd_remind(update, ctx):
    uid, D = await ctx_data(update)
    if not uid: return
    try:
        for t in ctx.args[:2]: datetime.strptime(t, "%H:%M")
        meta = await meta_set(uid, update.effective_chat.id, am=ctx.args[0], pm=ctx.args[1] if len(ctx.args) > 1 else (D.get("_meta") or {}).get("pm", "21:30"))
        await update.effective_message.reply_text(f"⏰ Morning {meta['am']} · Night {meta['pm']}")
    except Exception: await update.effective_message.reply_text("Usage: /remind 05:30 21:30")
async def cmd_log(update, ctx):
    uid, D = await ctx_data(update)
    if not uid: return
    try:
        h = float(ctx.args[1]); assert 0 < h <= 16; s = skey(ctx.args[0]); s = s if s in STUDY else "Physics"
        add_study(D, s, h, "Classes" if "class" in " ".join(ctx.args[2:]).lower() else "SelfStudy"); await db_put(uid, {SK: D[SK]})
        await update.effective_message.reply_text(f"✅ +{h:g}h {SUBJ[s]} · today {study_on(D, today()):.1f}h")
    except Exception: await update.effective_message.reply_text("Usage: /log physics 1.5")
async def cmd_ai(update, ctx):
    uid, D = await ctx_data(update)
    if not uid: return
    q = update.effective_message.text.partition(" ")[2].strip()
    if q: await ai_reply(update, ctx, q, D)
    else: await send_page(update.effective_chat.id, ctx, D, "ai")
async def cmd_cancel(update, ctx): ctx.user_data.pop("await", None); await update.effective_message.reply_text("Cancelled ✅")
def page_cmd(name):
    async def f(update, ctx):
        uid, D = await ctx_data(update)
        if uid: await send_page(update.effective_chat.id, ctx, D, name)
    return f
async def cmd_note(update, ctx):
    uid, D = await ctx_data(update)
    if not uid: return
    txt = update.effective_message.text.partition(" ")[2].strip()
    if txt:
        D.setdefault("notes", []).insert(0, dict(id=uid8(), t=txt[:500], d=ds(today()))); await db_put(uid, {"notes": D["notes"]})
    await send_page(update.effective_chat.id, ctx, D, "notes")
async def cmd_quiz(update, ctx):
    uid, D = await ctx_data(update)
    if not uid: return
    k = skey(ctx.args[0]) if ctx.args else random.choice(STUDY); k = k if k in STUDY else random.choice(STUDY)
    await ai_reply(update, ctx, quiz_prompt(k), D)
async def cmd_help(update, ctx):
    await update.effective_message.reply_text(
        "📖 <b>Commands</b>\n/menu · /today · /habits · /study · /focus · /report · /level\n/revise · /notes · /note text · /quote · /quiz physics\n"
        "/log physics 1.5 · /goal 6 · /exam 2027-08-02 · /remind 05:30 21:30 · /settings · /cancel\n\n🤖 Command නැතුව ටයිප් කරන ඕනම දෙයකට AI උත්තර දෙයි.", parse_mode=H)

async def show(q, text, kb):
    m = q.message
    try:
        if m.photo:
            try: await m.delete()
            except Exception: pass
            await m.chat.send_message(text, reply_markup=kb, parse_mode=H)
        else: await q.edit_message_text(text, reply_markup=kb, parse_mode=H)
    except BadRequest as e:
        if "not modified" not in str(e).lower(): log.warning(e)

async def on_text(update, ctx):
    if update.effective_message.chat.type != "private": return
    uid, D = await ctx_data(update)
    if not uid: return
    t = update.effective_message.text or ""
    if uid in OWNERS and ai_on() and re.search(r"\d.*(පැය|hour|hrs?\b|marks|ලකුණු|mcq|essay)|(පැය|hour|marks|ලකුණු|mcq|essay).*\d|(කළා|කරා)\b|(කළා|කරා)$", t, re.I) and await agent(update, D, t): return
    text = (update.effective_message.text or "").strip(); chat = update.effective_chat.id
    if text.startswith("🕐 Count Down"): ctx.user_data.pop("await", None); return await send_home(chat, ctx.bot, D, uid)
    if text in BOTTOM: ctx.user_data.pop("await", None); return await send_page(chat, ctx, D, BOTTOM[text])
    if text.startswith(("🔔 Notifications", "🔕 Notifications")):
        meta = await meta_set(uid, chat, notif=not (D.get("_meta") or {}).get("notif", True))
        return await update.effective_message.reply_text("🔔 Notifications ON" if meta["notif"] else "🔕 Notifications OFF", reply_markup=reply_kb(meta))
    st = ctx.user_data.pop("await", None); ts = ctx.user_data.pop("await_ts", 0)
    if st and _t.time() - ts > 600: st = None
    if not st: return await ai_reply(update, ctx, text, D)
    k = st[0]; r = update.effective_message.reply_text
    try:
        if k == "log":
            h = float(text.split()[0]); assert 0 < h <= 16
            add_study(D, st[1], h, "Classes" if "class" in text.lower() else "SelfStudy"); await db_put(uid, {SK: D[SK]})
            await r(f"✅ +{h:g}h {SUBJ[st[1]]} · today {study_on(D, today()):.1f}h"); t, kb = p_study(D)
        elif k == "task":
            p = [x.strip() for x in text.split("|")]; d = pdate(p[1]) if len(p) > 1 else ""
            D.setdefault("tasks", []).append(dict(id=uid8(), t=p[0], d=d, s=skey(p[2]) if len(p) > 2 else "General", done=False)); await db_put(uid, {"tasks": D["tasks"]}); t, kb = p_planner(D)
        elif k == "mist":
            p = [x.strip() for x in text.split("|")]; assert len(p) >= 2
            D.setdefault("mist", []).insert(0, dict(id=uid8(), s=skey(p[0]), q=p[1], w=p[2] if len(p) > 2 else "-", c=p[3] if len(p) > 3 else "-", r=False)); await db_put(uid, {"mist": D["mist"]}); t, kb = p_mist(D)
        elif k == "mark":
            p = [x.strip() for x in text.split("|")]; f = float(p[1]); assert 0 <= f <= 100
            g = lambda i: p[i] if len(p) > i else ""; rec = dict(name=p[0] or "Paper", round=g(2) or "1", final=f, mcq=g(3), seq=g(4), essay=g(5), partA="", partB="")
            arr = mdb(D)[st[1]].setdefault(st[2], []); ix = next((i for i, x in enumerate(arr) if x.get("name") == rec["name"] and str(x.get("round")) == rec["round"]), -1)
            arr[ix] = rec if ix > -1 else arr.append(rec) or rec; arr.sort(key=lambda x: float(x.get("round") or 1)); await db_put(uid, {MK: D[MK]}); await r(f"✅ {rec['name']} · {f:g} සුරැකුණා"); t, kb = p_marks(D)
        elif k == "ls":
            m_ = re.match(r"(weak|mind)\s*(\d)\s*\|\s*(.*)", text, re.I | re.S); assert m_
            ls = D.get("ls") or {"weak": ["", "", "", ""], "mind": ["I am turning past failure into power.", "", ""]}; i = int(m_.group(2)) - 1; assert 0 <= i < len(ls[m_.group(1).lower()])
            ls[m_.group(1).lower()][i] = m_.group(3).strip(); D["ls"] = ls; await db_put(uid, {"ls": ls}); t, kb = p_ls(D)
        elif k == "note":
            D.setdefault("notes", []).insert(0, dict(id=uid8(), t=text[:500], d=ds(today()))); await db_put(uid, {"notes": D["notes"]}); t, kb = p_notes(D)
        elif k == "tgt":
            tg = D.get("tgt") or {"short": [], "long": []}; tg[st[1]].append(dict(id=uid8(), em="🎯", t=text, d="", img="")); D["tgt"] = tg; await db_put(uid, {"tgt": tg}); t, kb = p_targets(D)
        await r(t, reply_markup=kb, parse_mode=H)
    except Exception:
        f_ = ctx.user_data.get("await_fail", 0) + 1
        if f_ >= 3: ctx.user_data.pop("await_fail", None); return await ai_reply(update, ctx, text, D)
        ctx.user_data["await"] = st; ctx.user_data["await_ts"] = ts; ctx.user_data["await_fail"] = f_
        await r({"log": "පැය ගණන එවන්න, උදා: 1.5 (නැවැත්තුවොත් /cancel)", "task": "Format: නම | දිනය | විෂය  (දිනය: 2026-11-02, tomorrow, +3)", "mark": "Format: නම | අවසාන ලකුණු | වටය | MCQ | SEQ | Essay  (නම + ලකුණු ඇති)", "ls": "Format: weak 2 | text  හෝ  mind 1 | text", "mist": "Format: විෂය | මාතෘකාව | වැරදුණු විදිය | නිවැරදි විදිය"}.get(k, "Try again (/cancel)"))

GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
def _gkey(): return os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
def ai_on(): return bool(_gkey() or os.environ.get("ANTHROPIC_API_KEY"))
async def llm(system, msgs, image=None, max_tokens=1200):
    hc = await get_hc()
    if _gkey():
        contents = [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]} for m in msgs]
        if image: contents[-1]["parts"].append({"inline_data": {"mime_type": "image/jpeg", "data": image}})
        body = {"contents": contents, "generationConfig": {"maxOutputTokens": max(max_tokens, 3000)}}
        if system: body["systemInstruction"] = {"parts": [{"text": system}]}
        r = await hc.post(f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent", timeout=60, json=body,
                          headers={"x-goog-api-key": _gkey(), "content-type": "application/json"})
        if r.status_code >= 400: log.warning("Gemini error %s %s", r.status_code, r.text[:300]); r.raise_for_status()
        c = (r.json().get("candidates") or [{}])[0]
        return "".join(x.get("text", "") for x in (c.get("content") or {}).get("parts", [])).strip() or "🤐 (පිළිතුරක් ආවේ නැහැ, වෙන විදිහකට අහන්න)"
    from anthropic import AsyncAnthropic
    ms = [dict(m) for m in msgs]
    if image: ms[-1]["content"] = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": image}}, {"type": "text", "text": ms[-1]["content"]}]
    kw = {"system": system} if system else {}
    r = await AsyncAnthropic().messages.create(model=AI_MODEL, max_tokens=max_tokens, messages=ms, **kw)
    return "".join(b.text for b in r.content if b.type == "text").strip()

def ai_ctx(D):
    if not D: return ""
    return (f" Student context: {max(0, (exam_dt(D) - now()).days)} days left to A/L, studied {study_on(D, today()):.1f}h today "
            f"(goal {15.0:g}h), habit streak {streak(D)} days.")
async def ai_chat(ctx, chat, text, D=None, image=None, msg=None):
    async def out(t):
        for i in range(0, len(t), 4000):
            if msg: await msg.reply_text(t[i:i + 4000])
            else: await ctx.bot.send_message(chat, t[i:i + 4000])
    if not ai_on():
        return await out("🤖 AI එක on කරන්න Vercel Environment Variables වල GEMINI_API_KEY දාන්න. (දැනට buttons පාවිච්චි කරන්න 👇 /menu)")
    try: await ctx.bot.send_chat_action(chat, "typing")
    except Exception: pass
    h = ctx.user_data.setdefault("ai", [])
    try:
        ans = await llm(AI_SYS + ai_ctx(D), h + [{"role": "user", "content": text}], image=image) or "…"
        h += [{"role": "user", "content": text if not image else f"[photo] {text}"}, {"role": "assistant", "content": ans}]; del h[:-10]
        await out(ans)
    except Exception as e: log.exception(e); await out("⚠️ AI error — ටිකකින් නැවත try කරන්න")
async def ai_reply(update, ctx, text, D=None): return await ai_chat(ctx, update.effective_chat.id, text, D, msg=update.effective_message)
# ============================================================ Monthly archive + reminders
GROUP = int(os.environ.get("GROUP_ID", "0") or 0)

async def month_topic(bot, uid):
    key = "_topic_" + ds(today())[:7]
    tid = (await db_load(uid)).get(key)
    if not tid:
        tid = (await bot.create_forum_topic(GROUP, "📁 " + ds(today())[:7])).message_thread_id
        await db_put(uid, {key: tid})
    return tid

def day_text(D):
    h = study_on(D, today())
    return (f"✨ <b>{ds(today())} · DAY REPORT</b> ✨\n━━━━━━━━━━━━━━\n\n⏱️  පැය ➜ <b>{h:.1f}</b> / 15\n{bar10(min(h / 15 * 100, 100))}\n\n"
            f"✅  Habits ➜ <b>{round(day_pct(D, ds(today())) * 100)}%</b>\n\n🔥  Streak ➜ <b>{streak(D)}</b>\n━━━━━━━━━━━━━━\n💪 දිගටම යමු! 🚀")

async def cmd_day(update, ctx):
    uid, D = await ctx_data(update)
    if not uid or uid not in OWNERS or not GROUP: return
    try:
        await ctx.bot.send_message(GROUP, day_text(D), parse_mode="HTML", message_thread_id=await month_topic(ctx.bot, uid))
        await cheer(ctx.bot, uid, GROUP, await month_topic(ctx.bot, uid))
        await update.effective_message.reply_text("✅ Report එක group එකට දැම්මා")
    except Exception as e:
        log.exception(e); await update.effective_message.reply_text(f"⚠️ {e}")

async def post_day_photo(bot, uid, D, m):
    from telegram import InputMediaPhoto
    key = "_day_" + ds(today())
    old = (await db_load(uid)).get(key) or {"f": [], "m": [], "c": []}
    if len(old["f"]) >= 10: old = {"f": [], "m": [], "c": []}  # album max is 10: start a second one
    files = old["f"] + [m.photo[-1].file_id]
    notes = old["c"] + ([m.caption[:150]] if m.caption else [])
    cap = (day_text(D) + f"\n🖼 {len(files)}\n" + esc("\n".join(notes)))[:1000]
    tid = await month_topic(bot, uid)
    if len(files) == 1:
        sent = [await bot.send_photo(GROUP, files[0], caption=cap, parse_mode="HTML", message_thread_id=tid)]
    else:
        media = [InputMediaPhoto(f, caption=cap if n == 0 else None, parse_mode="HTML") for n, f in enumerate(files)]
        sent = await bot.send_media_group(GROUP, media, message_thread_id=tid)
    await db_put(uid, {key: {"f": files, "m": [x.message_id for x in sent], "c": notes}})
    for mid in old["m"]:  # remove the previous post only after the new one is saved
        try: await bot.delete_message(GROUP, mid)
        except Exception as e: log.warning("delete old post: %s", e)

# ============================================================ Weekly chart + marks analysis
def weekly_img(D):
    W, H = 1000, 1100; ink = (20, 12, 60); pur = (79, 20, 230)
    im = _bg_light(W, H).convert("RGBA"); t = today(); start = t - timedelta((t.weekday() + 1) % 7)
    days = [start + timedelta(i) for i in range(7)]; vals = [study_on(D, d) if d <= t else 0 for d in days]
    for box in ((40, 30, 960, 190), (40, 215, 960, 880), (40, 905, 960, 1065)):
        im = _rr(im, box, 40, (255, 255, 255, 245))
    dr = ImageDraw.Draw(im)
    _txt(dr, (80, 85), "OmegaVX · Weekly Study Tracker", 40, ink, anchor="lm")
    _txt(dr, (80, 145), "Daily target 15h", 28, pur, anchor="lm")
    y = lambda h: 800 - min(h, 24) / 24 * 500
    for h in (0, 3, 6, 9, 12, 15, 18, 21, 24):
        dr.line([(140, y(h)), (920, y(h))], fill=pur if h == 15 else (225, 222, 245), width=4 if h == 15 else 2)
        _txt(dr, (120, y(h)), f"{h}h", 24, pur if h == 15 else ink, anchor="rm")
    pts = [(175 + i * 120, y(v)) for i, v in enumerate(vals)]; n = sum(d <= t for d in days)
    if n > 1: dr.line(pts[:n], fill=pur, width=6)
    for (x, py), v, d in zip(pts, vals, days):
        dr.ellipse((x - 10, py - 10, x + 10, py + 10), fill=(255, 255, 255), outline=pur, width=5)
        if v: _txt(dr, (x, py - 30), f"{v:.1f}", 22, ink)
        _txt(dr, (x, 835), d.strftime("%a"), 26, ink)
    _txt(dr, (500, 955), f"Total {sum(vals):.1f}h · Average {sum(vals) / max(n, 1):.1f}h", 36, ink)
    _txt(dr, (500, 1020), "Keep Going!" if vals[t.weekday() - 6] < 15 else "Target reached!", 30, pur)
    b = io.BytesIO(); im.convert("RGB").save(b, "JPEG", quality=92); b.seek(0); b.name = "week.jpg"; return b

def chart_card(title, sub, labels, vals, top, goal=None):
    W, H = 1024, 800; ink = (20, 12, 60); pur = (90, 30, 220)
    im = _bg_light(W, H).convert("RGBA")
    im = _rr(im, (30, 25, 994, 185), 40, (38, 20, 105, 255)); im = _rr(im, (30, 205, 994, 775), 40, (255, 255, 255, 248))
    dr = ImageDraw.Draw(im)
    _txt(dr, (70, 80), title, 38, (255, 255, 255), anchor="lm"); _txt(dr, (70, 140), sub, 26, (200, 190, 255), anchor="lm")
    y = lambda v: 700 - max(0, min(v, top)) / top * 430
    for k in range(5):
        v = top * k / 4; dr.line([(110, y(v)), (960, y(v))], fill=(228, 224, 248), width=2)
        _txt(dr, (95, y(v)), f"{v:g}", 20, ink, anchor="rm")
    if goal: dr.line([(110, y(goal)), (960, y(goal))], fill=(236, 72, 153), width=4)
    step = 850 / max(len(vals), 1); w = min(step * .32, 34); small = len(vals) > 16
    for n, (lab, v) in enumerate(zip(labels, vals)):
        x = 110 + step * (n + .5)
        if v:
            dr.rounded_rectangle((x - w, y(v), x + w, 700), radius=min(w, 14), fill=pur if n < len(vals) - 1 else (236, 72, 153))
            if not small: _txt(dr, (x, y(v) - 20), f"{v:g}", 24, ink)
        _txt(dr, (x, 735), lab, 14 if small else 20, ink)
    b = io.BytesIO(); im.convert("RGB").save(b, "JPEG", quality=93); b.seek(0); b.name = "chart.jpg"; return b

def marks_img(title, vals):
    last = vals[-12:]; first = len(vals) - len(last) + 1
    return chart_card(title, f"Latest {vals[-1]:g}  ·  Best {max(vals):g}  ·  Average {sum(vals) / len(vals):.1f}",
                      [f"#{first + n}" for n in range(len(last))], last, 100)

MARKS_GROUP = int(os.environ.get("MARKS_GROUP_ID", "0") or 0) or GROUP

def tag(r, n):
    rd = r.get("round") or n
    if yr(r): return f"{yr(r)} R{rd}"
    words = [w for w in str(r.get("name") or "").split() if w.lower() != "paper"]
    code = "".join(w if w.isupper() or w.isdigit() else w[0].upper() for w in words)[:4]
    return f"{code} R{rd}" if code else f"R{rd}"

async def _sync_marks(bot, uid, limit=8):
    """Keeps, per paper, its charts then one analysis text, in order. Returns True if more are waiting."""
    from telegram import InputMediaPhoto
    D = await db_load(uid); key = f"_an5{MARKS_GROUP}"; old = D.get(f"_an4{MARKS_GROUP}") or D.get(f"_an3{MARKS_GROUP}") or {}
    st = D.get(key) or {"t": dict(old.get("t", {})), "m": {}}
    for x in list(old.get("m", {}).values()) + list(old.get("s", {}).values()):  # clear the old jumbled posts
        try: await bot.delete_message(MARKS_GROUP, x[0])
        except Exception as e: log.warning("old marks post: %s", e)
    if old:
        mp = D.get("_mp") or {}
        for k in [k for k in mp.get("m", {}) if re.match(r"(Physics|Chemistry|Maths)in", k)]:
            try: await bot.delete_message(MARKS_GROUP, mp["m"].pop(k)[0])
            except Exception as e: log.warning("old summary: %s", e)
        await _db_put(uid, {f"_an4{MARKS_GROUP}": {}, f"_an3{MARKS_GROUP}": {}, "_mp": mp, key: st})
    await follow_renames(bot, uid, D, st, key)
    sent = 0; t0 = datetime.now().timestamp()
    for n in (f"{a} {k}" for a in ("Physics", "Chemistry", "Maths") for k in ("Past Papers",)):
        if limit and n not in st["t"]:
            st["t"][n] = (await bot.create_forum_topic(MARKS_GROUP, "📈 " + n)).message_thread_id
            await _db_put(uid, {key: st})
    for subj, series in sorted((D.get(MK) or {}).items(), key=lambda x: ["Physics", "Chemistry", "Pure", "Applied"].index(x[0]) if x[0] in ("Physics", "Chemistry", "Pure", "Applied") else 9):
        base = "Maths" if subj in ("Pure", "Applied") else SUBJ.get(subj, subj)
        for paper, rows in series.items():
            name = f"{base} Past Papers" if paper == "Past Papers" else f"{ICON.get(subj, '📘')} {SUBJ.get(subj, subj)} {paper}"
            parts = ("partA", "partB", "final") if base == "Maths" else ("mcq", "seq", "essay", "final")
            for part in parts + ("text",):
                label = f"{SUBJ.get(subj, subj)} · {paper} · {part}"
                got = [(n + 1, r) for n, r in enumerate(rows) if nums([r], "final" if part == "text" else part)]
                vals = [nums([r], "final" if part == "text" else part)[0] for _, r in got]; tags = [tag(r, n) for n, r in got]
                if part == "text":
                    sig = summary_text(f"{SUBJ.get(subj, subj)} {paper}", [(paper, rows)]) + history(rows)
                else:
                    sig = str([part, vals, tags])
                had = st["m"].get(label)
                if had and had[1] == sig: continue
                pass
                if not had and (sent >= limit or datetime.now().timestamp() - t0 > 40):
                    if limit: return True
                    continue  # web saves only edit existing posts
                if name not in st["t"]:
                    st["t"][name] = (await bot.create_forum_topic(MARKS_GROUP, "📈 " + name)).message_thread_id
                    await _db_put(uid, {key: st})  # remember the topic even if a send fails
                if subj == "Applied" and paper == "Past Papers" and "sep" not in st["m"]:
                    d = await bot.send_message(MARKS_GROUP, "🟧🟧🟧🟧🟧🟧🟧🟧🟧🟧\n\n⚙️  APPLIED MATHS  ⚙️\n👇 මෙතනින් පහළට Applied\n\n🟧🟧🟧🟧🟧🟧🟧🟧🟧🟧", message_thread_id=st["t"][name])
                    st["m"]["sep"] = [d.message_id, ""]
                short = f"{SUBJ.get(subj, subj)} · {paper} · {part.upper()}"
                cap = marks_cap(short, vals) if vals else f"📘 {short}\n━━━━━━━━━━━━\n⏳ තාම marks නෑ"
                try:
                    if had and part == "text": await bot.edit_message_text(sig, chat_id=MARKS_GROUP, message_id=had[0])
                    elif had: await bot.edit_message_media(InputMediaPhoto(marks_img(short, vals, tags), caption=cap), chat_id=MARKS_GROUP, message_id=had[0])
                    else:
                        t = st["t"][name]
                        msg = await (bot.send_message(MARKS_GROUP, sig, message_thread_id=t) if part == "text" else bot.send_photo(MARKS_GROUP, marks_img(short, vals, tags), caption=cap, message_thread_id=t))
                        had = [msg.message_id]; sent += 1
                        if part == "text" and paper == "Past Papers":
                            try: await bot.pin_chat_message(MARKS_GROUP, msg.message_id, disable_notification=True)
                            except Exception as e: log.warning("pin: %s", e)
                    st["m"][label] = [had[0], sig]; await _db_put(uid, {key: st})
                except Exception as e:
                    if "not modified" in str(e).lower():
                        st["m"][label] = [had[0], sig]; await _db_put(uid, {key: st}); continue
                    log.warning("marks %s: %s", label, e); MARKS_ERR[:] = [f"{label}: {e}"]
                    if "retry" in str(e).lower() or "flood" in str(e).lower(): return True
                    continue
    st["done"] = True; await _db_put(uid, {key: st})
    return False

_db_put = db_put
async def db_put(uid, patch):
    res = await _db_put(uid, patch)
    if GROUP and uid in OWNERS and "hlog" in patch:
        try: await sync_checkin((await get_bot_app()).bot, uid)
        except Exception as e: log.warning("checkin: %s", e)
        try: await sync_habits((await get_bot_app()).bot, uid)
        except Exception as e: log.warning("habits: %s", e)
    if DISC and uid in OWNERS and "forge" in patch:
        try: await rise_sync((await get_bot_app()).bot, uid)
        except Exception as e: log.warning("rise: %s", e)
    if DISC and uid in OWNERS and "disc" in patch:
        try: await disc_sync((await get_bot_app()).bot, uid)
        except Exception as e: log.warning("disc: %s", e)
    if GROUP and uid in OWNERS and "book" in patch:
        try: await post_book((await get_bot_app()).bot, uid, patch["book"] or [])
        except Exception as e: log.warning("book: %s", e)
    if GROUP and uid in OWNERS and "ach" in patch:
        try: await post_achievements((await get_bot_app()).bot, uid, patch["ach"] or [])
        except Exception as e: log.warning("achievements: %s", e)
    if GROUP and uid in OWNERS and any(not k.startswith("_") for k in patch):
        try: await post_progress((await get_bot_app()).bot, uid)
        except Exception as e: log.warning("progress: %s", e)
    if MARKS_GROUP and uid in OWNERS and (MK in patch or "zcalc" in patch):
        try:
            b = (await get_bot_app()).bot; await sync_marks(b, uid, 0); await sync_progress(b, uid)
            if (await db_load(uid)).get("_boards"): await boards(b, uid)
            D2 = await db_load(uid)
            if D2.get("_z") or D2.get("zcalc"): await sync_z(b, uid)
        except Exception as e: log.warning("marks analysis: %s", e)
    return res

MARKS_ERR = []

async def follow_renames(bot, uid, D, st, key):
    """A renamed paper keeps its topic: rename it instead of creating a second one."""
    for subj, series in (D.get(MK) or {}).items():
        pre = f"{ICON.get(subj, '📘')} {SUBJ.get(subj, subj)} "
        now = [pre + p for p in series if p != "Past Papers"]
        for old, new in zip([k for k in st["t"] if k.startswith(pre) and k not in now], [n for n in now if n not in st["t"]]):
            try: await bot.edit_forum_topic(MARKS_GROUP, st["t"][old], name="📈 " + new)
            except Exception as e: log.warning("rename topic: %s", e)
            st["t"][new] = st["t"].pop(old)
            a, b = f"{SUBJ.get(subj, subj)} · {old[len(pre):]} · ", f"{SUBJ.get(subj, subj)} · {new[len(pre):]} · "
            for lab in [x for x in st["m"] if x.startswith(a)]: st["m"][b + lab[len(a):]] = [st["m"].pop(lab)[0], None]
            await _db_put(uid, {key: st})

async def marks_index(bot, uid):
    D = await db_load(uid); topics = dict((D.get(f"_an5{MARKS_GROUP}") or {}).get("t", {}))
    z = (D.get("_z") or {}).get(f"z{MARKS_GROUP}") or {}
    extra = {n: t for n, t in (("🎯 Past Paper Z", z.get("t")), ("🏫 Class Paper Z", z.get("ct"))) if t}
    for k, v in (D.get("_boards") or {}).items():
        if k != "m" and k.startswith(str(MARKS_GROUP)): extra[k[len(str(MARKS_GROUP)):]] = v
    base = "https://t.me/c/" + str(MARKS_GROUP).removeprefix("-100")
    link = lambda n, t: f"   ▸ <a href='{base}/{t}'>{esc(n)}</a>"
    lines = ["🧭 <b>MARKS INDEX</b>", "නම ඔබුවම topic එකට යනවා 👇"]
    for head, word in (("⚛️ PHYSICS", "Physics"), ("🧪 CHEMISTRY", "Chemistry"), ("📐 COMBINED MATHS", "Maths")):
        found = sorted((n for n in topics if word in n), key=lambda n: (not n.endswith("Past Papers"), n))
        lines += ["", "━━━━━━━━━━━━━━", f"<b>{head}</b>"] + [link(n, topics[n]) for n in found]
    lines += ["", "━━━━━━━━━━━━━━", "<b>📊 SUMMARY</b>"] + [link(n, t) for n, t in extra.items()]
    lines += [link(f"📉 Z Chart {k}", v["t"]) for k, v in (D.get("_zc") or {}).items()]
    text = "\n".join(lines)[:4000]; st = D.get("_idx") or {}
    if "t" not in st:
        st["t"] = (await bot.create_forum_topic(MARKS_GROUP, "🧭 INDEX")).message_thread_id; await _db_put(uid, {"_idx": st})
    try:
        if st.get("m"): await bot.edit_message_text(text, chat_id=MARKS_GROUP, message_id=st["m"], parse_mode="HTML")
        else:
            st["m"] = (await bot.send_message(MARKS_GROUP, text, message_thread_id=st["t"], parse_mode="HTML")).message_id
            await _db_put(uid, {"_idx": st}); await bot.pin_chat_message(MARKS_GROUP, st["m"], disable_notification=True)
    except Exception as e: log.warning("index: %s", e)

async def cmd_analyse(update, ctx):
    uid, D = await ctx_data(update); say = update.effective_message.reply_text
    if uid not in OWNERS or not MARKS_GROUP: return
    MARKS_ERR.clear()
    try:
        await prune(ctx.bot, uid); more = await sync_marks(ctx.bot, uid)
        if not more: await sync_z(ctx.bot, uid); await boards(ctx.bot, uid); await sync_progress(ctx.bot, uid)
        await marks_index(ctx.bot, uid)
        err = f"\n\n⚠️ {MARKS_ERR[0][:200]}" if MARKS_ERR else ""
        await say(("⏳ තව ටිකක් තියෙනවා. විනාඩි 1කින් /analyse" if more else "✅ ඔක්කොම update වුණා!\n🧭 INDEX topic එක බලන්න") + err)
    except Exception as e:
        log.exception(e); await say(f"⚠️ {e}")

def month_text(D, ym):
    y, m = map(int, ym.split("-")); d = date(y, m, 1); hrs = []
    while d.month == m and d <= today(): hrs.append(study_on(D, d)); d += timedelta(1)
    out = [f"🗓️ {ym} · MONTH\n━━━━━━━━━━━━━━\n⏱️ මුළු පැය ➜ {sum(hrs):.1f}h\n📊 දවසකට ➜ {sum(hrs) / max(len(hrs), 1):.1f}h\n📚 පාඩම් කළ දවස් ➜ {sum(h > 0 for h in hrs)}\n━━━━━━━━━━━━━━"]
    for w in range((len(hrs) + 6) // 7): out.append(f"🗓 Week {w + 1} ({w * 7 + 1}–{min(w * 7 + 7, len(hrs))}) ➜ {sum(hrs[w * 7:w * 7 + 7]):.1f}h")
    for subj, series in (D.get(MK) or {}).items():
        v = []
        for rows in series.values():
            for r in rows:
                try: v.append(float(r["final"]))
                except Exception: pass
        if v: out.append(f"📘 {SUBJ.get(subj, subj)}: {len(v)} papers, avg {sum(v) / len(v):.1f} (all time)")
    return "\n\n".join(out)

def week_hours():
    start = today() - timedelta(today().weekday())
    return [start + timedelta(n) for n in range(7)]

def weekly_img(D):  # plots onto the OmegaVX template
    im = Image.open(os.path.join(ASSETS, "week_bg.jpg")).convert("RGB"); dr = ImageDraw.Draw(im); pur = (90, 30, 220)
    marks = [(0, 810), (3, 755), (6, 701), (9, 648), (12, 592), (15, 531), (24, 444)]
    def y(h):
        for (a, ya), (b, yb) in zip(marks, marks[1:]):
            if h <= b: return ya + (h - a) / (b - a) * (yb - ya)
        return 444
    xs = [171, 291, 413, 534, 660, 783, 904]
    vals = [study_on(D, d) for d in week_hours() if d <= today()]
    pts = [(x, y(v)) for x, v in zip(xs, vals)]
    if len(pts) > 1: dr.line(pts, fill=pur, width=6)
    for (x, py), v in zip(pts, vals):
        dr.ellipse((x - 9, py - 9, x + 9, py + 9), fill=pur)
        if v: _txt(dr, (x, py - 26), f"{v:.1f}h", 22, (20, 12, 60))
    if sum(vals):
        dr.rectangle((405, 975, 960, 1045), fill=im.getpixel((960, 1000)))
        _txt(dr, (420, 995), f"This week: {sum(vals):.1f}h", 30, (20, 12, 60), anchor="lm")
        _txt(dr, (420, 1030), f"Daily average: {sum(vals) / len(vals):.1f}h", 24, pur, anchor="lm")
    b = io.BytesIO(); im.save(b, "JPEG", quality=92); b.seek(0); b.name = "week.jpg"; return b

def month_img(D, ym):
    y_, m = map(int, ym.split("-")); d = date(y_, m, 1); vals = []
    while d.month == m: vals.append(round(study_on(D, d), 1) if d <= today() else 0); d += timedelta(1)
    return chart_card(f"OmegaVX · Monthly {ym}", f"Total {sum(vals):.1f}h  ·  Daily target 15h",
                      [str(n + 1) for n in range(len(vals))], vals, 24, goal=15)

async def upsert_text(bot, st, key, chat, thread, text):
    old = st.get(key)
    if old:
        if old[1] == text: return
        try:
            await bot.edit_message_text(text, chat_id=chat, message_id=old[0]); st[key] = [old[0], text]; return
        except Exception as e: log.warning("summary edit: %s", e)
    mid = (await bot.send_message(chat, text, message_thread_id=thread)).message_id
    st[key] = [mid, text]
    try: await bot.set_message_reaction(chat, mid, "🔥")
    except Exception as e: log.warning("react: %s", e)
    try:
        if key.endswith(("final", "records")): await bot.pin_chat_message(chat, mid, disable_notification=True)
    except Exception as e: log.warning("pin: %s", e)

def nums(rows, part):
    out = []
    for r in rows:
        try: out.append(float(r[part]))
        except Exception: pass
    return out

async def sync_marks(bot, uid, limit=18):
    """One sync at a time, so parallel requests cannot create duplicate topics or posts."""
    now = datetime.now().timestamp()
    if now - ((await db_load(uid)).get("_lk") or 0) < 45: return True
    await _db_put(uid, {"_lk": now})
    try: return await _sync_marks(bot, uid, limit)
    finally: await _db_put(uid, {"_lk": 0})

def summary_text(title, papers):
    lines, every, parts = [f"✦ 📌 {title} ✦", "━━━━━━━━━━━━━━"], [], {}
    for paper, rows in papers:
        v = nums(rows, "final")
        for p in ("mcq", "seq", "essay", "partA", "partB"): parts.setdefault(p, []).extend(nums(rows, p))
        if not v: continue
        every += v; d = v[-1] - v[-2] if len(v) > 1 else 0
        lines.append(f"📝 {paper}: {v[-1]:g} {'📈' if d > 0 else '📉' if d < 0 else '➖'} · avg {sum(v) / len(v):.1f} · best {max(v):g} · {len(v)}")
    avg = {p: sum(x) / len(x) for p, x in parts.items() if x}
    if every: lines += ["", f"📊 මුළු average: {sum(every) / len(every):.1f}", f"🏆 හොඳම: {max(every):g}", f"🎯 95 ට තව: {max(0, 95 - sum(every) / len(every)):.1f}"]
    if avg: lines.append(f"⚠️ වැඩිපුර බලන්න ඕන: {min(avg, key=avg.get).upper()} ({min(avg.values()):.1f})")
    return "\n".join(lines)

def records_text(D):
    days = [(today() - timedelta(n), study_on(D, today() - timedelta(n))) for n in range(365)]
    best = max(days, key=lambda x: x[1]); this = sum(h for _, h in days[:7]); last = sum(h for _, h in days[7:14])
    run = 0
    for _, h in days:
        if not h: break
        run += 1
    left = ""
    return (f"🏅 Records & Stats\n━━━━━━━━━━━━\n⏱ අද: {days[0][1]:.1f}h / 15h\n🔥 පාඩම් streak: {run} දවස්\n"
            f"🏆 හොඳම දවස: {best[1]:.1f}h ({ds(best[0])})\n📅 අන්තිම දවස් 7: {this:.1f}h\n"
            f"{'📈' if this >= last else '📉'} කලින් දවස් 7ට වඩා: {this - last:+.1f}h\n📚 අවුරුද්දේ මුළු: {sum(h for _, h in days):.1f}h")

WD = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

def week_caption(D, weeks):
    cur = weeks[-1]; rows = []
    for n, w in enumerate(weeks, 1):
        e = w + timedelta(6)
        rows.append(f"W{n}  {w.day:>2}/{w.month:<2} - {e.day:>2}/{e.month:<2} {sum(study_on(D, w + timedelta(k)) for k in range(7)):5.1f}h")
    days = [f"{name}  {(cur + timedelta(k)).day:>2}/{(cur + timedelta(k)).month:<2}  {study_on(D, cur + timedelta(k)):5.1f}h" for k, name in enumerate(WD)]
    return (f"📊 <b>WEEKLY · {ds(today())[:7]}</b>\n\n<b>සති</b>\n<pre>" + "\n".join(rows) + f"</pre>\n<b>Week {len(weeks)}</b>\n<pre>" + "\n".join(days) + "</pre>")

async def post_progress(bot, uid, ym=None):
    from telegram import InputMediaPhoto
    D = await db_load(uid); st = D.get("_prog") or {}
    if "t" not in st:
        st["t"] = (await bot.create_forum_topic(GROUP, "📊 Progress")).message_thread_id; await _db_put(uid, {"_prog": st})
    if ym:
        return await bot.send_photo(GROUP, month_img(D, ym), caption=month_text(D, ym)[:1024], message_thread_id=st["t"])
    first = today().replace(day=1); w = first - timedelta(first.weekday()); weeks = []
    while w <= today(): weeks.append(w); w += timedelta(7)
    cur = ds(today())[:7]; cap = week_caption(D, weeks)
    sig = [str([study_on(D, x + timedelta(k)) for k in range(7)]) for x in weeks]
    al = st.get("album") or {}
    if al.get("ym") == cur and len(al.get("ids", [])) == len(weeks):
        for n, x in enumerate(weeks):
            old = al["sig"][n] if n < len(al.get("sig", [])) else None
            if old == sig[n] and (n or al.get("cap") == cap): continue
            try: await bot.edit_message_media(InputMediaPhoto(weekly_img(D, x), caption=cap if n == 0 else None, parse_mode="HTML"), chat_id=GROUP, message_id=al["ids"][n])
            except Exception as e:
                if "not modified" not in str(e).lower(): log.warning("week album: %s", e); al = {}; break
        if al: al.update(sig=sig, cap=cap)
    else: al = {"old": al.get("ids", []) if al.get("ym") == cur else [], "ym": None}
    if al.get("ym") != cur:  # a new week: send the whole month again, then remove the previous album
        media = [InputMediaPhoto(weekly_img(D, x), caption=cap if n == 0 else None, parse_mode="HTML") for n, x in enumerate(weeks)]
        sent = await bot.send_media_group(GROUP, media, message_thread_id=st["t"]) if len(media) > 1 else [await bot.send_photo(GROUP, weekly_img(D, weeks[0]), caption=cap, parse_mode="HTML", message_thread_id=st["t"])]
        prev = st.pop("week", None)
        for mid in al.get("old", []) + ([prev[1]] if prev else []):
            try: await bot.delete_message(GROUP, mid)
            except Exception as e: log.warning("old album: %s", e)
        al = {"ym": cur, "ids": [x.message_id for x in sent], "sig": sig, "cap": cap}
        st["album"] = al; await _db_put(uid, {"_prog": st})  # remember it at once
    st["album"] = al
    mt = month_text(D, cur)[:1024]; old = st.get("month")
    if not (old and old[0] == cur and old[2] == mt):
        try:
            if not (old and old[0] == cur): raise KeyError
            await bot.edit_message_media(InputMediaPhoto(month_img(D, cur), caption=mt), chat_id=GROUP, message_id=old[1], reply_markup=refresh_kb()); st["month"] = [cur, old[1], mt]
        except Exception:
            x = await bot.send_photo(GROUP, month_img(D, cur), caption=mt, message_thread_id=st["t"], reply_markup=refresh_kb()); st["month"] = [cur, x.message_id, mt]
    await upsert_text(bot, st, "records", GROUP, st["t"], records_text(D))
    await _db_put(uid, {"_prog": st})

async def cmd_month(update, ctx):
    uid, D = await ctx_data(update)
    if uid not in OWNERS or not GROUP: return
    try:
        a = ctx.args[0] if ctx.args else None
        if a: datetime.strptime(a, "%Y-%m")
        await post_progress(ctx.bot, uid, a); await update.effective_message.reply_text("✅ Progress topic එකට දැම්මා")
    except Exception as e:
        log.exception(e); await update.effective_message.reply_text("⚠️ /month හෝ /month 2026-11 විදිහට යවන්න")

# ---------- template charts
P, INK = (100, 40, 220), (25, 10, 75)
def _tpl_bg(n):
    im = Image.open(os.path.join(HERE, n)).convert("RGB"); return im, ImageDraw.Draw(im)
def _tpl_jpg(im):
    b = io.BytesIO(); im.save(b, "JPEG", quality=93); b.seek(0); b.name = "chart.jpg"; return b
def _plot(dr, pts, vals, size):
    if len(pts) > 1: dr.line(pts, fill=P, width=5)
    for (x, y), v in zip(pts, vals):
        dr.ellipse((x - 8, y - 8, x + 8, y + 8), fill=P, outline=(255, 255, 255), width=2)
        if v: _txt(dr, (x, y - 22), f"{v:g}", size, INK)
def _cover(im, dr, box, text, size):
    dr.rectangle(box, fill=im.getpixel((box[2], box[1]))); _txt(dr, (box[0], (box[1] + box[3]) // 2), text, size, INK, anchor="lm")

def weekly_img(D, start=None):
    days = [start + timedelta(n) for n in range(7)] if start else week_hours()
    im, dr = _tpl_bg("week_bg.jpg")
    vals = [round(study_on(D, d), 1) for d in days if d <= today()]
    _plot(dr, [(151 + i * 116, 697 - min(v, 24) * 18.83) for i, v in enumerate(vals)], vals, 22)
    tot = sum(vals); pct = min(round(tot / 105 * 100), 100)
    _cover(im, dr, (150, 862, 320, 912), f"{tot:.1f}h", 46)
    _cover(im, dr, (452, 862, 625, 912), f"{tot / max(len(vals), 1):.1f}h", 46)
    _cover(im, dr, (828, 866, 912, 914), f"{pct}%", 32)
    dr.arc((765, 861, 817, 913), -90, -90 + 3.6 * pct, fill=P, width=9)
    return _tpl_jpg(im)

def month_img(D, ym):
    y_, m = map(int, ym.split("-")); d = date(y_, m, 1); vals = []
    while d.month == m and d <= today(): vals.append(round(study_on(D, d), 1)); d += timedelta(1)
    im, dr = _tpl_bg("month_bg.jpg")
    _plot(dr, [(140 + i * 35.23, 677 - min(v, 24) * 15.08) for i, v in enumerate(vals)], vals, 16)
    _txt(dr, (640, 800), f"{ym}  ·  Total {sum(vals):.1f}h / 300h  ·  Avg {sum(vals) / max(len(vals), 1):.1f}h", 30, INK)
    return _tpl_jpg(im)

FULL = {"Physics": {"mcq": 50, "seq": 80, "essay": 120}, "Chemistry": {"mcq": 50, "seq": 400, "essay": 600},
        "Maths": {"parta": 250, "partb": 750}}

def full_of(label, vals):
    p = (label.split(" · ") + ["", "", ""])
    f = FULL.get("Maths" if "Maths" in p[0] or p[0] in ("Pure", "Applied") else p[0], {}).get(p[2].lower(), 100)
    top = max(vals, default=0)
    return f if top <= f else 100 if top <= 100 else 1000

def marks_img(label, vals, tags=()):
    part = (label.split(" · ") + ["", "", ""])
    im, dr = _tpl_bg("marks_bg.jpg")
    for x0, x1, t in ((148, 360, part[0]), (543, 755, part[1]), (947, 1180, part[2] or "Final")):
        _cover(im, dr, (x0, 208, x1, 230), t[:18], 19)
    full = full_of(label, vals)
    dr.rectangle((45, 334, 101, 701), fill=im.getpixel((40, 520)))
    for i in range(11): _txt(dr, (94, 689 - i * 34.3), f"{full * i / 10:g}", 22, INK, anchor="rm")
    _txt(dr, (640, 303), f"Full marks: {full}", 26, P)
    last = vals[-31:]
    _plot(dr, [(118 + i * 36.37, 689 - max(0, min(v, full)) / full * 343) for i, v in enumerate(last)], last, 17)
    dr.rectangle((106, 703, 1225, 757), fill=im.getpixel((1225, 747)))
    for i, g in enumerate(list(tags)[-31:]):
        t = Image.new("RGBA", (62, 18), (0, 0, 0, 0)); _txt(ImageDraw.Draw(t), (61, 9), g, 12, INK, anchor="rm")
        t = t.rotate(90, expand=True); im.paste(t, (int(118 + i * 36.37) - 9, 699), t)
    _txt(dr, (640, 805), f"Average {sum(vals) / max(len(vals), 1):.1f}  ·  Best {max(vals, default=0):g}  ·  Latest {(vals or [0])[-1]:g}  ·  {len(vals)} papers", 30, INK)
    return _tpl_jpg(im)

def bar10(v): return "▰" * round(v / 10) + "▱" * (10 - round(v / 10))

def marks_cap(label, vals):
    avg = sum(vals) / len(vals); d = vals[-1] - vals[-2] if len(vals) > 1 else 0; full = full_of(label, vals); pc = vals[-1] / full * 100
    mood = "🔥 සුපිරි!" if pc >= 75 else "💪 හොඳයි, තව ටිකක්!" if pc >= 55 else "🌱 නවතින්න එපා!"
    return (f"✦ 📘 {label} ✦\n━━━━━━━━━━━━━━\n🆕 අලුත්ම ➜ {vals[-1]:g} / {full}\n{bar10(pc)}  {pc:.0f}%\n\n🏆 හොඳම ➜ {max(vals):g}\n📊 Average ➜ {avg:.1f}\n"
            f"📝 Papers ➜ {len(vals)}\n{'📈' if d > 0 else '📉' if d < 0 else '➖'} වෙනස ➜ {d:+g}\n🎯 95% ට තව ➜ {max(0, full * 0.95 - vals[-1]):g}\n━━━━━━━━━━━━━━\n{mood}")

MK_START = {"Physics": {"DU Paper": [], "SR Paper": [], "Past Papers": []}, "Chemistry": {"CD Paper": [], "Past Papers": []},
            "Pure": {"RD Paper": [], "Aja Paper": [], "Past Papers": []}, "Applied": {"Aja Paper": [], "RD Paper": [], "Past Papers": []}}
MARK_HELP = ("✍️ Marks දාන්න:\n/mark physics past mcq=40 year=2026\n/mark chemistry cd 72\n/mark pure rd parta=60 partb=55\n"
             "/papers - paper නම්\n/addpaper physics Samitha")

def find_name(q, names):
    q = q.lower().replace("_", " ")
    hit = [n for n in names if n.lower() == q] or [n for n in names if n.lower().startswith(q)]
    return hit[0] if len(hit) == 1 else None

async def cmd_mark(update, ctx):
    uid, D = await ctx_data(update); say = update.effective_message.reply_text
    if uid not in OWNERS: return
    data = D.get(MK) or json.loads(json.dumps(MK_START)); args = ctx.args or []
    subj = find_name(args[0], data) if args else None
    paper = find_name(args[1], data[subj]) if subj and len(args) > 2 else None
    if not paper: return await say(MARK_HELP)
    rec = {"date": ds(today()), "final": ""}; got = []
    names = {"final": "final", "mcq": "mcq", "seq": "seq", "essay": "essay", "parta": "partA", "partb": "partB", "year": "year"}
    for a in args[2:]:
        k, _, v = a.rpartition("="); k = names.get((k or "final").lower())
        try: n = float(v)
        except ValueError: return await say(MARK_HELP)
        if not k or (k != "year" and not 0 <= n <= 1000): return await say(MARK_HELP)
        rec[k] = int(n) if k == "year" else n
        if k != "year": got.append(k)
    if not got: return await say(MARK_HELP)
    rows = data[subj][paper]; rec["round"] = str(len(rows) + 1); rec["name"] = f"{paper} {rec.get('year', len(rows) + 1)}"
    rows.append(rec); await db_put(uid, {MK: data})
    await say(f"✅ {subj} · {paper} save වුණා: " + ", ".join(f"{k} {rec[k]:g}" for k in got))

async def cmd_papers(update, ctx):
    uid, D = await ctx_data(update)
    if uid not in OWNERS: return
    await update.effective_message.reply_text("\n".join(f"📘 {s}: {', '.join(p)}" for s, p in (D.get(MK) or MK_START).items()))

async def cmd_addpaper(update, ctx):
    uid, D = await ctx_data(update)
    if uid not in OWNERS: return
    data = D.get(MK) or json.loads(json.dumps(MK_START)); a = ctx.args or []
    subj = find_name(a[0], data) if a else None; name = " ".join(a[1:]).strip()[:30]
    if not subj or not name: return await update.effective_message.reply_text(MARK_HELP)
    data[subj].setdefault(name, []); await db_put(uid, {MK: data})
    await update.effective_message.reply_text(f"✅ {subj} · {name}")

def month_buttons():
    from telegram import InlineKeyboardButton as B, InlineKeyboardMarkup as K
    d = today().replace(day=1); out = []
    for _ in range(12):
        out.append(B(d.strftime("%Y %b"), callback_data="mm:" + ds(d)[:7])); d = (d - timedelta(1)).replace(day=1)
    return K([out[i:i + 3] for i in range(0, 12, 3)])

async def cmd_months(update, ctx):
    uid, D = await ctx_data(update)
    if uid in OWNERS: await update.effective_message.reply_text("📅 මාසේ තෝරන්න", reply_markup=month_buttons())

async def on_month(update, ctx):
    q = update.callback_query; await q.answer()
    uid, D = await ctx_data(update); ym = q.data[3:]
    if uid in OWNERS: await q.message.reply_photo(month_img(D, ym), caption=month_text(D, ym))

async def cmd_chart(update, ctx):
    uid, D = await ctx_data(update)
    if uid not in OWNERS: return
    q = " ".join(ctx.args).lower(); found = 0
    for subj, series in (D.get(MK) or {}).items():
        for paper, rows in series.items():
            vals = []
            for r in rows:
                try: vals.append(float(r["final"]))
                except Exception: pass
            if vals and q and q in f"{subj} {paper}".lower():
                await update.effective_message.reply_photo(marks_img(f"{subj} · {paper}", vals)); found += 1
    if not found: await update.effective_message.reply_text("උදා: /chart cd  හෝ  /chart physics")

# ============================================================ Z-score estimate
Z_SUBJ = ("Combined Maths", "Physics", "Chemistry")
# Fitted estimates from 2025 grade distributions (haritools.com). Not official DoE figures.
Z_DEF = {"Combined Maths": [45.4, 20.5], "Physics": [44.8, 18.9], "Chemistry": [46.5, 20.1]}

def z_mark(D, subj, year):
    def last(key):
        rows = [r for r in ((D.get(MK) or {}).get(key) or {}).get("Past Papers", []) if str(r.get("year")) == year or year in str(r.get("name", ""))]
        v = nums(rows, "final"); return v[-1] if v else None
    if subj == "Combined Maths":
        a, b = last("Pure"), last("Applied"); return None if a is None or b is None else (a + b) / 2
    return last(subj)

def z_messages(D, z, year):
    zs, out = [], {}
    for s in Z_SUBJ:
        x, st = z_mark(D, s, year), z["stats"].get(f"{s}|{year}") or Z_DEF[s]
        st = st if st and len(st) == 2 and st[0] is not None and st[1] else None
        v = (x - st[0]) / st[1] if x is not None and st else None; zs.append(v)
        why = "marks නෑ" if x is None else "mean / SD නෑ (/zstat)"
        out[s] = f"📘 {s} · {year}\n━━━━━━━━━━━━\n" + (f"📝 Mark: {x:g}\n📊 Mean {st[0]:g} · SD {st[1]:g}\n🎯 Z ≈ {v:.4f}\n⚠️ ESTIMATE (default = 2025 fitted, official නෙවෙයි)" if v is not None else f"⏳ ගණන් කරන්න බෑ: {why}")
    total = sum(zs) / 3 if all(v is not None for v in zs) else None
    off = z.get("official"); use = off if off is not None else total
    lines = [f"🏁 Final Z · {year}", "━━━━━━━━━━━━", f"🧮 Estimate: {total:.4f}" if total is not None else "🧮 Estimate: විෂය 3ම සම්පූර්ණ නෑ", f"🪪 Official (ඔයා දැම්ම): {off:.4f}" if off is not None else "🪪 Official: /z 1.2345", "", "🎓 Badulla cut-off 2025/2026 (පසුගිය වසරේ):"]
    with open(os.path.join(HERE, "static", "z", "data", "cutoffs.json"), encoding="utf-8") as f: cut = json.load(f)
    i = cut["districts"].index("Badulla")
    for course, uni, short in (("ARTIFICIAL INTELLIGENCE", "University of Moratuwa", "Moratuwa AI"), ("ENGINEERING", "University of Moratuwa", "Moratuwa Eng"), ("ENGINEERING", "University of Peradeniya", "Pera Eng"), ("INFORMATION TECHNOLOGY (IT)", "University of Moratuwa", "Moratuwa IT")):
        c = next(r[3][i] for r in cut["rows"] if r[0] == course and r[1] == uni)
        lines.append(f"• {short}: {c:.4f}" + ("" if use is None else f" ({use - c:+.4f}) {'✅' if use >= c else '🔻'}"))
    out["final"] = "\n".join(lines) + "\n\nℹ️ Admission guarantee එකක් නෙවෙයි."
    return out

ICON = {"Physics": "⚛️", "Chemistry": "🧪", "Pure": "📐", "Applied": "⚙️"}

def history(rows):
    out = []
    for n, r in list(enumerate(rows, 1))[-8:]:
        p = [f"{k.upper()} {r[k]}" for k in ("final", "mcq", "seq", "essay", "partA", "partB") if str(r.get(k, "")) not in ("", "None")]
        if p: out.append(f"• {tag(r, n)} {r.get('date', '')}: " + " · ".join(p))
    return "\n\n🗂 අන්තිම papers\n" + "\n".join(out) if out else ""

def year_table(D, stats, subj):
    keys = ("Pure", "Applied") if subj == "Combined Maths" else (subj,)
    years = sorted({str(r.get("year")) for k in keys for r in ((D.get(MK) or {}).get(k) or {}).get("Past Papers", []) if r.get("year")})
    out = []
    for y in years:
        x, st = z_mark(D, subj, y), stats.get(f"{subj}|{y}") or Z_DEF[subj]
        if x is not None: out.append(f"• {y}: {x:g}" + (f" → Z {(x - st[0]) / st[1]:.4f}" if st and st[0] is not None and st[1] else " (mean/SD නෑ)"))
    return "\n\n📅 අවුරුදු අනුව\n" + "\n".join(out) if out else ""

def class_z(D, stats):
    out, every = {}, []
    for label, keys in (("Combined Maths", ("Pure", "Applied")), ("Physics", ("Physics",)), ("Chemistry", ("Chemistry",))):
        lines, zs = [f"🏫 {label} · Class Paper Z", "━━━━━━━━━━━━"], []
        for k in keys:
            for paper, rows in ((D.get(MK) or {}).get(k) or {}).items():
                v = nums(rows, "final")
                if paper == "Past Papers" or not v: continue
                st = stats.get(f"C|{k}|{paper}") or Z_DEF["Combined Maths" if k in ("Pure", "Applied") else k]
                if st and st[0] is not None and st[1]:
                    zs.append((v[-1] - st[0]) / st[1]); lines.append(f"{ICON[k]} {paper}: {v[-1]:g} → Z {zs[-1]:.4f}")
                else: lines.append(f"{ICON[k]} {paper}: {v[-1]:g} (mean/SD නෑ)")
        if zs: every.append(sum(zs) / len(zs)); lines.append(f"\n📊 විෂය average Z: {every[-1]:.4f}")
        out[label] = "\n".join(lines) if len(lines) > 2 else "\n".join(lines + ["⏳ class paper marks නෑ"])
    out["final"] = "🏁 Class Papers · Final Z\n━━━━━━━━━━━━\n" + (f"🧮 {sum(every) / 3:.4f} (estimate)" if len(every) == 3 else "⏳ විෂය 3ටම mean/SD සහ marks ඕන\n/zclass physics samitha MEAN SD")
    return out

def yr(r):
    m = re.search(r"(?:19|20)\d\d", f"{r.get('year') or ''} {r.get('name') or ''}")
    return m.group(0) if m else ""

def z_rounds(D, stats):
    R = {}
    for k, series in (D.get(MK) or {}).items():
        for n, r in enumerate(series.get("Past Papers", []), 1):
            v, y = nums([r], "final"), yr(r)
            if v and y: R.setdefault(str(r.get("round") or 1), {}).setdefault(y, {})[k] = v[0]
    out = {}
    for rd, years in sorted(R.items()):
        lines = ["✨ ━━━━━━━━━━━ ✨", f"   🎯 PAST PAPER Z · ROUND {rd}", "✨ ━━━━━━━━━━━ ✨"]
        for y, m in sorted(years.items()):
            if "Pure" in m and "Applied" in m: m["Combined Maths"] = (m["Pure"] + m["Applied"]) / 2
            zs = []; lines += ["", f"📅 {y}", "──────────────"]
            for subj, ic in zip(Z_SUBJ, ("📐", "⚛️", "🧪")):
                if subj not in m: lines.append(f"{ic} {subj} ➜ marks නෑ"); continue
                mean, sd = stats.get(f"{subj}|{y}") or Z_DEF[subj]
                if mean is None or not sd: mean, sd = Z_DEF[subj]
                zs.append((m[subj] - mean) / sd); lines.append(f"{ic} {subj}: {m[subj]:g} ➜ Z {zs[-1]:.4f}")
            lines.append(f"🏁 Final Z ➜ {sum(zs) / 3:.4f}" if len(zs) == 3 else "🏁 විෂය 3ම දැම්මම Final Z එනවා")
        out[f"R{rd}-final"] = "\n".join(lines + ["", "⚠️ estimate"])[:4000]
    official = (D.get("zcalc") or {}).get("official"); latest = None; miss = {}
    for y in sorted({y for years in R.values() for y in years}):
        m = {}
        for rd in sorted(R, key=lambda x: (len(x), x)): m.update(R[rd].get(y, {}))
        if "Pure" in m and "Applied" in m: m["Combined Maths"] = (m["Pure"] + m["Applied"]) / 2
        miss[y] = [x for x in Z_SUBJ if x not in m]
        if not miss[y]:
            zz = [(m[x] - (stats.get(f"{x}|{y}") or Z_DEF[x])[0]) / (stats.get(f"{x}|{y}") or Z_DEF[x])[1] for x in Z_SUBJ]
            latest = (y, sum(zz) / 3)
    z = official if official is not None else latest[1] if latest else None
    lines = ["✨ ━━━━━━━━━━━ ✨", "   🎓 FINAL Z + COURSES", "✨ ━━━━━━━━━━━ ✨", ""]
    if z is None:
        lines += ["⏳ එක අවුරුද්දක විෂය 3ම ඕන:"] + [f"📅 {y} ➜ අඩු: {', '.join(v)}" for y, v in miss.items()]
    else:
        lines += [f"🏁 Z ➜ {z:.4f}" + (" (official)" if official is not None else f" ({latest[0]} estimate)"), "", "📍 Badulla · 2025/2026 cut-off", "──────────────"]
        with open(os.path.join(HERE, "static", "z", "data", "cutoffs.json"), encoding="utf-8") as f: cut = json.load(f)
        i = cut["districts"].index("Badulla")
        rows = [(r[3][i], r[0].title()[:30], r[1].replace("University of ", "")[:18]) for r in cut["rows"] if r[3][i] is not None and re.search("ENGINEERING|COMPUTER|INFORMATION|ARTIFICIAL|PHYSICAL SCIENCE|APPLIED SCIENCE|DATA SC|ELECTRONIC|SURVEY|QUANTITY|SOFTWARE|STATISTIC|MATHEMAT|TRANSPORT", r[0]) and not re.search("ARTS|BIO|ENGINEERING TECHNOLOGY", r[0])]
        ok = sorted((x for x in rows if x[0] <= z), reverse=True)
        lines += [f"✅ Cut-off එකට ඉහළ Maths courses {len(ok)}ක් (උඩම 12)"] + [f"• {n} · {u} ({c:.2f})" for c, n, u in ok[:12]]
        lines += ["", "🎯 ළඟම ඊළඟ ඉලක්ක"] + [f"• {n} · {u} (+{c - z:.2f})" for c, n, u in sorted(x for x in rows if x[0] > z)[:5]]
        lines += ["", "⚠️ Guarantee එකක් නෙවෙයි. Aptitude test සහ subject අවශ්‍යතා බලන්න."]
    out["ALL-final"] = "\n".join(lines)[:4000]
    return out or {"R1-final": "🎯 PAST PAPER Z · ROUND 1\n\n⏳ තාම marks නෑ"}

def z_series(D, stats, past):
    M = D.get(MK) or {}; out = {}
    for label, keys in (("Combined Maths", ("Pure", "Applied")), ("Physics", ("Physics",)), ("Chemistry", ("Chemistry",))):
        pts = []
        if past:
            got = {}
            for k in keys:
                for r in (M.get(k) or {}).get("Past Papers", []):
                    v = nums([r], "final")
                    if v and yr(r): got.setdefault((yr(r), int(r.get("round") or 1)), {})[k] = v[0]
            for (y, rd), m in sorted(got.items()):
                if len(m) < len(keys): continue
                st = stats.get(f"{label}|{y}")
                if not st or st[0] is None or not st[1]: st = Z_DEF[label]
                pts.append((f"{y} R{rd}", (sum(m.values()) / len(m) - st[0]) / st[1]))
        else:
            for k in keys:
                for paper, rows in (M.get(k) or {}).items():
                    if paper == "Past Papers": continue
                    st = stats.get(f"C|{k}|{paper}")
                    if not st or st[0] is None or not st[1]: st = Z_DEF[label]
                    pts += [(tag(r, n), (nums([r], "final")[0] - st[0]) / st[1]) for n, r in enumerate(rows, 1) if nums([r], "final")]
        out[label] = pts
    return out

def z_img(title, pts):
    subj = title.split(" · ")[0]; kind = "Past Papers" if "Past" in title else "Class Papers"
    foot = f"Latest Z {pts[-1][1]:.3f}  ·  Best {max(z for _, z in pts):.3f}" if pts else "Final marks දැම්මම එනවා"
    return tpl_chart((subj, kind, "Z-Score"), [z for _, z in pts], -2, 3, foot, [n for n, _ in pts])

async def z_charts(bot, uid):
    from telegram import InputMediaPhoto
    D = await db_load(uid); st = D.get("_zc") or {}; stats = (D.get("zcalc") or {}).get("stats", {})
    for past, key, title in ((True, "past", "📉 Z CHART · Past Papers"), (False, "class", "📉 Z CHART · Class Papers")):
        try:
            if key not in st:
                st[key] = {"t": (await bot.create_forum_topic(MARKS_GROUP, title)).message_thread_id}; await _db_put(uid, {"_zc": st})
            for label, pts in z_series(D, stats, past).items():
                sig = "v2" + str([(n, round(z, 3)) for n, z in pts]); had = st[key].get(label)
                if had and had[1] == sig: continue
                name = f"{label} · {'Past' if past else 'Class'} Z"
                cap = f"📉 <b>{name}</b>\n\n" + ("\n".join(f"• {n}  ➜  <b>{z:.3f}</b>" for n, z in pts[-8:]) or "⏳ Final marks දැම්මම එනවා") + "\n\n<i>estimate</i>"
                if had: await bot.edit_message_media(InputMediaPhoto(z_img(name, pts), caption=cap, parse_mode="HTML"), chat_id=MARKS_GROUP, message_id=had[0])
                else: had = [(await bot.send_photo(MARKS_GROUP, z_img(name, pts), caption=cap, parse_mode="HTML", message_thread_id=st[key]["t"])).message_id]
                st[key][label] = [had[0], sig]; await _db_put(uid, {"_zc": st})
        except Exception as e:
            log.warning("z chart: %s", e)
            if "not found" in str(e).lower(): st.pop(key, None); await _db_put(uid, {"_zc": st})

async def sync_z(bot, uid, year=None):
    D = await db_load(uid); z = D.get("_z") or {}; data = D.get("zcalc") or {}
    ys = [str(r.get("year")) for p in (D.get(MK) or {}).values() for r in p.get("Past Papers", []) if r.get("year")]
    year = str(year or max(ys, default=today().year))
    merged = {"stats": {**z.get("stats", {}), **data.get("stats", {})}, "official": data.get("official", z.get("official"))}
    box = z.setdefault(f"z{MARKS_GROUP}", {"m": {}})
    past = z_rounds(D, merged["stats"])
    for tk, mk, title, msgs, pre in (("t", "m", "🎯 Past Paper Z", past, ""), ("ct", "c", "🏫 Class Paper Z", class_z(D, merged["stats"]), "")):
        if tk not in box:
            box[tk] = (await bot.create_forum_topic(MARKS_GROUP, title)).message_thread_id
            await _db_put(uid, {"_z": z})
        for name, text in msgs.items():
            await upsert_text(bot, box.setdefault(mk, {}), pre + name, MARKS_GROUP, box[tk], text[:4000])
            await _db_put(uid, {"_z": z})
    await z_charts(bot, uid)

async def cmd_zclass(update, ctx):
    uid, D = await ctx_data(update)
    if uid not in OWNERS or not MARKS_GROUP: return
    data = D.get(MK) or MK_START
    try:
        s, p, mean, sd = ctx.args; subj = find_name(s, data); paper = find_name(p, data[subj])
        mean, sd = float(mean), float(sd); assert paper and 0 <= mean <= 100 and 0 < sd <= 100
    except Exception: return await update.effective_message.reply_text("උදා: /zclass physics samitha MEAN SD")
    await z_save(update, ctx, lambda z: z["stats"].update({f"C|{subj}|{paper}": [mean, sd]}))

async def z_save(update, ctx, change, year=None):
    uid, D = await ctx_data(update)
    z = D.get("zcalc") or {}; z.setdefault("stats", {}); change(z)
    if year: z["year"] = year
    await _db_put(uid, {"zcalc": z})
    try:
        await sync_z(ctx.bot, uid, year); await update.effective_message.reply_text("✅ 🎯 Z-Score topic එක update වුණා")
    except Exception as e:
        log.exception(e); await update.effective_message.reply_text(f"⚠️ {e}")

async def cmd_zstat(update, ctx):
    uid, _ = await ctx_data(update)
    if uid not in OWNERS or not MARKS_GROUP: return
    try:
        s, year, mean, sd = ctx.args; subj = next(n for n in Z_SUBJ if n.lower().startswith(s.lower()) or (s.lower().startswith("math") and n.startswith("Combined")))
        mean, sd, _y = float(mean), float(sd), int(year); assert 0 <= mean <= 100 and 0 < sd <= 100
    except Exception: return await update.effective_message.reply_text("උදා: /zstat physics 2024 45.5 15.2  (subject year mean SD)")
    await z_save(update, ctx, lambda z: z["stats"].update({f"{subj}|{year}": [mean, sd]}), year)

async def cmd_z(update, ctx):
    uid, _ = await ctx_data(update)
    if uid not in OWNERS or not MARKS_GROUP: return
    try:
        v = float(ctx.args[0]) if ctx.args else None; assert v is None or -5 < v < 5
    except Exception: return await update.effective_message.reply_text("උදා: /z 1.5432")
    await z_save(update, ctx, lambda z: v is not None and z.update(official=v))

async def cmd_resetmarks(update, ctx):
    uid, _ = await ctx_data(update)
    if uid not in OWNERS: return
    await _db_put(uid, {f"_an5{MARKS_GROUP}": {}, f"_an3{MARKS_GROUP}": {}, f"_ana{MARKS_GROUP}": {}})
    await _db_put(uid, {"_idx": {}, "_boards": {}, "_lk": 0, "_zc": {}, "_mp": {}})
    z = (await db_load(uid)).get("_z")
    if z: z.pop(f"z{MARKS_GROUP}", None); await _db_put(uid, {"_z": z})
    await update.effective_message.reply_text("♻️ Reset වුණා. Marks group එකේ පරණ topics delete කරලා /analyse යවන්න.")

NEW_CMDS = [("rise", "💎 Rebuild"), ("do", "🤖 AI: කළ දේ කියන්න"), ("disc", "🛡 Discipline"), ("urge", "🌊 Urge"), ("slip", "↩️ Slip"), ("v", "📂 Study Vault"), ("setup", "📂 Topics ඔක්කොම හදන්න"), ("mistake", "❌ වැරැද්දක් ලියන්න"), ("formula", "📖 Formula"), ("doubt", "❓ Doubt"), ("wgoal", "🎯 සතියේ goal"), ("win", "🌟 Small win"), ("sleep", "😴 නින්ද"), ("plan", "🌅 හෙට plan"),
            ("analyse", "📈 Marks charts"), ("z", "🎯 Z-Score"), ("zstat", "Mean / SD දාන්න"), ("zclass", "Class paper mean / SD"), ("mark", "✍️ Marks දාන්න"),
            ("papers", "📝 Paper නම්"), ("addpaper", "➕ අලුත් paper"), ("chart", "Paper chart"), ("months", "📅 මාස charts"),
            ("month", "📊 Progress"), ("day", "📤 අද report"), ("resetmarks", "♻️ Marks reset")]

def refresh_kb():
    from telegram import InlineKeyboardButton as Bt, InlineKeyboardMarkup as K
    return K([[Bt("🔄 Refresh", callback_data="x:refresh")]])

async def cmd_refresh(update, ctx):
    uid, D = await ctx_data(update); say = update.effective_message.reply_text
    if uid not in OWNERS or not GROUP: return
    st = D.get("_prog") or {}
    for k in ("week", "month"):
        if st.get(k): st[k][2] = None
    if st.get("album"): st["album"]["sig"] = []
    await _db_put(uid, {"_prog": st})
    try: await post_progress(ctx.bot, uid)
    except Exception as e: return await say(f"⚠️ {e}")
    D = await db_load(uid)
    await say(f"🔄 Update වුණා\nCloud එකේ මේ සතියේ පැය ➜ {sum(study_on(D, d) for d in week_hours()):.1f}h")

async def repair_group(bot, uid):
    """Probe every saved comeback-group topic with a silent message and forget the deleted ones."""
    async def dead(tid):
        try: m = await bot.send_message(GROUP, "·", message_thread_id=tid, disable_notification=True)
        except Exception as e: return "thread not found" in str(e).lower()
        await bot.delete_message(GROUP, m.message_id); return False
    D = await db_load(uid); patch = {}; topics = D.get("_topics") or {}
    for n in list(topics):
        if await dead(topics[n]): topics.pop(n); patch["_topics"] = topics
    if (D.get("_prog") or {}).get("t") and await dead(D["_prog"]["t"]): patch["_prog"] = {}
    key = "_topic_" + ds(today())[:7]
    if D.get(key) and await dead(D[key]): patch[key] = 0
    if patch: await _db_put(uid, patch)

async def on_extra(update, ctx):
    q = update.callback_query; await q.answer(); c = q.data[2:]; ctx.args = []
    if c == "markhelp": await q.message.reply_text(MARK_HELP + "\n\n🎯 /zstat physics 2024 MEAN SD\n/z OFFICIAL_Z")
    else: await {"refresh": cmd_refresh, "analyse": cmd_analyse, "z": cmd_z, "months": cmd_months, "month": cmd_month, "papers": cmd_papers, "day": cmd_day}[c](update, ctx)
    from telegram.ext import ApplicationHandlerStop
    raise ApplicationHandlerStop

async def group_topic(bot, uid, title):
    t = (await db_load(uid)).get("_topics") or {}
    if title not in t:
        t[title] = (await bot.create_forum_topic(GROUP, title)).message_thread_id
        await _db_put(uid, {"_topics": t})
    return t[title]

async def post_achievements(bot, uid, items):
    sent = (await db_load(uid)).get("_ach_sent") or []
    for a in items:
        k = f"{a.get('d')}|{a.get('t')}"
        if k in sent: continue
        await bot.send_message(GROUP, f"🎉 ━━━━━━━━━━━━ 🎉\n     🏆 ACHIEVEMENT\n🎉 ━━━━━━━━━━━━ 🎉\n\n{a.get('e', '🏅')}  {a.get('t')}\n\n📅  {a.get('d')}\n\n🔥  සුපිරි! දිගටම යමු 🚀", message_thread_id=await group_topic(bot, uid, "🏆 Achievements"))
        sent.append(k); await _db_put(uid, {"_ach_sent": sent})
        await cheer(bot, uid, GROUP, await group_topic(bot, uid, "🏆 Achievements"))

async def post_checkin(bot, uid, D, day=None):
    day = day or ds(today()); done = (D.get("hlog") or {}).get(day) or []; hs = habs(D)
    n = sum(h[0] in done for h in hs); pct = round(n / max(len(hs), 1) * 100)
    text = (f"✨ ━━━━━━━━━━━ ✨\n   ✅ DAILY CHECK-IN\n   📅 {day}\n✨ ━━━━━━━━━━━ ✨\n\n" + "\n".join(f"{'✅' if h[0] in done else '⬜'}  {h[1]}" for h in hs)
            + f"\n\n{bar10(pct)}  {pct}%\n🎯 {n}/{len(hs)}  {'🔥 සුපිරි!' if pct >= 80 else '💪 හෙට තව හොඳට!'}")[:4000]
    h = study_on(D, date.fromisoformat(day))
    text += f"\n\n📖 Study: {h:.1f}h / 15h\n{bar10(min(100, round(h / 15 * 100)))}\n🔥 Streak: {streak(D)} days"
    st = (await db_load(uid)).get("_checkin") or {}
    await upsert_text(bot, st, day, GROUP, await group_topic(bot, uid, "✅ Daily Check-in"), text)
    await _db_put(uid, {"_checkin": st})
    life = int(os.environ.get("LIFE_GROUP_ID", "0") or 0)
    if life:
        try:
            ls = (await db_load(uid)).get("_lifecheck") or {}
            await upsert_text(bot, ls, day, life, None, text); await _db_put(uid, {"_lifecheck": ls})
        except Exception as e: log.warning("life group: %s", e)

BOOK = {"mistake": "❌ Mistake Book", "formula": "📖 Formula Bank", "doubt": "❓ Doubts", "wgoal": "🎯 Weekly Goals",
        "win": "🌟 Small Wins", "sleep": "😴 Sleep & Health", "plan": "🌅 Tomorrow Plan"}

STUDY_BOOK = ("mistake", "formula", "doubt", "wgoal", "plan")

async def vault_topic(bot, uid, key):
    have = (await db_load(uid)).get("_vault") or {}; k = "b_" + key
    if k not in have:
        have[k] = (await bot.create_forum_topic(VAULT_GROUP, BOOK[key])).message_thread_id; await _db_put(uid, {"_vault": have})
    return have[k]

async def post_book(bot, uid, items):
    sent = (await db_load(uid)).get("_book_sent") or []
    for a in items:
        if a.get("id") in sent or a.get("k") not in BOOK: continue
        t = BOOK[a["k"]]
        await bot.send_message(GROUP, f"✨ ━━━━━━━━━━━━ ✨\n     {t}\n✨ ━━━━━━━━━━━━ ✨\n\n📝  {a.get('t')}\n\n📅  {a.get('d')}\n\n💪  එක පියවරක් ඉස්සරහට! 🚀"[:4000], message_thread_id=await group_topic(bot, uid, t)) if not (VAULT_GROUP and a["k"] in STUDY_BOOK) else await bot.send_message(VAULT_GROUP, f"✨ {t} ✨\n━━━━━━━━━━━━━━\n\n📝  {a.get('t')}\n\n📅  {a.get('d')}"[:4000], message_thread_id=await vault_topic(bot, uid, a["k"]))
        sent.append(a.get("id")); await _db_put(uid, {"_book_sent": sent[-500:]})

async def cmd_setup(update, ctx):
    uid, D = await ctx_data(update); m = update.effective_message
    if uid not in OWNERS or not GROUP: return
    try:
        await prune(ctx.bot, uid)
        have = dict((await db_load(uid)).get("_topics") or {}); made = 0
        for title in [*BOOK.values(), "🏆 Achievements", "✅ Daily Check-in"]:
            if title in have: continue
            tid = await group_topic(ctx.bot, uid, title); made += 1
            await ctx.bot.send_message(GROUP, f"✦ {title} ✦\n━━━━━━━━━━━━━━\n📥 මෙතනට photo හෝ සටහන් දාන්න.", message_thread_id=tid)
        await month_topic(ctx.bot, uid); await post_progress(ctx.bot, uid); await group_index(ctx.bot, uid, GROUP, comeback_items)
        await m.reply_text(f"✅ අලුත් topics {made}ක් හැදුවා. Marks group එකේ ඒවාට /analyse යවන්න.")
    except Exception as e:
        log.exception(e)
        if "thread not found" in str(e).lower() and not ctx.args:
            await repair_group(ctx.bot, uid); ctx.args = ["again"]
            return await cmd_setup(update, ctx)
        await m.reply_text(f"⚠️ {e}\nවිනාඩියකින් ආයෙ /setup යවන්න.")

async def cmd_book(update, ctx):
    uid, D = await ctx_data(update); m = update.effective_message
    if uid not in OWNERS or not GROUP: return
    k = m.text.split()[0][1:].split("@")[0]; text = " ".join(ctx.args)
    if not text: return await m.reply_text(f"✍️ /{k} ඔයාගේ සටහන")
    items = (D.get("book") or []) + [{"id": f"{m.chat_id}-{m.message_id}", "k": k, "t": text[:800], "d": ds(today())}]
    await db_put(uid, {"book": items}); await m.reply_text(f"✅ {BOOK[k]} එකට දැම්මා")

async def boards(bot, uid):
    D = await db_load(uid); st = D.get("_boards") or {}
    best, weak = ["✦ 🏆 Best Marks ✦", "━━━━━━━━━━━━━━"], ["✦ 📉 Weak Areas ✦", "━━━━━━━━━━━━━━"]; lows = []
    for subj, series in (D.get(MK) or {}).items():
        for paper, rows in series.items():
            v = nums(rows, "final")
            if v: best.append(f"{ICON.get(subj, '📘')} {subj} · {paper} ➜ {max(v):g}")
            for p in ("final", "mcq", "seq", "essay", "partA", "partB"):
                x = nums(rows, p)
                if x: lows.append((sum(x) / len(x), f"{ICON.get(subj, '📘')} {subj} · {paper} · {p.upper()}"))
    weak += [f"🔸 {n} ➜ avg {a:.1f}" for a, n in sorted(lows)[:6]] + ["", "💪 මේ සතියේ මේවාට මුල් තැන!"]
    for title, lines in (("🏆 Best Marks", best), ("📉 Weak Areas", weak)):
        k = f"{MARKS_GROUP}{title}"
        if k not in st:
            st[k] = (await bot.create_forum_topic(MARKS_GROUP, title)).message_thread_id; await _db_put(uid, {"_boards": st})
        await upsert_text(bot, st.setdefault("m", {}), k + "final", MARKS_GROUP, st[k], "\n".join(lines)[:4000]); await _db_put(uid, {"_boards": st})

# ---------- deleted topics, paper progress, daily check-in
async def alive(bot, chat, tid):
    try: await bot.edit_forum_topic(chat, tid)
    except Exception as e: return not any(x in str(e).lower() for x in ("not found", "topic_id_invalid", "topic_deleted"))
    return True

async def prune(bot, uid):
    """Forget topics that were deleted in Telegram so they get created again."""
    D = await db_load(uid); patch = {}
    async def dead(chat, tid): return tid and not await alive(bot, chat, tid)
    for key, v in D.items():
        if key == f"_an5{MARKS_GROUP}" and v:
            gone = [n for n, t in v.get("t", {}).items() if await dead(MARKS_GROUP, t)]
            for n in gone:
                v["t"].pop(n)
                for lab in [x for x in v.get("m", {}) if lab_in(x, n)]: v["m"].pop(lab)
            if gone: patch[key] = v
        elif key == "_topics" and v:
            for n in [n for n, t in v.items() if await dead(GROUP, t)]: v.pop(n); patch[key] = v
        elif key.startswith("_topic_") and await dead(GROUP, v): patch[key] = 0
        elif key == "_boards" and v:
            for n in [n for n, t in v.items() if n != "m" and await dead(MARKS_GROUP, t)]: v.pop(n); v.pop("m", None); patch[key] = v
        elif key in ("_idx", "_mp") and v and await dead(MARKS_GROUP, v.get("t")): patch[key] = {}
        elif key == "_prog" and v and await dead(GROUP, v.get("t")): patch[key] = {}
        elif key == "_z" and v:
            box = v.get(f"z{MARKS_GROUP}") or {}
            for tk, mk in (("t", "m"), ("ct", "c")):
                if await dead(MARKS_GROUP, box.get(tk)): box.pop(tk); box.pop(mk, None); patch[key] = v
    if patch: await _db_put(uid, patch)

def lab_in(label, topic):
    subj, paper = (label.split(" · ") + [""])[:2]
    if paper == "Past Papers": return topic.endswith("Past Papers") and ("Maths" if "Maths" in subj else subj) in topic
    return topic.endswith(f"{subj} {paper}")

def progress_text(D, keys, title, past):
    lines = [f"✨ ━━━━━━━━━━━ ✨", f"   📈 {title}", "✨ ━━━━━━━━━━━ ✨"]; found = False
    for k in keys:
        for paper, rows in ((D.get(MK) or {}).get(k) or {}).items():
            if (paper == "Past Papers") != past or not nums(rows, "final"): continue
            found = True; prev = None; months = {}
            lines += ["", f"{ICON.get(k, '📘')} {SUBJ.get(k, k)}" + ("" if past else f" · {paper}"), "──────────────"]
            for n, r in list(enumerate(rows, 1))[-12:]:
                v = nums([r], "final")
                if not v: continue
                d = "" if prev is None else f"  {'🟢▲' if v[0] > prev else '🔴▼' if v[0] < prev else '⚪'} {v[0] - prev:+g}"; prev = v[0]
                lines.append(f"\n🗓  {r.get('year') or r.get('name') or n} R{r.get('round') or n} ➜ {v[0]:g}{d}")
                parts = [f"{p.upper()} {nums([r], p)[0]:g}" for p in ("mcq", "seq", "essay", "partA", "partB") if nums([r], p)]
                if parts: lines.append("      ▸ " + " · ".join(parts))
                if r.get("date"): months.setdefault(str(r["date"])[:7], []).append(v[0])
            if months: lines += ["", "📅 මාසෙන් මාසෙ"] + [f"   {m} ➜ {sum(x) / len(x):.1f}" for m, x in sorted(months.items())[-6:]]
            all_ = nums(rows, "final"); lines += ["", f"🏆 {max(all_):g}   📊 {sum(all_) / len(all_):.1f}   🚀 මුල ඉඳන් {all_[-1] - all_[0]:+g}"]
    return "\n".join(lines if found else lines + ["", "⏳ තාම marks නෑ"])[:4000]

async def sync_progress(bot, uid):
    D = await db_load(uid); st = D.get("_mp") or {}
    if "t" not in st:
        st = {"t": (await bot.create_forum_topic(MARKS_GROUP, "📈 PROGRESS")).message_thread_id}; await _db_put(uid, {"_mp": st})
    past_topics = (D.get(f"_an5{MARKS_GROUP}") or {}).get("t", {})
    for base, keys in (("Physics", ("Physics",)), ("Chemistry", ("Chemistry",)), ("Maths", ("Pure", "Applied"))):
        past = progress_text(D, keys, f"{base.upper()} · PAST PAPERS", True)
        targets = [(f"{base}past-final", st["t"], past), (f"{base}class-final", st["t"], progress_text(D, keys, f"{base.upper()} · CLASS PAPERS", False))]
        tid = past_topics.get(f"{base} Past Papers") if (D.get(f"_an5{MARKS_GROUP}") or {}).get("done") else None
        if tid: targets.append((f"{base}in{tid}-final", tid, past))
        for k, thread, text in targets:
            await upsert_text(bot, st.setdefault("m", {}), k, MARKS_GROUP, thread, text); await _db_put(uid, {"_mp": st})

async def sync_checkin(bot, uid):
    """Posts past days, and edits a posted day when the dashboard changes it."""
    D = await db_load(uid); st = D.get("_checkin") or {}; hl = D.get("hlog") or {}
    days = set(sorted(st)[-14:]) | {ds(today() - timedelta(n)) for n in (1, 2, 3) if hl.get(ds(today() - timedelta(n)))}
    for d in sorted(days): await post_checkin(bot, uid, D, d)

EX_WORDS = ("exercise", "plank", "run", "push", "workout", "gym", "දුව", "ව්‍යායාම")

def habit_card(hl, hid, name):
    """Summary message for one habit."""
    t = today(); got = {date.fromisoformat(d) for d, ids in hl.items() if hid in ids and d <= ds(t)}
    start = min(got) if got else t; done = len(got)
    span = (t - start).days + (1 if t in got else 0)
    missed = max(span - done, 0)
    d = t if t in got else t - timedelta(1); st = 0
    while d in got: st += 1; d -= timedelta(1)
    target = next((x for x in (21, 30, 60) if done < x), 60)
    mon = t - timedelta(t.weekday())
    box = [("✅" if mon + timedelta(i) in got else "☐") + " " + n for i, n in enumerate("Mon Tue Wed Thu Fri Sat Sun".split())]
    return (f"⚡ HABIT TRACKER\n\nHABIT: {name}\n\n🎯 GOAL: {name} හැමදාම කිරීම\n📅 START: {ds(start)}\n"
            f"🏁 TARGET: {target} Days\n🔥 STREAK: {st} Days\n\n📊 PROGRESS\n\n• Completed: {done}\n• Missed: {missed}\n"
            f"• Rate: {round(done * 100 / max(done + missed, 1))}%\n\n📆 DAILY CHECK-IN\n{'  '.join(box[:4])}\n{'  '.join(box[4:])}\n\n"
            "CONSISTENCY OVER PERFECTION.\n\nOMEGAVX | LIFE OS")

async def sync_habits(bot, uid):
    D = await db_load(uid); st = D.get("_habmsg") or {}; hl = D.get("hlog") or {}
    for hid, name in habs(D):
        title = "💪 Exercise" if any(w in name.lower() for w in EX_WORDS) else ("🔹 " + name)[:120]
        try:
            await upsert_text(bot, st, hid, GROUP, await group_topic(bot, uid, title), habit_card(hl, hid, name))
            await _db_put(uid, {"_habmsg": st})
        except Exception as e: log.warning("habit %s: %s", name, e)

VAULT_GROUP = int(os.environ.get("VAULT_GROUP_ID", "0") or 0)
VAULT = {"notes": "📒 Short Notes", "papers": "📄 Papers", "ms": "✅ Marking Schemes", "formula": "📐 Formula Sheets",
         "tute": "📚 Tutes", "link": "🔗 Links & Videos", "time": "🗓 Timetables", "star": "⭐ Important"}

async def cmd_vault(update, ctx):
    uid, D = await ctx_data(update); m = update.effective_message
    if uid not in OWNERS or m.chat.type != "private": return
    if not VAULT_GROUP: return await m.reply_text("⚠️ Vercel එකේ VAULT_GROUP_ID දාන්න")
    w = (m.caption or m.text or "").split()
    k = w[1].lower() if len(w) > 1 else ""; note = " ".join(w[2:])
    have = D.get("_vault") or {}
    async def topic_of(key):
        if key not in have:
            have[key] = (await ctx.bot.create_forum_topic(VAULT_GROUP, VAULT[key])).message_thread_id; await _db_put(uid, {"_vault": have})
        return have[key]
    try:
        if k not in VAULT:
            for key in VAULT: await topic_of(key)
            await group_index(ctx.bot, uid, VAULT_GROUP, lambda D: [(VAULT.get(k) or BOOK.get(k[2:], k), v) for k, v in (D.get("_vault") or {}).items()])
            return await m.reply_text("📂 Study Vault\nPhoto/PDF එකේ caption එකට:\n" + "\n".join(f"/v {a} නම  ➜ {b}" for a, b in VAULT.items()))
        cap = f"✨ {VAULT[k]} ✨\n━━━━━━━━━━━━━━\n📝 {note or '—'}\n📅 {ds(today())}"[:1000]
        if m.photo or m.document: await ctx.bot.copy_message(VAULT_GROUP, m.chat_id, m.message_id, caption=cap, message_thread_id=await topic_of(k))
        else: await ctx.bot.send_message(VAULT_GROUP, cap, message_thread_id=await topic_of(k))
        await m.reply_text(f"✅ {VAULT[k]} එකට දැම්මා")
    except Exception as e:
        log.exception(e)
        if "thread not found" in str(e).lower(): await _db_put(uid, {"_vault": {}})
        await m.reply_text(f"⚠️ {e}\nආයෙ යවන්න.")

async def group_index(bot, uid, chat, pick):
    D = await db_load(uid); key = f"_gidx_{chat}"; st = D.get(key) or {}
    base = "https://t.me/c/" + str(chat).removeprefix("-100")
    text = "\n".join(["🧭 <b>INDEX</b>", "━━━━━━━━━━━━━━", ""] + [f"▸  <a href='{base}/{t}'>{esc(n)}</a>\n" for n, t in pick(D) if t])[:4000]
    if "t" not in st:
        st["t"] = (await bot.create_forum_topic(chat, "🧭 INDEX")).message_thread_id; await _db_put(uid, {key: st})
    try:
        if st.get("m"): await bot.edit_message_text(text, chat_id=chat, message_id=st["m"], parse_mode="HTML")
        else:
            st["m"] = (await bot.send_message(chat, text, message_thread_id=st["t"], parse_mode="HTML")).message_id
            await _db_put(uid, {key: st}); await bot.pin_chat_message(chat, st["m"], disable_notification=True)
    except Exception as e:
        log.warning("index: %s", e)
        if "thread not found" in str(e).lower(): await _db_put(uid, {key: {}})

def comeback_items(D):
    months = [(f"📁 {k[7:]}", v) for k, v in sorted(D.items()) if k.startswith("_topic_")]
    return months + [("📊 Progress", (D.get("_prog") or {}).get("t"))] + list((D.get("_topics") or {}).items())

async def cheer(bot, uid, chat, thread=None):
    ids = (await db_load(uid)).get("_stickers") or []
    if not ids: return
    try: await bot.send_sticker(chat, ids[int(datetime.now().timestamp()) % len(ids)], message_thread_id=thread)
    except Exception as e: log.warning("sticker: %s", e)

async def on_sticker(update, ctx):
    uid, D = await ctx_data(update)
    if uid not in OWNERS: return
    f = update.effective_message.sticker.file_id; ids = [x for x in D.get("_stickers") or [] if x != f][-29:] + [f]
    await _db_put(uid, {"_stickers": ids}); await update.effective_message.reply_text(f"✅ Sticker save වුණා ({len(ids)}/30)\n🎉 /day සහ Achievements එක්ක යවනවා")

# ============================================================ AI agent + discipline group
DISC = int(os.environ.get("DISC_GROUP_ID", "0") or 0)
AGENT = """You turn a Sri Lankan A/L student's message (Sinhala/Singlish/English) into actions. Reply with ONLY a JSON array.
Allowed: {"a":"study","subject":"Physics|Chemistry|Pure|Applied","hours":2,"date":"YYYY-MM-DD","type":"SelfStudy|Classes"}
{"a":"habit","name":"<exactly one of HABITS>","date":"YYYY-MM-DD"}
{"a":"mark","subject":"Physics|Chemistry|Pure|Applied","paper":"<one of PAPERS>","year":2024,"round":1,"mcq":0,"seq":0,"essay":0,"partA":0,"partB":0,"final":0}
{"a":"note","kind":"mistake|formula|doubt|win|plan|wgoal","text":"..."}  {"a":"ach","text":"..."}
Include only what the message states; never invent a number or a subject. If it asks a question or states nothing to record, return []."""

async def agent(update, D, text):
    names = [h[1] for h in habs(D)]; papers = {k: list(v) for k, v in (D.get(MK) or MK_START).items()}
    raw = await llm(AGENT, [{"role": "user", "content": f"TODAY {ds(today())}\nHABITS {names}\nPAPERS {papers}\nMESSAGE {text}"}], None, 900)
    try: acts = json.loads(raw[raw.index("["):raw.rindex("]") + 1])
    except Exception: return False
    good, lines = [], []
    for x in acts[:15]:
        try:
            k = x["a"]; d = x.get("date") or ds(today()); datetime.strptime(d, "%Y-%m-%d")
            if d > ds(today()): continue
            if k == "study": assert x["subject"] in MK_START and 0 < float(x["hours"]) <= 18; lines.append(f"📚 {x['subject']} {x['hours']}h · {d}")
            elif k == "habit": assert x["name"] in names; lines.append(f"✅ {x['name']} · {d}")
            elif k == "mark":
                assert x["paper"] in papers[x["subject"]]; got = {p: float(x[p]) for p in ("mcq", "seq", "essay", "partA", "partB", "final") if x.get(p) not in (None, "", 0)}
                assert got and all(0 <= v <= 1000 for v in got.values()); lines.append(f"📈 {x['subject']} {x['paper']} {x.get('year', '')}: " + ", ".join(f"{p} {v:g}" for p, v in got.items()))
            elif k in ("note", "ach"): assert x["text"]; lines.append(("🏆 " if k == "ach" else "📝 ") + x["text"][:200])
            else: continue
            x["date"] = d; good.append(x)
        except Exception: continue
    if not good: return False
    from telegram import InlineKeyboardButton as Bt, InlineKeyboardMarkup as K
    uid = primary(); await _db_put(uid, {"_pending": good})
    await update.effective_message.reply_text("🤖 මෙහෙම save කරන්නද?\n\n" + "\n".join(lines), reply_markup=K([[Bt("✅ ඔව්", callback_data="y:1"), Bt("❌ නෑ", callback_data="y:0")]]))
    return True

async def apply_actions(uid, acts):
    D = await db_load(uid); patch = {}
    def get(key, default):
        if key not in patch: patch[key] = json.loads(json.dumps(D.get(key) or default))
        return patch[key]
    for n, x in enumerate(acts):
        k, d = x["a"], x["date"]; y, mo, day = map(int, d.split("-"))
        if k == "study":
            t = get(SK, {}).setdefault(f"{y}-{mo - 1}", {}).setdefault(str(day), {}).setdefault(x.get("type") if x.get("type") == "Classes" else "SelfStudy", {})
            t[x["subject"]] = float(t.get(x["subject"], 0) or 0) + float(x["hours"])
        elif k == "habit":
            log_ = get("hlog", {}); hid = next(h[0] for h in habs(D) if h[1] == x["name"]); log_[d] = list(dict.fromkeys(log_.get(d, []) + [hid]))
        elif k == "mark":
            rows = get(MK, MK_START)[x["subject"]][x["paper"]]
            rec = {p: x[p] for p in ("mcq", "seq", "essay", "partA", "partB", "final") if x.get(p) not in (None, "", 0)}
            rec.update(final=rec.get("final", ""), date=d, round=str(x.get("round") or 1), name=str(x.get("year") or x["paper"]))
            if x.get("year"): rec["year"] = int(x["year"])
            rows.append(rec)
        elif k == "note": get("book", []).append({"id": f"ai{datetime.now().timestamp()}-{n}", "k": x.get("kind") if x.get("kind") in BOOK else "win", "t": x["text"][:800], "d": d})
        elif k == "ach": get("ach", []).append({"e": "🏅", "t": x["text"][:200], "d": d})
    for key, val in patch.items(): await db_put(uid, {key: val})

async def on_confirm(update, ctx):
    q = update.callback_query; await q.answer(); uid, D = await ctx_data(update)
    if uid in OWNERS:
        acts = D.get("_pending") or []; await _db_put(uid, {"_pending": []})  # a second tap does nothing
        if q.data == "y:1" and acts: await apply_actions(uid, acts)
        await q.edit_message_text(("✅ Save වුණා" if q.data == "y:1" and acts else "❌ Save කළේ නෑ") + "\n\n" + q.message.text.partition("\n\n")[2])
    from telegram.ext import ApplicationHandlerStop
    raise ApplicationHandlerStop

async def cmd_do(update, ctx):
    uid, D = await ctx_data(update); m = update.effective_message
    if uid not in OWNERS or m.chat.type != "private": return
    if not ai_on(): return await m.reply_text("⚠️ Vercel එකේ GEMINI_API_KEY දාන්න")
    if not ctx.args or not await agent(update, D, " ".join(ctx.args)):
        await m.reply_text("උදා: /do අද physics පැය 3ක් self study කළා, cold shower ගත්තා")

# ---------- discipline
DT = {"plan": "🎯 Today Plan", "quit": "🚫 Bad Habits", "urge": "🌊 Urge Log", "night": "🌙 Night Review", "score": "📊 Discipline Score", "rise": "💎 Today", "tasks": "🎯 Daily Tasks", "water": "💧 Water", "body": "💪 Workout", "sleep": "😴 Sleep", "mood": "🧠 Mood", "urge2": "🌊 Urge Log"}

async def disc_topic(bot, uid, key):
    st = (await db_load(uid)).get("_disc") or {}
    if key not in st:
        st[key] = (await bot.create_forum_topic(DISC, DT[key])).message_thread_id; await _db_put(uid, {"_disc": st})
    return st[key]

async def disc_sync(bot, uid):
    D = await db_load(uid); x = D.get("disc") or {}; now = today(); board = ["✨ <b>BAD HABITS · STREAKS</b>", ""]
    for name, h in (x.get("quit") or {}).items():
        run = (now - date.fromisoformat(h["start"])).days
        board += [f"🛡 <b>{esc(name)}</b>", f"    🔥 {run} දවස්   🏆 best {max(run, h.get('best', 0))}   ↩️ {len(h.get('slips', []))}", ""]
    if not x.get("quit"): board.append("➕ /quit නම")
    rows = []
    for n in range(6, -1, -1):
        d = now - timedelta(n); hp = day_pct(D, ds(d)); sp = min(study_on(D, d) / 15, 1); slips = sum(ds(d) in h.get("slips", []) for h in (x.get("quit") or {}).values())
        sc = max(0, round(hp * 50 + sp * 50 - slips * 10)); rows.append((d, sc))
    hours = [u["h"] for u in (x.get("urges") or [])[-50:]]
    score = ["📊 <b>DISCIPLINE SCORE</b>", "<pre>" + "\n".join(f"{d.strftime('%a %d/%m')}  {bar10(sc)} {sc:3}" for d, sc in rows) + "</pre>",
             f"⭐ සතියේ average ➜ <b>{sum(s for _, s in rows) / 7:.0f}/100</b>", "<i>habits 50 + පාඩම් 15h 50 − slip 10</i>"]
    if hours:
        top = max(set(hours), key=hours.count); score += ["", f"🌊 Urge වැඩිම වෙලාව ➜ <b>{top}:00</b> ({hours.count(top)}/{len(hours)})", "💡 ඒ වෙලාවට කලින්ම phone එක පැත්තකින් තියලා වෙන වැඩක් plan කරමු."]
    st = D.get("_dmsg") or {}
    for key, text in (("quit", "\n".join(board)), ("score", "\n".join(score))):
        tid = await disc_topic(bot, uid, key)
        try:
            if st.get(key): await bot.edit_message_text(text, chat_id=DISC, message_id=st[key], parse_mode="HTML")
            else:
                st[key] = (await bot.send_message(DISC, text, message_thread_id=tid, parse_mode="HTML")).message_id
                await bot.pin_chat_message(DISC, st[key], disable_notification=True)
        except Exception as e:
            if "not modified" not in str(e).lower():
                log.warning("disc: %s", e)
                if "not found" in str(e).lower(): st.pop(key, None); t = (await db_load(uid)).get("_disc") or {}; t.pop(key, None); await _db_put(uid, {"_disc": t})
        await _db_put(uid, {"_dmsg": st})

def rise_text(D, day=None):
    x = D.get("forge") or {}; d = day or ds(today()); v = (x.get("days") or {}).get(d) or {}
    urges = [u for u in x.get("ur") or [] if u.get("d") == d]; slips = sorted(x.get("slips") or [])
    clean = (today() - date.fromisoformat(slips[-1][:10])).days if slips else None
    out = ["✨ ━━━━━━━━━━━ ✨", f"   💎 REBUILD · {d}", "✨ ━━━━━━━━━━━ ✨", "",
           f"✅ ඉවර කළ වැඩ ➜ {len(v.get('done') or [])}", f"💧 වතුර ➜ {v.get('w', 0)}", f"💪 Push-ups ➜ {v.get('pu', 0)}   🦵 Squats ➜ {v.get('sq', 0)}",
           f"🌊 Urges ➜ {len(urges)} (ජයගත්තා {sum(bool(u.get('ok')) for u in urges)})"]
    if clean is not None: out.append(f"🛡 Clean streak ➜ {clean} දවස්")
    return "\n".join(out + ["", "🚀 එක දවසක් ඇති. අද ඒක."])

def tpl_chart(head, pts, lo, hi, foot, labels=None):
    """Plots onto the same template as the marks charts."""
    im, dr = _tpl_bg("marks_bg.jpg")
    for x0, x1, t in ((148, 360, head[0]), (543, 755, head[1]), (947, 1180, head[2])): _cover(im, dr, (x0, 208, x1, 230), t[:18], 19)
    bg = im.getpixel((600, 420))
    dr.rectangle((108, 357, 1212, 365), fill=bg)                                    # template's mark target line
    dr.rectangle((925, 290, 1222, 318), fill=im.getpixel((880, 303)))                # its legend
    dr.rectangle((1112, 52, 1205, 126), fill=im.getpixel((1108, 90)))                # its "Target 95"
    _txt(dr, (1155, 90), head[1] if head[0] == "Rebuild" else "Z", 18 if head[0] == "Rebuild" else 44, P)
    dr.rectangle((45, 334, 101, 701), fill=im.getpixel((40, 520)))
    for n in range(11): _txt(dr, (94, 689 - n * 34.3), f"{lo + (hi - lo) * n / 10:g}", 21, INK, anchor="rm")
    y = lambda v: 689 - (max(lo, min(v, hi)) - lo) / (hi - lo) * 343
    xy = [(118 + i * 36.37, y(v)) for i, v in enumerate(pts[-31:])]
    _plot(dr, xy, [round(v, 2) for v in pts[-31:]], 16)
    if labels is not None:
        dr.rectangle((106, 703, 1225, 757), fill=im.getpixel((1225, 750)))
        for i, g in enumerate(labels[-31:]):
            t = Image.new("RGBA", (62, 18), (0, 0, 0, 0)); _txt(ImageDraw.Draw(t), (61, 9), g, 12, INK, anchor="rm"); t = t.rotate(90, expand=True); im.paste(t, (int(118 + i * 36.37) - 9, 699), t)
    _txt(dr, (640, 805), foot, 30, INK)
    return _tpl_jpg(im)

def sleep_hours(v):
    try:
        a = datetime.strptime(v["bed"], "%H:%M"); b = datetime.strptime(v["wake"], "%H:%M")
        return round((b - a).seconds / 3600, 1)
    except Exception: return 0

RB = (("tasks", "🎯 Daily Tasks", "Tasks", 10, lambda v, u: len(v.get("done") or [])), ("water", "💧 Water", "Water", 20, lambda v, u: v.get("w") or 0),
      ("body", "💪 Workout", "Push-ups + Squats", 200, lambda v, u: (v.get("pu") or 0) + (v.get("sq") or 0)), ("sleep", "😴 Sleep", "Sleep hours", 10, lambda v, u: sleep_hours(v)),
      ("mood", "🧠 Mood", "Mood", 5, lambda v, u: v.get("mood") or 0), ("urge2", "🌊 Urge Log", "Urges", 10, lambda v, u: u))

async def rise_charts(bot, uid):
    from telegram import InputMediaPhoto
    D = await db_load(uid); x = D.get("forge") or {}; st = D.get("_rbc") or {}; t = today(); month = ds(t)[:7]
    days = [ds(t.replace(day=n)) for n in range(1, t.day + 1)]
    for key, title, name, hi, get in RB:
        vals = []
        for d in days:
            try: vals.append(float(get((x.get("days") or {}).get(d) or {}, sum(u.get("d") == d for u in x.get("ur") or []))))
            except Exception: vals.append(0)
        top = hi if max(vals) <= hi else (int(max(vals) // 10) + 1) * 10
        sig = str([month, vals]); had = st.get(key)
        if had and had[1] == sig: continue
        active = [v for v in vals if v]
        cap = f"✨ {title} · {month}\n━━━━━━━━━━━━━━\n\n📍 අද  ➜  {vals[-1]:g}\n🏆 හොඳම  ➜  {max(vals):g}\n📊 Average  ➜  {sum(active) / max(len(active), 1):.1f}\n🗓 Log කළ දවස්  ➜  {len(active)}"
        img = tpl_chart(("Rebuild", name, month), vals, 0, top, f"{name} · {month}")
        try:
            tid = await disc_topic(bot, uid, key)
            if had and had[2] == month: await bot.edit_message_media(InputMediaPhoto(img, caption=cap), chat_id=DISC, message_id=had[0]); mid = had[0]
            else: mid = (await bot.send_photo(DISC, img, caption=cap, message_thread_id=tid)).message_id
            st[key] = [mid, sig, month]; await _db_put(uid, {"_rbc": st})
        except Exception as e:
            log.warning("rise chart: %s", e)
            if "not found" in str(e).lower():
                st.pop(key, None); d = (await db_load(uid)).get("_disc") or {}; d.pop(key, None); await _db_put(uid, {"_disc": d, "_rbc": st})

async def rise_sync(bot, uid):
    D = await db_load(uid); st = D.get("_rise") or {}; d = ds(today())
    await upsert_text(bot, st, d, DISC, await disc_topic(bot, uid, "rise"), rise_text(D, d)); await _db_put(uid, {"_rise": st})
    await rise_charts(bot, uid)

async def cmd_rise(update, ctx):
    uid, D = await ctx_data(update)
    if uid not in OWNERS: return
    await update.effective_message.reply_text(rise_text(D) + "\n\n📲 " + PUBLIC + "/d/")
    if DISC:
        try:
            await rise_sync(ctx.bot, uid)
            await group_index(ctx.bot, uid, DISC, lambda D: [(DT[k], v) for k, v in (D.get("_disc") or {}).items() if k in DT])
        except Exception as e: log.warning("rise: %s", e); await update.effective_message.reply_text(f"⚠️ {e}")

async def cmd_disc(update, ctx):
    uid, D = await ctx_data(update); m = update.effective_message
    if uid not in OWNERS: return
    if not DISC: return await m.reply_text("⚠️ Vercel එකේ DISC_GROUP_ID දාන්න")
    cmd = m.text.split()[0][1:].split("@")[0]; text = " ".join(ctx.args or [])[:600]; x = D.get("disc") or {}; q = x.setdefault("quit", {}); now = ds(today())
    try:
        if cmd == "quit" and text: q.setdefault(text[:40], {"start": now, "best": 0, "slips": []}); out = "🛡 Track කරන්න පටන් ගත්තා. අද Day 0."
        elif cmd == "slip":
            name = find_name(text, q) if text else (next(iter(q)) if len(q) == 1 else None)
            if not name: return await m.reply_text("/slip නම\n" + ", ".join(q))
            h = q[name]; h["best"] = max(h.get("best", 0), (today() - date.fromisoformat(h["start"])).days); h["start"] = now; h.setdefault("slips", []).append(now)
            out = "💙 කිව්ව එක හොඳයි. එක වැටීමකින් කලින් කළ දේ නැති වෙන්නේ නෑ. දැන්ම නැගිටලා වතුර බීලා පොඩි වැඩක් කරමු."
        elif cmd == "urge":
            x.setdefault("urges", []).append({"d": now, "h": datetime.now(ZoneInfo("Asia/Colombo")).hour, "t": text}); x["urges"] = x["urges"][-200:]
            await ctx.bot.send_message(DISC, f"🌊 {now}\n📝 {text or '—'}\n\n⏳ විනාඩි 10ක් ඉන්න. Urge එක අඩු වෙනවා.", message_thread_id=await disc_topic(ctx.bot, uid, "urge")); out = "💪 ලිව්ව එක ලොකු දෙයක්. විනාඩි 10ක් phone එකෙන් ඈත් වෙන්න."
        elif cmd in ("morning", "night") and text:
            key = "plan" if cmd == "morning" else "night"
            await ctx.bot.send_message(DISC, f"✨ {DT[key]} · {now}\n━━━━━━━━━━━━━━\n\n{text}", message_thread_id=await disc_topic(ctx.bot, uid, key)); out = "✅ දැම්මා"
        else:
            for k in DT: await disc_topic(ctx.bot, uid, k)
            out = "🧭 /quit නම · /slip නම · /urge මොකද වුණේ · /morning අද plan · /night අද ගැන"
        await db_put(uid, {"disc": x}); await disc_sync(ctx.bot, uid)
        await group_index(ctx.bot, uid, DISC, lambda D: [(DT[k], v) for k, v in (D.get("_disc") or {}).items()])
        await m.reply_text(out)
    except Exception as e:
        log.exception(e); await m.reply_text(f"⚠️ {e}")

STRIKE_GROUP = int(os.environ.get("STRIKE_GROUP_ID", "0") or 0)

def strike_text(D, L, name, v):
    d = ds(today()); done = [h[1] for h in habs(D) if h[0] in ((D.get("hlog") or {}).get(d) or [])] + (L.get("log", {}).get(d) or [])
    papers = [f"{s_} {p}: {r.get('final') or '—'}" for s_, ser in (D.get(MK) or {}).items() for p, rows in ser.items() for r in rows if r.get("date") == d]
    n, total = len(v["days"]), v["len"]
    return (f"⚡ <b>{esc(name)} · DAY {n}/{total}</b>\n📅 {d}\n{bar10(min(n / total * 100, 100))}\n\n📚 පාඩම් ➜ <b>{study_on(D, today()):.1f}h</b>"
            f"\n\n✅ Habits ({len(done)})\n" + ("\n".join("  • " + esc(x) for x in done[:12]) or "  —") +
            "\n\n📝 Papers\n" + ("\n".join("  • " + esc(x) for x in papers[:8]) or "  —") + ("\n\n🏆 STRIKE COMPLETE!" if n >= total else "\n\n🔥 දිගටම!"))[:1020]

async def strike_post(bot, uid, file_id):
    """Puts today's photos into every running strike as one album per strike."""
    from telegram import InputMediaPhoto
    D = await db_load(uid); L = D.get("_life") or {}; d = ds(today()); names = []
    for name, v in (L.get("strikes") or {}).items():
        if d not in v["days"] and len(v["days"]) >= v["len"]: continue
        try:
            if d not in v["days"]: v["days"].append(d)
            k = f"{STRIKE_GROUP}|⚡ {name}"; tid = L.setdefault("topics", {}).get(k)
            if not tid: tid = L["topics"][k] = (await bot.create_forum_topic(STRIKE_GROUP, f"⚡ {name}")).message_thread_id
            al = v.get("album") or {}
            if al.get("d") != d: al = {"d": d, "f": [], "m": []}
            files = (al["f"] + [file_id])[-10:]; cap = strike_text(D, L, name, v)
            if len(files) == 1: sent = [await bot.send_photo(STRIKE_GROUP, files[0], caption=cap, parse_mode="HTML", message_thread_id=tid)]
            else: sent = await bot.send_media_group(STRIKE_GROUP, [InputMediaPhoto(f, caption=cap if i == 0 else None, parse_mode="HTML") for i, f in enumerate(files)], message_thread_id=tid)
            old = al["m"]; v["album"] = {"d": d, "f": files, "m": [x.message_id for x in sent]}; await _db_put(uid, {"_life": L})
            for mid in old:
                try: await bot.delete_message(STRIKE_GROUP, mid)
                except Exception as e: log.warning("old strike post: %s", e)
            names.append(f"{name} Day {len(v['days'])}")
        except Exception as e:
            log.warning("strike %s: %s", name, e)
            if "thread not found" in str(e).lower(): L.get("topics", {}).pop(f"{STRIKE_GROUP}|⚡ {name}", None); await _db_put(uid, {"_life": L})
    return names

async def on_photo(update, ctx):
    m = update.effective_message
    if m.chat.type != "private": return
    word = (m.caption or "").split()
    if word and word[0] == "/v": return await cmd_vault(update, ctx)
    k = word[0][1:].lower() if word and word[0].startswith("/") else ""
    if k in BOOK or k == "ach":
        uid, _ = await ctx_data(update)
        if uid not in OWNERS or not GROUP: return
        title = BOOK.get(k, "🏆 Achievements")
        note = " ".join(word[1:])
        await ctx.bot.copy_message(GROUP, m.chat_id, m.message_id, caption=f"✨ {title} ✨\n━━━━━━━━━━━━━━\n\n📝  {note or '—'}\n\n📅  {ds(today())}\n\n💪  දිගටම! 🚀"[:1000],
                                   message_thread_id=await group_topic(ctx.bot, uid, title))
        return await m.reply_text(f"✅ {title} එකට දැම්මා")
    uid, D = await ctx_data(update)
    if not uid: return
    m = update.effective_message
    words = (m.caption or "").split(maxsplit=1)
    k = words[0][1:].split("@")[0].lower() if words and words[0].startswith("/") else ""
    if k and GROUP and uid in OWNERS:
        title = "🏆 Achievements" if k in ("ach", "achievement") else BOOK.get(k)
        if not title:
            return await m.reply_text("⚠️ Photo එක upload වුණේ නෑ. Caption: /mistake /formula /doubt /wgoal /win /sleep /plan /ach")
        note = words[1][:700] if len(words) > 1 else ""
        try:
            await ctx.bot.copy_message(GROUP, m.chat_id, m.message_id, message_thread_id=await group_topic(ctx.bot, uid, title),
                                       caption=f"✦ {title} ✦\n━━━━━━━━━━━━━━\n📝 {esc(note)}\n📅 {ds(today())}", parse_mode="HTML")
            await m.reply_text(f"✅ {title} එකට දැම්මා")
        except Exception as e:
            log.exception(e); await m.reply_text(f"⚠️ Upload වුණේ නෑ: {e}")
        return
    if GROUP and uid in OWNERS and not (m.caption or "").lower().startswith("ai"):
        try:
            await post_day_photo(ctx.bot, uid, D, m)
            if STRIKE_GROUP:
                hit = await strike_post(ctx.bot, uid, m.photo[-1].file_id)
                if hit: await m.reply_text("⚡ " + " · ".join(hit))
            await m.reply_text("✅ මේ මාසේ folder එකට දැම්මා")
        except Exception as e:
            log.exception(e); await m.reply_text(f"⚠️ Upload වුණේ නෑ: {e}")
        return
    try:
        f = await m.photo[-1].get_file(); raw = bytes(await f.download_as_bytearray())
        await ai_chat(ctx, m.chat_id, m.caption or "මේ ප්‍රශ්නය/පිටුව කියවලා step by step පැහැදිලි කරලා විසඳන්න.", D, image=base64.b64encode(raw).decode(), msg=m)
    except Exception as e: log.exception(e); await m.reply_text("⚠️ Photo එක කියවන්න බැරි වුණා, නැවත එවන්න.")

POS = ["🔥", "\u2764", "👍", "💯", "⚡", "🏆", "🎉", "🤩", "👏", "😎", "🫡"]
CMD_R = dict(start="🔥", menu="⚡", today="💯", habits="💯", study="\u270d", log="\u270d", focus="🔥", report="🏆", level="🏆", revise="🤓", notes="\u270d", note="\u270d",
             quote="\u2764", quiz="🤓", ai="🤓", settings="👌", goal="💯", exam="🫡", remind="👍", cancel="👌", help="🤝")
async def auto_react(update, ctx):
    m = update.effective_message; u = update.effective_user
    if not m or not u or (OWNERS and u.id not in OWNERS): return
    t = (m.text or "").strip()
    if t.startswith("/"): e = CMD_R.get(t[1:].split()[0].split("@")[0].lower(), random.choice(POS))
    elif m.photo: e = "👀"
    elif t.startswith(("🕐", "🔔", "🔕")): e = "🔥"
    elif t in BOTTOM: e = "⚡"
    elif re.fullmatch(r"[\d.\s]+(class)?", t.lower()): e = "\u270d"
    elif re.match(r"((hi|hello|hey)\b|හායි|ආයුබෝවන්)", t.lower()): e = "🤗"
    elif "?" in t: e = "🤔"
    else: e = random.choice(POS)
    try: await m.set_reaction(e)
    except Exception as ex: log.debug("react: %s", ex)

TOAST = dict(hb="🔥 Habit updated", tk="✅ Updated", tx="🗑 Deleted", mx="🗑 Deleted", ms="🧠 Updated", rs="💪 නියමයි! ඉගෙනගත්තා", rd="🧭 Updated", dr="🏆 Dream!",
             pr="📄 ✔", sx="📚 ✔", s90="🚀 අලුත් පටන්ගැන්මක්!", cs="⚙️ Saved ✅", nx="🗑 Deleted", fs="⏱️ Subject set", fc="⏹ Cancelled", aq="🧪 Quiz ready…", am="💪 ඔන්න…")
async def on_cb(update, ctx):
    q = update.callback_query; uid = q.from_user.id; p = q.data.split(":"); c = p[0]
    if c != "fg": await q.answer(TOAST.get(c))
    if OWNERS and uid not in OWNERS: return
    D = await db_load(uid); t = ds(today())
    async def page(name, **kw):
        tx, kb, img = render(name, D, ctx)
        if img:
            try: await q.message.delete()
            except Exception: pass
            return await q.message.chat.send_photo(img, caption=tx, parse_mode=H, reply_markup=kb)
        await show(q, tx, kb)
    async def ask(state, prompt):
        ctx.user_data["await"] = state; ctx.user_data["await_ts"] = _t.time(); ctx.user_data.pop("await_fail", None); await q.message.reply_text(prompt, parse_mode=H)
    if c == "go": return await page(p[1])
    if c == "hb":
        d = hlog(D).setdefault(t, []); d.remove(p[1]) if p[1] in d else d.append(p[1])
        D["bestStreak"] = max(int(D.get("bestStreak", 0)), streak(D)); await db_put(uid, {"hlog": D["hlog"], "bestStreak": D["bestStreak"]}); return await page("habits")
    if c == "tk":
        for x in D.get("tasks", []):
            if x["id"] == p[1]: x["done"] = not x.get("done")
        await db_put(uid, {"tasks": D.get("tasks", [])}); return await page("planner")
    if c == "tx": D["tasks"] = [x for x in D.get("tasks", []) if x["id"] != p[1]]; await db_put(uid, {"tasks": D["tasks"]}); return await page("planner")
    if c == "ta": return await ask(("task",), "📅 මෙහෙම එවන්න:\n<code>නම | දිනය | විෂය</code>\nඋදා: <code>Chemistry exam | 2026-11-10 | chemistry</code>\n(දිනය: 2026-11-10 හෝ tomorrow හෝ +3)")
    if c == "lg": return await ask(("log", p[1]), f"⏱️ <b>{SUBJ[p[1]]}</b> පැය කීයක් කළාද?\nඋදා: <code>1.5</code> (Classes නම් <code>2 class</code>)")
    if c == "ma": return await ask(("mist",), "🧠 මෙහෙම එවන්න:\n<code>විෂය | මාතෘකාව | වැරදුණු විදිය | නිවැරදි විදිය</code>\nඋදා: <code>physics | SHM | sign වැරදුණා | -w²x පාවිච්චි කරන්න</code>")
    if c == "ms":
        for m in D.get("mist", []):
            if m["id"] == p[1]: m["r"] = not m.get("r")
        await db_put(uid, {"mist": D.get("mist", [])}); return await page("mist")
    if c == "mx": D["mist"] = [m for m in D.get("mist", []) if m["id"] != p[1]]; await db_put(uid, {"mist": D["mist"]}); return await page("mist")
    if c == "tga": return await ask(("tgt", p[1]), f"🎯 ඔයාගේ {'short' if p[1]=='short' else 'long'}-term ඉලක්කය එවන්න:")
    if c == "rd":
        rd = D.get("rd", [0]); i = int(p[1]); rd.remove(i) if i in rd else rd.append(i); D["rd"] = rd; await db_put(uid, {"rd": rd}); return await page("roadmap")
    if c == "dr":
        w = D.get("won", []); i = int(p[1])
        if i in w: w.remove(i)
        else: w.append(i); await q.message.reply_text("🎉🏆 DREAM WON! " + DR[i][1])
        D["won"] = w; await db_put(uid, {"won": w}); return await page("dreams")
    if c == "mk": return await show(q, f"📈 <b>{SUBJ[p[1]]}</b> — Paper series එක තෝරන්න", M(grid([B(n, callback_data=f"mks:{p[1]}:{i}") for i, n in enumerate(mdb(D)[p[1]])], 2) + [home_btn()]))
    if c == "mks":
        se = list(mdb(D)[p[1]])[int(p[2])]
        return await ask(("mark", p[1], se), f"📈 <b>{SUBJ[p[1]]} · {se}</b>\nමෙහෙම එවන්න:\n<code>පේපර් නම | අවසාන ලකුණු | වටය | MCQ | SEQ | Essay</code>\nඋදා: <code>2019 Paper | 72 | 1 | 28 | 30 | 14</code>\n(නම සහ ලකුණු විතරක් ඇති)")
    if c == "pp":
        yrs = pdb(D)[p[1]]["papers"]
        return await show(q, f"📄 <b>{SUBJ[p[1]]} Past papers</b>\nවර්ෂයක් තෝරන්න (· පසු අංකය = round ගණන)", M(grid([B(f"{y}·{cnt(v_)}", callback_data=f"py:{p[1]}:{y}") for y, v_ in yrs.items()], 4) + [[B("⬅️", callback_data="go:papers")]]))
    if c in ("py", "pr"):
        v_ = pdb(D)[p[1]]["papers"].setdefault(p[2], [False] * 10)
        if c == "pr": v_[int(p[3])] = not v_[int(p[3])]; await db_put(uid, {PK: D[PK]})
        kb = [[B(("✅" if v_[i] else "") + str(i + 1), callback_data=f"pr:{p[1]}:{p[2]}:{i}") for i in range(j, j + 5)] for j in (0, 5)] + [[B("⬅️", callback_data=f"pp:{p[1]}")]]
        return await show(q, f"📄 <b>{SUBJ[p[1]]} {p[2]}</b>\nRounds: {cnt(v_)}/10 — කරපු round එක tap කරන්න", M(kb))
    if c == "sy":
        tps = pdb(D)[p[1]]["topics"]
        return await show(q, f"📚 <b>{SUBJ[p[1]]} Syllabus</b>\nපාඩමක් තෝරන්න", M([[B(f"{i + 1}. {t_.get('name', '')[:24]} {sum(cnt(s.get('rounds', [])) for s in t_.get('subTopics', []))}/{10 * len(t_.get('subTopics', []))}", callback_data=f"st:{p[1]}:{i}")] for i, t_ in enumerate(tps)] + [[B("⬅️", callback_data="go:papers")]]))
    if c == "st":
        t_ = pdb(D)[p[1]]["topics"][int(p[2])]
        return await show(q, f"📚 <b>{esc(t_.get('name', ''))}</b>\nඋප මාතෘකාවක් තෝරන්න", M([[B(f"{s.get('name', '')[:28]} · {cnt(s.get('rounds', []))}/10", callback_data=f"su:{p[1]}:{p[2]}:{j}")] for j, s in enumerate(t_.get("subTopics", []))] + [[B("⬅️", callback_data="sy:{p[1]}")]]))
    if c in ("su", "sx"):
        s_ = pdb(D)[p[1]]["topics"][int(p[2])]["subTopics"][int(p[3])]; s_.setdefault("rounds", [False] * 10)
        if c == "sx": s_["rounds"][int(p[4])] = not s_["rounds"][int(p[4])]; await db_put(uid, {PK: D[PK]})
        kb = [[B(("✅" if s_["rounds"][i] else "") + str(i + 1), callback_data=f"sx:{p[1]}:{p[2]}:{p[3]}:{i}") for i in range(j, j + 5)] for j in (0, 5)] + [[B("⬅️", callback_data=f"st:{p[1]}:{p[2]}")]]
        return await show(q, f"📚 <b>{esc(s_.get('name', ''))}</b>\nRounds: {cnt(s_['rounds'])}/10 — කරපු round එක tap කරන්න", M(kb))
    if c == "s90": D["plan"] = {**(D.get("plan") or {"done": []}), "start": t}; await db_put(uid, {"plan": D["plan"]}); return await page("plan")
    if c == "lse": return await ask(("ls",), "💡 මෙහෙම එවන්න:\n<code>weak 1 | මගේ දුර්වලතාව</code>\nහෝ\n<code>mind 2 | මගේ mindset වාක්‍යය</code>")
    if c == "fs": ctx.user_data["fsub"] = p[1]; return await page("focus")
    if c in ("fg", "fc"):
        await q.answer("⏱️ Vercel serverless වල background timer වැඩ කරන්නේ නැහැ; /log පාවිච්චි කරන්න.", show_alert=True)
        return await page("focus")
    if c == "na": return await ask(("note",), "📒 ඔයාගේ note එක එවන්න:")
    if c == "nx": D["notes"] = [n for n in D.get("notes", []) if n["id"] != p[1]]; await db_put(uid, {"notes": D["notes"]}); return await page("notes")
    if c == "rs":
        for m in D.get("mist", []):
            if m["id"] == p[1]: m["r"] = True
        await db_put(uid, {"mist": D.get("mist", [])}); return await page("revise")
    if c == "aq": return await ai_chat(ctx, q.message.chat_id, quiz_prompt(p[1]), D)
    if c == "am":
        return await ai_chat(ctx, q.message.chat_id, "මට අද දවසට කෙටි, ශක්තිමත් motivation message එකක් දෙන්න. ඊට පස්සේ අද කරන්න ඕන ප්‍රධාන දේවල් 3ක් කියන්න.", D)
    if c == "cs":
        meta = D.get("_meta") or {}; meta["chat"] = q.message.chat_id
        if p[1] == "n": meta["notif"] = not meta.get("notif", True)
        elif p[1] == "g": D["goalH"] = 15; await db_put(uid, {"goalH": D["goalH"]})
        elif p[1] in ("a", "p"): meta["am" if p[1] == "a" else "pm"] = p[2][:2] + ":" + p[2][2:]
        D["_meta"] = meta; await db_put(uid, {"_meta": meta}); return await page("settings")

# ============================================================ web API + top-level FastAPI `app`
@asynccontextmanager
async def lifespan(_api):
    yield
    if HC and not HC.is_closed:
        await HC.aclose()

app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None)

def auth(request: Request) -> int:
    key, wk = os.environ.get("WEB_KEY", ""), request.headers.get("X-Web-Key", "")
    if key and wk and OWNERS and hmac.compare_digest(wk.encode(), key.encode()): return primary()
    try:
        u = verify(request.headers.get("X-Init-Data", "")); return primary() if u in OWNERS else u
    except Exception: raise HTTPException(401, "unauthorized")

@app.get("/")
async def index():
    for cand in (os.path.join(HERE, "static", "index.html"), os.path.join(HERE, "index.html")):
        if os.path.exists(cand):
            return FileResponse(cand, headers={"Cache-Control": "no-store"})
    raise HTTPException(404, "index.html not found")

@app.get("/{name}")
async def static_file(name: str):
    if name in ("index.html", "sw.js", "manifest.webmanifest", "mascot.webp", "icon-32.png", "icon-180.png", "icon-192.png", "icon-512.png"):
        return FileResponse(os.path.join(HERE, "static", name))
    if name == "health": return {"ok": True}
    raise HTTPException(404)

@app.get("/health")
async def health(): return {"ok": True}

@app.post("/webhook")
async def telegram_webhook(request: Request):
    if not TOKEN:
        raise HTTPException(500, "BOT_TOKEN not set")
    sec = os.environ.get("WEBHOOK_SECRET", "")
    if sec and request.headers.get("X-Telegram-Bot-Api-Secret-Token", "") != sec: raise HTTPException(401, "unauthorized")
    bot_app = await get_bot_app()
    data = await request.json()
    update = Update.de_json(data, bot_app.bot)
    await bot_app.process_update(update)
    return {"ok": True}

@app.get("/api/cron")
async def cron(request: Request, t: str = "am"):
    sec = os.environ.get("CRON_SECRET", "")
    if not sec or request.headers.get("Authorization", "") != f"Bearer {sec}": raise HTTPException(401, "unauthorized")
    bot_app = await get_bot_app()
    for uid in ([primary()] if OWNERS else []):
        if t in ("am", "pm"):
            C = await db_load(uid)
            for chat in OWNERS:
                try:
                    img, _, _ = banner(C); await bot_app.bot.send_photo(chat, img, caption=home_caption(C), parse_mode="HTML")
                except Exception as e: log.warning("countdown: %s", e)
        D = await db_load(uid)  # daily query also keeps Supabase active
        if t == "hr":
            now = datetime.now(ZoneInfo("Asia/Colombo"))
            if 6 <= now.hour <= 22:
                q = ["පටන් ගන්න. පැයක් ඉවර වුණාම ඊළඟ එක ලේසියි.", "15h target එකට තව පියවරක්.", "Phone එක පැත්තකින් තියලා එක paper එකක්.", "වැරදුණු ප්‍රශ්නයක් ආයෙ හදන්න.", "වතුර බීලා ආපහු වැඩට."]
                await bot_app.bot.send_message(uid, "⏰ <tg-spoiler>" + q[now.hour % len(q)] + "</tg-spoiler>", parse_mode="HTML")
            continue
        msg = "🌅 සුබ උදෑසනක්! අද quote එක 👇\n<tg-spoiler>✨ අද පොඩි පියවරක් හරි ඉස්සරහට.</tg-spoiler>" if t == "am" else "🌙 Task photo එක දාලා /day යවන්න.\n\n" + day_text(D)
        await bot_app.bot.send_message(uid, msg, parse_mode="HTML")
        if t == "pm" and GROUP:
            try: await post_progress(bot_app.bot, uid); await post_checkin(bot_app.bot, uid, D); DISC and await disc_sync(bot_app.bot, uid)
            except Exception as e: log.warning("progress: %s", e)
    return {"ok": True}

@app.get("/api/data")
async def get_data(request: Request):
    uid = auth(request); d = await db_load(uid); d = {k: v for k, v in d.items() if not k.startswith("_")}
    return JSONResponse({"data": d}, headers={"Cache-Control": "no-store"})

@app.post("/api/data")
async def post_data(request: Request):
    uid = auth(request); body = await request.json(); items = body.get("items") or {}
    clean = {k: v for k, v in items.items() if re.fullmatch(r"[\w\-]{1,80}", k) and not k.startswith("_")}
    if len(json.dumps(clean)) > 3_000_000: raise HTTPException(413, "too big")
    await db_put(uid, clean); return {"ok": True, "saved": list(clean)}

AI_HITS = {}
@app.post("/api/ai")
async def ai_api(request: Request):
    uid = auth(request)
    if not ai_on(): raise HTTPException(503, "AI key not set")
    hits = [t for t in AI_HITS.get(uid, []) if _t.time() - t < 60]
    if len(hits) >= 12: raise HTTPException(429, "rate limit")
    AI_HITS[uid] = hits + [_t.time()]
    prompt = str((await request.json()).get("prompt", ""))[:8000]
    try: return {"text": await llm("", [{"role": "user", "content": prompt}], max_tokens=1000)}
    except Exception as e: log.warning("AI error %s", e); raise HTTPException(502, "ai error")


from fastapi.staticfiles import StaticFiles
app.mount("/z", StaticFiles(directory=os.path.join(HERE, "static", "z"), html=True), name="z")
app.mount("/d", StaticFiles(directory=os.path.join(HERE, "static", "d"), html=True), name="d")
