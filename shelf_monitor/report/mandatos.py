"""A previdencia por mandato nas superficies: digest, console e dados de planilha e deck.

O bloco vem de `previdencia.mandatos.montar_mandatos` (`RunReport.mandatos`) e
este modulo so o desenha - nenhuma conta nova mora aqui. Tres secoes, curtas
como o resto do digest semanal (14/10/2026: "pouquissima informacao"):

1. **Gaps por mandato** - os mandatos que a XP Seguros nao tem e outras
   seguradoras tem, com o que captam: os numeros em destaque, e os que captam e
   aceleram na semana (o criterio do digest de fundos), com o esforco de trazer;
2. **Mesma estratégia** - onde a XP Seguros capta mais ou menos que outra
   seguradora no MESMO mandato: um quadro por seguradora e os mandatos em que a
   XP capta menos e mais;
3. **Base de seguradoras** - a planilha lida e o que revisar nela.

Toda captacao leva o prazo: 3 meses e a semana de referencia, com as datas.
"""
from __future__ import annotations

from shelf_monitor.report.retail_flow import nome_da_tendencia
from shelf_monitor.report.shared.email_xp import (
    chamada,
    como_ler,
    esc,
    legenda,
    mais,
    miudo,
    nota,
    secao,
    tabela,
)
from shelf_monitor.report.shared.graficos_email import numeros_em_destaque
from shelf_monitor.texto import (
    competencia_br,
    contagem,
    data_br,
    meses_br,
    milhar,
    periodo_br,
)

# --- vereditos e leituras: o vocabulario do bloco, que as superficies e a analise dividem ---

# O veredito de cada mandato contra a casa-base (`previdencia.mandatos`).
EM_COMUM = "em_comum"
EXCLUSIVO_XP = "exclusivo_xp"
GAP_ESTRATEGIA = "gap_estrategia"
GAP_GESTORA = "gap_gestora"
GAP_SEM_GESTORA = "gap_sem_gestora"
PRODUTO_DO_CONCORRENTE = "produto_do_concorrente"

ROTULOS_DO_VEREDITO = {
    EM_COMUM: "em comum",
    EXCLUSIVO_XP: "exclusivo da XP",
    GAP_ESTRATEGIA: "gap de estratégia",
    GAP_GESTORA: "gap de gestora",
    GAP_SEM_GESTORA: "gap sem gestora na planilha",
    PRODUTO_DO_CONCORRENTE: "produto do concorrente",
}

# A leitura da captacao da casa-base contra a outra seguradora no mesmo mandato.
CAPTA_MAIS = "capta_mais"
CAPTA_MENOS = "capta_menos"
EM_LINHA = "em_linha"
SEM_BASE = "sem_base"

ROTULOS_DA_LEITURA = {
    CAPTA_MAIS: "XP capta mais",
    CAPTA_MENOS: "XP capta menos",
    EM_LINHA: "em linha",
    SEM_BASE: "sem base",
}

# Quantos mandatos cada lista do digest mostra; o resto fica na planilha.
GAPS_NO_DIGEST = 10
COMUNS_NO_DIGEST = 6

TITULO_GAPS = "Gaps por mandato"
TITULO_COMUNS = "Mesma estratégia, outras seguradoras"
TITULO_BASE = "Base de seguradoras"


# --- formatos -------------------------------------------------------------------


def mm(valor: float | None) -> str:
    """Reais em milhoes com sinal; "-" sem numero."""
    if valor is None:
        return "-"
    return f"{valor / 1_000_000:+,.1f} MM".replace(",", "X").replace(".", ",").replace("X", ".")


def pct_do_pl(valor: float | None) -> str:
    return "-" if valor is None else f"{valor:+.2f}%".replace(".", ",")


def pp(valor: float | None) -> str:
    return "-" if valor is None else f"{valor:+.2f}pp".replace(".", ",")


