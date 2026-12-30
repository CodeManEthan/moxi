# Functions sent to a POSIX far shell by moxi remote run.

remote_decode() {
    if printf '' | base64 -d >/dev/null 2>&1; then
        printf '%s' "$1" | base64 -d
    else
        printf '%s' "$1" | base64 -D
    fi
}

remote_fail() {
    printf 'moxi remote run: %s\n' "$*" >&2
    return 125
}

remote_real_dir() {
    (CDPATH= cd -P -- "$1" 2>/dev/null && pwd -P)
}

remote_guard() {
    remote_raw=$1
    remote_create=${2:-0}
    case "$remote_raw" in
        '~/'*) remote_path=$HOME/${remote_raw#\~/} ;;
        /*) remote_path=$remote_raw ;;
        *) remote_fail "work_dir is relative: $remote_raw"; return ;;
    esac
    case "/$remote_raw/" in
        */./*|*/../*) remote_fail "work_dir contains . or ..: $remote_raw"; return ;;
    esac
    remote_last=${remote_path##*/}
    remote_system=$(uname -s 2>/dev/null || printf unknown)
    if [ "$remote_system" = Darwin ]; then
        remote_fold=$(printf '%s' "$remote_last" | tr '[:upper:]' '[:lower:]')
        [ "$remote_fold" = moxi-work ] || {
            remote_fail "work_dir does not end in moxi-work: $remote_raw"; return; }
    elif [ "$remote_last" != moxi-work ]; then
        remote_fail "work_dir does not end in moxi-work: $remote_raw"; return
    fi
    [ -L "$remote_path" ] && {
        remote_fail "work_dir is a link: $remote_raw"; return; }
    if [ "$remote_create" = 1 ]; then
        mkdir -p -- "$remote_path" 2>/dev/null || {
            remote_fail "work_dir cannot be made: $remote_raw"; return; }
    elif [ ! -d "$remote_path" ]; then
        remote_fail "work_dir does not exist: $remote_raw"; return
    fi
    [ -L "$remote_path" ] && {
        remote_fail "work_dir became a link: $remote_raw"; return; }
    remote_real=$(remote_real_dir "$remote_path") || {
        remote_fail "work_dir has no real path: $remote_raw"; return; }
    remote_home=$(remote_real_dir "$HOME") || {
        remote_fail "the far home has no real path"; return; }
    case "$remote_real" in
        /) remote_fail "work_dir is the filesystem root"; return ;;
    esac
    if [ "$remote_real" = "$remote_home" ]; then
        remote_fail "work_dir is the home directory"; return
    fi
    case "$remote_home/" in
        "$remote_real/"*) remote_fail "work_dir is an ancestor of the home directory";
                            return ;;
    esac
    printf '%s\n' "$remote_real"
}

remote_marker_value() {
    remote_marker=$1
    remote_wanted=$2
    [ -f "$remote_marker" ] && [ ! -L "$remote_marker" ] || return 1
    while IFS= read -r remote_line || [ -n "$remote_line" ]; do
        remote_line=${remote_line%"$(printf '\r')"}
        remote_line=${remote_line#﻿}
        remote_key=${remote_line%%=*}
        if [ "$remote_key" = "$remote_wanted" ]; then
            printf '%s\n' "${remote_line#*=}"
            return 0
        fi
    done < "$remote_marker"
    return 1
}

# Its names are its own: remote_prepare calls it, through the sweep, while it holds the
# run's own job in remote_job.
remote_is_marker() {
    remote_marker_tool=$(remote_marker_value "$1" tool 2>/dev/null) || return 1
    remote_marker_job=$(remote_marker_value "$1" job 2>/dev/null) || return 1
    [ "$remote_marker_tool" = 'moxi remote run' ] && [ -n "$remote_marker_job" ]
}

remote_leap() {
    remote_y=$1
    [ $((remote_y % 4)) -eq 0 ] &&
        { [ $((remote_y % 100)) -ne 0 ] || [ $((remote_y % 400)) -eq 0 ]; }
}

remote_decimal() {
    remote_number=$(printf '%s' "$1" | sed 's/^0*//')
    [ -n "$remote_number" ] || remote_number=0
    printf '%s\n' "$remote_number"
}

remote_epoch() {
    remote_parsed=$(printf '%s\n' "$1" | sed -n \
        's/^\([0-9][0-9][0-9][0-9]\)-\([0-9][0-9]\)-\([0-9][0-9]\)T\([0-9][0-9]\):\([0-9][0-9]\):\([0-9][0-9]\)Z$/\1 \2 \3 \4 \5 \6/p')
    [ -n "$remote_parsed" ] || return 1
    set -- $remote_parsed
    remote_year=$(remote_decimal "$1")
    remote_month=$(remote_decimal "$2")
    remote_day=$(remote_decimal "$3")
    remote_hour=$(remote_decimal "$4")
    remote_minute=$(remote_decimal "$5")
    remote_second=$(remote_decimal "$6")
    [ "$remote_month" -ge 1 ] && [ "$remote_month" -le 12 ] &&
        [ "$remote_day" -ge 1 ] && [ "$remote_hour" -le 23 ] &&
        [ "$remote_minute" -le 59 ] && [ "$remote_second" -le 60 ] || return 1
    remote_days=0
    remote_cursor=1970
    if [ "$remote_year" -ge 1970 ]; then
        while [ "$remote_cursor" -lt "$remote_year" ]; do
            remote_days=$((remote_days + 365))
            remote_leap "$remote_cursor" && remote_days=$((remote_days + 1))
            remote_cursor=$((remote_cursor + 1))
        done
    else
        remote_cursor=$remote_year
        while [ "$remote_cursor" -lt 1970 ]; do
            remote_days=$((remote_days - 365))
            remote_leap "$remote_cursor" && remote_days=$((remote_days - 1))
            remote_cursor=$((remote_cursor + 1))
        done
    fi
    remote_cursor=1
    while [ "$remote_cursor" -lt "$remote_month" ]; do
        case "$remote_cursor" in
            1|3|5|7|8|10|12) remote_md=31 ;;
            4|6|9|11) remote_md=30 ;;
            2) remote_md=28; remote_leap "$remote_year" && remote_md=29 ;;
        esac
        remote_days=$((remote_days + remote_md))
        remote_cursor=$((remote_cursor + 1))
    done
    case "$remote_month" in
        1|3|5|7|8|10|12) remote_md=31 ;;
        4|6|9|11) remote_md=30 ;;
        2) remote_md=28; remote_leap "$remote_year" && remote_md=29 ;;
    esac
    [ "$remote_day" -le "$remote_md" ] || return 1
    remote_days=$((remote_days + remote_day - 1))
    printf '%s\n' $((remote_days * 86400 + remote_hour * 3600 + remote_minute * 60 + remote_second))
}

