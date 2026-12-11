package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"image/jpeg"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"time"

	"go.mau.fi/whatsmeow"
	waProto "go.mau.fi/whatsmeow/binary/proto"
	"go.mau.fi/whatsmeow/types"
	"go.mau.fi/whatsmeow/types/events"
	waLog "go.mau.fi/whatsmeow/util/log"
	"golang.org/x/text/language"
	"golang.org/x/text/message"
	"google.golang.org/protobuf/encoding/protowire"
	"google.golang.org/protobuf/reflect/protoreflect"
)

// Desembrulha também quando o conteúdo de um filho tem um segundo invólucro.
// O limite deixa formatos incompletos ou excessivamente aninhados no diagnóstico.
func unwrapPanelMessage(evt *events.Message) {
	if evt.Message == nil {
		evt.Message = evt.RawMessage
	}
	for range 16 {
		m := evt.Message
		for _, wrapper := range []struct {
			message *waProto.Message
			flag    *bool
		}{
			{m.GetDeviceSentMessage().GetMessage(), nil},
			{m.GetEphemeralMessage().GetMessage(), &evt.IsEphemeral},
			{m.GetViewOnceMessage().GetMessage(), &evt.IsViewOnce},
			{m.GetViewOnceMessageV2().GetMessage(), &evt.IsViewOnce},
			{m.GetViewOnceMessageV2Extension().GetMessage(), &evt.IsViewOnce},
			{m.GetBotInvokeMessage().GetMessage(), nil},
			{m.GetGroupMentionedMessage().GetMessage(), nil},
			{m.GetSpoilerMessage().GetMessage(), nil},
			{m.GetAudioStickerMessage().GetMessage(), nil},
			{m.GetLottieStickerMessage().GetMessage(), nil},
			{m.GetDocumentWithCaptionMessage().GetMessage(), nil},
			{m.GetEditedMessage().GetMessage(), &evt.IsEdit},
			{m.GetAssociatedChildMessage().GetMessage(), nil},
			{m.GetEventCoverImage().GetMessage(), nil},
			{m.GetPollCreationOptionImageMessage().GetMessage(), nil},
			{m.GetPollCreationMessageV4().GetMessage(), nil},
			{m.GetStatusMentionMessage().GetMessage(), nil},
			{m.GetGroupStatusMentionMessage().GetMessage(), nil},
			{m.GetGroupStatusMessage().GetMessage(), nil},
			{m.GetGroupStatusMessageV2().GetMessage(), nil},
			{m.GetStatusAddYours().GetMessage(), nil},
			{m.GetBotTaskMessage().GetMessage(), nil},
			{m.GetBotForwardedMessage().GetMessage(), nil},
			{m.GetQuestionMessage().GetMessage(), nil},
			{m.GetQuestionReplyMessage().GetMessage(), nil},
			{m.GetNewsletterAdminProfileMessage().GetMessage(), nil},
			{m.GetNewsletterAdminProfileStatusMessage().GetMessage(), nil},
			{m.GetNewsletterScheduledMessage().GetMessage(), nil},
		} {
			if wrapper.message != nil {
				evt.Message = wrapper.message
				if wrapper.flag != nil {
					*wrapper.flag = true
				}
				break
			}
		}
		if evt.Message == m {
			return
		}
	}
}

type messagePresentation struct {
	text      string
	media     *waProto.Message
	thumbnail []byte
}

func messageLines(lines ...string) string {
	var visible []string
	for _, line := range lines {
		if line = strings.TrimSpace(line); line != "" {
			visible = append(visible, line)
		}
	}
	return strings.Join(visible, "\n")
}

type mediaHeader interface {
	GetImageMessage() *waProto.ImageMessage
	GetVideoMessage() *waProto.VideoMessage
	GetDocumentMessage() *waProto.DocumentMessage
	GetLocationMessage() *waProto.LocationMessage
}

func withMessageHeader(text string, header mediaHeader) messagePresentation {
	media := &waProto.Message{
		ImageMessage: header.GetImageMessage(), VideoMessage: header.GetVideoMessage(),
		DocumentMessage: header.GetDocumentMessage(), LocationMessage: header.GetLocationMessage(),
	}
	return messagePresentation{messageLines(text, extractTextContent(media)), media, header.GetImageMessage().GetJPEGThumbnail()}
}

var pricePrinter = message.NewPrinter(language.BrazilianPortuguese)

