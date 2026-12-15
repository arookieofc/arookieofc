#!/usr/bin/env python3
"""Sync contribution cards in README.md.

Card template adapted from mizorewww/mizorewww (scripts/update_readme.py):
same 738x120 SVG layout, octicons, and meta row. Stats/language cards in
the README use the same github-stats-extended template service.

One deliberate difference: the repo list is curated and commit counts come
from each repo's contributors endpoint. The original auto-fetch (merged PRs
+ search/commits by author) would report l0ng-ai/openidea as 2 commits;
the contributors endpoint reports 215 for arookieofc.
"""
from __future__ import annotations

import html
import json
import os
import pathlib
import re
import unicodedata
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
README_PATH = ROOT / "README.md"
ASSETS_DIR = ROOT / "assets"
USER = "arookieofc"

# (marker, asset prefix, repos) — Top Contributions are external repos where
# arookieofc is a collaborator/contributor; Building unixwin is his own org.
SECTIONS = [
    ("CONTRIBUTIONS", "contrib", ["l0ng-ai/openidea", "microsoft/coreutils"]),
    ("UNIXWIN", "unixwin",
     ["unixwin/niubash", "unixwin/WinuxCmd", "unixwin/rubash"]),
]
DESC = {
    "unixwin/niubash": "AI-native bash for humans and AI agents: real bash syntax, real Unix commands, real git. No WSL, no MSYS, no fork().",
    "unixwin/WinuxCmd": "Lightweight, native Windows implementation of Linux commands — 3.0 MB only, AI-friendly.",
    "unixwin/rubash": "A from-scratch GNU Bash 5.3.x-compatible shell engine in Rust — embeddable, no POSIX emulation layer.",
    "l0ng-ai/openidea": "The IDE you know, rebuilt in Rust — native editor, code insight, debugger, Git and terminal for 60+ languages. Collaborator.",
}

THEMES = {
    "light": {"bg": "#F6FEF9", "border": "#BBF7D0", "title": "#15803D",
              "text": "#1E293B", "icon": "#16A34A"},
    "dark": {"bg": "#0E1223", "border": "#334155", "title": "#4ADE80",
             "text": "#E2E8F0", "icon": "#22C55E"},
}
LANGUAGE_COLORS = {
    "Rust": "#dea584", "Python": "#3572A5", "Go": "#00ADD8",
    "TypeScript": "#3178c6", "JavaScript": "#f1e05a", "C++": "#f34b7d",
    "C": "#555555", "Shell": "#89e051", "PowerShell": "#5391fe",
    "HTML": "#e34c26", "CSS": "#563d7c", "Svelte": "#ff3e00",
}

REPO_OCTICON_PATH = (
    "M2 2.5A2.5 2.5 0 014.5 0h8.75a.75.75 0 01.75.75v12.5a.75.75 0 01-.75.75h-2.5"
    "a.75.75 0 110-1.5h1.75v-2h-8a1 1 0 00-.714 1.7.75.75 0 01-1.072 1.05A2.495 "
    "2.495 0 012 11.5v-9zm10.5-1V9h-8c-.356 0-.694.074-1 .208V2.5a1 1 0 011-1h8z"
    "M5 12.25v3.25a.25.25 0 00.4.2l1.45-1.087a.25.25 0 01.3 0L8.6 15.7a.25.25 0 "
    "00.4-.2v-3.25a.25.25 0 00-.25-.25h-3.5a.25.25 0 00-.25.25z"
)
STAR_OCTICON_PATH = (
    "M8 .25a.75.75 0 01.673.418l1.882 3.815 4.21.612a.75.75 0 01.416 1.279l-3.046 "
    "2.97.719 4.192a.75.75 0 01-1.088.791L8 12.347l-3.766 1.98a.75.75 0 01-1.088-"
    ".79l.72-4.194L.818 6.374a.75.75 0 01.416-1.28l4.21-.611L7.327.668A.75.75 0 "
    "018 .25zm0 2.445L6.615 5.5a.75.75 0 01-.564.41l-3.097.45 2.24 2.184a.75.75 0 "
    "01.216.664l-.528 3.084 2.769-1.456a.75.75 0 01.698 0l2.77 1.456-.53-3.084a.75"
    ".75 0 01.216-.664l2.24-2.183-3.096-.45a.75.75 0 01-.564-.41L8 2.694v.001z"
)
FORK_OCTICON_PATH = (
    "M5 3.25a.75.75 0 11-1.5 0 .75.75 0 011.5 0zm0 2.122a2.25 2.25 0 10-1.5 0v.878"
    "A2.25 2.25 0 005.75 8.5h1.5v2.128a2.251 2.251 0 101.5 0V8.5h1.5a2.25 2.25 0 "
    "002.25-2.25v-.878a2.25 2.25 0 10-1.5 0v.878a.75.75 0 01-.75.75h-4.5A.75.75 0 "
    "015 6.25v-.878zm3.75 7.378a.75.75 0 11-1.5 0 .75.75 0 011.5 0zm3-8.75a.75.75 "
    "0 100-1.5.75.75 0 000 1.5z"
)
COMMIT_OCTICON_PATH = (
    "M10.5 7.75a2.5 2.5 0 11-5 0 2.5 2.5 0 015 0zm1.43.75a4.002 4.002 0 01-7.86 "
    "0H.75a.75.75 0 110-1.5h3.32a4.001 4.001 0 017.86 0h3.32a.75.75 0 110 1.5h-3.32z"
)


