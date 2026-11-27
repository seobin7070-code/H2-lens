import numpy as np
import pandas as pd

LHV_KWH_PER_KG = 33.31  # 고정값 (119.93 MJ/kg ÷ 3.6)
LHV_MJ_PER_KG = 119.93
CLEAN_H2_LIMIT = 4.0    # 국내 청정수소 인증 기준 (kgCO2e/kg-H2)

GRID_EF_INFO = {
    "consumption": 0.4173,  # 2023년 소비단 (kgCO2eq/kWh)
    "generation": 0.3844,   # 2023년 발전단 (kgCO2eq/kWh)
    "year": 2023,
    "published": "2025-12",
    "source": "온실가스종합정보센터(GIR) 국가 승인 전력배출계수",
}

GWP_AR6 = {
    "standard": "AR6 GWP100",
    "CO2": 1.0,
    "CH4_non_fossil": 27.0,
    "CH4_fossil": 29.8,  # 화석 기원 메탄 29.8
    "N2O": 273.0,
}

# 4번: 전해조 SEC 프리셋 (DOE 2024 시스템 평균 및 별도 목표 시나리오)
ELECTROLYZER_SEC_PRESETS = {
    "Liquid Alkaline": {
        "기본값 (DOE 2024 시스템 평균)": 57.3,
        "초기운전 (BOL)": 55.0,
        "2026 목표 (별도 시나리오)": 54.3,
        "2031 목표 (별도 시나리오)": 50.4,
    },
    "PEM": {
        "기본값 (DOE 2024 시스템 평균)": 57.5,
        "초기운전 (BOL)": 55.2,
        "2026 목표 (별도 시나리오)": 53.3,
        "2031 목표 (별도 시나리오)": 47.9,
    },
}

# 5번: IPCC AR5 전원별 계수 (kgCO2e/kWh, CO2e 총합이므로 AR6 환산 금지)
POWER_SOURCE_EF_AR5 = {
    "원자력 (핑크)": 0.012,
    "육상풍력 (그린)": 0.011,
    "해상풍력 (그린)": 0.012,
    "지붕형 태양광 (그린)": 0.041,
    "대규모 태양광 (그린)": 0.048,
}

# 7번: 부생수소 NCC 할당 방법론별 배출계수 (kgCO2e/kg-H2, 명세 확정 전 재검증 필요)
BYPRODUCT_NCC_EF = {
    "질량 할당": 1.25,
    "LHV(열량) 할당": 3.19,
    "경제적 할당": 13.24,
    "몰(Mole) 할당": 13.92,
}
BYPRODUCT_COG_RANGE = (3.8, 4.7)  # 판정: 경계

TRANSPORT_MODES = {
    "국내 배관망 (울산 산단 내)": {"c_trans": 200.0, "ef_trans": 0.1, "status": "가정 (배관 압송)"},
    "고압 튜브트레일러 (국내)": {"c_trans": 800.0, "ef_trans": 0.6, "status": "가정 (트럭 운송)"},
    "액화수소 (국내·수입)": {"c_trans": 1500.0, "ef_trans": 1.2, "status": "가정 (액화·운송)"},
    "암모니아 크래킹 (해외 수입)": {"c_trans": 2000.0, "ef_trans": 1.8, "status": "가정 (해상운송·크래킹)"},
}

POWER_TECH_PRESETS = {
    "수소 연료전지 (Fuel Cell)": {"default_eta": 55.0, "status": "가정 (LHV 기준 55%)"},
    "수소 터빈 (가스터빈 복합)": {"default_eta": 58.0, "status": "가정 (복합발전 LHV 기준 58%)"},
}