func productPrice(amount *int64, code string) string {
	if amount == nil || len(code) != 3 {
		return ""
	}
	whole, fraction := *amount/1000, *amount%1000
	sign := ""
	if *amount < 0 {
		sign, whole, fraction = "-", -whole, -fraction
	}
	cents := fmt.Sprintf("%03d", fraction)
	if cents[2] == '0' {
		cents = cents[:2]
	}
	if code == "BRL" {
		code = "R$"
	}
	return sign + code + " " + pricePrinter.Sprintf("%d", whole) + "," + cents
}

func productPresentation(msg *waProto.ProductMessage) messagePresentation {
	p := msg.GetProduct()
	img := p.GetProductImage()
	if p == nil {
		return messagePresentation{text: messageLines("Catálogo de produtos", msg.GetBody(), msg.GetFooter())}
	}
	price := productPrice(p.PriceAmount1000, p.GetCurrencyCode())
	sale := productPrice(p.SalePriceAmount1000, p.GetCurrencyCode())
	if sale != "" {
		sale = "Preço promocional: " + sale
	}
	title := p.GetTitle()
	if strings.TrimSpace(title) == "" {
		title = "Produto do catálogo"
	}
	return messagePresentation{
		text:      messageLines(title, price, sale, p.GetDescription(), msg.GetBody(), msg.GetFooter()),
		media:     &waProto.Message{ImageMessage: img},
		thumbnail: img.GetJPEGThumbnail(),
	}
}

func interactivePresentation(msg *waProto.InteractiveMessage) messagePresentation {
	p := interactiveCard(msg)
	lines := []string{p.text}
	for _, card := range msg.GetCarouselMessage().GetCards() {
		item := interactiveCard(card)
		lines = append(lines, item.text)
		// Conversas comporta uma mídia por mensagem. Use o primeiro cabeçalho com mídia.
		if p.media.GetImageMessage() == nil && p.media.GetVideoMessage() == nil && p.media.GetDocumentMessage() == nil && len(p.thumbnail) == 0 {
			p.media, p.thumbnail = item.media, item.thumbnail
		}
	}
	p.text = messageLines(lines...)
	return p
}

func interactiveCard(msg *waProto.InteractiveMessage) messagePresentation {
	header := msg.GetHeader()
	text := messageLines(header.GetTitle(), header.GetSubtitle(), msg.GetBody().GetText(), msg.GetFooter().GetText())
	if product := header.GetProductMessage(); product != nil {
		p := productPresentation(product)
		p.text = messageLines(text, p.text)
		return p
	}
	p := withMessageHeader(text, header)
	if p.media.GetImageMessage() == nil {
		p.thumbnail = header.GetJPEGThumbnail()
	}
	return p
}

func templatePresentation(msg *waProto.TemplateMessage) messagePresentation {
	if m := msg.GetInteractiveMessageTemplate(); m != nil {
		return interactivePresentation(m)
	}
	hydrated := msg.GetHydratedFourRowTemplate()
	if hydrated == nil {
		hydrated = msg.GetHydratedTemplate()
	}
	if hydrated != nil {
		return withMessageHeader(messageLines(hydrated.GetHydratedTitleText(), hydrated.GetHydratedContentText(), hydrated.GetHydratedFooterText()), hydrated)
	}
	if m := msg.GetFourRowTemplate(); m != nil {
		// O modelo antigo fornece os valores, mas o texto localizado pertence ao WhatsApp.
		return withMessageHeader(messageLines("Modelo do WhatsApp", messageLines(m.GetHighlyStructuredMessage().GetParams()...),
			messageLines(m.GetContent().GetParams()...), messageLines(m.GetFooter().GetParams()...)), m)
	}
	return messagePresentation{}
}

