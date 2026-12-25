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
    assert rules.spot("서울특별시 송파구 올림픽로 300, 롯데월드몰 (신천동)") == ""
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
    lat, lon = build.lonlat("152646.1", "-795.7")        # 제주는 y 가 0 아래다
    assert abs(lat - 33.488) < .01 and abs(lon - 126.491) < .01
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


def closing(**kw):
    return raw(BPLC_NM="두레통닭", SALS_STTS_CD="03", LCPMT_YMD="2020-01-01", CLSBIZ_YMD="2026-12-24") | kw


def made(changed, closed, months, today=dt.date(2026, 12, 29), opened=()):
    got = {"food": (list(opened), list(changed)), "cafe": ([], []), "bakery": ([], [])}
    return build.make({"c": "3240000"}, got, closed, months, today)


def test_이름이_비어_와도_멈추지_않는다():
    f, log = made([closing(BPLC_NM=None)], {}, {}, opened=[raw(BPLC_NM=None, CLSBIZ_YMD=None)])
    assert f["s"] == [] and f["h"]["food"][1][-1] == 1            # 이름이 없어도 닫은 수에는 든다


def test_층이_없는_주소에서_닫은_가게도_달별_수에_든다():
    closed, months = {}, {}
    line = closing(ROAD_NM_ADDR="서울특별시 강동구 양재대로 1609, 조희빌딩 (천호동)")
    f, log = made([line], closed, months)
    assert f["h"]["food"][1][-1] == 1 and log[0][1] == ""
    f, log = made([line], closed, months)                         # 이틀 겹쳐 받아 또 온다
    assert f["h"]["food"][1][-1] == 1 and not log
    # 전국 파일을 만들기 전에 닫은 것은 이미 세어져 있다
    f, log = made([closing(BPLC_NM="옛집", ROAD_NM_ADDR="서울특별시 강동구 양재대로 1, 옛빌딩 (천호동)", CLSBIZ_YMD=f"{build.BASE_DAY[:4]}-{build.BASE_DAY[4:6]}-{build.BASE_DAY[6:]}")], closed, months)
    assert f["h"]["food"][1][-1] == 1 and not log
    # 층 없는 새 가게에 층 없는 자리의 닫은 가게를 잇지 않는다
    s = build.shop("food", raw(ROAD_NM_ADDR="서울특별시 강동구 양재대로 1609, 조희빌딩 (천호동)"))
    assert build.before(s, closed, TODAY) is None


def test_다시_영업으로_바뀌면_닫음을_지운다():
    closed, months = {}, {}
    made([closing()], closed, months)
    f, log = made([closing(SALS_STTS_CD="01", CLSBIZ_YMD="")], closed, months)
    assert f["h"]["food"][1][-1] == 0 and log[0][5] == "" and not any(closed.values())
    f, log = made([closing(SALS_STTS_CD="01", CLSBIZ_YMD="")], closed, months)
    assert not log


def test_닫은_날이_고쳐져_오면_옮겨_센다():
    closed, months = {}, {}
    made([closing(CLSBIZ_YMD="2026-11-30")], closed, months)
    f, log = made([closing(CLSBIZ_YMD="2026-12-24")], closed, months)
    assert f["h"]["food"][1][-2:] == [0, 1] and len(sum(closed.values(), [])) == 1


def test_닫음_기록은_뒤_줄이_앞_줄을_갈음한다(tmp_path, monkeypatch):
    import gzip
    monkeypatch.setattr(build, "ROOT", tmp_path)
    (tmp_path / "raw" / "log").mkdir(parents=True)
    with gzip.open(tmp_path / "raw" / "closed.tsv.gz", "wt", encoding="utf-8") as f:
        f.write("1\t자리\t가\tfood\t202001\t20260101\n1\t자리\t나\tfood\t202001\t20260101\n")
    (tmp_path / "raw" / "log" / "202612.tsv").write_text("1\t자리\t가\tfood\t202001\t\n1\t자리\t나\tfood\t202001\t20260105\n깨진 줄\n", encoding="utf-8")
    assert build.load_closed()["1"]["자리"] == [["1", "자리", "나", "food", "202001", "20260105"]]


