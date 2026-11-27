import numpy as np
import pandas as pd
from scipy.optimize import brentq

LHV_KWH_PER_KG = 33.33  # 물리 상수 (확인)
CLEAN_H2_LIMIT = 4.0    # 국내 청정수소 인증 기준 kgCO2e/kgH2 (확인)

# 명세서 6절 기반 7종 수소 기준 데이터 (확인 / 가정 / 미확인 상태 구분)
HYDROGEN_PRESETS = {
    "그레이 (SMR)": {
        "ef_prod": 10.5, "ef_range": "9~12", "ef_status": "확인 (Volvo·Horizon 참고범위)",
        "default_price": 4500.0, "price_status": "미확인 (가정값)",
        "is_electrolytic": False,
    },
    "블루 (SMR+CCS)": {
        "ef_prod": 2.25, "ef_range": "0.5~4", "ef_status": "확인 (Volvo·Belfer, CCS 효율 가정)",
        "default_price": 6500.0, "price_status": "미확인 (가정값)",
        "is_electrolytic": False,
    },
    "브라운/블랙 (석탄 가스화)": {
        "ef_prod": 19.0, "ef_range": "-", "ef_status": "미확인 (가정값, 검증 필요)",
        "default_price": 3500.0, "price_status": "미확인 (가정값)",
        "is_electrolytic": False,
    },
    "터콰이즈 (메탄 열분해)": {
        "ef_prod": 3.0, "ef_range": "-", "ef_status": "미확인 (가정값, 검증 필요)",
        "default_price": 7000.0, "price_status": "미확인 (가정값)",
        "is_electrolytic": False,
    },
    "그린 (재생에너지 수전해)": {
        "ef_prod": 0.5, "ef_range": "-", "ef_status": "미확인 (가정값, 검증 필요)",
        "default_price": 9000.0, "price_status": "미확인 (가정값)",
        "is_electrolytic": True,
    },
    "핑크 (원자력 수전해)": {
        "ef_prod": 0.5, "ef_range": "-", "ef_status": "미확인 (가정값, 검증 필요)",
        "default_price": 7500.0, "price_status": "미확인 (가정값)",
        "is_electrolytic": True,
    },
    "옐로우 (계통전력 수전해)": {
        "ef_prod": 22.95, "ef_range": "전력소비량×배출계수", "ef_status": "계산값 (국내 계통 배출계수 적용 시)",
        "default_price": 8000.0, "price_status": "미확인 (가정값)",
        "is_electrolytic": True,
    },
}


def calc_crf(discount_rate: float, lifetime_years: float) -> float:
    """자본회수계수 CRF = r(1+r)^n / ((1+r)^n - 1)"""
    if lifetime_years <= 0:
        return 0.0
    if discount_rate <= 0:
        return 1.0 / lifetime_years
    factor = (1.0 + discount_rate) ** lifetime_years
    return (discount_rate * factor) / (factor - 1.0)


def calc_fuel_cell_economics(
    p_h2: float,
    c_trans: float,
    eta_fc: float,
    annual_usage_kg: float,
    capex_fc: float = 0.0,
    discount_rate: float = 0.05,
    lifetime_years: float = 15.0,
    utilization: float = 1.0,
) -> dict:
    """연료전지 발전량, 연료비 기준 발전단가(원/kWh) 및 기업모드 설비비 반영 단가"""
    if eta_fc <= 0 or annual_usage_kg <= 0:
        return {
            "valid": False,
            "message": "연료전지 효율(%)과 연간 사용량(kg)은 0보다 커야 계산할 수 있습니다.",
        }

    kwh_per_kg = LHV_KWH_PER_KG * eta_fc
    annual_gen_kwh = annual_usage_kg * kwh_per_kg * utilization
    if annual_gen_kwh <= 0:
        return {"valid": False, "message": "가동률은 0보다 커야 합니다."}

    fuel_lcoe = (p_h2 + c_trans) / kwh_per_kg  # 연료비 기준 발전단가 (원/kWh)
    annual_fuel_cost = (p_h2 + c_trans) * annual_usage_kg * utilization

    crf = calc_crf(discount_rate, lifetime_years)
    annual_capex_cost = capex_fc * crf
    total_lcoe = (annual_fuel_cost + annual_capex_cost) / annual_gen_kwh

    return {
        "valid": True,
        "kwh_per_kg": kwh_per_kg,
        "annual_gen_kwh": annual_gen_kwh,
        "fuel_lcoe": fuel_lcoe,
        "total_lcoe": total_lcoe,
        "annual_fuel_cost": annual_fuel_cost,
        "annual_capex_cost": annual_capex_cost,
        "crf": crf,
    }


