"""data.py - 수강편람 엑셀 전처리

수강편람(sugang.snu.ac.kr '강좌검색' 엑셀 저장 파일)을 읽어서
수업 한 칸(요일·시간·강의실)을 한 행으로 만든 표(sessions)로 바꾼다.

엑셀 표기 형식 (2026-2학기 파일 기준)
- 수업교시 : "월(10:30~12:20)" 형식, 여러 개면 "/"로 구분
             예) "화(09:30~10:45)/목(09:30~10:45)"
- 강의실   : "동-호" 형식, 수업교시와 같은 개수만큼 "/"로 구분
             예) "26-B101(무선랜제공)/26-B101(무선랜제공)"
             - 앞에 '#'이면 연건캠퍼스, '*'이면 평창캠퍼스
             - "43-1-303"처럼 동 번호가 "43-1"인 건물도 있음
"""

import io
import re

import pandas as pd

# 엑셀의 강의실 컬럼 이름이 길어서 상수로 둔다
ROOM_COL = "강의실(동-호)(#연건, *평창)"
TIME_COL = "수업교시"
DAYS = ["월", "화", "수", "목", "금", "토"]

# "월(10:30~12:20)" 한 칸을 잡아내는 정규식
TIME_PATTERN = re.compile(r"^([월화수목금토일])\((\d{1,2}):(\d{2})~(\d{1,2}):(\d{2})\)$")


# ---------------------------------------------------------------
# 1. 엑셀 읽기
# ---------------------------------------------------------------
def load_courses(file):
    """수강편람 엑셀을 읽어 DataFrame으로 돌려준다.

    file: 파일 경로 또는 엑셀 파일 내용(bytes, 업로드한 파일)
    엑셀 위쪽에 제목·검색조건 줄이 있으므로 '교과구분'이 있는 줄을 찾아 헤더로 쓴다.
    검색조건 줄의 "년도 : 2026학년도, 학기 : 2학기"는 df.attrs["학기"]에 저장한다.
    """
    if isinstance(file, (bytes, bytearray)):
        file = io.BytesIO(file)
    try:
        raw = pd.read_excel(file, header=None, dtype=str)
    except Exception as e:
        raise ValueError(f"엑셀 파일을 읽지 못했어요 ({type(e).__name__}). "
                         "sugang.snu.ac.kr 강좌검색에서 저장한 .xls/.xlsx 파일인지 확인하세요.") from e

    header_row = None
    for i in range(min(20, len(raw))):
        if "교과구분" in raw.iloc[i].astype(str).tolist():
            header_row = i
            break
    if header_row is None:
        raise ValueError("수강편람 형식이 아닙니다: '교과구분' 헤더를 찾지 못했어요.")

    df = raw.iloc[header_row + 1:].copy()
    df.columns = raw.iloc[header_row].tolist()
    df = df.reset_index(drop=True)

    for col in [TIME_COL, ROOM_COL, "교과목명", "주담당교수", "교과목번호", "강좌번호"]:
        if col not in df.columns:
            raise ValueError(f"수강편람 형식이 아닙니다: '{col}' 컬럼이 없어요.")
    df = df[df["교과목명"].notna()].reset_index(drop=True)
    if df.empty:
        raise ValueError("엑셀에 강좌가 하나도 없어요.")

    # 학기 정보: 헤더 위 줄들에서 "2026학년도", "2학기"를 찾는다
    top_text = " ".join(raw.iloc[:header_row, 0].dropna().astype(str))
    year = re.search(r"(\d{4})\s*학년도", top_text)
    term = re.search(r"학기\s*:\s*([^,]+?학기)", top_text)
    df.attrs["학기"] = (f"{year.group(1)}학년도 {term.group(1).strip()}"
                       if year and term else "학기 정보 없음")
    return df


