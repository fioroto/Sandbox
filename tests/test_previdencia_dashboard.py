"""Dashboard da previdencia: o molde do de fundos, com o conteudo da previdencia.

Renderizado pelo dashboard de fundos, o da previdencia saia com duas
manchetes, tres paineis de "nao se aplica" (gaps e exclusivos por CNPJ, e um
radar CVM que a previdencia nem coleta) e o grafico de arquitetura aberta
publicando o corte produto proprio x terceiros que o modulo suprime. Estes
testes travam a pagina propria (`shelf_monitor.previdencia.dashboard`):

- o molde: tema claro, visao executiva estatica acima dos paineis, todos
  recolhidos, e todo alvo do JS presente na pagina - ou guardado por ele;
- o conteudo: manchetes e placar com a base de seguradoras e os mandatos, a
  seguradora que a planilha nao traz como "sem fundos na planilha", e cada
  bloco suprimido fora, com o motivo num painel so;
- os paineis de mandato: gaps, captacao lado a lado e conferencia da planilha;
- o que ela reaproveita de fundos nao muda o dashboard de fundos.

Os blocos de captacao e rentabilidade vem de `fixtures/previdencia/
blocos_2026-09-23.json`, os mesmos de test_supressao.

Rode com: python -m unittest discover -s tests -v
"""
from __future__ import annotations

import html
import json
import re
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from shelf_monitor.diff import diff_shelf
from shelf_monitor.models import (
    CollectorStrategy,
    FundOffer,
    RunReport,
    ShelfSnapshot,
    SnapshotStatus,
)
from shelf_monitor.previdencia.config import (
    CASAS_EXTRAS,
    MOTIVO_CNPJ,
    MOTIVO_COTISTAS,
    MOTIVO_PRODUTO_PROPRIO,
    MOTIVO_RADAR,
    ROTULOS_PROPRIOS,
    ConfigPrevidencia,
)
from shelf_monitor.previdencia.dashboard import _decimal, render_dashboard_previdencia
from shelf_monitor.previdencia.eixo import KEY_GESTORA_BASE, KEY_MANDATO, KEY_SEGURADORA
from shelf_monitor.previdencia.mandatos import montar_mandatos
from shelf_monitor.report.dashboard import _SCRIPT
from shelf_monitor.report.shared import rotulos_sobrepostos

_BLOCOS = json.loads(
    (Path(__file__).parent / "fixtures" / "previdencia" / "blocos_2026-09-23.json")
    .read_text(encoding="utf-8")
)
AGORA = datetime(2026, 9, 23, 22, 0)
PREVIDENCIA = dict(ConfigPrevidencia.blocos_suprimidos)

# O que a pagina da previdencia nao publica (os mesmos de test_supressao).
_COTISTAS = ("Ponderada por cotistas", "PL menos cotistas", "muita gente", " cotistas -")
# "inclusão operacional" saiu da lista: e o esforco de um gap de estrategia por mandato.
_CNPJ = ("Só nesta vitrine", "só ela exibe", "faltam na XP", "só nela")

# Alvos do JS que a pagina da previdencia nao tem, e que o JS guarda: o
# painel de gaps, o saldo por corte, a arquitetura aberta, os exclusivos, os
# fundos de muita gente e o radar. Alvo novo no JS sem entrar na pagina nem
# aqui faz o teste falhar - e o que evita um null que derruba o resto do script.
_ALVOS_OPCIONAIS = {
    "gaps-section", "gaps-tiles", "matrix-gaps", "table-gaps", "gaps-coverage",
    "gaps-funil", "table-gaps-cobertos",
    "flow-composicao", "chart-arch", "legend-arch", "chart-exclusive",
    "perf-expostos", "cvm-section", "legend-cvm", "chart-cvm", "table-cvm",
    "table-pre-op",
}