remote_started() {
    ps -p "$1" -o lstart= 2>/dev/null | sed 's/^ *//;s/  */ /g'
}

remote_pid_live() {
    remote_pid=$1
    remote_started_wanted=$2
    case "$remote_pid" in *[!0-9]*|'') return 1 ;; esac
    kill -0 "$remote_pid" 2>/dev/null || return 1
    [ "$(remote_started "$remote_pid")" = "$remote_started_wanted" ]
}

remote_inside() {
    case "$1/" in "$2/"*) return 0 ;; *) return 1 ;; esac
}

remote_linux_holders() {
    remote_hold_dir=$1
    {
        find /proc/[0-9]* -maxdepth 2 -user "$(id -un)" -type l \
            -lname "$remote_hold_dir*" -print 2>/dev/null |
            sed -n 's#^/proc/\([0-9][0-9]*\)/.*#\1#p'
        grep -l -F "$remote_hold_dir/" /proc/[0-9]*/maps 2>/dev/null |
            sed -n 's#^/proc/\([0-9][0-9]*\)/maps$#\1#p'
    } | grep -vx "$$" | sort -u
}

remote_macos_holders() {
    remote_hold_dir=$1
    command -v lsof >/dev/null 2>&1 || return 2
    lsof -n -P -w -u "$(id -u)" -F pn 2>/dev/null | awk -v root="$remote_hold_dir/" '
        /^p/ { pid=substr($0,2) }
        /^n/ { path=substr($0,2); if (index(path "/", root)==1) print pid }
    ' | sort -u
}

remote_holders() {
    case "$(uname -s 2>/dev/null)" in
        Linux) remote_linux_holders "$1" ;;
        Darwin) remote_macos_holders "$1" ;;
        *) return 2 ;;
    esac
}

remote_is_live() {
    remote_live_dir=$1
    remote_marker=$remote_live_dir/moxi-work.marker
    remote_pid=$(remote_marker_value "$remote_marker" pid 2>/dev/null || true)
    remote_start=$(remote_marker_value "$remote_marker" started 2>/dev/null || true)
    if [ -n "$remote_pid" ] && [ -n "$remote_start" ] &&
            remote_pid_live "$remote_pid" "$remote_start"; then
        return 0
    fi
    remote_found=$(remote_holders "$remote_live_dir")
    remote_status=$?
    [ "$remote_status" -eq 2 ] && return 0
    [ -n "$remote_found" ]
}

remote_remove_tree() {
    remote_remove_dir=$1
    remote_marker=$remote_remove_dir/moxi-work.marker
    find "$remote_remove_dir" -mindepth 1 -maxdepth 1 ! -name moxi-work.marker \
        -exec rm -rf -- {} + || return 1
    rm -f -- "$remote_marker" || return 1
    rmdir -- "$remote_remove_dir"
}

remote_take() {
    remote_child=$1
    case "$remote_child" in
        *.moxi-sweep) remote_taken=$remote_child ;;
        *) remote_taken=$remote_child.moxi-sweep
           [ ! -e "$remote_taken" ] && [ ! -L "$remote_taken" ] || return 1
           mv -- "$remote_child" "$remote_taken" || return 1 ;;
    esac
    remote_remove_tree "$remote_taken"
}

