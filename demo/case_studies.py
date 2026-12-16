"""Public, branch-specific booking observations. Never read from a user export."""
from urllib.parse import urlencode

CHECKED = "2026-12-16"
DEPOSIT = "餐期、團體人數上限與定金請以平台當次顯示為準。海外可能導至官方合作平台。"


def case(name, area, address, category, art, dish, channel, website, source,
         *, lat=None, lng=None, price=None, group=False, rule=None, instructions=""):
    return dict(name=name, area=area, address=address, category=category, art=art,
                dish=dish, reservation=channel, booking_url=website,
                booking_source=source, booking_checked=CHECKED, booking_status="已核對管道",
                booking_details=instructions, rule=rule, rule_source=source if rule else "",
                rule_checked=CHECKED if rule else "", lat=lat, lng=lng, price=price,
                maps_url="https://www.google.com/maps/search/?" + urlencode(
                    {"api": 1, "query": name + " " + address}),
                tags=["朋友聚餐", "聚餐"] if group else ["想吃很久"],
                note="", place_id="", case_study=True, source="公開店家資料",
                image_basis="依已核對的料理類型配圖，非店家實拍")


EAT = "https://www.feastogether.com.tw/booking/Eatogether"
WAN = "https://eatsy.tech/booking/g_k_t_j_l"
HERRING = "https://inline.app/booking/-NtJU7el-YXT4VEe9Ipd:inline-live-3/-NtJU7qwJqGM-X8GzolY"
FINE = "https://inline.app/booking/-OGTnhmtY8fH2KY0u_1R:inline-live-3/-OGTnhuSOhbUk-w5JGWZ"
CASES = [
    case("万端 By 肝苦嘆呷郎", "松山區", "台北市松山區敦化北路165巷20號1樓",
         "中式麵食", "ramen", "牛肉麵・中華風格麵食", "Eatsy 線上訂位", WAN, WAN,
         lat=25.0552, lng=121.5508,
         rule={"type": "monthly", "day": 20, "time": "23:30", "months": 1, "verified": True},
         instructions="店家在 Eatsy 公告每月 20 日 23:30 開放次月。訂位成功後依平台指示確認；不支援代訂。"),
    case("Herring Studio 鯡魚工作室", "內湖區", "台北市內湖區南京東路六段451巷51號1樓",
         "餐酒館", "seasonal", "餐酒館・季節料理", "inline 線上訂位", HERRING, HERRING,
         lat=25.0603, lng=121.5886, instructions="線上訂位入口已找到，未核對固定開放時間。請在平台確認地址及餐期。"),
    case("fumée Yakitori", "中山區", "台北市中山區中山北路二段39巷3號B3",
         "串燒", "yakitori", "日式炭火串燒", "inline 線上訂位",
         "https://inline.app/booking/-NdcVTihF03AzdgpS38Q:inline-live-3/-NdcVTuhlCqT4WfSAaUm",
         "https://www.regenttaiwan.com/galleria-dining",
         lat=25.0545, lng=121.5245, instructions="晶華麗晶精品餐飲頁連往 inline；固定開放時間待確認。"),
    case("FINE PASTA", "大同區", "台北市大同區西寧北路84-3號1樓",
         "義式", "pasta", "義大利麵", "inline 線上訂位", FINE, FINE,
         lat=25.0572, lng=121.5110, instructions="已找到具名平台入口；固定開放時間尚未取得店家公告。"),
    case("開飯川食堂 台北京站店", "大同區", "台北市大同區承德路一段1號B3",
         "川菜", "sichuan", "川菜・多人合菜", "饗賓線上訂位／門市電話",
         "https://www.feastogether.com.tw/booking/Kaifun", "https://www.kaifun.com.tw/zh-TW/store/KF001",
         lat=25.0494, lng=121.5164, price=650, group=True, instructions=DEPOSIT),
    case("旭集 和食集錦 信義店", "信義區", "台北市信義區松仁路58號9樓",
         "日式自助餐", "jpbuffet", "日式自助餐", "饗賓線上訂位／門市電話",
         "https://www.feastogether.com.tw/booking/Sunrise", "https://www.xujisunrise.com.tw/zh-TW/store/Xinyi",
         lat=25.0370, lng=121.5677, price=1800, group=True, instructions=DEPOSIT),
    case("饗食天堂 台北京站店", "大同區", "台北市大同區承德路一段1號4樓",
         "自助餐", "buffet", "多國料理自助餐", "饗賓線上訂位／門市電話",
         EAT, "https://www.eatogether.com.tw/zh-TW/store/EAT005",
         lat=25.0497, lng=121.5166, price=1150, group=True, instructions=DEPOSIT),
]

