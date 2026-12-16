"""Preview Google Takeout files or Google Maps links without writing to disk."""
from concurrent.futures import ThreadPoolExecutor
import csv
import io
import json
import re
from pathlib import PurePath, PurePosixPath
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, parse_qsl, unquote_plus, urljoin, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zipfile import BadZipFile, ZipFile
from zlib import error as ZipDataError

MAX_IMPORT_ROWS = 2_000
MAX_ARCHIVE_BYTES = 25 * 1024 * 1024
MAX_ARCHIVE_EXPORT_BYTES = 8 * 1024 * 1024
MAX_SHARED_LINKS = 30

ALIASES = {
    "name": ("title", "name", "restaurant", "restaurant name", "business name", "標題", "名稱",
             "店名", "餐廳", "餐廳名稱", "餐廳名", "店家名稱", "地點名稱"),
    "note": ("note", "notes", "description", "備註", "附註", "註解"),
    "maps_url": ("url", "item content url", "google maps url", "google maps link", "google maps",
                 "maps url", "maps link", "google maps 連結", "google 地圖連結", "地圖連結", "網址", "連結"),
    "tags": ("tags", "標籤"),
    "address": ("address", "地址", "店家地址", "餐廳地址"),
    "area": ("area", "district", "行政區", "地區", "區域"),
    "category": ("category", "cuisine", "類別", "分類", "料理類型", "料理"),
    "price": ("price", "price per person", "budget", "預算", "人均", "每人預算", "平均消費"),
}
_RESTAURANT_HEADERS = {"restaurant", "restaurant name", "餐廳", "餐廳名稱", "餐廳名", "店家名稱", "店名"}


def maps_url(value):
    raw = str(value).strip()
    if not raw or any(c.isspace() or ord(c) < 32 for c in raw) or "\\" in raw:
        return ""
    try:
        parsed = urlparse(raw)
        host = parsed.hostname
        if parsed.scheme != "https" or parsed.username is not None or parsed.port not in (None, 443):
            return ""
    except ValueError:
        return ""
    if host in ("maps.app.goo.gl", "maps.google.com"):
        return raw
    if (host in ("google.com", "www.google.com", "www.google.com.tw", "google.com.tw")
            and (parsed.path == "/maps" or parsed.path.startswith("/maps/"))):
        return raw
    if host == "goo.gl" and parsed.path.startswith("/maps/"):
        return raw
    return ""


def place_url_identity(value):
    """Identify a Maps destination without treating identical shop names as one branch."""
    if not maps_url(value):
        return None
    parsed = urlparse(value)
    args = parse_qs(parsed.query)
    if args.get("cid") and args["cid"][0].isdigit():
        return "cid", int(args["cid"][0])
    path = unquote_plus(parsed.path).rstrip("/")
    if path.startswith("/maps/place/"):
        feature = re.search(r"!1s0x[0-9a-f]+:0x([0-9a-f]+)", path, re.I)
        if feature:
            return "cid", int(feature[1], 16)
    campaign = {"entry", "g_ep", "g_st", "ved", "source"}
    meaningful = tuple(sorted((k, v) for k, v in parse_qsl(parsed.query) if k not in campaign and not k.startswith("utm_")))
    return (parsed.hostname, path, meaningful)


def _header(value):
    return " ".join(str(value).lstrip("\ufeff").strip().casefold().replace("_", " ").split())


def normalized(row):
    return {_header(k):v for k,v in row.items() if k is not None}


def get(row, field):
    return next((row.get(k) for k in ALIASES[field] if row.get(k)), "")


def _exported_maps_url(value):
    safe = maps_url(value)
    if safe:
        return safe
    # Some Google Maps Takeout archives still export numeric place IDs over HTTP.
    # Upgrade only this exact legacy destination, not arbitrary insecure URLs.
    raw = str(value).strip()
    if re.fullmatch(r"http://maps\.google\.com/?\?cid=[0-9]{1,20}", raw, re.I):
        return "https" + raw[4:]
    return ""


