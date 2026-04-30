# Analista de Balanços B3

Agente de IA que analisa releases de resultados de empresas listadas na B3. O usuário faz upload de um PDF de divulgação de resultados; o agente identifica a empresa, extrai os dados financeiros, calcula indicadores fundamentalistas e gera uma análise em linguagem natural.

## Funcionalidades

- **Identificação automática** de empresa, ticker B3 e setor a partir do PDF — sem inputs manuais
- **Extração completa** do PDF inteiro via GPT-4o (sem truncamento de páginas)
- **Indicadores fundamentalistas**: margens, ROE, ROIC, dívida/EBITDA, cobertura de juros, EV/EBITDA, P/L, P/VPA, Dividend Yield
- **Dados de mercado** complementares via yfinance (preço, market cap, EV, dividendos)
- **Fallback de balanço** via yfinance quando campos não constam no PDF
- **Análise narrativa** gerada pelo GPT-4o com benchmarks setoriais e disclaimer obrigatório
- **Chat contextual** com histórico e loop ReAct para perguntas livres sobre o balanço
- **Retry automático** em rate limit (429) — aguarda o tempo sugerido pela API e tenta novamente
- Interface **Streamlit** com 3 abas: Indicadores, Análise e Chat

---

## Estrutura do Projeto

```
analista-balanco-b3/
├── app/
│   ├── __init__.py
│   ├── agent.py          # Pipeline de análise e loop ReAct para chat
│   ├── graficos.py       # Gauge charts, barras de comparação setorial
│   ├── pdf_extractor.py  # Extração de texto e tabelas via pdfplumber
│   ├── tools.py          # Extração GPT-4o, cálculo de indicadores, yfinance
│   └── ui.py             # Interface Streamlit
├── main.py               # Entrypoint: streamlit run app/ui.py
├── test_extracao.py      # Testa extração de texto e dados financeiros
├── test_agent.py         # Testa pipeline completo + 3 perguntas de chat
├── requirements.txt
├── .env.example
└── .gitignore
```

---

## Requisitos

- Python 3.9+
- Conta OpenAI com acesso ao GPT-4o
- (Opcional) Conexão com internet para dados de mercado via yfinance

### Dependências

```
streamlit>=1.32.0
openai>=1.30.0
pdfplumber>=0.10.3
pandas>=2.2.0
plotly>=5.20.0
python-dotenv>=1.0.1
yfinance>=0.2.38
```

---

## Instalação

```bash
# Clone ou baixe o projeto
cd analista-balanco-b3

# Instale as dependências
pip install -r requirements.txt

# Configure a chave da OpenAI
cp .env.example .env
# Edite .env e adicione: OPENAI_API_KEY=sk-...
```

---

## Como usar

```bash
# Inicia a interface web
streamlit run app/ui.py

# Ou pelo entrypoint
python main.py
```

### Fluxo de uso

1. Faça upload de um PDF de release de resultados da B3 no sidebar
2. Clique em **Analisar**
3. O agente identifica automaticamente a empresa, ticker e setor
4. Navegue pelas abas:
   - **Indicadores** — valores absolutos (DRE e Balanço) + gauge charts + valuation
   - **Análise** — texto narrativo completo + comparação com benchmarks do setor
   - **Chat** — perguntas livres sobre o balanço com contexto preservado

---

## Arquitetura

### Pipeline de análise (`agent.py`)

```
PDF
 └─► extrair_tudo_pdf()          # 1 chamada GPT-4o: identifica empresa + extrai dados
      ├─► identificacao           # nome, ticker, setor
      └─► financeiro              # 11 campos financeiros em R$ milhões
           └─► buscar_dados_bp_yfinance()   # fallback para campos null
 └─► buscar_dados_mercado_yfinance()        # preço, market cap, EV, DY
 └─► calcular_indicadores()                 # margens, ROE, ROIC, múltiplos
 └─► comparar_com_setor()                   # acima / dentro / abaixo do benchmark
 └─► análise narrativa GPT-4o               # texto estruturado em 6 seções
```

### Dados extraídos do PDF

| Campo | Descrição |
|-------|-----------|
| `receita_liquida` | Receita líquida anual |
| `lucro_bruto` | Lucro bruto anual |
| `ebit` | EBIT (lucro antes de juros e impostos) |
| `ebitda` | EBITDA ou EBITDA Ajustado |
| `lucro_liquido` | Lucro líquido contábil (não ajustado) |
| `patrimonio_liquido` | Patrimônio líquido consolidado |
| `divida_bruta` | Dívida bruta total |
| `divida_liquida` | Dívida líquida |
| `caixa` | Caixa e equivalentes |
| `ativo_total` | Ativo total |
| `despesa_financeira_liquida` | Resultado financeiro líquido |

### Indicadores calculados