def _vitrine(
    platform: str,
    seguradoras: list[str | None],
    primeiro_cnpj: int,
    *,
    quando: datetime = AGORA,
    mandatos: list[str] | None = None,
) -> ShelfSnapshot:
    """Os fundos de uma seguradora na planilha: cada um com mandato e gestora."""
    fundos = []
    for i, seguradora in enumerate(seguradoras):
        mandato = (mandatos or [f"Mandato {n}" for n in range(len(seguradoras))])[i]
        fundo = FundOffer(
            platform=platform,
            name=f"{platform.upper()} Prev {i} FIC FIM",
            cnpj=f"{primeiro_cnpj + i:08d}000191",
        )
        fundo.sources = [CollectorStrategy.PLANILHA.value]
        fundo.extra[KEY_MANDATO] = mandato
        fundo.extra[KEY_GESTORA_BASE] = f"Gestora {mandato[-1]}"
        if seguradora:
            fundo.extra[KEY_SEGURADORA] = seguradora
        fundos.append(fundo)
    return ShelfSnapshot(
        platform=platform, collected_at=quando, strategy=CollectorStrategy.PLANILHA,
        status=SnapshotStatus.OK, funds=fundos,
    )


def _relatorio(*extras: ShelfSnapshot) -> RunReport:
    # XP: Mandato 0, 1 e 2. BTG: 0 e 1 (em comum), 5 e 6 (gaps; a gestora 5 e a 6
    # nao estao na XP). Mandato 2 e so da XP.
    xp = _vitrine("xp", ["XP Seguros"] * 3, 11110000)
    btg = _vitrine(
        "btg", ["BTG"] * 4, 22220000,
        mandatos=["Mandato 0", "Mandato 1", "Mandato 5", "Mandato 6"],
    )
    anterior = _vitrine("btg", ["BTG"] * 3, 22220000, quando=AGORA - timedelta(days=1))
    snapshots = [xp, btg, *extras]
    report = RunReport(
        generated_at=AGORA, snapshots=snapshots,
        shelf_diffs=[diff_shelf(xp, None), diff_shelf(btg, anterior)]
        + [diff_shelf(s, None) for s in extras],
        suprimidos=dict(PREVIDENCIA),
    )
    report.performance = json.loads(json.dumps(_BLOCOS["performance"]))
    report.retail_flow = json.loads(json.dumps(_BLOCOS["retail_flow"]))
    report.grade_opportunities = json.loads(json.dumps(_BLOCOS["grade_opportunities"]))
    with rotulos_sobrepostos(ROTULOS_PROPRIOS, CASAS_EXTRAS):
        report.mandatos = montar_mandatos(report)
    return report


def _texto(trecho: str) -> str:
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", trecho)))


class _Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.config = ConfigPrevidencia(data_dir=self._tmp.name)
        self.config.ensure_dirs()

    def _pagina(self, report: RunReport | None = None) -> str:
        with rotulos_sobrepostos(ROTULOS_PROPRIOS, CASAS_EXTRAS):
            caminho = render_dashboard_previdencia(self.config, report or _relatorio())
        self.assertEqual(caminho, self.config.reports_dir / "dashboard.html")
        return caminho.read_text(encoding="utf-8")

    @staticmethod
    def _executiva(pagina: str) -> str:
        return pagina[pagina.index('id="visao-executiva"'):pagina.index('class="detalhes-head"')]


