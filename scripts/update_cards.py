#!/usr/bin/env python3
"""Regenerate the profile cards in assets/ from live GitHub data.

Why custom cards instead of github-readme-stats: the main work lives under
the unixwin org, so a personal-account stats card would show 1 star and
hide almost everything. These cards count the unixwin core repos instead,
and say so on the card.

Needs GITHUB_TOKEN (or GH_TOKEN) for the GraphQL contribution numbers;
REST data works without one. In GitHub Actions the default token is enough.
"""
import collections
import json
import os
import urllib.request
from pathlib import Path
from xml.sax.saxutils import escape

USER = "arookieofc"
CORE = ["unixwin/niubash", "unixwin/WinuxCmd", "unixwin/rubash"]
# External repos where arookieofc is a collaborator/contributor.
# These lead "Top Contributions", same as the profile this was modeled on.
EXTERNAL = ["l0ng-ai/openidea", "microsoft/coreutils"]
# One-line descriptions for the cards; falls back to the repo description.
DESC = {
    "unixwin/niubash": "AI-native bash for humans and AI agents: real bash syntax, real Unix commands, real git. No WSL, no MSYS, no fork().",
    "unixwin/WinuxCmd": "Lightweight, native Windows implementation of Linux commands — 3.0 MB only, AI-friendly.",
    "unixwin/rubash": "A from-scratch GNU Bash 5.3.x-compatible shell engine in Rust — embeddable, no POSIX emulation layer.",
    "l0ng-ai/openidea": "The IDE you know, rebuilt in Rust — native editor, code insight, debugger, Git and terminal for 60+ languages. Collaborator.",
}
LANG_COLORS = {
    "Rust": "#dea584", "C++": "#f34b7d", "Python": "#3572A5",
    "Shell": "#89e051", "PowerShell": "#5391fe", "TypeScript": "#3178c6",
    "JavaScript": "#f1e05a", "C": "#555555", "Other": "#8b949e",
}
THEMES = {
    "dark":  dict(bg="#0E1223", border="#334155", title="#4ADE80",
                  text="#E2E8F0", muted="#94A3B8", accent="#22C55E"),
    "light": dict(bg="#F6FEF9", border="#BBF7D0", title="#15803D",
                  text="#1E293B", muted="#64748B", accent="#16A34A"),
}
FONT = "'Segoe UI', Ubuntu, -apple-system, BlinkMacSystemFont, Sans-Serif"
ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
TOKEN = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")


def api(path):
    req = urllib.request.Request(f"https://api.github.com/{path}",
                                 headers={"Accept": "application/vnd.github+json"})
    if TOKEN:
        req.add_header("Authorization", f"Bearer {TOKEN}")
    with urllib.request.urlopen(req) as r:
        return json.load(r)


def graphql(query):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query}).encode(),
        headers={"Authorization": f"Bearer {TOKEN}"})
    with urllib.request.urlopen(req) as r:
        return json.load(r)["data"]


def fmt(n):
    return f"{n:,}"


def card(w, h, t, body, label):
    return (f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" '
            f'xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{escape(label)}">\n'
            f'<style>.t{{font:600 18px {FONT};fill:{t["title"]}}}'
            f'.b{{font:400 13px {FONT};fill:{t["text"]}}}'
            f'.m{{font:400 12px {FONT};fill:{t["muted"]}}}'
            f'.v{{font:600 13px {FONT};fill:{t["text"]}}}</style>\n'
            f'<rect x="0.5" y="0.5" rx="12" width="{w-1}" height="{h-1}" '
            f'fill="{t["bg"]}" stroke="{t["border"]}"/>\n{body}</svg>\n')


def stats_svg(t, d):
    rows = [
        ("Stars across unixwin", fmt(d["stars"])),
        ("Commits (last year)", fmt(d["commits"])),
        ("Total PRs", fmt(d["prs"])),
        ("Commits to rubash", fmt(d["rubash_commits"])),
        ("Contributed to (last year)", fmt(d["contributed_to"])),
    ]
    body = f'<text x="25" y="34" class="t">GitHub Stats</text>\n'
    for i, (label, value) in enumerate(rows):
        y = 62 + i * 23
        body += (f'<circle cx="30" cy="{y-4}" r="3" fill="{t["accent"]}"/>'
                 f'<text x="44" y="{y}" class="b">{escape(label)}</text>'
                 f'<text x="318" y="{y}" text-anchor="end" class="v">{value}</text>\n')
    body += (f'<circle cx="388" cy="92" r="40" stroke="{t["border"]}" stroke-width="5"/>'
             f'<circle cx="388" cy="92" r="40" stroke="{t["accent"]}" stroke-width="5" '
             f'stroke-linecap="round" stroke-dasharray="226 252" '
             f'transform="rotate(-90 388 92)"/>'
             f'<text x="388" y="92" text-anchor="middle" '
             f'style="font:700 19px {FONT};fill:{t["text"]}">{fmt(d["contributions"])}</text>'
             f'<text x="388" y="110" text-anchor="middle" class="m">contributions</text>\n')
    return card(460, 172, t, body, "GitHub Stats")


