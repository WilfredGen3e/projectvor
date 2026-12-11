#!/usr/bin/env bash
# Draai op een Proxmox-node. Maakt de LXC "vor" aan (fase 0).
# Pas VMID, STORAGE, BRIDGE en VLAN aan op je cluster.
set -euo pipefail

VMID="${VMID:-210}"
STORAGE="${STORAGE:-local-lvm}"
BRIDGE="${BRIDGE:-vmbr0}"
VLAN="${VLAN:-}"                     # bijvoorbeeld 30; leeg = geen VLAN-tag
TEMPLATE="${TEMPLATE:?Zet TEMPLATE, bijv. local:vztmpl/debian-12-standard_12.12-1_amd64.tar.zst}"

NET="name=eth0,bridge=${BRIDGE},ip=dhcp,firewall=1"
[[ -n "$VLAN" ]] && NET+=",tag=${VLAN}"

pct create "$VMID" "$TEMPLATE" \
  --hostname vor \
  --unprivileged 1 \
  --cores 2 --memory 2048 --swap 512 \
  --rootfs "${STORAGE}:20" \
  --net0 "$NET" \
  --features nesting=1 \
  --onboot 1 \
  --description "Vör: zelflerende assistent (Claude Code + vor-mcp)"

pct start "$VMID"
echo "LXC $VMID gestart. Volgende stap: deploy/lxc-within.sh in de container draaien."
