"""route.py - 건물 간 거리·도보 시간 계산

도보 시간(분) = 직선거리(m) × 우회계수 1.4 ÷ 걷는 속도(m/분)
  - 직선거리: 두 건물 좌표(위도·경도) 사이 하버사인(haversine) 거리
  - 우회계수: 실제 길은 직선이 아니므로 1.4배로 보정 (캠퍼스 길·계단 고려)
"""

import math

import pandas as pd

DETOUR = 1.4                       # 우회계수
DAYS = ["월", "화", "수", "목", "금", "토"]

# 판정 기준: 여유 = 쉬는 시간 - 도보 시간
#   5분 이상 남음 → 여유 / 0~5분 남음 → 빠듯 / 모자람 → 불가능
SPARE_MIN = 5
STATUS_COLOR = {                   # 지도·표 색 (R, G, B)
    "여유": [46, 160, 67],
    "빠듯": [240, 170, 0],
    "불가능": [220, 50, 50],
    "시간 겹침": [140, 60, 170],
    "위치 모름": [150, 150, 150],
}
STATUS_EMOJI = {"여유": "🟢", "빠듯": "🟡", "불가능": "🔴", "시간 겹침": "🟣", "위치 모름": "⚪"}


# ---------------------------------------------------------------
# 1. 거리와 도보 시간
# ---------------------------------------------------------------
def haversine_m(lat1, lon1, lat2, lon2):
    """두 좌표 사이 직선거리(m). 지구를 반지름 6371km 구로 본다."""
    r = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def walk_minutes(distance_m, speed_kmh, detour=DETOUR):
    """직선거리(m) → 도보 시간(분)."""
    meters_per_min = speed_kmh * 1000 / 60
    return distance_m * detour / meters_per_min


def judge(walk_min, break_min):
    """도보 시간과 쉬는 시간을 비교해 여유/빠듯/불가능."""
    if break_min < 0:
        return "시간 겹침"
    spare = break_min - walk_min
    if spare >= SPARE_MIN:
        return "여유"
    if spare >= 0:
        return "빠듯"
    return "불가능"


def building_lookup(buildings):
    """buildings DataFrame → {건물번호: (위도, 경도, 이름)}"""
    return {r.건물번호: (r.위도, r.경도, r.이름) for r in buildings.itertuples()}


def building_distance(lookup, b1, b2):
    """두 건물 사이 직선거리(m). 좌표를 모르면 None."""
    if b1 not in lookup or b2 not in lookup:
        return None
    (lat1, lon1, _), (lat2, lon2, _) = lookup[b1], lookup[b2]
    return haversine_m(lat1, lon1, lat2, lon2)


def gwanak_building(slot):
    """수업 칸의 관악캠퍼스 건물번호. 연건·평창 캠퍼스나 강의실 미정이면 None.
    (연건 17동이 관악 17동으로 잘못 계산되지 않도록)"""
    if slot.get("캠퍼스", "관악") not in (None, "관악"):
        return None
    return slot.get("건물")


# ---------------------------------------------------------------
# 2. 내 시간표의 연속 수업 이동 (동선 체커)
# ---------------------------------------------------------------
def transitions(timetable, buildings, speed_kmh):
    """같은 날 바로 이어지는 두 수업마다 이동 정보를 계산한다.

    timetable: 수업 칸 dict 목록 (요일, 시작, 종료, 교과목명, 건물)
    돌려주는 DataFrame 열:
        요일, 출발 수업, 도착 수업, 출발 건물, 도착 건물, 쉬는 시간(분),
        거리(m), 도보(분), 판정, 그리고 지도용 좌표(from_lon, from_lat, to_lon, to_lat)
    """
    lookup = building_lookup(buildings)
    rows = []
    for day in DAYS:
        today = sorted([s for s in timetable if s["요일"] == day], key=lambda s: s["시작"])
        for a, b in zip(today, today[1:]):
            gap = b["시작"] - a["종료"]
            ba, bb = gwanak_building(a), gwanak_building(b)
            dist = building_distance(lookup, ba, bb)
            if dist is None:
                walk, status = None, "위치 모름"
            else:
                walk = walk_minutes(dist, speed_kmh)
                status = judge(walk, gap)
            if gap < 0:
                status = "시간 겹침"
            rows.append({
                "요일": day,
                "출발 수업": f"{a['교과목명']} (~{a['종료'] // 60:02d}:{a['종료'] % 60:02d})",
                "도착 수업": f"{b['교과목명']} ({b['시작'] // 60:02d}:{b['시작'] % 60:02d}~)",
                "출발 건물": ba,
                "도착 건물": bb,
                "쉬는 시간(분)": gap,
                "거리(m)": None if dist is None else round(dist),
                "도보(분)": None if walk is None else round(walk, 1),
                "판정": status,
                "from_lon": lookup.get(ba, (None, None))[1],
                "from_lat": lookup.get(ba, (None, None))[0],
                "to_lon": lookup.get(bb, (None, None))[1],
                "to_lat": lookup.get(bb, (None, None))[0],
            })
    return pd.DataFrame(rows)


