package main

import (
	"bytes"
	"fmt"
	"image"
	"image/jpeg"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"go.mau.fi/whatsmeow/proto/waCommon"
	"go.mau.fi/whatsmeow/proto/waE2E"
	"go.mau.fi/whatsmeow/proto/waHistorySync"
	"go.mau.fi/whatsmeow/proto/waWeb"
	"go.mau.fi/whatsmeow/types"
	"go.mau.fi/whatsmeow/types/events"
	waLog "go.mau.fi/whatsmeow/util/log"
	"google.golang.org/protobuf/encoding/protowire"
	"google.golang.org/protobuf/proto"
)

var fixtureChat = types.NewJID("100000000000001", types.HiddenUserServer)

func fixtureInfo(id string) types.MessageInfo {
	return types.MessageInfo{
		MessageSource: types.MessageSource{Chat: fixtureChat, Sender: fixtureChat},
		ID:            id, Timestamp: time.Date(2026, 12, 11, 16, 0, 0, 0, time.UTC),
	}
}

func fixtureMessageStore(t *testing.T) *MessageStore {
	t.Helper()
	store, err := NewMessageStoreAt(filepath.Join(t.TempDir(), "messages.db"))
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { store.Close() })
	info := fixtureInfo("")
	if err := store.StoreChat(info.Chat.String(), "Contato fictício", info.Timestamp); err != nil {
		t.Fatal(err)
	}
	return store
}

func fixtureImage() *waE2E.ImageMessage {
	return &waE2E.ImageMessage{
		DirectPath: proto.String("/v/foto.enc?ccb=teste&oh=assinatura-ficticia"),
		MediaKey:   bytes.Repeat([]byte{1}, 32), FileSHA256: bytes.Repeat([]byte{2}, 32),
		FileEncSHA256: bytes.Repeat([]byte{3}, 32), FileLength: proto.Uint64(123),
	}
}

func fixtureProduct(img *waE2E.ImageMessage) *waE2E.ProductMessage {
	return &waE2E.ProductMessage{Product: &waE2E.ProductMessage_ProductSnapshot{
		ProductImage: img, Title: proto.String("Notebook de demonstração"), Description: proto.String("SSD de 256 GB"),
		CurrencyCode: proto.String("BRL"), PriceAmount1000: proto.Int64(1_249_900), SalePriceAmount1000: proto.Int64(1_199_900),
	}}
}

func deliverFixture(t *testing.T, store *MessageStore, id string, msg *waE2E.Message, logger waLog.Logger) {
	t.Helper()
	payload, err := proto.Marshal(msg)
	if err != nil {
		t.Fatal(err)
	}
	var received waE2E.Message
	if err := proto.Unmarshal(payload, &received); err != nil {
		t.Fatal(err)
	}
	evt := (&events.Message{Info: fixtureInfo(id), RawMessage: &received}).UnwrapRaw()
	handleMessage(nil, store, evt, logger)
}

