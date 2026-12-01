#!/usr/bin/env bash
# Firewall del servidor VISION (Ubuntu, ufw). Ajusta las redes a las de la EMI.
set -euo pipefail
USERS_NET=${USERS_NET:-192.168.1.0/24}   # VLAN de usuarios (LAN + Wi-Fi)
ADMIN_NET=${ADMIN_NET:-192.168.1.0/24}   # red desde la que se administra por SSH
ufw default deny incoming
ufw default allow outgoing
ufw allow from "$USERS_NET" to any port 443 proto tcp comment 'VISION HTTPS'
ufw allow from "$USERS_NET" to any port 80 proto tcp comment 'VISION redirección a HTTPS'
ufw allow from "$ADMIN_NET" to any port 22 proto tcp comment 'SSH administración'
# PostgreSQL (5432) no se abre: solo es accesible dentro de Docker.
ufw --force enable
ufw status verbose