remote_checksum() {
    cksum "$1" 2>/dev/null | awk '{print $1 ":" $2}'
}

# A line counts only whole: ended by its newline, three fields, and a time of digits not
# after now. A line cut short (a half-written file renamed into place) is dropped.
remote_seen_find() {
    remote_seen_file=$1
    remote_seen_name=$2
    remote_seen_sum=$3
    remote_seen_now=$4
    [ -f "$remote_seen_file" ] && [ ! -L "$remote_seen_file" ] || return 1
    remote_seen_whole=$(wc -l < "$remote_seen_file" | tr -d ' ')
    awk -F '\t' -v n="$remote_seen_name" -v s="$remote_seen_sum" -v now="$remote_seen_now" \
        -v whole="$remote_seen_whole" \
        'NR<=whole+0 && NF==3 && $1==n && $2==s && $3 ~ /^[0-9]+$/ &&
         $3+0 <= now+0 { print $3; exit }' "$remote_seen_file"
}

# One line on stdout per child the sweep met: `sweep`, what it did, `hand` or `-`, the
# name, separated by tabs. The start sweep of a run reports nothing.
remote_report() {
    if [ "$remote_reporting" = 1 ]; then
        printf 'sweep\t%s\t%s\t%s\n' "$1" "$2" "$3"
    fi
}

# The name a sweep writes its first-seen note through, its own: the shell's pid, which
# tells a later sweep whether the writer still runs, and a random part.
remote_seen_new_name() {
    printf 'moxi-sweep.seen.%s.%s.new\n' "$$" "$(remote_random)"
}

# A note another sweep left: one named by remote_seen_new_name is cleared once its writer
# has ended, one under an earlier version's shared name at once, a link without touching
# its target. A directory of either name is left.
remote_seen_leftover() {
    remote_left=$1
    [ -d "$remote_left" ] && [ ! -L "$remote_left" ] && return 0
    case "${remote_left##*/}" in
        moxi-sweep.seen.new) ;;
        *)
            remote_left_pid=${remote_left##*/moxi-sweep.seen.}
            remote_left_pid=${remote_left_pid%%.*}
            case "$remote_left_pid" in *[!0-9]*|'') return 0 ;; esac
            ! kill -0 "$remote_left_pid" 2>/dev/null || return 0 ;;
    esac
    rm -f -- "$remote_left" 2>/dev/null || true
}

# The sweep's first-seen note, its lines in $2, written through a name of its own and
# renamed into place as $1. A note that can't be written or renamed is said on stderr and
# leaves no file: it only keeps a folder longer.
remote_seen_write() {
    remote_seen_into=$1
    remote_seen_lines=$2
    remote_new=${remote_seen_into%/*}/$(remote_seen_new_name)
    if [ -e "$remote_new" ] || [ -L "$remote_new" ]; then
        printf 'moxi remote run: first-seen state was not written\n' >&2
        return 0
    fi
    if ! (set -C && printf '%s' "$remote_seen_lines" > "$remote_new") 2>/dev/null; then
        if [ -f "$remote_new" ] && [ ! -L "$remote_new" ]; then
            rm -f -- "$remote_new" 2>/dev/null || true
        fi
        printf 'moxi remote run: first-seen state was not written\n' >&2
        return 0
    fi
    if { [ -e "$remote_seen_into" ] || [ -L "$remote_seen_into" ]; } &&
            { [ ! -f "$remote_seen_into" ] || [ -L "$remote_seen_into" ]; }; then
        rm -f -- "$remote_new" 2>/dev/null || true
        return 0
    fi
    mv -f -- "$remote_new" "$remote_seen_into" 2>/dev/null && return 0
    rm -f -- "$remote_new" 2>/dev/null || true
    printf 'moxi remote run: first-seen state was not written\n' >&2
}

remote_sweep() {
    remote_sweep_dir=$(remote_guard "$1" 0) || return 125
    remote_age_hours=$2
    remote_dry=$3
    remote_uv_wanted=${4:-0}
    remote_reporting=${5:-1}
    remote_now=$(date -u +%s) || return 125
    remote_limit=$((remote_age_hours * 3600))
    remote_seen=$remote_sweep_dir/moxi-sweep.seen
    remote_seen_output=
    remote_tab=$(printf '\t')
    for remote_child in "$remote_sweep_dir"/* "$remote_sweep_dir"/.[!.]* \
            "$remote_sweep_dir"/..?*; do
        [ -e "$remote_child" ] || [ -L "$remote_child" ] || continue
        remote_name=${remote_child##*/}
        case "$remote_name" in
            moxi-sweep.seen) continue ;;
            moxi-sweep.seen.new|moxi-sweep.seen.*.new)
                [ "$remote_dry" = 1 ] || remote_seen_leftover "$remote_child"
                continue ;;
        esac
        if [ -L "$remote_child" ]; then
            remote_report link - "$remote_name"
            continue
        fi
        [ -d "$remote_child" ] || continue
        remote_marker=$remote_child/moxi-work.marker
        if ! remote_is_marker "$remote_marker"; then
            remote_kind=unmarked
            case "$remote_name" in
                *.moxi-sweep)
                    if [ "$remote_dry" = 1 ]; then
                        [ -n "$(ls -A -- "$remote_child" 2>/dev/null)" ] ||
                            remote_kind=would-remove
                    elif rmdir -- "$remote_child" 2>/dev/null; then
                        remote_kind=removed
                    fi ;;
            esac
            remote_report "$remote_kind" - "$remote_name"
            continue
        fi
        remote_by=-
        [ "$(remote_marker_value "$remote_marker" by 2>/dev/null)" = hand ] && remote_by=hand
        remote_sum=$(remote_checksum "$remote_marker") || continue
        remote_made=$(remote_marker_value "$remote_marker" made 2>/dev/null || true)
        remote_then=$(remote_epoch "$remote_made" 2>/dev/null || true)
        remote_unreadable=0
        remote_first=0
        if [ -z "$remote_then" ] || [ "$remote_then" -gt $((remote_now + 600)) ]; then
            remote_unreadable=1
            remote_then=$(remote_seen_find "$remote_seen" "$remote_name" "$remote_sum" \
                "$remote_now" || true)
            if [ -z "$remote_then" ]; then
                remote_then=$remote_now
                remote_first=1
            fi
        fi
        remote_old=0
        [ $((remote_now - remote_then)) -ge "$remote_limit" ] && remote_old=1
        case "$remote_name" in *.moxi-sweep) remote_old=1 ;; esac
        if [ "$remote_old" -eq 0 ]; then
            if [ "$remote_first" -eq 1 ]; then
                remote_report first-seen "$remote_by" "$remote_name"
            else
                remote_report young "$remote_by" "$remote_name"
            fi
        elif remote_is_live "$remote_child"; then
            remote_report live "$remote_by" "$remote_name"
        elif [ "$remote_dry" = 1 ]; then
            remote_report would-remove "$remote_by" "$remote_name"
        elif remote_take "$remote_child"; then
            remote_report removed "$remote_by" "$remote_name"
        else
            remote_report failed "$remote_by" "$remote_name"
        fi
        if [ "$remote_unreadable" -eq 1 ] && [ -d "$remote_child" ]; then
            remote_seen_output="${remote_seen_output}${remote_name}${remote_tab}${remote_sum}${remote_tab}${remote_then}