func TestRecebeFormatosDoWhatsApp(t *testing.T) {
	store := fixtureMessageStore(t)
	img := fixtureImage()
	video := &waE2E.VideoMessage{
		URL: proto.String("https://mmg.whatsapp.net/v/video.enc"), Caption: proto.String("Vídeo fictício"),
		MediaKey: img.MediaKey, FileSHA256: img.FileSHA256, FileEncSHA256: img.FileEncSHA256, FileLength: img.FileLength,
	}
	header := &waE2E.InteractiveMessage_Header{Title: proto.String("Oferta"), Media: &waE2E.InteractiveMessage_Header_ImageMessage{ImageMessage: img}}
	body := &waE2E.InteractiveMessage_Body{Text: proto.String("Escolha uma opção")}
	cases := []struct {
		id   string
		msg  *waE2E.Message
		text string
		kind string
	}{
		{"produto", &waE2E.Message{ProductMessage: fixtureProduct(img)}, "Notebook de demonstração\nR$ 1.249,90\nPreço promocional: R$ 1.199,90\nSSD de 256 GB", "image"},
		{"album", &waE2E.Message{AlbumMessage: &waE2E.AlbumMessage{ExpectedImageCount: proto.Uint32(1), ExpectedVideoCount: proto.Uint32(1)}}, "Álbum · Imagens: 1 · Vídeos: 1", ""},
		{"filho-foto", &waE2E.Message{AssociatedChildMessage: &waE2E.FutureProofMessage{Message: &waE2E.Message{
			EphemeralMessage: &waE2E.FutureProofMessage{Message: &waE2E.Message{ImageMessage: img}},
		}}}, "", "image"},
		{"filho-video", &waE2E.Message{AssociatedChildMessage: &waE2E.FutureProofMessage{Message: &waE2E.Message{VideoMessage: video}}}, "Vídeo fictício", "video"},
		{"redondo", &waE2E.Message{PtvMessage: video}, "Vídeo fictício", "video"},
		{"modelo", &waE2E.Message{TemplateMessage: &waE2E.TemplateMessage{HydratedTemplate: &waE2E.TemplateMessage_HydratedFourRowTemplate{
			Title: &waE2E.TemplateMessage_HydratedFourRowTemplate_ImageMessage{ImageMessage: img}, HydratedContentText: proto.String("Modelo de teste"),
		}}}, "Modelo de teste", "image"},
		{"modelo-antigo", &waE2E.Message{TemplateMessage: &waE2E.TemplateMessage{Format: &waE2E.TemplateMessage_FourRowTemplate_{
			FourRowTemplate: &waE2E.TemplateMessage_FourRowTemplate{
				Title: &waE2E.TemplateMessage_FourRowTemplate_ImageMessage{ImageMessage: img}, Content: &waE2E.HighlyStructuredMessage{Params: []string{"Informação do modelo"}},
			},
		}}}, "Modelo do WhatsApp\nInformação do modelo", "image"},
		{"interativa", &waE2E.Message{InteractiveMessage: &waE2E.InteractiveMessage{Body: body, Header: header}}, "Oferta\nEscolha uma opção", "image"},
		{"carrossel", &waE2E.Message{InteractiveMessage: &waE2E.InteractiveMessage{
			InteractiveMessage: &waE2E.InteractiveMessage_CarouselMessage_{CarouselMessage: &waE2E.InteractiveMessage_CarouselMessage{
				Cards: []*waE2E.InteractiveMessage{{Header: header, Body: body}},
			}},
		}}, "Oferta\nEscolha uma opção", "image"},
		{"botoes", &waE2E.Message{ButtonsMessage: &waE2E.ButtonsMessage{
			Header: &waE2E.ButtonsMessage_ImageMessage{ImageMessage: img}, ContentText: proto.String("Veja a imagem"),
			Buttons: []*waE2E.ButtonsMessage_Button{{ButtonText: &waE2E.ButtonsMessage_Button_ButtonText{DisplayText: proto.String("Ver detalhes")}}},
		}}, "Veja a imagem\nVer detalhes", "image"},
		{"lista", &waE2E.Message{ListMessage: &waE2E.ListMessage{Title: proto.String("Opções"), Sections: []*waE2E.ListMessage_Section{
			{Title: proto.String("Categoria"), Rows: []*waE2E.ListMessage_Row{{Title: proto.String("Acessório")}}},
		}}}, "Opções\nCategoria\nAcessório", ""},
		{"evento", &waE2E.Message{EventMessage: &waE2E.EventMessage{
			Name: proto.String("Feira de teste"), Description: proto.String("Entrada gratuita"), Location: &waE2E.LocationMessage{Name: proto.String("Auditório")},
		}}, "Evento — Feira de teste\nEntrada gratuita\nAuditório", ""},
		{"capa-evento", &waE2E.Message{EventCoverImage: &waE2E.FutureProofMessage{Message: &waE2E.Message{ImageMessage: img}}}, "", "image"},
		{"grupo-status", &waE2E.Message{GroupStatusMessageV2: &waE2E.FutureProofMessage{Message: &waE2E.Message{Conversation: proto.String("Aviso do grupo")}}}, "Aviso do grupo", ""},
		{"view-once", &waE2E.Message{AssociatedChildMessage: &waE2E.FutureProofMessage{Message: &waE2E.Message{
			ViewOnceMessageV2Extension: &waE2E.FutureProofMessage{Message: &waE2E.Message{ImageMessage: img}},
		}}}, "", "image"},
	}
	for _, tc := range cases {
		t.Run(tc.id, func(t *testing.T) {
			deliverFixture(t, store, tc.id, tc.msg, waLog.Noop)
			var content, kind string
			err := store.db.QueryRow("SELECT content, media_type FROM messages WHERE id=? AND chat_jid=?", tc.id, fixtureChat.String()).Scan(&content, &kind)
			if err != nil || content != tc.text || kind != tc.kind {
				t.Fatalf("registro: conteúdo=%q mídia=%q erro=%v; esperado %q, %q", content, kind, err, tc.text, tc.kind)
			}
			if tc.kind != "" {
				_, filename, location, key, sha, encSHA, length, err := store.GetMediaInfo(tc.id, fixtureChat.String())
				wantLocation := img.GetDirectPath()
				wantExtension := ".jpg"
				if tc.kind == "video" {
					wantLocation, wantExtension = video.GetURL(), ".mp4"
				}
				if err != nil || filepath.Ext(filename) != wantExtension || location != wantLocation || length != 123 ||
					!bytes.Equal(key, img.MediaKey) || !bytes.Equal(sha, img.FileSHA256) || !bytes.Equal(encSHA, img.FileEncSHA256) {
					t.Fatalf("mídia não foi repassada ao fluxo de download: %q %q %d %v", filename, location, length, err)
				}
			}
		})
	}
	for id, flag := range map[string]string{"filho-foto": "temporaria", "view-once": "unica"} {
		var value bool
		err := store.db.QueryRow("SELECT json_extract(extra, ?) FROM messages WHERE id=?", "$."+flag, id).Scan(&value)
		if err != nil || !value {
			t.Fatalf("%s: sinalizador %s foi perdido: %v", id, flag, err)
		}
	}
}

