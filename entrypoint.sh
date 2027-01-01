#!/bin/bash
set -e

# ── Helpers ───────────────────────────────────────────────────────────────────
log()     { echo "  ▸ $*"; }
warn()    { >&2 echo "  ⚠ $*"; }
section() {
    local title="  ── $* "
    local pad=$(( 71 - ${#title} ))
    printf '\n%s' "$title"
    [ "$pad" -gt 0 ] && printf '─%.0s' $(seq 1 "$pad")
    printf '\n\n'
}
# Whether something listens on this port of 127.0.0.1. Read from the kernel's own list, so
# nothing connects: the services would log a connection that says nothing as an error.
listening() { grep -q "0100007F:$(printf '%04X' "$1") 00000000:0000 0A" /proc/net/tcp 2>/dev/null; }
# Wait for that, for at most this many seconds.
wait_for_port() {
    local until=$((SECONDS + $2))
    until listening "$1"; do
        [ "$SECONDS" -ge "$until" ] && return 1
        sleep 0.1
    done
}

# ── Banner ────────────────────────────────────────────────────────────────────
if [ "${FIRESHARE_LITE}" != "true" ]; then
    echo ""
    echo "  ███████╗██╗██████╗ ███████╗███████╗██╗  ██╗ █████╗ ██████╗ ███████╗"
    echo "  ██╔════╝██║██╔══██╗██╔════╝██╔════╝██║  ██║██╔══██╗██╔══██╗██╔════╝"
    echo "  █████╗  ██║██████╔╝█████╗  ███████╗███████║███████║██████╔╝█████╗  "
    echo "  ██╔══╝  ██║██╔══██╗██╔══╝  ╚════██║██╔══██║██╔══██║██╔══██╗██╔══╝  "
    echo "  ██║     ██║██║  ██║███████╗███████║██║  ██║██║  ██║██║  ██║███████╗"
    echo "  ╚═╝     ╚═╝╚═╝  ╚═╝╚══════╝╚══════╝╚═╝  ╚═╝╚═╝  ╚═╝╚═╝  ╚═╝╚══════╝"
    echo "  ─────────────────────────────────────────────────────────────────────"
    echo ""
fi

# ── User / permissions ────────────────────────────────────────────────────────
PUID=${PUID:-1000}
PGID=${PGID:-1000}

useradd appuser 2>/dev/null || true
groupmod -o -g "$PGID" appuser
usermod  -o -u "$PUID" appuser

chown_fail=0
if ! chown -R appuser:appuser "$DATA_DIRECTORY" 2>/dev/null; then
    warn "Could not chown data directory ($DATA_DIRECTORY) to $PUID:$PGID"
    warn "Files created by Fireshare may not have the expected ownership"
    warn "Ensure the container has permissions to access this directory"
    chown_fail=1
fi
if ! chown -R appuser:appuser "$PROCESSED_DIRECTORY" 2>/dev/null; then
    warn "Could not chown processed directory ($PROCESSED_DIRECTORY) to $PUID:$PGID"
    warn "Files created by Fireshare may not have the expected ownership"
    warn "Ensure the container has permissions to access this directory"
    chown_fail=1
fi
[ $chown_fail -eq 1 ] && warn "One or more chown operations failed — continuing startup"

log "UID=$(id -u appuser)  GID=$(id -g appuser)"

# ── Mount validation ──────────────────────────────────────────────────────────
missing_mounts=0
for mount_path in "$DATA_DIRECTORY" "$VIDEO_DIRECTORY" "$PROCESSED_DIRECTORY"; do
    if [ -n "$mount_path" ] && ! mountpoint -q "$mount_path" 2>/dev/null; then
        warn "Required volume not mounted at $mount_path"
        missing_mounts=1
    fi
done
if [ "$missing_mounts" -eq 1 ]; then
    warn "Fireshare cannot start without /data, /videos, and /processed mounted. Exiting."
    exit 1
fi
if [ -n "$IMAGE_DIRECTORY" ] && ! mountpoint -q "$IMAGE_DIRECTORY" 2>/dev/null; then
    printf "  \033[33m▸ No volume mounted at %s — uploaded images will not persist\033[0m\n" "$IMAGE_DIRECTORY"
fi

# ── Media directory access ────────────────────────────────────────────────────
# /videos and /images hold the user's own library, so unlike /data and
# /processed they are never chowned recursively. A fresh Docker named volume,
# or a host path Docker created because it did not exist yet, starts out empty
# and owned by root, which leaves appuser unable to write uploads into it.
# Taking ownership of an empty top-level directory touches nothing of the
# user's; anything else is reported here so the cause shows up in the log
# rather than only as a failed upload.
for media_dir in "$VIDEO_DIRECTORY" "$IMAGE_DIRECTORY"; do
    { [ -n "$media_dir" ] && [ -d "$media_dir" ]; } || continue
    gosu appuser test -w "$media_dir" && continue
    # Only a directory that lists successfully and comes back empty counts as
    # empty; one root cannot even read is left alone. chown alone is not proof
    # either: a mode without owner write, or a filesystem that ignores chown
    # (some CIFS and FUSE mounts), still leaves it unwritable, so check again.
    if listing=$(ls -A "$media_dir" 2>/dev/null) && [ -z "$listing" ] \
        && chown appuser:appuser "$media_dir" 2>/dev/null \
        && gosu appuser test -w "$media_dir"; then
        log "Took ownership of empty $media_dir for UID=$PUID GID=$PGID"
        continue
    fi
    warn "$media_dir is not writable by UID=$PUID GID=$PGID — uploads into it will fail"
    warn "Set PUID/PGID to the owner of the mounted directory, or change its permissions on the host"
done

# ── Cleanup ───────────────────────────────────────────────────────────────────
rm -f "$DATA_DIRECTORY"/*.lock 2>/dev/null || true
rm -f "$DATA_DIRECTORY/jobs.sqlite" 2>/dev/null || true

# ── Analytics injection ───────────────────────────────────────────────────────
if [ -n "$ANALYTICS_TRACKING_SCRIPT" ]; then
    section "Analytics"
    log "Injecting tracking script into index.html"
    python3 - "$ANALYTICS_TRACKING_SCRIPT" <<'EOF'
import sys, re
script = sys.argv[1].strip()
if not script.startswith('<'):
    script = '<' + script
script = re.sub(r'/?script>?$', '', script, flags=re.IGNORECASE).rstrip('/')
script = script.rstrip() + '></script>'
path = '/app/build/index.html'
with open(path, 'r') as f:
    content = f.read()
content = content.replace('</head>', script + '</head>', 1)
with open(path, 'w') as f:
    f.write(content)
EOF
    log "Analytics script injected"
fi

# ── Nginx ─────────────────────────────────────────────────────────────────────
section "Nginx"
FIRESHARE_PORT=${FIRESHARE_PORT:-80}
NGINX_WORKER_PROCESSES=${NGINX_WORKER_PROCESSES:-2}
if ! [[ "$NGINX_WORKER_PROCESSES" =~ ^([1-9][0-9]*|auto)$ ]]; then
    warn "NGINX_WORKER_PROCESSES=$NGINX_WORKER_PROCESSES is not a positive number or auto — using 2"
    NGINX_WORKER_PROCESSES=2
fi
# The certificates nginx trusts when it fetches a collection's file from the S3
# bucket: the system's, or AWS_CA_BUNDLE's, which boto3 trusts for the same
# bucket. nginx won't start with a file it can't read, so a bad one is skipped.
S3_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt
if [ -n "$AWS_CA_BUNDLE" ]; then
    if [ -r "$AWS_CA_BUNDLE" ]; then
        S3_CA_BUNDLE=$AWS_CA_BUNDLE
    else
        warn "AWS_CA_BUNDLE=$AWS_CA_BUNDLE can't be read — nginx uses the system certificates for the bucket"
    fi
fi
log "Configuring nginx to listen on port ${FIRESHARE_PORT} with ${NGINX_WORKER_PROCESSES} worker process(es)"
sed -e "s/__FIRESHARE_PORT__/${FIRESHARE_PORT}/" \
    -e "s/__NGINX_WORKER_PROCESSES__/${NGINX_WORKER_PROCESSES}/" \
    -e "s|__S3_CA_BUNDLE__|${S3_CA_BUNDLE}|" \
    /etc/nginx/nginx.conf.template > /etc/nginx/nginx.conf
# nginx logs what each quick share sends here, and the app reads and empties it.
touch /var/log/nginx/quick-share.log && chown appuser:appuser /var/log/nginx/quick-share.log
# Only checked here: a configuration nginx can't run with stops the container now. It is
# started at the end, once there is something behind it to pass requests to.
nginx -t -q

# ── Environment ───────────────────────────────────────────────────────────────
export PATH=/opt/python3.14/bin:/usr/local/bin:$PATH
export LD_LIBRARY_PATH=/usr/local/nvidia/lib:/usr/local/nvidia/lib64:/usr/local/lib:/usr/local/cuda/lib64:${LD_LIBRARY_PATH}

# Both placeholders shipped filled in — one in docker-compose.yml, one in the
# README's compose example — so an instance that never edited the line signs its
# login cookies with a key published in the repo. Either counts as unset.
case "$SECRET_KEY" in
    replace_this_with_some_random_string|replace_with_random_string_can_be_anything)
        warn "SECRET_KEY is still an example value from the Fireshare docs — ignoring it and using a generated key instead."
        warn "Remove that line from your compose file; a key is generated and kept in /data automatically."
        SECRET_KEY=""
        ;;
esac

# Kept in the data directory rather than regenerated per boot, so a restart does
# not sign every existing session out.
SECRET_KEY_FILE="$DATA_DIRECTORY/.secret_key"
if [ -z "$SECRET_KEY" ]; then
    if [ -s "$SECRET_KEY_FILE" ]; then
        SECRET_KEY=$(cat "$SECRET_KEY_FILE")
        log "Loaded persisted SECRET_KEY from $SECRET_KEY_FILE"
    else
        SECRET_KEY=$(python3 -c "import secrets; print(secrets.token_hex(32))")
        if (umask 077 && printf '%s' "$SECRET_KEY" > "$SECRET_KEY_FILE") 2>/dev/null; then
            chown appuser:appuser "$SECRET_KEY_FILE" 2>/dev/null || true
            log "SECRET_KEY not set — generated one and saved it to $SECRET_KEY_FILE"
        else
            warn "SECRET_KEY not set and $SECRET_KEY_FILE is not writable — using an ephemeral key; sessions will not survive a restart."
        fi
    fi
fi
export SECRET_KEY

# ── Database ──────────────────────────────────────────────────────────────────
section "Database"
log "Running migrations"
gosu appuser env PATH="$PATH" LD_LIBRARY_PATH="$LD_LIBRARY_PATH" flask db upgrade
log "Migrations complete"

# ── Game assets ───────────────────────────────────────────────────────────────
# Looked for here first, since starting Python to find nothing to do takes seconds. What
# counts is what migrate-game-assets changes: an image that isn't webp, and a directory
# nginx can't read.
if [ -n "$(find "$DATA_DIRECTORY/game_assets" -mindepth 1 -maxdepth 2 \
        \( -type d ! -perm -005 -o -type f -regex '.*/\(hero_[12]\|logo_1\|icon_1\)\.\(png\|jpg\|jpeg\)' \) \
        -print -quit 2>/dev/null)" ]; then
    section "Game Assets"
    log "Running asset migration"
    gosu appuser env PATH="$PATH" LD_LIBRARY_PATH="$LD_LIBRARY_PATH" fireshare migrate-game-assets
    log "Asset migration complete"
fi

# ── Boomerang previews (first boot only) ──────────────────────────────────────
BOOMERANG_FLAG="$DATA_DIRECTORY/.boomerangs_generated"
if [ ! -f "$BOOMERANG_FLAG" ]; then
    section "First Boot"
    log "Generating boomerang previews"
    gosu appuser env PATH="$PATH" LD_LIBRARY_PATH="$LD_LIBRARY_PATH" python -m fireshare.cli create-boomerang-posters || true
    touch "$BOOMERANG_FLAG"
    log "Boomerang generation complete"
fi

# ── Live streaming ────────────────────────────────────────────────────
# MediaMTX takes RTMP from OBS on :1935 and serves Low-Latency HLS to nginx on
# loopback. It asks gunicorn whether each publish/read is allowed, so it can start
# first: a stream that arrives before gunicorn is up is refused and OBS retries.
# The live service follows the stream, keeps each broadcast as a VOD under
# $PROCESSED_DIRECTORY/streams (outside the video folders, so scans never see it)
# and serves the chat on 127.0.0.1:5005, behind nginx's /_chat/.
# On unless ENABLE_LIVE_STREAMING turns it off. The same values Flask takes
# (live_streaming.enabled): false, 0, no or off, any case.
SERVICE_PORTS=""  # what nginx also waits for, below
LIVE_FLAG=$(printf '%s' "${ENABLE_LIVE_STREAMING:-}" | tr '[:upper:]' '[:lower:]' | tr -d '[:space:]')
if [ "$LIVE_FLAG" = "false" ] || [ "$LIVE_FLAG" = "0" ] || [ "$LIVE_FLAG" = "no" ] || [ "$LIVE_FLAG" = "off" ]; then
    log "Live streaming is off (ENABLE_LIVE_STREAMING)"
else
    section "Live Streaming"
    gosu appuser mkdir -p "$PROCESSED_DIRECTORY/streams/rec" "$PROCESSED_DIRECTORY/streams/vods"
    export MTX_PATHDEFAULTS_RECORDPATH="$PROCESSED_DIRECTORY/streams/rec/%path/%Y-%m-%d_%H-%M-%S-%f%z"
    # ENABLE_LIVE_VODS=false: no stream is ever kept, so none is recorded either,
    # and a long stream can't fill the disk. The same values Flask takes
    # (live_streaming.vods_allowed): false, 0, no or off, any case.
    VODS_FLAG=$(printf '%s' "${ENABLE_LIVE_VODS:-}" | tr '[:upper:]' '[:lower:]' | tr -d '[:space:]')
    if [ "$VODS_FLAG" = "false" ] || [ "$VODS_FLAG" = "0" ] || [ "$VODS_FLAG" = "no" ] || [ "$VODS_FLAG" = "off" ]; then
        export MTX_PATHDEFAULTS_RECORD=no
        log "VODs are off (ENABLE_LIVE_VODS); streams are not recorded"
    fi
    log "Starting MediaMTX (RTMP :1935)"
    gosu appuser /usr/local/bin/mediamtx /etc/mediamtx/mediamtx.yml &
    log "Starting the live service (chat, VODs)"
    SERVICE_PORTS="5005"
    (
        # Restarted if it stops, so a crash doesn't take the chat down for good.
        while true; do
            gosu appuser env PATH="$PATH" LD_LIBRARY_PATH="$LD_LIBRARY_PATH" fireshare live-service
            warn "The live service stopped (exit $?); restarting in 5s"
            sleep 5
        done
    ) &
fi

# ── Hearth ────────────────────────────────────────────────────────────
# Text and voice rooms for Hearth, the desktop app. ENABLE_HEARTH turns them on or off, with the
# same values Flask takes (hearth.state): true, 1, yes or on, and false, 0, no or off, any case.
# Without it an administrator does, in the setup wizard or Settings. What runs here follows that
# within seconds, with no restart.
# LiveKit carries voice and shared screens: :7882/udp, and :7881/tcp for whoever can't use
# UDP. It listens for joining on loopback only, behind nginx's /_voice/. With
# HEARTH_VOICE=false it isn't started. The Hearth service carries messages on 127.0.0.1:5006,
# behind /_hearth/, and keeps LiveKit to who may be there. HEARTH_TURN_DOMAIN adds LiveKit's relay
# on :5349/tcp, for a proxy to reach.
HEARTH_FLAG=$(printf '%s' "${ENABLE_HEARTH:-}" | tr '[:upper:]' '[:lower:]' | tr -d '[:space:]')
HEARTH_VOICE_FLAG=$(printf '%s' "${HEARTH_VOICE:-}" | tr '[:upper:]' '[:lower:]' | tr -d '[:space:]')
HEARTH_VOICE_ROUTE_FLAG=$(printf '%s' "${HEARTH_VOICE_ROUTE:-}" | tr '[:upper:]' '[:lower:]' | tr -d '[:space:]')
HEARTH_CONFIG="$DATA_DIRECTORY/config.json"

# What Settings says: on, off, or nothing for a file that can't be read.
hearth_chosen() {
    python3 -I -c 'import json, sys
try:
    config = json.load(open(sys.argv[1], encoding="utf-8"))
except (OSError, ValueError):
    sys.exit()
section = config.get("hearth") if isinstance(config, dict) else None
print("on" if isinstance(section, dict) and section.get("enabled") is True else "off")' "$HEARTH_CONFIG" || true
}

# Run a command again whenever it stops, until this shell is told to stop.
hearth_keep_running() {
    local name=$1 stopping=""
    shift
    trap 'stopping=1' TERM
    while [ -z "$stopping" ]; do
        "$@" || true
        [ -n "$stopping" ] && break
        warn "$name stopped; restarting in 5s"
        sleep 5 || true
    done
}

hearth_livekit() {
    if ! gosu appuser env PATH="$PATH" LD_LIBRARY_PATH="$LD_LIBRARY_PATH" fireshare livekit-config /run/livekit/livekit.yaml; then
        warn "Voice is off: LiveKit could not be set up. Check HEARTH_PUBLIC_IP and HEARTH_TURN_DOMAIN"
        return 0
    fi
    hearth_keep_running "LiveKit" gosu appuser /usr/local/bin/livekit-server --config /run/livekit/livekit.yaml
}

# Everything Hearth runs, until this shell is told to stop.
hearth_run() {
    trap : TERM
    # Has LiveKit's secret in it: in a directory of the app's own, out of the data directory.
    install -d -m 0700 -o appuser -g appuser /run/livekit
    if [ "$HEARTH_VOICE_FLAG" = "false" ] || [ "$HEARTH_VOICE_FLAG" = "0" ] || [ "$HEARTH_VOICE_FLAG" = "no" ] || [ "$HEARTH_VOICE_FLAG" = "off" ]; then
        log "Voice and screen sharing are off (HEARTH_VOICE)"
    elif [ "$HEARTH_VOICE_ROUTE_FLAG" = "direct" ]; then
        log "Voice and shared screens go directly between people (HEARTH_VOICE_ROUTE): LiveKit isn't started, and needs no ports"
    else
        log "Starting LiveKit (UDP :7882, TCP :7881)"
        [ -n "$(printf '%s' "${HEARTH_TURN_DOMAIN:-}" | tr -d '[:space:]')" ] && log "Relaying voice for $HEARTH_TURN_DOMAIN: plain TCP on :5349, from the proxy that ends TLS on its port 443"
        # Beside the rest, so that the website doesn't wait for it.
        hearth_livekit &
    fi
    log "Starting the Hearth service (messages, who is in voice)"
    hearth_keep_running "The Hearth service" \
        gosu appuser env PATH="$PATH" LD_LIBRARY_PATH="$LD_LIBRARY_PATH" fireshare hearth-service &
    # Returns early when told to stop, with both still stopping.
    until wait; do :; done
}

# Start and stop it as Settings says. Reads the file only when it has changed, and one that can't
# be read changes nothing: nobody is thrown out of voice over it.
hearth_follow() {
    local group="" seen="" now chosen
    while true; do
        now=$(stat -c '%i %y %s' "$HEARTH_CONFIG" 2>/dev/null || true)
        if [ "$now" != "$seen" ]; then
            chosen=$(hearth_chosen)
            [ -n "$chosen" ] && seen=$now
            if [ "$chosen" = "on" ]; then
                if [ -z "$group" ]; then
                    log "Hearth is on (Settings)"
                    # A process group of its own, to stop all of it at once.
                    set -m
                    hearth_run &
                    group=$!
                    set +m
                fi
            elif [ "$chosen" = "off" ] && [ -n "$group" ]; then
                log "Hearth was turned off (Settings); stopping it"
                kill -TERM -- "-$group" 2>/dev/null || true
                sleep 2
                # LiveKit waits for the people in voice to leave, until it is told twice.
                kill -TERM -- "-$group" 2>/dev/null || true
                sleep 3
                kill -KILL -- "-$group" 2>/dev/null || true
                wait "$group" 2>/dev/null || true
                group=""
            fi
        fi
        sleep 2
    done
}

case "$HEARTH_FLAG" in
    true|1|yes|on)
        section "Hearth"
        SERVICE_PORTS="$SERVICE_PORTS 5006"
        hearth_run &
        ;;
    "")
        if [ "$(hearth_chosen)" = "on" ]; then
            section "Hearth"
            SERVICE_PORTS="$SERVICE_PORTS 5006"
        fi
        hearth_follow &
        ;;
esac

# ── Application ───────────────────────────────────────────────────────────────
section "Application"
log "Starting gunicorn  (UID=$PUID  GID=$PGID)"
echo ""

# nginx starts once gunicorn listens. Started any sooner, it answers every request of a page
# or an app that is still open with a 502. gunicorn listens before the app has loaded, and what
# comes in until then waits for it. The chat and Hearth get a few seconds too, but the website
# doesn't depend on them; nor on voice, which LiveKit may take longer to start.
# gunicorn becomes the parent of this subshell and takes some exit codes for a worker's that
# can't start, so this always ends with 0.
(
    wait_for_port 5000 60 || warn "gunicorn is not listening after 60s; starting nginx anyway"
    for port in $SERVICE_PORTS; do
        wait_for_port "$port" 5 || warn "Nothing is listening on port $port yet; starting nginx without it"
    done
    if nginx -g 'daemon on;'; then
        log "Nginx ready on port ${FIRESHARE_PORT}"
    else
        warn "nginx could not start; stopping"
        kill -TERM $$
    fi
    exit 0
) &

exec gosu appuser env PATH="$PATH" LD_LIBRARY_PATH="$LD_LIBRARY_PATH" \
    gunicorn --config /app/server/gunicorn.conf.py \
    --bind=127.0.0.1:5000 "fireshare:create_app(init_schedule=True)"
