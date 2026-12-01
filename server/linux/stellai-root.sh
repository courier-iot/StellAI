#!/usr/bin/env bash
# StellAI's root helper. Installed by stellai-setup.sh as /usr/local/lib/stellai/stellai-root.sh, owned by root, and
# only updated by the setup: it never reads or runs anything in Stella's folder (her account could change those).
#   start            before StellAI Server starts: processor to full speed, firewall rules for Stella's ports
#   stop             after it stops: processor back to power saving
#   firewall         refresh the firewall rules (the StellAI window's Firewall button)
#   enable-firewall  turn the ufw firewall on: nothing comes in except from your Tailscale devices, plus Stella's
#                    ports (and SSH, if it runs) from your home network
# Stella's ports: 8080-8099 (her model moves up from 8080 if another program has it) and the hub on 8092.
set -u
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

lan_nets() {   # the private networks this computer is on (home Wi-Fi, wired), not Tailscale, Docker or VMs
  ip -o -f inet addr show scope global 2>/dev/null \
    | awk '$2 !~ /^(tailscale|docker|br-|veth|virbr|vboxnet)/ {print $4}' \
    | python3 -I -c 'import ipaddress, sys
for line in sys.stdin:
    try:
        n = ipaddress.ip_interface(line.strip()).network
    except ValueError:
        continue
    if n.is_private:
        print(n)' | sort -u
}

ufw_on() { command -v ufw >/dev/null && ufw status 2>/dev/null | grep -q "Status: active"; }

rules() {   # $1 = verbose or quiet
  if ! command -v ufw >/dev/null; then [[ $1 == verbose ]] && echo "No ufw firewall on this computer."; return 0; fi
  if [[ -z ${RULES_FORCE:-} ]] && ! ufw_on; then
    [[ $1 == verbose ]] && echo "The ufw firewall is off. Turn it on: StellAI window, Firewall (or the setup's Extras)."
    return 0
  fi
  local nets net
  nets=$(lan_nets)
  # rules from older versions allowed Stella's ports from anywhere
  ufw delete allow 8080/tcp >/dev/null 2>&1 || true
  ufw delete allow 8092/tcp >/dev/null 2>&1 || true
  ufw allow in on tailscale0 comment 'StellAI: your Tailscale devices' >/dev/null 2>&1 || true
  for net in $nets; do
    ufw allow from "$net" to any port 8080:8099 proto tcp comment 'StellAI: home network' >/dev/null
    if ss -ltn 2>/dev/null | grep -qE '[:.]22\s'; then
      ufw allow from "$net" to any port 22 proto tcp comment 'SSH: home network' >/dev/null
    fi
  done
  [[ $1 == verbose ]] && echo "Firewall on. Stella's ports (8080-8099) are open to: Tailscale devices${nets:+ and }$(echo $nets)."
  return 0
}

gov() {
  local g
  for g in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do
    [[ -w $g ]] && echo "$1" > "$g" 2>/dev/null
  done
  return 0
}

case "${1:-}" in
  start) gov performance; rules quiet ;;
  stop) gov powersave ;;
  firewall) rules verbose ;;
  enable-firewall)
    if ! command -v ufw >/dev/null; then echo "ufw isn't installed."; exit 1; fi
    ufw default deny incoming >/dev/null
    ufw default allow outgoing >/dev/null
    RULES_FORCE=1 rules quiet          # the allow rules go in before the firewall goes on (no SSH cut-off)
    ufw --force enable >/dev/null
    rules verbose ;;
  *) echo "usage: $0 start|stop|firewall|enable-firewall"; exit 2 ;;
esac
exit 0
