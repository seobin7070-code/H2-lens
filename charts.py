import numpy as np
import plotly.graph_objects as go
from engine import LHV_KWH_PER_KG


def plot_types_scatter(df_comp, title: str | None = None):
    """수소 생산 경로별 발전단가(원/kWh) vs 탄소배출량(kgCO2e/kWh) 비교 차트"""
    status_col = next(
        (c for c in ["청정기준 판정", "청정 판정", "청정인증"] if c in df_comp.columns),
        None,
    )
    if status_col is not None:
        status_series = df_comp[status_col].map(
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

    name_col = next(
        (c for c in ["수소 종류", "경로", "생산 경로"] if c in df_comp.columns),
        df_comp.columns[0],
    )
    x_col = next(
        (c for c in df_comp.columns if "kWh" in c and ("배출" in c or "CO2" in c)),
        df_comp.columns[1],
    )
    y_col = next(
        (c for c in df_comp.columns if "원/kWh" in c),
        df_comp.columns[2] if len(df_comp.columns) > 2 else df_comp.columns[1],
    )

    is_sel = df_comp[name_col].astype(str).str.startswith("★")
    sizes = [18 if sel else 13 for sel in is_sel]
    symbols = ["star" if sel else "circle" for sel in is_sel]

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=df_comp[x_col],
            y=df_comp[y_col],
            mode="markers+text",
            text=df_comp[name_col].astype(str).str.replace("★ ", "", regex=False).str.split(" ").str[0],
            textposition="top center",
            marker=dict(size=sizes, symbol=symbols, color=colors, line=dict(width=1.5, color="#1f2937")),
            customdata=df_comp[name_col],
            hovertemplate="<b>%{customdata}</b><br>배출량: %{x:.3f} kgCO₂e/kWh<br>발전단가: %{y:,.1f} 원/kWh<extra></extra>",
        )
    )
    fig.update_layout(
        title=title or "수소 경로별 발전단가 vs 탄소배출량 (초록: 청정 충족 / 주황: 경계·의존 / 빨강: 미충족)",
        xaxis_title="발전량 기준 탄소배출량 (kgCO₂e/kWh)",
        yaxis_title="연료비 기준 발전단가 (원/kWh)",
        height=420,
        margin=dict(l=40, r=20, t=50, b=40),
    )
    return fig


def plot_tornado(
    df_sens,
    title: str = "주요 변수 ±20% 변동 시 민감도",
    x_label: str = "원/kWh",
):
    """민감도 토네이도 차트 (발전단가 / 수전해 LCOH 공용)"""
    df = df_sens.iloc[::-1].copy()

    var_col = next((c for c in ["변수", "항목", "파라미터"] if c in df.columns), df.columns[0])
    base_col = next((c for c in df.columns if "기준" in c), None)
    low_col = next((c for c in df.columns if "하한" in c), None)
    high_col = next((c for c in df.columns if "상한" in c), None)

    base = float(df[base_col].iloc[0]) if base_col else 0.0

    if low_col:
        low_s = df[low_col].astype(float)
        low_diff = np.where(low_s < 0, low_s, low_s - base)
    else:
        low_diff = np.zeros(len(df))

    if high_col:
        high_s = df[high_col].astype(float)
        high_diff = np.where(high_s < base * 0.5, high_s, high_s - base)
    else:
        high_diff = np.zeros(len(df))

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            y=df[var_col],
            x=low_diff,
            base=base,
            orientation="h",
            name="하한 (-20% 변동)",
            marker_color="#2563eb",
        )
    )
    fig.add_trace(
        go.Bar(
            y=df[var_col],
            x=high_diff,
            base=base,
            orientation="h",
            name="상한 (+20% 변동)",
            marker_color="#dc2626",
        )
    )
    fig.add_vline(x=base, line_dash="dash", line_color="#111827")
    fig.update_layout(
        title=title,
        xaxis_title=x_label,
        barmode="overlay",
        height=340,
        margin=dict(l=40, r=20, t=50, b=40),
    )
    return fig


def plot_feasible_zone(c_trans: float, target_lcoe: float, cur_p_h2: float, cur_eta: float, **kwargs):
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