"""app.py - 관악 생존 키트 (Streamlit 시작 파일)

    streamlit run app.py

- 데이터를 한 번 읽어 캐싱하고(st.cache_data), 모든 페이지가 같이 쓴다.
- 사이드바에서 새 학기 수강편람 엑셀을 올리면 그 데이터로 바뀐다.
- st.navigation 으로 페이지 4개 + 설정 페이지를 연결한다 (views/ 폴더).
- 걷는 속도는 session_state["walk_speed"]에 두고 설정 페이지에서 바꾼다.
"""

import os

import streamlit as st

import data

BASE = os.path.dirname(os.path.abspath(__file__))
COURSE_FILE = os.path.join(BASE, "강좌검색.xls")
BUILDING_FILE = os.path.join(BASE, "buildings.csv")

st.set_page_config(page_title="관악 생존 키트", page_icon="🎒", layout="wide")


# ---------------------------------------------------------------
# 데이터 읽기 (캐싱: 같은 파일이면 엑셀을 다시 읽지 않고 저장된 결과를 재사용)
#   course_source: 기본 파일 경로(str) 또는 업로드한 엑셀 내용(bytes)
# ---------------------------------------------------------------
@st.cache_data(show_spinner="수강편람을 읽는 중...", max_entries=3)
def load_data(course_source, building_path):
    raw = data.load_courses(course_source)
    sessions, report = data.build_sessions(raw)
    report["학기"] = raw.attrs.get("학기", "학기 정보 없음")
    courses = data.course_table(raw)
    buildings = data.load_buildings(building_path)
    missing = data.missing_buildings(sessions, buildings)
    return sessions, courses, buildings, report, missing


if "timetable" not in st.session_state:          # 내 시간표: 수업 칸 dict 목록
    st.session_state["timetable"] = []
if "walk_speed" not in st.session_state:         # 걷는 속도(km/h): 설정 페이지에서 바꿈
    st.session_state["walk_speed"] = 4.5

# ---------------------------------------------------------------
# 사이드바: 수강편람 업데이트 (새 학기 엑셀 업로드)
#   업로드 처리를 데이터 읽기보다 먼저 해야 바뀐 데이터로 페이지를 그린다.
# ---------------------------------------------------------------
with st.sidebar.expander("📤 수강편람 업데이트"):
    st.caption("sugang.snu.ac.kr → 강좌검색 → 조건 없이 전체 검색 → 엑셀 저장한 파일을 올리세요.")
    upload = st.file_uploader("수강편람 엑셀", type=["xls", "xlsx"], label_visibility="collapsed")
    if upload is not None and upload.file_id != st.session_state.get("upload_id"):
        st.session_state["upload_id"] = upload.file_id      # 같은 파일을 반복 처리하지 않도록
        try:
            new = load_data(upload.getvalue(), BUILDING_FILE)
            st.session_state["course_source"] = upload.getvalue()
            st.session_state["timetable"] = []              # 학기가 바뀌면 이전 시간표는 비운다
            st.session_state["upload_msg"] = ("success", f"{new[3]['학기']} 수강편람으로 바꿨어요. "
                                              f"(강좌 {new[3]['전체 강좌']:,}개, 시간표는 초기화)")
        except ValueError as e:
            st.session_state["upload_msg"] = ("error", str(e))
        st.rerun()
    if "upload_msg" in st.session_state:
        kind, msg = st.session_state.pop("upload_msg")
        getattr(st, kind)(msg)
    if "course_source" in st.session_state and st.button("기본 데이터(2026-2)로 되돌리기"):
        del st.session_state["course_source"]
        st.session_state["timetable"] = []
        st.rerun()

source = st.session_state.get("course_source", COURSE_FILE)
sessions, courses, buildings, report, missing = load_data(source, BUILDING_FILE)
st.session_state["sessions"] = sessions
st.session_state["courses"] = courses
st.session_state["buildings"] = buildings
st.session_state["report"] = report

# ---------------------------------------------------------------
# 페이지 연결
# ---------------------------------------------------------------
pages = {
    "메뉴": [
        st.Page("views/home.py", title="홈", icon="🏠", default=True),
        st.Page("views/timetable.py", title="내 시간표", icon="📅"),
        st.Page("views/route_check.py", title="동선 체커", icon="🚶"),
        st.Page("views/empty_rooms.py", title="빈 강의실 찾기", icon="🚪"),
    ],
    "설정": [
        st.Page("views/settings.py", title="걷는 속도 설정", icon="⚙️"),
    ],
}
pg = st.navigation(pages)

# ---------------------------------------------------------------
# 사이드바: 설정, 데이터 정보 (모든 페이지 공통)
# ---------------------------------------------------------------
with st.sidebar:
    st.markdown(f"### 🚶 걷는 속도 {st.session_state['walk_speed']:.1f} km/h")
    st.page_link("views/settings.py", label="내 속도 찾기 / 바꾸기", icon="⚙️")
    st.divider()
    n_courses = len({s["course_id"] for s in st.session_state["timetable"]})
    st.markdown(f"### 📅 내 시간표\n{n_courses}과목 · {len(st.session_state['timetable'])}칸")
    st.divider()
    origin = "업로드한 파일" if "course_source" in st.session_state else "기본 데이터"
    st.caption(f"📂 {report['학기']} 수강편람 ({origin})")
    if not missing.empty:
        st.caption(f"📍 좌표가 없는 건물 {len(missing)}개(수업 {missing['수업 칸 수'].sum()}칸)는 "
                   "동선·거리 계산에서 빠져요.")

pg.run()
