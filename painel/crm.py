"""CRM do Mark CRM. Persistência transacional e integração autenticada."""
try:
    import uso_conta
except ModuleNotFoundError:
    from painel import uso_conta
import json, os, sqlite3, uuid, re, math, copy
from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
from urllib.parse import urlparse, parse_qs, urlencode
from importlib.util import module_from_spec, spec_from_file_location

_agenda_spec = spec_from_file_location("_mark_agenda", os.path.join(os.path.dirname(__file__), "agenda.py"))
_agenda_mod = module_from_spec(_agenda_spec)
_agenda_spec.loader.exec_module(_agenda_mod)
Agenda = _agenda_mod.Agenda

ETAPAS=('Novo','Em atendimento','Proposta','Negociação','Ganho','Perdido')
MOTIVOS_PERDA=('Preço fora do orçamento','Escolheu um concorrente','Sem retorno','Sem orçamento','Projeto adiado','Fora do perfil')
# [meta-integracao] De onde o contato veio: UTM da página, clique do Facebook (fbclid), clique em anúncio da Meta (ctwa_clid) e o título do anúncio (campanha).
ORIGEM_CAMPOS=('utm_source','utm_medium','utm_campaign','utm_content','utm_term','fbclid','ctwa_clid','campanha')
ORIGEM_LIMITES={'origem':120,'campanha':200,'utm_source':200,'utm_medium':200,'utm_campaign':200,'utm_content':200,'utm_term':200,'fbclid':512,'ctwa_clid':512}
ORIGEM_ANUNCIO='Anúncio (Meta)'
CAMPOS={
 'clientes':('nome','telefone','email','empresa','jid','notas','origem',*ORIGEM_CAMPOS,'responsavel'),
 'oportunidades':('titulo','cliente_id','funil_id','etapa','valor_centavos','responsavel','notas','previsao','motivo_perda'),
 'tarefas':('titulo','cliente_id','prazo','concluida','notas','responsavel','prioridade'),
 'produtos':('nome','descricao','valor_centavos','tipo_item','unidade','recorrente'),
 'propostas':('titulo','cliente_id','status','validade','itens','desconto_centavos','notas'),
 'atividades':('titulo','cliente_id','tipo','notas'),
 'equipe':('nome','email','funcao'),
}
def _etapas_padrao():
 return [{'id':'etapa_'+str(i),'nome':n,'tipo':'ganho' if n=='Ganho' else 'perdido' if n=='Perdido' else 'aberta','cor':'#008069'} for i,n in enumerate(ETAPAS)]
FUNIL_PADRAO_ID='funil_vendas'
def _funil_vendas(etapas=None):
 return {'id':FUNIL_PADRAO_ID,'nome':'Funil de vendas','cor':'#008069','ordem':0,'etapas':etapas if etapas is not None else _etapas_padrao()}
def normalizar_config(cfg):
 # Configuração antiga (só uma lista de colunas) vira um funil; 'etapas' fica como espelho do funil padrão para quem ainda lê o formato antigo.
 cfg=copy.deepcopy(cfg)
 if not isinstance(cfg.get('funis'),list) or not cfg['funis']:cfg['funis']=[_funil_vendas(cfg.get('etapas') or _etapas_padrao())]
 for i,f in enumerate(cfg['funis']):f['ordem']=i;f.setdefault('cor','#008069')
 ids=[f['id'] for f in cfg['funis']]
 if cfg.get('funil_padrao') not in ids:cfg['funil_padrao']=ids[0]
 cfg['etapas']=copy.deepcopy(next(f for f in cfg['funis'] if f['id']==cfg['funil_padrao'])['etapas'])
 # Listas que o próprio cliente define (vazias por padrão): hoje, os motivos de cancelamento de uma cobrança recorrente.
 if not isinstance(cfg.get('listas'),dict):cfg['listas']={}
 if not isinstance(cfg['listas'].get('motivos_cancelamento'),list):cfg['listas']['motivos_cancelamento']=[]
 if not isinstance(cfg['listas'].get('motivos_perda'),list):cfg['listas']['motivos_perda']=[]
 return cfg
CONFIG_PADRAO=normalizar_config({'empresa':{'nome':'','documento':'','email':'','telefone':'','endereco':''},'propostas':{'validade_dias':15,'condicoes':''},'campos':[],'listas':{'motivos_cancelamento':[]},'versao':0})
DEFAULTS={'etapa':'Novo','funil_id':'','valor_centavos':0,'concluida':0,'prioridade':'Normal','status':'Rascunho','itens':[],'desconto_centavos':0,'tipo':'Nota'}
TAREFA_DETALHES = ('tipo', 'situacao', 'conta_origem', 'conversa_jid', 'mensagem_id',
                   'quem_pediu', 'empresa', 'pessoa', 'cliente_nome', 'responsavel_id',
                   'prazo_hora', 'urgencia_manual', 'cobranca')
