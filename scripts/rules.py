"""무엇을 새 가게로 볼지 정하는 규칙. 받는 쪽(build)과 준비(base)가 같이 쓴다."""
import datetime as dt
import re

SERVICES = {"food": "general_restaurants_v2", "cafe": "rest_cafes_v2", "bakery": "bakeries"}
# 숙소. 값의 첫 글자가 id 에 든다.
STAYS = {"lodgings": "lodging", "rural_homestays": "rural", "hanok_experience": "hanok",
         "general_campgrounds": "camp", "auto_campgrounds": "auto", "foreigner_city_homestays": "foreign"}
# 법으로 외국인 관광객만 받는 숙소. 서울에만 석 달에 800곳이 넘어 동네 목록에 섞으면 가게가 묻힌다. 전국 숙소(stay.json)에만 둔다.
FOREIGN = "외국인 도시민박"

# 앱의 갈래. 저장값이라 바꾸지 않는다.
_BY_TYPE = {
    "커피숍": "cafe", "다방": "cafe", "전통찻집": "cafe", "떡카페": "cafe", "아이스크림": "cafe", "키즈카페": "cafe",
    "중국식": "food", "일식": "food", "한식": "food", "분식": "food", "경양식": "food",
    "호프/통닭": "bar", "감성주점": "bar", "정종/대포집/소주방": "bar", "라이브카페": "bar", "룸살롱": None, "까페": "cafe",
}
_SKIP_TYPE = {"편의점", "철도역구내", "극장", "유원지", "관광호텔", "출장조리", "이동조리", "고속도로", "일반조리판매 ", "푸드트럭"}
_CAFE = re.compile(r"카페|커피|까페|coffee|cafe|café|다방|찻집|티하우스|로스터|에스프레소|디저트", re.I)
_BAKERY = re.compile(r"베이커리|제과|빵|베이크|케이크|케잌|bakery|bake|과자점|도넛|쿠키|베이글", re.I)
# '원주점'·'청주점' 같은 지점 이름은 주점이 아니다.
_BAR = re.compile(r"호프|포차|이자카야|(?<![원전광양파여상경진제공나영충청성무완])주점|술집|맥주|와인바|펍|\bpub\b|\bbar\b|혼술|칵테일", re.I)
# 업태가 '호프/통닭' 이어도 치킨집은 술집이 아니다.
_CHICKEN = re.compile(r"치킨|통닭|닭|후라이드|프라이드|바베큐|바비큐|비비큐|bbq|비에이치씨|bhc|멕시카나|페리카나|또래오래|지코바|케이에프씨|kfc", re.I)
_SKIP_NAME = re.compile(
    r"편의점|씨유|\bCU\b|지에스\s*\(?(?:GS)?\)?\s*25|GS\s*25|세븐일레븐|이마트\s*24|미니스톱|"
    r"PC방|피씨방|PC\b|피씨(?:$|\s)|피시방|노래|당구|스크린(?!점)|골프(?!점)|볼링|만화|키즈풀|"
    # '○○병원점'·'○○대학교점'·'육식사관학교 ○○점' 은 그 안이나 이름만 그런 보통 가게다. 정육식당·호떡집·슈퍼크리스피도 음식점이다.
    r"구내식당|급식|요양|병원(?!\S*점)|어린이집|유치원|학교$|교회|장례|웨딩|예식|"
    r"컴퍼니$|푸드시스템|에프앤비$|F&B$|유통$|상사$|마트$|슈퍼$|슈퍼마켓|정육점$|(?<!호)떡집$|식자재", re.I)
# 길·건물·역 이름에 든 것은 뺀다: 임시수도기념로, 프라임시티, 박람회길, 역전시장, 종합운동장역, '주차장 1동'.
_TEMP_ADDR = re.compile(
    r"행사장|축제|특설|팝업|(?<![가-힣])임시(?!수도)|박람회(?!길|로)|(?<!역)전시장|이벤트홀|푸드트럭|"
    r"(?:체육관|운동장|주차장|광장)(?!로|길|동|역|\d|\s*\d+\s*동)")


def day(s):
    return re.sub(r"\D", "", s or "")[:8]


def date(s):
    try:
        return dt.datetime.strptime(s, "%Y%m%d").date()
    except ValueError:
        return None


def brief(start, end):
    """석 달을 못 채우고 닫은 것은 행사 매장이다. 새 가게·닫은 가게 어느 쪽으로도 세지 않는다."""
    a, b = date(start), date(end)
    return bool(a and b and (b - a).days < 90)


def temporary(name, addr):
    """행사·팝업. 원천이 이름 끝에 (한시적) 을 붙여 준다(API 만, 파일에는 없다)."""
    name = name or ""
    return "한시적" in name or "팝업" in name or bool(_TEMP_ADDR.search(addr or ""))


def clean(name):
    name = re.sub(r"\(\s*한시적\s*\)", "", name or "")
    name = re.sub(r"주식회사|유한회사|\(주\)|㈜|\(유\)", " ", name)
    return re.sub(r"\s+", " ", name).strip(" -,.")


def group(service, kind, name):
    """앱의 갈래: food·cafe·bakery·bar. 음식점이 아닌 것은 None."""
    name = name or ""
    if kind in _SKIP_TYPE or _SKIP_NAME.search(name):
        return None
    if service == "bakery":
        return "bakery"
    if _BAKERY.search(name):
        return "bakery"
    got = _BY_TYPE.get(kind)
    if got == "cafe" or _CAFE.search(name):
        return "cafe"
    if _BAR.search(name) or (got == "bar" and not (kind == "호프/통닭" and _CHICKEN.search(name))):
        return "bar"
    return "food"


def spot(addr):
    """같은 자리인지 견주는 열쇠. 상세 주소에 층·호가 없으면 어느 칸인지 알 수 없어 비운다.

    상세 주소가 아예 없는 것은 단독 건물이 많다(군·소도시). 끝이 쉼표인 열쇠로 따로 두고 더 까다롭게 잇는다."""
    a = re.sub(r"\([^)]*\)\s*$", "", addr or "")
    head, _, tail = a.partition(",")
    if not tail.strip():
        return re.sub(r"\s+", "", head) + "," if head.strip() else ""
    if not re.search(r"\d+\s*(층|호)", tail):
        return ""
    tail = re.sub(r"지상\s*|일부호?|제(?=\d|비)|\s+", "", tail)
    return re.sub(r"\s+", "", head) + "," + tail.strip(",")


def norm(s):
    return re.sub(r"[\W_]|본점|직영점|점$", "", s or "").lower()


def stay_type(service, kind):
    """숙소가 어떤 곳인지 화면에 적을 말."""
    if service == "rural_homestays":
        return "민박"
    if service == "hanok_experience":
        return "한옥"
    if service in ("general_campgrounds", "auto_campgrounds"):
        return "캠핑장"
    if service == "foreigner_city_homestays":
        return FOREIGN
    kind = kind or ""
    for word, name in (("호텔", "호텔"), ("콘도", "콘도"), ("여관", "여관"), ("여인숙", "여인숙"), ("생활", "생활숙박")):
        if word in kind:
            return name
    return "숙박"
