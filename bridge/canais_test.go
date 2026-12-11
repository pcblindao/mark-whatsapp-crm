package main

import (
	"path/filepath"
	"testing"
	"time"

	"go.mau.fi/whatsmeow/proto/waHistorySync"
	"go.mau.fi/whatsmeow/types"
	waLog "go.mau.fi/whatsmeow/util/log"
	"google.golang.org/protobuf/proto"
)

// IDs fictícios
var (
	canalFicticio = types.NewJID("120363000000000001", types.NewsletterServer)
	listaFicticia = types.NewJID("1700000000", types.BroadcastServer)
)

func TestNomeChatEspecial(t *testing.T) {
	log := waLog.Noop
	casos := []struct {
		nome      string
		jid       types.JID
		existente string
		conversa  interface{}
		quer      string
		ok        bool
	}{
		{"status vira Status", types.StatusBroadcastJID, "111222333444555", nil, "Status", true},
		{"canal com nome bom mantém", canalFicticio, "Ofertas Exemplo", nil, "Ofertas Exemplo", true},
		{"canal com ID cru usa nome do histórico", canalFicticio, canalFicticio.User,
			&waHistorySync.Conversation{ID: proto.String(canalFicticio.String()), Name: proto.String("Canal Exemplo")}, "Canal Exemplo", true},
		{"canal sem nome e sem ponte fica com o ID", canalFicticio, "", nil, canalFicticio.User, true},
		{"lista usa nome do histórico", listaFicticia, "",
			&waHistorySync.Conversation{ID: proto.String(listaFicticia.String()), Name: proto.String("Clientes VIP")}, "Clientes VIP", true},
		{"contato segue o caminho antigo", types.NewJID("5511900000000", types.DefaultUserServer), "", nil, "", false},
		{"grupo segue o caminho antigo", types.NewJID("120363000000000002", types.GroupServer), "", nil, "", false},
	}
	for _, c := range casos {
		got, ok := nomeChatEspecial(nil, c.jid, c.existente, c.conversa, log)
		if got != c.quer || ok != c.ok {
			t.Errorf("%s: got (%q, %v), quer (%q, %v)", c.nome, got, ok, c.quer, c.ok)
		}
	}
}

func TestGravarNomeChatSoTrocaNomePendente(t *testing.T) {
	ms, err := NewMessageStoreAt(filepath.Join(t.TempDir(), "messages.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer ms.Close()
	outro := types.NewJID("120363000000000003", types.NewsletterServer)
	if err := ms.StoreChat(canalFicticio.String(), canalFicticio.User, time.Now()); err != nil {
		t.Fatal(err)
	}
	if err := ms.StoreChat(outro.String(), "Nome Escolhido", time.Now()); err != nil {
		t.Fatal(err)
	}
	if !gravarNomeChat(ms, canalFicticio, "Canal Exemplo") {
		t.Fatal("deveria preencher o nome do canal com ID cru")
	}
	if gravarNomeChat(ms, outro, "Outro Nome") {
		t.Fatal("não pode trocar um nome de verdade")
	}
	if gravarNomeChat(ms, canalFicticio, canalFicticio.User) {
		t.Fatal("não pode gravar o ID cru como nome")
	}
	var n string
	_ = ms.db.QueryRow("SELECT name FROM chats WHERE jid = ?", canalFicticio.String()).Scan(&n)
	if n != "Canal Exemplo" {
		t.Fatalf("nome gravado = %q", n)
	}
}

func TestConsultaDeCanalTemIntervalo(t *testing.T) {
	k := "120363000000000009@newsletter"
	defer esquecerTentativaCanal(k)
	agora := time.Now()
	if !podeConsultarCanal(k, agora) {
		t.Fatal("primeira consulta deveria ser liberada")
	}
	if podeConsultarCanal(k, agora.Add(time.Minute)) {
		t.Fatal("não pode consultar de novo logo em seguida")
	}
	if !podeConsultarCanal(k, agora.Add(canalRetentar+time.Second)) {
		t.Fatal("depois do intervalo deveria consultar de novo")
	}
}