"
        fi
    done
    [ "$remote_dry" = 1 ] || remote_seen_write "$remote_seen" "$remote_seen_output"
    [ "$remote_uv_wanted" != 1 ] || remote_uv_clear "$remote_sweep_dir" "$remote_dry"
}

# One line on stdout for what the sweep did with uv's cache: `uv`, what it did, a detail,
# separated by tabs.
remote_uv_report() {
    printf 'uv\t%s\t%s\n' "$1" "$2"
}

remote_uv_find() {
    if remote_uv_path=$(command -v uv 2>/dev/null) && [ -n "$remote_uv_path" ]; then
        printf '%s\n' "$remote_uv_path"
    elif [ -f "$HOME/.local/bin/uv" ] && [ -x "$HOME/.local/bin/uv" ]; then
        printf '%s\n' "$HOME/.local/bin/uv"
    else
        return 1
    fi
}

# The marked folders in $1 a run may still use, one name a line: one whose marker names
# no process, names one that still runs, or one a process holds.
remote_runs_live() {
    for remote_child in "$1"/* "$1"/.[!.]* "$1"/..?*; do
        [ -d "$remote_child" ] && [ ! -L "$remote_child" ] || continue
        remote_is_marker "$remote_child/moxi-work.marker" || continue
        remote_run_pid=$(remote_marker_value "$remote_child/moxi-work.marker" pid \
            2>/dev/null || true)
        if [ -z "$remote_run_pid" ] || remote_is_live "$remote_child"; then
            printf '%s\n' "${remote_child##*/}"
        fi
    done
}

# uv run with a short wait for its cache lock, so a cache another uv uses fails at once.
remote_uv_call() {
    UV_LOCK_TIMEOUT=5 "$remote_uv" "$@" 2>&1
}

remote_uv_in_use() {
    case "$1" in *'Timeout ('*|*'in-use'*) return 0 ;; esac
    return 1
}

