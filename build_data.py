#!/usr/bin/env python3
"""GitHub Actions から定期実行して、サイトが読む JSON を data/ に作る。

やっていること:
  server.py の関数(ESPN / YouTube / Wikimedia から取ってくる処理)をそのまま使い、
  結果を API の代わりに「ファイル」として保存する。
  index.html は /api/... ではなく data/....json を読む。
"""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import server  # 取得処理は server.py のものを再利用する

DATA = Path(__file__).parent / "data"
GAME_DAYS = 30        # 何日前までの試合の詳細(ボックススコア)を保存するか
MAX_NEW_GAMES = 30    # 1チームにつき1回の実行で新しく取る試合数の上限
past_years = 3        # 過去何シーズン分の日程を保存するか(index.html のシーズン選択は4年分)

ok = fail = 0


def save(rel, obj):
    """data/<rel> に JSON で保存する(中身が同じなら git の差分は出ない)"""
    path = DATA / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def run(label, fn):
    """1件失敗しても全体は止めない。失敗したら古いファイルがそのまま残る"""
    global ok, fail
    try:
        result = fn()
        ok += 1
        return result
    except Exception as ex:
        fail += 1
        print(f"[失敗] {label}: {type(ex).__name__}: {ex}", file=sys.stderr)
        return None


def parse(date_str):
    return datetime.fromisoformat(date_str.replace("Z", "+00:00"))


def build_team(key, t):
    server.ensure_id(t)

    # 日程: 今シーズンは <key>.json と <key>-<年>.json の両方に保存
    sched = run(f"schedule/{key}", lambda: server.schedule(t, {}))
    if sched:
        save(f"schedule/{key}.json", sched)
        year = sched.get("season")
        if year:
            save(f"schedule/{key}-{year}.json", sched)
            for y in range(year - past_years, year):
                p = DATA / f"schedule/{key}-{y}.json"
                if not p.exists():  # 過去シーズンは変わらないので1回だけ取る
                    d = run(f"schedule/{key}-{y}", lambda y=y: server.schedule(t, {"season": [str(y)]}))
                    if d:
                        save(f"schedule/{key}-{y}.json", d)

    # 順位・ハイライト
    d = run(f"standings/{key}", lambda: server.standings(t))
    if d:
        save(f"standings/{key}.json", d)
    d = run(f"highlights/{key}", lambda: server.highlights(t))
    if d:
        save(f"highlights/{key}.json", d)

    # 球場の写真: 1回取れば十分(取り直したいときは data/venue/<key>.json を削除)
    if not (DATA / f"venue/{key}.json").exists():
        d = run(f"venue/{key}", lambda: server.venue(key))
        if d and d.get("photos"):
            save(f"venue/{key}.json", d)

    # 試合の詳細: 直近 GAME_DAYS 日の終わった(または試合中の)試合だけ
    if not sched:
        return
    now = datetime.now(timezone.utc)
    new = 0
    for e in reversed(sched["events"]):  # 新しい試合から
        if e["state"] not in ("post", "in"):
            continue
        age = now - parse(e["date"])
        if age > timedelta(days=GAME_DAYS):
            break
        path = DATA / f"game/{key}/{e['id']}.json"
        recent = age < timedelta(days=2)  # 直近は記録が更新されるので毎回取り直す
        if path.exists() and not recent and e["state"] != "in":
            continue
        if new >= MAX_NEW_GAMES:
            break
        d = run(f"game/{key}/{e['id']}", lambda e=e: server.game(t, e["id"]))
        if d:
            save(f"game/{key}/{e['id']}.json", d)
            new += 1


def main():
    for key, t in server.TEAMS.items():
        build_team(key, t)

    for lg in server.LEAGUES:
        d = run(f"transactions/{lg}", lambda lg=lg: server.transactions(lg))
        if d:
            save(f"transactions/{lg}.json", d)

    # logos/ フォルダに置いた画像の一覧(なければ空)
    exts = {".png", ".jpg", ".jpeg", ".webp", ".svg", ".gif"}
    logos = Path(__file__).parent / "logos"
    names = sorted(f.name for f in logos.glob("*") if f.suffix.lower() in exts) if logos.is_dir() else []
    save("logos.json", names)

    print(f"成功 {ok} / 失敗 {fail}")
    if ok == 0:
        sys.exit(1)  # 1件も取れなかったときだけ Actions を失敗扱いにする


if __name__ == "__main__":
    main()
