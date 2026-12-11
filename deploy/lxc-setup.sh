#!/usr/bin/env bash
# Run on a Proxmox node. Creates the LXC "vor" (phase 0).
# Adjust VMID, STORAGE, BRIDGE and VLAN to your cluster.
set -euo pipefail

VMID="${VMID:-210}"
STORAGE="${STORAGE:-local-lvm}"
BRIDGE="${BRIDGE:-vmbr0}"
VLAN="${VLAN:-}"                     # for example 30; empty = no VLAN tag
TEMPLATE="${TEMPLATE:?Set TEMPLATE, e.g. local:vztmpl/debian-12-standard_12.12-1_amd64.tar.zst}"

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
  --description "Vör: self-learning assistant (Claude Code + vor-mcp)"

pct start "$VMID"
echo "LXC $VMID started. Next step: run deploy/lxc-within.sh inside the container."
