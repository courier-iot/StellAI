#!/usr/bin/env bash
# Opens Stella's two ports (the model's and 8092) to your home network and to Tailscale only, never to everyone.
# Runs as root: sudo from the launcher, or the Firewall button in the StellAI window. Rules from older versions,
# which allowed any address, are removed.
# Installed by stellai-setup.sh from the repo (server/linux/); updated with the hub.
LLM_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
# Settings the setup chose for this computer (port, cores, key file, ...): written by stellai-setup.sh
source "$LLM_DIR/launcher.conf" 2>/dev/null || { echo "$LLM_DIR/launcher.conf is missing: run the setup again."; exit 1; }
command -v ufw >/dev/null || { echo "No ufw firewall on this computer: nothing to change."; exit 0; }
ufw status 2>/dev/null | grep -q "Status: active" || { echo "The ufw firewall is off: nothing to change."; exit 0; }
NETS="100.64.0.0/10 $(ip -o -f inet addr show scope global 2>/dev/null \
  | awk '$2 !~ /^(tailscale|docker|br-|veth|virbr)/ {print $4}' \
  | python3 -c 'import ipaddress, sys
for line in sys.stdin:
    try:
        n = ipaddress.ip_interface(line.strip()).network
    except ValueError:
        continue
    if n.is_private:
        print(n)' | sort -u | tr '\n' ' ')"
for P in $PORT 8092; do ufw delete allow $P/tcp >/dev/null 2>&1 || true; done
# the model's port moves up from $PORT when another program has it, so the next 19 are open too (8092 is in range)
for NET in $NETS; do ufw allow from "$NET" to any port $PORT:$((PORT + 19)) proto tcp >/dev/null; done
echo "Firewall: ports $PORT-$((PORT + 19)) and 8092 are open to $NETS(home network and Tailscale only)."
