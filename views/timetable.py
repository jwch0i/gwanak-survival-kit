"""views/timetable.py - 내 시간표: 강좌 검색/직접 입력으로 추가, 요일×시간 격자 표시"""

import datetime as dt

import streamlit as st

import data

sessions = st.session_state["sessions"]
courses = st.session_state["courses"]
buildings = st.session_state["buildings"]
timetable = st.session_state["timetable"]   # 수업 칸 dict 목록 (session_state에 유지)

st.title("📅 내 시간표")

# 화면을 새로 그려도(st.rerun) 알림이 사라지지 않도록 session_state에 모아 두었다가 보여준다
for kind, msg in st.session_state.pop("flash", []):
    getattr(st, kind)(msg)


def flash(kind, msg):
    st.session_state.setdefault("flash", []).append((kind, msg))


def add_slots(slots, name, status=""):
    """시간표에 수업 칸을 추가. 겹치면 추가하지 않고 이유를 알려준다."""
    if not slots:
        flash("warning", f"'{name}'은(는) 수강편람에 수업시간이 없어서 시간표에 넣을 수 없어요.")
        return False
    if any(s["course_id"] == slots[0]["course_id"] for s in timetable):
        flash("info", f"'{name}'은(는) 이미 시간표에 있어요.")
        return False
    conflicts = data.find_conflicts(timetable, slots)
    if conflicts:
        new, old = conflicts[0]
        flash("error", f"'{name}'이(가) 이미 있는 '{old['교과목명']}'과(와) {new['요일']}요일 "
                       f"{data.to_hhmm(old['시작'])}~{data.to_hhmm(old['종료'])}에 겹쳐서 추가하지 않았어요.")
        return False
    timetable.extend(slots)
    flash("success", f"'{name}'을(를) 시간표에 추가했어요.")
    if status == "폐강대상":
        flash("warning", f"'{name}'은(는) 수강편람에 '폐강대상'으로 표시된 강좌예요. 실제로 열리는지 확인하세요.")
    if not any(s["건물"] for s in slots):
        flash("info", f"'{name}'은(는) 강의실이 정해지지 않아(온라인·미배정) 동선 계산에서 빠져요.")
    elif any(s["캠퍼스"] not in (None, "관악") for s in slots if "캠퍼스" in s):
        flash("info", f"'{name}'은(는) 관악캠퍼스 밖 수업이 있어 그 칸은 동선 계산에서 빠져요.")
    return True


tab_search, tab_manual = st.tabs(["🔍 강좌 검색으로 추가", "✏️ 직접 입력"])

# ---------------------------------------------------------------
# 1) 강좌 검색
# ---------------------------------------------------------------
with tab_search:
    keyword = st.text_input("강좌명 또는 교수명", placeholder="예: 컴퓨팅 탐색, 미적분학, 홍길동")
    if keyword:
        found = data.search_courses(courses, keyword)
        if found.empty:
            st.warning("검색 결과가 없어요. 띄어쓰기를 빼거나 더 짧게 검색해 보세요.")
        else:
            st.caption(f"{len(found)}개 강좌 · 표에서 추가할 강좌를 선택(맨 왼쪽 칸 클릭)한 뒤 아래 버튼을 누르세요.")
            shown = found.head(200).reset_index(drop=True)
            picked = st.dataframe(
                shown.drop(columns=["course_id"]), hide_index=True, width="stretch",
                on_select="rerun", selection_mode="multi-row", key="search_table")
            rows = picked.selection.rows
            if st.button(f"➕ 선택한 {len(rows)}개 강좌 시간표에 추가", disabled=not rows, type="primary"):
                for i in rows:
                    c = shown.iloc[i]
                    add_slots(data.course_slots(sessions, c["course_id"]), c["교과목명"], c["개설상태"])
                st.rerun()

