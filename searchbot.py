# -*- coding: utf-8 -*-
"""ربات جستجوی «مزایده یاب»: دکمه‌های انتخابی، جستجوی متنی، به‌خاطرسپاری شهر کاربر
و اطلاع‌رسانی خودکار آگهی‌های شهر مورد علاقه. آگهی‌های مهلت‌گذشته نمایش داده نمی‌شوند."""
import json, os, re, urllib.request, urllib.error

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN") or ""

PROVINCES = ["آذربایجان شرقی", "آذربایجان غربی", "اردبیل", "اصفهان", "البرز", "ایلام",
             "بوشهر", "تهران", "چهارمحال و بختیاری", "خراسان جنوبی", "خراسان رضوی",
             "خراسان شمالی", "خوزستان", "زنجان", "سمنان", "سیستان و بلوچستان", "فارس",
             "قزوین", "قم", "کردستان", "کرمان", "کرمانشاه", "کهگیلویه و بویراحمد",
             "گلستان", "گیلان", "لرستان", "مازندران", "مرکزی", "هرمزگان", "همدان", "یزد"]
TYPES = ["خودرو", "املاک", "سیم کارت", "تملیکی", "کالا", "خوراکی", "اوراق", "شخصی"]
# بازه‌های قیمت به تومان (base_price ستاد ریال است)
PRICE_RANGES = [("زیر ۱۰۰ میلیون", 0, 100_000_000_0),
                ("۱۰۰ تا ۵۰۰ میلیون", 100_000_000_0, 500_000_000_0),
                ("۵۰۰ میلیون تا ۲ میلیارد", 500_000_000_0, 2_000_000_000_0),
                ("۲ تا ۱۰ میلیارد", 2_000_000_000_0, 10_000_000_000_0),
                ("بالای ۱۰ میلیارد", 10_000_000_000_0, 10**20)]
TYPE_KEYWORDS = {
    "خودرو": ["خودرو", "سواری", "وانت", "موتورسیکلت", "خودکار"],
    "املاک": ["ملک", "زمین", "آپارتمان", "منزل", "مسکونی", "عرصه", "اعیان", "ساختمان", "باغ", "مرغداری", "ایاب"],
    "سیم کارت": ["سیم کارت", "سیمکارت", "خط موبایل", "رهمند"],
    "تملیکی": ["تملیکی", "مسترد"],
    "کالا": ["کالا", "تجهیزات", "دستگاه", "موتور برق"],
    "خوراکی": ["خواربار", "غله", "خوراکی", "نخود", "لوبیا", "برنج"],
    "اوراق": ["اوراق", "ضبط", "کاغذ", "دفترچه"],
    "شخصی": ["اموال شخصی", "شخصی"],
}
HELP = """🤖 <b>ربات مزایده یاب — راهنمای کامل</b>

<b>۱) جستجوی متنی (ساده‌ترین راه):</b>
هر عبارتی را بنویسید. شهر، استان و نوع را با هم می‌توانید بگویید:
• <code>خودرو</code> — همه مزایده‌های خودرو
• <code>مشهد</code> — آگهی‌های مشهد
• <code>مشهد سیم کارت</code> — فقط سیم‌کارت در مشهد (شهر + نوع با هم ذخیره می‌شود)
• در صفحه شهر، دکمه «🏷 انتخاب نوع آگهی» فیلتر نوع را تغییر می‌دهد
• <code>زمین اصفهان</code> — زمین در اصفهان
• <code>سیم کارت</code> — مزایده سیم‌کارت

<b>۲) جستجوی قیمت:</b>
بنویسید <code>خودرو زیر ۵۰۰ میلیون</code> یا از دکمه 💰 قیمت استفاده کنید.

<b>۳) اطلاع‌رسانی خودکار:</b>
نام شهر خود را بنویسید تا ثبت شود؛ از آن بعد هر آگهی جدید آن شهر را پیام خصوصی می‌فرستم. با دکمه «🔔 شهر من» قابل مدیریت است.

🕐 آگهی‌های مهلت‌گذشته هرگز نمایش داده نمی‌شوند.
🔎 در کانال هم روی هشتگ شهر (مثل #اصفهان) بزنید تا همه پست‌های همان شهر را ببینید."""

