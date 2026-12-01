"""A conferencia da base de seguradoras: o que a planilha traz e merece revisao.

A planilha e mantida a mao e e o que sustenta a comparacao: um mandato errado
junta estrategias diferentes (ou separa a mesma), e o gap sai trocado. Esta
conferencia nao corrige nem bloqueia nada - a analise roda com a planilha como
ela esta - e lista, com linha de origem, o que a pessoa deve olhar:

    revisar        muda o resultado: linha recusada, CNPJ que a CVM nao conhece,
                   fundo sem mandato, mandato com mais de uma gestora, nome que
                   sugere outro mandato, fundo sem informe diario
    informativo    nao muda: seguradora fora das cinco, nome cortado, classe sem
                   o rotulo de previdencia no cadastro (~4% dos FIEs do BTG)

O "nome que sugere outro mandato" e uma heuristica deliberadamente estreita: so
olha mandatos da mesma gestora e so aponta quando o nome do fundo traz a(s)
palavra(s) que distinguem o OUTRO mandato e que o dele nao tem ("VERTEX" no
nome de um fundo que a planilha chama de "Absolute MM Prev", quando existe
"Absolute Vertex Prev"). Aponta; nao decide.
"""
from __future__ import annotations

from collections import defaultdict

from shelf_monitor.enrich import KEY_MATCH, KEY_SITUACAO, assinatura_da_gestora
from shelf_monitor.models import RunReport, SnapshotStatus
from shelf_monitor.normalize import normalize_text
from shelf_monitor.previdencia.base import BaseSeguradoras
from shelf_monitor.previdencia.eixo import (
    KEY_GESTORA_BASE,
    KEY_LINHA_BASE,
    KEY_MANDATO,
    KEY_NOME_TRUNCADO,
    eh_rotulo_previdencia,
)
from shelf_monitor.report.shared import rotulo_da_casa
from shelf_monitor.classify import KEY_CATEGORIA

REVISAR = "revisar"
INFORMATIVO = "informativo"

# tipo -> (gravidade, rotulo). A ordem e a de apresentacao.
TIPOS = {
    "linha_recusada": (REVISAR, "linha recusada na leitura"),
    "sem_mandato": (REVISAR, "fundo sem Mandato Mãe Prev."),
    "mandato_com_varias_gestoras": (REVISAR, "mandato com mais de uma gestora"),
    "nome_sugere_outro_mandato": (REVISAR, "nome sugere outro mandato"),
    "cnpj_fora_do_cadastro": (REVISAR, "CNPJ fora do cadastro da CVM"),
    "situacao_irregular": (REVISAR, "fundo que não está em funcionamento normal"),
    "sem_informe_diario": (REVISAR, "sem informe diário na CVM"),
    "seguradora_fora": (INFORMATIVO, "seguradora fora das cinco"),
    "sem_rotulo_de_previdencia": (INFORMATIVO, "classe sem rótulo de previdência no cadastro"),
    "nome_truncado": (INFORMATIVO, "nome cortado na planilha"),
}

# Quantos exemplos cada tipo mostra nas superficies; a planilha traz todos.
EXEMPLOS = 3

_FUNCIONAMENTO_NORMAL = "EM FUNCIONAMENTO NORMAL"

# Palavras do nome do fundo e do mandato que nao distinguem estrategia: forma
# juridica, classe, nome da seguradora, o "Prev" e as siglas de tipo.
_GENERICAS = frozenset("""
    PREV PREVIDENCIA PREVIDENCIARIO FIF FIC FIM FIA FIRF FI CIC RL RESP LIMITADA
    DE DA DO DOS DAS E EM COTAS FUNDO FUNDOS INVESTIMENTO INVESTIMENTOS
    MULTIMERCADO MULTIMERCADOS MM RF RV ACOES RENDA FIXA CREDITO PRIVADO CP CRPR
    LONG ONLY BIAS BIASED LB LO ADVISORY ACCESS IQ XP SEGUROS BP BTG PACTUAL ITAU
    BRADESCO BRASILPREV SEG VIDA I II III IV PLANO PGBL VGBL
""".split())


