"""Deterministic, read-only planning. Never create a plan without a separate request."""
import re
from datetime import date, datetime, time, timedelta

from core import (TZ, available_slots, blocked_intervals, month_shift, next_release,
                  parse_date, release_for_meal, search)
from seed import DEFAULT_PREFS

FREQUENCIES = ("每週一次", "每兩週一次", "每月一次", "每三個月一次")
WEEKDAYS = ("週末晚餐", "週末午餐", "不限日期晚餐", "不限日期午餐")
MODES = ("WALK", "TRANSIT", "DRIVE")


def _check_bounds(item):
    if item["frequency"] not in FREQUENCIES or item["weekday"] not in WEEKDAYS:
        raise ValueError("不支援的頻率或用餐時段")
    if not 0 <= int(item.get("min_budget", 0)) <= int(item["budget"]) <= 100000:
        raise ValueError("每人預算應介於 0 至 100,000 元，且上限不低於下限")


def validate_preferences(previous, data):
    settings = {**previous, **{k: v for k, v in data.items() if k in DEFAULT_PREFS}}
    for key in ("budget", "max_travel", "people", "notify_limit"):
        settings[key] = int(settings[key])
    _check_bounds(settings)
    if not (1 <= settings["max_travel"] <= 180 and 1 <= settings["people"] <= 20
            and 1 <= settings["notify_limit"] <= 14 and settings["mode"] in MODES):
        raise ValueError("偏好數值超出範圍，或交通方式不支援")
    if not isinstance(settings["proactive"], bool):
        raise ValueError("請設定是否接受主動規劃")
    if not isinstance(settings["origin"], str) or len(settings["origin"]) > 200:
        raise ValueError("出發地請勿超過 200 字")
    for field in ("quiet_start", "quiet_end"):
        if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", settings[field]):
            raise ValueError("安靜時段請使用 24 小時制，例如 22:00")
    if settings["snooze_until"]:
        settings["snooze_until"] = date.fromisoformat(settings["snooze_until"]).isoformat()
    if not isinstance(settings["busy"], list) or len(settings["busy"]) > 100:
        raise ValueError("忙碌區間格式錯誤")
    blocked_intervals(settings["busy"], [])
    if not isinstance(settings["goals"], list) or len(settings["goals"]) > 12:
        raise ValueError("最多 12 組用餐目標")
    goals, seen = [], set()
    for raw in settings["goals"]:
        item = dict(id=str(raw["id"]).strip(), name=str(raw["name"]).strip(),
                    budget=int(raw["budget"]), min_budget=int(raw.get("min_budget", 0)),
                    category=str(raw.get("category", "")).strip(), frequency=raw["frequency"],
                    enabled=raw.get("enabled", True), weekday=raw["weekday"])
        _check_bounds(item)
        if not item["name"] or len(item["name"]) > 80 or len(item["category"]) > 30:
            raise ValueError("請確認目標名稱或料理類別")
        if not item["id"] or len(item["id"]) > 80 or item["id"] in seen or not isinstance(item["enabled"], bool):
            raise ValueError("目標識別碼或啟用狀態錯誤")
        goals.append(item)
        seen.add(item["id"])
    settings["goals"] = goals
    return settings


def release_info(rule, at, current):
    if at:
        meal = parse_date(at)
        opening = release_for_meal(rule, meal)
        if opening >= meal:
            raise ValueError("開放時間不早於用餐時間，請確認訂位規則")
    else:
        opening = next_release(rule, current)
    if opening is None:
        return {"release": None, "opened": True, "remind_at": ""}
    opened = opening <= current
    return dict(release=opening.isoformat(), opened=opened,
                remind_at="" if opened else (opening - timedelta(minutes=15)).isoformat())


def _period(data, frequency, today):
    first = today + timedelta(days=1)
    if data.get("next_month"):
        first = month_shift(today.replace(day=1), 1)
        last = month_shift(first, 1) - timedelta(days=1)
    elif data.get("custom"):
        last = today + timedelta(days=45)
    elif frequency in FREQUENCIES[:2]:
        last = today + timedelta(days=7 if frequency == "每週一次" else 14)
    else:
        last = month_shift(today, 1 if frequency == "每月一次" else 3)
    if data.get("start"):
        first = date.fromisoformat(data["start"])
    if data.get("end"):
        last = date.fromisoformat(data["end"])
    if first < today or first > last or (last - today).days > 366:
        raise ValueError("請選擇未來一年內的有效用餐期間")
    return first, last


def _covered(plans, current, first, last, goal, goal_id):
    for plan in plans:
        at = parse_date(plan["at"])
        if plan["status"] not in ("proposed", "booked") or at <= current:
            continue
        if not first <= at.date() <= last:
            continue
        if not goal_id or plan.get("goal_id") == goal_id:
            return True
        if (not plan.get("goal_id") and plan.get("price") is not None
                and goal["min_budget"] <= plan["price"] <= goal["budget"]
                and (not goal.get("category") or plan.get("category") == goal["category"])):
            return True
    return False


def _options(restaurant, slots, current):
    options = []
    rule = restaurant.get("rule")
    for at in slots:
        option = dict(restaurant_id=restaurant["id"], at=at, release="", remind_at="", note="")
        if rule and (rule.get("verified") or restaurant.get("demo")):
            try:
                option.update(release_info(rule, at, current))
            except ValueError as exc:
                # A one-off announcement only applies to its explicit period.
                if rule.get("type") == "once":
                    continue
                option["note"] = str(exc)
            else:
                option["note"] = "已開放，空位待確認" if option["opened"] else "尚未開放，空位待確認"
                if restaurant.get("demo"):
                    option["note"] = "模擬規則：" + option["note"]
        elif rule:
            option["note"] = "規則未核對，無法設定開放提醒"
        else:
            option["note"] = restaurant.get("reservation", "訂位資訊待確認")
        options.append(option)
    return options


