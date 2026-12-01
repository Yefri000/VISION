# Firewall de Windows para un servidor VISION sin Docker (ejecutar como administrador).
# Abre solo el puerto HTTPS de VISION para la red de usuarios. PostgreSQL no se expone.
param(
  [string]$UsersNet = "192.168.1.0/24",
  [int]$Port = 443
)
New-NetFirewallRule -DisplayName "VISION HTTPS" -Direction Inbound -Protocol TCP -LocalPort $Port `
  -RemoteAddress $UsersNet -Action Allow -Profile Domain,Private
# Asegura que PostgreSQL solo escuche en localhost (postgresql.conf: listen_addresses = 'localhost').
Get-NetFirewallRule -DisplayName "VISION HTTPS" | Format-Table DisplayName, Enabled, Direction, Action
