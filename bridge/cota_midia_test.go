package main

import "testing"

func TestDownloadsLiberamVaga(t *testing.T) {
	t.Setenv("SLUG", "")
	t.Setenv("MARK_TENANT_SLUG", "")
	var vagas []func()
	for i := 0; i < cap(downloadsAtivos); i++ {
		liberar, err := reservarDownload(512)
		if err != nil {
			t.Fatal(err)
		}
		vagas = append(vagas, liberar)
	}
	_, err := reservarDownload(512)
	for _, liberar := range vagas {
		liberar()
	}
	if e, ok := err.(*recusaMidia); !ok || e.codigo != 429 {
		t.Fatalf("esperava 429, recebi %v", err)
	}
	liberar, err := reservarDownload(512)
	if err != nil {
		t.Fatal(err)
	}
	liberar()
}
