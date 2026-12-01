"""A base de seguradoras: a planilha que diz que fundo cada seguradora oferece.

Nao ha listagem publica que permita comparar XP Seguros, BTG Pactual, Itau,
Brasilprev e Bradesco - cada uma distribui pelo proprio veiculo (FIE), e o
mesmo gestor e a mesma estrategia tem CNPJ diferente em cada uma. A comparacao
parte de uma planilha que o usuario mantem, uma linha por veiculo:

    CNPJ do fundo | Nome do fundo | Seguradora | Gestora | Mandato Mae Prev.

O **Mandato Mae Prev.** e o que normaliza: dois veiculos de seguradoras
diferentes com o mesmo mandato sao a mesma estrategia. A **Gestora** e a da
estrategia - nao a registrada do FIE, que costuma ser a asset da seguradora.

A pessoa solta um ou mais arquivos em `data/previdencia/entrada/` (fora do git:
dado comercial interno). O modelo com o cabecalho mora em
`data/previdencia/modelo.csv`. Regras de leitura:

- `.xlsx`, `.xlsm`, `.csv` ou `.tsv` (separador `;`, `,` ou tabulacao - a que a
  planilha colada do Excel traz; UTF-8 com ou sem BOM, ou Latin-1). No Excel, toda aba com cabecalho reconhecivel entra;
- colunas pelo NOME, sem diferenciar maiuscula nem acento, por trecho: a coluna
  que contem "CNPJ", "NOME", "SEGURADORA", "GESTORA" e "MANDATO". O cabecalho
  pode estar abaixo das primeiras linhas (ate a 15a);
- a seguradora e reconhecida pelos apelidos de `APELIDOS_DA_SEGURADORA`; a que
  nao e uma das cinco fica de fora da analise e e contada, nunca em silencio;
- o nome copiado de uma tela corta em "..." - o marcador sai e o nome e
  marcado como truncado (o do cadastro da CVM vale quando o CNPJ resolve);
- linha recusada (sem CNPJ, CNPJ invalido, seguradora ambigua, CNPJ ja usado
  em outra seguradora ou outro mandato) e listada com arquivo, linha e motivo.
"""
from __future__ import annotations

import csv
import io
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from shelf_monitor.distribuivel import ArquivoLido, LinhaInvalida
from shelf_monitor.models import FundOffer
from shelf_monitor.normalize import normalize_cnpj, normalize_text
from shelf_monitor.previdencia.config import APELIDOS_DA_SEGURADORA
from shelf_monitor.previdencia.eixo import (
    KEY_GESTORA_BASE,
    KEY_LINHA_BASE,
    KEY_MANDATO,
    KEY_NOME_TRUNCADO,
    KEY_SEGURADORA,
)

EXTENSOES = frozenset({".xlsx", ".xlsm", ".csv", ".tsv"})

# O cabecalho do modelo, como a pessoa o escreve na planilha.
CABECALHO_MODELO = (
    "CNPJ do fundo", "Nome do fundo", "Seguradora", "Gestora", "Mandato Mãe Prev.",
)

# (campo, trecho do cabecalho em caixa alta e sem acento). A ordem importa: cada
# coluna serve a um campo so, e o CNPJ e o mandato sao os que nao podem faltar.
_COLUNAS = (
    ("cnpj", "CNPJ"),
    ("mandato", "MANDATO"),
    ("seguradora", "SEGURADORA"),
    ("gestora", "GESTORA"),
    ("nome", "NOME"),
)
_OBRIGATORIAS = ("cnpj", "mandato", "seguradora")
# Quantas linhas do topo procurar o cabecalho: planilha com titulo acima dele.
_LINHAS_DO_TOPO = 15

_TRUNCADO = ("…", "...")


@dataclass(frozen=True)
class LinhaDaBase:
    """Um veiculo da planilha: o fundo de uma seguradora, com o mandato dele."""

    arquivo: str
    linha: int
    cnpj: str
    nome: str
    seguradora: str  # o id da casa: xp, btg, itau, brasilprev, bradesco
    gestora: str | None
    mandato: str | None
    # O nome veio cortado ("...") da tela de onde foi copiado.
    truncado: bool = False

    @property
    def chave_do_mandato(self) -> str | None:
        return chave_do_mandato(self.mandato)

    @property
    def origem(self) -> str:
        return f"{self.arquivo}, linha {self.linha}"