# ---------------------------------------------------------------
# 2. 수업시간 파싱: "월(10:30~12:20)" -> ("월", 630, 740)
#    시각은 자정부터 센 '분'으로 저장한다 (10:30 -> 630). 비교·계산이 쉬움.
# ---------------------------------------------------------------
def parse_time_token(token):
    """수업시간 한 칸을 (요일, 시작분, 종료분)으로. 형식이 다르면 None."""
    m = TIME_PATTERN.match(str(token).strip())
    if m is None:
        return None
    day, h1, m1, h2, m2 = m.groups()
    start = int(h1) * 60 + int(m1)
    end = int(h2) * 60 + int(m2)
    if end <= start:
        return None
    return (day, start, end)


def parse_times(text):
    """수업교시 칸 전체를 [(요일, 시작, 종료), ...]로. 칸 중 하나라도 실패하면 None."""
    if pd.isna(text) or str(text).strip() == "":
        return []
    result = []
    for token in str(text).split("/"):
        parsed = parse_time_token(token)
        if parsed is None:
            return None
        result.append(parsed)
    return result


def to_hhmm(minutes):
    """630 -> '10:30'"""
    return f"{int(minutes) // 60:02d}:{int(minutes) % 60:02d}"


# ---------------------------------------------------------------
# 3. 강의실 파싱: "43-1-303(무선랜제공)" -> ("관악", "43-1", "303")
# ---------------------------------------------------------------
def parse_room_token(token):
    """강의실 한 칸을 dict(campus, building, room)로.

    - 빈 칸이면 None (강의실 미배정, 온라인 수업 등)
    - 형식을 알 수 없으면 building=None 으로 표시
    """
    text = re.sub(r"\(.*?\)", "", str(token)).strip()   # "(무선랜제공)" 같은 메모 제거
    if text == "" or text.lower() == "nan":
        return None

    campus = "관악"
    if text.startswith("#"):
        campus, text = "연건", text[1:]
    elif text.startswith("*"):
        campus, text = "평창", text[1:]

    parts = [p for p in text.split("-") if p != ""]   # "17--108" 같은 오타 대비
    if len(parts) < 2 or not parts[0].isdigit():
        return {"campus": campus, "building": None, "room": text}

    building = parts[0]
    rest = parts[1:]
    # "43-1-303", "140-2-201": 두 번째 조각이 한 자리 숫자면 동 번호의 일부
    if len(rest) >= 2 and rest[0].isdigit() and len(rest[0]) == 1:
        building = f"{building}-{rest[0]}"
        rest = rest[1:]
    room = "-".join(rest)   # "500-D-326" -> 동 500, 호실 "D-326"
    return {"campus": campus, "building": building, "room": room}


# ---------------------------------------------------------------
# 4. 강좌 한 줄 -> 수업 칸 여러 줄 (sessions 표)
# ---------------------------------------------------------------
def build_sessions(df):
    """수강편람 DataFrame을 '수업 한 칸 = 한 행' 표로 바꾼다.

    돌려주는 값: (sessions, report)
    - sessions 컬럼: course_id, 교과목명, 교수, 요일, 시작, 종료, 캠퍼스, 건물, 호실, 강의실, 개설상태
    - report: 파싱 결과 통계 dict
    """
    rows = []
    report = {
        "전체 강좌": len(df),
        "수업시간 없음(빈칸)": 0,
        "수업시간 파싱 실패": 0,
        "시간·강의실 개수 불일치": 0,
        "수업 칸 수": 0,
        "강의실 미배정 칸": 0,
        "강의실 형식 인식 실패 칸": 0,
        "관악 외 캠퍼스 칸": 0,
    }
    failed_examples = []

    for _, row in df.iterrows():
        slots = parse_times(row[TIME_COL])
        if slots is None:
            report["수업시간 파싱 실패"] += 1
            failed_examples.append(("수업시간", row[TIME_COL]))
            continue
        if len(slots) == 0:
            report["수업시간 없음(빈칸)"] += 1
            continue

        room_text = row[ROOM_COL]
        room_tokens = [] if pd.isna(room_text) else str(room_text).split("/")
        if room_tokens and len(room_tokens) != len(slots):
            report["시간·강의실 개수 불일치"] += 1
            failed_examples.append(("개수 불일치", f"{row[TIME_COL]} | {room_text}"))
        # 강의실 칸이 모자라면 빈칸으로 채운다
        room_tokens += [""] * (len(slots) - len(room_tokens))

        course_id = f"{row['교과목번호']}({row['강좌번호']})"
        for (day, start, end), token in zip(slots, room_tokens):
            room = parse_room_token(token)
            report["수업 칸 수"] += 1
            if room is None:
                report["강의실 미배정 칸"] += 1
                room = {"campus": None, "building": None, "room": None}
            elif room["building"] is None:
                report["강의실 형식 인식 실패 칸"] += 1
                failed_examples.append(("강의실", token))
            elif room["campus"] != "관악":
                report["관악 외 캠퍼스 칸"] += 1

            rows.append({
                "course_id": course_id,
                "교과목명": row["교과목명"],
                "교수": row["주담당교수"],
                "요일": day,
                "시작": start,
                "종료": end,
                "캠퍼스": room["campus"],
                "건물": room["building"],
                "호실": room["room"],
                "강의실": (f"{room['building']}-{room['room']}"
                          if room["building"] else None),
                "개설상태": row.get("개설상태"),
            })

    report["실패 예시"] = failed_examples[:20]
    return pd.DataFrame(rows), report


