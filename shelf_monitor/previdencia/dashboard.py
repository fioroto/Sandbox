"""Dashboard do monitor de previdencia: o molde do de fundos, com o que a previdencia mede.

A pagina e a do monitor de fundos (`shelf_monitor.report.dashboard`): tema
claro, visao executiva no topo - manchetes, leituras e placar, em HTML estatico
que aparece mesmo sem script - e cada bloco analitico num painel recolhido,
desenhado pelo mesmo JS a partir do mesmo JSON. O que muda e o conteudo.

Desde 30/11/2026 as casas sao as seguradoras (XP Seguros, BTG Pactual, Itau,
Brasilprev e Bradesco) e a unidade de comparacao e o Mandato Mae da planilha de
seguradoras (`previdencia.mandatos`). Renderizado pelo dashboard de fundos, o da
previdencia saia com duas manchetes (captacao e rentabilidade), tres paineis
inteiros de "nao se aplica" - gaps e exclusivos por CNPJ, e um radar CVM
"indisponivel nesta coleta" que a previdencia nem coleta -, e o grafico de
arquitetura aberta publicando o corte produto proprio x terceiros que o modulo
declara sem sentido. Os blocos que a previdencia suprime continuam suprimidos;
o que muda e o que entra no lugar:

- manchetes: a base de seguradoras, os mandatos que a XP Seguros nao tem, a
  captacao na mesma estrategia, a captacao, a rentabilidade em 12 meses e
  quanto do dinheiro esta em fundo abaixo da mediana da categoria (o custo volta
  sozinho quando a taxa comparavel passar do piso de cobertura);
- placar: o numero de mandatos sob o numero de fundos de cada seguradora;
- paineis: os gaps por mandato, a captacao lado a lado no mesmo mandato, a
  conferencia da planilha, a ressalva da gestora no painel de gestoras e um
  painel so com o que o monitor nao compara, e por que.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from shelf_monitor.enrich import KEY_GESTOR_OFICIAL
from shelf_monitor.models import (
    BLOCO_CNPJ,
    BLOCO_COTISTAS,
    BLOCO_PRODUTO_PROPRIO,
    RunReport,
    SnapshotStatus,
)
from shelf_monitor.previdencia.config import MOTIVO_RADAR, ConfigPrevidencia
from shelf_monitor.report.aggregate import build_dashboard_data, listing_funds
from shelf_monitor.report.dashboard import (
    Leitura,
    _base,
    _bloco_fontes,
    _comparacao,
    _documento,
    _e,
    _fragmentos,
    _gravar,
    _kpi,
    _kpi_captacao,
    _kpi_custo,
    _kpi_rentabilidade,
    _leitura_custo,
    _leitura_movimento,
    _leitura_rentabilidade,
    _painel,
    _painel_captacao,
    _painel_coleta,
    _painel_rentabilidade,
    _painel_ticket,
    _placar,
    _prazo_do_fluxo,
    _rentabilidade,
    _resumos,
    _tiles,
)
from shelf_monitor.report.digest import _juntar, _share
from shelf_monitor.report.mandatos import (
    mm,
    notas_da_comparacao,
    notas_do_gap,
    pct_do_pl,
    piso,
    prazo_da_semana,
    prazo_de_3_meses,
    rotulo_da_leitura,
)
from shelf_monitor.texto import contagem, data_br, milhar, periodo_br

# Abaixo desta parcela de fundos com gestora, a contagem de gestoras da casa
# nao descreve a vitrine - o Itau Private nao publica a gestora, e os poucos
# nomes que aparecem saem do prefixo do nome comercial.
_COBERTURA_MINIMA_GESTORA = 0.5


# --- a base de seguradoras ----------------------------------------------------------


def _mandatos(report: RunReport) -> dict | None:
    """O bloco de mandatos, quando ele foi calculado e serve."""
    bloco = report.mandatos
    return bloco if bloco and bloco.get("available") else None


def _mandatos_por_casa(report: RunReport) -> dict[str, int]:
    """Casa -> quantos mandatos a seguradora tem na planilha."""
    bloco = _mandatos(report)
    return {c["platform_id"]: c["mandatos"] for c in bloco["casas"]} if bloco else {}


def _casas_sem_fundos(report: RunReport) -> dict[str, str]:
    """Seguradora -> motivo, para as que a planilha nao traz.

    Toda a coleta e local: snapshot UNAVAILABLE aqui e planilha ausente ou sem
    linha daquela seguradora, e nao uma falha de rede - o placar diz isso.
    """
    return {
        s.platform: s.error or "a planilha de seguradoras não traz fundos desta seguradora"
        for s in report.snapshots if s.status == SnapshotStatus.UNAVAILABLE
    }


def _sub_vitrine(por_casa: dict[str, int]) -> dict[str, str]:
    """A linha de baixo da celula de fundos no placar: os mandatos da seguradora."""
    return {pid: contagem(n, "mandato", "mandatos") for pid, n in por_casa.items()}


# --- manchetes ---------------------------------------------------------------------


def _com_vitrine(data: dict) -> list[dict]:
    return [
        p for p in data.get("platforms") or []
        if p.get("status") != "unavailable" and p.get("listing_funds")
    ]


def _kpi_vitrine(report: RunReport, data: dict, por_casa: dict[str, int]) -> str:
    """Quantos fundos a casa-base tem na planilha, e em quantos mandatos."""
    base_id, base = _base(data)
    casas = {p["platform_id"]: p for p in _com_vitrine(data)}
    if base_id not in casas:
        return ""
    nota = base
    if base_id in por_casa:
        nota = f"{base}, em {contagem(por_casa[base_id], 'mandato', 'mandatos')}"
    snapshot = report.snapshot_for(base_id)
    return _kpi(
        "vitrine-section", "Fundos na base de seguradoras",
        milhar(casas[base_id]["listing_funds"]),
        nota,
        _comparacao(casas[base_id]["listing_funds"],
                    [p for pid, p in casas.items() if pid != base_id],
                    "listing_funds", milhar, maior=True),
        f"coleta de {data_br(snapshot.collected_at)}" if snapshot else "",
    )


def _kpi_gaps(bloco: dict | None) -> str:
    """Quantos mandatos a XP Seguros nao tem, e quantos deles captam e aceleram."""
    if not bloco:
        return ""
    funil = bloco["funil"]
    comparacao = ""
    if bloco.get("com_fluxo") and funil["captando"]:
        comparacao = (
            f"{contagem(funil['captando'], 'mandato', 'mandatos')} "
            f"{'capta' if funil['captando'] == 1 else 'captam'} e "
            f"{'acelera' if funil['captando'] == 1 else 'aceleram'} na semana"
        )
    nota = (
        f"de {contagem(funil['mandatos'], 'mandato', 'mandatos')} na planilha"
        + (
            f"; {funil['produto_do_concorrente']} "
            f"{'é produto' if funil['produto_do_concorrente'] == 1 else 'são produto'} "
            "do concorrente, fora da conta"
            if funil["produto_do_concorrente"] else ""
        )
    )
    return _kpi(
        "mandatos-section", f"Mandatos que a {bloco['baseline_label']} não tem",
        milhar(funil["para_trazer"]), nota, comparacao, prazo_de_3_meses(bloco) or "",
    )


def _kpi_comparacao(bloco: dict | None) -> str:
    """Em quantos mandatos em comum a XP Seguros capta menos que as outras."""
    if not bloco or not bloco["comuns"]:
        return ""
    menos = sum(1 for m in bloco["comuns"] if m["leitura"] == "capta_menos")
    mais = sum(1 for m in bloco["comuns"] if m["leitura"] == "capta_mais")
    return _kpi(
        "comparacao-section", f"Onde a {bloco['baseline_label']} capta menos",
        f"{menos} de {len(bloco['comuns'])}",
        "mandatos em comum em que ela capta menos, em % do PL, que a mediana das outras seguradoras"
        + (f", com diferença acima de {piso(bloco)} sobre a base dela" if piso(bloco) else ""),
        f"capta mais em {mais}" if mais else "", prazo_de_3_meses(bloco) or "",
    )


def _massas(bloco: dict) -> dict[str, dict]:
    """Casa -> alocacao abaixo da mediana da categoria, com o rotulo da casa."""
    return {
        c["platform_id"]: {"label": c["label"], **(c.get("alocacao_abaixo_da_mediana") or {})}
        for c in bloco.get("casas") or []
        if (c.get("alocacao_abaixo_da_mediana") or {}).get("indice_pl") is not None
    }


def _decimal(valor: float) -> str:
    """"0,48" - com o arredondamento do painel, e nao o do f-string.

    O painel escreve o indice pelo JS (`toLocaleString`), que arredonda o
    decimal que o numero representa: 0.475 vira 0,48. O f-string arredonda o
    binario (0.47499...) e dava 0,47 - a manchete e a tabela do mesmo painel
    diziam numeros diferentes.
    """
    return str(Decimal(repr(valor)).quantize(Decimal("0.01"), ROUND_HALF_UP)).replace(".", ",")


def _kpi_dinheiro(data: dict) -> str:
    """Quanto do PL da vitrine esta em fundo que rende abaixo da propria categoria.

    Sem a ponderacao por cotistas (o cotista do FIE e a seguradora), e esta a
    leitura de onde esta o dinheiro. Compara as casas pelo indice - share do PL
    sobre share de fundos -, porque metade de qualquer universo fica abaixo da
    mediana por construcao e o share do PL sozinho herda isso.
    """
    base_id, base = _base(data)
    rent = _rentabilidade(data)
    if not rent:
        return ""
    bloco, janela = rent
    massas = _massas(bloco)
    if base_id not in massas:
        return ""
    m = massas[base_id]
    return _kpi(
        "perf-section", f"PL abaixo da categoria em {janela['rotulo']}",
        _share(m["share_pl"]),
        f"do PL da {base}, em {_share(m['share_fundos'])} dos fundos: índice "
        f"{_decimal(m['indice_pl'])} (abaixo de 1, o dinheiro evita os piores)",
        _comparacao(m["indice_pl"],
                    [v for pid, v in massas.items() if pid != base_id],
                    "indice_pl", lambda v: f"índice {_decimal(v)}", maior=False),
        periodo_br(janela.get("de"), janela.get("ate")),
    )


# --- leituras ----------------------------------------------------------------------


def _leitura_vitrine(
    data: dict, por_casa: dict[str, int], bloco: dict | None
) -> Leitura | None:
    partes = []
    for p in _com_vitrine(data):
        texto = f"{p['label']} {contagem(p['listing_funds'], 'fundo', 'fundos')}"
        if p["platform_id"] in por_casa:
            texto += f" em {contagem(por_casa[p['platform_id']], 'mandato', 'mandatos')}"
        partes.append(texto)
    if not partes:
        return None
    frase = "Base de seguradoras: " + "; ".join(partes) + "."
    ausentes = [e["label"] for e in (bloco or {}).get("excluded") or []]
    if ausentes:
        frase += (
            f" A planilha não traz fundos de {_juntar(ausentes)}."
        )
    return ("vitrine-section", "Base de seguradoras", frase)


def _leitura_gaps(bloco: dict | None) -> Leitura | None:
    if not bloco:
        return None
    funil = bloco["funil"]
    frase = (
        f"{contagem(funil['para_trazer'], 'mandato', 'mandatos')} que a "
        f"{bloco['baseline_label']} não tem e outras seguradoras têm"
    )
    if bloco.get("com_fluxo"):
        frase += (
            f"; {funil['captando']} {'capta' if funil['captando'] == 1 else 'captam'}"
            + (" e acelera" if funil["captando"] == 1 else " e aceleram")
            + " na semana"
        )
    if funil["produto_do_concorrente"]:
        frase += (
            f". Mais {funil['produto_do_concorrente']} "
            f"{'é produto do concorrente' if funil['produto_do_concorrente'] == 1 else 'são produto do concorrente'}"
            ", fora da conta"
        )
    return ("mandatos-section", "Gaps por mandato", frase + ".")


def _leitura_comparacao(bloco: dict | None) -> Leitura | None:
    if not bloco or not bloco["comparacao"]:
        return None
    partes = [
        f"{c['label']}: {c['mandatos_em_comum']} em comum, a XP capta mais em "
        f"{c['xp_capta_mais']}, menos em {c['xp_capta_menos']}"
        for c in bloco["comparacao"]
    ]
    return (
        "comparacao-section", "Mesma estratégia",
        "Captação em % do PL de início, no mesmo mandato, " + "; ".join(partes) + ".",
    )


def _leitura_fluxo(data: dict) -> Leitura | None:
    """As duas frases do digest: o saldo por casa e de onde vem a diferenca.

    A segunda diz por familia de ativo de onde sai a distancia entre a XP e a
    melhor concorrente - e a frase que explica o numero da manchete.
    """
    flow = data.get("flow") or {}
    prazo = _prazo_do_fluxo(flow)
    if not (prazo and flow.get("leitura")):
        return None
    return ("flow-section", f"Captação em {prazo[0]}", " ".join(flow["leitura"][:2]))


def _leitura_dinheiro(data: dict) -> Leitura | None:
    rent = _rentabilidade(data)
    if not rent:
        return None
    bloco, janela = rent
    ranking = sorted(_massas(bloco).values(), key=lambda m: m["indice_pl"])
    if not ranking:
        return None
    return (
        "perf-section", f"Onde está o dinheiro em {janela['rotulo']}",
        "Parcela do PL da vitrine em fundos que rendem abaixo da mediana da própria "
        f"categoria, {periodo_br(janela.get('de'), janela.get('ate'))}: "
        + _juntar([
            f"{m['label']} {_share(m['share_pl'])} do PL, em {_share(m['share_fundos'])} "
            f"dos fundos (índice {_decimal(m['indice_pl'])})"
            for m in ranking
        ])
        + ". Abaixo de 1, o dinheiro evita os piores da categoria; metade de qualquer "
        "universo fica abaixo da mediana por construção.",
    )


# --- paineis -----------------------------------------------------------------------


# Os blocos suprimidos, na ordem do painel "O que este monitor nao compara".
_LIMITES = (
    (BLOCO_CNPJ, "gaps e exclusividade por CNPJ"),
    (BLOCO_COTISTAS, "ponderação por cotistas"),
    (BLOCO_PRODUTO_PROPRIO, "produto próprio × terceiros"),
)


def _maiuscula(frase: str) -> str:
    """So a primeira letra - `str.capitalize` rebaixaria "CNPJ" e "CVM"."""
    return frase[:1].upper() + frase[1:]


def _cobertura_de_gestora(report: RunReport) -> dict[str, tuple[int, int]]:
    """Casa -> (fundos da vitrine com gestora, fundos da vitrine)."""
    cobertura = {}
    for snapshot in report.snapshots:
        vitrine = listing_funds(snapshot)
        if vitrine:
            com = sum(
                1 for f in vitrine if f.extra.get(KEY_GESTOR_OFICIAL) or f.manager_name
            )
            cobertura[snapshot.platform] = (com, len(vitrine))
    return cobertura


def _resumos_previdencia(
    report: RunReport, data: dict, config: ConfigPrevidencia
) -> dict[str, str]:
    """As linhas dos paineis: as de fundos, com as que dizem outra coisa aqui."""
    r = _resumos(report, data, config)
    plataformas = data.get("platforms") or []
    com_vitrine = _com_vitrine(data)

    r["vitrine"] = (
        f"{len(com_vitrine)} de {contagem(len(plataformas), 'seguradora', 'seguradoras')} com "
        "fundos na planilha: matriz por classe ANBIMA e ticket de entrada."
    )

    cobertura = _cobertura_de_gestora(report)

    def coberta(p: dict) -> bool:
        com, total = cobertura.get(p["platform_id"], (0, 0))
        return bool(total) and com / total >= _COBERTURA_MINIMA_GESTORA

    contadas = [p for p in com_vitrine if coberta(p)]
    if contadas:
        r["gestoras"] = (
            "Gestoras distintas na vitrine, pela gestora registrada: "
            + _juntar([f"{p['label']} {milhar(p.get('distinct_managers') or 0)}" for p in contadas])
            + "."
        )
    else:
        r["gestoras"] = "Nenhuma seguradora tem a gestora dos fundos na planilha."
    sem_gestora = [p["label"] for p in com_vitrine if not coberta(p)]
    if contadas and sem_gestora:
        r["gestoras"] = (
            r["gestoras"][:-1] + f"; {_juntar(sem_gestora)} sem a gestora na planilha."
        )

    restritos = (data.get("restricted") or {}).get("total") or 0
    r["restritos"] = (
        f"Inventário de {contagem(restritos, 'fundo', 'fundos')} de público restrito, que "
        f"não {'entra' if restritos == 1 else 'entram'} em nenhuma comparação."
    )

    ok = sum(1 for p in plataformas if p.get("status") == "ok")
    partes = [
        f"{ok} de {contagem(len(plataformas), 'seguradora', 'seguradoras')} com fundos na "
        "planilha"
    ]
    parciais = sum(1 for p in plataformas if p.get("status") == "partial")
    falhas = sum(1 for p in plataformas if p.get("status") == "unavailable")
    if parciais:
        partes.append(contagem(parciais, "parcial", "parciais"))
    if falhas:
        partes.append(f"{contagem(falhas, 'sem fundos', 'sem fundos')}")
    r["coleta"] = ", ".join(partes) + "."

    bloco = _mandatos(report)
    if bloco:
        funil = bloco["funil"]
        r["mandatos"] = (
            f"{contagem(funil['para_trazer'], 'mandato', 'mandatos')} que a "
            f"{bloco['baseline_label']} não tem"
            + (f", {funil['captando']} captando e acelerando" if bloco.get("com_fluxo") else "")
            + f" · {contagem(funil['produto_do_concorrente'], 'produto do concorrente', 'produtos do concorrente')}."
        )
        menos = sum(1 for m in bloco["comuns"] if m["leitura"] == "capta_menos")
        r["comparacao"] = (
            f"{contagem(funil['em_comum'], 'mandato em comum', 'mandatos em comum')}"
            + (f" · a {bloco['baseline_label']} capta menos em {menos}" if funil["em_comum"] else "")
            + "."
        )
        conferencia = bloco.get("conferencia") or {}
        r["base"] = (
            f"{contagem(conferencia.get('a_revisar', 0), 'item', 'itens')} a revisar na "
            "planilha de seguradoras."
        )
    else:
        motivo = (report.mandatos or {}).get("reason") or "planilha de seguradoras não lida"
        for chave in ("mandatos", "comparacao", "base"):
            r[chave] = f"Indisponível nesta coleta: {motivo}."

    fora = _juntar([nome for chave, nome in _LIMITES if report.suprime(chave)] + ["radar CVM"])
    r["limites"] = f"{_maiuscula(fora)}: o que não mede nada em previdência, e por quê."
    return r


def _painel_vitrine(resumo: dict[str, str]) -> str:
    return _painel("vitrine-section", "Base de seguradoras &mdash; o que cada uma oferece", resumo["vitrine"], """
    <p class="card-sub">Fundos que a planilha de seguradoras atribui a cada seguradora: o veículo
      (FIE) em que ela aplica a reserva dos planos PGBL e VGBL. Não há listagem pública que permita
      comparar as cinco, então a base é a planilha. A conferência dela está em
      <a href="#base-section">Base de seguradoras e conferência</a>.</p>
    <div class="tiles" id="vitrine-tiles"></div>

    <h3>Matriz seguradora &times; classe ANBIMA</h3>
    <p class="card-sub">Contagem de fundos de cada seguradora por classificação ANBIMA oficial (join
      por CNPJ com o registro CVM).</p>
    <div class="matrix-scroll" id="matrix-vitrine"></div>

    <div class="subgrid" style="margin-top:22px">
      <div>
        <h3>Ticket de entrada por seguradora</h3>
        <p class="card-sub">Quartis da aplicação mínima, quando a base a traz &mdash; quartis
          mostram a forma da oferta; média esconderia.</p>
        <div id="table-costs"></div>
      </div>
    </div>

    <details><summary>Ver a matriz como tabela</summary><div id="table-vitrine"></div></details>
    <div class="coverage" id="vitrine-coverage"></div>""")


def _tabela(cabecalho: list[tuple[str, bool]], linhas: list[list[str]]) -> str:
    """Tabela do painel: `cabecalho` e [(titulo, numerica)]; as celulas chegam em HTML."""
    if not linhas:
        return '<p class="empty">Nada a mostrar nesta execução.</p>'
    cab = "".join(
        f'<th class="num">{_e(t)}</th>' if num else f"<th>{_e(t)}</th>" for t, num in cabecalho
    )
    corpo = "".join(
        "<tr>" + "".join(
            f'<td class="num">{c}</td>' if cabecalho[i][1] else f"<td>{c}</td>"
            for i, c in enumerate(linha)
        ) + "</tr>"
        for linha in linhas
    )
    return (
        f'<div class="table-scroll"><table><thead><tr>{cab}</tr></thead>'
        f"<tbody>{corpo}</tbody></table></div>"
    )


def _duas_linhas(principal: str, secundaria: str | None) -> str:
    """O texto e, embaixo, o complemento apagado."""
    texto = _e(principal)
    if secundaria:
        texto += f'<br><span style="color:var(--muted)">{_e(secundaria)}</span>'
    return texto


def _sinal(texto: str) -> str:
    """O valor com a cor do sinal, sempre ao lado dele."""
    if texto.startswith("+"):
        return f'<span class="pos">{_e(texto)}</span>'
    if texto.startswith("-") and len(texto) > 1:
        return f'<span class="neg">{_e(texto)}</span>'
    return _e(texto)


# Quantos mandatos cada tabela do painel mostra; o resto fica na planilha.
_MANDATOS_NO_PAINEL = 80


def _painel_gaps(resumo: dict[str, str], bloco: dict | None) -> str:
    if not bloco:
        return _painel(
            "mandatos-section", "Gaps por mandato", resumo["mandatos"],
            f'<p class="empty">{_e(resumo["mandatos"])}</p>',
        )
    gaps = bloco["gaps"]
    linhas = [
        [
            _duas_linhas(g["mandato"], g["gestora"]),
            _duas_linhas(g["rotulo"], g["esforco"]),
            _e(", ".join(c["label"] for pid, c in g["casas"].items() if pid != bloco["baseline_id"])),
            _sinal(mm(g["captacao_semana"])) + (
                f'<br><span style="color:var(--muted)">{_e(g["ritmo"].replace("_", " "))}</span>'
                if g.get("ritmo") and g["ritmo"] != "sem_serie" else ""
            ),
            _sinal(mm(g["captacao_3m"])),
            "sim" if g.get("na_lista") else "",
        ]
        for g in gaps[:_MANDATOS_NO_PAINEL]
    ]
    resto = len(gaps) - len(linhas)
    notas = "".join(f"<li>{_e(n)}</li>" for n in notas_do_gap(bloco))
    prazos = "; ".join(p for p in (prazo_da_semana(bloco), prazo_de_3_meses(bloco)) if p)
    return _painel("mandatos-section", "Gaps por mandato", resumo["mandatos"], f"""
    <p class="card-sub">Mandatos que ao menos uma outra seguradora tem e a {_e(bloco['baseline_label'])}
      não. A captação é a dos veículos de fora, somados no mandato. Prazos: {_e(prazos)}.</p>
    {_tabela(
        [("Mandato", False), ("Veredito e esforço", False), ("Seguradoras", False),
         ("Semana", True), ("3 meses", True), ("Na lista", False)],
        linhas,
    )}
    {f'<p class="card-sub">Mais {milhar(resto)} na planilha.</p>' if resto > 0 else ""}
    <details><summary>Como ler</summary><ul class="leitura">{notas}</ul></details>""")


def _painel_comparacao(resumo: dict[str, str], bloco: dict | None) -> str:
    if not bloco:
        return _painel(
            "comparacao-section", "Mesma estratégia", resumo["comparacao"],
            f'<p class="empty">{_e(resumo["comparacao"])}</p>',
        )
    casas = [c for c in bloco["casas"]]
    por_casa = [
        [
            _e(c["label"]), milhar(c["mandatos_em_comum"]), milhar(c["xp_capta_mais"]),
            milhar(c["em_linha"]), milhar(c["xp_capta_menos"]), milhar(c["sem_base"]),
            _sinal(mm(c["saldo_3m"])),
        ]
        for c in bloco["comparacao"]
    ]
    cabecalho = [("Mandato", False), ("Leitura", False)] + [(c["label"], True) for c in casas]
    linhas = []
    for m in bloco["comuns"][:_MANDATOS_NO_PAINEL]:
        celulas = [_duas_linhas(m["mandato"], m["gestora"]), _e(rotulo_da_leitura(m) or "-")]
        for c in casas:
            agregado = m["casas"].get(c["platform_id"])
            celulas.append(
                "-" if agregado is None else
                _sinal(pct_do_pl(agregado["pct_pl"])) + (
                    f'<br><span style="color:var(--muted)">{_e(mm(agregado["captacao_3m"]))}</span>'
                )
            )
        linhas.append(celulas)
    resto = len(bloco["comuns"]) - len(linhas)
    notas = "".join(f"<li>{_e(n)}</li>" for n in notas_da_comparacao(bloco))
    prazo = prazo_de_3_meses(bloco)
    return _painel("comparacao-section", "Mesma estratégia &mdash; captação lado a lado", resumo["comparacao"], f"""
    <p class="card-sub">Captação de cada seguradora no mesmo mandato, em % do PL de início dos
      veículos dela e em R$, nos {_e(prazo or "3 meses")}. Em previdência o fluxo do fundo é o dos
      planos da seguradora: o cotista do FIE é ela.</p>
    <h3>A {_e(bloco['baseline_label'])} contra cada seguradora</h3>
    {_tabela(
        [("Seguradora", False), ("Em comum", True), ("XP capta mais", True), ("Em linha", True),
         ("XP capta menos", True), ("Sem base", True), ("XP menos ela (3 meses)", True)],
        por_casa,
    )}
    <h3>Mandato a mandato</h3>
    {_tabela(cabecalho, linhas)}
    {f'<p class="card-sub">Mais {milhar(resto)} na planilha.</p>' if resto > 0 else ""}
    <details><summary>Como ler</summary><ul class="leitura">{notas}</ul></details>""")


def _painel_base(resumo: dict[str, str], bloco: dict | None) -> str:
    if not bloco:
        return _painel(
            "base-section", "Base de seguradoras e conferência", resumo["base"],
            f'<p class="empty">{_e(resumo["base"])}</p>',
        )
    base = bloco.get("base") or {}
    conferencia = bloco.get("conferencia") or {}
    por_casa = [
        [_e(c["label"]), milhar(c["veiculos"]), milhar(c["mandatos"]),
         milhar(c["sem_mandato"]), milhar(c["com_informe"])]
        for c in bloco["casas"]
    ]
    itens = [
        [
            _duas_linhas(r["rotulo"], r["gravidade"]), milhar(r["contagem"]),
            "<br>".join(
                _e(
                    f"{e.get('nome') or e.get('mandato') or ''}"
                    + (f" ({e['origem']})" if e.get("origem") else "")
                )
                for e in r["exemplos"]
            ),
        ]
        for r in conferencia.get("resumo") or []
    ]
    arquivos = ", ".join(a["nome"] for a in base.get("arquivos") or [])
    return _painel("base-section", "Base de seguradoras e conferência", resumo["base"], f"""
    <p class="card-sub">Planilha lida{f" ({_e(arquivos)})" if arquivos else ""}: cada linha atribui um
      veículo a uma seguradora e a um Mandato Mãe Prev. A conferência lista o que revisar; o
      detalhe, linha a linha, está na aba Conferência da base da planilha de saída.</p>
    {_tabela(
        [("Seguradora", False), ("Fundos", True), ("Mandatos", True), ("Sem mandato", True),
         ("Com informe diário", True)],
        por_casa,
    )}
    <h3>O que revisar</h3>
    {_tabela([("Tipo", False), ("Itens", True), ("Por exemplo", False)], itens)}""")


def _painel_classes(resumo: dict[str, str]) -> str:
    return _painel("classes-section", "Amplitude por classe de ativo", resumo["classes"], """
    <p class="card-sub">Quantos fundos cada casa <strong>exibe</strong> em cada classe de ativo - a
      leitura mais direta de onde cada vitrine é forte. A classe sai da categoria ANBIMA sem o
      prefixo &ldquo;Previdência&rdquo;: com ele, todo fundo cairia numa barra só.</p>
    <div class="legend" id="legend-classes"></div>
    <div class="chart-scroll" id="chart-classes"></div>
    <details><summary>Ver tabela</summary><div id="table-classes"></div></details>""")


def _painel_gestoras(report: RunReport, resumo: dict[str, str]) -> str:
    motivo = report.suprime(BLOCO_PRODUTO_PROPRIO)
    ressalva = (
        f"""
    <p class="card-sub"><strong>Ressalva da previdência:</strong> {_e(motivo)}. A gestora aqui é a
      da planilha de seguradoras, não a registrada do veículo.</p>"""
        if motivo else ""
    )
    return _painel("gestoras-section", "Profundidade: gestoras representadas", resumo["gestoras"], f"""
    <p class="card-sub">Número de gestoras distintas na <strong>base de seguradoras</strong>, pela
      gestora da estratégia que a planilha declara (a registrada do FIE é a seguradora ou a asset
      dela). Amplitude sem profundidade indica concentração em poucas casas de gestão.</p>{ressalva}
    <div class="chart-scroll" id="chart-managers"></div>
    <details><summary>Ver as maiores gestoras de cada vitrine</summary>
      <div id="table-top-managers"></div></details>""")


def _painel_restritos(resumo: dict[str, str]) -> str:
    return _painel("restritos-section", "Fundos de público restrito &mdash; auxiliar", resumo["restritos"], """
    <p class="card-sub">Fundos da vitrine fora do público geral: público profissional declarado
      pela casa, ou &ldquo;exclusivo&rdquo; ou &ldquo;restrito&rdquo; no nome. A marca de exclusivo
      do registro CVM não conta aqui: todo FIE a tem, porque o cotista é a seguradora. Ficam fora
      de toda análise acima; aqui é o inventário deles.</p>
    <div id="table-restricted"></div>""")


def _painel_limites(report: RunReport, resumo: dict[str, str]) -> str:
    """Os blocos do monitor de fundos que a previdencia nao publica, cada um com o motivo.

    Um painel so, no lugar de um "nao se aplica" em cada painel de fundos: o
    leitor ve de uma vez o que nao se compara aqui, e o grupo de desempenho fica
    so com o que mede.
    """
    itens = [
        f"<li><strong>{_e(_maiuscula(nome))}</strong>: {_e(motivo)}.</li>"
        for chave, nome in _LIMITES
        if (motivo := report.suprime(chave))
    ]
    itens.append(f"<li><strong>Radar CVM</strong>: {_e(MOTIVO_RADAR)}.</li>")
    return _painel("limites-section", "O que este monitor não compara", resumo["limites"], f"""
    <p class="card-sub">Blocos do monitor de fundos que, em previdência, mediriam a estrutura da
      seguradora e não a oferta da casa. Saíram da análise &mdash; não viraram zero &mdash; pelos
      motivos abaixo.</p>
    <ul class="leitura">{"".join(itens)}</ul>""")


# --- a pagina ----------------------------------------------------------------------


def render_dashboard_previdencia(config: ConfigPrevidencia, report: RunReport) -> Path:
    """O dashboard da previdencia, em `data/previdencia/reports/dashboard.html`."""
    data = build_dashboard_data(report)
    trecho = _fragmentos(report)
    bloco = _mandatos(report)
    por_casa = _mandatos_por_casa(report)
    resumo = _resumos_previdencia(report, data, config)
    leituras = (
        _leitura_vitrine(data, por_casa, bloco),
        _leitura_gaps(bloco),
        _leitura_comparacao(bloco),
        _leitura_fluxo(data),
        _leitura_rentabilidade(data),
        _leitura_dinheiro(data),
        _leitura_custo(data),
        _leitura_movimento(report),
    )
    return _gravar(config, _documento(
        config, report, data,
        manchetes=_tiles(
            _kpi_vitrine(report, data, por_casa),
            _kpi_gaps(bloco),
            _kpi_comparacao(bloco),
            _kpi_captacao(data),
            _kpi_rentabilidade(data),
            _kpi_dinheiro(data),
            _kpi_custo(data),
        ),
        leituras=[item for item in leituras if item],
        placar=_placar(
            report, data,
            sub_vitrine=_sub_vitrine(por_casa),
            cabeca_vitrine="fundos e mandatos",
            casas_sem_vitrine=_casas_sem_fundos(report),
            rotulo_sem_vitrine="sem fundos na planilha",
        ),
        grupos=[
            ("Mandatos: gaps e captação por estratégia", [
                _painel_gaps(resumo, bloco),
                _painel_comparacao(resumo, bloco),
            ]),
            ("Captação e desempenho", [
                # Com os dois cortes do saldo suprimidos, "De onde vem o saldo"
                # repetiria a captacao e o % do PL do placar.
                _painel_captacao(resumo, trecho, composicao=not (
                    report.suprime(BLOCO_CNPJ) and report.suprime(BLOCO_PRODUTO_PROPRIO)
                )),
                _painel_rentabilidade(resumo, trecho),
            ]),
            ("Composição das vitrines", [
                _painel_vitrine(resumo),
                _painel_classes(resumo),
                _painel_gestoras(report, resumo),
                _painel_ticket(resumo),
                _painel_restritos(resumo),
            ]),
            ("Qualidade dos dados", [
                _painel_base(resumo, bloco),
                _painel_coleta(resumo),
                _painel_limites(report, resumo),
                _bloco_fontes(report, config, resumo["fontes"]),
            ]),
        ],
    ))
