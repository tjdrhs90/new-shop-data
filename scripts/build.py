"""새로 문을 연 가게를 받아 v1/ 을 만든다. 키는 환경 변수 DATA_GO_KR_KEY 로만 받는다."""
import collections, concurrent.futures as cf, datetime as dt, gzip, http.client, json, os, pathlib, re, sys, time
import urllib.error, urllib.parse, urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import rules

ROOT = pathlib.Path(__file__).parent.parent
KST = dt.timezone(dt.timedelta(hours=9))
DAYS = 90        # 새 가게로 보여 주는 기간
BEFORE = 730     # 전 가게로 이어 주는 기간
GROUPS = ("food", "cafe", "bakery", "bar")
# raw/closed.tsv.gz·months.json 을 만든 전국 파일의 자료 날짜. 층·호 없는 주소에서 닫은 가게는 그 파일에 적히지 않아,
# 이날까지 닫은 것은 달별 수에 이미 들어 있다고 본다(또 오면 두 번 더해진다). base.py 를 다시 돌리면 같이 고친다.
BASE_DAY = "20261223"


class Stop(Exception):
    """더 부르지 말고 멈춘다(한도 초과, 인증 오류)."""


def page(service, no, **cond):
    # 포털이 주는 키는 %2B 처럼 이미 바꿔 놓은 것과 아닌 것 두 가지다. 어느 쪽을 넣어도 한 번만 바뀌어 나가게 푼다.
    q = {"serviceKey": urllib.parse.unquote(os.environ["DATA_GO_KR_KEY"]), "pageNo": no, "numOfRows": 100, "returnType": "json"}
    q |= {f"cond[{k.replace('__', '::')}]": v for k, v in cond.items()}
    url = f"https://apis.data.go.kr/1741000/{service}/{'info_v2' if service.endswith('_v2') else 'info'}?"
    for turn in range(4):
        try:
            with urllib.request.urlopen(url + urllib.parse.urlencode(q), timeout=30) as r:
                res = json.loads(r.read())["response"]
            if str(res["header"]["resultCode"]) in ("0", "00"):
                body = res["body"]
                items = (body.get("items") or {}).get("item") or []
                return int(body.get("totalCount") or 0), items if isinstance(items, list) else [items]
            why = str(res["header"]["resultCode"])
            if why == "-10":
                raise Stop("하루 한도를 넘음")
        except urllib.error.HTTPError as e:
            why = f"HTTP {e.code}"          # 주소에 키가 있으니 주소를 찍지 않는다
            if e.code in (401, 403, 429):
                raise Stop(why)
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError, ValueError, KeyError, TypeError) as e:
            why = type(e).__name__
        time.sleep(1 + 2 * turn)
    raise RuntimeError(f"{service} {no}쪽 실패: {why}")


