import json
import os
import time
from datetime import datetime, timedelta, timezone

import requests

OUTPUT_FILE = "rates.json"

# تعریف دارایی‌ها: (کلید اختصاصی، کلید در TGJU، نام فارسی، نماد، دسته‌بندی، نوع قیمت در TGJU)
# نوع قیمت:
#   "rial"    -> ریال ایران (تقسیم بر 10 برای تبدیل به تومان)
#   "rial100" -> ریال به ازای 100 واحد (مثل ین ژاپن؛ تقسیم بر 1000 برای 1 واحد به تومان)
#   "usd"     -> دلار آمریکا (ضرب در نرخ دلار/تتر برای تبدیل به تومان)
ASSETS_CONFIG = [
    # ارزها
    ("usd", "price_dollar_rl", "دلار آمریکا", "USD", "fiat", "rial"),
    ("eur", "price_eur", "یورو اروپا", "EUR", "fiat", "rial"),
    ("gbp", "price_gbp", "پوند انگلیس", "GBP", "fiat", "rial"),
    ("aed", "price_aed", "درهم امارات", "AED", "fiat", "rial"),
    ("try", "price_try", "لیر ترکیه", "TRY", "fiat", "rial"),
    ("omr", "price_omr", "ریال عمان", "OMR", "fiat", "rial"),
    ("cny", "price_cny", "یوان چین", "CNY", "fiat", "rial"),
    ("jpy", "price_jpy", "ین ژاپن", "JPY", "fiat", "rial100"),
    # طلا و سکه
    ("geram18", "geram18", "طلای ۱۸ عیار (گرم)", "G18", "gold", "rial"),
    ("geram24", "geram24", "طلای ۲۴ عیار (گرم)", "G24", "gold", "rial"),
    ("mesghal", "mesghal", "مثقال طلا (مظنه)", "MSQ", "gold", "rial"),
    ("sekee", "sekee", "سکه امامی", "SEKE", "gold", "rial"),
    ("sekeb", "sekeb", "سکه بهار آزادی", "SEKB", "gold", "rial"),
    ("nim", "nim", "نیم سکه", "NIM", "gold", "rial"),
    ("rob", "rob", "ربع سکه", "ROB", "gold", "rial"),
    ("ons", "ons", "اونس جهانی طلا", "XAU", "gold", "usd"),
    ("silver_999", "silver_999", "نقره ۹۹۹ (گرم)", "AG", "gold", "rial"),
    # ارزهای دیجیتال
    ("usdt", "crypto-tether-irr", "تتر", "USDT", "crypto", "rial"),
    ("btc", "crypto-bitcoin", "بیت‌کوین", "BTC", "crypto", "usd"),
    ("eth", "crypto-ethereum", "اتریوم", "ETH", "crypto", "usd"),
    ("bnb", "crypto-binance-coin", "بایننس کوین", "BNB", "crypto", "usd"),
    ("sol", "crypto-solana", "سولانا", "SOL", "crypto", "usd"),
    ("trx", "crypto-tron", "ترون", "TRX", "crypto", "usd"),
    ("ton", "crypto-toncoin", "تون‌کوین", "TON", "crypto", "usd"),
]


