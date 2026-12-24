#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Top Languages 卡片生成器：github-readme-stats compact 布局的深色卡片。
顶部一条堆叠进度条，下方色块 + 名称 + 占比两列图例。

设计用于 GitHub Actions（也可本地运行），仅 Python 标准库。
统计口径：unixwin 核心仓 + 协作者仓（openidea/coreutils）。

环境变量:
  GITHUB_TOKEN  可选。Actions 内用 secrets.GITHUB_TOKEN；本地缺省时尝试 `gh auth token`
  GITHUB_USER   用户名，默认 arookieofc
  OUTPUT_PATH   输出文件名，默认 assets/top-languages.svg
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from xml.sax.saxutils import escape

if __package__:
    from .update_readme import REPOS, stat_card
else:
    from update_readme import REPOS, stat_card


USER = os.environ.get("GITHUB_USER", "arookieofc")
ROOT = Path(__file__).resolve().parents[1]
OUTPUT_PATH = Path(os.environ.get("OUTPUT_PATH", ROOT / "assets" / "top-languages.svg"))

LANG_COLORS = {
    "C++": "#f34b7d",
    "C": "#555555",
    "Rust": "#dea584",
    "Java": "#b07219",
    "Python": "#ffd263",
    "TypeScript": "#64acff",
    "JavaScript": "#f1e05a",
    "Vue": "#41b883",
    "HTML": "#e34c26",
    "CSS": "#b397ec",
    "Go": "#00ADD8",
    "Kotlin": "#A97BFF",
    "C#": "#178600",
    "Shell": "#89e051",
    "PowerShell": "#012456",
    "Dockerfile": "#384d54",
    "CMake": "#DA3434",
    "Lua": "#000080",
    "SQL": "#e38c00",
}

TOP_N = 6


def token():
    value = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if value:
        return value
    try:
        return subprocess.check_output(["gh", "auth", "token"], text=True).strip()
    except Exception:
        return ""


TOKEN = token()


def request_json(url):
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{USER}-top-languages",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(url, headers=headers)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code in {403, 429, 500, 502, 503, 504} and attempt < 2:
                time.sleep(2 + attempt * 3)
                continue
            raise


def collect_languages():
    languages = {}
    for full_name in REPOS:
        for name, size in request_json(
            f"https://api.github.com/repos/{full_name}/languages"
        ).items():
            languages[name] = languages.get(name, 0) + int(size)
    return languages


def render_svg(languages):
    total_all = sum(languages.values()) or 1
    top = sorted(languages.items(), key=lambda item: item[1], reverse=True)[:TOP_N]

    bar_x, bar_w = 21, 344
    bar_y, bar_h = 69, 13

    # 与图例使用同一个分母，未列出的语言保留为进度条底色。
    segs = []
    x = bar_x
    for name, size in top:
        w = bar_w * size / total_all
        segs.append(f'<rect x="{x:.2f}" y="{bar_y}" width="{w:.2f}" height="{bar_h}" fill="{LANG_COLORS.get(name, "#64748b")}"/>')
        x += w

    # 图例：两列
    legend = []
    for i, (name, size) in enumerate(top):
        pct = size / total_all * 100
        cx = 21 + (i % 2) * 186
        cy = 115 + (i // 2) * 36
        color = LANG_COLORS.get(name, "#64748b")
        legend.append(f'<rect x="{cx}" y="{cy - 10}" width="10" height="10" rx="2" fill="{color}"/>')
        legend.append(f'<text x="{cx + 18}" y="{cy}">{escape(name)}</text>')
        legend.append(f'<text class="num" x="{cx + 158}" y="{cy}">{pct:.2f}%</text>')

    body = f'''
  <defs>
    <clipPath id="langbar"><rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="6"/></clipPath>
  </defs>
  <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="6" fill="#364b60"/>
  <g clip-path="url(#langbar)">
    {"".join(segs)}
  </g>
  {"".join(legend)}'''
    return stat_card("Languages", f"{len(REPOS)} repos · by code size",
                     "M7 2h4L4 10l7 8H7l-7-8zM15 2h4l7 8-7 8h-4l7-8z", body)


def main():
    languages = collect_languages()
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(render_svg(languages), encoding="utf-8")
    top = sorted(languages.items(), key=lambda item: item[1], reverse=True)[:TOP_N]
    print(f"[top-languages] {OUTPUT_PATH} 生成完毕")
    print(json.dumps({k: v for k, v in top}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"failed to generate top languages: {exc}", file=sys.stderr)
        raise