def langs_svg(t, langs):
    total = sum(v for _, v in langs)
    body = (f'<text x="25" y="34" class="t">Most Used Languages</text>'
            f'<text x="25" y="52" class="m">across unixwin core repos</text>\n')
    x = 25.0
    for name, size in langs:
        w = max(300 * size / total, 3)
        body += (f'<rect x="{x:.1f}" y="64" width="{w:.1f}" height="8" '
                 f'fill="{LANG_COLORS.get(name, "#8b949e")}"/>')
        x += w
    body += "\n"
    for i, (name, size) in enumerate(langs):
        cx = 30 + (i % 2) * 158
        y = 98 + (i // 2) * 24
        pct = size / total * 100
        body += (f'<circle cx="{cx}" cy="{y-4}" r="5" '
                 f'fill="{LANG_COLORS.get(name, "#8b949e")}"/>'
                 f'<text x="{cx+13}" y="{y}" class="b">{escape(name)} {pct:.2f}%</text>\n')
    return card(350, 172, t, body, "Most Used Languages")


def contrib_svg(t, repo):
    desc = DESC.get(repo["full_name"], repo["description"] or "")
    if len(desc) > 104:
        desc = desc[:103].rstrip() + "…"
    lang = repo["language"] or ""
    body = (f'<text x="25" y="38" class="t">{escape(repo["full_name"])}</text>'
            f'<text x="25" y="66" class="b">{escape(desc)}</text>'
            f'<circle cx="30" cy="94" r="6" fill="{LANG_COLORS.get(lang, "#8b949e")}"/>'
            f'<text x="44" y="98" class="m">{escape(lang)}</text>'
            f'<text x="130" y="98" class="m">{fmt(repo["stargazers_count"])} stars</text>'
            f'<text x="220" y="98" class="m">{fmt(repo["forks_count"])} forks</text>'
            f'<text x="310" y="98" class="m">{fmt(repo["my_commits"])} commits</text>\n')
    return card(738, 120, t, body, repo["full_name"])


def main():
    repos, lang_totals = [], collections.Counter()
    for full in CORE:
        repo = api(f"repos/{full}")
        contributors = api(f"repos/{full}/contributors?per_page=100")
        repo["my_commits"] = next(
            (c["contributions"] for c in contributors if c["login"] == USER), 0)
        lang_totals.update(api(f"repos/{full}/languages"))
        repos.append(repo)

    top = lang_totals.most_common(5)
    other = sum(lang_totals.values()) - sum(v for _, v in top)
    langs = top + ([("Other", other)] if other else [])

    if TOKEN:
        u = graphql(
            '{user(login:"%s"){pullRequests{totalCount} contributionsCollection{'
            'totalCommitContributions totalRepositoriesWithContributedCommits '
            'contributionCalendar{totalContributions}}}}' % USER)["user"]
        cc = u["contributionsCollection"]
        data = dict(commits=cc["totalCommitContributions"], prs=u["pullRequests"]["totalCount"],
                    contributed_to=cc["totalRepositoriesWithContributedCommits"],
                    contributions=cc["contributionCalendar"]["totalContributions"])
    else:
        raise SystemExit("GITHUB_TOKEN required for contribution numbers")

    data["stars"] = sum(r["stargazers_count"] for r in repos)
    data["rubash_commits"] = repos[2]["my_commits"]

    external = []
    for full in EXTERNAL:
        repo = api(f"repos/{full}")
        contributors = api(f"repos/{full}/contributors?per_page=100")
        repo["my_commits"] = next(
            (c["contributions"] for c in contributors if c["login"] == USER), 0)
        external.append(repo)

    ASSETS.mkdir(exist_ok=True)
    for name, t in THEMES.items():
        (ASSETS / f"stats-{name}.svg").write_text(stats_svg(t, data))
        (ASSETS / f"langs-{name}.svg").write_text(langs_svg(t, langs))
        for i, repo in enumerate(repos, 1):
            (ASSETS / f"contrib-{i}-{name}.svg").write_text(contrib_svg(t, repo))
        for i, repo in enumerate(external, 1):
            (ASSETS / f"ext-{i}-{name}.svg").write_text(contrib_svg(t, repo))
    print(json.dumps(data), [(n, round(v / sum(lang_totals.values()) * 100, 2))
                              for n, v in langs])
    print([(r["full_name"], r["stargazers_count"], r["my_commits"]) for r in external])


if __name__ == "__main__":
    main()