# What runs leave in uv's cache: each editable build under sdists-v*/editable of the
# folder `uv cache dir` names, then what `uv cache prune` finds unused. Nothing else in
# the cache is touched by hand, no link is followed, and nothing is done while a run's
# folder in $1 is live or another uv holds the cache. Builds that appear after the list
# is read are left.
remote_uv_clear() {
    remote_uv_work=$1
    remote_uv_dry=$2
    remote_uv=$(remote_uv_find) || { remote_uv_report no-uv -; return 0; }
    remote_uv_cache=$(UV_LOCK_TIMEOUT=5 "$remote_uv" cache dir 2>/dev/null) || {
        remote_uv_report other -; return 0; }
    case "$remote_uv_cache" in /*) ;; *) remote_uv_report other -; return 0 ;; esac
    if [ -L "$remote_uv_cache" ]; then
        remote_uv_report link "$remote_uv_cache"; return 0
    fi
    remote_uv_real=$(remote_real_dir "$remote_uv_cache") || {
        remote_uv_report other "$remote_uv_cache"; return 0; }
    remote_uv_entries=
    remote_uv_count=0
    remote_uv_made=0
    for remote_uv_sdists in "$remote_uv_real"/sdists-v*; do
        [ -d "$remote_uv_sdists" ] && [ ! -L "$remote_uv_sdists" ] || continue
        case "${remote_uv_sdists##*/}" in sdists-v*[!0-9]*) continue ;; esac
        remote_uv_editable=$remote_uv_sdists/editable
        [ -d "$remote_uv_editable" ] && [ ! -L "$remote_uv_editable" ] || continue
        remote_uv_made=1
        for remote_uv_entry in "$remote_uv_editable"/*; do
            [ -d "$remote_uv_entry" ] && [ ! -L "$remote_uv_entry" ] || continue
            case "${remote_uv_entry##*/}" in *[!A-Za-z0-9_-]*) continue ;; esac
            # The list holds names checked to have no space and no pattern character.
            remote_uv_entries="$remote_uv_entries ${remote_uv_sdists##*/}/editable/${remote_uv_entry##*/}"
            remote_uv_count=$((remote_uv_count + 1))
        done
    done
    [ "$remote_uv_made" = 1 ] || { remote_uv_report other "$remote_uv_cache"; return 0; }
    remote_uv_live=$(remote_runs_live "$remote_uv_work" | tr '\n' ' ')
    if [ -n "$remote_uv_live" ]; then
        remote_uv_report live "${remote_uv_live% }"; return 0
    fi
    if [ "$remote_uv_dry" = 1 ]; then
        remote_uv_report would-clear "$remote_uv_count"; return 0
    fi
    # A clean of no package takes the cache's lock and changes nothing: it fails while
    # another uv uses the cache.
    if ! remote_uv_said=$(remote_uv_call cache clean moxi-remote-lock-probe); then
        if remote_uv_in_use "$remote_uv_said"; then
            remote_uv_report in-use 0
        else
            remote_uv_report failed "$(printf '%s\n' "$remote_uv_said" | tail -n 1)"
        fi
        return 0
    fi
    remote_uv_before=$(remote_free_bytes "$remote_uv_real" || true)
    remote_uv_removed=0
    for remote_uv_name in $remote_uv_entries; do
        remote_uv_entry=$remote_uv_real/$remote_uv_name
        [ -d "$remote_uv_entry" ] && [ ! -L "$remote_uv_entry" ] || continue
        rm -rf -- "$remote_uv_entry" 2>/dev/null || true
        [ -e "$remote_uv_entry" ] || remote_uv_removed=$((remote_uv_removed + 1))
    done
    if ! remote_uv_said=$(remote_uv_call cache prune); then
        if remote_uv_in_use "$remote_uv_said"; then
            remote_uv_report in-use "$remote_uv_removed"
        else
            remote_uv_report failed "$(printf '%s\n' "$remote_uv_said" | tail -n 1)"
        fi
        return 0
    fi
    remote_uv_after=$(remote_free_bytes "$remote_uv_real" || true)
    remote_uv_freed=-
    if [ -n "$remote_uv_before" ] && [ -n "$remote_uv_after" ]; then
        remote_uv_freed=$((remote_uv_after - remote_uv_before))
        [ "$remote_uv_freed" -ge 0 ] || remote_uv_freed=0
    fi
    remote_uv_report cleared "$remote_uv_removed $remote_uv_freed"
}