HYDROGEN_PRESETS = {
    "부생수소 (NCC, 울산 석화공정)": {
        "ef_prod": None,
        "ef_status": "방법론 의존 (질량 1.25 / LHV 3.19 / 경제 13.24 / 몰 13.92, 재검증 필요)",
        "default_price": 3500.0,
        "price_status": "가정 (미확인)",
        "is_electrolytic": False,
        "uses_grid": False,
    },
    "부생수소 (COG, 제철 부생)": {
        "ef_prod": 4.25,
        "ef_status": "범위 3.8~4.7 (판정: 경계, 재검증 필요)",
        "default_price": 3500.0,
        "price_status": "가정 (미확인)",
        "is_electrolytic": False,
        "uses_grid": False,
    },
    "그레이 (SMR)": {
        "ef_prod": 10.5,
        "ef_status": "확인 (Volvo·Horizon 참고범위 9~12)",
        "default_price": 4500.0,
        "price_status": "가정 (미확인)",
        "is_electrolytic": False,
        "uses_grid": False,
    },
    "블루 (SMR+CCS)": {
        "ef_prod": 2.25,
        "ef_status": "확인 (Volvo·Belfer 0.5~4, CCS 효율 가정)",
        "default_price": 6500.0,
        "price_status": "가정 (미확인)",
        "is_electrolytic": False,
        "uses_grid": False,
    },
    "브라운/블랙 (석탄 가스화)": {
        "ef_prod": 19.0,
        "ef_status": "미확인 (가정값, 검증 필요)",
        "default_price": 3500.0,
        "price_status": "가정 (미확인)",
        "is_electrolytic": False,
        "uses_grid": False,
    },
    "터콰이즈 (메탄 열분해)": {
        "ef_prod": 3.0,
        "ef_status": "미확인 (가정값, 검증 필요)",
        "default_price": 7000.0,
        "price_status": "가정 (미확인)",
        "is_electrolytic": False,
        "uses_grid": False,
    },
    "그린 (재생에너지 수전해)": {
        "ef_prod": None,
        "ef_status": "자동 계산 (SEC × IPCC AR5 값, AR6로 환산하지 않음)",
        "default_price": 9000.0,
        "price_status": "가정 (미확인)",
        "is_electrolytic": True,
        "uses_grid": False,
    },
    "핑크 (원자력 수전해)": {
        "ef_prod": None,
        "ef_status": "자동 계산 (SEC × IPCC AR5 원자력 0.012, AR6 미환산)",
        "default_price": 7500.0,
        "price_status": "가정 (미확인)",
        "is_electrolytic": True,
        "uses_grid": False,
    },
    "옐로우 (계통전력 수전해)": {
        "ef_prod": None,
        "ef_status": f"자동 계산 (SEC × 소비단 {GRID_EF_INFO['consumption']}, {GRID_EF_INFO['year']}년)",
        "default_price": 8000.0,
        "price_status": "가정 (미확인)",
        "is_electrolytic": True,
        "uses_grid": True,
    },
}


def judge_clean_h2_status(ef_val: float | None, h2_name: str) -> str:
    if "NCC" in h2_name:
        return "방법론 의존"
    if "COG" in h2_name:
        return "경계"
    if ef_val is None:
        return "판정 불가"
    return "충족" if ef_val <= CLEAN_H2_LIMIT else "미충족"


def calc_crf(discount_rate: float, lifetime_years: float) -> float:
    if lifetime_years <= 0:
        raise ValueError("설비 수명(년)은 0보다 커야 합니다.")
    if discount_rate < 0:
        raise ValueError("할인율은 0 이상이어야 합니다.")
    if discount_rate == 0:
        return 1.0 / lifetime_years
    factor = (1.0 + discount_rate) ** lifetime_years
    return (discount_rate * factor) / (factor - 1.0)


def calc_mass_balance(
    prod_kg: float, import_kg: float, init_inv_kg: float,
    usage_kg: float, loss_kg: float, final_inv_kg: float
) -> dict:
    """9번 물질수지 검증: 생산량 + 수입량 + 초기재고 = 사용량 + 손실량 + 최종재고"""
    supply = prod_kg + import_kg + init_inv_kg
    demand = usage_kg + loss_kg + final_inv_kg
    diff_kg = supply - demand
    balanced = abs(diff_kg) < 1.0  # 1 kg 이내 오차 허용
    return {
        "balanced": balanced,
        "supply_kg": supply,
        "demand_kg": demand,
        "diff_kg": diff_kg,
    }


