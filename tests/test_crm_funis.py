"""Testes do CRM com vários funis (rodar na raiz do repositório: python -m unittest discover -s tests -p "test_crm_funis.py" -v)."""
import json, os, shutil, sqlite3, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'painel'))
import crm as C


def etapas(*nomes):
    out = []
    for i, n in enumerate(nomes):
        tipo = 'ganho' if n == 'Ganho' else 'perdido' if n == 'Perdido' else 'aberta'
        out.append({'id': 'e%d' % i, 'nome': n, 'tipo': tipo, 'cor': '#008069'})
    return out


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, 'crm.db')
        self.crm = C.CRM(self.path)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def cfg(self):
        with self.crm.db() as c:
            return self.crm.config(c)

    def configurar(self, mod):
        cfg = self.cfg()
        mod(cfg)
        return self.crm.salvar({'acao': 'configurar', 'config': cfg, 'versao': cfg['versao']})

    def opp(self, **k):
        d = {'entidade': 'oportunidades', 'acao': 'salvar', 'titulo': 'Op'}
        d.update(k)
        return self.crm.salvar(d)['id']

    def get(self, i):
        with self.crm.db() as c:
            return dict(c.execute('SELECT * FROM oportunidades WHERE id=?', (i,)).fetchone())

    def novo_funil(self, nome='Pós-venda', ets=('Aberto', 'Resolvendo', 'Ganho', 'Perdido'), fid='f_pos'):
        def m(cfg):
            cfg['funis'].append({'id': fid, 'nome': nome, 'cor': '#3366cc', 'etapas': [dict(e, id='%s_%s' % (fid, e['id'])) for e in etapas(*ets)]})
        self.configurar(m)
        return fid


class Padrao(Base):
    def test_padrao(self):
        cfg = self.cfg()
        self.assertEqual(len(cfg['funis']), 1)
        self.assertEqual(cfg['funis'][0]['nome'], 'Funil de vendas')
        self.assertEqual(cfg['funil_padrao'], cfg['funis'][0]['id'])
        self.assertEqual([e['nome'] for e in cfg['etapas']], list(C.ETAPAS))
        r = self.crm.listar()
        self.assertEqual(r['etapas'], list(C.ETAPAS))
        self.assertEqual(len(r['funis']), 1)

    def test_oportunidade_vai_para_funil_padrao_e_etapa_aberta(self):
        o = self.get(self.opp())
        self.assertEqual(o['funil_id'], C.FUNIL_PADRAO_ID)
        self.assertEqual(o['etapa'], 'Novo')


class Migracao(unittest.TestCase):
    def test_configuracao_antiga_vira_funil_e_oportunidades_ficam(self):
        d = tempfile.mkdtemp()
        try:
            p = os.path.join(d, 'crm.db')
            # banco "antigo": sem coluna funil_id, config só com etapas, uma oportunidade arquivada
            c = sqlite3.connect(p)
            c.execute('CREATE TABLE oportunidades(id TEXT PRIMARY KEY, titulo TEXT, cliente_id TEXT, etapa TEXT, valor_centavos INTEGER DEFAULT 0, responsavel TEXT, notas TEXT, atualizado TEXT, previsao TEXT, motivo_perda TEXT, arquivado INTEGER DEFAULT 0, criado TEXT, extras TEXT)')
            c.execute('CREATE TABLE configuracao(id INTEGER PRIMARY KEY CHECK(id=1),dados TEXT NOT NULL)')
            et = [{'id': 'a', 'nome': 'Lead', 'tipo': 'aberta', 'cor': '#112233'}, {'id': 'b', 'nome': 'Fechou', 'tipo': 'ganho', 'cor': '#008069'}, {'id': 'c', 'nome': 'Caiu', 'tipo': 'perdido', 'cor': '#aa0000'}]
            antigo = {'empresa': {'nome': 'X', 'documento': '', 'email': '', 'telefone': '', 'endereco': ''}, 'propostas': {'validade_dias': 7, 'condicoes': 'k'}, 'etapas': et, 'campos': [], 'versao': 4}
            c.execute('INSERT INTO configuracao VALUES(1,?)', (json.dumps(antigo),))
            c.execute("INSERT INTO oportunidades(id,titulo,etapa,arquivado) VALUES('1','A','Lead',0),('2','B','Fechou',1)")
            c.commit(); c.close()
            crm = C.CRM(p)
            with crm.db() as c:
                cfg = crm.config(c)
                funis = [r[0] for r in c.execute('SELECT DISTINCT funil_id FROM oportunidades')]
                bruto = json.loads(c.execute('SELECT dados FROM configuracao').fetchone()[0])
            self.assertEqual(funis, [C.FUNIL_PADRAO_ID])
            self.assertEqual(len(cfg['funis']), 1)
            self.assertEqual(cfg['funis'][0]['nome'], 'Funil de vendas')
            self.assertEqual([e['nome'] for e in cfg['funis'][0]['etapas']], ['Lead', 'Fechou', 'Caiu'])
            self.assertEqual(cfg['empresa']['nome'], 'X'); self.assertEqual(cfg['propostas']['validade_dias'], 7)
            self.assertEqual(cfg['versao'], 5)
            self.assertIn('etapas', bruto)  # espelho para voltar à versão antiga sem perder nada
            n = crm.listar()['oportunidades']
            self.assertEqual(sorted((x['id'], x['etapa'], x['funil_id']) for x in n), [('1', 'Lead', C.FUNIL_PADRAO_ID), ('2', 'Fechou', C.FUNIL_PADRAO_ID)])
            # abrir de novo não muda mais nada
            crm2 = C.CRM(p)
            with crm2.db() as c:
                self.assertEqual(crm2.config(c)['versao'], 5)
        finally:
            shutil.rmtree(d, ignore_errors=True)