def rows(service, **cond):
    total, out = page(service, 1, **cond)
    for no in range(2, (total + 99) // 100 + 1):
        out += page(service, no, **cond)[1]
    if len(out) < total:
        raise RuntimeError(f"{service} {total}줄 중 {len(out)}줄만 옴")
    return out


def fetch(org, today, since):
    """한 지역에서 90일 안에 허가 난 가게 전부와, 지난번 뒤로 바뀐 줄(닫은 가게를 찾으려고)."""
    start = (today - dt.timedelta(days=DAYS)).strftime("%Y%m%d")
    got = {}
    for service, name in rules.SERVICES.items():
        got[service] = (
            rows(name, OPN_ATMY_GRP_CD__EQ=org, LCPMT_YMD__GTE=start),
            rows(name, OPN_ATMY_GRP_CD__EQ=org, DAT_UPDT_PNT__GTE=since + "000000"),
        )
    return got


def fetch_stays(today):
    """전국에서 90일 안에 허가 난 숙소. 모두 이천 곳 남짓이라 지역을 나누지 않고 한 번에 받는다."""
    start = (today - dt.timedelta(days=DAYS)).strftime("%Y%m%d")
    return {s: rows(s, LCPMT_YMD__GTE=start) for s in rules.STAYS}


def stays(got, today):
    """새 숙소 목록, 새것부터. 지역 코드 `c` 가 붙는다. 전 가게와 달별 수는 만들지 않는다."""
    first, now, out = (today - dt.timedelta(days=DAYS)).strftime("%Y%m%d"), f"{today:%Y%m%d}", {}
    for service, opened in got.items():
        for r in opened:
            name, addr = rules.clean(r["BPLC_NM"]), re.sub(r"\s+", " ", r["ROAD_NM_ADDR"] or r["LOTNO_ADDR"] or "").strip()
            org, start = r["OPN_ATMY_GRP_CD"], rules.day(r["LCPMT_YMD"])
            if r["SALS_STTS_CD"] != "01" or not name or not addr or len(start) != 8 or not first <= start <= now:
                continue
            # 관리번호는 지역끼리 겹친다(한옥체험업).
            s = {"i": f"s{rules.STAYS[service][0]}{org}-{r['MNG_NO']}", "n": name, "g": "stay", "u": rules.stay_type(service, r.get("BZSTAT_SE_NM")),
                 "d": start, "a": addr, "o": dong(r["LOTNO_ADDR"], r["ROAD_NM_ADDR"]), "c": org}
            at = lonlat(r["CRD_INFO_X"], r["CRD_INFO_Y"])
            if at:
                s["p"] = at
            # 한 건물의 호실마다 따로 허가를 받은 숙소는 하나로 본다. 가장 새 허가를 남긴다.
            same = (org, rules.norm(re.sub(r"[\s-]*\d+\s*호?$", "", name)) or name, re.sub(r"\s", "", re.split(r"[,(]", addr)[0]))
            if same not in out or (out[same]["d"], out[same]["i"]) < (s["d"], s["i"]):
                out[same] = s
    return sorted(out.values(), key=lambda s: (s["d"], s["i"]), reverse=True)


def with_stays(files, new):
    """지역 파일에 그 지역 숙소를 섞어 넣는다(외국인 도시민박은 뺀다). 이미 든 숙소는 갈아 끼운다."""
    for code, f in files.items():
        mine = [{k: v for k, v in s.items() if k != "c"} for s in new if s["c"] == code and s.get("u") != rules.FOREIGN]
        f["s"] = sorted([s for s in f["s"] if s["g"] != "stay"] + mine, key=lambda s: (s["d"], s["i"]), reverse=True)


_tm = None


def lonlat(x, y):
    global _tm
    try:
        x, y = float(x), float(y)
    except (TypeError, ValueError):
        return None
    if x < 1000:                             # 좌표가 없는 곳을 0 으로 적어 온다. y 는 제주시 남쪽부터 0 아래라 보지 않는다
        return None
    if _tm is None:
        import pyproj
        _tm = pyproj.Transformer.from_crs("EPSG:5174", "EPSG:4326", always_xy=True)
    lon, lat = _tm.transform(x, y)
    return [round(lat, 5), round(lon, 5)] if 33 < lat < 38.7 and 124.5 < lon < 131.9 else None


def dong(lot, road):
    """동·읍·면. 도로명주소 끝 괄호가 가장 정확하고, 없으면 지번주소에서 찾는다."""
    m = re.search(r"\(([가-힣][가-힣\d·.]*(?:동|가|리|로))(?:\d*가)?[,)]", road or "")     # 세종로·남성로 같은 동도 있다
    if m:
        return m[1].strip()
    for a in (lot, road):
        for w in (a or "").split()[1:5]:
            if re.fullmatch(r"[가-힣][가-힣\d·.]*(동|읍|면|가)", w):
                return w
    return ""


def shop(service, r):
    """원천 한 줄 → 새 가게. 보여 주지 않을 것은 None."""
    name, addr = r["BPLC_NM"] or "", r["ROAD_NM_ADDR"] or r["LOTNO_ADDR"] or ""
    if r["SALS_STTS_CD"] != "01" or not addr or not rules.clean(name):
        return None
    group = rules.group(service, r["BZSTAT_SE_NM"], name)
    if not group:
        return None
    out = {
        "i": service[0] + r["MNG_NO"], "n": rules.clean(name), "g": group, "d": rules.day(r["LCPMT_YMD"]),
        "a": re.sub(r"\s+", " ", addr).strip(), "o": dong(r["LOTNO_ADDR"], r["ROAD_NM_ADDR"]),
    }
    at = lonlat(r["CRD_INFO_X"], r["CRD_INFO_Y"])
    if at:
        out["p"] = at
    if rules.temporary(name, addr):
        out["t"] = 1
    return out


def before(s, closed, today):
    """같은 자리의 전 가게. 닫은 곳이 둘 이상이면 어느 칸인지 알 수 없어 넣지 않는다."""
    limit = (today - dt.timedelta(days=BEFORE)).strftime("%Y%m%d")
    at = rules.spot(s["a"])
    if not at:
        return None                          # 상세 주소는 있는데 층·호가 없으면 어느 칸인지 모른다
    old = {(c[2], c[5]): c for c in closed.get(at, []) if limit <= c[5] and c[5][:6] <= s["d"][:6]}
    names = {rules.norm(c[2]) for c in old.values()}
    if len(names) != 1:
        return None
    c = max(old.values(), key=lambda c: c[5])
    if at.endswith(",") and (rules.date(s["d"]) - rules.date(c[5])).days > 180:
        return None                          # 층·호가 없는 주소는 막 닫은 자리일 때만 같은 자리로 본다
    me = rules.norm(s["n"])
    if not me or me in names or any(me in n or n in me for n in names):
        return None                          # 주인만 바뀌었거나 허가를 다시 받은 같은 가게
    return [c[2], c[5], c[4]]


def same(a, b):
    """같은 가게의 닫음 기록인가. 닫은 날은 나중에 고쳐져 오기도 해서 견주지 않는다."""
    return list(a[1:5]) == list(b[1:5])


def load_closed():
    """지역 → 자리 → 닫은 가게들. 뒤에 적힌 줄이 같은 가게의 앞 줄을 갈음하고, 닫은 날이 빈 줄은 '다시 영업'이라 지운다."""
    out = collections.defaultdict(dict)
    files = [ROOT / "raw" / "closed.tsv.gz", *sorted((ROOT / "raw" / "log").glob("*.tsv"))]
    for path in files:
        logged = path.suffix != ".gz"
        with (open if logged else gzip.open)(path, "rt", encoding="utf-8") as f:
            for line in f:
                c = line.rstrip("\n").split("\t")
                if len(c) != 6:
                    continue
                at = out[c[0]].setdefault(c[1], [])
                if logged:
                    at[:] = [k for k in at if not same(k, c)]
                if c[5]:
                    at.append(c)
    return out


def changes(org, got):
    """지난번 뒤 바뀐 줄에서 (닫은 가게, 지금 영업 중인 가게). 자리 열쇠는 층·호가 없으면 빈 글자다."""
    shut, live = set(), set()
    for service, (_, changed) in got.items():
        for r in changed:
            start, end, addr = rules.day(r["LCPMT_YMD"]), rules.day(r["CLSBIZ_YMD"]), r["ROAD_NM_ADDR"] or ""
            group = rules.group(service, r["BZSTAT_SE_NM"], r["BPLC_NM"])
            if not group or not addr:
                continue
            c = (org, rules.spot(addr), rules.clean(r["BPLC_NM"]), group, start[:6])
            if r["SALS_STTS_CD"] == "03" and len(end) == 8 and not rules.brief(start, end):
                shut.add(c + (end,))
            elif r["SALS_STTS_CD"] == "01":
                live.add(c + ("",))
    return sorted(shut), sorted(live)


def count(got, today):
    """달별 새로 연 곳. 받아 온 90일 안에 온전히 들어 있는 달만 다시 센다."""
    first = (today - dt.timedelta(days=DAYS)).replace(day=1) + dt.timedelta(days=32)
    first, now = first.strftime("%Y%m"), f"{today:%Y%m}"
    # 0 도 적는다. 한 곳뿐이던 달에서 그 가게가 행사 매장으로 드러나면 수가 지워져야 한다.
    out = collections.Counter({(m, g): 0 for m in last_months(today, 4) if m >= first for g in GROUPS})
    for service, (opened, _) in got.items():
        for r in opened:
            start, addr = rules.day(r["LCPMT_YMD"]), r["ROAD_NM_ADDR"] or ""
            group = rules.group(service, r["BZSTAT_SE_NM"], r["BPLC_NM"])
            if group and first <= start[:6] <= now and not rules.temporary(r["BPLC_NM"], addr) and not rules.brief(start, rules.day(r["CLSBIZ_YMD"])):
                out[start[:6], group] += 1
    return out


def dump(path, value, **kw):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True, **kw) + "\n")


