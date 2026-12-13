# نمونه‌کار — PDF ارائه

`portfolio.html` یک صفحهٔ HTML خودبسنده (Self-contained) است: فونت و تصاویر
از پوشهٔ `assets/` محلی خوانده می‌شوند، هیچ منبع خارجی یا CDN در آن نیست.

## ساخت مجدد PDF

```bash
# روش ۱: از مرورگر
open portfolio.html          # macOS
start portfolio.html         # Windows
xdg-open portfolio.html      # Linux
# سپس: Print → Save as PDF → Margins: None → Background graphics: ON
```

```python
# روش ۲: خودکار با Playwright (همان روشی که برای ساخت نسخهٔ نهایی به کار رفت)
# python -m playwright install chromium  (یک‌بار)
import asyncio
from playwright.async_api import async_playwright

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        pg = await b.new_page(viewport={"width": 794, "height": 1123})
        await pg.goto("file:///absolute/path/to/portfolio.html")
        await pg.wait_for_timeout(1500)
        await pg.pdf(path="Taraz-portfolio.pdf", format="A4", print_background=True,
                     margin={"top": "0", "bottom": "0", "left": "0", "right": "0"},
                     prefer_css_page_size=True)
        await b.close()

asyncio.run(main())
```

## ساختار

| صفحه | محتوا |
|---|---|
| ۱ | جلد — عنوان، تگ‌های فنی، سازنده و تاریخ |
| ۲ | مسئله و راه‌حل + جدول مقایسه |
| ۳ | تجربهٔ محصول (داشبورد، فهرست، ورود از تلگرام) |
| ۴ | گزارش‌ها (ماهانه، تفکیک دسته، جریان روزانه) |
| ۵ | زیر کاپوت + چالش‌های حل‌شده |

## نکته‌های فنی

- **نسبت تصاویر:** `aspect-ratio: 1080 / 2165` — اسکرین‌شات‌ها هرگز بریده نمی‌شوند.
- **ابعاد:** هر صفحه دقیقاً A4 (`@page { size: A4; margin: 0 }`).
- **فونت:** وزیرمتن محلی (`assets/fonts/`) — بدون وابستگی به اینترنت.
- **RTL کامل:** کل چیدمان راست‌چین است، نه فقط متن‌ها.

## تحلیل نمونه‌کارهای مرجع

`../docs/portfolio-analysis.md` — بررسی ۶ نمونه‌کار ایرانی و فارسی هم‌حوزه
و اینکه هر کدام چه تصمیمی در این ارائه ساخت.
