from __future__ import annotations

import io
import sys
import time
import traceback
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
else:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

ROOT = Path(__file__).parent

PERGUNTAS = [
    "Quais sao os principais riscos identificados no balanco?",
    "Como esta a geracao de caixa da empresa?",
    (
        "Voce recomendaria esse ativo para uma carteira de dividendos "
        "seguindo a metodologia de Bazin?"
    ),
]


def _sep(titulo: str = "") -> None:
    print("\n" + "=" * 60)
    if titulo:
        print(f"  {titulo}")
        print("=" * 60)


def obter_pdf() -> Path:
    pdfs = sorted(ROOT.glob("*.pdf"))
    if not pdfs:
        print("ERRO: Nenhum PDF encontrado na raiz do projeto.")
        print("Execute primeiro: python test_extracao.py")
        sys.exit(1)
    print(f"  PDF: {pdfs[0].name}")
    return pdfs[0]


def imprimir_indicadores(resultado: dict) -> None:
    dados = resultado.get("dados_brutos", {})
    ind = resultado.get("indicadores", {})

    _labels_brutos = [
        ("receita_liquida",   "Receita Liquida",    "R$ {:,.0f} M"),
        ("lucro_bruto",       "Lucro Bruto",         "R$ {:,.0f} M"),
        ("ebitda",            "EBITDA",              "R$ {:,.0f} M"),
        ("lucro_liquido",     "Lucro Liquido",       "R$ {:,.0f} M"),
        ("patrimonio_liquido","Patrimonio Liquido",  "R$ {:,.0f} M"),
        ("divida_bruta",      "Divida Bruta",        "R$ {:,.0f} M"),
        ("divida_liquida",    "Divida Liquida",      "R$ {:,.0f} M"),
        ("caixa",             "Caixa",               "R$ {:,.0f} M"),
        ("ativo_total",       "Ativo Total",         "R$ {:,.0f} M"),
    ]
    _labels_ind = [
        ("margem_bruta_pct",  "Margem Bruta",        "{:.2f}%"),
        ("margem_ebitda_pct", "Margem EBITDA",       "{:.2f}%"),
        ("margem_liquida_pct","Margem Liquida",      "{:.2f}%"),
        ("roe_pct",           "ROE",                 "{:.2f}%"),
        ("divida_ebitda",     "Divida / EBITDA",     "{:.2f}x"),
    ]

    print(f"\n  {'DADOS EXTRAIDOS DO PDF'}")
    print(f"  {'-'*42}")
    print(f"  {'Campo':<24} {'Valor':>16}")
    print(f"  {'-'*24} {'-'*16}")
    for chave, label, fmt in _labels_brutos:
        v = dados.get(chave)
        valor_fmt = fmt.format(v) if v is not None else "N/D"
        print(f"  {label:<24} {valor_fmt:>16}")

    print(f"\n  {'INDICADORES CALCULADOS'}")
    print(f"  {'-'*42}")
    print(f"  {'Indicador':<24} {'Valor':>16}")
    print(f"  {'-'*24} {'-'*16}")
    for chave, label, fmt in _labels_ind:
        v = ind.get(chave)
        valor_fmt = fmt.format(v) if v is not None else "N/D"
        print(f"  {label:<24} {valor_fmt:>16}")


def main() -> None:
    _sep("TESTE DO AGENTE COMPLETO -- analista-balanco-b3")

    # ── PDF ────────────────────────────────────────────────────────────────────
    _sep("CARREGANDO PDF")
    caminho_pdf = obter_pdf()

    from app.pdf_extractor import extrair_texto_pdf
    texto = extrair_texto_pdf(str(caminho_pdf))
    print(f"  Texto extraido: {len(texto):,} caracteres")

    # ── processar_pdf ──────────────────────────────────────────────────────────
    _sep("PROCESSANDO COM AGENTE  (GPT-4o)")
    print("  Executando pipeline: extracao -> calculo -> comparacao -> analise...")

    from app.agent import processar_pdf, processar_pergunta

    t0 = time.time()
    try:
        resultado = processar_pdf(texto_pdf=texto)
        elapsed = time.time() - t0
    except Exception:
        print("  [ERRO] Falha em processar_pdf:")
        traceback.print_exc()
        sys.exit(1)

    ident = resultado.get("identificacao", {})
    print(f"\n  Identificado: {ident.get('nome_empresa')} | "
          f"Ticker: {ident.get('ticker')} | Setor: {ident.get('setor')}")
    fontes = resultado.get("fontes_externas", {})
    if fontes:
        print(f"  Complementado via yfinance: {list(fontes.keys())}")
    imprimir_indicadores(resultado)

    _sep("ANALISE NARRATIVA DO AGENTE")
    print()
    print(resultado.get("analise", "(sem analise)"))
    print(f"\n  Tempo total de processamento: {elapsed:.1f}s")

    # ── Chat sequencial ────────────────────────────────────────────────────────
    _sep("SIMULACAO DE CHAT  (3 perguntas)")

    contexto = {
        "indicadores":    resultado.get("indicadores", {}),
        "dados_brutos":   resultado.get("dados_brutos", {}),
        "comparacao_setor": resultado.get("comparacao_setor", {}),
        "pdf_texto_resumo": texto[:4000],
    }
    historico: list = []

    for i, pergunta in enumerate(PERGUNTAS, start=1):
        print(f"\n[Pergunta {i}]")
        print(f"Usuario: {pergunta}")
        print()
        try:
            t_chat = time.time()
            resposta, historico = processar_pergunta(pergunta, contexto, historico)
            elapsed_chat = time.time() - t_chat
            print(f"Agente: {resposta}")
            print(f"\n  [{elapsed_chat:.1f}s]")
        except Exception:
            print("  [ERRO] Falha ao processar pergunta:")
            traceback.print_exc()
        print("\n" + "-" * 60)

    _sep("FIM DO TESTE")


if __name__ == "__main__":
    main()