remote_random() {
    remote_hex=$(od -An -N4 -tx1 /dev/urandom 2>/dev/null | tr -d ' \n')
    [ ${#remote_hex} -eq 8 ] || remote_hex=$(printf '%08x' $$)
    printf '%s\n' "$remote_hex"
}

remote_tick() {
    sleep 1
}

remote_size_of() {
    remote_bytes=$(wc -c < "$1" 2>/dev/null | tr -d ' ')
    printf '%s\n' "${remote_bytes:-0}"
}

remote_extract() {
    # tar lists each entry it extracts into a file; while tar runs, a progress line goes
    # to stderr each tick the list grows and at least every 5 ticks while it doesn't (one
    # large entry), and the list is shown if tar fails.
    remote_list=$1.list
    tar -xvf "$1" -C "$2" > "$remote_list" 2>&1 &
    remote_extractor=$!
    remote_seen_lines=0
    remote_quiet_ticks=0
    while kill -0 "$remote_extractor" 2>/dev/null; do
        remote_lines=$(wc -l < "$remote_list" 2>/dev/null | tr -d ' ')
        if [ "${remote_lines:-0}" != "$remote_seen_lines" ] ||
                [ "$remote_quiet_ticks" -ge 5 ]; then
            remote_seen_lines=${remote_lines:-0}
            remote_quiet_ticks=0
            printf 'moxi-remote-progress\n' >&2
        fi
        remote_tick
        remote_quiet_ticks=$((remote_quiet_ticks + 1))
    done
    if wait "$remote_extractor"; then
        rm -f -- "$remote_list"
        return 0
    fi
    tail -n 20 "$remote_list" >&2
    rm -f -- "$remote_list"
    return 1
}

# The bytes free to this account on the disk that holds $1, from df's POSIX form; it
# fails when df gives no such number. The field before the first `N%` field is the free
# one, so a file system or mount name with spaces in it doesn't move it.
remote_free_bytes() {
    remote_free_kib=$(df -Pk -- "$1" 2>/dev/null | awk '
        NR == 2 { for (i = 2; i <= NF; i++) if ($i ~ /^[0-9]+%$/) { print $(i - 1); exit } }')
    case "$remote_free_kib" in *[!0-9]*|'') return 1 ;; esac
    printf '%s\n' $((remote_free_kib * 1024))
}

# The run stops when the work directory's disk has less free than the archive and its
# unpacked tree, both there at once, and $2 more. A disk whose free space can't be read
# passes, and a $2 of 0 reads nothing.
remote_room() {
    remote_room_dir=$1
    remote_room_floor=$2
    [ "$remote_room_floor" -gt 0 ] || return 0
    remote_free=$(remote_free_bytes "$remote_room_dir") || return 0
    remote_needed=$((remote_tar_bytes * 2 + remote_room_floor))
    [ "$remote_free" -ge "$remote_needed" ] ||
        remote_fail "too little free space: free=$remote_free needed=$remote_needed"
}

remote_prepare() {
    remote_work_raw=$1
    remote_job=$2
    remote_run_name=$3
    remote_from=$4
    remote_age=$5
    remote_tar_bytes=$6
    remote_silence=$7
    remote_min_free=$8
    case "$remote_run_name" in
        r????????) case "${remote_run_name#r}" in
            *[!0123456789abcdef]*) remote_fail "invalid run directory name"; return ;;
        esac ;;
        *) remote_fail "invalid run directory name"; return ;;
    esac
    remote_work=$(remote_guard "$remote_work_raw" 1) || return 125
    remote_sweep "$remote_work" "$remote_age" 0 0 0 || return
    remote_room "$remote_work" "$remote_min_free" || return 125
    remote_run_dir=$remote_work/$remote_run_name
    (umask 077 && mkdir -- "$remote_run_dir") || {
        remote_fail "work directory exists: $remote_run_dir"; return; }
    remote_marker=$remote_run_dir/moxi-work.marker
    remote_ok=0
    trap 'if [ "$remote_ok" != 1 ]; then remote_remove_tree "$remote_run_dir" >/dev/null 2>&1 || true; fi' 0
    trap 'exit 125' 1 2 15
    {
        printf 'tool=moxi remote run\n'
        printf 'job=%s\n' "$remote_job"
        printf 'from=%s\n' "$remote_from"
        printf 'made=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    } > "$remote_marker" || return 125
    mkdir -- "$remote_run_dir/tree" "$remote_run_dir/tmp" || return 125
    if [ "$remote_tar_bytes" -gt 0 ]; then
        remote_tar=$remote_run_dir/tree.tar
        # An asynchronous list's stdin is /dev/null unless it is redirected, so the
        # receiver reads this shell's stdin through descriptor 3.
        exec 3<&0
        cat <&3 > "$remote_tar" &
        remote_receiver=$!
        exec 3<&-
        remote_seen_size=0
        remote_seen_at=$(date -u +%s)
        remote_stalled=0
        while kill -0 "$remote_receiver" 2>/dev/null; do
            remote_size=$(remote_size_of "$remote_tar")
            [ "$remote_size" -lt "$remote_tar_bytes" ] || break
            remote_now=$(date -u +%s)
            if [ "$remote_size" != "$remote_seen_size" ]; then
                remote_seen_size=$remote_size
                remote_seen_at=$remote_now
            elif [ $((remote_now - remote_seen_at)) -ge "$remote_silence" ]; then
                remote_stalled=1
                break
            fi
            remote_tick
        done
        kill -TERM "$remote_receiver" 2>/dev/null || true
        wait "$remote_receiver" 2>/dev/null || true
        [ "$remote_stalled" -eq 0 ] || {
            remote_fail "the shipped tree stalled for $remote_silence seconds"; return; }
        [ "$(remote_size_of "$remote_tar")" = "$remote_tar_bytes" ] || {
            remote_fail "the shipped tree ended early"; return; }
        remote_extract "$remote_tar" "$remote_run_dir/tree" || return 125
        rm -f -- "$remote_tar" || return 125
    fi
    remote_ok=1
    trap - 0 1 2 15
    printf '%s\n' "$remote_run_dir"
}

