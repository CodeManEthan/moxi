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

# The pids as one comma-separated list, the form ps -p reads on Linux and macOS alike.
pid_list() {
  local IFS=,
  printf '%s' "$*"
}

# Sends the signal to each pid: as the job's user to its own processes, and through
# sudo, which the hosted runners give the job's user without a password, to those of
# another user, such as the apt-get and dpkg a try started as root.
signal_pids() {
  local signal="$1"
  shift
  local own="" other="" pid uid me
  [[ $# -gt 0 ]] || return 0
  me="$(id -u)"
  while read -r pid uid; do
    [[ -n "$pid" ]] || continue
    if [[ "$me" -eq 0 || "$uid" -eq "$me" ]]; then
      own="$own $pid"
    else
      other="$other $pid"
    fi
  done < <(ps -o pid= -o uid= -p "$(pid_list "$@")" 2>/dev/null || true)
  if [[ -n "$own" ]]; then
    kill -s "$signal" $own 2>/dev/null || true
  fi
  if [[ -n "$other" ]]; then
    sudo -n kill -s "$signal" $other 2>/dev/null || true
  fi
}

# The pids of the given processes and of every process under them: a child of one, at
# any depth, and any process in a process group one of them leads, which holds a child
# that started a session or group of its own and anything left in it.
tree_pids() {
  ps -A -o pid= -o ppid= -o pgid= | awk -v roots="$*" -v self="$$" '
    BEGIN { count = split(roots, root, " "); for (at = 1; at <= count; at++) keep[root[at]] = 1 }
    { pid[NR] = $1; ppid[NR] = $2; pgid[NR] = $3 }
    END {
      do {
        grew = 0
        for (at = 1; at <= NR; at++) {
          if (pid[at] in keep || pid[at] == self || pid[at] == 1) continue
          if ((ppid[at] in keep) || (pgid[at] in keep)) {
            keep[pid[at]] = 1
            grew = 1
          }
        }
      } while (grew)
      for (one in keep) print one
    }'
}

# The pids among the given ones that are still running: neither gone nor a zombie.
running_pids() {
  [[ $# -gt 0 ]] || return 0
  ps -o pid= -o stat= -p "$(pid_list "$@")" 2>/dev/null \
    | awk '$2 !~ /^Z/ { print $1 }' || true
}

# Ends the process and everything it started. Each process found is stopped first, so
# none starts another or leaves its parent while the rest are found; then all are
# killed, and the function returns once none is running. It sets ended_count and
# ended_apt (yes when apt-get, apt or dpkg was among them). The pids are kept in one
# string, numbers between blanks, and passed unquoted so each is a word of its own.
end_tree() {
  local root="$1"
  local pids=" " new pid round name
  ended_apt=no
  for ((round = 0; round < 50; round++)); do
    new=""
    for pid in $(tree_pids "$root" $pids); do
      [[ "$pids" == *" $pid "* ]] && continue
      pids="$pids$pid "
      new="$new $pid"
    done
    [[ -n "$new" ]] || break
    signal_pids STOP $new
  done
  while read -r name; do
    case "${name##*/}" in
      apt-get|apt|dpkg) ended_apt=yes ;;
    esac
  done < <(ps -o comm= -p "$(pid_list $pids)" 2>/dev/null || true)
  # Out of the job table, the killed try is reaped without a line from bash.
  disown "$root" 2>/dev/null || true
  signal_pids KILL $pids
  signal_pids CONT $pids
  for ((round = 0; round < 100; round++)); do
    [[ -n "$(running_pids $pids)" ]] || break
    sleep 0.1
  done
  set -- $pids
  ended_count="$#"
}

# Runs one try, its output and errors through tee into the log as before, for at most
# limit_s seconds. It sets try_status to the command's exit code and try_ended to no,
# or, when the try reached the limit, ends it with everything it started and sets
# try_status to 124 and try_ended to yes. The try keeps the script's standard input.
run_try() {
  local log="$1"
  local limit_s="$2"
  shift 2
  local status_file pid ticks
  status_file="$(mktemp)"
  (
    set +e
    "$@" 2>&1 | tee "$log"
    printf '%s\n' "${PIPESTATUS[0]}" > "$status_file"
  ) 0<&0 &
  pid="$!"
  trap 'end_tree "$pid"; rm -f "$status_file"; exit 130' INT
  trap 'end_tree "$pid"; rm -f "$status_file"; exit 143' TERM
  try_ended=no
  # The limit is counted in ticks of a fifth of a second, so a try is never cut early.
  ticks="$((limit_s * 5))"
  while [[ ! -s "$status_file" ]] && kill -0 "$pid" 2>/dev/null; do
    if (( ticks <= 0 )); then
      try_ended=yes
      break
    fi
    ticks="$((ticks - 1))"
    sleep 0.2
  done
  if [[ "$try_ended" == yes ]]; then
    end_tree "$pid"
    try_status=124
  else
    set +e
    wait "$pid"
    try_status="$?"
    set -e
    if [[ -s "$status_file" ]]; then
      try_status="$(cat "$status_file")"
    fi
  fi
  trap - INT TERM
  rm -f "$status_file"
}

# After a try that reached its limit while apt-get or dpkg ran, dpkg finishes what it
# left half done, so the next try does not stop at dpkg's interrupted state. It runs as
# root, through sudo for any other user, under the same limit. It runs only when another
# try follows, and its time counts in the window, so the script ends at the latest one
# limit after the window.
finish_dpkg() {
  local limit_s="$1"
  local log
  command -v dpkg >/dev/null || return 0
  echo "dpkg --configure -a, after the try that reached its limit"
  log="$(mktemp)"
  if [[ "$(id -u)" -eq 0 ]]; then
    run_try "$log" "$limit_s" dpkg --configure -a
  else
    run_try "$log" "$limit_s" sudo -n dpkg --configure -a
  fi
  if [[ "$try_ended" == yes ]]; then
    echo "dpkg --configure -a reached the ${limit_s}s limit; ended it"
  elif [[ "$try_status" -ne 0 ]]; then
    echo "dpkg --configure -a failed with exit code $try_status"
  fi
  rm -f "$log"
}

# The official Ubuntu archive hosts a later try may move to, after the ones the mirror
# list names. Each serves the whole archive, every pocket, and apt checks what it fetches
# from any of them with the sources' own Signed-By keyring.
FALLBACK_HOSTS=(archive.ubuntu.com security.ubuntu.com)
mirror_uri_list=()
mirror_ring=()
mirror_at=-1

# The apt folder the retry reads and moves: the runner's own, or a stand-in's under
# MOXI_CI_APT_ROOT.
retry_apt_dir() {
  path_under "${MOXI_CI_APT_ROOT:-/}" /etc/apt
}

# The URIs of a mirror list, one a line, lowest priority number first as apt orders
# them; a line without a priority counts as the list's last.
mirror_uris() {
  awk '
    /^[[:space:]]*(#|$)/ { next }
    {
      priority = 1000000
      for (at = 2; at <= NF; at++) {
        if ($at ~ /^priority:[0-9]+$/) priority = substr($at, 10) + 0
      }
      printf "%d\t%d\t%s\n", priority, NR, $1
    }
  ' "$1" | sort -t "$(printf '\t')" -k1,1n -k2,2n | cut -f3
}

# The host of a URI: what stands between :// and the next slash.
uri_host() {
  local rest="${1#*://}"
  printf '%s' "${rest%%/*}"
}

# Whether a URI is one of Ubuntu's own archive hosts serving the ubuntu archive.
official_uri() {
  [[ "$1" =~ ^https?://([a-z0-9-]+\.)*ubuntu\.com/ubuntu/?$ ]]
}

# Sets mirror_uri_list to the mirror list's URIs and mirror_ring to the hosts a try can
# move through, in order: the list's official ones, then each fallback host it lacks.
read_mirrors() {
  local mirrors="$1" uri host
  mirror_uri_list=()
  mirror_ring=()
  while read -r uri; do
    [[ -n "$uri" ]] || continue
    mirror_uri_list+=("$uri")
    official_uri "$uri" && mirror_ring+=("$uri")
  done < <(mirror_uris "$mirrors")
  for host in "${FALLBACK_HOSTS[@]}"; do
    if [[ ${#mirror_ring[@]} -gt 0 ]]; then
      for uri in "${mirror_ring[@]}"; do
        [[ "$(uri_host "$uri")" == "$host" ]] && continue 2
      done
    fi
    mirror_ring+=("http://$host/ubuntu/")
  done
}

# Says which host try 1 uses, and sets mirror_at to that host's place in the ring.
first_mirror() {
  local mirrors at
  mirrors="$(retry_apt_dir)/apt-mirrors.txt"
  mirror_at=-1
  if [[ ! -s "$mirrors" ]]; then
    echo "try 1 uses the hosts the apt sources name: no mirror list at $mirrors"
    return
  fi
  read_mirrors "$mirrors"
  if [[ ${#mirror_uri_list[@]} -eq 0 ]]; then
    echo "try 1 uses the hosts the apt sources name: $mirrors names no host"
    return
  fi
  for ((at = 0; at < ${#mirror_ring[@]}; at++)); do
    if [[ "${mirror_ring[at]}" == "${mirror_uri_list[0]}" ]]; then
      mirror_at="$at"
      break
    fi
  done
  echo "try 1 uses $(uri_host "${mirror_uri_list[0]}"), the first of $mirrors"
}

# Before a later try, puts the next host of the ring at the head of the mirror list, so
# that try fetches from another official host than the one before; the list's other
# hosts follow in their order, for apt to fall back on. It says which host the try uses.
move_mirror() {
  local attempt="$1"
  local apt_dir mirrors chosen uri priority body
  apt_dir="$(retry_apt_dir)"
  mirrors="$apt_dir/apt-mirrors.txt"
  if [[ ! -s "$mirrors" || ${#mirror_uri_list[@]} -eq 0 ]]; then
    echo "try $attempt uses the hosts the apt sources name: no mirror list to move"
    return
  fi
  mirror_at="$(((mirror_at + 1) % ${#mirror_ring[@]}))"
  chosen="${mirror_ring[mirror_at]}"
  body="$(printf '%s\tpriority:1' "$chosen")"
  priority=2
  for uri in "${mirror_uri_list[@]}"; do
    [[ "$uri" == "$chosen" ]] && continue
    body="$body"$'\n'"$(printf '%s\tpriority:%d' "$uri" "$priority")"
    priority="$((priority + 1))"
  done
  if [[ "${MOXI_CI_APT_ROOT:-/}" == "/" ]]; then
    printf '%s\n' "$body" | sudo -n tee "$mirrors" >/dev/null || {
      echo "try $attempt could not move $(uri_host "$chosen") to the head of $mirrors"
      return
    }
  else
    printf '%s\n' "$body" > "$mirrors"
  fi
  echo "try $attempt uses $(uri_host "$chosen"), now the first of $mirrors"
}

retry() {
  local mode="$1"
  shift
  local started attempt log status pause_s left_s packages try_s ended end_s apt_cut
  local -a pauses
  [[ $# -gt 0 ]] || usage
  read -r -a pauses <<< "${MOXI_CI_APT_PAUSES_S:-30 60 120}"
  [[ ${#pauses[@]} -gt 0 ]] || usage
  try_s="${MOXI_CI_APT_TRY_S:-300}"
  started="$(date +%s)"
  end_s="$((started + ${MOXI_CI_APT_WINDOW_S:-720}))"
  attempt=1
  first_mirror
  while :; do
    log="$(mktemp)"
    run_try "$log" "$try_s" run_once "$mode" "$@"
    status="$try_status"
    ended="$try_ended"
    apt_cut=no
    if [[ "$ended" == yes ]]; then
      echo "try $attempt reached its ${try_s}s limit: ended it and its $ended_count processes"
      apt_cut="$ended_apt"
    elif [[ "$status" -eq 0 ]]; then
      rm -f "$log"
      return
    elif [[ "$status" -ne 100 ]] \
        && ! grep -q "Installation process exited with code: 100" "$log"; then
      rm -f "$log"
      return "$status"
    elif grep -q "Unable to locate package" "$log" \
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
    left_s="$((end_s - $(date +%s)))"
    if [[ "$apt_cut" == yes ]] && (( left_s > pause_s )); then
      finish_dpkg "$try_s"
      left_s="$((end_s - $(date +%s)))"
    fi
    if (( left_s <= pause_s )); then
      if [[ "$ended" == yes ]]; then
        echo "try $attempt hit the ${try_s}s limit; the 12-minute window is spent"
      else
        echo "apt fetch failed on try $attempt; the 12-minute window is spent"
      fi
      return "$status"
    fi
    attempt="$((attempt + 1))"
    if [[ "$ended" == yes ]]; then
      echo "try $((attempt - 1)) hit the ${try_s}s limit; try $attempt in ${pause_s}s, $(((left_s - pause_s) / 60)) of 12 minutes left"
    else
      echo "apt fetch failed; try $attempt in ${pause_s}s, $(((left_s - pause_s) / 60)) of 12 minutes left"
    fi
    sleep "$pause_s"
    move_mirror "$attempt"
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
