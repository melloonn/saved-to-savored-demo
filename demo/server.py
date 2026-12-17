#!/usr/bin/env python3
"""Single-user local FastAPI app. Run the built web client with python server.py."""
import json
import hashlib
import logging
import os
import secrets
import sqlite3
import threading
import sys
from collections import defaultdict
from contextlib import asynccontextmanager, contextmanager
from datetime import timedelta
from pathlib import Path

if sys.platform != "emscripten":
    from fastapi import FastAPI, Request
    from fastapi.responses import FileResponse, JSONResponse
    from fastapi.staticfiles import StaticFiles
    from starlette.concurrency import run_in_threadpool

import integrations
from core import blocked_intervals, conflicts, meal_interval, now, parse_date
from importer import MAX_ARCHIVE_BYTES, MAX_IMPORT_ROWS, preview as import_preview, preview_archive, preview_links
from integrations import ai_recommend, calendar_busy, place_details
from planner import propose, release_info, validate_preferences
from records import collection_identity, same_place, update_feedback, validate_restaurant
from seed import RESTAURANTS, DEFAULT_PREFS
from demo_catalog import PUBLIC_CATALOG

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "frontend" / "dist"
CSRF = secrets.token_urlsafe(32)
LOG = logging.getLogger("uvicorn.error")


def load_env():
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text().splitlines():
            if line.strip() and not line.lstrip().startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


load_env()
DB = Path(os.getenv("MEAL_DB") or (ROOT / ".data" / "app.sqlite3"))


@contextmanager
def connection(*, write=False):
    """Close even on exceptions. Lock before a read/modify/write to avoid racing tabs."""
    conn = sqlite3.connect(DB, timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            if write:
                conn.execute("BEGIN IMMEDIATE")
            yield conn
    finally:
        conn.close()


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False)


