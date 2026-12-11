package main

import (
	"context"
	"go.mau.fi/whatsmeow"
	"go.mau.fi/whatsmeow/types"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type clienteConviteTeste struct {
	clienteConvites
	consultas, participacoes int
}

func (c *clienteConviteTeste) IsConnected() bool { return true }
func (c *clienteConviteTeste) IsLoggedIn() bool  { return true }
func (c *clienteConviteTeste) GetNewsletterInfoWithInvite(context.Context, string) (*types.NewsletterMetadata, error) {
	c.consultas++
	return &types.NewsletterMetadata{ID: types.NewJID("canal", types.NewsletterServer)}, nil
}
func (c *clienteConviteTeste) FollowNewsletter(context.Context, types.JID) error {
	c.participacoes++
	return nil
}
func (c *clienteConviteTeste) GetGroupInfoFromLink(context.Context, string) (*types.GroupInfo, error) {
	c.consultas++
	return &types.GroupInfo{ParticipantCount: 4}, nil
}
func (c *clienteConviteTeste) GetProfilePictureInfo(context.Context, types.JID, *whatsmeow.GetProfilePictureParams) (*types.ProfilePictureInfo, error) {
	return nil, nil
}
func (c *clienteConviteTeste) JoinGroupWithLink(context.Context, string) (types.JID, error) {
	c.participacoes++
	return types.EmptyJID, whatsmeow.ErrInviteLinkRevoked
}
func TestConvites(t *testing.T) {
	for _, tt := range []struct {
		rota, corpo              string
		status, consultas, acoes int
	}{
		{"previa", `{"tipo":"grupo","codigo":"Oficina"}`, 200, 1, 0},
		{"previa", `{"tipo":"canal","codigo":"Oficina"}`, 200, 1, 0},
		{"participar", `{"tipo":"grupo","codigo":"Oficina"}`, 400, 0, 0},
		{"participar", `{"tipo":"grupo","codigo":"Oficina","confirmar":true}`, 410, 0, 1},
		{"participar", `{"tipo":"canal","codigo":"Oficina","confirmar":true}`, 200, 1, 1},
		{"previa", `{"tipo":"canal","codigo":"../A"}`, 400, 0, 0},
	} {
		c := &clienteConviteTeste{}
		mux := http.NewServeMux()
		registrarConvites(mux, c)
		w := httptest.NewRecorder()
		mux.ServeHTTP(w, httptest.NewRequest("POST", "/api/convites/"+tt.rota, strings.NewReader(tt.corpo)))
		if w.Code != tt.status || c.consultas != tt.consultas || c.participacoes != tt.acoes {
			t.Errorf("%s: HTTP %d, consultas %d, ações %d", tt.corpo, w.Code, c.consultas, c.participacoes)
		}
	}
}
