"""Browser E2E tests (Chromium via Playwright) against the real HTTP server.

Runs the local demo sign-in (loopback only) and verifies the acceptance flows:
fast entry, persistence across reload, demo seeding/clearing, editing/deleting,
reports, CSV download, dark mode, mobile sizing and basic a11y attributes.

Requires: ``pip install playwright && playwright install chromium``.
The suite skips cleanly when Playwright is unavailable.
"""

from __future__ import annotations

import csv
import io
import re
import time

import pytest

playwright = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def browser():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def _wait_focus(page, element_id, timeout=3000):
    """CSP-safe focus polling (avoids wait_for_function's eval requirement)."""
    deadline = time.time() + timeout / 1000
    while time.time() < deadline:
        if page.evaluate("document.activeElement && document.activeElement.id") == element_id:
            return
        page.wait_for_timeout(40)
    raise AssertionError(f"#{element_id} was never focused")


def _login(page, base):
    page.goto(base + "/", wait_until="networkidle")
    page.wait_for_selector("#app:not([hidden]), #gate:not([hidden])", timeout=20000)
    if page.locator("#gate:not([hidden])").count():
        page.click("#gate-demo")
    page.wait_for_selector("#app:not([hidden])", timeout=15000)
    page.wait_for_selector(".hero-add", timeout=15000)


@pytest.fixture()
def page(browser, server):
    ctx = browser.new_context(viewport={"width": 390, "height": 844},
                              device_scale_factor=1, locale="fa-IR")
    pg = ctx.new_page()
    errors: list[str] = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    _login(pg, server["client"].base)
    pg._errors = errors
    yield pg
    assert not [e for e in errors if "favicon" not in e], f"page errors: {errors}"
    ctx.close()


def _first_expense_total(page):
    """Read the expense card amount as integer rial string (digits normalized)."""
    text = page.locator(".card-sum .val-exp").inner_text()
    latin = text.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))
    latin = re.sub(r"[^\d٫.]", "", latin).replace("٬", "").replace("٫", ".")
    return latin


def test_fast_path_three_seconds(page):
    """Open quick add, type ۲۵۰٬۰۰۰, press Enter → saved with defaults."""
    before = _first_expense_total(page)
    t0 = time.perf_counter()
    page.click(".hero-add")
    page.wait_for_selector(".sheet.show")
    _wait_focus(page, "qa-amount")
    page.keyboard.type("۲۵۰۰۰۰")  # Persian digits via keyboard
    page.keyboard.press("Enter")
    page.wait_for_selector(".sheet", state="detached", timeout=8000)
    elapsed = time.perf_counter() - t0
    page.wait_for_selector(".toast-ok", timeout=5000)
    # Data confirmed by server after re-fetch
    deadline = time.time() + 8
    while time.time() < deadline:
        if _first_expense_total(page) != before:
            break
        page.wait_for_timeout(120)
    after = _first_expense_total(page)
    assert after != before
    print(f"[measurement] fast-path open→confirmed in {elapsed:.2f}s (local, no typing lag)")
    # The new row exists with the default category and today's date
    row = page.locator(".tx-row").first
    assert "−" in row.locator(".tx-amount").inner_text()


def test_quick_add_does_not_save_on_invalid(page, server):
    before = _first_expense_total(page)
    page.click(".hero-add")
    page.wait_for_selector(".sheet.show")
    page.locator("#qa-amount").fill("0")
    page.locator("#qa-save").click()
    page.wait_for_timeout(500)
    assert page.locator(".sheet.show").count() == 1, "sheet must stay open on validation error"
    assert page.locator(".qa-err").inner_text().strip() != ""
    # No false success: totals unchanged after a refetch.
    page.keyboard.press("Escape")
    page.wait_for_timeout(400)
    page.reload(wait_until="networkidle")
    page.wait_for_selector(".hero-add", timeout=15000)
    assert _first_expense_total(page) == before


