"""새로 문을 연 가게를 받아 v1/ 을 만든다. 키는 환경 변수 DATA_GO_KR_KEY 로만 받는다."""
import collections, concurrent.futures as cf, datetime as dt, gzip, json, os, pathlib, re, sys, time
import urllib.error, urllib.parse, urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import rules

ROOT = pathlib.Path(__file__).parent.parent
KST = dt.timezone(dt.timedelta(hours=9))
DAYS = 90        # 새 가게로 보여 주는 기간
BEFORE = 730     # 전 가게로 이어 주는 기간


class Stop(Exception):
    """더 부르지 말고 멈춘다(한도 초과, 인증 오류)."""


def page(service, no, **cond):
    q = {"serviceKey": os.environ["DATA_GO_KR_KEY"], "pageNo": no, "numOfRows": 100, "returnType": "json"}
    q |= {f"cond[{k.replace('__', '::')}]": v for k, v in cond.items()}
    url = f"https://apis.data.go.kr/1741000/{service}/info?" if service == "bakeries" else f"https://apis.data.go.kr/1741000/{service}/info_v2?"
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
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError, TypeError) as e:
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


_tm = None


def lonlat(x, y):
    global _tm
    try:
        x, y = float(x), float(y)
    except (TypeError, ValueError):
        return None
    if x < 1000 or y < 1000:                 # 좌표가 없는 곳을 0 으로 적어 오면 제주 바다가 된다
        return None
    if _tm is None:
        import pyproj
        _tm = pyproj.Transformer.from_crs("EPSG:5174", "EPSG:4326", always_xy=True)
    lon, lat = _tm.transform(x, y)
    return [round(lat, 5), round(lon, 5)] if 33 < lat < 38.7 and 124.5 < lon < 131.9 else None


def dong(lot, road):
    """동·읍·면. 도로명주소 끝 괄호가 가장 정확하고, 없으면 지번주소에서 찾는다."""
    m = re.search(r"\(([^,)]+(?:동|가|리))(?:\d*가)?[,)]", road or "")
    if m:
        return m[1].strip()
    for a in (lot, road):
        for w in (a or "").split()[1:5]:
            if re.fullmatch(r"[가-힣\d·.]+(동|읍|면|가)", w):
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
    old = {(c[2], c[5]): c for c in closed.get(rules.spot(s["a"]), []) if limit <= c[5] and c[5][:6] <= s["d"][:6]}
    names = {rules.norm(c[2]) for c in old.values()}
    if len(names) != 1:
        return None
    c = max(old.values(), key=lambda c: c[5])
    me = rules.norm(s["n"])
    if not me or me in names or any(me in n or n in me for n in names):
        return None                          # 주인만 바뀌었거나 허가를 다시 받은 같은 가게
    return [c[2], c[5], c[4]]


def load_closed():
    out = collections.defaultdict(dict)
    files = [ROOT / "raw" / "closed.tsv.gz", *sorted((ROOT / "raw" / "log").glob("*.tsv"))]
    for path in files:
        with (gzip.open if path.suffix == ".gz" else open)(path, "rt", encoding="utf-8") as f:
            for line in f:
                c = line.rstrip("\n").split("\t")
                out[c[0]].setdefault(c[1], []).append(c)
    return out


def newly_closed(org, got):
    out = set()
    for service, (_, changed) in got.items():
        for r in changed:
            start, end, addr = rules.day(r["LCPMT_YMD"]), rules.day(r["CLSBIZ_YMD"]), r["ROAD_NM_ADDR"] or ""
            group = rules.group(service, r["BZSTAT_SE_NM"], r["BPLC_NM"])
            if r["SALS_STTS_CD"] == "03" and end and group and rules.spot(addr) and not rules.brief(start, end):
                out.add((org, rules.spot(addr), rules.clean(r["BPLC_NM"]), group, start[:6], end))
    return out


