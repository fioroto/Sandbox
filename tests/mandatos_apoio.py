"""Apoio dos testes da previdencia por mandato: um cenario com cinco seguradoras.

Monta, em memoria, os snapshots da planilha de seguradoras e o bloco de captacao
(`FundFlow` com a serie semanal) que `montar_mandatos` le - sem rede, sem CVM.
A tabela de mandatos do cenario e a verdade dos testes:

    mandato                  XP      BTG     Itau    gestora          veredito
    ------------------------------------------------------------------------------
    Comum Mais               +10%    +2%     +3%     Alfa Capital     em comum, XP capta mais
    Comum Menos              -5%     +4%     -       Beta Asset       em comum, XP capta menos
    Em Linha                 +2%     +1,5%   -       Alfa Capital     em comum, em linha
    Sem Base                 PL 0,5MM +1%    -       Alfa Capital     em comum, sem base
    Exclusivo XP             +1%     -       -       Alfa Capital     exclusivo da XP
    Gap Estrategia           -       +20%    -       Alfa Capital     gap de estrategia, capta e acelera
    Gap Gestora              -       +3%     -       Gama Gestao      gap de gestora, capta sem acelerar
    Produto do Itau          -       -       +30%    Itau Asset       produto do concorrente
    Aberto                   -       +5%     +1%     Itau Asset       gap de gestora (o BTG e terceiro)
    Sem Gestora              -       -       +1%     (sem)            gap sem gestora

O PL de inicio de cada veiculo e R$ 100 MM (exceto o do "Sem Base"), entao a
captacao em % do PL e a captacao em MM dividida por 100.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from shelf_monitor.classify import KEY_CATEGORIA
from shelf_monitor.models import (
    CollectorStrategy,
    FundOffer,
    RunReport,
    ShelfSnapshot,
    SnapshotStatus,
)
from shelf_monitor.previdencia.eixo import KEY_GESTORA_BASE, KEY_MANDATO
from shelf_monitor.report.retail_flow import FundFlow, SemanaDoFundo

AGORA = datetime(2026, 11, 30, 12, 0)
SEGUNDA = date(2026, 11, 23)
MM = 1_000_000.0
PL = 100 * MM

_CASAS = {"xp": 1, "btg": 2, "itau": 3, "brasilprev": 4, "bradesco": 5}


def cnpj(casa: str, n: int) -> str:
    return f"{_CASAS.get(casa, 9)}{n:013d}"


def oferta(
    casa: str, n: int, mandato: str | None, gestora: str | None = "Alfa Capital",
    *, nome: str | None = None,
) -> FundOffer:
    o = FundOffer(
        platform=casa, name=nome or f"{casa.upper()} {mandato} {n}", cnpj=cnpj(casa, n),
        manager_name=gestora,
    )
    o.sources = [CollectorStrategy.PLANILHA.value]
    if mandato:
        o.extra[KEY_MANDATO] = mandato
    if gestora:
        o.extra[KEY_GESTORA_BASE] = gestora
    o.extra[KEY_CATEGORIA] = "Previdência Multimercado Livre"
    return o


def snapshot(casa: str, fundos: list[FundOffer], status=SnapshotStatus.OK) -> ShelfSnapshot:
    return ShelfSnapshot(
        platform=casa, collected_at=AGORA, strategy=CollectorStrategy.PLANILHA,
        status=status, funds=fundos,
    )


def semanas(base: float, atual: float) -> list[SemanaDoFundo]:
    """Doze semanas de `base` por semana e a de referencia com `atual`, 5 dias cada."""
    anteriores = [
        SemanaDoFundo(SEGUNDA - timedelta(weeks=12 - i), base, 5) for i in range(12)
    ]
    return [*anteriores, SemanaDoFundo(SEGUNDA, atual, 5)]


def fluxo(
    casa: str, n: int, captacao_mm: float, *, pl_inicio: float = PL,
    semana_mm: float | None = None, base_mm: float = 5.0,
) -> FundFlow:
    """O fluxo de 3 meses do veiculo; `semana_mm` da a serie semanal (acelera se > base)."""
    captacao = captacao_mm * MM
    return FundFlow(
        cnpj=cnpj(casa, n), nome=f"{casa} {n}", categoria="Multimercados", gestora=None,
        vitrines=[casa], captacao_bruta=max(captacao, 0.0), resgates=max(-captacao, 0.0),
        pl_inicio=pl_inicio, pl_fim=pl_inicio + captacao,
        semanas=semanas(base_mm * MM, semana_mm * MM) if semana_mm is not None else [],
    )


def bloco_de_captacao(fluxos: list[FundFlow], *, com_semana: bool = True) -> dict:
    return {
        "available": True,
        "periodo": {
            "de": "2026-09-01", "ate": "2026-11-27",
            "meses_lidos": ["202609", "202610", "202611"],
        },
        "recorte_semanal": {
            "semana": {"de": "2026-11-23", "ate": "2026-11-27", "dias": 5} if com_semana else None,
        },
        "_fluxos": fluxos,
    }


def cenario(*, com_fluxo: bool = True, com_semana: bool = True) -> RunReport:
    xp = [
        oferta("xp", 1, "Comum Mais"),
        oferta("xp", 2, "Comum Menos", "Beta Asset"),
        oferta("xp", 3, "Em Linha"),
        oferta("xp", 4, "Sem Base"),
        oferta("xp", 5, "Exclusivo XP"),
    ]
    btg = [
        oferta("btg", 1, "Comum Mais"),
        oferta("btg", 2, "Comum Menos", "Beta Asset"),
        oferta("btg", 3, "Em Linha"),
        oferta("btg", 4, "Sem Base"),
        oferta("btg", 5, "Gap Estrategia"),
        oferta("btg", 6, "Gap Gestora", "Gama Gestão"),
        oferta("btg", 7, "Aberto", "Itaú Asset Management"),
    ]
    itau = [
        oferta("itau", 1, "Comum Mais"),
        oferta("itau", 2, "Produto do Itau", "Itaú Asset Management"),
        oferta("itau", 3, "Aberto", "Itaú Asset Management"),
        oferta("itau", 4, "Sem Gestora", None),
    ]
    snapshots = [
        snapshot("xp", xp), snapshot("btg", btg), snapshot("itau", itau),
        snapshot("brasilprev", [], SnapshotStatus.UNAVAILABLE),
    ]
    snapshots[3].error = "a planilha de seguradoras não traz fundos da seguradora Brasilprev"

    fluxos = [
        fluxo("xp", 1, 10.0, semana_mm=5.0), fluxo("xp", 2, -5.0, semana_mm=-1.0),
        fluxo("xp", 3, 2.0, semana_mm=5.0), fluxo("xp", 4, 0.3, pl_inicio=0.5 * MM),
        fluxo("xp", 5, 1.0, semana_mm=5.0),
        fluxo("btg", 1, 2.0, semana_mm=5.0), fluxo("btg", 2, 4.0, semana_mm=5.0),
        fluxo("btg", 3, 1.5, semana_mm=5.0), fluxo("btg", 4, 1.0, semana_mm=5.0),
        fluxo("btg", 5, 20.0, semana_mm=15.0),          # acelera: 15 MM contra 5 MM por semana
        fluxo("btg", 6, 3.0, semana_mm=5.0),            # capta, mas nao acelera
        fluxo("btg", 7, 5.0, semana_mm=5.0),
        fluxo("itau", 1, 3.0, semana_mm=5.0), fluxo("itau", 2, 30.0, semana_mm=15.0),
        fluxo("itau", 3, 1.0, semana_mm=5.0), fluxo("itau", 4, 1.0, semana_mm=5.0),
    ]
    report = RunReport(generated_at=AGORA, snapshots=snapshots)
    if com_fluxo:
        report.retail_flow = bloco_de_captacao(fluxos, com_semana=com_semana)
    return report
