"""A previdencia por mandato nas superficies: digest, assunto, planilha, deck e console.

O bloco vem pronto de `montar_mandatos` (testado a parte); aqui se trava o que
cada superficie desenha dele, com o cenario de `mandatos_apoio`:

- o digest troca "Oportunidade de grade e gaps" (CNPJ, que nao se aplica) pelos
  gaps por mandato, a mesma estrategia em outras seguradoras e a base;
- toda captacao leva o prazo, com as datas;
- o markdown e o HTML dizem os mesmos numeros;
- a planilha ganha as abas de mandatos e a conferencia da base;
- o monitor de fundos nao muda: sem `RunReport.mandatos`, nada disto aparece.

Rode com: python -m unittest discover -s tests -v
"""
from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

from shelf_monitor.config import Config
from shelf_monitor.previdencia.config import CASAS_EXTRAS, ROTULOS_PROPRIOS, ConfigPrevidencia
from shelf_monitor.previdencia.mandatos import montar_mandatos
from shelf_monitor.report.digest import render_html, render_markdown
from shelf_monitor.report.mailer import build_subject
from shelf_monitor.report.mandatos import (
    html_mandatos,
    md_mandatos,
    numeros_dos_gaps,
    prazos,
    print_conferencia,
    print_mandatos,
)
from shelf_monitor.report.shared import rotulos_sobrepostos
from tests.mandatos_apoio import MM, cenario, fluxo, oferta

PREVIDENCIA = dict(ConfigPrevidencia.blocos_suprimidos)


def _bloco(**kw) -> dict:
    with rotulos_sobrepostos(ROTULOS_PROPRIOS, CASAS_EXTRAS):
        return montar_mandatos(cenario(**kw))


def _relatorio(**kw):
    """O relatorio do digest: os snapshots da planilha, o bloco e os blocos suprimidos."""
    report = cenario(**kw)
    with rotulos_sobrepostos(ROTULOS_PROPRIOS, CASAS_EXTRAS):
        report.mandatos = montar_mandatos(report)
    # O bloco de captacao de fundos ja foi lido para os mandatos; o digest nao o
    # desenha neste teste (so os mandatos).
    report.retail_flow = None
    report.suprimidos = dict(PREVIDENCIA)
    return report


def _texto(html: str) -> str:
    import html as h

    return h.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)))


class TestNumerosEPrazos(unittest.TestCase):
    def test_numeros_em_destaque_concordam_com_o_bloco(self):
        numeros = {rotulo: valor for valor, rotulo, *_ in numeros_dos_gaps(_bloco())}
        self.assertEqual(numeros["mandato para trazer, captando e acelerando"], "1")
        self.assertEqual(numeros["mandatos que a XP Seguros não tem"], "4")
        self.assertEqual(numeros["captação deles na semana"], "+15,0 MM")
        self.assertEqual(numeros["captação deles em 3 meses"], "+20,0 MM")
        self.assertEqual(numeros["produto do concorrente, fora da conta"], "1")

    def test_sem_informe_so_os_numeros_de_presenca(self):
        rotulos = [r for _, r, *_ in numeros_dos_gaps(_bloco(com_fluxo=False))]
        self.assertEqual(rotulos, ["mandatos que a XP Seguros não tem",
                                   "produto do concorrente, fora da conta"])

    def test_prazos_dizem_a_semana_e_os_3_meses_com_as_datas(self):
        semana, tres_meses = prazos(_bloco())
        self.assertEqual(semana, "semana de 23/11/2026 a 27/11/2026 (5 dias completos)")
        self.assertEqual(
            tres_meses,
            "3 meses, de 01/09/2026 a 27/11/2026 (competências set/2026, out/2026, nov/2026)",
        )

    def test_sem_semana_completa_so_o_prazo_de_3_meses(self):
        self.assertEqual(len(prazos(_bloco(com_semana=False))), 1)


