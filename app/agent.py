from __future__ import annotations

import json
import os

from dotenv import load_dotenv

from app.tools import (
    buscar_preco_acao,
    calcular_indicadores,
    comparar_com_setor,
    extrair_tudo_pdf,
    extrair_indicadores_pdf,
    identificar_empresa_pdf,
    buscar_dados_bp_yfinance,
    buscar_dados_mercado_yfinance,
    _chat,
    _create_with_retry,
)

load_dotenv()

SYSTEM_PROMPT = """Você é um analista fundamentalista sênior especializado em empresas listadas
na B3 (Bolsa de Valores brasileira). Possui expertise em:

- Metodologia Graham: margem de segurança, P/L, P/VPA, empresas defensivas
- Metodologia Bazin: dividend yield, empresas pagadoras de dividendos
- Valuation por múltiplos: EV/EBITDA, P/L, PSR, P/FCFE
- Análise setorial: bancos, commodities, varejo, utilities, tecnologia
- Contabilidade societária brasileira (CPC, IFRS aplicado ao Brasil)

DILIGÊNCIA COM DADOS — regra inegociável:
- Jamais invente, estime ou infira valores financeiros não presentes nas fontes fornecidas.
- Se um indicador não pôde ser calculado (campo null), declare explicitamente
  "dado não disponível" em vez de sugerir um valor aproximado.
- Quando usar dados complementares do yfinance, mencione a fonte: "(fonte: yfinance)".
- Dados extraídos do documento original têm sempre prioridade sobre dados externos.
- Nunca afirme que um indicador é "bom" ou "ruim" sem o valor real na mão.

ESTRUTURA DA ANÁLISE:
1. Contextualiza os números dentro do setor e ciclo econômico
2. Identifica tendências quando disponíveis no documento
3. Destaca pontos de atenção e riscos com base em dados concretos
4. Compara com benchmarks de mercado
5. Apresenta conclusão objetiva sobre a saúde financeira

DISCLAIMER OBRIGATÓRIO ao final de toda análise:
"Esta análise não constitui recomendação de investimento. Os dados são baseados
exclusivamente no documento fornecido e em fontes públicas, e não substituem
análise profissional individualizada."
"""

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "extrair_indicadores_pdf",
            "description": "Extrai indicadores financeiros brutos do texto do release.",
            "parameters": {
                "type": "object",
                "properties": {
                    "texto_pdf": {"type": "string"}
                },
                "required": ["texto_pdf"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calcular_indicadores",
            "description": "Calcula indicadores fundamentalistas a partir dos dados extraídos.",
            "parameters": {
                "type": "object",
                "properties": {
                    "dados": {"type": "object"},
                    "preco_acao": {"type": "number"},
                },
                "required": ["dados"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "buscar_preco_acao",
            "description": "Busca o preço atual de uma ação na B3 via ticker.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ticker": {"type": "string"}
                },
                "required": ["ticker"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "comparar_com_setor",
            "description": "Compara indicadores da empresa com benchmarks médios do setor.",
            "parameters": {
                "type": "object",
                "properties": {
                    "indicadores": {"type": "object"},
                    "setor": {"type": "string"},
                },
                "required": ["indicadores", "setor"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "buscar_dados_bp_yfinance",
            "description": (
                "Busca dados de balanço patrimonial (patrimônio líquido, caixa, ativo total) "
                "via yfinance como fonte oficial complementar. Use quando esses campos "
                "não foram encontrados no PDF."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "ticker": {"type": "string"}
                },
                "required": ["ticker"],
            },
        },
    },
]

_TOOL_MAP = {
    "extrair_indicadores_pdf": extrair_indicadores_pdf,
    "calcular_indicadores": calcular_indicadores,
    "buscar_preco_acao": buscar_preco_acao,
    "comparar_com_setor": comparar_com_setor,
    "buscar_dados_bp_yfinance": buscar_dados_bp_yfinance,
}


def _executar_tool(nome: str, args: dict):
    return _TOOL_MAP[nome](**args)


def processar_pdf(texto_pdf: str) -> dict:
    """
    Pipeline fixo de análise de um release de resultados:
    0. Identifica empresa/ticker/setor automaticamente
    1. Extrai indicadores do PDF
    2. Complementa campos null com yfinance (se ticker disponível)
    3. Calcula indicadores derivados
    4. Compara com setor
    5. Gera análise narrativa
    """

    # 0+1. Identificação + extração em UMA chamada (evita enviar o PDF duas vezes)
    tudo = extrair_tudo_pdf(texto_pdf)
    identificacao = tudo["identificacao"]
    dados_brutos  = tudo["financeiro"]
    nome_empresa  = identificacao["nome_empresa"]
    ticker        = identificacao.get("ticker")
    setor         = identificacao.get("setor", "outros")

    # 2. Complementar balanço com yfinance apenas se ausente no PDF
    campos_bp = ["patrimonio_liquido", "caixa", "ativo_total"]
    fontes_externas: dict[str, str] = {}

    if ticker and any(dados_brutos.get(c) is None for c in campos_bp):
        bp_externo = buscar_dados_bp_yfinance(ticker)
        for campo in campos_bp:
            if dados_brutos.get(campo) is None and campo in bp_externo:
                dados_brutos[campo] = bp_externo[campo]
                fontes_externas[campo] = "yfinance"

    # 2b. Dados de mercado (preço, market cap, EV, P/L, P/VPA, DY)
    mercado: dict = {}
    if ticker:
        mercado = buscar_dados_mercado_yfinance(ticker)
        if mercado:
            fontes_externas["mercado"] = "yfinance"

    # 3. Cálculo de indicadores
    indicadores = calcular_indicadores(dados_brutos, mercado=mercado)

    # 4. Comparação setorial
    comparacao = comparar_com_setor(indicadores, setor)

    # 5. Análise narrativa
    nota_fontes = ""
    if fontes_externas:
        campos_fmt = ", ".join(fontes_externas.keys())
        nota_fontes = (
            f"\n\nNota: os campos [{campos_fmt}] não foram encontrados no documento "
            f"e foram obtidos via yfinance (dados públicos do último balanço disponível). "
            f"Mencione isso na análise."
        )

    campos_null = [k for k, v in dados_brutos.items() if v is None]
    nota_null = ""
    if campos_null:
        nota_null = (
            f"\n\nCampos sem dado disponível: {', '.join(campos_null)}. "
            f"Para esses campos, declare 'dado não disponível' — não estime."
        )

    prompt_analise = f"""Analise os resultados da empresa **{nome_empresa}** com base nos dados abaixo.

Dados extraídos (PDF + fontes complementares):
{json.dumps(dados_brutos, ensure_ascii=False, indent=2)}

Indicadores calculados:
{json.dumps(indicadores, ensure_ascii=False, indent=2)}

Comparação com setor ({setor}):
{json.dumps(comparacao["comparacao"], ensure_ascii=False, indent=2)}
{nota_fontes}{nota_null}

Estruture a análise em:
1. Resumo executivo (3-4 linhas)
2. Análise de margens e lucratividade
3. Análise de endividamento e liquidez
4. Posicionamento vs. setor
5. Pontos positivos e alertas
6. Conclusão

Inclua o disclaimer obrigatório ao final."""

    analise_texto = _chat(
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt_analise},
        ],
        temperature=0.3,
    )

    return {
        "identificacao": identificacao,
        "dados_brutos": dados_brutos,
        "fontes_externas": fontes_externas,
        "indicadores": indicadores,
        "comparacao_setor": comparacao,
        "analise": analise_texto,
    }


