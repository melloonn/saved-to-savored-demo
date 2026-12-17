"""Real restaurant locations for the public trial; no private collection data."""
from collections import Counter
import re
from urllib.parse import urlencode

from case_studies import CASES, EAT

CATALOG_CHECKED = "2026-12-17"
GUIDE = "https://guide.michelin.com/tw/zh_TW/taipei-region/taipei/restaurant/"
NOODLE_GUIDE = "https://guide.michelin.com/tw/zh_TW/best-of/must-eat-beef-noodles-taiwan-recommendations"
DINING = "https://dining.inline.app/zh-tw/region/tw/taipei/"
KAIFUN = "https://www.kaifun.com.tw/zh-TW/store/"
SUNRISE = "https://www.xujisunrise.com.tw/zh-TW/store/"
BRAND_BOOKING = "https://www.feastogether.com.tw/booking/"
QIXIDI_SOURCE = "https://www.qixidi.com.tw/locations"
QIXIDI_BOOKING = "https://inline.app/booking/-NL0JujLqU8rUJTN3TkY:inline-live-3"
BELLINI = "https://www.bellinipasta.com.tw/bellini-pasta"
SHINYEH = "https://www.shinyeh.com.tw/MyLinks/ReservationsLinkList/?embed=1&view=text"

ART = {
    "中式麵食": "noodles", "餐酒館": "bistro", "串燒": "yakitori",
    "義式": "italian", "川菜": "sichuan", "日式自助餐": "jpbuffet", "自助餐": "buffet",
}
LEGACY_ART = {
    "中式麵食": "ramen", "餐酒館": "seasonal", "串燒": "yakitori",
    "義式": "pasta", "川菜": "sichuan", "日式自助餐": "jpbuffet", "自助餐": "buffet",
}


def venue(name, address, category, source, booking="", *, area="", channel="", dish="", point=None):
    """Separate the address/category source from an optional booking entry."""
    match = re.match(r"^(?:[台臺]北市|新北市|桃園市|[台臺]中市|[台臺]南市|高雄市|新竹市|新竹縣)(.{1,5}?[區市])", address)
    district = area or (match[1] if match else "")
    if not district:
        raise ValueError(f"Missing district: {name}")
    lat, lng = point or (None, None)
    return dict(name=name, area=district, address=address, category=category,
                art=LEGACY_ART[category], dish=dish or category, price=None,
                lat=lat, lng=lng, note="", tags=[], place_id="", rule=None,
                rule_source="", rule_checked="", case_study=True,
                source="公開店家資料", directory_source=source,
                directory_checked=CATALOG_CHECKED,
                image_basis="依料理分類配圖；不代表此店菜單、餐點或店面",
                reservation=channel or ("已找到線上訂位入口" if booking else "訂位方式待確認"),
                booking_url=booking, booking_source=source if booking else "",
                booking_checked=CATALOG_CHECKED if booking else "",
                booking_status="已核對入口" if booking else "",
                booking_details="分店、供應餐期及空位以店家最新公告為準。" if booking else "",
                maps_url="https://www.google.com/maps/search/?" + urlencode(
                    {"api": 1, "query": name + " " + address}))


def guide(name, address, category, slug):
    return venue(name, address, category, GUIDE + slug)


