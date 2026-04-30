from __future__ import annotations

import json
import os
import time
from typing import Optional

import pandas as pd
import yfinance as yf
from dotenv import load_dotenv
from openai import OpenAI, RateLimitError

load_dotenv()

_client: Optional[OpenAI] = None


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
    return _client


def _create_with_retry(messages: list, max_retries: int = 5, **kwargs):
    """
    Wrapper com retry automático para erros 429 (rate limit).
    Aguarda o tempo sugerido pela API e tenta novamente.
    Retorna o objeto de resposta completo.
    """
    import re
    for tentativa in range(max_retries):
        try:
            return _get_client().chat.completions.create(
                model="gpt-4o",
                messages=messages,
                **kwargs,
            )
        except RateLimitError as e:
            if tentativa == max_retries - 1:
                raise
            espera = 5.0
            match = re.search(r"try again in ([\d.]+)s", str(e))
            if match:
                espera = float(match.group(1)) + 0.5
            time.sleep(espera)
    raise RuntimeError("Número máximo de tentativas excedido.")


def _chat(messages: list, **kwargs) -> str:
    """Atalho que retorna apenas o texto da resposta."""
    return _create_with_retry(messages, **kwargs).choices[0].message.content


# ── Prompts ────────────────────────────────────────────────────────────────────

# Um único prompt faz identificação + extração financeira na mesma chamada,
# enviando o PDF apenas uma vez e reduzindo o consumo de tokens pela metade.
_PROMPT_COMBINADO = """
Você é um analista de documentos financeiros brasileiros.
Leia o release de resultados abaixo e retorne APENAS este JSON, sem markdown:

{
  "empresa": {
    "nome_empresa": "<nome oficial da empresa>",
    "ticker": "<código B3 ex: PETR4, RENT3 — null se não aparecer explicitamente>",
    "setor": "<um de: petroleo | bancario | varejo | utilities | outros>"
  },
  "financeiro": {
    "receita_liquida": null,
    "lucro_bruto": null,
    "ebit": null,
    "ebitda": null,
    "lucro_liquido": null,
    "patrimonio_liquido": null,
    "divida_bruta": null,
    "divida_liquida": null,
    "caixa": null,
    "ativo_total": null,
    "despesa_financeira_liquida": null
  }
}

REGRAS — empresa:
- ticker: só preencha se aparecer EXPLICITAMENTE no texto (ex: "PETR4", "(RENT3)").
- setor: infira pelo negócio (petróleo/gás→petroleo; bancos→bancario; comércio→varejo;
  energia/saneamento→utilities; locação/serviços/outros→outros).

REGRAS — financeiro (todos os valores em R$ MILHÕES como float, ou null):
1. Retorne null se o valor NÃO estiver explicitamente no texto. Nunca estime.
2. Prefira valores ANUAIS (2025, YTD, LTM) a trimestrais (4T25, Q4).
3. lucro_liquido: use o valor CONTÁBIL/REPORTADO, não o "ajustado".
4. FORMATO NUMÉRICO BRASILEIRO:
   - "R$31.052 milhões"  → ponto = milhar → 31052.0
   - "R$22,2 bilhões"   → vírgula = decimal, ×1000 → 22200.0
   - "R$1.871 milhões"  → 1871.0
   - "R$3,4 bilhões"    → 3400.0
5. ebitda: aceite "EBITDA Ajustado" se não houver EBITDA puro.
6. divida_liquida: use valores numéricos — ignore a definição em glossário.
7. caixa: aceite "Caixa e equivalentes" ou "Disponibilidades".
8. despesa_financeira_liquida: aceite "resultado financeiro" ou "despesas financeiras";
   retorne como valor positivo.
"""

# ── Benchmarks setoriais ───────────────────────────────────────────────────────