def _juntar(itens: list[str]) -> str:
    if len(itens) < 2:
        return "".join(itens)
    return ", ".join(itens[:-1]) + " e " + itens[-1]


def _seguradoras(mandato: dict) -> str:
    """As seguradoras de fora do mandato, na ordem canonica."""
    return ", ".join(
        c["label"] for pid, c in mandato["casas"].items() if pid != "xp"
    )


# --- prazos ---------------------------------------------------------------------


def prazo_de_3_meses(bloco: dict) -> str | None:
    """"3 meses, de 01/07/2026 a 25/09/2026 (competências jul/2026, ago/2026)"."""
    periodo = (bloco.get("janela") or {}).get("periodo")
    if not (periodo and periodo.get("de") and periodo.get("ate")):
        return None
    meses = periodo.get("meses_lidos") or []
    texto = periodo_br(periodo["de"], periodo["ate"])
    if meses:
        texto = (
            f"{meses_br(len(meses))}, {texto} (competências "
            f"{', '.join(competencia_br(m) for m in meses)})"
        )
    return texto


def prazo_da_semana(bloco: dict) -> str | None:
    """"semana de 21/09/2026 a 25/09/2026 (5 dias completos)"."""
    semana = (bloco.get("janela") or {}).get("semana")
    if not semana:
        return None
    dias = semana.get("dias")
    return (
        f"semana {periodo_br(semana['de'], semana['ate'])}"
        + (f" ({contagem(dias, 'dia completo', 'dias completos')})" if dias else "")
    )


def prazos(bloco: dict) -> list[str]:
    return [p for p in (prazo_da_semana(bloco), prazo_de_3_meses(bloco)) if p]


def _data_da_base(bloco: dict) -> str:
    texto = (bloco.get("base") or {}).get("data_referencia")
    return data_br(texto) if texto else ""


def _resumo_da_base(bloco: dict) -> str:
    """"Planilha de 30/11/2026: 412 fundos em 96 mandatos (XP Seguros 120, BTG Pactual 98...)"."""
    base = bloco.get("base") or {}
    if not base:
        return ""
    por_casa = {c["platform_id"]: c["label"] for c in bloco.get("casas") or []}
    partes = ", ".join(
        f"{por_casa.get(pid, pid)} {milhar(n)}"
        for pid, n in (base.get("por_seguradora") or {}).items() if n
    )
    data = _data_da_base(bloco)
    return (
        f"Planilha de seguradoras{f' de {data}' if data else ''}: "
        f"{contagem(base.get('total', 0), 'fundo', 'fundos')} em "
        f"{contagem(base.get('mandatos', 0), 'mandato', 'mandatos')}"
        + (f" ({partes})" if partes else "")
    )


# --- as notas de metodologia -----------------------------------------------------


def notas_do_gap(bloco: dict) -> list[str]:
    """Como ler a secao de gaps: o criterio, a captacao e o prazo."""
    funil = bloco["funil"]
    notas = [
        "Mandato Mãe Prev. é a estratégia, como a planilha de seguradoras a define: "
        "veículos de seguradoras diferentes com o mesmo mandato são a mesma estratégia, "
        "mesmo com CNPJ diferente.",
        "Gap é o mandato que ao menos uma outra seguradora tem e a XP Seguros não. "
        "Gap de estratégia: a gestora já está na XP Seguros (inclusão operacional). Gap de "
        "gestora: a gestora não está (abrir gestora). Produto do concorrente: a gestora é do "
        "grupo de todas as seguradoras que o oferecem, e fica fora da conta.",
        "Captação: a do fundo no informe diário da CVM. Em previdência o cotista do FIE é a "
        "seguradora, então o fluxo do veículo é o dos planos dela. Soma dos veículos de "
        "fora no mandato, sem o movimento estrutural.",
    ]
    if bloco.get("com_ritmo"):
        notas.append(
            "Na lista: o mandato capta nos 3 meses, o ritmo da semana é acelerando "
            "(captação por dia mais de 25% acima da das 12 semanas anteriores) e a captação "
            "da semana passa de R$ 10 MM."
        )
    elif funil["para_trazer"]:
        notas.append(
            "Sem semana completa no informe: a lista traz todos os mandatos que captam "
            "nos 3 meses, sem o filtro de ritmo."
        )
    return notas