class TestMolde(_Base):
    def test_tema_claro_e_visao_executiva_acima_dos_paineis_recolhidos(self):
        pagina = self._pagina()
        self.assertIn("<title>Monitor de Previdência</title>", pagina)
        self.assertIn('<meta name="color-scheme" content="light">', pagina)
        self.assertNotIn("prefers-color-scheme: dark", pagina)

        paineis = re.findall(r'<section class="panel" id="([^"]+)">\s*<details( open)?>', pagina)
        self.assertGreaterEqual(len(paineis), 9)
        self.assertEqual([p for p, aberto in paineis if aberto], [], "painel aberto por padrão")
        self.assertLess(pagina.index('id="visao-executiva"'), pagina.index('class="panel"'))
        for grupo in (
            "Mandatos: gaps e captação por estratégia", "Captação e desempenho",
            "Composição das vitrines", "Qualidade dos dados",
        ):
            self.assertIn(f'<p class="grupo">{grupo}</p>', pagina)

    def test_todo_alvo_do_js_existe_ou_e_opcional(self):
        pagina = self._pagina()
        alvos = set(re.findall(r'getElementById\("([^"]+)"\)', _SCRIPT))
        faltando = sorted(a for a in alvos - _ALVOS_OPCIONAIS if f'id="{a}"' not in pagina)
        self.assertEqual(faltando, [])
        # E os opcionais de fato nao estao: se voltarem, saem da lista acima.
        self.assertEqual(sorted(a for a in _ALVOS_OPCIONAIS if f'id="{a}"' in pagina), [])

    def test_os_opcionais_sao_guardados_no_js(self):
        """Cada painel ausente tem a sua guarda - sem ela, o null derruba o script."""
        for guarda in (
            'if (!section) return;',
            'if (composicaoEl)',
            'if (archMount && archLegend',
            'if (!document.getElementById("cvm-section"))',
            'if (exclusiveEl)',
            'if (expostosEl)',
        ):
            self.assertIn(guarda, _SCRIPT)

    def test_dados_embutidos_sao_json_valido(self):
        pagina = self._pagina()
        inicio = pagina.index('id="dashboard-data">') + len('id="dashboard-data">')
        data = json.loads(pagina[inicio:pagina.index("</script>", inicio)])
        self.assertEqual(set(data["suprimidos"]), set(PREVIDENCIA))
        self.assertEqual(pagina.count("<script"), 2)


class TestVisaoExecutiva(_Base):
    def test_manchetes_da_previdencia(self):
        executiva = _texto(self._executiva(self._pagina()))
        for proibido in _COTISTAS + _CNPJ:
            self.assertNotIn(proibido, executiva)
        self.assertIn("Fundos na base de seguradoras", executiva)
        self.assertIn("XP Seguros, em 3 mandatos", executiva)
        self.assertIn("Maior: BTG Pactual, 4", executiva)
        # Os mandatos: o que a XP Seguros nao tem e onde capta menos.
        self.assertIn("Mandatos que a XP Seguros não tem", executiva)
        self.assertIn("de 5 mandatos na planilha", executiva)
        self.assertIn("Onde a XP Seguros capta menos", executiva)
        self.assertIn("Captação líquida em 3 meses", executiva)
        self.assertIn("Rentabilidade em 3 meses", executiva)
        # Onde esta o dinheiro, com o prazo e a casa que tem o menor indice.
        self.assertIn("PL abaixo da categoria em 3 meses", executiva)
        self.assertIn("74% do PL da XP Seguros, em 61% dos fundos: índice 1,21", executiva)
        self.assertIn("a seguir, BTG Pactual: índice 1,27", executiva)
        self.assertIn("de 01/07/2026 a 22/09/2026", executiva)

    def test_leituras_dizem_os_mandatos_e_desde_quando(self):
        executiva = _texto(self._executiva(self._pagina()))
        self.assertIn(
            "Base de seguradoras: XP Seguros 3 fundos em 3 mandatos; "
            "BTG Pactual 4 fundos em 4 mandatos",
            executiva,
        )
        self.assertIn("2 mandatos que a XP Seguros não tem e outras seguradoras têm", executiva)
        self.assertIn(f"coleta de {(AGORA - timedelta(days=1)):%d/%m/%Y}", executiva)

    def test_placar_tem_os_mandatos_de_cada_seguradora(self):
        placar = self._executiva(self._pagina())
        self.assertIn("fundos e mandatos", placar)
        self.assertIn('<tr class="base"><th scope="row">XP Seguros</th>', placar)
        self.assertIn("3 mandatos", placar)
        self.assertIn("4 mandatos", placar)

    def test_seguradora_sem_fundos_na_planilha_nao_vira_falha_de_coleta(self):
        """A coleta e local: o snapshot UNAVAILABLE e a planilha sem a seguradora."""
        brasilprev = ShelfSnapshot(
            platform="brasilprev", collected_at=AGORA, strategy=CollectorStrategy.PLANILHA,
            status=SnapshotStatus.UNAVAILABLE, funds=[],
            error="a planilha de seguradoras não traz fundos da seguradora Brasilprev",
        )
        placar = self._executiva(self._pagina(_relatorio(brasilprev)))
        self.assertNotIn("coleta indisponível", placar)
        linha = re.search(r'<th scope="row">Brasilprev</th>(.*?)</tr>', placar)
        self.assertIsNotNone(linha)
        self.assertIn("sem fundos na planilha", linha.group(1))
        self.assertEqual(placar.count('<th scope="row">Brasilprev</th>'), 1)


