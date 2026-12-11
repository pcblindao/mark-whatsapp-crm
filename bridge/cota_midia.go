package main

import (
	"bufio"
	"fmt"
	"os"
	"os/exec"
	"strconv"
	"strings"
)

type recusaMidia struct {
	codigo int
	aviso  string
}

func (e *recusaMidia) Error() string { return e.aviso }

func vagasDownload() int {
	n, err := strconv.Atoi(os.Getenv("MARK_DOWNLOADS_SIMULTANEOS"))
	if err != nil {
		return 2
	}
	return min(8, max(1, n))
}

var downloadsAtivos = make(chan struct{}, vagasDownload())

func reservarDownload(tamanho uint64) (func(), error) {
	select {
	case downloadsAtivos <- struct{}{}:
	default:
		return nil, &recusaMidia{429, "Já há downloads em andamento nesta conta. Tente novamente em instantes."}
	}
	liberar := func() { <-downloadsAtivos }
	if os.Getenv("MARK_TENANT_SLUG") == "" && os.Getenv("SLUG") == "" {
		return liberar, nil
	}
	// A mesma reserva cobre o volume dos números, uploads e mídia oficial.
	cmd := exec.Command("python", "/app/painel/disco_conta.py", strconv.FormatUint(tamanho, 10))
	entrada, err := cmd.StdinPipe()
	if err != nil {
		liberar()
		return nil, err
	}
	saida, err := cmd.StdoutPipe()
	if err == nil {
		err = cmd.Start()
	}
	if err != nil {
		entrada.Close()
		liberar()
		return nil, err
	}
	encerrar := func() {
		entrada.Close()
		cmd.Wait()
		liberar()
	}
	linha, err := bufio.NewReader(saida).ReadString('\n')
	if err == nil && strings.TrimSpace(linha) == "OK" {
		return encerrar, nil
	}
	encerrar()
	codigo, aviso, _ := strings.Cut(strings.TrimSpace(linha), " ")
	n, _ := strconv.Atoi(codigo)
	switch n {
	case 429, 503, 507:
		return nil, &recusaMidia{n, aviso}
	}
	return nil, fmt.Errorf("não foi possível reservar espaço para a mídia")
}