def api(path: str):
    headers = {"Accept": "application/vnd.github+json",
               "User-Agent": "arookieofc-profile-sync/1.0"}
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(f"https://api.github.com/{path}", headers=headers)
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.load(resp)


def fetch_repo(full_name: str) -> dict:
    repo = api(f"repos/{full_name}")
    contributors = api(f"repos/{full_name}/contributors?per_page=100")
    repo["_commits"] = next(
        (c["contributions"] for c in contributors if c["login"] == USER), 0)
    if full_name in DESC:
        repo["description"] = DESC[full_name]
    return repo


def format_compact_count(count: int) -> str:
    if count < 1000:
        return str(count)
    return f"{count / 1000:.1f}k".replace(".0k", "k")


def estimate_text_width(text: str, font_px: float) -> float:
    total = 0.0
    for ch in text:
        if unicodedata.east_asian_width(ch) in ("W", "F"):
            total += font_px * 1.02
        elif ch in "ilI.,:;'!| ":
            total += font_px * 0.34
        elif ch in "mwMW@%":
            total += font_px * 0.82
        else:
            total += font_px * 0.56
    return total


def truncate_description(desc: str, max_px: float = 676.0) -> str:
    cleaned = re.sub(r"\s+", " ", (desc or "").strip())
    if not cleaned:
        return "No description provided."
    if estimate_text_width(cleaned, 13.0) <= max_px:
        return cleaned
    acc, width = [], 0.0
    budget = max_px - estimate_text_width("...", 13.0)
    for ch in cleaned:
        ch_w = estimate_text_width(ch, 13.0)
        if width + ch_w > budget:
            break
        acc.append(ch)
        width += ch_w
    truncated = "".join(acc).rstrip()
    if " " in truncated and all(ord(c) < 128 for c in truncated[-12:]):
        last_space = truncated.rfind(" ")
        if last_space > len(truncated) - 14:
            truncated = truncated[:last_space].rstrip(" ,;:-")
    return f"{truncated}..."