class TestPaineis(_Base):
    def test_o_que_nao_se_aplica_sai_e_o_motivo_fica_num_painel(self):
        pagina = self._pagina()
        for ident in ("gaps-section", "exclusivos-section", "cvm-section", "chart-arch"):
            self.assertNotIn(f'id="{ident}"', pagina)
        # O HTML, sem o JS embutido - que traz a frase para a pagina de fundos.
        self.assertNotIn("Não se aplica", pagina[:pagina.index('<script type="application/json"')])

        limites = pagina[pagina.index('id="limites-section"'):pagina.index('id="fontes-section"')]
        for motivo in (MOTIVO_CNPJ, MOTIVO_COTISTAS, MOTIVO_PRODUTO_PROPRIO, MOTIVO_RADAR):
            self.assertIn(html.escape(motivo), limites)
        # A pagina inteira segue sem publicar o que o modulo suprime.
        texto = _texto(pagina[:pagina.index('id="limites-section"')])
        for proibido in _COTISTAS + _CNPJ:
            self.assertNotIn(proibido, texto)

    def test_a_base_de_seguradoras_no_lugar_da_vitrine_e_da_arquitetura_aberta(self):
        pagina = self._pagina()
        vitrine = _texto(pagina[pagina.index('id="vitrine-section"'):pagina.index('id="classes-section"')])
        self.assertIn("Base de seguradoras", vitrine)
        self.assertNotIn("Arquitetura aberta", vitrine)
        # Cada casa e a propria seguradora: a tabela "seguradora dos planos" nao tem o que dizer.
        self.assertNotIn("Seguradora dos planos", vitrine)

    def test_gestoras_levam_a_ressalva_da_gestora_registrada(self):
        pagina = self._pagina()
        gestoras = pagina[pagina.index('id="gestoras-section"'):pagina.index('id="ticket-section"')]
        self.assertIn("Ressalva da previdência", gestoras)
        self.assertIn(html.escape(MOTIVO_PRODUTO_PROPRIO), gestoras)

    def test_saldo_sem_os_dois_cortes_sai_do_painel_de_captacao(self):
        pagina = self._pagina()
        html_sem_js = pagina[:pagina.index('<script type="application/json"')]
        self.assertIn('id="flow-section"', html_sem_js)
        self.assertNotIn("De onde vem o saldo", html_sem_js)

    def test_resumo_da_rentabilidade_nao_promete_custo_indisponivel(self):
        report = _relatorio()
        report.custo = {"available": False, "reason": "cobertura abaixo do piso"}
        pagina = self._pagina(report)
        lead = re.search(r'id="perf-section">.*?<span class="panel-lead">(.*?)</span>', pagina, re.S)
        self.assertIn("custo e mandato indisponíveis nesta coleta", _texto(lead.group(1)))

    def test_coleta_conta_as_seguradoras_com_fundos_na_planilha(self):
        pagina = self._pagina()
        lead = re.search(r'id="coleta-section">.*?<span class="panel-lead">(.*?)</span>', pagina, re.S)
        self.assertEqual(_texto(lead.group(1)), "2 de 2 seguradoras com fundos na planilha.")

    def test_coleta_conta_a_seguradora_que_a_planilha_nao_traz(self):
        bradesco = ShelfSnapshot(
            platform="bradesco", collected_at=AGORA, strategy=CollectorStrategy.PLANILHA,
            status=SnapshotStatus.UNAVAILABLE, funds=[], error="sem fundos na planilha",
        )
        pagina = self._pagina(_relatorio(bradesco))
        lead = re.search(r'id="coleta-section">.*?<span class="panel-lead">(.*?)</span>', pagina, re.S)
        self.assertEqual(
            _texto(lead.group(1)), "2 de 3 seguradoras com fundos na planilha, 1 sem fundos."
        )


