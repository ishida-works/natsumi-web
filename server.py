#!/usr/bin/env python3
"""My Teams: 4チームの試合・成績・順位・ハイライトを見るローカルサイト(標準ライブラリのみ)"""
import html, json, os, re, time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).parent
ESPN = "https://site.api.espn.com/apis"
YT_KEY = os.environ.get("YT_API_KEY", "")  # 任意。あると公式チャンネル内を検索できる

# id は ESPN のチームID。ch は公式YouTubeチャンネルのハンドル(NBA / NHL / MLB)
TEAMS = {
    "celtics":  dict(sport="basketball", league="nba", id=2,  kw="Celtics",  ch="NBA"),
    "pelicans": dict(sport="basketball", league="nba", id=3,  kw="Pelicans", ch="NBA"),
    "bruins":   dict(sport="hockey",     league="nhl", id=1,  kw="Bruins",   ch="NHL"),
    "dodgers":  dict(sport="baseball",   league="mlb", id=19, kw="Dodgers",  ch="MLB"),
    "aces":     dict(sport="basketball", league="wnba", abbr="lv", kw="Aces", ch="WNBA"),
}

_cache = {}


def get(url, ttl=30):
    hit = _cache.get(url)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 my-teams"})
    with urllib.request.urlopen(req, timeout=10) as r:
        body = r.read()
    _cache[url] = (time.time(), body)
    return body


def get_json(url, ttl=30):
    return json.loads(get(url, ttl))


def side(c):
    t = c.get("team", {})
    sc = c.get("score")
    if isinstance(sc, dict):
        sc = sc.get("displayValue")
    logo = t.get("logo") or (t.get("logos") or [{}])[0].get("href")
    return dict(id=str(t.get("id")), name=t.get("shortDisplayName") or t.get("displayName"),
                abbr=t.get("abbreviation"), logo=logo, score=sc, win=c.get("winner"))


def schedule(t, qs):
    season = qs.get("season", [""])[0]
    url = f"{ESPN}/site/v2/sports/{t['sport']}/{t['league']}/teams/{t['id']}/schedule"
    if season.isdigit():
        url += f"?season={int(season)}"
    d = get_json(url)
    out = []
    for e in d.get("events", []):
        comp = (e.get("competitions") or [{}])[0]
        cs = comp.get("competitors", [])
        us = next((c for c in cs if str(c.get("team", {}).get("id")) == str(t["id"])), None)
        opp = next((c for c in cs if c is not us), None)
        if not us or not opp:
            continue
        st = (comp.get("status") or e.get("status") or {}).get("type", {})
        out.append(dict(id=e["id"], date=e["date"], state=st.get("state"), detail=st.get("detail"),
                        home=us.get("homeAway") == "home", us=side(us), opp=side(opp)))
    yr = (d.get("requestedSeason") or d.get("season") or {}).get("year")
    return dict(season=yr, events=out)


def standings(t):
    d = get_json(f"{ESPN}/v2/sports/{t['sport']}/{t['league']}/standings", 300)
    key = "points" if t["league"] == "nhl" else "winPercent"
    groups = []

    def num(r):
        try:
            return float(r["s"].get(key) or 0)
        except ValueError:
            return 0

    def walk(n):
        if "standings" in n:
            rows = []
            for en in n["standings"].get("entries", []):
                tm = en.get("team", {})
                rows.append(dict(id=str(tm.get("id")), name=tm.get("displayName"),
                                 logo=(tm.get("logos") or [{}])[0].get("href"),
                                 s={s["name"]: s.get("displayValue") for s in en.get("stats", []) if "name" in s}))
            rows.sort(key=num, reverse=True)
            groups.append(dict(name=n.get("name"), rows=rows))
        for c in n.get("children", []):
            walk(c)

    walk(d)
    return dict(groups=groups, me=str(t["id"]))


def channel_id(handle):
    """@ハンドルのページからチャンネルID(UC...)を取り出す"""
    page = get(f"https://www.youtube.com/@{handle}", 86400).decode("utf-8", "ignore")
    for pat in (r'rel="canonical" href="https://www\.youtube\.com/channel/(UC[\w-]{22})"',
                r'"externalId":"(UC[\w-]{22})"', r'"channelId":"(UC[\w-]{22})"'):
        m = re.search(pat, page)
        if m:
            return m.group(1)
    raise RuntimeError(f"@{handle} のチャンネルIDを取得できませんでした")


