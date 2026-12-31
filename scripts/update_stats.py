"""Draw the stats cards in assets/ from the GitHub API. Standard library only."""

import json
import os
import urllib.request
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from html import escape
from pathlib import Path

ASSETS = Path(__file__).resolve().parent.parent / "assets"
# Notebooks store their output inline, so their size says little about code written.
SKIPPED_LANGUAGES = {"Jupyter Notebook"}
MAX_LANGUAGES = 5
WIDTH, HEIGHT, PAD = 400, 220, 20

THEMES = {
    "light": {"text": "#1f2328", "muted": "#59636e", "line": "#d1d9e0", "bar": "#257de0"},
    "dark": {"text": "#f0f6fc", "muted": "#9198a1", "line": "#3d444d", "bar": "#338ced"},
}

QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar { weeks { contributionDays { date contributionCount } } }
    }
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC,
                 orderBy: {field: PUSHED_AT, direction: DESC}) {
      nodes {
        pushedAt
        languages(first: 20, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name } }
        }
      }
    }
  }
}
"""


def fetch(login, token):
    request = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": login}}).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        body = json.load(response)
    if body.get("errors"):
        raise RuntimeError(f"GitHub API error: {body['errors']}")
    return body["data"]["user"]


def monthly_contributions(user, today):
    """Contributions for the last 12 calendar months, oldest first."""
    months = []
    year, month = today.year, today.month
    for _ in range(12):
        months.append((year, month))
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    totals = dict.fromkeys(reversed(months), 0)
    for week in user["contributionsCollection"]["contributionCalendar"]["weeks"]:
        for day in week["contributionDays"]:
            when = date.fromisoformat(day["date"])
            if (when.year, when.month) in totals:
                totals[when.year, when.month] += day["contributionCount"]
    return [(date(y, m, 1).strftime("%b"), count) for (y, m), count in totals.items()]


def language_shares(user, today):
    """Share of code by language in repositories pushed to in the last year."""
    cutoff = today - timedelta(days=365)
    sizes = Counter()
    for repo in user["repositories"]["nodes"]:
        if not repo["pushedAt"] or date.fromisoformat(repo["pushedAt"][:10]) < cutoff:
            continue
        for edge in repo["languages"]["edges"]:
            if edge["node"]["name"] not in SKIPPED_LANGUAGES:
                sizes[edge["node"]["name"]] += edge["size"]
    total = sum(sizes.values())
    return [(name, size / total) for name, size in sizes.most_common(MAX_LANGUAGES)]


def text(x, y, value, fill, size=12, weight=400, anchor="start"):
    return (
        f'<text x="{x:g}" y="{y:g}" fill="{fill}" font-size="{size}" '
        f'font-weight="{weight}" text-anchor="{anchor}">{escape(str(value))}</text>'
    )


def card(title, body, footer, theme):
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" '
        f'viewBox="0 0 {WIDTH} {HEIGHT}" role="img" aria-label="{escape(title)}" '
        'font-family="-apple-system,BlinkMacSystemFont,\'Segoe UI\',\'Noto Sans\',Helvetica,Arial,sans-serif">',
        f'<rect x=".5" y=".5" width="{WIDTH - 1}" height="{HEIGHT - 1}" rx="6" fill="none" stroke="{theme["line"]}"/>',
        text(PAD, 32, title, theme["text"], 14, 600),
        *body,
        text(PAD, HEIGHT - 16, footer, theme["muted"]),
        "</svg>",
        "",
    ])


def contributions_card(months, today, theme):
    base, tallest, bar = 162, 88, 18
    slot = (WIDTH - 2 * PAD) / len(months)
    peak = max(count for _, count in months)
    body = [f'<path d="M{PAD} {base + .5}H{WIDTH - PAD}" stroke="{theme["line"]}"/>']
    for i, (name, count) in enumerate(months):
        middle = PAD + slot * (i + .5)
        body.append(text(middle, base + 18, name, theme["muted"], 12, anchor="middle"))
        if not count:
            continue
        height = max(4, tallest * count / peak)
        body.append(
            f'<path d="M{middle - bar / 2:g} {base}v{4 - height:.1f}q0-4 4-4h{bar - 8}q4 0 4 4v{height - 4:.1f}z" '
            f'fill="{theme["bar"]}"/>'
        )
        body.append(text(middle, base - height - 6, count, theme["text"], 12, anchor="middle"))
    total = sum(count for _, count in months)
    title = f"{total:,} contribution{'' if total == 1 else 's'} in the last 12 months"
    return card(title, body, f"Updated {today.day} {today:%b %Y}", theme)


def languages_card(shares, theme):
    left, right, row = 116, WIDTH - PAD - 44, 28
    peak = max((share for _, share in shares), default=1)
    body = []
    for i, (name, share) in enumerate(shares):
        y = 62 + row * i
        width = max(4, (right - left) * share / peak)
        percent = "<1%" if share < .01 else f"{share:.0%}"
        body.append(text(PAD, y + 4, name, theme["text"], 13))
        body.append(
            f'<path d="M{left} {y - 5}h{width - 4:.1f}q4 0 4 4v2q0 4-4 4h{4 - width:.1f}z" fill="{theme["bar"]}"/>'
        )
        body.append(text(left + width + 8, y + 4, percent, theme["muted"], 12))
    return card("Languages I've used this past year", body, "By code size in public repos, notebooks excluded", theme)


def main():
    user = fetch(os.environ["GITHUB_REPOSITORY_OWNER"], os.environ["GITHUB_TOKEN"])
    today = datetime.now(timezone.utc).date()
    months, shares = monthly_contributions(user, today), language_shares(user, today)
    ASSETS.mkdir(exist_ok=True)
    for name, theme in THEMES.items():
        (ASSETS / f"contributions-{name}.svg").write_text(contributions_card(months, today, theme))
        (ASSETS / f"languages-{name}.svg").write_text(languages_card(shares, theme))


if __name__ == "__main__":
    main()
