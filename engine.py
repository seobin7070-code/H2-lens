import numpy as np
import pandas as pd

LHV_KWH_PER_KG = 33.33  # 물리 상수 (확인)
CLEAN_H2_LIMIT = 4.0    # 국내 청정수소 인증 기준 kgCO2e/kgH2 (확인, 전력거래소 공고 보도)

GRID_EF_INFO = {
    "value": 0.4173,
    "unit": "kgCO2eq/kWh",
    "year": 2023,
    "published": "2025-12",
    "source": "온실가스종합정보센터(GIR) 국가 승인 전력배출계수",
    "status": "확인",
}

CHPS_REF_PRICE = {
    "min": 470.0,
    "max": 477.0,
    "mid": 473.5,
    "status": "참고 정보 (2024 청정수소발전시장 낙찰가 보도 기준)",
}

# 운송 방식 프리셋 (가정값 — 사용자가 직접 수정 가능)
TRANSPORT_MODES = {
    "국내 배관망 (울산 산단 내)": {"c_trans": 200.0, "ef_trans": 0.1, "status": "가정 (배관 압송)"},
    "고압 튜브트레일러 (국내)": {"c_trans": 800.0, "ef_trans": 0.6, "status": "가정 (트럭 운송)"},
    "액화수소 (국내·수입)": {"c_trans": 1500.0, "ef_trans": 1.2, "status": "가정 (액화·운송)"},
    "암모니아 크래킹 (해외 수입)": {"c_trans": 2000.0, "ef_trans": 1.8, "status": "가정 (해상운송·크래킹)"},
}

# 활용 기술 프리셋 (가정값)
POWER_TECH_PRESETS = {
    "수소 연료전지 (Fuel Cell)": {"default_eta": 55.0, "status": "가정 (LHV 기준 55%)"},
    "수소 터빈 (가스터빈 복합)": {"default_eta": 58.0, "status": "가정 (복합발전 LHV 기준 58%)"},
}

HYDROGEN_PRESETS = {
    "부생수소 (울산 석화공정)": {
        "ef_prod": 10.5,
        "ef_status": "가정 (그레이 범위 9~12 참고)",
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
        "ef_prod": 0.5,
        "ef_status": "미확인 (가정값, 검증 필요)",
        "default_price": 9000.0,
        "price_status": "가정 (미확인)",
        "is_electrolytic": True,
        "uses_grid": False,
    },
    "핑크 (원자력 수전해)": {
        "ef_prod": 0.5,
        "ef_status": "미확인 (가정값, 검증 필요)",
        "default_price": 7500.0,
        "price_status": "가정 (미확인)",
        "is_electrolytic": True,
        "uses_grid": False,
    },
    "옐로우 (계통전력 수전해)": {
        "ef_prod": 55.0 * GRID_EF_INFO["value"],
        "ef_status": f"계산값 (계통 {GRID_EF_INFO['value']} {GRID_EF_INFO['unit']}, {GRID_EF_INFO['year']}년 GIR)",
        "default_price": 8000.0,
        "price_status": "가정 (미확인)",
        "is_electrolytic": True,
        "uses_grid": True,
    },
}


def calc_crf(discount_rate: float, lifetime_years: float) -> float:
    if lifetime_years <= 0:
        raise ValueError("설비 수명(년)은 0보다 커야 합니다.")
    if discount_rate < 0:
        raise ValueError("할인율은 0 이상이어야 합니다.")
    if discount_rate == 0:
        return 1.0 / lifetime_years
    factor = (1.0 + discount_rate) ** lifetime_years
    return (discount_rate * factor) / (factor - 1.0)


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
    elec_kwh_per_kg: float = 55.0,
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
        return {"valid": False, "message": f"수전해 전력소비량은 물리적 하한({LHV_KWH_PER_KG} kWh/kg) 이상이어야 합니다."}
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