def init_db():
    DB.parent.mkdir(exist_ok=True, mode=0o700, parents=True)
    with connection() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS restaurants (id INTEGER PRIMARY KEY, data TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, data TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS plans (id INTEGER PRIMARY KEY, data TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS feedback (restaurant_id INTEGER PRIMARY KEY, data TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS notices (key TEXT PRIMARY KEY, data TEXT NOT NULL);
        """)
        db.execute("BEGIN IMMEDIATE")
        db.execute("INSERT OR IGNORE INTO settings VALUES ('preferences', ?)", (encode(DEFAULT_PREFS),))
        db.execute("INSERT OR IGNORE INTO settings VALUES ('initialized', 'true')")
        # One additive, idempotent update of the previous eight sample entries.
        # Do not replace any user-edited fields or renumber existing favorites.
        if not db.execute("SELECT 1 FROM settings WHERE key='demo_v3'").fetchone():
            demos = {r["name"]: r for r in _rows(db, "restaurants") if r.get("demo")}
            fixtures = [] if os.getenv("MEAL_CASE_DEMO") == "1" else RESTAURANTS
            for index, r in enumerate(fixtures):
                saved = (now() - timedelta(days=180 - 6*index)).date().isoformat()
                old = demos.get(r["name"])
                if old:
                    rid = old.pop("id")
                    old.setdefault("saved_at", saved)
                    if not {"熟食", "生食"}.intersection(old["tags"]) and old["dish"] == r["dish"]:
                        old["tags"] += [tag for tag in r["tags"] if tag in ("熟食", "生食")]
                    db.execute("UPDATE restaurants SET data=? WHERE id=?", (encode(old), rid))
                else:
                    item = dict(r, demo=True, address="台北市" + r["area"], place_id="", maps_url="",
                                saved_at=saved, source="虛構示範資料", rule_source="示範規則，未查證", rule_checked="")
                    db.execute("INSERT INTO restaurants(data) VALUES (?)", (encode(item),))
            db.execute("INSERT INTO settings VALUES ('demo_v3', 'true')")
        if os.getenv("MEAL_CASE_DEMO") == "1" and not db.execute(
            "SELECT 1 FROM settings WHERE key='case_demo_v2'"
        ).fetchone():
            existing = {r["name"]: r["id"] for r in _rows(db, "restaurants")
                        if r.get("demo") and r.get("case_study")}
            for entry in PUBLIC_CATALOG:
                item = {**entry, "demo": True, "case_price": entry["price"] is not None,
                        "saved_at": now().date().isoformat()}
                rid = existing.get(item["name"])
                if rid is None:
                    db.execute("INSERT INTO restaurants(data) VALUES (?)", (encode(item),))
                else:
                    db.execute("UPDATE restaurants SET data=? WHERE id=?", (encode(item), rid))
            db.execute("INSERT INTO settings VALUES ('case_demo_v2', 'true')")
    DB.chmod(0o600)


def _rows(db, table):
    if table not in ("restaurants", "plans", "notices"):
        raise ValueError("資料表錯誤")
    pk = "key" if table == "notices" else "id"
    return [{**json.loads(row["data"]), pk: row[pk]} for row in db.execute("SELECT * FROM " + table)]


def read_rows(table):
    with connection() as db:
        return _rows(db, table)


def _prefs(db):
    record = db.execute("SELECT data FROM settings WHERE key='preferences'").fetchone()
    return {**DEFAULT_PREFS, **json.loads(record[0])}


def prefs():
    with connection() as db:
        return _prefs(db)


def _feedback(db):
    return {str(row[0]): json.loads(row[1]) for row in db.execute("SELECT * FROM feedback")}


def feedback():
    with connection() as db:
        return _feedback(db)


def config(demo=None):
    if demo is None:
        demo = all(r.get("demo") for r in read_rows("restaurants"))
    return dict(demo=demo, csrf=CSRF, maps_key=os.getenv("GOOGLE_MAPS_BROWSER_KEY", ""),
                maps_id=os.getenv("GOOGLE_MAPS_MAP_ID", "") or "DEMO_MAP_ID",
                routes=bool(os.getenv("GOOGLE_MAPS_SERVER_KEY")),
                calendar=integrations.calendar_configured(), ai=integrations.ai_configured(),
                ai_model=os.getenv("AI_MODEL", ""))


def snapshot(*, all_restaurants=False):
    with connection() as db:
        db.execute("BEGIN")
        rows = _rows(db, "restaurants")
        demo = all(r.get("demo") for r in rows)
        active = {r["id"]: r for r in rows if bool(r.get("demo")) == demo}
        plans = [p for p in _rows(db, "plans") if p["restaurant_id"] in active]
        plan_ids = {p["id"] for p in plans}
        notices = [n for n in _rows(db, "notices")
                   if (n["plan_id"] in plan_ids if "plan_id" in n else n.get("demo", demo) == demo)]
        notices.sort(key=lambda item: item["created"], reverse=True)
        records = {rid: f for rid, f in _feedback(db).items() if int(rid) in active}
        return dict(restaurants=rows if all_restaurants else list(active.values()),
                    plans=plans, preferences=_prefs(db), feedback=records, notices=notices,
                    config=config(demo), today=now().date().isoformat())


def planning(data=None, current=None):
    data = data or {}
    if not isinstance(data, dict):
        raise ValueError("規劃欄位需使用物件")
    state = snapshot()
    return propose(data, settings=state["preferences"], restaurants=state["restaurants"],
                   feedback=state["feedback"], plans=state["plans"], config=state["config"],
                   current=current or now(), calendar_tool=calendar_busy,
                   route_tool=integrations.estimate_routes)


def recommend(data):
    import agent_engine
    state = snapshot()
    return agent_engine.recommend(data, restaurants=state["restaurants"],
                                  preferences=state["preferences"], feedback=state["feedback"],
                                  plans=state["plans"], planner=planning, ai=ai_recommend)


def _save_feedback(db, rid, data, current):
    if not db.execute("SELECT 1 FROM restaurants WHERE id=?", (rid,)).fetchone():
        raise ValueError("找不到這間餐廳")
    row = db.execute("SELECT data FROM feedback WHERE restaurant_id=?", (rid,)).fetchone()
    record = update_feedback(json.loads(row[0]) if row else {}, data, current)
    db.execute("INSERT OR REPLACE INTO feedback VALUES (?,?)", (rid, encode(record)))
    return record


def _save_restaurants(entries):
    if not isinstance(entries, list) or not 1 <= len(entries) <= MAX_IMPORT_ROWS:
        raise ValueError(f"一次請匯入 1～{MAX_IMPORT_ROWS:,} 間餐廳")
    clean = [validate_restaurant(row) for row in entries]
    ids = []
    with connection(write=True) as db:
        existing = [r for r in _rows(db, "restaurants") if not r.get("demo")]
        by_location = defaultdict(list)
        place_ids = {r["place_id"] for r in existing if r.get("place_id")}
        for restaurant in existing:
            by_location[collection_identity(restaurant)].append(restaurant)
        for item in clean:
            location = collection_identity(item)
            if item["place_id"] in place_ids or any(same_place(item, old) for old in by_location[location]):
                continue
            item["saved_at"] = now().date().isoformat()
            cursor = db.execute("INSERT INTO restaurants(data) VALUES (?)", (encode(item),))
            ids.append(cursor.lastrowid)
            by_location[location].append(item)
            if item["place_id"]:
                place_ids.add(item["place_id"])
    return {"ok": True, "added": len(ids), "ids": ids}


def _edit_restaurant(data):
    item = validate_restaurant(data)
    rid = int(data["id"])
    with connection(write=True) as db:
        row = db.execute("SELECT data FROM restaurants WHERE id=?", (rid,)).fetchone()
        if not row:
            raise ValueError("餐廳不存在")
        old = json.loads(row[0])
        item["saved_at"] = old.get("saved_at") or now().date().isoformat()
        item["demo"] = old.get("demo", False)
        if old.get("case_study") and item["demo"]:
            raise ValueError("公開案例維持查核版本，若要自行修改可新增為個人收藏")
        for key in ("booking_source", "booking_checked", "booking_status", "booking_details", "image_basis"):
            if key in old:
                item[key] = old[key]
        if old.get("booking_source") and (item["booking_url"] != old.get("booking_url")
                                        or item["name"] != old.get("name")
                                        or item["address"] != old.get("address")):
            for key in ("booking_source", "booking_checked", "booking_status", "booking_details"):
                item.pop(key, None)
        if item["demo"]:
            item.update(source="虛構示範資料", rule_source="示範規則，未查證", rule_checked="", booking_url="")
            if item.get("rule"):
                item["rule"]["verified"] = False
        if any(other["id"] != rid and same_place(item, other) for other in _rows(db, "restaurants")):
            raise ValueError("這間餐廳已在收藏中")
        db.execute("UPDATE restaurants SET data=? WHERE id=?", (encode(item), rid))
        for plan in _rows(db, "plans"):
            if plan["restaurant_id"] != rid or plan["status"] not in ("proposed", "booked"):
                continue
            pid = plan.pop("id")
            plan.update(name=item["name"], booking_url=item["booking_url"])
            # A changed rule invalidates the previously approved reminder time.
            if plan.get("remind_at") and old.get("rule") != item.get("rule"):
                plan.update(release="", remind_at="")
                _notice(db, "rule:%s:%s" % (pid, now().isoformat()), now(), kind="rule",
                        title="訂位規則已變更", text=item["name"] + "：舊提醒已停用，請重新確認。",
                        plan_id=pid, demo=item["demo"])
            db.execute("UPDATE plans SET data=? WHERE id=?", (encode(plan), pid))
    return {"ok": True}


def _create_plan(data):
    at, current = parse_date(data["at"]), now()
    if at <= current:
        raise ValueError("請選擇未來的用餐時間")
    rid = int(data["restaurant_id"])
    settings = prefs()
    minutes = int(settings["max_travel"])
    start, end = meal_interval(at, minutes)
    # No write lock while waiting on an external network request.
    external = calendar_busy(start.isoformat(), end.isoformat()) if integrations.calendar_configured() else []
    with connection(write=True) as db:
        settings = _prefs(db)
        if settings["max_travel"] != minutes:
            raise ValueError("交通設定剛變更，請重新規劃")
        restaurants = _rows(db, "restaurants")
        demo = all(r.get("demo") for r in restaurants)
        active = {r["id"]: r for r in restaurants if bool(r.get("demo")) == demo}
        r = active.get(rid)
        if not r:
            raise ValueError("餐廳不存在或已切換收藏模式")
        plans = [p for p in _rows(db, "plans") if p["restaurant_id"] in active]
        if conflicts(at, minutes, blocked_intervals([], plans, minutes)):
            raise ValueError("與既有計畫時間太接近，請預留用餐及交通時間")
        if conflicts(at, minutes, blocked_intervals(settings["busy"] + external, [])):
            raise ValueError("與忙碌時段衝突，請換一個時間")
        goal_id = str(data.get("goal_id") or "")
        if goal_id and not any(g["id"] == goal_id for g in settings["goals"]):
            raise ValueError("用餐目標不存在")
        for key in ("booked", "remind", "meal_remind", "simulate"):
            if key in data and not isinstance(data[key], bool):
                raise ValueError("請確認訂位與提醒選項")
        people = data.get("people", settings["people"])
        if type(people) is not int or not 1 <= people <= 20:
            raise ValueError("用餐人數須為 1～20 位")
        booked = data.get("booked", False)
        plan = dict(restaurant_id=rid, name=r["name"], at=at.isoformat(),
                    status="booked" if booked else "proposed", goal_id=goal_id,
                    price=r["price"], demo=demo, category=r["category"], release="", remind_at="",
                    booking_url=r["booking_url"], meal_remind_at="", max_travel=minutes,
                    people=people, created=current.isoformat())
        if demo and (data.get("remind") or data.get("meal_remind")) and not data.get("simulate"):
            raise ValueError("示範店家只能建立模擬提醒")
        if data.get("remind"):
            if booked:
                raise ValueError("已訂位，不需要開放提醒")
            rule = r.get("rule")
            if not rule or not (demo or rule.get("verified")):
                raise ValueError("只有已核對規則的餐廳可設定開放提醒")
            booking = release_info(rule, at, current)
            if booking["opened"]:
                raise ValueError("此日期已開放，請直接到訂位平台確認")
            plan.update(remind_at=booking["remind_at"], release=booking["release"])
        if data.get("meal_remind"):
            due = at - timedelta(hours=1)
            if due <= current:
                raise ValueError("距離用餐不足一小時，請取消用餐提醒")
            plan["meal_remind_at"] = due.isoformat()
        cursor = db.execute("INSERT INTO plans(data) VALUES (?)", (encode(plan),))
        return {"ok": True, "plan": dict(plan, id=cursor.lastrowid)}


def _update_plan(data):
    pid, status = int(data["id"]), data["status"]
    with connection(write=True) as db:
        row = db.execute("SELECT data FROM plans WHERE id=?", (pid,)).fetchone()
        if not row:
            raise ValueError("計畫不存在")
        plan = json.loads(row[0])
        transitions = {"proposed": ("booked", "completed", "cancelled"),
                       "booked": ("completed", "cancelled"), "completed": (), "cancelled": ()}
        if status not in transitions[plan["status"]]:
            raise ValueError("此計畫不能變更為該狀態")
        plan.update(status=status, remind_at="")
        if status in ("completed", "cancelled"):
            plan["meal_remind_at"] = ""
        if status == "completed":
            _save_feedback(db, plan["restaurant_id"], {"kind": "visited", "value": True}, now())
        db.execute("UPDATE plans SET data=? WHERE id=?", (encode(plan), pid))
    return {"ok": True}


def _notice(db, key, current, **fields):
    item = dict(fields, created=current.isoformat(), read=False)
    cursor = db.execute("INSERT OR IGNORE INTO notices VALUES (?,?)", (key, encode(item)))
    return cursor.rowcount


def _deliver(db, plan, kind, current, *, simulate=False):
    name = plan["name"]
    demo = bool(plan.get("demo"))
    if kind == "release":
        title = "訂位提醒到了"
        text = f"{name}：請到平台確認是否開放，仍需自行確認空位。"
    else:
        title = "準備出發用餐"
        text = f"{name}：預計 {parse_date(plan['at']):%m/%d %H:%M} 用餐，請確認交通與行程。"
    # Preview notifications must not consume the real due-time de-duplication key.
    key = f"{kind}:{plan['id']}:" + (plan["remind_at"] if kind == "release" else plan["meal_remind_at"])
    return _notice(db, ("preview:" if simulate else "") + key, current,
                   title=("示範｜" if demo else "") + title, text=text,
                   plan_id=plan["id"], demo=demo, kind=kind, simulated=simulate)


def _simulate(pid, kind=None):
    with connection(write=True) as db:
        plan = next((p for p in _rows(db, "plans") if p["id"] == pid), None)
        if not plan or not plan.get("demo") or plan["status"] not in ("proposed", "booked"):
            raise ValueError("請選擇仍在規劃中的示範計畫")
        if not kind:
            kind = "release" if plan.get("remind_at") else "meal"
        field = {"release": "remind_at", "meal": "meal_remind_at"}.get(kind)
        if not field or not plan.get(field):
            raise ValueError("請先設定示範提醒")
        added = _deliver(db, plan, kind, now(), simulate=True)
        return {"ok": True, "added": added, "warning": "" if added else "這則示範通知已送達"}


def _quiet(settings, current):
    clock = current.strftime("%H:%M")
    a, b = settings["quiet_start"], settings["quiet_end"]
    return a <= clock < b if a <= b else clock >= a or clock < b


def _publish_goals(current, state):
    settings = state["preferences"]
    if not settings["proactive"]:
        return 0, "主動推薦已暫停。"
    if settings["snooze_until"] and settings["snooze_until"] > current.date().isoformat():
        return 0, "已延後主動推薦至 " + settings["snooze_until"]
    previous = [n for n in state["notices"] if n.get("kind") == "planning"
                and parse_date(n["created"]) > current - timedelta(days=7)]
    seen = {entry["goal_id"] for n in previous for entry in n.get("suggestions", [])}
    if len(previous) >= settings["notify_limit"]:
        return 0, "已達每七天的主動推薦上限。"
    # A digest covers all eligible goals, rather than one alert per goal.
    suggestions, warning = [], ""
    for goal in settings["goals"]:
        if not goal["enabled"] or goal["id"] in seen:
            continue
        result = planning({"goal_id": goal["id"]}, current)
        if result["slots"] and result["restaurants"]:
            suggestions.append(dict(goal_id=goal["id"], name=goal["name"],
                                    slots=result["slots"][:2], source=result["source"],
                                    restaurant_ids=[r["id"] for r in result["restaurants"]]))
        elif result["source"] == "行事曆查詢失敗":
            # Never present even a partial "free" digest on calendar failure.
            return 0, result["warning"]
        elif not result["covered"]:
            warning = result["warning"]
    if not suggestions:
        return 0, warning or "目前沒有需要新增的用餐安排。"
    fingerprint = hashlib.sha256(encode(sorted(s["goal_id"] for s in suggestions)).encode()).hexdigest()[:16]
    key = f"weekly:{int(state['config']['demo'])}:{current.date()}:{fingerprint}"
    first = suggestions[0]
    summary = "、".join(s["name"] for s in suggestions)
    prefix = "示範｜" if state["config"]["demo"] else ""
    text = f"{summary} 尚未安排。依{first['source']}推算，第一組候選為 " + "、".join(
        f"{parse_date(at):%m/%d %H:%M}" for at in first["slots"]) + "。請再確認是否有空及店家空位。"
    with connection(write=True) as db:
        # A user may have paused suggestions while a network call was pending.
        active_plans = [p for p in _rows(db, "plans") if p.get("demo", False) == state["config"]["demo"]]
        if _prefs(db) != settings or active_plans != state["plans"]:
            return 0, "偏好或計畫已變更，請重新規劃。"
        added = _notice(db, key, current, kind="planning", title=prefix + "本週的用餐提案",
                        text=text, goal_id=first["goal_id"], slots=first["slots"],
                        suggestions=suggestions, demo=state["config"]["demo"])
    return added, ""


def check_reminders(current=None, *, manual=False, check_goals=True):
    current = current or now()
    state = snapshot()
    quiet = _quiet(state["preferences"], current)
    if quiet and not (manual and state["config"]["demo"]):
        return {"added": 0, "warning": "現在是安靜時段，不發送通知。"}
    count, warning = 0, ""
    if not quiet:
        # Confirmed reminders do not compete with proactive suggestions for quota.
        with connection(write=True) as db:
            active = {p["id"] for p in state["plans"]}
            for plan in _rows(db, "plans"):
                if (plan["id"] not in active or plan["status"] not in ("proposed", "booked")
                        or parse_date(plan["at"]) <= current):
                    continue
                for kind, field in (("release", "remind_at"), ("meal", "meal_remind_at")):
                    if kind == "release" and plan["status"] != "proposed":
                        continue
                    if plan.get(field):
                        due = parse_date(plan[field])
                        if due <= current < due + timedelta(days=1):
                            count += _deliver(db, plan, kind, current)
    scheduled = current.weekday() in (2, 6) and current.hour >= 18
    if check_goals and (manual or scheduled):
        added, warning = _publish_goals(current, state)
        count += added
    return {"added": count, "warning": warning}


def scheduler(stop):
    """Poll local reminders every 30 seconds; never poll Google at this rate."""
    last_hour = None
    while not stop.is_set():
        current = now()
        hour = current.strftime("%Y-%m-%dT%H")
        try:
            check_reminders(current, check_goals=last_hour != hour)
        except Exception as exc:
            # Do not log full remote requests, personal content or credentials.
            LOG.warning("排程檢查失敗：%s", type(exc).__name__)
        last_hour = hour
        stop.wait(30)


class Handler:
    """Shared API actions; no HTTP object is required by the deterministic tests."""
    @staticmethod
    def action(path, data):
        if path == "/api/import/preview":
            result = import_preview(data.get("text", ""), str(data.get("filename", "collection.csv")),
                                    row_limit=MAX_IMPORT_ROWS)
            result["restaurants"] = [validate_restaurant(r) for r in result["restaurants"]]
            return result
        if path == "/api/import/links":
            return preview_links(data.get("text", ""))
        if path == "/api/recommend":
            return recommend(data)
        if path == "/api/planning":
            return planning(data)
        if path == "/api/preferences":
            with connection(write=True) as db:
                updated = validate_preferences(_prefs(db), data)
                db.execute("UPDATE settings SET data=? WHERE key='preferences'", (encode(updated),))
            return {"ok": True}
        if path in ("/api/restaurants", "/api/import"):
            return _save_restaurants(data.get("restaurants", []) if path.endswith("import") else [data])
        if path == "/api/restaurant/update":
            return _edit_restaurant(data)
        if path == "/api/feedback":
            with connection(write=True) as db:
                record = _save_feedback(db, int(data["id"]), data, now())
            return {"ok": True, "feedback": record}
        if path == "/api/plans":
            return _create_plan(data)
        if path == "/api/plan/status":
            return _update_plan(data)
        if path == "/api/check":
            return check_reminders(manual=True)
        if path == "/api/simulate":
            return _simulate(int(data["id"]), data.get("kind"))
        if path == "/api/notices/read":
            with connection(write=True) as db:
                for item in _rows(db, "notices"):
                    key = item.pop("key")
                    if (not data.get("key") or key == data["key"]) and not item["read"]:
                        item["read"] = True
                        db.execute("UPDATE notices SET data=? WHERE key=?", (encode(item), key))
            return {"ok": True}
        if path == "/api/place":
            return place_details(str(data.get("place_id", "")))
        if path == "/api/places/search":
            return integrations.search_places(data.get("query", ""))
        if path == "/api/place/position":
            query_id = int(data["id"])
            place = next((r for r in snapshot()["restaurants"]
                          if r["id"] == query_id and not r.get("demo")), None)
            if not place or not place.get("place_id"):
                raise ValueError("請先為真實收藏配對 Google Place ID")
            return integrations.place_position(place["place_id"])
        if path == "/api/travel":
            ids = data["ids"]
            if not isinstance(ids, list) or not 1 <= len(ids) <= 200:
                raise ValueError("請選擇 1～200 間餐廳")
            places = {r["id"]: r for r in snapshot()["restaurants"]}
            selected = [places[int(i)] for i in ids]
            return integrations.estimate_routes(data.get("origin", ""), selected, data.get("mode", "TRANSIT"))
        if path == "/api/release":
            return release_info(data["rule"], data.get("at"), now())
        raise ValueError("找不到此操作")


if sys.platform != "emscripten":
    @asynccontextmanager
    async def lifespan(application):
        init_db()
        stop = threading.Event()
        job = threading.Thread(target=scheduler, args=(stop,), name="meal-reminders", daemon=True)
        job.start()
        try:
            yield
        finally:
            stop.set()
            job.join(timeout=1)


    app = FastAPI(title="存了就吃", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


    def error(text, code=400):
        return JSONResponse({"error": text}, status_code=code)


    @app.middleware("http")
    async def local_access(request: Request, call_next):
        host = request.headers.get("host", "").split(":", 1)[0].lower()
        if host not in ("localhost", "127.0.0.1"):
            return error("請使用 localhost 或 127.0.0.1 開啟本機服務", 403)
        if request.method == "POST" and request.headers.get("X-CSRF-Token") != CSRF:
            return error("請重新整理頁面後重試", 403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        return response


    @app.get("/api/state")
    def get_state():
        return snapshot(all_restaurants=True)


    @app.get("/api/export")
    def export():
        state = snapshot()
        return {key: state[key] for key in ("restaurants", "preferences", "plans", "feedback")}


    @app.post("/api/import/archive")
    async def import_archive(request: Request):
        content = bytearray()
        async for chunk in request.stream():
            if len(content) + len(chunk) > MAX_ARCHIVE_BYTES:
                return error("Takeout ZIP 須小於 25 MB，請改選解壓後的清單檔案", 413)
            content.extend(chunk)

        def inspect():
            result = preview_archive(content)
            result["restaurants"] = [validate_restaurant(r) for r in result["restaurants"]]
            return result

        try:
            return await run_in_threadpool(inspect)
        except (KeyError, TypeError, ValueError, RuntimeError) as exc:
            return error(str(exc) if isinstance(exc, ValueError) else "無法預覽清單，請改選解壓後的收藏檔案")


    @app.post("/api/{operation:path}")
    async def action(operation: str, request: Request):
        try:
            content = bytearray()
            byte_limit = 6_000_000 if operation == "import" else 1_000_000
            async for chunk in request.stream():
                if len(content) + len(chunk) > byte_limit:
                    return error("請求大小超出範圍，請分批匯入", 413)
                content.extend(chunk)
            data = json.loads(content)
            if not isinstance(data, dict):
                return error("資料格式需為物件")
            return await run_in_threadpool(Handler.action, "/api/" + operation, data)
        except (KeyError, TypeError, AttributeError, OverflowError, IndexError, RecursionError, json.JSONDecodeError):
            return error("欄位格式不正確，請確認輸入")
        except ValueError as exc:
            return error(str(exc))
        except Exception as exc:
            LOG.error("操作未完成：%s", type(exc).__name__)
            return error("操作未完成，請確認資料後重試", 500)


    # The old HTML uses root-relative asset links. Only these known files and
    # the two static roots are served. Never expose SQLite, .env or source code.
    @app.get("/style.css")
    @app.get("/product.css")
    @app.get("/app.js")
    @app.get("/theme.js")
    @app.get("/favicon.svg")
    def static_asset(request: Request):
        return FileResponse(ROOT / "static" / request.url.path.lstrip("/"))


    app.mount("/legacy", StaticFiles(directory=ROOT / "static", html=True), name="legacy")
    app.mount("/", StaticFiles(directory=DIST if (DIST / "index.html").exists() else ROOT / "static",
                               html=True), name="client")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(os.getenv("PORT", "8000")))
