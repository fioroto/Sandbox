"""Deck executivo (.pptx) gerado a cada coleta.

O dashboard e para explorar; o deck e para decidir: ate 9 slides com a leitura
competitiva das vitrines, prontos para forum ou comite. Consome os mesmos
agregados do dashboard (build_dashboard_data) - um numero nunca diverge entre
as duas superficies.

Estetica: a mesma paleta validada do dashboard (dataviz), fundo claro, texto em
tinta - cor so nas marcas. Tabelas em vez de graficos onde poucos numeros
precisos decidem (custo, ticket); barras desenhadas como retangulos onde a
comparacao visual importa (arquitetura aberta).
"""
from __future__ import annotations

from pathlib import Path

from shelf_monitor.config import Config
from shelf_monitor.models import RunReport
from shelf_monitor.report.aggregate import build_dashboard_data, listing_funds, resumo_do_funil
from shelf_monitor.report.custo import classes_com_indice, nota_das_classes
from shelf_monitor.report.mandatos import (
    gaps_da_lista,
    mm as _mm_mandato,
    pct_do_pl,
    piso as _piso_dos_mandatos,
    pp as _pp_mandato,
    prazos as _prazos_dos_mandatos,
)
from shelf_monitor.report.shared import (
    fontes_do_relatorio,
    movimentos_de_vitrine,
    rotulo_da_casa,
)
from shelf_monitor.report.shared.nomes import nome_de_fundo
from shelf_monitor.texto import competencia_br, periodo_br

# Paleta de referencia (modo claro) - a mesma do dashboard.
_INK = "0B0B0B"
_INK_SOFT = "52514E"
_MUTED = "898781"
_SURFACE = "FCFCFB"
_GRID = "E1E0D9"
_SERIES = ["2A78D6", "EB6834", "1BAF7A", "EDA100", "E87BA4"]
_SEQ = ["CDE2FB", "9EC5F4", "6DA7EC", "3987E5", "256ABF", "184F95", "0D366B"]
_FONT = "Calibri"

_SLIDE_W_IN = 13.333
_SLIDE_H_IN = 7.5


def _fmt(value: object) -> str:
    if value is None:
        return "-"
    if isinstance(value, float) and not value.is_integer():
        return f"{value:,.2f}".replace(",", "@").replace(".", ",").replace("@", ".")
    return f"{int(value):,}".replace(",", ".")


def render_deck(config: Config, report: RunReport) -> Path:
    from pptx import Presentation
    from pptx.util import Inches

    data = build_dashboard_data(report)
    listing = data.get("listing") or {}
    platforms = [p for p in listing.get("platforms", []) if p.get("total")]

    prs = Presentation()
    prs.slide_width = Inches(_SLIDE_W_IN)
    prs.slide_height = Inches(_SLIDE_H_IN)

    matrix = listing.get("matrix") or []
    # Matriz so de "sem classificacao" nao e matriz - e a ausencia da base.
    if len(matrix) == 1 and matrix[0].get("category") == "Sem classificação":
        matrix = []

    _cover(prs, report, config.capa_deck)
    _headline(prs, data, platforms)
    if matrix:
        _matrix(prs, {**listing, "matrix": matrix}, platforms)
    gaps = data.get("gaps") or {}
    # Slide de gaps so quando ha o que decidir: baseline com vitrine e ao
    # menos um gap. A supressao ja aparece no dashboard e no digest.
    if gaps.get("available") and gaps.get("total_gaps"):
        _gaps(prs, gaps)
    # Previdencia: o gap por CNPJ nao se aplica, e a comparacao e por mandato.
    if (report.mandatos or {}).get("available"):
        _mandatos_gaps(prs, report.mandatos)
        _mandatos_comuns(prs, report.mandatos)
    if platforms:
        _architecture(prs, platforms)
        _costs(prs, platforms, data.get("custo"))
    _captacao(prs, data.get("flow") or {})
    _movements(prs, report)
    _cvm_radar(prs, data)
    _methodology(prs, report, data)
    _fontes(prs, report, config)

    config.reports_dir.mkdir(parents=True, exist_ok=True)
    path = (
        config.reports_dir
        / f"{config.prefixo_arquivo}-{report.generated_at.date().isoformat()}.pptx"
    )
    prs.save(path)
    return path


# --- blocos de layout --------------------------------------------------------


def _blank(prs):
    return prs.slides.add_slide(prs.slide_layouts[6])


def _text(slide, x, y, w, h, text, size, *, bold=False, color=_INK, align=None):
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor

    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    frame = box.text_frame
    frame.word_wrap = True
    paragraph = frame.paragraphs[0]
    if align is not None:
        paragraph.alignment = align
    run = paragraph.add_run()
    run.text = text
    run.font.name = _FONT
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)
    return box