# Branches are individually identifiable through their published names and addresses.
# Prices are not transcribed when they vary by date or time of day.
ADDITIONS = [
    venue("清真中國牛肉麵食館（大安）", "台北市大安區延吉街137巷7弄1號", "中式麵食",
          NOODLE_GUIDE),
    venue("老山東牛肉家常麵店", "台北市萬華區西寧南路70號B1之15室", "中式麵食",
          NOODLE_GUIDE),
    venue("天下三絕", "台北市大安區仁愛路四段27巷3號", "中式麵食", NOODLE_GUIDE),
    venue("穆記牛肉麵", "台北市信義區吳興街239號", "中式麵食", NOODLE_GUIDE),
    venue("可口牛肉麵", "台中市西屯區大墩路911號", "中式麵食",
          "https://guide.michelin.com/tw/zh_TW/best-of/must-eat-beef-noodles-taiwan-recommendations"),
    venue("林東芳牛肉麵", "台北市中山區八德路二段322號", "中式麵食",
          "https://www.klook.com/zh-TW/blog/beef-noodle-fnb-taipei-taiwan/"),
    venue("玖五牛肉麵", "台北市大安區東豐街5號", "中式麵食",
          "https://www.klook.com/zh-TW/blog/beef-noodle-fnb-taipei-taiwan/"),
    venue("湯神", "台北市大安區八德路二段11號", "中式麵食",
          "https://www.klook.com/zh-TW/blog/beef-noodle-fnb-taipei-taiwan/"),
    venue("牛肉麵・雞湯 本店", "台北市大安區敦化南路一段164號", "中式麵食",
          "https://www.klook.com/zh-TW/blog/beef-noodle-fnb-taipei-taiwan/"),
    *[
        venue("柒息地串燒居酒屋 " + name, address, "串燒", QIXIDI_SOURCE, QIXIDI_BOOKING)
        for name, address in (
            ("長安總店", "台北市中山區長安東路一段46-1號"),
            ("士林店", "台北市士林區小北街3號"),
            ("延吉店", "台北市大安區延吉街99號"),
            ("長春店", "台北市中山區長春路128-1號"),
            ("信義店", "台北市信義區林口街74號"),
            ("晴光店", "台北市中山區雙城街10巷31號"),
        )
    ],
    guide("INITA", "台北市松山區八德路三段12巷52弄1號", "義式", "inita"),
    guide("Bencotto", "台北市松山區敦化北路158號6樓", "義式", "bencotto"),
    guide("FRASSI", "台北市中山區樂群三路299號1樓", "義式", "frassi"),
    *[
        venue("BELLINI Pasta Pasta " + name, address, "義式", BELLINI)
        for name, address in (
            ("台北京站店", "台北市大同區承德路一段1號4樓"),
            ("蘆洲徐匯店", "新北市蘆洲區中山一路8號5樓"),
            ("南港潤泰店", "台北市南港區忠孝東路七段369號C棟8樓"),
            ("板橋環球店", "新北市板橋區縣民大道二段7號2樓"),
        )
    ],
    guide("川雅", "台北市信義區松智路17號46樓", "川菜", "chuan-ya"),
    guide("驥園川菜", "台北市大安區敦化南路一段324號", "川菜", "gi-yuan"),
    *[
        venue("開飯川食堂 " + name, address, "川菜", KAIFUN + slug, BRAND_BOOKING + "Kaifun")
        for name, address, slug in (
            ("市府店", "台北市信義區忠孝東路五段8號7樓", "KF003"),
            ("永和店", "新北市永和區中山路一段238號B2", "KF004"),
            ("南港店", "台北市南港區經貿二路186-1號C棟3樓", "KF005"),
            ("巨城店", "新竹市東區中央路229號7樓", "KF006"),
            ("竹北店", "新竹縣竹北市光明一路256號", "KF007"),
        )
    ],
    *[
        venue("旭集 和食集錦 " + name, address, "日式自助餐", SUNRISE + slug, BRAND_BOOKING + "Sunrise")
        for name, address, slug in (
            ("微風店", "台北市松山區復興南路一段39號6樓", "Weifong"),
            ("天母店", "台北市士林區忠誠路二段55號5樓", "Tianmu"),
            ("桃園中茂店", "桃園市桃園區同德五街61號12樓", "ZhongMao"),
            ("竹北遠百店", "新竹縣竹北市莊敬北路18號8樓", "ZhubeiFarEastern"),
            ("台中大遠百店", "台中市西屯區臺灣大道三段251號8樓", "Taichung"),
            ("台南西門店", "台南市中西區西門路一段658號6樓", "Ximen"),
            ("高雄義享店", "高雄市鼓山區大順一路115號7樓", "YiSiang"),
        )
    ],
    venue("欣葉日本料理 館前店", "台北市中正區館前路12號6樓", "日式自助餐", SHINYEH, SHINYEH),
    venue("欣葉日本料理 中茂店", "桃園市桃園區同德五街67號10樓", "日式自助餐", SHINYEH, SHINYEH),
]

ADDITIONS += [
    venue("La Mole Taipei", "台北市中山區建國北路二段151巷12號", "義式",
          "https://www.opentable.com.tw/r/la-mole-taipei-taipei-city",
          "https://www.opentable.com.tw/r/la-mole-taipei-taipei-city"),
    guide("Tutto Bello", "台北市中山區雙城街25巷15號", "義式", "tutto-bello"),
    guide("弎弎川酒", "台北市大安區敦化南路二段170號", "川菜", "sansan-bistro"),
    guide("請客樓", "台北市中正區忠孝東路一段12號17樓", "川菜", "the-guest-house"),
    venue("栢麗廳 Brasserie", "台北市中山區中山北路二段39巷3號1樓", "自助餐",
          "https://www.regenttaiwan.com/dining/brasserie"),
    venue("遠東 Café", "台北市大安區敦化南路二段201號6樓", "自助餐",
          "https://tpe.fareasternhotel.com.tw/tc/restaurant/cafe-at-far-eastern/"),
    venue("凱菲屋 Café", "台北市信義區松壽路2號", "自助餐",
          "https://www.hyatt.com/grand-hyatt/zh-HK/taigh-grand-hyatt-taipei/dining/cafe"),
    venue("十二廚 Kitchen 12", "台北市中正區忠孝東路一段12號1樓", "自助餐",
          "https://www.marriott.com/zh-hk/hotels/tpest-sheraton-grand-taipei-hotel/dining/",
          "https://www.tablecheck.com/en/sheraton-grand-taipei-hotel-kitchen-12/reserve/landing"),
    venue("饗饗 名饌百匯 信義店", "台北市信義區忠孝東路五段68號46樓", "自助餐",
          "https://inparadise.com.tw/zh-TW/store/Xinyi"),
    venue("URBAN PARADISE 台北信義店", "台北市信義區松高路11號5樓", "自助餐",
          "https://urbanparadise.com.tw/zh-TW/store"),
    venue("饗 A Joy", "台北市信義區信義路五段7號86樓", "自助餐",
          "https://www.ajoy.com.tw/zh-TW/contact-us"),
    venue("饗食天堂 新北板橋店", "新北市板橋區中山路一段152號12樓", "自助餐",
          "https://www.eatogether.com.tw/zh-TW/store/EAT009", EAT),
    venue("饗食天堂 LaLaport 台中店", "台中市東區進德路700號3樓", "自助餐",
          "https://www.eatogether.com.tw/zh-TW/store/EAT016", EAT),
]

