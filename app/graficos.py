import plotly.graph_objects as go
import yfinance as yf
from plotly.subplots import make_subplots


def grafico_indicadores(indicadores: dict) -> go.Figure:
    fig = make_subplots(
        rows=1,
        cols=3,
        specs=[[{"type": "indicator"}, {"type": "indicator"}, {"type": "indicator"}]],
        subplot_titles=["Margem Líquida", "ROE", "Dívida/EBITDA"],
    )

    margem = indicadores.get("margem_liquida_pct") or 0
    roe = indicadores.get("roe_pct") or 0
    div_ebitda = indicadores.get("divida_ebitda") or 0

    # Margem Líquida: verde > 15%, amarelo 5-15%, vermelho < 5%
    fig.add_trace(
        go.Indicator(
            mode="gauge+number",
            value=margem,
            number={"suffix": "%"},
            gauge={
                "axis": {"range": [-10, 40]},
                "bar": {"color": "royalblue"},
                "steps": [
                    {"range": [-10, 5], "color": "#ff4d4d"},
                    {"range": [5, 15], "color": "#ffd700"},
                    {"range": [15, 40], "color": "#4caf50"},
                ],
                "threshold": {"line": {"color": "black", "width": 3}, "value": margem},
            },
        ),
        row=1,
        col=1,
    )

    # ROE: verde > 15%, amarelo 8-15%, vermelho < 8%
    fig.add_trace(
        go.Indicator(
            mode="gauge+number",
            value=roe,
            number={"suffix": "%"},
            gauge={
                "axis": {"range": [-20, 40]},
                "bar": {"color": "royalblue"},
                "steps": [
                    {"range": [-20, 8], "color": "#ff4d4d"},
                    {"range": [8, 15], "color": "#ffd700"},
                    {"range": [15, 40], "color": "#4caf50"},
                ],
            },
        ),
        row=1,
        col=2,
    )

    # Dívida/EBITDA: verde < 1.5x, amarelo 1.5-3x, vermelho > 3x
    fig.add_trace(
        go.Indicator(
            mode="gauge+number",
            value=div_ebitda,
            number={"suffix": "x"},
            gauge={
                "axis": {"range": [0, 6]},
                "bar": {"color": "royalblue"},
                "steps": [
                    {"range": [0, 1.5], "color": "#4caf50"},
                    {"range": [1.5, 3], "color": "#ffd700"},
                    {"range": [3, 6], "color": "#ff4d4d"},
                ],
            },
        ),
        row=1,
        col=3,
    )

    fig.update_layout(height=300, margin={"t": 60, "b": 20, "l": 20, "r": 20})
    return fig


def grafico_preco(ticker: str, periodo: str = "1y") -> go.Figure:
    try:
        sufixo = ticker.upper()
        if not sufixo.endswith(".SA"):
            sufixo += ".SA"
        dados = yf.download(sufixo, period=periodo, progress=False, auto_adjust=True)
        if dados.empty:
            raise ValueError("Sem dados")

        fig = make_subplots(
            rows=2,
            cols=1,
            shared_xaxes=True,
            row_heights=[0.75, 0.25],
            vertical_spacing=0.05,
        )

        fig.add_trace(
            go.Scatter(
                x=dados.index,
                y=dados["Close"].squeeze(),
                name="Preço",
                line={"color": "royalblue"},
            ),
            row=1,
            col=1,
        )

        fig.add_trace(
            go.Bar(
                x=dados.index,
                y=dados["Volume"].squeeze(),
                name="Volume",
                marker_color="lightgray",
            ),
            row=2,
            col=1,
        )

        fig.update_layout(
            title=f"{sufixo} — Preço e Volume ({periodo})",
            height=420,
            showlegend=False,
            margin={"t": 50, "b": 20, "l": 20, "r": 20},
        )
        return fig

    except Exception:
        fig = go.Figure()
        fig.add_annotation(
            text="Dados de preço indisponíveis",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
            font={"size": 16, "color": "gray"},
        )
        fig.update_layout(height=200)
        return fig


def grafico_comparacao_setor(indicadores: dict, benchmarks: dict) -> go.Figure:
    comparacao = benchmarks.get("comparacao", {})
    if not comparacao:
        fig = go.Figure()
        fig.add_annotation(text="Sem dados de comparação", x=0.5, y=0.5, xref="paper", yref="paper", showarrow=False)
        return fig

    nomes = []
    valores_empresa = []
    labels_benchmark = []

    _labels = {
        "margem_bruta": "Margem Bruta (%)",
        "margem_ebitda": "Margem EBITDA (%)",
        "margem_liquida": "Margem Líquida (%)",
        "roe": "ROE (%)",
        "divida_ebitda": "Dívida/EBITDA (x)",
    }

    for chave, dados in comparacao.items():
        if dados["empresa"] is not None and dados["benchmark_setor"] != "N/A":
            nomes.append(_labels.get(chave, chave))
            valores_empresa.append(dados["empresa"])
            labels_benchmark.append(dados["benchmark_setor"])

    if not nomes:
        fig = go.Figure()
        fig.add_annotation(text="Sem dados suficientes", x=0.5, y=0.5, xref="paper", yref="paper", showarrow=False)
        return fig

    cores = []
    for chave, dados in comparacao.items():
        if dados["empresa"] is not None and dados["benchmark_setor"] != "N/A":
            cl = dados.get("classificacao", "N/A")
            if cl == "acima":
                cores.append("#4caf50")
            elif cl == "abaixo":
                cores.append("#ff4d4d")
            else:
                cores.append("#ffd700")

    fig = go.Figure(
        go.Bar(
            x=valores_empresa,
            y=nomes,
            orientation="h",
            marker_color=cores,
            text=[f"{v:.1f} | Setor: {b}" for v, b in zip(valores_empresa, labels_benchmark)],
            textposition="outside",
        )
    )

    setor = benchmarks.get("setor", "setor")
    fig.update_layout(
        title=f"Empresa vs. Benchmarks — {setor.capitalize()}",
        height=max(250, len(nomes) * 55 + 80),
        margin={"t": 50, "b": 20, "l": 20, "r": 120},
        xaxis_title="Valor",
    )
    return fig