def _filter_travel(records, settings, data, demo, config, route_tool):
    strict = data.get("max_travel") not in ("", None)
    warning = ""
    lookup = {}
    if records and settings["origin"] and (demo or config["routes"]):
        try:
            for offset in range(0, len(records), 20):
                group = records[offset:offset+20]
                result = route_tool(settings["origin"], group, settings["mode"])
                for route in result["routes"]:
                    if route.get("minutes") is not None and route.get("condition") == "ROUTE_EXISTS":
                        lookup[route["restaurant_id"]] = route["minutes"]
        except ValueError as exc:
            warning = str(exc)
    kept = []
    for item in records:
        minutes = lookup.get(item["id"])
        if minutes is None:
            if not warning:
                warning = "部分交通時間未取得。" + ("已排除未確認項目。" if strict else "暫依設定上限保留交通時間，出發前請再確認。")
            if strict:
                continue
        elif minutes > settings["max_travel"]:
            continue
        kept.append(dict(item, minutes=minutes))
    if demo:
        warning = "交通時間為模擬值。" + warning
    elif lookup:
        warning = "Google Maps 交通估計僅供規劃，出發前請更新。" + warning
    return kept, warning


def propose(data, *, settings, restaurants, feedback, plans, config, current,
            calendar_tool, route_tool):
    """Plan a rolling goal window, next calendar month or explicit date range."""
    goal_id = str(data.get("goal_id") or "")
    goal = {}
    if goal_id:
        goal = next((g for g in settings["goals"] if g["id"] == goal_id), None)
        if not goal:
            raise ValueError("找不到指定的用餐目標")
    options = dict(settings, **goal)
    for key in ("min_budget", "budget", "weekday", "category", "max_travel", "mode", "origin"):
        if data.get(key) not in (None, ""):
            options[key] = data[key]
    options["max_travel"] = int(options["max_travel"])
    if not 1 <= options["max_travel"] <= 180 or options["mode"] not in MODES:
        raise ValueError("交通條件不正確")
    if data.get("custom") and data.get("budget") in ("", None) and not goal_id:
        options["budget"] = 100000
    _check_bounds(options)
    first, last = _period(data, options["frequency"], current.date())
    result = dict(goal_id=goal_id, slots=[], restaurants=[], options=[], covered=False,
                  start=first.isoformat(), end=last.isoformat(), source="手動忙碌區間",
                  warning="未連接行事曆，請自行確認候選時段。")
    coverage_start = first if data.get("next_month") or data.get("start") else current.date()
    if not data.get("custom") and _covered(plans, current, coverage_start, last, goal, goal_id):
        result.update(covered=True, source="既有用餐計畫", warning="這段期間已有安排，未重複推薦。")
        return result

    busy = list(settings["busy"])
    if config["calendar"]:
        # Include the commute on both sides, even around midnight.
        begin = datetime.combine(first, time.min, TZ) - timedelta(hours=4)
        finish = datetime.combine(last, time.max, TZ) + timedelta(hours=5)
        try:
            busy += calendar_tool(begin.isoformat(), finish.isoformat())
            blocked_intervals(busy, [])
        except (ValueError, TypeError, KeyError):
            result.update(source="行事曆查詢失敗", warning="無法確認忙碌時段，請檢查授權後重試。")
            return result
        result.update(source="Google Calendar＋手動忙碌區間", warning="未記錄活動不代表一定有空，請自行確認。")

    slots = available_slots(busy, plans, options, current, start=first, end=last, limit=366)
    if not slots:
        result["warning"] += " 這段期間找不到符合的時段。"
        return result
    filters = {"budget": options["budget"], "category": options.get("category")}
    candidates, _ = search(restaurants, filters, feedback=feedback)
    records = [r for r in candidates if r["price"] >= int(options.get("min_budget", 0))
               and ("ids" not in data or r["id"] in data["ids"])]
    # Honor recent feedback and avoid suggesting an existing plan twice.
    upcoming = {p["restaurant_id"] for p in plans if p["status"] in ("proposed", "booked")
                and parse_date(p["at"]) >= current}
    if not data.get("custom"):
        records = [r for r in records if r["id"] not in upcoming]
    # Limit integration cost. Only query more candidates when the previous
    # batch produced fewer than three restaurants with feasible dates.
    warnings = []
    for offset in range(0, len(records), 20):
        eligible, travel_warning = _filter_travel(records[offset:offset+20], options, data,
                                                 config["demo"], config, route_tool)
        if travel_warning and travel_warning not in warnings:
            warnings.append(travel_warning)
        for restaurant in eligible:
            pairs = _options(restaurant, slots, current)
            if not pairs:
                continue
            if not result["slots"]:
                result["slots"] = [o["at"] for o in pairs[:4]]
            # The UI lets users choose either field independently. Expose
            # just restaurants feasible for every displayed candidate date.
            valid = [o for o in pairs if o["at"] in result["slots"]]
            if len(valid) != len(result["slots"]):
                continue
            result["options"].extend(valid)
            result["restaurants"].append(restaurant)
            if len(result["restaurants"]) >= 3:
                break
        if len(result["restaurants"]) >= 3:
            break
    if warnings:
        result["warning"] += " " + " ".join(warnings)
    if not result["restaurants"]:
        result["warning"] += " 找不到符合條件的餐廳，請調整預算、交通或日期。"
    return result