class TestPaineisDeMandato(_Base):
    def _painel(self, pagina: str, ident: str, ate: str) -> str:
        return _texto(pagina[pagina.index(f'id="{ident}"'):pagina.index(f'id="{ate}"')])

    def test_gaps_por_mandato_com_veredito_esforco_e_seguradoras(self):
        pagina = self._pagina()
        painel = self._painel(pagina, "mandatos-section", "comparacao-section")
        self.assertIn("Gaps por mandato", painel)
        # Os dois mandatos so do BTG, de gestoras que a XP nao tem.
        for mandato in ("Mandato 5", "Mandato 6"):
            self.assertIn(mandato, painel)
        self.assertIn("gap de gestora", painel)
        self.assertIn("abrir gestora", painel)
        self.assertIn("BTG Pactual", painel)
        # O mandato que a XP tem nao e gap.
        self.assertNotIn("Mandato 2", painel)

    def test_mesma_estrategia_lado_a_lado(self):
        pagina = self._pagina()
        painel = self._painel(pagina, "comparacao-section", "classes-section")
        self.assertIn("Mesma estratégia", painel)
        self.assertIn("A XP Seguros contra cada seguradora", painel)
        for mandato in ("Mandato 0", "Mandato 1"):
            self.assertIn(mandato, painel)
        # Os mandatos so da XP ou so do BTG nao entram na comparacao.
        self.assertNotIn("Mandato 5", painel)

    def test_sem_mandatos_os_paineis_dizem_o_motivo(self):
        report = _relatorio()
        report.mandatos = {"available": False, "reason": "planilha de seguradoras não lida"}
        pagina = self._pagina(report)
        painel = self._painel(pagina, "mandatos-section", "comparacao-section")
        self.assertIn("Indisponível nesta coleta: planilha de seguradoras não lida", painel)

    def test_conferencia_da_planilha_no_painel_da_base(self):
        report = _relatorio()
        report.mandatos["conferencia"] = {
            "itens": [], "a_revisar": 2, "informativos": 0, "base_lida": True,
            "resumo": [{
                "tipo": "sem_mandato", "gravidade": "revisar",
                "rotulo": "fundo sem Mandato Mãe Prev.", "contagem": 2,
                "exemplos": [{"nome": "Fundo X", "origem": "a.xlsx, linha 4"}],
            }],
        }
        pagina = self._pagina(report)
        base = _texto(pagina[pagina.index('id="base-section"'):pagina.index('id="coleta-section"')])
        self.assertIn("2 itens a revisar na planilha de seguradoras", base)
        self.assertIn("Fundo X (a.xlsx, linha 4)", base)


class TestNumeros(unittest.TestCase):
    def test_indice_arredonda_como_o_painel(self):
        """0.475 e 0,48 no JS do painel; o f-string dava 0,47."""
        self.assertEqual(_decimal(0.475), "0,48")
        self.assertEqual(_decimal(0.4749), "0,47")
        self.assertEqual(_decimal(1.209), "1,21")


class TestGancho(unittest.TestCase):
    def test_render_outputs_usa_o_dashboard_de_fundos_por_padrao(self):
        from shelf_monitor.main import render_outputs
        from shelf_monitor.report.dashboard import render_dashboard

        self.assertIs(render_outputs.__kwdefaults__["renderizar_dashboard"], render_dashboard)

    def test_cli_da_previdencia_renderiza_a_pagina_propria(self):
        from shelf_monitor.previdencia import cli

        with tempfile.TemporaryDirectory() as tmp,                 mock.patch.object(cli, "render_outputs", return_value=[]) as render:
            cli.renderizar(ConfigPrevidencia(data_dir=tmp), _relatorio())
        self.assertIs(
            render.call_args.kwargs["renderizar_dashboard"], render_dashboard_previdencia
        )


if __name__ == "__main__":
    unittest.main()
