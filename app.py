import pandas as pd
import streamlit as st
from charts import plot_feasible_zone, plot_tornado, plot_types_scatter
from engine import (
    BYPRODUCT_COG_RANGE,
    BYPRODUCT_NCC_EF,
    ELECTROLYZER_SEC_PRESETS,
    GRID_EF_INFO,
    GWP_AR6,
    HYDROGEN_PRESETS,
    LHV_KWH_PER_KG,
    LHV_MJ_PER_KG,
    POWER_SOURCE_EF_AR5,
    POWER_TECH_PRESETS,
    TRANSPORT_MODES,
    calc_carbon_boundary,
    calc_electrolyzer_cost,
    calc_fuel_cell_economics,
    calc_mass_balance,
    judge_clean_h2_status,
    reverse_allowed_ef,
    reverse_h2_price_for_lcoe,
    run_electrolyzer_sensitivity,
    run_fc_sensitivity,
)

st.set_page_config(page_title="H₂-Lens | 수소 전환 의사결정 플랫폼", layout="wide")
st.title("H₂-Lens: 수소 경제성·탄소배출 통합 의사결정 플랫폼")
st.caption(
    f"LHV {LHV_KWH_PER_KG} kWh/kg ({LHV_MJ_PER_KG} MJ/kg) 고정 · {GWP_AR6['standard']} "
    f"(CH₄ 비화석 {GWP_AR6['CH4_non_fossil']} / 화석 기원 메탄 {GWP_AR6['CH4_fossil']}, N₂O {GWP_AR6['N2O']}) · "
    f"계통 소비단 {GRID_EF_INFO['consumption']} / 발전단 {GRID_EF_INFO['generation']} kgCO₂eq/kWh ({GRID_EF_INFO['year']}년 GIR)"
)