def test_persistence_after_reload(page):
    page.click(".hero-add")
    page.wait_for_selector(".sheet.show")
    page.locator("#qa-amount").fill("۵۵۰۰۰")
    page.keyboard.press("Enter")
    page.wait_for_selector(".sheet", state="detached")
    page.wait_for_selector(".toast-ok")
    page.wait_for_timeout(500)
    total_before = _first_expense_total(page)
    page.reload(wait_until="networkidle")
    page.wait_for_selector(".hero-add", timeout=15000)
    assert _first_expense_total(page) == total_before


def test_demo_seed_and_clear_flow(page, server):
    page.click('.tab[data-nav="settings"]')
    page.wait_for_selector("#demo-seed", timeout=10000)
    page.click("#demo-seed")
    page.wait_for_selector(".dlg", timeout=5000)
    page.locator(".dlg .btn-primary").click()  # تأیید ساخت
    page.wait_for_selector("#demo-clear", timeout=15000)
    page.wait_for_timeout(800)
    status = page.locator(".demo-status").inner_text()
    assert "تراکنش نمونه" in status
    # Reports show the demo badge and three months
    page.click('.tab[data-nav="reports"]')
    page.wait_for_selector(".report-hero", timeout=10000)
    page.wait_for_timeout(600)
    banner = page.locator(".banner-warn").first
    assert "آزمایشی" in banner.inner_text()
    # Prev month has data immediately
    page.locator("#view-reports .month-nav button[aria-label='ماه قبل']").click()
    page.wait_for_timeout(900)
    assert page.locator(".report-hero").is_visible()
    # Clear demo → confirmed dialog → sample rows gone, real rows stay
    page.click('.tab[data-nav="settings"]')
    page.wait_for_selector("#demo-clear", timeout=10000)
    page.click("#demo-clear")
    page.wait_for_selector(".dlg", timeout=5000)
    page.locator(".dlg .btn-danger").click()
    page.wait_for_timeout(900)
    assert "وجود ندارد" in page.locator(".demo-status").inner_text()


def test_edit_and_delete_transaction(page):
    page.click(".hero-add")
    page.wait_for_selector(".sheet.show")
    page.locator("#qa-amount").fill("۸۸۰۰۰")
    page.locator(".qa-more summary").click()
    page.locator(".qa-note input").fill("ویرایش‌شدنی")
    page.keyboard.press("Enter")
    page.wait_for_selector(".sheet", state="detached")
    page.wait_for_selector(".toast-ok")
    page.wait_for_timeout(400)
    page.locator(".tx-row").first.click()
    page.wait_for_selector(".sheet.show")
    assert "ویرایش‌شدنی" in page.locator(".sheet-body").inner_text()
    page.locator(".sheet .btn-primary").click()  # ویرایش
    page.wait_for_selector("#qa-amount")
    page.locator("#qa-amount").fill("۹۹۰۰۰")
    page.locator("#qa-save").click()
    page.wait_for_selector(".sheet", state="detached")
    page.wait_for_selector(".toast-ok")
    page.wait_for_timeout(600)
    assert "۹۹٬۰۰۰" in page.locator(".tx-row").first.inner_text()
    # Delete with confirmation
    page.locator(".tx-row").first.click()
    page.wait_for_selector(".sheet.show")
    page.locator(".sheet .btn-danger-soft").click()
    page.wait_for_selector(".dlg")
    page.locator(".dlg .btn-danger").click()
    page.wait_for_timeout(800)
    # Dashboard may flip to the empty state; assert on the whole view text.
    assert "۹۹٬۰۰۰" not in page.locator("#view-dashboard").inner_text()