_BENCHMARKS = {
    "petroleo": {
        "margem_bruta": "40-60%", "margem_ebitda": "30-50%",
        "margem_liquida": "15-25%", "roe": "15-20%",
        "divida_ebitda": "1-2x", "roic": "10-18%",
        "ev_ebitda": "4-7x",
    },
    "bancario": {
        "margem_bruta": "N/A", "margem_ebitda": "N/A",
        "margem_liquida": "20-30%", "roe": "15-25%",
        "divida_ebitda": "N/A", "roic": "N/A",
        "ev_ebitda": "N/A",
    },
    "varejo": {
        "margem_bruta": "30-50%", "margem_ebitda": "8-15%",
        "margem_liquida": "2-8%", "roe": "10-20%",
        "divida_ebitda": "1-3x", "roic": "8-15%",
        "ev_ebitda": "6-12x",
    },
    "utilities": {
        "margem_bruta": "30-50%", "margem_ebitda": "30-45%",
        "margem_liquida": "10-20%", "roe": "8-15%",
        "divida_ebitda": "2-4x", "roic": "6-12%",
        "ev_ebitda": "6-10x",
    },
    "outros": {
        "margem_bruta": "30-50%", "margem_ebitda": "15-25%",
        "margem_liquida": "8-15%", "roe": "10-18%",
        "divida_ebitda": "1-3x", "roic": "8-15%",
        "ev_ebitda": "6-10x",
    },
}

# ── Extração inteligente do PDF ────────────────────────────────────────────────

# ── Funções públicas ───────────────────────────────────────────────────────────

# GPT-4o suporta 128k tokens (~500k chars). PDFs típicos de releases têm
# 50k-150k chars — cabe inteiro. Sem truncamento, sem seleção de trechos.
_MAX_CHARS = 400_000  # salvaguarda para PDFs excepcionalmente longos


def extrair_tudo_pdf(texto_pdf: str) -> dict:
    """
    Faz UMA chamada ao GPT-4o que retorna tanto a identificação da empresa
    quanto todos os dados financeiros. Reduz o consumo de tokens pela metade
    em relação a fazer as duas chamadas separadas.
    """
    conteudo = _chat(
        messages=[
            {"role": "system", "content": _PROMPT_COMBINADO},
            {"role": "user", "content": texto_pdf[:_MAX_CHARS]},
        ],
        temperature=0,
        response_format={"type": "json_object"},
    )
    resultado = json.loads(conteudo)

    emp = resultado.get("empresa", {})
    fin = resultado.get("financeiro", {})

    nome   = emp.get("nome_empresa") or "Empresa"
    ticker = emp.get("ticker")
    setor  = emp.get("setor") or "outros"

    if not ticker:
        ticker = _buscar_ticker_por_nome(nome)

    return {
        "identificacao": {"nome_empresa": nome, "ticker": ticker, "setor": setor},
        "financeiro": fin,
    }


# Mantidos para compatibilidade com agent.py / TOOLS schema
def identificar_empresa_pdf(texto_pdf: str) -> dict:
    return extrair_tudo_pdf(texto_pdf)["identificacao"]


def _buscar_ticker_por_nome(nome_empresa: str) -> Optional[str]:
    try:
        from yfinance import Search
        resultado = Search(nome_empresa, max_results=5, enable_fuzzy_query=True)
        for q in (resultado.quotes or []):
            sym: str = q.get("symbol", "")
            if sym.endswith(".SA") and len(sym) <= 9:
                return sym.replace(".SA", "")
    except Exception:
        pass
    return None


def extrair_indicadores_pdf(texto_pdf: str) -> dict:
    # Mantido para compatibilidade — usa a chamada combinada internamente
    return extrair_tudo_pdf(texto_pdf)["financeiro"]




def buscar_dados_bp_yfinance(ticker: str) -> dict:
    """Busca patrimônio líquido, caixa e ativo total via yfinance como fallback."""
    try:
        sufixo = ticker.upper()
        if not sufixo.endswith(".SA"):
            sufixo += ".SA"
        t = yf.Ticker(sufixo)
        bs = t.quarterly_balance_sheet
        if bs is None or bs.empty:
            bs = t.balance_sheet
        if bs is None or bs.empty:
            return {}

        col = bs.columns[0]

        def _get(keys: list[str]) -> Optional[float]:
            for k in keys:
                if k in bs.index:
                    v = bs.loc[k, col]
                    if not pd.isna(v):
                        return round(float(v) / 1e6, 1)
            return None

        resultado = {}
        for campo, chaves in [
            ("patrimonio_liquido", ["Stockholders Equity", "Common Stock Equity",
                                    "Total Equity Gross Minority Interest"]),
            ("caixa",             ["Cash And Cash Equivalents",
                                    "Cash Cash Equivalents And Short Term Investments"]),
            ("ativo_total",       ["Total Assets"]),
        ]:
            v = _get(chaves)
            if v is not None:
                resultado[campo] = v
        return resultado
    except Exception:
        return {}


