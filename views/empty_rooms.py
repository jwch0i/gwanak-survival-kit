"""views/empty_rooms.py - 빈 강의실 찾기

1) 요일·시간·건물로 찾기 (+ 지금 바로 찾기)
2) 내 공강 시간에 직전 수업 건물에서 가까운 빈 강의실 추천
3) 강의실 하나의 주간 사용 현황 격자
"""

import datetime as dt

import pandas as pd
import pydeck as pdk
import streamlit as st

import data
import route

sessions = st.session_state["sessions"]
buildings = st.session_state["buildings"]
timetable = st.session_state["timetable"]
speed = st.session_state.get("walk_speed", 4.5)

KST = dt.timezone(dt.timedelta(hours=9))     # 배포 서버 시간대와 상관없이 한국 시간 사용
names = dict(zip(buildings["건물번호"], buildings["이름"]))


def building_key(b):
    """'43-1' → (43, 1) : 건물번호를 숫자 순서로 정렬하기 위한 키"""
    main, _, sub = str(b).partition("-")
    return (int(main) if main.isdigit() else 9999, int(sub) if sub.isdigit() else 0)


def building_label(b):
    return f"{b}동 {names[b]}" if b in names else f"{b}동"


def show_room_usage(room):
    """강의실 하나의 요일×시간 사용 현황"""
    slots = data.room_schedule(sessions, room)
    st.markdown(f"#### 📊 {room} 주간 사용 현황 ({len(slots)}칸)")
    if not slots:
        st.info("이 강의실은 수강편람에 정규 수업이 없어요.")
        return
    grid = data.week_grid(slots, "교과목명")
    st.dataframe(data.style_grid(grid), width="stretch", height=35 * (len(grid) + 1) + 3)


def pick_room(table, key):
    """결과 표를 보여주고, 사용자가 고른 강의실 이름을 돌려준다."""
    picked = st.dataframe(table, hide_index=True, width="stretch",
                          on_select="rerun", selection_mode="single-row", key=key)
    if picked.selection.rows:
        return table.iloc[picked.selection.rows[0]]["강의실"]
    st.caption("👆 표에서 강의실을 하나 고르면(맨 왼쪽 칸 클릭) 주간 사용 현황이 나와요.")
    return None


st.title("🚪 빈 강의실 찾기")
st.warning("⚠️ 여기서 '빈 강의실'은 **수강편람상 정규 수업이 없는 시간**이라는 뜻일 뿐, 실제로 비어 있다는 "
           "보장은 없어요. 보강·시험·행사·대관으로 사용 중이거나 문이 잠겨 있을 수 있어요.")

tab_time, tab_gap, tab_room = st.tabs(["🔎 시간으로 찾기", "⏱️ 내 공강에 추천", "📊 강의실 사용 현황"])

# ---------------------------------------------------------------
# 1) 요일·시간·건물로 찾기
# ---------------------------------------------------------------
with tab_time:
    all_buildings = sorted(data.room_list(sessions)["건물"].unique(), key=building_key)
    c1, c2, c3, c4 = st.columns([1, 1, 1, 3])
    day = c1.selectbox("요일", data.DAYS)
    start = c2.time_input("부터", dt.time(12, 0), step=dt.timedelta(minutes=15))
    end = c3.time_input("까지", dt.time(13, 0), step=dt.timedelta(minutes=15))
    picked_b = c4.multiselect("건물 (비우면 전체)", all_buildings, format_func=building_label)

    b1, b2, _ = st.columns([1, 1, 3])
    if b1.button("🔎 검색", type="primary", width="stretch"):
        st.session_state["room_query"] = (day, start.hour * 60 + start.minute,
                                          end.hour * 60 + end.minute, picked_b, "검색")
    if b2.button("⚡ 지금 바로 찾기", width="stretch",
                 help="한국 시간 기준 지금부터 1시간 동안 비어 있는 강의실"):
        now = dt.datetime.now(KST)
        now_min = now.hour * 60 + now.minute // 5 * 5
        weekday = "월화수목금토일"[now.weekday()]
        st.session_state["room_query"] = (weekday, now_min, now_min + 60, picked_b, "지금")

    query = st.session_state.get("room_query")
    if query:
        q_day, q_start, q_end, q_b, mode = query
        title = f"{q_day}요일 {data.to_hhmm(q_start)}~{data.to_hhmm(q_end)}"
        if mode == "지금":
            title = "지금(" + title + ")"
        if q_end <= q_start:
            st.error("'까지' 시각이 '부터' 시각보다 늦어야 해요.")
        elif q_day == "일":
            st.info("일요일에는 정규 수업이 없어요. 다만 일요일엔 건물 자체가 닫혀 있을 수 있어요.")
        else:
            if q_start < 8 * 60 or q_start >= 22 * 60:
                st.info("이른 아침·늦은 밤에는 수업이 거의 없지만 건물 출입이 제한될 수 있어요.")
            free = data.free_rooms(sessions, q_day, q_start, q_end, q_b or None)
            st.markdown(f"#### {title} · 빈 강의실 **{len(free)}개**")
            if free.empty:
                st.warning("조건에 맞는 빈 강의실이 없어요. 시간을 줄이거나 다른 건물을 골라 보세요.")
            else:
                free["건물 이름"] = free["건물"].map(lambda b: names.get(b, "(좌표 없음)"))
                free["_k"] = free["건물"].map(building_key)
                free = free.sort_values(["_k", "호실"]).drop(columns=["_k"])
                by_b = free.groupby("건물", sort=False).size()
                st.caption(" · ".join(f"{b}동 {n}개" for b, n in by_b.head(15).items())
                           + (" …" if len(by_b) > 15 else ""))
                room = pick_room(free[["강의실", "건물 이름", "다음 수업"]].reset_index(drop=True), "free_table")
                if room:
                    show_room_usage(room)