# ---------------------------------------------------------------
# 2) 직접 입력 (수강편람에 없는 수업, 스터디, 알바 등)
# ---------------------------------------------------------------
with tab_manual:
    b_labels = {r.건물번호: f"{r.건물번호}동 {r.이름}" for r in buildings.itertuples()}
    with st.form("manual", clear_on_submit=True):
        c1, c2 = st.columns(2)
        name = c1.text_input("수업 이름", placeholder="예: 영어 스터디")
        day = c2.selectbox("요일", data.DAYS)
        c3, c4 = st.columns(2)
        start = c3.time_input("시작", dt.time(9, 30), step=dt.timedelta(minutes=15))
        end = c4.time_input("종료", dt.time(10, 45), step=dt.timedelta(minutes=15))
        c5, c6 = st.columns(2)
        bld = c5.selectbox("건물", list(b_labels), format_func=lambda b: b_labels[b])
        room = c6.text_input("호실 (선택)", placeholder="예: 104")
        if st.form_submit_button("➕ 추가", type="primary"):
            s_min, e_min = start.hour * 60 + start.minute, end.hour * 60 + end.minute
            if not name.strip():
                st.error("수업 이름을 입력하세요.")
            elif e_min <= s_min:
                st.error("종료 시각이 시작 시각보다 늦어야 해요.")
            else:
                slot = {"course_id": f"직접입력-{name}-{day}-{s_min}", "교과목명": name.strip(),
                        "교수": "", "요일": day, "시작": s_min, "종료": e_min, "건물": bld,
                        "호실": room.strip(), "강의실": f"{bld}-{room.strip()}" if room.strip() else f"{bld}동"}
                add_slots([slot], name)
                st.rerun()

# ---------------------------------------------------------------
# 3) 시간표 파일로 저장 / 불러오기 (새로고침해도 다시 쓸 수 있게)
# ---------------------------------------------------------------
with st.expander("💾 시간표 파일로 저장 · 불러오기"):
    st.caption("새로고침하거나 창을 닫으면 시간표가 사라져요. 파일로 저장해 두었다가 다음에 불러오세요.")
    c1, c2 = st.columns(2)
    c1.download_button("⬇️ 내 시간표 저장 (CSV)", data.timetable_to_csv(timetable),
                       file_name="내_시간표.csv", mime="text/csv",
                       disabled=not timetable, width="stretch")
    loaded = c2.file_uploader("저장한 시간표 CSV 불러오기", type=["csv"], label_visibility="collapsed")
    if loaded is not None and loaded.file_id != st.session_state.get("tt_upload_id"):
        st.session_state["tt_upload_id"] = loaded.file_id     # 같은 파일을 반복 처리하지 않도록
        try:
            slots = data.timetable_from_csv(loaded.getvalue())
            st.session_state["timetable"] = slots
            flash("success", f"시간표를 불러왔어요. ({len({x['course_id'] for x in slots})}과목)")
            pairs = [(a, b) for i, a in enumerate(slots) for b in slots[i + 1:]
                     if a["요일"] == b["요일"] and a["시작"] < b["종료"] and b["시작"] < a["종료"]]
            if pairs:
                flash("warning", f"불러온 시간표에 시간이 겹치는 수업이 있어요: "
                                 f"{pairs[0][0]['교과목명']} / {pairs[0][1]['교과목명']}")
        except ValueError as e:
            flash("error", str(e))
        st.rerun()

st.divider()

# ---------------------------------------------------------------
# 4) 시간표 격자
# ---------------------------------------------------------------
if not timetable:
    st.info("아직 시간표가 비어 있어요. 위에서 강좌를 검색해 추가하거나, 예시 시간표로 먼저 체험해 보세요.")
    if st.button("🧪 예시 시간표 불러오기", type="primary"):
        st.session_state["timetable"] = data.demo_timetable(sessions)
        flash("success", "예시 시간표를 불러왔어요. 🚶 동선 체커와 🚪 빈 강의실 찾기에서 결과를 확인해 보세요.")
        st.rerun()
    st.stop()

label_slots = [dict(s, 표시=f"{s['교과목명']} ({s['강의실'] or '강의실 미정'})") for s in timetable]
grid = data.week_grid(label_slots, "표시")
st.dataframe(data.style_grid(grid), width="stretch", height=35 * (len(grid) + 1) + 3)

no_room = sorted({s["교과목명"] for s in timetable if not s["건물"]})
if no_room:
    st.caption("ℹ️ 강의실이 정해지지 않은 수업(동선 계산에서 빠짐): " + ", ".join(no_room))

# ---------------------------------------------------------------
# 5) 과목 삭제
# ---------------------------------------------------------------
names = {s["course_id"]: s["교과목명"] for s in timetable}
c1, c2 = st.columns([3, 1])
to_remove = c1.multiselect("삭제할 과목", list(names), format_func=lambda c: names[c])
if c1.button("🗑️ 선택한 과목 삭제", disabled=not to_remove):
    st.session_state["timetable"] = [s for s in timetable if s["course_id"] not in to_remove]
    st.rerun()
if c2.button("시간표 전체 비우기"):
    st.session_state["timetable"] = []
    st.rerun()