# ---------------- تاریخ شمسی ----------------
def jalali_today():
    import datetime
    d = datetime.date.today()
    gy, gm, gd = d.year, d.month, d.day
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy + 1 if gm > 2 else gy
    days = 355666 + 365 * gy + (gy2 + 3) // 4 - (gy2 + 99) // 100 + (gy2 + 399) // 400 + gd + g_d_m[gm - 1]
    jy = -1595 + 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm, jd = 1 + days // 31, 1 + days % 31
    else:
        jm, jd = 7 + (days - 186) // 30, 1 + (days - 186) % 30
    return jy, jm, jd

def not_expired(a):
    m = re.match(r"(\d{4})/(\d{1,2})/(\d{1,2})", str(a.get("deadline_date") or ""))
    if not m:
        return True          # مهلت نامشخص → نشان بده
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    return (y, mo, d) >= jalali_today()

# ---------------- ابزار ----------------
CHANNEL = "@mozayedehyab"   # فقط اعضای این کانال می‌توانند از ربات استفاده کنند

def member_ok(uid, cache=None):
    """آیا کاربر عضو کانال است؟ نتیجه در cache هر چرخه کش می‌شود."""
    if cache is None:
        cache = {}
    if uid not in cache:
        try:
            res = tg("getChatMember", {"chat_id": CHANNEL, "user_id": int(uid)})
            st = (res.get("result") or {}).get("status") or "left"
            cache[uid] = st in ("creator", "administrator", "member", "restricted")
        except Exception:
            cache[uid] = False
    return cache[uid]

def join_prompt(chat_id):
    tg("sendMessage", {"chat_id": chat_id,
        "text": "🔒 برای استفاده از ربات، اول عضو کانال «مزایده یاب» شوید:\n\n"
                "✅ عضو شوید، بعد دوباره پیام بدهید — ربات فعال خواهد شد.",
        "reply_markup": kb([[{"text": "👋 عضویت در کانال", "url": "https://t.me/mozayedehyab"}]])})

# صفحه‌بندی آگهی‌های یک شهر (حافظه موقت سرور)
CITY_PAGE_SIZE = 10
_city_pages = {}          # uid -> [city, offset]

def type_match(a, label):
    """آیا آگهی با نوع انتخابی (کلید TYPE_KEYWORDS) می‌خواند؟"""
    kws = TYPE_KEYWORDS.get(label) or []
    if not kws:
        return True
    hay = norm(" ".join([a.get("title") or "", a.get("description") or ""]))
    return any(norm(k) in hay for k in kws)

def detect_type(text):
    t = norm(text)
    for label, kws in TYPE_KEYWORDS.items():
        for k in kws:
            if norm(k) in t:
                return label
    return None

def send_city_page(chat_id, uid, city, ftype="", offset=0):
    hits = [a for a in search(auctions_cached(), "", city=city, limit=100000)
            if type_match(a, ftype)]
    total = len(hits)
    chunk = hits[offset:offset + CITY_PAGE_SIZE]
    title = "«%s»" % city if not ftype else "«%s — %s»" % (city, ftype)
    if not chunk:
        tg("sendMessage", {"chat_id": chat_id,
            "text": "❌ آگهی فعالی برای %s در آرشیو نیست." % esc(title)})
        return
    body = ("📍 <b>آگهی‌های %s</b> — %d آگهی (نمایش %d تا %d از %d)\n\n" %
            (esc(title), total, offset + 1, offset + len(chunk), total)) + \
            "\n➖➖➖➖➖➖➖\n\n".join(render_hit(a) for a in chunk)
    rows = []
    if offset + CITY_PAGE_SIZE < total:
        rows.append([{"text": "⏭ آگهی‌های بعدی",
                      "callback_data": "citypage:%s:%d" % (city + "|" + ftype, offset + CITY_PAGE_SIZE)}])
    rows.append([{"text": ("🏷 فیلتر نوع: " + ftype) if ftype else "🏷 انتخاب نوع آگهی",
                  "callback_data": "typesel"}])
    rows.append([{"text": "🔕 خاموش کردن اطلاع‌رسانی", "callback_data": "toggle"}])
    tg("sendMessage", {"chat_id": chat_id, "text": body, "parse_mode": "HTML",
        "disable_web_page_preview": True, "reply_markup": kb(rows)})

