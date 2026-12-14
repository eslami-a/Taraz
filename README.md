# تَراز · Taraz

> **English summary** — A Telegram Mini App for personal expense tracking, built for Persian
> users. The entire UI is right-to-left, the Jalali (Solar Hijri) calendar is implemented from
> scratch, and amounts are stored as integer rials so no rounding error can reach a financial
> total. Backend is Python 3.9+ standard library only (zero pip dependencies); frontend is
> vanilla ES-module JavaScript with no framework. 164 automated tests, CI on every push.
> Technical documentation is in [`docs/`](docs/).
>
> _A Persian-language product for Persian users — the UI, the copy and the end-user guides
> are in Persian by design. This is a deliberate product decision, not a missing translation._

**مینی‌اپ تلگرام برای ثبت هزینه — فارسی، راست‌چین، با تقویم شمسی**

<div align="center">
<table>
<tr>
<td align="center"><img src="docs/screenshots/01-dashboard.png" width="190" alt="داشبورد ماه"><br><sub>داشبورد ماه</sub></td>
<td align="center"><img src="docs/screenshots/02-transactions.png" width="190" alt="فهرست تراکنش‌ها"><br><sub>تراکنش‌ها</sub></td>
<td align="center"><img src="docs/screenshots/03-reports.png" width="190" alt="گزارش ماهانه"><br><sub>گزارش ماهانه</sub></td>
</tr>
<tr>
<td align="center"><img src="docs/screenshots/04-categories.png" width="190" alt="تفکیک دسته"><br><sub>تفکیک دسته</sub></td>
<td align="center"><img src="docs/screenshots/05-daily-flow.png" width="190" alt="جریان روزانه"><br><sub>جریان روزانه</sub></td>
<td align="center"><img src="docs/screenshots/06-telegram-start.png" width="190" alt="شروع در تلگرام"><br><sub>شروع در تلگرام</sub></td>
</tr>
</table>
</div>

---

## چرا تَراز؟

فاصلهٔ بین «خرید» و «ثبت» در اپ‌های مالی معمولاً آن‌قدر زیاد است که کاربر بی‌خیال می‌شود.

| چالش | راه‌حل |
|---|---|
| نصب و ثبت‌نام | داخل تلگرام باز می‌شود؛ هویت از `initData` تأیید می‌شود |
| تاریخ میلادی | تقویم جلالی از صفر، بدون کتابخانه |
| فرم‌های طولانی | یک فیلد مبلغ؛ دسته از عادت قبلی حدس زده می‌شود |
| عددهای خالی | خوانش کلامی: «۱۲ میلیون و ۵۰۰ هزار تومان» |
| داده در سرور دیگران | SQLite روی کامپیوتر خودتان، با پشتیبان خودکار |

---

## اجرا (ویندوز)

1. ZIP را در پوشه‌ای مثل `C:\Taraz` استخراج کنید (نه در `Program Files`).
2. روی **`START.bat`** دوبار کلیک کنید.
3. توکن ربات را که BotFather داده، پیست کنید.

پنجره را باز نگه دارید – سرور، تونل و ربات در همین پنجره زنده‌اند.

**پیش‌نیازها:** ویندوز ۱۰/۱۱ · پایتون ۳٫۹+ (اگر نباشد `START.bat` خودش دانلود می‌کند) · OpenSSH Client.

> اگر شبکه‌تان محدود است، جزئیات پروکسی در [`docs/operations.md`](docs/operations.md) آمده.

مشکلی پیش آمد؟ **`CHECK.bat`** را اجرا کنید؛ دقیقاً می‌گوید کدام مورد ناقص است.

### حالت نمایشی (بدون تلگرام)

```bat
py -3 app\main.py --demo
```

سپس `http://127.0.0.1:<پورت>` را در مرورگر همان کامپیوتر باز کنید.

---

## ساخت ربات

1. در تلگرام به **@BotFather** پیام دهید → `/newbot` → یک نام و username انتخاب کنید.
2. توکن را کپی کنید (شبیه `123456789:AAE…`).
3. به BotFather → `/setuserpic` → لوگوی `frontend/assets/icons/icon-512.png` را آپلود کنید.
4. `START.bat` را اجرا کنید و توکن را پیست کنید.
5. در تلگرام ربات را باز کنید و **`/start`** بفرستید.

> ⚠️ آدرس تونل هر بار که برنامه اجرا شود عوض می‌شود. دکمه‌های قدیمی در چت دیگر کار
> نمی‌کنند — **`/start` تازه بفرستید**. این محدودیت تلگرام است، نه باگ.

---

## استفاده

| بخش | چه می‌کند |
|---|---|
| **خانه** | درآمد، هزینه و خالص ماه + تراکنش‌های اخیر |
| **ثبت سریع** | مبلغ بنویس، Enter بزن. دسته و تاریخ از قبل درست‌اند |
| **تراکنش‌ها** | جستجو، فیلتر، ویرایش، حذف |
| **گزارش‌ها** | تفکیک دسته، نمودار روزانه، مقایسه با ماه قبل |
| **تنظیمات** | واحد تومان/ریال، تم، دسته‌ها، داده آزمایشی، خروجی CSV |

---

## تست

```bash
python3 -m pytest tests/backend -q     # ۱۲۴
node --test tests/frontend/            # ۲۲
python3 -m pytest tests/e2e -q         # ۱۶  (Playwright)
```

---

## ساختار

```
app/
  bot/         ربات تلگرام (polling، دکمهٔ /start، منوی چت)
  db/          SQLite (WAL)، تراکنش‌ها، پشتیبان
  lib/         تقویم جلالی، پول، CSV
  security/    امضای initData، نشست، هدرهای HTTP
  server/      سرور HTTP و مسیرها
  services/    تراکنش، دسته، گزارش، CSV، پشتیبان
  tunnel/      تونل localhost.run + پل پروکسی
frontend/      HTML/CSS/JS خالص با ماژول‌های ES
tests/         backend · frontend · e2e
docs/          مستندات
portfolio/     PDF نمونه‌کار (از portfolio.html بسازید)
```

پایتون ۳٫۹+، فقط کتابخانهٔ استاندارد — بدون هیچ وابستگی pip.

---

## انتشار روی GitHub

```bash
python3 scripts/prepare_repo.py
```

اگر راز یا فایلی که نباید، در مخزن باشد متوقف می‌شود. راهنمای کامل:
[`docs/github-publish.md`](docs/github-publish.md)

> ⚠️ `config/secret.toml`، `database/*.db` و `runtime/session.key` هرگز نباید کامیت شوند.

---

MIT © [ابوالفضل اسلامی](https://github.com/eslami-a)
