"""A previdencia por mandato: gaps, captacao na mesma estrategia e conferencia da base.

O gap por CNPJ nao serve em previdencia (cada seguradora tem o proprio veiculo),
e o que identifica a estrategia e o Mandato Mae da planilha. Estes testes travam,
com o cenario de `mandatos_apoio` (cinco seguradoras, dez mandatos):

- o veredito de cada mandato contra a XP Seguros, e o funil que fecha;
- o produto do concorrente so quando a gestora e do grupo de TODAS as seguradoras
  que o oferecem - com uma de fora, o mandato e arquitetura aberta;
- a captacao somada nos veiculos de cada seguradora, em % do PL de inicio, sem o
  movimento estrutural, e a leitura (mais, menos, em linha, sem base);
- a lista do digest: o gap que capta, acelera e passa de R$ 10 MM na semana;
- a conferencia da base, linha a linha.

Rode com: python -m unittest discover -s tests -v
"""
from __future__ import annotations

import unittest
from dataclasses import replace

from shelf_monitor.enrich import KEY_MATCH, KEY_SITUACAO
from shelf_monitor.models import SnapshotStatus
from shelf_monitor.previdencia.base import BaseSeguradoras, LinhaDaBase
from shelf_monitor.previdencia.conferencia import (
    conferir_base,
    nomes_que_sugerem_outro_mandato,
)
from shelf_monitor.previdencia.config import CASAS_EXTRAS, ROTULOS_PROPRIOS
from shelf_monitor.previdencia.mandatos import (
    CAPTA_MAIS,
    CAPTA_MENOS,
    EM_COMUM,
    EM_LINHA,
    EXCLUSIVO_XP,
    FAIXA_EM_LINHA_PP,
    GAP_ESTRATEGIA,
    GAP_GESTORA,
    GAP_SEM_GESTORA,
    PRODUTO_DO_CONCORRENTE,
    SEM_BASE,
    montar_mandatos,
)
from shelf_monitor.report.aggregate import (
    ESFORCO_ABRIR_GESTORA,
    ESFORCO_INDEFINIDO,
    ESFORCO_NAO_TRANSFERIVEL,
    ESFORCO_OPERACIONAL,
)
from shelf_monitor.report.shared import rotulos_sobrepostos
from tests.mandatos_apoio import MM, cenario, cnpj, fluxo, oferta


def _montar(report=None, **kw) -> dict:
    with rotulos_sobrepostos(ROTULOS_PROPRIOS, CASAS_EXTRAS):
        return montar_mandatos(report or cenario(**kw))


def _por_mandato(bloco: dict) -> dict[str, dict]:
    return {m["mandato"]: m for m in bloco["mandatos"]}