def google_record(row, filename, *, restaurant_csv=False):
    row = normalized(row)
    link = get(row, "maps_url")
    url = _exported_maps_url(link)
    if not url and (not restaurant_csv or link):
        return None
    name = str(get(row, "name")).strip()
    if not name:
        return None
    tags = get(row, "tags")
    tags = [t.strip() for t in re.split(r"[;；、]", str(tags)) if t.strip()]
    collection = PurePath(filename.replace("\\", "/")).stem[:30]
    if collection and collection not in tags:
        tags.append(collection)
    note="\n".join(str(v) for v in (get(row,"note"), row.get("comment") or row.get("comments")) if v)
    price_text = re.sub(r"(?i)^\s*(?:NT\s*\$?|\$)?\s*|\s*元\s*$", "", str(get(row, "price"))).replace(",", "")
    price = int(price_text) if re.fullmatch(r"[0-9]{1,6}", price_text) and int(price_text) <= 100_000 else None
    record = dict(name=name, area=str(get(row, "area")).strip() or "待補充",
                  category=str(get(row, "category")).strip() or "待分類", price=price, note=note,
                  maps_url=url, address=str(get(row, "address")).strip(), tags=tags[:6],
                  art="curry", reservation="資訊待確認",
                  source="CSV 匯入" if restaurant_csv else "Google Takeout")
    if url:
        _, lat, lng, place_id = location_info(url)
        if lat is not None:
            record.update(lat=lat, lng=lng)
        if place_id:
            record["place_id"] = place_id
    return record


def geojson_record(feature, filename):
    props = feature.get("properties") if isinstance(feature, dict) else None
    if not isinstance(props, dict):
        return None
    props = normalized(props)
    location = props.get("location") or {}
    location = normalized(location) if isinstance(location, dict) else {}
    item = google_record({
        "title": get(props, "name") or get(location, "name"),
        "url": get(props, "maps_url") or get(location, "maps_url"),
        "note": get(props, "note"),
        "address": get(location, "address"),
    }, filename)
    if not item:
        return None
    geometry = feature.get("geometry")
    if isinstance(geometry, dict) and geometry.get("type") == "Point":
        point = geometry.get("coordinates")
        if (isinstance(point, list) and len(point) >= 2
                and type(point[0]) in (float, int) and type(point[1]) in (float, int)
                and -180 <= point[0] <= 180 and -90 <= point[1] <= 90):
            item.update(lng=point[0], lat=point[1])
    return item


def preview(text, filename="collection.csv", *, row_limit=200, byte_limit=800_000):
    if not isinstance(text,str) or len(text.encode("utf-8")) > byte_limit:
        raise ValueError("檔案過大，請分批匯入")
    text = text.lstrip("\ufeff").strip()
    records, skipped = [], 0
    if filename.lower().endswith((".json", ".geojson")) or text.startswith(("{", "[")):
        obj = json.loads(text)
        if isinstance(obj,dict) and obj.get("type") == "FeatureCollection":
            for feature in obj.get("features", []):
                item = geojson_record(feature, filename)
                if item:
                    records.append(item)
                else:
                    skipped+=1
        else:
            records=obj.get("restaurants",[]) if isinstance(obj,dict) else obj
            if not isinstance(records,list):
                raise ValueError("JSON 需包含 restaurants 陣列或 Google 地點 FeatureCollection")
    else:
        lines=text.splitlines()
        header = None
        restaurant_csv = False
        # A collection description and blank line can precede Google's CSV header.
        for i,line in enumerate(lines[:30]):
            fields = {_header(s) for s in next(csv.reader([line]), [])}
            restaurant_csv = bool(fields & (_RESTAURANT_HEADERS | set(ALIASES["address"])))
            if fields.intersection(ALIASES["name"]) and (fields.intersection(ALIASES["maps_url"]) or restaurant_csv):
                header=i
                break
        if header is None:
            raise ValueError("找不到收藏欄位。請使用 Saved CSV，或以「餐廳名稱」「Google Maps 連結」作為欄名")
        for row in csv.DictReader(io.StringIO("\n".join(lines[header:]),newline="")):
            item=google_record(row,filename,restaurant_csv=restaurant_csv)
            if item:
                records.append(item)
            elif any(v for v in row.values()):
                skipped+=1
    if not records:
        raise ValueError("未找到可匯入的 Google 地點或餐廳資料")
    if len(records)>row_limit:
        raise ValueError(f"單次最多 {row_limit:,} 筆，請分批匯入")
    return {"restaurants":records,"skipped":skipped,"warnings":["收藏可能包含非餐廳地點，請確認勾選項目。", "匯出資料不一定有地區、料理與價格；缺少的欄位會保留待補充。"]}


