"""A base de seguradoras: a planilha lida, o coletor que a entrega e o modelo.

A planilha e o que sustenta a comparacao entre seguradoras (nao ha listagem
publica), mantida a mao e colada de telas e do Excel. Estes testes travam o que
a leitura tem de aguentar:

- o cabecalho por trecho do nome ("ExeCNPJ" e a coluna do CNPJ), abaixo de
  linhas de titulo, em .xlsx, .csv ou .tsv (a colagem do Excel);
- a seguradora pelos apelidos, e a que nao e uma das cinco fora da analise;
- toda linha recusada listada com arquivo, linha e motivo, nunca em silencio;
- o CNPJ de um veiculo so numa seguradora e num mandato;
- o coletor: uma seguradora sem linha na planilha e UNAVAILABLE com o motivo.

Rode com: python -m unittest discover -s tests -v
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from shelf_monitor.models import CollectorStrategy, SnapshotStatus
from shelf_monitor.previdencia.base import (
    CABECALHO_MODELO,
    BaseSeguradoras,
    chave_do_mandato,
    escrever_modelo,
    oferta_da_linha,
    seguradora_do_texto,
)
from shelf_monitor.previdencia.coletores import construir_coletor
from shelf_monitor.previdencia.config import ConfigPrevidencia
from shelf_monitor.previdencia.eixo import (
    KEY_GESTORA_BASE,
    KEY_LINHA_BASE,
    KEY_MANDATO,
    KEY_NOME_TRUNCADO,
    KEY_SEGURADORA,
)

RAIZ = Path(__file__).resolve().parent.parent

CABECALHO = "CNPJ do fundo;Nome do fundo;Seguradora;Gestora;Mandato Mãe Prev."


def _csv(*linhas: str, cabecalho: str = CABECALHO, separador: str = ";") -> str:
    texto = "\n".join([cabecalho, *linhas]) + "\n"
    return texto if separador == ";" else texto.replace(";", separador)


class _Pasta(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.pasta = Path(self._tmp.name) / "entrada"
        self.pasta.mkdir()

    def _escrever(self, nome: str, conteudo: str, codificacao: str = "utf-8-sig") -> Path:
        caminho = self.pasta / nome
        caminho.write_bytes(conteudo.encode(codificacao))
        return caminho

    def _ler(self) -> BaseSeguradoras:
        return BaseSeguradoras.ler(self.pasta)


class TestSeguradora(unittest.TestCase):
    def test_apelidos_levam_ao_id_da_casa(self):
        casos = {
            "XP Seguros": "xp",
            "XP Vida e Previdência": "xp",
            "BTG Pactual": "btg",
            "BTG Vida e Previdência": "btg",
            "KIPREV": "btg",
            "Itaú": "itau",
            "Itaú Vida e Previdência": "itau",
            "Brasilprev": "brasilprev",
            "Bradesco": "bradesco",
            "Bradesco Vida e Previdência": "bradesco",
            "  bradesco   seguros ": "bradesco",
        }
        for texto, esperado in casos.items():
            with self.subTest(texto=texto):
                self.assertEqual(seguradora_do_texto(texto), (esperado, None))

    def test_seguradora_fora_das_cinco_nao_e_erro(self):
        self.assertEqual(seguradora_do_texto("Icatu"), (None, None))
        self.assertEqual(seguradora_do_texto("Zurich Santander"), (None, None))

    def test_duas_seguradoras_no_mesmo_texto_e_ambiguidade(self):
        casa, motivo = seguradora_do_texto("BTG e XP")
        self.assertIsNone(casa)
        self.assertIn("ambígua", motivo)

    def test_apelido_e_palavra_inteira(self):
        # "XP" dentro de outra palavra nao e a XP.
        self.assertEqual(seguradora_do_texto("Maxpar Previdência"), (None, None))

    def test_mandato_como_chave_ignora_caixa_acento_e_espaco(self):
        self.assertEqual(chave_do_mandato("Absolute  MM Prev"), chave_do_mandato("ABSOLUTE MM PREV"))
        self.assertEqual(chave_do_mandato("Arca Grão Advisory"), chave_do_mandato("arca grao advisory"))
        self.assertIsNone(chave_do_mandato("   "))
        self.assertIsNone(chave_do_mandato(None))


class TestLeituraDaPasta(_Pasta):
    def test_colunas_por_trecho_do_cabecalho(self):
        # "ExeCNPJ" e o que sobra de uma colagem: contem CNPJ, e basta.
        self._escrever("a.csv", _csv(
            "36.886.292/0001-59;1618 Previdência;BTG Pactual;1618 Investimentos;1618 Prev",
            cabecalho="ExeCNPJ;Nome do Fundo;Seguradora (BTG, XP, etc.);Gestora;Mandato Mãe Prev.",
        ))
        base = self._ler()
        self.assertEqual(len(base.linhas), 1)
        linha = base.linhas[0]
        self.assertEqual(linha.cnpj, "36886292000159")
        self.assertEqual(linha.nome, "1618 Previdência")
        self.assertEqual(linha.seguradora, "btg")
        self.assertEqual(linha.gestora, "1618 Investimentos")
        self.assertEqual(linha.mandato, "1618 Prev")
        self.assertEqual(linha.origem, "a.csv, linha 2")

    def test_colagem_do_excel_separada_por_tabulacao(self):
        self._escrever("colado.tsv", _csv(
            "36.886.292/0001-59;1618 Previdência;BTG Pactual;1618 Investimentos;1618 Prev",
            "37.355.605/0001-05;Absolute Endurance;XP Seguros;Absolute;Absolute LO Prev",
            separador="\t",
        ))
        base = self._ler()
        self.assertEqual(base.contagem_por_seguradora()["xp"], 1)
        self.assertEqual(base.contagem_por_seguradora()["btg"], 1)

    def test_separador_virgula_e_latin1(self):
        self._escrever(
            "b.csv", _csv(
                "36.886.292/0001-59,Fundo Previdência,BTG Pactual,Gestora,Mandato A",
                cabecalho="CNPJ,Nome,Seguradora,Gestora,Mandato",
            ).replace(";", ","), codificacao="latin-1",
        )
        self.assertEqual(len(self._ler().linhas), 1)

    def test_excel_com_titulo_acima_do_cabecalho_e_cnpj_numerico(self):
        from openpyxl import Workbook

        pasta = Workbook()
        aba = pasta.active
        aba.title = "Seguradoras"
        aba.append(["Base de fundos de previdência - novembro/2026"])
        aba.append([])
        aba.append(["CNPJ do fundo", "Nome do fundo", "Seguradora", "Gestora", "Mandato Mãe Prev."])
        # O Excel guarda o CNPJ sem o zero a esquerda como numero.
        aba.append([1234567000189, "Fundo Zero", "Itaú", "Gestora Z", "Mandato Z"])
        aba.append([None, None, None, None, None])
        aba.append(["36.886.292/0001-59", "Fundo B", "Bradesco", "Gestora B", "Mandato B"])
        outra = pasta.create_sheet("Notas")
        outra.append(["isto não tem cabeçalho de base"])
        pasta.save(self.pasta / "base.xlsx")

        base = self._ler()
        self.assertEqual([l.cnpj for l in base.linhas], ["01234567000189", "36886292000159"])
        self.assertEqual([l.seguradora for l in base.linhas], ["itau", "bradesco"])
        # Linha 4 do arquivo: o titulo e a linha em branco contam.
        self.assertEqual(base.linhas[0].linha, 4)
        self.assertEqual(base.arquivos[0].validas, 2)

    def test_trava_do_excel_e_arquivo_de_outro_tipo_ficam_de_fora(self):
        self._escrever("~$base.xlsx", "lixo")
        self._escrever("leia-me.txt", "nada")
        self.assertEqual(len(self._ler().arquivos), 0)

    def test_nome_cortado_perde_o_marcador_e_fica_marcado(self):
        self._escrever("a.csv", _csv(
            "36.886.292/0001-59;ACCESS ABSOLUTE ALPHA MARB PREVIDÊNCIA FI EM COTAS DE FUNDOS DE INVE…;"
            "BTG Pactual;Absolute;Absolute Alpha Prev",
        ))
        linha = self._ler().linhas[0]
        self.assertTrue(linha.truncado)
        self.assertTrue(linha.nome.endswith("DE INVE"))
        self.assertNotIn("…", linha.nome)

    def test_mandato_sem_acento_ou_caixa_e_o_mesmo(self):
        self._escrever("a.csv", _csv(
            "36.886.292/0001-59;A;BTG Pactual;G;Absolute MM Prev",
            "37.355.605/0001-05;B;XP Seguros;G;ABSOLUTE  MM  PREV",
        ))
        base = self._ler()
        self.assertEqual(len(base.mandatos()), 1)

    def test_data_de_referencia_e_a_do_arquivo_mais_recente(self):
        self._escrever("a.csv", _csv("36.886.292/0001-59;A;BTG Pactual;G;M"))
        self.assertIsNotNone(self._ler().data_referencia())


class TestLinhasRecusadas(_Pasta):
    def test_cada_motivo_vira_linha_listada_com_arquivo_e_linha(self):
        self._escrever("a.csv", _csv(
            ";Sem CNPJ;BTG Pactual;G;M",
            "123;CNPJ curto;BTG Pactual;G;M",
            "36.886.292/0001-59;Sem seguradora;;G;M",
            "37.355.605/0001-05;Ambígua;BTG e XP;G;M",
            "47.564.734/0001-67;Boa;BTG Pactual;G;M",
        ))
        base = self._ler()
        motivos = {i.linha: i.motivo for i in base.invalidas}
        self.assertEqual(sorted(motivos), [2, 3, 4, 5])
        self.assertEqual(motivos[2], "sem CNPJ")
        self.assertIn("CNPJ inválido '123'", motivos[3])
        self.assertEqual(motivos[4], "sem seguradora")
        self.assertIn("ambígua", motivos[5])
        self.assertEqual([l.linha for l in base.linhas], [6])
        self.assertEqual(base.arquivos[0].invalidas, 4)
        self.assertEqual(base.arquivos[0].validas, 1)

    def test_seguradora_fora_das_cinco_e_contada_e_nao_recusada(self):
        self._escrever("a.csv", _csv(
            "36.886.292/0001-59;Icatu;Icatu;G;M",
            "47.564.734/0001-67;BTG;BTG Pactual;G;M",
        ))
        base = self._ler()
        self.assertEqual(len(base.linhas), 1)
        self.assertEqual(base.invalidas, [])
        self.assertEqual(len(base.ignoradas), 1)
        self.assertIn("Icatu", base.ignoradas[0].motivo)

    def test_cnpj_em_duas_seguradoras_vale_o_primeiro(self):
        self._escrever("a.csv", _csv(
            "36.886.292/0001-59;Fundo;BTG Pactual;G;Mandato A",
            "36.886.292/0001-59;Fundo;XP Seguros;G;Mandato A",
        ))
        base = self._ler()
        self.assertEqual([l.seguradora for l in base.linhas], ["btg"])
        self.assertEqual(len(base.invalidas), 1)
        self.assertIn("linha 2", base.invalidas[0].motivo)
        self.assertIn("um veículo é de uma seguradora e de um mandato só", base.invalidas[0].motivo)

    def test_cnpj_em_dois_mandatos_da_mesma_seguradora_tambem_e_recusado(self):
        self._escrever("a.csv", _csv(
            "36.886.292/0001-59;Fundo;BTG Pactual;G;Mandato A",
            "36.886.292/0001-59;Fundo;BTG Pactual;G;Mandato B",
        ))
        base = self._ler()
        self.assertEqual(len(base.linhas), 1)
        self.assertEqual(len(base.invalidas), 1)

    def test_linha_repetida_igual_e_aviso_e_nao_recusa(self):
        self._escrever("a.csv", _csv(
            "36.886.292/0001-59;Fundo;BTG Pactual;G;Mandato A",
            "36.886.292/0001-59;Fundo;BTG Pactual;G;mandato a",
        ))
        base = self._ler()
        self.assertEqual(len(base.linhas), 1)
        self.assertEqual(base.invalidas, [])
        self.assertIn("CNPJ repetido", base.avisos[0])

    def test_conflito_entre_arquivos_cita_o_arquivo_da_primeira(self):
        self._escrever("a.csv", _csv("36.886.292/0001-59;Fundo;BTG Pactual;G;Mandato A"))
        self._escrever("b.csv", _csv("36.886.292/0001-59;Fundo;Itaú;G;Mandato A"))
        base = self._ler()
        self.assertIn("a.csv", base.invalidas[0].motivo)
        self.assertEqual(base.invalidas[0].arquivo, "b.csv")

    def test_arquivo_sem_cabecalho_reconhecivel_vira_aviso(self):
        self._escrever("a.csv", "coluna1;coluna2\nx;y\n")
        base = self._ler()
        self.assertEqual(base.linhas, [])
        self.assertIn("nenhuma aba com cabeçalho reconhecível", base.avisos[0])

    def test_sem_nenhuma_linha_valida_o_motivo_diz_isso(self):
        self._escrever("a.csv", _csv(";sem cnpj;BTG Pactual;G;M"))
        self.assertIn("nenhum fundo válido", self._ler().motivo_da_supressao())


class TestPastaAusente(unittest.TestCase):
    def test_pasta_inexistente_ou_vazia_diz_onde_soltar_a_planilha(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = BaseSeguradoras.ler(Path(tmp) / "previdencia" / "entrada")
            motivo = base.motivo_da_supressao()
        self.assertIn("nenhuma planilha na pasta", motivo)
        self.assertIn("modelo.csv", motivo)
        self.assertTrue(base.vazia)


class TestOferta(unittest.TestCase):
    def test_oferta_carrega_mandato_gestora_e_origem_em_extra(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            (pasta / "a.csv").write_text(
                _csv("36.886.292/0001-59;Fundo Alfa;BTG Pactual;Absolute Investimentos;Absolute MM Prev"),
                encoding="utf-8",
            )
            linha = BaseSeguradoras.ler(pasta).linhas[0]
        oferta = oferta_da_linha(linha, "BTG Pactual")
        self.assertEqual(oferta.platform, "btg")
        self.assertEqual(oferta.cnpj, "36886292000159")
        self.assertEqual(oferta.manager_name, "Absolute Investimentos")
        self.assertEqual(oferta.extra[KEY_MANDATO], "Absolute MM Prev")
        self.assertEqual(oferta.extra[KEY_GESTORA_BASE], "Absolute Investimentos")
        self.assertEqual(oferta.extra[KEY_SEGURADORA], "BTG Pactual")
        self.assertEqual(oferta.extra[KEY_LINHA_BASE], "a.csv, linha 2")
        self.assertNotIn(KEY_NOME_TRUNCADO, oferta.extra)

    def test_fundo_sem_mandato_ou_gestora_nao_inventa_a_chave(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            (pasta / "a.csv").write_text(
                _csv("36.886.292/0001-59;Fundo;BTG Pactual;;"), encoding="utf-8"
            )
            linha = BaseSeguradoras.ler(pasta).linhas[0]
        oferta = oferta_da_linha(linha, "BTG Pactual")
        self.assertNotIn(KEY_MANDATO, oferta.extra)
        self.assertNotIn(KEY_GESTORA_BASE, oferta.extra)


class TestColetor(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.config = ConfigPrevidencia(data_dir=self._tmp.name)
        self.config.ensure_dirs()
        (self.config.base_dir / "base.csv").write_text(
            _csv(
                "36.886.292/0001-59;Fundo BTG;BTG Pactual;Gestora A;Mandato A",
                "47.564.734/0001-67;Fundo BTG 2;BTG Pactual;Gestora B;Mandato B",
                "37.355.605/0001-05;Fundo XP;XP Seguros;Gestora A;Mandato A",
            ),
            encoding="utf-8",
        )

    def _coletar(self, casa: str):
        coletor = construir_coletor(self.config, casa)
        with mock.patch.object(coletor.session, "get") as get:
            snapshot = coletor.collect()
        get.assert_not_called()  # a coleta e local: nenhuma requisicao
        return snapshot

    def test_cada_seguradora_recebe_os_fundos_dela(self):
        btg = self._coletar("btg")
        self.assertEqual(btg.status, SnapshotStatus.OK)
        self.assertEqual(sorted(f.name for f in btg.funds), ["Fundo BTG", "Fundo BTG 2"])
        self.assertEqual(len(self._coletar("xp").funds), 1)

    def test_a_planilha_conta_como_vitrine_da_seguradora(self):
        snapshot = self._coletar("btg")
        self.assertEqual(snapshot.strategy, CollectorStrategy.PLANILHA)
        self.assertEqual(snapshot.source_counts, {"planilha": 2})
        self.assertTrue(all(f.on_listing for f in snapshot.funds))
        self.assertTrue(all(f.sources == ["planilha"] for f in snapshot.funds))

    def test_seguradora_que_a_planilha_nao_traz_sai_indisponivel_com_o_motivo(self):
        snapshot = self._coletar("brasilprev")
        self.assertEqual(snapshot.status, SnapshotStatus.UNAVAILABLE)
        self.assertIn("não traz fundos da seguradora Brasilprev", snapshot.error)

    def test_sem_planilha_o_motivo_aponta_a_pasta_e_o_modelo(self):
        (self.config.base_dir / "base.csv").unlink()
        snapshot = self._coletar("xp")
        self.assertEqual(snapshot.status, SnapshotStatus.UNAVAILABLE)
        self.assertIn("data/previdencia/entrada", snapshot.error)
        self.assertIn("modelo.csv", snapshot.error)


class TestModelo(unittest.TestCase):
    def test_modelo_so_tem_o_cabecalho_e_a_planilha_o_le(self):
        with tempfile.TemporaryDirectory() as tmp:
            caminho = Path(tmp) / "modelo.csv"
            escrever_modelo(caminho)
            texto = caminho.read_text(encoding="utf-8-sig")
        self.assertEqual(texto.strip(), ";".join(CABECALHO_MODELO))
        self.assertTrue(texto.startswith("CNPJ do fundo;Nome do fundo;Seguradora;Gestora;"))

    def test_o_modelo_versionado_e_o_do_codigo(self):
        versionado = RAIZ / "data" / "previdencia" / "modelo.csv"
        self.assertEqual(
            versionado.read_text(encoding="utf-8-sig").strip(), ";".join(CABECALHO_MODELO)
        )

    def test_a_pasta_da_planilha_nao_vai_para_o_git(self):
        gitignore = (RAIZ / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("data/previdencia/entrada/", gitignore)

    def test_cabecalho_do_modelo_e_lido_pela_propria_leitura(self):
        # O modelo preenchido tal qual funciona: nao exige renomear coluna.
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            (pasta / "a.csv").write_text(
                ";".join(CABECALHO_MODELO)
                + "\n36.886.292/0001-59;Fundo;BTG Pactual;Gestora;Mandato\n",
                encoding="utf-8-sig",
            )
            self.assertEqual(len(BaseSeguradoras.ler(pasta).linhas), 1)


if __name__ == "__main__":
    unittest.main()
