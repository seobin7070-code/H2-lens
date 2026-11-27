import pandas as pd
import streamlit as st
from charts import plot_7types_scatter, plot_feasible_zone, plot_tornado
from engine import (
    CHPS_REF_PRICE,
    GRID_EF_INFO,
    HYDROGEN_PRESETS,
    LHV_KWH_PER_KG,
    calc_carbon_fc,
    calc_electrolyzer_cost,
    calc_fuel_cell_economics,
    calc_payback,
    calc_transition_gap,
    reverse_h2_price_for_lcoe,
    run_electrolyzer_sensitivity,
    run_fc_sensitivity,
)

st.set_page_config(page_title="H₂-Lens | 수소 전환 의사결정 플랫폼", layout="wide")
st.title("H₂-Lens: 수소 경제성·탄소배출 통합 의사결정 플랫폼")
st.caption(
    f"결정론적 엔진(LHV={LHV_KWH_PER_KG} kWh/kg) 기반 · 계통 배출계수 {GRID_EF_INFO['value']} {GRID_EF_INFO['unit']}"
    f"({GRID_EF_INFO['year']}년, {GRID_EF_INFO['published']} {GRID_EF_INFO['source']} 공표)"
)

if "h2_type" not in st.session_state:
    st.session_state.h2_type = "부생수소 (울산 석화공정)"
if "show_transition" not in st.session_state:
    st.session_state.show_transition = False

with st.sidebar:
    st.header("1. 사용자 모드 & 기본 입력")
    mode = st.radio("분석 목적 (모드)", ["연구자 모드", "기업 모드"])
    h2_keys = list(HYDROGEN_PRESETS.keys())
    h2_type = st.selectbox("수소 생산 방식 (8종)", h2_keys, index=h2_keys.index(st.session_state.h2_type))
    st.session_state.h2_type = h2_type
    preset = HYDROGEN_PRESETS[h2_type]

    p_h2_input = st.number_input("수소 도입가격 (원/kg)", min_value=0.0, value=float(preset["default_price"]), step=500.0)
    st.caption(f"도입가 상태: {preset['price_status']}")
    c_trans = st.number_input("운송·저장비 (원/kg)", min_value=0.0, value=500.0, step=100.0)
    eta_pct = st.slider("연료전지 LHV 효율 (%)", min_value=0.0, max_value=80.0, value=55.0, step=1.0)
    eta_fc = eta_pct / 100.0

    use_grid = st.checkbox(f"국내 계통전력 배출계수({GRID_EF_INFO['value']}) 적용", value=bool(preset["uses_grid"]))
    ef_prod = st.number_input("생산 배출계수 (kgCO₂/kgH₂)", min_value=0.0, value=float(preset["ef_prod"]), step=0.5)
    st.caption(f"배출계수 상태: {preset['ef_status']}")

    st.divider()
    st.subheader("2. 수전해(그린·핑크·옐로우) 연동 설정")
    link_electrolyzer = st.checkbox("그린·핑크·옐로우 도입가에 Tab 4 수전해 LCOH 적용", value=False)
    e_price = st.number_input("수전해 전력단가 (원/kWh)", min_value=0.0, value=100.0, step=10.0)
    e_kwh = st.number_input("수전해 전력소비량 (kWh/kg, 가정)", min_value=33.33, value=55.0, step=1.0)
    e_cap_kw = st.number_input("수전해 설비용량 (kW)", min_value=10.0, value=1000.0, step=100.0)
    e_util = st.slider("수전해 가동률 (%)", min_value=5.0, max_value=100.0, value=70.0, step=5.0) / 100.0
    e_capex = st.number_input("수전해 CAPEX (원)", min_value=0.0, value=2_000_000_000.0, step=100_000_000.0)
    e_om = st.number_input("수전해 연간 고정 O&M (원/년)", min_value=0.0, value=60_000_000.0, step=10_000_000.0)
    e_disc = st.number_input("수전해 할인율 (%)", min_value=0.0, max_value=20.0, value=5.0, step=0.5) / 100.0
    e_life = st.number_input("수전해 설비 수명 (년)", min_value=1.0, max_value=30.0, value=15.0, step=1.0)

    fc_capacity_kw, annual_kg_input = None, None
    capex_fc, om_rate_fc, discount_rate, lifetime_yr, utilization = 0.0, 0.0, 0.05, 15.0, 1.0
    if mode == "연구자 모드":
        annual_kg_input = st.number_input("연간 수소 사용량 (kg/년)", min_value=0.0, value=100_000.0, step=10_000.0)
    else:
        st.divider()
        st.subheader("3. 기업 모드 설비(kW)·투자비 입력")
        fc_capacity_kw = st.number_input("연료전지 설비용량 (kW)", min_value=0.0, value=1000.0, step=100.0)
        utilization = st.slider("연료전지 가동률 (%)", min_value=0.0, max_value=100.0, value=80.0, step=5.0) / 100.0
        invest_on = st.checkbox("설비 투자비(CAPEX)·O&M 반영", value=True)
        if invest_on:
            capex_fc = st.number_input("연료전지 CAPEX (원)", min_value=0.0, value=1_500_000_000.0, step=100_000_000.0)
            om_rate_fc = st.number_input("연간 O&M 비율 (CAPEX 대비 %)", min_value=0.0, max_value=20.0, value=3.0, step=0.5) / 100.0
            discount_rate = st.number_input("할인율 (%)", min_value=0.0, max_value=20.0, value=5.0, step=0.5) / 100.0
            lifetime_yr = st.number_input("설비 수명 (년)", min_value=1.0, max_value=30.0, value=15.0, step=1.0)