with st.sidebar:
    st.header("1. 사용자 모드 & 배출 경계")
    mode = st.radio("분석 목적 (경제성 범위)", ["연구자 모드 (연료·운송비 기준)", "기업 모드 (설비·O&M 포함)"])
    is_enterprise = mode.startswith("기업")
    boundary_mode = st.radio("탄소배출 산정 경계", ["전과정 모드", "운영 모드"], horizontal=True)

    h2_type = st.selectbox("수소 생산 방식 (9종)", list(HYDROGEN_PRESETS.keys()), index=0)
    preset = HYDROGEN_PRESETS[h2_type]

    supply_origin = st.radio("수소 조달 경로", ["국내 생산", "해외 수입 (참고)"], horizontal=True)
    p_h2_input = st.number_input(f"{supply_origin} 도입가격 (원/kg)", min_value=0.0, value=float(preset["default_price"]), step=500.0)
    st.caption(f"도입가 상태: {preset['price_status']}")

    trans_mode = st.selectbox("운송·저장 방식", list(TRANSPORT_MODES.keys()), index=0)
    t_info = TRANSPORT_MODES[trans_mode]
    c_trans = st.number_input("운송·저장비 (원/kg)", min_value=0.0, value=float(t_info["c_trans"]), step=100.0)
    ef_trans = st.number_input("운송·전환 배출계수 (kgCO₂e/kg)", min_value=0.0, value=float(t_info["ef_trans"]) if boundary_mode == "전과정 모드" else 0.0, step=0.1)

    power_tech = st.selectbox("활용 발전 기술", list(POWER_TECH_PRESETS.keys()), index=0)
    eta_pct = st.slider(f"{power_tech} LHV 효율 (%)", min_value=0.0, max_value=80.0, value=float(POWER_TECH_PRESETS[power_tech]["default_eta"]), step=1.0)
    eta_fc = eta_pct / 100.0

    st.divider()
    st.subheader("2. 전해조 SEC · 전원별 배출계수")
    el_tech = st.selectbox("전해조 기술", list(ELECTROLYZER_SEC_PRESETS.keys()), index=1)
    el_scen = st.selectbox("SEC 기준 (DOE 2024)", list(ELECTROLYZER_SEC_PRESETS[el_tech].keys()), index=0)
    e_kwh = st.number_input("수전해 SEC (kWh/kg)", min_value=33.31, value=float(ELECTROLYZER_SEC_PRESETS[el_tech][el_scen]), step=0.5)

    power_src = st.selectbox("그린·핑크 전원 (IPCC AR5, AR6 미환산)", list(POWER_SOURCE_EF_AR5.keys()), index=1)
    include_power_yellow = st.checkbox("옐로우(계통) 전력배출 포함", value=True)
    e_process_yellow = st.number_input("E_process (부수·직접 공정 배출, 정의 확정 필요, kgCO₂e/kg)", min_value=0.0, value=0.0, step=0.1)
    link_electrolyzer = st.checkbox("그린·핑크·옐로우 도입가에 Tab 4 LCOH 적용", value=False)

    e_price = st.number_input("전력단가 (원/kWh, 사용자 입력 · 공식 요금표 확인 전 보류)", min_value=0.0, value=100.0, step=10.0)
    e_fixed_charge = st.number_input("기본요금 분리 표기 (원/년, 참고)", min_value=0.0, value=0.0, step=1_000_000.0)
    e_cap_kw = st.number_input("수전해 설비용량 (kW)", min_value=10.0, value=1000.0, step=100.0)
    e_util = st.slider("수전해 가동률 (%)", min_value=5.0, max_value=100.0, value=70.0, step=5.0) / 100.0
    e_capex = st.number_input("수전해 CAPEX (원)", min_value=0.0, value=2_000_000_000.0, step=100_000_000.0)
    e_om = st.number_input("수전해 연간 고정 O&M (원/년)", min_value=0.0, value=60_000_000.0, step=10_000_000.0)
    e_disc = st.number_input("수전해 할인율 (%)", min_value=0.0, max_value=20.0, value=5.0, step=0.5) / 100.0
    e_life = st.number_input("수전해 설비 수명 (년)", min_value=1.0, max_value=30.0, value=15.0, step=1.0)

    fc_capacity_kw, annual_kg_input = None, None
    capex_fc, om_rate_fc, discount_rate, lifetime_yr, utilization = 0.0, 0.0, 0.05, 15.0, 1.0
    if not is_enterprise:
        annual_kg_input = st.number_input("연간 수소 사용량 (kg/년)", min_value=0.0, value=100_000.0, step=10_000.0)
    else:
        st.divider()
        st.subheader("3. 기업 모드 발전설비(kW)·투자비")
        fc_capacity_kw = st.number_input("발전 설비용량 (kW)", min_value=0.0, value=1000.0, step=100.0)
        utilization = st.slider("발전 설비 가동률 (%)", min_value=0.0, max_value=100.0, value=80.0, step=5.0) / 100.0
        invest_on = st.checkbox("설비 투자비(CAPEX)·O&M 반영", value=True)
        if invest_on:
            capex_fc = st.number_input("발전 설비 CAPEX (원)", min_value=0.0, value=1_500_000_000.0, step=100_000_000.0)
            om_rate_fc = st.number_input("연간 O&M 비율 (%)", min_value=0.0, max_value=20.0, value=3.0, step=0.5) / 100.0
            discount_rate = st.number_input("할인율 (%)", min_value=0.0, max_value=20.0, value=5.0, step=0.5) / 100.0
            lifetime_yr = st.number_input("설비 수명 (년)", min_value=1.0, max_value=30.0, value=15.0, step=1.0)

el_res = calc_electrolyzer_cost(e_price, e_kwh, e_cap_kw, e_util, e_capex, e_om + e_fixed_charge, e_disc, e_life)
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

src_ef_ar5 = 0.0
e_proc = e_process_yellow if preset["uses_grid"] else 0.0
if "NCC" in h2_type:
    e_proc = BYPRODUCT_NCC_EF["LHV(열량) 할당"]
elif "그린" in h2_type:
    src_ef_ar5 = POWER_SOURCE_EF_AR5[power_src]
elif "핑크" in h2_type:
    src_ef_ar5 = POWER_SOURCE_EF_AR5["원자력 (핑크)"]
elif preset["ef_prod"] is not None:
    e_proc = preset["ef_prod"]

co2_res = calc_carbon_boundary(
    boundary_mode, fc_res["effective_usage_kg"], eta_fc,
    sec_kwh_per_kg=e_kwh, uses_grid=preset["uses_grid"],
    grid_ef=GRID_EF_INFO["consumption"], power_source_ef_ar5=src_ef_ar5,
    e_process=e_proc, e_trans=ef_trans if boundary_mode == "전과정 모드" else 0.0,
    include_power_in_yellow=include_power_yellow,
)
if not co2_res["valid"]:
    st.error(co2_res["message"])
    st.stop()