def _title(slide, text, subtitle=None):
    _text(slide, 0.6, 0.35, 12.1, 0.6, text, 24, bold=True)
    if subtitle:
        _text(slide, 0.6, 0.95, 12.1, 0.5, subtitle, 12, color=_INK_SOFT)


def _rect(slide, x, y, w, h, color, *, line=False):
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Inches
    from pptx.dml.color import RGBColor

    shape = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h)
    )
    shape.fill.solid()
    shape.fill.fore_color.rgb = RGBColor.from_string(color)
    if line:
        shape.line.color.rgb = RGBColor.from_string(_GRID)
        shape.line.width = 12700  # 1pt
    else:
        shape.line.fill.background()
    shape.shadow.inherit = False
    return shape


def _table(slide, x, y, w, headers, rows, *, col_widths=None, size=11):
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor

    height = Inches(0.32 * (len(rows) + 1))
    shape = slide.shapes.add_table(
        len(rows) + 1, len(headers), Inches(x), Inches(y), Inches(w), height
    )
    table = shape.table
    table.first_row = False
    table.horz_banding = False
    if col_widths:
        total = sum(col_widths)
        for index, fraction in enumerate(col_widths):
            table.columns[index].width = Inches(w * fraction / total)

    def style(cell, text, *, bold=False, color=_INK, fill="FFFFFF"):
        cell.fill.solid()
        cell.fill.fore_color.rgb = RGBColor.from_string(fill)
        frame = cell.text_frame
        frame.word_wrap = True
        paragraph = frame.paragraphs[0]
        run = paragraph.add_run() if not paragraph.runs else paragraph.runs[0]
        run.text = text
        run.font.name = _FONT
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = RGBColor.from_string(color)

    for index, header in enumerate(headers):
        style(table.cell(0, index), header, bold=True, color=_INK_SOFT, fill="F1F0EC")
    for row_index, row in enumerate(rows, start=1):
        for col_index, value in enumerate(row):
            if isinstance(value, tuple):
                text, fill, ink = value
                style(table.cell(row_index, col_index), text, fill=fill, color=ink)
            else:
                style(table.cell(row_index, col_index), str(value))
    return table


# --- slides ------------------------------------------------------------------


def _cover(prs, report: RunReport, titulo: str):
    slide = _blank(prs)
    _rect(slide, 0, 0, _SLIDE_W_IN, _SLIDE_H_IN, _SURFACE)
    _rect(slide, 0.6, 2.1, 1.6, 0.06, _SERIES[0])
    _text(slide, 0.6, 2.4, 11, 1.0, titulo, 40, bold=True)
    _text(slide, 0.6, 3.3, 11, 0.6, "Leitura competitiva das vitrines de varejo", 18,
          color=_INK_SOFT)
    houses = ", ".join(s.platform for s in report.snapshots)
    _text(slide, 0.6, 6.4, 11, 0.4,
          f"Coleta de {report.generated_at.strftime('%d/%m/%Y')} - casas: {houses}",
          11, color=_MUTED)


def _headline(prs, data: dict, platforms: list[dict]):
    slide = _blank(prs)
    _rect(slide, 0, 0, _SLIDE_W_IN, _SLIDE_H_IN, _SURFACE)
    _title(slide, "A vitrine em números",
           "Vitrine = a listagem que o cliente vê na casa; catálogo = tudo que ela "
           "administra (Open Finance)")

    tiles = [
        (p["label"], _fmt(p["total"]), f"catálogo: {_fmt(p.get('catalog_total'))}")
        for p in platforms
    ] or [("Sem vitrines coletadas", "-", "rode a coleta com navegador")]
    # Previdencia: cruzar vitrines por CNPJ mede o veiculo de cada seguradora.
    sem_cnpj = (data.get("suprimidos") or {}).get("cnpj")
    shared = (data.get("listing") or {}).get("shared_all")
    if shared and not sem_cnpj:
        tiles.append(("Em 2+ vitrines", _fmt(shared), "mesmo CNPJ"))

    width = 2.85
    for index, (label, value, note) in enumerate(tiles[:4]):
        x = 0.6 + index * (width + 0.25)
        _rect(slide, x, 1.8, width, 1.7, "FFFFFF", line=True)
        _text(slide, x + 0.2, 1.95, width - 0.4, 0.35, label.upper(), 10.5, color=_INK_SOFT)
        _text(slide, x + 0.2, 2.35, width - 0.4, 0.7, value, 30, bold=True)
        _text(slide, x + 0.2, 3.05, width - 0.4, 0.35, note, 10, color=_MUTED)

    exclusives = [(p["label"], p.get("exclusive", 0)) for p in platforms]
    if exclusives and sem_cnpj:
        _text(slide, 0.6, 4.0, 12, 0.4, "Fundos só nesta vitrine (por CNPJ)", 14, bold=True)
        _text(slide, 0.6, 4.5, 12, 1.2, f"Não se aplica a este monitor: {sem_cnpj}.",
              11, color=_MUTED)
    elif exclusives:
        _text(slide, 0.6, 4.0, 12, 0.4, "Fundos só nesta vitrine (por CNPJ)", 14, bold=True)
        _table(
            slide, 0.6, 4.5, 6.5,
            ["Casa", "Fundos de varejo que só ela oferta"],
            [[label, _fmt(count)] for label, count in exclusives],
            col_widths=[2, 3],
        )