def notas_da_comparacao(bloco: dict) -> list[str]:
    return [
        "A captação é comparada em % do PL de início dos veículos de cada seguradora no "
        "mandato, nos 3 meses: o veículo maior não ganha sempre. Só vale com PL de início "
        "de ao menos R$ 1 MM.",
        f"Em linha: diferença de até {bloco['faixa_em_linha_pp']:.0f} ponto percentual do PL "
        "entre as duas. A leitura do mandato compara a XP Seguros com a mediana das outras "
        "seguradoras que o têm.",
    ]


def _linha_dos_prazos(bloco: dict) -> str | None:
    p = prazos(bloco)
    return ("Prazos: " + "; ".join(p) + ".") if p else None


# --- numeros em destaque ----------------------------------------------------------


def numeros_dos_gaps(bloco: dict) -> list[tuple]:
    """[(valor, rotulo, marcar)] da secao de gaps, sem os que nao existem."""
    funil = bloco["funil"]
    totais = bloco["totais_dos_gaps"]
    com_ritmo = bloco.get("com_ritmo")
    numeros: list[tuple] = []
    um = funil["captando"] == 1
    if bloco.get("com_fluxo"):
        if com_ritmo:
            rotulo = (
                "mandato para trazer, captando e acelerando" if um
                else "mandatos para trazer, captando e acelerando"
            )
        else:
            rotulo = "mandato para trazer que capta" if um else "mandatos para trazer que captam"
        numeros.append((str(funil["captando"]), rotulo, True))
        if com_ritmo and totais["captacao_semana"] is not None:
            numeros.append((mm(totais["captacao_semana"]), "captação deles na semana", False))
        if totais["captacao_3m"] is not None:
            numeros.append((mm(totais["captacao_3m"]), "captação deles em 3 meses", False))
    numeros.append((str(funil["para_trazer"]), "mandatos que a XP Seguros não tem", False))
    if funil["produto_do_concorrente"]:
        numeros.append(
            (str(funil["produto_do_concorrente"]), "produto do concorrente, fora da conta", False)
        )
    return numeros


# --- as listas -------------------------------------------------------------------


def gaps_da_lista(bloco: dict) -> list[dict]:
    """Os gaps do digest: os que a XP pode trazer e entram na lista, em ordem.

    Sem o informe diario (ou sem mandato captando), cai nos primeiros por esforco:
    a lista nunca some em silencio, e o aviso diz que nao ha captacao.
    """
    para_trazer = [g for g in bloco["gaps"] if g["esforco"] and g["veredito"] != "produto_do_concorrente"]
    if not bloco.get("com_fluxo"):
        return para_trazer
    return [g for g in para_trazer if g.get("na_lista")]


def _celula_da_semana_html(gap: dict) -> str:
    if gap.get("captacao_semana") is None:
        return "-"
    texto = esc(mm(gap["captacao_semana"]))
    ritmo = gap.get("ritmo")
    if ritmo and ritmo != "sem_serie":
        texto += miudo(esc(nome_da_tendencia(ritmo)))
    return texto


def _semana_md(gap: dict) -> str:
    if gap.get("captacao_semana") is None:
        return "-"
    ritmo = gap.get("ritmo")
    texto = mm(gap["captacao_semana"])
    if ritmo and ritmo != "sem_serie":
        texto += f" ({nome_da_tendencia(ritmo).lower()})"
    return texto


def _comparados(mandato: dict) -> list[dict]:
    """Os pares com numero, do que mais difere da XP (para menos) ao que menos."""
    return sorted(
        (p for p in mandato["pares"] if p["delta_pp"] is not None),
        key=lambda p: p["delta_pp"],
    )