def buscar_dados_mercado_yfinance(ticker: str) -> dict:
    """
    Busca dados de mercado: preço, market cap, EV, P/L, P/VPA, Dividend Yield.
    Retorna dict vazio em caso de falha — nunca lança exceção.
    """
    try:
        sufixo = ticker.upper()
        if not sufixo.endswith(".SA"):
            sufixo += ".SA"
        t = yf.Ticker(sufixo)
        fi = t.fast_info
        info = t.info

        preco = fi.last_price
        market_cap = fi.market_cap
        shares = fi.shares

        resultado: dict = {}
        if preco:
            resultado["preco"] = round(float(preco), 2)
        if market_cap:
            resultado["market_cap_M"] = round(float(market_cap) / 1e6, 1)
        if shares:
            resultado["shares"] = float(shares)

        # Enterprise Value
        ev = info.get("enterpriseValue")
        if ev:
            resultado["enterprise_value_M"] = round(float(ev) / 1e6, 1)

        # Dividend yield — yfinance ora retorna decimal (0.05), ora ratio (5.0)
        dy = info.get("dividendYield")
        if dy:
            dy_f = float(dy)
            # Se > 1.0 já está em formato percentual (ex: 4.41 = 4.41%)
            dy_pct = dy_f if dy_f > 1.0 else dy_f * 100
            # Sanidade: DY > 30% é suspeito para dividendos ordinários
            if 0 < dy_pct <= 30:
                resultado["dividend_yield_pct"] = round(dy_pct, 2)

        # Dividends trailing 12m per share
        try:
            divs = t.dividends
            if divs is not None and not divs.empty:
                ttm = divs[divs.index >= divs.index[-1] - pd.DateOffset(years=1)].sum()
                resultado["dividendos_por_acao"] = round(float(ttm), 4)
        except Exception:
            pass

        return resultado
    except Exception:
        return {}


def _safe_div(a, b):
    if a is None or b is None or b == 0:
        return None
    return a / b