def _matrix(prs, listing: dict, platforms: list[dict]):
    slide = _blank(prs)
    _rect(slide, 0, 0, _SLIDE_W_IN, _SLIDE_H_IN, _SURFACE)
    _title(slide, "Matriz vitrine - casa x classe ANBIMA",
           "Classificação oficial (join por CNPJ com o registro CVM); "
           "mais escuro = mais fundos")

    matrix = listing["matrix"][:12]
    max_value = max(
        (v for row in matrix for v in row["counts"].values()), default=1
    ) or 1

    def cell(value: int):
        if not value:
            return ("-", "FFFFFF", _MUTED)
        index = min(len(_SEQ) - 1, int((value / max_value) * len(_SEQ)))
        ink = "FFFFFF" if index >= 3 else _INK
        return (_fmt(value), _SEQ[index], ink)

    headers = ["Classe ANBIMA", *(p["label"] for p in platforms)]
    rows = [
        [row["category"], *(cell(row["counts"].get(p["platform_id"], 0)) for p in platforms)]
        for row in matrix
    ]
    _table(slide, 0.6, 1.6, 12.1, headers, rows,
           col_widths=[3.2, *([1.0] * len(platforms))], size=10)


def _gaps(prs, gaps: dict):
    slide = _blank(prs)
    _rect(slide, 0, 0, _SLIDE_W_IN, _SLIDE_H_IN, _SURFACE)
    funil = resumo_do_funil(gaps)
    _title(slide, "Gaps de prateleira - o que os concorrentes vitrinam e a XP não",
           funil or
           "Fundo de varejo na vitrine de 1+ concorrente e fora da vitrine da XP "
           "(por CNPJ); o catálogo Open Finance não conta em nenhum dos lados")

    if (gaps.get("carteira") or {}).get("available"):
        # Com a carteira da CVM a manchete e o gap REAL: o aparente que a XP
        # cobre - por fundo dela, pela lista da casa ou em outra liquidez - nao
        # e decisao de comite. O tile da lista so quando ela foi lida contra a
        # vitrine: sem ela, "0" afirmaria o que ninguem checou.
        tiles = [
            ("Gaps reais", _fmt(gaps["total_gaps"]), "a XP não tem de forma nenhuma"),
            ("Cobertos: fundo da XP", _fmt(gaps.get("total_cobertos", 0)),
             "espelho, equivalente ou correlato"),
        ]
        lista = ((gaps.get("lentes") or {}).get("distribuivel") or {}).get("available")
        if lista and gaps.get("base") == "vitrine":
            tiles.append(("Cobertos: lista da casa", _fmt(gaps.get("gaps_na_lista", 0)),
                          "a XP distribui ou pode distribuir"))
        tiles.append(("Cobertos: outra liquidez", _fmt(gaps.get("gaps_liquidez", 0)),
                      "a XP tem a estratégia em outro D+"))
    else:
        tiles = [
            ("Fundos de gap", _fmt(gaps["total_gaps"]), "fora da vitrine XP"),
            ("Em 2+ vitrines", _fmt(gaps["multi_house_gaps"]), "mais de uma casa"),
            ("Vitrine da XP", _fmt(gaps["baseline_listing_total"]), "base de comparação"),
        ]
    width = 2.85
    for index, (label, value, note) in enumerate(tiles):
        x = 0.6 + index * (width + 0.25)
        _rect(slide, x, 1.55, width, 1.35, "FFFFFF", line=True)
        _text(slide, x + 0.2, 1.68, width - 0.4, 0.35, label.upper(), 10.5,
              color=_INK_SOFT)
        _text(slide, x + 0.2, 2.02, width - 0.4, 0.6, value, 26, bold=True)
        _text(slide, x + 0.2, 2.6, width - 0.4, 0.3, note, 10, color=_MUTED)

    def money(value):
        return f"R$ {_fmt(value)}" if value is not None else "-"

    def pct(value):
        return f"{_fmt(value)}%" if value is not None else "-"

    def clip(name: str) -> str:
        name = nome_de_fundo(name)
        return name if len(name) <= 60 else name[:57] + "..."

    funds = gaps.get("funds") or []
    if funds:
        # "por presenca" era o criterio antigo. A lista chega ordenada por
        # esforco de incluir e, dentro de cada faixa, pela captacao - a mesma
        # ordem do dashboard, do digest e da planilha. Num slide de decisao,
        # abrir pelo que nao se transfere seria o pior comeco possivel.
        _text(slide, 0.6, 3.1, 7.5, 0.35,
              "Maiores gaps (pelo que dá para fechar)", 13, bold=True)

        def mm(valor):
            if valor is None:
                return "-"
            return f"{valor / 1e6:+,.0f} MM".replace(",", ".")

        _table(
            slide, 0.6, 3.5, 7.5,
            ["Fundo", "Categoria", "Casas", "Captação", "Esforço"],
            [
                [clip(f["name"]), f["category"], f["houses_label"],
                 mm(f.get("captacao_liquida")), f.get("esforco") or "-"]
                for f in funds[:8]
            ],
            col_widths=[2.7, 1.5, 1.2, 1.0, 1.1], size=10,
        )

    categories = gaps.get("categories") or []
    if categories:
        _text(slide, 8.4, 3.1, 4.3, 0.35, "Categorias em déficit", 13, bold=True)

        def best_label(entry):
            best = entry["best_competitor"]
            return f"{best['label']} ({best['count']})" if best else "-"

        _table(
            slide, 8.4, 3.5, 4.3,
            ["Categoria", "XP", "Melhor conc.", "Gaps"],
            [
                [entry["category"], _fmt(entry["xp"]), best_label(entry),
                 _fmt(entry["gap_count"])]
                for entry in categories[:5]
            ],
            col_widths=[1.8, 0.5, 1.4, 0.6], size=10,
        )

    notes = []
    if gaps.get("baseline_warning"):
        notes.append(f"Atenção: {gaps['baseline_warning']}.")
    if gaps.get("excluded"):
        out = "; ".join(f"{e['label']} ({e['reason']})" for e in gaps["excluded"])
        notes.append(f"Fora do universo: {out}.")
    carteira = gaps.get("carteira") or {}
    if carteira.get("available") and carteira.get("competencias"):
        notes.append(
            "Espelho e equivalência pela carteira mensal da CVM de "
            f"{competencia_br(carteira['competencias'][0])}."
        )
    elif carteira.get("aviso"):
        notes.append(f"Atenção: {carteira['aviso']}.")
    notes.append(
        "Lista completa na planilha (abas Gaps XP e Gaps cobertos)."
        if gaps.get("cobertos") or gaps.get("total_cobertos")
        else "Lista completa na planilha (aba Gaps XP)."
    )
    _text(slide, 0.6, 6.95, 12.1, 0.4, " ".join(notes), 9.5, color=_MUTED)


