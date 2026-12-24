#!/usr/bin/env python3
"""Render the linked SVGs and repository stats without rewriting README.md."""
from __future__ import annotations

import html
import json
import os
import pathlib
import re
import urllib.request
from typing import NamedTuple

ROOT = pathlib.Path(__file__).resolve().parents[1]
STATS_PATH = ROOT / "STATS.md"
ASSETS_DIR = ROOT / "assets"
ART_DIR = pathlib.Path(__file__).with_name("art")
USER = "arookieofc"


class Card(NamedTuple):
    repo: str
    title: str
    caption: str
    light: str
    dark: str


# Each card has a hand-drawn 40 x 32 SVG named after the repository.
CARDS = [
    Card("unixwin/niubash", "Niubash", "Bash on Windows", "#dbf6ed", "#12342f"),
    Card("unixwin/WinuxCmd", "WinuxCmd", "Unix commands", "#ffebd1", "#38241e"),
    Card("unixwin/rubash", "rubash", "Bash 5.3 engine", "#eae4ff", "#292347"),
]

# Shared by the repository table and language chart, including collaborations.
REPOS = [card.repo for card in CARDS] + ["l0ng-ai/openidea", "microsoft/coreutils"]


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
    return repo


def format_compact_count(count: int) -> str:
    if count < 1000:
        return str(count)
    return f"{count / 1000:.1f}k".replace(".0k", "k")


def render_card(card: Card, repo: dict) -> str:
    """One theme-aware image per link, with light colors as the fallback."""
    name = card.repo.split("/")[-1]
    sprite = (ART_DIR / f"{name.lower()}.svg").read_text(encoding="utf-8").strip()
    title = html.escape(card.title)
    caption = html.escape(card.caption)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="256" height="201" viewBox="0 0 240 188" role="img" aria-label="{title} — {caption}">
  <title>{title} — {caption}</title>
  <style>
    text {{ font-family: 'Segoe UI', Ubuntu, sans-serif; }}
    .name {{ font-family: Consolas, 'Liberation Mono', monospace; font-weight: bold; }}
    @media (prefers-color-scheme: dark) {{
      .panel {{ fill: {card.dark}; stroke: #f3f7ff; }}
      .name, .shadow {{ fill: #f3f7ff; }}
      .muted {{ fill: #bbccdf; }}
    }}
  </style>
  <rect x="1" y="1" width="238" height="186" rx="13" class="panel" fill="{card.light}" stroke="#17263b" stroke-opacity=".1"/>
  <g transform="translate(56 14) scale(3.2)">
    <path class="shadow" fill="#17263b" opacity=".12" d="M6 29h28v1h3v1h-3v1H6v-1H3v-1h3z"/>
    <path class="muted" fill="#445670" opacity=".65" d="M-2 7h1v2h2v1h-2v2h-1v-2h-2V9h2zM38 2h1v1h1v1h-1v1h-1V4h-1V3h1zM1 20h1v1H1z"/>
    {sprite}
  </g>
  <g text-anchor="middle">
    <text class="name" x="120" y="143" font-size="30" fill="#17263b">{title}</text>
    <text x="120" y="170" font-size="20" class="muted" fill="#445670">{caption}</text>
  </g>
  <g transform="translate(14 12)">
    <path fill="#ffbf42" stroke="#9b6218" stroke-width="1.2" stroke-linejoin="round"
          d="M8 0l2.6 5.1 5.4.8-4 4 .9 5.6L8 13l-5 2.5 1-5.6-4-4 5.5-.8z"/>
    <text x="22" y="14" class="muted" fill="#445670" font-size="16" font-weight="600">{format_compact_count(repo['stargazers_count'])}</text>
  </g>
</svg>
"""


def stat_card(title: str, scope: str, symbol: str, body: str) -> str:
    """Two 386px wide charts fit the project row and wrap on narrow screens."""
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="386" height="212" viewBox="0 0 386 212" role="img" aria-label="{title} · {scope}">
  <title>{title} · {scope}</title>
  <style>
    text {{ font: 15px 'Segoe UI', Ubuntu, sans-serif; fill: #d9e6f2; }}
    .heading, .num {{ font-family: Consolas, 'Liberation Mono', monospace; font-weight: bold; }}
    .heading {{ font-size: 20px; fill: #f5fafb; }}
    .num {{ font-size: 16px; text-anchor: end; fill: #79efcd; }}
    .note {{ font-size: 13px; fill: #afc8d9; }}
  </style>
  <rect x="1" y="1" width="384" height="210" rx="12" fill="#0d2030" stroke="#254559"/>
  <path transform="translate(21 17)" fill="#72ecca" d="{symbol}"/>
  <text class="heading" x="52" y="34">{title}</text>
  <text class="note" text-anchor="end" x="364" y="33">{scope}</text>
  <path d="M21 49h343" stroke="#2a4657"/>
  {body.strip()}
</svg>
"""


def repo_table(repos: list[dict]) -> str:
    lines = [
        "| Repo | Stars | Forks | Commits |",
        "| :--- | ---: | ---: | ---: |",
    ]
    for repo in repos:
        full_name = repo["full_name"]
        name = full_name.split("/")[-1]
        stars = format_compact_count(repo["stargazers_count"])
        forks = format_compact_count(repo["forks_count"])
        lines.append(
            f'| [{name}](https://github.com/{full_name}) | {stars} | {forks} | {repo["_commits"]:,} |')
    return "\n".join(lines)


def update_stats_table(heading: str, table: str, path=STATS_PATH) -> None:
    """Replace only the table immediately under a Markdown heading."""
    path = pathlib.Path(path)
    content = path.read_text(encoding="utf-8")
    pattern = rf"(?m)^(## {re.escape(heading)}\n\n)\|[^\n]*(?:\n\|[^\n]*)*"
    updated, count = re.subn(pattern, lambda m: m[1] + table, content)
    if count != 1:
        raise ValueError(f"Expected one table under '{heading}' in {path}")
    if updated != content:
        path.write_text(updated, encoding="utf-8")


def main() -> int:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    repos = {name: fetch_repo(name) for name in REPOS}
    for card in CARDS:
        name = card.repo.split("/")[-1].lower()
        svg = render_card(card, repos[card.repo])
        (ASSETS_DIR / f"{name}.svg").write_text(svg, encoding="utf-8")
    update_stats_table("Repositories", repo_table(list(repos.values())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
