# Módulo Hotel: especificação e contrato

Para hotéis e pousadas que atendem pelo WhatsApp. A recepção vê os quartos livres, responde com o preço certo,
segura o quarto por um prazo e confirma depois de conferir o sinal. O agente de IA consulta os mesmos dados.

## Regras que nenhuma parte pode quebrar

1. O Hotel vem ligado por padrão. Somente em Configurações → Módulos o administrador pode desligar ou religar o módulo para o número selecionado.
2. O servidor calcula preço e disponibilidade. A IA nunca inventa, soma ou dá desconto.
3. A IA nunca confirma reserva nem pagamento. Só uma pessoa confirma. A pré-reserva pela IA é opção separada, desligada por padrão.
4. Um quarto nunca tem duas ocupações na mesma noite. Verificar e gravar na mesma transação (`BEGIN IMMEDIATE`).
5. Nenhuma mensagem automática sai sem a pessoa criar e ligar a automação no módulo Automações.
6. Dinheiro em centavos inteiros. Datas `AAAA-MM-DD`. A noite da saída fica livre (`entrada <= noite < saida`). Fuso `g["CAD_TZ"]`.
7. Documento de hóspede é dado pessoal: mascarado nas listas, fora de logs, fora do contexto da IA e nunca enviado ao provedor de IA.
8. Repositório público: só dados fictícios, sem segredos, e-mails do dono ou nomes de clientes.

## Arquivos e responsáveis

| Parte | Arquivos exclusivos | Arquivos compartilhados (só o trecho indicado) |
| --- | --- | --- |
| A. Reservas | `painel/hotel.py`, `tests/test_hotel.py` | `painel/server.py`: instalação do módulo; `painel/acessos.py`: área e rotas; `painel/saas_catalogo.json` |
| B. Tela | `painel/hotel.tpl`, `tests/hotel_preview.py` | `painel/index.html`: menu, janela e controle exclusivo em Configurações → Módulos |
| C. Agente de IA | `painel/hotel_agente.py`, `tests/test_hotel_agente.py` | `painel/agentes.py`, `painel/agentes.html`, `tests/test_agentes.py` |
| D. Canais e estadia | `painel/hotel_canais.py`, `painel/hotel_estadia.py`, `tests/test_hotel_canais.py`, `tests/test_hotel_estadia.py` | `painel/server.py`: gatilhos de Automações (`FX_GATILHOS`) |

`README.md`, `painel/novidades.json` e a integração ficam com o orquestrador.

## Dados (`hotel.db` em `g["AQUI"]`, criado e migrado só por `hotel.py`)

- `config`: linha única com JSON. Campos e padrões: `ativo` true, `nome` "", `checkin` "14:00", `checkout` "12:00", `sinal_pct` 30,
  `prazo_min` 120, `crianca_gratis_ate` 5, `pix_chave`, `pix_nome`, `pix_cidade`, `politica` "", `avaliacao_url` "", `ia_pre_reserva` false.
- `tipos`: `id, nome, descricao, ocupacao_base, capacidade, aceita_pet, diaria_cent, adulto_extra_cent, crianca_cent, pet_cent, comodidades(JSON), ativo`.
  Os três adicionais são por noite.
- `quartos`: `id, tipo_id, nome, limpeza(limpo|sujo|limpando|manutencao), ativo`.
- `fotos`: `id, tipo_id, arquivo, legenda, ordem`. Arquivos em `hotel_fotos/`, até 12 por tipo e 1 MB cada, validados com Pillow.
- `tarifas`: `id, nome, tipo_id(NULL = todos), inicio, fim(inclusive), dias(JSON, 0 = segunda), diaria_cent, min_noites, prioridade, ativo`.
- `reservas`: `id, codigo(curto, único), quarto_id, tipo_id, jid, nome, telefone, adultos, criancas(JSON de idades), pets, entrada, saida, status,
  origem(recepcao|ia|canal), expira_em(epoch), total_cent, sinal_cent, detalhe(JSON), observacoes, chave(única, idempotência), criado, alterado, autor`.
