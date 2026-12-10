
"""Prevê o preço ou cria a assinatura de um cliente já cadastrado no Asaas."""
import argparse
import json
import os
import sqlite3
from decimal import InvalidOperation

from asaas import Asaas, FalhaAsaas, criar_assinatura, liberar_tentativa
from cobranca import Banco, Config, Conflito, EntradaInvalida, MEIOS, Pedido, codigo_cliente


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("slug")
    parser.add_argument("--cliente-asaas")
    parser.add_argument("--plano", default="essencial")
    parser.add_argument("--numeros", type=int)
    parser.add_argument("--armazenamento-extra", type=int, default=0)
    parser.add_argument("--meio", choices=MEIOS, default="ESCOLHER")
    parser.add_argument("--vencimento", help="Primeiro vencimento em AAAA-MM-DD. Padrão: hoje.")
    parser.add_argument("--teste", action="store_true", help="Converte o teste grátis após o primeiro pagamento.")
    acoes = parser.add_mutually_exclusive_group()
    acoes.add_argument("--enviar", action="store_true", help="Cria ou recupera a assinatura no ambiente configurado.")
    acoes.add_argument("--liberar-pendente", action="store_true",
                       help="Libera a tentativa local após conferência manual no Asaas, sem criar cobrança.")
    args = parser.parse_args()
    if not args.liberar_pendente and not args.cliente_asaas:
        parser.error("informe --cliente-asaas")
    try:
        config = Config.carregar()
        dados = {k: v for k, v in vars(args).items() if v is not None}
        pedido = Pedido.montar(config, dados)
        resultado = {"slug": pedido.slug, "ambiente": config.ambiente, "valor_mensal": str(pedido.valor)}
        if args.enviar or args.liberar_pendente:
            if os.name == "posix":
                os.umask(0o077)
            config.banco.parent.mkdir(parents=True, exist_ok=True)
            banco, api = Banco(config.banco), Asaas(config)
            if args.liberar_pendente:
                resultado["tentativa_liberada"] = liberar_tentativa(banco, api, pedido)
            else:
                resultado.update(criar_assinatura(config, banco, api, pedido, args.cliente_asaas))
        else:
            resultado["previa"] = pedido.assinatura(codigo_cliente(args.cliente_asaas))
        print(json.dumps(resultado, ensure_ascii=False, indent=2))
    except (EntradaInvalida, Conflito, FalhaAsaas) as erro:
        parser.exit(1, f"Erro: {erro}\n")
    except (ValueError, InvalidOperation, OSError, sqlite3.Error):
        parser.exit(1, "Erro ao ler a configuração, os planos ou o banco de cobrança.\n")


if __name__ == "__main__":
    main()