def render_contrib_svg(repo: dict, mode: str) -> str:
    palette = THEMES[mode]
    full_name = html.escape(repo["full_name"])
    description = html.escape(truncate_description(repo.get("description") or ""))
    lang = repo.get("language")
    lang_color = LANGUAGE_COLORS.get(lang, "#22C55E")
    stars = int(repo.get("stargazers_count", 0))
    forks = int(repo.get("forks_count", 0))
    commits = int(repo.get("_commits", 0))
    commit_label = f"{commits:,} commit" if commits == 1 else f"{commits:,} commits"

    meta_groups, cursor_x = [], 0.0
    if lang:
        meta_groups.append(
            f'<g transform="translate({cursor_x:.1f}, 0)">'
            f'<g data-testid="primary-lang">'
            f'<circle data-testid="lang-color" cx="0" cy="-5" r="6" fill="{lang_color}" />'
            f'<text data-testid="lang-name" class="gray" x="15">{html.escape(lang)}</text>'
            f"</g></g>")
        cursor_x += 15.0 + estimate_text_width(lang, 12.0) + 18.0
    for value, path, testid in ((stars, STAR_OCTICON_PATH, "stargazers"),
                                (forks, FORK_OCTICON_PATH, "forkcount")):
        if value > 0:
            label = format_compact_count(value)
            meta_groups.append(
                f'<g transform="translate({cursor_x:.1f}, 0)">'
                f'<svg class="icon" y="-12" viewBox="0 0 16 16" version="1.1" width="16" height="16">'
                f'<path fill-rule="evenodd" d="{path}"/></svg>'
                f'<g transform="translate(20, 0)">'
                f'<text data-testid="{testid}" class="gray">{label}</text></g></g>')
            cursor_x += 20.0 + estimate_text_width(label, 12.0) + 18.0
    meta_groups.append(
        f'<g transform="translate({cursor_x:.1f}, 0)">'
        f'<svg class="icon" y="-12" viewBox="0 0 16 16" version="1.1" width="16" height="16">'
        f'<path fill-rule="evenodd" d="{COMMIT_OCTICON_PATH}"/></svg>'
        f'<g transform="translate(20, 0)">'
        f'<text data-testid="commitcount" class="gray">{commit_label}</text></g></g>')
    meta_svg = "\n      ".join(meta_groups)
    title_desc = f"{full_name} — {stars:,} stars, {commits:,} commits contributed"

    return f"""<svg width="738" height="120" viewBox="0 0 738 120" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{title_desc}">
  <title>{full_name}</title>
  <style>
    .header {{
      font: 600 18px 'Segoe UI', Ubuntu, -apple-system, BlinkMacSystemFont, Sans-Serif;
      fill: {palette['title']};
    }}
    @supports(-moz-appearance: auto) {{
      .header {{ font-size: 15.5px; }}
    }}
    .description {{
      font: 400 13px 'Segoe UI', Ubuntu, -apple-system, BlinkMacSystemFont, Sans-Serif;
      fill: {palette['text']};
    }}
    .gray {{
      font: 400 12px 'Segoe UI', Ubuntu, -apple-system, BlinkMacSystemFont, Sans-Serif;
      fill: {palette['text']};
    }}
    .icon {{
      fill: {palette['icon']};
      display: block;
    }}
  </style>
  <rect x="0.5" y="0.5" rx="12" width="737" height="119" fill="{palette['bg']}" stroke="{palette['border']}" stroke-opacity="1" />
  <g transform="translate(25, 35)">
    <svg class="icon" x="0" y="-13" viewBox="0 0 16 16" version="1.1" width="16" height="16">
      <path fill-rule="evenodd" d="{REPO_OCTICON_PATH}"/>
    </svg>
    <g transform="translate(25, 0)">
      <text x="0" y="0" class="header">{full_name}</text>
    </g>
  </g>
  <g transform="translate(0, 55)">
    <text class="description" x="25" y="-5">
      <tspan dy="1.2em" x="25">{description}</tspan>
    </text>
    <g transform="translate(30, 45)">
      {meta_svg}
    </g>
  </g>
</svg>
"""


def generate_cards(prefix: str, repos: list[dict]) -> str:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    rows = []
    for idx, repo in enumerate(repos, start=1):
        commits = int(repo["_commits"])
        word = "commit" if commits == 1 else "commits"
        for mode in ("light", "dark"):
            (ASSETS_DIR / f"{prefix}-{idx}-{mode}.svg").write_text(
                render_contrib_svg(repo, mode), encoding="utf-8")
        rows.append(
            f'<p align="left">\n'
            f'  <a href="https://github.com/{repo["full_name"]}">'
            f"<picture>"
            f'<source media="(prefers-color-scheme: dark)" srcset="./assets/{prefix}-{idx}-dark.svg" />'
            f'<source media="(prefers-color-scheme: light)" srcset="./assets/{prefix}-{idx}-light.svg" />'
            f'<img align="center" alt="{html.escape(repo["full_name"])} ({commits} {word})" '
            f'src="./assets/{prefix}-{idx}-light.svg" />'
            f"</picture></a>\n</p>")
    return "\n".join(rows)


def replace_section(content: str, marker: str, body: str) -> str:
    pattern = re.compile(
        rf"(<!-- {re.escape(marker)}:START -->).*?(<!-- {re.escape(marker)}:END -->)",
        re.DOTALL)
    new, count = pattern.subn(
        lambda _: f"<!-- {marker}:START -->\n{body}\n<!-- {marker}:END -->", content)
    if count == 0:
        raise RuntimeError(f"Marker {marker} not found in README.md")
    return new


def main() -> int:
    readme = README_PATH.read_text(encoding="utf-8")
    for marker, prefix, names in SECTIONS:
        repos = [fetch_repo(n) for n in names]
        readme = replace_section(readme, marker, generate_cards(prefix, repos))
        print(marker, [(r["full_name"], r["stargazers_count"], r["_commits"])
                       for r in repos])
    README_PATH.write_text(readme, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