def type_menu_rows(current=""):
    rows, row = [], []
    for label in TYPE_KEYWORDS:
        btn = {"text": ("✅ " if label == current else "") + label,
               "callback_data": "pick:" + label}
        row.append(btn)
        if len(row) == 2:
            rows.append(row); row = []
    if row:
        rows.append(row)
    rows.append([{"text": "✖️ همه انواع (بدون فیلتر)", "callback_data": "pick:"}])
    return rows

_auctions_cache = [0]

def auctions_cached():
    # در همان چرخه‌ای که main خوانده، از متغیرش استفاده می‌کنیم
    return _auctions_cache[0]

def tg(method, body):
    req = urllib.request.Request("https://api.telegram.org/bot" + BOT_TOKEN + "/" + method,
        data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        return json.loads(urllib.request.urlopen(req, timeout=30).read())
    except urllib.error.HTTPError as e:
        return json.loads(e.read())

def esc(t):
    return str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def fmt_toman(n):
    try:
        return "{:,}".format(int(n) // 10).replace(",", "،") + " تومان"
    except (TypeError, ValueError):
        return str(n)

def norm(s):
    s = str(s or "").lower()
    s = re.sub("[\u200c\u200f\u200e]", " ", s)
    return re.sub("\\s+", " ", s).replace("ي", "ی").replace("ك", "ک").replace("أإآ", "ااا").strip()

def card_url(a):
    if a.get("cart_id"):
        return "https://fe.setadiran.ir/centralboard/#/card/" + str(a["cart_id"])
    return "https://fe.setadiran.ir/centralboard/#/central-board-0"

def render_hit(a):
    lines = ["📋 <b>%s</b>" % esc(a.get("title") or "—")]
    loc = " — ".join(x for x in [a.get("province") or "", a.get("city") or ""] if x and x != a.get("province"))
    if loc: lines.append("📍 " + esc(loc))
    if a.get("organization"): lines.append("🏢 " + esc(a["organization"]))
    if a.get("description"): lines.append("🏷 " + esc(a["description"]))
    if a.get("base_price"): lines.append("💰 قیمت پایه: <b>%s</b>" % fmt_toman(a["base_price"]))
    if a.get("deadline_date"): lines.append("⏰ مهلت: %s" % esc(a["deadline_date"]))
    lines.append("🔢 <code>%s</code>" % esc(a.get("source_no") or ""))
    lines.append('🔗 <a href="%s">مشاهده آگهی</a>' % esc(card_url(a)))
    return "\n".join(lines)

def search(auctions, query, city=None, limit=5, price=None):
    q = norm(query)
    tokens = [t for t in (q or "").split(" ") if len(t) >= 2]
    scored = []
    for a in auctions:
        if not a.get("title") or not not_expired(a):
            continue
        if price is not None:
            try:
                bp = int(a.get("base_price") or 0)
            except (TypeError, ValueError):
                continue
            if not (price[0] <= bp < price[1]):
                continue
        hay = norm(" ".join([a.get("title") or "", a.get("organization") or "",
                             a.get("description") or "", a.get("province") or "",
                             a.get("city") or "", a.get("board_name") or ""]))
        score = 0
        if city:
            cn = norm(city)
            if a.get("city") and norm(a["city"]) == cn:
                score += 20
            elif a.get("province") and norm(a["province"]) == cn:
                score += 12
        for tok in tokens:
            if tok in hay:
                score += 3 if len(tok) >= 4 else 1
            if a.get("province") and tok == norm(a["province"]):
                score += 6
            if a.get("city") and tok == norm(a["city"]):
                score += 6
            for kws in TYPE_KEYWORDS.values():
                if tok in [norm(k) for k in kws] and any(norm(k) in hay for k in kws):
                    score += 5
        if score:
            scored.append((score, a))
        elif price is not None and not tokens:
            scored.append((1, a))        # جستجوی فقط-قیمت
    scored.sort(key=lambda x: -x[0])
    return [a for _, a in scored[:limit]]

# ---------------- منوها ----------------
def kb(rows):
    return {"inline_keyboard": rows}

def main_menu():
    return kb([
        [{"text": "🏙 استان‌ها", "callback_data": "prov"}, {"text": "🚗 نوع مزایده", "callback_data": "type"}],
        [{"text": "💰 قیمت", "callback_data": "price"}],
        [{"text": "🔔 شهر من / اطلاع‌رسانی", "callback_data": "prefs"}],
        [{"text": "❓ راهنما", "callback_data": "help"}],
    ])

def province_menu():
    rows, row = [], []
    for p in PROVINCES:
        row.append({"text": p, "callback_data": "prov:" + p})
        if len(row) == 2:
            rows.append(row); row = []
    if row: rows.append(row)
    rows.append([{"text": "🔙 بازگشت", "callback_data": "menu"}])
    return kb(rows)

def type_menu():
    rows, row = [], []
    for t in TYPES:
        row.append({"text": t, "callback_data": "type:" + t})
        if len(row) == 2:
            rows.append(row); row = []
    if row: rows.append(row)
    rows.append([{"text": "🔙 بازگشت", "callback_data": "menu"}])
    return kb(rows)

def prefs_menu(prefs):
    city = prefs.get("city") or "—ثبت نشده—"
    onoff = "🔔 روشن" if prefs.get("notif") else "🔕 خاموش"
    return kb([
        [{"text": "🔕 خاموش کردن اطلاع‌رسانی" if prefs.get("notif") else "🔔 روشن کردن اطلاع‌رسانی",
          "callback_data": "toggle"}],
        [{"text": "🗑 پاک کردن شهر من", "callback_data": "clearcity"}],
        [{"text": "🔙 بازگشت", "callback_data": "menu"}],
    ])

def price_menu():
    rows, row = [], []
    for i, (label, lo, hi) in enumerate(PRICE_RANGES):
        row.append({"text": label, "callback_data": "price:%d:%d" % (lo, hi)})
        if len(row) == 2:
            rows.append(row); row = []
    if row: rows.append(row)
    rows.append([{"text": "🔙 بازگشت", "callback_data": "menu"}])
    return kb(rows)

FA_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")

def _toman_value(num, unit):
    v = float(num.replace(",", "") or 0)
    if unit == "میلیارد":
        return v * 1_000_000_000
    if unit == "میلیون":
        return v * 1_000_000
    return v                # عدد بی‌واحد = تومان

def parse_price(text):
    """بازه قیمت به ریال از متن فارسی: «زیر ۵۰۰ میلیون»، «بالای ۲ میلیارد»، «از ۱۰۰ تا ۵۰۰ میلیون»"""
    t = norm(text).translate(FA_DIGITS)
    raw = [(n, u or "") for n, u in re.findall(r'([\d.,]+)\s*(میلیارد|میلیون)?', t)
           if n.replace(",", "")]
    if not raw:
        return None
    # اگر واحد فقط بعد از عدد دوم آمده، اولی همان واحد را به ارث می‌برد («از ۱۰۰ تا ۵۰۰ میلیون»)
    if len(raw) >= 2 and not raw[0][1] and raw[-1][1]:
        raw = [(n, raw[-1][1]) for n, u in raw]
    vals = [_toman_value(n, u) for n, u in raw]
    rial = lambda v: int(v * 10)
    if re.search(r'(زیر|کمتر از|حداکثر)', t) and not re.search(r'از\s*[\d]', t):
        return (0, rial(min(vals)) or 1)
    if re.search(r'(بالای|بیشتر از|بالاتر از)', t):
        return (rial(max(vals)), 10**20)
    if len(vals) >= 2:
        return (rial(min(vals)), rial(max(vals)) or (rial(min(vals)) + 1))
    if re.search(r'تا', t):
        return (0, rial(max(vals)) or 1)
    return None

# ---------------- ذخیره ترجیحات ----------------
def load_prefs():
    try:
        return json.load(open("data/user_prefs.json", encoding="utf-8"))
    except Exception:
        return {}

def save_prefs(prefs):
    json.dump(prefs, open("data/user_prefs.json", "w", encoding="utf-8"), ensure_ascii=False)

# ---------------- اطلاع‌رسانی آگهی‌های جدید شهر کاربر ----------------
def notify_users(auctions):
    prefs = load_prefs()
    dirty = False
    max_no = max((str(a.get("source_no") or "") for a in auctions), default="")
    for uid, p in prefs.items():
        if not p.get("notif") or not p.get("city"):
            continue
        if not member_ok(uid):
            p["last_seen"] = max_no      # عضو نیست: آگهی‌ها را «دیده‌شده» علامت بزن تا بعد از عضویت سیل نباشد
            dirty = True
            continue
        last = p.get("last_seen") or ""
        newer = [a for a in auctions if str(a.get("source_no") or "") > last]
        if not newer:
            continue
        hits = search(newer, "", city=p["city"], limit=100000)
        if p.get("type"):
            hits = [a for a in hits if type_match(a, p["type"])]
        hits = hits[:5]
        if hits:
            body = ("🔔 <b>آگهی‌های جدید «%s»%s</b>\n\n" %
                    (esc(p["city"]), (" — " + esc(p["type"])) if p.get("type") else "")) + \
                   "\n➖➖➖➖➖➖➖\n\n".join(render_hit(a) for a in hits)
            tg("sendMessage", {"chat_id": uid, "text": body, "parse_mode": "HTML",
                               "disable_web_page_preview": True})
        p["last_seen"] = max_no
        dirty = True
    if dirty:
        save_prefs(prefs)

# ---------------- اجرای اصلی ----------------
def main(poll_timeout=0):
    auctions = json.load(open("data/auctions.json", encoding="utf-8"))
    _auctions_cache[0] = auctions
    prefs = load_prefs()
    try:
        bstate = json.load(open("data/bot_state.json", encoding="utf-8"))
    except Exception:
        bstate = {}
    offset = int(bstate.get("update_offset") or 0)
    me = tg("getMe", {})
    print("[diag] getMe ok=%s username=%s" % (me.get("ok"), (me.get("result") or {}).get("username")))
    res = tg("getUpdates", {"offset": offset, "timeout": poll_timeout, "allowed_updates": ["message", "callback_query"]})
    print("[diag] getUpdates ok=%s count=%s desc=%s" % (res.get("ok"), len(res.get("result") or []), res.get("description")))
    if not res.get("ok"):
        print("telegram error:", res.get("description"))
        return
    ups = res.get("result") or []
    last = offset
    cities_archive = {norm(a.get("city")) for a in auctions if a.get("city")}
    cities_archive.discard("")
    changed_prefs = False
    replied = {}          # ضداسپم: حداکثر ۶ پاسخ به هر کاربر در هر اجرا
    mem_cache = {}        # کش عضویت کانال در این چرخه
    join_warned = set()

    for up in ups:
        last = max(last, int(up["update_id"]) + 1)
        uid_p = str((up.get("callback_query") or {}).get("from", {}).get("id") or
                    (up.get("message") or {}).get("chat", {}).get("id") or "")
        if not member_ok(uid_p, mem_cache):
            chat_id = (up.get("message") or {}).get("chat", {}).get("id") or \
                      (up.get("callback_query") or {}).get("message", {}).get("chat", {}).get("id")
            if chat_id and uid_p not in join_warned:
                join_warned.add(uid_p)
                join_prompt(chat_id)
            continue
        p = prefs.setdefault(uid_p, {})
        cb = up.get("callback_query")
        if cb:
            data = cb.get("data") or ""
            mid = cb.get("message", {}).get("message_id")
            chat = cb.get("message", {}).get("chat", {}).get("id")
            def answer(txt=None):
                tg("answerCallbackQuery", {"callback_query_id": cb["id"], "text": txt})
            if data == "menu":
                tg("editMessageReplyMarkup", {"chat_id": chat, "message_id": mid,
                    "reply_markup": main_menu()})
                answer()
            elif data == "help":
                tg("sendMessage", {"chat_id": chat, "text": HELP, "parse_mode": "HTML"}); answer()
            elif data == "prov":
                tg("editMessageReplyMarkup", {"chat_id": chat, "message_id": mid,
                    "reply_markup": province_menu()}); answer()
            elif data == "type":
                tg("editMessageReplyMarkup", {"chat_id": chat, "message_id": mid,
                    "reply_markup": type_menu()}); answer()
            elif data == "price":
                tg("editMessageReplyMarkup", {"chat_id": chat, "message_id": mid,
                    "reply_markup": price_menu()}); answer()
            elif data.startswith("price:"):
                lo, hi = data[6:].split(":")
                hits = search(auctions, "", price=(int(lo), int(hi)), limit=5)
                label = next((lbl for lbl, l2, h2 in PRICE_RANGES if (l2, h2) == (int(lo), int(hi))), "بازه انتخابی")
                body = ("💰 <b>آگهی‌های «%s»</b>\n\n" % esc(label)) + \
                       ("\n➖➖➖➖➖➖➖\n\n".join(render_hit(a) for a in hits)
                        if hits else "❌ آگهی فعالی در این بازه یافت نشد. بازه دیگری امتحان کنید.")
                tg("sendMessage", {"chat_id": chat, "text": body, "parse_mode": "HTML",
                    "disable_web_page_preview": True,
                    "reply_markup": kb([[{"text": "🔙 بازگشت", "callback_data": "price"}]])})
                answer()
            elif data == "prefs":
                city = p.get("city") or "—ثبت نشده—"
                state = "🔔 روشن" if p.get("notif") else "🔕 خاموش"
                tg("sendMessage", {"chat_id": chat,
                    "text": "👤 شهر شما: <b>%s</b>\nاطلاع‌رسانی آگهی‌های جدید: %s" % (esc(city), state),
                    "parse_mode": "HTML", "reply_markup": prefs_menu(p)}); answer()
            elif data == "toggle":
                p["notif"] = not p.get("notif")
                if p["notif"] and not p.get("last_seen"):
                    p["last_seen"] = max((str(a.get("source_no") or "") for a in auctions), default="")
                changed_prefs = True
                answer("🔔 اطلاع‌رسانی روشن شد" if p["notif"] else "🔕 خاموش شد")
                tg("sendMessage", {"chat_id": chat,
                    "text": ("🔔 اطلاع‌رسانی روشن شد. آگهی‌های جدید شهرتان را پیام می‌دهم."
                             if p["notif"] else "🔕 اطلاع‌رسانی خاموش شد.")})
            elif data == "clearcity":
                p.pop("city", None); p["notif"] = False; changed_prefs = True
                answer("پاک شد")
                tg("sendMessage", {"chat_id": chat, "text": "🗑 شهر شما پاک شد.",
                    "reply_markup": main_menu()})
            elif data.startswith("prov:"):
                prov = data[5:]
                hits = search(auctions, "", city=prov, limit=5)
                body = ("🏙 <b>آگهی‌های استان %s</b>\n\n" % esc(prov)) + \
                       ("\n➖➖➖➖➖➖➖\n\n".join(render_hit(a) for a in hits)
                        if hits else "❌ آگهی فعالی یافت نشد.")
                tg("sendMessage", {"chat_id": chat, "text": body, "parse_mode": "HTML",
                    "disable_web_page_preview": True,
                    "reply_markup": kb([[{"text": "🔔 آگهی‌های جدید %s را پیام بده" % prov,
                                          "callback_data": "city:" + prov}],
                                        [{"text": "🔙 بازگشت", "callback_data": "prov"}]])})
                answer()
            elif data.startswith("type:"):
                t = data[5:]
                hits = search(auctions, t, limit=5)
                body = ("🚗 <b>آگهی‌های «%s»</b>\n\n" % esc(t)) + \
                       ("\n➖➖➖➖➖➖➖\n\n".join(render_hit(a) for a in hits)
                        if hits else "❌ نتیجه‌ای یافت نشد.")
                tg("sendMessage", {"chat_id": chat, "text": body, "parse_mode": "HTML",
                    "disable_web_page_preview": True,
                    "reply_markup": kb([[{"text": "🔙 بازگشت", "callback_data": "menu"}]])})
                answer()
            elif data.startswith("citypage:"):
                mid, off = data[9:].rsplit(":", 1)
                cty, _, ftyp = mid.partition("|")
                send_city_page(chat, uid_p, cty, ftyp, int(off))
                answer()
            elif data == "typesel":
                tg("sendMessage", {"chat_id": chat,
                    "text": "🏷 فقط آگهی‌های کدام نوع در شهرتان نمایش داده شود؟",
                    "reply_markup": kb(type_menu_rows(p.get("type") or ""))})
                answer()
            elif data.startswith("pick:"):
                p["type"] = data[5:] or ""
                changed_prefs = True
                if p.get("city"):
                    send_city_page(chat, uid_p, p["city"], p["type"])
                else:
                    answer("ذخیره شد ✅ — حالا نام شهرتان را بنویسید")
                    tg("sendMessage", {"chat_id": chat,
                        "text": "✅ نوع آگهی ثبت شد. حالا <b>نام شهرتان را بنویسید</b> تا آگهی‌ها فیلتر شوند.\n"
                                "مثال: <code>مشهد</code> یا <code>مشهد سیم کارت</code>", "parse_mode": "HTML"})
                answer()
            elif data.startswith("city:"):
                city = data[5:]
                p["city"] = city
                p["notif"] = True
                if not p.get("last_seen"):
                    p["last_seen"] = max((str(a.get("source_no") or "") for a in auctions), default="")
                changed_prefs = True
                answer("ثبت شد ✅")
                tg("sendMessage", {"chat_id": chat,
                    "text": "✅ شهر شما <b>%s</b> ثبت شد و اطلاع‌رسانی روشن است.\n"
                            "از این به بعد آگهی‌های جدید آن شهر را پیام خصوصی می‌دهم.\n"
                            "👇 آگهی‌های فعلی آرشیو:" % esc(city),
                    "parse_mode": "HTML"})
                send_city_page(chat, uid_p, city, p.get("type") or "", 0)
            continue

        msg = up.get("message") or {}
        chat = msg.get("chat", {}).get("id")
        text = (msg.get("text") or "").strip()
        if not chat or not text:
            continue
        replied[str(chat)] = replied.get(str(chat), 0) + 1
        if replied[str(chat)] > 6:
            continue
        low = text.lower()
        if low.startswith("/start"):
            payload = text[6:].strip()
            if payload in ("notif", "city", "شهر"):
                tg("sendMessage", {"chat_id": chat,
                    "text": "🔔 نام شهر یا استان خود را بنویسید تا ثبت شود و آگهی‌های جدیدش را پیام خصوصی بگیرید.\n"
                            "مثال: <b>مشهد</b>", "parse_mode": "HTML"})
                continue
            tg("sendMessage", {"chat_id": chat, "text": HELP, "parse_mode": "HTML",
                               "reply_markup": main_menu()})
            continue
        if low in ("/help", "help", "راهنما"):
            tg("sendMessage", {"chat_id": chat, "text": HELP, "parse_mode": "HTML"})
            continue
        # تشخیص شهر/استان در متن آزاد برای به‌خاطرسپاری
        remembered = None
        for tok in text.split():
            tn = norm(tok)
            if tn in [norm(x) for x in PROVINCES]:
                remembered = tok; break
            if tn in cities_archive:
                remembered = tok; break
        if remembered:
            p["city"] = remembered
            p["notif"] = True
            dtype = detect_type(text)
            if dtype:
                p["type"] = dtype
            if not p.get("last_seen"):
                p["last_seen"] = max((str(a.get("source_no") or "") for a in auctions), default="")
            changed_prefs = True
            tg("sendMessage", {"chat_id": chat,
                "text": "✅ <b>%s</b> به‌عنوان شهر/استان شما ثبت شد و اطلاع‌رسانی روشن است.\n"
                        "%s👇 آگهی‌های فعلی آرشیو:" %
                        (esc(remembered),
                         ("🏷 فیلتر نوع: <b>%s</b>\n" % esc(dtype)) if dtype else ""),
                "parse_mode": "HTML"})
            send_city_page(chat, uid_p, remembered, p.get("type") or "", 0)
            continue          # جستجوی عمومی لازم نیست؛ صفحه شهر نشان داده شد
        hits = search(auctions, text, price=parse_price(text), limit=5)
        if not hits:
            if parse_price(text):
                tg("sendMessage", {"chat_id": chat,
                    "text": "❌ آگهی فعالی با این فیلترها یافت نشد.\n"
                            "💡 بازه قیمت را بزرگ‌تر کنید یا کلمه کوتاه‌تری بنویسید."})
            else:
                tg("sendMessage", {"chat_id": chat,
                    "text": "❌ نتیجه‌ای یافت نشد. عبارت کوتاه‌تری امتحان کنید؛ مثلا: خودرو، زمین، مشهد\n"
                            "💡 برای فیلتر قیمت می‌توانید بنویسید: «خودرو زیر ۵۰۰ میلیون»"})
            continue
        body = ("🔎 <b>%d نتیجه برای «%s»</b>\n\n" % (len(hits), esc(text))) + \
               ("\n➖➖➖➖➖➖➖\n\n".join(render_hit(a) for a in hits))
        if parse_price(text):
            body += "\n\n💰 فیلتر قیمت اعمال شد."
        tg("sendMessage", {"chat_id": chat, "text": body, "parse_mode": "HTML",
                           "disable_web_page_preview": True})
        if not p.get("city") and len(text.split()) <= 2 and not low.startswith("/"):
            tg("sendMessage", {"chat_id": chat,
                "text": "💡 اگر می‌خواهید آگهی‌های جدید یک شهر را خودکار بگیرید، فقط نام شهر را بنویسید؛ مثلا: مشهد"})

    if last != offset:
        bstate["update_offset"] = last
        json.dump(bstate, open("data/bot_state.json", "w", encoding="utf-8"), ensure_ascii=False)
        print("[diag] offset advanced to", last)
    else:
        print("[diag] offset unchanged")
    try:
        notify_users(auctions)
    except Exception as e:
        import traceback; traceback.print_exc()
    if changed_prefs:
        save_prefs(prefs)

if __name__ == "__main__":
    main()
