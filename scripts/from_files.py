"""전국 인허가 파일로 v1/ 을 처음부터 만든다. API 를 부르지 않는다. 첫 자료를 만들거나 크게 어긋났을 때만 쓴다.

쓰는 법: python scripts/from_files.py <자료 날짜 YYYYMMDD> <일반음식점.csv> <휴게음식점.csv> <제과점.csv>
"""
import collections, csv, datetime as dt, json, sys

import build, rules

COLUMNS = {
    "사업장명": "BPLC_NM", "도로명주소": "ROAD_NM_ADDR", "지번주소": "LOTNO_ADDR", "업태구분명": "BZSTAT_SE_NM",
    "관리번호": "MNG_NO", "인허가일자": "LCPMT_YMD", "폐업일자": "CLSBIZ_YMD", "영업상태코드": "SALS_STTS_CD",
    "좌표정보(X)": "CRD_INFO_X", "좌표정보(Y)": "CRD_INFO_Y",
}


def main(asof, *paths):
    today = dt.datetime.strptime(asof, "%Y%m%d").date()
    start = (today - dt.timedelta(days=build.DAYS)).strftime("%Y%m%d")
    got = collections.defaultdict(lambda: {s: ([], []) for s in rules.SERVICES})
    for service, path in zip(rules.SERVICES, paths):
        with open(path, encoding="cp949", errors="replace", newline="") as f:
            for r in csv.DictReader(f):
                if rules.day(r["인허가일자"]) >= start:
                    got[r["개방자치단체코드"]][service][0].append({v: r[k].strip() for k, v in COLUMNS.items()})
    regions = json.loads((build.ROOT / "regions.json").read_text())
    build.write(regions, got, today, {"since": asof}, check=False)


if __name__ == "__main__":
    main(*sys.argv[1:])
