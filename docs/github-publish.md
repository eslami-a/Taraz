# انتشار روی GitHub

راهنمای گام‌به‌گام برای قرار دادن تَراز روی GitHub، از صفر تا مخزن عمومی سالم.

---

## ۰) سه هشدار که قبل از هر کاری باید بخوانید

### ⚠️ ۱. توکن ربات را هرگز کامیت نکنید

توکن در `config/secret.toml` ذخیره می‌شود و در `.gitignore` هست. اگر یک‌بار
کامیت شود، حتی با حذف در کامیت بعدی، **در تاریخچه می‌ماند** و ربات‌های
اسکنر آن را در چند ثانیه برمی‌دارند. در آن صورت:

1. در @BotFather → `/revoke` توکن را باطل کنید و توکن تازه بگیرید.
2. تاریخچه را بازنویسی کنید (`git filter-repo`) یا مخزن را از نو بسازید.

### ⚠️ ۲. پایگاه‌داده و کلیدها هم جزو رازها هستند

`database/*.db` داده‌های واقعی شماست و `runtime/session.key` کلید امضای نشست.
اگر لو برود، هر کسی می‌تواند نشست جعل کند. `.gitignore` این‌ها را می‌گیرد —
مطمئن شوید چیزی را با `git add -f` به زور اضافه نمی‌کنید.

### ⚠️ ۳. آدرس تونل شما عمومی است

آدرس `*.lhr.life` که در لاگ‌ها یا اسکرین‌شات‌ها می‌بینید، تا وقتی برنامه
در حال اجراست از اینترنت باز است. قبل از گرفتن اسکرین‌شات برای مخزن،
برنامه را ببندید (تونل با خروج برنامه بسته می‌شود).

---

## ۱) بررسی آمادگی (بدون ریسک)

```bash
cd Taraz
python3 scripts/prepare_repo.py
```

این اسکریپت:

- مخزن گیت را اگر نباشد می‌سازد؛
- فایل‌های راز/داده را جست‌وجو می‌کند و اگر پیدا کند **متوقف می‌شود**؛
- حجم کل و بزرگ‌ترین فایل‌ها را نشان می‌دهد؛
- می‌گوید هر بخش چند فایل دارد.

خروجی سالم چیزی شبیه این است:

```
OK — 124 files tracked, none sensitive.
Total: 2.96 MB across 124 files
```

---

## ۲) اولین کامیت

```bash
python3 scripts/prepare_repo.py --commit
```

یا به‌صورت دستی:

```bash
git commit -m "Initial commit: Taraz — Persian Telegram Mini App"
```

---

## ۳) ساخت مخزن روی GitHub

1. github.com → **New repository**
2. نام: `taraz` (یا هر چه دوست دارید)
3. **Public** یا **Private** — هر دو کار می‌کنند
4. ✅ **مهم:** گزینه‌های `Add a README`، `Add .gitignore` و `Choose a license` را
   **تیک نزنید**. مخزن باید کاملاً خالی باشد، وگرنه اولین push با خطای
   `rejected — fetch first` متوقف می‌شود.

---

## ۴) اتصال و push

```bash
git remote add origin https://github.com/<username>/taraz.git
git branch -M main
git push -u origin main
```

اگر از SSH استفاده می‌کنید:

```bash
git remote add origin git@github.com:<username>/taraz.git
```

**احراز هویت:** گیت‌هاب رمز عبور را قبول نمی‌کند. باید **Personal Access Token**
(
Settings → Developer settings → Personal access tokens → Tokens (classic) → scope: `repo`
) بسازید و به‌جای رمز وارد کنید. یا از GitHub CLI:

```bash
gh auth login
```

---

## ۵) بعد از push چه می‌بینید

| چیز | وضعیت |
|---|---|
| تب **Actions** | سه کار: `backend` (روی پایتون ۳٬۹ و ۳٬۱۱ و ۳٬۱۳)، `frontend`، `e2e` و یک کار امنیتی |
| صفحهٔ مخزن | README با لوگو، بج‌ها و ۶ اسکرین‌شات |
| تب **Insights → Community Standards** | LICENSE (MIT) شناسایی می‌شود |