def calc_fuel_cell_economics(
    p_h2: float,
    c_trans: float,
    eta_fc: float,
    annual_usage_kg: float | None = None,
    fc_capacity_kw: float | None = None,
    utilization: float = 1.0,
    capex_fc: float = 0.0,
    om_rate_fc: float = 0.0,
    discount_rate: float = 0.05,
    lifetime_years: float = 15.0,
) -> dict:
    if p_h2 < 0 or c_trans < 0 or capex_fc < 0 or om_rate_fc < 0:
        return {"valid": False, "message": "가격, 투자비, O&M 비율은 0 이상이어야 합니다."}
    if eta_fc <= 0 or eta_fc > 1.0:
        return {"valid": False, "message": "발전 효율은 0% 초과 100% 이하이어야 합니다."}
    if utilization <= 0 or utilization > 1.0:
        return {"valid": False, "message": "설비 가동률은 0% 초과 100% 이하이어야 합니다."}
    if discount_rate < 0 or lifetime_years <= 0:
        return {"valid": False, "message": "할인율은 0 이상, 설비 수명은 0보다 커야 합니다."}

    kwh_per_kg = LHV_KWH_PER_KG * eta_fc

    if fc_capacity_kw is not None:
        if fc_capacity_kw <= 0:
            return {"valid": False, "message": "설비 용량(kW)은 0보다 커야 합니다."}
        annual_gen_kwh = fc_capacity_kw * 8760.0 * utilization
        effective_usage_kg = annual_gen_kwh / kwh_per_kg
    else:
        if annual_usage_kg is None or annual_usage_kg <= 0:
            return {"valid": False, "message": "연간 수소 사용량(kg)은 0보다 커야 합니다."}
        effective_usage_kg = annual_usage_kg
        annual_gen_kwh = effective_usage_kg * kwh_per_kg

    fuel_lcoe = (p_h2 + c_trans) / kwh_per_kg
    annual_fuel_cost = (p_h2 + c_trans) * effective_usage_kg

    crf = calc_crf(discount_rate, lifetime_years)
    annual_capex_cost = capex_fc * crf
    annual_om_cost = capex_fc * om_rate_fc
    total_lcoe = (annual_fuel_cost + annual_capex_cost + annual_om_cost) / annual_gen_kwh

    return {
        "valid": True,
        "kwh_per_kg": kwh_per_kg,
        "effective_usage_kg": effective_usage_kg,
        "annual_gen_kwh": annual_gen_kwh,
        "fuel_lcoe": fuel_lcoe,
        "total_lcoe": total_lcoe,
        "annual_fuel_cost": annual_fuel_cost,
        "annual_capex_cost": annual_capex_cost,
        "annual_om_cost": annual_om_cost,
        "crf": crf,
    }


def calc_electrolyzer_cost(
    elec_price: float = 100.0,
    elec_kwh_per_kg: float = 57.5,
    elec_capacity_kw: float = 1000.0,
    elec_utilization: float = 0.70,
    capex_elec: float = 2_000_000_000.0,
    fixed_om_annual: float = 60_000_000.0,
    discount_rate: float = 0.05,
    lifetime_years: float = 15.0,
) -> dict:
    if elec_price < 0 or capex_elec < 0 or fixed_om_annual < 0:
        return {"valid": False, "message": "전력단가, 투자비, 유지관리비는 0 이상이어야 합니다."}
    if elec_kwh_per_kg < LHV_KWH_PER_KG:
        return {"valid": False, "message": f"수전해 SEC는 물리적 하한({LHV_KWH_PER_KG} kWh/kg) 이상이어야 합니다."}
    if elec_capacity_kw <= 0 or elec_utilization <= 0 or elec_utilization > 1.0:
        return {"valid": False, "message": "수전해 용량(>0)과 가동률(0~100%)을 확인하세요."}
    if discount_rate < 0 or lifetime_years <= 0:
        return {"valid": False, "message": "할인율은 0 이상, 수명은 0보다 커야 합니다."}

    annual_prod_kg = (elec_capacity_kw * 8760.0 * elec_utilization) / elec_kwh_per_kg
    crf = calc_crf(discount_rate, lifetime_years)
    fixed_per_kg = (capex_elec * crf + fixed_om_annual) / annual_prod_kg
    power_per_kg = elec_price * elec_kwh_per_kg

    return {
        "valid": True,
        "annual_prod_kg": annual_prod_kg,
        "total_per_kg": fixed_per_kg + power_per_kg,
        "fixed_per_kg": fixed_per_kg,
        "power_per_kg": power_per_kg,
        "crf": crf,
    }


