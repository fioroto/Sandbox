"""A previdencia por mandato: gaps e captacao comparados entre seguradoras.

O gap por CNPJ nao serve em previdencia: cada seguradora distribui pelo proprio
veiculo (FIE), e o mesmo gestor e a mesma estrategia tem CNPJ diferente em cada
uma (em 23/09/2026, XP e BTG dividiam 1 CNPJ em 218 e 226). O que identifica a
estrategia e o **Mandato Mae Prev.** da planilha de seguradoras
(`previdencia.base`): dois veiculos de seguradoras diferentes com o mesmo
mandato sao a mesma estrategia. Aqui a unidade de comparacao e o mandato, e a XP
Seguros e a casa-base.

Veredito de cada mandato, contra a XP Seguros:

    em comum           a XP e ao menos outra seguradora tem        -> compara a captacao
    exclusivo da XP    so a XP tem                                 -> diferencial
    gap de estrategia  outra(s) tem, a XP nao, e a gestora ja esta na XP
    gap de gestora     outra(s) tem, a XP nao, e a gestora nao esta na XP
    sem gestora        outra(s) tem, a XP nao, e a planilha nao diz a gestora
    produto do         outra(s) tem, a XP nao, e a gestora e do grupo de TODAS
    concorrente        as seguradoras que o tem - nao e transferivel

"Do grupo de todas": se uma seguradora de fora do grupo da gestora distribui o
mandato, ele e arquitetura aberta e a XP tambem pode distribuir. A regra do
monitor de fundos (`aggregate._esforco_do_gap`) marca produto proprio se UMA das
casas for do grupo; com quatro concorrentes isso tiraria dos gaps um mandato que
o BTG e o Itau distribuem como terceiros.

A captacao e a do fundo no informe diario da CVM, e em previdencia ela e
atribuivel: o cotista unico do FIE e a seguradora, entao o fluxo do veiculo e o
fluxo dos planos dela. (Nos fundos a captacao por casa saiu do digest porque a
CVM nao atribui fluxo a distribuidor.) O mandato soma os veiculos de cada
seguradora, sem o movimento estrutural, e compara a captacao em % do PL de
inicio - o que mede quem capta mais sem deixar o veiculo maior ganhar sempre.

`FAIXA_EM_LINHA_PP` e `LIMITE_NOMINAL_3M` sao as constantes sem medicao propria.
Em 25/09/2026 a captacao dos fundos da vitrine em 3 meses foi +2,0% do PL no BTG
e +0,0% na XP (digest de previdencia de 28/09), e 1 ponto percentual separa o que
e ruido do que e diferenca. Mas o percentual sozinho promove a diferenca de um
mandato pequeno: 3 pontos sobre R$ 2 MM de PL sao R$ 60 mil. Por isso a diferenca
so conta se tambem passa de um piso em reais: o que a XP teria a mais (ou a menos)
nos 3 meses se captasse no ritmo da outra seguradora, ou seja, a diferenca em pp
sobre o PL de inicio da PROPRIA XP (`_diferenca_na_base`). Abaixo do piso a leitura
fica "em linha", e o par leva `abaixo_do_limite` para as superficies dizerem por que.
A planilha real vai dizer se a faixa e o piso servem - e o ponto a calibrar na
primeira execucao.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from shelf_monitor.classify import KEY_CATEGORIA
from shelf_monitor.enrich import KEY_PL, assinatura_da_gestora
from shelf_monitor.models import RunReport, ShelfSnapshot, SnapshotStatus
from shelf_monitor.normalize import normalize_text
from shelf_monitor.previdencia.config import padroes_do_grupo
from shelf_monitor.previdencia.eixo import KEY_GESTORA_BASE, KEY_MANDATO
from shelf_monitor.report.aggregate import (
    ESFORCO_ABRIR_GESTORA,
    ESFORCO_INDEFINIDO,
    ESFORCO_NAO_TRANSFERIVEL,
    ESFORCO_OPERACIONAL,
)
from shelf_monitor.report.mandatos import (
    CAPTA_MAIS,
    CAPTA_MENOS,
    EM_COMUM,
    EM_LINHA,
    EXCLUSIVO_XP,
    GAP_ESTRATEGIA,
    GAP_GESTORA,
    GAP_SEM_GESTORA,
    PRODUTO_DO_CONCORRENTE,
    ROTULOS_DO_VEREDITO,
    SEM_BASE,
)
from shelf_monitor.report.oportunidade import CAPTACAO_MINIMA_NA_SEMANA, RITMOS_DA_LISTA
from shelf_monitor.report.retail_flow import (
    _MIN_PL_RANKING,
    FundFlow,
    SemanaDoFundo,
    ritmo_da_semana,
)
from shelf_monitor.report.shared import (
    mediana,
    ordem_canonica,
    rotulo_da_casa,
)
from shelf_monitor.texto import contagem

# --- vereditos ---------------------------------------------------------------------
# Os nomes e rotulos moram em `report.mandatos`: as superficies os leem tambem.

# Do gap mais barato de fechar ao que nao da para fechar. O esforco e o do
# monitor de fundos (`aggregate.ESFORCO_*`), com os mesmos nomes nas superficies.
ESFORCO_DO_GAP = {
    GAP_ESTRATEGIA: ESFORCO_OPERACIONAL,
    GAP_GESTORA: ESFORCO_ABRIR_GESTORA,
    GAP_SEM_GESTORA: ESFORCO_INDEFINIDO,
    PRODUTO_DO_CONCORRENTE: ESFORCO_NAO_TRANSFERIVEL,
}
GAPS = tuple(ESFORCO_DO_GAP)
# Os que a XP pode trazer: o produto do concorrente fica a parte, como na grade.
GAPS_PARA_TRAZER = (GAP_ESTRATEGIA, GAP_GESTORA, GAP_SEM_GESTORA)

# --- leitura da captacao ----------------------------------------------------------

# A XP capta menos primeiro: e onde ha o que olhar.
_ORDEM_DA_LEITURA = {CAPTA_MENOS: 0, EM_LINHA: 1, CAPTA_MAIS: 2, SEM_BASE: 3}

# A diferenca, em pontos percentuais do PL de inicio nos 3 meses, abaixo da qual
# duas seguradoras captam "em linha" na mesma estrategia (ver o docstring).
FAIXA_EM_LINHA_PP = 1.0

# O piso nominal da diferenca, em R$ nos 3 meses: a diferenca em pp vira R$ sobre o
# PL de inicio da XP (`_diferenca_na_base`) e so passa de "em linha" acima disto.
# Como a faixa, vale "ate o limite, inclusive": R$ 5 MM exatos ainda e em linha.
# Sem medicao propria (ver o docstring): com PL de R$ 100 MM na XP, a faixa de 1 pp
# vale R$ 1 MM e o piso exige 5 pp.
LIMITE_NOMINAL_3M = 5_000_000.0

# Mandato com PL de inicio abaixo disto (somando os veiculos da seguradora) nao
# tem % do PL: a razao de um PL pequeno e ruido. O piso do ranking de fundos.
PL_MINIMO_DO_MANDATO = _MIN_PL_RANKING


def _cnpj_br(cnpj: str | None) -> str:
    """"36.886.292/0001-59" para os 14 digitos; o alfanumerico segue como veio."""
    texto = cnpj or ""
    if len(texto) == 14 and texto.isdigit():
        return f"{texto[:2]}.{texto[2:5]}.{texto[5:8]}/{texto[8:12]}-{texto[12:]}"
    return texto


def _soma(valores) -> float | None:
    """A soma dos que existem; None quando nenhum existe (zero seria um dado)."""
    existentes = [v for v in valores if v is not None]
    return round(sum(existentes), 2) if existentes else None


def _semanas_somadas(fluxos: list[FundFlow]) -> list[SemanaDoFundo]:
    """A serie semanal do conjunto: a soma, semana a semana, das de cada veiculo.

    As series de `FundFlow.semanas` saem alinhadas as semanas do recorte, entao o
    indice e a semana. Os dias sao o maior entre os veiculos: todos operam nos
    mesmos pregoes, e a soma de dias dobraria a media por dia.
    """
    com_semanas = [f for f in fluxos if f.semanas]
    if not com_semanas:
        return []
    saida = []
    for i in range(max(len(f.semanas) for f in com_semanas)):
        parcelas = [f.semanas[i] for f in com_semanas if i < len(f.semanas)]
        saida.append(SemanaDoFundo(
            parcelas[0].segunda,
            sum(p.captacao_liquida for p in parcelas),
            max(p.dias for p in parcelas),
        ))
    return saida


# --- o agregado de uma seguradora num mandato ---------------------------------------


def _veiculo(oferta, fluxo: FundFlow | None) -> dict:
    return {
        "cnpj": oferta.cnpj,
        "cnpj_display": _cnpj_br(oferta.cnpj),
        "nome": oferta.name,
        "categoria": oferta.extra.get(KEY_CATEGORIA),
        "com_informe": fluxo is not None,
        "estrutural": bool(fluxo and fluxo.estrutural),
        "pl": (
            round(fluxo.pl_fim, 2) if fluxo is not None
            else oferta.extra.get(KEY_PL)
        ),
        "captacao_3m": round(fluxo.captacao_liquida, 2) if fluxo is not None else None,
        "captacao_semana": (
            round(fluxo.captacao_semana, 2)
            if fluxo is not None and fluxo.captacao_semana is not None else None
        ),
        "ritmo": fluxo.ritmo_semanal if fluxo is not None else None,
    }


def _agregado(
    platform_id: str, ofertas: list, fluxos: dict[str, FundFlow]
) -> dict:
    """O que uma seguradora tem num mandato: os veiculos e a captacao somada deles.

    O movimento estrutural (fluxo maior que o proprio patrimonio, ou fundo
    esvaziado) fica fora das somas e dos %: e dinheiro trocando de veiculo, nao
    demanda. O veiculo continua listado, marcado.
    """
    veiculos = [_veiculo(o, fluxos.get(o.cnpj)) for o in ofertas]
    pares = [(o, fluxos.get(o.cnpj)) for o in ofertas]
    com_informe = [f for _, f in pares if f is not None]
    organicos = [f for f in com_informe if not f.estrutural]
    pl_inicio = sum(f.pl_inicio for f in organicos)
    captacao = _soma(f.captacao_liquida for f in organicos) if organicos else None
    pct = (
        round(captacao / pl_inicio * 100.0, 2)
        if captacao is not None and pl_inicio >= PL_MINIMO_DO_MANDATO else None
    )
    semanas = _semanas_somadas(organicos)
    semana = _soma(f.captacao_semana for f in organicos)
    return {
        "platform_id": platform_id,
        "label": rotulo_da_casa(platform_id),
        "veiculos": sorted(veiculos, key=lambda v: (-(v["pl"] or 0.0), v["nome"])),
        "n_veiculos": len(veiculos),
        "com_informe": len(com_informe),
        "estruturais": len(com_informe) - len(organicos),
        "pl": _soma(f.pl_fim for f in com_informe),
        "pl_inicio": round(pl_inicio, 2) if organicos else None,
        "captacao_3m": captacao,
        "captacao_semana": semana,
        "pct_pl": pct,
        "ritmo": ritmo_da_semana(semanas) if semanas else "sem_serie",
    }


# --- o bloco ---------------------------------------------------------------------


@dataclass
class _Veiculos:
    """Os veiculos de uma casa agrupados por mandato, e o que a casa declarou."""

    por_mandato: dict[str, list]
    sem_mandato: list


def _por_mandato(snapshot: ShelfSnapshot) -> _Veiculos:
    grupos: dict[str, list] = {}
    sem = []
    for oferta in snapshot.funds:
        chave = _chave(oferta.extra.get(KEY_MANDATO))
        if chave is None:
            sem.append(oferta)
        else:
            grupos.setdefault(chave, []).append(oferta)
    return _Veiculos(grupos, sem)


def _chave(mandato: str | None) -> str | None:
    chave = normalize_text(mandato)
    return chave or None


def _gestora_do_mandato(ofertas: list) -> tuple[str | None, list[str]]:
    """A gestora mais declarada e todas as declaradas (mais de uma e conferencia)."""
    nomes = [o.extra.get(KEY_GESTORA_BASE) for o in ofertas if o.extra.get(KEY_GESTORA_BASE)]
    if not nomes:
        return None, []
    assinaturas: dict[str, str] = {}
    for nome in nomes:
        assinaturas.setdefault(assinatura_da_gestora(nome) or normalize_text(nome), nome)
    principal = Counter(
        assinatura_da_gestora(n) or normalize_text(n) for n in nomes
    ).most_common(1)[0][0]
    return assinaturas[principal], sorted(assinaturas.values())


def _do_grupo(gestora: str | None, platform_id: str) -> bool:
    """A gestora e do grupo da seguradora? (os padroes de `config.padroes_do_grupo`)"""
    padroes = padroes_do_grupo(platform_id)
    if not gestora or not padroes:
        return False
    texto = normalize_text(gestora)
    return any(re.search(p, texto) for p in padroes)


def _veredito(
    gestora: str | None,
    casas_do_mandato: list[str],
    baseline_id: str,
    gestoras_da_base: set[str],
) -> str:
    na_base = baseline_id in casas_do_mandato
    outras = [c for c in casas_do_mandato if c != baseline_id]
    if na_base:
        return EM_COMUM if outras else EXCLUSIVO_XP
    if not gestora:
        return GAP_SEM_GESTORA
    if all(_do_grupo(gestora, c) for c in outras):
        return PRODUTO_DO_CONCORRENTE
    if (assinatura_da_gestora(gestora) or normalize_text(gestora)) in gestoras_da_base:
        return GAP_ESTRATEGIA
    return GAP_GESTORA


def _diferenca_na_base(delta_pp: float | None, pl_inicio: float | None) -> float | None:
    """A diferenca em pontos percentuais, em R$ sobre o PL de inicio da XP.

    E o que a XP teria a mais (sinal positivo) ou a menos nos 3 meses se captasse no
    ritmo da outra seguradora. Em R$ da propria base da XP, e nao a diferenca bruta
    das captacoes: esta compara veiculos de tamanhos diferentes, e o percentual
    existe justamente para isso.
    """
    if delta_pp is None or not pl_inicio:
        return None
    return round(delta_pp / 100.0 * pl_inicio, 2)


def _ler(delta_pp: float | None, na_base: float | None) -> tuple[str, bool]:
    """(leitura, abaixo_do_limite): a diferenca so conta passando a faixa E o piso."""
    if delta_pp is None or na_base is None:
        return SEM_BASE, False
    if abs(delta_pp) <= FAIXA_EM_LINHA_PP:
        return EM_LINHA, False
    if abs(na_base) <= LIMITE_NOMINAL_3M:
        return EM_LINHA, True
    return (CAPTA_MAIS if delta_pp > 0 else CAPTA_MENOS), False


def _leitura(xp: dict, pares: list[dict]) -> dict:
    """A XP contra a mediana das outras, em pontos percentuais do PL de inicio.

    Devolve a leitura e os numeros que a sustentam: a diferenca para a mediana em pp
    e em R$ sobre a base da XP, e se ela ficou em linha so por estar abaixo do piso.
    """
    outras = [p["pct_pl"] for p in pares if p["pct_pl"] is not None]
    if xp["pct_pl"] is None or not outras:
        return {
            "leitura": SEM_BASE, "delta_mediana_pp": None, "delta_na_base": None,
            "abaixo_do_limite": False,
        }
    delta = round(xp["pct_pl"] - mediana(outras), 2)
    na_base = _diferenca_na_base(delta, xp["pl_inicio"])
    leitura, abaixo = _ler(delta, na_base)
    return {
        "leitura": leitura, "delta_mediana_pp": delta, "delta_na_base": na_base,
        "abaixo_do_limite": abaixo,
    }


def _par(xp: dict, outra: dict) -> dict:
    """A XP contra uma seguradora no mesmo mandato."""
    delta_pp = (
        round(xp["pct_pl"] - outra["pct_pl"], 2)
        if xp["pct_pl"] is not None and outra["pct_pl"] is not None else None
    )
    delta_reais = (
        round(xp["captacao_3m"] - outra["captacao_3m"], 2)
        if xp["captacao_3m"] is not None and outra["captacao_3m"] is not None else None
    )
    na_base = _diferenca_na_base(delta_pp, xp["pl_inicio"])
    leitura, abaixo = _ler(delta_pp, na_base)
    return {
        "platform_id": outra["platform_id"],
        "label": outra["label"],
        "pct_pl": outra["pct_pl"],
        "captacao_3m": outra["captacao_3m"],
        "captacao_semana": outra["captacao_semana"],
        "ritmo": outra["ritmo"],
        "delta_pp": delta_pp,
        "delta_3m": delta_reais,
        "delta_na_base": na_base,
        "abaixo_do_limite": abaixo,
        "leitura": leitura,
    }


def _mandato_do_gap(
    casas: dict[str, dict], fluxos_do_mandato: list[FundFlow], flow_ok: bool,
    com_semana: bool,
) -> dict:
    """A captacao que o mandato tem nas seguradoras de fora - o que a XP nao capta.

    O ritmo e o da serie semanal somada de todos os veiculos de fora (sem o
    movimento estrutural), pela mesma regra do ritmo do fundo.
    """
    organicas = [c for c in casas.values() if c["captacao_3m"] is not None]
    captacao = _soma(c["captacao_3m"] for c in organicas)
    semana = _soma(c["captacao_semana"] for c in organicas)
    semanas = _semanas_somadas([f for f in fluxos_do_mandato if not f.estrutural])
    ritmo = ritmo_da_semana(semanas) if semanas else "sem_serie"
    pl_inicio = _soma(c["pl_inicio"] for c in organicas)
    captando = bool(
        flow_ok and captacao is not None and captacao > 0
        and (pl_inicio or 0.0) >= PL_MINIMO_DO_MANDATO
    )
    # O criterio do digest semanal (14/10/2026): acelerando e mais de R$ 10 MM na
    # semana. Sem semana completa no informe nao ha ritmo, e vale so o que capta.
    na_lista = captando and (
        not com_semana
        or (ritmo in RITMOS_DA_LISTA and (semana or 0.0) > CAPTACAO_MINIMA_NA_SEMANA)
    )
    return {
        "captacao_3m": captacao,
        "captacao_semana": semana,
        "pl_inicio": pl_inicio,
        "ritmo": ritmo,
        "captando": captando,
        "na_lista": na_lista,
    }


def _chave_do_gap(m: dict) -> tuple:
    """Esforco, depois captacao em 3 meses (quanto o gap custa agora), depois nome."""
    return (
        GAPS.index(m["veredito"]),
        0 if m["captacao_3m"] is not None else 1,
        -(m["captacao_3m"] or 0.0),
        -m["n_seguradoras"],
        m["mandato"],
    )


def _chave_do_comum(m: dict) -> tuple:
    deltas = [p["delta_pp"] for p in m["pares"] if p["delta_pp"] is not None]
    return (
        _ORDEM_DA_LEITURA[m["leitura"]],
        min(deltas) if deltas else 0.0,
        -(m["xp"]["pl"] or 0.0),
        m["mandato"],
    )


def _janela(flow: dict | None) -> dict:
    """Os prazos da captacao: os 3 meses e a semana de referencia, com as datas."""
    if not (flow and flow.get("available")):
        return {"periodo": None, "semana": None}
    periodo = flow.get("periodo") or {}
    recorte = flow.get("recorte_semanal") or {}
    semana = recorte.get("semana")
    return {
        "periodo": {
            "de": periodo.get("de"), "ate": periodo.get("ate"),
            "meses_lidos": list(periodo.get("meses_lidos") or []),
        },
        "semana": (
            {"de": semana.get("de"), "ate": semana.get("ate"), "dias": semana.get("dias")}
            if semana and semana.get("dias") else None
        ),
    }


def montar_mandatos(
    report: RunReport, baseline_id: str = "xp"
) -> dict:
    """O bloco de mandatos do relatorio: gaps e captacao entre as seguradoras.

    Parte dos snapshots enriquecidos (a gestora e o mandato da planilha estao em
    `extra`, o PL e a categoria vem da CVM) e do bloco de captacao que
    `build_report` ja anexou. Nunca levanta por falta de dado: devolve
    `available: False` com o motivo, e a captacao some dos numeros quando o
    informe diario nao esta.
    """
    base_label = rotulo_da_casa(baseline_id)
    snapshots = {s.platform: s for s in report.snapshots}
    uteis = {
        pid: s for pid, s in snapshots.items()
        if s.status != SnapshotStatus.UNAVAILABLE and s.funds
    }
    excluidas = [
        {
            "platform_id": pid, "label": rotulo_da_casa(pid),
            "reason": s.error or "sem fundos na planilha de seguradoras",
        }
        for pid, s in snapshots.items() if pid not in uteis
    ]
    if baseline_id not in uteis:
        motivo = next(
            (e["reason"] for e in excluidas if e["platform_id"] == baseline_id),
            f"a planilha de seguradoras não traz fundos da seguradora {base_label}",
        )
        return {
            "available": False, "reason": motivo,
            "baseline_id": baseline_id, "baseline_label": base_label,
            "excluded": excluidas,
        }

    flow = report.retail_flow if (report.retail_flow or {}).get("available") else None
    fluxos = {f.cnpj: f for f in (flow or {}).get("_fluxos") or []}
    janela = _janela(flow)
    com_semana = janela["semana"] is not None

    ordem = ordem_canonica(set(uteis))
    agrupados = {pid: _por_mandato(uteis[pid]) for pid in ordem}
    chaves = sorted({k for g in agrupados.values() for k in g.por_mandato})

    gestoras_da_xp = {
        assinatura_da_gestora(o.extra.get(KEY_GESTORA_BASE))
        or normalize_text(o.extra.get(KEY_GESTORA_BASE))
        for o in uteis[baseline_id].funds if o.extra.get(KEY_GESTORA_BASE)
    }

    mandatos: list[dict] = []
    for chave in chaves:
        ofertas_por_casa = {
            pid: agrupados[pid].por_mandato[chave]
            for pid in ordem if chave in agrupados[pid].por_mandato
        }
        todas = [o for ofertas in ofertas_por_casa.values() for o in ofertas]
        rotulo = Counter(o.extra.get(KEY_MANDATO) for o in todas).most_common(1)[0][0]
        gestora, gestoras = _gestora_do_mandato(todas)
        categorias = Counter(
            o.extra.get(KEY_CATEGORIA) for o in todas if o.extra.get(KEY_CATEGORIA)
        )
        casas_do_mandato = list(ofertas_por_casa)
        veredito = _veredito(gestora, casas_do_mandato, baseline_id, gestoras_da_xp)
        casas = {
            pid: _agregado(pid, ofertas, fluxos) for pid, ofertas in ofertas_por_casa.items()
        }
        mandato = {
            "mandato": rotulo,
            "chave": chave,
            "gestora": gestora,
            "gestoras": gestoras,
            "categoria": categorias.most_common(1)[0][0] if categorias else None,
            "veredito": veredito,
            "rotulo": ROTULOS_DO_VEREDITO[veredito],
            "esforco": ESFORCO_DO_GAP.get(veredito),
            "seguradoras": casas_do_mandato,
            "n_seguradoras": len(casas_do_mandato),
            "casas": casas,
        }
        if veredito in (EM_COMUM, EXCLUSIVO_XP):
            xp = casas[baseline_id]
            pares = [_par(xp, c) for pid, c in casas.items() if pid != baseline_id]
            mandato.update({
                "xp": xp,
                "pares": pares,
                **(_leitura(xp, pares) if pares else {
                    "leitura": None, "delta_mediana_pp": None, "delta_na_base": None,
                    "abaixo_do_limite": False,
                }),
                "xp_perde_e_outra_ganha": bool(
                    xp["captacao_3m"] is not None and xp["captacao_3m"] < 0
                    and any((p["captacao_3m"] or 0.0) > 0 for p in pares)
                ),
                "captacao_3m": xp["captacao_3m"],
            })
        else:
            fluxos_do_mandato = [fluxos[o.cnpj] for o in todas if o.cnpj in fluxos]
            mandato.update(
                _mandato_do_gap(casas, fluxos_do_mandato, flow is not None, com_semana)
            )
        mandatos.append(mandato)

    comuns = sorted((m for m in mandatos if m["veredito"] == EM_COMUM), key=_chave_do_comum)
    exclusivos = sorted(
        (m for m in mandatos if m["veredito"] == EXCLUSIVO_XP),
        key=lambda m: (-(m["captacao_3m"] or 0.0), m["mandato"]),
    )
    gaps = sorted((m for m in mandatos if m["veredito"] in GAPS), key=_chave_do_gap)
    para_trazer = [m for m in gaps if m["veredito"] in GAPS_PARA_TRAZER]
    captando = [m for m in para_trazer if m["na_lista"]]

    casas_resumo = [
        {
            "platform_id": pid,
            "label": rotulo_da_casa(pid),
            "veiculos": len(uteis[pid].funds),
            "mandatos": len(agrupados[pid].por_mandato),
            "sem_mandato": len(agrupados[pid].sem_mandato),
            "com_informe": sum(
                1 for o in uteis[pid].funds if o.cnpj in fluxos
            ),
            "status": uteis[pid].status.value,
        }
        for pid in ordem
    ]
    return {
        "available": True,
        "baseline_id": baseline_id,
        "baseline_label": base_label,
        "casas": casas_resumo,
        "excluded": excluidas,
        "janela": janela,
        "com_fluxo": flow is not None,
        "com_ritmo": com_semana,
        "faixa_em_linha_pp": FAIXA_EM_LINHA_PP,
        "limite_nominal_3m": LIMITE_NOMINAL_3M,
        "funil": {
            "mandatos": len(mandatos),
            "em_comum": len(comuns),
            "exclusivos": len(exclusivos),
            "gaps": len(gaps),
            "para_trazer": len(para_trazer),
            "produto_do_concorrente": len(gaps) - len(para_trazer),
            "captando": len(captando),
        },
        "totais_dos_gaps": {
            "captacao_3m": _soma(m["captacao_3m"] for m in captando),
            "captacao_semana": _soma(m["captacao_semana"] for m in captando),
        },
        "comparacao": _comparacao(comuns, baseline_id, ordem),
        "mandatos": mandatos,
        "comuns": comuns,
        "exclusivos": exclusivos,
        "gaps": gaps,
        "avisos": _avisos(uteis, agrupados, flow, fluxos),
    }


def _comparacao(comuns: list[dict], baseline_id: str, ordem: list[str]) -> list[dict]:
    """Por seguradora: em quantos mandatos em comum a XP capta mais, menos ou igual."""
    saida = []
    for pid in ordem:
        if pid == baseline_id:
            continue
        pares = [
            (m, p) for m in comuns for p in m["pares"] if p["platform_id"] == pid
        ]
        if not pares:
            continue
        leituras = Counter(p["leitura"] for _, p in pares)
        com_valor = [(m, p) for m, p in pares if p["delta_3m"] is not None]
        saida.append({
            "platform_id": pid,
            "label": rotulo_da_casa(pid),
            "mandatos_em_comum": len(pares),
            "xp_capta_mais": leituras.get(CAPTA_MAIS, 0),
            "xp_capta_menos": leituras.get(CAPTA_MENOS, 0),
            "em_linha": leituras.get(EM_LINHA, 0),
            # Dos em linha, quantos passam da faixa em pp mas ficam abaixo do piso em R$.
            "abaixo_do_limite": sum(1 for _, p in pares if p["abaixo_do_limite"]),
            "sem_base": leituras.get(SEM_BASE, 0),
            # Os dois lados somados so nos mandatos em que ha numero dos dois.
            "xp_captacao_3m": _soma(m["xp"]["captacao_3m"] for m, _ in com_valor),
            "casa_captacao_3m": _soma(p["captacao_3m"] for _, p in com_valor),
            "saldo_3m": _soma(p["delta_3m"] for _, p in com_valor),
            "mandatos_com_numero": len(com_valor),
        })
    return saida


def _avisos(uteis, agrupados, flow, fluxos) -> list[str]:
    avisos = []
    if flow is None:
        avisos.append(
            "sem o informe diário da CVM a captação não foi calculada: os mandatos "
            "saem só com a presença de cada seguradora"
        )
    sem = {pid: len(g.sem_mandato) for pid, g in agrupados.items() if g.sem_mandato}
    if sem:
        partes = ", ".join(f"{rotulo_da_casa(pid)} {n}" for pid, n in sem.items())
        avisos.append(
            f"{partes} sem Mandato Mãe Prev. na planilha: ficam fora da comparação"
        )
    sem_informe = {
        pid: sum(1 for o in s.funds if o.cnpj not in fluxos) for pid, s in uteis.items()
    }
    if flow is not None:
        faltam = {pid: n for pid, n in sem_informe.items() if n}
        if faltam:
            total = sum(faltam.values())
            avisos.append(
                f"{contagem(total, 'veículo', 'veículos')} sem informe diário na CVM "
                f"({'fica' if total == 1 else 'ficam'} fora das somas de captação do mandato)"
            )
    return avisos


def anexar_mandatos(config, report: RunReport) -> None:
    """Anexa o bloco de mandatos e a conferencia da base ao relatorio.

    Nunca derruba a execucao: o bloco e uma analise opcional, e a falha vira o
    motivo na superficie (`available: False`), como os demais blocos.
    """
    from shelf_monitor.previdencia.base import BaseSeguradoras
    from shelf_monitor.previdencia.conferencia import conferir_base

    try:
        bloco = montar_mandatos(report)
        if bloco.get("available"):
            base = BaseSeguradoras.ler(config.base_dir)
            bloco["base"] = base.to_dict()
            bloco["conferencia"] = conferir_base(report, base, bloco)
    except Exception as exc:  # noqa: BLE001 - bloco opcional
        bloco = {"available": False, "reason": f"{type(exc).__name__}: {exc}"}
    report.mandatos = bloco
