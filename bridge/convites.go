package main

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"regexp"
	"strings"
	"time"

	"go.mau.fi/whatsmeow"
	"go.mau.fi/whatsmeow/types"
)

var codigoConvite = regexp.MustCompile("^[A-Za-z0-9_-]{1,128}$")

type pedidoConvite struct {
	Tipo      string `json:"tipo"`
	Codigo    string `json:"codigo"`
	Confirmar bool   `json:"confirmar"`
}

func fotoConvite(ctx context.Context, endereco string) string {
	req, err := http.NewRequestWithContext(ctx, "GET", endereco, nil)
	if err != nil || req.URL.Scheme != "https" || req.URL.User != nil || req.URL.Port() != "" {
		return ""
	}
	host := strings.ToLower(req.URL.Hostname())
	if !strings.HasSuffix(host, ".whatsapp.net") && !strings.HasSuffix(host, ".whatsapp.com") {
		return ""
	}
	hc := http.Client{Timeout: 3 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	resp, err := hc.Do(req)
	if err != nil {
		return ""
	}
	defer resp.Body.Close()
	if resp.StatusCode != 200 {
		return ""
	}
	b, err := io.ReadAll(io.LimitReader(resp.Body, 128*1024+1))
	if err != nil || len(b) > 128*1024 {
		return ""
	}
	mime := http.DetectContentType(b)
	if mime != "image/jpeg" && mime != "image/png" && mime != "image/webp" {
		return ""
	}
	return "data:" + mime + ";base64," + base64.StdEncoding.EncodeToString(b)
}

func erroConvite(w http.ResponseWriter, err error) {
	status, msg := 502, "Não foi possível confirmar a resposta do WhatsApp. Confira o estado no WhatsApp antes de tentar novamente."
	switch {
	case err == nil, errors.Is(err, whatsmeow.ErrInviteLinkInvalid), errors.Is(err, whatsmeow.ErrInviteLinkRevoked), errors.Is(err, whatsmeow.ErrIQNotFound), errors.Is(err, whatsmeow.ErrIQGone):
		status, msg = 410, "O link expirou ou foi removido. Peça um novo convite."
	case errors.Is(err, whatsmeow.ErrIQForbidden):
		status, msg = 403, "Este número não tem permissão para usar o convite."
	}
	writeJSON(w, status, map[string]any{"success": false, "erro": msg})
}

type clienteConvites interface {
	IsConnected() bool
	IsLoggedIn() bool
	GetGroupInfoFromLink(context.Context, string) (*types.GroupInfo, error)
	GetGroupInfo(context.Context, types.JID) (*types.GroupInfo, error)
	GetProfilePictureInfo(context.Context, types.JID, *whatsmeow.GetProfilePictureParams) (*types.ProfilePictureInfo, error)
	JoinGroupWithLink(context.Context, string) (types.JID, error)
	GetNewsletterInfoWithInvite(context.Context, string) (*types.NewsletterMetadata, error)
	FollowNewsletter(context.Context, types.JID) error
}

func registrarConvites(mux *http.ServeMux, client clienteConvites) {
	for _, participar := range []bool{false, true} {
		rota := "/api/convites/previa"
		if participar {
			rota = "/api/convites/participar"
		}
		mux.HandleFunc(rota, func(w http.ResponseWriter, r *http.Request) {
			if r.Method != http.MethodPost {
				w.WriteHeader(405)
				return
			}
			var p pedidoConvite
			if json.NewDecoder(http.MaxBytesReader(w, r.Body, 2048)).Decode(&p) != nil || !codigoConvite.MatchString(p.Codigo) || (p.Tipo != "grupo" && p.Tipo != "canal") || participar != p.Confirmar {
				writeJSON(w, 400, map[string]any{"erro": "Convite ou confirmação inválidos."})
				return
			}
			if !client.IsConnected() || !client.IsLoggedIn() {
				writeJSON(w, 409, map[string]any{"erro": "O número selecionado está desconectado."})
				return
			}
			ctx, cancel := context.WithTimeout(r.Context(), 18*time.Second)
			defer cancel()
			dados := map[string]any{"success": true}
			if p.Tipo == "grupo" {
				if participar {
					jid, err := client.JoinGroupWithLink(ctx, p.Codigo)
					if err != nil {
						erroConvite(w, err)
						return
					}
					// A biblioteca retorna um JID também quando o administrador ainda precisa aprovar.
					if _, err = client.GetGroupInfo(ctx, jid); err == nil && !jid.IsEmpty() {
						dados["jid"] = jid.String()
					} else {
						dados["aguardando"] = true
					}
				} else {
					info, err := client.GetGroupInfoFromLink(ctx, p.Codigo)
					if err != nil || info == nil {
						erroConvite(w, err)
						return
					}
					dados["nome"] = info.Name
					dados["total"] = max(info.ParticipantCount, len(info.Participants))
					if foto, err := client.GetProfilePictureInfo(ctx, info.JID, &whatsmeow.GetProfilePictureParams{Preview: true, InviteCode: p.Codigo}); err == nil && foto != nil {
						dados["foto"] = fotoConvite(ctx, foto.URL)
					}
				}
			} else {
				info, err := client.GetNewsletterInfoWithInvite(ctx, p.Codigo)
				if err != nil || info == nil {
					erroConvite(w, err)
					return
				}
				if info.State.Type == types.NewsletterStateSuspended || info.State.Type == types.NewsletterStateGeoSuspended {
					erroConvite(w, whatsmeow.ErrIQForbidden)
					return
				}
				if participar {
					if err = client.FollowNewsletter(ctx, info.ID); err != nil {
						erroConvite(w, err)
						return
					}
					dados["jid"] = info.ID.String()
				} else {
					dados["nome"] = nomeDoCanal(info)
					dados["total"] = info.ThreadMeta.SubscriberCount
					foto := info.ThreadMeta.Preview.URL
					if foto == "" && info.ThreadMeta.Picture != nil {
						foto = info.ThreadMeta.Picture.URL
					}
					dados["foto"] = fotoConvite(ctx, foto)
				}
			}
			writeJSON(w, 200, dados)
		})
	}
}