def _celula_do_xp(mandato: dict) -> tuple[str, str]:
    """(captacao em R$, % do PL) da XP no mandato."""
    xp = mandato["xp"]
    return mm(xp["captacao_3m"]), pct_do_pl(xp["pct_pl"])


def _celula_das_outras(mandato: dict) -> list[str]:
    return [
        f"{p['label']}: {pct_do_pl(p['pct_pl'])} do PL, {mm(p['captacao_3m'])}"
        for p in mandato["pares"]
    ]


def _diferenca(mandato: dict) -> str:
    """A maior diferenca da XP contra uma seguradora, com o nome dela."""
    comparados = _comparados(mandato)
    if not comparados:
        return "-"
    alvo = comparados[0] if mandato["leitura"] == CAPTA_MENOS else comparados[-1]
    return f"{pp(alvo['delta_pp'])} contra {alvo['label']}"


def _comuns_por_leitura(bloco: dict, leitura: str, limite: int) -> tuple[list[dict], int]:
    todos = [m for m in bloco["comuns"] if m["leitura"] == leitura]
    return todos[:limite], max(0, len(todos) - limite)


# --- markdown ---------------------------------------------------------------------


def _md_tabela(cabecalho: list[str], linhas: list[list[str]]) -> list[str]:
    return [
        "| " + " | ".join(cabecalho) + " |",
        "|" + "|".join("---:" if i else "---" for i in range(len(cabecalho))) + "|",
        *("| " + " | ".join(linha) + " |" for linha in linhas),
    ]


def md_mandatos(bloco: dict | None) -> list[str]:
    """As tres secoes do digest em markdown."""
    if not bloco:
        return []
    if not bloco.get("available"):
        return [
            f"## {TITULO_GAPS}", "",
            f"Análise suprimida nesta execução: {bloco.get('reason')}.", "",
        ]

    linhas = [f"## {TITULO_GAPS}", ""]
    linhas += [f"- **{n[0]}** {n[1]}" for n in numeros_dos_gaps(bloco)] + [""]
    lista = gaps_da_lista(bloco)[:GAPS_NO_DIGEST]
    if lista:
        linhas += [
            f"**Os {len(lista)} primeiros**, por esforço e captação em 3 meses"
            if len(lista) > 1 else "**O primeiro**, por esforço e captação em 3 meses",
            "",
            *_md_tabela(
                ["Mandato", "Seguradoras", "Semana", "3 meses", "Esforço"],
                [
                    [
                        f"{g['mandato']} ({g['gestora']})" if g["gestora"] else g["mandato"],
                        _seguradoras(g), _semana_md(g), mm(g["captacao_3m"]), g["esforco"],
                    ]
                    for g in lista
                ],
            ),
            "",
        ]
        resto = len(gaps_da_lista(bloco)) - len(lista)
        if resto > 0:
            linhas += [f"Mais {milhar(resto)} na planilha.", ""]
    else:
        linhas += [
            "Nenhum mandato que a XP Seguros não tem capta e acelera na semana.", "",
        ]
    linhas += [f"_{n}_" for n in notas_do_gap(bloco)]
    prazo = _linha_dos_prazos(bloco)
    if prazo:
        linhas.append(f"_{prazo}_")
    linhas.append("")

    linhas += [f"## {TITULO_COMUNS}", ""]
    if not bloco["comparacao"]:
        linhas += [
            "Nenhum mandato em comum entre a XP Seguros e as outras seguradoras "
            "nesta planilha.", "",
        ]
    else:
        linhas += _md_tabela(
            ["Seguradora", "Mandatos em comum", "XP capta mais", "Em linha", "XP capta menos",
             "Sem base", "XP menos a seguradora (3 meses)"],
            [
                [
                    c["label"], str(c["mandatos_em_comum"]), str(c["xp_capta_mais"]),
                    str(c["em_linha"]), str(c["xp_capta_menos"]), str(c["sem_base"]),
                    mm(c["saldo_3m"]),
                ]
                for c in bloco["comparacao"]
            ],
        ) + [""]
        for chave, titulo, limite in (
            (CAPTA_MENOS, "Onde a XP Seguros capta menos", COMUNS_NO_DIGEST),
            (CAPTA_MAIS, "Onde a XP Seguros capta mais", 3),
        ):
            mandatos, resto = _comuns_por_leitura(bloco, chave, limite)
            if not mandatos:
                continue
            linhas += [
                f"**{titulo}**, em % do PL de início nos 3 meses", "",
                *_md_tabela(
                    ["Mandato", "XP Seguros", "Outras seguradoras", "Diferença"],
                    [
                        [
                            m["mandato"],
                            "{} do PL, {}".format(*reversed(_celula_do_xp(m))),
                            "; ".join(_celula_das_outras(m)),
                            _diferenca(m),
                        ]
                        for m in mandatos
                    ],
                ),
                "",
            ]
            if resto:
                linhas += [f"Mais {milhar(resto)} na planilha.", ""]
        linhas += [f"_{n}_" for n in notas_da_comparacao(bloco)]
        if prazo:
            linhas.append(f"_{prazo}_")
        linhas.append("")

    linhas += md_base(bloco)
    return linhas