def _mandatos_gaps(prs, bloco: dict):
    """Os mandatos que a casa-base nao tem e outras seguradoras tem, com o que captam."""
    funil = bloco["funil"]
    base = bloco["baseline_label"]
    slide = _blank(prs)
    _rect(slide, 0, 0, _SLIDE_W_IN, _SLIDE_H_IN, _SURFACE)
    n = funil["para_trazer"]
    _title(
        slide,
        f"{n} {'mandato' if n == 1 else 'mandatos'} que a {base} não tem "
        f"e outras seguradoras têm",
        "Mandato Mãe Prev. da planilha de seguradoras - a mesma estratégia, mesmo com CNPJ "
        "diferente em cada seguradora. " + "; ".join(_prazos_dos_mandatos(bloco)),
    )
    numeros = [(str(n), "mandatos que a XP não tem")]
    if bloco.get("com_fluxo"):
        numeros.insert(0, (
            str(funil["captando"]),
            "captando e acelerando" if bloco.get("com_ritmo") else "que captam em 3 meses",
        ))
        totais = bloco["totais_dos_gaps"]
        if totais["captacao_3m"] is not None:
            numeros.append((_mm_mandato(totais["captacao_3m"]), "captação deles em 3 meses"))
    if funil["produto_do_concorrente"]:
        numeros.append((str(funil["produto_do_concorrente"]), "produto do concorrente"))
    x = 0.6
    for valor, rotulo in numeros:
        _text(slide, x, 1.55, 2.9, 0.6, valor, 28, bold=True)
        _text(slide, x, 2.15, 2.9, 0.4, rotulo, 11, color=_INK_SOFT)
        x += 3.05

    lista = gaps_da_lista(bloco)[:10]
    if not lista:
        _text(slide, 0.6, 3.0, 12, 0.5,
              "Nenhum mandato que a XP Seguros não tem capta e acelera na semana.", 14,
              color=_INK_SOFT)
        return
    _table(
        slide, 0.6, 2.85, 12.1,
        ["Mandato", "Gestora", "Seguradoras", "Semana", "3 meses", "Esforço"],
        [
            [
                g["mandato"], g["gestora"] or "-",
                ", ".join(c["label"] for pid, c in g["casas"].items() if pid != bloco["baseline_id"]),
                _mm_mandato(g["captacao_semana"]), _mm_mandato(g["captacao_3m"]), g["esforco"],
            ]
            for g in lista
        ],
        col_widths=[3, 2.6, 2.6, 1.2, 1.2, 2.0], size=10,
    )


