"""fetch_buildings.py - 건물 좌표 초안(buildings_draft.csv) 자동 수집

수강편람에 나오는 관악캠퍼스 건물번호마다
  1) 카카오 로컬 API 키워드 검색 ("서울대학교 301동", "서울대 301동")
  2) 못 찾으면 OpenStreetMap(Overpass API)의 건물 이름에서 "OO동" 검색
으로 좌표를 찾아 buildings_draft.csv 로 저장한다.
결과는 반드시 check_buildings.py 로 지도에서 확인한 뒤 buildings.csv 로 저장할 것.

실행 방법 (PowerShell, 이 폴더에서):
    $env:KAKAO_REST_KEY = "발급받은 REST API 키"
    python fetch_buildings.py

카카오 응답은 kakao_cache.json 에 저장된다 (키는 저장하지 않음).
한 번 받은 뒤에는 키 없이 다시 실행해도 캐시로 같은 결과를 만든다.
앱(app.py)이 실행될 때는 쓰지 않는 준비용 스크립트다.
"""

import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import pandas as pd

import data

BASE = os.path.dirname(os.path.abspath(__file__))   # 실행 위치와 상관없이 이 폴더 기준
COURSE_FILE = os.path.join(BASE, "강좌검색.xls")
OUT_FILE = os.path.join(BASE, "buildings_draft.csv")
CACHE_FILE = os.path.join(BASE, "kakao_cache.json")
OSM_CACHE_FILE = os.path.join(BASE, "osm_cache.json")

# 관악캠퍼스를 감싸는 사각형 (경도1, 위도1, 경도2, 위도2): 캠퍼스 밖 검색 결과를 거르기 위함
CAMPUS_RECT = (126.938, 37.444, 126.962, 37.472)

KAKAO_URL = "https://dapi.kakao.com/v2/local/search/keyword.json"
KAKAO_MAX_PAGE = 3          # 한 페이지 15개, 최대 45개 후보까지 본다

# 건물이 아니라 건물 '안/옆의 시설'인 카테고리 (전기차충전소, 주차장 등)는 감점
FACILITY_WORDS = ["충전소", "주차장", "ATM", "은행", "편의점", "카페", "음식점",
                  "복사", "문구", "주유소", "정류장", "자판기", "우체국", "서점"]

# Overpass 공개 서버 여러 곳 (앞 서버가 502 등으로 실패하면 다음 서버 시도)
OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]


def name_has_building(name, number):
    """장소 이름에 'number동'이 정확히 들어 있는지.
    '43동'을 찾을 때 '43-1동'이나 '143동'이 걸리지 않도록 앞뒤를 확인한다."""
    pattern = rf"(?<![\d-]){re.escape(number)}\s*동"
    return re.search(pattern, str(name)) is not None


def distance_m(lat1, lon1, lat2, lon2):
    """두 좌표 사이 직선거리(m), 하버사인 공식"""
    r = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


# ---------------------------------------------------------------
# 1. 카카오 로컬 API (+ 응답 캐시)
# ---------------------------------------------------------------
def load_cache():
    if os.path.exists(CACHE_FILE):
        with open(CACHE_FILE, encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_cache(cache):
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=1)


def kakao_request(query, key, page=1):
    """카카오 키워드 검색 1회. {'documents': [...], 'is_end': bool}"""
    params = urllib.parse.urlencode({
        "query": query,
        "rect": ",".join(map(str, CAMPUS_RECT)),
        "size": 15,
        "page": page,
    })
    req = urllib.request.Request(f"{KAKAO_URL}?{params}",
                                 headers={"Authorization": f"KakaoAK {key}"})
    with urllib.request.urlopen(req, timeout=10) as res:
        body = json.load(res)
    return {"documents": body["documents"], "is_end": body["meta"]["is_end"]}


def kakao_search_all(query, key, cache):
    """여러 페이지를 모아 후보 전체를 돌려준다. 캐시에 있으면 API를 부르지 않는다."""
    docs = []
    for page in range(1, KAKAO_MAX_PAGE + 1):
        cache_key = f"{query}|{page}"
        if cache_key not in cache:
            if not key:
                break
            cache[cache_key] = kakao_request(query, key, page)
            time.sleep(0.1)
        docs += cache[cache_key]["documents"]
        if cache[cache_key]["is_end"]:
            break
    return docs


