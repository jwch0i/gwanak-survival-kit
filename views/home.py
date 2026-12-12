"""views/home.py - 홈: 앱 소개, 기획 배경, 기능 카드, 사용 방법"""

import streamlit as st

import data

sessions = st.session_state["sessions"]
buildings = st.session_state["buildings"]
report = st.session_state["report"]
timetable = st.session_state["timetable"]

# ---------------------------------------------------------------
# 1) 첫 화면: 한 줄 소개 + 바로 시작 버튼
# ---------------------------------------------------------------
st.title("🎒 관악 생존 키트")
st.markdown("##### 시간표 한 번 입력으로, 연강 동선 확인부터 공강 때 쉴 강의실 찾기까지")

c1, c2, _ = st.columns([1.3, 1.3, 2])
if c1.button("🧪 예시 시간표로 바로 체험", type="primary", width="stretch",
             help="2026-2 교양 과목 7개로 만든 시간표를 넣고 동선 체커로 이동해요."):
    st.session_state["timetable"] = data.demo_timetable(sessions)
    st.switch_page("views/route_check.py")
if c2.button("📅 내 시간표 만들기", width="stretch"):
    st.switch_page("views/timetable.py")
if timetable:
    st.caption(f"✅ 지금 시간표에 {len({s['course_id'] for s in timetable})}과목이 들어 있어요.")

st.write("")

# ---------------------------------------------------------------
# 2) 기능 카드 3개
# ---------------------------------------------------------------
FEATURES = [
    ("📅", "내 시간표", "강좌명·교수명으로 검색해 담거나 직접 입력해요. 시간이 겹치면 바로 알려 주고, "
                     "파일로 저장해 두었다가 다시 불러올 수 있어요.", "views/timetable.py"),
    ("🚶", "동선 체커", "연강마다 건물 간 도보 시간을 계산해 쉬는 시간 안에 갈 수 있는지 "
                     "🟢여유 · 🟡빠듯 · 🔴불가능으로 판정하고 지도에 경로를 그려요.", "views/route_check.py"),
    ("🚪", "빈 강의실 찾기", "원하는 시간이나 '지금' 비어 있는 강의실, 내 공강 시간에 직전 수업 건물에서 "
                        "가까운 강의실을 찾고 강의실별 주간 사용 현황을 보여 줘요.", "views/empty_rooms.py"),
]
cols = st.columns(3)
for col, (icon, title, desc, page) in zip(cols, FEATURES):
    with col.container(border=True):
        st.markdown(f"#### {icon} {title}")
        st.write(desc)
        st.page_link(page, label=f"{title} 열기 →")

# ---------------------------------------------------------------
# 3) 사용 방법 3단계
# ---------------------------------------------------------------
st.markdown("### 📖 이렇게 써요")
steps = st.columns(3)
steps[0].markdown("**① 시간표 담기**  \n📅 내 시간표에서 듣는 수업을 검색해 추가 (또는 예시 시간표)")
steps[1].markdown("**② 내 걸음 맞추기**  \n⚙️ 걷는 속도 설정에서 질문 3개에 답하면 내 속도로 계산")
steps[2].markdown("**③ 확인하기**  \n🚶 동선 체커로 연강 확인, 🚪 빈 강의실에서 공강 장소 찾기")

st.divider()

# ---------------------------------------------------------------
# 4) 기획 배경 + 데이터 한눈에
# ---------------------------------------------------------------
left, right = st.columns([3, 2])
with left:
    st.markdown("### 💡 왜 만들었나요?")
    st.markdown(
        "관악캠퍼스는 넓고 언덕이 많아서, **301동 수업이 끝나고 15분 뒤 14동 수업**이 있으면 "
        "뛰어도 늦기 쉬워요(직선 1.2km). 수강신청 때는 시간만 보고 짜다 보니 이런 연강을 "
        "개강하고 나서야 알게 되죠. 공강 시간에 과제할 빈 강의실을 찾아 건물을 헤매는 일도 흔하고요.  \n"
        "이 앱은 **수강편람 데이터**와 **건물 좌표**로 두 고민을 한 번에 해결해요.")
with right:
    gwanak = data.gwanak_sessions(sessions)
    with st.container(border=True):
        st.markdown(f"**📊 {report['학기']} 데이터**")
        m1, m2 = st.columns(2)
        m1.metric("강좌", f"{report['전체 강좌']:,}")
        m2.metric("관악 수업 칸", f"{len(gwanak):,}")
        m3, m4 = st.columns(2)
        m3.metric("강의실", f"{gwanak['강의실'].nunique():,}")
        m4.metric("좌표 있는 건물", f"{len(buildings)}")

# ---------------------------------------------------------------
# 5) 주의사항 · 계산 방법 · 출처
# ---------------------------------------------------------------
st.warning("⚠️ 빈 강의실은 **수강편람상 정규 수업이 없는 시간**일 뿐, 실제로 비어 있다는 보장은 없어요. "
           "보강·시험·행사·대관으로 사용 중이거나 문이 잠겨 있을 수 있어요.")

with st.expander("🧮 계산 방법과 데이터 출처"):
    st.markdown("""
- **도보 시간** = 두 건물 좌표 사이 직선거리(하버사인 공식) × 우회계수 1.4 ÷ 걷는 속도
  계단·언덕·엘리베이터 대기는 반영되지 않은 추정치예요.
- **판정**: 쉬는 시간 − 도보 시간이 5분 이상이면 🟢여유, 0~5분이면 🟡빠듯, 모자라면 🔴불가능
- **걷는 속도**: 기본 4.5km/h. 설정에서 '두 건물 사이 몇 분?' 질문 3개에 답하면 위 식을 거꾸로 풀어 평균을 내요.
- **빈 강의실**: 수강편람에 한 번이라도 나온 관악캠퍼스 강의실 중, 고른 시간과 겹치는 수업이 없는 곳
- **공강**: 같은 날 두 수업 사이가 30분 이상 비는 시간

**데이터 출처**
- 서울대학교 수강편람 (sugang.snu.ac.kr 강좌검색, 2026학년도 2학기)
- 건물 좌표: 카카오 로컬 API 검색 결과와 OpenStreetMap(© OpenStreetMap contributors)을 바탕으로 직접 검수
""")
