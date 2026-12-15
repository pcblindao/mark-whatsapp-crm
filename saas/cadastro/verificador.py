import json
import logging
import re
import subprocess
from emails import ASSINAR, boas_vindas, data_brasilia, enviar
from regras import ErroCadastro, validar_identidade, validar_slug
from servico import DIA, GRATIS, HORA, MINUTO, daqui_a_12_meses

FALHAS = (OSError, subprocess.SubprocessError, ValueError, KeyError, ErroCadastro)

def buscar(cadastro, slug):
    with cadastro.conexao() as conn:
        return conn.execute("SELECT * FROM cadastros WHERE slug=?", (slug,)).fetchone()


def criar_conta(cadastro, row):
    validar_identidade(dict(row))
    if not re.fullmatch(r"pbkdf2_sha256\$600000\$[0-9a-f]{32}\$[0-9a-f]{64}", row["senha_hash"] or ""):
        raise ValueError("Formato inválido de senha")
    entrada = json.dumps({
        "pedido": row["token_hash"], "email": row["email"], "empresa": row["empresa"],
        "nome": row["nome"], "senha_hash": row["senha_hash"],
    }, ensure_ascii=False)
    plano = row["plano_inicial"]
    cadastro.markctl.executar("novo", row["slug"], "--plano", plano, "--cadastro-stdin", entrada=entrada)
    vence = None if plano == GRATIS else cadastro.agora() + DIA
    with cadastro.conexao(escrita=True) as conn:
        conn.execute(
            """UPDATE cadastros SET estado=?, trial_expira_em=?, senha_hash=NULL,
               boas_vindas_pendente=1 WHERE id=?""",
            (plano, vence, row["id"]),
        )


def enviar_boas_vindas(cadastro, row):
    vence = row["trial_expira_em"]
    if vence is None or cadastro.agora() < vence:
        boas_vindas(cadastro.mailer, row["email"], cadastro.config.origem, vence)
    with cadastro.conexao(escrita=True) as conn:
        conn.execute("UPDATE cadastros SET boas_vindas_pendente=0 WHERE id=?", (row["id"],))


def preparar_plano(cadastro, row):
    if not 1 <= row["numeros"] <= 999 or not 0 <= row["armazenamento_extra"] <= 999:
        raise ValueError("Adicionais inválidos")
    cadastro.markctl.executar(
        "preparar-assinatura", row["slug"], "--plano", "essencial", "--numeros", str(row["numeros"]),
        "--armazenamento-extra", str(row["armazenamento_extra"]),
    )
    with cadastro.conexao(escrita=True) as conn:
        conn.execute("UPDATE cadastros SET pedido_preparado_em=? WHERE id=?", (cadastro.agora(), row["id"]))


def processar_fila(cadastro):
    with cadastro.conexao() as conn:
        candidato = conn.execute(
            """SELECT slug FROM cadastros WHERE proxima_tentativa<=? AND (
                estado='criando' OR (estado IN ('teste', 'gratis') AND boas_vindas_pendente=1)
                                 OR (estado IN ('teste', 'bloqueado') AND numeros IS NOT NULL
                                       AND pedido_preparado_em IS NULL))
                ORDER BY estado='criando', verificado_em, id LIMIT 1""",
            (cadastro.agora(),),
        ).fetchone()
    if not candidato:
        return False
    slug = candidato["slug"]
    with cadastro.operacao():
        row = buscar(cadastro, slug)
        if not row or row["proxima_tentativa"] > cadastro.agora():
            return True
        try:
            validar_slug(slug)
            if row["estado"] == "criando":
                criar_conta(cadastro, row)
                row = buscar(cadastro, slug)
            if row["estado"] in ("teste", "bloqueado") and row["numeros"] is not None and row["pedido_preparado_em"] is None:
                preparar_plano(cadastro, row)
            if row["estado"] in ("teste", GRATIS) and row["boas_vindas_pendente"]:
                enviar_boas_vindas(cadastro, row)
        except FALHAS as error:
            logging.error("Fila de cadastro: ação %s falhou para %s (%s)", row["estado"], slug, type(error).__name__)
            with cadastro.conexao(escrita=True) as conn:
                conn.execute("UPDATE cadastros SET proxima_tentativa=? WHERE id=?", (cadastro.agora() + MINUTO, row["id"]))
    return True


def atualizar_prazos(cadastro):
    agora = cadastro.agora()
    cadastro.limpar()
    with cadastro.conexao() as conn:
        slugs = [row[0] for row in conn.execute(
            """SELECT slug FROM cadastros
                WHERE (estado='teste' AND (pedido_preparado_em IS NOT NULL OR trial_expira_em<=?
                    OR (avisado_em IS NULL AND trial_expira_em<=?)))
                   OR estado='encerrando'
                   OR (estado='bloqueado' AND (
                       pedido_preparado_em IS NOT NULL OR bloqueio_avisado_em IS NULL
                       OR exclusao_prevista_em IS NULL
                       OR (aviso_exclusao_em IS NULL AND exclusao_prevista_em<=?)
                       OR (exclusao_prevista_em<=? AND aviso_exclusao_em<=?)))
                ORDER BY trial_expira_em""",
            (agora, agora + 2 * HORA, agora + DIA, agora, agora - DIA),
        )]
    falhas = 0
    for slug in slugs:
        with cadastro.operacao():
            try:
                atualizar_conta(cadastro, slug)
            except FALHAS as error:
                falhas += 1
                logging.error("Verificação de cadastro falhou para %s (%s)", slug, type(error).__name__)
    return falhas