def chave_do_mandato(mandato: str | None) -> str | None:
    """O mandato como chave: caixa alta, sem acento nem pontuacao ("Absolute MM Prev")."""
    chave = normalize_text(mandato)
    return chave or None


def seguradora_do_texto(texto: str | None) -> tuple[str | None, str | None]:
    """(id da casa, motivo). Id None sem motivo = nao e uma das cinco.

    Casa quando o apelido aparece como palavras inteiras na celula. Duas
    seguradoras no mesmo texto ("BTG e XP") e ambiguidade - a linha e recusada,
    e a casa nunca e escolhida pela ordem.
    """
    normalizado = f" {normalize_text(texto)} "
    achadas = [
        pid for pid, apelidos in APELIDOS_DA_SEGURADORA.items()
        if any(f" {apelido} " in normalizado for apelido in apelidos)
    ]
    if len(achadas) > 1:
        return None, f"seguradora ambígua '{(texto or '').strip()}' (cabe em {', '.join(achadas)})"
    return (achadas[0] if achadas else None), None


@dataclass
class BaseSeguradoras:
    """A uniao dos arquivos da pasta: os veiculos das cinco seguradoras."""

    pasta: Path
    linhas: list[LinhaDaBase] = field(default_factory=list)
    arquivos: list[ArquivoLido] = field(default_factory=list)
    invalidas: list[LinhaInvalida] = field(default_factory=list)
    # Seguradora que nao e uma das cinco (Icatu, Zurich...): fora da analise.
    ignoradas: list[LinhaInvalida] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)

    @property
    def vazia(self) -> bool:
        return not self.linhas

    def da_seguradora(self, platform_id: str) -> list[LinhaDaBase]:
        return [linha for linha in self.linhas if linha.seguradora == platform_id]

    def contagem_por_seguradora(self) -> dict[str, int]:
        contagem = Counter(linha.seguradora for linha in self.linhas)
        return {pid: contagem.get(pid, 0) for pid in APELIDOS_DA_SEGURADORA}

    def por_cnpj(self) -> dict[str, LinhaDaBase]:
        return {linha.cnpj: linha for linha in self.linhas}

    def mandatos(self) -> set[str]:
        return {linha.chave_do_mandato for linha in self.linhas if linha.chave_do_mandato}

    def motivo_da_supressao(self) -> str | None:
        """Por que a base nao serve nesta execucao; None quando ela serve."""
        pasta = f"{self.pasta.parent.name}/{self.pasta.name}"
        if not self.arquivos:
            return (
                f"nenhuma planilha na pasta data/{pasta}: solte nela o .xlsx ou o .csv "
                "de seguradoras (o cabeçalho está em data/previdencia/modelo.csv)"
            )
        if self.vazia:
            return "a planilha de seguradoras não trouxe nenhum fundo válido"
        return None

    def data_referencia(self):
        datas = [a.data_referencia for a in self.arquivos if a.data_referencia]
        return max(datas) if datas else None

    def to_dict(self) -> dict:
        return {
            "pasta": str(self.pasta),
            "total": len(self.linhas),
            "por_seguradora": self.contagem_por_seguradora(),
            "mandatos": len(self.mandatos()),
            "data_referencia": (
                self.data_referencia().isoformat() if self.data_referencia() else None
            ),
            "arquivos": [a.to_dict() for a in self.arquivos],
            "invalidas": [i.to_dict() for i in self.invalidas],
            "ignoradas": [i.to_dict() for i in self.ignoradas],
            "avisos": list(self.avisos),
        }

    # --- leitura -------------------------------------------------------------

    @classmethod
    def ler(cls, pasta: Path) -> "BaseSeguradoras":
        base = cls(pasta=pasta)
        if not pasta.is_dir():
            return base
        arquivos = sorted(
            (
                p for p in pasta.iterdir()
                # "~$nome.xlsx" e a trava que o Excel cria enquanto a planilha esta aberta.
                if p.is_file() and p.suffix.lower() in EXTENSOES and not p.name.startswith("~$")
            ),
            key=lambda p: p.name.lower(),
        )
        usados: dict[str, LinhaDaBase] = {}
        for caminho in arquivos:
            lido = ArquivoLido(nome=caminho.name, data_referencia=_data_do_arquivo(caminho))
            base.arquivos.append(lido)
            try:
                blocos = _ler_blocos(caminho)
            except ImportError:
                base.invalidas.append(
                    LinhaInvalida(caminho.name, 0, "instale openpyxl para ler o .xlsx")
                )
                continue
            except (OSError, UnicodeDecodeError, csv.Error, ValueError, KeyError) as erro:
                base.invalidas.append(
                    LinhaInvalida(caminho.name, 0, f"arquivo ilegível ({erro})")
                )
                continue
            if not blocos:
                base.avisos.append(f"{caminho.name}: nenhuma aba com cabeçalho reconhecível")
            for aba, linhas in blocos:
                base._incluir(caminho.name, aba, linhas, lido, usados)
        return base

    def _incluir(
        self,
        arquivo: str,
        aba: str | None,
        linhas: list[tuple[int, dict]],
        lido: ArquivoLido,
        usados: dict[str, LinhaDaBase],
    ) -> None:
        origem = arquivo if aba is None else f"{arquivo} ({aba})"
        for numero, celulas in linhas:
            lido.linhas += 1
            motivo, linha = _linha_valida(arquivo, numero, celulas)
            if linha is None and motivo is None:
                # Seguradora que nao e uma das cinco.
                self.ignoradas.append(LinhaInvalida(
                    origem, numero,
                    f"seguradora '{(celulas.get('seguradora') or '').strip()}' fora das cinco",
                ))
                continue
            if motivo:
                lido.invalidas += 1
                self.invalidas.append(LinhaInvalida(origem, numero, motivo))
                continue
            anterior = usados.get(linha.cnpj)
            if anterior is not None:
                if (
                    anterior.seguradora == linha.seguradora
                    and anterior.chave_do_mandato == linha.chave_do_mandato
                ):
                    self.avisos.append(
                        f"{origem}, linha {numero}: CNPJ repetido da linha "
                        f"{anterior.linha} de {anterior.arquivo} - vale a primeira"
                    )
                    continue
                lido.invalidas += 1
                self.invalidas.append(LinhaInvalida(
                    origem, numero,
                    f"CNPJ já na linha {anterior.linha} de {anterior.arquivo} como "
                    f"{anterior.seguradora}, mandato '{anterior.mandato or 'sem mandato'}' - "
                    "um veículo é de uma seguradora e de um mandato só",
                ))
                continue
            usados[linha.cnpj] = linha
            self.linhas.append(linha)
            lido.validas += 1