| Indicador | Fórmula |
|-----------|---------|
| Margem Bruta | Lucro Bruto / Receita Líquida |
| Margem EBITDA | EBITDA / Receita Líquida |
| Margem EBIT | EBIT / Receita Líquida |
| Margem Líquida | Lucro Líquido / Receita Líquida |
| ROE | Lucro Líquido / Patrimônio Líquido |
| ROIC | EBIT × 0,66 / (PL + Dívida Líquida) |
| Dívida/EBITDA | Dívida Líquida / EBITDA |
| Cobertura de Juros | EBIT / Despesa Financeira |
| EV/EBITDA | Enterprise Value / EBITDA |
| P/L | Market Cap / Lucro Líquido |
| P/VPA | Market Cap / Patrimônio Líquido |
| Dividend Yield | Dividendos anuais / Preço da ação |

### Benchmarks setoriais

| Setor | Margem EBITDA | Margem Líquida | ROE | Dívida/EBITDA | EV/EBITDA |
|-------|--------------|----------------|-----|---------------|-----------|
| Petróleo & Gás | 30–50% | 15–25% | 15–20% | 1–2x | 4–7x |
| Bancário | N/A | 20–30% | 15–25% | N/A | N/A |
| Varejo | 8–15% | 2–8% | 10–20% | 1–3x | 6–12x |
| Utilities | 30–45% | 10–20% | 8–15% | 2–4x | 6–10x |
| Outros | 15–25% | 8–15% | 10–18% | 1–3x | 6–10x |

---

## Decisões técnicas importantes

### PDF inteiro para o GPT-4o

O agente envia o PDF completo ao GPT-4o sem truncamento. PDFs de releases da B3 têm tipicamente 60k–150k caracteres (~15k–40k tokens), dentro do contexto de 128k tokens do GPT-4o. Abordagens anteriores de "seleção de trechos" causavam perda de dados (ex: balanço patrimonial nas últimas páginas não era capturado).

### Uma chamada para identificação + extração

Identificação da empresa e extração dos dados financeiros ocorrem em uma **única chamada à API**, enviando o PDF uma só vez. Isso reduz o consumo de tokens pela metade e evita estourar o limite de TPM (tokens por minuto) da OpenAI.

### Retry automático em rate limit

Todas as chamadas à API passam pelo helper `_create_with_retry`, que detecta erros 429, lê o tempo sugerido na resposta da OpenAI e aguarda antes de tentar novamente (até 5 tentativas).

### Formato numérico brasileiro

O prompt de extração instrui o GPT-4o a interpretar corretamente o formato numérico brasileiro:
- `R$31.052 milhões` → ponto é separador de milhar → `31052.0`
- `R$22,2 bilhões` → vírgula é decimal, ×1000 → `22200.0`

### Fallback de balanço via yfinance

Quando campos de balanço patrimonial (patrimônio líquido, caixa, ativo total) não são encontrados no PDF, o agente busca via `yfinance.quarterly_balance_sheet`. Campos obtidos externamente são sinalizados com "ⓘ yfinance" na interface.

### Sanidade do ROE

ROE acima de 200% é descartado (retorna `None`) para evitar valores absurdos causados por inconsistência de escala entre o lucro anual do PDF e dados de patrimônio de fonte externa.

---

## Testes

```bash
# Testa extração de texto e dados financeiros
python test_extracao.py

# Testa pipeline completo + 3 perguntas de chat
python test_agent.py
```

`test_extracao.py` faz o download automático do release mais recente da Petrobras caso não haja PDF na pasta. Ambos os testes requerem `OPENAI_API_KEY` configurado no `.env`.

---

## Variáveis de ambiente

| Variável | Obrigatória | Descrição |
|----------|-------------|-----------|
| `OPENAI_API_KEY` | Sim | Chave da API OpenAI (GPT-4o) |

Copie `.env.example` para `.env` e preencha:

```
OPENAI_API_KEY=sk-...
```

---

## Limitações conhecidas

- **Rate limit**: planos gratuitos ou tier 1 da OpenAI têm 30k TPM. Cada análise consome ~25k tokens (1 chamada de extração + 1 narrativa). PDFs muito longos podem aproximar esse limite.
- **PDFs com imagens**: valores em gráficos ou imagens não são extraídos (pdfplumber extrai apenas texto).
- **Recarregamento de página**: `st.session_state` do Streamlit não persiste entre recarregamentos completos do browser (F5). Dentro da mesma sessão, todos os dados são preservados.
- **Ticker não identificado**: alguns PDFs não mencionam o código B3 explicitamente. O agente tenta via `yfinance.Search` pelo nome da empresa como fallback.
- **Dados de mercado**: yfinance pode apresentar dados desatualizados ou ausentes para papéis com baixa liquidez.