remote_descendants() {
    remote_roots=" $* "
    remote_all=
    remote_changed=1
    while [ "$remote_changed" -eq 1 ]; do
        remote_changed=0
        while read -r remote_pid remote_ppid; do
            case "$remote_roots$remote_all" in
                *" $remote_ppid "*)
                    case " $remote_all " in *" $remote_pid "*) ;; *)
                        remote_all="$remote_all $remote_pid"; remote_changed=1 ;;
                    esac ;;
            esac
        done <<EOF
$(ps -A -o pid= -o ppid= 2>/dev/null)
EOF
    done
    printf '%s\n' "$remote_all"
}

remote_tagged() {
    [ "$(uname -s 2>/dev/null)" = Linux ] || return 0
    remote_tag=$1
    grep -a -l -F "MOXI_WORK_RUN=$remote_tag" /proc/[0-9]*/environ 2>/dev/null |
        sed -n 's#^/proc/\([0-9][0-9]*\)/environ$#\1#p'
}

remote_end_processes() {
    remote_end_dir=$1
    remote_root_pid=$2
    remote_pids=
    if [ -n "$remote_root_pid" ]; then
        remote_pids="$remote_root_pid $(remote_descendants "$remote_root_pid")"
    fi
    remote_pids="$remote_pids $(remote_holders "$remote_end_dir" 2>/dev/null || true)"
    remote_pids="$remote_pids $(remote_tagged "${remote_end_dir##*/}")"
    remote_unique=$(printf '%s\n' $remote_pids 2>/dev/null | sort -u)
    remote_any=0
    for remote_pid in $remote_unique; do
        if [ "$remote_pid" != "$$" ] && kill -TERM "$remote_pid" 2>/dev/null; then
            remote_any=1
        fi
    done
    [ "$remote_any" -eq 1 ] || return 0
    sleep 5
    for remote_pid in $remote_unique; do
        [ "$remote_pid" = "$$" ] || kill -KILL "$remote_pid" 2>/dev/null || true
    done
}

remote_first_line() {
    sed -n '1p' "$1" 2>/dev/null || true
}

remote_run() {
    remote_work_raw=$1; remote_run_dir=$2; remote_cwd=$3; remote_timeout=$4
    remote_silence=$5; remote_system_temp=$6; remote_mode=$7; remote_line=$8
    remote_env_count=$9; remote_arg_count=${10}
    shift 10
    remote_work=$(remote_guard "$remote_work_raw" 0) || return 125
    case "$remote_run_dir/" in "$remote_work/"*) ;; *) remote_fail "run is outside work_dir"; return ;; esac
    [ -d "$remote_run_dir" ] && [ ! -L "$remote_run_dir" ] &&
        remote_is_marker "$remote_run_dir/moxi-work.marker" || {
        remote_fail "run directory is not marked"; return; }
    remote_tree=$remote_run_dir/tree
    remote_here=$(remote_real_dir "$remote_tree/$remote_cwd") || {
        remote_fail "command directory does not exist"; return; }
    remote_inside "$remote_here" "$remote_tree" || {
        remote_fail "command directory leaves the shipped tree"; return; }
    remote_i=0
    while [ "$remote_i" -lt "$remote_env_count" ]; do
        eval "remote_env_$remote_i=\$1"
        shift
        remote_i=$((remote_i + 1))
    done
    [ "$#" -eq "$remote_arg_count" ] || { remote_fail "command argument count differs"; return; }
    remote_i=$remote_env_count
    while [ "$remote_i" -gt 0 ]; do
        remote_i=$((remote_i - 1))
        eval "remote_value=\$remote_env_$remote_i"
        set -- "$remote_value" "$@"
    done
    set -- "MOXI_WORK_RUN=${remote_run_dir##*/}" "$@"
    if [ "$remote_system_temp" != 1 ]; then
        set -- "TMPDIR=$remote_run_dir/tmp" \
               "PYTEST_DEBUG_TEMPROOT=$remote_run_dir/tmp" "$@"
    fi
    remote_gate=$remote_run_dir/tmp/.remote-heartbeats
    remote_reason_file=$remote_run_dir/tmp/.remote-reason
    remote_done_file=$remote_run_dir/tmp/.remote-done
    remote_pid_file=$remote_run_dir/tmp/.remote-pid
    remote_ended_file=$remote_run_dir/tmp/.remote-ended
    : > "$remote_gate"
    remote_interrupted=0
    trap 'remote_interrupted=1' 1 2 15
    # The lifeline. Nothing here waits on a signal: the reader and the timer only write
    # the reason file, and the watcher below polls it, so a shell whose read a trapped
    # signal doesn't break (bash 3.2) still ends the run.
    exec 3<&0
    (
        while IFS= read -r remote_heartbeat <&3; do
            printf . >> "$remote_gate"
        done
        [ -s "$remote_reason_file" ] || printf 'lost\n' > "$remote_reason_file"
    ) &
    remote_reader=$!
    exec 3<&-
    (
        sleep "$remote_timeout"
        [ -s "$remote_reason_file" ] || printf 'timeout\n' > "$remote_reason_file"
    ) &
    remote_timer=$!
    # The watcher. Once the command has written its pid, it polls the reason file and the
    # heartbeats until this shell writes the done file, and on a reason it writes the
    # ended file and ends the command's processes.
    (
        while [ ! -s "$remote_pid_file" ] && [ ! -s "$remote_done_file" ]; do
            remote_tick
        done
        remote_command_pid=$(remote_first_line "$remote_pid_file")
        remote_seen_size=0
        remote_seen_at=$(date -u +%s)
        remote_reason=
        while [ ! -s "$remote_done_file" ]; do
            remote_reason=$(remote_first_line "$remote_reason_file")
            [ -z "$remote_reason" ] || break
            remote_size=$(remote_size_of "$remote_gate")
            remote_now=$(date -u +%s)
            if [ "$remote_size" != "$remote_seen_size" ]; then
                remote_seen_size=$remote_size
                remote_seen_at=$remote_now
            elif [ $((remote_now - remote_seen_at)) -ge "$remote_silence" ]; then
                printf 'lost\n' > "$remote_reason_file"
                remote_reason=lost
                break
            fi
            remote_tick
        done
        [ -n "$remote_reason" ] || exit 0
        printf '%s\n' "$remote_reason" > "$remote_ended_file"
        remote_end_processes "$remote_run_dir" "$remote_command_pid"
    ) </dev/null &
    remote_watcher=$!
    # The command runs in the foreground, so it starts with SIGINT and SIGQUIT as this
    # shell has them. An asynchronous list would start it with both ignored, and dash and
    # bash 3.2 keep them ignored there whatever a trap inside it says. The subshell writes
    # its own pid, which a child shell reads as its parent's, first.
    (
        sh -c 'printf "%s\n" "$PPID"' > "$remote_pid_file" || exit 125
        remote_command_pid=$(remote_first_line "$remote_pid_file")
        printf 'pid=%s\nstarted=%s\n' "$remote_command_pid" \
            "$(remote_started "$remote_command_pid")" >> "$remote_run_dir/moxi-work.marker"
        cd "$remote_here" || exit 125
        if [ "$remote_mode" = line ]; then
            env "$@" sh -c "$remote_line" </dev/null
        else
            env "$@" </dev/null
        fi
    ) </dev/null
    remote_code=$?
    printf '%s\n' "$remote_code" > "$remote_done_file"
    wait "$remote_watcher" 2>/dev/null
    remote_reason=$(remote_first_line "$remote_ended_file")
    remote_command_pid=$(remote_first_line "$remote_pid_file")
    trap - 1 2 15
    remote_monitors="$remote_reader $remote_timer $remote_watcher \
$(remote_descendants "$remote_reader" "$remote_timer" "$remote_watcher")"
    for remote_monitor in $remote_monitors; do
        kill -TERM "$remote_monitor" 2>/dev/null || true
    done
    wait "$remote_reader" "$remote_timer" "$remote_watcher" 2>/dev/null || true
    remote_end_processes "$remote_run_dir" "$remote_command_pid"
    remote_take "$remote_run_dir" || true
    case "$remote_reason" in timeout) return 124 ;; lost) return 255 ;; esac
    [ "$remote_interrupted" -eq 0 ] || return 255
    return "$remote_code"
}

