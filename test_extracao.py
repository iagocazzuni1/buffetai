from __future__ import annotations

import io
import json
import os
import sys
import traceback
from pathlib import Path
from urllib.parse import urljoin

# Garante UTF-8 no stdout mesmo em terminais Windows com CP1252
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
else:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

ROOT = Path(__file__).parent

# ── Etapa 0: localizar ou baixar PDF ──────────────────────────────────────────

def _encontrar_pdf_existente() -> Path | None:
    pdfs = sorted(ROOT.glob("*.pdf"))
    if pdfs:
        print(f"  PDF encontrado: {pdfs[0].name}")
        return pdfs[0]
    return None


def _tentar_download_petrobras() -> Path | None:
    import re
    import time
    try:
        import requests
        from bs4 import BeautifulSoup
    except ImportError:
        print("  [aviso] requests/beautifulsoup4 não disponíveis para download automático.")
        return None

    url_base = "https://www.investidorpetrobras.com.br/resultados-e-comunicados/resultados/"
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        )
    }

    print(f"  Acessando: {url_base}")
    try:
        resp = requests.get(url_base, headers=headers, timeout=20)
        resp.raise_for_status()
    except Exception as exc:
        print(f"  [erro] Falha ao acessar página de resultados: {exc}")
        return None

    soup = BeautifulSoup(resp.text, "html.parser")

    # Procura links que contenham .pdf ou "release" no href/texto
    candidatos: list[str] = []
    for tag in soup.find_all("a", href=True):
        href: str = tag["href"]
        texto = tag.get_text(" ", strip=True).lower()
        if href.lower().endswith(".pdf") or (
            "release" in href.lower() or "release" in texto
        ):
            url_completa = href if href.startswith("http") else urljoin(url_base, href)
            if url_completa not in candidatos:
                candidatos.append(url_completa)

    if not candidatos:
        # Tenta encontrar qualquer link de PDF no domínio
        for tag in soup.find_all("a", href=True):
            href = tag["href"]
            if ".pdf" in href.lower():
                url_completa = href if href.startswith("http") else urljoin(url_base, href)
                if url_completa not in candidatos:
                    candidatos.append(url_completa)

    if not candidatos:
        print("  [aviso] Nenhum link de PDF encontrado na página.")
        return None

    print(f"  Links de PDF encontrados: {len(candidatos)}")
    for c in candidatos[:3]:
        print(f"    • {c}")

    # Tenta baixar o primeiro candidato que pareça um release
    def _score(url: str) -> int:
        u = url.lower()
        return sum([
            "release" in u,
            "resultado" in u,
            "petrobras" in u,
            u.endswith(".pdf"),
        ])

    candidatos.sort(key=_score, reverse=True)

    for url in candidatos[:5]:
        try:
            print(f"  Baixando: {url}")
            r = requests.get(url, headers=headers, timeout=60, stream=True)
            r.raise_for_status()
            content_type = r.headers.get("content-type", "")
            if "pdf" not in content_type.lower() and not url.lower().endswith(".pdf"):
                print(f"  [aviso] Content-Type inesperado: {content_type} — pulando.")
                continue
            destino = ROOT / "teste.pdf"
            with open(destino, "wb") as f:
                for chunk in r.iter_content(chunk_size=8192):
                    f.write(chunk)
            tamanho_kb = destino.stat().st_size // 1024
            print(f"  Download concluído: teste.pdf ({tamanho_kb} KB)")
            return destino
        except Exception as exc:
            print(f"  [erro] Falha no download de {url}: {exc}")

    return None


