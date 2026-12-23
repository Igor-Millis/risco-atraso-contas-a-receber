"""Design system da web app + coisas compartilhadas entre as duas abas.

Referência estética: o site da AEVO. Fundo claro, texto grafite, laranja como única cor de
destaque, títulos em Nunito bem pesada com a palavra-chave em laranja, etiqueta em caixa alta
acima de cada seção, cards claros de canto arredondado e uma faixa escura com brilho laranja
no topo. É só referência visual: o app não usa logo nem se apresenta como produto da empresa.

Cores dos gráficos conferidas com o validador de paleta contra o fundo branco:
  - o laranja da marca (#F2722A) fica 2,9:1 no branco; marcas e botões usam #D9661F (3,6:1)
    e texto pequeno em laranja usa #B6561F (4,8:1);
  - classes de risco e faixas de aging são ordenadas, então levam uma rampa de uma cor só;
  - histórico de pagamento: teal escuro x laranja x cinza (passou no teste de daltonismo).
"""

from __future__ import annotations

import html

import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

from client import ApiClient, ApiError
from painel import brl, brl_k, to_frame  # noqa: F401  (reexportados para as páginas)

# ---------------------------------------------------------------- paleta
WHITE = "#FFFFFF"
PEACH_1 = "#FEF8F4"
PEACH_2 = "#FEF1EA"
PEACH_3 = "#FCDCCA"
DARK = "#19181B"
DARK_2 = "#262529"
INK = "#333137"
INK_2 = "#5C5A61"
INK_3 = "#6A686E"
LINE = "#EBEAEB"
LINE_STRONG = "#CCCBCD"
BRAND = "#F2722A"        # decorativo e sobre fundo escuro
ORANGE = "#D9661F"       # marcas de gráfico e botões
ORANGE_TEXT = "#B6561F"  # texto pequeno em laranja
TEAL = "#0E7C6C"
GRAY = "#99989B"         # contexto (sempre com rótulo)

RISK_ORDER = ["alto", "médio", "baixo"]
RISK_COLORS = {"alto": "#8F3F14", "médio": ORANGE, "baixo": "#F4A271"}
AGING_RAMP = ["#F4A271", "#EC8642", "#D9661F", "#B04F17", "#7E3710"]  # 01-15 → mais de 90 dias
PAID_OK, LATE, UPCOMING = TEAL, ORANGE, GRAY

FONT_HEAD = "Nunito, system-ui, sans-serif"
FONT_BODY = "'Nunito Sans', system-ui, sans-serif"