c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("1kg당 발전량", f"{fc_res['kwh_per_kg']:.2f} kWh/kg")
c2.metric("연료·운송비 발전단가", f"{fc_res['fuel_lcoe']:,.1f} 원/kWh")
c3.metric("설비·O&M 포함 단가" if (is_enterprise and capex_fc > 0) else "연간 발전량", f"{fc_res['total_lcoe']:,.1f} 원/kWh" if (is_enterprise and capex_fc > 0) else f"{fc_res['annual_gen_kwh']/1000:,.1f} MWh")
c4.metric("발전량당 탄소배출", f"{co2_res['co2_per_kwh']:.3f} kgCO₂e/kWh")
c5.metric("청정기준(≤4kgCO₂e/kg)", judge_clean_h2_status(co2_res["ef_per_kg"], h2_type))
st.info(f"배출 경계 적용: {co2_res['note']} | 총 배출계수: {co2_res['ef_per_kg']:.3f} kgCO₂e/kg-H₂")

tab1, tab2, tab3, tab4 = st.tabs(["1. 수소 9종 비교 · 부생할당", "2. 민감도 분석", "3. 목표 역산 · 물질수지", "4. 수전해 원가"])

with tab1:
    st.subheader(f"[{boundary_mode} · {power_tech} {eta_pct:.0f}%] 수소 9종 비교")
    comp_rows = []
    for name, info in HYDROGEN_PRESETS.items():
        r_price = el_res["total_per_kg"] if (link_electrolyzer and info["is_electrolytic"]) else (p_h2_effective if name == h2_type else info["default_price"])
        p_stat = "계산값 (Tab 4 LCOH)" if (link_electrolyzer and info["is_electrolytic"]) else (f"사용자 입력 ({supply_origin})" if name == h2_type else info["price_status"])
        r_fc = calc_fuel_cell_economics(r_price, c_trans, eta_fc, annual_usage_kg=annual_kg_input, fc_capacity_kw=fc_capacity_kw, utilization=utilization, capex_fc=capex_fc, om_rate_fc=om_rate_fc, discount_rate=discount_rate, lifetime_years=lifetime_yr)

        s_ar5, ep = 0.0, e_process_yellow if info["uses_grid"] else 0.0
        if "NCC" in name:
            ep = BYPRODUCT_NCC_EF["LHV(열량) 할당"]
        elif "그린" in name:
            s_ar5 = POWER_SOURCE_EF_AR5[power_src]
        elif "핑크" in name:
            s_ar5 = POWER_SOURCE_EF_AR5["원자력 (핑크)"]
        elif info["ef_prod"] is not None:
            ep = info["ef_prod"]

        r_co2 = calc_carbon_boundary(boundary_mode, r_fc["effective_usage_kg"], eta_fc, sec_kwh_per_kg=e_kwh, uses_grid=info["uses_grid"], grid_ef=GRID_EF_INFO["consumption"], power_source_ef_ar5=s_ar5, e_process=ep, e_trans=ef_trans if boundary_mode == "전과정 모드" else 0.0, include_power_in_yellow=include_power_yellow)
        comp_rows.append({
            "수소 종류": name,
            "도입가(원/kg)": f"{r_price:,.0f}",
            "가격 상태": p_stat,
            "발전단가(원/kWh)": round(r_fc["fuel_lcoe"], 1),
            "배출계수(kgCO2e/kg)": round(r_co2["ef_per_kg"], 3),
            "탄소배출(kgCO2/kWh)": round(r_co2["co2_per_kwh"], 3),
            "배출계수 상태": info["ef_status"],
            "청정기준(≤4kg)": judge_clean_h2_status(r_co2["ef_per_kg"], name),
        })
    df_comp = pd.DataFrame(comp_rows)
    st.plotly_chart(plot_types_scatter(df_comp), width="stretch")
    st.dataframe(df_comp, width="stretch", hide_index=True)

    st.subheader("부생수소(NCC) 할당 방법론 4종 & COG 비교 (명세 확정 전 재검증 필요)")
    ncc_rows = [{"구분": f"NCC ({k})", "배출계수(kgCO2e/kg)": v, "청정기준(≤4) 판정": "충족" if v <= 4.0 else "미충족"} for k, v in BYPRODUCT_NCC_EF.items()]
    ncc_rows.append({"구분": "COG (제철 부생)", "배출계수(kgCO2e/kg)": f"{BYPRODUCT_COG_RANGE[0]}~{BYPRODUCT_COG_RANGE[1]}", "청정기준(≤4) 판정": "경계"})
    st.dataframe(pd.DataFrame(ncc_rows), width="stretch", hide_index=True)