class TestVeredito(unittest.TestCase):
    def setUp(self):
        self.bloco = _montar()
        self.m = _por_mandato(self.bloco)

    def test_cada_mandato_contra_a_xp_seguros(self):
        esperado = {
            "Comum Mais": EM_COMUM, "Comum Menos": EM_COMUM, "Em Linha": EM_COMUM,
            "Sem Base": EM_COMUM, "Exclusivo XP": EXCLUSIVO_XP,
            "Gap Estrategia": GAP_ESTRATEGIA, "Gap Gestora": GAP_GESTORA,
            "Produto do Itau": PRODUTO_DO_CONCORRENTE, "Aberto": GAP_GESTORA,
            "Sem Gestora": GAP_SEM_GESTORA,
        }
        self.assertEqual({k: m["veredito"] for k, m in self.m.items()}, esperado)

    def test_o_funil_fecha(self):
        funil = self.bloco["funil"]
        self.assertEqual(funil["mandatos"], 10)
        self.assertEqual(funil["em_comum"] + funil["exclusivos"] + funil["gaps"], funil["mandatos"])
        self.assertEqual(funil["gaps"], funil["para_trazer"] + funil["produto_do_concorrente"])
        self.assertEqual(
            (funil["em_comum"], funil["exclusivos"], funil["gaps"]), (4, 1, 5)
        )
        self.assertEqual((funil["para_trazer"], funil["produto_do_concorrente"]), (4, 1))

    def test_esforco_de_cada_gap(self):
        self.assertEqual(self.m["Gap Estrategia"]["esforco"], ESFORCO_OPERACIONAL)
        self.assertEqual(self.m["Gap Gestora"]["esforco"], ESFORCO_ABRIR_GESTORA)
        self.assertEqual(self.m["Sem Gestora"]["esforco"], ESFORCO_INDEFINIDO)
        self.assertEqual(self.m["Produto do Itau"]["esforco"], ESFORCO_NAO_TRANSFERIVEL)
        self.assertIsNone(self.m["Comum Mais"]["esforco"])

    def test_gestora_que_a_xp_ja_tem_e_gap_de_estrategia_e_a_que_nao_tem_e_de_gestora(self):
        # "Alfa Capital" esta em cinco mandatos da XP; "Gama Gestao" em nenhum.
        self.assertEqual(self.m["Gap Estrategia"]["gestora"], "Alfa Capital")
        self.assertEqual(self.m["Gap Gestora"]["gestora"], "Gama Gestão")

    def test_produto_do_concorrente_so_quando_todas_as_que_o_oferecem_sao_do_grupo(self):
        # So o Itau oferece "Produto do Itau", e a gestora e a do Itau.
        self.assertEqual(self.m["Produto do Itau"]["veredito"], PRODUTO_DO_CONCORRENTE)
        # "Aberto": a gestora e do Itau, mas o BTG (terceiro) tambem o distribui -
        # a XP tambem pode: e gap de verdade, e nao produto do concorrente.
        self.assertEqual(self.m["Aberto"]["seguradoras"], ["btg", "itau"])
        self.assertEqual(self.m["Aberto"]["veredito"], GAP_GESTORA)

    def test_o_produto_do_concorrente_fica_fora_do_para_trazer(self):
        para_trazer = {g["mandato"] for g in self.bloco["gaps"] if g["esforco"] != ESFORCO_NAO_TRANSFERIVEL}
        self.assertNotIn("Produto do Itau", para_trazer)
        self.assertEqual(len(para_trazer), self.bloco["funil"]["para_trazer"])

    def test_gestora_do_mandato_e_a_mais_declarada(self):
        report = cenario()
        report.snapshots[1].funds.append(oferta("btg", 8, "Comum Mais", "Outra Gestora"))
        report.snapshots[2].funds.append(oferta("itau", 8, "Comum Mais", "Alfa Capital"))
        m = _por_mandato(_montar(report))["Comum Mais"]
        self.assertEqual(m["gestora"], "Alfa Capital")
        self.assertEqual(m["gestoras"], ["Alfa Capital", "Outra Gestora"])

    def test_seguradora_sem_fundos_na_planilha_e_listada_com_o_motivo(self):
        excluidas = {e["platform_id"]: e for e in self.bloco["excluded"]}
        self.assertIn("brasilprev", excluidas)
        self.assertIn("não traz fundos da seguradora Brasilprev", excluidas["brasilprev"]["reason"])
        self.assertNotIn("brasilprev", {c["platform_id"] for c in self.bloco["casas"]})

    def test_sem_a_xp_seguros_na_planilha_o_bloco_diz_o_motivo(self):
        report = cenario()
        report.snapshots[0] = replace(
            report.snapshots[0], funds=[], status=SnapshotStatus.UNAVAILABLE,
            error="a planilha de seguradoras não traz fundos da seguradora XP Seguros",
        )
        bloco = _montar(report)
        self.assertFalse(bloco["available"])
        self.assertIn("não traz fundos da seguradora XP Seguros", bloco["reason"])

    def test_mandato_com_a_chave_igual_em_caixa_e_acento_diferentes_e_o_mesmo(self):
        report = cenario()
        report.snapshots[1].funds[0].extra["mandato_prev"] = "COMUM  MAIS"
        m = _por_mandato(_montar(report))
        self.assertEqual(m["Comum Mais"]["n_seguradoras"], 3)

    def test_fundo_sem_mandato_fica_fora_da_comparacao_e_e_avisado(self):
        report = cenario()
        report.snapshots[1].funds.append(oferta("btg", 9, None, "Alfa Capital"))
        bloco = _montar(report)
        self.assertEqual(bloco["funil"]["mandatos"], 10)
        self.assertTrue(any("sem Mandato Mãe Prev." in a for a in bloco["avisos"]))
        btg = next(c for c in bloco["casas"] if c["platform_id"] == "btg")
        self.assertEqual(btg["sem_mandato"], 1)


