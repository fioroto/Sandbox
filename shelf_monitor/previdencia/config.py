"""As seguradoras do monitor de previdencia e as pastas proprias do modulo.

Desde 30/11/2026 a comparacao e entre SEGURADORAS, nao entre vitrines: XP
Seguros (a da casa), BTG Pactual, Itau, Brasilprev e Bradesco. Nao ha listagem
publica que permita comparar as cinco, entao a base e uma planilha que o
usuario mantem (`data/previdencia/entrada/`): CNPJ do fundo, nome, seguradora,
gestora e o Mandato Mae Prev., que normaliza fundos da mesma estrategia em
seguradoras diferentes (cada seguradora tem o proprio veiculo - FIE - para a
mesma estrategia, e por CNPJ nada se compara). Cada seguradora e uma casa do
modulo, com o id que ja tinha ou um novo (`brasilprev`, `bradesco`, que o
modulo de fundos nao conhece - ver `rotulos_sobrepostos(casas_extras=)`).

As vitrines publicas da XP, do BTG e do Itau Private (`coletores/xp.py`,
`btg.py`, `itau.py`) saem do registro de coletores: a do Itau esta fora do ar
desde 28/09/2026, e a planilha traz as cinco com o mesmo critério. Os modulos
ficam, com os testes, para o dia em que uma vitrine voltar a servir de apoio.

Historico das vitrines (levantado em 2026-09-22 e sondado no navegador):

- XP: a lista em `institucional.xpi.com.br/.../lista-de-fundos/#/`. A rota
  `#/` nao e decorativa - sem ela a URL entrega a pagina de marketing.
- BTG: `/previdencia-privada/produtos`, alimentada por um endpoint publico
  proprio (`pension-management/funds/public`), diferente do de fundos.
- Itau: o catalogo de rentabilidade do Private Bank.
- Nu e Inter: nenhuma vitrine publica de previdencia foi encontrada.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from shelf_monitor.config import PLATFORMS, WATCHLIST, Config, PlatformConfig
from shelf_monitor.models import (
    BLOCO_CNPJ,
    BLOCO_COTISTAS,
    BLOCO_PRODUTO_PROPRIO,
    CollectorStrategy,
)

URL_XP = "https://institucional.xpi.com.br/previdencia-privada/lista-de-fundos/#/"
URL_BTG = "https://investimentos.btgpactual.com/previdencia-privada/produtos"
URL_ITAU = (
    "https://ww15.itau.com.br/privatebank/hotsite/catalogofundos2/"
    "tabela_rentabilidade/default.aspx"
)

# As vitrines publicas de previdencia levantadas em 2026-09-22, fora do registro
# desde 30/11/2026 (ver o docstring). Ficam aqui, com os coletores, para o dia
# em que uma voltar a servir de apoio da planilha - e para os testes delas.
VITRINES_PUBLICAS: dict[str, PlatformConfig] = {
    "xp": PlatformConfig(
        platform_id="xp",
        label=PLATFORMS["xp"].label,
        strategies=[CollectorStrategy.PLAYWRIGHT],
        shelf_url=URL_XP,
        notes=(
            "Baseline. A página desenha 50 cards, mas chama uma API que devolve "
            "a vitrine inteira (223 fundos com CNPJ em 2026-09-22); o coletor "
            "intercepta essa resposta. HTTP simples leva 403."
        ),
    ),
    "btg": PlatformConfig(
        platform_id="btg",
        label=PLATFORMS["btg"].label,
        strategies=[CollectorStrategy.API_JSON],
        shelf_url=URL_BTG,
        notes=(
            "API pública pension-management/funds/public: array plano, sem "
            "páginação, 226 fundos com CNPJ em 2026-09-22."
        ),
    ),
    "itau": PlatformConfig(
        platform_id="itau",
        label="Itaú",
        strategies=[CollectorStrategy.HTML_SCRAPE],
        shelf_url=URL_ITAU,
        notes=(
            "Catálogo do Private Bank, não a prateleira de varejo (íon). HTML "
            "servido pronto, sem CNPJ: ele vem da cota do dia no informe diário "
            "e, no resto, do nome. Só o bloco de previdência entra. Fora do ar "
            "no servidor do Itaú desde 2026-09-28."
        ),
    ),
    "nu": PlatformConfig(
        platform_id="nu",
        label=PLATFORMS["nu"].label,
        strategies=[CollectorStrategy.HTML_SCRAPE],
        notes="Nenhuma vitrine pública de previdência encontrada (2026-09-22).",
    ),
    "inter": PlatformConfig(
        platform_id="inter",
        label=PLATFORMS["inter"].label,
        strategies=[CollectorStrategy.HTML_SCRAPE],
        notes="Nenhuma vitrine pública de previdência encontrada (2026-09-22).",
    ),
}

_NOTA_DA_BASE = (
    "Seguradora da planilha de seguradoras (data/previdencia/entrada/): os fundos "
    "que ela declara, cada um com o Mandato Mãe Prev. - sem listagem pública que "
    "permita comparar as cinco."
)

# A ordem e a do pedido de 30/11/2026: a da casa primeiro, depois as concorrentes.
PLATAFORMAS: dict[str, PlatformConfig] = {
    "xp": PlatformConfig(
        platform_id="xp",
        label="XP Seguros",
        strategies=[CollectorStrategy.PLANILHA],
        notes="Baseline. " + _NOTA_DA_BASE,
    ),
    "btg": PlatformConfig(
        platform_id="btg",
        label=PLATFORMS["btg"].label,
        strategies=[CollectorStrategy.PLANILHA],
        notes=_NOTA_DA_BASE,
    ),
    "itau": PlatformConfig(
        platform_id="itau",
        label=PLATFORMS["itau"].label,
        strategies=[CollectorStrategy.PLANILHA],
        notes=_NOTA_DA_BASE,
    ),
    "brasilprev": PlatformConfig(
        platform_id="brasilprev",
        label="Brasilprev",
        strategies=[CollectorStrategy.PLANILHA],
        notes=_NOTA_DA_BASE,
    ),
    "bradesco": PlatformConfig(
        platform_id="bradesco",
        label="Bradesco",
        strategies=[CollectorStrategy.PLANILHA],
        notes=_NOTA_DA_BASE,
    ),
}

# As casas que o modulo de fundos nao conhece: entram na ordem canonica e na
# paleta so durante a execucao deste modulo (`rotulos_sobrepostos`).
CASAS_EXTRAS: tuple[str, ...] = tuple(pid for pid in PLATAFORMAS if pid not in PLATFORMS)

# Rotulos que diferem do modulo de fundos para o mesmo id (a XP e "XP Seguros"
# aqui) ou que ele nao tem (as seguradoras novas). Aplicados durante a execucao
# do modulo por `rotulos_sobrepostos` - nunca escritos em PLATFORMS.
ROTULOS_PROPRIOS: dict[str, str] = {
    platform_id: cfg.label
    for platform_id, cfg in PLATAFORMAS.items()
    if platform_id not in PLATFORMS or PLATFORMS[platform_id].label != cfg.label
}

# Como cada seguradora se escreve na coluna "Seguradora" da planilha, em caixa
# alta e sem acento (`normalize_text`). Casa quando o apelido aparece como
# palavras inteiras na celula: "Bradesco Vida e Previdência" e a Bradesco. O
# apelido que cabe em duas seguradoras recusa a linha, nunca escolhe uma.
APELIDOS_DA_SEGURADORA: dict[str, tuple[str, ...]] = {
    "xp": ("XP SEGUROS", "XP VIDA E PREVIDENCIA", "XP VIDA", "XP PREVIDENCIA", "XPS", "XP"),
    "btg": (
        "BTG PACTUAL", "BTG VIDA E PREVIDENCIA", "BTG SEGUROS", "BTG", "KIPREV",
    ),
    "itau": (
        "ITAU VIDA E PREVIDENCIA", "ITAU SEGUROS", "ITAU PREVIDENCIA", "ITAU",
    ),
    "brasilprev": ("BRASILPREV", "BRASIL PREV", "BB SEGURIDADE"),
    "bradesco": (
        "BRADESCO VIDA E PREVIDENCIA", "BRADESCO SEGUROS", "BRADESCO PREVIDENCIA",
        "BRADESCO",
    ),
}

# A gestora do grupo de cada seguradora, pela regra do modulo de fundos
# (`WATCHLIST`, padroes sobre o nome em caixa alta e sem acento). XP, BTG e Itau
# usam os da watchlist - "gestora da casa" e uma definicao so no monitor
# inteiro; Brasilprev e Bradesco nao estao la (mexer na watchlist mudaria o
# radar CVM do monitor de fundos), entao os padroes ficam aqui.
_PADROES_DO_GRUPO_PROPRIOS: dict[str, tuple[str, ...]] = {
    "brasilprev": (r"\bBRASILPREV\b", r"\bBB (GESTAO|ASSET|DTVM)\b", r"\bBANCO DO BRASIL\b"),
    "bradesco": (r"\bBRAM\b", r"\bBRADESCO\b"),
}


def padroes_do_grupo(platform_id: str) -> tuple[str, ...]:
    """Padroes do nome da gestora que e do grupo da seguradora; vazio se nao ha."""
    if platform_id in _PADROES_DO_GRUPO_PROPRIOS:
        return _PADROES_DO_GRUPO_PROPRIOS[platform_id]
    watch = WATCHLIST.get(platform_id)
    return tuple(watch.name_patterns) if watch else ()


# Por que as superficies da previdencia nao contam cotistas nem cruzam CNPJ.
# O texto e o que o leitor ve no lugar do bloco; os numeros sao de 23/09.
MOTIVO_COTISTAS = (
    "em previdência o cotista do fundo (FIE) é a seguradora, não o participante: "
    "438 dos 439 fundos de vitrine com informe têm 1 cotista (XP 213 de 214, BTG "
    "226 de 226, informe de 23/09). Contar cotistas não mede gente"
)
MOTIVO_CNPJ = (
    "cada seguradora distribui pelo próprio veículo (FIE), então o mesmo gestor e "
    "a mesma estratégia têm CNPJ diferente em cada seguradora - em 23/09 as "
    "vitrines de XP e BTG dividiam 1 CNPJ (217 só na XP, 225 só no BTG). Gap e "
    "exclusividade por CNPJ medem o veículo, não a estratégia; a comparação que "
    "vale é por mandato (o Mandato Mãe Prev. da planilha de seguradoras)"
)

MOTIVO_PRODUTO_PROPRIO = (
    "o gestor registrado do fundo que a casa vende é a seguradora ou a asset dela, "
    "não o dono da estratégia: em 23/09, 88 dos 118 fundos que a regra chamaria de "
    "produto próprio da XP tinham como gestor a XP Vida e Previdência (Kinea, AZ "
    "Quest, Kapitalo), e os FICs de Absolute e Kapitalo no BTG, a BTG Pactual "
    "Gestão e Consultoria. A gestora da estratégia vem da planilha de seguradoras "
    "e é a que a análise por mandato usa"
)


# Por que o dashboard da previdencia nao tem o radar CVM. Nao e bloco
# suprimido - o `build_report` da previdencia nem coleta o cadastro (ver cli.py).
MOTIVO_RADAR = (
    "o radar acompanha os registros de fundos das gestoras ligadas às casas e roda "
    "no monitor de fundos (python -m shelf_monitor run)"
)


class ConfigPrevidencia(Config):
    """Config do modulo de previdencia: pastas proprias, base CVM compartilhada.

    `snapshots/` e `reports/` ficam sob `data/previdencia/`, entao o diff compara
    previdencia com previdencia e o dashboard nao sobrescreve o de fundos. A base
    de mercado, o cache do informe diario e os downloads da CVM continuam os do
    modulo de fundos: e a mesma base oficial, e duplica-la custaria centenas de
    MB para nenhum ganho.
    """

    titulo_relatorio = "Monitor de Previdência"
    descricao_relatorio = "Previdência privada - seguradoras comparadas pelo Mandato Mãe"
    descricao_fontes = "planilha de seguradoras e dados abertos da CVM"
    capa_deck = "Previdência privada"
    titulo_planilha = "Previdência privada - resumo"
    prefixo_arquivo = "previdencia"
    rotulo_assunto = "Monitor de previdência"
    mensagem_commit = "data: snapshot do monitor de previdência"
    titulo_das_vitrines = "Base de seguradoras: entradas e saídas"
    blocos_suprimidos = (
        (BLOCO_COTISTAS, MOTIVO_COTISTAS),
        (BLOCO_CNPJ, MOTIVO_CNPJ),
        (BLOCO_PRODUTO_PROPRIO, MOTIVO_PRODUTO_PROPRIO),
    )
    # Aqui o fundo de previdencia e o objeto da analise (ver Config).
    tira_previdencia = False
    # O digest compara as cinco seguradoras (o de fundos recorta XP, BTG e Itau).
    casas_do_digest = tuple(PLATAFORMAS)
    # A vitrine de reserva era do Itau Private (fora do ar desde 28/09/2026); a
    # planilha nao tem coleta que falhe.
    vitrine_de_reserva = ()

    @property
    def previdencia_dir(self) -> Path:
        return self.data_dir / "previdencia"

    @property
    def snapshots_dir(self) -> Path:
        """As fotos da base de seguradoras, em pasta propria: o diff compara a
        planilha com a planilha, e nao com as vitrines de antes de 30/11/2026
        (`previdencia/snapshots/`, que ficam como historico)."""
        return self.previdencia_dir / "seguradoras" / "snapshots"

    @property
    def reports_dir(self) -> Path:
        return self.previdencia_dir / "reports"

    def ensure_dirs(self) -> None:
        super().ensure_dirs()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    @property
    def base_dir(self) -> Path:
        """Onde a pessoa solta a planilha de seguradoras (.xlsx ou .csv) -
        gitignored: dado comercial interno."""
        return self.previdencia_dir / "entrada"

    @property
    def base_modelo_path(self) -> Path:
        """O CSV so com o cabecalho da planilha de seguradoras - versionado."""
        return self.previdencia_dir / "modelo.csv"

    def platform(self, platform_id: str) -> PlatformConfig:
        """Copia, pelo mesmo motivo do Config de fundos: nao vazar estado."""
        return replace(PLATAFORMAS[platform_id])

    def identificar_vitrine(self, snapshot) -> str | None:
        """Identifica o CNPJ de uma vitrine guardada sem ele, na hora do relatorio.

        O gancho da vitrine de reserva (`shelf_monitor.reserva`): o Itau Private
        guardado antes de 14/10/2026 nao tem CNPJ, mas tem a cota e a data de
        cada plano - e a pagina esta fora do ar desde 28/09/2026. Identificada,
        a vitrine de 25/09 volta as analises, marcada com a data dela. So o
        Itau tem o que identificar; as outras casas publicam o CNPJ.
        """
        if snapshot.platform != "itau":
            return None
        from shelf_monitor.previdencia.coletores.itau import identificar_cnpj

        return identificar_cnpj(self, snapshot.funds, snapshot.snapshot_date)