func TestMiniaturaDaListaEDoCabecalho(t *testing.T) {
	store := fixtureMessageStore(t)
	oldDir := storeDir
	storeDir = t.TempDir()
	t.Cleanup(func() { storeDir = oldDir })
	t.Setenv("MARK_TENANT_SLUG", "")
	t.Setenv("SLUG", "")
	var jpegBytes bytes.Buffer
	if err := jpeg.Encode(&jpegBytes, image.NewGray(image.Rect(0, 0, 10, 15)), nil); err != nil {
		t.Fatal(err)
	}
	cases := map[string]*waE2E.Message{
		"lista-miniatura": {ListMessage: &waE2E.ListMessage{Title: proto.String("Catálogo fictício"), ProductListInfo: &waE2E.ListMessage_ProductListInfo{
			HeaderImage: &waE2E.ListMessage_ProductListHeaderImage{JPEGThumbnail: jpegBytes.Bytes()},
		}}},
		"interativa-miniatura": {InteractiveMessage: &waE2E.InteractiveMessage{Header: &waE2E.InteractiveMessage_Header{
			Title: proto.String("Catálogo fictício"), Media: &waE2E.InteractiveMessage_Header_JPEGThumbnail{JPEGThumbnail: jpegBytes.Bytes()},
		}}},
		"produto-miniatura": {ProductMessage: fixtureProduct(&waE2E.ImageMessage{JPEGThumbnail: jpegBytes.Bytes()})},
	}
	for id, msg := range cases {
		deliverFixture(t, store, id, msg, waLog.Noop)
		ok, kind, filename, path, err := downloadMedia(nil, store, id, fixtureChat.String())
		if err != nil || !ok || kind != "image" || filename != id+".jpeg" {
			t.Fatalf("%s: a rota de mídia não encontra a miniatura: %v %q %q %v", id, ok, kind, filename, err)
		}
		if got, err := os.ReadFile(path); err != nil || !bytes.Equal(got, jpegBytes.Bytes()) {
			t.Fatalf("%s: miniatura não corresponde ao JPEG recebido: %v", id, err)
		}
	}
	if err := cacheHeaderThumbnail(fixtureInfo("miniatura-invalida"), []byte("imagem inválida")); err == nil {
		t.Fatal("conteúdo sem cabeçalho JPEG foi aceito")
	}
}

type messageTestLog struct {
	waLog.Logger
	warnings []string
}

func (l *messageTestLog) Warnf(pattern string, args ...interface{}) {
	l.warnings = append(l.warnings, fmt.Sprintf(pattern, args...))
}