func presentationFor(msg *waProto.Message) messagePresentation {
	switch {
	case msg.GetProductMessage() != nil:
		return productPresentation(msg.GetProductMessage())
	case msg.GetTemplateMessage() != nil:
		return templatePresentation(msg.GetTemplateMessage())
	case msg.GetInteractiveMessage() != nil:
		return interactivePresentation(msg.GetInteractiveMessage())
	case msg.GetButtonsMessage() != nil:
		m := msg.GetButtonsMessage()
		lines := []string{m.GetText(), m.GetContentText(), m.GetFooterText()}
		for _, button := range m.GetButtons() {
			lines = append(lines, button.GetButtonText().GetDisplayText())
		}
		return withMessageHeader(messageLines(lines...), m)
	case msg.GetListMessage() != nil:
		m := msg.GetListMessage()
		lines := []string{m.GetTitle(), m.GetDescription(), m.GetButtonText(), m.GetFooterText()}
		for _, section := range m.GetSections() {
			lines = append(lines, section.GetTitle())
			for _, row := range section.GetRows() {
				lines = append(lines, row.GetTitle(), row.GetDescription())
			}
		}
		return messagePresentation{text: messageLines(lines...), thumbnail: m.GetProductListInfo().GetHeaderImage().GetJPEGThumbnail()}
	case msg.GetAlbumMessage() != nil:
		m := msg.GetAlbumMessage()
		return messagePresentation{text: fmt.Sprintf("Álbum · Imagens: %d · Vídeos: %d", m.GetExpectedImageCount(), m.GetExpectedVideoCount())}
	case msg.GetEventMessage() != nil:
		m := msg.GetEventMessage()
		label := "Evento"
		if m.GetIsCanceled() {
			label = "Evento cancelado"
		}
		if name := strings.TrimSpace(m.GetName()); name != "" {
			label += " — " + name
		}
		return messagePresentation{text: messageLines(label, m.GetDescription(), eventTime("Início", m.GetStartTime()),
			eventTime("Fim", m.GetEndTime()), m.GetLocation().GetName(), m.GetLocation().GetAddress())}
	default:
		return messagePresentation{}
	}
}

func eventTime(label string, timestamp int64) string {
	if timestamp <= 0 {
		return ""
	}
	return label + ": " + time.Unix(timestamp, 0).Local().Format("02/01/2006 às 15:04 -07:00")
}

// A lista de produtos e alguns cabeçalhos interativos só trazem uma miniatura JPEG.
// Guardamos a miniatura pela mesma rota de mídia, sujeita à cota e sem URL externa.
func cacheHeaderThumbnail(info types.MessageInfo, data []byte) error {
	const maxThumbnailBytes = 128 * 1024
	if len(data) == 0 || len(data) > maxThumbnailBytes {
		return fmt.Errorf("tamanho inválido")
	}
	config, err := jpeg.DecodeConfig(bytes.NewReader(data))
	if err != nil || config.Width > 1024 || config.Height > 1024 {
		return fmt.Errorf("miniatura JPEG inválida")
	}
	chat := strings.ReplaceAll(info.Chat.String(), ":", "_")
	if chat == "" || info.ID == "" || filepath.Base(chat) != chat || filepath.Base(info.ID) != info.ID ||
		!filepath.IsLocal(chat) || !filepath.IsLocal(info.ID) {
		return fmt.Errorf("referência da mídia inválida")
	}
	dir := filepath.Join(storeDir, chat)
	// A extensão distingue a miniatura da imagem completa, se ela chegar depois.
	path := filepath.Join(dir, info.ID+".jpeg")
	if _, err := os.Stat(path); err == nil {
		return nil
	}
	release, err := reservarDownload(uint64(len(data)))
	if err != nil {
		return err
	}
	defer release()
	if err := os.MkdirAll(dir, 0755); err != nil {
		return err
	}
	file, err := os.CreateTemp(dir, ".miniatura-*.part")
	if err != nil {
		return err
	}
	defer os.Remove(file.Name())
	_, err = file.Write(data)
	closeErr := file.Close()
	if err != nil {
		return err
	}
	if closeErr != nil {
		return closeErr
	}
	return os.Rename(file.Name(), path)
}

func mediaLocation(legacyURL, directPath string) string {
	if strings.HasPrefix(directPath, "/") && !strings.HasPrefix(directPath, "//") {
		if parsed, err := url.ParseRequestURI(directPath); err == nil && !parsed.IsAbs() && parsed.Host == "" {
			return directPath
		}
	}
	return legacyURL
}

func messageMedia(info types.MessageInfo, msg *waProto.Message, p messagePresentation, logger waLog.Logger) (kind, filename, location string, key, sha, encSHA []byte, length uint64) {
	kind, filename, location, key, sha, encSHA, length = extractMediaInfo(msg, p)
	if len(p.thumbnail) > 0 && (kind == "" || (kind == "image" && !completeMedia(location, key, sha, encSHA, length))) {
		if err := cacheHeaderThumbnail(info, p.thumbnail); err == nil {
			sum := sha256.Sum256(p.thumbnail)
			return "image", "miniatura.jpeg", "", nil, sum[:], nil, uint64(len(p.thumbnail))
		}
		logger.Warnf("[mensagem-painel] id=%.80q: miniatura indisponível", info.ID)
	}
	if p.media != nil && !completeMedia(location, key, sha, encSHA, length) {
		return "", "", "", nil, nil, nil, 0
	}
	return
}

func completeMedia(location string, key, sha, encSHA []byte, length uint64) bool {
	return location != "" && len(key) > 0 && len(sha) > 0 && len(encSHA) > 0 && length > 0
}