def rss_videos(t, cid):
    """公式チャンネルの最新動画(RSS)からチーム名で絞る。uploadsプレイリスト→チャンネルの順に試す"""
    ns = {"a": "http://www.w3.org/2005/Atom", "y": "http://www.youtube.com/xml/schemas/2015"}
    last = None
    for q in (f"playlist_id=UU{cid[2:]}", f"channel_id={cid}"):
        try:
            root = ET.fromstring(get(f"https://www.youtube.com/feeds/videos.xml?{q}", 600))
        except Exception as ex:
            last = ex
            continue
        out = []
        for en in root.findall("a:entry", ns):
            title = en.findtext("a:title", "", ns)
            if t["kw"].lower() in title.lower():
                out.append(dict(id=en.findtext("y:videoId", "", ns), title=title, date=en.findtext("a:published", "", ns)))
        return out
    raise last


def search_videos(t, cid):
    """YouTube検索(新着順)の結果から、公式チャンネル(cid)の動画でチーム名を含むものだけを取り出す"""
    out, seen, last = [], set(), None
    for term in (f"{t['kw']} full game highlights", f"{t['kw']} {t['league'].upper()} highlights"):
        try:
            page = get(f"https://www.youtube.com/results?search_query={urllib.parse.quote(term)}&sp=CAI%3D",
                       600).decode("utf-8", "ignore")
        except Exception as ex:
            last = ex
            continue
        for ch in page.split('"videoRenderer":{"videoId":"')[1:]:
            vid = ch[:11]
            m = re.search(r'"title":\{"runs":\[\{"text":"(.*?)"\}', ch)
            o = re.search(r'"ownerText".{0,800}?"browseId":"(UC[\w-]{22})"', ch, re.S)
            if vid in seen or not m or (cid and (not o or o.group(1) != cid)):
                continue
            title = m.group(1)
            try:
                title = json.loads(f'"{title}"')
            except ValueError:
                pass
            if t["kw"].lower() not in title.lower():
                continue
            seen.add(vid)
            out.append(dict(id=vid, title=title, date=""))
    if not out and last:
        raise last
    return out[:9]


def highlights(t):
    vids, errs, cid = [], [], None
    try:
        cid = channel_id(t["ch"])
        if YT_KEY:
            q = urllib.parse.urlencode(dict(part="snippet", type="video", videoEmbeddable="true", order="date",
                                            maxResults=9, channelId=cid, q=t["kw"] + " highlights", key=YT_KEY))
            for it in get_json("https://www.googleapis.com/youtube/v3/search?" + q, 600).get("items", []):
                vids.append(dict(id=it["id"]["videoId"], title=html.unescape(it["snippet"]["title"]),
                                 date=it["snippet"]["publishedAt"]))
        else:
            vids = rss_videos(t, cid)
    except Exception as ex:
        errs.append(f"{type(ex).__name__}: {ex}")
    if len(vids) < 6:  # 足りなければ公式チャンネルの動画を検索で補う
        try:
            have = {v["id"] for v in vids}
            vids += [v for v in search_videos(t, cid) if v["id"] not in have]
        except Exception as ex:
            errs.append(f"{type(ex).__name__}: {ex}")
    if not vids and errs:
        raise RuntimeError(" / ".join(errs))
    base = (f"https://www.youtube.com/channel/{cid}/search?query=" if cid
            else "https://www.youtube.com/results?search_query=")
    return dict(videos=vids[:9], keyed=bool(YT_KEY), official=bool(cid), channel=t["ch"],
                search=base + urllib.parse.quote(t["kw"] + " highlights"))


LEAGUES = {"nba": ("basketball", "nba"), "wnba": ("basketball", "wnba"), "nhl": ("hockey", "nhl"), "mlb": ("baseball", "mlb")}


def ensure_id(t):
    """idが未設定のチームは略称からESPNのチームIDを調べる"""
    if "id" not in t:
        d = get_json(f"{ESPN}/site/v2/sports/{t['sport']}/{t['league']}/teams/{t['abbr']}", 86400)
        t["id"] = int(d["team"]["id"])
    return t


def roster_info(t, tid):
    """ロスターから選手IDごとの詳細(ポジション/背番号/年齢/身長/体重/経験/出身校)を取る"""
    try:
        d = get_json(f"{ESPN}/site/v2/sports/{t['sport']}/{t['league']}/teams/{tid}/roster", 21600)
    except Exception:
        return {}
    out = {}
    num = lambda v: isinstance(v, (int, float)) and v > 0
    for a in d.get("athletes", []):
        for x in (a.get("items") or [a]):
            if not x.get("id"):
                continue
            pos = x.get("position")
            out[str(x["id"])] = dict(
                pos=pos.get("abbreviation") if isinstance(pos, dict) else None,
                num=x.get("jersey"), age=x.get("age"),
                cm=round(x["height"] * 2.54) if num(x.get("height")) else None,
                kg=round(x["weight"] * 0.4536) if num(x.get("weight")) else None,
                ht=x.get("displayHeight"), wt=x.get("displayWeight"),
                exp=(x.get("experience") or {}).get("years"),
                college=(x.get("college") or {}).get("name"))
    return out