_SAVED_DIRS = {"saved", "已儲存", "已儲存的項目", "已保存", "儲存的清單"}
_MY_MAPS_DIRS = {"maps (your places)", "地圖 (你的地點)", "地圖（你的地點）"}
_SAVED_FILES = {"saved places", "已儲存的地點", "已儲存地點", "starred places", "已加星號的地點"}


def _is_saved_export(path):
    parts = {part.casefold() for part in path.parts[:-1]}
    if path.suffix.casefold() == ".csv":
        return bool(parts & _SAVED_DIRS)
    return (path.suffix.casefold() in {".json", ".geojson"}
            and path.stem.casefold() in _SAVED_FILES
            and bool(parts & (_MY_MAPS_DIRS | _SAVED_DIRS)))


def preview_archive(data):
    if not data or len(data) > MAX_ARCHIVE_BYTES:
        raise ValueError("Takeout ZIP 須小於 25 MB，請只匯出「已儲存」或改選解壓後的清單檔案")
    try:
        with ZipFile(io.BytesIO(data)) as archive:
            members = [(f, PurePosixPath(f.filename)) for f in archive.infolist() if not f.is_dir()]
            saved = [(f, path) for f, path in members if _is_saved_export(path)]
            if not saved:
                raise ValueError("找不到 Takeout 的 Saved／已儲存清單，請選只包含「已儲存」的 ZIP")
            if len(saved) > 100 or sum(f.file_size for f, _ in saved) > MAX_ARCHIVE_EXPORT_BYTES:
                raise ValueError("清單太多或解壓後超過 8 MB，請改選單獨的收藏檔")
            restaurants, issues = [], []
            skipped = 0
            for info, path in saved:
                try:
                    text = archive.read(info).decode("utf-8-sig")
                    result = preview(text, path.name, row_limit=MAX_IMPORT_ROWS,
                                     byte_limit=MAX_ARCHIVE_EXPORT_BYTES)
                except (ValueError, UnicodeError, RuntimeError, NotImplementedError):
                    issues.append(f"{path.name[:80]}：沒有可預覽的內容、格式不支援或超過筆數上限")
                    continue
                restaurants.extend(result["restaurants"])
                skipped += result["skipped"]
                if len(restaurants) > MAX_IMPORT_ROWS:
                    raise ValueError(f"一次最多 {MAX_IMPORT_ROWS:,} 筆，請分批匯入")
            if not restaurants:
                raise ValueError("壓縮檔內沒有可匯入的地點；請確認清單包含 Google Maps 地點")
            return {"restaurants": restaurants, "skipped": skipped, "warnings": issues}
    except (BadZipFile, EOFError, ZipDataError):
        raise ValueError("讀不到這個 ZIP，請重新下載或先解壓再選清單") from None


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _is_short(url):
    parsed = urlparse(url)
    return ((parsed.hostname == "maps.app.goo.gl" and re.fullmatch(r"/[A-Za-z0-9_-]+/?", parsed.path))
            or (parsed.hostname == "goo.gl" and re.fullmatch(r"/maps/[A-Za-z0-9_-]+/?", parsed.path)))