el_res = calc_electrolyzer_cost(e_price, e_kwh, e_cap_kw, e_util, e_capex, e_om, e_disc, e_life)
if not el_res["valid"]:
    st.error(el_res["message"])
    st.stop()

p_h2_effective = el_res["total_per_kg"] if (link_electrolyzer and preset["is_electrolytic"]) else p_h2_input
fc_res = calc_fuel_cell_economics(
    p_h2_effective, c_trans, eta_fc,
    annual_usage_kg=annual_kg_input, fc_capacity_kw=fc_capacity_kw,
    utilization=utilization, capex_fc=capex_fc, om_rate_fc=om_rate_fc,
    discount_rate=discount_rate, lifetime_years=lifetime_yr,
)
if not fc_res["valid"]:
    st.error(fc_res["message"])
    st.stop()

co2_res = calc_carbon_fc(ef_prod, fc_res["effective_usage_kg"], eta_fc, uses_grid=use_grid, elec_kwh_per_kg=e_kwh, ef_grid=GRID_EF_INFO["value"])
if not co2_res["valid"]:
    st.error(co2_res["message"])
    st.stop()

c1, c2, c3, c4 = st.columns(4)
c1.metric("연료비 발전단가", f"{fc_res['fuel_lcoe']:,.1f} 원/kWh")
if mode == "기업 모드" and capex_fc > 0:
    c2.metric("설비·O&M 포함 발전단가", f"{fc_res['total_lcoe']:,.1f} 원/kWh")
else:
    c2.metric("연간 발전량", f"{fc_res['annual_gen_kwh']/1000:,.1f} MWh")
c3.metric("발전량당 탄소배출", f"{co2_res['co2_per_kwh']:.3f} kgCO₂/kWh")
cert_txt = "충족" if co2_res["clean_h2_certified"] else "미달"
c4.metric("청정수소 기준(≤4kgCO₂e/kg)", f"{cert_txt} (입력 배출계수 기준)")