type unknownMessageShape struct {
	Fields  []string           `json:"campos,omitempty"`
	Unknown []protowire.Number `json:"campos_desconhecidos,omitempty"`
}

// Registra apenas nomes/números de campos. Valores podem conter texto, credenciais
// de mídia, contatos e outros dados privados, mesmo em mensagens novas.
func inspectUnknownMessage(msg *waProto.Message) (string, unknownMessageShape, bool) {
	m := msg.ProtoReflect()
	shape := unknownMessageShape{}
	var control bool
	name := "desconhecido"
	var first protoreflect.FieldNumber
	m.Range(func(f protoreflect.FieldDescriptor, _ protoreflect.Value) bool {
		switch f.Name() {
		case "senderKeyDistributionMessage", "fastRatchetKeySenderKeyDistributionMessage", "protocolMessage", "limitSharingMessage", "acp2SettingMessage":
			control = true
		case "messageContextInfo":
		default:
			if len(shape.Fields) < 5 {
				shape.Fields = append(shape.Fields, string(f.Name()))
			}
			if first == 0 || f.Number() < first {
				first, name = f.Number(), string(f.Name())
			}
		}
		return true
	})
	for raw := m.GetUnknown(); len(raw) > 0 && len(shape.Unknown) < 5; {
		number, _, n := protowire.ConsumeField(raw)
		if n < 0 {
			break
		}
		shape.Unknown = append(shape.Unknown, number)
		raw = raw[n:]
	}
	if first == 0 && len(shape.Unknown) > 0 {
		name = fmt.Sprintf("campo %d", shape.Unknown[0])
	}
	return name, shape, control && first == 0 && len(m.GetUnknown()) == 0
}

func storeUnsupportedMessage(store *MessageStore, info types.MessageInfo, name string, shape unknownMessageShape, logger waLog.Logger) {
	text := fmt.Sprintf("Mensagem de um tipo que o painel ainda não mostra (%s). Abra no celular.", name)
	storeMessagePlaceholder(store, info, text, name, shape, logger)
}

func storeMessagePlaceholder(store *MessageStore, info types.MessageInfo, text, name string, shape unknownMessageShape, logger waLog.Logger) {
	// Uma versão incompleta entregue mais tarde não substitui o conteúdo já recebido.
	res, err := store.db.Exec(`INSERT INTO messages (id, chat_jid, sender, content, timestamp, is_from_me, media_type, filename, extra, status)
		VALUES (?, ?, ?, ?, ?, ?, '', '', '{"aviso_formato":true}', CASE WHEN ? THEN 2 ELSE 0 END)
		ON CONFLICT (id, chat_jid) DO NOTHING`,
		info.ID, info.Chat.String(), info.Sender.User, text, info.Timestamp, info.IsFromMe, info.IsFromMe)
	if err != nil {
		logger.Warnf("Falha ao gravar aviso de mensagem tipo=%s: %v", name, err)
		return
	}
	if count, err := res.RowsAffected(); err == nil && count > 0 {
		data, _ := json.Marshal(shape)
		logger.Warnf("[mensagem-painel] id=%.80q recebida=%t tipo=%s formato=%s", info.ID, !info.IsFromMe, name, data)
	}
}

func handleUnavailableMessage(client *whatsmeow.Client, store *MessageStore, evt *events.UndecryptableMessage, logger waLog.Logger) {
	// O whatsmeow sinaliza alguns casos indisponíveis por escolha do remetente.
	if evt.Info.IsFromMe || !evt.IsUnavailable || evt.UnavailableType == events.UnavailableTypeViewOnce || evt.UnavailableType == events.UnavailableTypeSenderDrop {
		return
	}
	chat := evt.Info.Chat.String()
	name := GetChatName(client, store, evt.Info.Chat, chat, nil, evt.Info.Sender.User, logger)
	storeChatHistory(store, chat, name, evt.Info.Timestamp)
	storeMessagePlaceholder(store, evt.Info, "Mensagem indisponível no painel. Abra no celular.", "indisponivel", unknownMessageShape{}, logger)
}

func storeMessageVisibility(store *MessageStore, info types.MessageInfo, viewOnce, ephemeral bool) {
	if viewOnce || ephemeral {
		_, _ = store.db.Exec(`UPDATE messages SET extra = json_set(COALESCE(extra, '{}'), '$.unica', json(?), '$.temporaria', json(?))
			WHERE id = ? AND chat_jid = ?`, fmt.Sprint(viewOnce), fmt.Sprint(ephemeral), info.ID, info.Chat.String())
	}
}
