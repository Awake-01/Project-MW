#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build.py —— 将 GitHub Issues 转换为静态博客页面
  1. 读取所有开放 Issue（含正文、标签、作者、时间）
  2. 每个 Issue 渲染为 posts/issue-<number>.html
  3. 汇总生成 main.html（博客主页面）

依赖：仅 Python 标准库。Markdown→HTML 优先使用 GitHub API 的
rendered_body（GraphQL），不可用时回退到内置的轻量转换器。
"""
import json
import os
import re
import urllib.request

API = os.environ.get("GITHUB_API", "https://api.github.com")
REPO = os.environ.get("GITHUB_REPOSITORY", "owner/repo")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
OUT_DIR = os.environ.get("OUT_DIR") or os.path.dirname(os.path.abspath(__file__))


def api_get(url):
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "blog-builder",
    })
    if TOKEN:
        req.add_header("Authorization", "Bearer " + TOKEN)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except Exception as e:
        print(f"!! API request failed: {url}\n   -> {e}")
        raise SystemExit(f"GitHub API error: {e}")


def gql_rendered_bodies(numbers):
    """尽力通过 GraphQL 拿 issue 正文的渲染 HTML；失败则返回空表。"""
    if not numbers:
        return {}
    q = """
    query($owner:String!,$name:String!){
      repository(owner:$owner,name:$name){
        issues(first:100, states:OPEN, orderBy:{field:CREATED_AT, direction:DESC}){
          nodes { number bodyHTML }
        }
      }
    }"""
    owner, name = REPO.split("/", 1)
    req = urllib.request.Request("https://api.github.com/graphql", data=json.dumps(
        {"query": q, "variables": {"owner": owner, "name": name}}).encode(),
        headers={"Authorization": "Bearer " + TOKEN,
                 "Content-Type": "application/json",
                 "User-Agent": "blog-builder"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.load(r)
        nodes = data["data"]["repository"]["issues"]["nodes"]
        return {n["number"]: n["bodyHTML"] for n in nodes if n.get("bodyHTML")}
    except Exception as e:
        print("GraphQL rendered body unavailable, fallback to local renderer:", e)
        return {}


def fetch_issues():
    items, page = [], 1
    while True:
        batch = api_get(f"{API}/repos/{REPO}/issues?state=open&per_page=100&page={page}")
        if not batch:
            break
        items.extend(batch)
        if len(batch) < 100:
            break
        page += 1

    # 过滤掉 PR（GitHub API 中 PR 也会出现在 issues 列表里）
    items = [it for it in items if "pull_request" not in it]
    print(f"fetched {len(items)} open issue(s)")

    html_map = gql_rendered_bodies([i["number"] for i in items])

    posts = []
    for it in items:
        labels = [l["name"] for l in it.get("labels", [])]
        if "hidden" in labels:          # 打 hidden 标签可临时下架
            continue
        posts.append({
            "number": it["number"],
            "title": it["title"],
            "author": (it.get("user") or {}).get("login", "unknown"),
            "created": it["created_at"],
            "comments": it.get("comments", 0),
            "labels": [l for l in labels if l != "hidden"],
            "html": html_map.get(it["number"]) or render_fallback(it.get("body", "")),
        })
    return posts


def render_fallback(md_text):
    """极简 Markdown→HTML 兜底转换器（标题/图片/代码块/链接/粗斜体等）。"""
    text = md_text or ""

    def esc(s):
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    lines = esc(text).split("\n")
    out, in_code, para = [], False, []
    in_list = False

    def flush():
        if para:
            out.append("<p>" + "<br>".join(para) + "</p>")
            para.clear()

    for ln in lines:
        if ln.strip().startswith("```"):
            flush()
            out.append("</code></pre>" if in_code else "<pre><code>")
            in_code = not in_code
            continue
        if in_code:
            out.append(ln)
            continue
        m = re.match(r"^(#{1,4})\s+(.*)", ln)
        if m:
            flush()
            h = min(len(m.group(1)) + 2, 6)
            out.append(f"<h{h}>{m.group(2)}</h{h}>")
            continue
        m = re.match(r"^\s*!\[([^\]]*)\]\(([^)\s]+)[^)]*\)\s*$", ln)
        if m:
            flush()
            out.append(f'<figure><img src="{m.group(2)}" alt="{m.group(1)}">'
                       f'<figcaption>{m.group(1)}</figcaption></figure>')
            continue
        m = re.match(r"^\s*[-*]\s+(.*)", ln)
        if m:
            flush()
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{m.group(1)}</li>")
            continue
        if not ln.strip():
            flush()
            continue
        flush()
        if in_list:
            out.append("</ul>")
            in_list = False
        para.append(ln.strip())
    flush()
    if in_list:
        out.append("</ul>")

    html = "\n".join(out)
    html = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", html)
    html = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", html)
    html = re.sub(r"`([^`]+)`", r"<code>\1</code>", html)
    html = re.sub(r"\[([^\]]+)\]\(([^)\s]+)[^)]*\)",
                  r'<a href="\2" target="_blank" rel="noopener">\1</a>', html)
    html = re.sub(r"!\[([^\]]*)\]\(([^)\s]+)[^)]*\)",
                  r'<img src="\2" alt="\1">', html)
    return html


PAGE_TMPL = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{title}</title>
<link rel="stylesheet" href="{root}style.css">
<script id="core-js" src="{root}script.js"></script>
</head>
<body class="site-body">
<div class="site-wrap">
  <a class="back" href="{root}index.html">← 返回入口</a>
  {content}
  <div class="site-foot">共创博客 · 由 GitHub Issue #{number} 自动发布</div>
</div>
</body>
</html>
"""