# ---------------------------------------------------------------
# 2) 내 공강 시간 추천
# ---------------------------------------------------------------
with tab_gap:
    gaps = route.free_gaps(timetable, min_gap=30)
    if not timetable:
        st.info("내 시간표가 비어 있어요. 시간표를 입력하면 공강 시간을 자동으로 찾아 줘요.")
        c1, c2 = st.columns(2)
        if c1.button("🧪 예시 시간표 불러오기", type="primary", width="stretch"):
            st.session_state["timetable"] = data.demo_timetable(sessions)
            st.rerun()
        c2.page_link("views/timetable.py", label="📅 내 시간표로 가기")
    elif not gaps:
        st.info("30분 이상인 공강이 없어요. (같은 날 두 수업 사이가 30분 이상 비어야 공강으로 봐요)")
    else:
        gap_i = st.selectbox(
            f"내 공강 시간 ({len(gaps)}개)", range(len(gaps)),
            format_func=lambda i: (f"{gaps[i]['요일']}요일 {data.to_hhmm(gaps[i]['시작'])}~"
                                   f"{data.to_hhmm(gaps[i]['종료'])} "
                                   f"({gaps[i]['종료'] - gaps[i]['시작']}분, 직전: {gaps[i]['직전 수업']})"))
        g = gaps[gap_i]
        origin = g["직전 건물"]
        if origin not in names:
            st.warning(f"직전 수업 건물({origin or '강의실 미정'})의 좌표가 없어 거리순으로 정렬할 수 없어요.")
        else:
            free = data.free_rooms(sessions, g["요일"], g["시작"], g["종료"])
            near = route.sort_by_distance(free, buildings, origin, speed)
            st.markdown(f"#### {building_label(origin)}에서 가까운 빈 강의실")
            top = near.head(30)
            room = pick_room(top[["강의실", "건물 이름", "거리(m)", "도보(분)", "다음 수업"]], "gap_table")

            # 지도: 출발 건물(빨강) + 빈 강의실이 있는 가까운 건물(초록)
            lookup = route.building_lookup(buildings)
            near_b = top.groupby("건물").agg(빈강의실=("강의실", "count")).reset_index()
            near_b["lat"] = near_b["건물"].map(lambda b: lookup[b][0])
            near_b["lon"] = near_b["건물"].map(lambda b: lookup[b][1])
            near_b["tip"] = near_b["건물"].map(building_label) + "<br>빈 강의실 " + near_b["빈강의실"].astype(str) + "개"
            near_b["label"] = near_b["건물"]          # pydeck 글자 레이어는 한글 불가 → 번호만
            o = pd.DataFrame([{"lat": lookup[origin][0], "lon": lookup[origin][1],
                               "tip": "출발: " + building_label(origin), "label": origin}])
            st.pydeck_chart(pdk.Deck(
                layers=[
                    pdk.Layer("ScatterplotLayer", near_b, get_position=["lon", "lat"],
                              get_fill_color=[46, 160, 67], get_radius=12, pickable=True),
                    pdk.Layer("ScatterplotLayer", o, get_position=["lon", "lat"],
                              get_fill_color=[220, 50, 50], get_radius=16, pickable=True),
                    pdk.Layer("TextLayer", pd.concat([near_b, o]), get_position=["lon", "lat"],
                              get_text="label", get_size=13, get_pixel_offset=[0, -16]),
                ],
                initial_view_state=pdk.ViewState(latitude=lookup[origin][0],
                                                 longitude=lookup[origin][1], zoom=16),
                map_provider="carto", map_style="light", tooltip={"html": "{tip}"},
            ), height=380)
            st.caption("🔴 직전 수업 건물 · 🟢 빈 강의실이 있는 가까운 건물 (숫자는 건물번호, 마우스를 올리면 빈 강의실 수)")
            if room:
                show_room_usage(room)

# ---------------------------------------------------------------
# 3) 강의실 하나 골라서 사용 현황 보기
# ---------------------------------------------------------------
with tab_room:
    rooms = data.room_list(sessions)
    c1, c2 = st.columns(2)
    b = c1.selectbox("건물", sorted(rooms["건물"].unique(), key=building_key),
                     format_func=building_label, key="usage_building")
    r = c2.selectbox("강의실", rooms[rooms["건물"] == b]["강의실"].tolist(), key="usage_room")
    if r:
        show_room_usage(r)
