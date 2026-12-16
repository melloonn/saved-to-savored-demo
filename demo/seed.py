"""Fictional, explicitly labelled fixtures; not scraped Google data."""

RESTAURANTS = [
    dict(name="山小屋咖哩", category="日式", dish="慢燉咖哩・日常小確幸", area="中山區", price=320, art="curry", color="#f0d9ac", note="下雨天就想吃一盤熱咖哩，收藏很久的口袋名單。", tags=["一人友善", "想吃很久"], reservation="現場候位", lat=25.052, lng=121.520, booking_url=""),
    dict(name="喫茶 日日", category="咖啡廳", dish="手沖咖啡・季節甜點", area="大同區", price=280, art="coffee", color="#dce5ca", note="想找個安靜角落看書，順便吃一塊布丁。", tags=["安靜角落", "下午茶"], reservation="資訊待確認", lat=25.058, lng=121.513, booking_url=""),
    dict(name="鮨 光年", category="日式", dish="季節握壽司・預約制", area="大安區", price=1500, art="sushi", color="#efd9d4", note="留給值得慶祝的一天，想試試季節套餐。", tags=["特別的一餐", "需預約"], reservation="需提前預約", lat=25.034, lng=121.545, booking_url="", rule={"type":"monthly", "day":1, "time":"12:00", "months":1, "verified":False}),
    dict(name="麵屋 森", category="拉麵", dish="濃厚雞白湯・手作細麵", area="中山區", price=290, art="ramen", color="#e2dccc", note="一個人也可以好好吃飯，想喝暖暖的湯。", tags=["一人友善", "熱湯"], reservation="現場候位", lat=25.054, lng=121.525, booking_url=""),
    dict(name="小島餐桌", category="義式", dish="手工義大利麵・自然酒", area="大安區", price=650, art="pasta", color="#d8e2d9", note="和朋友慢慢聊天的地方，想吃青醬義大利麵。", tags=["朋友聚餐", "想吃很久"], reservation="建議預約", lat=25.029, lng=121.550, booking_url="", rule={"type":"rolling", "days":30, "time":"10:00", "verified":False}),
    dict(name="炭火俱樂部", category="燒肉", dish="炭火燒肉・雙人套餐", area="信義區", price=1200, art="bbq", color="#e7c8b8", note="每個月犒賞自己一次，找朋友一起吃燒肉。", tags=["朋友聚餐", "特別的一餐"], reservation="需提前預約", lat=25.038, lng=121.565, booking_url="", rule={"type":"monthly", "day":15, "time":"12:00", "months":1, "verified":False}),
    dict(name="暖暖鍋物", category="火鍋", dish="昆布湯底・季節蔬菜", area="松山區", price=480, art="hotpot", color="#d9dfcd", note="天冷就想吃火鍋，蔬菜多一點。", tags=["熱湯", "朋友聚餐"], reservation="建議預約", lat=25.050, lng=121.557, booking_url=""),
    dict(name="早安小巷", category="早午餐", dish="酪梨吐司・全日早餐", area="大同區", price=350, art="toast", color="#f0e1bc", note="週末睡飽再出門，吃一頓慢慢的早餐。", tags=["週末提案", "一人友善"], reservation="資訊待確認", lat=25.061, lng=121.518, booking_url=""),
]

DEFAULT_PREFS = dict(frequency="每月一次", budget=1500, mode="TRANSIT", max_travel=45,
                     weekday="週末晚餐", people=2, proactive=True, notify_limit=2,
                     quiet_start="22:00", quiet_end="09:00", origin="台北車站", busy=[])

# First eight IDs remain stable for v0.2 installations. All names and metadata
# including coordinates are fictional. No demo restaurant is sent to Google.
def _demo(name, area, category, price, dish, note, art, lat, lng, tags, rule=None):
    item = dict(name=name, category=category, area=area, dish=dish, price=price,
                note=note, tags=tags, art=art, lat=lat, lng=lng, booking_url="",
                color={"curry":"#f0d9ac","coffee":"#dce5ca","sushi":"#efd9d4",
                       "ramen":"#e2dccc","pasta":"#d8e2d9","bbq":"#e7c8b8",
                       "hotpot":"#d9dfcd","toast":"#f0e1bc"}[art],
                reservation="需提前預約" if rule else "現場候位")
    if rule:
        item["rule"] = dict(rule, verified=False)
    return item


