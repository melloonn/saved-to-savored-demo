"""Deterministic scheduling and restaurant constraints, independent of the UI/LLM."""
import calendar
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Taipei")


def now():
    return datetime.now(TZ)


def parse_date(value):
    result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return result.replace(tzinfo=TZ) if result.tzinfo is None else result.astimezone(TZ)


def month_shift(d, months):
    y, m = divmod(d.year * 12 + d.month - 1 + months, 12)
    m += 1
    return d.replace(year=y, month=m, day=min(d.day, calendar.monthrange(y, m)[1]))


def check_rule(rule):
    """Validate once for ingestion, and again for legacy / ad-hoc requests."""
    if not isinstance(rule, dict):
        raise ValueError("訂位規則格式錯誤")
    kind = rule.get("type")
    if kind == "once":
        opening = parse_date(rule["at"])
        start, end = rule.get("start"), rule.get("end")
        if bool(start) != bool(end):
            raise ValueError("單次開放的用餐期間請同時填寫起、迄日期")
        if start:
            first, last = date.fromisoformat(start), date.fromisoformat(end)
            if last < first or opening.date() > last:
                raise ValueError("單次開放的用餐期間與開放時間不符")
        return
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", str(rule.get("time", "12:00"))):
        raise ValueError("開放時間格式錯誤")
    if kind == "monthly":
        if not 1 <= int(rule.get("months", 1)) <= 12:
            raise ValueError("開放月份需介於 1～12")
        if not 1 <= int(rule["day"]) <= 31:
            raise ValueError("每月日期需介於 1～31")
    elif kind == "rolling":
        if not 1 <= int(rule["days"]) <= 366:
            raise ValueError("滾動天數需介於 1～366")
    else:
        raise ValueError("不支援的訂位規則")


def next_release(rule, current=None):
    """Next reminder trigger, not an assertion of table inventory."""
    current = current or now()
    check_rule(rule)
    kind = rule["type"]
    if kind == "once":
        result = parse_date(rule["at"])
        return result if result > current else None
    hour, minute = map(int, rule.get("time", "12:00").split(":"))
    if kind == "rolling":
        result = current.replace(hour=hour, minute=minute, second=0, microsecond=0)
        return result if result > current else result + timedelta(days=1)
    if kind == "monthly":
        day = int(rule["day"])
        for offset in range(14):
            target = month_shift(current.replace(day=1), offset)
            # A rule on the 31st skips short months. Do not invent a month-end exception.
            if day <= calendar.monthrange(target.year, target.month)[1]:
                target = target.replace(day=day, hour=hour, minute=minute, second=0, microsecond=0)
                if target > current:
                    return target
    raise ValueError("不支援的訂位規則")


def release_for_meal(rule, meal):
    """Inverse of the explicitly supported rule, for a specific dining date."""
    check_rule(rule)
    if rule["type"] == "once":
        if rule.get("start") and not (date.fromisoformat(rule["start"]) <= meal.date() <= date.fromisoformat(rule["end"])):
            raise ValueError("這天不在公告的用餐期間內")
        return parse_date(rule["at"])
    hour, minute = map(int, rule.get("time", "12:00").split(":"))
    if rule["type"] == "monthly":
        months = int(rule.get("months", 1))
        month = month_shift(meal.replace(day=1), -months)
        day = int(rule["day"])
        if day > calendar.monthrange(month.year, month.month)[1]:
            raise ValueError("該月沒有指定開放日，請向店家確認例外規則")
        return month.replace(day=day, hour=hour, minute=minute, second=0, microsecond=0)
    if rule["type"] == "rolling":
        # This app's rolling rule explicitly includes the release day as day one.
        return (meal-timedelta(days=int(rule["days"])-1)).replace(hour=hour, minute=minute, second=0, microsecond=0)
    raise ValueError("不支援的訂位規則")