# ---------------------------------------------------------------
# 5. buildings.csv 와 대조
# ---------------------------------------------------------------
def load_buildings(file):
    """buildings.csv (건물번호, 이름, 위도, 경도, 구역) 읽기. 건물번호는 문자열로."""
    b = pd.read_csv(file, dtype={"건물번호": str})
    b["건물번호"] = b["건물번호"].str.strip()
    return b


def missing_buildings(sessions, buildings):
    """수강편람(관악)에는 나오는데 buildings.csv에 없는 건물과 수업 칸 수."""
    gwanak = sessions[(sessions["캠퍼스"] == "관악") & sessions["건물"].notna()]
    counts = gwanak["건물"].value_counts()
    missing = counts[~counts.index.isin(buildings["건물번호"])]
    return missing.rename("수업 칸 수").rename_axis("건물번호").reset_index()


# ---------------------------------------------------------------
# 6. 강좌 검색용 표 (강좌 1개 = 1행)
# ---------------------------------------------------------------
def course_table(df):
    """수강편람에서 검색 화면에 보여줄 열만 골라 강좌 1개 = 1행 표로."""
    t = pd.DataFrame({
        "course_id": df["교과목번호"] + "(" + df["강좌번호"] + ")",
        "교과목명": df["교과목명"],
        "교수": df["주담당교수"].fillna(""),
        "개설학과": df.get("개설학과", pd.Series("", index=df.index)).fillna(
            df.get("개설대학", pd.Series("", index=df.index))).fillna(""),
        "학점": df.get("학점", pd.Series("", index=df.index)),
        "수업교시": df[TIME_COL].fillna(""),
        "강의실": df[ROOM_COL].fillna("").str.replace(r"\(.*?\)", "", regex=True),
        "개설상태": df.get("개설상태", pd.Series("", index=df.index)).fillna(""),
    })
    return t.reset_index(drop=True)


def search_courses(table, keyword):
    """강좌명 또는 교수명에 keyword가 들어간 강좌 (대소문자·띄어쓰기 무시)."""
    key = keyword.replace(" ", "").lower()
    if key == "":
        return table.iloc[0:0]
    name = table["교과목명"].str.replace(" ", "").str.lower()
    prof = table["교수"].str.replace(" ", "").str.lower()
    return table[name.str.contains(key, regex=False) | prof.str.contains(key, regex=False)]


def course_slots(sessions, course_id):
    """강좌 하나의 수업 칸들을 내 시간표에 넣을 dict 목록으로."""
    rows = sessions[sessions["course_id"] == course_id]
    cols = ["course_id", "교과목명", "교수", "요일", "시작", "종료", "캠퍼스", "건물", "호실", "강의실"]
    return rows[cols].to_dict("records")


