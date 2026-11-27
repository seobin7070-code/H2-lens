import numpy as np
import plotly.graph_objects as go
from engine import LHV_KWH_PER_KG


def plot_types_scatter(df_comp):
    """수소 생산 경로별 발전단가(원/kWh) vs 탄소배출량(kgCO2e/kWh) 비교 차트"""
    # 청정기준 판정(문자열 또는 bool)에 따른 색상 분기
    if "청정기준 판정" in df_comp.columns:
        status_series = df_comp["청정기준 판정"].astype(str)
    elif "청정인증" in df_comp.columns:
        status_series = df_comp["청정인증"].map(
            lambda v: "충족" if v is True else ("미충족" if v is False else str(v))
        )
    else:
        status_series = ["기타"] * len(df_comp)

    colors = []
    for s in status_series:
        if "충족" in s and "미충족" not in s:
            colors.append("#16a34a")  # 초록 (충족)
        elif "경계" in s or "의존" in s:
            colors.append("#f59e0b")  # 주황 (방법론 의존 / 경계)
        else:
            colors.append("#dc2626")  # 빨강 (미충족)

    x_col = "탄소배출(kgCO2/kWh)" if "탄소배출(kgCO2/kWh)" in df_comp.columns else "탄소배출(kgCO2e/kWh)"
    y_col = "발전단가(원/kWh)"

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=df_comp[x_col],
            y=df_comp[y_col],
            mode="markers+text",
            text=df_comp["수소 종류"].astype(str).str.split(" ").str[0],
            textposition="top center",
            marker=dict(size=14, color=colors, line=dict(width=1.5, color="#1f2937")),
            customdata=df_comp["수소 종류"],
            hovertemplate="<b>%{customdata}</b><br>배출량: %{x:.3f} kgCO₂e/kWh<br>발전단가: %{y:,.1f} 원/kWh<extra></extra>",
        )
    )
    fig.update_layout(
        title="수소 경로별 발전단가 vs 탄소배출량 (초록: 청정 충족 / 주황: 경계·의존 / 빨강: 미충족)",
        xaxis_title="발전량 기준 탄소배출량 (kgCO₂e/kWh)",
        yaxis_title="연료비 기준 발전단가 (원/kWh)",
        height=420,
        margin=dict(l=40, r=20, t=50, b=40),
    )
    return fig


def plot_tornado(df_sens):
    """민감도 토네이도 차트"""
    df = df_sens.iloc[::-1]
    base = df["기준 발전단가"].iloc[0]
    low_vals = df["하한 원가"] if "하한 원가" in df.columns else (df["하한 발전단가"] - base)
    high_vals = df["상한 발전단가"] - base

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            y=df["변수"],
            x=low_vals,
            base=base,
            orientation="h",
            name="하한 (-20% 변동)",
            marker_color="#2563eb",
        )
    )
    fig.add_trace(
        go.Bar(
            y=df["변수"],
            x=high_vals,
            base=base,
            orientation="h",
            name="상한 (+20% 변동)",
            marker_color="#dc2626",
        )
    )
    fig.add_vline(x=base, line_dash="dash", line_color="#111827")
    fig.update_layout(
        title="주요 변수 ±20% 변동 시 발전단가 민감도 (원/kWh)",
        xaxis_title="발전단가 (원/kWh)",
        barmode="overlay",
        height=340,
        margin=dict(l=40, r=20, t=50, b=40),
    )
    return fig


def plot_feasible_zone(c_trans: float, target_lcoe: float, cur_p_h2: float, cur_eta: float):
    """수소 도입가격 × 발전 효율 2차원 목표 발전단가 달성 영역 히트맵 (LHV = 33.31 고정)"""
    p_grid = np.linspace(2000, 12000, 50)
    eta_grid = np.linspace(0.35, 0.70, 50)
    z = np.zeros((len(eta_grid), len(p_grid)))
    for i, eta in enumerate(eta_grid):
        for j, p in enumerate(p_grid):
            z[i, j] = (p + c_trans) / (LHV_KWH_PER_KG * eta)

    fig = go.Figure()
    fig.add_trace(
        go.Contour(
            x=p_grid,
            y=eta_grid * 100,
            z=z,
            colorscale="RdYlGn_r",
            contours=dict(start=150, end=800, size=50, showlabels=True),
            colorbar=dict(title="원/kWh"),
        )
    )
    p_line = target_lcoe * LHV_KWH_PER_KG * eta_grid - c_trans
    fig.add_trace(
        go.Scatter(
            x=p_line,
            y=eta_grid * 100,
            mode="lines",
            name=f"목표 {target_lcoe:,.0f}원/kWh 경계",
            line=dict(color="#111827", width=3, dash="dash"),
        )
    )
    fig.add_trace(
        go.Scatter(
            x=[cur_p_h2],
            y=[cur_eta * 100],
            mode="markers+text",
            text=["현재 조건"],
            textposition="top right",
            name="현재 조건",
            marker=dict(size=14, color="#2563eb", symbol="star"),
        )
    )
    fig.update_layout(
        title=f"목표 발전단가({target_lcoe:,.0f}원/kWh) 실현 가능 영역 (좌상단 초록 영역이 유리)",
        xaxis_title="수소 도입가격 (원/kg)",
        yaxis_title="발전 LHV 효율 (%)",
        xaxis=dict(range=[2000, 12000]),
        yaxis=dict(range=[35, 70]),
        height=430,
        margin=dict(l=40, r=20, t=50, b=40),
    )
    return fig