class TestCaptacao(unittest.TestCase):
    def setUp(self):
        self.bloco = _montar()
        self.m = _por_mandato(self.bloco)

    def test_captacao_em_pct_do_pl_de_inicio_por_seguradora(self):
        mais = self.m["Comum Mais"]["casas"]
        self.assertEqual(mais["xp"]["pct_pl"], 10.0)
        self.assertEqual(mais["btg"]["pct_pl"], 2.0)
        self.assertEqual(mais["itau"]["pct_pl"], 3.0)
        self.assertEqual(mais["xp"]["captacao_3m"], 10 * MM)
        self.assertEqual(mais["xp"]["captacao_semana"], 5 * MM)

    def test_leitura_da_xp_contra_a_mediana_das_outras(self):
        leitura = {k: m["leitura"] for k, m in self.m.items() if m["veredito"] == EM_COMUM}
        self.assertEqual(leitura, {
            "Comum Mais": CAPTA_MAIS, "Comum Menos": CAPTA_MENOS,
            "Em Linha": EM_LINHA, "Sem Base": SEM_BASE,
        })

    def test_cada_par_traz_a_diferenca_em_pp_e_em_reais(self):
        menos = {p["platform_id"]: p for p in self.m["Comum Menos"]["pares"]}
        self.assertEqual(menos["btg"]["delta_pp"], -9.0)
        self.assertEqual(menos["btg"]["delta_3m"], -9 * MM)
        self.assertEqual(menos["btg"]["leitura"], CAPTA_MENOS)
        mais = {p["platform_id"]: p for p in self.m["Comum Mais"]["pares"]}
        self.assertEqual(mais["btg"]["delta_pp"], 8.0)
        self.assertEqual(mais["itau"]["delta_pp"], 7.0)

    def test_a_faixa_de_em_linha_vale_ate_o_limite_inclusive(self):
        report = cenario()
        # XP 2% contra BTG 1% - exatamente a faixa: ainda em linha.
        report.retail_flow["_fluxos"] = [
            fluxo("xp", 3, 2.0, semana_mm=5.0), fluxo("btg", 3, 2.0 - FAIXA_EM_LINHA_PP),
        ]
        self.assertEqual(_por_mandato(_montar(report))["Em Linha"]["leitura"], EM_LINHA)
        report.retail_flow["_fluxos"] = [
            fluxo("xp", 3, 2.1, semana_mm=5.0), fluxo("btg", 3, 1.0),
        ]
        self.assertEqual(_por_mandato(_montar(report))["Em Linha"]["leitura"], CAPTA_MAIS)

    def test_pl_de_inicio_abaixo_de_1_mm_nao_tem_percentual(self):
        sem_base = self.m["Sem Base"]
        self.assertIsNone(sem_base["casas"]["xp"]["pct_pl"])
        self.assertEqual(sem_base["casas"]["xp"]["captacao_3m"], 0.3 * MM)
        self.assertEqual(sem_base["pares"][0]["leitura"], SEM_BASE)

    def test_os_veiculos_da_mesma_seguradora_somam_no_mandato(self):
        report = cenario()
        report.snapshots[1].funds.append(oferta("btg", 8, "Comum Mais"))
        report.retail_flow["_fluxos"].append(fluxo("btg", 8, 6.0, semana_mm=5.0))
        btg = _por_mandato(_montar(report))["Comum Mais"]["casas"]["btg"]
        self.assertEqual(btg["n_veiculos"], 2)
        self.assertEqual(btg["captacao_3m"], 8 * MM)
        # 8 MM sobre 200 MM de PL de inicio.
        self.assertEqual(btg["pct_pl"], 4.0)
        self.assertEqual(len(btg["veiculos"]), 2)

    def test_movimento_estrutural_fica_fora_das_somas_e_o_veiculo_continua_listado(self):
        report = cenario()
        report.snapshots[1].funds.append(oferta("btg", 8, "Comum Mais"))
        # Fluxo maior que o proprio patrimonio: dinheiro trocando de veiculo.
        estrutural = replace(fluxo("btg", 8, 500.0, semana_mm=5.0), pl_fim=100 * MM)
        self.assertTrue(estrutural.estrutural)
        report.retail_flow["_fluxos"].append(estrutural)
        btg = _por_mandato(_montar(report))["Comum Mais"]["casas"]["btg"]
        self.assertEqual(btg["captacao_3m"], 2 * MM)
        self.assertEqual(btg["estruturais"], 1)
        self.assertEqual(btg["n_veiculos"], 2)
        self.assertTrue(any(v["estrutural"] for v in btg["veiculos"]))

    def test_xp_perde_dinheiro_onde_a_outra_ganha_e_destaque(self):
        self.assertTrue(self.m["Comum Menos"]["xp_perde_e_outra_ganha"])
        self.assertFalse(self.m["Comum Mais"]["xp_perde_e_outra_ganha"])

    def test_quadro_por_seguradora_conta_as_leituras(self):
        quadro = {c["platform_id"]: c for c in self.bloco["comparacao"]}
        self.assertEqual(set(quadro), {"btg", "itau"})
        btg = quadro["btg"]
        self.assertEqual(btg["mandatos_em_comum"], 4)
        self.assertEqual(
            (btg["xp_capta_mais"], btg["em_linha"], btg["xp_capta_menos"], btg["sem_base"]),
            (1, 1, 1, 1),
        )
        # As leituras somam os mandatos em comum - nenhuma fica de fora.
        self.assertEqual(
            btg["xp_capta_mais"] + btg["em_linha"] + btg["xp_capta_menos"] + btg["sem_base"],
            btg["mandatos_em_comum"],
        )
        # Saldo: a XP menos o BTG, nos mandatos com numero dos dois lados (o PL
        # pequeno nao tira o R$ da conta): (10-2) + (-5-4) + (2-1,5) + (0,3-1) = -1,2 MM.
        self.assertAlmostEqual(btg["saldo_3m"], -1.2 * MM)
        self.assertEqual(btg["mandatos_com_numero"], 4)
        self.assertEqual(quadro["itau"]["mandatos_em_comum"], 1)

    def test_comuns_vem_com_o_que_a_xp_capta_menos_primeiro(self):
        ordem = [m["mandato"] for m in self.bloco["comuns"]]
        self.assertEqual(ordem[0], "Comum Menos")
        self.assertEqual(ordem[-1], "Sem Base")

    def test_sem_informe_a_captacao_some_e_o_aviso_diz_por_que(self):
        bloco = _montar(cenario(com_fluxo=False))
        self.assertFalse(bloco["com_fluxo"])
        mais = _por_mandato(bloco)["Comum Mais"]["casas"]["xp"]
        self.assertIsNone(mais["captacao_3m"])
        self.assertIsNone(mais["pct_pl"])
        self.assertEqual(_por_mandato(bloco)["Comum Mais"]["leitura"], SEM_BASE)
        self.assertEqual(bloco["funil"]["captando"], 0)
        self.assertTrue(any("sem o informe diário" in a for a in bloco["avisos"]))

    def test_veiculo_sem_linha_no_informe_e_contado_nos_avisos(self):
        report = cenario()
        report.snapshots[1].funds.append(oferta("btg", 8, "Comum Mais"))
        bloco = _montar(report)
        self.assertTrue(any("1 veículo sem informe diário" in a for a in bloco["avisos"]))
        btg = next(c for c in bloco["casas"] if c["platform_id"] == "btg")
        self.assertEqual(btg["veiculos"] - btg["com_informe"], 1)

    def test_prazos_vem_do_bloco_de_captacao(self):
        janela = self.bloco["janela"]
        self.assertEqual(janela["periodo"]["de"], "2026-09-01")
        self.assertEqual(janela["periodo"]["meses_lidos"], ["202609", "202610", "202611"])
        self.assertEqual(janela["semana"]["dias"], 5)