class Funis(Base):
    def test_criar_funil_e_oportunidade_nele(self):
        fid = self.novo_funil()
        o = self.get(self.opp(funil_id=fid))
        self.assertEqual((o['funil_id'], o['etapa']), (fid, 'Aberto'))
        o2 = self.get(self.opp(funil_id=fid, etapa='Resolvendo'))
        self.assertEqual(o2['etapa'], 'Resolvendo')

    def test_etapa_de_outro_funil_recusada(self):
        fid = self.novo_funil()
        with self.assertRaises(ValueError):
            self.opp(funil_id=fid, etapa='Proposta')
        with self.assertRaises(ValueError):
            self.opp(etapa='Resolvendo')  # funil padrão não tem
        with self.assertRaises(ValueError):
            self.opp(funil_id='nao_existe')

    def test_mesmo_nome_de_coluna_em_funis_diferentes(self):
        fid = self.novo_funil(ets=('Novo', 'Ganho', 'Perdido'))
        a = self.opp(); b = self.opp(funil_id=fid)
        self.assertEqual((self.get(a)['etapa'], self.get(b)['etapa']), ('Novo', 'Novo'))
        # renomear no funil novo não mexe no padrão
        def m(cfg):
            f = next(x for x in cfg['funis'] if x['id'] == fid); f['etapas'][0]['nome'] = 'Chegou'
        self.configurar(m)
        self.assertEqual(self.get(a)['etapa'], 'Novo'); self.assertEqual(self.get(b)['etapa'], 'Chegou')

    def test_trocar_funil_da_oportunidade(self):
        fid = self.novo_funil()
        o = self.opp(etapa='Proposta')
        self.crm.salvar({'entidade': 'oportunidades', 'acao': 'salvar', 'id': o, 'funil_id': fid})
        r = self.get(o)
        self.assertEqual((r['funil_id'], r['etapa']), (fid, 'Aberto'))
        self.crm.salvar({'entidade': 'oportunidades', 'acao': 'salvar', 'id': o, 'funil_id': C.FUNIL_PADRAO_ID, 'etapa': 'Negociação'})
        self.assertEqual(self.get(o)['etapa'], 'Negociação')
        h = [x['evento'] for x in self.crm.listar()['historico'] if x['registro_id'] == o]
        self.assertTrue(any('mudou do funil' in e for e in h))

    def test_mover_dentro_do_funil_mantem_historico_com_seta(self):
        o = self.opp()
        self.crm.salvar({'entidade': 'oportunidades', 'acao': 'salvar', 'id': o, 'etapa': 'Proposta'})
        self.assertTrue(any(x['evento'].endswith('Novo → Proposta') for x in self.crm.listar()['historico']))

    def test_nao_apagar_funil_com_oportunidade_nem_arquivada(self):
        fid = self.novo_funil()
        o = self.opp(funil_id=fid)
        self.crm.salvar({'entidade': 'oportunidades', 'acao': 'arquivar', 'id': o})
        with self.assertRaises(ValueError):
            self.configurar(lambda cfg: cfg['funis'].__setitem__(slice(None), [f for f in cfg['funis'] if f['id'] != fid]))
        self.crm.salvar({'entidade': 'oportunidades', 'acao': 'restaurar', 'id': o})
        self.crm.salvar({'entidade': 'oportunidades', 'acao': 'salvar', 'id': o, 'funil_id': C.FUNIL_PADRAO_ID})
        self.configurar(lambda cfg: cfg['funis'].__setitem__(slice(None), [f for f in cfg['funis'] if f['id'] != fid]))
        self.assertEqual(len(self.cfg()['funis']), 1)

    def test_nao_apagar_coluna_com_oportunidade_em_funil_novo(self):
        fid = self.novo_funil()
        self.opp(funil_id=fid, etapa='Resolvendo')
        def m(cfg):
            f = next(x for x in cfg['funis'] if x['id'] == fid)
            f['etapas'] = [e for e in f['etapas'] if e['nome'] != 'Resolvendo'] + [dict(id='zz', nome='Outro', tipo='aberta', cor='#008069')]
        with self.assertRaises(ValueError):
            self.configurar(m)

    def test_regras_de_colunas_por_funil(self):
        def ruim(ets):
            def m(cfg):
                cfg['funis'].append({'id': 'x', 'nome': 'X', 'cor': '#000000', 'etapas': ets})
            return m
        for ets in (etapas('A', 'B'), etapas('A', 'Ganho', 'Ganho'), etapas('Ganho', 'Perdido', 'Perdido'), etapas('Ganho', 'Perdido'),
                    [dict(e, nome='A') for e in etapas('A', 'Ganho', 'Perdido')]):
            with self.assertRaises(ValueError, msg=str([e['nome'] for e in ets])):
                self.configurar(ruim(ets))
        with self.assertRaises(ValueError):  # 21 colunas
            self.configurar(ruim([{'id': 'e%d' % i, 'nome': 'C%d' % i, 'tipo': 'aberta', 'cor': '#008069'} for i in range(19)] + etapas('Ganho', 'Perdido')))

    def test_nomes_de_funil_unicos_e_limite(self):
        with self.assertRaises(ValueError):
            self.novo_funil(nome='funil de vendas')
        with self.assertRaises(ValueError):
            self.configurar(lambda cfg: cfg.__setitem__('funis', []))

    def test_funil_padrao(self):
        fid = self.novo_funil()
        def m(cfg): cfg['funil_padrao'] = fid
        self.configurar(m)
        cfg = self.cfg()
        self.assertEqual(cfg['funil_padrao'], fid)
        self.assertEqual([e['nome'] for e in cfg['etapas']], ['Aberto', 'Resolvendo', 'Ganho', 'Perdido'])
        self.assertEqual(self.get(self.opp())['funil_id'], fid)  # nova sem funil informado vai para o padrão
        with self.assertRaises(ValueError):
            self.configurar(lambda cfg: cfg.__setitem__('funil_padrao', 'nada'))

    def test_apagar_funil_padrao_exige_outro(self):
        fid = self.novo_funil()
        def m(cfg):
            cfg['funis'] = [f for f in cfg['funis'] if f['id'] == fid]
        with self.assertRaises(ValueError):
            self.configurar(m)  # padrão antigo sumiu e funil_padrao ainda aponta para ele
        def m2(cfg):
            cfg['funis'] = [f for f in cfg['funis'] if f['id'] == fid]; cfg['funil_padrao'] = fid
        self.configurar(m2)
        self.assertEqual(self.cfg()['funil_padrao'], fid)

    def test_formato_antigo_so_etapas_edita_funil_padrao(self):
        cfg = self.cfg()
        et = etapas('Entrou', 'Ganho', 'Perdido')
        self.crm.salvar({'acao': 'configurar', 'versao': cfg['versao'], 'config': {'etapas': et, 'campos': [], 'empresa': cfg['empresa'], 'propostas': cfg['propostas']}})
        n = self.cfg()
        self.assertEqual([e['nome'] for e in n['funis'][0]['etapas']], ['Entrou', 'Ganho', 'Perdido'])

    def test_versao_conflito(self):
        cfg = self.cfg()
        self.crm.salvar({'acao': 'configurar', 'config': cfg, 'versao': cfg['versao']})
        with self.assertRaises(C.Conflito):
            self.crm.salvar({'acao': 'configurar', 'config': cfg, 'versao': cfg['versao']})

    def test_ordem_dos_funis(self):
        fid = self.novo_funil()
        def m(cfg): cfg['funis'].reverse()
        self.configurar(m)
        cfg = self.cfg()
        self.assertEqual([f['id'] for f in cfg['funis']][0], fid)
        self.assertEqual([f['ordem'] for f in cfg['funis']], [0, 1])

    def test_tipo_etapa(self):
        fid = self.novo_funil()
        cfg = self.cfg()
        self.assertEqual(C.CRM.tipo_etapa(cfg, fid, 'Ganho'), 'ganho')
        self.assertEqual(C.CRM.tipo_etapa(cfg, '', 'Perdido'), 'perdido')
        self.assertEqual(C.CRM.tipo_etapa(cfg, fid, 'Resolvendo'), 'aberta')

    def test_campos_personalizados_continuam(self):
        def m(cfg): cfg['campos'].append({'id': 'c1', 'nome': 'Origem2', 'entidade': 'oportunidades', 'tipo': 'texto', 'opcoes': [], 'ativo': True, 'obrigatorio': False})
        self.configurar(m)
        o = self.opp(extras={'c1': 'ok'})
        self.assertEqual(json.loads(self.get(o)['extras']), {'c1': 'ok'})


if __name__ == '__main__':
    unittest.main()
