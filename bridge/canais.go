package main

// Canais do WhatsApp (@newsletter), Status e listas de transmissão (@broadcast) (2026-12-11).
//
// Antes, a ponte tratava esses chats como contato: sem nome na agenda, gravava o próprio ID ("1203634...") como
// nome e o painel mostrava "+1203634..." como se fosse telefone. Agora:
//   - GetChatName pergunta o nome do canal ao WhatsApp (GetNewsletterInfo), no máximo uma vez a cada
//     canalRetentar por canal quando a consulta falha (cada mensagem do canal passa por GetChatName);
//   - logo depois de conectar, uma única consulta (GetSubscribedNewsletters) preenche o nome de todos os canais seguidos;
//   - ao seguir um canal novo (events.NewsletterJoin) o nome vem no próprio evento;
//   - no histórico, o nome que o celular manda na conversa (Name/DisplayName) vale também para canais e listas;
//   - status@broadcast passa a se chamar "Status" (antes ficava com o número de quem postou o primeiro status).
// Um nome de verdade nunca é trocado; só o vazio ou o ID cru.

import (
	"context"
	"reflect"
	"strings"
	"sync"
	"time"

	"go.mau.fi/whatsmeow"
	"go.mau.fi/whatsmeow/types"
	"go.mau.fi/whatsmeow/types/events"
	waLog "go.mau.fi/whatsmeow/util/log"
)

const canalRetentar = 6 * time.Hour

var (
	canalMu     sync.Mutex
	canalTentou = map[string]time.Time{} // canal -> última consulta que não trouxe nome
)

// ehStatus: o "chat" dos status (stories) dos contatos.
func ehStatus(jid types.JID) bool {
	return jid.Server == types.BroadcastServer && jid.User == types.StatusBroadcastJID.User
}

// nomePendente: o chat ainda não tem nome de verdade (vazio ou o próprio ID).
func nomePendente(name, user string) bool {
	n := strings.TrimSpace(name)
	return n == "" || n == user
}

func nomeDoCanal(meta *types.NewsletterMetadata) string {
	if meta == nil {
		return ""
	}
	return strings.TrimSpace(meta.ThreadMeta.Name.Text)
}

// nomeDaConversa: DisplayName ou Name da conversa do histórico (qualquer tipo de conversa do whatsmeow).
func nomeDaConversa(conversation interface{}) string {
	if conversation == nil {
		return ""
	}
	v := reflect.ValueOf(conversation)
	if v.Kind() != reflect.Ptr || v.IsNil() {
		return ""
	}
	v = v.Elem()
	if v.Kind() != reflect.Struct {
		return ""
	}
	for _, campo := range []string{"DisplayName", "Name"} {
		f := v.FieldByName(campo)
		if f.IsValid() && f.Kind() == reflect.Ptr && !f.IsNil() && f.Elem().Kind() == reflect.String {
			if n := strings.TrimSpace(f.Elem().String()); n != "" {
				return n
			}
		}
	}
	return ""
}

// podeConsultarCanal registra a tentativa e diz se já pode perguntar de novo (marca antes de consultar: várias
// mensagens seguidas do mesmo canal não disparam várias consultas).
func podeConsultarCanal(key string, agora time.Time) bool {
	canalMu.Lock()
	defer canalMu.Unlock()
	if t, ok := canalTentou[key]; ok && agora.Sub(t) < canalRetentar {
		return false
	}
	canalTentou[key] = agora
	return true
}

func esquecerTentativaCanal(key string) {
	canalMu.Lock()
	delete(canalTentou, key)
	canalMu.Unlock()
}

// buscarNomeCanal pergunta o nome do canal ao WhatsApp. Devolve "" quando não deu (tenta de novo depois).
func buscarNomeCanal(client *whatsmeow.Client, jid types.JID, logger waLog.Logger) string {
	if client == nil || jid.Server != types.NewsletterServer {
		return ""
	}
	key := jid.ToNonAD().String()
	if !podeConsultarCanal(key, time.Now()) {
		return ""
	}
	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	meta, err := client.GetNewsletterInfo(ctx, jid.ToNonAD())
	if name := nomeDoCanal(meta); err == nil && name != "" {
		esquecerTentativaCanal(key)
		return name
	}
	logger.Warnf("[canais] sem nome para %s (nova tentativa em %s): %v", key, canalRetentar, err)
	return ""
}

// gravarNomeChat troca só um nome pendente (vazio ou o ID cru). Devolve true quando gravou.
func gravarNomeChat(ms *MessageStore, jid types.JID, name string) bool {
	jid = jid.ToNonAD()
	name = strings.TrimSpace(name)
	if ms == nil || nomePendente(name, jid.User) {
		return false
	}
	res, err := ms.db.Exec(`UPDATE chats SET name = ? WHERE jid = ? AND (name IS NULL OR TRIM(name) = '' OR name = ?)`,
		name, jid.String(), jid.User)
	if err != nil {
		return false
	}
	n, _ := res.RowsAffected()
	return n > 0
}

// nomeChatEspecial: nome de canal, Status ou lista de transmissão. ok=false para contatos e grupos (seguem o caminho antigo).
func nomeChatEspecial(client *whatsmeow.Client, jid types.JID, existente string, conversation interface{}, logger waLog.Logger) (string, bool) {
	switch {
	case ehStatus(jid):
		return "Status", true
	case jid.Server == types.NewsletterServer, jid.Server == types.BroadcastServer:
	default:
		return "", false
	}
	if !nomePendente(existente, jid.User) {
		return existente, true
	}
	if n := nomeDaConversa(conversation); n != "" && n != jid.User {
		return n, true
	}
	if jid.Server == types.NewsletterServer {
		if n := buscarNomeCanal(client, jid, logger); n != "" {
			return n, true
		}
	}
	// lista de transmissão sem nome no histórico: o WhatsApp não tem consulta para o nome; o painel mostra o tipo
	return jid.User, true
}

// atualizarNomesCanais: uma consulta com todos os canais seguidos, logo depois de conectar. A gravação vai para a
// mesma fila das mensagens (enfileirar), para não disputar o banco com elas.
func atualizarNomesCanais(client *whatsmeow.Client, ms *MessageStore, enfileirar func(func()), logger waLog.Logger) {
	runSafely("atualizarNomesCanais", func() {
		time.Sleep(5 * time.Second) // deixa a conexão assentar
		if client == nil || !client.IsConnected() || client.Store.ID == nil {
			return
		}
		ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
		defer cancel()
		lista, err := client.GetSubscribedNewsletters(ctx)
		if err != nil {
			logger.Warnf("[canais] não consegui listar os canais seguidos: %v", err)
			return
		}
		enfileirar(func() {
			n := 0
			for _, meta := range lista {
				if meta != nil && gravarNomeChat(ms, meta.ID, nomeDoCanal(meta)) {
					n++
				}
			}
			logger.Infof("[canais] %d canais seguidos, %d nomes preenchidos", len(lista), n)
		})
	})
}

// handleNewsletterJoin: ao seguir um canal, o nome já vem no evento.
func handleNewsletterJoin(ms *MessageStore, v *events.NewsletterJoin) {
	if v != nil {
		gravarNomeChat(ms, v.ID, nomeDoCanal(&v.NewsletterMetadata))
	}
}
