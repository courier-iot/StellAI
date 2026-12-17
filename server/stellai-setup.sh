#!/usr/bin/env bash
# StellAI server setup for Linux Mint (ThinkPad T470, desktops, anything x86-64)
# Detects the CPU, RAM, graphics card (NVIDIA or AMD), driver and Linux distribution, picks a Qwen3.5 model
# that fits and the packages that match (apt, dnf, pacman or zypper; a CUDA toolkit no newer than the NVIDIA
# driver supports), builds llama.cpp (CUDA for NVIDIA, Vulkan for AMD) and whisper.cpp,
# enables zram, and adds the StellAI window (one menu entry: start and stop Stella, pair phones, logs, tools).
#
# Usage:  chmod +x stellai-setup.sh && ./stellai-setup.sh
#         ./stellai-setup.sh --extras         (add or check extras only: no rebuild, no model questions)
#         MODEL_CHOICE=2 ./stellai-setup.sh   (skip the question: 1=4B, 2=9B, 3=35B-A3B)
# Run again later, it detects the hardware again and offers last time's choices (if the hardware is the same).

set -euo pipefail
MODE=full
for arg in "$@"; do
  case $arg in
    --extras) MODE=extras ;;
    --fresh) MODE=fresh ;;            # ask everything again, ignoring last time's choices
    -h|--help) sed -n '2,13p' "$0"; exit 0 ;;
  esac
done

# ---- Settings you can change ------------------------------------------------
LLM_DIR="$HOME/llm"
STELLAI_REPO="${STELLAI_REPO:-courier-iot/StellAI}"   # where updates come from
PORT=8080
# The model is chosen automatically below (you can override it when asked).
# -----------------------------------------------------------------------------

say() { printf '\n\033[1;32m==> %s\033[0m\n' "$*"; }
warn() { printf '\n\033[1;33m!!  %s\033[0m\n' "$*"; }

# The hub (stellai_hub.py), the model catalog (stellai_tune.py), the StellAI window and the Linux scripts
# (server/linux) live next to this script in the repo's server folder. From a copy of the repo they're used as they
# are; otherwise they come from the newest release on GitHub, each checked against the release's checksum list.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || true)"
SETUP_PATH="$(readlink -f "${BASH_SOURCE[0]:-$0}" 2>/dev/null || true)"
SETUP_ARGS=("$@")
TRUST_DIR="$(mktemp -d)"            # checked copies; this script only runs files from here or from the repo
trap 'rm -rf "$TRUST_DIR"' EXIT
REL_TAG=""; REL_SUMS=""
release_info() {   # the newest release and its checksum list (once)
  [[ -n $REL_TAG ]] && return 0
  local j url
  j=$(curl -fsSL "https://api.github.com/repos/$STELLAI_REPO/releases/latest" 2>/dev/null) || return 1
  REL_TAG=$(python3 -c 'import json, sys; print(json.loads(sys.argv[1])["tag_name"])' "$j" 2>/dev/null) || return 1
  url=$(python3 -c 'import json, sys
for a in json.loads(sys.argv[1]).get("assets") or []:
    if a.get("name") == "stellai-server-files.sha256": print(a["browser_download_url"])' "$j" 2>/dev/null)
  if [[ -z $url ]] || ! REL_SUMS=$(curl -fsSL "$url" 2>/dev/null); then REL_SUMS=""; fi
  return 0
}
# trusted_copy NAME -> prints the path of a checked copy of server/NAME (from the repo next to this script, or
# downloaded from the newest release and checked against its checksum)
trusted_copy() {
  local name="$1" out="$TRUST_DIR/$1" want got
  mkdir -p "$(dirname "$out")"
  if [[ -s $out ]]; then echo "$out"; return 0; fi
  if [[ -n "$SCRIPT_DIR" && -f "$SCRIPT_DIR/$name" ]]; then
    cp "$SCRIPT_DIR/$name" "$out"
  elif release_info && [[ -n $REL_SUMS ]]; then
    want=$(awk -v p="server/$name" '$2 == p || $2 == "*"p {print $1}' <<< "$REL_SUMS")
    curl -fsSL -o "$out" "https://raw.githubusercontent.com/$STELLAI_REPO/$REL_TAG/server/$name" || { rm -f "$out"; return 1; }
    got=$(sha256sum "$out" | cut -d' ' -f1)
    if [[ -z $want || $got != "$want" ]]; then
      rm -f "$out"; warn "$name from release $REL_TAG doesn't match its checksum; not using it"; return 1
    fi
  else
    # releases before 0.39.0 have no checksum list: the newest upload, as before
    curl -fsSL -o "$out" "https://raw.githubusercontent.com/$STELLAI_REPO/HEAD/server/$name" || { rm -f "$out"; return 1; }
  fi
  if [[ $name == *.sh ]]; then bash -n "$out" || { rm -f "$out"; return 1; }
  elif [[ $name == *.py ]]; then
    python3 -c "import sys; compile(open(sys.argv[1], encoding='utf-8').read(), sys.argv[1], 'exec')" "$out" || { rm -f "$out"; return 1; }
  fi
  echo "$out"
}
# put_file SRC DEST [MODE]: into Stella's folder, owned by her account (or by you, without one)
put_file() {
  local mode=${3:-644}
  if [[ ${ISOLATE:-0} == 1 && $2 == "$LLM_DIR"/* ]]; then
    sudo install -o "$STELLA_USER" -g "$STELLA_USER" -m "$mode" "$1" "$2"
  else
    mkdir -p "$(dirname "$2")"; install -m "$mode" "$1" "$2"
  fi
}
install_companion() {
  local name="$1" dest="$2" src
  if [[ -n "$SCRIPT_DIR" && -f "$SCRIPT_DIR/$name" && "$SCRIPT_DIR/$name" -ef "$dest" ]]; then
    return 0   # setup was started from the install folder: keep the installed (maybe auto-updated) copy
  fi
  if ! src=$(trusted_copy "$name"); then
    if [[ -s "$dest" ]]; then warn "Couldn't get $name; keeping the installed copy."; return 0; fi
    warn "Couldn't get $name. Run this script from a copy of the repo (git clone https://github.com/$STELLAI_REPO),"
    warn "or check the internet connection, then run it again."
    exit 1
  fi
  put_file "$src" "$dest" 755
}
# Stella's own account: everything inside her folder runs as her, so files she could change are never run by you
# or by root. as_stella CMD... runs a command as her (as you, without a separate account).
ISOLATE=0
STELLA_USER="$USER"
as_stella() {   # her files are readable by her group (you), never by others
  if [[ $ISOLATE == 1 ]]; then (cd / && sudo -u "$STELLA_USER" -H -- bash -c 'umask 027; exec "$@"' _ "$@")
  else "$@"; fi
}
stella_sh() { as_stella bash -c "$1"; }                     # a shell command line, as her
stella_write() { as_stella tee "$1" >/dev/null; }          # stdin into a file of hers

if [[ $EUID -eq 0 ]]; then
  echo "Run this as your normal user (it will ask for sudo when needed)."; exit 1
fi

# 0. Detect hardware and choose a model ----------------------------------------
RAM_GB=$(awk '/MemTotal/ {printf "%d", $2/1048576 + 0.5}' /proc/meminfo)
PHYS_CORES=$(lscpu -p=core 2>/dev/null | grep -v '^#' | sort -u | wc -l)
[[ "$PHYS_CORES" -lt 1 ]] && PHYS_CORES=2
CPU_NAME=$(lscpu | sed -n 's/^Model name:[[:space:]]*//p' | head -1)

# Linux distribution and its package manager: package names are translated for each one
. /etc/os-release 2>/dev/null || true
DISTRO="${PRETTY_NAME:-Linux}"
if command -v apt-get >/dev/null; then PKG=apt
elif command -v dnf >/dev/null; then PKG=dnf
elif command -v pacman >/dev/null; then PKG=pacman
elif command -v zypper >/dev/null; then PKG=zypper
else
  warn "This Linux ($DISTRO) has no apt, dnf, pacman or zypper; install build tools, cmake, git and curl yourself."
  PKG=none
fi

# pkg_names GENERIC... -> this distribution's package names
pkg_names() {
  local n
  for n in "$@"; do
    case "$PKG:$n" in
      *:git|*:cmake|*:curl|*:qrencode) echo "$n" ;;
      apt:build) echo build-essential ;;
      pacman:build) echo base-devel ;;
      *:build) echo gcc gcc-c++ make ;;
      apt:curl-dev) echo libcurl4-openssl-dev ;;
      dnf:curl-dev|zypper:curl-dev) echo libcurl-devel ;;
      pacman:curl-dev) ;;                                   # part of curl
      apt:zram) echo zram-tools ;;
      *:zram) echo zram-generator ;;
      apt:python) echo python3-venv python3-pip ;;
      pacman:python) echo python python-pip ;;
      *:python) echo python3 python3-pip ;;
      *:node) echo nodejs npm ;;
      apt:vulkan) echo libvulkan-dev glslc mesa-vulkan-drivers ;;
      dnf:vulkan) echo vulkan-loader-devel vulkan-headers glslc mesa-vulkan-drivers ;;
      pacman:vulkan) echo vulkan-icd-loader vulkan-headers shaderc
                     [[ $GPU_VENDOR == amd ]] && echo vulkan-radeon ;;
      zypper:vulkan) echo vulkan-devel shaderc
                     [[ $GPU_VENDOR == amd ]] && echo libvulkan_radeon ;;
      apt:docker) echo docker.io ;;
      dnf:docker) echo moby-engine ;;
      *:docker) echo docker ;;
      apt:poppler|dnf:poppler) echo poppler-utils ;;
      zypper:poppler) echo poppler-tools ;;
      pacman:poppler) echo poppler ;;
      apt:gcc12) echo gcc-12 g++-12 ;;
      apt:cjk) echo fonts-noto-cjk ;;
      dnf:cjk) echo google-noto-sans-cjk-fonts ;;
      pacman:cjk) echo noto-fonts-cjk ;;
      zypper:cjk) echo noto-sans-cjk-fonts ;;
      apt:tk) echo python3-tk ;;
      dnf:tk) echo python3-tkinter ;;
      pacman:tk) echo tk ;;
      zypper:tk) echo python3-tk ;;
      apt:whiptail) echo whiptail ;;
      pacman:whiptail) echo libnewt ;;
      *:whiptail) echo newt ;;
      *:gcc12) ;;
    esac
  done
  return 0
}

PKG_REFRESHED=0
pkg_install() {
  local names
  read -r -a names <<< "$(pkg_names "$@" | tr '\n' ' ')"
  [[ ${#names[@]} -eq 0 || $PKG == none ]] && return 0
  if [[ $PKG_REFRESHED -eq 0 ]]; then
    case $PKG in
      apt) sudo apt-get update ;;
      dnf) sudo dnf makecache -q || true ;;
      pacman) sudo pacman -Syu --noconfirm ;;   # Arch: refresh only together with an upgrade
      zypper) sudo zypper --non-interactive refresh ;;
    esac
    PKG_REFRESHED=1
  fi
  case $PKG in
    apt) sudo apt-get install -y "${names[@]}" ;;
    dnf) sudo dnf install -y "${names[@]}" ;;
    pacman) sudo pacman -S --needed --noconfirm "${names[@]}" ;;
    zypper) sudo zypper --non-interactive install "${names[@]}" ;;
  esac
}