def obter_pdf() -> Path | None:
    print("\n" + "=" * 60)
    print("ETAPA 0 — Localizar PDF de teste")
    print("=" * 60)

    pdf = _encontrar_pdf_existente()
    if pdf:
        return pdf

    print("  Nenhum PDF na pasta. Tentando download automático da Petrobras...")
    pdf = _tentar_download_petrobras()
    if pdf:
        return pdf

    print()
    print("  " + "-" * 56)
    print("  Download automatico falhou.")
    print("  Baixe manualmente o release mais recente em:")
    print("  https://www.investidorpetrobras.com.br/")
    print("       resultados-e-comunicados/resultados/")
    print("  Salve o arquivo como 'teste.pdf' na raiz do")
    print("  projeto e execute novamente: python test_extracao.py")
    print("  " + "-" * 56)
    return None


# ── Etapa 1: extração de texto ─────────────────────────────────────────────────

def etapa_extracao_texto(caminho_pdf: Path) -> str | None:
    print("\n" + "=" * 60)
    print("ETAPA 1 — extrair_texto_pdf")
    print("=" * 60)
    try:
        import pdfplumber
        from app.pdf_extractor import extrair_texto_pdf

        texto = extrair_texto_pdf(str(caminho_pdf))

        with pdfplumber.open(str(caminho_pdf)) as pdf:
            num_paginas = len(pdf.pages)

        print(f"  Total de caracteres extraídos : {len(texto):,}")
        print(f"  Número de páginas processadas : {num_paginas}")
        print()
        print("  Primeiros 500 caracteres:")
        print("  " + "-" * 50)
        for linha in texto[:500].splitlines():
            print(f"  {linha}")
        print("  " + "-" * 50)
        return texto
    except Exception:
        print("  [ERRO] Falha na extração de texto:")
        traceback.print_exc()
        return None


# ── Etapa 2: extração de indicadores via GPT-4o ───────────────────────────────

def _verificar_api_key() -> bool:
    from dotenv import load_dotenv
    load_dotenv()
    chave = os.getenv("OPENAI_API_KEY", "")
    if not chave or chave.startswith("sk-...") or len(chave) < 20:
        print("  [AVISO] OPENAI_API_KEY nao configurada ou invalida.")
        print("  Crie um arquivo .env na raiz com:")
        print("    OPENAI_API_KEY=sk-<sua-chave>")
        print("  As etapas 2, 3 e 4 dependem da API e serao puladas.")
        return False
    return True


def etapa_extrair_indicadores(texto: str) -> dict | None:
    print("\n" + "=" * 60)
    print("ETAPA 2 — extrair_indicadores_pdf  (chama GPT-4o)")
    print("=" * 60)
    if not _verificar_api_key():
        return None
    try:
        from app.tools import extrair_indicadores_pdf

        dados = extrair_indicadores_pdf(texto)

        encontrados = {k: v for k, v in dados.items() if v is not None}
        nulos = [k for k, v in dados.items() if v is None]

        print(f"  Campos encontrados ({len(encontrados)}):")
        for campo, valor in encontrados.items():
            print(f"    {campo:25s} = R$ {valor:,.1f} M")

        if nulos:
            print(f"\n  Campos retornados como null ({len(nulos)}):")
            for campo in nulos:
                print(f"    • {campo}")

        print()
        print("  JSON completo:")
        print("  " + json.dumps(dados, ensure_ascii=False, indent=4).replace("\n", "\n  "))
        return dados
    except Exception:
        print("  [ERRO] Falha na extração de indicadores:")
        traceback.print_exc()
        return None


# ── Etapa 3: cálculo de indicadores ───────────────────────────────────────────