def sincronizar_pagamento(cadastro, row):
    if row["pedido_preparado_em"] is None or not cadastro.cobranca.convertido(row["slug"]):
        return False
    # O Asaas marca a conversão antes de o markctl concluir a reativação.
    ativo = cadastro.config.tenants / row["slug"] / "assinatura-ativa"
    try:
        dados = ativo.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return True
    if dados != f"essencial\t{row['numeros']}\t{row['armazenamento_extra']}":
        raise ValueError("Recursos aplicados divergem do plano pago")
    with cadastro.conexao(escrita=True) as conn:
        conn.execute(
            """UPDATE cadastros SET estado='pago', pago_em=?, trial_expira_em=NULL,
            exclusao_prevista_em=NULL, aviso_exclusao_em=NULL,
            link_checkout_hash=NULL, link_checkout_expira_em=NULL WHERE id=?""",
            (cadastro.agora(), row["id"]),
        )
    return True


def atualizar_conta(cadastro, slug):
    validar_slug(slug)
    row = buscar(cadastro, slug)
    if not row or row["estado"] not in ("teste", "bloqueado", "encerrando") or sincronizar_pagamento(cadastro, row):
        return
    agora = cadastro.agora()
    vence = row["trial_expira_em"]
    if row["estado"] == "teste" and agora >= vence:
        cadastro.markctl.executar("suspender", slug, "--motivo", "teste-expirado")
        suspenso = cadastro.agora()
        with cadastro.conexao(escrita=True) as conn:
            conn.execute(
                "UPDATE cadastros SET estado='bloqueado', suspenso_em=?, exclusao_prevista_em=? WHERE slug=?",
                (suspenso, suspenso + cadastro.config.prazo_exclusao_dias * DIA, slug),
            )
        row = buscar(cadastro, slug)

    link = ASSINAR
    if row["estado"] == "teste" and vence - 2 * HORA <= agora < vence and not row["avisado_em"]:
        enviar(cadastro.mailer, row["email"], "Seu teste do Mark CRM termina em breve",
               ["Seu teste termina em até 2 horas."], "Assinar o plano Essencial pelo WhatsApp", link)
        with cadastro.conexao(escrita=True) as conn:
            conn.execute("UPDATE cadastros SET avisado_em=? WHERE slug=?", (agora, slug))
    elif row["estado"] == "bloqueado":
        verificar_encerramento(cadastro, row, link)
    elif row["estado"] == "encerrando":
        excluir_teste(cadastro, row)


def verificar_encerramento(cadastro, row, link):
    agora = cadastro.agora()
    prazo = row["exclusao_prevista_em"]
    if prazo is None:
        # Bases anteriores já registravam a data da suspensão.
        suspenso = row["suspenso_em"] if row["suspenso_em"] is not None else agora
        prazo = suspenso + cadastro.config.prazo_exclusao_dias * DIA
        with cadastro.conexao(escrita=True) as conn:
            conn.execute("UPDATE cadastros SET exclusao_prevista_em=? WHERE id=?", (prazo, row["id"]))
    if row["bloqueio_avisado_em"] is None:
        exclusao = data_brasilia(max(prazo, agora + DIA))
        enviar(cadastro.mailer, row["email"], "Seu teste do Mark CRM terminou", [
            "Seu teste de 24 horas terminou e o painel foi bloqueado.",
            f"Sem pagamento confirmado, a conta e os dados do painel serão excluídos a partir de {exclusao}.",
        ], "Assinar o plano Essencial pelo WhatsApp", link)
        with cadastro.conexao(escrita=True) as conn:
            conn.execute("UPDATE cadastros SET bloqueio_avisado_em=? WHERE id=?", (cadastro.agora(), row["id"]))

    aviso = row["aviso_exclusao_em"]
    agora = cadastro.agora()
    if aviso is None and agora >= prazo - DIA:
        exclusao = data_brasilia(max(prazo, agora + DIA))
        enviar(cadastro.mailer, row["email"], "Aviso final sobre sua conta do Mark CRM", [
            f"Sem pagamento confirmado, a conta e os dados do painel serão excluídos a partir de {exclusao}.",
        ], "Assinar o plano Essencial pelo WhatsApp", link)
        aviso = cadastro.agora()
        with cadastro.conexao(escrita=True) as conn:
            conn.execute("UPDATE cadastros SET aviso_exclusao_em=? WHERE id=?", (aviso, row["id"]))

    if aviso is not None and cadastro.agora() >= max(prazo, aviso + DIA):
        excluir_teste(cadastro, row)


def excluir_teste(cadastro, row):
    slug = row["slug"]
    if not cadastro.cobranca.confirmar_exclusao(slug):
        return
    pedido = row["token_hash"]
    if not re.fullmatch(r"[a-f0-9]{64}", pedido):
        raise ValueError("Pedido de teste inválido")
    with cadastro.conexao(escrita=True) as conn:
        conn.execute("UPDATE cadastros SET estado='encerrando' WHERE id=?", (row["id"],))
    cadastro.markctl.executar("excluir", slug, "--confirmar", slug, "--definitivo", "--pedido", pedido)
    with cadastro.conexao(escrita=True) as conn:
        conn.execute(
            "INSERT INTO testes_encerrados (slug_hash, email_hash, whatsapp_hash, expira_em) VALUES (?, ?, ?, ?)",
            (cadastro.digest("slug", slug), cadastro.digest("email", row["email"]), row["whatsapp_hash"],
             daqui_a_12_meses(cadastro.agora())),
        )
        conn.execute("DELETE FROM cadastros WHERE id=?", (row["id"],))