def calc_carbon_fc(
    ef_prod: float,
    effective_usage_kg: float,
    eta_fc: float,
    uses_grid: bool = False,
    elec_kwh_per_kg: float = 55.0,
    ef_grid: float = GRID_EF_INFO["value"],
    ef_trans: float = 0.0,
) -> dict:
    if eta_fc <= 0 or eta_fc > 1.0:
        return {"valid": False, "message": "발전 효율은 0% 초과 100% 이하이어야 합니다."}
    if ef_prod < 0 or ef_grid < 0 or ef_trans < 0 or effective_usage_kg <= 0:
        return {"valid": False, "message": "배출계수(>=0)와 사용량(>0)을 확인하세요."}

    ef_prod_only = (elec_kwh_per_kg * ef_grid) if uses_grid else ef_prod
    ef_effective = ef_prod_only + ef_trans
    annual_co2_kg = effective_usage_kg * ef_effective
    co2_per_kwh = ef_effective / (LHV_KWH_PER_KG * eta_fc)

    return {
        "valid": True,
        "ef_prod_only": ef_prod_only,
        "ef_trans": ef_trans,
        "ef_per_kg": ef_effective,
        "co2_per_kwh": co2_per_kwh,
        "annual_co2_ton": annual_co2_kg / 1000.0,
        "clean_h2_certified": ef_effective <= CLEAN_H2_LIMIT,
    }


def calc_payback(
    capex_fc: float,
    alt_power_price: float,
    fuel_lcoe: float,
    annual_gen_kwh: float,
    annual_om_cost: float,
    discount_rate: float,
    lifetime_years: float,
) -> dict:
    annual_net_cf = (alt_power_price - fuel_lcoe) * annual_gen_kwh - annual_om_cost
    if capex_fc <= 0:
        return {"valid": True, "simple_payback": 0.0, "discounted_payback": 0.0, "annual_net_cf": annual_net_cf, "exceeds_life": False}
    if annual_net_cf <= 0:
        return {"valid": False, "simple_payback": None, "discounted_payback": None, "annual_net_cf": annual_net_cf, "exceeds_life": True}

    simple_pb = capex_fc / annual_net_cf
    cum_pv = 0.0
    disc_pb = None
    for yr in range(1, int(lifetime_years) + 1):
        pv_cf = annual_net_cf / ((1.0 + discount_rate) ** yr)
        if cum_pv + pv_cf >= capex_fc:
            disc_pb = (yr - 1) + (capex_fc - cum_pv) / pv_cf
            break
        cum_pv += pv_cf

    return {
        "valid": True,
        "simple_payback": simple_pb,
        "discounted_payback": disc_pb,
        "annual_net_cf": annual_net_cf,
        "exceeds_life": disc_pb is None or simple_pb > lifetime_years,
    }


def calc_transition_gap(
    base_price: float, base_ef: float, clean_price: float, clean_ef: float,
    c_trans: float, eta_fc: float, annual_usage_kg: float
) -> dict:
    base_fc = calc_fuel_cell_economics(base_price, c_trans, eta_fc, annual_usage_kg=annual_usage_kg)
    clean_fc = calc_fuel_cell_economics(clean_price, c_trans, eta_fc, annual_usage_kg=annual_usage_kg)
    if not base_fc["valid"] or not clean_fc["valid"]:
        return {"valid": False}

    cost_increase_yr = clean_fc["annual_fuel_cost"] - base_fc["annual_fuel_cost"]
    co2_reduction_ton = (base_ef - clean_ef) * annual_usage_kg / 1000.0
    mac_per_ton = (cost_increase_yr / co2_reduction_ton) if co2_reduction_ton > 0 else None

    return {
        "valid": True,
        "cost_increase_yr": cost_increase_yr,
        "co2_reduction_ton": co2_reduction_ton,
        "mac_per_ton": mac_per_ton,
        "lcoe_diff": clean_fc["fuel_lcoe"] - base_fc["fuel_lcoe"],
    }