def gregorian_to_jalali(gy, gm, gd):
    """تبدیل دقیق تاریخ میلادی به شمسی بدون نیاز به کتابخانه جانبی"""
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy + 1 if gm > 2 else gy
    days = (
        355666
        + (365 * gy)
        + ((gy2 + 3) // 4)
        - ((gy2 + 99) // 100)
        + ((gy2 + 399) // 400)
        + gd
        + g_d_m[gm - 1]
    )
    jy = -1595 + (33 * (days // 12053))
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + (days // 31)
        jd = 1 + (days % 31)
    else:
        jm = 7 + ((days - 186) // 30)
        jd = 1 + ((days - 186) % 30)
    return jy, jm, jd


def parse_float(val, default=0.0):
    try:
        return float(str(val).replace(",", "").strip())
    except Exception:
        return default


def load_previous_rates():
    if os.path.exists(OUTPUT_FILE):
        try:
            with open(OUTPUT_FILE, "r", encoding="utf-8") as f:
                return json.load(f).get("rates", {})
        except Exception:
            pass
    return {}


def extract_change_percent(item, asset_id, current_toman, prev_rates):
    """استخراج درصد تغییر روزانه از TGJU یا محاسبه نسبت به نرخ قبلی"""
    dp = parse_float(item.get("dp"), None)
    dt = str(item.get("dt", "")).strip().lower()
    if dp is not None:
        if dt == "low":
            return -abs(dp)
        if dt == "high":
            return abs(dp)
        return dp

    prev = prev_rates.get(asset_id, {}).get("toman", 0)
    if prev and current_toman:
        return round(((current_toman - prev) / prev) * 100, 2)
    return 0.0


def fetch_tgju():
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    url = f"https://call.tgju.org/ajax.json?_={int(time.time() * 1000)}"
    resp = requests.get(url, headers=headers, timeout=20)
    resp.raise_for_status()
    return resp.json().get("current", {})


def main():
    tgju = fetch_tgju()
    if not tgju:
        raise RuntimeError("دریافت داده از سرور TGJU ناموفق بود.")

    prev_rates = load_previous_rates()

    # استخراج نرخ پایه دلار آزاد و تتر به تومان برای تبدیل آیتم‌های دلاری
    dollar_toman = parse_float(tgju.get("price_dollar_rl", {}).get("p", 0)) / 10
    usdt_toman = parse_float(tgju.get("crypto-tether-irr", {}).get("p", 0)) / 10
    if usdt_toman <= 0:
        usdt_toman = dollar_toman

    if dollar_toman <= 0:
        raise RuntimeError("نرخ پایه دلار نامعتبر است؛ فایل قبلی دست‌نخورده باقی می‌ماند.")

    rates = {
        "irt": {
            "name": "تومان ایران",
            "symbol": "IRT",
            "category": "fiat",
            "toman": 1.0,
            "usd": round(1.0 / dollar_toman, 8),
            "change": 0.0,
        }
    }

    for asset_id, tgju_key, name, symbol, category, price_type in ASSETS_CONFIG:
        item = tgju.get(tgju_key)
        if not item:
            continue

        raw_price = parse_float(item.get("p", 0))
        if raw_price <= 0:
            continue

        if price_type == "rial":
            toman_val = raw_price / 10.0
            usd_val = toman_val / (usdt_toman if category == "crypto" else dollar_toman)
        elif price_type == "rial100":
            toman_val = raw_price / 1000.0
            usd_val = toman_val / dollar_toman
        else:  # usd
            usd_val = raw_price
            multiplier = usdt_toman if category == "crypto" else dollar_toman
            toman_val = raw_price * multiplier

        change_pct = extract_change_percent(item, asset_id, toman_val, prev_rates)

        rates[asset_id] = {
            "name": name,
            "symbol": symbol,
            "category": category,
            "toman": round(toman_val, 4),
            "usd": round(usd_val, 6),
            "change": round(change_pct, 2),
        }

    # محاسبه خودکار طلای ۲۴ عیار در صورتی که در فید موجود نباشد
    if "geram24" not in rates and "geram18" in rates:
        g18 = rates["geram18"]
        g24_toman = g18["toman"] * (24.0 / 18.0)
        rates["geram24"] = {
            "name": "طلای ۲۴ عیار (گرم)",
            "symbol": "G24",
            "category": "gold",
            "toman": round(g24_toman, 2),
            "usd": round(g24_toman / dollar_toman, 4),
            "change": g18["change"],
        }

    tehran_tz = timezone(timedelta(hours=3, minutes=30))
    now_ir = datetime.now(tehran_tz)
    jy, jm, jd = gregorian_to_jalali(now_ir.year, now_ir.month, now_ir.day)
    updated_jalali = f"{jy:04d}/{jm:02d}/{jd:02d} - {now_ir.strftime('%H:%M')}"

    payload = {
        "updated_jalali": updated_jalali,
        "updated_iso": now_ir.isoformat(),
        "dollar_toman": round(dollar_toman, 2),
        "usdt_toman": round(usdt_toman, 2),
        "rates": rates,
    }

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"✅ فایل {OUTPUT_FILE} با {len(rates)} دارایی در ساعت {updated_jalali} ذخیره شد.")


if __name__ == "__main__":
    main()