def _tokens(texto: str | None) -> set[str]:
    return {t for t in normalize_text(texto).split() if t not in _GENERICAS}


def _chave_da_origem(origem: str | None) -> tuple[str, int]:
    """("arquivo", numero da linha): "a.xlsx, linha 9" antes de "a.xlsx, linha 13"."""
    if not origem:
        return "", 0
    arquivo, _, resto = origem.partition(", linha ")
    numero = resto.split()[0] if resto else ""
    return arquivo, int(numero) if numero.isdigit() else 0


def _item(tipo: str, oferta=None, detalhe: str = "", **extra) -> dict:
    gravidade, _ = TIPOS[tipo]
    item = {
        "tipo": tipo,
        "gravidade": gravidade,
        "seguradora": rotulo_da_casa(oferta.platform) if oferta is not None else None,
        "cnpj": oferta.cnpj if oferta is not None else None,
        "nome": oferta.name if oferta is not None else None,
        "mandato": oferta.extra.get(KEY_MANDATO) if oferta is not None else None,
        "origem": oferta.extra.get(KEY_LINHA_BASE) if oferta is not None else None,
        "detalhe": detalhe,
    }
    item.update(extra)
    return item


def nomes_que_sugerem_outro_mandato(ofertas: list) -> list[tuple]:
    """[(oferta, mandato sugerido)]: o nome traz a palavra do outro mandato da gestora."""
    por_gestora: dict[str, dict[str, str]] = defaultdict(dict)
    for oferta in ofertas:
        mandato = oferta.extra.get(KEY_MANDATO)
        gestora = oferta.extra.get(KEY_GESTORA_BASE)
        if mandato and gestora:
            chave = assinatura_da_gestora(gestora) or normalize_text(gestora)
            por_gestora[chave].setdefault(normalize_text(mandato), mandato)

    achados = []
    for oferta in ofertas:
        mandato = oferta.extra.get(KEY_MANDATO)
        gestora = oferta.extra.get(KEY_GESTORA_BASE)
        if not (mandato and gestora):
            continue
        proprio = _tokens(mandato)
        nome = _tokens(oferta.name)
        chave = assinatura_da_gestora(gestora) or normalize_text(gestora)
        sugeridos = []
        for chave_do_outro, outro in por_gestora[chave].items():
            if chave_do_outro == normalize_text(mandato):
                continue
            distintivas = _tokens(outro) - proprio
            if distintivas and distintivas <= nome:
                sugeridos.append((len(distintivas), outro))
        if sugeridos:
            # O que tem mais palavras distintivas no nome e o mais especifico.
            achados.append((oferta, max(sugeridos)[1]))
    return achados


