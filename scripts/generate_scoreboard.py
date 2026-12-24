#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GitHub Scoreboard 生成器
统计用户个人 + 所在组织 + 协作仓库的 star 总数，渲染成 github-readme-stats 同风格 SVG。

设计用于 GitHub Actions（也可本地运行），零第三方依赖（仅 Python 标准库）。

环境变量:
  GITHUB_TOKEN  必填。Actions 内直接用 secrets.GITHUB_TOKEN 即可
  GITHUB_USERS  逗号分隔的本人账号，默认 arookieofc,arookieofc-dev,arookieofc-ai（合并统计，逐账号标注占比）
  GITHUB_ORGS   逗号分隔的组织名；默认 unixwin
  OUTPUT_PATH   输出文件名，默认 assets/scoreboard.svg
  SUMMARY_PATH  主页统计卡片，默认与 OUTPUT_PATH 同目录的 github-stats.svg

口径:
  own    个人 OWNER 非 fork 仓库 star
  org    上述组织名下非 fork 仓库 star（组织成员身份，是否亲手贡献都算）
  collab COLLABORATOR 非 fork 仓库 star（已计入组织的自动去重）
"""

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

if __package__:
    from .update_readme import STATS_PATH, stat_card, update_stats_table
else:
    from update_readme import STATS_PATH, stat_card, update_stats_table

GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")
GITHUB_USERS = [u.strip() for u in os.environ.get("GITHUB_USERS", "arookieofc,arookieofc-dev,arookieofc-ai").split(",") if u.strip()]
GITHUB_ORGS = [o.strip() for o in os.environ.get("GITHUB_ORGS", "unixwin").split(",") if o.strip()]
OUTPUT_PATH = os.environ.get("OUTPUT_PATH", "assets/scoreboard.svg")

GRAPHQL_API = "https://api.github.com/graphql"
REST_API = "https://api.github.com"


# ---------------------------------------------------------------- HTTP helpers

def http_json(url, token, payload=None, headers=None):
    """GET/POST 一个 JSON，带自动重试。

    403/429 时读响应体和限流头再决定等多久：GitHub 的 Search API
    触发主/次级限流都返回 403，旧实现把响应体吞掉、1/2/4 秒盲重试，
    日志里只剩一句 "HTTP Error 403: Forbidden"，既查不出原因，
    短间隔重试还会把次级限流拖得更久。
    """
    data = json.dumps(payload).encode() if payload is not None else None
    rate_limit_retries = 0
    for attempt in range(6):
        try:
            req = urllib.request.Request(url, data=data, method="POST" if data else "GET")
            req.add_header("Authorization", f"bearer {token}")
            req.add_header("User-Agent", "scoreboard-action")
            req.add_header("Accept", "application/vnd.github+json")
            for k, v in (headers or {}).items():
                req.add_header(k, v)
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            body = e.read().decode(errors="replace")
            try:
                message = json.loads(body).get("message", body)
            except ValueError:
                message = body
            rate_limited = e.code in (403, 429) and (
                "rate limit" in message.lower()
                or e.headers.get("x-ratelimit-remaining") == "0"
                or e.headers.get("retry-after") is not None
            )
            if not rate_limited and e.code < 500:
                raise RuntimeError(f"GitHub API {e.code} {url}: {message}") from e
            # 限流最多等 3 轮（每轮至多 60s），别把 job 的 5 分钟超时耗光
            if attempt == 5 or (rate_limited and rate_limit_retries >= 3):
                raise RuntimeError(f"GitHub API {e.code} {url}: {message}") from e
            if rate_limited:
                rate_limit_retries += 1
                retry_after = e.headers.get("retry-after")
                reset = e.headers.get("x-ratelimit-reset")
                if retry_after:
                    wait = float(retry_after)
                elif e.headers.get("x-ratelimit-remaining") == "0" and reset:
                    wait = max(1.0, float(reset) - time.time() + 1)
                else:
                    # 次级限流且没给 Retry-After：官方建议至少等一分钟再指数退避
                    wait = 60.0 * (2 ** attempt)
                wait = min(wait, 60.0)
            else:
                wait = 2 ** attempt
            print(f"[scoreboard] {e.code} {message}，{wait:.0f}s 后重试 "
                  f"({attempt + 1}/5): {url}", file=sys.stderr)
            time.sleep(wait)
        except Exception:
            if attempt == 5:
                raise
            time.sleep(2 ** attempt)


def graphql(token, query):
    return http_json(GRAPHQL_API, token, payload={"query": query})


def rest_search(token, query_string):
    """GitHub 搜索接口，返回 total_count。带 token 时可覆盖私有仓库。

    Search API 限流比普通接口紧得多（认证 30 次/分钟），连发容易撞
    次级限流（403）；每次调用前停 2 秒，把速率压在限额内。
    """
    time.sleep(2)
    url = f"{REST_API}/search/{query_string}&per_page=1"
    result = http_json(url, token, headers={"Accept": "application/vnd.github+json"})
    return result.get("total_count", 0)


def org_alias(org):
    return "org_" + re.sub(r"\W", "_", org)


# ---------------------------------------------------------------- 数据抓取

def fetch_data(token, users, orgs):
    """合并本人多个账号：仓库按 nameWithOwner 去重（own > org > collab），
    commits/PRs/issues/followers 逐账号统计后相加，并保留每账号占比。"""
    org_repo_parts = ""
    for org in orgs:
        org_repo_parts += f'''
        {org_alias(org)}: organization(login: "{org}") {{
          login
          repositories(first: 100, isFork: false) {{
            totalCount
            nodes {{ stargazerCount nameWithOwner }}
          }}
        }}'''
    user_parts = ""
    for i, user in enumerate(users):
        user_parts += f'''
        u{i}: user(login: "{user}") {{
          login
          followers {{ totalCount }}
          pullRequests {{ totalCount }}
          issues {{ totalCount }}
          contributionsCollection {{ totalPullRequestReviewContributions }}
          own: repositories(ownerAffiliations: OWNER, isFork: false, first: 100,
                        orderBy: {{field: STARGAZERS, direction: DESC}}) {{
            totalCount
            nodes {{ stargazerCount nameWithOwner }}
          }}
          collab: repositories(ownerAffiliations: COLLABORATOR, isFork: false, first: 100,
                        orderBy: {{field: STARGAZERS, direction: DESC}}) {{
            totalCount
            nodes {{ stargazerCount nameWithOwner }}
          }}
        }}'''
    data = graphql(token, "{" + user_parts + org_repo_parts + "}")
    if "errors" in data:
        raise RuntimeError(f"GraphQL 查询失败: {json.dumps(data['errors'], ensure_ascii=False)}")
    d = data["data"]

    # 仓库去重：同一仓库被多个账号 own/collab 或属于组织时只算一次
    repo_cat = {}   # nameWithOwner -> (category, stars)
    def add_repo(name, stars, cat):
        rank = {"own": 0, "org": 1, "collab": 2}
        if name not in repo_cat or rank[cat] < rank[repo_cat[name][0]]:
            repo_cat[name] = (cat, stars)

    org_details = []
    for org in orgs:
        node = d.get(org_alias(org))
        if node is None:
            continue
        org_details.append((node["login"], node["repositories"]["totalCount"],
                            sum(n["stargazerCount"] for n in node["repositories"]["nodes"])))
        for n in node["repositories"]["nodes"]:
            add_repo(n["nameWithOwner"], n["stargazerCount"], "org")

    per_account = []
    for i, user in enumerate(users):
        u = d[f"u{i}"]
        for n in u["own"]["nodes"]:
            add_repo(n["nameWithOwner"], n["stargazerCount"], "own")
        for n in u["collab"]["nodes"]:
            add_repo(n["nameWithOwner"], n["stargazerCount"], "collab")
        per_account.append({
            "login": user,
            "commits": rest_search(token, f"commits?q=author:{user}"),
            # PRs/issues 用 GraphQL totalCount（与 search/issues 的
            # author:+type: 口径一致，2026-12-16 三账号实测数字相同），
            # 少打 6 次 Search API，避开它最容易触发的 403 次级限流。
            "prs": u["pullRequests"]["totalCount"],
            "issues": u["issues"]["totalCount"],
            "followers": u["followers"]["totalCount"],
            "reviews": u["contributionsCollection"]["totalPullRequestReviewContributions"],
        })

    stars = {"own": 0, "org": 0, "collab": 0}
    repos = {"own": 0, "org": 0, "collab": 0}
    collab_top = ("—", 0)
    for name, (cat, st) in repo_cat.items():
        stars[cat] += st
        repos[cat] += 1
        if cat == "collab" and st > collab_top[1]:
            collab_top = (name, st)
    stars["total"] = sum(stars.values())

    return {
        "user": users[0],
        "users": users,
        "per_account": per_account,
        "orgs": org_details,
        "stars": stars,
        "repos": repos,
        "collab_top": collab_top,
        "commits": sum(a["commits"] for a in per_account),
        "prs": sum(a["prs"] for a in per_account),
        "issues": sum(a["issues"] for a in per_account),
        "reviews": sum(a["reviews"] for a in per_account),
        "followers": sum(a["followers"] for a in per_account),
    }


# ---------------------------------------------------------------- 等级评定
# 算法照抄 anuraghazra/github-readme-stats src/calculateRank.js (MIT License)
# 指数 CDF(commits/PRs/issues/reviews) + 对数正态近似(stars/followers)，
# 各指标加权平均后 rank = 1 - 平均值，即"未超越全站用户的百分比"。
# 等级刻度与原版一致，九档: S/A+/A/A-/B+/B/B-/C+/C。
# 口径说明: commits 为全历史口径(对应原版 all_commits=True 的中位数 1000)。

def exponential_cdf(x):
    return 1 - 2 ** -x


def log_normal_cdf(x):
    # 原版同款近似
    return x / (1 + x)


def calculate_rank(stats):
    """返回 (等级, top 百分位)。权重、中位数、阈值与原版完全一致。"""
    COMMITS_MEDIAN = 1000  # 原版 all_commits=True 时的中位数
    COMMITS_WEIGHT = 2
    PRS_MEDIAN, PRS_WEIGHT = 50, 3
    ISSUES_MEDIAN, ISSUES_WEIGHT = 25, 1
    REVIEWS_MEDIAN, REVIEWS_WEIGHT = 2, 1
    STARS_MEDIAN, STARS_WEIGHT = 50, 4
    FOLLOWERS_MEDIAN, FOLLOWERS_WEIGHT = 10, 1

    total_weight = (
        COMMITS_WEIGHT + PRS_WEIGHT + ISSUES_WEIGHT
        + REVIEWS_WEIGHT + STARS_WEIGHT + FOLLOWERS_WEIGHT
    )

    rank = 1 - (
        COMMITS_WEIGHT * exponential_cdf(stats["commits"] / COMMITS_MEDIAN)
        + PRS_WEIGHT * exponential_cdf(stats["prs"] / PRS_MEDIAN)
        + ISSUES_WEIGHT * exponential_cdf(stats["issues"] / ISSUES_MEDIAN)
        + REVIEWS_WEIGHT * exponential_cdf(stats["reviews"] / REVIEWS_MEDIAN)
        + STARS_WEIGHT * log_normal_cdf(stats["stars"]["total"] / STARS_MEDIAN)
        + FOLLOWERS_WEIGHT * log_normal_cdf(stats["followers"] / FOLLOWERS_MEDIAN)
    ) / total_weight

    percent = rank * 100

    # 原版九档阈值
    THRESHOLDS = [1, 12.5, 25, 37.5, 50, 62.5, 75, 87.5, 100]
    LEVELS = ["S", "A+", "A", "A-", "B+", "B", "B-", "C+", "C"]
    level = LEVELS[next(i for i, t in enumerate(THRESHOLDS) if percent <= t)]
    return level, percent


GRADE_COLOR = {
    "S": "#22C55E", "A+": "#ff7b72", "A": "#4ADE80", "A-": "#7ee787",
    "B+": "#7ee787", "B": "#79c0ff", "B-": "#79c0ff", "C+": "#94A3B8", "C": "#94A3B8",
}


# ---------------------------------------------------------------- SVG 渲染
# 风格对齐 github-readme-stats 的 radical 主题: 深紫底 / 玫红标题 / 青色文字 / 黄色数值

BG = "#0E1223"
BORDER = "#22C55E"
TITLE = "#4ADE80"
TEXT = "#E2E8F0"
VALUE = "#4ADE80"
SUBTLE = "#94A3B8"


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def fmt(n):
    return f"{n:,}"


def icon(kind, x, y, color=BORDER):
    """14px 小图标，位于 (x, y) 为左上角。"""
    c = color
    if kind == "star":
        return f'<path transform="translate({x},{y})" d="M7 0l2.1 4.4 4.9.6-3.6 3.3.9 4.7L7 10.7 2.7 13l.9-4.7L0 5l4.9-.6z" fill="{c}"/>'
    if kind == "commit":
        return (f'<g transform="translate({x},{y})" fill="none" stroke="{c}" stroke-width="1.6">'
                f'<circle cx="7" cy="7" r="3.2" fill="{BG}" stroke="{c}"/>'
                f'<path d="M7 0v3.4M7 10.6V14"/></g>')
    if kind == "pr":
        return (f'<g transform="translate({x},{y})" fill="none" stroke="{c}" stroke-width="1.6">'
                f'<circle cx="3" cy="3" r="2.2"/><path d="M3 5.5V13"/><circle cx="11" cy="11" r="2.2"/>'
                f'<path d="M11 8.5V6a2.5 2.5 0 0 0-2.5-2.5H6"/><path d="M7.8 1.6L6 3.5l1.8 1.9" fill="none"/></g>')
    if kind == "issue":
        return (f'<g transform="translate({x},{y})" fill="none" stroke="{c}" stroke-width="1.6">'
                f'<circle cx="7" cy="7" r="5.6"/><circle cx="7" cy="7" r="2" fill="{c}" stroke="none"/></g>')
    if kind == "follower":
        return (f'<g transform="translate({x},{y})" fill="{c}">'
                f'<circle cx="7" cy="4" r="3.2"/><path d="M1 14c0-3.3 2.7-5.5 6-5.5s6 2.2 6 5.5z"/></g>')
    if kind == "collab":
        return (f'<g transform="translate({x},{y})" fill="{c}">'
                f'<circle cx="4.5" cy="4.5" r="2.6"/><path d="M0 13.5c0-2.8 2-4.5 4.5-4.5s4.5 1.7 4.5 4.5z"/>'
                f'<circle cx="10" cy="5.5" r="2.1" opacity="0.65"/><path d="M8 13.5c.2-2.3 1.4-3.7 3.2-4.1 1.5-.3 2.8.6 2.8 2.3v1.8z" opacity="0.65"/></g>')
    if kind == "org":
        return (f'<g transform="translate({x},{y})" fill="none" stroke="{c}" stroke-width="1.6">'
                f'<rect x="1" y="2.5" width="5" height="5" rx="1"/><rect x="8" y="2.5" width="5" height="5" rx="1"/>'
                f'<rect x="1" y="9" width="5" height="5" rx="1"/><rect x="8" y="9" width="5" height="5" rx="1"/></g>')
    return ""


def render_svg(stats, grade, percentile):
    names = [o for o, _, _ in stats["orgs"]]
    org_extra = " · ".join(names) if len(names) <= 2 else f'{names[0]} · {names[1]} · +{len(names) - 2}'
    top_name, top_stars = stats["collab_top"]
    collab_extra = f'{top_name} · {fmt(top_stars)}' if top_stars else "—"
    s = stats["stars"]

    rows = [
        ("star", "Total Stars", fmt(s["total"]), f'own {fmt(s["own"])} · org {fmt(s["org"])} · collab {fmt(s["collab"])}'),
        ("commit", "Total Commits", fmt(stats["commits"]), "all-time · 3 accounts"),
        ("pr", "Total PRs", fmt(stats["prs"]), "all-time · 3 accounts"),
        ("issue", "Total Issues", fmt(stats["issues"]), "all-time · 3 accounts"),
        ("pr", "PR Reviews", fmt(stats["reviews"]), "last year · 3 accounts"),
        ("follower", "Followers", fmt(stats["followers"]), ""),
        ("org", "Org Repos", fmt(stats["repos"]["org"]), esc(org_extra)),
        ("collab", "Collab Repos", fmt(stats["repos"]["collab"]), esc(collab_extra)),
    ]

    row_h = 25
    pad_top = 44
    height = pad_top + len(rows) * row_h + 14
    width = 500

    # 列位: 图标 26 | 标签 50 | 补充说明 168 | 数值右对齐 356（右侧留出徽章圆环）
    row_svg = []
    for i, (ic, label, value, extra) in enumerate(rows):
        y = pad_top + i * row_h
        text_y = y + 13
        parts = [icon(ic, 26, y)]
        parts.append(f'<text x="50" y="{text_y}" fill="{TEXT}" font-size="14">{label}</text>')
        if extra:
            parts.append(f'<text x="168" y="{text_y}" fill="{SUBTLE}" font-size="10.5">{extra}</text>')
        parts.append(f'<text x="356" y="{text_y}" fill="{VALUE}" font-size="14" font-weight="600" text-anchor="end">{value}</text>')
        row_svg.append("".join(parts))

    ring_r = 46
    cx = width - 68
    cy = pad_top + 62
    gcolor = GRADE_COLOR[grade]

    svg = f'''<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{esc(stats['user'])} scoreboard">
  <style>
    text {{ font-family: 'Segoe UI', Ubuntu, Sans-Serif; }}
    .title {{ font-weight: 600; }}
  </style>
  <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="4.5" fill="{BG}" stroke="#{BORDER[1:]}" stroke-opacity="0.6"/>
  <text x="26" y="28" fill="{TITLE}" font-size="17" class="title">{esc(stats['user'])} · GitHub Scoreboard</text>
  {"".join(row_svg)}
  <circle cx="{cx}" cy="{cy}" r="{ring_r}" fill="none" stroke="{gcolor}" stroke-width="2.5" stroke-dasharray="4 3"/>
  <circle cx="{cx}" cy="{cy}" r="{ring_r - 5}" fill="{gcolor}" fill-opacity="0.08"/>
  <text x="{cx}" y="{cy - 2}" fill="{gcolor}" font-size="30" font-weight="700" text-anchor="middle">{grade}</text>
  <text x="{cx}" y="{cy + 16}" fill="{SUBTLE}" font-size="10" text-anchor="middle">top {percentile:.1f}%</text>
</svg>'''
    return svg


def render_summary(stats, grade):
    """主页保留汇总指标，星数来源和估算方法在 STATS.md 展开。"""
    rows = [
        ("commit", "Commits", stats["commits"]),
        ("pr", "Pull requests", stats["prs"]),
        ("issue", "Issues", stats["issues"]),
        ("pr", "Reviews · 12 mo", stats["reviews"]),
        ("follower", "Followers", stats["followers"]),
        ("star", "Stars incl. collabs", stats["stars"]["total"]),
    ]
    parts = []
    for index, (kind, label, count) in enumerate(rows):
        y = 73 + index * 24
        parts.append(icon(kind, 21, y - 12, "#ffd28a" if kind == "star" else "#81bfcf"))
        parts.append(f'<text x="45" y="{y}">{label}</text>')
        parts.append(f'<text class="num" x="226" y="{y}">{fmt(count)}</text>')
    parts.append(f"""
  <g transform="translate(304 117)">
    <circle r="43" fill="#143543" stroke="#51ceaf" stroke-dasharray="5 3" stroke-width="3"/>
    <path fill="#ffd28a" d="M34-39h3v5h5v3h-5v5h-3v-5h-5v-3h5zM-45 20h3v4h4v3h-4v4h-3v-4h-4v-3h4z"/>
    <text class="heading" style="font-size:36px" y="12" text-anchor="middle">{grade}</text>
    <text class="note" text-anchor="middle" y="68">Est. rank</text>
  </g>""")
    n = len(stats["per_account"])
    return stat_card("GitHub stats", f"{n} account{'s' if n != 1 else ''}",
                     "M0 11h5v9H0zM8 5h5v15H8zM16 0h5v20h-5z", "".join(parts))


def update_account_table(stats, path=STATS_PATH):
    """用短列名显示三个账号，方便在手机上对比活动数据。"""
    labels = {"arookieofc": "Main", "arookieofc-dev": "Dev", "arookieofc-ai": "AI"}
    accounts = stats["per_account"]
    headers = []
    for account in accounts:
        login = account["login"]
        headers.append(f"[{labels.get(login, login)}](https://github.com/{login})")
    lines = [
        "| Metric | " + " | ".join(headers) + " |",
        "| :--- |" + " ---: |" * len(accounts),
    ]
    for metric in ("commits", "prs", "issues", "reviews", "followers"):
        title = "PRs" if metric == "prs" else metric.title()
        values = " | ".join(fmt(account[metric]) for account in accounts)
        lines.append(f"| {title} | {values} |")
    update_stats_table("Accounts", "\n".join(lines), path)


# ---------------------------------------------------------------- main

def main():
    if not GITHUB_TOKEN:
        raise SystemExit("缺少环境变量 GITHUB_TOKEN")

    stats = fetch_data(GITHUB_TOKEN, GITHUB_USERS, GITHUB_ORGS)
    grade, percentile = calculate_rank(stats)

    svg = render_svg(stats, grade, percentile)
    os.makedirs(os.path.dirname(OUTPUT_PATH) or ".", exist_ok=True)
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        f.write(svg)
    summary = os.environ.get("SUMMARY_PATH") or os.path.join(os.path.dirname(OUTPUT_PATH), "github-stats.svg")
    os.makedirs(os.path.dirname(summary) or ".", exist_ok=True)
    with open(summary, "w", encoding="utf-8") as f:
        f.write(render_summary(stats, grade))
    update_account_table(stats)

    print(f"[scoreboard] {OUTPUT_PATH} 生成完毕")
    print(json.dumps(
        {"grade": grade, "top_percent": round(percentile, 2), **stats},
        ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
