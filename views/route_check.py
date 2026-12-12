"""views/route_check.py - 동선 체커: 연강 사이 건물 이동이 쉬는 시간 안에 가능한지"""

import pandas as pd
import pydeck as pdk
import streamlit as st

import data
import route

buildings = st.session_state["buildings"]
timetable = st.session_state["timetable"]
speed = st.session_state.get("walk_speed", 4.5)

st.title("🚶 동선 체커")
st.caption(f"걷는 속도 {speed:.1f}km/h 기준 (⚙️ 걷는 속도 설정에서 변경) · "
           f"판정: 🟢 여유(쉬는 시간이 {route.SPARE_MIN}분 이상 남음) / 🟡 빠듯(0~{route.SPARE_MIN}분 남음) / 🔴 불가능(모자람)")

if not timetable:
    st.info("시간표가 비어 있어요. 먼저 내 시간표에 수업을 추가하거나, 예시 시간표로 체험해 보세요.")
    c1, c2 = st.columns(2)
    if c1.button("🧪 예시 시간표 불러오기", type="primary", width="stretch"):
        st.session_state["timetable"] = data.demo_timetable(st.session_state["sessions"])
        st.rerun()
    c2.page_link("views/timetable.py", label="📅 내 시간표로 가기")
    st.stop()

trans = route.transitions(timetable, buildings, speed)
if trans.empty:
    st.info("같은 날 이어지는 수업이 없어서 확인할 이동이 없어요. (하루에 수업이 2개 이상인 날만 계산해요)")
    st.stop()

# ---------------------------------------------------------------
# 1) 요약
# ---------------------------------------------------------------
counts = trans["판정"].value_counts()
cols = st.columns(4)
for col, status in zip(cols, ["여유", "빠듯", "불가능", "시간 겹침"]):
    col.metric(f"{route.STATUS_EMOJI[status]} {status}", f"{counts.get(status, 0)}번")

worst = trans[trans["판정"] == "불가능"]
for _, r in worst.iterrows():
    gap, dist, walk = r["쉬는 시간(분)"], r["거리(m)"], r["도보(분)"]
    need_kmh = dist * route.DETOUR / 1000 / (gap / 60) if gap > 0 else float("inf")
    # 수업 이름의 '~'(예: ~10:45) 두 개가 마크다운 취소선으로 읽히지 않도록 '\~'로 바꾼다
    route_text = f"{r['출발 수업']} → {r['도착 수업']}".replace("~", "\\~")
    st.error(f"**{r['요일']}요일 {route_text}**: "
             f"{r['출발 건물']}동 → {r['도착 건물']}동 {dist:.0f}m, 걸어서 약 {walk:.0f}분인데 "
             f"쉬는 시간은 {gap}분이에요. 제시간에 가려면 시속 {need_kmh:.1f}km로 가야 해요 🏃")
if (trans["판정"] == "시간 겹침").any():
    st.warning("시간이 겹치는 수업이 있어요. 내 시간표에서 확인해 주세요.")
if (trans["판정"] == "위치 모름").any():
    st.caption("⚪ 위치 모름: 건물 좌표가 없거나 강의실이 정해지지 않은 수업이 있어 계산하지 못한 이동이에요.")

# ---------------------------------------------------------------
# 2) 요일 선택 → 표 + 지도
# ---------------------------------------------------------------
days = [d for d in route.DAYS if d in set(trans["요일"])]
day = st.segmented_control("요일", days, default=days[0], key="route_day") or days[0]
today = trans[trans["요일"] == day].copy()
names = dict(zip(buildings["건물번호"], buildings["이름"]))

table = pd.DataFrame({
    "판정": today["판정"].map(lambda s: f"{route.STATUS_EMOJI[s]} {s}"),
    "출발 수업": today["출발 수업"],
    "도착 수업": today["도착 수업"],
    "이동": [f"{a}동 → {b}동" if a and b else "-" for a, b in zip(today["출발 건물"], today["도착 건물"])],
    "쉬는 시간(분)": today["쉬는 시간(분)"],
    "거리(m)": today["거리(m)"],
    "도보(분)": today["도보(분)"],
})
st.dataframe(table, hide_index=True, width="stretch")

# 지도: 그날 수업 건물(점) + 이동 경로(판정 색 선)
day_slots = sorted([s for s in timetable if s["요일"] == day], key=lambda s: s["시작"])
lookup = route.building_lookup(buildings)
points = pd.DataFrame([
    {"건물": s["건물"], "lat": lookup[s["건물"]][0], "lon": lookup[s["건물"]][1],
     "이름": names.get(s["건물"], ""), "순서": i + 1, "수업": s["교과목명"]}
    for i, s in enumerate(day_slots) if route.gwanak_building(s) in lookup
])
lines = today.dropna(subset=["from_lat", "to_lat"]).copy()
lines["color"] = lines["판정"].map(route.STATUS_COLOR)
lines["tip"] = (lines["출발 건물"] + "동 → " + lines["도착 건물"] + "동<br>"
                + lines["판정"] + " (도보 " + lines["도보(분)"].astype(str)
                + "분 / 쉬는 시간 " + lines["쉬는 시간(분)"].astype(str) + "분)")

if points.empty:
    st.info("이 요일 수업 건물의 좌표가 없어 지도를 그릴 수 없어요.")
else:
    # pydeck 글자 레이어는 한글을 못 그려서 라벨은 "순서:건물번호" (예: 1:26)
    points["label"] = points["순서"].astype(str) + ":" + points["건물"]
    points["tip"] = (points["순서"].astype(str) + "번째 수업 · " + points["건물"] + "동 "
                     + points["이름"] + "<br>" + points["수업"])
    layers = [
        pdk.Layer("LineLayer", lines, get_source_position=["from_lon", "from_lat"],
                  get_target_position=["to_lon", "to_lat"], get_color="color",
                  get_width=6, pickable=True),
        pdk.Layer("ScatterplotLayer", points, get_position=["lon", "lat"],
                  get_fill_color=[30, 60, 160], get_radius=14, pickable=True),
        pdk.Layer("TextLayer", points, get_position=["lon", "lat"], get_text="label",
                  get_size=14, get_color=[20, 20, 20], get_pixel_offset=[0, -18]),
    ]
    view = pdk.ViewState(latitude=points["lat"].mean(), longitude=points["lon"].mean(), zoom=15.5)
    st.pydeck_chart(pdk.Deck(
        layers=layers, initial_view_state=view, map_provider="carto", map_style="light",
        tooltip={"html": "{tip}"},
    ))
    st.caption("라벨 '1:26' = 그날 1번째 수업, 26동 · 선 색: 🟢 여유 · 🟡 빠듯 · 🔴 불가능 · 점에 마우스를 올리면 수업 이름이 보여요")

st.caption("ℹ️ 도보 시간은 직선거리 × 1.4로 추정한 값이라 언덕·계단·엘리베이터 대기는 반영되지 않아요.")