def etapa_calcular_indicadores(dados: dict) -> dict | None:
    print("\n" + "=" * 60)
    print("ETAPA 3 — calcular_indicadores")
    print("=" * 60)
    try:
        from app.tools import calcular_indicadores

        ind = calcular_indicadores(dados)

        _labels = {
            "margem_bruta_pct":  ("Margem Bruta",    "%"),
            "margem_ebitda_pct": ("Margem EBITDA",   "%"),
            "margem_liquida_pct":("Margem Líquida",  "%"),
            "roe_pct":           ("ROE",              "%"),
            "divida_ebitda":     ("Dívida / EBITDA",  "x"),
            "preco_acao":        ("Preço da Ação",   "R$"),
        }

        print(f"  {'Indicador':<22} {'Valor':>10}")
        print(f"  {'-'*22} {'-'*10}")
        for chave, (label, unidade) in _labels.items():
            valor = ind.get(chave)
            if valor is None:
                fmt = "N/D"
            elif unidade == "%":
                fmt = f"{valor:.2f}%"
            elif unidade == "x":
                fmt = f"{valor:.2f}x"
            else:
                fmt = f"R$ {valor:.2f}"
            print(f"  {label:<22} {fmt:>10}")

        return ind
    except Exception:
        print("  [ERRO] Falha no cálculo de indicadores:")
        traceback.print_exc()
        return None


# ── Etapa 4: comparação com setor ─────────────────────────────────────────────

def etapa_comparar_setor(indicadores: dict) -> None:
    print("\n" + "=" * 60)
    print("ETAPA 4 — comparar_com_setor  (setor: petróleo)")
    print("=" * 60)
    try:
        from app.tools import comparar_com_setor

        resultado = comparar_com_setor(indicadores, "petroleo")
        comparacao = resultado.get("comparacao", {})

        _icones = {"acima": "▲", "dentro": "●", "abaixo": "▼", "N/A": "—"}
        _cores_txt = {"acima": "ACIMA", "dentro": "DENTRO", "abaixo": "ABAIXO", "N/A": "N/A"}

        _labels_ind = {
            "margem_bruta":   "Margem Bruta",
            "margem_ebitda":  "Margem EBITDA",
            "margem_liquida": "Margem Líquida",
            "roe":            "ROE",
            "divida_ebitda":  "Dívida / EBITDA",
        }

        print(f"  {'Indicador':<22} {'Empresa':>10}  {'Benchmark Setor':<18} {'Classificação'}")
        print(f"  {'-'*22} {'-'*10}  {'-'*18} {'-'*15}")

        for chave, dados in comparacao.items():
            label = _labels_ind.get(chave, chave)
            empresa = dados.get("empresa")
            bench = dados.get("benchmark_setor", "N/A")
            classif = dados.get("classificacao", "N/A")
            icone = _icones.get(classif, "?")

            if empresa is None:
                empresa_fmt = "N/D"
            elif "ebitda" in chave and "margem" not in chave:
                empresa_fmt = f"{empresa:.2f}x"
            else:
                empresa_fmt = f"{empresa:.2f}%"

            print(f"  {label:<22} {empresa_fmt:>10}  {bench:<18} {icone} {classif.upper()}")

        print()
        print(f"  Benchmarks completos do setor '{resultado['setor']}':")
        for k, v in resultado.get("benchmarks", {}).items():
            print(f"    {k:<22} {v}")

    except Exception:
        print("  [ERRO] Falha na comparação com setor:")
        traceback.print_exc()


# ── Main ───────────────────────────────────────────────────────────────────────

def main() -> None:
    print()
    print("=" * 60)
    print("  TESTE DE EXTRACAO -- analista-balanco-b3")
    print("=" * 60)

    # Etapa 0
    caminho_pdf = obter_pdf()
    if caminho_pdf is None:
        sys.exit(1)

    # Etapa 1
    texto = etapa_extracao_texto(caminho_pdf)

    # Etapa 2  (requer OPENAI_API_KEY)
    dados = None
    if texto:
        dados = etapa_extrair_indicadores(texto)

    # Etapa 3
    indicadores = None
    if dados:
        indicadores = etapa_calcular_indicadores(dados)

    # Etapa 4
    if indicadores:
        etapa_comparar_setor(indicadores)

    print("\n" + "=" * 60)
    print("FIM DO TESTE")
    print("=" * 60)


if __name__ == "__main__":
    main()
