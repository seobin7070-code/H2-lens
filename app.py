import pandas as pd
import streamlit as st
from engine import (
    HYDROGEN_PRESETS,
    calc_carbon_fc,
    calc_electrolyzer_cost,
    calc_fuel_cell_economics,
    reverse_h2_price_for_lcoe,
    run_fc_sensitivity,
)
from charts import plot_7types_scatter, plot_feasible_zone, plot_tornado

st.set_page_config(page_title="H₂-Lens | 수소 전환 의사결정 플랫폼", layout="wide")
st.title("H₂-Lens: 수소 경제성·탄소배출 통합 의사결정 플랫폼")
st.caption("계산은 결정론적 엔진(LHV=33.33 kWh/kg)이 수행하며, 미확인·가정 수치는 상태를 명확히 구분해 표시합니다.")

# --- 사이드바: 명세서 4절 필수 입력 6개 + 조건부 입력 ---
with st.sidebar:
    st.header("1. 사용자 모드 & 기본 입력")
    mode = st.radio("분석 목적 (모드)", ["연구자 모드", "기업 모드"])
    h2_type = st.selectbox("수소 생산 방식 (7종)", list(HYDROGEN_PRESETS.keys()), index=1)
    preset = HYDROGEN_PRESETS[h2_type]

    p_h2 = st.number_input("수소 도입가격 (원/kg)", min_value=0.0, value=float(preset["default_price"]), step=500.0)
    st.caption(f"도입가 기본값 상태: {preset['price_status']}")

    c_trans = st.number_input("운송·저장비 (원/kg)", min_value=0.0, value=500.0, step=100.0)
    annual_kg = st.number_input("연간 수소 사용량 (kg/년)", min_value=0.0, value=100_000.0, step=10_000.0)
    eta_pct = st.slider("연료전지 LHV 효율 (%)", min_value=0.0, max_value=80.0, value=55.0, step=1.0)
    eta_fc = eta_pct / 100.0

    use_grid = False
    if "옐로우" in h2_type:
        use_grid = st.checkbox("국내 계통전력 배출계수(0.4173) 직접 적용", value=True)
    ef_prod = st.number_input("생산 배출계수 (kgCO₂/kgH₂)", min_value=0.0, value=float(preset["ef_prod"]), step=0.5)
    st.caption(f"배출계수 상태: {preset['ef_status']}")

    # 조건부 입력 (기업 모드 투자비 분석)
    capex_fc, discount_rate, lifetime_yr, utilization = 0.0, 0.05, 15.0, 1.0
    if mode == "기업 모드":
        st.divider()
        invest_on = st.checkbox("설비 투자비(CAPEX) 반영 분석", value=True)
        if invest_on:
            capex_fc = st.number_input("연료전지 투자비 (원)", min_value=0.0, value=1_500_000_000.0, step=100_000_000.0)
            discount_rate = st.number_input("할인율 (%)", min_value=0.0, max_value=20.0, value=5.0, step=0.5) / 100.0
            lifetime_yr = st.number_input("설비 수명 (년)", min_value=1.0, max_value=30.0, value=15.0, step=1.0)
            utilization = st.slider("설비 가동률 (%)", min_value=0.0, max_value=100.0, value=80.0, step=5.0) / 100.0

# 핵심 계산 실행
fc_res = calc_fuel_cell_economics(p_h2, c_trans, eta_fc, annual_kg, capex_fc, discount_rate, lifetime_yr, utilization)
co2_res = calc_carbon_fc(ef_prod, annual_kg, eta_fc, use_grid_elec=use_grid)

if not fc_res["valid"] or not co2_res["valid"]:
    st.error(fc_res.get("message") or co2_res.get("message"))
    st.stop()

# 상단 KPI
c1, c2, c3, c4 = st.columns(4)
c1.metric("연료비 발전단가", f"{fc_res['fuel_lcoe']:,.1f} 원/kWh")
if mode == "기업 모드" and capex_fc > 0:
    c2.metric("설비비 포함 발전단가", f"{fc_res['total_lcoe']:,.1f} 원/kWh")
else:
    c2.metric("연간 발전량", f"{fc_res['annual_gen_kwh']/1000:,.1f} MWh")
c3.metric("발전량당 탄소배출", f"{co2_res['co2_per_kwh']:.3f} kgCO₂/kWh")
c4.metric("청정수소 기준(≤4kg)", "충족" if co2_res["clean_h2_certified"] else "미달")

# 4개 기능 탭
tab1, tab2, tab3, tab4 = st.tabs([
    "1. 7종 수소 통합 비교",
    "2. 민감도 분석",
    "3. 목표 단가 역산 · 2D 영역",
    "4. 수전해 원가 시뮬레이터",
])