with tab2:
    col_l, col_r = st.columns(2)
    with col_l:
        df_fc_sens = run_fc_sensitivity(p_h2_effective, c_trans, eta_fc, annual_usage_kg=annual_kg_input, fc_capacity_kw=fc_capacity_kw, utilization=utilization, capex_fc=capex_fc, om_rate_fc=om_rate_fc, discount_rate=discount_rate, lifetime_years=lifetime_yr)
        st.plotly_chart(plot_tornado(df_fc_sens, f"{power_tech} 발전단가 민감도 (±20%)", "원/kWh"), width="stretch")
        st.dataframe(df_fc_sens.round(1), width="stretch", hide_index=True)
    with col_r:
        df_el_sens = run_electrolyzer_sensitivity(e_price, e_kwh, e_cap_kw, e_util, e_capex, e_om + e_fixed_charge, e_disc, e_life)
        st.plotly_chart(plot_tornado(df_el_sens, "수전해 LCOH₂ 민감도 (전제: 연간 생산량·전력단가 고정, 전력비만 반영)", "원/kg"), width="stretch")
        st.dataframe(df_el_sens.round(0), width="stretch", hide_index=True)

with tab3:
    col_t1, col_t2 = st.columns(2)
    with col_t1:
        target_lcoe = st.number_input("목표 발전단가 (원/kWh)", min_value=50.0, value=300.0, step=20.0)
        rev = reverse_h2_price_for_lcoe(target_lcoe, c_trans, eta_fc)
        st.success(rev["message"]) if rev["achievable"] else st.warning(rev["message"])
    with col_t2:
        target_co2_kwh = st.number_input("목표 발전 배출량 (kgCO₂e/kWh)", min_value=0.01, value=0.20, step=0.05)
        st.info(f"허용 수소 배출계수: {reverse_allowed_ef(target_co2_kwh, eta_fc):.2f} kgCO₂e/kg-H₂ 이하 (효율 {eta_pct:.0f}% 기준)")

    st.plotly_chart(plot_feasible_zone(c_trans, target_lcoe, p_h2_effective, eta_fc), width="stretch")

    st.divider()
    st.subheader("수소 수량 물질수지 검증 (생산량 + 수입량 + 초기재고 = 사용량 + 손실량 + 최종재고)")
    mb_c1, mb_c2, mb_c3, mb_c4 = st.columns(4)
    imp_kg = mb_c1.number_input("수입량 (kg)", min_value=0.0, value=0.0, step=1000.0)
    init_inv = mb_c2.number_input("초기재고 (kg)", min_value=0.0, value=0.0, step=1000.0)
    loss_kg = mb_c3.number_input("손실량 (kg)", min_value=0.0, value=0.0, step=500.0)
    final_inv = mb_c4.number_input("최종재고 (kg)", min_value=0.0, value=0.0, step=1000.0)
    mb = calc_mass_balance(el_res["annual_prod_kg"], imp_kg, init_inv, fc_res["effective_usage_kg"], loss_kg, final_inv)
    if mb["balanced"]:
        st.success(f"물질수지 정합 (공급 {mb['supply_kg']/1000:,.1f}톤 = 수요·손실·재고 {mb['demand_kg']/1000:,.1f}톤)")
    else:
        st.warning(f"물질수지 불일치 경고: 공급 {mb['supply_kg']/1000:,.1f}톤 vs 사용·손실·기말재고 {mb['demand_kg']/1000:,.1f}톤 (차이 {mb['diff_kg']/1000:+,.1f}톤)")

with tab4:
    m1, m2, m3 = st.columns(3)
    m1.metric("수전해 생산원가 (LCOH₂)", f"{el_res['total_per_kg']:,.0f} 원/kg")
    m2.metric("연간 수소 생산량", f"{el_res['annual_prod_kg']/1000:,.1f} 톤/년")
    m3.metric("전력비 / 고정비", f"{el_res['power_per_kg']:,.0f} / {el_res['fixed_per_kg']:,.0f} 원")
    st.caption(f"전제: {el_tech} ({el_scen}) SEC {e_kwh} kWh/kg · 기본요금 {e_fixed_charge:,.0f}원/년 별도 합산 · 최적 운전값(52.2/50.8/54.5) 보류")

st.caption(
    "※ 지역 배경(계산 미사용): 울산 수소 생산 비중 56.6%(원자료 검산 필요) / 소비 비중 57.4%(1,203,463÷2,098,326 재계산 확인, EG-TIPS 2022 에너지다소비사업장 기준) | "
    "2024·2025 입찰 비교 및 계절·시간대별 요금 자동 계산은 원 공고 확인 전까지 보류."
)