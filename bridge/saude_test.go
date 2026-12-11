package main

import (
	"testing"
	"time"
)

func TestOldestPendingIncludesRunningAndWaiting(t *testing.T) {
	q := newEventQueue(2)
	started, release := make(chan struct{}), make(chan struct{})
	q.enqueue(func() { close(started); <-release })
	<-started
	second, releaseSecond := make(chan struct{}), make(chan struct{})
	at := time.Now().Add(-20 * time.Minute).Unix()
	q.ch <- queuedEvent{at: at, run: func() { close(second); <-releaseSecond }}
	first := q.oldest.Load()
	close(release)
	<-second
	next := q.oldest.Load()
	close(releaseSecond)
	if !q.drain(time.Second) || first == 0 || next != at || q.oldest.Load() != 0 {
		t.Fatal("a medição deve acompanhar o item em execução até a fila esvaziar")
	}
}
