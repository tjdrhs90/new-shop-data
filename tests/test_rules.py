import datetime as dt, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "scripts"))
import build, rules

TODAY = dt.date(2026, 12, 23)


def raw(**kw):
    r = {"BPLC_NM": "푸라닭 명일점", "ROAD_NM_ADDR": "서울특별시 강동구 양재대로 1609, 조희빌딩 1층 (천호동)", "LOTNO_ADDR": "서울특별시 강동구 천호동 1",
         "BZSTAT_SE_NM": "한식", "MNG_NO": "M1", "LCPMT_YMD": "2026-11-06", "CLSBIZ_YMD": "", "SALS_STTS_CD": "01", "CRD_INFO_X": "", "CRD_INFO_Y": ""}
    return r | kw


def old(name, end, addr="서울특별시 강동구 양재대로 1609, 조희빌딩 1층 (천호동)"):
    return ["3240000", rules.spot(addr), name, "food", "202001", end]


def link(s, *closed):
    by = {}
    for c in closed:
        by.setdefault(c[1], []).append(c)
    return build.before(s, by, TODAY)


def test_갈래():
    assert rules.group("cafe", "기타 휴게음식점", "언타이틀 커피") == "cafe"
    assert rules.group("food", "한식", "미열 논현 혼술바") == "bar"
    assert rules.group("bakery", "제과점영업", "유미의 빵집") == "bakery"
    assert rules.group("food", "기타", "토핑몬스터피자") == "food"


def test_편의점과_피시방은_새_가게가_아니다():
    for kind, name in (("편의점", "씨유 삼성우주점"), ("기타 휴게음식점", "지에스25안산중앙산단점"), ("기타 휴게음식점", "지에스(GS)25파동센타점"), ("기타", "아이비스PC방 역삼점"), ("기타", "원픽피씨")):
        assert rules.group("cafe", kind, name) is None


def test_팝업과_행사():
    assert rules.temporary("순두부청년(한시적)", "")
    assert rules.temporary("가게", "부산 해운대구 수영강변대로 120, 영화의전당 야외광장 (우동)")
    assert not rules.temporary("공차", "서울특별시 성동구 왕십리광장로 17, 2층 (행당동)")
    assert not rules.temporary("가게", "경상북도 김천시 운동장길 3 (교동)")
    assert rules.clean("본분 도곡점(한시적)") == "본분 도곡점"


def test_층이_없는_주소는_같은_자리로_보지_않는다():
    assert rules.spot("서울특별시 송파구 올림픽로 300 (신천동)") == ""
    assert rules.spot("서울 도봉구 해등로16길 104, 지상1층 (창동)") == rules.spot("서울 도봉구 해등로16길 104, 1층 (창동)")
    assert rules.spot("서울 강남구 테헤란로 1, 1층 102호") != rules.spot("서울 강남구 테헤란로 1, 1층 103호")


def test_전_가게():
    s = build.shop("food", raw())
    assert link(s, old("두레통닭", "20260604")) == ["두레통닭", "20260604", "202001"]
    assert link(s, old("두레통닭", "20260604"), old("다른집", "20250901")) is None      # 어느 칸인지 모른다
    assert link(s, old("푸라닭 명일본점", "20261105")) is None                        # 다시 허가받은 같은 가게
    assert link(s, old("두레통닭", "20241001")) is None                               # 두 해가 지났다
    assert link(s, old("두레통닭", "20261220")) is None                               # 새 가게가 연 뒤에 닫았다


def test_보여_주지_않는_것():
    assert build.shop("food", raw(SALS_STTS_CD="03")) is None
    assert build.shop("food", raw(BPLC_NM="(주)")) is None


def test_동():
    assert build.dong("", "서울특별시 송파구 올림픽로 269, 1층 (신천동, 롯데캐슬골드)") == "신천동"
    assert build.dong("충청남도 천안시 동남구 목천읍 1", "충청남도 천안시 동남구 목천읍 동평4길 33-1, 1층") == "목천읍"


def test_좌표():
    lat, lon = build.lonlat("204660.0", "444180.0")
    assert abs(lat - 37.4975) < .01 and abs(lon - 127.05) < .01
    assert build.lonlat("", "") is None and build.lonlat("0", "0") is None


def test_닫은_가게는_한_번만_적고_달별_수에_더한다():
    region, months = {"c": "3240000"}, {}
    line = raw(BPLC_NM="두레통닭", SALS_STTS_CD="03", LCPMT_YMD="2020-01-01", CLSBIZ_YMD="2026-12-20")
    got = {"food": ([], [line]), "cafe": ([], []), "bakery": ([], [])}
    closed = {}
    f, fresh = build.make(region, got, closed, months, TODAY)
    assert len(fresh) == 1 and f["h"]["food"][1][-1] == 1
    f, fresh = build.make(region, got, closed, months, TODAY)
    assert not fresh and f["h"]["food"][1][-1] == 1


def test_달_목록():
    assert build.last_months(dt.date(2027, 1, 5))[0] == "202601" and build.last_months(dt.date(2027, 1, 5))[-1] == "202701"


def test_한도를_넘으면_다시_부르지_않는다(monkeypatch):
    import io, json
    monkeypatch.setenv("DATA_GO_KR_KEY", "x")
    calls = []
    monkeypatch.setattr(build.urllib.request, "urlopen", lambda *a, **k: calls.append(1) or io.BytesIO(json.dumps({"response": {"header": {"resultCode": "-10"}}}).encode()))
    try:
        build.page("bakeries", 1)
        assert False
    except build.Stop:
        assert len(calls) == 1