def calc_carbon_boundary(
    boundary_mode: str,
    effective_usage_kg: float,
    eta_fc: float,
    sec_kwh_per_kg: float = 57.5,
    uses_grid: bool = False,
    grid_ef: float = GRID_EF_INFO["consumption"],
    power_source_ef_ar5: float = 0.0,
    e_process: float = 0.0,
    e_trans: float = 0.0,
    include_power_in_yellow: bool = True,
) -> dict:
    if eta_fc <= 0 or eta_fc > 1.0 or effective_usage_kg <= 0:
        return {"valid": False, "message": "효율(0~100%)과 사용량(>0)을 확인하세요."}

    if boundary_mode == "운영 모드":
        ef_per_kg = (sec_kwh_per_kg * grid_ef) if uses_grid else 0.0
        note = f"운영 모드: 국가 전력 소비단({grid_ef})만 사용 (LCA·NCC·COG 합산 금지)"
    else:
        if uses_grid:
            ef_elec = grid_ef if include_power_in_yellow else 0.0
            ef_per_kg = e_process + sec_kwh_per_kg * ef_elec + e_trans
            note = "전과정 모드(옐로우): E_process + SEC×EF_electricity + 운송" if include_power_in_yellow else "전력 배출 제외 가상 시나리오"
        elif power_source_ef_ar5 > 0:
            ef_per_kg = e_process + sec_kwh_per_kg * power_source_ef_ar5 + e_trans
            note = f"전과정 모드: SEC({sec_kwh_per_kg}) × IPCC AR5({power_source_ef_ar5}, AR6 미환산) + 운송"
        else:
            ef_per_kg = e_process + e_trans
            note = "전과정 모드: Well-to-Gate(NCC·COG·개질) + 운송 (국가 Grid 계수 미사용)"

    co2_per_kwh = ef_per_kg / (LHV_KWH_PER_KG * eta_fc)
    annual_co2_ton = (ef_per_kg * effective_usage_kg) / 1000.0
    return {"valid": True, "ef_per_kg": ef_per_kg, "co2_per_kwh": co2_per_kwh, "annual_co2_ton": annual_co2_ton, "note": note}


def reverse_h2_price_for_lcoe(target_lcoe: float, c_trans: float, eta_fc: float) -> dict:
    if eta_fc <= 0 or eta_fc > 1.0:
        return {"achievable": False, "message": "발전 효율은 0% 초과 100% 이하이어야 합니다."}
    p_target = target_lcoe * LHV_KWH_PER_KG * eta_fc - c_trans
    if p_target < 0:
        return {"achievable": False, "p_h2_target": p_target, "message": "운송·저장비를 감안하면 달성이 어렵습니다."}
    return {"achievable": True, "p_h2_target": p_target, "message": f"목표 발전단가({target_lcoe:,.0f}원/kWh) 달성을 위한 최대 수소 도입가: {p_target:,.0f}원/kg"}


def reverse_allowed_ef(target_co2_per_kwh: float, eta_fc: float) -> float:
    return target_co2_per_kwh * (LHV_KWH_PER_KG * eta_fc)


