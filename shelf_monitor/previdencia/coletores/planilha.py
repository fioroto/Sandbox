"""Coletor da base de seguradoras: a planilha como prateleira de cada seguradora.

Cada seguradora e uma casa do modulo e o coletor dela e o mesmo: le a pasta
`data/previdencia/entrada/` (`base.BaseSeguradoras`) e devolve os veiculos que a
planilha atribui a ela. Nao ha rede nem navegador, e a coleta so falha por falta
de dado - sem planilha na pasta, ou sem nenhuma linha daquela seguradora - e
falha com o motivo, para o relatorio dizer "a planilha nao traz a Brasilprev" em
vez de "a Brasilprev nao tem fundos".

A fonte e `planilha`, que conta como vitrine (`models.LISTING_SOURCES`): e o que
a seguradora declara oferecer ao cliente, e as analises de vitrine (captacao,
rentabilidade, posicionamento) partem dela. As linhas recusadas e as de
seguradora fora das cinco nao aparecem no snapshot - o resumo da base e a
conferencia (`previdencia.conferencia`) as listam.
"""
from __future__ import annotations

from shelf_monitor.collectors.platform import PlatformCollector
from shelf_monitor.http import SourceUnavailable
from shelf_monitor.models import CollectorStrategy, FundOffer
from shelf_monitor.previdencia.base import BaseSeguradoras, oferta_da_linha


class PlanilhaCollector(PlatformCollector):
    def _run_strategy(self, strategy: CollectorStrategy) -> list[FundOffer]:
        if strategy == CollectorStrategy.PLANILHA:
            return self._collect_planilha()
        return super()._run_strategy(strategy)

    def _collect_planilha(self) -> list[FundOffer]:
        base = BaseSeguradoras.ler(self.config.base_dir)
        motivo = base.motivo_da_supressao()
        if motivo:
            raise SourceUnavailable(motivo)
        linhas = base.da_seguradora(self.platform_id)
        if not linhas:
            raise SourceUnavailable(
                f"a planilha de seguradoras não traz fundos da seguradora {self.platform.label}"
            )
        return [oferta_da_linha(linha, self.platform.label) for linha in linhas]
