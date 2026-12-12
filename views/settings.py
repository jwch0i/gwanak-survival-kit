"""views/settings.py - 설정: 질문 3개로 내 걷는 속도 맞추기, 직접 조절

자주 가는 건물 두 곳 사이 이동 시간을 물어보고,
  속도 = 직선거리 × 우회계수 1.4 ÷ 답한 시간
을 3번 계산해 평균을 걷는 속도로 쓴다. (도보 시간 계산식을 거꾸로 푼 것)
"""

import math

import pandas as pd
import pydeck as pdk
import streamlit as st

import data
import route

sessions = st.session_state["sessions"]
buildings = st.session_state["buildings"]
names = dict(zip(buildings["건물번호"], buildings["이름"]))
lookup = route.building_lookup(buildings)

N_QUESTIONS = 3
MIN_KMH, MAX_KMH = 2.0, 8.0


def popular_buildings(top=20):
    """수업이 많이 열리는 건물 상위 top개 (학생들이 잘 알 만한 건물)"""
    return data.gwanak_sessions(sessions)["건물"].value_counts().head(top).index.tolist()


def reset_quiz():
    st.session_state["quiz_pairs"] = route.quiz_pairs(buildings, popular_buildings(), n=N_QUESTIONS)
    st.session_state["quiz_answers"] = []


def pair_map(a, b):
    """두 건물을 지도에 출발(빨강)·도착(파랑) 점과 선으로 표시"""
    pts = pd.DataFrame([
        {"lat": lookup[a][0], "lon": lookup[a][1], "label": a, "color": [220, 50, 50],
         "tip": f"출발: {a}동 {names[a]}"},
        {"lat": lookup[b][0], "lon": lookup[b][1], "label": b, "color": [30, 90, 220],
         "tip": f"도착: {b}동 {names[b]}"},
    ])
    line = pd.DataFrame([{"from": [lookup[a][1], lookup[a][0]], "to": [lookup[b][1], lookup[b][0]]}])
    # 두 건물이 화면(세로 약 250px)에 다 들어오도록 거리에 맞춰 확대 정도를 정한다
    #   위도 37.46°에서 확대 z일 때 1px ≈ 124000 / 2^z 미터
    dist = route.building_distance(lookup, a, b)
    zoom = min(16.5, math.log2(124000 * 250 / max(dist, 50)))
    st.pydeck_chart(pdk.Deck(
        layers=[
            pdk.Layer("LineLayer", line, get_source_position="from", get_target_position="to",
                      get_color=[120, 120, 120], get_width=3),
            pdk.Layer("ScatterplotLayer", pts, get_position=["lon", "lat"], get_fill_color="color",
                      get_radius=15, pickable=True),
            pdk.Layer("TextLayer", pts, get_position=["lon", "lat"], get_text="label", get_size=15,
                      get_pixel_offset=[0, -20]),
        ],
        initial_view_state=pdk.ViewState(latitude=pts["lat"].mean(), longitude=pts["lon"].mean(),
                                         zoom=zoom),
        map_provider="carto", map_style="light", tooltip={"html": "{tip}"},
    ), height=360)
    st.caption("🔴 출발 · 🔵 도착 (점 위 숫자는 건물번호)")


st.title("⚙️ 설정")
speed = st.session_state["walk_speed"]
st.metric("🚶 지금 걷는 속도", f"{speed:.1f} km/h",
          help="동선 체커와 빈 강의실 추천의 도보 시간 계산에 쓰여요. 보통 걸음은 4~5km/h예요.")

tab_quiz, tab_manual = st.tabs(["🧭 질문 3개로 내 속도 찾기", "✋ 직접 조절"])