# Venue and booking links captured from inline’s public directory.
ADDITIONS += [
    venue(name, address, category, DINING + kind + "/", booking)
    for name, address, category, kind, booking in (
        ('花滔廚房', '台北市松山區光復北路120巷31號', '餐酒館', 'bistro', 'https://inline.app/booking/-N9fc8nBTri71f1ryIhS:inline-live-1/-N9fc91xzvzzNT9FDZiv'),
        ('Cozy Taipei餐酒館', '台北市大安區敦化南路一段190巷17號1樓', '餐酒館', 'bistro', 'https://inline.app/booking/-O7lcld2fi_7Jv3NpQbM:inline-live-3/-O7lclpdEhJ3nftt6i_3'),
        ('WilsonPark 威爾森公園 （Steak & Wine）', '台北市內湖區民權東路六段125-1號', '餐酒館', 'bistro', 'https://inline.app/booking/-MkA8b6pK6mUokyBHg0b:inline-live-2/-MkA8bHJW6uboupTBDZL'),
        ('Bouillon 布雍家', '台北市信義區忠孝東路5段71巷32弄2號1樓', '餐酒館', 'bistro', 'https://inline.app/booking/-O1pQ9Dl7MRmwAAoKCtG:inline-live-3/-O1pQ9QQxzzgZ3G6IAh9'),
        ('立秋 Li Chiu', '台北市大安區辛亥路二段171巷9號1F', '餐酒館', 'bistro', 'https://inline.app/booking/-MzwvnhBNKKuZyFNn5wB:inline-live-2/-MzwvnyXDPmZ0y0IwAEo'),
        ('Try Now Town New Chinese Bistro', '臺北市中山區敬業三路11號 8樓', '餐酒館', 'bistro', 'https://inline.app/booking/-OchqmRSRodqEZG-Zstq:inline-live-3/-OchqmcpMXj0DBGR1sb0'),
        ('Justin’s小玖館', '台北市信義區逸仙路32巷7號1樓', '餐酒館', 'bistro', 'https://inline.app/booking/-O9yvL7idzcBpeUuIs8m:inline-live-3/-O9yvLG_ktjFz5Zn4ZIo'),
        ('川 Kawa', '台北市中山區林森北路107巷89號', '餐酒館', 'bistro', 'https://inline.app/booking/-OEqoJnSp8rk-X6B_QSu:inline-live-3/-OEqoJuKjMnhcPZy8Ng9'),
        ('ABV 美式餐酒館 台北敦化店', '台北市大安區敦化南路一段236巷16號', '餐酒館', 'bistro', 'https://inline.app/booking/-NCOScu5ndn8EshQGQs-:inline-live-1/-NYRsZ4c13c0XiaiFnGj'),
        ('熊賀酒場/焼鳥 ｜燒鳥專門店', '台北市中山區新生北路一段142號', '串燒', 'izakaya', 'https://inline.app/booking/-OBdxAKZy3JQ-5dtxhUv:inline-live-3/-OBdxARAGWXH0JaqUD5Q'),
        ('璞滿滿 八德店', '台北市中山區八德路二段265號', '串燒', 'izakaya', 'https://inline.app/booking/-MOVIu3ReeVWQyI5Fdx6:inline-live-2/-Oaxnlb-OdpoBIclGsId'),
        ('串在一起平價串燒 東區大安店', '台北市大安區大安路一段51巷30號1樓', '串燒', 'izakaya', 'https://inline.app/booking/-OT0H6TbhHoLmrvFmgqz:inline-live-3/-OT0H6bcRjjYxtHzUI6-'),
    )
]


def _catalog():
    # Previously stored plans and feedback identify these original demo rows by ID.
    # Keep their existing names and add the rest in a stable order.
    originals = [
        dict(r, directory_source=r["booking_source"], directory_checked=r["booking_checked"],
             **({"rule_checked": CATALOG_CHECKED, "booking_checked": CATALOG_CHECKED}
                if r["name"] == CASES[0]["name"] else {}))
        for r in CASES
    ]
    by_category = Counter()
    for entry in originals + ADDITIONS:
        category = entry["category"]
        variant = by_category[category] % 3 + 1
        by_category[category] += 1
        yield dict(entry, catalog_art=f"{ART[category]}-{variant}")


PUBLIC_CATALOG = list(_catalog())