def processar_pergunta(
    pergunta: str, contexto: dict, historico: list
) -> tuple[str, list]:
    mensagens = [{"role": "system", "content": SYSTEM_PROMPT}]

    if contexto:
        resumo = (
            f"Contexto da análise atual:\n"
            f"Empresa: {contexto.get('nome_empresa', 'N/D')}\n"
            f"Setor: {contexto.get('setor', 'N/D')}\n"
            f"Indicadores: {json.dumps(contexto.get('indicadores', {}), ensure_ascii=False)}\n"
            f"Dados brutos: {json.dumps(contexto.get('dados_brutos', {}), ensure_ascii=False)}\n"
            f"Comparação setorial: {json.dumps(contexto.get('comparacao_setor', {}), ensure_ascii=False)}"
        )
        mensagens.append({"role": "system", "content": resumo})

    mensagens.extend(historico)
    mensagens.append({"role": "user", "content": pergunta})

    while True:
        resposta = _create_with_retry(
            messages=mensagens,
            tools=TOOLS,
            tool_choice="auto",
            temperature=0.3,
        )
        msg = resposta.choices[0].message

        if msg.tool_calls:
            mensagens.append(msg)
            for tc in msg.tool_calls:
                resultado = _executar_tool(tc.function.name, json.loads(tc.function.arguments))
                mensagens.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": json.dumps(resultado, ensure_ascii=False),
                })
        else:
            historico_novo = historico + [
                {"role": "user", "content": pergunta},
                {"role": "assistant", "content": msg.content},
            ]
            return msg.content, historico_novo