def _data_do_arquivo(caminho: Path):
    from datetime import datetime

    try:
        return datetime.fromtimestamp(caminho.stat().st_mtime).date()
    except OSError:
        return None


def _linha_valida(
    arquivo: str, numero: int, celulas: dict
) -> tuple[str | None, LinhaDaBase | None]:
    """(motivo da recusa, linha). Os dois None = seguradora fora das cinco."""
    bruto = _texto(celulas.get("cnpj"))
    caracteres = "".join(c for c in bruto if c.isalnum())
    if not bruto:
        return "sem CNPJ", None
    cnpj = normalize_cnpj(bruto)
    # Menos de 8 caracteres nao e CNPJ sem zeros a esquerda (o Excel os come), e
    # lixo; mais de 14 tambem. Letras contam: o CNPJ alfanumerico existe.
    if not cnpj or not 8 <= len(caracteres) <= 14:
        return f"CNPJ inválido '{bruto}'", None

    seguradora, motivo = seguradora_do_texto(_texto(celulas.get("seguradora")))
    if motivo:
        return motivo, None
    if seguradora is None:
        if not _texto(celulas.get("seguradora")):
            return "sem seguradora", None
        return None, None

    nome = _texto(celulas.get("nome"))
    truncado = False
    for marcador in _TRUNCADO:
        if nome.endswith(marcador):
            nome = nome[: -len(marcador)].rstrip()
            truncado = True
            break
    mandato = " ".join(_texto(celulas.get("mandato")).split()) or None
    gestora = " ".join(_texto(celulas.get("gestora")).split()) or None
    return None, LinhaDaBase(
        arquivo=arquivo, linha=numero, cnpj=cnpj, nome=nome or cnpj,
        seguradora=seguradora, gestora=gestora, mandato=mandato, truncado=truncado,
    )