- `bloqueios`: `id, quarto_id, inicio, fim(exclusivo), motivo, canal_id, uid`.
- `pagamentos`: `id, reserva_id, valor_cent, forma, em, autor, estornado_em, chave(única)`.
- `hospedes`: `id, reserva_id, nome, nascimento, documento_tipo, documento(cifrado), nacionalidade, telefone, email`.
- `pedidos`: `id, reserva_id, quarto_id, tipo(limpeza|manutencao|enxoval|alimentacao|outro), descricao, status(aberto|fazendo|feito), responsavel, criado, alterado`.
- `canais`: `id, quarto_id, nome, url(cifrada), token_saida, ultima_ok, ultimo_erro, ativo`.
- `historico`: `id, entidade, registro_id, evento, autor, em`.

Estados: `pre_reserva -> confirmada -> hospedado -> finalizada`; saídas `cancelada`, `expirada`, `nao_compareceu`.
Ocupam o quarto: `confirmada`, `hospedado` e `pre_reserva` com `expira_em` no futuro. A conta não depende de rotina de limpeza.

Um quarto em manutenção fica fora das cotações e de novas reservas, mesmo com cotação anterior. As reservas existentes permanecem válidas. Finalizar uma estadia mantém a manutenção até a equipe alterar o estado do quarto.

## Preço de cada noite

1. Vale a tarifa ativa que cobre a noite, o dia da semana e o tipo. Desempate: maior `prioridade`, tarifa do tipo antes da geral, menor período, maior `id`.
2. Sem tarifa, vale `tipos.diaria_cent`.
3. Mínimo de noites: o maior entre as noites da estadia.
4. Criança com idade até `crianca_gratis_ate` não paga, mas conta na capacidade. As outras pagam `crianca_cent`.
5. Adultos acima de `ocupacao_base` pagam `adulto_extra_cent`. Pet só se `aceita_pet`.
6. Sinal = total × `sinal_pct`, arredondado para cima em centavo.

## Contrato Python

`hotel.instalar(Handler, g)` cria `g["_hotel"]`, objeto com:

- `ativo() -> bool`, `config() -> dict`, `db()` (contexto com transação e `row_factory`)
- `cotar(entrada, saida, adultos, criancas=(), pets=0) -> {"opcoes":[{"tipo_id","nome","descricao","livres","noites","total_cent","sinal_cent","noites_detalhe":[{"data","cent","tarifa"}]}], "motivos":[{"tipo_id","nome","motivo"}]}`
- `pre_reservar(dados, autor, origem, chave) -> reserva` (a mesma `chave` devolve a mesma reserva)
- `mudar_status(id, status, autor, motivo="") -> reserva`; `registrar_pagamento(id, valor_cent, forma, autor, chave) -> reserva`
- `pix(id) -> {"copia_cola","valor_cent","recebedor"}` (BR Code estático com CRC16, sinal em aberto)
- `fotos(tipo_id) -> [{"caminho","legenda"}]`
- `ao_mudar(fn)`: chama `fn(evento, reserva)` depois do commit. Falha de um ouvinte não desfaz a reserva.
- Erros esperados: `hotel.Problema(mensagem, status=400)`.

`hotel.py` importa `hotel_canais`, `hotel_estadia` e `hotel_agente` se existirem e chama `instalar(Handler, g, hotel)` de cada um.
`hotel_canais` e `hotel_estadia` expõem `acoes_get` e `acoes_post`: dicionários `{acao: (nivel_minimo, funcao(dados, autor))}`.

## Rotas