def calc_electrolyzer_cost(
    elec_price: float = 100.0,
    elec_kwh_per_kg: float = 55.0,
    capex_elec: float = 0.0,
    fixed_om_annual: float = 0.0,
    annual_prod_kg: float = 100_000.0,
    discount_rate: float = 0.05,
    lifetime_years: float = 15.0,
) -> dict:
    """수전해 수소 원가 = (CAPEX × CRF + 고정 O&M) ÷ 연간 생산량 + (전력소비량 × 전력단가)"""
    if annual_prod_kg <= 0:
        return {"valid": False, "message": "연간 생산량은 0보다 커야 합니다."}
    crf = calc_crf(discount_rate, lifetime_years)
    fixed_per_kg = (capex_elec * crf + fixed_om_annual) / annual_prod_kg
    power_per_kg = elec_price * elec_kwh_per_kg
    return {
        "valid": True,
        "total_per_kg": fixed_per_kg + power_per_kg,
        "fixed_per_kg": fixed_per_kg,
        "power_per_kg": power_per_kg,
    }


def calc_carbon_fc(
    ef_prod: float,
    annual_usage_kg: float,
    eta_fc: float,
    use_grid_elec: bool = False,
    elec_kwh_per_kg: float = 55.0,
    ef_grid: float = 0.4173,
) -> dict:
    """생산 단계 및 연료전지 발전량 기준 탄소배출량(kgCO2/kg, kgCO2/kWh) 및 청정수소 판정"""
    if eta_fc <= 0:
        return {"valid": False, "message": "효율은 0보다 커야 합니다."}

    ef_effective = (elec_kwh_per_kg * ef_grid) if use_grid_elec else ef_prod
    annual_co2_kg = annual_usage_kg * ef_effective
    co2_per_kwh = ef_effective / (LHV_KWH_PER_KG * eta_fc)

    return {
        "valid": True,
        "ef_per_kg": ef_effective,
        "co2_per_kwh": co2_per_kwh,
        "annual_co2_ton": annual_co2_kg / 1000.0,
        "clean_h2_certified": ef_effective <= CLEAN_H2_LIMIT,
    }


def reverse_h2_price_for_lcoe(target_lcoe: float, c_trans: float, eta_fc: float) -> dict:
    """목표 발전단가(원/kWh) 달성을 위한 허용 수소 도입가격 역산"""
    if eta_fc <= 0:
        return {"achievable": False, "message": "효율이 0 이하입니다."}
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
    p_h2: float, c_trans: float, eta_fc: float, annual_usage_kg: float, pct: float = 0.20
) -> pd.DataFrame:
    """연료전지 발전단가 기준 민감도 분석 (±20%)"""
    base = calc_fuel_cell_economics(p_h2, c_trans, eta_fc, annual_usage_kg)["fuel_lcoe"]
    cases = [
        ("수소 도입가격 (원/kg)", "p_h2", max(0.0, p_h2 * (1 - pct)), p_h2 * (1 + pct)),
        ("연료전지 효율 (%)", "eta_fc", max(0.05, eta_fc * (1 - pct)), min(0.95, eta_fc * (1 + pct))),
        ("운송·저장비 (원/kg)", "c_trans", max(0.0, c_trans * (1 - pct)), c_trans * (1 + pct)),
    ]
    rows = []
    for label, key, lo, hi in cases:
        kw_lo = {"p_h2": p_h2, "c_trans": c_trans, "eta_fc": eta_fc, "annual_usage_kg": annual_usage_kg}
        kw_hi = dict(kw_lo)
        kw_lo[key], kw_hi[key] = lo, hi
        v_lo = calc_fuel_cell_economics(**kw_lo)["fuel_lcoe"]
        v_hi = calc_fuel_cell_economics(**kw_hi)["fuel_lcoe"]
        rows.append({
            "변수": label,
            "하한 발전단가": min(v_lo, v_hi),
            "상한 발전단가": max(v_lo, v_hi),
            "기준 발전단가": base,
            "변동폭": abs(v_hi - v_lo),
        })
    return pd.DataFrame(rows).sort_values("변동폭", ascending=False).reset_index(drop=True)


if __name__ == "__main__":
    # 명세서 8절 단위 검증: P_H2=8,000, C_trans=500, eta_FC=55% -> 약 464원/kWh
    fc = calc_fuel_cell_economics(8000, 500, 0.55, 100_000)
    print(f"[단위 검산] 연료비 발전단가: {fc['fuel_lcoe']:.1f} 원/kWh (명세서 기준: 약 464원/kWh)")

    # 명세서 8절 경계값 검증: 효율 0% 입력 시 에러 없이 처리
    edge = calc_fuel_cell_economics(8000, 500, 0.0, 100_000)
    print(f"[경계값 검산] 효율 0% 처리: valid={edge['valid']} / {edge['message']}")

    # 목표 발전단가 300원/kWh 역산 테스트
    rev = reverse_h2_price_for_lcoe(300, 500, 0.55)
    print(f"[역산 검산] {rev['message']}")