def _texto(valor: object) -> str:
    """A celula como texto: o numero inteiro do Excel sem o ".0"."""
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor).strip()


# --- arquivos -------------------------------------------------------------------


def _ler_blocos(caminho: Path) -> list[tuple[str | None, list[tuple[int, dict]]]]:
    """[(aba, [(numero da linha, {campo: celula})])], so as abas com cabecalho."""
    if caminho.suffix.lower() in (".csv", ".tsv"):
        linhas = _linhas_do_csv(caminho)
        bloco = _com_cabecalho(linhas)
        return [(None, bloco)] if bloco is not None else []
    return _blocos_do_excel(caminho)


def _linhas_do_csv(caminho: Path) -> list[list[object]]:
    bruto = caminho.read_bytes()
    try:
        texto = bruto.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = bruto.decode("latin-1")
    primeira = texto.split("\n", 1)[0]
    # O que mais aparece na primeira linha; `;` quando nenhum aparece.
    separador = max((";", ",", "	"), key=primeira.count)
    return [list(valores) for valores in csv.reader(io.StringIO(texto), delimiter=separador)]


def _blocos_do_excel(caminho: Path) -> list[tuple[str | None, list[tuple[int, dict]]]]:
    from openpyxl import load_workbook

    pasta = load_workbook(caminho, read_only=True, data_only=True)
    blocos = []
    try:
        for aba in pasta.worksheets:
            linhas = [list(valores) for valores in aba.iter_rows(values_only=True)]
            bloco = _com_cabecalho(linhas)
            if bloco is not None:
                blocos.append((aba.title, bloco))
    finally:
        pasta.close()
    return blocos


def _mapa_de_colunas(cabecalho: list[object]) -> dict[str, int]:
    """Campo -> indice da coluna, pelo trecho do cabecalho; cada coluna serve a um campo."""
    nomes = [normalize_text(_texto(c)) for c in cabecalho]
    mapa: dict[str, int] = {}
    usadas: set[int] = set()
    for campo, trecho in _COLUNAS:
        for indice, nome in enumerate(nomes):
            if indice not in usadas and trecho in nome:
                mapa[campo] = indice
                usadas.add(indice)
                break
    return mapa


def _com_cabecalho(linhas: list[list[object]]) -> list[tuple[int, dict]] | None:
    """As linhas de dados abaixo do cabecalho, ou None se nao ha cabecalho."""
    for topo, valores in enumerate(linhas[:_LINHAS_DO_TOPO]):
        mapa = _mapa_de_colunas(valores)
        if not all(campo in mapa for campo in _OBRIGATORIAS):
            continue
        dados: list[tuple[int, dict]] = []
        for numero, celulas in enumerate(linhas[topo + 1:], start=topo + 2):
            if not any(_texto(c) for c in celulas):
                continue
            dados.append((numero, {
                campo: (celulas[indice] if indice < len(celulas) else None)
                for campo, indice in mapa.items()
            }))
        return dados
    return None


def escrever_modelo(caminho: Path) -> None:
    """O CSV so com o cabecalho, para a pessoa saber o formato sem ler codigo."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with caminho.open("w", encoding="utf-8-sig", newline="") as handle:
        csv.writer(handle, delimiter=";").writerow(CABECALHO_MODELO)


def oferta_da_linha(linha: LinhaDaBase, rotulo_da_seguradora: str) -> FundOffer:
    """O veiculo da planilha como FundOffer da casa que e a seguradora dele."""
    extra: dict = {
        KEY_SEGURADORA: rotulo_da_seguradora,
        KEY_LINHA_BASE: linha.origem,
    }
    if linha.mandato:
        extra[KEY_MANDATO] = linha.mandato
    if linha.gestora:
        extra[KEY_GESTORA_BASE] = linha.gestora
    if linha.truncado:
        extra[KEY_NOME_TRUNCADO] = True
    return FundOffer(
        platform=linha.seguradora,
        name=linha.nome,
        cnpj=linha.cnpj,
        manager_name=linha.gestora,
        extra=extra,
    )
