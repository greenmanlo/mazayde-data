# -*- coding: utf-8 -*-
"""ربات جستجوی «مزایده یاب»: پیام‌های کاربران را می‌خواند و از آرشیو جستجو می‌کند.
روی GitHub Actions هر ۵ دقیقه اجرا می‌شود (getUpdates + ذخیره offset در ریپو)."""
import json, os, re, urllib.request, urllib.error

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN") or json.load(open("config.json", encoding="utf-8"))["bot_token"]
HELP = """🔍 <b>جستجو در مزایده یاب</b>

هر چیزی که می‌خواهید بنویسید تا در آرشیو جستجو شود. نمونه‌ها:
• خودرو
• اصفهان زمین
• سیم کارت
• تهران منزل مسکونی

راهنمایی: نام استان/شهر و نوع مزایده را با هم بنویسید.
نتایج تازه‌ترین آگهی‌های منطبق هستند (حداکثر ۵ مورد)."""

def tg(method, body):
    req = urllib.request.Request("https://api.telegram.org/bot" + BOT_TOKEN + "/" + method,
        data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        return json.loads(urllib.request.urlopen(req, timeout=30).read())
    except urllib.error.HTTPError as e:
        return json.loads(e.read())

def esc(t):
    return str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def fmt_num(n):
    try:
        return "{:,}".format(int(n)).replace(",", "،")
    except (TypeError, ValueError):
        return str(n)

def norm(s):
    s = str(s or "").lower()
    s = re.sub("[\u200c\u200f\u200e]", " ", s)
    s = re.sub("[يى]", "ی", s)
    s = re.sub("[ك]", "ک", s)
    s = re.sub("[أإآ]", "ا", s)
    s = re.sub("ه\u200c", " ", s)
    return re.sub("\\s+", " ", s).strip()

TYPE_KEYWORDS = {
    "خودرو": ["خودرو", "خودکار", "سواری", "وانت", "موتورسیکلت"],
    "املاک": ["ملک", "زمین", "آپارتمان", "منزل", "مسکونی", "عرصه", "اعیان", "ایاب", "ساختمان", "باغ", "مرغداری"],
    "سیم کارت": ["سیم کارت", "سیمکارت", "خط موبایل", "رهمند"],
    "شخصی": ["اموال شخصی", "شخصی"],
    "تملیکی": ["تملیکی", "مسترد"],
    "کالا": ["کالا", "تجهیزات", "دستگاه", "موتور برق"],
    "خوراکی": ["خواربار", "غله", "خوراکی", "نخود", "لوبیا", "برنج"],
    "اوراق": ["اوراق", "ضبط", "کاغذ", "دفترچه"],
}

def search(auctions, query):
    q = norm(query)
    if not q:
        return []
    tokens = q.split(" ")
    scored = []
    for a in auctions:
        if not a.get("title"):
            continue
        hay = norm(" ".join([a.get("title") or "", a.get("organization") or "", a.get("description") or "",
                             a.get("province") or "", a.get("city") or "", a.get("board_name") or ""]))
        score = 0
        for tok in tokens:
            if len(tok) < 2:
                continue
            if tok in hay:
                score += 3 if len(tok) >= 4 else 1
            if a.get("province") and tok == norm(a["province"]):
                score += 6
            if a.get("city") and tok == norm(a["city"]):
                score += 6
            for typ, kws in TYPE_KEYWORDS.items():
                if tok == norm(typ) or tok in [norm(k) for k in kws]:
                    if any(norm(k) in hay for k in kws):
                        score += 5
        if score:
            scored.append((score, a))
    scored.sort(key=lambda x: (-x[0], str(x[1].get("source_no")), ), reverse=False)
    scored.sort(key=lambda x: x[0], reverse=True)
    return [a for _, a in scored[:5]]

def render_hit(a):
    lines = ["📋 <b>%s</b>" % esc(a.get("title") or "—")]
    loc = " — ".join(x for x in [a.get("province") or "", a.get("city") or "" if a.get("city") != a.get("province") else ""] if x)
    if loc: lines.append("📍 " + esc(loc))
    if a.get("organization"): lines.append("🏢 " + esc(a["organization"]))
    if a.get("description"): lines.append("🏷 " + esc(a["description"]))
    if a.get("base_price"): lines.append("💰 قیمت پایه: %s ریال" % fmt_num(a["base_price"]))
    if a.get("deadline_date"): lines.append("⏰ مهلت: %s" % esc(a["deadline_date"]))
    lines.append("🔢 <code>%s</code>" % esc(a.get("source_no") or ""))
    return "\n".join(lines)

def main():
    auctions = json.load(open("data/auctions.json", encoding="utf-8"))
    try:
        bstate = json.load(open("data/bot_state.json", encoding="utf-8"))
    except Exception:
        bstate = {}
    offset = int(bstate.get("update_offset") or 0)
    res = tg("getUpdates", {"offset": offset, "timeout": 0, "allowed_updates": ["message"]})
    if not res.get("ok") or not res.get("result"):
        print("no updates")
        return
    last = offset
    for up in res["result"]:
        last = max(last, int(up["update_id"]) + 1)
        msg = up.get("message") or {}
        chat = msg.get("chat", {}).get("id")
        text = (msg.get("text") or "").strip()
        if not chat or not text:
            continue
        low = text.lower()
        if low in ("/start", "/help", "help", "راهنما"):
            tg("sendMessage", {"chat_id": chat, "text": HELP, "parse_mode": "HTML",
                               "disable_web_page_preview": True})
            continue
        hits = search(auctions, text)
        if not hits:
            tg("sendMessage", {"chat_id": chat,
                "text": "❌ نتیجه‌ای یافت نشد.\n\n" + esc("عبارت کوتاه‌تری امتحان کنید؛ مثلا: خودرو، زمین، اصفهان، سیم کارت")})
            continue
        body = ("🔎 <b>%d نتیجه برای «%s»</b>\n\n" % (len(hits), esc(text))) + \
               ("\n➖➖➖➖➖➖➖\n\n".join(render_hit(a) for a in hits))
        tg("sendMessage", {"chat_id": chat, "text": body, "parse_mode": "HTML",
                           "disable_web_page_preview": True})
    if last != offset:
        bstate["update_offset"] = last
        json.dump(bstate, open("data/bot_state.json", "w", encoding="utf-8"),
                  ensure_ascii=False)
        print("offset advanced to", last)
        # کامیت offset تا پیام‌ها دوباره پردازش نشوند
        import subprocess
        subprocess.run(["git", "config", "user.name", "bot"], check=False)
        subprocess.run(["git", "config", "user.email", "bot@users.noreply.github.com"], check=False)
        subprocess.run(["git", "add", "data/bot_state.json"], check=False)
        subprocess.run(["git", "commit", "-m", "bot offset"], check=False)
        subprocess.run(["git", "push"], check=False)

if __name__ == "__main__":
    main()
