"""CLI do monitor de previdencia.

Uso:
    python -m shelf_monitor.previdencia run          # coleta, diff e relatorios
    python -m shelf_monitor.previdencia collect      # so a coleta
    python -m shelf_monitor.previdencia report       # re-renderiza dos snapshots
    python -m shelf_monitor.previdencia insights     # leitura competitiva, sem coletar
    python -m shelf_monitor.previdencia conferir     # confere a planilha de seguradoras

A orquestracao e a do modulo de fundos (`shelf_monitor.main`): mesmas funcoes de
coleta, relatorio e renderizacao, chamadas com o `ConfigPrevidencia`, o registro
de coletores daqui (a planilha de seguradoras, uma casa por seguradora), os tres
ganchos de `build_report` (resolvedor por nome, ajuste pos-enriquecimento e indice
de custo), o bloco de mandatos que `construir_relatorio` anexa depois dele e o
dashboard proprio, no molde do de fundos (`shelf_monitor.previdencia.dashboard`). Nao ha radar CVM: ele
acompanha registros de fundos das gestoras da watchlist, e continua no `run` de
fundos.
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime

from shelf_monitor.enrich import enrich_snapshots
from shelf_monitor.main import (
    build_report,
    carregar_snapshots,
    collect_platforms,
    console,
    ensure_market_base,
    git_commit,
    print_summary,
    render_outputs,
    run_outcome,
    warn_market_missing,
)
from shelf_monitor.models import RunReport, ShelfSnapshot
from shelf_monitor.previdencia.base import BaseSeguradoras, escrever_modelo
from shelf_monitor.previdencia.coletores import construir_coletor
from shelf_monitor.previdencia.conferencia import conferir_base
from shelf_monitor.previdencia.config import (
    CASAS_EXTRAS,
    PLATAFORMAS,
    ROTULOS_PROPRIOS,
    ConfigPrevidencia,
)
from shelf_monitor.previdencia.custo import IndiceCustoPrevidencia
from shelf_monitor.previdencia.dashboard import render_dashboard_previdencia
from shelf_monitor.previdencia.eixo import IndicePrevidencia, ajustar_previdencia
from shelf_monitor.previdencia.mandatos import anexar_mandatos
from shelf_monitor.report.competitive import (
    build_competitive_view,
    print_competitive_view,
)
from shelf_monitor.report.mandatos import print_conferencia, print_mandatos
from shelf_monitor.report.shared import (
    MIN_VITRINE_PREVIDENCIA,
    rotulos_sobrepostos,
    vitrine_minima_sobreposta,
)


def _ajustar(snapshots: list[ShelfSnapshot]) -> None:
    """O gancho `pos_enriquecimento`, com uma linha no console do que mudou."""
    contagem = ajustar_previdencia(snapshots)
    if contagem:
        partes = ", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in sorted(contagem.items()))
        console.print(f"[dim]Ajuste de previdência - {partes}[/]")


def construir_relatorio(
    config: ConfigPrevidencia,
    snapshots: list[ShelfSnapshot],
    *,
    with_rentabilidade: bool = False,
) -> RunReport:
    """`build_report` com resolvedor, ajuste e custo de previdencia, sem radar CVM.

    Depois dele entram os mandatos: a comparacao entre seguradoras pelo Mandato
    Mae da planilha, que o gap por CNPJ nao faz (`previdencia.mandatos`).
    """
    report = build_report(
        config,
        snapshots,
        None,
        with_rentabilidade=with_rentabilidade,
        classificador=IndicePrevidencia,
        pos_enriquecimento=_ajustar,
        indice_custo=IndiceCustoPrevidencia,
    )
    anexar_mandatos(config, report)
    return report


def apresentar_base(config: ConfigPrevidencia) -> BaseSeguradoras:
    """Le a planilha e diz no console o que ela traz - antes da coleta.

    Cria a pasta e o modelo na primeira vez, para a pessoa saber onde soltar o
    arquivo e com que cabecalho.
    """
    config.base_dir.mkdir(parents=True, exist_ok=True)
    if not config.base_modelo_path.exists():
        escrever_modelo(config.base_modelo_path)
    base = BaseSeguradoras.ler(config.base_dir)
    motivo = base.motivo_da_supressao()
    if motivo:
        console.print(f"[yellow]Base de seguradoras:[/] {motivo}")
        return base
    por_casa = ", ".join(
        f"{PLATAFORMAS[pid].label} {n}" for pid, n in base.contagem_por_seguradora().items()
    )
    console.print(
        f"Base de seguradoras: {len(base.linhas)} fundos em {len(base.mandatos())} mandatos "
        f"({por_casa}), de {len(base.arquivos)} "
        f"{'arquivo' if len(base.arquivos) == 1 else 'arquivos'}"
    )
    if base.invalidas:
        console.print(
            f"  [yellow]{len(base.invalidas)} "
            f"{'linha recusada' if len(base.invalidas) == 1 else 'linhas recusadas'}[/] - "
            "python -m shelf_monitor.previdencia conferir"
        )
    if base.ignoradas:
        console.print(
            f"  [dim]{len(base.ignoradas)} "
            f"{'linha' if len(base.ignoradas) == 1 else 'linhas'} de seguradora fora das cinco[/]"
        )
    return base


def renderizar(
    config: ConfigPrevidencia, report: RunReport, *, send_email: bool = False
) -> list[str]:
    """`render_outputs` com o dashboard da previdencia; devolve as falhas."""
    return render_outputs(
        config, report, send_email=send_email,
        renderizar_dashboard=render_dashboard_previdencia,
    )


def cmd_run(config: ConfigPrevidencia, args: argparse.Namespace) -> int:
    config.ensure_dirs()
    apresentar_base(config)
    snapshots = collect_platforms(
        config, args.platforms or list(PLATAFORMAS), construtor=construir_coletor
    )
    if not args.no_market:
        ensure_market_base(config)

    report = construir_relatorio(
        config, snapshots, with_rentabilidade=args.with_rentabilidade
    )
    print_summary(report)
    print_mandatos(report.mandatos)
    failures = renderizar(config, report, send_email=args.send_email)

    if args.git_commit:
        git_commit(config)

    line, exit_code = run_outcome(report, False, failures)
    console.print(f"[{'red' if exit_code else 'green'}]{line}[/]")
    return exit_code


def cmd_collect(config: ConfigPrevidencia, args: argparse.Namespace) -> int:
    config.ensure_dirs()
    apresentar_base(config)
    snapshots = collect_platforms(
        config, args.platforms or list(PLATAFORMAS), construtor=construir_coletor
    )
    print_summary(construir_relatorio(config, snapshots))
    return 0


def cmd_report(config: ConfigPrevidencia, args: argparse.Namespace) -> int:
    config.ensure_dirs()
    snapshots = carregar_snapshots(config, args.platforms or list(PLATAFORMAS))
    if not snapshots:
        console.print(
            "[yellow]Nenhum snapshot de previdência. Rode "
            "`python -m shelf_monitor.previdencia run` antes.[/]"
        )
        return 1
    report = construir_relatorio(
        config, snapshots, with_rentabilidade=args.with_rentabilidade
    )
    print_summary(report)
    print_mandatos(report.mandatos)
    failures = renderizar(config, report, send_email=args.send_email)
    return 1 if failures else 0


def cmd_conferir(config: ConfigPrevidencia, args: argparse.Namespace) -> int:
    """Confere a planilha de seguradoras sem coletar nem gravar nada.

    Le a pasta, monta o snapshot de cada seguradora em memoria, cruza com o
    cadastro da CVM e lista o que revisar, com a linha de origem. Sai 1 quando
    ha item a revisar, para servir de verificacao antes da coleta.
    """
    config.ensure_dirs()
    base = apresentar_base(config)
    if base.motivo_da_supressao():
        return 1
    snapshots = [construir_coletor(config, pid).collect() for pid in PLATAFORMAS]
    stats = enrich_snapshots(config, snapshots, classificador=IndicePrevidencia)
    if stats is None:
        warn_market_missing()
    _ajustar(snapshots)
    report = RunReport(generated_at=datetime.now(), snapshots=snapshots)
    report.enrichment = stats.to_dict() if stats is not None else None
    conferencia = conferir_base(report, base)
    print_conferencia(conferencia)
    return 1 if conferencia["a_revisar"] else 0


def cmd_insights(config: ConfigPrevidencia, args: argparse.Namespace) -> int:
    """Leitura competitiva das vitrines gravadas - o eixo grosso ja por familia."""
    snapshots = carregar_snapshots(config, args.platforms or list(PLATAFORMAS))
    if not snapshots:
        console.print(
            "[yellow]Nenhum snapshot de previdência. Rode "
            "`python -m shelf_monitor.previdencia run` antes.[/]"
        )
        return 1
    if enrich_snapshots(config, snapshots, classificador=IndicePrevidencia) is None:
        warn_market_missing()
    _ajustar(snapshots)
    print_competitive_view(build_competitive_view(config, snapshots))
    return 0


def criar_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m shelf_monitor.previdencia",
        description="Monitor de previdência - seguradoras comparadas pelo Mandato Mãe Prev.",
    )
    comum = argparse.ArgumentParser(add_help=False)
    comum.add_argument("--data-dir", help="Diretório de dados (padrão: data/)")
    comum.add_argument(
        "--platform",
        dest="platforms",
        action="append",
        choices=list(PLATAFORMAS),
        help="Casa a coletar (repetível). Padrão: todas.",
    )

    relatorio = argparse.ArgumentParser(add_help=False)
    relatorio.add_argument(
        "--send-email", action="store_true", help="Enviar o digest por SMTP"
    )
    relatorio.add_argument(
        "--with-rentabilidade",
        action="store_true",
        help="Anexar a rentabilidade por janela (lê até 24 competências do informe)",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser(
        "run", help="Coleta completa + relatórios", parents=[comum, relatorio]
    )
    run.add_argument(
        "--no-market",
        action="store_true",
        help="Não importar a base de mercado quando ela estiver ausente",
    )
    run.add_argument(
        "--git-commit",
        action="store_true",
        help="Commitar data/previdencia/ ao final",
    )
    run.set_defaults(func=cmd_run)

    collect = sub.add_parser("collect", help="Só a coleta", parents=[comum])
    collect.set_defaults(func=cmd_collect)

    report = sub.add_parser(
        "report", help="Re-renderizar dos snapshots", parents=[comum, relatorio]
    )
    report.set_defaults(func=cmd_report)

    insights = sub.add_parser(
        "insights", help="Leitura competitiva dos snapshots, sem coletar", parents=[comum]
    )
    insights.set_defaults(func=cmd_insights)

    conferir = sub.add_parser(
        "conferir",
        help="Conferir a planilha de seguradoras (sem coletar nem gravar)",
        parents=[comum],
    )
    conferir.set_defaults(func=cmd_conferir)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = criar_parser().parse_args(argv)
    config = ConfigPrevidencia(data_dir=args.data_dir)
    errors = config.validate()
    if errors:
        for error in errors:
            console.print(f"[red]{error}[/]")
        return 2

    console.print(f"[bold]{config.titulo_relatorio}[/]")
    # Os rotulos proprios (XP Seguros), as casas que o modulo de fundos nao
    # conhece (Brasilprev e Bradesco) e o minimo de veiculos por seguradora valem
    # so durante esta execucao.
    with rotulos_sobrepostos(ROTULOS_PROPRIOS, CASAS_EXTRAS), vitrine_minima_sobreposta(
        MIN_VITRINE_PREVIDENCIA
    ):
        return args.func(config, args)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