if st.session_state.show_transition:
    base_p = HYDROGEN_PRESETS["부생수소 (울산 석화공정)"]
    green_p = HYDROGEN_PRESETS["그린 (재생에너지 수전해)"]
    g_price = el_res["total_per_kg"] if link_electrolyzer else green_p["default_price"]
    gap = calc_transition_gap(base_p["default_price"], base_p["ef_prod"], g_price, green_p["ef_prod"], c_trans, eta_fc, fc_res["effective_usage_kg"])
    if gap["valid"]:
        st.info(
            f"[가정 시나리오] 울산 부생수소 → 그린수소 전환 시: "
            f"연간 연료비 +{gap['cost_increase_yr']/1e8:,.2f}억 원 | "
            f"연간 탄소 저감 {gap['co2_reduction_ton']:,.1f} tCO₂ | "
            f"저감 1톤당 추가비용(MAC) {gap['mac_per_ton']:,.0f} 원/tCO₂"
        )

tab1, tab2, tab3, tab4 = st.tabs(["1. 수소 8종 통합 비교", "2. 민감도 분석 (토네이도)", "3. 목표 단가 역산 · 2D 영역 · 회수기간", "4. 수전해 원가 시뮬레이터"])

with tab1:
    st.subheader(f"[{mode}] 동일 연료전지(효율 {eta_pct:.0f}%) 기준 8종 비교 (선택 방식 사용자 입력 반영)")
    comp_rows = []
    for name, info in HYDROGEN_PRESETS.items():
        if name == h2_type:
            row_price, row_ef, row_grid = p_h2_effective, ef_prod, use_grid
            p_stat = "계산값 (수전해 LCOH 연동)" if (link_electrolyzer and info["is_electrolytic"]) else "사용자 입력"
            e_stat = "사용자 입력"
        elif link_electrolyzer and info["is_electrolytic"]:
            row_price, row_ef, row_grid = el_res["total_per_kg"], info["ef_prod"], info["uses_grid"]
            p_stat, e_stat = "계산값 (수전해 LCOH 연동)", info["ef_status"]
        else:
            row_price, row_ef, row_grid = info["default_price"], info["ef_prod"], info["uses_grid"]
            p_stat, e_stat = info["price_status"], info["ef_status"]

        r_fc = calc_fuel_cell_economics(row_price, c_trans, eta_fc, annual_usage_kg=annual_kg_input, fc_capacity_kw=fc_capacity_kw, utilization=utilization, capex_fc=capex_fc, om_rate_fc=om_rate_fc, discount_rate=discount_rate, lifetime_years=lifetime_yr)
        r_co2 = calc_carbon_fc(row_ef, r_fc["effective_usage_kg"], eta_fc, uses_grid=row_grid, elec_kwh_per_kg=e_kwh, ef_grid=GRID_EF_INFO["value"])
        row = {
            "수소 종류": name,
            "도입가(원/kg)": f"{row_price:,.0f}",
            "가격 상태": p_stat,
            "발전단가(원/kWh)": round(r_fc["fuel_lcoe"], 1),
            "배출계수(kgCO2/kg)": round(r_co2["ef_per_kg"], 2),
            "탄소배출(kgCO2/kWh)": round(r_co2["co2_per_kwh"], 3),
            "배출계수 상태": e_stat,
            "청정기준(≤4kg)": "충족" if r_co2["clean_h2_certified"] else "미달",
            "청정인증_bool": r_co2["clean_h2_certified"],
        }
        if mode == "기업 모드" and capex_fc > 0:
            row["설비포함 단가(원/kWh)"] = round(r_fc["total_lcoe"], 1)
        comp_rows.append(row)

    df_comp = pd.DataFrame(comp_rows)
    y_col = "설비포함 단가(원/kWh)" if (mode == "기업 모드" and capex_fc > 0) else "발전단가(원/kWh)"
    st.plotly_chart(plot_7types_scatter(df_comp, y_col=y_col), width="stretch")
    st.dataframe(df_comp.drop(columns=["청정인증_bool"]), width="stretch", hide_index=True)

