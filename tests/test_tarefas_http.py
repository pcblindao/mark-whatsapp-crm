import unittest

import test_modulos_http as base


class TestTarefasHTTP(unittest.TestCase):
    setUp = base.TestModulosHTTP.setUp
    tearDown = base.TestModulosHTTP.tearDown
    wait_ready = base.TestModulosHTTP.wait_ready
    bruto = base.TestModulosHTTP.bruto
    pedido = base.TestModulosHTTP.pedido
    acesso = base.TestModulosHTTP.acesso
    ligar = base.TestModulosHTTP.ligar

    def perfil(self, rotulo, nivel, escopo="todos", conversas=1, contas=None):
        a = self.ids[0]
        codigo, dados = self.pedido("/api/acessos", a, corpo={
            "acao": "funcao_criar", "nome": "Perfil Teste " + rotulo, "crm_escopo": escopo,
            "regras": {"tarefas": nivel, "conversas": conversas},
        })
        self.assertEqual(codigo, 200, dados)
        return self.acesso(rotulo, rotulo.lower().replace(" ", ".") + "@exemplo.test", dados["id"], contas or ["*"])

    def test_rotas_acessos_pagina_configuracao_e_numero_local_e_remoto(self):
        a, b = self.ids
        sem = self.perfil("Sem Acesso", 0)
        leitura = self.perfil("Leitura Teste", 1)
        restrito = self.perfil("Somente Conta A", 2, contas=[a])
        for conta in (a, b):
            with self.subTest(conta=conta):
                for rota in ("/modulos/tarefas", "/api/tarefas", "/api/tarefas/equipe"):
                    self.assertEqual(self.bruto(rota, conta, sem)[0], 403)
                    self.assertEqual(self.bruto(rota, conta, leitura)[0], 200)
                self.assertEqual(self.pedido("/api/tarefas", conta, leitura, {"acao": "salvar"})[0], 403)
                self.assertEqual(self.pedido("/api/tarefas/config", conta, leitura)[0], 403)
                self.assertEqual(self.pedido("/api/tarefas/config", conta)[0], 200)
        for rota in ("/modulos/tarefas", "/api/tarefas", "/api/tarefas/equipe"):
            self.assertEqual(self.bruto(rota, b, restrito)[0], 403)
        self.assertFalse(self.pedido("/api/tarefas/config", b)[1]["config"]["resumo"])

    def test_desligado_bloqueia_todas_rotas_apenas_no_numero_escolhido(self):
        a, b = self.ids
        for desligada, restante in ((a, b), (b, a)):
            self.assertEqual(self.ligar(desligada, "tarefas", False)[0], 200)
            for rota in ("/modulos/tarefas", "/api/tarefas", "/api/tarefas/config", "/api/tarefas/equipe"):
                with self.subTest(conta=desligada, rota=rota):
                    codigo, dados = self.pedido(rota, desligada)
                    self.assertEqual(codigo, 403, dados)
                    self.assertEqual(dados["modulo_desligado"], "tarefas")
                    self.assertEqual(self.pedido(rota, restante)[0], 200)
            self.assertEqual(self.ligar(desligada, "tarefas", True)[0], 200)

    def test_responsavel_ativo_escopo_proprio_e_persistencia_no_crm_remoto(self):
        a, b = self.ids
        pessoa = self.perfil("Pessoa Teste", 2, "proprio", conversas=0)
        codigo, lista = self.pedido("/api/tarefas/equipe", b, pessoa)
        self.assertEqual(codigo, 200, lista)
        responsavel, = lista["pessoas"]
        self.assertEqual(responsavel["nome"], "Pessoa Teste")
        campos = {"titulo": "Tarefa da Pessoa Teste", "tipo": "eu_prometi", "situacao": "fazendo"}
        pedido = {"acao": "salvar", "campos": dict(campos, responsavel_id="inventado")}
        self.assertEqual(self.pedido("/api/tarefas", b, pessoa, pedido)[0], 400)
        self.assertEqual(self.pedido("/api/tarefas", b, pessoa, dict(pedido, campos=dict(campos, responsavel_id="dono")))[0], 400)
        codigo, criado = self.pedido("/api/tarefas", b, pessoa, {"acao": "salvar", "campos": campos})
        self.assertEqual(codigo, 200, criado)
        codigo, outra = self.pedido("/api/tarefas", b, corpo={"acao": "salvar", "campos": {"titulo": "Tarefa do dono"}})
        self.assertEqual(codigo, 200, outra)
        status, atual = self.pedido("/api/tarefas", b, pessoa)
        self.assertEqual(status, 200, atual)
        self.assertFalse(atual["conversas"])
        self.assertEqual([t["id"] for t in atual["tarefas"]], [criado["id"]])
        self.assertEqual(atual["tarefas"][0]["responsavel_id"], responsavel["id"])
        self.assertEqual(self.pedido("/api/tarefas", a, pessoa)[1]["tarefas"], [])
        self.assertEqual({t["id"] for t in self.pedido("/api/crm", b)[1]["tarefas"]}, {criado["id"], outra["id"]})


if __name__ == "__main__":
    unittest.main()