# ---------------------------------------------------------------
# 1) 질문 3개로 속도 찾기
# ---------------------------------------------------------------
with tab_quiz:
    if "quiz_pairs" not in st.session_state:
        reset_quiz()
    pairs = st.session_state["quiz_pairs"]
    answers = st.session_state["quiz_answers"]
    step = len(answers)

    if step < len(pairs):
        a, b, dist = pairs[step]
        st.progress(step / N_QUESTIONS, text=f"질문 {step + 1} / {N_QUESTIONS}")
        st.markdown(f"### {a}동 {names[a]} → {b}동 {names[b]}")
        st.write("평소 걸음으로 **이 두 건물 사이를 이동하는 데 얼마나 걸리나요?** "
                 "(강의실에서 나와서 다음 건물 입구까지 기준)")
        pair_map(a, b)
        minutes = st.number_input("걸리는 시간 (분)", min_value=0.5, max_value=60.0, step=0.5,
                                  value=None, placeholder="예: 7", key=f"quiz_input_{a}_{b}")
        c1, c2 = st.columns(2)
        if c1.button("다음 ▶", type="primary", disabled=minutes is None, width="stretch"):
            answers.append(minutes)
            st.rerun()
        if c2.button("🔄 잘 모르는 건물이에요 (다른 문제)", width="stretch"):
            used = {(p[0], p[1]) for p in pairs}
            others = {x for i, p in enumerate(pairs) if i != step for x in p[:2]}
            new = route.quiz_pairs(buildings, popular_buildings(), n=1, exclude=used, avoid=others)
            if new:
                pairs[step] = new[0]
            else:
                st.warning("더 낼 수 있는 문제가 없어요.")
            st.rerun()
        if step > 0:
            st.caption("지금까지 답: " + ", ".join(f"{m:g}분" for m in answers))

    else:
        # 결과: 문제마다 속도를 계산하고 평균
        rows = []
        for (a, b, dist), m in zip(pairs, answers):
            rows.append({"구간": f"{a}동 → {b}동", "직선거리(m)": dist,
                         "실제 걷는 거리(m, ×1.4)": round(dist * route.DETOUR),
                         "내 답(분)": m, "계산된 속도(km/h)": round(route.speed_from_answer(dist, m), 1)})
        result = pd.DataFrame(rows)
        avg = result["계산된 속도(km/h)"].mean()
        st.progress(1.0, text="질문 완료!")
        st.dataframe(result, hide_index=True, width="stretch")

        odd = result[(result["계산된 속도(km/h)"] < MIN_KMH) | (result["계산된 속도(km/h)"] > MAX_KMH)]
        if not odd.empty:
            st.warning(f"{', '.join(odd['구간'])}의 답은 걷는 속도로 보기엔 너무 빠르거나 느려요 "
                       f"({MIN_KMH:g}~{MAX_KMH:g}km/h 밖). 다시 해 보는 것도 좋아요.")
        new_speed = round(min(max(avg, MIN_KMH), MAX_KMH), 1)
        st.success(f"세 답의 평균 속도는 **{avg:.1f} km/h** 예요."
                   + ("" if new_speed == round(avg, 1) else f" (허용 범위에 맞춰 {new_speed} km/h로 조정)"))

        c1, c2 = st.columns(2)
        if c1.button(f"✅ {new_speed} km/h로 설정", type="primary", width="stretch"):
            st.session_state["walk_speed"] = new_speed
            st.toast(f"걷는 속도를 {new_speed} km/h로 바꿨어요.")
            reset_quiz()
            st.rerun()
        if c2.button("🔁 다른 문제로 다시 하기", width="stretch"):
            reset_quiz()
            st.rerun()

    st.caption("계산식: 속도 = 직선거리 × 1.4(우회계수) ÷ 걸린 시간 · 세 문제의 속도를 평균 내요.")

# ---------------------------------------------------------------
# 2) 직접 조절
# ---------------------------------------------------------------
with tab_manual:
    v = st.slider("걷는 속도 (km/h)", MIN_KMH, MAX_KMH, float(speed), 0.1,
                  help="보통 걸음은 4~5km/h, 빠른 걸음은 5.5km/h 이상이에요.")
    if v != speed:
        st.session_state["walk_speed"] = v
        st.rerun()
    # 감 잡기용 예시: 수업 많은 건물 사이 도보 시간
    examples = [("301", "83"), ("26", "1"), ("43-1", "500")]
    for a, b in examples:
        d = route.building_distance(lookup, a, b)
        if d is not None:
            st.caption(f"이 속도면 {a}동 {names[a]} → {b}동 {names[b]}: 약 "
                       f"{route.walk_minutes(d, v):.0f}분")