def last_months(today, n=13):
    y, m, out = today.year, today.month, []
    for _ in range(n):
        out.append(f"{y}{m:02d}")
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return out[::-1]


def make(region, got, closed, months, today):
    """한 지역의 v1 파일과, 닫은 가게 기록에 덧붙일 줄."""
    org, span, log = region["c"], last_months(today), []

    def add(c, by):
        if c[5][:6] >= span[0]:
            key = f"{c[5][:6]} {c[3]} 1"
            months[key] = max(0, months.get(key, 0) + by)

    shut, live = changes(org, got)
    for c in shut:
        known = [k for k in closed.get(c[1], []) if same(k, c)]
        if list(c) in known or (not known and not c[1] and c[5] <= BASE_DAY):
            continue
        for k in known:                      # 닫은 날이 고쳐져 왔다
            add(k, -1)
        closed[c[1]] = [k for k in closed.get(c[1], []) if not same(k, c)] + [list(c)]
        add(c, 1)
        log.append(c)
    for c in live:                           # 닫았다고 적었던 가게가 다시 영업으로 바뀌었다
        known = [k for k in closed.get(c[1], []) if same(k, c)]
        if known:
            for k in known:
                add(k, -1)
            closed[c[1]] = [k for k in closed[c[1]] if not same(k, c)]
            log.append(c)
    for (m, g), n in count(got, today).items():
        months[f"{m} {g} 0"] = n
    shops, seen, now = [], set(), f"{today:%Y%m%d}"
    for service, (opened, _) in got.items():
        for r in opened:
            s = shop(service, r)
            # 빵집과 카페 허가를 같이 내면 두 줄이 온다.
            twin = s and (rules.norm(s["n"]), re.sub(r"\W", "", s["a"].split("(")[0])[:24])
            # 허가 날짜가 비었거나 앞날로 잘못 적힌 줄은 뺀다. 앞날이 하나라도 있으면 '가장 새 허가' 가 어긋난다.
            if not s or twin in seen or len(s["d"]) != 8 or s["d"] > now:
                continue
            seen.add(twin)
            b = None if s.get("t") else before(s, closed, today)
            if b:
                s["b"] = b
            shops.append(s)
    shops.sort(key=lambda s: (s["d"], s["i"]), reverse=True)
    for key in [k for k in months if k[:6] < span[0]]:
        del months[key]
    stats = {g: [[months.get(f"{m} {g} {w}", 0) for m in span] for w in (0, 1)] for g in GROUPS}
    return {"v": 1, "c": org, "m": span[0], "h": stats, "s": shops}, log


