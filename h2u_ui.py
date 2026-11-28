"""H2U visual layer. Assets are local. This module does not set analytical inputs."""
from base64 import b64encode
from html import escape
from pathlib import Path
import streamlit as st
from engine import HYDROGEN_PRESETS, POWER_TECH_PRESETS, TRANSPORT_MODES, calc_fuel_cell_economics

ASSETS = Path(__file__).resolve().parent / 'assets'
CSS = '''<style>
[data-testid="stMainBlockContainer"]{max-width:1380px;padding:3.8rem clamp(1.2rem,4vw,4.6rem) 4rem}
.hx,.hx *{box-sizing:border-box}.hx{font-family:Pretendard,'Malgun Gothic','Apple SD Gothic Neo',system-ui,sans-serif;word-break:keep-all;font-variant-numeric:tabular-nums}
.hx p,.hx h1,.hx h2,.hx h3{margin:0;padding:0;color:inherit}.hx .mono{font:600 11px/1.5 ui-monospace,Consolas,monospace;letter-spacing:.12em}
.hx-top{display:flex;align-items:center;gap:15px;padding:0 0 17px;border-bottom:1px solid #a6b1c0;color:#182940}.hx-logo{display:flex;align-items:center;gap:9px;font-size:31px;font-weight:800;letter-spacing:-.07em;line-height:1}.hx-logo i{display:inline-block;width:29px;height:27px;background:repeating-linear-gradient(115deg,transparent 0 4px,#2d55cd 4px 9px);transform:skewX(-6deg)}
.hx-top .sub{border-left:1px solid #aeb9c6;padding-left:14px;font-size:14px;font-weight:650}.hx-top .num{margin-left:auto;font:600 11px/1.5 ui-monospace,monospace;letter-spacing:.09em;color:#455a76}
.st-key-hx_front{background:#f8f8f5;border:1px solid #d2d9df;border-radius:18px;padding:clamp(18px,3vw,44px);color:#132943;overflow:hidden}
.st-key-hx_front [data-testid="stHorizontalBlock"]{align-items:center;gap:clamp(20px,3.5vw,60px)}
.hx-title{padding:16px 0 0;color:#142943}.hx-title .mono{color:#3459ac;display:flex;gap:10px;align-items:center}.hx-title .mono:before{content:'';width:24px;border-top:2px solid currentColor}
.hx-title h1{font-size:clamp(38px,4.6vw,74px);line-height:1.13;font-weight:800;letter-spacing:-.075em;margin:22px 0 18px}.hx-title h1 em{color:#254dc7;font-style:normal}.hx-title p{font-size:clamp(15px,1.35vw,19px);line-height:1.7;color:#425369;max-width:33em}
.hx-plate{margin:0}.hx-plate img{display:block;width:100%;height:auto;border-radius:8px;background:#102c57}.hx-plate small{display:block;margin-top:7px;font-size:11px;color:#495d75}.hx-fallback{display:grid;place-items:center;background:#173158;color:white;aspect-ratio:1080/736;border-radius:8px}
.st-key-hx_front [data-testid="stButton"] button{background:#244bd1!important;color:white!important;border:1px solid #244bd1!important;border-radius:8px;min-height:46px;padding:8px 22px;font-weight:700}.st-key-hx_front [data-testid="stButton"] button:hover{background:#18379c!important}.st-key-hx_front [data-testid="stButton"] button:focus-visible{outline:3px solid #eda44a;outline-offset:3px}
.hx-index{display:grid;grid-template-columns:1.15fr 1fr .9fr;gap:22px;border-top:1px solid #c0cad5;padding-top:21px;margin-top:10px;color:#192f4b}.hx-index article{min-width:0}.hx-index article+article{padding-left:19px;border-left:1px solid #cbd2db}.hx-index .mono{color:#476384}.hx-index h2{margin:6px 0;font-size:clamp(20px,2.15vw,34px);letter-spacing:-.055em;line-height:1.22;font-weight:750}.hx-index h2 small{font-size:.5em;letter-spacing:0}.hx-index p{font-size:13px;line-height:1.6;color:#445871}.hx-index img{width:100%;max-height:122px;object-fit:contain;background:#e5edfa;border-radius:5px;margin-top:6px;display:block}
.hx-band{display:flex;justify-content:space-between;align-items:end;gap:16px;color:#142943;background:#eaf0fc;border-top:3px solid #3155bc;border-radius:3px 3px 10px 10px;padding:20px 25px}.hx-band .mono{color:#3657a0}.hx-band h1{font-size:clamp(24px,3vw,38px);line-height:1.25;letter-spacing:-.05em;margin-top:5px}.hx-band .end{font-size:13px;color:#455775}
[data-testid="stMetric"]{padding:14px 16px;border:1px solid color-mix(in srgb,var(--text-color,currentColor) 18%,transparent);border-radius:9px;font-variant-numeric:tabular-nums}
[data-testid="stMetricValue"]{font-size:clamp(18px,1.55vw,28px)!important;letter-spacing:-.045em}[data-testid="stMetricValue"]>div{white-space:normal;overflow-wrap:anywhere}.stTabs [role="tablist"]{gap:8px;overflow-x:auto}.stTabs [role="tab"]{padding-inline:12px}.stTabs [role="tab"][aria-selected="true"]{font-weight:750}.stTabs [data-baseweb="tab-highlight"]{background:#4267d6}
[data-testid="stSidebar"] h2{font-size:1.06rem;letter-spacing:-.025em}
@media(max-width:760px){[data-testid="stMainBlockContainer"]{padding:3.3rem .8rem 2rem}.hx-top{gap:9px}.hx-top .sub{display:none}.hx-title h1{font-size:clamp(38px,9vw,56px);margin:13px 0}.hx-index{grid-template-columns:1fr;gap:15px}.hx-index article+article{padding:12px 0 0;border-left:0;border-top:1px solid #cbd2db}.hx-index img{max-height:155px}.hx-band .end{display:none}}
</style>'''

