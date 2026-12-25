"""한 번만 돌리는 준비: 전국 인허가 파일(브라우저로 받은 CSV)에서 닫은 가게 기록과 달별 수를 추린다.

쓰는 법: python -I scripts/base.py <일반음식점.csv> <휴게음식점.csv> <제과점.csv>
"""
import collections, csv, gzip, json, pathlib, sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import rules

ROOT = pathlib.Path(__file__).parent.parent
SINCE = "20241201"   # 두 해 안에 닫은 가게만 '전에는' 에 쓴다


def main(paths):
    closed, months, places = [], collections.defaultdict(collections.Counter), collections.defaultdict(collections.Counter)
    for kind, path in zip(rules.SERVICES, paths):
        with open(path, encoding="cp949", errors="replace", newline="") as f:
            for r in csv.DictReader(f):
                org, start, end = r["개방자치단체코드"], rules.day(r["인허가일자"]), rules.day(r["폐업일자"])
                addr = r["도로명주소"]
                if start >= "20260101" and addr:
                    places[org][" ".join(addr.split()[:3])] += 1
                group = rules.group(kind, r["업태구분명"], r["사업장명"])
                if not group:
                    continue
                if start >= "20251201" and not rules.brief(start, end) and not rules.temporary(r["사업장명"], addr):
                    months[org][start[:6], group, 0] += 1
                if "영업" in r["영업상태명"] or end < SINCE or rules.brief(start, end) or not addr:
                    continue
                if end >= "20251201":
                    months[org][end[:6], group, 1] += 1
                key = rules.spot(addr)
                if key:
                    closed.append((org, key, rules.clean(r["사업장명"]), group, start[:6], end))
    closed.sort()
    with gzip.open(ROOT / "raw" / "closed.tsv.gz", "wt", encoding="utf-8", compresslevel=9) as f:
        f.writelines("\t".join(c) + "\n" for c in closed)
    out = {o: {f"{m} {g} {w}": n for (m, g, w), n in sorted(c.items())} for o, c in sorted(months.items())}
    (ROOT / "raw" / "months.json").write_text(json.dumps(out, ensure_ascii=False, indent=0) + "\n")
    print(len(closed), "곳 닫음", len(out), "지역")
    for o, c in sorted(places.items()):
        print(o, c.most_common(2))


if __name__ == "__main__":
    main(sys.argv[1:])