with tab1:
    st.subheader(f"[{mode}] 동일 연료전지(효율 {eta_pct:.0f}%) 기준 7종 수소 비교")
    comp_rows = []
    for name, info in HYDROGEN_PRESETS.items():
        r_fc = calc_fuel_cell_economics(info["default_price"], c_trans, eta_fc, annual_kg, capex_fc, discount_rate, lifetime_yr, utilization)
        r_co2 = calc_carbon_fc(info["ef_prod"], annual_kg, eta_fc, use_grid_elec=("옐로우" in name))
        row = {
            "수소 종류": name,
            "도입가 가정(원/kg)": f"{info['default_price']:,.0f}",
            "발전단가(원/kWh)": round(r_fc["fuel_lcoe"], 1),
            "배출계수(kgCO2/kg)": round(r_co2["ef_per_kg"], 2),
            "탄소배출(kgCO2/kWh)": round(r_co2["co2_per_kwh"], 3),
            "청정인증": "충족" if r_co2["clean_h2_certified"] else "미달",
            "데이터 상태": info["ef_status"],
        }
        if mode == "기업 모드" and capex_fc > 0:
            row["설비포함 단가(원/kWh)"] = round(r_fc["total_lcoe"], 1)
        comp_rows.append(row)
    df_comp = pd.DataFrame(comp_rows)
    df_comp["청정인증_bool"] = [r["청정인증"] == "충족" for r in comp_rows]
    st.plotly_chart(plot_7types_scatter(df_comp.assign(청정인증=df_comp["청정인증_bool"])), use_container_width=True)
    st.dataframe(df_comp.drop(columns=["청정인증_bool"]), use_container_width=True, hide_index=True)

with tab2:
    st.subheader("주요 변수 ±20% 변동 시 발전단가 민감도")
    df_sens = run_fc_sensitivity(p_h2, c_trans, eta_fc, annual_kg)
    st.plotly_chart(plot_tornado(df_sens), use_container_width=True)
    st.dataframe(df_sens[["변수", "하한 발전단가", "기준 발전단가", "상한 발전단가", "변동폭"]].round(1), use_container_width=True)

with tab3:
    st.subheader("목표 발전단가 역산 및 2차원 실현가능 영역")
    target_lcoe = st.number_input("목표 발전단가 (원/kWh)", min_value=50.0, value=300.0, step=20.0)
    rev = reverse_h2_price_for_lcoe(target_lcoe, c_trans, eta_fc)
    if rev["achievable"]:
        st.success(rev["message"])
    else:
        st.warning(rev["message"])
    st.plotly_chart(plot_feasible_zone(c_trans, target_lcoe, p_h2, eta_fc), use_container_width=True)

    if mode == "기업 모드" and capex_fc > 0:
        st.divider()
        st.subheader("기업 투자 회수기간 간이 계산")
        alt_power_price = st.number_input("비교 기준 전력단가 (예: 기존 발전/매전 단가, 원/kWh)", min_value=0.0, value=500.0, step=20.0)
        annual_saving = (alt_power_price - fc_res["fuel_lcoe"]) * fc_res["annual_gen_kwh"]
        if annual_saving > 0:
            payback = capex_fc / annual_saving
            st.info(f"연간 연료비 기준 차익 약 {annual_saving/1e8:,.2f}억 원/년 → 단순 투자회수기간 약 {payback:.1f}년")
        else:
            st.warning("현재 수소 발전단가가 비교 기준 단가보다 높아 투자회수가 발생하지 않습니다.")

with tab4:
    st.subheader("수전해 수소 생산원가 시뮬레이터 (그린·핑크·옐로우용)")
    col_a, col_b = st.columns(2)
    with col_a:
        e_price = st.number_input("전력단가 (원/kWh)", min_value=0.0, value=100.0, step=10.0)
        e_kwh = st.number_input("수전해 전력소비량 (kWh/kg, 가정값)", min_value=33.3, value=55.0, step=1.0)
    with col_b:
        e_capex = st.number_input("수전해 CAPEX (원)", min_value=0.0, value=2_000_000_000.0, step=100_000_000.0)
        e_om = st.number_input("연간 고정 O&M (원/년)", min_value=0.0, value=60_000_000.0, step=10_000_000.0)
    el_res = calc_electrolyzer_cost(e_price, e_kwh, e_capex, e_om, annual_kg, discount_rate, lifetime_yr)
    if el_res["valid"]:
        st.metric("수전해 수소 생산원가 (LCOH₂)", f"{el_res['total_per_kg']:,.0f} 원/kg",
                  delta=f"전력비 {el_res['power_per_kg']:,.0f}원 + 설비/O&M {el_res['fixed_per_kg']:,.0f}원", delta_color="off")

st.caption("※ 본 시뮬레이터의 연료전지 발전 자체는 CO₂를 직접 배출하지 않으며(활용 단계 직접배출 제외), 전과정(LCA) 평가는 확장 범위입니다.")
