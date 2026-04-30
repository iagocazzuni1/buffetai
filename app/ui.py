from __future__ import annotations

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import tempfile
import traceback

import streamlit as st
from dotenv import load_dotenv

from app.agent import processar_pdf, processar_pergunta
from app.graficos import grafico_comparacao_setor, grafico_indicadores
from app.pdf_extractor import extrair_texto_pdf

load_dotenv()

st.set_page_config(
    page_title="Analista de Balanços B3",
    page_icon="📊",
    layout="wide",
)

# ── Session state ──────────────────────────────────────────────────────────────
_defaults: dict = {
    "pdf_texto": None,
    "identificacao": None,   # {nome_empresa, ticker, setor}
    "dados_brutos": None,
    "fontes_externas": {},
    "indicadores": None,
    "analise": None,
    "comparacao_setor": None,
    "historico_chat": [],
}
for _k, _v in _defaults.items():
    if _k not in st.session_state:
        st.session_state[_k] = _v

# ── Helpers de formatação ──────────────────────────────────────────────────────
def _fmt_mi(v) -> str:
    return f"R$ {v:,.0f} M" if v is not None else "N/D"

def _fmt_pct(v) -> str:
    return f"{v:.2f}%" if v is not None else "N/D"

def _fmt_x(v) -> str:
    return f"{v:.2f}x" if v is not None else "N/D"

def _fonte_label(campo: str, fontes: dict) -> str:
    return " ⓘ yfinance" if campo in fontes else ""

# ── Sidebar ────────────────────────────────────────────────────────────────────
with st.sidebar:
    st.header("Configuração")
    pdf_file = st.file_uploader("Upload do Release (PDF)", type=["pdf"])
    analisar = st.button("Analisar", type="primary", use_container_width=True)

    # Exibe identificação automática após análise
    if st.session_state.identificacao:
        ident = st.session_state.identificacao
        st.divider()
        st.caption("Identificado automaticamente pelo agente")
        st.markdown(f"**Empresa:** {ident['nome_empresa']}")
        st.markdown(f"**Ticker:** {ident.get('ticker') or 'não identificado'}")
        st.markdown(f"**Setor:** {ident.get('setor', 'outros').capitalize()}")

    if analisar:
        if pdf_file is None:
            st.error("Faça upload de um PDF antes de analisar.")
        else:
            try:
                with st.spinner("Extraindo texto do PDF..."):
                    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
                        tmp.write(pdf_file.read())
                        caminho_tmp = tmp.name
                    texto = extrair_texto_pdf(caminho_tmp)
                    os.unlink(caminho_tmp)
                    st.session_state.pdf_texto = texto
                    st.session_state.historico_chat = []

                with st.spinner("Identificando empresa e analisando com GPT-4o..."):
                    resultado = processar_pdf(texto_pdf=texto)

                st.session_state.identificacao    = resultado["identificacao"]
                st.session_state.dados_brutos     = resultado["dados_brutos"]
                st.session_state.fontes_externas  = resultado.get("fontes_externas", {})
                st.session_state.indicadores      = resultado["indicadores"]
                st.session_state.analise          = resultado["analise"]
                st.session_state.comparacao_setor = resultado["comparacao_setor"]

                st.success("Análise concluída!")
                st.rerun()

            except Exception as exc:
                st.error(f"Erro durante a análise: {exc}")
                with st.expander("Detalhes do erro"):
                    st.code(traceback.format_exc())

# ── Abas ───────────────────────────────────────────────────────────────────────
aba1, aba2, aba3 = st.tabs(["📈 Indicadores", "📝 Análise", "💬 Chat"])