def _mandatos_comuns(prs, bloco: dict):
    """Onde a casa-base capta mais ou menos que outra seguradora no mesmo mandato."""
    if not bloco["comparacao"]:
        return
    base = bloco["baseline_label"]
    comuns = bloco["comuns"]
    menos = [m for m in comuns if m["leitura"] == "capta_menos"]
    slide = _blank(prs)
    _rect(slide, 0, 0, _SLIDE_W_IN, _SLIDE_H_IN, _SURFACE)
    _title(
        slide,
        f"Na mesma estratégia, a {base} capta menos em {len(menos)} de {len(comuns)} "
        f"mandatos em comum",
        "Captação em % do PL de início dos veículos de cada seguradora no mandato. "
        + "; ".join(_prazos_dos_mandatos(bloco)),
    )
    _table(
        slide, 0.6, 1.6, 12.1,
        ["Seguradora", "Em comum", "XP capta mais", "Em linha", "XP capta menos", "Sem base",
         "XP menos a seguradora"],
        [
            [
                c["label"], str(c["mandatos_em_comum"]), str(c["xp_capta_mais"]),
                str(c["em_linha"]), str(c["xp_capta_menos"]), str(c["sem_base"]),
                _mm_mandato(c["saldo_3m"]),
            ]
            for c in bloco["comparacao"]
        ],
        col_widths=[2.6, 1.3, 1.5, 1.3, 1.6, 1.2, 2.2], size=11,
    )
    if not menos:
        return
    y = 1.6 + 0.32 * (len(bloco["comparacao"]) + 1) + 0.5
    _text(slide, 0.6, y, 12, 0.4, "Onde a XP Seguros capta menos", 13, bold=True)
    _table(
        slide, 0.6, y + 0.45, 12.1,
        ["Mandato", "XP Seguros", "Outras seguradoras",
         "Diferença" + (f" (piso {_piso_dos_mandatos(bloco)})" if _piso_dos_mandatos(bloco) else "")],
        [
            [
                m["mandato"],
                f"{pct_do_pl(m['xp']['pct_pl'])} do PL, {_mm_mandato(m['xp']['captacao_3m'])}",
                "; ".join(
                    f"{p['label']} {pct_do_pl(p['pct_pl'])}" for p in m["pares"]
                ),
                ", ".join(
                    f"{_pp_mandato(p['delta_pp'])}, {_mm_mandato(p['delta_na_base'])} "
                    f"({p['label']})"
                    for p in m["pares"] if p["delta_pp"] is not None
                ) or "-",
            ]
            for m in menos[:6]
        ],
        col_widths=[3.2, 3.0, 3.6, 3.0], size=10,
    )


def _architecture(prs, platforms: list[dict]):
    slide = _blank(prs)
    _rect(slide, 0, 0, _SLIDE_W_IN, _SLIDE_H_IN, _SURFACE)
    _title(slide, "Arquitetura aberta",
           "Produto de gestora da própria casa vs. de terceiros, na vitrine")

    # Legenda com amostra de cor + rotulo em tinta.
    for index, (color, label) in enumerate(
        [(_SERIES[0], "Gestora da casa"), (_SERIES[1], "Terceiros"), (_GRID, "Sem gestor identificado")]
    ):
        x = 0.6 + index * 2.6
        _rect(slide, x, 1.55, 0.18, 0.18, color)
        _text(slide, x + 0.28, 1.47, 2.2, 0.32, label, 11, color=_INK_SOFT)

    max_total = max(p["total"] for p in platforms)
    plot_w = 8.6
    y = 2.3
    for p in platforms:
        _text(slide, 0.6, y - 0.06, 2.2, 0.35, p["label"], 12, color=_INK)
        x = 3.0
        parts = [
            (p.get("own_product", 0), _SERIES[0]),
            (p.get("third_party", 0), _SERIES[1]),
            (max(0, p["total"] - p.get("own_product", 0) - p.get("third_party", 0)), _GRID),
        ]
        for value, color in parts:
            if not value:
                continue
            width = max(0.03, (value / max_total) * plot_w - 0.03)
            _rect(slide, x, y, width, 0.3, color)
            x += width + 0.03  # gap na cor da superficie
        _text(slide, x + 0.08, y - 0.04, 1.2, 0.32, _fmt(p["total"]), 11, color=_INK_SOFT)
        y += 0.62

    _text(slide, 0.6, y + 0.3, 12, 0.4,
          '"Gestora da casa" segue a mesma watchlist do radar CVM - a definição é uma só.',
          10, color=_MUTED)