# ---------------------------------------------------------------
# 3. 공강 감지와 가까운 빈 강의실
# ---------------------------------------------------------------
def free_gaps(timetable, min_gap=30):
    """같은 날 두 수업 사이 쉬는 시간이 min_gap분 이상이면 '공강'으로 본다."""
    gaps = []
    for day in DAYS:
        today = sorted([s for s in timetable if s["요일"] == day], key=lambda s: s["시작"])
        for a, b in zip(today, today[1:]):
            if b["시작"] - a["종료"] >= min_gap:
                gaps.append({"요일": day, "시작": a["종료"], "종료": b["시작"],
                             "직전 수업": a["교과목명"], "직전 건물": gwanak_building(a),
                             "다음 건물": gwanak_building(b)})
    return gaps


def sort_by_distance(rooms, buildings, origin, speed_kmh):
    """빈 강의실 표에 출발 건물(origin)로부터의 거리·도보 시간을 붙여 가까운 순으로."""
    lookup = building_lookup(buildings)
    rooms = rooms.copy()
    rooms["거리(m)"] = rooms["건물"].map(lambda b: building_distance(lookup, origin, b))
    rooms = rooms.dropna(subset=["거리(m)"])
    rooms["도보(분)"] = rooms["거리(m)"].map(lambda d: round(walk_minutes(d, speed_kmh), 1))
    rooms["거리(m)"] = rooms["거리(m)"].round().astype(int)
    rooms["건물 이름"] = rooms["건물"].map(lambda b: lookup[b][2])
    return rooms.sort_values(["거리(m)", "강의실"]).reset_index(drop=True)


# ---------------------------------------------------------------
# 4. 걷는 속도 맞추기 (설정 페이지)
#    "A동 → B동 몇 분 걸려요?" 답으로 그 사람의 걷는 속도를 거꾸로 계산한다.
# ---------------------------------------------------------------
def speed_from_answer(distance_m, minutes, detour=DETOUR):
    """직선거리(m)와 실제로 걸린 시간(분) → 걷는 속도(km/h).
    walk_minutes 의 역계산: 속도 = 직선거리 × 우회계수 ÷ 시간"""
    return distance_m * detour / 1000 / (minutes / 60)


def quiz_pairs(buildings, popular, n=3, min_m=200, max_m=700, rng=None, exclude=(), avoid=()):
    """수업이 많은 건물(popular, 건물번호 목록) 중에서 거리가 min_m~max_m인 건물 쌍 n개.
    너무 가까우면 1~2분 차이로 속도가 크게 흔들리고, 너무 멀면 기억하기 어려워서 범위를 둔다.
    exclude: 이미 낸 쌍 (다시 내지 않음) / avoid: 다른 문제에 이미 쓰인 건물 (겹치지 않게)"""
    import random
    rng = rng or random.Random()
    lookup = building_lookup(buildings)
    cands = [b for b in popular if b in lookup]
    pairs = []
    for i, a in enumerate(cands):
        for b in cands[i + 1:]:
            d = building_distance(lookup, a, b)
            if min_m <= d <= max_m and (a, b) not in exclude and (b, a) not in exclude:
                pairs.append((a, b, round(d)))
    rng.shuffle(pairs)
    chosen, used = [], set(avoid)
    for a, b, d in pairs:              # 같은 건물이 여러 문제에 겹치지 않게
        if a not in used and b not in used:
            chosen.append((a, b, d))
            used.update([a, b])
        if len(chosen) == n:
            break
    return chosen