func TestMensagemDesconhecidaCriaAvisoSemDadosPrivados(t *testing.T) {
	store := fixtureMessageStore(t)
	logger := &messageTestLog{Logger: waLog.Noop}
	unknown := &waE2E.Message{OrderMessage: &waE2E.OrderMessage{Message: proto.String("conteúdo-fictício-privado")}}
	deliverFixture(t, store, "desconhecido", unknown, logger)
	var text, extra string
	if err := store.db.QueryRow("SELECT content, extra FROM messages WHERE id='desconhecido'").Scan(&text, &extra); err != nil {
		t.Fatal(err)
	}
	if text != "Mensagem de um tipo que o painel ainda não mostra (orderMessage). Abra no celular." || extra != `{"aviso_formato":true}` {
		t.Fatalf("aviso incorreto: %q %q", text, extra)
	}
	future := &waE2E.Message{}
	future.ProtoReflect().SetUnknown(protowire.AppendString(protowire.AppendTag(nil, 1000, protowire.BytesType), "conteúdo-fictício-privado"))
	deliverFixture(t, store, "tipo-futuro", future, logger)
	if logs := strings.Join(logger.warnings, "\n"); len(logger.warnings) != 2 || !strings.Contains(logs, `recebida=true tipo=orderMessage formato={"campos":["orderMessage"]}`) ||
		!strings.Contains(logs, `tipo=campo 1000 formato={"campos_desconhecidos":[1000]}`) || strings.Contains(logs, "privado") || strings.Contains(logs, fixtureChat.String()) {
		t.Fatalf("diagnóstico não está limitado à estrutura: %q", logs)
	}
	deliverFixture(t, store, "controle", &waE2E.Message{SenderKeyDistributionMessage: &waE2E.SenderKeyDistributionMessage{}}, logger)
	var n int
	if err := store.db.QueryRow("SELECT count(*) FROM messages WHERE id='controle'").Scan(&n); err != nil || n != 0 {
		t.Fatalf("controle interno virou mensagem: %d %v", n, err)
	}
	// Um formato agora legível substitui o aviso; um aviso repetido não apaga a mensagem real.
	deliverFixture(t, store, "desconhecido", &waE2E.Message{Conversation: proto.String("Recuperada")}, logger)
	deliverFixture(t, store, "desconhecido", unknown, logger)
	if err := store.db.QueryRow("SELECT content, coalesce(extra, '') FROM messages WHERE id='desconhecido'").Scan(&text, &extra); err != nil || text != "Recuperada" || extra != "" {
		t.Fatalf("a mensagem real não substituiu o aviso: %q %q %v", text, extra, err)
	}
}

func TestRecuperacaoDeMensagemIndisponivelEHistorico(t *testing.T) {
	store := fixtureMessageStore(t)
	info := fixtureInfo("ausente")
	logger := waLog.Noop
	handleUnavailableMessage(nil, store, &events.UndecryptableMessage{Info: info, IsUnavailable: true}, logger)
	privateInfo := fixtureInfo("privada")
	handleUnavailableMessage(nil, store, &events.UndecryptableMessage{Info: privateInfo, IsUnavailable: true, UnavailableType: events.UnavailableTypeViewOnce}, logger)
	var count int
	if err := store.db.QueryRow("SELECT count(*) FROM messages").Scan(&count); err != nil || count != 1 {
		t.Fatalf("esperava só o aviso da mensagem indisponível: %d %v", count, err)
	}
	img := fixtureImage()
	entry := &waWeb.WebMessageInfo{
		Key: &waCommon.MessageKey{ID: &info.ID}, MessageTimestamp: proto.Uint64(uint64(info.Timestamp.Unix())),
		Message: &waE2E.Message{AssociatedChildMessage: &waE2E.FutureProofMessage{Message: &waE2E.Message{ProductMessage: fixtureProduct(img)}}},
	}
	later := info.Timestamp.Add(time.Minute)
	if err := store.StoreMessage("posterior", fixtureChat.String(), fixtureChat.User, "Referência", later, false, "", "", "", nil, nil, nil, 0); err != nil {
		t.Fatal(err)
	}
	for before, want := range map[string]string{"": info.ID, "posterior": "posterior"} {
		if anchor, err := historyAnchor(store, fixtureChat.String(), before); err != nil || anchor.ID != want {
			t.Fatalf("referência %q: %v %v", before, anchor, err)
		}
	}
	if _, err := historyAnchor(store, "100000000000002@lid", "posterior"); err == nil {
		t.Fatal("referência de outra conversa aceita")
	}
	history := &events.HistorySync{Data: &waHistorySync.HistorySync{
		SyncType: waHistorySync.HistorySync_ON_DEMAND.Enum(), Conversations: []*waHistorySync.Conversation{{
			ID: proto.String(fixtureChat.String()), Messages: []*waHistorySync.HistorySyncMsg{{Message: entry}},
		}},
	}}
	handleHistorySync(nil, store, history, logger)
	var text, kind string
	if err := store.db.QueryRow("SELECT content, media_type FROM messages WHERE id=?", info.ID).Scan(&text, &kind); err != nil || !strings.Contains(text, "Notebook de demonstração") || kind != "image" {
		t.Fatalf("a versão devolvida pelo histórico não substituiu o aviso: %q %q %v", text, kind, err)
	}
}