# ── Aba 1: Indicadores ────────────────────────────────────────────────────────
with aba1:
    if st.session_state.indicadores is None:
        st.info("Faça upload de um PDF e clique em **Analisar** para começar.")
    else:
        ident  = st.session_state.identificacao or {}
        ind    = st.session_state.indicadores
        dados  = st.session_state.dados_brutos or {}
        fontes = st.session_state.fontes_externas or {}

        st.subheader(f"Resultados — {ident.get('nome_empresa', '')}")

        # Linha 1: valores absolutos do DRE
        st.markdown("##### Demonstração de Resultados")
        c1, c2, c3 = st.columns(3)
        c1.metric("Receita Líquida", _fmt_mi(dados.get("receita_liquida")))
        c2.metric("EBITDA", _fmt_mi(dados.get("ebitda")))
        c3.metric("Lucro Líquido", _fmt_mi(dados.get("lucro_liquido")))

        # Linha 2: Balanço Patrimonial
        st.markdown("##### Balanço Patrimonial")
        c4, c5, c6 = st.columns(3)
        c4.metric(
            "Patrimônio Líquido" + _fonte_label("patrimonio_liquido", fontes),
            _fmt_mi(dados.get("patrimonio_liquido")),
        )
        c5.metric("Dívida Líquida", _fmt_mi(dados.get("divida_liquida")))
        c6.metric(
            "Caixa" + _fonte_label("caixa", fontes),
            _fmt_mi(dados.get("caixa")),
        )

        if fontes:
            campos_bp = [c for c in fontes if c != "mercado"]
            if campos_bp:
                st.caption(
                    f"ⓘ {', '.join(campos_bp)} não encontrados no PDF — obtidos via yfinance."
                )

        st.divider()

        # Indicadores relativos — gauges (sem repetir os absolutos)
        st.markdown("##### Margens e Retorno")
        fig_gauge = grafico_indicadores(ind)
        st.plotly_chart(fig_gauge, use_container_width=True)

        # Valuation e alavancagem (requerem dados de mercado / EBIT)
        st.markdown("##### Valuation e Alavancagem")
        v1, v2, v3, v4 = st.columns(4)
        v1.metric("EV/EBITDA",      _fmt_x(ind.get("ev_ebitda")))
        v2.metric("P/L",            _fmt_x(ind.get("pl_lucro")))
        v3.metric("P/VPA",          _fmt_x(ind.get("pvpa")))
        v4.metric("Dividend Yield", _fmt_pct(ind.get("dividend_yield_pct")))

        v5, v6, v7, v8 = st.columns(4)
        v5.metric("Dívida/EBITDA",    _fmt_x(ind.get("divida_ebitda")))
        v6.metric("ROIC",             _fmt_pct(ind.get("roic_pct")))
        v7.metric("Cobertura Juros",  _fmt_x(ind.get("cobertura_juros")))
        if ind.get("preco"):
            v8.metric("Preço",        f"R$ {ind['preco']:.2f}")
        else:
            v8.metric("Preço",        "N/D")

        if "mercado" in fontes:
            st.caption("ⓘ EV/EBITDA, P/L, P/VPA e Dividend Yield calculados com dados de mercado via yfinance.")

# ── Aba 2: Análise ────────────────────────────────────────────────────────────
with aba2:
    if st.session_state.analise is None:
        st.info("Faça upload de um PDF e clique em **Analisar** para começar.")
    else:
        ident = st.session_state.identificacao or {}
        st.subheader(f"Análise Fundamentalista — {ident.get('nome_empresa', '')}")
        st.markdown(st.session_state.analise)

        if st.session_state.comparacao_setor:
            st.divider()
            st.subheader("Comparação com o Setor")
            fig_comp = grafico_comparacao_setor(
                st.session_state.indicadores,
                st.session_state.comparacao_setor,
            )
            st.plotly_chart(fig_comp, use_container_width=True)

# ── Aba 3: Chat ───────────────────────────────────────────────────────────────
with aba3:
    if st.session_state.pdf_texto is None:
        st.info("Faça upload de um PDF e clique em **Analisar** para habilitar o chat.")
    else:
        ident = st.session_state.identificacao or {}
        st.subheader("Chat com o Analista")
        st.caption(
            f"Faça perguntas sobre o balanço da **{ident.get('nome_empresa', 'empresa')}**."
        )

        for msg in st.session_state.historico_chat:
            if msg["role"] in ("user", "assistant"):
                with st.chat_message(msg["role"]):
                    st.markdown(msg["content"])

        pergunta = st.chat_input("Digite sua pergunta sobre o balanço...")
        if pergunta:
            with st.chat_message("user"):
                st.markdown(pergunta)

            contexto = {
                "nome_empresa":    ident.get("nome_empresa"),
                "setor":           ident.get("setor"),
                "indicadores":     st.session_state.indicadores,
                "dados_brutos":    st.session_state.dados_brutos,
                "comparacao_setor": st.session_state.comparacao_setor,
                "pdf_texto_resumo": (st.session_state.pdf_texto or "")[:4000],
            }

            with st.chat_message("assistant"):
                with st.spinner("Analisando..."):
                    try:
                        resposta, historico_novo = processar_pergunta(
                            pergunta=pergunta,
                            contexto=contexto,
                            historico=st.session_state.historico_chat,
                        )
                        st.markdown(resposta)
                        st.session_state.historico_chat = historico_novo
                    except Exception as exc:
                        st.error(f"Erro ao processar pergunta: {exc}")

            st.rerun()