# ------------------------------------------------------------------- CSS
_CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Nunito:wght@600;700;800&family=Nunito+Sans:wght@300;400;600;700&display=swap');
:root {{
  --ink:{INK}; --ink-2:{INK_2}; --ink-3:{INK_3}; --line:{LINE}; --line-strong:{LINE_STRONG};
  --peach-1:{PEACH_1}; --peach-2:{PEACH_2}; --peach-3:{PEACH_3}; --dark:{DARK}; --dark-2:{DARK_2};
  --brand:{BRAND}; --orange:{ORANGE}; --orange-text:{ORANGE_TEXT};
  --f-head:{FONT_HEAD}; --f-body:{FONT_BODY};
  --shadow-sm: 0 2px 16px rgba(51,49,55,.06); --shadow-md: 0 14px 40px rgba(51,49,55,.12);
}}
html, body, .stApp, .stMarkdown, button, input, textarea, select {{ font-family: var(--f-body); color: var(--ink); }}
[data-testid="stIconMaterial"], .material-symbols-rounded {{ font-family: "Material Symbols Rounded" !important; }}
.stApp {{ background: #fff; }}
.block-container {{ padding-top: 4.6rem; padding-bottom: 3rem; max-width: 1220px; }}
/* as abas moram dentro da barra do Streamlit: escondo só os botões dela, não a barra */
[data-testid="stToolbarActions"], [data-testid="stMainMenu"], #MainMenu, footer, [data-testid="stDecoration"],
[data-testid="stHeaderActionElements"], [data-testid="stStatusWidget"] {{ display: none !important; }}

/* cabeçalho com as duas abas */
header[data-testid="stHeader"] {{ background: rgba(255,255,255,.96); border-bottom: 1px solid var(--line);
  backdrop-filter: blur(6px); }}
[data-testid="stTopNav"] {{ gap: 6px; }}
[data-testid="stTopNav"] a {{ border-radius: 8px; padding: 6px 14px !important; }}
[data-testid="stTopNav"] a p, [data-testid="stTopNav"] a span {{ font: 800 15px var(--f-head) !important; color: var(--ink-2) !important; }}
[data-testid="stTopNav"] a[aria-current="page"] {{ background: var(--peach-2); }}
[data-testid="stTopNav"] a[aria-current="page"] p, [data-testid="stTopNav"] a[aria-current="page"] span,
[data-testid="stTopNav"] a:hover p, [data-testid="stTopNav"] a:hover span {{ color: var(--orange-text) !important; }}

h1, h2, h3, h4 {{ font-family: var(--f-head) !important; color: var(--ink); }}

/* etiqueta laranja em caixa alta acima de cada bloco */
.av-eyebrow {{ display: block; font: 700 12.5px/1.4 var(--f-head); letter-spacing: .12em; text-transform: uppercase;
  color: var(--orange-text); margin-bottom: 8px; }}
.av-h2 {{ font: 800 clamp(26px, 2.8vw, 36px)/1.15 var(--f-head); letter-spacing: -.02em; color: var(--ink); margin: 0 0 10px; }}
.av-h2 em, .av-h3 em {{ font-style: normal; color: var(--orange); }}
.av-lede {{ font-size: 17px; line-height: 1.6; color: var(--ink-2); max-width: 72ch; margin: 0 0 22px; font-weight: 400; }}
.av-note {{ color: var(--ink-3); line-height: 1.6; }}
.av-note b {{ color: var(--ink); }}
.av-section {{ margin-top: 56px; }}

/* faixa escura do topo, com o brilho laranja do site */
.av-hero {{ position: relative; overflow: hidden; border-radius: 22px; padding: 46px 48px 44px; margin-bottom: 26px;
  background: radial-gradient(ellipse 60% 90% at 78% 0%, rgba(242,114,42,.45), rgba(242,114,42,0) 70%),
              radial-gradient(ellipse 40% 60% at 0% 100%, rgba(242,114,42,.14), rgba(242,114,42,0) 70%), var(--dark); }}
.av-hero .av-eyebrow {{ color: #F9B894; }}
.av-hero h1 {{ font: 800 clamp(34px, 4.4vw, 56px)/1.08 var(--f-head) !important; letter-spacing: -.025em; color: #fff !important;
  margin: 6px 0 16px !important; padding: 0 !important; max-width: 24ch; }}
.av-hero h1 em {{ font-style: normal; color: var(--brand); }}
.av-hero p {{ color: rgba(255,255,255,.78); font-size: 18px; font-weight: 300; line-height: 1.6; max-width: 66ch; margin: 0; }}

/* números do topo */
.av-kpis {{ display: grid; grid-template-columns: repeat(var(--n, 5), minmax(0, 1fr)); gap: 14px; margin: 0 0 8px; }}
.av-kpi {{ background: #fff; border: 1px solid var(--line); border-radius: 14px; padding: 18px 18px 16px; box-shadow: var(--shadow-sm); }}
.av-kpi .l {{ font: 700 11.5px/1.35 var(--f-head); letter-spacing: .08em; text-transform: uppercase; color: var(--ink-3); }}
.av-kpi .v {{ font: 800 clamp(21px, 1.9vw, 28px)/1.1 var(--f-head); letter-spacing: -.02em; color: var(--ink);
  margin: 8px 0 6px; white-space: nowrap; }}
.av-kpi .v.hl {{ color: var(--orange); }}
.av-kpi .n {{ font-size: 13.5px; line-height: 1.45; color: var(--ink-3); }}
@media (max-width: 900px) {{ .av-kpis {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}

/* premissas */
.av-premises {{ border: 1px solid var(--line); border-radius: 14px; padding: 16px 20px 14px; margin: 14px 0 0; background: #fff; }}
.av-premises .grid {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px 28px;
  font-size: 13.5px; line-height: 1.5; color: var(--ink-3); }}
.av-premises .grid b {{ color: var(--ink); font-weight: 700; }}
@media (max-width: 900px) {{ .av-premises .grid {{ grid-template-columns: 1fr; }} }}

/* as três conclusões */
.av-concl {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 18px; }}
.av-card {{ background: var(--peach-2); border-radius: 18px; padding: 26px 26px 24px; height: 100%; }}
.av-card .k {{ font: 800 13px var(--f-head); color: var(--orange-text); letter-spacing: .1em; text-transform: uppercase; }}
.av-card .num {{ font: 800 56px/1 var(--f-head); letter-spacing: -.03em; color: var(--orange); margin: 14px 0 8px; }}
.av-card h3 {{ font: 800 21px/1.25 var(--f-head) !important; min-height: 2.5em; margin: 12px 0 0 !important; padding: 0 !important; color: var(--ink) !important; }}
.av-card p {{ font-size: 15.5px; line-height: 1.55; color: var(--ink-2); margin: 0; }}
@media (max-width: 900px) {{ .av-concl {{ grid-template-columns: 1fr; }} .av-card h3 {{ min-height: 0; }} }}

/* caixa lateral clara */
.av-box {{ background: var(--peach-1); border: 1px solid var(--peach-3); border-radius: 16px; padding: 22px 22px 20px; }}
.av-box .big {{ font: 800 40px/1 var(--f-head); color: var(--orange); letter-spacing: -.02em; }}
.av-box .row {{ display: flex; justify-content: space-between; gap: 12px; padding: 10px 0; border-bottom: 1px solid var(--peach-3);
  font-size: 15px; color: var(--ink-2); }}
.av-box .row:last-child {{ border-bottom: none; }}
.av-box .row b {{ color: var(--ink); font-weight: 700; }}

.av-pill {{ display: inline-flex; align-items: center; gap: 7px; font: 700 12.5px var(--f-head); letter-spacing: .04em;
  text-transform: uppercase; padding: 5px 12px; border-radius: 999px; background: #fff; border: 1px solid var(--line-strong); color: var(--ink); }}
.av-pill i {{ width: 10px; height: 10px; border-radius: 3px; display: inline-block; }}
.av-reason {{ display: flex; justify-content: space-between; gap: 12px; padding: 10px 0; border-bottom: 1px solid var(--line);
  font-size: 15px; color: var(--ink-2); }}
.av-reason b {{ font: 700 13px var(--f-head); color: var(--orange-text); }}

.av-foot {{ border-top: 1px solid var(--line); margin-top: 56px; padding-top: 18px; font-size: 13px; line-height: 1.6; color: var(--ink-3); }}

/* componentes do Streamlit */
[data-testid="stForm"] {{ border: 1px solid var(--line); background: var(--peach-1); border-radius: 16px; padding: 24px 24px 16px; }}
.stButton > button, .stFormSubmitButton > button, .stDownloadButton > button {{ border-radius: 6px; font: 800 15px var(--f-head); }}
.stFormSubmitButton > button[kind="primaryFormSubmit"], .stButton > button[kind="primary"],
.stDownloadButton > button[kind="primary"] {{ background: var(--orange); color: #fff; border: none; }}
.stFormSubmitButton > button[kind="primaryFormSubmit"]:hover, .stButton > button[kind="primary"]:hover,
.stDownloadButton > button[kind="primary"]:hover {{ background: var(--orange-text); color: #fff; }}
label p, [data-testid="stWidgetLabel"] p {{ font: 700 13px var(--f-head) !important; color: var(--ink-2) !important; }}
[data-testid="stExpander"] details {{ border: 1px solid var(--line); border-radius: 14px; background: #fff; }}
[data-testid="stExpander"] summary p {{ font: 800 16px var(--f-head) !important; color: var(--ink) !important; }}
[data-testid="stDataFrame"] {{ border: 1px solid var(--line); border-radius: 12px; overflow: hidden; }}
a {{ color: var(--orange-text); }}
</style>
"""


def inject_css() -> None:
    st.html(_CSS)
    # o st.html descarta @import; as fontes vêm por este <style> de uma linha
    st.markdown("<style>@import url('https://fonts.googleapis.com/css2?family=Nunito:wght@600;700;800"
                "&family=Nunito+Sans:wght@300;400;600;700&display=swap');</style>", unsafe_allow_html=True)


# --------------------------------------------------------- tema do Plotly
def _register_plotly_template() -> None:
    axis = dict(gridcolor="#F1F0F1", zerolinecolor=LINE_STRONG, linecolor=LINE_STRONG,
                tickfont=dict(family=FONT_BODY, size=12, color=INK_3), title=dict(font=dict(size=13, color=INK_3)))
    t = go.layout.Template()
    t.layout = go.Layout(
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family=FONT_BODY, color=INK_2, size=13),
        colorway=[ORANGE, TEAL, GRAY], xaxis=axis, yaxis=axis,
        hoverlabel=dict(bgcolor="#fff", bordercolor=LINE_STRONG, font=dict(family=FONT_BODY, color=INK, size=13)),
        legend=dict(font=dict(family=FONT_BODY, size=12, color=INK_2), bgcolor="rgba(0,0,0,0)"),
        margin=dict(t=30, r=10, b=40, l=10), separators=",.",
    )
    pio.templates["aevo"] = t
    pio.templates.default = "aevo"


_register_plotly_template()
PLOT_CONFIG = {"displayModeBar": False}


# -------------------------------------------------------------- blocos
def hero(eyebrow: str, title_html: str, lede: str) -> None:
    st.markdown(f"<div class='av-hero'><span class='av-eyebrow'>{eyebrow}</span>"
                f"<h1>{title_html}</h1><p>{lede}</p></div>", unsafe_allow_html=True)


def section(eyebrow: str, title_html: str, lede: str | None = None, first: bool = False) -> None:
    cls = "" if first else " av-section"
    body = f"<p class='av-lede'>{lede}</p>" if lede else ""
    st.markdown(f"<div class='{cls}'><span class='av-eyebrow'>{eyebrow}</span>"
                f"<div class='av-h2'>{title_html}</div>{body}</div>", unsafe_allow_html=True)


def note(text_html: str, size: int = 14) -> None:
    st.markdown(f"<div class='av-note' style='font-size:{size}px'>{text_html}</div>", unsafe_allow_html=True)


def kpis(items: list[tuple[str, str, str, bool]]) -> None:
    """items = [(rótulo, valor, nota, destaque)]."""
    cells = "".join(
        f"<div class='av-kpi'><div class='l'>{html.escape(lbl)}</div>"
        f"<div class='v{' hl' if hl else ''}'>{val}</div><div class='n'>{nt}</div></div>"
        for lbl, val, nt, hl in items)
    st.markdown(f"<div class='av-kpis' style='--n:{len(items)}'>{cells}</div>", unsafe_allow_html=True)


def conclusion_cards(items: list[dict]) -> None:
    cards = "".join(
        f"<div class='av-card'><div class='k'>{i:02d} · {html.escape(c['tema'])}</div>"
        f"<h3>{html.escape(c['titulo'])}</h3><div class='num'>{c['numero']}</div><p>{html.escape(c['frase'])}</p></div>"
        for i, c in enumerate(items, 1))
    st.markdown(f"<div class='av-concl'>{cards}</div>", unsafe_allow_html=True)


def premises(items: list[tuple[str, str]]) -> None:
    """Faixa discreta com as definições usadas em todas as contas."""
    cells = "".join(f"<div><b>{html.escape(t)}:</b> {html.escape(d)}</div>" for t, d in items)
    st.markdown(f"<div class='av-premises'><span class='av-eyebrow'>premissas</span>"
                f"<div class='grid'>{cells}</div></div>", unsafe_allow_html=True)


def box(rows: list[tuple[str, str]], head_html: str = "") -> None:
    body = "".join(f"<div class='row'><span>{html.escape(k)}</span><b>{v}</b></div>" for k, v in rows)
    st.markdown(f"<div class='av-box'>{head_html}{body}</div>", unsafe_allow_html=True)


def pill(text: str, color: str) -> str:
    return f"<span class='av-pill'><i style='background:{color}'></i>{html.escape(text)}</span>"


def risk_pill(cls: str) -> str:
    return pill(f"risco {cls}", RISK_COLORS.get(cls, GRAY))


def swatch(color: str, text: str) -> str:
    """Legenda em linha: quadradinho colorido + texto na cor de texto."""
    return (f"<span style='display:inline-block;width:10px;height:10px;border-radius:3px;background:{color};"
            f"margin-right:6px'></span>{html.escape(text)}")


def footer() -> None:
    st.markdown(
        "<div class='av-foot'>Case de estágio · financeiro, dados e automação. Base fictícia de contas a receber "
        "fornecida no case, posição em 30/11/2026. Estética inspirada no site da AEVO.</div>",
        unsafe_allow_html=True,
    )


# ------------------------------------------------------------- formatação
def money(df: pd.DataFrame, cols: list[str], dec: int = 2):
    """Tabela com R$ no padrão brasileiro (R$ 7.300,00). O Styler só muda o que aparece:
    o número por trás continua número, então ordenar a coluna funciona."""
    df = df.copy()
    # Sem isso o Styler mostra os outros números com 6 casas (112.000000 dias).
    for c in df.select_dtypes("number").columns:
        if c not in cols and df[c].dropna().mod(1).eq(0).all():
            df[c] = df[c].astype("Int64")
    fmt = {c: (lambda v, d=dec: "—" if pd.isna(v) else brl(v, d)) for c in cols if c in df.columns}
    return df.style.format(fmt)


def pct(v: float, dec: int = 1) -> str:
    return f"{v * 100:.{dec}f}%".replace(".", ",")


def dt(v) -> str:
    return "" if pd.isna(v) else pd.Timestamp(v).strftime("%d/%m/%Y")


# --------------------------------------------------------------- API
@st.cache_resource
def get_client() -> ApiClient:
    return ApiClient()


@st.cache_data(ttl=300, show_spinner=False)
def get_model_info() -> dict:
    return get_client().model_info()


@st.cache_data(ttl=300, show_spinner=False)
def _get_portfolio() -> dict:
    return get_client().portfolio()


@st.cache_data(ttl=300, show_spinner=False)
def get_clients() -> list[dict]:
    return get_client().clients()


def get_portfolio() -> tuple[pd.DataFrame, pd.Timestamp]:
    return to_frame(_get_portfolio())


def require_api() -> dict:
    """Para a página com uma mensagem clara se a API estiver fora."""
    try:
        return get_model_info()
    except ApiError as exc:
        st.error(str(exc))
        st.caption("Suba a API primeiro: `docker compose up` ou `uvicorn app.main:app` dentro de api/.")
        st.stop()
