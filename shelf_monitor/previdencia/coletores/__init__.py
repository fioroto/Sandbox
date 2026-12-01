"""Registro dos coletores de previdencia - o equivalente de `collectors.COLETORES`.

Desde 30/11/2026 as casas do modulo sao as seguradoras, e todas leem a mesma
planilha (`planilha.PlanilhaCollector`). Os coletores das vitrines publicas
(`xp`, `btg` e `itau` neste pacote) ficaram fora do registro: o do Itau Private
esta fora do ar desde 28/09/2026, e a planilha traz as cinco seguradoras com o
mesmo criterio.
"""
from __future__ import annotations

from shelf_monitor.collectors.base import BaseCollector
from shelf_monitor.collectors.platform import PlatformCollector
from shelf_monitor.config import Config
from dataclasses import replace

from shelf_monitor.previdencia.coletores.btg import BtgPrevidenciaCollector
from shelf_monitor.previdencia.coletores.itau import ItauPrivateCollector
from shelf_monitor.previdencia.coletores.planilha import PlanilhaCollector
from shelf_monitor.previdencia.coletores.sem_vitrine import SemVitrineCollector
from shelf_monitor.previdencia.coletores.xp import XpPrevidenciaCollector
from shelf_monitor.previdencia.config import PLATAFORMAS, VITRINES_PUBLICAS

COLETORES: dict[str, type[PlatformCollector]] = {
    platform_id: PlanilhaCollector for platform_id in PLATAFORMAS
}


def construir_coletor(
    config: Config, platform_id: str, stop_at_first_source: bool = False
) -> BaseCollector:
    """Mesma assinatura de `collectors.build_collector`, para `collect_platforms`."""
    if platform_id not in COLETORES:
        raise KeyError(
            f"casa sem coletor de previdência: {platform_id} "
            f"(disponíveis: {', '.join(sorted(COLETORES))})"
        )
    return COLETORES[platform_id](
        config, config.platform(platform_id), stop_at_first_source=stop_at_first_source
    )


# Os coletores das vitrines publicas, fora do registro acima.
COLETORES_DE_VITRINE: dict[str, type[PlatformCollector]] = {
    "xp": XpPrevidenciaCollector,
    "btg": BtgPrevidenciaCollector,
    "itau": ItauPrivateCollector,
    "nu": SemVitrineCollector,
    "inter": SemVitrineCollector,
}


def construir_coletor_de_vitrine(
    config: Config, platform_id: str, stop_at_first_source: bool = False
) -> BaseCollector:
    """O coletor da vitrine publica de uma casa (aposentado do registro)."""
    return COLETORES_DE_VITRINE[platform_id](
        config, replace(VITRINES_PUBLICAS[platform_id]),
        stop_at_first_source=stop_at_first_source,
    )


__all__ = [
    "COLETORES",
    "COLETORES_DE_VITRINE",
    "construir_coletor",
    "construir_coletor_de_vitrine",
]