def count(got, today):
    """달별 새로 연 곳. 받아 온 90일 안에 온전히 들어 있는 달만 다시 센다."""
    first = (today - dt.timedelta(days=DAYS)).replace(day=1) + dt.timedelta(days=32)
    first = first.strftime("%Y%m")
    out = collections.Counter()
    for service, (opened, _) in got.items():
        for r in opened:
            start, addr = rules.day(r["LCPMT_YMD"]), r["ROAD_NM_ADDR"] or ""
            group = rules.group(service, r["BZSTAT_SE_NM"], r["BPLC_NM"])
            if group and start[:6] >= first and not rules.temporary(r["BPLC_NM"], addr) and not rules.brief(start, rules.day(r["CLSBIZ_YMD"])):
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
    """한 지역의 v1 파일과 새로 닫은 가게."""
    org = region["c"]
    fresh = {c for c in newly_closed(org, got) if list(c) not in closed.get(c[1], [])}
    for c in fresh:
        closed.setdefault(c[1], []).append(list(c))
        if f"{c[5][:6]}" >= last_months(today)[0]:
            key = f"{c[5][:6]} {c[3]} 1"
            months[key] = months.get(key, 0) + 1
    for (m, g), n in count(got, today).items():
        months[f"{m} {g} 0"] = n
    shops, seen = [], set()
    for service, (opened, _) in got.items():
        for r in opened:
            s = shop(service, r)
            # 빵집과 카페 허가를 같이 내면 두 줄이 온다.
            twin = s and (rules.norm(s["n"]), re.sub(r"\W", "", s["a"].split("(")[0])[:24])
            if not s or twin in seen:
                continue
            seen.add(twin)
            b = None if s.get("t") else before(s, closed, today)
            if b:
                s["b"] = b
            shops.append(s)
    shops.sort(key=lambda s: (s["d"], s["i"]), reverse=True)
    span = last_months(today)
    for key in [k for k in months if k[:6] < span[0]]:
        del months[key]
    stats = {g: [[months.get(f"{m} {g} {w}", 0) for m in span] for w in (0, 1)] for g in ("food", "cafe", "bakery", "bar")}
    return {"v": 1, "c": org, "m": span[0], "h": stats, "s": shops}, fresh


def write(regions, got, today, state):
    total = sum(len(o) for g in got.values() for o, _ in g.values())
    closed, months, log, index = load_closed(), json.loads((ROOT / "raw" / "months.json").read_text()), [], []
    for r in regions:
        f, fresh = make(r, got[r["c"]], closed[r["c"]], months.setdefault(r["c"], {}), today)
        log += fresh
        dump(ROOT / "v1" / "r" / f"{r['c']}.json", f)
        near = [s["p"] for s in f["s"] if "p" in s]
        mid = [sorted(v)[len(v) // 2] for v in zip(*near)] if near else r.get("p")
        index.append({"c": r["c"], "n": r["n"], "s": r["s"], "p": mid, "k": len([s for s in f["s"] if "t" not in s])})
    if log:
        path = ROOT / "raw" / "log" / f"{today:%Y%m}.tsv"
        path.parent.mkdir(exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.writelines("\t".join(c) + "\n" for c in sorted(log))
    newest = max((s[0]["d"] for r in regions for s in [json.loads((ROOT / "v1" / "r" / f"{r['c']}.json").read_text())["s"]] if s), default="")
    dump(ROOT / "v1" / "index.json", {"v": 1, "d": f"{today:%Y%m%d}", "u": newest, "r": index})
    dump((ROOT / "raw" / "months.json"), months)
    dump(ROOT / "raw" / "state.json", state | {"total": total})
    print(f"{total}줄, 새로 닫은 곳 {len(log)}, 가장 새 허가 {newest}")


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
    total = sum(len(o) for g in got.values() for o, _ in g.values())
    if state.get("total", 0) * 0.6 > total:
        print(f"{state['total']} → {total} 줄로 크게 줄어 지난번 것을 둔다")
        return 1
    write(regions, got, today, {"since": f"{today:%Y%m%d}"})
    return 0


if __name__ == "__main__":
    sys.exit(main())