def calcular_indicadores(dados: dict, mercado: dict | None = None) -> dict:
    rl   = dados.get("receita_liquida")
    lb   = dados.get("lucro_bruto")
    ebt  = dados.get("ebitda")
    ebit = dados.get("ebit")
    ll   = dados.get("lucro_liquido")
    pl   = dados.get("patrimonio_liquido")
    dl   = dados.get("divida_liquida")
    db   = dados.get("divida_bruta")
    df_  = dados.get("despesa_financeira_liquida")
    mercado = mercado or {}

    def pct(v):
        return round(v * 100, 2) if v is not None else None

    def x2(v):
        return round(v, 2) if v is not None else None

    # ── Margens ────────────────────────────────────────────────────────────────
    margem_bruta   = pct(_safe_div(lb, rl))
    margem_ebitda  = pct(_safe_div(ebt, rl))
    margem_ebit    = pct(_safe_div(ebit, rl))
    margem_liquida = pct(_safe_div(ll, rl))

    # ── Rentabilidade ──────────────────────────────────────────────────────────
    roe_raw = _safe_div(ll, pl)
    roe = pct(roe_raw) if roe_raw is not None and abs(roe_raw) <= 2.0 else None
    roe_inconsistente = roe_raw is not None and abs(roe_raw) > 2.0

    # ROIC = EBIT(1-t) / (PL + Dívida Líquida)  — estimamos alíquota de 34%
    capital_investido = None
    roic = None
    if pl is not None and dl is not None:
        capital_investido = pl + dl
    elif pl is not None:
        capital_investido = pl
    if ebit is not None and capital_investido:
        nopat = ebit * 0.66  # 1 - 34% de IR/CSLL
        roic_raw = _safe_div(nopat, capital_investido)
        roic = pct(roic_raw) if roic_raw is not None and abs(roic_raw) <= 3.0 else None

    # ── Alavancagem ────────────────────────────────────────────────────────────
    divida_ebitda    = x2(_safe_div(dl, ebt))
    cobertura_juros  = x2(_safe_div(ebit, df_)) if ebit and df_ else None

    # ── Valuation (requer dados de mercado) ────────────────────────────────────
    mc  = mercado.get("market_cap_M")
    ev  = mercado.get("enterprise_value_M")
    preco = mercado.get("preco")

    # Usa EV do yfinance; fallback: market_cap + dívida líquida
    ev_calc = ev
    if ev_calc is None and mc is not None and dl is not None:
        ev_calc = mc + dl

    ev_ebitda = x2(_safe_div(ev_calc, ebt))
    pl_lucro  = x2(_safe_div(mc, ll))    # P/L
    pvpa      = x2(_safe_div(mc, pl))    # P/VPA

    dy = mercado.get("dividend_yield_pct")

    indicadores: dict = {
        # Margens
        "margem_bruta_pct":   margem_bruta,
        "margem_ebitda_pct":  margem_ebitda,
        "margem_ebit_pct":    margem_ebit,
        "margem_liquida_pct": margem_liquida,
        # Rentabilidade
        "roe_pct":            roe,
        "roe_inconsistente":  roe_inconsistente,
        "roic_pct":           roic,
        # Alavancagem
        "divida_ebitda":      divida_ebitda,
        "cobertura_juros":    cobertura_juros,
        # Valuation
        "ev_ebitda":          ev_ebitda,
        "pl_lucro":           pl_lucro,
        "pvpa":               pvpa,
        "dividend_yield_pct": dy,
        "preco":              preco,
        "market_cap_M":       mc,
    }
    return indicadores


def buscar_preco_acao(ticker: str) -> dict:
    try:
        sufixo = ticker.upper()
        if not sufixo.endswith(".SA"):
            sufixo += ".SA"
        preco = yf.Ticker(sufixo).fast_info.last_price
        if preco is None:
            raise ValueError("sem preço")
        return {"ticker": sufixo, "preco": round(float(preco), 2), "erro": None}
    except Exception:
        return {"ticker": ticker, "preco": None, "erro": "indisponível"}


def _classificar(valor, faixa_str: str) -> str:
    if valor is None or faixa_str == "N/A":
        return "N/A"
    import re
    nums = re.findall(r"[\d.]+", faixa_str)
    if len(nums) < 2:
        return "N/A"
    baixo, alto = float(nums[0]), float(nums[1])
    return "abaixo" if valor < baixo else "acima" if valor > alto else "dentro"


def comparar_com_setor(indicadores: dict, setor: str) -> dict:
    benchmarks = _BENCHMARKS.get(setor.lower(), _BENCHMARKS["outros"])
    mapeamento = {
        "margem_bruta":   ("margem_bruta_pct",   "margem_bruta"),
        "margem_ebitda":  ("margem_ebitda_pct",  "margem_ebitda"),
        "margem_liquida": ("margem_liquida_pct", "margem_liquida"),
        "roe":            ("roe_pct",            "roe"),
        "divida_ebitda":  ("divida_ebitda",      "divida_ebitda"),
        "roic":           ("roic_pct",           "roic"),
        "ev_ebitda":      ("ev_ebitda",          "ev_ebitda"),
    }
    comparacao = {}
    for nome, (chave_ind, chave_bench) in mapeamento.items():
        valor = indicadores.get(chave_ind)
        faixa = benchmarks.get(chave_bench, "N/A")
        comparacao[nome] = {
            "empresa": valor,
            "benchmark_setor": faixa,
            "classificacao": _classificar(valor, faixa),
        }
    return {"setor": setor, "benchmarks": benchmarks, "comparacao": comparacao}
