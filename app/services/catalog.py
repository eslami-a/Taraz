"""Default category catalogue shared by seeding, UI hints and tests."""

from __future__ import annotations

# (key, name, type, color, icon, sort_order)
DEFAULT_CATEGORIES: list[tuple[str, str, str, str, str, int]] = [
    # Expenses — ordered by everyday frequency in Iran.
    ("groceries", "خواربار", "expense", "#2F9E8F", "basket", 10),
    ("restaurant", "رستوران و کافه", "expense", "#D98E4A", "cup", 20),
    ("transport", "حمل‌ونقل", "expense", "#5B8DEF", "car", 30),
    ("home", "خانه و قبض‌ها", "expense", "#B07CC6", "home", 40),
    ("health", "درمان و سلامت", "expense", "#E06C75", "heart", 50),
    ("clothing", "پوشاک", "expense", "#C9A227", "shirt", 60),
    ("entertainment", "تفریح و سرگرمی", "expense", "#7C6FD6", "sparkle", 70),
    ("education", "آموزش", "expense", "#4E9CA8", "book", 80),
    ("subscriptions", "اشتراک و دیجیتال", "expense", "#8A7F6B", "wifi", 90),
    ("gifts", "هدیه و کمک", "expense", "#C76B98", "gift", 100),
    ("other_expense", "سایر هزینه‌ها", "expense", "#7E8B99", "tag", 110),
    # Income
    ("salary", "حقوق و دستمزد", "income", "#2E9E5B", "wallet", 10),
    ("freelance", "درآمد آزاد", "income", "#3C8FCE", "laptop", 20),
    ("interest", "سود و سرمایه", "income", "#B08A2E", "chart", 30),
    ("other_income", "سایر درآمدها", "income", "#6E8B74", "plus", 40),
]

# Maximum number of categories a single user may hold (prevents abuse).
MAX_CATEGORIES_PER_USER = 80

# Icon keys the frontend knows how to draw; anything else falls back to "tag".
ALLOWED_ICONS = {
    "basket", "cup", "car", "home", "heart", "shirt", "sparkle", "book",
    "wifi", "gift", "tag", "wallet", "laptop", "chart", "plus", "star",
    "phone", "plane", "medal", "leaf",
}

ALLOWED_COLORS = [
    "#2F9E8F", "#D98E4A", "#5B8DEF", "#B07CC6", "#E06C75", "#C9A227",
    "#7C6FD6", "#4E9CA8", "#8A7F6B", "#C76B98", "#7E8B99", "#2E9E5B",
    "#3C8FCE", "#B08A2E", "#6E8B74", "#5A6672",
]