def kind_of(text):
    s = text.lower()
    if re.search(r"\btrad", s):
        return "trade"
    if re.search(r"waive|releas|\bcut\b|designated for assignment|\bdfa\b", s):
        return "release"
    if re.search(r"\bsign|extension|contract|\bhire", s):
        return "sign"
    return "other"


def transactions(lg):
    sport, league = LEAGUES[lg]
    d = get_json(f"{ESPN}/site/v2/sports/{sport}/{league}/transactions?limit=200", 300)
    mine_t = [t for t in TEAMS.values() if t["league"] == league]
    mine_ids = set()
    for t in mine_t:
        try:
            mine_ids.add(str(ensure_id(t)["id"]))
        except Exception:
            pass
    out, seen = [], set()
    for x in d.get("transactions", []):
        text = x.get("description") or ""
        tm = x.get("team") or {}
        if not text or (x.get("date"), text) in seen:
            continue
        seen.add((x.get("date"), text))
        mine = str(tm.get("id")) in mine_ids or any(t["kw"].lower() in text.lower() for t in mine_t)
        out.append(dict(date=x.get("date"), text=text, kind=kind_of(text), mine=mine,
                        team=dict(abbr=tm.get("abbreviation", ""), name=tm.get("displayName", ""),
                                  logo=tm.get("logo") or (tm.get("logos") or [{}])[0].get("href"))))
    out.sort(key=lambda r: r["date"] or "", reverse=True)
    return dict(items=out)


# コート/リンク/グラウンドの写真を Wikimedia Commons(フリーライセンス)から探す。
# kw: タイトルに必須の語(正規表現) / no: 除外する語 / q: 検索語 / url を書くとその写真に固定
COURTS = {
    "celtics":  dict(kw="Celtics|TD.Garden", no="Bruins|hockey|NHL|Celtic F|football|soccer",
                     q=["Celtics TD Garden court", "Boston Celtics game", "Celtics basketball game", "Boston Celtics vs", "TD Garden basketball"]),
    "bruins":   dict(kw="Bruins|TD.Garden", no="Celtics|basketball|NBA|Celtic F",
                     q=["Bruins TD Garden ice", "Boston Bruins game", "Bruins hockey game", "Boston Bruins vs", "TD Garden hockey"]),
    "pelicans": dict(kw="Pelicans|Smoothie.King", no="",
                     q=["Pelicans Smoothie King Center game", "New Orleans Pelicans game", "Pelicans basketball game", "New Orleans Pelicans vs", "Smoothie King Center basketball"]),
    "dodgers":  dict(kw="Dodger", no="",
                     q=["Dodger Stadium field game", "Dodgers game Dodger Stadium", "Dodger Stadium inside", "Los Angeles Dodgers game", "Dodger Stadium night"]),
    "aces":     dict(kw="Aces|Michelob|Mandalay", no="",
                     q=["Las Vegas Aces game", "Las Vegas Aces Michelob Ultra Arena court", "Las Vegas Aces WNBA", "Las Vegas Aces vs", "Michelob Ultra Arena basketball"]),
}
GOOD = re.compile(r"game|court|ice|vs|versus|playoff|final|interior|inside|field|stadium|night|season|warm", re.I)
BAD = re.compile(r"exterior|outside|logo|map|chart|seating|plan|aerial|sign|banner|statue|plaza|entrance|skyline|station|"
                 r"concourse|lobby|parking|construction|stamp|poster|ticket|jersey|bobblehead|parade|rally|draft|press|"
                 r"interview|portrait|cheerleader|mascot|\.svg|concert|train|bus", re.I)


def commons_search(term):
    q = urllib.parse.urlencode(dict(action="query", generator="search", gsrnamespace=6, gsrlimit=30,
                                    gsrsearch=term + " filetype:bitmap", prop="imageinfo",
                                    iiprop="url|size|mime|extmetadata", iiextmetadatafilter="Artist|LicenseShortName",
                                    iiurlwidth=1600, format="json"))
    d = get_json("https://commons.wikimedia.org/w/api.php?" + q, 604800)
    return list(((d.get("query") or {}).get("pages") or {}).values())


