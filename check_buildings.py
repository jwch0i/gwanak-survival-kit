"""check_buildings.py - 건물 좌표 검수 페이지 (준비용, 배포 앱에는 포함하지 않음)

    streamlit run check_buildings.py

fetch_buildings.py 가 만든 buildings_draft.csv 중에서
'확인' 또는 '못 찾음' 인 건물만 하나씩 보여준다.
버튼을 누르거나 지도를 클릭할 때마다 buildings.csv 가 바로 저장된다.
"""

import json
import os
import re
import urllib.parse

import folium
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

BASE = os.path.dirname(os.path.abspath(__file__))
DRAFT = os.path.join(BASE, "buildings_draft.csv")
FINAL = os.path.join(BASE, "buildings.csv")
OSM_CACHE = os.path.join(BASE, "osm_cache.json")
CAMPUS_CENTER = [37.4600, 126.9520]

st.set_page_config(page_title="건물 좌표 검수", layout="wide")


# ---------------------------------------------------------------
# 파일 읽기 / 저장
# ---------------------------------------------------------------
def load_draft():
    df = pd.read_csv(DRAFT, dtype={"건물번호": str})
    for col in ["이름", "구역", "출처", "확인필요", "메모"]:
        if col not in df.columns:
            df[col] = ""
        df[col] = df[col].fillna("").astype(str)
    return df


def save(df):
    """작업 상태는 draft에, 앱에서 쓸 결과는 buildings.csv에 저장"""
    df.to_csv(DRAFT, index=False, encoding="utf-8-sig")
    ok = df[df["위도"].notna() & (df["확인필요"] != "제외")]
    ok[["건물번호", "이름", "위도", "경도", "구역"]].to_csv(FINAL, index=False, encoding="utf-8-sig")


def osm_candidate(number):
    """osm_cache.json 에서 이름에 'number동'이 들어간 건물 (없으면 None)"""
    if not os.path.exists(OSM_CACHE):
        return None
    pattern = rf"(?<![\d-]){re.escape(number)}\s*동"
    for name, lat, lon in json.load(open(OSM_CACHE, encoding="utf-8")):
        if re.search(pattern, name):
            return name, lat, lon
    return None


if not os.path.exists(DRAFT):
    st.error("buildings_draft.csv 가 없습니다. 먼저 `python fetch_buildings.py` 를 실행하세요.")
    st.stop()

df = load_draft()
todo = df[df["확인필요"].isin(["확인", "못 찾음"])].sort_values("수업칸수", ascending=False)

st.title("🗺️ 건물 좌표 검수")
st.progress(1 - len(todo) / len(df), text=f"남은 건물 {len(todo)}개 / 전체 {len(df)}개")

# ---------------------------------------------------------------
# 다 끝났을 때
# ---------------------------------------------------------------
if todo.empty:
    save(df)
    st.success(f"끝났어요! buildings.csv 에 {len(pd.read_csv(FINAL))}개 건물이 저장됐습니다. "
               "이제 이 창을 닫고 Claude에게 '저장했어'라고 말하면 돼요.")
    m = folium.Map(location=CAMPUS_CENTER, zoom_start=16)
    for r in df[df["위도"].notna() & (df["확인필요"] != "제외")].itertuples():
        folium.Marker([r.위도, r.경도], tooltip=f"{r.건물번호}동 {r.이름}").add_to(m)
    st_folium(m, height=550, width="100%", returned_objects=[])
    st.stop()

# ---------------------------------------------------------------
# 지금 확인할 건물 하나
# ---------------------------------------------------------------
row = todo.iloc[0]
idx = todo.index[0]
number = row["건물번호"]
has_xy = pd.notna(row["위도"])
osm = osm_candidate(number)

st.header(f"{number}동  (이 건물 수업 {row['수업칸수']}칸)")
kakao_link = "https://map.kakao.com/?q=" + urllib.parse.quote(f"서울대학교 {number}동")
if has_xy:
    st.write(f"자동으로 찾은 위치: **🔵 {row['이름']}**  — 확인이 필요한 이유: {row['메모'] or '학교 건물로 분류되지 않음'}")
else:
    st.write("자동으로 위치를 찾지 못했어요.")
if osm:
    st.write(f"OpenStreetMap 위치: **🟢 {osm[0]}**")
st.markdown(f"👉 어디인지 모르겠으면 [카카오맵에서 '서울대학교 {number}동' 검색]({kakao_link}) 해서 위치를 보고 오세요.")

left, right = st.columns([3, 1])

with left:
    st.caption("지도에서 건물을 **클릭**하면 빨간 핀이 찍혀요. 회색 점은 이미 확정된 다른 건물이에요.")
    center = [row["위도"], row["경도"]] if has_xy else (list(osm[1:]) if osm else CAMPUS_CENTER)
    m = folium.Map(location=center, zoom_start=17)
    # 참고용: 이미 확정된 건물들
    for r in df[df["위도"].notna() & (df["확인필요"] == "")].itertuples():
        folium.CircleMarker([r.위도, r.경도], radius=4, color="gray", fill=True,
                            tooltip=f"{r.건물번호}동 {r.이름}").add_to(m)
    if has_xy:
        folium.Marker([row["위도"], row["경도"]], tooltip=f"자동: {row['이름']}",
                      icon=folium.Icon(color="blue")).add_to(m)
    if osm:
        folium.Marker([osm[1], osm[2]], tooltip=f"OSM: {osm[0]}",
                      icon=folium.Icon(color="green")).add_to(m)
    clicked = st.session_state.get(f"click_{number}")
    if clicked:
        folium.Marker(clicked, tooltip="내가 클릭한 위치", icon=folium.Icon(color="red")).add_to(m)
    out = st_folium(m, height=520, width="100%", key=f"map_{number}",
                    returned_objects=["last_clicked"])
    if out and out.get("last_clicked"):
        new_click = [out["last_clicked"]["lat"], out["last_clicked"]["lng"]]
        if new_click != clicked:
            st.session_state[f"click_{number}"] = new_click
            st.rerun()

with right:
    st.subheader("어떻게 할까요?")

    def finish(lat, lon, name, source):
        df.loc[idx, ["위도", "경도"]] = [round(lat, 6), round(lon, 6)]
        df.loc[idx, ["이름", "출처", "확인필요"]] = [name, source, ""]
        save(df)
        st.rerun()

    if has_xy and st.button("🔵 파란 핀이 맞아요", width="stretch", type="primary"):
        finish(row["위도"], row["경도"], row["이름"], row["출처"])

    if osm and st.button("🟢 초록 핀이 맞아요", width="stretch"):
        finish(osm[1], osm[2], osm[0], "OSM")

    clicked = st.session_state.get(f"click_{number}")
    if st.button("🔴 빨간 핀(클릭한 곳)으로 할게요", width="stretch", disabled=not clicked):
        finish(clicked[0], clicked[1], row["이름"] or f"{number}동", "직접입력")
    if not clicked:
        st.caption("빨간 핀 버튼은 지도를 클릭하면 켜져요.")

    st.divider()
    if st.button("⏭️ 모르겠어요 (이 건물은 빼기)", width="stretch"):
        df.loc[idx, "확인필요"] = "제외"
        df.loc[idx, ["위도", "경도"]] = [None, None]
        save(df)
        st.rerun()
    st.caption("빼면 이 건물의 수업은 동선 계산에서 '위치 정보 없음'으로 나와요.")