def check_kakao_key(key):
    """본 검색 전에 한 번 호출해 보고, 실패하면 카카오가 보낸 이유를 그대로 보여주고 멈춘다."""
    try:
        docs = kakao_request("서울대학교 301동", key)["documents"]
        print(f"[카카오 키 확인] 정상 (테스트 검색 결과 {len(docs)}건)")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        print(f"[카카오 키 확인] 실패: HTTP {e.code}\n  카카오 응답: {body}")
        if e.code == 401:
            print("  → REST API 키가 맞는지 확인하세요 (JavaScript 키·Admin 키가 아니라 REST API 키).")
        elif e.code == 403:
            print("  → 카카오 개발자 콘솔 [앱] > [제품 설정] > [카카오맵] 에서 사용 설정을 켜세요.")
        sys.exit(1)


def is_snu(doc):
    """서울대 안의 장소인지: 이름에 '서울대'가 있거나 도로명 주소가 '관악로 1'."""
    road = doc.get("road_address_name", "")
    return "서울대" in doc["place_name"] or re.search(r"관악로 1(?!\d)", road) is not None


def is_facility(doc):
    """건물이 아니라 건물 안/옆의 시설(전기차충전소, ATM, 식당 등)인지."""
    text = doc.get("category_name", "") + " " + doc["place_name"]
    return any(w in text for w in FACILITY_WORDS)


def is_school_building(doc):
    """카카오 카테고리가 학교 건물(학교부속시설, 대학교, 대학원)인지."""
    category = doc.get("category_name", "")
    return "학교부속시설" in category or "> 학교 >" in category


def pick_kakao(documents, number):
    """카카오는 'OO동'을 건물 별칭으로 갖고 있어서, 검색 1위가 그 건물인 경우가 많다
    (예: '서울대학교 26동' → '서울대학교 관악캠퍼스 자연과학관8').
    그래서 카카오가 정렬한 순서를 그대로 따르되
      - 서울대 밖 장소, 시설(충전소 등), 다른 번호의 'OO동'이 이름에 있는 장소는 건너뛰고
      - 학교 건물 카테고리를 먼저, 없으면 연구소 등 나머지를 고른다 (이때는 '확인').
    돌려주는 값: (이름, 위도, 경도, 확인필요) 또는 None"""
    candidates = []
    for d in documents:
        other_number = re.search(r"(?<![\d-])(\d{1,3}(?:-\d)?)\s*동", d["place_name"])
        if other_number and other_number.group(1) != number:
            continue                                    # 예: '43동' 검색에 '43-1동' 결과
        if is_snu(d) and not is_facility(d):
            candidates.append(d)
    if not candidates:
        return None
    schools = [d for d in candidates if is_school_building(d)]
    best = schools[0] if schools else candidates[0]
    name = best["place_name"].replace("서울대학교 관악캠퍼스 ", "").replace("서울대학교 ", "")
    return name, float(best["y"]), float(best["x"]), not schools