def test_연_수는_없어지면_0_으로_돌아간다():
    months = {"202612 food 0": 3, "202609 food 0": 7}
    f, _ = made([], {}, months, opened=[raw(LCPMT_YMD="2026-12-02", CLSBIZ_YMD="2026-12-20", SALS_STTS_CD="03")])
    assert f["h"]["food"][0][-1] == 0 and months["202609 food 0"] == 7       # 90일에 다 들지 않는 달은 그대로


def test_앞날로_적힌_허가는_뺀다():
    f, _ = made([], {}, {}, opened=[raw(LCPMT_YMD="2027-12-01"), raw(MNG_NO="M2", BPLC_NM="다른집", LCPMT_YMD="2026-12-28")])
    assert [s["d"] for s in f["s"]] == ["20261228"] and "202712 food 0" not in str(f)


def fake_api(monkeypatch, answer):
    import io, json
    seen = []

    def urlopen(url, timeout=None):
        seen.append(url)
        got = answer(len(seen))
        if isinstance(got, Exception):
            raise got
        return io.BytesIO(json.dumps(got).encode())
    monkeypatch.setattr(build.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(build.time, "sleep", lambda s: None)
    return seen


OK = {"response": {"header": {"resultCode": "0"}, "body": {"totalCount": 1, "items": {"item": [{"BPLC_NM": "가"}]}}}}


def test_키는_어느_모양으로_넣어도_한_번만_바뀌어_나간다(monkeypatch):
    seen = fake_api(monkeypatch, lambda n: OK)
    for key in ("ab+c/d==", "ab%2Bc%2Fd%3D%3D"):
        monkeypatch.setenv("DATA_GO_KR_KEY", key)
        build.page("bakeries", 1)
    assert all("serviceKey=ab%2Bc%2Fd%3D%3D&" in u for u in seen)


def test_응답이_끊기면_다시_받고_빈_응답도_읽는다(monkeypatch):
    import http.client
    monkeypatch.setenv("DATA_GO_KR_KEY", "x")
    empty = {"response": {"header": {"resultCode": "0"}, "body": {"totalCount": 0, "items": ""}}}
    seen = fake_api(monkeypatch, lambda n: http.client.IncompleteRead(b"") if n == 1 else empty)
    assert build.page("bakeries", 1) == (0, []) and len(seen) == 2


def test_가게가_크게_줄면_아무것도_쓰지_않는다(tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(build, "ROOT", tmp_path)
    (tmp_path / "raw").mkdir()
    (tmp_path / "raw" / "months.json").write_text("{}")
    import gzip
    gzip.open(tmp_path / "raw" / "closed.tsv.gz", "wt").close()
    (tmp_path / "v1" / "r").mkdir(parents=True)
    old = json.dumps({"s": [{"i": str(n)} for n in range(10)]})
    (tmp_path / "v1" / "r" / "3240000.json").write_text(old)
    regions = [{"c": "3240000", "n": "강동구", "s": "서울"}]
    rows = [raw(MNG_NO=f"M{n}", BPLC_NM=f"가게{n}", SALS_STTS_CD="1") for n in range(10)]      # 값 모양이 달라 전부 걸러진다
    got = {"3240000": {"food": (rows, []), "cafe": ([], []), "bakery": ([], [])}}
    assert build.write(regions, got, TODAY, {"since": "20261223"}) is False
    assert (tmp_path / "v1" / "r" / "3240000.json").read_text() == old and not (tmp_path / "raw" / "state.json").exists()
    for r in rows:
        r["SALS_STTS_CD"] = "01"
    assert build.write(regions, got, TODAY, {"since": "20261223"}) is True
    assert json.loads((tmp_path / "v1" / "index.json").read_text())["r"][0]["k"] == 10


def test_치킨집과_지점_이름은_술집이_아니다():
    for kind, name in (("호프/통닭", "교촌치킨 고덕3호점"), ("호프/통닭", "비비큐 광양황금점"), ("호프/통닭", "케이에프씨춘천후평점"), ("한식", "마더스닭강정원주점"), ("한식", "금돼지집 청주점")):
        assert rules.group("food", kind, name) == "food", name
    for kind, name in (("호프/통닭", "덕성치킨호프"), ("호프/통닭", "봉구비어 양재역2호점"), ("한식", "온정요리주점"), ("정종/대포집/소주방", "금호소주방")):
        assert rules.group("food", kind, name) == "bar", name


def test_이름만_닮은_보통_가게는_거르지_않는다():
    for name in ("정육식당 오나인", "슈퍼크리스피 대흥역점", "육식사관학교 청원점", "훈스돈까스 청주대학교점", "맘스터치대자인병원점", "호떡집", "청담피자 진천스크린점", "고봉민김밥인구미해마루골프점"):
        assert rules.group("food", "한식", name) == "food", name
    for name in ("장덕리슈퍼", "월드스크린골프", "삼육서울병원(베지랜드)", "성산현대요양병원장례식장", "한국도로공사 합천지사 구내식당", "○○초등학교"):
        assert rules.group("food", "한식", name) is None, name
    assert rules.group("food", "푸드트럭", "더맨푸드트럭") is None


def test_길과_건물_이름은_행사장이_아니다():
    for addr in ("부산광역시 서구 임시수도기념로 9, 3층 (부민동2가)", "인천광역시 영종구 햇내로13번길 17, 프라임시티Ⅰ 1층 106호 (운서동)", "전남 여수시 박람회길 1, 국제관 D동 3층 (덕충동)",
                 "경기도 수원시 팔달구 매산로 2-10, 역전시장 A동 1층 37호 (매산로1가)", "서울특별시 송파구 올림픽로 지하 23, 종합운동장역 지하1층 218-107호 (잠실동)",
                 "경기도 화성시 동탄대로 82, 레이크파로스 주차장 1동 지하1층 B06호 (산척동)"):
        assert not rules.temporary("가게", addr), addr
    for addr in ("충청북도 제천시 명동 68-5 제천예술의전당 부설주차장", "경기도 고양시 일산서구 킨텍스로 217-59, 제2킨텍스전시장 10홀 일부호 (대화동)", "서울 강남구 영동대로 513, 코엑스 B홀 (2027 창업박람회 부스) (삼성동)",
                 "충청남도 천안시 서북구 번영로 208, 종합운동장 (백석동)", "강원 강릉시 성남동 1 임시 판매장"):
        assert rules.temporary("가게", addr), addr


def test_로로_끝나는_동():
    assert build.dong("", "서울특별시 종로구 세종대로 169, 삼보빌딩 2층 (세종로)") == "세종로"
    assert build.dong("", "서울특별시 중구 을지로 100, 1층 (을지로2가)") == "을지로2가"


def test_상세_주소가_없으면_반년_안에_닫은_곳만_잇는다():
    addr = "강원특별자치도 속초시 번영로129번길 9-2 (동명동)"
    s = build.shop("food", raw(BPLC_NM="앙퓨제", ROAD_NM_ADDR=addr, LCPMT_YMD="2026-12-21"))
    assert link(s, old("신흥면옥", "20260908", addr))[0] == "신흥면옥"
    assert link(s, old("신흥면옥", "20260301", addr)) is None
    assert link(s, old("신흥면옥", "20260908", addr + ", 1층")) is None


def test_아파트_이름을_동으로_읽지_않는다():
    assert build.dong("전남광주통합특별시 장흥군 장흥읍 1", "전남광주통합특별시 장흥군 장흥읍 장흥로 1 (장흥 코아루 해피트리)") == "장흥읍"
    assert build.dong("경상남도 거창군 거창읍 1", "경상남도 거창군 거창읍 거열로 1, 113동 1층") == "거창읍"


def stay(**kw):
    return raw(BPLC_NM="하도 민박", ROAD_NM_ADDR="제주특별자치도 제주시 구좌읍 하도3길 103", LOTNO_ADDR="제주특별자치도 제주시 구좌읍 하도리 1", OPN_ATMY_GRP_CD="6510000") | kw


def test_숙소():
    got = {"rural_homestays": [stay(), stay(MNG_NO="M2", BPLC_NM="닫은 민박", SALS_STTS_CD="03"), stay(MNG_NO="M3", BPLC_NM="앞날", LCPMT_YMD="2027-01-02"),
                               stay(MNG_NO="M4", BPLC_NM="옛날", LCPMT_YMD="2026-01-02")],
           "hanok_experience": [stay(BPLC_NM="같은 번호 한옥", OPN_ATMY_GRP_CD="5050000"), stay(BPLC_NM="다른 곳 한옥", OPN_ATMY_GRP_CD="4640000")]}
    out = build.stays(got, TODAY)
    assert {(s["n"], s["u"], s["c"]) for s in out} == {("하도 민박", "민박", "6510000"), ("같은 번호 한옥", "한옥", "5050000"), ("다른 곳 한옥", "한옥", "4640000")}
    assert len({s["i"] for s in out}) == 3               # 관리번호가 지역끼리 겹쳐도 id 는 다르다
    assert out[0]["g"] == "stay" and next(s for s in out if s["n"] == "하도 민박")["o"] == "구좌읍"


def test_캠핑장과_외국인_도시민박():
    got = {"general_campgrounds": [stay(BPLC_NM="솔바람 야영장")], "auto_campgrounds": [stay(BPLC_NM="오토캠프", ROAD_NM_ADDR="")],
           "foreigner_city_homestays": [stay(BPLC_NM="망원 호야")]}
    out = build.stays(got, TODAY)
    assert {(s["n"], s["u"]) for s in out} == {("솔바람 야영장", "캠핑장"), ("오토캠프", "캠핑장"), ("망원 호야", "외국인 도시민박")}
    assert len({s["i"] for s in out}) == 3 and len({v[0] for v in build.rules.STAYS.values()}) == len(build.rules.STAYS)
    files = {"6510000": {"s": []}}
    build.with_stays(files, out)                       # 동네 목록에는 외국인 전용을 섞지 않는다
    assert {s["n"] for s in files["6510000"]["s"]} == {"솔바람 야영장", "오토캠프"}


def test_한_건물의_호실은_한_숙소다():
    road = "부산광역시 해운대구 달맞이길 1"
    got = {"lodgings": [stay(MNG_NO=f"M{i}", BPLC_NM=n, ROAD_NM_ADDR=f"{road}, {i}층", BZSTAT_SE_NM="숙박업(생활)", LCPMT_YMD=f"2026-11-0{i}")
                        for i, n in enumerate(["영무호텔 2302호", "영무호텔", "영무호텔 1802호", "다른스테이"], 1)]}
    out = build.stays(got, TODAY)
    assert [(s["n"], s["u"]) for s in out] == [("다른스테이", "생활숙박"), ("영무호텔 1802호", "생활숙박")]


def test_숙소는_지역_파일에_갈아_끼운다():
    files = {"1": {"s": [{"i": "a", "g": "food", "d": "20261201"}, {"i": "old", "g": "stay", "d": "20261202"}]}, "2": {"s": []}}
    build.with_stays(files, [{"i": "n", "g": "stay", "d": "20261203", "c": "1"}])
    assert [s["i"] for s in files["1"]["s"]] == ["n", "a"] and "c" not in files["1"]["s"][0] and files["2"]["s"] == []


def test_숙소가_크게_줄면_아무것도_쓰지_않고_안_받았으면_있던_것을_둔다(tmp_path, monkeypatch):
    import gzip, json
    monkeypatch.setattr(build, "ROOT", tmp_path)
    (tmp_path / "raw").mkdir()
    (tmp_path / "raw" / "months.json").write_text("{}")
    gzip.open(tmp_path / "raw" / "closed.tsv.gz", "wt").close()
    regions, got = [{"c": "1", "n": "가", "s": "나"}], {"1": {"food": ([], []), "cafe": ([], []), "bakery": ([], [])}}
    new = [{"i": f"s{n}", "g": "stay", "d": "20261201", "c": "1", "n": "숙소"} for n in range(10)]
    assert build.write(regions, got, TODAY, {}, new) is True
    index = json.loads((tmp_path / "v1" / "index.json").read_text())
    assert index["r"][0]["k"] == 10 and len(json.loads((tmp_path / "v1" / "stay.json").read_text())["s"]) == 10
    assert build.write(regions, got, TODAY, {}, new[:3]) is False
    assert build.write(regions, got, TODAY, {}) is True
    assert len(json.loads((tmp_path / "v1" / "r" / "1.json").read_text())["s"]) == 10
