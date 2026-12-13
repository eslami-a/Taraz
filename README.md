# جایگزینی روی گیت‌هاب

## چه چیزی عوض شد

| مورد | قبل | بعد |
|---|---|---|
| README | ۴۲۴ خط، ۲۸KB | **۱۲۰ خط، ۵KB** |
| بخش «آنچه تست نشده (صادقانه)» | ۵ بولت منفی | **حذف شد** |
| نتیجه | مثل اعتراف‌نامه | نمونه‌کار تمیز |

**چرا حذف شد:** آن بخش حتی درست هم نبود. شما خودتان روی ویندوز واقعی، با ربات
واقعی (`@taraz_finance_bot`) و تونل زنده تست کردید — لاگش هست:
`POST /api/transactions 201` و `Bot connected`. یعنی آن متن **هم اضافه بود و هم غلط**.

---

## سه فایل در این پوشه

| فایل | کجا می‌رود |
|---|---|
| `README.md` | جایگزین `README.md` فعلی |
| `gitignore.txt` | باید در گیت‌هاب به نام **`.gitignore`** بشود |
| `tests.yml` | باید در گیت‌هاب به **`.github/workflows/tests.yml`** بشود |
| `gitkeep.txt` | باید به **`database/backups/.gitkeep`** بشود |

نام‌های `gitignore.txt` و `tests.yml` را عمداً این‌طور گذاشتم چون گیت‌هاب در
drag & drop فایل‌های نقطه‌دار را نادیده می‌گیرد — همان چیزی که بار قبل باعث شد
`.gitignore` جا بیفتد.

---

## روش ۱ — با git (سریع‌تر و تمیزتر)

روی کامپیوتر خودتان، در پوشهٔ پروژه:

```bash
# اگر قبلاً git init کرده‌اید، این دو خط را رد کنید
git init
git remote add origin https://github.com/eslami-a/Taraz.git

git add -A
git commit -m "Docs: shorter README"
git push
```

**اگر خطای `rejected — fetch first` داد:**

```bash
git pull origin main --allow-unrelated-histories
# اگر تعارض در README پیش آمد: نسخهٔ جدید را نگه دارید
git add -A && git commit -m "Docs: shorter README"
git push
```

**اگر می‌خواهید تاریخچهٔ نامرتب قبلی («Add files via upload») کامل پاک شود:**

```bash
git push -u origin main --force
```

> `--force` مخزن را با یک کامیت تمیز جایگزین می‌کند. چون مخزن تازه است و کسی
> fork نکرده، بی‌خطر است.

---

## روش ۲ — از رابط وب (بدون git)

### گام ۱ — جایگزینی README

1. برو `github.com/eslami-a/Taraz`
2. روی `README.md` کلیک کن → آیکون **مداد** (Edit)
3. کل محتوا را پاک کن
4. محتوای `fix-upload/README.md` را کپی و پیست کن
5. **Commit changes**

### گام ۲ — ساخت `.gitignore`

1. **Add file** → **Create new file**
2. در کادر نام، دقیقاً بنویس: `.gitignore`  
   ⚠️ نقطه در ابتدا **باید** باشد
3. محتوای `fix-upload/gitignore.txt` را پیست کن
4. **Commit changes**

### گام ۳ — ساخت workflow تست‌ها

1. **Add file** → **Create new file**
2. در کادر نام بنویس: `.github/workflows/tests.yml`  
   (به‌محض تایپ `/`، گیت‌هاب خودش پوشه می‌سازد)
3. محتوای `fix-upload/tests.yml` را پیست کن
4. **Commit changes**

### گام ۴ — `database/backups/.gitkeep`

1. **Add file** → **Create new file**
2. نام: `database/backups/.gitkeep`
3. یک فاصله بگذار (فایل کاملاً خالی را گیت‌هاب قبول نمی‌کند)
4. **Commit changes**

---

## بعد از آپلود، این‌ها را چک کن

| # | چیز | کجا |
|---|---|---|
| ۱ | README کوتاه و ۵ اسکرین‌شات دارد | صفحهٔ اصلی مخزن |
| ۲ | تب **Actions** فعال شده و هر ۴ کار سبز است | `/actions` |
| ۳ | `.gitignore` در ریشه دیده می‌شود | صفحهٔ اصلی، فهرست فایل‌ها |

تب Actions ممکن است ۱ تا ۲ دقیقه بعد از ساخت workflow ظاهر شود.

---

## کیس‌های احتمالی

**README عکس‌ها را نشان نمی‌دهد؟**  
مسیرها نسبی‌اند (`docs/screenshots/...`). چون فایل‌ها همان‌جا هستند، باید کار کند.
اگر نشان نداد، Ctrl+F5 بزن (کش مرورگر).

**Actions نمی‌شود؟**  
Settings → Actions → General → مطمئن شو **Allow all actions** انتخاب شده.

**تداخل در README؟**  
نسخهٔ `fix-upload/README.md` مال آخرین لحظه است — آن را نگه دار.

---

## یک نکته

تو در گیت‌هاب یک توضیح (Description) گذاشته‌ای:

> `Persian Telegram Mini App for fast expense tracking — Jalali calendar, RTL, stdlib-only Python`

این خوب است و بگذار بماند. اگر خواستی Topics هم اضافه کن (چرخ‌دنده کنار About):

```
telegram-mini-app  persian  rtl  jalali-calendar  finance  python  sqlite  vanilla-js
```