class TestMarkdown(unittest.TestCase):
    def setUp(self):
        self.texto = "\n".join(md_mandatos(_bloco()))

    def test_as_duas_secoes(self):
        for titulo in ("## Gaps por mandato", "## Mesma estratégia, outras seguradoras"):
            self.assertIn(titulo, self.texto)
        # A qualidade da planilha de entrada nao e assunto do digest.
        self.assertNotIn("## Base de seguradoras", self.texto)

    def test_a_lista_traz_o_gap_que_capta_e_acelera_e_nao_o_que_so_capta(self):
        gaps = self.texto[self.texto.index("## Gaps por mandato"):self.texto.index("## Mesma estratégia")]
        self.assertIn("Gap Estrategia (Alfa Capital)", gaps)
        self.assertIn("inclusão operacional", gaps)
        self.assertIn("+15,0 MM (acelerando)", gaps)
        self.assertNotIn("Gap Gestora", gaps)
        # O produto do concorrente nao e transferivel: nem na lista.
        self.assertNotIn("Produto do Itau", gaps)

    def test_a_xp_capta_menos_com_a_diferenca_e_a_seguradora(self):
        comuns = self.texto[self.texto.index("## Mesma estratégia"):]
        self.assertIn("**Onde a XP Seguros capta menos**", comuns)
        self.assertIn("Comum Menos", comuns)
        self.assertIn("-5,00% do PL, -5,0 MM", comuns)
        self.assertIn("BTG Pactual: +4,00% do PL, +4,0 MM", comuns)
        self.assertIn("-9,00pp contra BTG Pactual", comuns)
        self.assertIn("**Onde a XP Seguros capta mais**", comuns)

    def test_quadro_por_seguradora_soma_as_leituras(self):
        linha = next(l for l in self.texto.splitlines() if l.startswith("| BTG Pactual |"))
        celulas = [c.strip() for c in linha.strip("|").split("|")]
        # Seguradora | em comum | XP mais | em linha | XP menos | sem base | saldo
        self.assertEqual(celulas[1:6], ["4", "1", "1", "1", "1"])
        self.assertEqual(celulas[6], "-1,2 MM")

    def test_todo_prazo_vem_com_as_datas(self):
        self.assertIn("semana de 23/11/2026 a 27/11/2026", self.texto)
        self.assertIn("3 meses, de 01/09/2026 a 27/11/2026", self.texto)

    def test_a_secao_nao_promete_o_que_o_bloco_nao_tem(self):
        sem_informe = "\n".join(md_mandatos(_bloco(com_fluxo=False)))
        self.assertIn("Sem o informe diário", sem_informe)
        self.assertNotIn("captando e acelerando", sem_informe)

    def test_bloco_indisponivel_diz_o_motivo(self):
        texto = "\n".join(md_mandatos({"available": False, "reason": "planilha sem a XP"}))
        self.assertIn("Análise suprimida nesta execução: planilha sem a XP.", texto)

    def test_sem_bloco_nada_e_escrito(self):
        self.assertEqual(md_mandatos(None), [])

    def test_gestora_aparece_junto_do_mandato_e_so_um_mandato_ganha_o_singular(self):
        bloco = _bloco()
        bloco["funil"]["captando"] = 1
        lista = [g for g in bloco["gaps"] if g["na_lista"]][:1]
        bloco["gaps"] = lista
        self.assertIn("**O primeiro**", "\n".join(md_mandatos(bloco)))