def _costs(prs, platforms: list[dict], custo: dict | None = None):
    """Custo relativo a categoria + ticket de entrada, num slide so.

    O deck publicava APENAS os quartis de taxa bruta - justamente a leitura
    que o dashboard desautoriza duas secoes depois da propria ("comparar a
    taxa bruta entre casas mede o mix da prateleira, nao o preco"). Uma casa
    com mais renda fixa (~0,2% a.a.) aparecia mais barata que uma com mais
    acoes (~2%) sem que nenhum produto custasse diferente, e quem via so o
    deck nao tinha como saber disso.

    Agora o indice vem primeiro, quando o extrato da CVM permite calcula-lo, e
    a taxa bruta sai. O ticket fica: aplicacao minima e comparavel entre casas
    sem depender de mix.
    """
    slide = _blank(prs)
    _rect(slide, 0, 0, _SLIDE_W_IN, _SLIDE_H_IN, _SURFACE)

    tem_indice = bool(custo and custo.get("available"))
    _title(
        slide,
        "Custo relativo à categoria e ticket de entrada" if tem_indice
        else "Ticket de entrada",
        "Índice 1,00x = exatamente a mediana da categoria de cada fundo; o que "
        "decide é a diferença ENTRE as casas, não a distância de 1,00x"
        if tem_indice else
        "Quartis da aplicação mínima - quartis mostram a forma da prateleira; "
        "média esconderia",
    )

    def share(value):
        return f"{round((value or 0) * 100)}%" if value is not None else "-"

    minimos = {p["platform_id"]: (p.get("min_quartiles") or {}) for p in platforms}
    rotulos = {p["platform_id"]: p["label"] for p in platforms}

    if tem_indice:
        rows = []
        for casa in custo["casas"]:
            minimo = minimos.get(casa["platform_id"], {})
            indice = casa.get("indice_mediano")
            rows.append([
                casa["label"],
                f"{indice:.2f}x".replace(".", ",") if indice is not None else "-",
                share(casa.get("share_caro")),
                share(casa.get("share_barato")),
                share(casa.get("share_liquidez_imediata")),
                f"R$ {_fmt(minimo.get('median'))}" if minimo.get("median") is not None else "-",
            ])
        cabecalho = ["Casa", "Índice mediano", "Caros", "Baratos",
                     "Resgate até D+1", "Ticket mediano"]
        larguras = [2.2, 1.6, 1.0, 1.1, 1.7, 1.6]
        nota = (
            "Índice = taxa do fundo dividida pela mediana da MESMA categoria no "
            "universo de varejo da CVM. Nenhuma casa cobra 60% acima do mercado: "
            "a vitrine exibe a classe de varejo, que carrega a camada de "
            "distribuição, e o universo inclui classes sem ela."
        )
    else:
        rows = [
            [
                rotulos[pid],
                f"R$ {_fmt(m.get('q1'))}" if m.get("q1") is not None else "-",
                f"R$ {_fmt(m.get('median'))}" if m.get("median") is not None else "-",
                f"R$ {_fmt(m.get('q3'))}" if m.get("q3") is not None else "-",
            ]
            for pid, m in minimos.items()
        ]
        cabecalho = ["Casa", "Mínimo q1", "Mínimo mediano", "Mínimo q3"]
        larguras = [2.6, 2.0, 2.2, 2.0]
        nota = (
            "Custo relativo à categoria não calculado: "
            f"{(custo or {}).get('reason') or 'sem base de mercado importada'}. "
            "A taxa bruta não entra no lugar dele - entre casas ela mede o mix "
            "da prateleira, não o preço do produto."
        )

    _table(slide, 0.6, 1.7, 10.5, cabecalho, rows, col_widths=larguras)
    y = 1.7 + 0.32 * (len(rows) + 1)
    classes = classes_com_indice(custo["casas"]) if tem_indice else []
    if not classes:
        _text(slide, 0.6, y + 0.3, 12, 0.6, nota, 10, color=_MUTED)
        return

    # Por classe de fundo (16/10/2026): o indice de cada casa dentro de cada
    # classe, e de onde sai a prateleira da XP. A nota de cima encolhe para a
    # segunda tabela caber no slide.
    _text(slide, 0.6, y + 0.12, 12, 0.5, nota, 9, color=_MUTED)
    y += 0.75
    linhas = []
    for casa in custo["casas"]:
        celulas = {c["classe"]: c for c in casa.get("por_classe") or []}
        linha = [casa["label"]]
        for classe in classes:
            celula = celulas.get(classe)
            indice = (celula or {}).get("indice_mediano")
            linha.append(
                "-" if celula is None
                else ("-" if indice is None else f"{indice:.2f}x".replace(".", ","))
                + f" ({celula['comparaveis']})"
            )
        linhas.append(linha)
    _table(
        slide, 0.6, y, 2.2 + 1.7 * len(classes), ["Por classe", *classes], linhas,
        col_widths=[2.2] + [1.7] * len(classes), size=10,
    )
    y += 0.32 * (len(linhas) + 1) + 0.1
    _text(
        slide, 0.6, y, 12, 0.8,
        " ".join(filter(None, [
            "Índice mediano da classe; entre parênteses, os fundos comparáveis.",
            nota_das_classes(custo["casas"]),
            custo.get("nota_prateleira"),
        ])),
        9, color=_MUTED,
    )