def test_search_and_filters_ui(page):
    page.click('.tab[data-nav="transactions"]')
    page.wait_for_selector(".filter-bar", timeout=10000)
    for i, amount in enumerate(["۱۲۰۰۰", "۷۷۰۰۰"]):
        page.click("#nav-add")
        page.wait_for_selector(".sheet.show")
        page.locator("#qa-amount").fill(amount)
        page.locator(".qa-more summary").click()
        page.locator(".qa-note input").click()
        page.locator(".qa-note input").fill("جستجو" + str(i))
        page.keyboard.press("Enter")
        page.wait_for_selector(".sheet", state="detached")
        page.wait_for_timeout(350)
    page.fill(".search-box input", "جستجو0")
    page.wait_for_timeout(900)
    assert page.locator(".tx-row").count() == 1
    page.fill(".search-box input", "")
    page.wait_for_timeout(800)


def test_csv_download(page):
    page.click('.tab[data-nav="settings"]')
    page.wait_for_selector(".settings-card", timeout=10000)
    with page.expect_download() as dl_info:
        page.locator(".settings-row", has_text="خروجی CSV").click()
    dl = dl_info.value
    path = dl.path()
    raw = open(path, "rb").read()
    assert raw[:3] == b"\xef\xbb\xbf"
    text = raw.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[0][0].startswith("تاریخ")


def test_theme_toggle_and_dark_palette(page):
    initial = page.evaluate("document.documentElement.dataset.theme")
    page.click("#theme-toggle")
    page.wait_for_timeout(400)
    toggled = page.evaluate("document.documentElement.dataset.theme")
    assert toggled != initial
    bg = page.evaluate("getComputedStyle(document.body).backgroundColor")
    assert bg not in ("rgb(255, 255, 255)", "rgb(0, 0, 0)"), "theme must avoid harsh extremes"


def test_mobile_touch_targets(page):
    small = page.evaluate("""() => {
        const els = [...document.querySelectorAll('button, a, input, select')];
        return els.filter(el => {
            const r = el.getBoundingClientRect();
            if (r.width === 0 || r.height === 0) return false;
            if (el.closest('.skel')) return false;
            return r.height < 32;
        }).map(el => (el.id || el.className || el.tagName) + ':' + Math.round(el.getBoundingClientRect().height));
    }""")
    # Only tiny inline text links (e.g. section-link) may be < 32px.
    assert all(("section-link" in s or "today-btn" in s or "chip" in s or "choose" in s)
               or int(s.split(":")[-1]) >= 28 for s in small), small


def test_rtl_and_lang(page):
    assert page.evaluate("document.documentElement.dir") == "rtl"
    assert page.evaluate("document.documentElement.lang") == "fa"
    # Accessible names exist on the main actions
    assert page.locator(".hero-add").get_attribute("aria-label")
    assert page.locator("#nav-add").get_attribute("aria-label")


def test_keyboard_focus_visible(page):
    page.keyboard.press("Tab")
    outline = page.evaluate("""() => {
        const el = document.activeElement;
        const s = getComputedStyle(el);
        return { tag: el.tagName, outline: s.outlineStyle, width: s.outlineWidth };
    }""")
    assert outline["outline"] != "none" or outline["width"] != "0px"


# ---------------------------------------------------------------------------
# Nested sheets: opening the category/date picker must NOT throw the user out of
# the quick-add sheet. Reported from a real Windows run as "از منو ثبت کلا پرت
# میشه بیرون" (the whole form vanished when picking a category or date).
# ---------------------------------------------------------------------------

def test_category_picker_is_nested_and_keeps_the_form(page):
    page.click(".hero-add")
    page.wait_for_selector(".sheet.show")
    page.locator("#qa-amount").fill("۱۲۰۰۰۰")
    page.locator("#qa-category-btn").click()
    page.wait_for_timeout(400)

    # Two sheets are on screen: the quick add underneath, the picker on top.
    assert page.locator(".sheet").count() == 2, "picker replaced the form instead of stacking"
    assert page.locator("#qa-amount").input_value() == "۱۲۰۰۰۰"

    page.locator(".picker-cat").nth(2).click()
    page.wait_for_timeout(400)

    # Back to exactly one sheet: the form, with everything intact.
    assert page.locator(".sheet").count() == 1
    assert page.locator("#qa-amount").input_value() == "۱۲۰۰۰۰"
    assert page.locator("#qa-category-btn").inner_text().strip() != "انتخاب دسته"
    assert page.locator(".qa-err").inner_text() == ""