# ---- Language of the first screens ---------------------------------------------------------------------------
# English is the default. The few screens of the easy path are also shown in Spanish, French, German, Portuguese,
# Japanese and Chinese when the computer's language ($LANG, or STELLAI_LANG=es) is one of them. The detailed
# (Custom) screens stay in English. The language is also Stella's language and her speech recognition's.
SETUP_LANG=${STELLAI_LANG:-${LANG:-en}}; SETUP_LANG=${SETUP_LANG%%[_.@-]*}; SETUP_LANG=${SETUP_LANG,,}
case $SETUP_LANG in es|fr|de|pt|ja|zh) ;; *) SETUP_LANG=en ;; esac
declare -A TR=(
  [es.easy_t]="Configuración" [es.easy_q]="¿Cómo quieres instalar StellAI?"
  [es.easy]="Fácil (recomendado): StellAI elige todo para este equipo" [es.custom]="Personalizado: elige cada opción (en inglés)"
  [es.rating]="Qué esperar en este equipo" [es.go]="¿Empezar la instalación? Tarda entre 15 y 45 minutos."
  [fr.easy_t]="Installation" [fr.easy_q]="Comment installer StellAI ?"
  [fr.easy]="Simple (recommandé) : StellAI choisit tout pour cet ordinateur" [fr.custom]="Personnalisé : chaque choix (en anglais)"
  [fr.rating]="À quoi s'attendre sur cet ordinateur" [fr.go]="Commencer l'installation ? Cela prend 15 à 45 minutes."
  [de.easy_t]="Einrichtung" [de.easy_q]="Wie soll StellAI installiert werden?"
  [de.easy]="Einfach (empfohlen): StellAI wählt alles für diesen Computer" [de.custom]="Benutzerdefiniert: jede Wahl selbst (auf Englisch)"
  [de.rating]="Was Sie auf diesem Computer erwarten können" [de.go]="Installation starten? Das dauert 15 bis 45 Minuten."
  [pt.easy_t]="Instalação" [pt.easy_q]="Como quer instalar o StellAI?"
  [pt.easy]="Fácil (recomendado): o StellAI escolhe tudo para este computador" [pt.custom]="Personalizado: escolha cada opção (em inglês)"
  [pt.rating]="O que esperar neste computador" [pt.go]="Começar a instalação? Leva de 15 a 45 minutos."
  [ja.easy_t]="セットアップ" [ja.easy_q]="StellAI をどのようにインストールしますか?"
  [ja.easy]="かんたん(おすすめ): このコンピューターに合わせて自動で選びます" [ja.custom]="カスタム: すべて自分で選ぶ(英語)"
  [ja.rating]="このコンピューターでの動作の目安" [ja.go]="インストールを開始しますか? 15〜45分かかります。"
  [zh.easy_t]="安装" [zh.easy_q]="要如何安装 StellAI?"
  [zh.easy]="简单(推荐):StellAI 为这台电脑自动选择一切" [zh.custom]="自定义:逐项选择(英文)"
  [zh.rating]="这台电脑上的预期表现" [zh.go]="开始安装吗?需要 15 到 45 分钟。"
  [en.easy_t]="StellAI setup" [en.easy_q]="How should StellAI be installed?"
  [en.easy]="Easy (recommended): StellAI picks everything for this computer" [en.custom]="Custom: choose each setting yourself"
  [en.rating]="What to expect on this computer" [en.go]="Start installing? It takes 15-45 minutes."
)
ltext() { local k="$SETUP_LANG.$1"; printf '%s' "${TR[$k]:-${TR[en.$1]}}"; }
# The rest of the screens: the translation files next to this script (server/i18n/<lang>.json), line by line; any
# text or line without a translation stays English (texts with numbers in them, mostly). 0.45.
declare -A TRC=()
if [[ $SETUP_LANG != en && -f "$SCRIPT_DIR/i18n/$SETUP_LANG.json" ]] && command -v python3 >/dev/null; then
  while IFS= read -r -d '' k && IFS= read -r -d '' v; do TRC[$k]=$v; done < <(python3 -c '
import json, sys
for k, v in json.load(open(sys.argv[1], encoding="utf-8")).items():
    if not k.startswith("_") and "\0" not in k + v:
        sys.stdout.write(k + "\0" + v + "\0")' "$SCRIPT_DIR/i18n/$SETUP_LANG.json" 2>/dev/null)
fi
trl() {          # a text in the setup's language: whole, else each line that has a translation
  local text=$1 out="" line
  (( ${#TRC[@]} )) || { printf '%s' "$text"; return; }
  if [[ -n ${TRC[$text]+x} ]]; then printf '%s' "${TRC[$text]}"; return; fi
  while IFS= read -r line || [[ -n $line ]]; do
    if [[ -n $line && -n ${TRC[$line]+x} ]]; then out+="${TRC[$line]}"$'\n'; else out+="$line"$'\n'; fi
  done <<< "$text"
  printf '%s' "${out%$'\n'}"
}

# ---- Setup screens -----------------------------------------------------------------------------------------
# Menu screens (whiptail, arrow keys and space bar) when the terminal allows, plain questions otherwise
# (or with PLAIN_UI=1). Any question can be answered ahead for an unattended run: ANSWER_<key>=y or n,
# e.g. ANSWER_blender=y ANSWER_freecad=n MODEL_CHOICE=qwen3.6-27b ./stellai-setup.sh
UI=plain
declare -A ANS=()
ui_init() {
  [[ -t 0 && -t 1 && -z "${PLAIN_UI:-}" ]] || return 0
  if ! command -v whiptail >/dev/null; then pkg_install whiptail >/dev/null 2>&1 || true; fi
  command -v whiptail >/dev/null && UI=whiptail
  return 0
}
ui_size() {
  local r c
  r=$(tput lines 2>/dev/null || echo 24); c=$(tput cols 2>/dev/null || echo 80)
  UI_H=$(( r > 32 ? 28 : r - 4 )); UI_W=$(( c > 104 ? 100 : c - 4 ))
  (( UI_H < 12 )) && UI_H=12
  (( UI_W < 60 )) && UI_W=60
  return 0
}
# ui_msg TITLE TEXT
ui_msg() {
  set -- "$(trl "$1")" "$(trl "$2")"
  if [[ $UI == whiptail ]]; then
    ui_size; whiptail --title "$1" --scrolltext --msgbox "$2" "$UI_H" "$UI_W" || true
  else
    say "$1"; printf '%s\n' "$2" | sed 's/^/    /'
  fi
}
# ask_yn KEY QUESTION [default y|n] -> success for yes. Remembers the answer; ANSWER_KEY=y|n answers ahead.
ask_yn() {
  local key=$1 q def=${3:-n} env="ANSWER_$1" a=""
  q=$(trl "$2")
  a=${ANS[$key]:-${!env:-}}
  if [[ -z $a ]]; then
    if [[ $UI == whiptail ]]; then
      ui_size
      if [[ $def == y ]]; then whiptail --title "StellAI setup" --yesno "$q" 14 "$UI_W" && a=y || a=n
      else whiptail --title "StellAI setup" --defaultno --yesno "$q" 14 "$UI_W" && a=y || a=n; fi
    else
      local hint="[y/N]"; [[ $def == y ]] && hint="[Y/n]"
      [[ -t 0 ]] || printf '%s %s\n' "$q" "$hint"      # (read -p shows its question only on a terminal)
      read -r -p "$q $hint " a || a=""
      a=${a,,}; [[ -z $a ]] && a=$def
      [[ $a == y* ]] && a=y || a=n
    fi
  fi
  a=${a,,}; [[ $a == y* ]] && a=y || a=n
  ANS[$key]=$a
  [[ $a == y ]]
}
# ui_menu VAR TITLE TEXT DEFAULT TAG DESC [TAG DESC ...]
ui_menu() {
  local __var=$1 title text def=$4 out="" n="" pairs=()
  title=$(trl "$2"); text=$(trl "$3")
  shift 4
  while (( $# >= 2 )); do pairs+=("$1" "$(trl "$2")"); shift 2; done
  set -- "${pairs[@]}"
  if [[ $UI == whiptail ]]; then
    ui_size
    out=$(whiptail --title "$title" --default-item "$def" --menu "$text" "$UI_H" "$UI_W" $(( UI_H - 9 )) "$@" \
          3>&1 1>&2 2>&3) || out=$def
  else
    local tags=() i=1
    echo; echo "  $title"; printf '%s\n' "$text" | sed 's/^/    /'
    while (( $# >= 2 )); do
      tags+=("$1"); printf '    %2d) %s%s\n' "$i" "$2" "$([[ $1 == "$def" ]] && echo '   <- default')"
      i=$((i + 1)); shift 2
    done
    read -r -p "    Number [Enter = default]: " n || n=""
    if [[ $n =~ ^[0-9]+$ ]] && (( n >= 1 && n <= ${#tags[@]} )); then out=${tags[$((n - 1))]}; else out=$def; fi
  fi
  printf -v "$__var" '%s' "$out"
}
# ui_check VAR TITLE TEXT TAG DESC on|off [...] -> VAR = selected tags, space-separated
ui_check() {
  local __var=$1 title text out="" n="" triples=()
  title=$(trl "$2"); text=$(trl "$3")
  shift 3
  while (( $# >= 3 )); do triples+=("$1" "$(trl "$2")" "$3"); shift 3; done
  set -- "${triples[@]}"
  if [[ $UI == whiptail ]]; then
    ui_size
    out=$(whiptail --title "$title" --separate-output --checklist "$text" "$UI_H" "$UI_W" $(( UI_H - 9 )) "$@" \
          3>&1 1>&2 2>&3) || out="__keep__"
    if [[ $out == "__keep__" ]]; then      # Cancel keeps the defaults
      out=""; while (( $# >= 3 )); do [[ $3 == on ]] && out+="$1 "; shift 3; done
    fi
    out=$(echo $out)
  else
    local tags=() descs=() states=() i
    while (( $# >= 3 )); do tags+=("$1"); descs+=("$2"); states+=("$3"); shift 3; done
    while true; do
      echo; echo "  $title"; printf '%s\n' "$text" | sed 's/^/    /'
      for i in "${!tags[@]}"; do printf '    %2d) [%s] %s\n' $((i + 1)) "$([[ ${states[$i]} == on ]] && echo x || echo ' ')" "${descs[$i]}"; done
      read -r -p "    Numbers to switch on/off (e.g. 2 5), Enter when done: " n || n=""
      [[ -z $n ]] && break
      for i in $n; do
        [[ $i =~ ^[0-9]+$ ]] && (( i >= 1 && i <= ${#tags[@]} )) || continue
        if [[ ${states[$((i - 1))]} == on ]]; then states[$((i - 1))]=off; else states[$((i - 1))]=on; fi
      done
    done
    for i in "${!tags[@]}"; do [[ ${states[$i]} == on ]] && out+="${tags[$i]} "; done
    out=${out% }
  fi
  printf -v "$__var" '%s' "$out"
}
# ui_input VAR TITLE TEXT DEFAULT
ui_input() {
  local __var=$1 out=""
  set -- "$1" "$(trl "$2")" "$(trl "$3")" "$4"
  if [[ $UI == whiptail ]]; then
    ui_size; out=$(whiptail --title "$2" --inputbox "$3" 12 "$UI_W" "$4" 3>&1 1>&2 2>&3) || out=$4
  else
    read -r -p "$3 [$4]: " out || out=""; out=${out:-$4}
  fi
  printf -v "$__var" '%s' "$out"
}

# ver_le A B: true if version A <= version B (12.4 <= 13.0)
ver_le() { [[ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | head -1)" == "$1" ]]; }

ui_init

# Inside a Proxmox (LXC) container? The graphics cards' driver lives on the Proxmox host; the container needs the
# same driver version's programs and libraries (not its kernel part). stellai-proxmox.sh sets the container up.
IN_CT=$(systemd-detect-virt -c 2>/dev/null || true)
[[ $IN_CT == none ]] && IN_CT=""
nvidia_userspace_sync() {
  [[ -e /dev/nvidiactl ]] || return 0
  local want="" have run
  [[ -r /proc/driver/nvidia/version ]] && \
    want=$(grep -m1 'Kernel Module' /proc/driver/nvidia/version | grep -oE '[0-9]{3}\.[0-9]+(\.[0-9]+)?' | head -1)
  [[ -z $want && -s "$LLM_DIR/.host-nvidia-version" ]] && want=$(tr -dc '0-9.' < "$LLM_DIR/.host-nvidia-version")
  [[ -n $want ]] || return 0
  have=$(nvidia-smi --query-gpu=driver_version --format=csv,noheader 2>/dev/null | head -1 || true)
  [[ $have == "$want" ]] && return 0
  say "Installing the NVIDIA driver programs $want to match the Proxmox host${have:+ (found $have)}"
  run="/var/tmp/NVIDIA-Linux-x86_64-$want.run"      # root's own copy: root never runs a file another user could change
  sudo rm -f "$run"
  sudo curl -fL -o "$run" "https://download.nvidia.com/XFree86/Linux-x86_64/$want/NVIDIA-Linux-x86_64-$want.run" \
    || { warn "Couldn't download NVIDIA driver $want; the graphics cards won't work in this container"; return 0; }
  pkg_install build >/dev/null 2>&1 || true
  sudo sh "$run" --no-kernel-module --silent --no-x-check --no-nouveau-check --no-questions \
    || warn "The NVIDIA driver programs didn't install; see /var/log/nvidia-installer.log"
  # apt must never replace them with another version (that silently drops Stella back to the processor)
  printf 'Package: nvidia-driver* nvidia-utils* libnvidia-compute* libnvidia-gl* nvidia-kernel* nvidia-dkms*\nPin: release *\nPin-Priority: -1\n' \
    | sudo tee /etc/apt/preferences.d/stellai-no-nvidia-driver >/dev/null
}
if [[ -n $IN_CT ]]; then
  echo "    Running in a $IN_CT container (Proxmox): zram, power settings and the firewall are left to the host"
  nvidia_userspace_sync
fi
GPU_NAME=""
GPU_VENDOR=""
VRAM_GB=0
NV_CUDA=""   # newest CUDA version the NVIDIA driver supports
NV_CC=""     # GPU compute capability, e.g. 7.5
if command -v nvidia-smi >/dev/null && nvidia-smi >/dev/null 2>&1; then
  GPU_VENDOR=nvidia
  GPU_NAME=$(nvidia-smi --query-gpu=name --format=csv,noheader | head -1)
  VRAM_MB=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits | head -1 | tr -dc '0-9')
  VRAM_GB=$(( (${VRAM_MB:-0} + 512) / 1024 ))
  NV_CUDA=$(nvidia-smi | sed -n 's/.*CUDA Version: *\([0-9.]*\).*/\1/p' | head -1)
  NV_CC=$(nvidia-smi --query-gpu=compute_cap --format=csv,noheader 2>/dev/null | head -1 | tr -dc '0-9.')
elif lspci 2>/dev/null | grep -Ei 'vga|3d' | grep -qi nvidia; then
  warn "This computer has an NVIDIA graphics card, but its driver isn't installed."
  echo "    To use it: Menu > Driver Manager > choose the recommended NVIDIA driver > Apply Changes,"
  echo "    reboot, then run this script again."
  ask_yn nodriver "This computer has an NVIDIA graphics card, but its driver isn't installed (Menu > Driver Manager, reboot, run setup again).
Continue without the graphics card for now?" n || exit 1
else
  # AMD graphics card with its own memory: runs through Vulkan (the open-source Mesa driver)
  for d in /sys/class/drm/card[0-9]/device; do
    [[ "$(cat "$d/vendor" 2>/dev/null)" == "0x1002" && -r "$d/mem_info_vram_total" ]] || continue
    vb=$(cat "$d/mem_info_vram_total")
    vg=$(( (vb / 1048576 + 512) / 1024 ))
    if (( vg >= 4 && vg > VRAM_GB )); then
      GPU_VENDOR=amd; VRAM_GB=$vg
      GPU_NAME=$(lspci 2>/dev/null | grep -Ei 'vga|3d|display' | grep -Ei 'amd|ati' | head -1 | sed 's/.*: //' || true)
      GPU_NAME=${GPU_NAME:-AMD graphics}
    fi
  done
fi

LOGICAL_CPUS=$(nproc)

# 0b. What this computer is: the server, a client of another server, or both --------------------------------
# A 2-core laptop without a usable graphics card answers far slower than a desktop with a GPU, and every device
# shares the same chats anyway, so weak machines are offered "client" first: just the desktop chat and avatar
# screen, pointed at the stronger server. Answer ahead with ROLE=server|client|both (CLIENT_ONLY=1 = client).
WEAK=0
if [[ $VRAM_GB -eq 0 && $PHYS_CORES -le 2 ]] || [[ $RAM_GB -lt 8 ]]; then WEAK=1; fi
if [[ $WEAK -eq 1 ]]; then ROLE_DEF=client
elif [[ -n ${IN_CT:-} || -z ${DISPLAY:-}${WAYLAND_DISPLAY:-} ]]; then ROLE_DEF=server
else ROLE_DEF=both; fi
ROLE=${ROLE:-}
[[ "${CLIENT_ONLY:-}" == "1" ]] && ROLE=client
[[ "${CLIENT_ONLY:-}" == "0" && $ROLE_DEF == client ]] && ROLE_DEF=both
if [[ -z $ROLE ]]; then
  R_TEXT="Server: Stella's model runs here. Client: this computer chats with Stella running on another one."
  [[ $WEAK -eq 1 ]] && R_TEXT+="

This computer is slow for running Stella itself (${PHYS_CORES} cores, ${RAM_GB} GB RAM, no usable graphics card): as a client of a stronger server it gets the same chats and much faster answers, with nothing big installed."
  ui_menu ROLE "What should this computer be?" "$R_TEXT" "$ROLE_DEF" \
    both "Server and client: Stella runs here, and you chat with her here too" \
    server "Server only: Stella runs here for your phones and computers (no desktop shortcuts)" \
    client "Client only: chat with Stella on another computer (nothing big installed here)"
fi
[[ $ROLE == server || $ROLE == client ]] || ROLE=both
if [[ $ROLE == client ]]; then
    mkdir -p "$LLM_DIR"
    if ! command -v tailscale >/dev/null; then
      if ask_yn tailscale "Install Tailscale? It lets this computer find and reach your StellAI server, at home and away." y; then
        curl -fsSL https://tailscale.com/install.sh | sh && sudo tailscale up || warn "Tailscale didn't finish; run 'sudo tailscale up' later"
      fi
    fi
    # StellAI servers among your Tailscale devices
    SRV=""
    if command -v tailscale >/dev/null && command -v python3 >/dev/null; then
      mapfile -t FOUND < <(tailscale status --json 2>/dev/null | python3 -c '
import json, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor
try:
    st = json.load(sys.stdin)
except ValueError:
    sys.exit()
me = (st.get("Self") or {}).get("UserID")
peers = [p for p in (st.get("Peer") or {}).values() if p.get("Online") and p.get("UserID") == me]
def probe(p):
    ip = next((i for i in p.get("TailscaleIPs") or [] if "." in i), "")
    for path in ("/move/hello", "/health"):
        try:
            with urllib.request.urlopen(f"http://{ip}:8092{path}", timeout=2) as r:
                d = json.loads(r.read() or b"{}")
            if d.get("stellai") or d.get("ok"):
                name = p.get("HostName") or ip
                return ip + "\t" + name + (" (moved away: a client now)" if d.get("signpost") else "")
        except Exception:
            pass
    return None
with ThreadPoolExecutor(16) as ex:
    for line in ex.map(probe, peers):
        if line:
            print(line)' 2>/dev/null || true)
      if (( ${#FOUND[@]} )); then
        items=(); for l in "${FOUND[@]}"; do items+=("${l%%$'\t'*}" "${l#*$'\t'}"); done
        items+=(other "Another address")
        ui_menu SRV "Your StellAI server" "StellAI servers found on your Tailscale devices:" "${items[0]}" "${items[@]}"
        [[ $SRV == other ]] && SRV=""
      fi
    fi
    [[ -n $SRV ]] || \
    ui_input SRV "Other StellAI server" "Server address (its Tailscale address works at home and away, e.g. 100.101.102.103)" ""
    SRV=${SRV#http://}; SRV=${SRV#https://}; SRV=${SRV%%/*}; SRV=${SRV%%:*}
    read -r -s -p "API key (shown by StellAI Server on that computer): " SKEY; echo
    umask 077
    printf '%s' "$SKEY" > "$LLM_DIR/client-key.txt"
    printf 'SERVER="%s"\n' "$SRV" > "$LLM_DIR/client.conf"
    umask 022
    mkdir -p "$HOME/.local/share/applications"
    cat > "$LLM_DIR/open-web-chat.sh" <<EOF
#!/usr/bin/env bash
# Opens StellAI on the server $SRV (client mode: this computer doesn't run the model)
xdg-open "http://$SRV:8092/#key=\$(cat "$LLM_DIR/client-key.txt")"
EOF
    chmod +x "$LLM_DIR/open-web-chat.sh"
    cat > "$HOME/.local/share/applications/stellai-web-chat.desktop" <<EOF
[Desktop Entry]
Name=StellAI
Comment=Chat with Stella (runs on $SRV)
Exec=$LLM_DIR/open-web-chat.sh
Icon=internet-chat
Terminal=false
Type=Application
Categories=Utility;
EOF
    cat > "$LLM_DIR/open-avatar.sh" <<EOF
#!/usr/bin/env bash
# Stella's avatar screen, from the server $SRV (client mode)
xdg-open "http://$SRV:8092/avatar#key=\$(cat "$LLM_DIR/client-key.txt")"
EOF
    chmod +x "$LLM_DIR/open-avatar.sh"
    cat > "$HOME/.local/share/applications/stellai-avatar.desktop" <<EOF
[Desktop Entry]
Name=StellAI Avatar
Comment=Stella's avatar screen (runs on $SRV)
Exec=$LLM_DIR/open-avatar.sh
Icon=face-smile
Terminal=false
Type=Application
Categories=Utility;
EOF
    if curl -fsS -m 5 "http://$SRV:8092/health" >/dev/null 2>&1; then
      say "Done! Open \"StellAI\" from the menu (server $SRV answers)"
    else
      warn "Couldn't reach http://$SRV:8092 right now. Make sure StellAI Server is running there; then open \"StellAI\" from the menu."
    fi
    echo "    To run Stella on this computer after all: ROLE=both $0   (or ROLE=server)"
    exit 0
fi

# 0b2. Stella's own account ------------------------------------------------------------------------------------
# The server runs as the user "stellai" in /opt/stellai: code Stella runs (her Python runner, tools) can't read your
# home folder, can't use sudo, and can't change anything you or root run (the StellAI window and this setup live in
# your own folder, root's helpers in /usr/local/lib/stellai). SEPARATE_ACCOUNT=0 keeps the old way (~/llm, as you).
# Inside a Proxmox container the login user is already Stella's own account.
OWNER_DIR="$HOME/.local/share/stellai"
mkdir -p "$OWNER_DIR"
if [[ ${SEPARATE_ACCOUNT:-1} == 1 && $USER != stellai ]]; then
  ISOLATE=1
  STELLA_USER=stellai
  LLM_DIR=${STELLAI_HOME:-/opt/stellai}
fi
MOVED_FROM=""
if [[ $ISOLATE == 1 ]]; then
  say "Stella's own account: she runs as the user 'stellai' in $LLM_DIR"
  sudo -v
  getent group stellai >/dev/null || sudo groupadd --system stellai
  id stellai >/dev/null 2>&1 || sudo useradd --system --gid stellai --home-dir "$LLM_DIR" --no-create-home \
    --shell /usr/sbin/nologin --comment "StellAI server (Stella)" stellai
  # video/render: the graphics card; dialout: robot arms and other USB boards (0.45)
  for g in video render dialout; do if getent group "$g" >/dev/null; then sudo usermod -aG "$g" stellai; fi; done
  # You read her logs, key and settings through her group (the StellAI window right away; a file manager after
  # you next log in). This script carries on with that group, so it can see what's already installed.
  getent group stellai | cut -d: -f4 | tr ',' '\n' | grep -qx "$USER" || sudo usermod -aG stellai "$USER"
  if ! id -nG | grep -qw stellai; then
    if [[ -z ${STELLAI_SG:-} && -n $SETUP_PATH && -f $SETUP_PATH ]] && command -v sg >/dev/null; then
      export STELLAI_SG=1 ROLE
      exec sg stellai -c "$(printf '%q ' bash "$SETUP_PATH" "${SETUP_ARGS[@]}")"
    fi
    warn "Couldn't switch to the stellai group here; log out and back in, then run the setup again if anything fails."
  fi
  # keep sudo's password fresh during long builds (stops when this script ends)
  # (its output goes nowhere, so nothing waits on it after the setup ends)
  ( while kill -0 $$ 2>/dev/null; do sudo -n true 2>/dev/null; sleep 20; done ) >/dev/null 2>&1 </dev/null &
  # An install from before 0.39.0 lives in ~/llm and runs as you: it moves (chats, models and settings come along)
  if [[ -d "$HOME/llm" && ! -L "$HOME/llm" && ! -e "$LLM_DIR/launcher.conf" && -e "$HOME/llm/model.conf" ]]; then
    say "Moving Stella from ~/llm to $LLM_DIR"
    pkill -f "$HOME/llm/start-server-network.sh" 2>/dev/null || true
    sudo systemctl stop stellai 2>/dev/null || true
    sleep 2
    pkill -f "$HOME/llm/llama.cpp/build/bin" 2>/dev/null || true
    if [[ -d $LLM_DIR && -z $(sudo ls -A "$LLM_DIR" 2>/dev/null) ]]; then sudo rmdir "$LLM_DIR"; fi
    if [[ -e $LLM_DIR ]]; then
      warn "$LLM_DIR already exists, so ~/llm can't move there. Move or delete one of them, then run this again."
      exit 1
    fi
    sudo mkdir -p "$(dirname "$LLM_DIR")"
    [[ "$(stat -c %d "$HOME")" == "$(stat -c %d "$(dirname "$LLM_DIR")")" ]] || \
      warn "~/llm is on another drive than $LLM_DIR: copying it (models are big, this can take a while)"
    sudo mv "$HOME/llm" "$LLM_DIR"
    ln -s "$LLM_DIR" "$HOME/llm"          # the old path keeps working for you
    MOVED_FROM="$HOME/llm"
  fi
  sudo mkdir -p "$LLM_DIR"
  sudo chown -R stellai:stellai "$LLM_DIR"
  sudo chmod -R g+rX,o-rwx "$LLM_DIR"
  sudo find "$LLM_DIR" -type d -exec chmod g+s {} + 2>/dev/null || true
  if [[ -n $MOVED_FROM ]]; then
    # paths inside settings and the Python environments still name the old folder
    { sudo find "$LLM_DIR" -maxdepth 1 -name '*.conf' -print0
      sudo find "$LLM_DIR/3d" "$LLM_DIR/shapegen" -maxdepth 1 -type f \( -name '*.json' -o -name '*.py' \) -print0
      sudo find "$LLM_DIR/venv" "$LLM_DIR/skidl-venv" "$LLM_DIR/shapegen/venv" \( -path '*/bin/*' -type f -size -64k \) \
        -print0 -o \( -path '*/site-packages/*' \( -name '*.pth' -o -name '*.egg-link' -o -name direct_url.json \) \) -print0
    } 2>/dev/null | sudo xargs -0 -r grep -lIZ -e "$MOVED_FROM/" 2>/dev/null \
      | sudo xargs -0 -r sed -i "s#$MOVED_FROM/#$LLM_DIR/#g" || true
    # the photo-to-3D model download (~5 GB) comes along instead of being fetched again
    if [[ -d "$HOME/.cache/huggingface/hub" ]]; then
      for d in "$HOME"/.cache/huggingface/hub/models--tencent--Hunyuan3D*; do
        [[ -d $d ]] || continue
        sudo mkdir -p "$LLM_DIR/.cache/huggingface/hub" && sudo mv "$d" "$LLM_DIR/.cache/huggingface/hub/" || true
      done
      sudo chown -R stellai:stellai "$LLM_DIR/.cache" 2>/dev/null || true
    fi
    # the old service ran as you; it's replaced at the end
    say "Moved. Your old ~/llm now points to $LLM_DIR."
  fi
fi
as_stella mkdir -p "$LLM_DIR/models" "$LLM_DIR/logs"
KEY_FILE="$LLM_DIR/api-key.txt"

# 0c. Plan the install: screens for graphics cards, memory, the model, the helper and extras ------------------
# The catalog, the ranking for this computer and the exact Hugging Face files come from stellai_tune.py (the
# same file the Windows app and the hub use). Its speed figures are estimates; step 5c measures the real ones.
command -v python3 >/dev/null || pkg_install python
install_companion stellai_tune.py "$LLM_DIR/stellai_tune.py"     # the hub's copy
TUNE_PY=$(trusted_copy stellai_tune.py)                            # the copy this script runs
TUNE_DIR=$(dirname "$TUNE_PY")
ui_init
HW_JSON=$(python3 "$TUNE_PY" detect --dir "$LLM_DIR" 2>/dev/null || echo '{"gpus": []}')
hwq() { python3 -c 'import json, sys; h = json.loads(sys.argv[1]); exec(sys.argv[2])' "$HW_JSON" "$1"; }
HAS_AVX2=$(hwq 'print(1 if h.get("avx2") else 0)')
DISK_FREE_GB=$(hwq 'print(int(h.get("disk_free_gb") or 0))')
mapfile -t GPU_ROWS < <(hwq 'for g in h.get("gpus", []): print(g["index"], g["vram_gb"], g["name"], sep="\t")')

# Screen 1: what this computer has
HW_TEXT="Processor:  ${CPU_NAME:-unknown}
            ${PHYS_CORES} cores / ${LOGICAL_CPUS} threads, AVX2: $([[ $HAS_AVX2 == 1 ]] && echo yes || echo 'no (older CPU: the graphics cards matter more)')
Memory:     ${RAM_GB} GB
Disk free:  ${DISK_FREE_GB} GB in $LLM_DIR
Linux:      $DISTRO (packages from $PKG)
"
if (( ${#GPU_ROWS[@]} )); then
  for row in "${GPU_ROWS[@]}"; do IFS=$'\t' read -r gi gv gn <<< "$row"; HW_TEXT+="Graphics:   card $gi: $gn, $gv GB
"; done
else
  HW_TEXT+="Graphics:   none usable (Stella will run on the processor)
"
fi
case $GPU_VENDOR in
  nvidia) HW_TEXT+="
llama.cpp will be built for NVIDIA CUDA (driver supports up to CUDA ${NV_CUDA:-?}), Vulkan as a fallback." ;;
  amd) HW_TEXT+="
llama.cpp will be built for Vulkan on the AMD card." ;;
  *) HW_TEXT+="
llama.cpp will be built for exactly this processor." ;;
esac
RATING_TEXT=$(python3 "$TUNE_PY" assess --hw "$HW_JSON" 2>/dev/null || true)
[[ -n $RATING_TEXT ]] && HW_TEXT+="
$(ltext rating):
$RATING_TEXT
"
# Easy setup: one question, then StellAI picks what the Custom screens would recommend (EASY=1 or EASY=0 ahead)
EASY=${EASY:-}
if [[ -z $EASY && $MODE != extras ]]; then
  ui_menu EASY_SEL "$(ltext easy_t)" "$HW_TEXT
$(ltext easy_q)" easy easy "$(ltext easy)" custom "$(ltext custom)"
  [[ $EASY_SEL == custom ]] && EASY=0 || EASY=1
fi
[[ $EASY == 1 ]] || ui_msg "StellAI setup: this computer" "$HW_TEXT

Next: which graphics cards and how much memory Stella may use, then the model, the helper and extras. Nothing is downloaded until you confirm the summary."

# Last time's choices (setup-answers.conf, read as plain values: nothing in it is run). Offered again only when
# this computer's hardware is the same; --extras always uses them.
declare -A LAST=()
HW_PRINT="$RAM_GB GB|$(printf '%s;' "${GPU_ROWS[@]}")"
if [[ -r "$LLM_DIR/setup-answers.conf" && $MODE != fresh ]]; then
  while IFS= read -r line; do
    if [[ $line =~ ^([A-Z_]+)=\"([^\"]*)\"$ ]]; then LAST[${BASH_REMATCH[1]}]=${BASH_REMATCH[2]}; fi
  done < "$LLM_DIR/setup-answers.conf"
fi
REUSE=0
if [[ -n ${LAST[MODEL_CHOICE]:-}${LAST[CUSTOM_URL]:-} ]]; then
  if [[ ${LAST[HW]:-} != "$HW_PRINT" ]]; then
    [[ $MODE == extras || $EASY == 1 ]] || ui_msg "New hardware" "This computer changed since the last setup (${LAST[HW]:-unknown} before, $HW_PRINT now), so every choice is offered again with fresh recommendations."
  fi
  if [[ $MODE == extras ]] || { [[ $EASY != 1 && ${LAST[HW]:-} == "$HW_PRINT" ]] && ask_yn reuse "Use the same choices as last time?

Model:        ${LAST[MODEL_LABEL]:-${LAST[MODEL_CHOICE]:-}}
Conversation: $(( ${LAST[NET_CONTEXT]:-0} / 1024 ))K tokens
Cards:        ${LAST[LLAMA_GPUS_SEL]:-none (processor)}
Memory:       ${LAST[RAM_BUDGET_GB]:-?} GB
Helper:       ${LAST[HELPER_SEL]:-cpu}
Voice:        ${LAST[WHISPER_NAME]:-?}
Extras:       ${LAST[X_SEL]:-none}

No: every screen again (models ranked for this computer)." y; }; then
    REUSE=1
  fi
elif [[ $MODE == extras ]]; then
  warn "No earlier choices found here (setups before 0.39.0 didn't keep them): run the full setup once."
  exit 1
fi

# Screen 2: graphics cards for Stella's model
LLAMA_GPUS_SEL=""
GPU_IDS_ALL=$(hwq 'print(",".join(str(g["index"]) for g in h.get("gpus", [])))')
if [[ $REUSE == 1 ]]; then
  LLAMA_GPUS_SEL=${LAST[LLAMA_GPUS_SEL]:-}
elif [[ $EASY == 1 ]]; then
  LLAMA_GPUS_SEL=$GPU_IDS_ALL                  # every card
elif [[ $GPU_VENDOR == nvidia ]] && (( ${#GPU_ROWS[@]} >= 2 )); then
  items=()
  for row in "${GPU_ROWS[@]}"; do IFS=$'\t' read -r gi gv gn <<< "$row"; items+=("$gi" "card $gi: $gn ($gv GB)" on); done
  ui_check SEL "Graphics cards" "Which cards may Stella's model use? More cards fit a bigger model, or the same model faster.
Cards you leave out stay free for the helper, 3D shapes and other tools (Stella's model pauses for 3D shape jobs either way)." "${items[@]}"
  LLAMA_GPUS_SEL=$(echo "$SEL" | tr ' ' ',')
  [[ -z $LLAMA_GPUS_SEL ]] && warn "No card chosen: Stella's model will run on the processor"
elif (( ${#GPU_ROWS[@]} == 1 )); then
  LLAMA_GPUS_SEL=$GPU_IDS_ALL
fi
# only an explicit subset is written to model.conf (empty = every card)
[[ $LLAMA_GPUS_SEL == "$GPU_IDS_ALL" ]] && LLAMA_GPUS_CONF="" || LLAMA_GPUS_CONF=$LLAMA_GPUS_SEL
[[ $GPU_VENDOR == nvidia && -z $LLAMA_GPUS_SEL && ${#GPU_ROWS[@]} -ge 2 ]] && LLAMA_GPUS_CONF="none"

# Screen 3: memory budget
R_MOST=$(( RAM_GB - (RAM_GB >= 64 ? 6 : RAM_GB >= 24 ? 4 : 3) )); (( R_MOST < 2 )) && R_MOST=2
R_75=$(( RAM_GB * 3 / 4 )); R_50=$(( RAM_GB / 2 ))
RAM_PICK_DEF=most
if [[ $REUSE == 1 && ${LAST[RAM_BUDGET_GB]:-} =~ ^[0-9]+$ ]]; then RAM_PICK=last
elif [[ $EASY == 1 ]]; then   # a server gets nearly all; a PC you also use keeps a quarter free
  [[ $ROLE == server || -n ${IN_CT:-} ]] && RAM_PICK=most || RAM_PICK=r75
else
ui_menu RAM_PICK "Memory for StellAI" "How much of the ${RAM_GB} GB of RAM may StellAI use? (Graphics memory comes on top.)
A dedicated server can give almost everything; a PC you also use for other things should keep more free." "$RAM_PICK_DEF" \
  most "$R_MOST GB: nearly all (a dedicated server)" \
  r75 "$R_75 GB: three quarters (a PC you also use)" \
  r50 "$R_50 GB: half (keep plenty free)" \
  custom "Type a number"
fi
case $RAM_PICK in
  last) RAM_BUDGET_GB=${LAST[RAM_BUDGET_GB]} ;;
  r75) RAM_BUDGET_GB=$R_75 ;; r50) RAM_BUDGET_GB=$R_50 ;;
  custom) ui_input RAM_BUDGET_GB "Memory for StellAI" "GB of RAM StellAI may use (1-$RAM_GB)" "$R_MOST"
          [[ $RAM_BUDGET_GB =~ ^[0-9]+$ ]] && (( RAM_BUDGET_GB >= 1 && RAM_BUDGET_GB <= RAM_GB )) || RAM_BUDGET_GB=$R_MOST ;;
  *) RAM_BUDGET_GB=$R_MOST ;;
esac

# Screen 4: the model (ranked for the cards and memory chosen above)
tune_rank() { python3 "$TUNE_PY" "$1" --hw "$HW_JSON" --ram "$RAM_BUDGET_GB" --gpus "${LLAMA_GPUS_SEL}" --menu 2>/dev/null; }
mapfile -t PICK_LINES < <(tune_rank rank)
mapfile -t ALL_LINES < <(tune_rank options)
MODEL_KEY=""; MODEL_QUANT=""; NET_CONTEXT=""; MODEL_HAS_MTP=0; CUSTOM_URL=""
pick_from_line() { IFS='|' read -r MODEL_KEY MODEL_QUANT NET_CONTEXT MODEL_HAS_MTP <<< "${1%%$'\t'*}"; }
CHOICE="${MODEL_CHOICE:-}"
if [[ $REUSE == 1 && -z $CHOICE ]]; then
  CHOICE=${LAST[MODEL_CHOICE]:-}
  CUSTOM_URL=${LAST[CUSTOM_URL]:-}
fi
case "$CHOICE" in 1) CHOICE=qwen3.5-4b ;; 2) CHOICE=qwen3.5-9b ;; 3) CHOICE=qwen3.6-35b-a3b ;; esac
if [[ -n $CHOICE ]]; then                         # answered ahead: the best version of that model that fits
  for l in "${PICK_LINES[@]}" "${ALL_LINES[@]}"; do
    [[ ${l%%|*} == "${CHOICE%%|*}" ]] || continue
    [[ $CHOICE == *"|"* && ${l%%$'\t'*} != "$CHOICE"* ]] && continue
    pick_from_line "$l"; break
  done
  [[ -n $MODEL_KEY ]] || warn "MODEL_CHOICE=$CHOICE doesn't fit this computer's memory; choose one instead"
fi
if [[ -z $MODEL_KEY && ${#ALL_LINES[@]} -eq 0 ]]; then
  warn "No model fits ${RAM_BUDGET_GB} GB of memory; installing the smallest"
  MODEL_KEY=qwen3.5-2b; MODEL_QUANT=Q4_K_M; NET_CONTEXT=8192
fi
[[ $EASY == 1 && -z $MODEL_KEY && ${#PICK_LINES[@]} -gt 0 ]] && pick_from_line "${PICK_LINES[0]}"   # the "best" pick
while [[ -z $MODEL_KEY && -z $CUSTOM_URL ]]; do
  items=()
  for l in "${PICK_LINES[@]}"; do items+=("${l%%$'\t'*}" "${l#*$'\t'}"); done
  items+=(more "Show every model and size that fits (${#ALL_LINES[@]})" custom "My own model: a GGUF link from Hugging Face")
  DEF=${items[0]:-more}
  ui_menu SEL "Stella's model" "Ranked for this computer: ${RAM_BUDGET_GB} GB RAM$([[ -n $LLAMA_GPUS_SEL ]] && echo " + cards $LLAMA_GPUS_SEL") (speeds are estimates; the test at the end measures them).
Bigger models are smarter; 'split' means part of it runs from RAM." "$DEF" "${items[@]}"
  if [[ $SEL == more ]]; then
    items=()
    for l in "${ALL_LINES[@]}"; do items+=("${l%%$'\t'*}" "${l#*$'\t'}"); done
    items+=(back "Back to the picks")
    ui_menu SEL "Every model that fits" "Smartest first. Q4 and up keep nearly all of a model's quality; Q2/Q3 trade some for size." back "${items[@]}"
    [[ $SEL == back ]] && continue
  fi
  if [[ $SEL == custom ]]; then
    ui_input CUSTOM_URL "Your own model" "A .gguf link (https://huggingface.co/OWNER/REPO/resolve/main/FILE.gguf).
StellAI's tools and prompts are tuned for Qwen; other families may answer less reliably." ""
    [[ $CUSTOM_URL == https://huggingface.co/*.gguf ]] || { CUSTOM_URL=""; warn "That isn't a Hugging Face .gguf link"; }
    continue
  fi
  for l in "${ALL_LINES[@]}" "${PICK_LINES[@]}"; do [[ ${l%%$'\t'*} == "$SEL" ]] && { pick_from_line "$l"; break; }; done
done

# Screen 5: conversation length (context window)
if [[ $REUSE == 1 && ${LAST[NET_CONTEXT]:-} =~ ^[0-9]+$ ]]; then
  NET_CONTEXT=${LAST[NET_CONTEXT]}
elif [[ $EASY == 1 ]]; then
  :                                            # the recommended length that came with the model pick
elif [[ -z $CUSTOM_URL ]]; then
  CTX_DEF=$NET_CONTEXT
  items=("$CTX_DEF" "$((CTX_DEF / 1024))K (recommended)")
  for c in 8192 16384 32768 65536 131072; do [[ $c == "$CTX_DEF" ]] || items+=("$c" "$((c / 1024))K"); done
  ui_menu NET_CONTEXT "Conversation length" "How much of a chat Stella keeps in mind at once (tokens; 1K is about 750 words).
Recommended here: $((CTX_DEF / 1024))K. Longer needs more memory and may slow her down; the test at the end checks it fits." "$CTX_DEF" \
    "${items[@]}"
else
  NET_CONTEXT=16384
fi
CONTEXT=$(( NET_CONTEXT < 16384 ? NET_CONTEXT : 16384 ))   # the local chat launcher

# Screen 6: the helper model for quick background jobs
HELPER_KEY=""; HELPER_QUANT=""; HELPER_GPU=""; HELPER_SEL=none
MAIN_GB=$(PYTHONPATH="$TUNE_DIR" python3 -c 'import sys, stellai_tune as t
k, q = sys.argv[1], sys.argv[2]
m = t.BY_KEY.get(k)
print(next((gb for tag, gb in m["quants"] if tag == q), 0) if m else 8)' "$MODEL_KEY" "$MODEL_QUANT" 2>/dev/null || echo 8)
eval "$(python3 "$TUNE_PY" helper --hw "$HW_JSON" --ram "$RAM_BUDGET_GB" --main-gb "$MAIN_GB" 2>/dev/null || echo "HELPER_KEY=''")"
if [[ -n $HELPER_KEY ]]; then
  items=(cpu "$HELPER_LABEL on the processor (recommended, ~${HELPER_SIZE_GB} GB of RAM)")
  [[ $HELPER_KEY == qwen3.5-2b ]] && items+=(small "Qwen3.5 0.8B on the processor (lighter, a bit less accurate)")
  for row in "${GPU_ROWS[@]}"; do
    IFS=$'\t' read -r gi gv gn <<< "$row"
    [[ ",$LLAMA_GPUS_SEL," == *",$gi,"* ]] || items+=("gpu$gi" "$HELPER_LABEL on card $gi ($gn), which Stella's model doesn't use")
  done
  items+=(none "No helper: the main model does everything")
  if [[ $REUSE == 1 && -n ${LAST[HELPER_SEL]:-} ]]; then SEL=${LAST[HELPER_SEL]}
  elif [[ $EASY == 1 ]]; then SEL=cpu
  else
  ui_menu SEL "Helper model" "A small second model takes quick background jobs (learning memories, checking which mode a message needs), so they don't queue behind Stella's main model." cpu "${items[@]}"
  fi
  HELPER_SEL=$SEL
  case $SEL in
    none) HELPER_KEY="" ;;
    small) HELPER_KEY=qwen3.5-0.8b; HELPER_QUANT=Q8_0 ;;
    gpu*) HELPER_GPU=${SEL#gpu} ;;
  esac
fi

# Screen 7: extras (each is asked again later only if it isn't answered here)
TRY_MTP=0
[[ $REUSE == 1 && -n ${LAST[TRY_MTP]:-} ]] && ANS[mtp]=$([[ ${LAST[TRY_MTP]} == 1 ]] && echo y || echo n)
[[ $EASY == 1 ]] && ANS[mtp]=y
[[ $MODEL_HAS_MTP == 1 && $MODE != extras ]] && ask_yn mtp "Speed-up test: download the version of $MODEL_KEY with Multi-Token Prediction and measure whether it writes faster here?
It's kept only if it's at least 10% faster: on some computers it's slower." y && TRY_MTP=1
[[ $REUSE == 1 && -z ${WHISPER_NAME:-} && -n ${LAST[WHISPER_NAME]:-} ]] && WHISPER_NAME=${LAST[WHISPER_NAME]}
if [[ -n ${WHISPER_NAME:-} ]]; then
  WHISPER_SIZE="your choice"            # e.g. WHISPER_NAME=ggml-small.en.bin ./stellai-setup.sh
else
  [[ $RAM_GB -ge 14 && $PHYS_CORES -ge 6 ]] && WDEF=small || WDEF=base
  if [[ $EASY == 1 ]]; then WSEL=$WDEF; else
  ui_menu WSEL "Voice recognition" "Which speech model turns your voice into text?" "$WDEF" \
    small "small: more accurate (~470 MB)" base "base: faster, lighter (~150 MB)"
  fi
  # English-only models are a little more accurate for English; other languages need the multilingual ones
  WEN=".en"; [[ $SETUP_LANG == en ]] || WEN=""
  if [[ $WSEL == small ]]; then WHISPER_NAME="ggml-small$WEN.bin"; WHISPER_SIZE="~470 MB"
  else WHISPER_NAME="ggml-base$WEN.bin"; WHISPER_SIZE="~150 MB"; fi
fi
WHISPER_URL="https://huggingface.co/ggerganov/whisper.cpp/resolve/main/$WHISPER_NAME"
WHISPER_MODEL="$LLM_DIR/models/$WHISPER_NAME"
x_items=()
[[ $MODE == extras ]] || x_items+=(vision "Photos: Stella understands pictures (~0.6-0.9 GB)" on)
x_items+=(tailscale "Tailscale: the phone app works away from home" on
         searxng "Private web search (SearXNG in Docker, ~300 MB)" on
         blender "3D Modeler: Blender (~1.3 GB)" off)
[[ $GPU_VENDOR == nvidia && $VRAM_GB -ge 8 ]] && x_items+=(shapegen "Photo-to-3D shapes for the 3D Modeler (~11 GB, uses a graphics card)" off)
x_items+=(freecad "CAD Designer: FreeCAD" off kicad "PCB Designer: KiCad + circuits as code and autorouting" off)
[[ -n $IN_CT ]] || x_items+=(firewall "Firewall: only your home network and Tailscale devices can reach this computer" on)
[[ $MODE == extras ]] || x_items+=(test "Test run at the end: measure speed, check the conversation length fits" on)
if [[ -n $IN_CT || $ROLE == server || -z ${DISPLAY:-}${WAYLAND_DISPLAY:-} ]]; then SVC_DEF=on; else SVC_DEF=off; fi
x_items+=(service "Start StellAI Server by itself when the computer starts (a background service)" $SVC_DEF)
grep -qi thinkpad /sys/class/dmi/id/product_version 2>/dev/null && x_items+=(throttled "ThinkPad throttling fix (throttled)" off)
if [[ $REUSE == 1 && $MODE != extras ]]; then
  X_SEL=${LAST[X_SEL]:-}
elif [[ $EASY == 1 ]]; then                    # the extras that are on by default
  X_SEL=""; for ((i = 0; i < ${#x_items[@]}; i += 3)); do [[ ${x_items[$((i + 2))]} == on ]] && X_SEL+="${x_items[$i]} "; done
else
  if [[ -n ${LAST[X_SEL]+x} ]]; then      # last time's picks are the starting point
    for ((i = 0; i < ${#x_items[@]}; i += 3)); do
      [[ " ${LAST[X_SEL]} " == *" ${x_items[$i]} "* ]] && x_items[$((i + 2))]=on || x_items[$((i + 2))]=off
    done
  fi
  ui_check X_SEL "Extras" "Space bar switches an item on or off. Extras that are already installed stay installed when you switch them off here; you can add more later with: stellai-setup.sh --extras (or Extras in the StellAI window)." "${x_items[@]}"
fi
for ((i = 0; i < ${#x_items[@]}; i += 3)); do
  k=${x_items[$i]}; env="ANSWER_$k"
  [[ -n ${!env:-} ]] && continue                 # answered ahead
  if [[ " $X_SEL " == *" $k "* ]]; then ANS[$k]=y; else ANS[$k]=n; fi
done
[[ ${ANS[kicad]:-n} == y ]] && ANS[circuits]=y

# Screen 8 (Custom only, 0.65): programs you already run, for Stella to work with. Only noted here: their cards come first in
# Settings → Integrations, where the address and key are tested. HOMELAB="frigate docker" answers ahead ("none" for none).
HOMELAB_IDS="frigate docker dns grafana mealie homebox proxmox uptime_kuma immich jellyfin navidrome paperless kiwix forgejo printer comfyui mqtt"
# It looks first (0.67) and ticks what it finds: Easy looks on this computer only; Custom offers your home network too.
# HOMELAB_SCAN=no, here or network answers ahead.
if [[ -z ${HOMELAB:-} && $REUSE != 1 && $MODE != extras ]]; then
  LOOK=${HOMELAB_SCAN:-}
  if [[ -z $LOOK ]]; then
    LOOK=here
    [[ $EASY != 1 ]] && ask_yn findprograms "Look for programs you already run, so Stella can work with them?

It checks this computer and your home network for programs like Jellyfin, Immich or Portainer, at their usual addresses. No passwords are tried, nothing is changed, and nothing leaves your home. It takes up to a minute." y && LOOK=network
  fi
  HOMELAB_FOUND=""
  if [[ $LOOK != no ]] && FINDER=$(trusted_copy stellai_hub.py); then
    say "Looking for programs you already run…"
    FIND_DIR=$(mktemp -d); : > "$FIND_DIR/images"
    if command -v docker >/dev/null; then
      { docker ps --format '{{.Image}}' || sudo -n docker ps --format '{{.Image}}'; } > "$FIND_DIR/images" 2>/dev/null || true
    fi
    HOMELAB_FOUND=$(cd "$FIND_DIR" && timeout 120 python3 "$FINDER" --find-programs --images "$FIND_DIR/images" \
                    $([[ $LOOK == here ]] && echo --here) 2>/dev/null | tr '\n' ' ') || true
    rm -rf "$FIND_DIR"
    echo "    Found: ${HOMELAB_FOUND:-nothing yet}"
  fi
  if [[ $EASY == 1 ]]; then HOMELAB=$HOMELAB_FOUND
  else
    h_items=(
      frigate "Frigate (security cameras)" docker "Docker / Portainer" dns "Pi-hole or AdGuard Home (ad blocking)" \
      grafana "Grafana (graphs and alerts)" mealie "Mealie (recipes)" homebox "Homebox (where things are)" proxmox "Proxmox VE" uptime_kuma "Uptime Kuma" \
      immich "Immich (photos)" jellyfin "Jellyfin (films and shows)" navidrome "Navidrome (music)" \
      paperless "Paperless-ngx (documents)" kiwix "Kiwix (offline Wikipedia)" forgejo "Forgejo / Gitea" \
      printer "3D printer (OctoPrint or Moonraker)" comfyui "ComfyUI (pictures)" mqtt "MQTT devices")
    h_rows=()
    for ((i = 0; i < ${#h_items[@]}; i += 2)); do
      [[ " $HOMELAB_FOUND " == *" ${h_items[$i]} "* ]] && st=on || st=off
      h_rows+=("${h_items[$i]}" "${h_items[$((i + 1))]}" "$st")
    done
    ui_check HOMELAB "Programs you already run" "Tick the ones Stella should work with; the ones found just now are ticked already. Nothing is installed or changed: afterwards you connect each one in Settings > Integrations, and choose what she may do there. Not sure? Leave them off; they're always in Settings." "${h_rows[@]}"
  fi
fi
HOMELAB_OK=""; for k in ${HOMELAB:-}; do
  if [[ " $HOMELAB_IDS " == *" $k "* ]]; then HOMELAB_OK+="$k "; fi
done

if [[ $MODE == extras ]]; then
  X_TEXT=""; for k in tailscale searxng blender shapegen freecad kicad firewall service throttled; do [[ ${ANS[$k]:-n} == y ]] && X_TEXT+="$k "; done
  ask_yn go "Check and install these extras now (ones already installed are kept as they are)?

${X_TEXT:-none}

Stella's model, engine and settings aren't touched." y || { echo "Nothing changed."; exit 0; }
else
# Exact files and sizes from Hugging Face (needs the internet; falls back to the known files)
RESOLVED_JSON="$TRUST_DIR/resolved-model.json"
MODEL_URLS=""; MODEL_PARTS=""; MMPROJ_URL=""; MMPROJ_NAME=""; MODEL_MTP=0
if [[ -n $CUSTOM_URL ]]; then
  MODEL_NAME=$(basename "${CUSTOM_URL%%\?*}"); MODEL_LABEL="Custom: ${MODEL_NAME%.gguf}"
  MODEL_REPO=$(echo "$CUSTOM_URL" | sed -n 's#https://huggingface.co/\([^/]*/[^/]*\)/.*#\1#p')
  MODEL_URLS=$CUSTOM_URL; MODEL_PARTS=$MODEL_NAME; MODEL_MB=0; MODEL_KEY=custom
  rm -f "$RESOLVED_JSON"
else
  echo "    Looking up the exact files on Hugging Face..."
  if python3 "$TUNE_PY" resolve "$MODEL_KEY" --quant "$MODEL_QUANT" $([[ $TRY_MTP == 1 ]] && echo --mtp) > "$RESOLVED_JSON" 2>/dev/null \
     && R_SHELL=$(python3 - "$RESOLVED_JSON" <<'PYR'
import json, shlex, sys
r = json.load(open(sys.argv[1]))
mm = r.get("mmproj") or {}
vals = {"MODEL_LABEL": r["label"] + " " + r["quant"] + (" (MTP)" if r["mtp"] else ""), "MODEL_REPO": r["repo"],
        "MODEL_NAME": r["model_file"], "MODEL_QUANT": r["quant"], "MODEL_MB": int(r["size_gb"] * 1024),
        "MODEL_MTP": 1 if r["mtp"] else 0, "MODEL_URLS": " ".join(f["url"] for f in r["files"]),
        "MODEL_PARTS": " ".join(f["name"] for f in r["files"]), "MMPROJ_URL": mm.get("url", ""),
        "MMPROJ_NAME": mm.get("name", "")}
print("\n".join(f"{k}={shlex.quote(str(v))}" for k, v in vals.items()))
PYR
); then
    eval "$R_SHELL"
  else
    warn "Couldn't look the files up on Hugging Face; using the files StellAI knew before"
    rm -f "$RESOLVED_JSON"
    case $MODEL_KEY in
      qwen3.5-0.8b|qwen3.5-2b|qwen3.5-4b) MODEL_KEY=qwen3.5-4b; MODEL_REPO="unsloth/Qwen3.5-4B-GGUF"; MODEL_NAME="Qwen3.5-4B-Q4_K_M.gguf"; MODEL_MB=2700 ;;
      qwen3.5-9b) MODEL_REPO="unsloth/Qwen3.5-9B-GGUF"
        if [[ $VRAM_GB -ge 5 && $VRAM_GB -lt 8 ]]; then MODEL_NAME="Qwen3.5-9B-Q3_K_M.gguf"; MODEL_MB=4600
        else MODEL_NAME="Qwen3.5-9B-Q4_K_M.gguf"; MODEL_MB=5700; fi ;;
      *) MODEL_KEY=qwen3.5-35b-a3b; MODEL_REPO="unsloth/Qwen3.5-35B-A3B-GGUF"
        if (( RAM_BUDGET_GB + VRAM_GB >= 40 )); then MODEL_NAME="Qwen3.5-35B-A3B-UD-Q4_K_XL.gguf"; MODEL_MB=22200
        elif (( RAM_BUDGET_GB + VRAM_GB >= 30 )); then MODEL_NAME="Qwen3.5-35B-A3B-UD-IQ4_XS.gguf"; MODEL_MB=17500
        else MODEL_NAME="Qwen3.5-35B-A3B-UD-IQ3_S.gguf"; MODEL_MB=13600; fi ;;
    esac
    MODEL_LABEL=${MODEL_NAME%.gguf}
    MODEL_URLS="https://huggingface.co/$MODEL_REPO/resolve/main/$MODEL_NAME"; MODEL_PARTS=$MODEL_NAME
    MMPROJ_URL="https://huggingface.co/$MODEL_REPO/resolve/main/mmproj-F16.gguf"; MMPROJ_NAME="${MODEL_NAME%.gguf}.mmproj-F16.gguf"
  fi
fi
MODEL_FILE="$LLM_DIR/models/$MODEL_NAME"
MODEL_URL=${MODEL_URLS%% *}
GPU_ARGS=""

# Screen 8: summary and go
H_TEXT="none (the main model does everything)"
[[ -n $HELPER_KEY ]] && H_TEXT="$HELPER_KEY on $([[ -n $HELPER_GPU ]] && echo "card $HELPER_GPU" || echo "the processor")"
X_TEXT=""; for k in vision tailscale searxng blender shapegen freecad kicad test service throttled; do [[ ${ANS[$k]:-n} == y ]] && X_TEXT+="$k "; done
NEED_GB=$(( (MODEL_MB + 1023) / 1024 + 3 ))
ui_msg "Ready to install" "Model:        $MODEL_LABEL
              $MODEL_PARTS ($(( (MODEL_MB + 512) / 1024 )) GB)
Speed-up:     $([[ $MODEL_MTP == 1 ]] && echo "MTP version; the test decides whether to use it" || echo "none")
Conversation: $((NET_CONTEXT / 1024))K tokens
Cards:        $([[ -n $LLAMA_GPUS_SEL ]] && echo "$LLAMA_GPUS_SEL" || echo "none (processor)")
Memory:       up to ${RAM_BUDGET_GB} GB of ${RAM_GB} GB
Helper:       $H_TEXT
Voice:        $WHISPER_NAME
Extras:       ${X_TEXT:-none}

Downloads: about ${NEED_GB} GB plus build tools; ${DISK_FREE_GB} GB free.
Building llama.cpp takes 10-30 minutes."
if (( DISK_FREE_GB > 0 && DISK_FREE_GB < NEED_GB )); then
  ask_yn lowdisk "Only ${DISK_FREE_GB} GB is free, and this needs about ${NEED_GB} GB. Continue anyway?" n || exit 1
fi
ask_yn go "$([[ $EASY == 1 ]] && ltext go || echo "Start installing?")" y || { echo "Nothing was installed. Run the setup again any time."; exit 0; }
echo "    Installing: $MODEL_LABEL ($MODEL_NAME); speech recognition: $WHISPER_NAME"
fi   # (not in --extras mode)

# Everything up to the extras: packages, the engine, models, Stella's settings and scripts (not in --extras mode)
if [[ $MODE != extras ]]; then

# Stella stops while her engine and files are rebuilt; she starts again at the end
if [[ $ISOLATE == 1 ]] && systemctl is-active --quiet stellai 2>/dev/null; then
  say "Stopping StellAI Server while the setup runs (it starts again at the end)"
  sudo systemctl stop stellai || true
fi

# 1. Packages ------------------------------------------------------------------
say "Installing build tools for $DISTRO"
pkg_install build cmake git curl curl-dev
pkg_install qrencode || warn "qrencode not installed: no pairing QR code (type the address and key instead)"
pkg_install tk || warn "Tk for Python not installed: the StellAI window won't open (run ~/llm/start-server-network.sh instead)"
# Japanese and Chinese need their fonts for the StellAI window (the web chat uses the browser's)
if [[ $SETUP_LANG == ja || $SETUP_LANG == zh ]]; then pkg_install cjk || warn "Japanese/Chinese fonts not installed"; fi

# 2. zram (compressed RAM swap) ------------------------------------------------
if [[ -n $IN_CT ]]; then
  echo "    zram and memory settings belong to the Proxmox host; skipped in the container"
else
say "Configuring zram (compressed swap in RAM)"
if [[ $PKG == apt ]]; then
  pkg_install zram || true
  sudo tee /etc/default/zramswap >/dev/null <<'EOF'
ALGO=zstd
PERCENT=60
PRIORITY=100
EOF
  sudo systemctl enable --now zramswap.service || warn "zram service did not start; check 'systemctl status zramswap'"
elif swapon --show=NAME --noheadings 2>/dev/null | grep -q zram; then
  echo "    zram is already on"
else
  pkg_install zram || true
  sudo tee /etc/systemd/zram-generator.conf >/dev/null <<'EOF'
[zram0]
zram-size = ram * 0.6
compression-algorithm = zstd
swap-priority = 100
EOF
  sudo systemctl daemon-reload
  sudo systemctl start systemd-zram-setup@zram0.service || warn "zram didn't start; it will after a reboot"
fi
# Prefer zram over disk swap, and keep the model in RAM when possible
echo 'vm.swappiness=100' | sudo tee /etc/sysctl.d/99-llm-zram.conf >/dev/null
echo 'vm.page-cluster=0' | sudo tee -a /etc/sysctl.d/99-llm-zram.conf >/dev/null
sudo sysctl --system >/dev/null || true
fi

# 3. Build llama.cpp (CPU optimizations, plus CUDA for NVIDIA GPUs) ------------
# The newest llama.cpp release (its "bNNNN" tags are tested builds), as Stella; the StellAI window's Update engine
# does the same later, from the build settings saved in launcher.conf.
LLAMA_TAG=$(git ls-remote --tags --refs https://github.com/ggml-org/llama.cpp 'refs/tags/b*' 2>/dev/null \
  | sed -n 's#.*refs/tags/b\([0-9]*\)$#\1#p' | sort -n | tail -1)
if [[ -d "$LLM_DIR/llama.cpp/.git" ]]; then
  if [[ -n $LLAMA_TAG ]]; then
    as_stella git -C "$LLM_DIR/llama.cpp" fetch --depth 1 origin tag "b$LLAMA_TAG" &&
      as_stella git -C "$LLM_DIR/llama.cpp" checkout -q --force "b$LLAMA_TAG"
  else
    as_stella git -C "$LLM_DIR/llama.cpp" pull --ff-only
  fi
else
  as_stella git clone --depth 1 ${LLAMA_TAG:+--branch "b$LLAMA_TAG"} https://github.com/ggml-org/llama.cpp "$LLM_DIR/llama.cpp"
fi
as_stella git -C "$LLM_DIR/llama.cpp" clean -xdfq -e build || true   # nothing left over that wasn't in the release

LLAMA_CMAKE_ARGS=()       # what worked, saved for the engine updater
build_llama() {
  stella_sh "cd $(printf %q "$LLM_DIR/llama.cpp") && rm -rf build &&
    cmake -B build -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=ON -DLLAMA_CURL=ON -DLLAMA_BUILD_UI=OFF -DLLAMA_USE_PREBUILT_UI=OFF $(printf '%q ' "$@") &&
    cmake --build build --config Release -j$(nproc) --target llama-server llama-cli llama-bench" &&
    LLAMA_CMAKE_ARGS=("$@")
}

BACKEND=cpu
CUDA_ARGS=()

# The CUDA toolkit must be no newer than the driver supports (else: "PTX was compiled with an unsupported
# toolchain") and must know this GPU. cuda_ok NVCC: checks one installed toolkit, sets NVCC and CUDA_VER.
cuda_ok() {
  local v
  [[ -x "$1" ]] || return 1
  v=$("$1" --version 2>/dev/null | sed -n 's/.*release \([0-9]*\.[0-9]*\).*/\1/p')
  [[ -n $v ]] || return 1
  if [[ -n $NV_CUDA ]] && ! ver_le "$v" "$NV_CUDA"; then
    echo "    CUDA toolkit $v at $1 is newer than the driver supports ($NV_CUDA); not using it"
    return 1
  fi
  if [[ -n $NV_CC ]] && "$1" --list-gpu-arch >/dev/null 2>&1 &&
     ! "$1" --list-gpu-arch | grep -q "compute_${NV_CC/./}\$"; then
    echo "    CUDA toolkit $v doesn't support this GPU (compute ${NV_CC}); not using it"
    return 1
  fi
  NVCC=$1; CUDA_VER=$v
}

find_cuda() {
  local c
  for c in "$(command -v nvcc 2>/dev/null)" $(ls -d /usr/local/cuda-*/bin/nvcc 2>/dev/null | sort -rV) /usr/local/cuda/bin/nvcc /opt/cuda/bin/nvcc; do
    [[ -n $c ]] && cuda_ok "$c" && return 0
  done
  return 1
}

# NVIDIA's own repository (Ubuntu, Mint, Pop!_OS, Debian): install the toolkit version that matches the driver
cuda_from_nvidia_repo() {
  local repo="" base v
  [[ $PKG == apt && $(uname -m) == x86_64 ]] || return 1
  case "${UBUNTU_CODENAME:-}" in
    focal) repo=ubuntu2004 ;; jammy) repo=ubuntu2204 ;; noble) repo=ubuntu2404 ;;
  esac
  if [[ -z $repo && ${ID:-} == debian ]]; then repo="debian${VERSION_ID%%.*}"; fi
  [[ -n $repo ]] || return 1
  base="https://developer.download.nvidia.com/compute/cuda/repos/$repo/x86_64"
  if ! dpkg -s cuda-keyring >/dev/null 2>&1; then
    curl -fsSL -o /tmp/cuda-keyring.deb "$base/cuda-keyring_1.1-1_all.deb" &&
      sudo dpkg -i /tmp/cuda-keyring.deb || return 1
    sudo apt-get update || return 1
  fi
  for v in 13.0 12.9 12.8 12.6 12.5 12.4 12.3 12.2 12.1 12.0; do
    [[ -z $NV_CUDA ]] || ver_le "$v" "$NV_CUDA" || continue
    # CUDA 13 dropped GPUs older than Turing (compute 7.5)
    if [[ $v == 13.* && -n $NV_CC ]] && ! ver_le 7.5 "$NV_CC"; then continue; fi
    if apt-cache show "cuda-toolkit-${v/./-}" >/dev/null 2>&1; then
      say "Installing CUDA toolkit $v from NVIDIA (matches your driver, large download ~3 GB)"
      sudo apt-get install -y "cuda-toolkit-${v/./-}" && cuda_ok "/usr/local/cuda-$v/bin/nvcc" && return 0
    fi
  done
  return 1
}

if [[ $GPU_VENDOR == nvidia ]]; then
  echo "    NVIDIA driver supports CUDA ${NV_CUDA:-?}; GPU compute capability ${NV_CC:-?}"
  if find_cuda; then
    say "Using the installed CUDA toolkit $CUDA_VER"
  elif cuda_from_nvidia_repo; then
    :
  else
    say "Installing the CUDA toolkit from $DISTRO (large download, ~3 GB)"
    case $PKG in
      apt) pkg_install gcc12; sudo apt-get install -y nvidia-cuda-toolkit || true ;;
      dnf) sudo dnf install -y cuda-toolkit || sudo dnf install -y cuda || true ;;
      pacman) sudo pacman -S --needed --noconfirm cuda || true ;;
      zypper) sudo zypper --non-interactive install cuda-toolkit || true ;;
    esac
    find_cuda || warn "No CUDA toolkit that fits driver ${NV_CUDA:-?} could be installed; using Vulkan instead"
  fi
  if [[ -n ${NVCC:-} ]]; then
    CUDA_ARGS=(-DGGML_CUDA=ON -DCMAKE_CUDA_COMPILER="$NVCC")
    # Build exactly for this GPU (also works with older CMake than "native" needs)
    if [[ -n $NV_CC ]]; then CUDA_ARGS+=(-DCMAKE_CUDA_ARCHITECTURES="${NV_CC/./}"); else CUDA_ARGS+=(-DCMAKE_CUDA_ARCHITECTURES=native); fi
    say "Building llama.cpp with CUDA $CUDA_VER (~15-30 min)"
    if build_llama "${CUDA_ARGS[@]}"; then
      BACKEND=cuda
    else
      # Older toolkits reject the newest gcc: retry with gcc 12
      pkg_install gcc12 || true
      if command -v g++-12 >/dev/null; then
        CUDA_ARGS+=(-DCMAKE_CUDA_HOST_COMPILER=g++-12)
        warn "Retrying the CUDA build with gcc 12"
        build_llama "${CUDA_ARGS[@]}" && BACKEND=cuda
      fi
    fi
  fi
fi
if [[ $BACKEND == cpu && ( $GPU_VENDOR == nvidia || $GPU_VENDOR == amd ) ]]; then
  [[ $GPU_VENDOR == nvidia ]] && warn "The CUDA build didn't work; trying the Vulkan GPU backend instead"
  [[ $GPU_VENDOR == amd ]] && say "Building llama.cpp with Vulkan for the AMD graphics card (~15-25 min)"
  if pkg_install vulkan && build_llama -DGGML_VULKAN=ON; then
    BACKEND=vulkan
  fi
fi
if [[ $BACKEND == cpu ]]; then
  if [[ $VRAM_GB -gt 0 ]]; then warn "GPU builds failed; using the CPU only"; fi
  say "Building llama.cpp for this CPU (~10-20 min on a laptop)"
  build_llama
  GPU_ARGS="${GPU_ARGS/-ngl 99/}"   # no GPU layers without a GPU build
fi
if [[ $BACKEND != cpu ]]; then
  # llama-server's --fit (on by default) places as many layers and MoE experts on the GPU as fit, keeping a
  # safety margin; so no fixed -ngl / --cpu-moe. A bigger micro-batch speeds up reading long prompts on a GPU.
  GPU_ARGS="-ub 1024"
fi
say "llama.cpp built with: $BACKEND"

# 3b. Build whisper.cpp (speech-to-text for the phone's voice commands) -------
say "Building whisper.cpp for voice dictation (~5-10 min)"
WHISPER_TAG=$(git ls-remote --tags --refs https://github.com/ggml-org/whisper.cpp 'refs/tags/v*' 2>/dev/null \
  | sed -n 's#.*refs/tags/\(v[0-9][0-9.]*\)$#\1#p' | sort -V | tail -1)
if [[ -d "$LLM_DIR/whisper.cpp/.git" ]]; then
  if [[ -n $WHISPER_TAG ]]; then
    as_stella git -C "$LLM_DIR/whisper.cpp" fetch --depth 1 origin tag "$WHISPER_TAG" &&
      as_stella git -C "$LLM_DIR/whisper.cpp" checkout -q --force "$WHISPER_TAG"
  else
    as_stella git -C "$LLM_DIR/whisper.cpp" pull --ff-only
  fi
else
  as_stella git clone --depth 1 ${WHISPER_TAG:+--branch "$WHISPER_TAG"} https://github.com/ggml-org/whisper.cpp "$LLM_DIR/whisper.cpp"
fi
as_stella git -C "$LLM_DIR/whisper.cpp" clean -xdfq -e build || true
WHISPER_CMAKE_ARGS=()
build_whisper() {
  stella_sh "cd $(printf %q "$LLM_DIR/whisper.cpp") && rm -rf build &&
    cmake -B build -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=ON $(printf '%q ' "$@") &&
    cmake --build build --config Release -j$(nproc) --target whisper-server" &&
    WHISPER_CMAKE_ARGS=("$@")
}
WHISPER_GPU=0
if [[ $BACKEND == cuda ]] && build_whisper "${CUDA_ARGS[@]}"; then
  WHISPER_GPU=1
elif [[ $BACKEND == vulkan ]] && build_whisper -DGGML_VULKAN=ON; then
  WHISPER_GPU=1
else
  build_whisper
fi
[[ $WHISPER_GPU -eq 1 ]] && say "whisper.cpp uses the GPU (voice commands transcribe much faster)"
echo "${WHISPER_TAG:-unknown}" | stella_write "$LLM_DIR/whisper.cpp/.stellai-version"

if [[ ! -s "$WHISPER_MODEL" ]]; then
  say "Downloading Whisper speech model $WHISPER_NAME ($WHISPER_SIZE)"
  as_stella curl -L --fail --continue-at - -o "$WHISPER_MODEL.part" "$WHISPER_URL" &&
    as_stella mv "$WHISPER_MODEL.part" "$WHISPER_MODEL"
fi

# 3b2. Search model: meaning-based search in project files and the library (~140 MB, runs on the CPU)
EMBED_NAME="nomic-embed-text-v1.5.Q8_0.gguf"
EMBED_MODEL="$LLM_DIR/models/$EMBED_NAME"
if [[ ! -s "$EMBED_MODEL" ]]; then
  say "Downloading the search model for project files ($EMBED_NAME, ~140 MB)"
  if as_stella curl -L --fail --continue-at - -o "$EMBED_MODEL.part" \
      "https://huggingface.co/nomic-ai/nomic-embed-text-v1.5-GGUF/resolve/main/$EMBED_NAME"; then
    as_stella mv "$EMBED_MODEL.part" "$EMBED_MODEL"
  else
    warn "Couldn't download the search model; file search will use keywords only"
  fi
fi

# 3c. Diagram tools: schemdraw (schematics), matplotlib (timing diagrams), Mermaid (block diagrams)
say "Installing diagram tools (schematics, timing and block diagrams)"
pkg_install python node || warn "Couldn't install Python/Node.js packages"
# Mermaid needs Node.js 18.19 or newer; older distributions ship older ones, so fetch the official LTS build
NODE_BIN=""
nv=$(node --version 2>/dev/null | tr -d v || true)
if [[ -x "$LLM_DIR/node/bin/node" ]]; then
  NODE_BIN="$LLM_DIR/node/bin"
elif [[ -z $nv ]] || ! ver_le 18.19 "$nv"; then
  case $(uname -m) in x86_64) narch=x64 ;; aarch64) narch=arm64 ;; *) narch="" ;; esac
  if [[ -n $narch ]]; then
    say "Node.js ${nv:-missing} is too old for Mermaid; installing Node.js 22 LTS into $LLM_DIR/node"
    sums=$(curl -fsSL https://nodejs.org/dist/latest-v22.x/SHASUMS256.txt || true)
    line=$(grep " node-v[0-9.]*-linux-$narch.tar.xz\$" <<< "$sums" | head -1 || true)
    if [[ -n $line ]]; then
      nfile=${line##* }
      ntmp="$LLM_DIR/.download-$nfile"
      if as_stella curl -fsSL -o "$ntmp" "https://nodejs.org/dist/latest-v22.x/$nfile" &&
         [[ "$(sha256sum "$ntmp" | cut -d' ' -f1)" == "${line%% *}" ]]; then
        as_stella rm -rf "$LLM_DIR/node" && as_stella mkdir -p "$LLM_DIR/node" &&
          as_stella tar -xJf "$ntmp" -C "$LLM_DIR/node" --strip-components=1 && NODE_BIN="$LLM_DIR/node/bin"
      fi
      as_stella rm -f "$ntmp"
    fi
    [[ -n $NODE_BIN ]] || warn "Couldn't download Node.js; block diagrams may not work"
  fi
fi
NODE_PATH_PREFIX="/usr/local/bin:/usr/bin:/bin"
[[ -n $NODE_BIN ]] && NODE_PATH_PREFIX="$NODE_BIN:$NODE_PATH_PREFIX"
if [[ ! -x "$LLM_DIR/venv/bin/python" ]]; then
  as_stella python3 -m venv "$LLM_DIR/venv"
fi
as_stella "$LLM_DIR/venv/bin/python" -m pip install --upgrade --quiet schemdraw matplotlib cryptography ||
  warn "Couldn't install schemdraw/matplotlib; schematics and timing diagrams won't work"
# Project files: PDF datasheets
as_stella "$LLM_DIR/venv/bin/python" -m pip install --upgrade --quiet pypdf || pkg_install poppler ||
  warn "Couldn't install a PDF reader; PDF files in projects won't work"
as_stella mkdir -p "$LLM_DIR/mermaid" "$LLM_DIR/diagrams" "$LLM_DIR/images" "$LLM_DIR/wakewords" "$LLM_DIR/projects"
# (as Stella: Mermaid's browser goes into her own cache, where the hub looks for it)
if ! as_stella env PATH="$NODE_PATH_PREFIX" npm install --prefix "$LLM_DIR/mermaid" --no-fund --no-audit @mermaid-js/mermaid-cli; then
  warn "Couldn't install Mermaid (needs Node.js 18.19 or newer); block diagrams won't work"
fi

# Hub: phone speech-to-text, chat sync between devices, and Stella's server tools
install_companion stellai_hub.py "$LLM_DIR/stellai_hub.py"
# Stella's own character and animations: the hub copies them into the avatar bin on its first start (from here when
# setup runs from a copy of the repo, otherwise it downloads them from GitHub itself)
if [[ -n "$SCRIPT_DIR" && -d "$SCRIPT_DIR/avatar_defaults" && ! "$SCRIPT_DIR/avatar_defaults" -ef "$LLM_DIR/avatar_defaults" ]]; then
  as_stella rm -rf "$LLM_DIR/avatar_defaults"
  as_stella mkdir -p "$LLM_DIR/avatar_defaults"
  # (through a pipe: Stella's account can't read your copy of the repo)
  tar -C "$SCRIPT_DIR/avatar_defaults" -cf - . | as_stella tar -C "$LLM_DIR/avatar_defaults" -xf -
fi
as_stella rm -f "$LLM_DIR/voice_bridge.py" "$LLM_DIR/laptop_hub.py"   # older versions

# 4. Download the model (big models come in several parts) ----------------------
fetch_model() {   # fetch_model URL DEST LABEL
  if [[ -s "$2" ]]; then echo "    $(basename "$2") already downloaded"; return 0; fi
  say "Downloading $3 - this can take a while"
  as_stella curl -L --fail --continue-at - -o "$2.part" "$1" && as_stella mv "$2.part" "$2"
}
read -r -a _URLS <<< "$MODEL_URLS"; read -r -a _PARTS <<< "$MODEL_PARTS"
for i in "${!_URLS[@]}"; do
  lbl=$MODEL_LABEL; (( ${#_URLS[@]} > 1 )) && lbl+=" (part $((i + 1)) of ${#_URLS[@]})"
  fetch_model "${_URLS[$i]}" "$LLM_DIR/models/${_PARTS[$i]}" "$lbl"
done

# 4a. The helper model (a small second model for quick background jobs)
HELPER_FILE=""
if [[ -n $HELPER_KEY ]]; then
  if H_JSON=$(python3 "$TUNE_PY" resolve "$HELPER_KEY" --quant "${HELPER_QUANT:-Q8_0}" 2>/dev/null); then
    H_URL=$(python3 -c 'import json, sys; print(json.loads(sys.argv[1])["files"][0]["url"])' "$H_JSON")
    H_NAME=$(python3 -c 'import json, sys; print(json.loads(sys.argv[1])["model_file"])' "$H_JSON")
    fetch_model "$H_URL" "$LLM_DIR/models/$H_NAME" "the helper model ($H_NAME)" && HELPER_FILE="$LLM_DIR/models/$H_NAME" \
      || warn "Couldn't download the helper model; the main model does its jobs"
  else
    warn "Couldn't look up the helper model on Hugging Face; the main model does its jobs"
  fi
fi

# 4b. Vision (photo understanding): the model's image encoder, used with --mmproj
MMPROJ_FILE="$LLM_DIR/models/${MMPROJ_NAME:-${MODEL_NAME%.gguf}.mmproj-F16.gguf}"
VISION_ARGS=""
if [[ ! -s "$MMPROJ_FILE" && -n $MMPROJ_URL ]]; then
  if ask_yn vision "Let Stella understand photos? Downloads the vision add-on (~0.6-0.9 GB)" y; then
    say "Downloading the vision add-on for $MODEL_LABEL"
    if as_stella curl -L --fail --continue-at - -o "$MMPROJ_FILE.part" "$MMPROJ_URL"; then
      as_stella mv "$MMPROJ_FILE.part" "$MMPROJ_FILE"
    else
      as_stella rm -f "$MMPROJ_FILE.part"
      warn "Couldn't download the vision add-on; photos won't work (everything else will)"
    fi
  fi
fi
if [[ -s "$MMPROJ_FILE" ]]; then VISION_ARGS="--mmproj $MMPROJ_FILE"; fi
# Remember the model in the library, so the phone app lists it and can switch back to it
if [[ -s "$RESOLVED_JSON" ]]; then
  as_stella env PYTHONPATH="$LLM_DIR" python3 -c 'import json, sys, stellai_tune as t
t.record_model(sys.argv[1], json.load(sys.stdin), sys.argv[2])' "$LLM_DIR/models" \
    "$([[ -s "$MMPROJ_FILE" ]] && basename "$MMPROJ_FILE")" < "$RESOLVED_JSON" || true
fi
# A prompt cache in RAM lets Stella pick up other chats without re-reading them; sized to the memory budget
SPARE_MB=$(( RAM_BUDGET_GB * 1024 - MODEL_MB - 2048 ))
if (( SPARE_MB >= 12288 )); then CACHE_RAM_MB=8192; elif (( SPARE_MB >= 6144 )); then CACHE_RAM_MB=4096
elif (( SPARE_MB >= 3072 )); then CACHE_RAM_MB=2048; else CACHE_RAM_MB=0; fi
SPEC_ARGS=""

# 5. Launcher ------------------------------------------------------------------
# Remember what's installed, for reference
# (the server launcher re-reads this on every start, and the phone app can switch models by rewriting it)
write_model_conf() {
  # Settings an earlier setup or the user added by hand (sleep time, vision on the GPU) are kept
  local keep=""
  [[ -f "$LLM_DIR/model.conf" ]] && keep=$(grep -E '^(SLEEP_IDLE_MIN|VISION_GPU)=' "$LLM_DIR/model.conf" || true)
  {
    printf 'MODEL_LABEL="%s"\nMODEL_FILE="%s"\nMODEL_KEY="%s"\nGPU_ARGS="%s"\nBACKEND="%s"\nNET_CONTEXT="%s"\n' \
      "$MODEL_LABEL" "$MODEL_FILE" "${MODEL_KEY:-}|${MODEL_QUANT:-}" "$GPU_ARGS" "$BACKEND" "$NET_CONTEXT"
    printf 'MMPROJ_FILE="%s"\nWHISPER_GPU="%s"\nSPEC_ARGS="%s"\nCACHE_RAM_MB="%s"\nRAM_BUDGET_GB="%s"\n' \
      "$([[ -s "$MMPROJ_FILE" ]] && echo "$MMPROJ_FILE")" "${WHISPER_GPU:-0}" "$SPEC_ARGS" "$CACHE_RAM_MB" "$RAM_BUDGET_GB"
    printf 'HELPER_FILE="%s"\nHELPER_GPU="%s"\n' "$HELPER_FILE" "$HELPER_GPU"
    printf 'LANGUAGE="%s"\n' "$SETUP_LANG"           # Stella's language at first (the web chat can change it)
    if [[ -n $LLAMA_GPUS_CONF ]]; then
      printf 'LLAMA_GPUS="%s"\n' "$([[ $LLAMA_GPUS_CONF == none ]] && echo "-1" || echo "$LLAMA_GPUS_CONF")"
    fi
    # (an if, not "[[ ]] && ...": with nothing to keep that line "fails", and set -e stopped the whole setup here)
    if [[ -n $keep ]]; then printf '%s\n' "$keep"; fi
  } | stella_write "$LLM_DIR/model.conf"
}
write_model_conf

# Old menu entries and the local-only chat launcher (it used Stella's port, so it clashed with StellAI Server).
# Everything is in the StellAI window now (below).
mkdir -p "$HOME/.local/share/applications"
for old in local-llm local-llm-network stellai-chat stellai-server stellai-tune stellai-doctor stellai-web-chat \
           stellai-avatar; do
  rm -f "$HOME/.local/share/applications/$old.desktop"
done
as_stella rm -f "$LLM_DIR/start-chat.sh"

# 5b. Network launcher (lets the Android app connect over Wi-Fi) --------------
say "Creating phone/network launcher"
if [[ ! -s "$KEY_FILE" ]]; then
  NEWKEY=$(head -c 64 /dev/urandom | base64 | tr -dc 'A-Za-z0-9')
  printf '%s' "${NEWKEY:0:32}" | stella_write "$KEY_FILE"
fi
# only Stella, and you through her group (the StellAI window shows it); nobody else
as_stella chmod "$([[ $ISOLATE == 1 ]] && echo 640 || echo 600)" "$KEY_FILE"

# The Linux scripts (launcher, speed test, health check, new key, restore, engine update) are plain files from the
# repo's server/linux folder, so the hub's auto-update and the StellAI window's Update can replace them. What they
# need to know about this computer is in launcher.conf.
HUB_RUN_PY="$LLM_DIR/venv/bin/python"; [[ -x "$HUB_RUN_PY" ]] || HUB_RUN_PY=python3
stella_write "$LLM_DIR/launcher.conf" <<EOF
# Written by stellai-setup.sh for this computer; the scripts in $LLM_DIR read it. Re-running the setup rewrites it.
PORT="$PORT"
PHYS_CORES="$PHYS_CORES"
LOGICAL_CPUS="$LOGICAL_CPUS"
NET_CONTEXT="$NET_CONTEXT"
KEY_FILE="$KEY_FILE"
STELLAI_REPO="$STELLAI_REPO"
EMBED_MODEL="$EMBED_MODEL"
WHISPER_MODEL="$WHISPER_MODEL"
HUB_RUN_PY="$HUB_RUN_PY"
ISOLATED="$ISOLATE"
OWNER_USER="$USER"
BACKEND="$BACKEND"
LLAMA_CMAKE_ARGS="$(printf '%q ' "${LLAMA_CMAKE_ARGS[@]}")"
WHISPER_CMAKE_ARGS="$(printf '%q ' "${WHISPER_CMAKE_ARGS[@]}")"
EOF
for script in stellai-firewall.sh start-server-network.sh stellai-tune.sh stellai-doctor.sh stellai-new-key.sh \
         stellai-restore.sh stellai-engine.sh stellai-starseed.sh; do
  install_companion "linux/$script" "$LLM_DIR/$script"
done
if [[ -n ${HOMELAB_OK:-} ]]; then          # StellAI reads it once when it starts (68_homelab.py)
  stella_write "$LLM_DIR/.homelab-wanted" <<< "$HOMELAB_OK"
fi
# Starseed (0.61), her own model you train yourself: offered here, installed by StellAI itself once it runs (the
# same install as the Setup checklist and the admin page). ANSWER_starseed=y|n answers ahead.
if [[ -z $(ls -d "$LLM_DIR"/tools/starseed/starseed 2>/dev/null) ]] && \
   ask_yn starseed "Also install Starseed, her own model that you train yourself on this computer (about 3 GB with PyTorch)?
It runs beside her main model and starts out quietly comparing answers. You can also install it later from the admin page (http://THIS-COMPUTER:8092/admin)." n; then
  as_stella touch "$LLM_DIR/.install-starseed"
  STARSEED_NOTE="  Starseed:        installing in the background once StellAI Server runs (the admin page shows how far it is)"
fi
as_stella rm -f "$LLM_DIR/stellai-setup.sh" "$LLM_DIR/stellai_panel.py" "$LLM_DIR/panel.json"   # they live in your folder now
# what the engine was built from, for the StellAI window's engine update
as_stella "$LLM_DIR/stellai-engine.sh" status >/dev/null 2>&1 || true

# 5c. Test run: the real speed, whether the conversation length fits, and the MTP speed-up only if it helps -----
if [[ ${ANS[test]:-y} == y ]]; then
  if pgrep -x llama-server >/dev/null; then
    warn "StellAI Server is running, so the test would share the graphics cards. Stop it, then: StellAI window, Speed test"
  else
    say "Test run: measuring Stella's model on this computer"
    TUNE_LOG="$TRUST_DIR/speed-tune.log"
    if as_stella "$LLM_DIR/stellai-tune.sh" 2>&1 | tee "$TUNE_LOG"; then
      ui_msg "Test results" "$(tail -n 6 "$TUNE_LOG")

Saved in model.conf. Run it again any time: StellAI window, Speed test."
    else
      warn "The test didn't finish; StellAI uses the planned settings. Try again later: StellAI window, Speed test"
    fi
  fi
fi

# The StellAI window, the setup's own copy and the chat/avatar shortcuts live in YOUR folder ($OWNER_DIR):
# you run them, so Stella's account must not be able to change them.
install -m 755 "$(trusted_copy stellai_panel.py)" "$OWNER_DIR/stellai_panel.py"
SETUP_COPY=$(trusted_copy stellai-setup.sh)
[[ -n $SETUP_PATH && $SETUP_PATH -ef "$OWNER_DIR/stellai-setup.sh" ]] || install -m 755 "$SETUP_COPY" "$OWNER_DIR/stellai-setup.sh"
mkdir -p "$HOME/.config/stellai"
python3 - "$HOME/.config/stellai/panel.json" "$PORT" "$ROLE" "$LLM_DIR" "$ISOLATE" <<'PANELEOF' || warn "Couldn't write panel.json"
import json, sys
f, port, role, d, iso = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4], sys.argv[5] == "1"
try:
    cfg = json.load(open(f))
except (OSError, ValueError):
    cfg = {}
cfg.update(port=port, role=role, dir=d, isolated=iso)
json.dump(cfg, open(f, "w"), indent=1)
PANELEOF

# Desktop web chat and the avatar screen. The browser gets a one-time code, not the API key (so the key never
# lands in the browser's history); older servers without codes get the key as before.
cat > "$OWNER_DIR/open-web-chat.sh" <<EOF
#!/usr/bin/env bash
# Opens the StellAI desktop chat (start Stella first).
KEY=\$(cat "$KEY_FILE" 2>/dev/null) || { echo "Can't read Stella's key: log out and back in once (new group)."; exit 1; }
CODE=\$(curl -fsS -m 5 -X POST -H "Authorization: Bearer \$KEY" http://127.0.0.1:8092/pair/code 2>/dev/null \\
  | python3 -c 'import json, sys; print(json.load(sys.stdin)["code"])' 2>/dev/null)
xdg-open "http://127.0.0.1:8092/#\${CODE:+code=\$CODE}\${CODE:-key=\$KEY}"
EOF
cat > "$OWNER_DIR/open-avatar.sh" <<EOF
#!/usr/bin/env bash
# Opens Stella's avatar screen full screen (start Stella first). Esc or F11 leaves full screen.
KEY=\$(cat "$KEY_FILE" 2>/dev/null) || { echo "Can't read Stella's key: log out and back in once (new group)."; exit 1; }
CODE=\$(curl -fsS -m 5 -X POST -H "Authorization: Bearer \$KEY" http://127.0.0.1:8092/pair/code 2>/dev/null \\
  | python3 -c 'import json, sys; print(json.load(sys.stdin)["code"])' 2>/dev/null)
URL="http://127.0.0.1:8092/avatar#\${CODE:+code=\$CODE}\${CODE:-key=\$KEY}"
for b in chromium chromium-browser google-chrome google-chrome-stable brave-browser; do
  if command -v "\$b" >/dev/null; then
    exec "\$b" --app="\$URL" --start-fullscreen --autoplay-policy=no-user-gesture-required \\
      --user-data-dir="$OWNER_DIR/avatar-browser" --no-first-run
  fi
done
exec xdg-open "\$URL"   # other browsers: tap the screen once so Stella can talk
EOF
chmod +x "$OWNER_DIR/open-web-chat.sh" "$OWNER_DIR/open-avatar.sh"
as_stella rm -f "$LLM_DIR/open-web-chat.sh" "$LLM_DIR/open-avatar.sh"
# The avatar's shared folder ("bin"): drop characters (.vrm) and animations (.vrma/.fbx) here. Her group (you) may
# add files; new files belong to her group, so she can read them.
as_stella mkdir -p "$LLM_DIR/avatar/bin/characters" "$LLM_DIR/avatar/bin/animations"
[[ $ISOLATE == 1 ]] && as_stella chmod 2770 "$LLM_DIR/avatar" "$LLM_DIR/avatar/bin" "$LLM_DIR/avatar/bin/characters" \
  "$LLM_DIR/avatar/bin/animations"
[[ -e "$HOME/StellAI Avatar Files" ]] || ln -s "$LLM_DIR/avatar/bin" "$HOME/StellAI Avatar Files"

# The menu entry. With Stella's own account it opens with her group, so it can read her logs and key right away.
PANEL_EXEC="python3 $OWNER_DIR/stellai_panel.py"
[[ $ISOLATE == 1 ]] && PANEL_EXEC="sg stellai -c \"python3 $OWNER_DIR/stellai_panel.py\""
cat > "$HOME/.local/share/applications/stellai.desktop" <<EOF
[Desktop Entry]
Name=StellAI
Comment=Start and stop Stella, pair phones, open the chat and avatar, read the logs
Exec=$PANEL_EXEC
Icon=network-server
Terminal=false
Type=Application
Categories=Utility;
StartupWMClass=StellAI
EOF
update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true

fi   # (not in --extras mode)

# 5c. Optional: Tailscale (use the phone app away from home) ------------------
echo
if command -v tailscale >/dev/null; then
  say "Tailscale already installed: $(tailscale ip -4 2>/dev/null | head -1)"
else
  if ask_yn tailscale "Install Tailscale so the phone app works away from home?" y; then
    say "Installing Tailscale"
    if curl -fsSL https://tailscale.com/install.sh | sh; then
      say "Sign in to Tailscale (a browser link will appear)"
      sudo tailscale up || warn "Tailscale sign-in didn't finish; run 'sudo tailscale up' later"
    else
      warn "Couldn't install Tailscale (no connection to tailscale.com?); add it later: Extras in the StellAI window"
    fi
  fi
fi

# 5d. Optional: private web search (SearXNG in Docker) ------------------------
echo
if [[ -f "$LLM_DIR/searxng/settings.yml" ]]; then
  say "Web search (SearXNG) already set up"
  # after a move from ~/llm the container still points at the old folder
  if [[ -n $MOVED_FROM ]] && sudo docker inspect stellai-searxng >/dev/null 2>&1; then
    sudo docker rm -f stellai-searxng >/dev/null 2>&1 || true
    sudo docker run -d --name stellai-searxng --restart unless-stopped -p 127.0.0.1:8888:8080 \
      -v "$LLM_DIR/searxng:/etc/searxng" searxng/searxng:latest >/dev/null || warn "SearXNG didn't restart"
  fi
else
  if ask_yn searxng "Install private web search for Stella (SearXNG in Docker, ~300 MB)? Without it she uses DuckDuckGo." y; then
    say "Installing SearXNG"
    if ! command -v docker >/dev/null; then pkg_install docker || warn "Couldn't install Docker"; fi
    sudo systemctl enable --now docker >/dev/null 2>&1 || true
    as_stella mkdir -p "$LLM_DIR/searxng"
    stella_write "$LLM_DIR/searxng/settings.yml" <<EOF
use_default_settings: true
server:
  secret_key: "$(head -c 32 /dev/urandom | base64 | tr -dc 'A-Za-z0-9')"
  limiter: false
  image_proxy: false
search:
  safe_search: 0
  formats:
    - html
    - json
EOF
    sudo docker rm -f stellai-searxng >/dev/null 2>&1 || true
    if sudo docker run -d --name stellai-searxng --restart unless-stopped -p 127.0.0.1:8888:8080 \
        -v "$LLM_DIR/searxng:/etc/searxng" searxng/searxng:latest; then
      say "SearXNG is running on this PC only (127.0.0.1:8888) and starts with the computer"
    else
      warn "SearXNG didn't start; Stella will use DuckDuckGo. Retry: stellai-setup.sh --extras"
      as_stella rm -f "$LLM_DIR/searxng/settings.yml"
    fi
  fi
fi

# 5e. Optional: Blender for the 3D Modeler mode ------------------------------
# Stella edits models in a hidden Blender on this computer. A portable copy goes in ~/llm/blender (nothing else
# on the system changes); the hub finds it, or any Blender already installed, by itself.
if [[ -x "$LLM_DIR/blender/blender" ]]; then
  say "Blender for the 3D Modeler mode already installed"
elif command -v blender >/dev/null 2>&1; then
  say "Using the Blender already on this computer for the 3D Modeler mode ($(command -v blender))"
else
  echo
  if ask_yn blender "Install Blender for Stella's 3D Modeler mode (~400 MB download, ~1.3 GB on disk)?" n; then
    say "Installing Blender"
    BL_URL=""
    if [[ $(uname -m) == x86_64 ]]; then
      for series in 4.5 4.2; do
        file=$(curl -fsSL "https://download.blender.org/release/Blender$series/" 2>/dev/null \
          | grep -oE "blender-$series\.[0-9]+-linux-x64\.tar\.xz" | sort -uV | tail -n1)
        if [[ -n "$file" ]]; then BL_URL="https://download.blender.org/release/Blender$series/$file"; break; fi
      done
    fi
    if [[ -n "$BL_URL" ]] && as_stella curl -fL --retry 3 -o "$LLM_DIR/blender.tar.xz" "$BL_URL"; then
      as_stella rm -rf "$LLM_DIR/blender" && as_stella mkdir -p "$LLM_DIR/blender"
      if as_stella tar -xJf "$LLM_DIR/blender.tar.xz" -C "$LLM_DIR/blender" --strip-components=1; then
        say "Blender installed in $LLM_DIR/blender"
      else
        warn "Couldn't unpack Blender; try again: stellai-setup.sh --extras"
        as_stella rm -rf "$LLM_DIR/blender"
      fi
      as_stella rm -f "$LLM_DIR/blender.tar.xz"
    else
      warn "Couldn't download Blender from blender.org; trying the system package instead"
      pkg_install blender || warn "Blender isn't installed; the 3D Modeler mode will say so until it is"
    fi
    BL_EXE="$LLM_DIR/blender/blender"
    [[ -x "$BL_EXE" ]] || BL_EXE=$(command -v blender || true)
    if [[ -n "$BL_EXE" ]]; then
      if ask_yn vrm "Also add the VRM add-on (opens and saves VRoid/VRM characters properly)?" y; then
        as_stella "$BL_EXE" -b --online-mode -c extension sync >/dev/null 2>&1 && \
          as_stella "$BL_EXE" -b --online-mode -c extension install --enable vrm >/dev/null 2>&1 && \
          say "VRM add-on installed" || \
          warn "Couldn't add the VRM add-on automatically. Open $BL_EXE once, then Edit > Preferences > Get Extensions > search 'VRM' > Install. Without it, VRM files come in as plain glTF."
      fi
    fi
  fi
fi

# 5f. Optional: photo-to-3D generator (Hunyuan3D-2) for the 3D Modeler mode ------
# Makes rough 3D shapes from photos on the NVIDIA card. Own Python environment in ~/llm/shapegen (~6 GB with
# PyTorch, plus ~5 GB of model files on the first test). The hub pauses Stella's model during a job on a
# single card, or uses a second card if there is one.
SG="$LLM_DIR/shapegen"
if [[ -x "$SG/venv/bin/python" && -f "$SG/ok" ]]; then
  say "Photo-to-3D generator already installed"
elif [[ $GPU_VENDOR == nvidia && ${VRAM_GB:-0} -ge 8 ]]; then
  HUB_PY_SETUP="$LLM_DIR/venv/bin/python"; [[ -x $HUB_PY_SETUP ]] || HUB_PY_SETUP=python3
  echo
  if ask_yn shapegen "Install the photo-to-3D generator for the 3D Modeler mode (~11 GB download, NVIDIA 8 GB+)?" n; then
    say "Installing the photo-to-3D generator (this takes a while)"
    pkg_install git python3-venv || true
    # PyTorch's default build needs a driver for CUDA 12; older drivers get the CUDA 11.8 build
    TORCH_INDEX=""; [[ -n "$NV_CUDA" && ${NV_CUDA%%.*} -lt 12 ]] && TORCH_INDEX="--index-url https://download.pytorch.org/whl/cu118"
    as_stella mkdir -p "$SG"
    if [[ -d "$SG/Hunyuan3D-2/.git" ]]; then as_stella git -C "$SG/Hunyuan3D-2" pull --ff-only || true
    else as_stella git clone --depth 1 https://github.com/Tencent-Hunyuan/Hunyuan3D-2 "$SG/Hunyuan3D-2"; fi
    SGPY="$SG/venv/bin/python"
    if [[ -d "$SG/Hunyuan3D-2" ]] && as_stella python3 -m venv "$SG/venv" && \
       as_stella "$SGPY" -m pip install --upgrade --quiet pip wheel && \
       as_stella "$SGPY" -m pip install --quiet torch torchvision $TORCH_INDEX && \
       as_stella "$SGPY" -m pip install --quiet -r "$SG/Hunyuan3D-2/requirements.txt" && \
       as_stella "$SGPY" -m pip install --quiet -e "$SG/Hunyuan3D-2"; then
      as_stella mkdir -p "$LLM_DIR/3d"
      printf '{"python": "%s", "gpu": "auto"}\n' "$SGPY" | stella_write "$LLM_DIR/3d/generator.json"
      as_stella "$HUB_PY_SETUP" "$LLM_DIR/stellai_hub.py" --write-shape-script "$SG/stellai_shape.py" >/dev/null
      say "Testing it (downloads the model the first time; a few minutes)"
      if stella_sh "cd $(printf %q "$SG") && venv/bin/python stellai_shape.py --selftest 2>&1" | grep '@@SHAPE@@' | tail -n1 | grep -q '"ok": true'; then
        as_stella touch "$SG/ok"; say "Photo-to-3D generator works"
      else
        warn "The photo-to-3D test failed. Run: cd $SG && venv/bin/python stellai_shape.py --selftest   to see why."
      fi
    else
      warn "Couldn't install the photo-to-3D generator; re-run this script to try again"
    fi
  fi
fi
# (Which graphics cards Stella's model uses is chosen on the setup screens and kept in model.conf.)

# 5g. Optional: FreeCAD and KiCad for the CAD Designer and PCB Designer modes -----
if command -v freecadcmd >/dev/null 2>&1 || command -v FreeCADCmd >/dev/null 2>&1 || [[ -x "$LLM_DIR/freecad/FreeCAD.AppImage" ]]; then
  say "FreeCAD for the CAD Designer mode already installed"
else
  echo
  if ask_yn freecad "Install FreeCAD for Stella's CAD Designer mode (precise parts, 3D printing)?" n; then
    pkg_install freecad && say "FreeCAD installed" || warn "Couldn't install FreeCAD; get it from freecad.org (the AppImage can go in $LLM_DIR/freecad/FreeCAD.AppImage)"
  fi
fi
if command -v kicad-cli >/dev/null 2>&1; then
  say "KiCad for the PCB Designer mode already installed ($(kicad-cli version 2>/dev/null | head -n1))"
else
  echo
  if ask_yn kicad "Install KiCad for Stella's PCB Designer mode (circuit boards)?" n; then
    # KiCad's own PPA has the newest version on Ubuntu and Mint; the distro package is the fallback
    if command -v add-apt-repository >/dev/null 2>&1; then
      sudo add-apt-repository -y ppa:kicad/kicad-10.0-releases >/dev/null 2>&1 && sudo apt-get update -qq >/dev/null 2>&1 || true
    fi
    pkg_install kicad && say "KiCad installed" || warn "Couldn't install KiCad; get it from kicad.org"
  fi
fi
# Circuit as code for the PCB Designer: SKiDL (circuits written in Python) and Freerouting (the autorouter)
if command -v kicad-cli >/dev/null 2>&1; then
  if [[ -x "$LLM_DIR/skidl-venv/bin/python3" ]] && ls "$LLM_DIR"/freerouting/freerouting*.jar >/dev/null 2>&1; then
    say "Circuit-as-code tools (SKiDL + Freerouting) already installed"
  else
    echo
    if ask_yn circuits "Let Stella design circuits and route boards by herself (SKiDL + Freerouting autorouter, needs Java, ~150 MB)?" y; then
      if [[ ! -x "$LLM_DIR/skidl-venv/bin/python3" ]]; then
        as_stella python3 -m venv "$LLM_DIR/skidl-venv" && as_stella "$LLM_DIR/skidl-venv/bin/python3" -m pip install -q --upgrade pip >/dev/null 2>&1
        as_stella "$LLM_DIR/skidl-venv/bin/python3" -m pip install -q skidl && say "SKiDL installed" || warn "Couldn't install SKiDL (pip install skidl)"
      fi
      if ! command -v java >/dev/null 2>&1; then
        case $PKG in
          apt) sudo apt-get install -y -qq default-jre-headless >/dev/null 2>&1 ;;
          dnf) sudo dnf install -y -q java-21-openjdk-headless >/dev/null 2>&1 ;;
          pacman) sudo pacman -S --noconfirm --needed jre-openjdk-headless >/dev/null 2>&1 ;;
          zypper) sudo zypper -n -q install java-21-openjdk-headless >/dev/null 2>&1 ;;
        esac
        command -v java >/dev/null 2>&1 && say "Java installed" || warn "Couldn't install Java 21; the autorouter needs it"
      fi
      if ! ls "$LLM_DIR"/freerouting/freerouting*.jar >/dev/null 2>&1; then
        as_stella mkdir -p "$LLM_DIR/freerouting"
        FR_URL=$(curl -fsSL https://api.github.com/repos/freerouting/freerouting/releases/latest 2>/dev/null \
          | grep -o '"browser_download_url": *"[^"]*\.jar"' | grep -v -i 'source' | head -n1 | sed 's/.*"\(http[^"]*\)"/\1/')
        if [[ -n "$FR_URL" ]] && as_stella curl -fsSL -o "$LLM_DIR/freerouting/$(basename "$FR_URL")" "$FR_URL"; then
          say "Freerouting installed ($(basename "$FR_URL"))"
        else
          warn "Couldn't download Freerouting; put freerouting-X.jar from github.com/freerouting/freerouting/releases in $LLM_DIR/freerouting/"
        fi
      fi
    fi
  fi
fi

# 6. Optional: Lenovo throttling fix ------------------------------------------
ans=n
if grep -qi thinkpad /sys/class/dmi/id/product_version 2>/dev/null; then
  echo
  ask_yn throttled "Install 'throttled' (fixes early CPU throttling on ThinkPads)?" n && ans=y
fi
if [[ "${ans,,}" == "y" ]]; then
  say "Installing throttled"
  if [[ $PKG == apt ]]; then
    sudo apt-get install -y python3-dev python3-venv python3-wheel libdbus-glib-1-dev \
      libgirepository1.0-dev libcairo2-dev python3-cairo-dev || \
      warn "Some throttled dependencies failed; install may not work"
  else
    warn "Install throttled's build dependencies for $DISTRO as listed in its README first"
  fi
  # root runs its installer, so it lives in root's own folder (never in Stella's)
  if [[ ! -d /usr/local/src/throttled ]]; then
    sudo git clone https://github.com/erpalma/throttled /usr/local/src/throttled
  fi
  sudo /usr/local/src/throttled/install.sh || warn "throttled install failed (see its GitHub README; Secure Boot can block it)"
fi

# 7. Services: StellAI Server and its tools as systemd services -----------------------------------------------
UNITS=/etc/systemd/system
HUB_RUN_PY="$LLM_DIR/venv/bin/python"; [[ -x "$HUB_RUN_PY" ]] || HUB_RUN_PY=python3
if [[ $ISOLATE == 1 ]]; then
  say "Setting up StellAI's services (Stella's own account, start/stop from the StellAI window)"
  # Root's helper: its own copy, owned by root (it never reads or runs Stella's files)
  sudo install -d -o root -g root -m 755 /usr/local/lib/stellai
  sudo install -o root -g root -m 755 "$(trusted_copy linux/stellai-root.sh)" /usr/local/lib/stellai/stellai-root.sh
  HW_GROUPS=""; for g in video render dialout; do getent group "$g" >/dev/null && HW_GROUPS+="$g "; done
  # Stella's server. ProtectHome hides every home folder from her; she can't use sudo (NoNewPrivileges).
  sudo tee "$UNITS/stellai.service" >/dev/null <<EOF
[Unit]
Description=StellAI Server (Stella's model, chat sync, voice and tools)
After=network-online.target
Wants=network-online.target stellai-awake.service
StartLimitIntervalSec=900
StartLimitBurst=3

[Service]
User=stellai
Group=stellai
SupplementaryGroups=$HW_GROUPS
UMask=0027
WorkingDirectory=$LLM_DIR
Environment=HOME=$LLM_DIR STELLAI_SERVICE=1
ExecStartPre=+/usr/local/lib/stellai/stellai-root.sh start
ExecStart=$LLM_DIR/start-server-network.sh
ExecStopPost=+/usr/local/lib/stellai/stellai-root.sh stop
Restart=on-failure
RestartSec=20
# (Stop ends the launcher with 143: that's a normal stop, not a failure)
SuccessExitStatus=143 130
KillMode=control-group
TimeoutStopSec=60
NoNewPrivileges=yes
ProtectHome=yes
ProtectSystem=full
PrivateTmp=yes

[Install]
WantedBy=multi-user.target
EOF
  # The computer doesn't go to sleep while Stella runs (your phone would lose her)
  sudo tee "$UNITS/stellai-awake.service" >/dev/null <<'EOF'
[Unit]
Description=Keep the computer awake while StellAI Server runs
BindsTo=stellai.service
After=stellai.service

[Service]
ExecStart=/usr/bin/systemd-inhibit --what=sleep:idle --who=StellAI --why="Stella is serving your phones and computers" --mode=block sleep infinity
EOF
  # Tools the StellAI window starts: they run as Stella, and write to her tools log
  tool_unit() {   # tool_unit NAME DESCRIPTION EXEC [conflicts-with-server]
    sudo tee "$UNITS/$1.service" >/dev/null <<EOF
[Unit]
Description=$2
$([[ ${4:-} == stop ]] && echo "Conflicts=stellai.service")

[Service]
Type=oneshot
User=stellai
Group=stellai
SupplementaryGroups=$HW_GROUPS
UMask=0027
WorkingDirectory=$LLM_DIR
Environment=HOME=$LLM_DIR STELLAI_SERVICE=1
ExecStart=$3
StandardOutput=append:$LLM_DIR/logs/tools.log
StandardError=append:$LLM_DIR/logs/tools.log
NoNewPrivileges=yes
ProtectHome=yes
PrivateTmp=yes
EOF
  }
  TOKEN_ARG=""; [[ -f "$LLM_DIR/github-token.txt" ]] && TOKEN_ARG="--update-token-file $LLM_DIR/github-token.txt"
  tool_unit stellai-tune "StellAI speed test" "$LLM_DIR/stellai-tune.sh" stop
  tool_unit stellai-newkey "StellAI: new API key" "$LLM_DIR/stellai-new-key.sh --yes" stop
  tool_unit "stellai-restore@" "StellAI: restore backup %I" "$LLM_DIR/stellai-restore.sh $LLM_DIR/backups/%I" stop
  tool_unit stellai-update "StellAI: update from the newest release" \
    "$HUB_RUN_PY $LLM_DIR/stellai_hub.py --update-once --update-repo $STELLAI_REPO $TOKEN_ARG"
  tool_unit stellai-engine "StellAI: update the engine (llama.cpp, whisper.cpp)" "$LLM_DIR/stellai-engine.sh update"
  sudo sed -i 's/^ExecStart=\(.*stellai-engine.sh.*\)$/ExecStart=\1\nNice=15\nIOSchedulingClass=idle/' "$UNITS/stellai-engine.service"
  # You may start and stop these without a password (and nobody else may)
  sudo tee /etc/polkit-1/rules.d/50-stellai.rules >/dev/null <<EOF
// StellAI: $USER may start, stop and restart StellAI's own services (from the StellAI window) without a password.
polkit.addRule(function(action, subject) {
  if (action.id == "org.freedesktop.systemd1.manage-units" && subject.user == "$USER") {
    var unit = action.lookup("unit");
    var verb = action.lookup("verb");
    if (unit && /^stellai(-[a-z]+)?(@[A-Za-z0-9._\\\\-]+)?\.service\$/.test(unit) &&
        (verb == "start" || verb == "stop" || verb == "restart")) {
      return polkit.Result.YES;
    }
  }
});
EOF
  sudo systemctl daemon-reload
  if [[ ${ANS[service]:-n} == y ]]; then
    sudo systemctl enable stellai.service >/dev/null 2>&1 && say "StellAI Server starts by itself when the computer starts"
  else
    sudo systemctl disable stellai.service >/dev/null 2>&1 || true
  fi
  # Everything in her folder: hers, readable by her group (you), nobody else
  sudo find "$LLM_DIR" \( ! -perm -g+r -o -perm /o+rwx \) -exec chmod g+rX,o-rwx {} + 2>/dev/null || true
  if sudo systemctl start stellai.service; then
    say "StellAI Server is running (as Stella's own account)"
  else
    warn "StellAI Server didn't start; the StellAI window's Log says why"
  fi
  SVC_NOTE="  Stella's account: the server runs as the user 'stellai' in $LLM_DIR (your ~/llm points there).
                   Log out and back in once so your file manager can open her folders too."
elif [[ ${ANS[service]:-n} == y ]]; then
  say "Setting up the StellAI service (starts by itself at boot)"
  sudo tee "$UNITS/stellai.service" >/dev/null <<EOF
[Unit]
Description=StellAI Server (Stella's model, chat sync, voice and tools)
After=network-online.target
Wants=network-online.target

[Service]
User=$USER
WorkingDirectory=$LLM_DIR
ExecStart=$LLM_DIR/start-server-network.sh
Restart=on-failure
RestartSec=10
KillMode=control-group
TimeoutStopSec=60

[Install]
WantedBy=multi-user.target
EOF
  sudo systemctl daemon-reload
  sudo systemctl enable --now stellai.service && say "StellAI Server is running as a service" \
    || warn "The service didn't start; see: journalctl -u stellai -e"
  SVC_NOTE="  Service:         StellAI Server starts at boot. Status: systemctl status stellai"
fi

# 8. Firewall: only your home network and your Tailscale devices can reach this computer ----------------------
if [[ -z $IN_CT && ${ANS[firewall]:-n} == y ]]; then
  say "Turning on the firewall (your Tailscale devices, and Stella's ports and SSH from your home network)"
  pkg_install ufw >/dev/null 2>&1 || true
  if [[ $ISOLATE == 1 ]]; then
    sudo /usr/local/lib/stellai/stellai-root.sh enable-firewall || warn "The firewall didn't turn on; try again: stellai-setup.sh --extras"
  else
    sudo bash "$(trusted_copy linux/stellai-root.sh)" enable-firewall || warn "The firewall didn't turn on"
  fi
fi

# Your choices, offered again next time (plain values; nothing in this file is run)
if [[ $MODE != extras ]]; then
  LAST[HW]=$HW_PRINT
  LAST[LLAMA_GPUS_SEL]=$LLAMA_GPUS_SEL
  LAST[RAM_BUDGET_GB]=$RAM_BUDGET_GB
  if [[ -n $CUSTOM_URL ]]; then LAST[CUSTOM_URL]=$CUSTOM_URL; LAST[MODEL_CHOICE]=""
  else LAST[MODEL_CHOICE]="$MODEL_KEY|$MODEL_QUANT"; LAST[CUSTOM_URL]=""; fi
  LAST[MODEL_LABEL]=$MODEL_LABEL
  LAST[NET_CONTEXT]=$NET_CONTEXT
  LAST[HELPER_SEL]=$HELPER_SEL
  LAST[WHISPER_NAME]=$WHISPER_NAME
  LAST[TRY_MTP]=$TRY_MTP
fi
LAST[X_SEL]=$X_SEL
for k in "${!LAST[@]}"; do printf '%s="%s"\n' "$k" "${LAST[$k]//\"/}"; done | sort | stella_write "$LLM_DIR/setup-answers.conf"

say "Done!"
[[ -n ${SVC_NOTE:-} ]] && echo "$SVC_NOTE"
[[ -n ${STARSEED_NOTE:-} ]] && echo "$STARSEED_NOTE"
cat <<EOF

  StellAI:         open "StellAI" from your menu: start and stop Stella, the phone pairing code, web chat,
                   avatar, health check, speed test, updates (also the engine), extras and every log.
  Without a desktop: python3 $OWNER_DIR/stellai_panel.py --start | --stop | --status | --update
  Logs:            $LLM_DIR/logs (server.log is the newest run; the last 10 runs are kept)
  Desktop chat:    Web chat in the StellAI window, or http://THIS-PC:8092 from any computer
  Extras later:    Extras in the StellAI window, or: bash $OWNER_DIR/stellai-setup.sh --extras
  Backups:         nightly into $LLM_DIR/backups (14 kept); restore in the StellAI window

  Custom wake words: put trained .onnx files (e.g. hey_stella.onnx) in
                   $LLM_DIR/wakewords - they appear in the app's wake word list.
EOF
