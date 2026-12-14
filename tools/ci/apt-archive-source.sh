#!/usr/bin/env bash

set -euo pipefail

usage() {
  echo "usage: $0 ensure-source [root apt-get] | retry -- command [args ...] | retry-packages package [package ...]" >&2
  exit 2
}

image_line() {
  echo "runner image: ${ImageOS:-unknown} ${ImageVersion:-unknown}"
}

path_under() {
  local root="$1"
  local path="$2"
  if [[ "$root" == "/" ]]; then
    printf '/%s' "${path#/}"
  else
    printf '%s/%s' "${root%/}" "${path#/}"
  fi
}

# A deb822 stanza counts as apt reads it: keys in any case, a line that starts with # is a
# comment, a line that starts with a blank continues the field above it, and Enabled turns
# the stanza off when it reads no, false, without, off or disable (any case) or the number 0.
deb822_has_archive() {
  local source="$1"
  local codename="$2"
  awk -v codename="$codename" '
    function has_word(value, wanted, parts, count, at) {
      count = split(value, parts, /[[:space:]]+/)
      for (at = 1; at <= count; at++) {
        if (parts[at] == wanted) return 1
      }
      return 0
    }
    function disabled(value) {
      value = tolower(value)
      sub(/^[[:space:]]+/, "", value)
      sub(/[[:space:]]+$/, "", value)
      return value ~ /^(no|false|without|off|disable)$/ || value ~ /^[+-]?(0x0+|0+)$/
    }
    BEGIN { RS = ""; FS = "\n"; found = 0 }
    {
      split("", field)
      key = ""
      for (at = 1; at <= NF; at++) {
        line = $at
        if (line ~ /^#/) continue
        if (line ~ /^[[:space:]]/) {
          if (key != "") field[key] = field[key] " " line
          continue
        }
        split_at = index(line, ":")
        if (!split_at) {
          key = ""
          continue
        }
        key = tolower(substr(line, 1, split_at - 1))
        field[key] = substr(line, split_at + 1)
      }
      if (disabled(field["enabled"])) next
      uris = tolower(field["uris"])
      archive = uris ~ /ubuntu\.com\/ubuntu(\/|[[:space:]]|$)/ \
        || uris ~ /ubuntu\.com\/ubuntu-ports(\/|[[:space:]]|$)/ \
        || uris ~ /mirror\+file:.*apt-mirrors/
      if (has_word(field["types"], "deb") && has_word(field["suites"], codename) \
          && archive) found = 1
    }
    END { exit found ? 0 : 1 }
  ' "$source"
}

# A one-line entry counts as apt reads it: a # outside the [options] ends the line, the
# first word is the type, and after the options come the URI and then the suite.
list_has_archive() {
  local source="$1"
  local codename="$2"
  awk -v codename="$codename" '
    BEGIN { found = 0 }
    {
      line = $0
      for (at = 1; at <= length(line); at++) {
        if (substr(line, at, 1) != "#") continue
        before = substr(line, 1, at - 1)
        if (gsub(/\[/, "[", before) > gsub(/\]/, "]", before)) continue
        line = substr(line, 1, at - 1)
        break
      }
      sub(/^[[:space:]]+/, "", line)
      if (!match(line, /^[^[:space:]]+/)) next
      if (substr(line, 1, RLENGTH) != "deb") next
      rest = substr(line, RLENGTH + 1)
      sub(/^[[:space:]]+/, "", rest)
      if (substr(rest, 1, 1) == "[") {
        close_at = index(rest, "]")
        if (!close_at) next
        rest = substr(rest, close_at + 1)
        sub(/^[[:space:]]+/, "", rest)
      }
      if (split(rest, word, /[[:space:]]+/) < 2) next
      uri = tolower(word[1])
      archive = uri ~ /ubuntu\.com\/ubuntu(\/|$)/ \
        || uri ~ /ubuntu\.com\/ubuntu-ports(\/|$)/ \
        || uri ~ /mirror\+file:.*apt-mirrors/
      if (archive && word[2] == codename) found = 1
    }
    END { exit found ? 0 : 1 }
  ' "$source"
}

has_archive() {
  local apt_dir="$1"
  local codename="$2"
  local source
  for source in "$apt_dir"/sources.list "$apt_dir"/sources.list.d/*.list; do
    [[ -f "$source" ]] || continue
    if list_has_archive "$source" "$codename"; then
      return 0
    fi
  done
  for source in "$apt_dir"/sources.list.d/*.sources; do
    [[ -f "$source" ]] || continue
    if deb822_has_archive "$source" "$codename"; then
      return 0
    fi
  done
  return 1
}

source_body() {
  local codename="$1"
  local mirrors="$2"
  local keyring="$3"
  if [[ -s "$mirrors" ]]; then
    cat <<EOF
Types: deb
URIs: mirror+file:/etc/apt/apt-mirrors.txt
Suites: $codename $codename-updates $codename-backports
Components: main universe restricted multiverse
Signed-By: $keyring

Types: deb
URIs: mirror+file:/etc/apt/apt-mirrors.txt
Suites: $codename-security
Components: main universe restricted multiverse
Signed-By: $keyring
EOF
  else
    cat <<EOF
Types: deb
URIs: http://archive.ubuntu.com/ubuntu/
Suites: $codename $codename-updates $codename-backports
Components: main universe restricted multiverse
Signed-By: $keyring

Types: deb
URIs: http://security.ubuntu.com/ubuntu/
Suites: $codename-security
Components: main universe restricted multiverse
Signed-By: $keyring
EOF
  fi
}

ensure_source() {
  local root="${1:-/}"
  local apt_get="${2:-apt-get}"
  local apt_dir os_release keyring mirrors codename target sources_dir
  if [[ "$root" != "/" && $# -lt 2 ]]; then
    echo "a stand-in root also needs its stand-in apt-get command" >&2
    exit 2
  fi
  apt_dir="$(path_under "$root" /etc/apt)"
  os_release="$(path_under "$root" /etc/os-release)"
  keyring="$(path_under "$root" /usr/share/keyrings/ubuntu-archive-keyring.gpg)"
  mirrors="$apt_dir/apt-mirrors.txt"
  target="$apt_dir/sources.list.d/ubuntu.sources"
  sources_dir="$apt_dir/sources.list.d"

  image_line
  if [[ ! -f "$os_release" ]]; then
    echo "Ubuntu release file is missing: $os_release" >&2
    exit 1
  fi
  codename="$(. "$os_release"; printf '%s' "${VERSION_CODENAME:-}")"
  if [[ -z "$codename" ]]; then
    echo "Ubuntu release codename is missing from $os_release" >&2
    exit 1
  fi
  if has_archive "$apt_dir" "$codename"; then
    echo "Ubuntu apt source: whole for $codename"
    return
  fi
  if [[ ! -f "$keyring" ]]; then
    echo "Ubuntu archive keyring is missing: $keyring" >&2
    exit 1
  fi

  if [[ "$root" == "/" ]]; then
    sudo install -d -m 0755 "$sources_dir"
    source_body "$codename" "$mirrors" /usr/share/keyrings/ubuntu-archive-keyring.gpg \
      | sudo tee "$target" >/dev/null
  else
    mkdir -p "$sources_dir"
    source_body "$codename" "$mirrors" /usr/share/keyrings/ubuntu-archive-keyring.gpg \
      > "$target"
  fi
  echo "Ubuntu apt source: restored for $codename"
  if [[ "$root" == "/" ]]; then
    retry command sudo "$apt_get" update
  else
    "$apt_get" update
  fi
}

run_once() {
  local mode="$1"
  shift
  if [[ "$mode" == "command" ]]; then
    "$@"
    return
  fi
  sudo apt-get update || return $?  # noqa: MX6 -- this script runs only on Ubuntu CI
  sudo apt-get install -y "$@"  # noqa: MX6 -- this script runs only on Ubuntu CI
}

retry() {
  local mode="$1"
  shift
  local started attempt log status pause_s left_s packages
  local -a pauses
  [[ $# -gt 0 ]] || usage
  read -r -a pauses <<< "${MOXI_CI_APT_PAUSES_S:-30 60 120}"
  [[ ${#pauses[@]} -gt 0 ]] || usage
  started="$(date +%s)"
  attempt=1
  while :; do
    log="$(mktemp)"
    set +e
    run_once "$mode" "$@" 2>&1 | tee "$log"
    status="${PIPESTATUS[0]}"
    set -e
    if [[ "$status" -eq 0 ]]; then
      rm -f "$log"
      return
    fi
    if [[ "$status" -ne 100 ]] \
        && ! grep -q "Installation process exited with code: 100" "$log"; then
      rm -f "$log"
      return "$status"
    fi
    if grep -q "Unable to locate package" "$log" \
        && ! grep -Eq 'Failed to fetch|(^|[[:space:]])Err:[0-9]*|Some index files failed' "$log"; then
      packages="$(sed -n 's/^E: Unable to locate package //p' "$log" | sort -u | paste -sd ' ' -)"
      echo "apt could not locate packages: ${packages:-unknown}; not retrying" >&2
      rm -f "$log"
      return "$status"
    fi
    rm -f "$log"
    if (( attempt <= ${#pauses[@]} )); then
      pause_s="${pauses[attempt - 1]}"
    else
      pause_s="${pauses[${#pauses[@]} - 1]}"
    fi
    left_s="$((started + ${MOXI_CI_APT_WINDOW_S:-720} - $(date +%s)))"
    if (( left_s <= pause_s )); then
      echo "apt fetch failed on try $attempt; the 12-minute window is spent"
      return "$status"
    fi
    attempt="$((attempt + 1))"
    echo "apt fetch failed; try $attempt in ${pause_s}s, $(((left_s - pause_s) / 60)) of 12 minutes left"
    sleep "$pause_s"
  done
}

case "${1:-}" in
  ensure-source)
    shift
    ensure_source "$@"
    ;;
  retry)
    shift
    [[ "${1:-}" == "--" ]] || usage
    shift
    retry command "$@"
    ;;
  retry-packages)
    shift
    retry packages "$@"
    ;;
  *) usage ;;
esac