def md_base(bloco: dict) -> list[str]:
    linhas = [f"## {TITULO_BASE}", ""]
    resumo = _resumo_da_base(bloco)
    if resumo:
        linhas += [resumo + ".", ""]
    conferencia = bloco.get("conferencia") or {}
    if conferencia.get("resumo"):
        linhas += [
            f"A planilha tem {contagem(conferencia['a_revisar'], 'item', 'itens')} a revisar "
            f"e {contagem(conferencia['informativos'], 'informativo', 'informativos')} "
            "(todos na planilha de saída, na aba Conferência da base):",
            "",
        ]
        for r in conferencia["resumo"]:
            exemplo = r["exemplos"][0]
            onde = exemplo.get("origem") or ""
            alvo = exemplo.get("nome") or exemplo.get("mandato") or ""
            linhas.append(
                f"- {r['rotulo']}: {r['contagem']}"
                + (f" (por exemplo, {alvo}{', ' + onde if onde else ''})" if alvo or onde else "")
            )
        linhas.append("")
    for aviso in bloco.get("avisos") or []:
        linhas.append(f"_{aviso[:1].upper() + aviso[1:]}._")
    if bloco.get("avisos"):
        linhas.append("")
    return linhas


# --- html de e-mail -----------------------------------------------------------------


def _fundo(mandato: dict) -> str:
    texto = esc(mandato["mandato"])
    if mandato.get("gestora"):
        texto += miudo(esc(mandato["gestora"]))
    return texto