def old_stays():
    try:
        return json.loads((ROOT / "v1" / "stay.json").read_text())["s"]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def write(regions, got, today, state, new_stays=None, check=True):
    """전부 만든 뒤에 한꺼번에 쓴다. 가게 수가 크게 줄었으면(원천 값 모양이 바뀌어 다 걸러짐) 아무것도 쓰지 않는다."""
    total = sum(len(o) for g in got.values() for o, _ in g.values())
    closed, months, log, index, files = load_closed(), json.loads((ROOT / "raw" / "months.json").read_text()), [], [], {}
    for r in regions:
        f, fresh = make(r, got[r["c"]], closed[r["c"]], months.setdefault(r["c"], {}), today)
        log += fresh
        files[r["c"]] = f
        near = [s["p"] for s in f["s"] if "p" in s]
        mid = [sorted(v)[len(v) // 2] for v in zip(*near)] if near else r.get("p")
        index.append({"c": r["c"], "n": r["n"], "s": r["s"], "p": mid})
    known = {r["c"] for r in regions}
    had = old_stays()
    # 숙소를 받지 않았으면(from_files) 있던 것을 그대로 둔다.
    new_stays = had if new_stays is None else [s for s in new_stays if s["c"] in known]
    if check and len(new_stays) < len(had) * 0.6:
        print(f"숙소가 {len(had)} → {len(new_stays)} 곳으로 크게 줄어 지난번 것을 둔다")
        return False
    with_stays(files, new_stays)
    for r in index:
        r["k"] = len([s for s in files[r["c"]]["s"] if "t" not in s])
    was = 0
    for r in regions:
        try:
            was += len(json.loads((ROOT / "v1" / "r" / f"{r['c']}.json").read_text())["s"])
        except (OSError, ValueError, KeyError, TypeError):
            pass
    shown = sum(len(f["s"]) for f in files.values())
    if check and shown < was * 0.6:
        print(f"가게가 {was} → {shown} 곳으로 크게 줄어 지난번 것을 둔다")
        return False
    dump(ROOT / "v1" / "stay.json", {"v": 1, "s": new_stays})
    for code, f in files.items():
        dump(ROOT / "v1" / "r" / f"{code}.json", f)
    if log:
        path = ROOT / "raw" / "log" / f"{today:%Y%m}.tsv"
        path.parent.mkdir(exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.writelines("\t".join(c) + "\n" for c in log)
    newest = max((f["s"][0]["d"] for f in files.values() if f["s"]), default="")
    dump(ROOT / "v1" / "index.json", {"v": 1, "d": f"{today:%Y%m%d}", "u": newest, "r": index})
    dump((ROOT / "raw" / "months.json"), months)
    dump(ROOT / "raw" / "state.json", state | {"total": total})
    print(f"{total}줄, 가게 {shown}곳(숙소 {len(new_stays)}), 닫음 기록 {len(log)}줄, 가장 새 허가 {newest}")
    return True


def main():
    today = dt.datetime.now(KST).date()
    regions = json.loads((ROOT / "regions.json").read_text())
    state_path = ROOT / "raw" / "state.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else {"since": "20261223"}
    # 이틀 겹쳐 받는다. 원천이 이틀 늦고, 이미 적은 가게는 make 가 거른다.
    since = (dt.datetime.strptime(state["since"], "%Y%m%d") - dt.timedelta(days=2)).strftime("%Y%m%d")
    with cf.ThreadPoolExecutor(8) as pool:
        jobs = {pool.submit(fetch, r["c"], today, since): r for r in regions}
        got, bad = {}, []
        for j in cf.as_completed(jobs):
            try:
                got[jobs[j]["c"]] = j.result()
            except Stop as e:
                for k in jobs:
                    k.cancel()
                print("멈춤:", e)
                return 1
            except RuntimeError as e:
                bad.append((jobs[j]["n"], str(e)))
    if bad:
        print("실패", bad[:5], len(bad))
        return 1                             # 하나라도 빠지면 since 를 넘기지 않는다. 다음 날 다시 받는다.
    try:
        lodging = stays(fetch_stays(today), today)
    except (Stop, RuntimeError) as e:
        print("숙소 실패:", e)
        return 1
    total = sum(len(o) for g in got.values() for o, _ in g.values())
    if state.get("total", 0) * 0.6 > total:
        print(f"{state['total']} → {total} 줄로 크게 줄어 지난번 것을 둔다")
        return 1
    return 0 if write(regions, got, today, {"since": f"{today:%Y%m%d}"}, lodging) else 1


if __name__ == "__main__":
    sys.exit(main())