class TestHtml(unittest.TestCase):
    def test_o_html_diz_os_mesmos_numeros_do_markdown(self):
        bloco = _bloco()
        html = _texto(html_mandatos(bloco))
        md = "\n".join(md_mandatos(bloco))
        for numero in ("+15,0 MM", "-9,00pp contra BTG Pactual", "Gap Estrategia", "Comum Menos"):
            self.assertIn(numero, html)
            self.assertIn(numero, md)

    def test_html_traz_o_prazo_no_como_ler(self):
        html = html_mandatos(_bloco())
        self.assertIn("<details", html)
        self.assertIn("3 meses, de 01/09/2026 a 27/11/2026", _texto(html))

    def test_html_escapa_o_que_vem_da_planilha(self):
        report = cenario()
        # O mandato em comum que a XP capta mais: aparece na tabela do digest.
        for snap in report.snapshots[:3]:
            snap.funds[0].extra["mandato_prev"] = "Comum <b>Mais</b>"
        with rotulos_sobrepostos(ROTULOS_PROPRIOS, CASAS_EXTRAS):
            html = html_mandatos(montar_mandatos(report))
        self.assertNotIn("<b>Mais</b>", html)
        self.assertIn("&lt;b&gt;Mais&lt;/b&gt;", html)

    def test_bloco_indisponivel_e_sem_bloco(self):
        self.assertIn("Análise suprimida", html_mandatos({"available": False, "reason": "x"}))
        self.assertEqual(html_mandatos(None), "")


class TestConferenciaNaBase(unittest.TestCase):
    """A qualidade da planilha de entrada fica fora do digest e dentro do console."""

    def _bloco_com_conferencia(self) -> dict:
        bloco = _bloco()
        bloco["conferencia"] = {
            "itens": [], "a_revisar": 3, "informativos": 1, "base_lida": True,
            "resumo": [
                {"tipo": "sem_mandato", "gravidade": "revisar",
                 "rotulo": "fundo sem Mandato Mãe Prev.", "contagem": 3,
                 "exemplos": [{"nome": "Fundo X", "origem": "base.xlsx, linha 7"}]},
                {"tipo": "nome_truncado", "gravidade": "informativo",
                 "rotulo": "nome cortado na planilha", "contagem": 1,
                 "exemplos": [{"nome": "Fundo Y", "origem": "base.xlsx, linha 9"}]},
            ],
        }
        bloco["base"] = {
            "total": 16, "mandatos": 10, "data_referencia": "2026-11-30",
            "por_seguradora": {"xp": 5, "btg": 7, "itau": 4, "brasilprev": 0, "bradesco": 0},
        }
        bloco["avisos"] = [
            "Itaú 2 sem Mandato Mãe Prev. na planilha: ficam fora da comparação",
            "3 veículos sem informe diário na CVM (ficam fora das somas de captação do mandato)",
        ]
        return bloco

    # Tudo o que a conferencia e os avisos de cobertura dizem da planilha de entrada.
    _QUALIDADE = (
        "a revisar", "informativo", "O que revisar", "Planilha de seguradoras de",
        "16 fundos em 10 mandatos", "fundo sem Mandato Mãe Prev.", "Fundo X", "linha 7",
        "nome cortado", "sem Mandato Mãe Prev. na planilha", "ficam fora da comparação",
        "veículos sem informe diário", "Conferência da base",
    )

    def test_o_markdown_do_digest_nao_traz_a_qualidade_da_planilha(self):
        texto = "\n".join(md_mandatos(self._bloco_com_conferencia()))
        for trecho in self._QUALIDADE:
            with self.subTest(trecho=trecho):
                self.assertNotIn(trecho, texto)
        self.assertNotIn("## Base de seguradoras", texto)

    def test_o_html_do_e_mail_nao_traz_a_qualidade_da_planilha(self):
        html = _texto(html_mandatos(self._bloco_com_conferencia()))
        for trecho in self._QUALIDADE:
            with self.subTest(trecho=trecho):
                self.assertNotIn(trecho, html)
        self.assertNotIn("Base de seguradoras", html)

    def test_o_digest_inteiro_nao_traz_a_qualidade_da_planilha(self):
        report = _relatorio()
        report.mandatos = self._bloco_com_conferencia()
        with tempfile.TemporaryDirectory() as pasta, rotulos_sobrepostos(
            ROTULOS_PROPRIOS, CASAS_EXTRAS
        ):
            config = ConfigPrevidencia(data_dir=pasta)
            md = render_markdown(report, config)
            html = _texto(render_html(report, config))
        for trecho in self._QUALIDADE:
            with self.subTest(trecho=trecho):
                self.assertNotIn(trecho, md)
                self.assertNotIn(trecho, html)

    def test_a_qualidade_segue_no_bloco_para_o_painel_e_a_planilha_de_saida(self):
        bloco = self._bloco_com_conferencia()
        md_mandatos(bloco)
        self.assertEqual(bloco["conferencia"]["a_revisar"], 3)
        self.assertEqual(len(bloco["avisos"]), 2)

    def test_sem_o_informe_o_digest_avisa_que_a_captacao_nao_foi_calculada(self):
        bloco = _bloco(com_fluxo=False)
        md = "\n".join(md_mandatos(bloco))
        html = _texto(html_mandatos(bloco))
        for texto in (md, html):
            self.assertIn("Sem o informe diário da CVM nesta execução: a captação não foi calculada", texto)
        # Com o informe, o aviso nao aparece.
        self.assertNotIn("a captação não foi calculada", "\n".join(md_mandatos(_bloco())))

    def test_console_da_conferencia_lista_cada_item_com_a_linha(self):
        import contextlib
        import io

        conferencia = {
            "a_revisar": 1, "informativos": 0, "base_lida": True,
            "resumo": [{"tipo": "sem_mandato", "gravidade": "revisar",
                        "rotulo": "fundo sem Mandato Mãe Prev.", "contagem": 1, "exemplos": []}],
            "itens": [{"tipo": "sem_mandato", "gravidade": "revisar", "nome": "Fundo X",
                       "mandato": None, "origem": "base.xlsx, linha 7",
                       "detalhe": "a coluna Mandato Mãe Prev. está vazia"}],
        }
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            print_conferencia(conferencia)
        self.assertIn("base.xlsx, linha 7", saida.getvalue())
        self.assertIn("Fundo X", saida.getvalue())

    def test_console_dos_mandatos_nao_quebra_sem_bloco_nem_indisponivel(self):
        import contextlib
        import io

        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            print_mandatos(None)
            print_mandatos({"available": False, "reason": "sem planilha"})
            print_mandatos(_bloco())
        self.assertIn("sem planilha", saida.getvalue())
        self.assertIn("Mandatos", saida.getvalue())