def html_mandatos(bloco: dict | None) -> str:
    """As tres secoes do digest em HTML de e-mail."""
    if not bloco:
        return ""
    partes = [secao(TITULO_GAPS)]
    if not bloco.get("available"):
        partes.append(chamada(
            f"<strong>Análise suprimida nesta execução:</strong> {esc(bloco.get('reason'))}."
        ))
        return "".join(partes)

    partes.append(numeros_em_destaque(numeros_dos_gaps(bloco)))
    todos = gaps_da_lista(bloco)
    lista = todos[:GAPS_NO_DIGEST]
    if lista:
        partes.append(legenda(
            f"**Os {len(lista)} primeiros**, por esforço e captação em 3 meses"
            if len(lista) > 1 else "**O primeiro**, por esforço e captação em 3 meses"
        ))
        partes.append(tabela(
            ["Mandato", "Seguradoras", "Semana", "3 meses", "Esforço"],
            [
                [
                    _fundo(g), esc(_seguradoras(g)), _celula_da_semana_html(g),
                    esc(mm(g["captacao_3m"])), esc(g["esforco"]),
                ]
                for g in lista
            ],
            direita={2, 3}, sinal={2, 3}, compacta=True, larguras={0: 30, 1: 20, 2: 15, 3: 13},
        ))
        partes.append(mais(len(todos) - len(lista), "na planilha"))
    else:
        partes.append(nota("Nenhum mandato que a XP Seguros não tem capta e acelera na semana."))
    corpo = "".join(nota(esc(n)) for n in notas_do_gap(bloco))
    prazo = _linha_dos_prazos(bloco)
    if prazo:
        corpo += nota(esc(prazo))
    partes.append(como_ler(corpo))

    partes.append(secao(TITULO_COMUNS))
    if not bloco["comparacao"]:
        partes.append(nota(
            "Nenhum mandato em comum entre a XP Seguros e as outras seguradoras nesta planilha."
        ))
    else:
        partes.append(tabela(
            ["Seguradora", "Em comum", "XP mais", "Em linha", "XP menos", "Sem base",
             "XP − ela (3 meses)"],
            [
                [
                    esc(c["label"]), esc(str(c["mandatos_em_comum"])),
                    esc(str(c["xp_capta_mais"])), esc(str(c["em_linha"])),
                    esc(str(c["xp_capta_menos"])), esc(str(c["sem_base"])),
                    esc(mm(c["saldo_3m"])),
                ]
                for c in bloco["comparacao"]
            ],
            direita={1, 2, 3, 4, 5, 6}, sinal={6},
        ))
        for chave, titulo, limite in (
            (CAPTA_MENOS, "Onde a XP Seguros capta menos", COMUNS_NO_DIGEST),
            (CAPTA_MAIS, "Onde a XP Seguros capta mais", 3),
        ):
            mandatos, resto = _comuns_por_leitura(bloco, chave, limite)
            if not mandatos:
                continue
            partes.append(legenda(f"**{titulo}**, em % do PL de início nos 3 meses"))
            partes.append(tabela(
                ["Mandato", "XP Seguros", "Outras seguradoras", "Diferença"],
                [
                    [
                        _fundo(m),
                        esc(_celula_do_xp(m)[1]) + miudo(esc(_celula_do_xp(m)[0])),
                        "<br>".join(esc(t) for t in _celula_das_outras(m)),
                        esc(_diferenca(m)),
                    ]
                    for m in mandatos
                ],
                direita={1}, sinal={1}, compacta=True, larguras={0: 28, 1: 14, 2: 38},
            ))
            partes.append(mais(resto, "na planilha"))
        corpo = "".join(nota(esc(n)) for n in notas_da_comparacao(bloco))
        if prazo:
            corpo += nota(esc(prazo))
        partes.append(como_ler(corpo))

    partes.append(html_base(bloco))
    return "".join(partes)


def html_base(bloco: dict) -> str:
    partes = [secao(TITULO_BASE)]
    resumo = _resumo_da_base(bloco)
    if resumo:
        partes.append(nota(esc(resumo) + "."))
    conferencia = bloco.get("conferencia") or {}
    if conferencia.get("resumo"):
        partes.append(tabela(
            ["O que revisar na planilha", "Itens", "Por exemplo"],
            [
                [
                    esc(r["rotulo"]) + miudo(esc(r["gravidade"])),
                    esc(str(r["contagem"])),
                    esc(
                        (r["exemplos"][0].get("nome") or r["exemplos"][0].get("mandato") or "")
                        + (
                            f" ({r['exemplos'][0]['origem']})"
                            if r["exemplos"][0].get("origem") else ""
                        )
                    ),
                ]
                for r in conferencia["resumo"]
            ],
            direita={1}, compacta=True, larguras={0: 38, 1: 10},
        ))
        partes.append(nota(
            "O detalhe, linha a linha, está na aba Conferência da base da planilha de saída."
        ))
    for aviso in bloco.get("avisos") or []:
        partes.append(nota(esc(aviso[:1].upper() + aviso[1:]) + "."))
    return "".join(partes)