remote_remove() {
    remote_work=$(remote_guard "$1" 0) || return 125
    remote_run_dir=$2
    case "$remote_run_dir/" in "$remote_work/"*) ;; *) remote_fail "run is outside work_dir"; return ;; esac
    if [ ! -e "$remote_run_dir" ]; then
        if [ -d "$remote_run_dir.moxi-sweep" ] && [ ! -L "$remote_run_dir.moxi-sweep" ]; then
            remote_run_dir=$remote_run_dir.moxi-sweep
            if [ ! -e "$remote_run_dir/moxi-work.marker" ]; then
                rmdir -- "$remote_run_dir" 2>/dev/null ||
                    remote_fail "half-removed folder is not empty and has no marker"
                return
            fi
        else
            return 0
        fi
    fi
    [ -d "$remote_run_dir" ] && [ ! -L "$remote_run_dir" ] &&
        remote_is_marker "$remote_run_dir/moxi-work.marker" || {
        remote_fail "run directory is not marked"; return; }
    # The marker's pid is ended only while it still runs the process the run started.
    remote_root=$(remote_marker_value "$remote_run_dir/moxi-work.marker" pid 2>/dev/null || true)
    remote_root_start=$(remote_marker_value "$remote_run_dir/moxi-work.marker" started \
        2>/dev/null || true)
    if [ -z "$remote_root" ] || [ -z "$remote_root_start" ] ||
            ! remote_pid_live "$remote_root" "$remote_root_start"; then
        remote_root=
    fi
    remote_end_processes "$remote_run_dir" "$remote_root"
    remote_take "$remote_run_dir" || remote_fail "folder is still in use or could not be removed"
}
