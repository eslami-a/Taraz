// Frontend logic tests (node --test). Covers Persian number formatting,
// amount parsing in both currencies, Jalali helpers and CSV-unsafe text.
import test from "node:test";
import assert from "node:assert/strict";

const fmt = await import("../../frontend/scripts/lib/fmt.js");
const jalali = await import("../../frontend/scripts/lib/jalali.js");

test("toFa converts Latin digits to Persian", () => {
  assert.equal(fmt.toFa("1405"), "۱۴۰۵");
  assert.equal(fmt.toFa("abc1"), "abc۱");
});

test("toLatin converts Persian and Arabic-Indic digits", () => {
  assert.equal(fmt.toLatin("۱٬۴۰۵"), "1٬405");
  assert.equal(fmt.toLatin("٢٥٠"), "250");
  assert.equal(fmt.toLatin("abc123"), "abc123");
});

test("groupFa groups with Persian separator", () => {
  assert.equal(fmt.groupFa(1234567), "۱٬۲۳۴٬۵۶۷");
  assert.equal(fmt.groupFa(-2500), "−۲٬۵۰۰");
  assert.equal(fmt.groupFa(0), "۰");
});

test("money formats toman exactly with tenths when needed", () => {
  assert.equal(fmt.money(2500000, "toman"), "۲۵۰٬۰۰۰ تومان");
  assert.equal(fmt.money(1234567, "toman"), "۱۲۳٬۴۵۶٫۷ تومان");
  assert.equal(fmt.money(25000000, "rial"), "۲۵٬۰۰۰٬۰۰۰ ریال");
  assert.equal(fmt.money(-2500000, "toman"), "−۲۵۰٬۰۰۰ تومان");
});

test("parseAmountToRials accepts Persian/Arabic/Latin digits with separators", () => {
  assert.deepEqual(fmt.parseAmountToRials("۲۵۰٬۰۰۰", "toman"), { ok: true, rials: 2500000, units: 250000 });
  assert.deepEqual(fmt.parseAmountToRials("٢٥٠٠٠٠", "toman"), { ok: true, rials: 2500000, units: 250000 });
  assert.deepEqual(fmt.parseAmountToRials("250,000", "toman"), { ok: true, rials: 2500000, units: 250000 });
  assert.deepEqual(fmt.parseAmountToRials("250 000", "toman"), { ok: true, rials: 2500000, units: 250000 });
  assert.deepEqual(fmt.parseAmountToRials("1234567", "rial"), { ok: true, rials: 1234567, units: 1234567 });
});

test("parseAmountToRials rejects zero, negative, fractions, letters, overflow", () => {
  for (const bad of ["", "0", "-5", "1.5", "1.5.5", "abc", "۱۲۳abc", "9".repeat(16)]) {
    const res = fmt.parseAmountToRials(bad, "toman");
    assert.equal(res.ok, false, `expected rejection for ${JSON.stringify(bad)}`);
    assert.ok(res.error.length > 0);
  }
});

test("parseAmountToRials respects the 100-trillion-rial ceiling", () => {
  const over = fmt.parseAmountToRials("10000000000001", "toman");
  assert.equal(over.ok, false);
  const exact = fmt.parseAmountToRials("10000000000000", "toman");
  assert.equal(exact.ok, true);
});

test("rialsToInput round-trips non-divisible values", () => {
  assert.equal(fmt.rialsToInput(1234567, "toman"), "123456.7");
  assert.equal(fmt.rialsToInput(2500000, "toman"), "250000");
  assert.equal(fmt.rialsToInput(1234567, "rial"), "1234567");
});

test("Persian date labels", () => {
  assert.equal(fmt.faDate("1405-09-22"), "۲۲ آذر ۱۴۰۵");
  assert.equal(fmt.monthLabel("1405-09"), "آذر ۱۴۰۵");
  assert.equal(fmt.faDateShort("1403-01-01"), "۱ فروردین");
});

test("percent helper clamps", () => {
  assert.equal(fmt.pct(25, 100), 25);
  assert.equal(fmt.pct(0, 0), 0);
  assert.equal(fmt.pct(200, 100), 100);
});

// ---------------------------------------------------------------- Jalali UI
test("jalali conversion mirrors backend known pairs", () => {
  assert.deepEqual(jalali.j2gRaw(1403, 1, 1), [2024, 3, 20]);
  assert.deepEqual(jalali.g2j(2025, 1, 1), [1403, 10, 12]);
  assert.deepEqual(jalali.g2j(2024, 3, 20), [1403, 1, 1]);
});