RESTAURANTS.extend([
    _demo("朝日食堂", "中山區", "日式", 220, "鹽烤鯖魚定食",
          "想吃白飯和熱湯時的備選，記得加點玉子燒。", "curry", 25.055, 121.518,
          ["一人友善", "定食", "熟食"]),
    _demo("海風散壽司", "中山區", "日式", 450, "鮭魚親子散壽司",
          "下次和同學來，試試午間限定的海鮮丼。", "sushi", 25.049, 121.526,
          ["生食", "朋友聚餐"], {"type":"rolling","days":14,"time":"10:00"}),
    _demo("穗禾屋", "中山區", "日式", 380, "厚切豬排定食",
          "想試試現磨芝麻沾醬，飯後去附近散散步。", "curry", 25.057, 121.523,
          ["熟食", "定食", "想吃很久"]),
    _demo("山霧製麵", "中山區", "拉麵", 260, "柚香鹽味拉麵",
          "清爽的湯頭配炙燒雞腿，午休時間一個人去。", "ramen", 25.053, 121.515,
          ["熟食", "一人友善", "熱湯"]),
    _demo("青田小鉢", "中山區", "日式", 180, "野菜天丼",
          "野菜天婦羅配半熟蛋，適合月底省荷包。", "curry", 25.060, 121.530,
          ["熟食", "一人友善", "平價"]),
    _demo("炙野", "中山區", "燒肉", 950, "炭火牛五花和羽下肉",
          "約同學慶祝期末報告結束。", "bbq", 25.051, 121.529,
          ["朋友聚餐", "熟食", "慶祝"], {"type":"monthly","day":25,"time":"12:00","months":1}),
    _demo("火光小屋", "大安區", "燒肉", 880, "果木燒肉雙人餐",
          "等大家都有空再來試試招牌厚切牛舌。", "bbq", 25.039, 121.544,
          ["朋友聚餐", "熟食"], {"type":"rolling","days":21,"time":"09:30"}),
    _demo("巷弄炭燒", "大同區", "燒肉", 760, "一人燒肉拼盤",
          "不用湊人數也能吃燒肉，想點雞腿肉。", "bbq", 25.054, 121.511,
          ["一人友善", "熟食"], {"type":"rolling","days":7,"time":"11:00"}),
    _demo("長夜板前", "松山區", "日式", 1950, "板前握壽司套餐",
          "生日想坐吧台看師傅捏壽司。", "sushi", 25.058, 121.557,
          ["生食", "慶祝", "想吃很久"], {"type":"monthly","day":20,"time":"11:00","months":1}),
    _demo("麥田裡", "信義區", "義式", 520, "手工寬麵和烤番茄",
          "看展後想吃一盤番茄紅醬。", "pasta", 25.041, 121.559,
          ["熟食", "約會"]),
    _demo("四月和菓子", "大安區", "咖啡廳", 320, "抹茶與季節和菓子",
          "挑個平日，帶新買的小說去坐坐。", "coffee", 25.029, 121.532,
          ["安靜角落", "下午茶"]),
    _demo("暖日廚房", "中正區", "早午餐", 390, "奶油蘑菇酸種吐司",
          "晨跑完順路吃早餐。", "toast", 25.041, 121.519,
          ["熟食", "週末提案"]),
    _demo("米香炊飯", "大同區", "台式", 240, "麻油雞飯與燉湯",
          "晚上經過寧夏夜市時想去的店。", "curry", 25.057, 121.514,
          ["熟食", "熱湯", "一人友善"]),
    _demo("慢火食堂", "大安區", "火鍋", 1100, "牛骨湯底與手切溫體牛",
          "天氣轉涼時揪家人來吃。", "hotpot", 25.024, 121.540,
          ["熟食", "朋友聚餐", "熱湯"], {"type":"rolling","days":10,"time":"12:00"}),
    _demo("焰里", "信義區", "燒肉", 2050, "熟成和牛與季節烤蔬",
          "周年紀念日想試試主廚菜單。", "bbq", 25.035, 121.570,
          ["熟食", "慶祝", "特別的一餐"], {"type":"monthly","day":10,"time":"10:00","months":2}),
    _demo("白露洋食", "松山區", "義式", None, "松露燉飯",
          "看到新菜單再補上每人價格。", "pasta", 25.046, 121.549,
          ["熟食", "待確認"]),
])

for _index in range(8):
    RESTAURANTS[_index]["tags"].append("生食" if _index == 2 else "熟食")

DEFAULT_PREFS.update(
    snooze_until="",
    goals=[
        dict(id="daily", name="嘗試新的日常餐廳", frequency="每兩週一次",
             min_budget=300, budget=600, weekday="週末晚餐", enabled=True, category=""),
        dict(id="wish", name="吃一間期待的餐廳", frequency="每月一次",
             min_budget=1000, budget=1500, weekday="週末晚餐", enabled=True, category=""),
        dict(id="occasion", name="安排特別聚餐", frequency="每三個月一次",
             min_budget=1800, budget=2200, weekday="週末晚餐", enabled=True, category=""),
    ],
)