def venue(key):
    c = COURTS[key]
    if c.get("url"):
        return dict(photos=[dict(url=c["url"], credit="", page=c["url"])])
    seen, cands, errs = set(), [], []
    for term in c["q"]:
        try:
            pages = commons_search(term)
        except Exception as ex:
            errs.append(f"{type(ex).__name__}: {ex}")
            continue
        for pg in pages:
            title = pg.get("title", "")
            ii = (pg.get("imageinfo") or [{}])[0]
            w, h = ii.get("width") or 0, ii.get("height") or 0
            if (title in seen or not ii.get("thumburl") or ii.get("mime") != "image/jpeg" or w < 1200 or not h
                    or BAD.search(title) or (c["no"] and re.search(c["no"], title, re.I))):
                continue
            ratio = w / h
            if not 1.2 <= ratio <= 2.4:
                continue
            seen.add(title)
            meta = ii.get("extmetadata") or {}
            artist = re.sub(r"<[^>]+>", "", (meta.get("Artist") or {}).get("value", "")).strip()[:40]
            lic = (meta.get("LicenseShortName") or {}).get("value", "")
            score = 3 * bool(re.search(c["kw"], title, re.I)) + 2 * bool(GOOD.search(title)) + (ratio >= 1.5) + (w >= 2400)
            cands.append((score, dict(url=ii["thumburl"], page=ii.get("descriptionurl", ""),
                                      credit=" / ".join(x for x in (artist, lic, "Wikimedia Commons") if x))))
    cands.sort(key=lambda x: -x[0])
    return dict(photos=[x[1] for x in cands[:8]], errors=errs[:3])


def game(t, eid):
    d = get_json(f"{ESPN}/site/v2/sports/{t['sport']}/{t['league']}/summary?event={urllib.parse.quote(eid)}", 20)
    comp = (d.get("header", {}).get("competitions") or [{}])[0]
    lines = [dict(abbr=c.get("team", {}).get("abbreviation"),
                  parts=[l.get("displayValue") for l in c.get("linescores", [])], total=c.get("score"))
             for c in comp.get("competitors", [])]
    teams = []
    for tp in d.get("boxscore", {}).get("players", []):
        tm = tp.get("team", {})
        rp = roster_info(t, tm.get("id"))
        groups = []
        for g in tp.get("statistics", []):
            rows = []
            for a in g.get("athletes", []):
                at = a.get("athlete", {})
                rows.append(dict(name=at.get("displayName"), pos=(rp.get(str(at.get("id"))) or {}).get("pos") or (at.get("position") or {}).get("abbreviation", ""),
                                 stats=a.get("stats") or [], note=a.get("reason") or "", info=rp.get(str(at.get("id"))) or {},
                                 img=(at.get("headshot") or {}).get("href")
                                 or (f"https://a.espncdn.com/i/headshots/{t['league']}/players/full/{at['id']}.png" if at.get("id") else "")))
            groups.append(dict(name=g.get("name") or g.get("type") or "", labels=g.get("labels") or g.get("names") or [],
                               rows=rows, totals=g.get("totals") or []))
        teams.append(dict(name=tm.get("displayName"), me=str(tm.get("id")) == str(t["id"]), groups=groups))
    teams.sort(key=lambda x: not x["me"])  # 自チームを先頭に
    return dict(lines=lines, teams=teams)


class H(BaseHTTPRequestHandler):
    def send(self, code, body, ctype="application/json; charset=utf-8"):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        parts = u.path.strip("/").split("/")
        qs = urllib.parse.parse_qs(u.query)
        if u.path == "/api/logos":
            d = HERE / "logos"
            return self.send(200, sorted(f.name for f in d.glob("*") if f.is_file()) if d.is_dir() else [])
        if parts[0] == "logos" and len(parts) == 2:
            f = HERE / "logos" / Path(parts[1]).name
            types = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
                     ".svg": "image/svg+xml", ".gif": "image/gif"}
            if f.is_file() and f.suffix.lower() in types:
                return self.send(200, f.read_bytes(), types[f.suffix.lower()])
            return self.send(404, {"error": "not found"})
        if u.path == "/":
            return self.send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
        if parts[0] == "api" and len(parts) == 3 and parts[1] == "venue" and parts[2] in COURTS:
            try:
                return self.send(200, venue(parts[2]))
            except Exception as ex:
                return self.send(502, {"error": f"{type(ex).__name__}: {ex}"})
        if parts[0] == "api" and len(parts) == 3 and parts[1] == "transactions" and parts[2] in LEAGUES:
            try:
                return self.send(200, transactions(parts[2]))
            except Exception as ex:
                return self.send(502, {"error": f"{type(ex).__name__}: {ex}"})
        if parts[0] == "api" and len(parts) >= 3 and parts[2] in TEAMS:
            t, kind = TEAMS[parts[2]], parts[1]
            try:
                ensure_id(t)
                if kind == "schedule":
                    data = schedule(t, qs)
                elif kind == "standings":
                    data = standings(t)
                elif kind == "highlights":
                    data = highlights(t)
                elif kind == "game" and len(parts) == 4:
                    data = game(t, parts[3])
                else:
                    return self.send(404, {"error": "not found"})
                return self.send(200, data)
            except Exception as ex:
                return self.send(502, {"error": f"{type(ex).__name__}: {ex}"})
        self.send(404, {"error": "not found"})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    print(f"http://localhost:{port} をブラウザで開いてください (Ctrl+C で終了)")
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