# --- console ---------------------------------------------------------------------


def print_mandatos(bloco: dict | None) -> None:
    """O resumo dos mandatos no console: o funil e os gaps que captam."""
    from rich.console import Console
    from rich.table import Table

    console = Console()
    if not bloco:
        return
    if not bloco.get("available"):
        console.print(f"[yellow]Mandatos não calculados:[/] {bloco.get('reason')}")
        return
    funil = bloco["funil"]
    console.print()
    console.print(
        f"[bold]Mandatos[/] - {contagem(funil['mandatos'], 'mandato', 'mandatos')}: "
        f"{funil['em_comum']} em comum, {funil['exclusivos']} só da {bloco['baseline_label']}, "
        f"{contagem(funil['gaps'], 'gap', 'gaps')} ({funil['para_trazer']} para trazer, "
        f"{funil['produto_do_concorrente']} produto do concorrente)"
    )
    if bloco["comparacao"]:
        tabela_ = Table(title="Mesma estratégia: a XP Seguros contra cada seguradora", title_style="bold")
        for titulo in (
            "Seguradora", "Em comum", "XP capta mais", "Em linha", "XP capta menos", "Sem base"
        ):
            tabela_.add_column(titulo, justify="left" if titulo == "Seguradora" else "right")
        for c in bloco["comparacao"]:
            tabela_.add_row(
                c["label"], str(c["mandatos_em_comum"]), str(c["xp_capta_mais"]),
                str(c["em_linha"]), str(c["xp_capta_menos"]), str(c["sem_base"]),
            )
        console.print(tabela_)
    lista = gaps_da_lista(bloco)[:GAPS_NO_DIGEST]
    if lista:
        tabela_ = Table(title="Gaps por mandato que captam", title_style="bold")
        for titulo in ("Mandato", "Seguradoras", "3 meses", "Esforço"):
            tabela_.add_column(titulo, justify="right" if titulo == "3 meses" else "left")
        for g in lista:
            tabela_.add_row(g["mandato"], _seguradoras(g), mm(g["captacao_3m"]), g["esforco"])
        console.print(tabela_)
    for linha in prazos(bloco):
        console.print(f"[dim]Prazo: {linha}[/]")
    conferencia = bloco.get("conferencia") or {}
    if conferencia.get("a_revisar"):
        console.print(
            f"[yellow]Planilha: {contagem(conferencia['a_revisar'], 'item', 'itens')} a revisar[/] "
            "- python -m shelf_monitor.previdencia conferir"
        )
    for aviso in bloco.get("avisos") or []:
        console.print(f"[dim]{aviso}[/]")


def print_conferencia(conferencia: dict, por_tipo: int = 12) -> None:
    """A conferencia da base no console: cada tipo com os itens e a linha de origem."""
    from rich.console import Console

    console = Console()
    if not conferencia.get("resumo"):
        console.print("[green]Nada a revisar na planilha de seguradoras.[/]")
        return
    console.print(
        f"[bold]Planilha de seguradoras:[/] {contagem(conferencia['a_revisar'], 'item', 'itens')} "
        f"a revisar, {contagem(conferencia['informativos'], 'informativo', 'informativos')}"
    )
    for resumo in conferencia["resumo"]:
        cor = "yellow" if resumo["gravidade"] == "revisar" else "dim"
        console.print()
        console.print(f"[{cor}]{resumo['rotulo']}[/] - {resumo['contagem']}")
        itens = [i for i in conferencia["itens"] if i["tipo"] == resumo["tipo"]]
        for item in itens[:por_tipo]:
            alvo = item.get("nome") or item.get("mandato") or ""
            console.print(
                f"  {item.get('origem') or '-'}: "
                + (f"{alvo} - " if alvo else "")
                + (item.get("detalhe") or "")
            )
        if len(itens) > por_tipo:
            console.print(f"  [dim]... e mais {len(itens) - por_tipo} na planilha de saída[/]")
