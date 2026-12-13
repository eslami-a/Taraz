"""AI extension boundary — intentionally inactive in v1.

NOTHING in this module performs network calls, and the rest of the application
never imports it at runtime for user flows. It documents the *future* contract
so an implementation can be added without leaking finance data.

Hard requirements for any future activation (all currently disabled):

1. **Explicit, granular consent.** The user must opt in per feature, be shown
   exactly which aggregated fields would be sent, and be able to revoke consent.
   Consent must be recorded server-side (with timestamp and policy version).
2. **Server-side only.** The model provider is called from the backend; the
   Telegram Mini App never receives provider keys, and no key may ever be
   shipped in the frontend bundle. Never ask the user to paste AI API keys.
3. **Data minimisation.** Only derived aggregates (e.g. monthly category
   totals) — never raw notes, transaction ids, Telegram identity or free text.
   The summary must be constructed from an allow-listed schema.
4. **No silent transfer.** The feature must be off by default, behind a clear
   Persian explanation, and must not run as a background job.
5. **Auditability & retention.** Log *that* a request happened (without
   prompt/response payloads), apply per-user rate limits, and document the
   provider's retention policy.
6. **Failure isolation.** A provider outage must never affect saving or
   reporting; insights are always optional and read-only.

See ``docs/AI_BOUNDARY.md``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class MinimizedSummary:
    """Allow-listed aggregate payload — the ONLY data shape a future AI may see."""

    period_label: str
    currency: str
    income_rials: int
    expense_rials: int
    top_expense_categories: tuple[tuple[str, int], ...] = field(default_factory=tuple)
    month_over_month_expense_change_pct: int | None = None


class InsightService(Protocol):
    """Disabled-by-default contract for a future textual insight provider."""

    enabled: bool

    def generate(self, summary: MinimizedSummary, consent_token: str) -> str:
        ...


class DisabledInsightService:
    """Current implementation: always disabled, never sends data anywhere."""

    enabled = False

    def generate(self, summary: MinimizedSummary, consent_token: str) -> str:
        raise NotImplementedError(
            "قابلیت هوش مصنوعی در این نسخه فعال نیست و هیچ داده‌ای ارسال نمی‌شود."
        )


def get_insight_service() -> InsightService:
    return DisabledInsightService()