class TestDigest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.config = ConfigPrevidencia(data_dir=self._tmp.name)
        self.report = _relatorio()

    def test_o_digest_da_previdencia_troca_a_oportunidade_pelos_mandatos(self):
        with rotulos_sobrepostos(ROTULOS_PROPRIOS, CASAS_EXTRAS):
            md = render_markdown(self.report, self.config)
        self.assertIn("## Gaps por mandato", md)
        self.assertNotIn("Oportunidade de grade e gaps", md)
        self.assertNotIn("Não se aplica a este monitor", md)
        # A secao de entradas e saidas fala da base de seguradoras, nao de vitrines de site.
        self.assertIn("## Base de seguradoras: entradas e saídas", md)

    def test_o_html_do_e_mail_tem_as_mesmas_secoes(self):
        with rotulos_sobrepostos(ROTULOS_PROPRIOS, CASAS_EXTRAS):
            html = _texto(render_html(self.report, self.config))
        for titulo in ("Gaps por mandato", "Mesma estratégia, outras seguradoras",
                       "Base de seguradoras: entradas e saídas"):
            self.assertIn(titulo, html)
        self.assertNotIn("Oportunidade de grade e gaps", html)

    def test_as_cinco_seguradoras_entram_no_cabecalho_do_digest(self):
        with rotulos_sobrepostos(ROTULOS_PROPRIOS, CASAS_EXTRAS):
            md = render_markdown(self.report, self.config)
        cabecalho = next(l for l in md.splitlines() if l.startswith("Previdência privada"))
        for casa in ("BTG Pactual", "Itaú", "Brasilprev", "Bradesco"):
            self.assertIn(casa, cabecalho)

    def test_monitor_de_fundos_nao_muda_sem_o_bloco_de_mandatos(self):
        self.report.mandatos = None
        self.report.suprimidos = {}
        md = render_markdown(self.report, Config(data_dir=self._tmp.name))
        self.assertIn("Oportunidade de grade e gaps", md)
        self.assertNotIn("Gaps por mandato", md)
        self.assertIn("## Vitrines: entradas e saídas", md)

    def test_assunto_do_e_mail_abre_com_os_mandatos_que_captam(self):
        with rotulos_sobrepostos(ROTULOS_PROPRIOS, CASAS_EXTRAS):
            assunto = build_subject(self.report, self.config.rotulo_assunto, self.config)
        self.assertIn("1 mandato para trazer (+15,0 MM na semana)", assunto)
        self.assertTrue(assunto.startswith("[Monitor de previdência]"))

    def test_assunto_sem_mandato_captando_nao_inventa_o_destaque(self):
        self.report.mandatos = None
        with rotulos_sobrepostos(ROTULOS_PROPRIOS, CASAS_EXTRAS):
            assunto = build_subject(self.report, self.config.rotulo_assunto, self.config)
        self.assertNotIn("mandato", assunto)