def render_card(p):
    tags = "".join(f"<span>{t}</span>" for t in p["labels"])
    excerpt = re.sub(r"<[^>]+>", "", p["html"]).strip()[:120]
    return f"""<article class="article">
  <h2><a href="./posts/issue-{p['number']}.html">{p['title']}</a></h2>
  <div class="info">
    <span>👤 {p['author']}</span>
    <span>🕒 {p['created'][:10]}</span>
    <span>💬 {p['comments']}</span>
  </div>
  <div class="body"><p>{excerpt}…</p></div>
  <div class="tags">{tags}</div>
</article>"""


def build(posts):
    os.makedirs(os.path.join(OUT_DIR, "posts"), exist_ok=True)

    for p in posts:
        # 正文为空时给出占位提示，避免生成空白页面/解析异常
        body_html = p["html"] or "<p><em>（这篇 Issue 还没有正文内容）</em></p>"
        body = (f"<div class='article'><h2>{p['title']}</h2>"
                f"<div class='info'><span>👤 {p['author']}</span>"
                f"<span>🕒 {p['created'][:10]}</span></div>"
                f"<div class='body'>{body_html}</div>"
                f"<div class='tags'>" +
                "".join(f"<span>{t}</span>" for t in p["labels"]) +
                "</div></div>")
        html = PAGE_TMPL.format(title=p["title"], root="../",
                                number=p["number"], content=body)
        path = os.path.join(OUT_DIR, "posts", f"issue-{p['number']}.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        print(f"  wrote posts/issue-{p['number']}.html ({p['title']})")

    cards = "\n".join(render_card(p) for p in posts) or \
        "<div class='empty'>还没有文章～在仓库中新开一个 Issue 即可发布。</div>"
    main_content = f"""<div class="site-head">
    <h1>共创博客</h1>
    <div class="meta">共 {len(posts)} 篇 · 通过 GitHub Issue 发布</div>
  </div>
  <!-- AUTO-GENERATED from issues by GitHub Actions. DO NOT EDIT BY HAND. -->
  {cards}"""
    main_html = PAGE_TMPL.format(title="共创博客", root="",
                                 number="-", content=main_content)
    with open(os.path.join(OUT_DIR, "main.html"), "w", encoding="utf-8") as f:
        f.write(main_html)

    print(f"built {len(posts)} post(s) -> main.html + posts/")


if __name__ == "__main__":
    build(sorted(fetch_issues(), key=lambda x: x["number"], reverse=True))