# ---------------------------------------------------------------
# 2. OpenStreetMap (카카오에서 못 찾은 건물용)
# ---------------------------------------------------------------
def osm_buildings():
    """캠퍼스 안 '이름이 있는 건물' 목록 [(이름, 위도, 경도), ...]. 모두 실패하면 []"""
    lon1, lat1, lon2, lat2 = CAMPUS_RECT
    query = f"""[out:json][timeout:60];
    (way["building"]["name"]({lat1},{lon1},{lat2},{lon2});
     relation["building"]["name"]({lat1},{lon1},{lat2},{lon2}););
    out center tags;"""
    for url in OVERPASS_URLS:
        try:
            req = urllib.request.Request(
                url, data=urllib.parse.urlencode({"data": query}).encode(),
                headers={"User-Agent": "snu-student-class-project"})
            with urllib.request.urlopen(req, timeout=90) as res:
                elements = json.load(res)["elements"]
            print(f"[OSM] {url.split('/')[2]} 에서 건물 {len(elements)}개 받음")
            result = [(e["tags"]["name"], e["center"]["lat"], e["center"]["lon"])
                      for e in elements if "name" in e.get("tags", {})]
            with open(OSM_CACHE_FILE, "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False)
            return result
        except Exception as e:
            print(f"[경고] OSM 서버 {url.split('/')[2]} 실패: {e}")
    if os.path.exists(OSM_CACHE_FILE):                 # 서버가 다 안 되면 지난번 결과 사용
        with open(OSM_CACHE_FILE, encoding="utf-8") as f:
            result = [tuple(x) for x in json.load(f)]
        print(f"[OSM] 서버 응답이 없어 저장된 결과({len(result)}개)를 사용합니다.")
        return result
    return []


def pick_osm(osm_list, number):
    hits = [h for h in osm_list if name_has_building(h[0], number)]
    if not hits:
        return None
    name, lat, lon = hits[0]
    return name, lat, lon, len(hits) > 1


# ---------------------------------------------------------------
# 3. 실행
# ---------------------------------------------------------------
def main():
    key = os.environ.get("KAKAO_REST_KEY", "").strip()
    cache = load_cache()
    if key:
        check_kakao_key(key)                         # 키 문제는 맨 먼저 확인
    elif cache:
        print(f"[안내] 키 없이 저장된 카카오 응답({len(cache)}건)으로 실행합니다.")
    else:
        print("[경고] KAKAO_REST_KEY 환경변수도 캐시도 없어 OpenStreetMap만 사용합니다.")

    df = data.load_courses(COURSE_FILE)
    sessions, _ = data.build_sessions(df)
    gwanak = sessions[(sessions["캠퍼스"] == "관악") & sessions["건물"].notna()]
    counts = gwanak["건물"].value_counts()          # 수업 많은 건물부터
    print(f"관악캠퍼스 건물 {len(counts)}개 좌표를 찾습니다.")

    osm_list = osm_buildings()

    rows = []
    try:
        for number, n_slots in counts.items():
            # 정확한 검색어부터 시도하고, 못 찾으면 다음 검색어
            kakao, used_query = None, None
            for query in (f"서울대학교 {number}동", f"서울대 {number}동"):
                try:
                    kakao = pick_kakao(kakao_search_all(query, key, cache), number)
                except Exception as e:
                    print(f"  {number}: 카카오 오류 {e}")
                if kakao:
                    used_query = query
                    break
            osm = pick_osm(osm_list, number)

            note = []
            if kakao:
                name, lat, lon, check = kakao
                source = "카카오"
                if check:
                    note.append("학교건물 아님")
                if used_query != f"서울대학교 {number}동":
                    note.append("보조검색어")
                if osm:                                 # OSM 좌표와 교차 검증
                    gap = distance_m(lat, lon, osm[1], osm[2])
                    if gap > 50:
                        note.append(f"OSM과 {gap:.0f}m 차이")
            elif osm:
                name, lat, lon, check = osm
                source = "OSM"
                if check:
                    note.append("OSM 후보 여러 개")
            else:
                rows.append([number, "", None, None, "", "", "못 찾음", "", n_slots])
                print(f"  {number:>6}  -- 못 찾음")
                continue

            rows.append([number, name, round(lat, 6), round(lon, 6), "", source,
                         "확인" if note else "", ", ".join(note), n_slots])
            print(f"  {number:>6}  {source:<4} {name}  {' / '.join(note)}")
    finally:
        save_cache(cache)                            # 중간에 멈춰도 받은 응답은 저장

    out = pd.DataFrame(rows, columns=["건물번호", "이름", "위도", "경도", "구역",
                                      "출처", "확인필요", "메모", "수업칸수"])
    # 서로 다른 건물번호가 같은 장소(같은 좌표)로 잡혔으면 둘 다 확인
    dup = out.duplicated(["위도", "경도"], keep=False) & out["위도"].notna()
    out.loc[dup, "확인필요"] = "확인"
    out.loc[dup, "메모"] = (out.loc[dup, "메모"] + ", 다른 건물과 같은 좌표").str.strip(", ")
    out.to_csv(OUT_FILE, index=False, encoding="utf-8-sig")
    found = out["위도"].notna()
    print(f"\n저장: {OUT_FILE}  찾음 {found.sum()}/{len(out)}개 "
          f"(수업 칸 기준 {out.loc[found, '수업칸수'].sum() / out['수업칸수'].sum():.1%}), "
          f"확인 필요 {(out['확인필요'] == '확인').sum()}개")
    print("다음 단계: streamlit run check_buildings.py 로 지도에서 확인하세요.")


if __name__ == "__main__":
    main()