with tab2:
    col_l, col_r = st.columns(2)
    with col_l:
        st.subheader("연료전지 발전단가 민감도 (±20%)")
        df_fc_sens = run_fc_sensitivity(p_h2_effective, c_trans, eta_fc, annual_usage_kg=annual_kg_input, fc_capacity_kw=fc_capacity_kw, utilization=utilization, capex_fc=capex_fc, om_rate_fc=om_rate_fc, discount_rate=discount_rate, lifetime_years=lifetime_yr)
        st.plotly_chart(plot_tornado(df_fc_sens, "연료전지 총 발전단가 민감도 (원/kWh)", "원/kWh"), width="stretch")
        st.dataframe(df_fc_sens.round(1), width="stretch", hide_index=True)
    with col_r:
        st.subheader("수전해 수소원가(LCOH₂) 민감도 (±20%)")
        df_el_sens = run_electrolyzer_sensitivity(e_price, e_kwh, e_cap_kw, e_util, e_capex, e_om, e_disc, e_life)
        st.plotly_chart(plot_tornado(df_el_sens, "수전해 생산원가 민감도 (원/kg)", "원/kg"), width="stretch")
        st.dataframe(df_el_sens.round(0), width="stretch", hide_index=True)

with tab3:
    st.subheader("목표 발전단가 역산 및 2차원 실현가능 영역")
    target_lcoe = st.number_input("목표 발전단가 (원/kWh)", min_value=50.0, value=300.0, step=20.0)
    rev = reverse_h2_price_for_lcoe(target_lcoe, c_trans, eta_fc)
    st.success(rev["message"]) if rev["achievable"] else st.warning(rev["message"])
    st.plotly_chart(plot_feasible_zone(c_trans, target_lcoe, p_h2_effective, eta_fc), width="stretch")

    if mode == "기업 모드" and capex_fc > 0:
        st.divider()
        st.subheader("기업 투자 회수기간 분석 (할인율·수명·O&M 반영)")
        alt_power_price = st.number_input(f"비교 기준 전력단가 (원/kWh) — 기본값: {CHPS_REF_PRICE['status']}", min_value=0.0, value=float(CHPS_REF_PRICE["mid"]), step=10.0)
        pb = calc_payback(capex_fc, alt_power_price, fc_res["fuel_lcoe"], fc_res["annual_gen_kwh"], fc_res["annual_om_cost"], discount_rate, lifetime_yr)
        if not pb["valid"]:
            st.warning(f"연간 순현금흐름이 {pb['annual_net_cf']/1e8:,.2f}억 원/년으로 0 이하이므로 투자비 회수가 불가합니다.")
        else:
            disc_txt = f"{pb['discounted_payback']:.1f}년" if pb["discounted_payback"] is not None else "수명 내 회수 불가"
            st.info(f"연간 순절감액(O&M 차감 후): {pb['annual_net_cf']/1e8:,.2f}억 원/년 | 단순 회수기간: {pb['simple_payback']:.1f}년 | 할인 회수기간: {disc_txt}")
            if pb["exceeds_life"]:
                st.warning(f"회수기간이 설비 수명({lifetime_yr:.0f}년)을 초과하므로 경제성이 부족합니다.")

with tab4:
    st.subheader("수전해 수소 생산원가(LCOH₂) 결과")
    m1, m2, m3 = st.columns(3)
    m1.metric("수전해 수소 생산원가", f"{el_res['total_per_kg']:,.0f} 원/kg")
    m2.metric("연간 수소 생산량", f"{el_res['annual_prod_kg']/1000:,.1f} 톤/년")
    m3.metric("전력비 / 고정비 비중", f"{el_res['power_per_kg']:,.0f} / {el_res['fixed_per_kg']:,.0f} 원")
    st.caption("사이드바 '그린·핑크·옐로우 도입가에 Tab 4 수전해 LCOH 적용'을 켜면 위 원가가 Tab 1~3에 즉시 반영됩니다.")

st.caption("※ 활용 단계(연료전지 발전) 자체의 직접 CO₂ 배출은 제외되며, 전과정(LCA) 평가는 확장 범위입니다.")