def search(restaurants, filters=None, query="", feedback=None):
    filters = dict(filters or {})
    feedback = feedback or {}
    areas = [(query.rfind(area),area) for area in ["中山區", "大同區", "大安區", "信義區", "松山區"] if area in query]
    if areas:
        filters["area"] = max(areas)[1]
    aliases = {"拉麵":"拉麵", "咖啡":"咖啡廳", "甜點":"咖啡廳", "義大利":"義式", "義式":"義式", "燒肉":"燒肉", "火鍋":"火鍋", "早午餐":"早午餐", "日式":"日式", "壽司":"日式", "咖哩":"日式"}
    excluded = list(filters.get("exclude_categories", []))
    categories = []
    for word, category in aliases.items():
        if re.search(r"(?:不要|不吃|排除)\s*" + word, query):
            excluded.append(category)
        elif word in query:
            categories.append((query.rfind(word),category))
    if categories:
        filters["category"] = max(categories)[1]
    amounts = list(re.finditer(r"(?:預算\s*|每人\s*|[NT$＄]\s*)(\d[\d,]*)|([\d,]+)\s*(?:元|塊)(?:以內|以下|內)?", query))
    if amounts:
        amount = amounts[-1]
        filters["budget"] = int((amount.group(1) or amount.group(2)).replace(",", ""))
    budget = int(filters["budget"]) if filters.get("budget") not in (None, "") else None
    result = []
    for r in restaurants:
        if filters.get("real_only") and r.get("demo"):
            continue
        if filters.get("area") not in (None, "", "全部地區") and r["area"] != filters["area"]:
            continue
        category = filters.get("category")
        if category and category != "全部料理" and r["category"] != category and not (category == "日式" and r["category"] == "拉麵"):
            continue
        if r["category"] in excluded or (budget is not None and (r["price"] is None or r["price"] > budget)):
            continue
        status = feedback.get(str(r["id"]), {})
        if status.get("disliked"):
            continue
        haystack = r["note"] + " ".join(r["tags"]) + r["dish"]
        score = sum(2 for word in ["一人", "朋友", "慶祝", "安靜", "熱湯", "週末", "咖哩"] if word in query and word in haystack)
        score += 2 if status.get("liked") else 0
        score -= 2 if status.get("visited") else 0
        score -= 3 if status.get("skipped") else 0
        result.append(dict(r, score=score, feedback=status))
    result.sort(key=lambda r: (-r["score"], r["id"]))
    if any(word in query for word in ("便宜", "平價", "省錢")):
        result.sort(key=lambda r: (r["price"] is None, r["price"] or 0, -r["score"]))
    return result, filters


def meal_interval(at, minutes):
    """Closed-open interval: outbound + 15 min grace, 2 h meal, return."""
    return at - timedelta(minutes=minutes+15), at + timedelta(minutes=120+minutes)


def blocked_intervals(busy, plans, default_minutes=45):
    blocked = []
    for item in busy:
        start, end = parse_date(item["start"]), parse_date(item["end"])
        if end <= start:
            raise ValueError("忙碌區間結束需晚於開始")
        blocked.append((start, end))
    for plan in plans:
        if plan["status"] in ("proposed", "booked"):
            blocked.append(meal_interval(parse_date(plan["at"]), int(plan.get("max_travel", default_minutes))))
    return blocked


def conflicts(at, minutes, blocked):
    start, end = meal_interval(at, minutes)
    return any(start < busy_end and end > busy_start for busy_start, busy_end in blocked)


def available_slots(busy, plans, prefs, current=None, *, start=None, end=None, limit=4):
    """Only produce candidates; never infer consent from an unblocked interval."""
    current = current or now()
    minutes = int(prefs.get("max_travel", 45))
    blocked = blocked_intervals(busy, plans, minutes)
    day = start or current.date() + timedelta(days=1)
    last = end or current.date() + timedelta(days=45)
    result = []
    weekday = prefs.get("weekday", "週末晚餐")
    while day <= last and len(result) < limit:
        if "週末" not in weekday or day.weekday() >= 5:
            meal = datetime(day.year, day.month, day.day, 12 if "午餐" in weekday else 18, tzinfo=TZ)
            if meal > current and not conflicts(meal, minutes, blocked):
                result.append(meal.isoformat())
        day += timedelta(days=1)
    return result