def _expand_maps_link(url):
    """Follow only Google Maps shortener redirects; never read the page or use login cookies."""
    opener = build_opener(_NoRedirect)
    for _ in range(3):
        if not _is_short(url):
            return url
        try:
            with opener.open(Request(url), timeout=3):
                break
        except HTTPError as response:
            with response:
                location = response.headers.get("Location")
                if response.code not in (301, 302, 303, 307, 308) or not location:
                    break
                try:
                    destination = maps_url(urljoin(url, location))
                except ValueError:
                    break
                if not destination or destination == url:
                    break
            url = destination
        except (URLError, OSError, ValueError):
            break
    return url


_PLACE_ID = re.compile(r"[A-Za-z0-9_-]{3,255}\Z")


def location_info(url):
    parsed = urlparse(url)
    args = parse_qs(parsed.query)
    place_id = args.get("query_place_id", [""])[0]
    query = args.get("query", args.get("q", [""]))[0]
    if query.startswith("place_id:"):
        place_id, query = query.removeprefix("place_id:"), ""
    place = re.search(r"/maps/place/([^/]+)", parsed.path)
    name = (unquote_plus(place[1]) if place else "") or query
    lat = lng = None
    # A /@lat,lng URL describes the viewport, not the location of the restaurant.
    point = re.search(r"!3d(-?\d+(?:\.\d+)?)!4d(-?\d+(?:\.\d+)?)", unquote_plus(parsed.path))
    if point:
        latitude, longitude = map(float, point.groups())
        if -90 <= latitude <= 90 and -180 <= longitude <= 180:
            lat, lng = latitude, longitude
    return name.strip()[:80], lat, lng, place_id if _PLACE_ID.fullmatch(place_id) else ""


def _link_record(entry):
    provided_name, source_url = entry
    expanded = _expand_maps_link(source_url) if _is_short(source_url) else source_url
    parsed = urlparse(expanded)
    if (re.search(r"/maps/(?:placelists|saved)(?:/|$)", parsed.path)
            or "list" in parse_qs(parsed.query)):
        return None, "這是收藏清單連結，請改用「上傳整份清單」"
    name, lat, lng, place_id = location_info(expanded)
    url = expanded if len(expanded) <= 2000 else source_url
    return (dict(name=(provided_name or name)[:80], area="待補充", category="待分類", price=None,
                 maps_url=url, lat=lat, lng=lng, place_id=place_id,
                 source="Google Maps 連結", tags=[]), None)


def preview_links(text):
    if not isinstance(text, str) or len(text) > MAX_SHARED_LINKS * 2_200:
        raise ValueError("連結內容過長，請分批貼上")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not 1 <= len(lines) <= MAX_SHARED_LINKS:
        raise ValueError(f"請貼上 1～{MAX_SHARED_LINKS} 筆 Google Maps 連結，每行一筆")
    entries, warnings, skipped = [], [], 0
    for index, line in enumerate(lines, start=1):
        match = re.search(r"https://\S+", line)
        url = maps_url(match[0]) if match else ""
        if not url or len(url) > 2000:
            warnings.append(f"第 {index} 行：不是有效的 Google Maps 網址，或網址過長")
            skipped += 1
            continue
        entries.append((index, (line[:match.start()].strip(" \t：:、-"), url)))
    with ThreadPoolExecutor(max_workers=6) as workers:
        resolved = list(workers.map(_link_record, (entry for _, entry in entries)))
    restaurants = []
    for (index, _), (item, issue) in zip(entries, resolved):
        if issue:
            warnings.append(f"第 {index} 行：{issue}")
            skipped += 1
        else:
            restaurants.append(item)
    return {"restaurants": restaurants, "skipped": skipped, "warnings": warnings}