class TestPlanilhaDeSaida(unittest.TestCase):
    def setUp(self):
        from openpyxl import load_workbook

        from shelf_monitor.report.spreadsheet import render_spreadsheet

        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.config = ConfigPrevidencia(data_dir=self._tmp.name)
        report = _relatorio()
        report.mandatos["conferencia"] = {
            "itens": [{
                "tipo": "sem_mandato", "gravidade": "revisar", "seguradora": "BTG Pactual",
                "cnpj": "36886292000159", "nome": "Fundo X", "mandato": None,
                "origem": "base.xlsx, linha 7", "detalhe": "a coluna Mandato Mãe Prev. está vazia",
            }],
            "resumo": [{"tipo": "sem_mandato", "gravidade": "revisar",
                        "rotulo": "fundo sem Mandato Mãe Prev.", "contagem": 1, "exemplos": []}],
            "a_revisar": 1, "informativos": 0, "base_lida": True,
        }
        self.report = report
        with rotulos_sobrepostos(ROTULOS_PROPRIOS, CASAS_EXTRAS):
            caminho = render_spreadsheet(
                self.config, report.snapshots, generated_at=report.generated_at,
                suprimidos=report.suprimidos, mandatos=report.mandatos,
            )
        self.livro = load_workbook(caminho)

    def _linhas(self, aba: str) -> list[tuple]:
        return list(self.livro[aba].iter_rows(values_only=True))

    def test_as_abas_de_mandato_entram_e_a_de_gaps_por_cnpj_nao(self):
        for aba in ("Mandatos", "Gaps por mandato", "Mesma estratégia",
                    "Veículos por mandato", "Conferência da base"):
            self.assertIn(aba, self.livro.sheetnames)
        self.assertNotIn("Gaps XP", self.livro.sheetnames)

    def test_aba_mandatos_tem_uma_linha_por_mandato_e_seguradora(self):
        linhas = self._linhas("Mandatos")
        cabecalho, dados = linhas[0], [l for l in linhas[1:] if l[0] and l[5]]
        # 10 mandatos; 4 em comum com 2 ou 3 casas (XP+BTG, e a Comum Mais com Itau), etc.
        self.assertEqual(len(dados), 5 + 7 + 4)
        self.assertEqual(cabecalho[0], "Mandato Mãe Prev.")
        comum_mais_xp = next(l for l in dados if l[0] == "Comum Mais" and l[5] == "XP Seguros")
        coluna = cabecalho.index("Captação em 3 meses (R$)")
        self.assertEqual(comum_mais_xp[coluna], 10_000_000)

    def test_aba_de_gaps_ordena_por_esforco_e_captacao(self):
        mandatos = [l[0] for l in self._linhas("Gaps por mandato")[1:6]]
        self.assertEqual(
            mandatos, ["Gap Estrategia", "Aberto", "Gap Gestora", "Sem Gestora", "Produto do Itau"]
        )

    def test_mesma_estrategia_tem_uma_coluna_de_pct_por_seguradora(self):
        linhas = self._linhas("Mesma estratégia")
        cabecalho = linhas[0]
        for casa in ("XP Seguros", "BTG Pactual", "Itaú"):
            self.assertIn(f"{casa}: captação / PL de início (%)", cabecalho)
        primeira = linhas[1]
        self.assertEqual(primeira[0], "Comum Menos")
        self.assertEqual(primeira[2], "XP capta menos")
        self.assertEqual(primeira[cabecalho.index("Maior diferença da XP (pp)")], -9.0)
        self.assertEqual(primeira[cabecalho.index("Contra")], "BTG Pactual")

    def test_veiculos_por_mandato_um_veiculo_por_linha(self):
        linhas = [l for l in self._linhas("Veículos por mandato")[1:] if l[2]]
        self.assertEqual(len(linhas), 16)

    def test_conferencia_da_base_traz_a_linha_de_origem(self):
        linhas = self._linhas("Conferência da base")
        self.assertEqual(linhas[1][0], "revisar")
        self.assertEqual(linhas[1][1], "fundo sem Mandato Mãe Prev.")
        self.assertEqual(linhas[1][6], "base.xlsx, linha 7")
        self.assertEqual(linhas[1][5], "36.886.292/0001-59")

    def test_o_prazo_vem_na_nota_da_aba(self):
        notas = [c for l in self._linhas("Mesma estratégia") for c in l if isinstance(c, str)]
        self.assertTrue(any("3 meses, de 01/09/2026 a 27/11/2026" in n for n in notas))

    def test_bloco_indisponivel_vira_uma_aba_com_o_motivo(self):
        from openpyxl import load_workbook

        from shelf_monitor.report.spreadsheet import render_spreadsheet

        with rotulos_sobrepostos(ROTULOS_PROPRIOS, CASAS_EXTRAS):
            caminho = render_spreadsheet(
                self.config, self.report.snapshots, generated_at=self.report.generated_at,
                suprimidos=self.report.suprimidos,
                mandatos={"available": False, "reason": "planilha sem a XP"},
                path=Path(self._tmp.name) / "indisponivel.xlsx",
            )
        aba = load_workbook(caminho)["Mandatos"]
        self.assertIn("planilha sem a XP", aba["A1"].value)


