"""Local administrator utility. Run on the panel host; never expose user creation over HTTP."""
import getpass
import json
import sys
import gestao

if len(sys.argv) not in (3, 4) or (len(sys.argv) == 4 and sys.argv[3] != "--password-stdin"):
    raise SystemExit("usage: python manage_gestao_users.py USERNAME '{\"estoque\":[\"admin\"],\"financeiro\":[\"admin\"]}' [--password-stdin]")
try:
    grants = json.loads(sys.argv[2])
except ValueError as exc:
    raise SystemExit("invalid permissions JSON") from exc
password = sys.stdin.readline().rstrip("\r\n") if len(sys.argv) == 4 else getpass.getpass("Senha individual (mín. 12 caracteres): ")
gestao.create_user(sys.argv[1], password, grants, replace=True)
print("Usuário e permissões salvos.")
