from __future__ import annotations

import re
import pdfplumber


def extrair_texto_pdf(caminho: str) -> str:
    linhas = []
    with pdfplumber.open(caminho) as pdf:
        for pagina in pdf.pages:
            texto = pagina.extract_text()
            if texto:
                linhas.append(texto)

    texto_completo = "\n".join(linhas)
    # Remove linhas em branco excessivas (mais de 2 consecutivas)
    texto_limpo = re.sub(r"\n{3,}", "\n\n", texto_completo)
    return texto_limpo.strip()


_NOMES_DRE = {"dre", "demonstração do resultado", "resultado do exercício", "income statement"}
_NOMES_BP = {"balanço", "balanço patrimonial", "balance sheet", "ativo", "passivo"}
_NOMES_FC = {"fluxo de caixa", "cash flow", "demonstração dos fluxos"}


def _classificar_tabela(cabecalhos: list[str]) -> str:
    texto = " ".join(str(h).lower() for h in cabecalhos if h)
    if any(k in texto for k in _NOMES_DRE):
        return "DRE"
    if any(k in texto for k in _NOMES_BP):
        return "Balanço Patrimonial"
    if any(k in texto for k in _NOMES_FC):
        return "Fluxo de Caixa"
    return "Outras"


def extrair_tabelas_pdf(caminho: str) -> list[dict]:
    tabelas = []
    with pdfplumber.open(caminho) as pdf:
        for num_pagina, pagina in enumerate(pdf.pages, start=1):
            for tabela in pagina.extract_tables():
                if not tabela:
                    continue
                cabecalhos = tabela[0] if tabela else []
                tipo = _classificar_tabela(cabecalhos)
                tabelas.append(
                    {
                        "pagina": num_pagina,
                        "tipo": tipo,
                        "cabecalhos": cabecalhos,
                        "linhas": tabela[1:],
                    }
                )
    return tabelas