def run_fc_sensitivity(
    p_h2: float, c_trans: float, eta_fc: float,
    annual_usage_kg: float | None = None, fc_capacity_kw: float | None = None,
    utilization: float = 1.0, capex_fc: float = 0.0, om_rate_fc: float = 0.0,
    discount_rate: float = 0.05, lifetime_years: float = 15.0, pct: float = 0.20,
) -> pd.DataFrame:
    base_kw = dict(p_h2=p_h2, c_trans=c_trans, eta_fc=eta_fc, annual_usage_kg=annual_usage_kg, fc_capacity_kw=fc_capacity_kw, utilization=utilization, capex_fc=capex_fc, om_rate_fc=om_rate_fc, discount_rate=discount_rate, lifetime_years=lifetime_years)
    base_val = calc_fuel_cell_economics(**base_kw)["total_lcoe"]
    cases = [
        ("수소 도입가격 (원/kg)", "p_h2", max(0.0, p_h2 * (1 - pct)), p_h2 * (1 + pct)),
        ("발전 효율 (%)", "eta_fc", max(0.05, eta_fc * (1 - pct)), min(0.95, eta_fc * (1 + pct))),
        ("운송·저장비 (원/kg)", "c_trans", max(0.0, c_trans * (1 - pct)), c_trans * (1 + pct)),
    ]
    if fc_capacity_kw is not None and capex_fc > 0:
        cases.extend([
            ("발전 설비 CAPEX (원)", "capex_fc", max(0.0, capex_fc * (1 - pct)), capex_fc * (1 + pct)),
            ("설비 가동률 (%)", "utilization", max(0.05, utilization * (1 - pct)), min(1.0, utilization * (1 + pct))),
            ("할인율 (%)", "discount_rate", max(0.0, discount_rate * (1 - pct)), discount_rate * (1 + pct)),
        ])

    rows = []
    for label, key, lo, hi in cases:
        kw_lo, kw_hi = dict(base_kw), dict(base_kw)
        kw_lo[key], kw_hi[key] = lo, hi
        v_lo = calc_fuel_cell_economics(**kw_lo)["total_lcoe"]
        v_hi = calc_fuel_cell_economics(**kw_hi)["total_lcoe"]
        rows.append({"변수": label, "하한 단가": min(v_lo, v_hi), "상한 단가": max(v_lo, v_hi), "기준 단가": base_val, "변동폭": abs(v_hi - v_lo)})
    return pd.DataFrame(rows).sort_values("변동폭", ascending=False).reset_index(drop=True)


def run_electrolyzer_sensitivity(
    elec_price: float, elec_kwh_per_kg: float, elec_capacity_kw: float,
    elec_utilization: float, capex_elec: float, fixed_om_annual: float,
    discount_rate: float, lifetime_years: float, pct: float = 0.20,
) -> pd.DataFrame:
    base_res = calc_electrolyzer_cost(elec_price, elec_kwh_per_kg, elec_capacity_kw, elec_utilization, capex_elec, fixed_om_annual, discount_rate, lifetime_years)
    base_val = base_res["total_per_kg"]
    c_elec = base_res["power_per_kg"]

    rows = [{
        "변수": "전해조 SEC (전력비만 반영, ±20%)",
        "하한 단가": base_val + c_elec * ((1.0 - pct) - 1.0),
        "상한 단가": base_val + c_elec * ((1.0 + pct) - 1.0),
        "기준 단가": base_val,
        "변동폭": abs(c_elec * 2 * pct),
    }]
    cases = [
        ("전력단가 (원/kWh)", "elec_price", max(0.0, elec_price * (1 - pct)), elec_price * (1 + pct)),
        ("수전해 CAPEX (원)", "capex_elec", max(0.0, capex_elec * (1 - pct)), capex_elec * (1 + pct)),
        ("수전해 가동률 (%)", "elec_utilization", max(0.05, elec_utilization * (1 - pct)), min(1.0, elec_utilization * (1 + pct))),
    ]
    for label, key, lo, hi in cases:
        kw_lo = dict(elec_price=elec_price, elec_kwh_per_kg=elec_kwh_per_kg, elec_capacity_kw=elec_capacity_kw, elec_utilization=elec_utilization, capex_elec=capex_elec, fixed_om_annual=fixed_om_annual, discount_rate=discount_rate, lifetime_years=lifetime_years)
        kw_hi = dict(kw_lo)
        kw_lo[key], kw_hi[key] = lo, hi
        v_lo = calc_electrolyzer_cost(**kw_lo)["total_per_kg"]
        v_hi = calc_electrolyzer_cost(**kw_hi)["total_per_kg"]
        rows.append({"변수": label, "하한 단가": min(v_lo, v_hi), "상한 단가": max(v_lo, v_hi), "기준 단가": base_val, "변동폭": abs(v_hi - v_lo)})
    return pd.DataFrame(rows).sort_values("변동폭", ascending=False).reset_index(drop=True)