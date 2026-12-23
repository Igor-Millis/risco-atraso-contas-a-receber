"""Ponto de entrada: duas abas no topo, o painel de inadimplência (Task 1) e o classificador."""

import streamlit as st

from ui import inject_css

st.set_page_config(page_title="Contas a receber · inadimplência e risco de atraso", page_icon="◆", layout="wide")
inject_css()

nav = st.navigation(
    [
        st.Page("views/inadimplencia.py", title="Painel de inadimplência", url_path="inadimplencia", default=True),
        st.Page("views/classificador.py", title="Classificador de risco", url_path="classificador"),
    ],
    position="top",
)
nav.run()
