import numpy as np
import plotly.graph_objects as go
from engine import CHPS_REF_PRICE, LHV_KWH_PER_KG


def plot_7types_scatter(df_comp, y_col: str = "발전단가(원/kWh)"):
    colors = ["#16a34a" if cert else "#dc2626" for cert in df_comp["청정인증_bool"]]
    fig = go.Figure()
    fig.add_hrect(
        y0=CHPS_REF_PRICE["min"],
        y1=CHPS_REF_PRICE["max"],
        fillcolor="#fef3c7",
        opacity=0.6,
        line_width=1,
        line_color="#d97706",
        annotation_text="2024 청정수소발전시장 낙찰가(470~477원/kWh, 참고)",
        annotation_position="top left",
    )
    fig.add_trace(
        go.Scatter(
            x=df_comp["탄소배출(kgCO2/kWh)"],
            y=df_comp[y_col],
            mode="markers+text",
            text=df_comp["수소 종류"].str.split(" ").str[0],
            textposition="top center",
            marker=dict(size=14, color=colors, line=dict(width=1.5, color="#1f2937")),
            hovertemplate="<b>%{text}</b><br>배출량: %{x:.3f} kgCO2/kWh<br>단가: %{y:,.1f} 원/kWh<extra></extra>",
        )
    )
    fig.update_layout(
        title=f"수소 생산 방식별 {y_col} vs 탄소배출량 (초록: ≤4kgCO₂e/kg 기준 충족)",
        xaxis_title="발전량 기준 탄소배출량 (kgCO₂eq/kWh)",
        yaxis_title=y_col,
        height=430,
        margin=dict(l=40, r=20, t=55, b=40),
    )
    return fig


def plot_tornado(df_sens, title: str, unit_label: str = "원/kWh"):
    df = df_sens.iloc[::-1]
    base = df["기준 단가"].iloc[0]
    fig = go.Figure()
    fig.add_trace(go.Bar(y=df["변수"], x=df["하한 단가"] - base, base=base, orientation="h", name="하한 (-20%)", marker_color="#2563eb"))
    fig.add_trace(go.Bar(y=df["변수"], x=df["상한 단가"] - base, base=base, orientation="h", name="상한 (+20%)", marker_color="#dc2626"))
    fig.add_vline(x=base, line_dash="dash", line_color="#111827")
    fig.update_layout(title=title, xaxis_title=f"단가 ({unit_label})", barmode="overlay", height=360, margin=dict(l=40, r=20, t=50, b=40))
    return fig


def plot_feasible_zone(c_trans: float, target_lcoe: float, cur_p_h2: float, cur_eta: float):
    p_grid = np.linspace(2000, 12000, 50)
    eta_grid = np.linspace(0.35, 0.70, 50)
    z = np.zeros((len(eta_grid), len(p_grid)))
    for i, eta in enumerate(eta_grid):
        for j, p in enumerate(p_grid):
            z[i, j] = (p + c_trans) / (LHV_KWH_PER_KG * eta)

    fig = go.Figure()
    fig.add_trace(go.Contour(x=p_grid, y=eta_grid * 100, z=z, colorscale="RdYlGn_r", contours=dict(start=150, end=800, size=50, showlabels=True), colorbar=dict(title="원/kWh")))
    fig.add_trace(go.Scatter(x=target_lcoe * LHV_KWH_PER_KG * eta_grid - c_trans, y=eta_grid * 100, mode="lines", name=f"목표 {target_lcoe:,.0f}원/kWh", line=dict(color="#111827", width=3, dash="dash")))
    fig.add_trace(go.Scatter(x=CHPS_REF_PRICE["mid"] * LHV_KWH_PER_KG * eta_grid - c_trans, y=eta_grid * 100, mode="lines", name=f"CHPS 참고({CHPS_REF_PRICE['mid']}원/kWh)", line=dict(color="#d97706", width=2, dash="dot")))
    fig.add_trace(go.Scatter(x=[cur_p_h2], y=[cur_eta * 100], mode="markers+text", text=["현재 조건"], textposition="top right", name="현재 조건", marker=dict(size=14, color="#2563eb", symbol="star")))
    fig.update_layout(title=f"목표 발전단가({target_lcoe:,.0f}원/kWh) 실현 가능 영역", xaxis_title="수소 도입가격 (원/kg)", yaxis_title="연료전지 LHV 효율 (%)", xaxis=dict(range=[2000, 12000]), yaxis=dict(range=[35, 70]), height=430, margin=dict(l=40, r=20, t=50, b=40))
    return fig