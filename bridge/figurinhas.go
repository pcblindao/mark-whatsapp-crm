package main

// [figurinhas] Figurinhas animadas: o WhatsApp só anima a figurinha quando StickerMessage.IsAnimated = true.
// webpAnimado lê os blocos RIFF do arquivo (VP8X com a flag de animação, ou blocos ANIM/ANMF).
// /api/recursos deixa o painel saber que esta versão da ponte envia figurinhas animadas.

import (
	"context"
	"crypto/hkdf"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/binary"
	"fmt"
	"net/http"
	"os"
	"strings"
	"time"

	"go.mau.fi/whatsmeow"
	"go.mau.fi/whatsmeow/proto/waE2E"
	"go.mau.fi/whatsmeow/util/cbcutil"
	"google.golang.org/protobuf/proto"
)

func webpAnimado(b []byte) bool {
	if len(b) < 12 || string(b[0:4]) != "RIFF" || string(b[8:12]) != "WEBP" {
		return false
	}
	for p := 12; p+8 <= len(b); {
		id := string(b[p : p+4])
		tam := int(binary.LittleEndian.Uint32(b[p+4 : p+8]))
		if id == "ANIM" || id == "ANMF" {
			return true
		}
		if id == "VP8X" && p+9 <= len(b) && b[p+8]&0x02 != 0 {
			return true
		}
		if tam < 0 || tam > len(b) {
			return false
		}
		p += 8 + tam + tam%2
	}
	return false
}

func init() {
	http.HandleFunc("/api/recursos", func(w http.ResponseWriter, r *http.Request) {
		writeJSON(w, 200, map[string]interface{}{"success": true, "sticker_animado": true, "sticker_sonoro": true})
	})
}

const sufixoFigurinhaSonora = ".com-som.sticker.webp"

func anexarSomFigurinha(cli *whatsmeow.Client, figurinha *waE2E.StickerMessage, caminho string, segundos uint32) error {
	const limiteAudio = 60 * 1024 // um único bloco para o sidecar de streaming
	caminhoSom := strings.TrimSuffix(caminho, ".webp") + ".ogg"
	info, err := os.Stat(caminhoSom)
	if err != nil || !info.Mode().IsRegular() || info.Size() > limiteAudio {
		return fmt.Errorf("áudio da figurinha indisponível ou grande demais")
	}
	dados, err := os.ReadFile(caminhoSom)
	if err != nil {
		return err
	}
	if len(dados) < 36 || len(dados) > limiteAudio || string(dados[:4]) != "OggS" {
		return fmt.Errorf("áudio da figurinha inválido")
	}
	ctx, cancelar := context.WithTimeout(context.Background(), 45*time.Second)
	defer cancelar()
	resp, err := cli.Upload(ctx, dados, whatsmeow.MediaAudio)
	if err != nil {
		return err
	}
	// A biblioteca calcula o sidecar automaticamente para vídeo. Para esse áudio curto,
	// o mesmo formato usa um único bloco, com as chaves da mídia de áudio.
	chaves, err := hkdf.Key(sha256.New, resp.MediaKey, nil, string(whatsmeow.MediaAudio), 112)
	if err != nil {
		return err
	}
	iv, cifra, chaveMAC := chaves[:16], chaves[16:48], chaves[48:80]
	cifrado, err := cbcutil.Encrypt(cifra, iv, dados)
	if err != nil {
		return err
	}
	mac := hmac.New(sha256.New, chaveMAC)
	mac.Write(iv)
	mac.Write(cifrado)
	mac.Write(mac.Sum(nil)[:10])
	figurinha.Premium = proto.Int32(0)
	figurinha.Audio = &waE2E.StickerMessage_AudioMessage{AudioMessage: &waE2E.AudioMessage{
		URL: &resp.URL, DirectPath: &resp.DirectPath, Mimetype: proto.String("audio/ogg; codecs=opus"),
		MediaKey: resp.MediaKey, FileEncSHA256: resp.FileEncSHA256, FileSHA256: resp.FileSHA256,
		FileLength: &resp.FileLength, Seconds: proto.Uint32(segundos), MediaKeyTimestamp: proto.Int64(time.Now().Unix()),
		StreamingSidecar: mac.Sum(nil)[:10],
	}}
	return nil
}
