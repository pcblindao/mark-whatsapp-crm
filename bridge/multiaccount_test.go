package main

import (
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestAccountMessageStoresAreIsolated(t *testing.T) {
	root := t.TempDir()
	old := storeDir
	storeDir = filepath.Join(root, "default")
	defer func() { storeDir = old }()

	first, err := NewMessageStore()
	if err != nil {
		t.Fatal(err)
	}
	defer first.Close()
	secondPath := filepath.Join(root, "account-2", "messages.db")
	second, err := NewMessageStoreAt(secondPath)
	if err != nil {
		t.Fatal(err)
	}
	defer second.Close()

	if err := first.StoreChat("111@s.whatsapp.net", "Conta 1", time.Now()); err != nil {
		t.Fatal(err)
	}
	if err := second.StoreChat("222@s.whatsapp.net", "Conta 2", time.Now()); err != nil {
		t.Fatal(err)
	}
	var n int
	if err := first.db.QueryRow("SELECT COUNT(*) FROM chats WHERE jid='222@s.whatsapp.net'").Scan(&n); err != nil {
		t.Fatal(err)
	}
	if n != 0 {
		t.Fatalf("first account sees second account's chat")
	}
	if _, err := os.Stat(secondPath); err != nil {
		t.Fatalf("second account db missing: %v", err)
	}
}