@st.cache_data(show_spinner=False)
def _data_uri(path, modified_ns):
    return 'data:image/png;base64,' + b64encode(Path(path).read_bytes()).decode('ascii')

def _image(name, alt):
    path=ASSETS/name
    if not path.is_file():
        return f'<div class="hx-fallback">{escape(alt)}</div>'
    return f'<img src="{_data_uri(str(path),path.stat().st_mtime_ns)}" alt="{escape(alt)}" />'

def _page(name):
    st.session_state['h2u_page']=name
    if name=='workspace': st.session_state['h2u_visited']=True

def style():
    st.html(CSS + "<style>" + (ASSETS.parent / "workbench.css").read_text(encoding="utf-8") + "</style>")

def home():
    hname,h=next(iter(HYDROGEN_PRESETS.items())); tname,t=next(iter(TRANSPORT_MODES.items())); pname,p=next(iter(POWER_TECH_PRESETS.items()))
    baseline=calc_fuel_cell_economics(p_h2=h['default_price'],c_trans=t['c_trans'],eta_fc=p['default_eta']/100,annual_usage_kg=100_000.0)
    value=f"{baseline['fuel_lcoe']:,.1f}" if baseline['valid'] else '—'
    with st.container(key='hx_front'):
        st.html('<header class="hx hx-top"><strong class="hx-logo"><i aria-hidden="true"></i>H2U</strong><span class="sub">울산 수소 전환 의사결정 플랫폼</span><span class="num">FIELD ATLAS &nbsp; / &nbsp; 01</span></header>')
        left,right=st.columns([1,1.08],gap='medium')
        with left:
            st.html('<section class="hx hx-title"><div class="mono">ULSAN &nbsp; / &nbsp; HYDROGEN ECONOMICS</div><h1>수소 전환,<br><em>얼마면 될까?</em></h1><p>울산의 부생수소에서 수전해까지. 아홉 가지 조달 경로를 같은 조건에서 비교하고, 목표 발전단가에 맞는 도입가격을 찾으세요.</p></section>')
            st.button('분석 워크스페이스 열기  →',key='hx_open',on_click=_page,args=('workspace',))
        with right:
            st.html('<figure class="hx hx-plate">'+_image('port.png','저장탱크와 배관을 내려다본 산업항 개념도')+'<small>도판 01 · 울산 산업항을 모티프로 한 개념도이며 실제 시설 배치가 아닙니다.</small></figure>')
        st.html(f'''<section class="hx hx-index"><article><div class="mono">01 &nbsp; / &nbsp; 기준 시나리오</div><h2>{value} <small>원/kWh</small></h2><p>연료·운송비 기준 · 설비비와 O&M 제외<br>{escape(hname)} · 도입가 {h['default_price']:,.0f}원/kg ({escape(h['price_status'])})</p></article><article><div class="mono">02 &nbsp; / &nbsp; 적용 조건</div><h2>효율 {p['default_eta']:g}<small>% · LHV</small></h2><p>{escape(pname)}<br>{escape(tname)} · 운송비 {t['c_trans']:,.0f}원/kg<br>기본 프리셋 예시이며 실제 견적이 아닙니다.</p></article><article><div class="mono">03 &nbsp; / &nbsp; 수전해 도판</div>{_image('stack.png','전해조 셀 스택 분해 개념도')}</article></section>''')

def work_header():
    with st.container(key='wb_nav'):
        left,right=st.columns([5,1])
        with left:
            st.html('<div class="wb-path"><b>H2U</b><i>/</i>워크스페이스</div>')
        with right:
            st.button('← 시작 화면',key='hx_back',on_click=_page,args=('home',))


def sidebar_brand():
    st.html('<div class="wb-brand"><span class="wb-sign" aria-hidden="true"><i></i><i></i><i></i></span><div><strong>H2U</strong><small>수소 전환 의사결정 플랫폼</small></div></div>')


def workspace_banner(mode, boundary, technology, efficiency):
    labels = [mode, boundary, f"{technology} · 효율 {efficiency:g}%"]
    chips = ''.join(f'<span>{escape(label)}</span>' for label in labels)
    st.html('<header class="wb-cover"><div class="wb-art" aria-hidden="true">'+_image('workbench.png','')+'</div><div><div class="wb-cap">ULSAN &nbsp;/&nbsp; HYDROGEN ANALYTICS</div><h1>수소 전환 분석</h1><div class="wb-chips">'+chips+'</div></div></header>')


def route(workspace, *, native_header=True):
    """Once entered, keep all original widgets mounted, including while viewing Home."""
    style()
    on_home=st.session_state.get('h2u_page','home')!='workspace'
    if on_home:
        st.html('<style>.st-key-hx_workbody,section[data-testid="stSidebar"],[data-testid="stSidebarCollapsedControl"],[data-testid="stExpandSidebarButton"]{display:none!important}</style>')
        home()
        if not st.session_state.get('h2u_visited'): return
    with st.container(key='hx_workbody'):
        if native_header: work_header()
        workspace()