def _mm_deck(valor: float | None) -> str:
    if valor is None:
        return "-"
    return f"{valor / 1e6:+,.0f} MM".replace(",", ".")


def _captacao(prs, flow: dict):
    """A leitura de captacao num slide: as frases e a tabela por familia.

    O deck nao tinha captacao nenhuma - o bloco que mais separa as vitrines
    (medido em 24/09: -R$ 1,3 bi na XP contra +R$ 3,0 bi no BTG) so saia no
    digest e no dashboard. As frases sao as mesmas das outras superficies.
    """
    if not flow.get("available"):
        return
    slide = _blank(prs)
    _rect(slide, 0, 0, _SLIDE_W_IN, _SLIDE_H_IN, _SURFACE)
    periodo = flow.get("periodo") or {}
    _title(slide, "Captação dos fundos de vitrine",
           f"Informe diário da CVM, {periodo_br(periodo.get('de'), periodo.get('ate'))} - fluxo "
           "do fundo no mercado inteiro, não só o que entrou por cada casa")

    leitura = flow.get("leitura") or []
    y = 1.6
    for frase in leitura:
        _text(slide, 0.6, y, 12.1, 0.55, frase, 11.5)
        y += 0.55

    casas = flow.get("casas") or []
    familias = flow.get("por_categoria") or []
    if casas and familias:
        y += 0.2
        _text(slide, 0.6, y, 12, 0.35, "Por família de ativo", 13, bold=True)
        _table(
            slide, 0.6, y + 0.4, 12.1,
            ["Família", *[c["label"] for c in casas], "Todas as vitrines"],
            [
                [
                    linha["categoria"],
                    *[
                        _mm_deck(linha["casas"][c["platform_id"]]["captacao_liquida"])
                        if linha["casas"].get(c["platform_id"], {}).get("fundos") else "-"
                        for c in casas
                    ],
                    _mm_deck(linha["universo"]["captacao_liquida"]),
                ]
                for linha in familias[:6]
            ],
            col_widths=[2.4, *[1.8] * len(casas), 2.0],
            size=10,
        )


def _movements(prs, report: RunReport):
    slide = _blank(prs)
    _rect(slide, 0, 0, _SLIDE_W_IN, _SLIDE_H_IN, _SURFACE)
    _title(slide, "Movimentos desde a coleta anterior",
           "Entradas e saídas na vitrine de varejo; coletas suspeitas não geram churn")

    rows = []
    for diff in report.shelf_diffs:
        if diff.nova_linha_de_base:
            rows.append([
                rotulo_da_casa(diff.platform), "-", "-",
                f"nova linha de base: {diff.suspect_reason}",
            ])
            continue
        if diff.is_first_run:
            rows.append([rotulo_da_casa(diff.platform), "-", "-", "primeira coleta (linha de base)"])
            continue
        # A mesma conta do digest e do assunto: so a vitrine. O exemplo de
        # entrada tambem - antes o slide citava fundo que so estava no catalogo.
        casa = movimentos_de_vitrine(diff, report.snapshot_for(diff.platform))
        note = "coleta suspeita - saídas suprimidas" if diff.suspect else ""
        sample = ", ".join(nome_de_fundo(f.name) for f in casa.entradas[:3])
        if len(casa.entradas) > 3:
            sample += ", ..."
        rows.append([
            rotulo_da_casa(diff.platform),
            _fmt(len(casa.entradas)),
            "-" if diff.suspect else _fmt(len(casa.saidas)),
            note or sample or "sem movimentos na vitrine",
        ])
    if not rows:
        rows = [["-", "-", "-", "sem diffs nesta execução"]]
    _table(slide, 0.6, 1.7, 12.1,
           ["Casa", "Entradas", "Saídas", "Observação / exemplos de entrada"],
           rows, col_widths=[2.0, 1, 1, 5.4], size=10)


