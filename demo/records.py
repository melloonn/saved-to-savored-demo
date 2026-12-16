"""Boundary validation for manually entered and imported favorites."""
from datetime import date
from urllib.parse import urlparse

from core import check_rule, now
from importer import maps_url, place_url_identity

ART = ("curry", "coffee", "sushi", "ramen", "pasta", "bbq", "hotpot", "toast", "don", "yakitori", "seafood", "seasonal",
       "sichuan", "jpbuffet", "buffet", "street", "bakery", "unknown")
FIELD_LIMITS = dict(name=80, category=30, area=30, dish=100, note=1000, address=200,
                    place_id=255, maps_url=2000, booking_url=1000, rule_source=1000, rule_checked=30)


def validate_restaurant(data):
    if not isinstance(data, dict):
        raise ValueError("每間餐廳需為 JSON 物件")
    result = {}
    for key, limit in FIELD_LIMITS.items():
        value = data.get(key) or ""
        if not isinstance(value, str):
            raise ValueError("店家資料需為文字")
        if len(value.strip()) > limit and key in ("maps_url", "booking_url"):
            raise ValueError("連結過長，請改用較短的官方網址")
        result[key] = value[:limit].strip()
    if not result["name"] or not result["area"]:
        raise ValueError("請填寫店名與地區")
    if result["maps_url"] and not maps_url(result["maps_url"]):
        raise ValueError("地圖連結需為有效的 HTTPS Google Maps 網址")
    if not isinstance(data.get("tags", []), list):
        raise ValueError("標籤需使用 JSON 陣列")
    price = data.get("price")
    if isinstance(price, bool) or isinstance(price, float) and not price.is_integer():
        raise ValueError("預算請填整數")
    result["price"] = int(price) if price not in (None, "") else None
    if result["price"] is not None and not 0 <= result["price"] <= 100000:
        raise ValueError("預算需為 0～100000")
    url = result["booking_url"]
    if url:
        parsed = urlparse(url)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                or "\\" in url or any(ord(c) <= 32 for c in url) or parsed.port not in (None, 443)):
            raise ValueError("訂位連結需為完整的 HTTPS 網址")
    result.update(art=data["art"] if data.get("art") in ART else "curry",
                  color="#dce5ca", tags=[str(t).strip()[:30] for t in data.get("tags", [])[:12] if str(t).strip()],
                  reservation=str(data.get("reservation", "資訊待確認"))[:40], demo=False, source="使用者輸入")
    result["category"] = result["category"] or "待分類"
    if data.get("source") in ("Google Takeout", "Google Maps 連結") and result["maps_url"]:
        result["source"] = data["source"]
    elif data.get("source") == "CSV 匯入":
        result["source"] = "CSV 匯入"
    rule = data.get("rule")
    if rule:
        check_rule(rule)
        allowed = {"monthly": ("day", "months", "time"), "rolling": ("days", "time"),
                   "once": ("at", "start", "end")}
        result["rule"] = {k: rule[k] for k in allowed[rule["type"]] if k in rule}
        verified = rule.get("verified") is True
        if verified and not result["rule_source"]:
            raise ValueError("確認規則前請填寫來源")
        if verified:
            today = now().date()
            checked = date.fromisoformat(result["rule_checked"] or today.isoformat())
            if checked > today:
                raise ValueError("規則確認日期不可在未來")
            result["rule_checked"] = checked.isoformat()
        else:
            result["rule_checked"] = ""
        result["rule"].update(type=rule["type"], verified=verified)
    for key, bound in (("lat", 90), ("lng", 180)):
        result[key] = float(data[key]) if data.get(key) not in (None, "") else None
        if result[key] is not None and not -bound <= result[key] <= bound:
            raise ValueError("座標超出範圍")
    if (result["lat"] is None) != (result["lng"] is None):
        raise ValueError("請同時填寫經緯度，或都留白")
    return result


def collection_identity(item):
    """Fallback key when at least one copy lacks a Google Place ID."""
    if item.get("maps_url"):
        location = place_url_identity(item["maps_url"])
        return ("maps", location) if location is not None else None
    return "manual", item["name"], item.get("address", "")


def same_place(item, other):
    if bool(item.get("demo")) != bool(other.get("demo")):
        return False
    if item.get("place_id") and other.get("place_id"):
        return item["place_id"] == other["place_id"]
    primary = collection_identity(item)
    return primary is not None and primary == collection_identity(other)


def update_feedback(record, data, current):
    kind = data["kind"]
    if kind not in ("liked", "visited", "disliked", "skipped"):
        raise ValueError("回饋選項錯誤")
    explicit = data.get("value")
    if explicit is not None and not isinstance(explicit, bool):
        raise ValueError("回饋狀態錯誤")
    mark = explicit if explicit is not None else kind == "skipped" or not record.get(kind, False)
    record[kind] = mark
    record[kind + "_at"] = current.isoformat() if mark else ""
    if kind == "skipped":
        record["reason"] = str(data.get("reason", "")).strip()[:200] if mark else ""
        record["skip_count"] = int(record.get("skip_count", 0)) + int(mark)
    if kind in ("liked", "disliked") and mark:
        other = "liked" if kind == "disliked" else "disliked"
        record[other] = False
        record[other + "_at"] = ""
    return record