def find_conflicts(timetable, new_slots):
    """이미 있는 시간표와 겹치는 수업 칸 목록 [(새 칸, 기존 칸), ...]."""
    conflicts = []
    for n in new_slots:
        for old in timetable:
            if (n["요일"] == old["요일"] and n["시작"] < old["종료"]
                    and old["시작"] < n["종료"] and n["course_id"] != old["course_id"]):
                conflicts.append((n, old))
    return conflicts


# ---------------------------------------------------------------
# 7. 빈 강의실
#    강의실 목록 = 수강편람(관악)에 한 번이라도 나온 강의실
#    빈 강의실   = 그 시간과 겹치는 정규 수업이 없는 강의실
# ---------------------------------------------------------------
def gwanak_sessions(sessions):
    return sessions[(sessions["캠퍼스"] == "관악") & sessions["강의실"].notna()]


def room_list(sessions):
    g = gwanak_sessions(sessions)
    return (g[["건물", "호실", "강의실"]].drop_duplicates()
            .sort_values(["건물", "호실"]).reset_index(drop=True))


def free_rooms(sessions, day, start, end, buildings=None):
    """day요일 start~end분 동안 수업이 없는 강의실.
    '다음 수업' 열: 그날 end 이후 그 강의실의 첫 수업 시작 시각 (언제까지 쓸 수 있는지)."""
    g = gwanak_sessions(sessions)
    today = g[g["요일"] == day]
    busy = today[(today["시작"] < end) & (today["종료"] > start)]["강의실"].unique()

    rooms = room_list(sessions)
    if buildings:
        rooms = rooms[rooms["건물"].isin(buildings)]
    free = rooms[~rooms["강의실"].isin(busy)].copy()

    next_start = today[today["시작"] >= end].groupby("강의실")["시작"].min()
    free["다음 수업"] = free["강의실"].map(next_start).map(
        lambda m: to_hhmm(m) if pd.notna(m) else "없음")
    return free.reset_index(drop=True)


def room_schedule(sessions, room):
    """강의실 하나의 주간 수업 목록."""
    g = gwanak_sessions(sessions)
    return g[g["강의실"] == room].to_dict("records")


