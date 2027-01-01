#!/usr/bin/env python3
"""抓微博+抖音热搜写 hot.json，有变化则 git push。任一源失败保留旧列。"""
import json
import subprocess
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
HOT = BASE / "hot.json"
BJ = timezone(timedelta(hours=8))
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


def fetch_json(url, referer=None):
    headers = {"User-Agent": UA, "Accept": "application/json, text/plain, */*"}
    if referer:
        headers["Referer"] = referer
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def clean(titles, limit=6):
    out, seen = [], set()
    for t in titles:
        if not isinstance(t, str):
            continue
        t = t.strip().lstrip("#").rstrip("#").strip()
        if t and t not in seen:
            seen.add(t)
            out.append(t)
        if len(out) >= limit:
            break
    return out


def weibo_hot():
    j = fetch_json("https://weibo.com/ajax/side/hotSearch",
                   referer="https://weibo.com/")
    realtime = (j.get("data") or {}).get("realtime") or []
    titles = []
    for item in realtime:
        if not isinstance(item, dict) or item.get("is_ad"):
            continue
        titles.append(item.get("word") or item.get("note") or "")
    titles = clean(titles)
    if len(titles) < 3:
        raise ValueError(f"微博热搜数据太少: {titles}")
    return titles


def extract_titles(node, depth=0):
    """从任意结构 JSON 里找带标题字段的对象数组，返回最长的一组。"""
    if depth > 5 or node is None:
        return []
    best = []
    if isinstance(node, list):
        titles = []
        for item in node:
            if isinstance(item, str):
                titles.append(item)
            elif isinstance(item, dict):
                if item.get("is_ad"):
                    continue
                for k in ("title", "word", "name", "hot_word", "keyword", "text"):
                    v = item.get(k)
                    if isinstance(v, str) and v.strip():
                        titles.append(v)
                        break
        titles = clean(titles, limit=20)
        if len(titles) >= 3:
            best = titles
        for item in node:
            sub = extract_titles(item, depth + 1)
            if len(sub) > len(best):
                best = sub
    elif isinstance(node, dict):
        for v in node.values():
            sub = extract_titles(v, depth + 1)
            if len(sub) > len(best):
                best = sub
    return best


def douyin_hot():
    sources = [
        ("https://api.vvhan.com/api/hotlist/douyinHot", None),
        ("https://60s.viki.moe/v2/douyin", None),
        ("https://www.douyin.com/aweme/v1/web/hot/search/list/"
         "?device_platform=webapp&aid=6383&channel=channel_pc_web&detail_list=1",
         "https://www.douyin.com/hot"),
    ]
    errors = []
    for url, referer in sources:
        try:
            titles = clean(extract_titles(fetch_json(url, referer=referer)))
            if len(titles) >= 3:
                return titles
            errors.append(f"{url}: 数据太少 {titles}")
        except Exception as e:  # noqa: BLE001
            errors.append(f"{url}: {e}")
    raise ValueError("抖音热搜全部失败: " + " | ".join(errors))


def load_old():
    try:
        j = json.loads(HOT.read_text(encoding="utf-8"))
        return {"weibo": clean(j.get("weibo") or []),
                "douyin": clean(j.get("douyin") or []),
                "updated": j.get("updated") or ""}
    except Exception:
        return {"weibo": [], "douyin": [], "updated": ""}


def git(*args):
    return subprocess.run(["git", *args], cwd=BASE,
                          capture_output=True, text=True, timeout=120)


def main():
    old = load_old()
    weibo, douyin = old["weibo"], old["douyin"]
    ok = []
    try:
        weibo = weibo_hot()
        ok.append("weibo")
    except Exception as e:  # noqa: BLE001
        print(f"微博抓取失败，保留旧列: {e}", file=sys.stderr)
    try:
        douyin = douyin_hot()
        ok.append("douyin")
    except Exception as e:  # noqa: BLE001
        print(f"抖音抓取失败，保留旧列: {e}", file=sys.stderr)

    if not ok:
        print("两源都失败，hot.json 不动")
        return 1
    if weibo == old["weibo"] and douyin == old["douyin"] and HOT.exists():
        print(f"热搜无变化（{'+'.join(ok)} 成功），hot.json 不动")
        return 0

    data = {
        "updated": datetime.now(BJ).strftime("%Y-%m-%d %H:%M"),
        "weibo": weibo,
        "douyin": douyin,
    }
    HOT.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    print("hot.json 已更新:", json.dumps(data, ensure_ascii=False))

    status = git("status", "--porcelain", "--", "hot.json")
    if not status.stdout.strip():
        print("git 无变化，不 push")
        return 0
    git("add", "hot.json")
    commit = git("-c", "user.name=maolv",
                 "-c", "user.email=maolv@users.noreply.github.com",
                 "commit", "-m", f"更新热搜 {data['updated']}")
    if commit.returncode != 0:
        print("commit 失败:", commit.stdout, commit.stderr, file=sys.stderr)
        return 1
    push = git("push")
    if push.returncode != 0:
        print("push 失败:", push.stdout, push.stderr, file=sys.stderr)
        return 1
    print("push 成功")
    return 0


if __name__ == "__main__":
    sys.exit(main())