def conferir_base(report: RunReport, base: BaseSeguradoras, bloco: dict | None = None) -> dict:
    """Os itens a revisar na planilha, com a linha de origem, e o resumo por tipo.

    `base` e a planilha lida agora; `report` traz os snapshots (ja enriquecidos)
    do dia da coleta. Itens que dependem so de uma das duas saem quando ela falta.
    """
    itens: list[dict] = []

    for linha in base.invalidas:
        itens.append({
            **_item("linha_recusada", detalhe=linha.motivo),
            "origem": f"{linha.arquivo}, linha {linha.linha}" if linha.linha else linha.arquivo,
        })
    for linha in base.ignoradas:
        itens.append({
            **_item("seguradora_fora", detalhe=linha.motivo),
            "origem": f"{linha.arquivo}, linha {linha.linha}",
        })

    uteis = [
        s for s in report.snapshots
        if s.status != SnapshotStatus.UNAVAILABLE and s.funds
    ]
    ofertas = [o for s in uteis for o in s.funds]
    com_cadastro = report.enrichment is not None
    flow = report.retail_flow if (report.retail_flow or {}).get("available") else None
    com_informe = {f.cnpj for f in (flow or {}).get("_fluxos") or []}

    for oferta in ofertas:
        if not oferta.extra.get(KEY_MANDATO):
            itens.append(_item("sem_mandato", oferta, "a coluna Mandato Mãe Prev. está vazia"))
        if oferta.extra.get(KEY_NOME_TRUNCADO):
            itens.append(_item(
                "nome_truncado", oferta,
                "o nome vem cortado da tela de origem; vale o do cadastro da CVM quando o CNPJ resolve",
            ))
        if com_cadastro:
            if oferta.extra.get(KEY_MATCH) is None:
                itens.append(_item(
                    "cnpj_fora_do_cadastro", oferta,
                    "o CNPJ não está na base de classes da CVM: sem PL, categoria nem captação",
                ))
                continue
            situacao = normalize_text(oferta.extra.get(KEY_SITUACAO))
            if situacao and situacao != _FUNCIONAMENTO_NORMAL:
                itens.append(_item(
                    "situacao_irregular", oferta,
                    f"situação na CVM: {oferta.extra.get(KEY_SITUACAO)}",
                ))
            categoria = oferta.extra.get(KEY_CATEGORIA)
            if categoria and not eh_rotulo_previdencia(categoria):
                itens.append(_item(
                    "sem_rotulo_de_previdencia", oferta,
                    f"o cadastro rotula a classe '{categoria}', sem o prefixo Previdência",
                ))
        if flow is not None and oferta.cnpj not in com_informe:
            itens.append(_item(
                "sem_informe_diario", oferta,
                "nenhuma linha no informe diário da CVM no período: fica fora da captação",
            ))

    # Mandato com mais de uma gestora.
    gestoras_por_mandato: dict[str, dict[str, str]] = defaultdict(dict)
    for oferta in ofertas:
        mandato = oferta.extra.get(KEY_MANDATO)
        gestora = oferta.extra.get(KEY_GESTORA_BASE)
        if mandato and gestora:
            gestoras_por_mandato[normalize_text(mandato)].setdefault(
                assinatura_da_gestora(gestora) or normalize_text(gestora), gestora
            )
    rotulos = {normalize_text(o.extra.get(KEY_MANDATO)): o.extra.get(KEY_MANDATO) for o in ofertas}
    for chave, gestoras in sorted(gestoras_por_mandato.items()):
        if len(gestoras) > 1:
            itens.append({
                **_item(
                    "mandato_com_varias_gestoras",
                    detalhe="gestoras na planilha: " + "; ".join(sorted(gestoras.values())),
                ),
                "mandato": rotulos.get(chave),
            })

    for oferta, sugerido in nomes_que_sugerem_outro_mandato(ofertas):
        itens.append(_item(
            "nome_sugere_outro_mandato", oferta,
            f"o nome lembra o mandato '{sugerido}', da mesma gestora",
        ))

    ordem = {tipo: i for i, tipo in enumerate(TIPOS)}
    itens.sort(key=lambda i: (ordem[i["tipo"]], *_chave_da_origem(i["origem"]), i["nome"] or ""))

    resumo = []
    for tipo, (gravidade, rotulo) in TIPOS.items():
        do_tipo = [i for i in itens if i["tipo"] == tipo]
        if do_tipo:
            resumo.append({
                "tipo": tipo, "gravidade": gravidade, "rotulo": rotulo,
                "contagem": len(do_tipo), "exemplos": do_tipo[:EXEMPLOS],
            })
    return {
        "itens": itens,
        "resumo": resumo,
        "a_revisar": sum(r["contagem"] for r in resumo if r["gravidade"] == REVISAR),
        "informativos": sum(r["contagem"] for r in resumo if r["gravidade"] == INFORMATIVO),
        "base_lida": not base.vazia,
    }