def _cvm_radar(prs, data: dict):
    cvm = data.get("cvm") or {}
    if not cvm.get("available"):
        return
    slide = _blank(prs)
    _rect(slide, 0, 0, _SLIDE_W_IN, _SLIDE_H_IN, _SURFACE)
    _title(slide, "Radar CVM - visão antecipada",
           "Fundos registrados por gestoras ligadas às casas; pré-operacional = "
           "registrado e ainda não lançado")

    houses = cvm.get("houses") or []
    _table(slide, 0.6, 1.6, 7.5,
           ["Casa", "Ativos", "Pré-operacionais"],
           [[h["label"], _fmt(h["total"]), _fmt(h["pre_operational"])] for h in houses],
           col_widths=[2.5, 1.5, 1.5])

    recents = (cvm.get("pre_operational_funds") or [])[:6]
    if recents:
        y = 1.6 + 0.32 * (len(houses) + 1) + 0.4
        _text(slide, 0.6, y, 12, 0.4, "Registros pré-operacionais mais recentes", 13,
              bold=True)
        _table(slide, 0.6, y + 0.45, 12.1,
               ["Fundo", "Casa", "Gestora", "Registro"],
               [[f["name"][:70], f["house_label"], (f.get("manager") or "-")[:40],
                 f.get("registered_at") or "-"] for f in recents],
               col_widths=[5, 1.4, 2.6, 1.2], size=9)


def _fontes(prs, report: RunReport, config: Config):
    """As fontes do relatorio, com o nome clicavel e o endereco visivel.

    Slide proprio porque o de metodologia ja ocupa a pagina inteira com uma
    linha por casa. O endereco vai escrito alem de clicavel: deck impresso ou
    exportado em PDF perde o hiperlink.
    """
    from pptx.util import Pt

    fontes = fontes_do_relatorio(report, config)
    if not fontes:
        return
    slide = _blank(prs)
    _rect(slide, 0, 0, _SLIDE_W_IN, _SLIDE_H_IN, _SURFACE)
    _title(slide, "Fontes", "Onde conferir cada número - clique no nome para abrir")
    y = 1.5
    for fonte in fontes:
        caixa = _text(slide, 0.6, y, 12.1, 0.32, fonte.nome, 12, bold=True)
        caixa.text_frame.paragraphs[0].runs[0].hyperlink.address = fonte.url
        uso = caixa.text_frame.paragraphs[0].add_run()
        uso.text = f" - {fonte.uso}"
        uso.font.size = Pt(11)
        uso.font.name = _FONT
        _text(slide, 0.6, y + 0.3, 12.1, 0.3, fonte.url, 9, color=_MUTED)
        y += 0.62


def _methodology(prs, report: RunReport, data: dict):
    slide = _blank(prs)
    _rect(slide, 0, 0, _SLIDE_W_IN, _SLIDE_H_IN, _SURFACE)
    _title(slide, "Metodologia e proveniência")

    restricted = (data.get("restricted") or {}).get("total") or 0
    lines = [
        ("Vitrine", "fundo presente no canal da própria casa (site, API do portal ou "
                    "área logada). Open Finance = catálogo regulatório, usado para "
                    "enriquecer e como referência."),
        ("Perfil de varejo",
         f"fundos exclusivos/restritos ({_fmt(restricted)} nesta coleta) ficam fora "
         "de toda análise; o inventário deles está na aba 'Restritos (auxiliar)' "
         "da planilha e no dashboard."),
        ("Precedência", "Open Finance > área logada > API do portal > navegador > HTML; "
                        "fontes que faltam preenchem, nunca sobrescrevem."),
    ]
    enrichment = data.get("enrichment")
    identifiable = max(
        (enrichment or {}).get("with_cnpj", 0),
        (enrichment or {}).get("with_cvm_code", 0),
    )
    if identifiable:
        pct = round(100 * enrichment["matched"] / identifiable)
        lines.append(("Normalização ANBIMA",
                      f"join com o registro oficial CVM por CNPJ e por código: "
                      f"{_fmt(enrichment['matched'])} de {_fmt(identifiable)} fundos "
                      f"identificáveis ({pct}%); a gestora vem do registro em "
                      f"{_fmt(enrichment.get('managers_from_cvm', 0))} deles."))
    else:
        lines.append(("Normalização ANBIMA",
                      "não aplicada - base de mercado não importada "
                      "(python -m shelf_monitor market)."))
    for snapshot in report.snapshots:
        # `listing_funds` e nao `f.on_listing` direto: a vitrine de varejo tira
        # os exclusivos/restritos. Contando so `on_listing`, o deck publicava um
        # numero de vitrine MAIOR que o do dashboard para a mesma coleta.
        listing_count = len(listing_funds(snapshot))
        lines.append((
            rotulo_da_casa(snapshot.platform),
            f"{snapshot.collected_at.strftime('%d/%m/%Y')} - status "
            f"{snapshot.status.value}; vitrine {_fmt(listing_count)} de "
            f"{_fmt(len(snapshot.funds))}"
            + (f"; obs: {snapshot.error[:120]}" if snapshot.error else ""),
        ))

    y = 1.5
    for key, value in lines:
        _text(slide, 0.6, y, 2.4, 0.4, key, 11, bold=True, color=_INK_SOFT)
        _text(slide, 3.1, y, 9.6, 0.62, value, 10.5)
        y += 0.62
