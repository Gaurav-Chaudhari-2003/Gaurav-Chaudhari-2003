"""Generate a GitHub stats card (SVG) for the profile README.

Runs in GitHub Actions with the built-in GITHUB_TOKEN, so the card does not
depend on any third-party stats service being up.

Usage: python github_stats.py <username> <output.svg>
       python github_stats.py --sample <output.svg>   (offline preview)
"""

import json
import os
import sys
import urllib.request
from html import escape

QUERY = """
query($login: String!) {
  user(login: $login) {
    followers { totalCount }
    pullRequests { totalCount }
    issues { totalCount }
    repositoriesContributedTo(
      contributionTypes: [COMMIT, PULL_REQUEST, ISSUE, PULL_REQUEST_REVIEW]
    ) { totalCount }
    contributionsCollection {
      totalCommitContributions
      contributionCalendar { totalContributions }
    }
    repositories(ownerAffiliations: OWNER, isFork: false, first: 100,
                 privacy: PUBLIC) {
      totalCount
      nodes {
        stargazerCount
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
      }
    }
  }
}
"""

# Languages that would distort a "what I code in" bar.
IGNORED_LANGUAGES = {"HTML", "CSS", "Jupyter Notebook", "CMake", "Makefile",
                     "Batchfile", "Shell", "PowerShell", "Dockerfile",
                     "Swift", "Objective-C", "C", "C++", "Kotlin"}


def fetch(login: str) -> dict:
    token = os.environ["GITHUB_TOKEN"]
    body = json.dumps({"query": QUERY, "variables": {"login": login}}).encode()
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=body,
        headers={"Authorization": f"bearer {token}",
                 "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        payload = json.load(resp)
    if payload.get("errors"):
        raise SystemExit(f"GraphQL errors: {payload['errors']}")
    return payload["data"]["user"]


def summarize(user: dict) -> dict:
    repos = user["repositories"]["nodes"]
    # Each repo gets equal weight, split by its language mix, so one repo
    # with a large vendored or generated file can't dominate the bar.
    sizes: dict[str, list] = {}
    for repo in repos:
        edges = [e for e in repo["languages"]["edges"]
                 if e["node"]["name"] not in IGNORED_LANGUAGES]
        repo_total = sum(e["size"] for e in edges)
        for edge in edges:
            name = edge["node"]["name"]
            entry = sizes.setdefault(name, [0.0, edge["node"]["color"] or "#858585"])
            entry[0] += edge["size"] / repo_total
    total = sum(v[0] for v in sizes.values()) or 1
    top = sorted(sizes.items(), key=lambda kv: kv[1][0], reverse=True)[:5]
    cc = user["contributionsCollection"]
    return {
        "stars": sum(r["stargazerCount"] for r in repos),
        "contributions": cc["contributionCalendar"]["totalContributions"],
        "commits": cc["totalCommitContributions"],
        "prs": user["pullRequests"]["totalCount"],
        "repos": user["repositories"]["totalCount"],
        "contributed": user["repositoriesContributedTo"]["totalCount"],
        "languages": [(n, v[1], v[0] / total * 100) for n, (v) in top],
    }


def render(s: dict) -> str:
    W, H = 500, 186
    bg, border, text, muted, accent = "#1e1e1e", "#3a3a3a", "#e6e6e6", "#9ca3af", "#36bcf7"
    font = "'Fira Code', 'SFMono-Regular', Consolas, 'Liberation Mono', monospace"

    rows = [
        ("Contributions (1y)", f"{s['contributions']:,}", ""),
        ("Commits (1y)", f"{s['commits']:,}", ""),
        ("Public repos", f"{s['repos']:,}", ""),
        ("Pull requests", f"{s['prs']:,}", ""),
        ("Contributed to", f"{s['contributed']:,}", ""),
    ]
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
        f'viewBox="0 0 {W} {H}" role="img" aria-label="GitHub stats">',
        f'<rect x="0.5" y="0.5" width="{W-1}" height="{H-1}" rx="4" fill="{bg}" stroke="{border}"/>',
        f'<g font-family="{font}">',
        # GitHub mark
        '<g transform="translate(20,17) scale(1.1)" fill="#e6e6e6">'
        '<path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 '
        '0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52'
        '-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64'
        '-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 '
        '1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56'
        '.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 '
        '0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"/></g>',
        f'<text x="48" y="33" fill="{text}" font-size="19" font-weight="600">GitHub Stats</text>',
        f'<text x="{W-20}" y="33" fill="{muted}" font-size="13" text-anchor="end">@{escape(s.get("login", ""))}</text>',
    ]
    # Left column: numbers
    y = 66
    for label, value, note in rows:
        out.append(f'<text x="22" y="{y}" fill="{muted}" font-size="13">{escape(label)}</text>')
        out.append(f'<text x="222" y="{y}" fill="{text}" font-size="14" font-weight="600" '
                   f'text-anchor="end">{escape(value)}</text>')
        y += 25
    # Divider
    out.append(f'<line x1="246" y1="50" x2="246" y2="{H-18}" stroke="{border}"/>')
    # Right column: languages
    x0, bar_w = 266, W - 266 - 22
    out.append(f'<text x="{x0}" y="66" fill="{muted}" font-size="13">Top languages</text>')
    out.append(f'<clipPath id="bar"><rect x="{x0}" y="76" width="{bar_w}" height="8" rx="4"/></clipPath>')
    out.append('<g clip-path="url(#bar)">')
    bx = float(x0)
    langs = s["languages"]
    shown = sum(p for _, _, p in langs) or 1
    for _, color, pct in langs:
        w = bar_w * pct / shown
        out.append(f'<rect x="{bx:.2f}" y="76" width="{w + 0.5:.2f}" height="8" fill="{color}"/>')
        bx += w
    out.append('</g>')
    y = 106
    for name, color, pct in langs:
        out.append(f'<circle cx="{x0 + 5}" cy="{y - 4}" r="4.5" fill="{color}"/>')
        out.append(f'<text x="{x0 + 16}" y="{y}" fill="{text}" font-size="13">{escape(name)}</text>')
        out.append(f'<text x="{W - 22}" y="{y}" fill="{muted}" font-size="13" '
                   f'text-anchor="end">{pct:.1f}%</text>')
        y += 16
    out.append('</g></svg>')
    return "\n".join(out)


SAMPLE = {"stars": 3, "contributions": 530, "commits": 412, "prs": 9, "repos": 21, "contributed": 4,
          "languages": [("Python", "#3572A5", 38.2), ("Dart", "#00B4AB", 24.9),
                        ("Java", "#b07219", 14.3), ("JavaScript", "#f1e05a", 11.6),
                        ("PHP", "#4F5D95", 6.0)]}


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    login, path = sys.argv[1], sys.argv[2]
    stats = SAMPLE if login == "--sample" else summarize(fetch(login))
    stats["login"] = "Gaurav-Chaudhari-2003" if login == "--sample" else login
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(render(stats))
    print(f"Wrote {path}: {json.dumps({k: v for k, v in stats.items() if k not in ('languages', 'login')})}")


if __name__ == "__main__":
    main()