test("jalali leap and month lengths", () => {
  assert.equal(jalali.isLeap(1403), true);
  assert.equal(jalali.isLeap(1404), false);
  assert.equal(jalali.monthLength(1403, 12), 30);
  assert.equal(jalali.monthLength(1404, 12), 29);
  assert.equal(jalali.monthLength(1404, 1), 31);
  assert.equal(jalali.monthLength(1404, 7), 30);
});

test("jalali month navigation crosses year boundaries", () => {
  assert.deepEqual(jalali.addMonths(1403, 12, 1), [1404, 1]);
  assert.deepEqual(jalali.addMonths(1404, 1, -1), [1403, 12]);
  assert.deepEqual(jalali.addMonths(1404, 1, -13), [1402, 12]);
});

test("jalali parse rejects impossible dates", () => {
  assert.equal(jalali.parseYmd("1404-12-30"), null);
  assert.deepEqual(jalali.parseYmd("1403-12-30"), [1403, 12, 30]);
  assert.equal(jalali.parseYmd("1404-13-01"), null);
  assert.equal(jalali.parseYmd("۱۴۰۴-۰۱-۰۱"), null);
});

test("jalali weekday index: Saturday=0", () => {
  // 1403-10-11 = 2024-12-31 (Tuesday) → 3
  assert.equal(jalali.weekdayIndex(1403, 10, 11), 3);
  // 1403-01-01 = 2024-03-20 (Wednesday) → 4
  assert.equal(jalali.weekdayIndex(1403, 1, 1), 4);
});

test("ymd/ym formatting helpers pad correctly", () => {
  assert.equal(jalali.ymString(1405, 9), "1405-09");
  assert.equal(jalali.ymdString(1405, 9, 2), "1405-09-02");
});

test("allowTenth preserves non-divisible stored rials during edit only", () => {
  assert.deepEqual(fmt.parseAmountToRials("123456.7", "toman", { allowTenth: true }),
    { ok: true, rials: 1234567, units: 123456 });
  assert.equal(fmt.parseAmountToRials("123456.7", "toman").ok, false);
  assert.equal(fmt.parseAmountToRials("123456.78", "toman", { allowTenth: true }).ok, false);
  assert.deepEqual(fmt.parseAmountToRials("250000", "toman", { allowTenth: true }),
    { ok: true, rials: 2500000, units: 250000 });
});


// ---------------------------------------------------------------- amount words
test("amountInWords: everyday toman amounts", () => {
  assert.equal(fmt.amountInWords(5_000_000, "toman"), "۵۰۰ هزار تومان");      // 500,000
  assert.equal(fmt.amountInWords(1_000_000, "toman"), "۱۰۰ هزار تومان");      // 100,000
  assert.equal(fmt.amountInWords(2_500_000, "toman"), "۲۵۰ هزار تومان");      // 250,000
  assert.equal(fmt.amountInWords(500_000_000, "toman"), "۵۰ میلیون تومان");   // 50,000,000
  assert.equal(fmt.amountInWords(10_000_000_000, "toman"), "۱ میلیارد تومان"); // 1,000,000,000
});

test("amountInWords: mixed scales join with و", () => {
  assert.equal(fmt.amountInWords(12_500_000, "toman"), "۱ میلیون و ۲۵۰ هزار تومان");
  assert.equal(fmt.amountInWords(305_000, "toman"), "۳۰ هزار و ۵۰۰ تومان");
});

test("amountInWords: small amounts stay plain (never «۱ هزار»)", () => {
  assert.equal(fmt.amountInWords(15_000, "toman"), "۱٬۵۰۰ تومان");
  assert.equal(fmt.amountInWords(100, "toman"), "۱۰ تومان");
});

test("amountInWords: exact tenths survive", () => {
  assert.equal(fmt.amountInWords(1_234_567, "toman"), "۱۲۳ هزار و ۴۵۶٫۷ تومان");
});

test("amountInWords: rial mode and junk inputs", () => {
  assert.equal(fmt.amountInWords(250_000, "rial"), "۲۵۰ هزار ریال");
  assert.equal(fmt.amountInWords(0, "toman"), null);
  assert.equal(fmt.amountInWords(-5, "toman"), null);
  assert.equal(fmt.amountInWords("abc", "toman"), null);
  assert.equal(fmt.amountInWords(5_000_000, "toman", false), "۵۰۰ هزار");
});