class TestDeck(unittest.TestCase):
    def _textos(self, prs) -> list[str]:
        saida = []
        for slide in prs.slides:
            partes = []
            for forma in slide.shapes:
                if forma.has_text_frame:
                    partes.append(forma.text_frame.text)
                if getattr(forma, "has_table", False) and forma.has_table:
                    for linha in forma.table.rows:
                        partes.extend(c.text for c in linha.cells)
            saida.append(" | ".join(partes))
        return saida

    def test_dois_slides_afirmam_o_que_o_bloco_diz(self):
        from pptx import Presentation

        from shelf_monitor.report.deck import _mandatos_comuns, _mandatos_gaps

        prs = Presentation()
        bloco = _bloco()
        with rotulos_sobrepostos(ROTULOS_PROPRIOS, CASAS_EXTRAS):
            _mandatos_gaps(prs, bloco)
            _mandatos_comuns(prs, bloco)
        gaps, comuns = self._textos(prs)
        self.assertIn("4 mandatos que a XP Seguros não tem e outras seguradoras têm", gaps)
        self.assertIn("Gap Estrategia", gaps)
        self.assertIn("3 meses, de 01/09/2026 a 27/11/2026", gaps)
        self.assertIn("a XP Seguros capta menos em 1 de 4 mandatos em comum", comuns)
        self.assertIn("Comum Menos", comuns)

    def test_sem_mandato_em_comum_nao_ha_slide_de_comparacao(self):
        from pptx import Presentation

        from shelf_monitor.report.deck import _mandatos_comuns

        prs = Presentation()
        bloco = _bloco()
        bloco["comparacao"] = []
        _mandatos_comuns(prs, bloco)
        self.assertEqual(len(prs.slides), 0)

    def test_deck_inteiro_leva_os_dois_slides_so_com_o_bloco(self):
        from pptx import Presentation

        from shelf_monitor.report.deck import render_deck

        with tempfile.TemporaryDirectory() as tmp:
            config = ConfigPrevidencia(data_dir=tmp)
            report = _relatorio()
            with rotulos_sobrepostos(ROTULOS_PROPRIOS, CASAS_EXTRAS):
                com = Presentation(str(render_deck(config, report)))
                report.mandatos = None
                sem = Presentation(str(render_deck(config, report)))
        self.assertEqual(len(com.slides), len(sem.slides) + 2)