- `GET /modulos/hotel`: tela. Mesmo padrão de portaria e CSP de `prospeccao.py`, sem recursos externos.
- `GET /api/hotel?acao=...` e `POST /api/hotel` com `{"acao": ..., ...}`. Resposta `{"success": true, ...}` ou `{"success": false, "erro": "..."}`.
- `GET /api/hotel/foto?id=...` e `GET /hotel/ical/<token>.ics` (pública, só ocupado/livre, sem dado de hóspede).
- Na exportação iCal, se o calendário não estiver no número principal, o painel consulta os outros números configurados localmente. Cada consulta aceita até 2 MB e não segue redirecionamentos. Se todos responderem 404, o painel guarda por até 60 segundos apenas o hash do caminho para evitar buscas repetidas. Uma falha de conexão permite nova consulta imediata.

| GET | Devolve | Nível |
| --- | --- | --- |
| `estado` | `ativo, config, permissoes{ver,editar,gerir}, resumo{chegadas,saidas,hospedados,pre_reservas,livres_hoje,pedidos}` | 1 |
| `mapa` (`inicio`, `dias` até 60) | `quartos[], reservas[], bloqueios[]` | 1 |
| `cotar` (`entrada, saida, adultos, criancas=3,8, pets`) | retorno de `cotar` | 1 |
| `reservas` (`status, busca, pagina`) / `reserva` (`id`) | lista / ficha com `pagamentos, hospedes, pedidos, historico` | 1 |
| `cadastro` | `tipos[], quartos[], tarifas[], fotos[]` | 1 |
| `pix` (`id`) | retorno de `pix` | 2 |
| `pedidos`, `canais` (parte D) | listas | 1 / 3 |

| POST | Nível |
| --- | --- |
| `pre_reservar`, `reserva_editar`, `status`, `pagamento`, `hospede_salvar`, `bloquear`, `desbloquear`, `limpeza`, `pedido_salvar` (D) | 2 |
| `config`, `tipo_salvar`, `quarto_salvar`, `tarifa_salvar`, `foto_salvar`, `foto_apagar`, `pagamento_estornar`, `hospede_documento`, `canal_salvar`, `canal_sincronizar`, `canal_apagar` (D) | 3 |

Área de acesso `hotel`: 1 consultar, 2 reservar e atender, 3 configurar, tarifas, estornos e documentos. Funções que já existem começam com 0; Gestor tem 3.

## Agente de IA

Com o módulo ligado e a opção "Consultar quartos e preços" marcada no agente, o modelo pode devolver:
`{"acao":"consultar_quartos","entrada","saida","adultos","criancas":[],"pets"}`, `{"acao":"enviar_fotos","tipo_id"}` ou
`{"acao":"pre_reservar","tipo_id","entrada","saida","adultos","criancas","pets","nome"}`. O servidor valida, executa e chama o modelo de novo com o resultado.
No máximo 2 ações por mensagem. Faltou data ou número de pessoas: pergunta. Valores no texto que não vieram do resultado: passa para uma pessoa.
`pre_reservar` exige `ia_pre_reserva`, modo automático, cotação já apresentada na conversa e aceite do hóspede. No modo revisão nada é reservado nem enviado.
Áudio: usa a transcrição que já existe no painel. Sem transcrição disponível, passa para uma pessoa, como hoje.

## Canais e estadia

- iCal de entrada e saída por quarto (Booking, Airbnb e outros). Só HTTPS e endereço público, com a proteção contra rede interna que o painel já usa. Limite de tamanho e tempo.
- Conflito com reserva existente nunca apaga nada: registra o bloqueio, marca o conflito e avisa na tela.
- Falha ou arquivo inválido mantém os bloqueios anteriores. A tela avisa que iCal não é imediato e não leva preço.
- Gatilhos novos em Automações: pré-reserva criada, reserva confirmada, véspera da chegada, dia da saída e dias após a saída. Cada evento dispara uma vez por reserva.

## Fora desta versão (dependem de contrato ou credencial)

Confirmação automática de Pix por banco, tarifas e reservas pela API da Booking/Airbnb, envio oficial da ficha de hóspedes e emissão automática de nota fiscal.