# ---------------------------------------------------------------
# 8. 요일 × 시간 격자 (시간표·강의실 사용 현황 표시용)
# ---------------------------------------------------------------
def week_grid(slots, label_col="교과목명", step=30, first=9 * 60, last=18 * 60):
    """slots(dict 목록)를 행=시각(step분 간격), 열=요일 인 표로.
    수업이 걸쳐 있는 칸에 label_col 값을 적는다. 수업이 범위를 벗어나면 범위를 넓힌다."""
    if slots:
        first = min(first, min(s["시작"] for s in slots) // 60 * 60)
        last = max(last, -(-max(s["종료"] for s in slots) // 60) * 60)
    times = list(range(first, last, step))
    days = DAYS[:5] + (["토"] if any(s["요일"] == "토" for s in slots) else [])
    grid = pd.DataFrame("", index=[to_hhmm(t) for t in times], columns=days)
    for s in slots:
        for t in times:
            if s["시작"] < t + step and t < s["종료"] and s["요일"] in days:
                grid.loc[to_hhmm(t), s["요일"]] = str(s[label_col])
    return grid


PASTEL = ["#FFD6D6", "#FFE8C2", "#FFF5BA", "#D7F5C8", "#C9EEF5",
          "#D0DCFA", "#E5D4F7", "#F7D4EC", "#E0E0E0", "#D4F0E8"]


def style_grid(grid):
    """같은 수업은 같은 색으로 칠한 pandas Styler."""
    labels = sorted({v for v in grid.to_numpy().ravel() if v})
    color = {lab: PASTEL[i % len(PASTEL)] for i, lab in enumerate(labels)}
    return grid.style.map(
        lambda v: f"background-color: {color[v]}; color: #222;" if v else "")


# ---------------------------------------------------------------
# 9. 예시 시간표 (처음 온 사람이 입력 없이 모든 기능을 체험할 수 있도록)
#    2026-2 교양 과목으로 골랐다: 월·수 301동→14동 '불가능', 14동→6동 '여유', 오후 공강,
#    화·목 14동→43-1동 '빠듯', 금 컴퓨팅 탐색
# ---------------------------------------------------------------
DEMO_COURSES = [
    "F31.202(003)",   # 공학수학 2               월수 09:30 301동
    "C10.101(001)",   # 고대그리스.로마문학의 세계 월수 11:00 14동
    "C10.110(001)",   # 동서양 명작 읽기          월수 12:30 6동
    "C10.156(001)",   # 프랑스명작의 이해         월수 15:30 1동
    "C10.107(001)",   # 도스토예프스키와 톨스토이  화목 14:00 14동
    "C10.106(003)",   # 대중예술의 이해           화목 15:30 43-1동
    "F37.206(001)",   # 컴퓨팅 탐색               금   10:00 26동
]


def demo_timetable(sessions):
    """예시 시간표의 수업 칸 목록. 다른 학기 데이터라 강좌가 없으면 있는 것만."""
    slots = []
    for cid in DEMO_COURSES:
        new = course_slots(sessions, cid)
        if new and not find_conflicts(slots, new):
            slots += new
    return slots


# ---------------------------------------------------------------
# 10. 시간표 파일 저장/불러오기 (CSV)
#     새로고침하면 session_state가 사라지므로 파일로 보관한다.
# ---------------------------------------------------------------
TIMETABLE_COLS = ["course_id", "교과목명", "교수", "요일", "시작", "종료", "캠퍼스", "건물", "호실", "강의실"]


def timetable_to_csv(timetable):
    """시간표 → CSV 문자열 (엑셀에서 열어도 한글이 깨지지 않게 utf-8-sig)."""
    df = pd.DataFrame(timetable).reindex(columns=TIMETABLE_COLS)
    df["시작"] = df["시작"].map(to_hhmm)
    df["종료"] = df["종료"].map(to_hhmm)
    return df.to_csv(index=False).encode("utf-8-sig")


def timetable_from_csv(content):
    """CSV 내용(bytes) → 시간표 수업 칸 목록. 형식이 틀리면 ValueError."""
    try:
        df = pd.read_csv(io.BytesIO(content), dtype=str, encoding="utf-8-sig").fillna("")
    except Exception as e:
        raise ValueError("CSV 파일을 읽지 못했어요.") from e
    need = ["교과목명", "요일", "시작", "종료"]
    missing = [c for c in need if c not in df.columns]
    if missing:
        raise ValueError(f"이 앱에서 저장한 시간표 파일이 아니에요. ({', '.join(missing)} 열이 없음)")

    slots = []
    for i, r in df.iterrows():
        times = []
        for col in ["시작", "종료"]:
            m = re.fullmatch(r"(\d{1,2}):(\d{2})", r[col].strip())
            if not m:
                raise ValueError(f"{i + 2}번째 줄 '{col}' 시각 형식이 틀렸어요: {r[col]!r} (예: 09:30)")
            times.append(int(m.group(1)) * 60 + int(m.group(2)))
        if r["요일"] not in DAYS:
            raise ValueError(f"{i + 2}번째 줄 요일이 틀렸어요: {r['요일']!r}")
        if times[1] <= times[0]:
            raise ValueError(f"{i + 2}번째 줄 종료 시각이 시작보다 빨라요.")
        slot = {c: (r[c] if c in df.columns and r[c] != "" else None) for c in TIMETABLE_COLS}
        slot.update({"요일": r["요일"], "시작": times[0], "종료": times[1]})
        slot["course_id"] = slot["course_id"] or f"불러옴-{r['교과목명']}-{i}"
        slot["교수"] = slot["교수"] or ""
        slot["캠퍼스"] = slot["캠퍼스"] or "관악"
        slots.append(slot)
    return slots