class TestGaps(unittest.TestCase):
    def setUp(self):
        self.bloco = _montar()
        self.g = {m["mandato"]: m for m in self.bloco["gaps"]}

    def test_so_o_gap_que_capta_e_acelera_com_mais_de_10_mm_na_semana_entra_na_lista(self):
        lista = {m["mandato"] for m in self.bloco["gaps"] if m["na_lista"]}
        # "Gap Estrategia": +20 MM, 15 MM na semana, acelerando.
        # "Gap Gestora": capta, mas nao acelera. "Produto do Itau": acelera, e do Itau.
        self.assertIn("Gap Estrategia", lista)
        self.assertNotIn("Gap Gestora", lista)
        self.assertTrue(self.g["Gap Gestora"]["captando"])
        self.assertEqual(self.g["Gap Estrategia"]["ritmo"], "acelerando")
        self.assertEqual(self.g["Gap Gestora"]["ritmo"], "estavel")

    def test_o_funil_conta_so_o_que_da_para_trazer(self):
        # O produto do Itau acelera e passa de 10 MM, mas nao e transferivel.
        self.assertEqual(self.bloco["funil"]["captando"], 1)
        self.assertEqual(self.bloco["totais_dos_gaps"]["captacao_3m"], 20 * MM)
        self.assertEqual(self.bloco["totais_dos_gaps"]["captacao_semana"], 15 * MM)

    def test_sem_semana_completa_a_lista_traz_todo_gap_que_capta(self):
        bloco = _montar(cenario(com_semana=False))
        self.assertFalse(bloco["com_ritmo"])
        lista = {m["mandato"] for m in bloco["gaps"] if m["na_lista"]}
        self.assertIn("Gap Gestora", lista)
        self.assertIn("Gap Estrategia", lista)

    def test_captacao_do_gap_soma_as_seguradoras_de_fora(self):
        # "Aberto": BTG +5 MM e Itau +1 MM.
        self.assertEqual(self.g["Aberto"]["captacao_3m"], 6 * MM)
        self.assertEqual(self.g["Aberto"]["n_seguradoras"], 2)

    def test_ordem_esforco_depois_captacao(self):
        ordem = [m["mandato"] for m in self.bloco["gaps"]]
        # Inclusao operacional, depois abrir gestora (maior captacao primeiro),
        # depois sem gestora, e o produto do concorrente por ultimo.
        self.assertEqual(
            ordem, ["Gap Estrategia", "Aberto", "Gap Gestora", "Sem Gestora", "Produto do Itau"]
        )

    def test_ordem_e_deterministica_no_empate(self):
        report = cenario()
        for mandato in ("Zeta", "Beta"):
            report.snapshots[1].funds.append(oferta("btg", 20, mandato, "Gama Gestão"))
        report.snapshots[1].funds[-2].cnpj = cnpj("btg", 21)
        ordem = [m["mandato"] for m in _montar(report)["gaps"]]
        self.assertLess(ordem.index("Beta"), ordem.index("Zeta"))