def _com_mandato_pequeno() -> tuple:
    """O cenario mais um mandato em comum com XP e BTG a 8 pp, sobre so R$ 10 MM de PL.

    A diferenca em pp passa da faixa, mas em reais e R$ 0,8 MM: o piso a segura.
    """
    report = cenario()
    report.snapshots[0].funds.append(oferta("xp", 7, "Pequeno"))
    report.snapshots[1].funds.append(oferta("btg", 8, "Pequeno"))
    report.retail_flow["_fluxos"] += [
        fluxo("xp", 7, 1.0, pl_inicio=10 * MM, semana_mm=1.0),
        fluxo("btg", 8, 0.2, pl_inicio=10 * MM, semana_mm=1.0),
    ]
    with rotulos_sobrepostos(ROTULOS_PROPRIOS, CASAS_EXTRAS):
        return report, montar_mandatos(report)


class TestLimiteNominalNasSuperficies(unittest.TestCase):
    """O piso em reais da diferenca de captacao: dito, e com o numero ao lado."""

    def setUp(self):
        self.report, self.bloco = _com_mandato_pequeno()

    def test_o_digest_diz_o_piso_e_quantas_comparacoes_ele_segurou(self):
        texto = "\n".join(md_mandatos(self.bloco))
        self.assertIn("Piso em reais", texto)
        self.assertIn("passa de R$ 5 MM nos 3 meses", texto)
        self.assertIn("1 comparação ficou em linha por causa do piso.", texto)

    def test_sem_comparacao_segurada_a_contagem_nao_aparece(self):
        texto = "\n".join(md_mandatos(_bloco()))
        self.assertIn("Piso em reais", texto)
        self.assertNotIn("por causa do piso", texto)

    def test_a_diferenca_vem_em_pp_e_em_reais_sobre_a_base_da_xp(self):
        texto = "\n".join(md_mandatos(_bloco()))
        self.assertIn("-9,00pp contra BTG Pactual, -9,0 MM na base da XP", texto)

    def test_o_html_do_e_mail_diz_o_mesmo(self):
        html = _texto(html_mandatos(self.bloco))
        self.assertIn("passa de R$ 5 MM nos 3 meses", html)
        self.assertIn("1 comparação ficou em linha por causa do piso.", html)
        self.assertIn("-9,00pp contra BTG Pactual, -9,0 MM na base da XP", html)

    def test_o_mandato_segurado_nao_entra_nas_listas_de_mais_e_menos(self):
        texto = "\n".join(md_mandatos(self.bloco))
        self.assertNotIn("Pequeno", texto)

    def test_o_painel_rotula_o_em_linha_que_o_piso_segurou(self):
        from shelf_monitor.previdencia.dashboard import _kpi_comparacao, _painel_comparacao

        painel = _painel_comparacao({"comparacao": "resumo"}, self.bloco)
        self.assertIn("em linha (abaixo do piso em R$)", painel)
        self.assertIn("Piso em reais", painel)
        self.assertIn("com diferença acima de R$ 5 MM sobre a base dela", _kpi_comparacao(self.bloco))

    def test_a_planilha_traz_a_diferenca_em_reais_e_o_rotulo_do_piso(self):
        from openpyxl import load_workbook

        from shelf_monitor.report.spreadsheet import render_spreadsheet

        with tempfile.TemporaryDirectory() as pasta:
            with rotulos_sobrepostos(ROTULOS_PROPRIOS, CASAS_EXTRAS):
                caminho = render_spreadsheet(
                    ConfigPrevidencia(data_dir=pasta), self.report.snapshots,
                    generated_at=self.report.generated_at, suprimidos=dict(PREVIDENCIA),
                    mandatos=self.bloco, path=Path(pasta) / "piso.xlsx",
                )
            livro = load_workbook(caminho)
        mandatos = list(livro["Mandatos"].iter_rows(values_only=True))
        cab = mandatos[0]
        coluna_reais = cab.index("Diferença na base da XP (R$)")
        coluna_leitura = cab.index("Leitura contra a XP")
        pequeno = next(l for l in mandatos[1:] if l[0] == "Pequeno" and l[5] == "BTG Pactual")
        self.assertEqual(pequeno[coluna_reais], 800_000)
        self.assertEqual(pequeno[coluna_leitura], "em linha (abaixo do piso em R$)")
        menos = next(l for l in mandatos[1:] if l[0] == "Comum Menos" and l[5] == "BTG Pactual")
        self.assertEqual(menos[coluna_reais], -9_000_000)
        self.assertEqual(menos[coluna_leitura], "XP capta menos")

        comuns = list(livro["Mesma estratégia"].iter_rows(values_only=True))
        cab = comuns[0]
        primeira = comuns[1]
        self.assertEqual(primeira[0], "Comum Menos")
        self.assertEqual(primeira[cab.index("Na base da XP (R$)")], -9_000_000)
        linha = next(l for l in comuns[1:] if l[0] == "Pequeno")
        self.assertEqual(linha[2], "em linha (abaixo do piso em R$)")
        notas = [c for l in comuns for c in l if isinstance(c, str)]
        self.assertTrue(any("Piso em reais" in n and "R$ 5 MM" in n for n in notas))

    def test_o_slide_diz_o_piso_e_a_diferenca_em_reais(self):
        from pptx import Presentation

        from shelf_monitor.report.deck import _mandatos_comuns

        prs = Presentation()
        with rotulos_sobrepostos(ROTULOS_PROPRIOS, CASAS_EXTRAS):
            _mandatos_comuns(prs, self.bloco)
        partes = []
        for forma in prs.slides[0].shapes:
            if getattr(forma, "has_table", False) and forma.has_table:
                for linha in forma.table.rows:
                    partes.extend(c.text for c in linha.cells)
        texto = " | ".join(partes)
        self.assertIn("Diferença (piso R$ 5 MM)", texto)
        self.assertIn("-9,00pp, -9,0 MM (BTG Pactual)", texto)

    def test_bloco_sem_o_piso_nao_inventa_o_texto(self):
        bloco = _bloco()
        del bloco["limite_nominal_3m"]
        texto = "\n".join(md_mandatos(bloco))
        self.assertNotIn("Piso em reais", texto)
        self.assertNotIn("abaixo do piso", texto)


class TestFormaDosDados(unittest.TestCase):
    def test_o_bloco_cabe_em_json_sem_os_objetos_privados(self):
        import json

        bloco = _bloco()
        json.dumps(bloco)  # nenhum FundFlow, SemanaDoFundo ou ShelfSnapshot vazou


if __name__ == "__main__":
    unittest.main()