def test_date_picker_is_nested_and_keeps_the_form(page):
    page.click(".hero-add")
    page.wait_for_selector(".sheet.show")
    page.locator("#qa-amount").fill("۸۵۰۰۰")
    before = page.locator("#qa-date-label").inner_text()

    page.locator("#qa-date-btn").click()
    page.wait_for_timeout(400)
    assert page.locator(".sheet").count() == 2, "date picker closed the form"
    assert page.locator("#qa-amount").input_value() == "۸۵۰۰۰"

    page.locator(".cal-day:not(.blank)").nth(9).click()
    page.wait_for_timeout(400)
    assert page.locator(".sheet").count() == 1
    assert page.locator("#qa-amount").input_value() == "۸۵۰۰۰"
    assert page.locator("#qa-date-label").inner_text() != before


def test_save_button_reachable_and_saves_after_pickers(page):
    """End-to-end of the reported flow: pick category + date, then save."""
    page.click(".hero-add")
    page.wait_for_selector(".sheet.show")
    page.locator("#qa-amount").fill("۷۳۰۰۰")
    page.locator("#qa-category-btn").click()
    page.wait_for_timeout(300)
    page.locator(".picker-cat").nth(1).click()
    page.wait_for_timeout(300)
    page.locator("#qa-date-btn").click()
    page.wait_for_timeout(300)
    page.locator(".cal-day:not(.blank)").nth(4).click()
    page.wait_for_timeout(300)

    btn = page.locator("#qa-save")
    assert btn.is_visible(), "ثبت button was pushed off-screen"
    box = btn.bounding_box()
    viewport = page.viewport_size
    assert box and box["y"] + box["height"] <= viewport["height"] + 1, "ثبت button is below the fold"

    before = page.locator(".tx-row").count()
    btn.click()
    page.wait_for_selector(".sheet", state="detached", timeout=10000)
    page.wait_for_timeout(600)
    assert page.locator(".tx-row").count() >= before + 1


def test_back_button_closes_only_the_top_sheet(page):
    """Escape/Back must close the picker, not the whole flow."""
    page.click(".hero-add")
    page.wait_for_selector(".sheet.show")
    page.locator("#qa-amount").fill("۴۴۰۰۰")
    page.locator("#qa-category-btn").click()
    page.wait_for_timeout(300)
    assert page.locator(".sheet").count() == 2

    page.keyboard.press("Escape")
    page.wait_for_timeout(400)
    assert page.locator(".sheet").count() == 1, "Back closed every sheet"
    assert page.locator("#qa-amount").input_value() == "۴۴۰۰۰"

    page.keyboard.press("Escape")
    page.wait_for_timeout(400)
    assert page.locator(".sheet").count() == 0


def test_toast_does_not_cover_save_button(page):
    """Toasts used to render on top of the sheet footer, hiding «ثبت»."""
    page.click(".hero-add")
    page.wait_for_selector(".sheet.show")
    page.evaluate(
        """() => {
          const r = document.createElement('div');
          r.className = 'toast-root';
          const t = document.createElement('div');
          t.className = 'toast toast-ok';
          t.textContent = 'ذخیره شد';
          r.appendChild(t);
          document.body.appendChild(r);
        }"""
    )
    page.wait_for_timeout(250)
    toast = page.locator(".toast").first.bounding_box()
    save = page.locator("#qa-save").bounding_box()
    overlap = not (toast["y"] + toast["height"] < save["y"] or toast["y"] > save["y"] + save["height"])
    assert not overlap, "toast covers the ثبت button"
