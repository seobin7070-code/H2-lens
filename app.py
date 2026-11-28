import pandas as pd
import streamlit as st
from engine import (
    BYPRODUCT_COG_RANGE,
    BYPRODUCT_NCC_EF,
    CLEAN_H2_LIMIT,
    ELECTROLYZER_SEC_PRESETS,
    GRID_EF_INFO,
    HYDROGEN_PRESETS,
    LHV_KWH_PER_KG,
    POWER_SOURCE_EF_AR5,
    POWER_TECH_PRESETS,
    TRANSPORT_MODES,
    calc_carbon_boundary,
    calc_electrolyzer_cost,
    calc_fuel_cell_economics,
    calc_mass_balance,
    calc_sec_sensitivity_formula,
    judge_clean_h2_status,
    reverse_allowed_ef,
    reverse_h2_price_for_lcoe,
)
from charts import plot_feasible_zone, plot_tornado, plot_types_scatter

from h2u_ui import route, sidebar_brand, workspace_banner

st.set_page_config(page_title="H2U | 수소 전환 의사결정 플랫폼", layout="wide")

def render_workspace():
    # --- 사이드바 ---
    with st.sidebar:
        sidebar_brand()
        st.header("1. 사용자 모드 & 분석 경계")
        mode = st.radio("분석 목적 (모드)", ["연구자 모드", "기업 모드"])
        boundary_mode = st.radio(
            "탄소배출 경계 모드",
            ["전과정 모드", "운영 모드"],
            help="운영 모드: 국가 전력 소비단(0.4173)만 반영 / 전과정 모드: IPCC AR5 LCA + 공정·운송(Well-to-Gate)",
        )
        power_tech = st.selectbox("발전 설비 유형", list(POWER_TECH_PRESETS.keys()))
        eta_pct = st.slider(
            "발전 LHV 효율 (%)",
            min_value=30.0,
            max_value=75.0,
            value=float(POWER_TECH_PRESETS[power_tech]["default_eta"]),
            step=1.0,
        )
        eta_fc = eta_pct / 100.0

        st.divider()
        st.header("2. 수소 경로 & 단가·운송")
        h2_type = st.selectbox("수소 생산 방식 (9종)", list(HYDROGEN_PRESETS.keys()), index=0)
        preset = HYDROGEN_PRESETS[h2_type]

        p_h2 = st.number_input(
            "수소 도입가격 (원/kg)",
            min_value=0.0,
            value=float(preset["default_price"]),
            step=500.0,
        )
        st.caption(f"도입가 상태: {preset['price_status']}")

        trans_mode = st.selectbox("운송·저장 방식", list(TRANSPORT_MODES.keys()))
        trans_info = TRANSPORT_MODES[trans_mode]
        c_trans = st.number_input(
            "운송·저장비 (원/kg)",
            min_value=0.0,
            value=float(trans_info["c_trans"]),
            step=100.0,
        )
        ef_trans = st.number_input(
            "운송 배출계수 (kgCO₂e/kg-H₂)",
            min_value=0.0,
            value=float(trans_info["ef_trans"]),
            step=0.1,
        )

        st.divider()
        st.header("3. 수전해 · 부생수소 세부 조건")
        elec_tech = st.selectbox("전해조 유형", list(ELECTROLYZER_SEC_PRESETS.keys()))
        sec_scenario = st.selectbox("SEC 시나리오", list(ELECTROLYZER_SEC_PRESETS[elec_tech].keys()))
        sec_default = float(ELECTROLYZER_SEC_PRESETS[elec_tech][sec_scenario])
        sec_val = st.number_input(
            "전해조 전력소비량 SEC (kWh/kg)",
            min_value=LHV_KWH_PER_KG,
            value=sec_default,
            step=0.1,
            format="%.1f",
        )

        green_source = st.selectbox(
            "그린수소 전원 (IPCC AR5)",
            [k for k in POWER_SOURCE_EF_AR5.keys() if "그린" in k],
            index=0,
        )
        ncc_alloc = st.selectbox("NCC 부생수소 할당 방식", list(BYPRODUCT_NCC_EF.keys()), index=1)

        include_power_in_yellow = True
        if "옐로우" in h2_type:
            include_power_in_yellow = st.checkbox(
                "옐로우 전력 배출 포함 (체크 해제 시 가상 시나리오)",
                value=True,
            )

        if "NCC" in h2_type:
            e_process = float(BYPRODUCT_NCC_EF[ncc_alloc])
            ps_ef = 0.0
        elif "COG" in h2_type:
            e_process = st.number_input(
                "COG 공정 배출계수 (참고 3.8~4.7)",
                min_value=0.0,
                value=float(preset["ef_prod"]),
                step=0.1,
            )
            ps_ef = 0.0
        elif preset["is_electrolytic"]:
            e_process = st.number_input(
                "수전해 직접·부수 공정 배출 E_process (kgCO₂e/kg)",
                min_value=0.0,
                value=0.0,
                step=0.1,
            )
            if "그린" in h2_type:
                ps_ef = float(POWER_SOURCE_EF_AR5[green_source])
            elif "핑크" in h2_type:
                ps_ef = float(POWER_SOURCE_EF_AR5["원자력 (핑크)"])
            else:
                ps_ef = 0.0
        else:
            e_process = st.number_input(
                "생산 배출계수 (kgCO₂e/kg-H₂)",
                min_value=0.0,
                value=float(preset["ef_prod"]),
                step=0.25,
            )
            ps_ef = 0.0

        st.divider()
        st.header("4. 수소 수량(물질수지) & 기업 투자비")
        use_mb = st.checkbox("물질수지(생산+수입+초기재고) 연결", value=False)
        if use_mb:
            prod_kg = st.number_input("연간 생산량 (kg)", min_value=0.0, value=111_500.0, step=1_000.0)
            import_kg = st.number_input("연간 수입량 (kg)", min_value=0.0, value=0.0, step=1_000.0)
            init_inv_kg = st.number_input("초기 재고 (kg)", min_value=0.0, value=0.0, step=500.0)
            loss_kg = st.number_input("손실량 (kg)", min_value=0.0, value=1_500.0, step=500.0)
            final_inv_kg = st.number_input("최종 재고 (kg)", min_value=0.0, value=10_000.0, step=500.0)
            mb = calc_mass_balance(prod_kg, import_kg, init_inv_kg, loss_kg, final_inv_kg)
            annual_kg = max(mb["available_usage_kg"], 1.0)
            if mb["valid"]:
                st.info(f"산정 가용 사용량: {mb['available_usage_kg']:,.0f} kg/년")
            else:
                st.error(mb["message"])
        else:
            annual_kg = st.number_input("연간 수소 사용량 (kg/년)", min_value=1.0, value=100_000.0, step=10_000.0)

        # 조건부 입력 (기업 모드 투자비 분석)
        capex_fc, om_rate_fc, discount_rate, lifetime_yr, utilization = 0.0, 0.0, 0.05, 15.0, 1.0
        fc_capacity_kw = None
        if mode == "기업 모드":
            st.divider()
            invest_on = st.checkbox("설비 투자비(CAPEX) 반영 분석", value=True)
            if invest_on:
                capex_fc = st.number_input("발전설비 투자비 (원)", min_value=0.0, value=1_500_000_000.0, step=100_000_000.0)
                om_rate_fc = st.number_input("연간 O&M 비율 (%)", min_value=0.0, max_value=20.0, value=3.0, step=0.5) / 100.0
                discount_rate = st.number_input("할인율 (%)", min_value=0.0, max_value=20.0, value=5.0, step=0.5) / 100.0
                lifetime_yr = st.number_input("설비 수명 (년)", min_value=1.0, max_value=30.0, value=15.0, step=1.0)
                use_cap_basis = st.checkbox("설비 용량(kW)·가동률 기준으로 발전량 산정", value=False)
                if use_cap_basis:
                    fc_capacity_kw = st.number_input("발전설비 용량 (kW)", min_value=10.0, value=1_000.0, step=100.0)
                    utilization = st.slider("설비 가동률 (%)", min_value=10.0, max_value=100.0, value=80.0, step=5.0) / 100.0

    workspace_banner(mode, boundary_mode, power_tech, eta_pct)

    # --- 핵심 계산 ---
    fc_res = calc_fuel_cell_economics(
        p_h2=p_h2,
        c_trans=c_trans,
        eta_fc=eta_fc,
        annual_usage_kg=annual_kg if fc_capacity_kw is None else None,
        fc_capacity_kw=fc_capacity_kw,
        utilization=utilization,
        capex_fc=capex_fc,
        om_rate_fc=om_rate_fc,
        discount_rate=discount_rate,
        lifetime_years=lifetime_yr,
    )
    co2_res = calc_carbon_boundary(
        boundary_mode=boundary_mode,
        effective_usage_kg=fc_res["effective_usage_kg"] if fc_res["valid"] else annual_kg,
        eta_fc=eta_fc,
        sec_kwh_per_kg=sec_val,
        uses_grid=preset["uses_grid"],
        grid_ef=GRID_EF_INFO["consumption"],
        power_source_ef_ar5=ps_ef,
        e_process=e_process,
        e_trans=ef_trans,
        include_power_in_yellow=include_power_in_yellow,
    )

    if not fc_res["valid"] or not co2_res["valid"]:
        st.error(fc_res.get("message") or co2_res.get("message"))
        st.stop()

    if "NCC" in h2_type:
        selected_clean_status = "충족" if co2_res["ef_per_kg"] <= CLEAN_H2_LIMIT else "미충족"
    elif "COG" in h2_type:
        min_cog = BYPRODUCT_COG_RANGE[0] + (ef_trans if boundary_mode == "전과정 모드" else 0.0)
        max_cog = BYPRODUCT_COG_RANGE[1] + (ef_trans if boundary_mode == "전과정 모드" else 0.0)
        if min_cog > CLEAN_H2_LIMIT:
            selected_clean_status = "미충족"
        elif max_cog <= CLEAN_H2_LIMIT:
            selected_clean_status = "충족"
        else:
            selected_clean_status = "경계"
    else:
        selected_clean_status = judge_clean_h2_status(co2_res["ef_per_kg"], h2_type)

    # 상단 KPI
    st.html('<div class="wb-eyebrow">ANALYSIS SUMMARY &nbsp;/&nbsp; 주요 지표</div>')
    with st.container(key='wb_kpi'):
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("연료비 발전단가", f"{fc_res['fuel_lcoe']:,.1f} 원/kWh")
        if mode == "기업 모드" and capex_fc > 0:
            c2.metric("설비포함 발전단가", f"{fc_res['total_lcoe']:,.1f} 원/kWh")
        else:
            c2.metric("연간 발전량", f"{fc_res['annual_gen_kwh']/1000:,.1f} MWh")
        c3.metric("발전량당 탄소배출", f"{co2_res['co2_per_kwh']:.3f} kgCO₂e/kWh")
        c4.metric(
            "청정기준(≤4 kgCO₂e/kg)",
            selected_clean_status,
            delta=f"{co2_res['ef_per_kg']:.2f} kgCO₂e/kg",
            delta_color="normal" if selected_clean_status == "충족" else "inverse",
        )
    with st.container(key='wb_basis'):
        with st.expander('산정 기준 · 배출계수와 지역 통계', expanded=False):
            st.caption(
                f"결정론적 엔진(LHV = {LHV_KWH_PER_KG} kWh/kg 고정) | "
                f"국가 전력배출계수 2023년 소비단 {GRID_EF_INFO['consumption']} / 발전단 {GRID_EF_INFO['generation']} kgCO₂eq/kWh | "
                "미확인·가정 수치는 상태를 명시합니다."
            )
            st.caption(f"현재 적용: [{mode}] {co2_res['note']} | 지역 배경(EG-TIPS 2022): 울산 수소 생산 56.6% · 소비 57.4% (계산 미반영)")

    # --- 4개 탭 ---
    tab1, tab2, tab3, tab4 = st.tabs([
        "1. 수소 9종 비교",
        "2. 민감도 분석",
        "3. 목표 역산 · 2D 영역",
        "4. 수전해 원가 · SEC 민감도",
    ])

    with tab1:
        st.subheader("수소 9종 비교")  # 모드·경계·효율은 위 헤더에 실시간 표시
        comp_rows = []
        for name, info in HYDROGEN_PRESETS.items():
            is_selected = (name == h2_type)
            row_p_h2 = p_h2 if is_selected else info["default_price"]

            if "NCC" in name:
                row_e_proc = float(BYPRODUCT_NCC_EF[ncc_alloc])
                row_ps = 0.0
            elif "COG" in name:
                row_e_proc = e_process if is_selected else float(info["ef_prod"])
                row_ps = 0.0
            elif info["is_electrolytic"]:
                row_e_proc = e_process if is_selected else 0.0
                if "그린" in name:
                    row_ps = float(POWER_SOURCE_EF_AR5[green_source])
                elif "핑크" in name:
                    row_ps = float(POWER_SOURCE_EF_AR5["원자력 (핑크)"])
                else:
                    row_ps = 0.0
            else:
                row_e_proc = e_process if is_selected else float(info["ef_prod"])
                row_ps = 0.0

            r_fc = calc_fuel_cell_economics(
                p_h2=row_p_h2,
                c_trans=c_trans,
                eta_fc=eta_fc,
                annual_usage_kg=annual_kg if fc_capacity_kw is None else None,
                fc_capacity_kw=fc_capacity_kw,
                utilization=utilization,
                capex_fc=capex_fc,
                om_rate_fc=om_rate_fc,
                discount_rate=discount_rate,
                lifetime_years=lifetime_yr,
            )
            r_co2 = calc_carbon_boundary(
                boundary_mode=boundary_mode,
                effective_usage_kg=r_fc["effective_usage_kg"],
                eta_fc=eta_fc,
                sec_kwh_per_kg=sec_val,
                uses_grid=info["uses_grid"],
                grid_ef=GRID_EF_INFO["consumption"],
                power_source_ef_ar5=row_ps,
                e_process=row_e_proc,
                e_trans=ef_trans,
                include_power_in_yellow=include_power_in_yellow if is_selected else True,
            )

            if boundary_mode == "운영 모드":
                status_str = "충족 (운영단계 0)" if not info["uses_grid"] else judge_clean_h2_status(r_co2["ef_per_kg"], name)
            elif "NCC" in name:
                ncc_totals = [v + ef_trans for v in BYPRODUCT_NCC_EF.values()]
                if all(t <= CLEAN_H2_LIMIT for t in ncc_totals):
                    status_str = "충족"
                elif all(t > CLEAN_H2_LIMIT for t in ncc_totals):
                    status_str = "미충족"
                else:
                    status_str = "방법론 의존"
            elif "COG" in name:
                min_c = BYPRODUCT_COG_RANGE[0] + ef_trans
                max_c = BYPRODUCT_COG_RANGE[1] + ef_trans
                if min_c > CLEAN_H2_LIMIT:
                    status_str = "미충족"
                elif max_c <= CLEAN_H2_LIMIT:
                    status_str = "충족"
                else:
                    status_str = "경계"
            else:
                status_str = judge_clean_h2_status(r_co2["ef_per_kg"], name)

            row = {
                "수소 종류": f"★ {name}" if is_selected else name,
                "도입가(원/kg)": f"{row_p_h2:,.0f}",
                "발전단가(원/kWh)": round(r_fc["fuel_lcoe"], 1),
                "총배출(kgCO2e/kg)": round(r_co2["ef_per_kg"], 2),
                "탄소배출(kgCO2e/kWh)": round(r_co2["co2_per_kwh"], 3),
                "청정기준 판정": status_str,
                "데이터 상태": info["ef_status"],
            }
            if mode == "기업 모드" and capex_fc > 0:
                row["설비포함(원/kWh)"] = round(r_fc["total_lcoe"], 1)
            comp_rows.append(row)

        df_comp = pd.DataFrame(comp_rows)
        st.plotly_chart(plot_types_scatter(df_comp), use_container_width=True)
        st.dataframe(df_comp, use_container_width=True, hide_index=True)

    with tab2:
        st.subheader("주요 변수 ±20% 변동 시 발전단가 민감도")
        sens_rows = []
        base_lcoe = fc_res["fuel_lcoe"]
        for label, p_low, p_high, t_low, t_high, e_low, e_high in [
            ("수소 도입가격", p_h2 * 0.8, p_h2 * 1.2, c_trans, c_trans, eta_fc, eta_fc),
            ("발전 효율 (η)", p_h2, p_h2, c_trans, c_trans, max(0.05, eta_fc * 0.8), min(0.95, eta_fc * 1.2)),
            ("운송·저장비", p_h2, p_h2, c_trans * 0.8, c_trans * 1.2, eta_fc, eta_fc),
        ]:
            r_low = calc_fuel_cell_economics(
                p_low, t_low, e_low,
                annual_usage_kg=annual_kg if fc_capacity_kw is None else None,
                fc_capacity_kw=fc_capacity_kw,
                utilization=utilization,
            )["fuel_lcoe"]
            r_high = calc_fuel_cell_economics(
                p_high, t_high, e_high,
                annual_usage_kg=annual_kg if fc_capacity_kw is None else None,
                fc_capacity_kw=fc_capacity_kw,
                utilization=utilization,
            )["fuel_lcoe"]
            low_val = min(r_low, r_high)
            high_val = max(r_low, r_high)
            sens_rows.append({
                "변수": label,
                "하한 발전단가": round(low_val, 1),
                "기준 발전단가": round(base_lcoe, 1),
                "상한 발전단가": round(high_val, 1),
                "변동폭": round(high_val - low_val, 1),
            })
        df_fc_sens = pd.DataFrame(sens_rows).sort_values("변동폭", ascending=False)
        st.plotly_chart(plot_tornado(df_fc_sens, f"{power_tech} 발전단가 민감도 (±20%)", "원/kWh"), use_container_width=True)
        st.dataframe(df_fc_sens, use_container_width=True, hide_index=True)

    with tab3:
        st.subheader("목표 단가·배출 역산 및 2차원 실현가능 영역")
        col_t1, col_t2 = st.columns(2)
        with col_t1:
            target_lcoe = st.number_input("목표 발전단가 (원/kWh)", min_value=50.0, value=300.0, step=20.0)
            rev = reverse_h2_price_for_lcoe(target_lcoe, c_trans, eta_fc)
            if rev["achievable"]:
                st.success(rev["message"])
            else:
                st.warning(rev["message"])
        with col_t2:
            target_co2 = st.number_input("목표 탄소배출 (kgCO₂e/kWh)", min_value=0.01, value=0.20, step=0.05)
            allowed_ef = reverse_allowed_ef(target_co2, eta_fc)
            st.info(f"허용 수소 배출계수 상한: **{allowed_ef:.2f} kgCO₂e/kg-H₂** (청정기준 4.0과 비교 가능)")

        st.plotly_chart(plot_feasible_zone(c_trans, target_lcoe, p_h2, eta_fc), use_container_width=True)

        if mode == "기업 모드" and capex_fc > 0:
            st.divider()
            st.subheader("기업 투자 회수기간 간이 계산")
            alt_power_price = st.number_input("비교 기준 전력단가 (예: 기존 발전/매전 단가, 원/kWh)", min_value=0.0, value=500.0, step=20.0)
            annual_saving = (alt_power_price - fc_res["fuel_lcoe"]) * fc_res["annual_gen_kwh"] - fc_res["annual_om_cost"]
            if annual_saving > 0:
                payback = capex_fc / annual_saving
                st.info(f"연간 순현금흐름 차익 약 {annual_saving/1e8:,.2f}억 원/년 → 단순 투자회수기간 약 {payback:.1f}년")
            else:
                st.warning("현재 조건에서는 연간 O&M 및 연료비를 감안할 때 투자회수가 발생하지 않습니다.")

    with tab4:
        st.subheader("수전해 수소 생산원가(LCOH) & SEC 민감도")
        st.caption("전제: 연간 생산량과 전력단가 고정, 전력비만 변동 (LCOH_new = LCOH_old + C_elec × (α − 1))")
        col_a, col_b = st.columns(2)
        with col_a:
            e_price = st.number_input("전력단가 (원/kWh, 공식 요금표 확인 전 사용자 입력)", min_value=0.0, value=100.0, step=10.0)
            e_basic = st.number_input("기본요금 별도 표기 (원/월, 참고용)", min_value=0.0, value=0.0, step=100_000.0)
            e_cap_kw = st.number_input("수전해 설비 용량 (kW)", min_value=10.0, value=1_000.0, step=100.0)
        with col_b:
            e_util = st.slider("수전해 가동률 (%)", min_value=10.0, max_value=100.0, value=70.0, step=5.0) / 100.0
            e_capex = st.number_input("수전해 CAPEX (원)", min_value=0.0, value=2_000_000_000.0, step=100_000_000.0)
            e_om = st.number_input("연간 고정 O&M (원/년)", min_value=0.0, value=60_000_000.0, step=10_000_000.0)

        el_res = calc_electrolyzer_cost(e_price, sec_val, e_cap_kw, e_util, e_capex, e_om, discount_rate, lifetime_yr)
        if el_res["valid"]:
            m1, m2, m3 = st.columns(3)
            m1.metric("총 LCOH", f"{el_res['total_per_kg']:,.0f} 원/kg")
            m2.metric("전력비 (C_elec)", f"{el_res['power_per_kg']:,.0f} 원/kg")
            m3.metric("설비·O&M 고정비", f"{el_res['fixed_per_kg']:,.0f} 원/kg")

            lcoh_low = calc_sec_sensitivity_formula(el_res["total_per_kg"], el_res["power_per_kg"], 0.8)
            lcoh_high = calc_sec_sensitivity_formula(el_res["total_per_kg"], el_res["power_per_kg"], 1.2)
            st.write(f"**SEC ±20% 민감도 (전력비만 변경):** -20% `{lcoh_low:,.0f}` / 기준 `{el_res['total_per_kg']:,.0f}` / +20% `{lcoh_high:,.0f} 원/kg`")
            if e_basic > 0:
                st.caption(f"※ 별도 기본요금: {e_basic:,.0f} 원/월 (LCOH 단가에는 미합산)")

route(render_workspace)