def _linha(casa, n, mandato, gestora, nome, arquivo="base.xlsx", linha=2) -> LinhaDaBase:
    return LinhaDaBase(
        arquivo=arquivo, linha=linha, cnpj=cnpj(casa, n), nome=nome, seguradora=casa,
        gestora=gestora, mandato=mandato,
    )


class TestConferencia(unittest.TestCase):
    def _conferir(self, report=None, base=None, **kw) -> dict:
        report = report or cenario(**kw)
        with rotulos_sobrepostos(ROTULOS_PROPRIOS, CASAS_EXTRAS):
            return conferir_base(report, base or BaseSeguradoras(pasta=__import__("pathlib").Path(".")))

    @staticmethod
    def _tipos(conferencia: dict) -> dict[str, int]:
        return {r["tipo"]: r["contagem"] for r in conferencia["resumo"]}

    def test_o_nome_que_traz_a_palavra_de_outro_mandato_da_mesma_gestora_e_apontado(self):
        # O caso da planilha de 30/11/2026: "Vertex" no nome, mandato "Absolute MM Prev",
        # e existe "Absolute Vertex Prev" da mesma gestora.
        itau = oferta(
            "itau", 1, "Absolute MM Prev", "Absolute Investimentos",
            nome="ITAÚ ABSOLUTE VERTEX PREV I RESP LIMITADA FIF CIC MULTIMERCADO",
        )
        btg = oferta(
            "btg", 1, "Absolute Vertex Prev", "Absolute Investimentos",
            nome="ACS ABSOLUTE VERTEX PREVIDÊNCIA FIF MULTIMERCADO",
        )
        outro = oferta(
            "itau", 2, "Absolute MM Prev", "Absolute Investimentos",
            nome="ABSOLUTE I ITAÚ RESP LIMITADA FIF CIC MULTIMERCADO PREVIDENCIÁRIO",
        )
        achados = nomes_que_sugerem_outro_mandato([itau, btg, outro])
        self.assertEqual([(o.cnpj, m) for o, m in achados], [(itau.cnpj, "Absolute Vertex Prev")])

    def test_numero_distingue_mandato_e_a_heuristica_o_enxerga(self):
        errado = oferta(
            "xp", 1, "Alaska 70 Prev", "Alaska Asset Management",
            nome="ALASKA LONG ONLY ADVISORY XP SEGUROS PREVIDÊNCIA 100",
        )
        certo = oferta(
            "xp", 2, "Alaska 100 Prev", "Alaska Asset Management",
            nome="ALASKA LONG ONLY 100 ADV XP SEGUROS",
        )
        achados = nomes_que_sugerem_outro_mandato([errado, certo])
        self.assertEqual([o.cnpj for o, _ in achados], [errado.cnpj])

    def test_a_heuristica_so_olha_mandatos_da_mesma_gestora(self):
        a = oferta("xp", 1, "Mandato Um", "Gestora X", nome="FUNDO VERTEX PREV")
        b = oferta("btg", 1, "Mandato Vertex", "Gestora Y", nome="OUTRO FUNDO")
        self.assertEqual(nomes_que_sugerem_outro_mandato([a, b]), [])

    def test_palavra_generica_nao_dispara(self):
        a = oferta("xp", 1, "Mandato A Prev", "Gestora X", nome="FUNDO A XP SEGUROS PREV FIF CIC")
        b = oferta("btg", 1, "Mandato B Multimercado Prev", "Gestora X", nome="FUNDO B")
        self.assertEqual(nomes_que_sugerem_outro_mandato([a, b]), [])

    def test_mandato_com_duas_gestoras_na_planilha(self):
        report = cenario()
        report.snapshots[1].funds[0].extra["gestora_base"] = "Outra Gestora"
        conferencia = self._conferir(report)
        self.assertEqual(self._tipos(conferencia)["mandato_com_varias_gestoras"], 1)
        item = next(i for i in conferencia["itens"] if i["tipo"] == "mandato_com_varias_gestoras")
        self.assertEqual(item["mandato"], "Comum Mais")
        self.assertIn("Alfa Capital", item["detalhe"])
        self.assertIn("Outra Gestora", item["detalhe"])

    def test_fundo_sem_mandato_nome_cortado_e_sem_informe(self):
        report = cenario()
        sem_mandato = oferta("btg", 9, None)
        cortado = oferta("btg", 10, "Comum Mais")
        cortado.extra["nome_truncado"] = True
        report.snapshots[1].funds.extend([sem_mandato, cortado])
        tipos = self._tipos(self._conferir(report))
        self.assertEqual(tipos["sem_mandato"], 1)
        self.assertEqual(tipos["nome_truncado"], 1)
        # Os dois veiculos novos nao tem linha no informe.
        self.assertEqual(tipos["sem_informe_diario"], 2)

    def test_sem_o_bloco_de_captacao_nao_ha_o_que_dizer_do_informe(self):
        tipos = self._tipos(self._conferir(cenario(com_fluxo=False)))
        self.assertNotIn("sem_informe_diario", tipos)

    def test_cnpj_fora_do_cadastro_e_situacao_so_com_a_base_da_cvm(self):
        report = cenario()
        for snap in report.snapshots:
            for f in snap.funds:
                f.extra[KEY_MATCH] = "cnpj"
                f.extra[KEY_SITUACAO] = "Em Funcionamento Normal"
        sumido = report.snapshots[1].funds[0]
        del sumido.extra[KEY_MATCH]
        pre_op = report.snapshots[1].funds[1]
        pre_op.extra[KEY_SITUACAO] = "Fase Pré-Operacional"
        sem_prefixo = report.snapshots[1].funds[2]
        sem_prefixo.extra["classificacao_cvm_categoria"] = "x"
        from shelf_monitor.classify import KEY_CATEGORIA
        sem_prefixo.extra[KEY_CATEGORIA] = "Multimercados Livre"
        report.enrichment = {}
        tipos = self._tipos(self._conferir(report))
        self.assertEqual(tipos["cnpj_fora_do_cadastro"], 1)
        self.assertEqual(tipos["situacao_irregular"], 1)
        self.assertEqual(tipos["sem_rotulo_de_previdencia"], 1)
        # Sem o enriquecimento, nenhum dos tres: nao ha o que conferir.
        report.enrichment = None
        tipos = self._tipos(self._conferir(report))
        for tipo in ("cnpj_fora_do_cadastro", "situacao_irregular", "sem_rotulo_de_previdencia"):
            self.assertNotIn(tipo, tipos)

    def test_linhas_recusadas_e_seguradora_fora_vem_da_leitura_da_planilha(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "a.csv").write_text(
                "CNPJ do fundo;Nome;Seguradora;Gestora;Mandato\n"
                ";sem cnpj;BTG Pactual;G;M\n"
                "11111111000191;Icatu;Icatu;G;M\n"
                "22222222000191;BTG;BTG Pactual;G;M\n",
                encoding="utf-8",
            )
            base = BaseSeguradoras.ler(Path(tmp))
        tipos = self._tipos(self._conferir(base=base))
        self.assertEqual(tipos["linha_recusada"], 1)
        self.assertEqual(tipos["seguradora_fora"], 1)

    def test_gravidade_e_ordem_dos_itens(self):
        report = cenario()
        report.snapshots[1].funds.append(oferta("btg", 9, None))
        report.snapshots[1].funds[2].extra["nome_truncado"] = True
        conferencia = self._conferir(report)
        gravidades = [r["gravidade"] for r in conferencia["resumo"]]
        # O que muda o resultado vem antes do que so informa.
        self.assertEqual(gravidades, sorted(gravidades, key=lambda g: g != "revisar"))
        self.assertEqual(
            conferencia["a_revisar"] + conferencia["informativos"], len(conferencia["itens"])
        )

    def test_itens_saem_em_ordem_numerica_da_linha(self):
        a = oferta("btg", 1, None)
        a.extra["linha_base"] = "base.xlsx, linha 13"
        b = oferta("btg", 2, None)
        b.extra["linha_base"] = "base.xlsx, linha 3"
        report = cenario()
        report.snapshots[1].funds = [a, b]
        itens = [i for i in self._conferir(report)["itens"] if i["tipo"] == "sem_mandato"]
        self.assertEqual([i["origem"] for i in itens], ["base.xlsx, linha 3", "base.xlsx, linha 13"])

    def test_cada_item_traz_a_linha_de_origem(self):
        report = cenario()
        sem = oferta("btg", 9, None)
        sem.extra["linha_base"] = "base.xlsx, linha 42"
        report.snapshots[1].funds.append(sem)
        item = next(i for i in self._conferir(report)["itens"] if i["tipo"] == "sem_mandato")
        self.assertEqual(item["origem"], "base.xlsx, linha 42")
        self.assertEqual(item["seguradora"], "BTG Pactual")


if __name__ == "__main__":
    unittest.main()