class Conflito(ValueError):pass
class CRM:
 def __init__(self,path):
  self.path=path
  with self.db() as c:
   c.execute('BEGIN IMMEDIATE')
   c.execute('CREATE TABLE IF NOT EXISTS historico(id INTEGER PRIMARY KEY,entidade TEXT,registro_id TEXT,evento TEXT,em TEXT)')
   c.execute('CREATE TABLE IF NOT EXISTS configuracao(id INTEGER PRIMARY KEY CHECK(id=1),dados TEXT NOT NULL)')
   for t,campos in CAMPOS.items():
    c.execute('CREATE TABLE IF NOT EXISTS '+t+'(id TEXT PRIMARY KEY)')
    existentes={r[1] for r in c.execute('PRAGMA table_info('+t+')')}
    for k in (*campos,'atualizado','arquivado','criado','extras'):
     if k not in existentes:
      tipo='INTEGER DEFAULT 0' if k in ('valor_centavos','concluida','desconto_centavos','arquivado') else "TEXT DEFAULT ''"
      c.execute('ALTER TABLE '+t+' ADD COLUMN '+k+' '+tipo)
   # Compatibilidade com a primeira versão.
   c.execute("UPDATE tarefas SET prioridade='Normal' WHERE prioridade='' OR prioridade IS NULL")
   existentes = {r[1] for r in c.execute('PRAGMA table_info(tarefas)')}
   for k in TAREFA_DETALHES:
    if k not in existentes:
     tipo = 'INTEGER NOT NULL DEFAULT 0' if k == 'cobranca' else "TEXT NOT NULL DEFAULT ''"
     c.execute(f'ALTER TABLE tarefas ADD COLUMN {k} {tipo}')
   c.execute('CREATE INDEX IF NOT EXISTS idx_tarefas_conversa ON tarefas(conversa_jid)')
   # Vários funis: a configuração antiga vira o "Funil de vendas" (padrão) e toda oportunidade (inclusive arquivada) fica nele.
   row=c.execute('SELECT dados FROM configuracao WHERE id=1').fetchone()
   if row and 'funis' not in json.loads(row[0]):
    raw=json.loads(row[0]);novo=normalizar_config(raw);novo['versao']=raw.get('versao',0)+1
    c.execute('UPDATE configuracao SET dados=? WHERE id=1',(json.dumps(novo,ensure_ascii=False),))
    c.execute('INSERT INTO historico(entidade,registro_id,evento,em) VALUES(?,?,?,?)',('configuracao','1','Funis: o funil atual virou "Funil de vendas"',datetime.now(timezone.utc).isoformat()))
   c.execute("UPDATE oportunidades SET funil_id=? WHERE funil_id IS NULL OR funil_id=''",(self.config(c)['funil_padrao'],))
   self.anuncio_da_conversa=None   # função(jids) -> {ctwa_clid, campanha, quando} | None; o painel liga na instalação (ponte QR + API oficial)
 @contextmanager
 def db(self):
  c=sqlite3.connect(self.path,timeout=15);c.row_factory=sqlite3.Row
  c.execute('PRAGMA foreign_keys=ON');c.execute('PRAGMA journal_mode=WAL')
  try:
   with c:yield c
  finally:c.close()
 def listar(self):
  with self.db() as c:
   d={t:[dict(r) for r in c.execute('SELECT '+(
       ','.join(('id', *CAMPOS[t], 'atualizado', 'arquivado', 'criado', 'extras')) if t=='tarefas' else '*'
      )+' FROM '+t+' ORDER BY atualizado DESC')] for t in CAMPOS}
   cfg=self.config(c)
   motivos_perda=self.motivos_perda(c,cfg)
   d['historico']=[dict(r) for r in c.execute('SELECT * FROM historico ORDER BY id DESC LIMIT 500')]
  for t in CAMPOS:
   for item in d[t]:item['extras']=json.loads(item.get('extras') or '{}')
  for p in d['propostas']:
   p['itens']=json.loads(p['itens'] or '[]')
   p['total_centavos']=sum(i['quantidade']*i['valor_centavos'] for i in p['itens'])-p['desconto_centavos']
  return dict(d,etapas=[x['nome'] for x in cfg['etapas']],funis=cfg['funis'],funil_padrao=cfg['funil_padrao'],config=cfg,motivos_perda=motivos_perda,success=True)
 @contextmanager
 def _gravacao(self, entidade, conexao):
  with (self.db() if conexao is None else nullcontext(conexao)) as c:
   if conexao is None:c.execute('BEGIN IMMEDIATE')
   with (uso_conta.conferir_contatos(self,c) if entidade=='clientes' else nullcontext()):
    yield c
 def salvar(self,d,conexao=None):
  if d.get('acao')=='configurar':return self.configurar(d)
  if d.get('acao')=='salvar_oportunidade_com_contato':return self.salvar_oportunidade_com_contato(d)
  t=d.get('entidade')
  if not isinstance(t,str) or t not in CAMPOS:raise ValueError('Tipo de registro inválido')
  acao=d.get('acao','salvar');ident=str(d.get('id') or uuid.uuid4());agora=datetime.now(timezone.utc).isoformat()
  with self._gravacao(t, conexao) as c:
   antes=c.execute('SELECT * FROM '+t+' WHERE id=?',(ident,)).fetchone()
   if d.get('id') and not antes:raise ValueError('Registro não encontrado')
   if antes and d.get('versao') and d['versao']!=antes['atualizado']:raise Conflito('O registro foi alterado. Atualize a página antes de salvar.')
   if acao in ('arquivar','restaurar'):
    if not antes:raise ValueError('Registro não encontrado')
    c.execute('UPDATE '+t+' SET arquivado=?,atualizado=? WHERE id=?',(int(acao=='arquivar'),agora,ident))
    evento='Arquivado' if acao=='arquivar' else 'Restaurado'
   elif acao=='salvar':
    cfg=self.config(c)
    vals={k:d.get(k,antes[k] if antes else DEFAULTS.get(k,'')) for k in CAMPOS[t]}
    if t=='clientes':
     # Rastreamento de origem: edição que não traz o campo (ou traz vazio) mantém o que já estava gravado; o valor é cortado no limite.
     vals.update({k:(str(d.get(k) or '').strip()[:ORIGEM_LIMITES[k]] or (str(antes[k] or '').strip() if antes else '')) for k in ORIGEM_CAMPOS})
     if t=='clientes' and not antes and vals['jid']:   # contato novo de conversa que veio de anúncio da Meta já nasce com a origem
      vals.update({k:v for k,v in self.origem_da_conversa([vals['jid']]).items() if not str(vals.get(k) or '').strip()})
    if t=='oportunidades':
     fid=d.get('funil_id') or (antes['funil_id'] if antes and antes['funil_id'] else '') or cfg['funil_padrao']
     funil=next((f for f in cfg['funis'] if f['id']==fid),None) if isinstance(fid,str) else None
     if not funil:raise ValueError('Funil inválido')
     funil_antes=next((f for f in cfg['funis'] if f['id']==(antes['funil_id'] or cfg['funil_padrao'])),None) if antes else None
     mudou_funil=bool(antes) and funil_antes is not None and funil_antes['id']!=fid
     vals['funil_id']=fid
     if 'etapa' not in d and (not antes or mudou_funil):vals['etapa']=next(x['nome'] for x in funil['etapas'] if x['tipo']=='aberta')
    if antes and antes['arquivado']:raise ValueError('Restaure o registro antes de editar')
    for k,v in vals.items():
     if k in ('valor_centavos','concluida','desconto_centavos','itens'):continue
     if v is None and k=='cliente_id':continue
     if not isinstance(v,str) or len(v)>10000:raise ValueError('Campo inválido: '+k)
     vals[k]=v.strip()
    obrig='nome' if t in ('clientes','produtos','equipe') else 'titulo'
    if not vals[obrig] or len(vals[obrig])>200:raise ValueError('Informe '+obrig+' (até 200 caracteres)')
    if 'cliente_id' in vals:
     vals['cliente_id']=vals['cliente_id'] or None
     if vals['cliente_id'] and not c.execute('SELECT id FROM clientes WHERE id=? AND arquivado=0',(vals['cliente_id'],)).fetchone():raise ValueError('Selecione um cliente ativo')
    for k in ('prazo','previsao','validade'):
     if vals.get(k):
      try:datetime.strptime(vals[k],'%Y-%m-%d')
      except ValueError:raise ValueError('Data inválida: '+k)
    for k in ('valor_centavos','desconto_centavos'):
     if k in vals and (type(vals[k]) is not int or not 0<=vals[k]<=100000000000):raise ValueError('Valor inválido')
    if t=='clientes':
     if vals['jid'] and not re.fullmatch(r'[0-9]{5,25}@(s\.whatsapp\.net|lid|g\.us)',vals['jid']):raise ValueError('Conversa inválida')
     if vals['jid'] and c.execute('SELECT id FROM clientes WHERE jid=? AND id<>? AND arquivado=0',(vals['jid'],ident)).fetchone():raise ValueError('Essa conversa já está vinculada a um cliente')
    if t=='oportunidades' and vals['etapa'] not in [x['nome'] for x in funil['etapas']]:raise ValueError('Etapa inválida neste funil')
    if t=='oportunidades' and d.get('novo_motivo_perda') is True:
     motivo=vals['motivo_perda']
     if not motivo or len(motivo)>80:raise ValueError('Digite um motivo da perda com até 80 caracteres')
     existente=next((m for m in self.motivos_perda(c,cfg) if m.casefold()==motivo.casefold()),None)
     vals['motivo_perda']=existente or motivo
     if not existente:
      cfg['listas']['motivos_perda'].append(motivo)
      cfg['versao']+=1
      c.execute('INSERT INTO configuracao(id,dados) VALUES(1,?) ON CONFLICT(id) DO UPDATE SET dados=excluded.dados',
                (json.dumps(cfg,ensure_ascii=False),))
    if t=='tarefas':
     if vals['concluida'] not in (0,1):raise ValueError('Situação inválida')
     if vals['prioridade'] not in ('Baixa','Normal','Alta','Urgente'):raise ValueError('Prioridade inválida')
     if antes:
      if vals['concluida'] != antes['concluida']:vals['situacao'] = 'feita' if vals['concluida'] else 'a_fazer'
      if vals['prazo'] != antes['prazo']:vals['prazo_hora'] = ''
      if vals['responsavel'] != antes['responsavel']:vals['responsavel_id'] = ''
      if vals['prioridade'] != antes['prioridade']:vals['urgencia_manual'] = vals['prioridade']
    if t=='propostas':
     if vals['status'] not in ('Rascunho','Enviada','Aceita','Recusada'):raise ValueError('Situação inválida')
     itens=vals['itens'];itens=json.loads(itens) if isinstance(itens,str) else itens
     if not isinstance(itens,list) or not 1<=len(itens)<=100:raise ValueError('Inclua de 1 a 100 itens')
     limpos=[]
     for i in itens:
      if not isinstance(i,dict) or not isinstance(i.get('nome'),str) or not i['nome'].strip() or len(i['nome'])>200:raise ValueError('Descrição do item inválida')
      if type(i.get('quantidade')) is not int or not 1<=i['quantidade']<=10000:raise ValueError('Quantidade inválida')
      if type(i.get('valor_centavos')) is not int or not 0<=i['valor_centavos']<=100000000:raise ValueError('Preço inválido')
      limpos.append({k:i[k] for k in ('nome','quantidade','valor_centavos')})
     if vals['desconto_centavos']>sum(i['quantidade']*i['valor_centavos'] for i in limpos):raise ValueError('Desconto maior que o total')
     vals['itens']=json.dumps(limpos,ensure_ascii=False)
    if t=='produtos':
     if vals['tipo_item'] not in ('product','service'):vals['tipo_item']='product' if (antes and not antes['tipo_item']) else 'service'
     if vals['unidade'] not in ('','month','hour','project','once','year','week'):raise ValueError('Unidade de cobrança inválida')
     if vals['tipo_item']=='service' and not vals['unidade']:vals['unidade']='month'
     if vals['recorrente'] not in ('','1'):raise ValueError('Recorrência inválida')
    if t=='atividades' and vals['tipo'] not in ('Nota','Ligação','Reunião','Retorno'):raise ValueError('Tipo inválido')
    vals['extras']=json.dumps(self.validar_extras(t,d.get('extras'),antes,cfg),ensure_ascii=False)
    cols=tuple(vals)+('atualizado',);args=tuple(vals.values())+(agora,)
    if antes:c.execute('UPDATE '+t+' SET '+','.join(k+'=?' for k in cols)+' WHERE id=?',args+(ident,))
    else:c.execute('INSERT INTO '+t+'(id,criado,'+','.join(cols)+') VALUES('+','.join('?' for _ in range(len(cols)+2))+')',(ident,agora)+args)
    evento=('Criado: ' if not antes else 'Atualizado: ')+vals[obrig]
    if antes and t=='oportunidades' and mudou_funil:evento=vals['titulo']+': mudou do funil '+funil_antes['nome']+' para '+funil['nome']+' ('+vals['etapa']+')'
    elif antes and t=='oportunidades' and antes['etapa']!=vals['etapa']:evento=vals['titulo']+': '+antes['etapa']+' → '+vals['etapa']
   else:raise ValueError('Ação inválida')
   c.execute('INSERT INTO historico(entidade,registro_id,evento,em) VALUES(?,?,?,?)',(t,ident,evento,agora))
  return {'success':True,'id':ident}

 def cliente_da_conversa(self,c,jids):
  placeholders=','.join('?' for _ in jids)
  return c.execute('SELECT * FROM clientes WHERE arquivado=0 AND jid IN ('+placeholders+
                   ') ORDER BY (jid=?) DESC, atualizado DESC LIMIT 1', (*jids,jids[0])).fetchone()

 @staticmethod
 def cliente_por_telefone(c,numero):
  """Cliente ativo pelo telefone (últimos 10 dígitos): para quem foi cadastrado sem conversa vinculada."""
  numero=re.sub(r'\D','',str(numero or ''))
  if len(numero)<10:return None
  return next((r for r in c.execute('SELECT * FROM clientes WHERE arquivado=0 ORDER BY atualizado DESC')
               if re.sub(r'\D','',r['telefone'] or '')[-10:]==numero[-10:]),None)

 def origem_da_conversa(self,jids,valores=None,anuncio=None):
  """Valores de origem a gravar no cliente da conversa: os que vieram de fora (webhook, formulário) e, se a conversa começou num
  anúncio da Meta (QR ou API oficial), origem "Anúncio (Meta)", campanha (título do anúncio) e ctwa_clid. O que veio de fora tem
  prioridade. Só chaves com valor; quem grava é completar_origem, que nunca sobrescreve campo preenchido."""
  out={k:re.sub(r'[\x00-\x08\x0b-\x1f\x7f]','',str(v or '')).strip()[:ORIGEM_LIMITES[k]] for k,v in (valores or {}).items() if k in ORIGEM_LIMITES}
  if anuncio is None and self.anuncio_da_conversa:
   try:anuncio=self.anuncio_da_conversa(jids)
   except Exception:anuncio=None
  if anuncio:
   for k,v in (('origem',ORIGEM_ANUNCIO),('campanha',anuncio.get('campanha')),('ctwa_clid',anuncio.get('ctwa_clid'))):
    v=re.sub(r'[\x00-\x08\x0b-\x1f\x7f]','',str(v or '')).strip()[:ORIGEM_LIMITES[k]]
    if v and not out.get(k):out[k]=v
  return out

 def completar_origem(self,c,cliente,valores):
  """Grava no cliente só os campos de origem que ainda estão vazios. Devolve True se gravou algo."""
  novo={k:v for k,v in valores.items() if v and k in ORIGEM_LIMITES and not str(cliente[k] or '').strip()}
  if not novo:return False
  agora=datetime.now(timezone.utc).isoformat()
  c.execute('UPDATE clientes SET '+','.join(k+'=?' for k in novo)+',atualizado=? WHERE id=?',(*novo.values(),agora,cliente['id']))
  c.execute('INSERT INTO historico(entidade,registro_id,evento,em) VALUES(?,?,?,?)',('clientes',cliente['id'],'Origem: '+' · '.join(novo.values())[:200],agora))
  return True

 def registrar_anuncio(self,jids,telefone='',anuncio=None,conexao=None):
  """Clique em anúncio da Meta chegou para esta conversa: preenche a origem do cliente já cadastrado (pela conversa ou pelo telefone)."""
  valores=self.origem_da_conversa(jids,anuncio=anuncio)
  if not valores:return False
  with (self.db() if conexao is None else nullcontext(conexao)) as c:
   if conexao is None:c.execute('BEGIN IMMEDIATE')
   r=self.cliente_da_conversa(c,list(jids)) or (self.cliente_por_telefone(c,telefone) if telefone else None)
   return self.completar_origem(c,r,valores) if r else False

 def motivos_perda(self,c,cfg):
  historico=[r[0] for r in c.execute("SELECT DISTINCT motivo_perda FROM oportunidades WHERE motivo_perda<>'' ORDER BY motivo_perda")]
  motivos={}
  for nome in [*MOTIVOS_PERDA,*cfg['listas']['motivos_perda'],*historico]:
   if isinstance(nome,str) and nome.strip():motivos.setdefault(nome.strip().casefold(),nome.strip())
  return list(motivos.values())

 @staticmethod
 def validar_email_contato(email):
  if not isinstance(email,str) or (email.strip() and (len(email.strip())>254 or not re.fullmatch(r'[^\s@]+@[^\s@]+',email.strip()))):
   raise ValueError('Informe um e-mail válido')

 def salvar_oportunidade_com_contato(self,d):
  contato=d.get('dados_contato')
  if d.get('entidade')!='oportunidades' or not isinstance(contato,dict):
   raise ValueError('Dados de contato inválidos')
  cli={k:contato[k] for k in ('email','telefone') if k in contato}
  if 'email' in cli:self.validar_email_contato(cli['email'])
  cid=d.get('cliente_id')
  if not isinstance(cid,str) or not cid:raise ValueError('Selecione um cliente ativo')
  with self.db() as c:
   c.execute('BEGIN IMMEDIATE')
   atual=c.execute('SELECT id,email,telefone,atualizado FROM clientes WHERE id=? AND arquivado=0',(cid,)).fetchone()
   if not atual:raise ValueError('Selecione um cliente ativo')
   if any(atual[k]!=v for k,v in cli.items()):
    if contato.get('versao')!=atual['atualizado']:raise Conflito('O contato do cliente mudou. Reabra o formulário antes de salvar.')
    self.salvar(dict(cli,id=cid,entidade='clientes'),c)
   return self.salvar(dict(d,acao='salvar'),c)

 def contexto_conversa(self,jids):
  with self.db() as c:
   cfg=self.config(c)
   row=self.cliente_da_conversa(c,jids)
   cliente=dict(row) if row else None
   cid=cliente['id'] if cliente else ''
   telefone=next((j.split('@')[0] for j in jids if j.endswith('@s.whatsapp.net')),'')
   local=c.execute('SELECT nome,telefone,email,empresa FROM agenda_contatos WHERE jid IN ('+
                   ','.join('?' for _ in jids)+') OR (telefone<>\'\' AND telefone=?) OR (crm_id<>\'\' AND crm_id=?) '+
                   'ORDER BY (crm_id<>\'\' AND crm_id=?) DESC, rowid DESC LIMIT 1', (*jids,telefone,cid,cid)).fetchone()
   oportunidades=[dict(r) for r in c.execute('SELECT id,titulo,funil_id,etapa,valor_centavos,responsavel FROM oportunidades WHERE cliente_id=? AND arquivado=0 ORDER BY atualizado DESC',(cid,))] if cliente else []
   tarefas=[dict(r) for r in c.execute('SELECT titulo,prazo FROM tarefas WHERE cliente_id=? AND arquivado=0 AND concluida=0 ORDER BY prazo',(cid,))] if cliente else []
   equipe=[r['nome'] for r in c.execute('SELECT nome FROM equipe WHERE arquivado=0 ORDER BY nome')]
   motivos_perda=self.motivos_perda(c,cfg)
  if cliente:cliente['extras']=json.loads(cliente['extras'] or '{}')
  contato=dict(local) if local else {}
  contato['telefone']=contato.get('telefone') or telefone
  return dict(success=True,cliente=cliente,contato=contato,oportunidades=oportunidades,tarefas=tarefas,
              config=cfg,equipe=equipe,motivos_perda=motivos_perda)

 def criar_oportunidade_conversa(self,d,jids):
  cliente=d.get('cliente')
  oportunidade=d.get('oportunidade')
  if not isinstance(cliente,dict) or not isinstance(oportunidade,dict):
   raise ValueError('Informe os dados do cliente e da oportunidade')
  self.validar_email_contato(cliente.get('email',''))
  cli={k:cliente[k] for k in (*CAMPOS['clientes'],'extras') if k in cliente and k!='jid'}
  op={k:oportunidade[k] for k in (*CAMPOS['oportunidades'],'extras') if k in oportunidade and k!='cliente_id'}
  if oportunidade.get('novo_motivo_perda') is True:op['novo_motivo_perda']=True
  with self.db() as c:
   c.execute('BEGIN IMMEDIATE')
   valores=self.origem_da_conversa(jids)   # anúncio da Meta na conversa: vai para o cliente novo ou já cadastrado
   atual=self.cliente_da_conversa(c,jids)
   if (atual['id'] if atual else '')!=(d.get('cliente_id') or ''):
    raise Conflito('O vínculo com o cliente mudou. Reabra o formulário antes de salvar.')
   if atual:
    if c.execute('SELECT 1 FROM oportunidades WHERE cliente_id=? AND arquivado=0 LIMIT 1',(atual['id'],)).fetchone():
     raise Conflito('Esta conversa já tem uma oportunidade. Reabra a lista para consultá-la.')
    if d.get('versao_cliente')!=atual['atualizado']:
     raise Conflito('Os dados do cliente mudaram. Reabra o formulário antes de salvar.')
    cid=atual['id']
    extras=self.validar_extras('clientes',cli.get('extras'),atual,self.config(c))
    campos_mudaram=any(atual[k]!=v for k,v in cli.items() if k!='extras')
    if campos_mudaram or extras!=json.loads(atual['extras'] or '{}'):
     self.salvar(dict(cli,id=cid,entidade='clientes'),c)
   else:
    cid=self.salvar(dict(cli,jid=jids[0],entidade='clientes'),c)['id']
   if valores:self.completar_origem(c,c.execute('SELECT * FROM clientes WHERE id=?',(cid,)).fetchone(),valores)
   resultado=self.salvar(dict(op,cliente_id=cid,entidade='oportunidades'),c)
  return dict(resultado,cliente_id=cid)

 def config(self,c):
  row=c.execute('SELECT dados FROM configuracao WHERE id=1').fetchone()
  return normalizar_config(json.loads(row[0])) if row else copy.deepcopy(CONFIG_PADRAO)
 def configurar(self,d):
  novo=d.get('config')
  if not isinstance(novo,dict):raise ValueError('Configuração inválida')
  with self.db() as c:
   c.execute('BEGIN IMMEDIATE');old=self.config(c)
   if d.get('versao')!=old['versao']:raise Conflito('As configurações mudaram. Atualize antes de salvar.')
   campos=novo.get('campos');funis_in=novo.get('funis')
   if funis_in is None or (funis_in==old['funis'] and 'etapas' in novo and novo['etapas']!=old['etapas']):
    # Formato antigo: só as colunas, que valem para o funil padrão.
    funis_in=copy.deepcopy(old['funis'])
    next(f for f in funis_in if f['id']==old['funil_padrao'])['etapas']=novo.get('etapas')
   if not isinstance(funis_in,list) or not 1<=len(funis_in)<=20:raise ValueError('Use de 1 a 20 funis')
   fids=set();fnomes=set();funis=[]
   for f in funis_in:
    if not isinstance(f,dict):raise ValueError('Funil inválido')
    fid=f.get('id');fnome=f.get('nome','').strip() if isinstance(f.get('nome'),str) else '';fcor=f.get('cor','#008069')
    if not isinstance(fid,str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}',fid) or fid in fids:raise ValueError('Identificador de funil inválido')
    if not fnome or len(fnome)>60 or fnome.casefold() in fnomes:raise ValueError('Os nomes dos funis devem ser únicos (até 60 letras)')
    if not isinstance(fcor,str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',fcor):raise ValueError('Cor de funil inválida')
    fids.add(fid);fnomes.add(fnome.casefold())
    funis.append(dict(id=fid,nome=fnome,cor=fcor,ordem=len(funis),etapas=self.validar_etapas(f.get('etapas'),fnome)))
   padrao=novo.get('funil_padrao',old['funil_padrao'])
   if padrao not in fids:raise ValueError('Escolha qual funil será o padrão')
   oldf={f['id']:f for f in old['funis']};newf={f['id']:f for f in funis};renames={}
   destinos=self.destinos_colunas(d.get('destinos_colunas',[]),oldf,newf)
   for fid,of in oldf.items():
    if fid not in newf:
     if c.execute('SELECT 1 FROM oportunidades WHERE funil_id=? LIMIT 1',(fid,)).fetchone():raise ValueError('Mova as oportunidades do funil '+of['nome']+' antes de apagá-lo (incluindo arquivadas)')
     continue
    byid={e['id']:e for e in newf[fid]['etapas']};nomes_novos={e['nome'] for e in newf[fid]['etapas']}
    for e in of['etapas']:
     if e['id'] not in byid:
      destino=destinos.get((fid,e['id']))
      if destino:
       renames.setdefault(fid,{})[e['nome']]=byid[destino]['nome']
       continue
      if e['nome'] not in nomes_novos and c.execute('SELECT 1 FROM oportunidades WHERE funil_id=? AND etapa=? LIMIT 1',(fid,e['nome'])).fetchone():raise ValueError('Mova as oportunidades da coluna '+e['nome']+' (funil '+of['nome']+') antes de removê-la (incluindo arquivadas)')
     elif e['nome']!=byid[e['id']]['nome']:renames.setdefault(fid,{})[e['nome']]=byid[e['id']]['nome']
   if not isinstance(campos,list) or len(campos)>100:raise ValueError('Limite de 100 campos')
   fields=[];seen=set();oldfields={f['id']:f for f in old['campos']}
   for f in campos:
    if not isinstance(f,dict):raise ValueError('Campo inválido')
    id=f.get('id');label=f.get('nome','').strip();entity=f.get('entidade');tipo=f.get('tipo')
    if not isinstance(id,str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}',id) or id in seen:raise ValueError('Identificador de campo inválido')
    if entity not in CAMPOS or not label or len(label)>80 or tipo not in ('texto','numero','data','selecao','booleano'):raise ValueError('Definição de campo inválida')
    if id in oldfields and (oldfields[id]['tipo']!=tipo or oldfields[id]['entidade']!=entity):raise ValueError('Crie outro campo para mudar o tipo ou módulo; os dados existentes serão preservados')
    opts=f.get('opcoes',[])
    if not isinstance(opts,list) or len(opts)>50 or any(not isinstance(x,str) or not x.strip() or len(x)>100 for x in opts):raise ValueError('Opções inválidas')
    opts=list(dict.fromkeys(x.strip() for x in opts))
    if tipo=='selecao' and not opts:raise ValueError('Informe as opções da lista')
    if type(f.get('ativo',True)) is not bool or type(f.get('obrigatorio',False)) is not bool:raise ValueError('Estado de campo inválido')
    if id in oldfields and tipo=='selecao' and set(oldfields[id]['opcoes'])-set(opts):
     removed=set(oldfields[id]['opcoes'])-set(opts)
     for row in c.execute('SELECT extras FROM '+entity):
      if json.loads(row[0] or '{}').get(id) in removed:raise ValueError('Uma opção removida ainda está em uso')
    seen.add(id);fields.append(dict(id=id,nome=label,entidade=entity,tipo=tipo,opcoes=opts,ativo=f.get('ativo',True),obrigatorio=f.get('obrigatorio',False)))
   # Campos removidos ficam inativos para preservar valores e permitir reativação.
   fields.extend(dict(f,ativo=False) for f in old['campos'] if f['id'] not in seen)
   empresa=novo.get('empresa',{});proposal=novo.get('propostas',{})
   if not isinstance(empresa,dict) or not isinstance(proposal,dict):raise ValueError('Dados da empresa inválidos')
   company={}
   for k in CONFIG_PADRAO['empresa']:
    v=empresa.get(k,'')
    if not isinstance(v,str) or len(v)>500:raise ValueError('Dados da empresa longos demais')
    company[k]=v.strip()
   days=proposal.get('validade_dias',15);terms=proposal.get('condicoes','')
   if type(days) is not int or not 1<=days<=365 or not isinstance(terms,str) or len(terms)>10000:raise ValueError('Padrões de proposta inválidos')
   motivos=old['listas']['motivos_cancelamento']
   if isinstance(novo.get('listas'),dict) and 'motivos_cancelamento' in novo['listas']:
    motivos=novo['listas']['motivos_cancelamento']
    if not isinstance(motivos,list) or len(motivos)>30 or any(not isinstance(m,str) or not m.strip() or len(m.strip())>80 for m in motivos):raise ValueError('Motivos de cancelamento: até 30, de até 80 letras cada')
    motivos=[m.strip() for m in motivos]
    if len({m.casefold() for m in motivos})!=len(motivos):raise ValueError('Motivos de cancelamento repetidos')
   cfg=normalizar_config(dict(empresa=company,propostas=dict(validade_dias=days,condicoes=terms),funis=funis,funil_padrao=padrao,campos=fields,listas=dict(old['listas'],motivos_cancelamento=motivos),versao=old['versao']+1))
   agora=datetime.now(timezone.utc).isoformat()
   for fid,mp in renames.items():
    cases=' '.join('WHEN ? THEN ?' for _ in mp);slots=','.join('?' for _ in mp)
    args=[v for pair in mp.items() for v in pair]+[agora,fid,*mp]
    c.execute('UPDATE oportunidades SET etapa=CASE etapa '+cases+' END, atualizado=? WHERE funil_id=? AND etapa IN ('+slots+')',args)
   c.execute('INSERT INTO configuracao(id,dados) VALUES(1,?) ON CONFLICT(id) DO UPDATE SET dados=excluded.dados',(json.dumps(cfg,ensure_ascii=False),))
   c.execute('INSERT INTO historico(entidade,registro_id,evento,em) VALUES(?,?,?,?)',('configuracao','1','Configurações atualizadas',datetime.now(timezone.utc).isoformat()))
  return {'success':True,'config':cfg}
 @staticmethod
 def destinos_colunas(lista,antigos,atuais):
  if not isinstance(lista,list) or len(lista)>400:raise ValueError('Lista de destinos de colunas inválida')
  destinos={}
  for item in lista:
   if not isinstance(item,dict):raise ValueError('Destino de coluna inválido')
   fid,origem,destino=(item.get(k) for k in ('funil_id','origem_id','destino_id'))
   if not all(isinstance(x,str) for x in (fid,origem,destino)) or fid not in antigos or fid not in atuais:
    raise ValueError('Escolha uma coluna de destino no mesmo funil')
   antigas={e['id'] for e in antigos[fid]['etapas']};novas={e['id'] for e in atuais[fid]['etapas']}
   if origem not in antigas or origem in novas or destino not in novas or (fid,origem) in destinos:
    raise ValueError('A coluna de origem deve ser removida e o destino deve ficar no funil')
   destinos[fid,origem]=destino
  return destinos
 def validar_etapas(self,etapas,funil=''):
  if not isinstance(etapas,list) or not 3<=len(etapas)<=20:raise ValueError('Use de 3 a 20 colunas'+(' no funil '+funil if funil else ''))
  ids=set();nomes=set();clean=[]
  for e in etapas:
   if not isinstance(e,dict):raise ValueError('Coluna inválida')
   id=e.get('id');nome=e.get('nome','').strip() if isinstance(e.get('nome'),str) else '';tipo=e.get('tipo');cor=e.get('cor','#008069')
   if not isinstance(id,str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}',id) or id in ids:raise ValueError('Identificador de coluna inválido')
   if not nome or len(nome)>60 or nome.casefold() in nomes:raise ValueError('Os nomes das colunas devem ser únicos'+(' (funil '+funil+')' if funil else ''))
   if tipo not in ('aberta','ganho','perdido') or not isinstance(cor,str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',cor):raise ValueError('Tipo ou cor de coluna inválidos')
   ids.add(id);nomes.add(nome.casefold());clean.append(dict(id=id,nome=nome,tipo=tipo,cor=cor))
  if sum(e['tipo']=='ganho' for e in clean)!=1 or sum(e['tipo']=='perdido' for e in clean)!=1 or not any(e['tipo']=='aberta' for e in clean):raise ValueError('Mantenha uma coluna ganha, uma perdida e pelo menos uma aberta'+(' no funil '+funil if funil else ''))
  return clean
 @staticmethod
 def tipo_etapa(cfg,funil_id,nome):
  f=next((x for x in cfg['funis'] if x['id']==(funil_id or cfg['funil_padrao'])),None)
  return next((e['tipo'] for e in (f['etapas'] if f else []) if e['nome']==nome),'aberta')
 def validar_extras(self,t,novos,antes,cfg):
  result=json.loads(antes['extras'] or '{}') if antes else {}
  if novos is not None:
   if not isinstance(novos,dict):raise ValueError('Campos personalizados inválidos')
   allowed={f['id'] for f in cfg['campos'] if f['entidade']==t and f['ativo']}
   if any(k not in allowed for k in novos):raise ValueError('Campo personalizado indisponível; atualize a tela')
   result.update(novos)
  for f in cfg['campos']:
   if f['entidade']!=t or not f['ativo']:continue
   v=result.get(f['id'])
   if v is None or v=='':
    if f['obrigatorio']:raise ValueError('Preencha o campo '+f['nome'])
    continue
   tipo=f['tipo']
   if tipo in ('texto','data','selecao') and (not isinstance(v,str) or len(v)>5000):raise ValueError('Valor inválido: '+f['nome'])
   if tipo=='numero' and (type(v) not in (int,float) or not math.isfinite(v)):raise ValueError('Número inválido: '+f['nome'])
   if tipo=='booleano' and type(v) is not bool:raise ValueError('Seleção inválida: '+f['nome'])
   if tipo=='selecao' and v not in f['opcoes']:raise ValueError('Opção inválida: '+f['nome'])
   if tipo=='data':
    try:datetime.strptime(v,'%Y-%m-%d')
    except ValueError:raise ValueError('Data inválida: '+f['nome'])
  return result

def instalar_crm(Handler,g):
 crm=CRM(os.path.join(g['AQUI'],'crm.db'));anterior_get,anterior_post=Handler.do_GET,Handler.do_POST
 agenda=Agenda(crm,g)
 # Expose live domain objects for explicitly scoped service API routes.
 g['_crm_domain']=crm;g['_agenda_domain']=agenda
 def jids_conversa(jid):
  if not isinstance(jid,str) or not re.fullmatch(r'[0-9]{5,25}@(s\.whatsapp\.net|lid|g\.us)',jid):
   raise ValueError('Conversa inválida')
  resolver=g.get('jids_da_conversa')
  jids=[jid,*(resolver(jid) if resolver else [])]
  if jid.endswith('@lid') and g.get('carregar_nomes'):
   _, lid2pn=g['carregar_nomes']()
   telefone=str(lid2pn.get(jid.split('@')[0]) or '')
   if re.fullmatch(r'[0-9]{5,25}',telefone):jids.append(telefone+'@s.whatsapp.net')
  return list(dict.fromkeys(jids))
 def atribuicao(self):
  usuarios=g['usuarios_do_painel']()
  quem=getattr(self,'_ac_quem',None)
  eu=g['_acessos_mod'].resumo_eu(quem)
  nome=(usuarios[0] if usuarios else '') if eu.get('tipo')=='dono' else eu.get('nome','')
  atual=next((u for u in usuarios if u.casefold()==nome.casefold()),'')
  if eu.get('crm_escopo')=='proprio':usuarios=[atual] if atual else []
  return dict(usuarios=usuarios,usuario_atual=atual,pode_criar=eu.get('niveis',{}).get('crm',0)>=2)
 def get(self):
  p=urlparse(self.path).path
  if p not in ('/crm','/crm.html','/modulos/funil','/api/crm','/api/crm/contatos','/api/contatos'):return anterior_get(self)
  if not self.portaria(False):return
  if p in ('/crm','/crm.html') or (p=='/modulos/funil' and self.headers.get('Sec-Fetch-Dest')=='document'):
   origem=parse_qs(urlparse(self.path).query)
   destino={'modulo':'crm', **{k:origem[k][0] for k in ('jid','nome','acao','cliente','oportunidade') if k in origem}}
   return self.enviar(302,b'','text/plain',{'Location':'/?'+urlencode(destino),'Cache-Control':'no-store'})
  if p=='/api/contatos':
   q=parse_qs(urlparse(self.path).query)
   try:
    origem=q.get('origem',['agenda'])[0]
    if origem not in ('agenda','todos','crm'):raise ValueError('Filtro inválido')
    filtros={k:q.get(k,[''])[0] for k in ('vinculo','whatsapp','local','email','empresa','pais','ddd','conversa','atividade','etiqueta','ordem')}
    return self.json(agenda.listar(q.get('q',[''])[0],origem,int(q.get('pagina',['1'])[0]),q.get('atualizar',[''])[0]=='1',filtros))
   except ValueError as e:return self.json({'success':False,'erro':str(e)},400)
   except (OSError,sqlite3.Error):return self.json({'success':False,'erro':'Agenda indisponível. Tente novamente.'},503)
  if p=='/api/crm':
   q=parse_qs(urlparse(self.path).query)
   if 'conversa' in q:
    try:return self.json(dict(crm.contexto_conversa(jids_conversa(q['conversa'][0])),**atribuicao(self)))
    except ValueError as e:return self.json({'success':False,'erro':str(e)},400)
    except (OSError,sqlite3.Error):return self.json({'success':False,'erro':'Não foi possível carregar o cliente'},503)
   return self.json(crm.listar())
  if p=='/api/crm/contatos':
   try:
    d=g['api_chats']();chats=d if isinstance(d,list) else d.get('chats',[])
    return self.json({'success':True,'contatos':[{'jid':x['jid'],'nome':x.get('nome',''),'telefone':x.get('tel','')} for x in chats if x.get('tipo')=='individual']})
   except Exception:return self.json({'success':False,'erro':'Não foi possível carregar os contatos'},503)
  with open(os.path.join(g['AQUI'],'crm_modulo.tpl'),encoding='utf-8-sig') as f:html=f.read()
  with open(os.path.join(g['AQUI'],'dialogos_painel.tpl'),encoding='utf-8-sig') as f:html=html.replace('<!-- DIALOGOS_PAINEL -->',f.read(),1)
  html=html.replace('__WA_ACCOUNT_ID__',g['CONTA_ID'])
  self.enviar(200,html,'text/html; charset=utf-8',{'Content-Security-Policy':g['csp_com_scripts'](html)})
 def post(self):
  p=urlparse(self.path).path
  if p not in ('/api/crm','/api/contatos'):return anterior_post(self)
  if not self.portaria(True):return
  try:
   n=int(self.headers.get('Content-Length','0'))
   if not 0<n<=400000:
    self.close_connection=True;return self.json({'success':False,'erro':'Corpo inválido'},400)
   d=json.loads(self.rfile.read(n))
   if not isinstance(d,dict):raise ValueError('Corpo inválido')
   if p=='/api/contatos':
    result=agenda.salvar(d)
    if g.get('_nomes_cache'):g['_nomes_cache']['t']=0   # o nome novo aparece já na lista de conversas
   elif d.get('acao')=='criar_oportunidade_conversa':
    atrib=atribuicao(self)
    if not atrib['pode_criar']:return self.json({'success':False,'erro':'Seu perfil não pode criar oportunidades.'},403)
    for chave in ('cliente','oportunidade'):
     registro=d.get(chave)
     if not isinstance(registro,dict):raise ValueError('Informe os dados do cliente e da oportunidade')
     if chave=='cliente' and d.get('cliente_id') and 'responsavel' not in registro:continue
     nome=registro.get('responsavel') or atrib['usuario_atual']
     if nome not in atrib['usuarios']:raise ValueError('Selecione um usuário ativo como responsável.')
     registro['responsavel']=nome
    result=crm.criar_oportunidade_conversa(d,jids_conversa(d.get('jid')))
   else:result=crm.salvar(d)
   if p=='/api/crm' and result.get('success') and d.get('entidade')=='produtos' and g.get('gestao_mod'):
    try:g['gestao_mod'].sync_from_crm(result.get('id'))   # catálogo único: o item salvo aqui vai para a Gestão
    except Exception:pass
   if p=='/api/crm' and result.get('success') and g.get('_emit_integracao'):g['_emit_integracao']('crm.updated',{'id':result.get('id')})
   return self.json(result)
  except Conflito as e:return self.json({'success':False,'erro':str(e)},409)
  except PermissionError:return self.json({'success':False,'erro':'Catálogo indisponível. Confira o módulo Estoque em Configurações.','sem_permissao':True},403)
  except (ValueError,TypeError) as e:return self.json({'success':False,'erro':str(e)},400)
  except sqlite3.Error:return self.json({'success':False,'erro':'Falha ao salvar o registro'},500)
 Handler.do_GET,Handler.do_POST=get,post
