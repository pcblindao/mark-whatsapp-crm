param (
    [Parameter(Mandatory)][ValidatePattern('^[a-zA-Z0-9.-]+$')][string]$Servidor,
    [Parameter(Mandatory)][ValidatePattern('^[a-zA-Z0-9.-]+$')][string]$Dominio,
    [Parameter(Mandatory)][string]$ChaveSsh
)

$alertas = [System.Collections.Generic.List[string]]::new()
$codigo = ''
for ($tentativa = 0; $tentativa -lt 2; $tentativa++) {
    $codigo = curl.exe --silent --connect-timeout 4 --max-time 8 -o NUL -w '%{http_code}' "https://$Dominio/entrar/"
    if ($LASTEXITCODE -eq 0 -and $codigo -eq '200') { break }
    if ($tentativa -eq 0) { Start-Sleep -Seconds 3 }
}
if ($codigo -ne '200') { $alertas.Add("A tela de entrada do CRM não respondeu (HTTP $codigo).") }

$consulta = @'
set -euo pipefail
python3 - <<'PY'
import json, subprocess, time
from pathlib import Path

f = Path("/srv/markcloud/markcrm/matriz/catalogo/servidor.json")
d = json.loads(f.read_text(encoding="utf-8"))
agora = int(time.time())
resultado = subprocess.run(["systemctl","show","markcloud-markcrm-backup.service","-p","Result","--value"],
                           capture_output=True, text=True, timeout=4, check=True).stdout.strip()
status = subprocess.run(["/usr/local/bin/markctl","status"], capture_output=True, text=True, timeout=12)
ultimo = d["backups"]["ultimo_em"]
print(json.dumps({
 "coleta_atrasada": agora - d["coletado_em"] > 900,
 "ram": round(100 * d["ram"]["usado_bytes"] / d["ram"]["total_bytes"],1),
 "disco": round(100 * d["disco"]["usado_bytes"] / d["disco"]["total_bytes"],1),
 "disco_acima_de_80": 5 * d["disco"]["usado_bytes"] > 4 * d["disco"]["total_bytes"],
 "backup_falhou": resultado not in ("success",""),
 "backup_atrasado": ultimo is None or agora - ultimo > 30 * 3600,
 "saude_ruim": status.returncode != 0,
}))
PY
#
'@
$opcoesSsh = @('-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=5',
    '-o', 'ServerAliveInterval=5', '-o', 'ServerAliveCountMax=2', '-i', $ChaveSsh, "root@$Servidor", 'timeout 25s bash -s')
$saida = $consulta | ssh.exe @opcoesSsh 2>$null
if ($LASTEXITCODE -ne 0) {
    $alertas.Add('O monitor externo não conseguiu ler a saúde da VPS por SSH.')
} else {
    $dados = $saida | ConvertFrom-Json
    if ($dados.coleta_atrasada) { $alertas.Add('A coleta privada está há mais de 15 minutos sem atualizar.') }
    if ($dados.ram -ge 85) { $alertas.Add("A RAM atingiu $($dados.ram)% de uso.") }
    if ($dados.disco_acima_de_80) { $alertas.Add("O disco atingiu $($dados.disco)% de uso.") }
    if ($dados.backup_falhou) { $alertas.Add('A última rodada diária de backup falhou.') }
    if ($dados.backup_atrasado) { $alertas.Add('A VPS está há mais de 30 horas sem registrar uma cópia local.') }
    if ($dados.saude_ruim) { $alertas.Add('O monitor do host identificou um serviço sem saúde.') }
}
[pscustomobject]@{ ok = $alertas.Count -eq 0; alertas = @($alertas.ToArray()) } | ConvertTo-Json -Compress