def reverse_h2_price_for_lcoe(target_lcoe: float, c_trans: float, eta_fc: float) -> dict:
    if eta_fc <= 0 or eta_fc > 1.0:
        return {"achievable": False, "message": "발전 효율은 0% 초과 100% 이하이어야 합니다."}
    p_target = target_lcoe * LHV_KWH_PER_KG * eta_fc - c_trans
    if p_target < 0:
        return {
            "achievable": False,
            "p_h2_target": p_target,
            "message": "운송·저장비를 감안하면 해당 목표 발전단가는 달성이 어렵습니다.",
        }
    return {
        "achievable": True,
        "p_h2_target": p_target,
        "message": f"목표 발전단가({target_lcoe:,.0f}원/kWh) 달성을 위한 최대 수소 도입가는 {p_target:,.0f}원/kg입니다.",
    }


def run_fc_sensitivity(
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
    pct: float = 0.20,
) -> pd.DataFrame:
    base_kw = dict(
        p_h2=p_h2, c_trans=c_trans, eta_fc=eta_fc,
        annual_usage_kg=annual_usage_kg, fc_capacity_kw=fc_capacity_kw,
        utilization=utilization, capex_fc=capex_fc, om_rate_fc=om_rate_fc,
        discount_rate=discount_rate, lifetime_years=lifetime_years,
    )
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
        rows.append({
            "변수": label,
            "하한 단가": min(v_lo, v_hi),
            "상한 단가": max(v_lo, v_hi),
            "기준 단가": base_val,
            "변동폭": abs(v_hi - v_lo),
        })
    return pd.DataFrame(rows).sort_values("변동폭", ascending=False).reset_index(drop=True)


def run_electrolyzer_sensitivity(
    elec_price: float,
    elec_kwh_per_kg: float,
    elec_capacity_kw: float,
    elec_utilization: float,
    capex_elec: float,
    fixed_om_annual: float,
    discount_rate: float,
    lifetime_years: float,
    pct: float = 0.20,
) -> pd.DataFrame:
    base_kw = dict(
        elec_price=elec_price, elec_kwh_per_kg=elec_kwh_per_kg,
        elec_capacity_kw=elec_capacity_kw, elec_utilization=elec_utilization,
        capex_elec=capex_elec, fixed_om_annual=fixed_om_annual,
        discount_rate=discount_rate, lifetime_years=lifetime_years,
    )
    base_val = calc_electrolyzer_cost(**base_kw)["total_per_kg"]
    cases = [
        ("전력단가 (원/kWh)", "elec_price", max(0.0, elec_price * (1 - pct)), elec_price * (1 + pct)),
        ("수전해 전력소비량 (kWh/kg)", "elec_kwh_per_kg", max(LHV_KWH_PER_KG, elec_kwh_per_kg * (1 - pct)), elec_kwh_per_kg * (1 + pct)),
        ("수전해 CAPEX (원)", "capex_elec", max(0.0, capex_elec * (1 - pct)), capex_elec * (1 + pct)),
        ("수전해 가동률 (%)", "elec_utilization", max(0.05, elec_utilization * (1 - pct)), min(1.0, elec_utilization * (1 + pct))),
    ]
    rows = []
    for label, key, lo, hi in cases:
        kw_lo, kw_hi = dict(base_kw), dict(base_kw)
        kw_lo[key], kw_hi[key] = lo, hi
        v_lo = calc_electrolyzer_cost(**kw_lo)["total_per_kg"]
        v_hi = calc_electrolyzer_cost(**kw_hi)["total_per_kg"]
        rows.append({
            "변수": label,
            "하한 단가": min(v_lo, v_hi),
            "상한 단가": max(v_lo, v_hi),
            "기준 단가": base_val,
            "변동폭": abs(v_hi - v_lo),
        })
    return pd.DataFrame(rows).sort_values("변동폭", ascending=False).reset_index(drop=True)