اگر Actions روی مخزن تازه کار نکرد، از تب Actions یک‌بار `workflow_dispatch` را
دستی اجرا کنید (در فایل workflow تعریف شده).

---

## ۶) تنظیمات پیشنهادی مخزن

**About** (دکمهٔ چرخ‌دنده کنار About):

- Description: `Persian Telegram Mini App for fast expense tracking — Jalali calendar, RTL, stdlib-only Python`
- Website: آدرس نمونه‌کار یا دموی خودتان
- Topics: `telegram-mini-app`, `persian`, `rtl`, `jalali-calendar`, `finance`,
  `python`, `sqlite`, `vanilla-js`

**Settings → General:**

- ✅ Issues — اگر می‌خواهید بازخورد بگیرید
- ❌ Wiki — لازم نیست، `docs/` دارید
- ✅ Discussions — اختیاری

**Branch protection** (Settings → Branches) — برای پروژهٔ تک‌نفره لازم نیست،
ولی اگر گذاشتید: فقط `Require status checks` را فعال کنید و `tests` را انتخاب کنید
تا merge بدون تست سبز ممکن نباشد.

---

## ۷) نکته‌های مخصوص این پروژه

### تونل در CI تست نمی‌شود

تست‌های E2E با `--web-only` اجرا می‌شوند؛ به v2rayN و localhost.run نیاز ندارند.
تست‌های تونل (`test_tunnel_*.py`) منطق داخلی را با mock بررسی می‌کنند و به شبکه
وصل نمی‌شوند — برای همین در CI هم سبز می‌شوند.

### Windows-only 부분

`START.bat`، `CHECK.bat` و `scripts/*.ps1` روی Linux اجرا نمی‌شوند و در CI
**تست نمی‌شوند**. تست `test_python_compat.py` فقط بررسی می‌کند که محتوای
`START.bat` دارای گارد نسخه باشد. اگر این فایل‌ها را تغییر دادید، دستی روی
ویندوز امتحان کنید.

### اسکرین‌شات‌ها

`docs/screenshots/` از اجرای واقعی برنامه گرفته شده‌اند. اگر UI را تغییر دادید
و اسکرین‌شات‌ها را به‌روز نکردید، README گمراه‌کننده می‌شود. یا به‌روزشان کنید
یا حذفشان کنید.

### PDF نمونه‌کار

`portfolio/*.pdf` در `.gitignore` است (از `portfolio/portfolio.html` قابل ساخت
مجدد است). اگر می‌خواهید PDF را هم داشته باشید، مستقیم در صفحهٔ **Releases**
پیوست کنید — بهتر از گذاشتنش در مخزن است.

---

## ۸) عیب‌یابی

| خطا | علت | راه‌حل |
|---|---|---|
| `rejected — fetch first` | مخزن گیت‌هاب README اولیه داشت | `git pull --rebase origin main` سپس push |
| `Authentication failed` | رمز عبور عوض شده | Personal Access Token بسازید |
| `file is 105 MB; this exceeds GitHub's file size limit` | فایل بزرگ کامیت شده | `git rm --cached <file>` و به `.gitignore` اضافه کنید |
| Actions: `Resource not accessible by integration` | دسترسی workflow محدود است | Settings → Actions → General → Workflow permissions → Read and write |
| Actions سبز است ولی تست‌ها اجرا نمی‌شوند | مسیر فایل workflow | باید دقیقاً `.github/workflows/*.yml` باشد |

---

## ۹) چک‌لیست نهایی

- [ ] `python3 scripts/prepare_repo.py` بدون خطا اجرا شد
- [ ] `git ls-files | grep -E '\.db|\.key|secret'` هیچ خروجی ندارد
- [ ] مخزن گیت‌هاب **خالی** ساخته شد (بدون README اولیه)
- [ ] `git push` موفق بود
- [ ] تب Actions همه‌ی کارها سبز است
- [ ] About و Topics پر شده‌اند
- [ ] README در صفحهٔ مخزن با تصاویر درست نمایش داده می‌شود
