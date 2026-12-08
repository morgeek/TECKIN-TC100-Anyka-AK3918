#!/bin/sh
# tc100-mqttd (src/mqttd) against real brokers in Docker, MQTT 5 and 3.1.1 (test queue MQTT5-01, the part that needs no
# camera). Run from the repository, Docker running (Git Bash on Windows or Linux):
#   sh tests/docker/mqtt5-brokers.sh
# Brokers: eclipse-mosquitto:2 (both protocols; a second listener with a login for the refusal codes),
# eclipse-mosquitto:1.4.12 (3.1.1 only: the auto fallback against a real 3.1.1 broker) and emqx/nanomq (MQTT 5 of
# another vendor). A broker whose image cannot be pulled is skipped (said in the output); mosquitto 2 is required.
# For each broker and MQTT_PROTOCOL (auto, 5, 3.1.1) the daemon (host build, Alpine/musl, with a stand-in worker script)
# connects; mosquitto_sub/mosquitto_pub with -V mqttv5 and -V mqttv311 check the retained availability, a Home
# Assistant discovery topic (MQTT_DISCOVERY_IMPL=c) and a command round trip, then the retained "offline" after a stop.
# Then: wrong password on mosquitto 2 (status file code per protocol, no switch of level) and a broker restart (auto).
# The login of the second listener is made up at each run (random), never stored. Output: one RESULT line per check;
# exit status 1 when one failed. The tree is mounted read-only; nothing in it is written.
set -u
if [ "${1:-}" = inner ]; then
	# ---- inside the runner container: $2 = "name:host:port:kind ..." (kind both | v311), $3 = login port spec ----
	fails=0
	res() { echo "RESULT $1: $2${3:+ ($3)}"; [ "$2" = PASS ] || fails=$((fails + 1)); }
	W=/tmp/w; mkdir -p $W
	gcc -O1 -Wall -Wextra -std=gnu11 -o $W/mqttd /src/src/mqttd/mqttd.c 2>$W/cc.log || { cat $W/cc.log; exit 1; }
	[ -s $W/cc.log ] && { echo "compiler warnings:"; cat $W/cc.log; }
	cat > $W/bridge.sh <<'EOF'
#!/bin/sh
# stand-in for scripts/mqtt-bridge.sh: settings, and the result of a command published on <root>/command/result
d=$(dirname "$0")
case "$1" in
  print-config) cat "$d/conf" ;;
  command) r=$(sed -n 's/^MQTT_TOPIC_ROOT=//p' "$d/conf"); printf 'P0%s/command/result\000%s\000' "$r" "$2" >&3 ;;
esac
exit 0
EOF
	chmod 755 $W/bridge.sh
	conf() {	# host port root proto [user pass]
		cat > $W/conf <<EOF
MQTT_ENABLE=1
MQTT_HOST=$1
MQTT_PORT=$2
MQTT_USER=${5:-}
MQTT_PASSWORD=${6:-}
MQTT_CLIENT_ID=$3
MQTT_TOPIC_ROOT=$3
MQTT_TOPIC_COMMAND=$3/command
MQTT_PROTOCOL=$4
MQTT_HEALTH_INTERVAL_SECONDS=300
MQTT_KEEPALIVE_PING_SECONDS=30
MQTT_SUBSCRIBE_BACKOFF_INITIAL_SECONDS=1
MQTT_SUBSCRIBE_BACKOFF_MAX_SECONDS=2
MQTT_SUBSCRIBE_BACKOFF_MULTIPLIER=2
MQTT_CIRCUIT_BREAKER_THRESHOLD=50
MQTT_CIRCUIT_BREAKER_COOLDOWN_SECONDS=300
MQTT_DISCOVERY_IMPL=c
HA_DISCOVERY=1
HA_DISCOVERY_PREFIX=ha5
HA_NODE_ID=$3
HA_DEVICE_NAME=$3
HA_SW=test
HA_CAMERA=0
HA_ISP=0
HA_ADMIN_CMDS=1
EOF
	}
	start() { rm -f $W/log $W/status $W/hint; $W/mqttd -s $W/bridge.sh -l $W/log -t $W/status -f $W/fifo -p $W/pid -V $W/hint & PID=$!; }
	stop() { kill "$PID" 2>/dev/null; wait "$PID" 2>/dev/null; }
	wait_status() {	# pattern seconds
		i=0; while [ $i -lt $(($2 * 10)) ]; do grep -q "$1" $W/status 2>/dev/null && return 0; sleep 0.1; i=$((i + 1)); done; return 1
	}
	for b in $2; do
		name=${b%%:*}; r=${b#*:}; host=${r%%:*}; r=${r#*:}; port=${r%%:*}; kind=${r#*:}
		subs="mqttv5 mqttv311"; [ "$kind" = v311 ] && subs=mqttv311
		for proto in auto 5 3.1.1; do
			root="tc5-$name-$(echo $proto | tr -d .)"
			exp=5; { [ "$proto" = 3.1.1 ] || { [ "$proto" = auto ] && [ "$kind" = v311 ]; }; } && exp=3.1.1
			conf "$host" "$port" "$root" "$proto"
			start
			if [ "$proto" = 5 ] && [ "$kind" = v311 ]; then	# forced MQTT 5 against a 3.1.1 broker: refused, code 1
				if wait_status ' fail 1$' 10; then res "$name MQTT_PROTOCOL=5" PASS "3.1.1-only broker refuses: status '$(cut -d' ' -f2- $W/status)'"
				else res "$name MQTT_PROTOCOL=5" FAIL "status '$(cat $W/status 2>/dev/null)'"; fi
				stop; continue
			fi
			if ! wait_status ' ok$' 15; then res "$name MQTT_PROTOCOL=$proto connect" FAIL "status '$(cat $W/status 2>/dev/null)'; $(tail -3 $W/log | tr '\n' '|')"; stop; continue; fi
			if grep -q "MQTT connected host=.* protocol=$exp " $W/log; then
				res "$name MQTT_PROTOCOL=$proto connect" PASS "protocol=$exp$(grep -q 'trying MQTT' $W/log && echo ', fell back: '"$(grep -o 'broker .* trying MQTT [0-9.]*' $W/log | head -1)")"
			else res "$name MQTT_PROTOCOL=$proto connect" FAIL "$(grep 'MQTT connected' $W/log)"; fi
			sleep 0.5
			for v in $subs; do
				a=$(mosquitto_sub -h "$host" -p "$port" -V $v -t "$root/availability" -C 1 -W 5 2>&1)
				dsc=$(mosquitto_sub -h "$host" -p "$port" -V $v -t "ha5/sensor/$root/cpu/config" -C 1 -W 5 2>&1)
				mosquitto_sub -h "$host" -p "$port" -V $v -t "$root/command/result" -C 1 -W 8 > $W/rt 2>&1 &
				sp=$!; sleep 0.7
				mosquitto_pub -h "$host" -p "$port" -V $v -t "$root/command" -m "{\"cmd\":\"rt-$v\"}"
				wait $sp
				rt=$(cat $W/rt)
				case "$a|$dsc|$rt" in
					"online|"*'"uniq_id":"'"$root"'_cpu"'*"|{\"cmd\":\"rt-$v\"}") res "$name MQTT_PROTOCOL=$proto sub=$v" PASS "availability, discovery, command round trip" ;;
					*) res "$name MQTT_PROTOCOL=$proto sub=$v" FAIL "availability='$a' discovery='$(echo "$dsc" | cut -c1-60)' result='$rt'" ;;
				esac
			done
			stop
			a=$(mosquitto_sub -h "$host" -p "$port" -V mqttv311 -t "$root/availability" -C 1 -W 5 2>&1)
			[ "$a" = offline ] && res "$name MQTT_PROTOCOL=$proto stop" PASS "retained offline" || res "$name MQTT_PROTOCOL=$proto stop" FAIL "availability='$a'"
			grep -q 'password\|pass=' $W/log && res "$name MQTT_PROTOCOL=$proto log" FAIL "a password word in the log"
		done
	done
	# wrong password: $3 = host:port:user (the right password is not given here)
	if [ -n "${3:-}" ]; then
		host=${3%%:*}; r=${3#*:}; port=${r%%:*}; user=${r#*:}
		for proto in auto 5 3.1.1; do
			conf "$host" "$port" "tc5-login" "$proto" "$user" "wrong-$(date +%s)"
			start
			wait_status ' fail [0-9]' 10
			sleep 3	# a few attempts with the backoff
			code=$(cut -d' ' -f3 $W/status 2>/dev/null)
			lv=$(grep -o 'MQTT [0-9.]*)' $W/log | tr -d ')' | sort -u | tr '\n' ' ')
			case "$proto:$code" in
				auto:13[45]|5:13[45]|3.1.1:[45]) ok=PASS ;;
				*) ok=FAIL ;;
			esac
			grep -q 'trying MQTT' $W/log && ok=FAIL
			res "login refused MQTT_PROTOCOL=$proto" $ok "status code '$code', $(grep -c 'refused the connection' $W/log) attempts, all at ${lv}(no level switch)"
			stop
		done
	fi
	echo "inner: $fails failure(s)"
	exit $fails
fi

# ---- on the host: brokers, runner, matrix, broker restart ----
cd "$(dirname "$0")/../.."
SRC=$(pwd -W 2>/dev/null || pwd)
export MSYS_NO_PATHCONV=1
T=tc100-mq5-$$
NET=$T-net
PW=$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')
cleanup() { docker rm -f $T-m2 $T-m14 $T-nano $T-run >/dev/null 2>&1; docker network rm $NET >/dev/null 2>&1; }
trap cleanup EXIT INT TERM
docker network create $NET >/dev/null || exit 1
docker run -d --name $T-m2 --network $NET eclipse-mosquitto:2 sh -c "
	printf 'per_listener_settings true\nlistener 1883\nallow_anonymous true\nlistener 1884\nallow_anonymous false\npassword_file /mosquitto/config/pw\n' > /mosquitto/config/t.conf
	mosquitto_passwd -b -c /mosquitto/config/pw cam '$PW' && chown mosquitto /mosquitto/config/pw; chmod 0700 /mosquitto/config/pw
	exec mosquitto -c /mosquitto/config/t.conf" >/dev/null || { echo "eclipse-mosquitto:2 is required"; exit 1; }
BROKERS="m2:$T-m2:1883:both"
if docker run -d --name $T-m14 --network $NET eclipse-mosquitto:1.4.12 >/dev/null 2>&1; then BROKERS="$BROKERS m14:$T-m14:1883:v311"
else echo "SKIP eclipse-mosquitto:1.4.12 (image not available)"; fi
if docker run -d --name $T-nano --network $NET emqx/nanomq:latest >/dev/null 2>&1; then BROKERS="$BROKERS nano:$T-nano:1883:both"
else echo "SKIP emqx/nanomq (image not available)"; fi
docker run -d --name $T-run --network $NET -v "$SRC:/src:ro" alpine:3.20 sleep 3600 >/dev/null || exit 1
docker exec $T-run apk add -q --no-cache build-base mosquitto-clients >/dev/null || { echo "apk add failed"; exit 1; }
sleep 2
for c in $T-m2 $T-m14 $T-nano; do docker inspect -f '{{.Config.Image}} {{.State.Running}}' $c 2>/dev/null; done
docker exec $T-run sh /src/tests/docker/mqtt5-brokers.sh inner "$BROKERS" "$T-m2:1884:cam"
rc=$?
# broker restart: the daemon (auto) comes back by itself
docker exec $T-run sh -c "
	W=/tmp/w; sed -i 's/^MQTT_HOST=.*/MQTT_HOST=$T-m2/; s/^MQTT_PORT=.*/MQTT_PORT=1883/; s/^MQTT_USER=.*/MQTT_USER=/; s/^MQTT_PASSWORD=.*/MQTT_PASSWORD=/; s/^MQTT_PROTOCOL=.*/MQTT_PROTOCOL=auto/' \$W/conf
	rm -f \$W/log \$W/status; \$W/mqttd -s \$W/bridge.sh -l \$W/log -t \$W/status -f \$W/fifo -p \$W/pid -V \$W/hint > /dev/null 2>&1 &
	echo \$! > \$W/rpid"
sleep 3
docker restart $T-m2 >/dev/null
sleep 8
out=$(docker exec $T-run sh -c 'W=/tmp/w; grep -c "MQTT connected" $W/log; cat $W/status; kill $(cat $W/rpid)')
n=$(echo "$out" | head -1)
if [ "$n" -ge 2 ] 2>/dev/null && echo "$out" | grep -q ' ok$'; then echo "RESULT m2 broker restart (auto): PASS (connected $n times, status ok)"
else echo "RESULT m2 broker restart (auto): FAIL ($out)"; rc=$((rc + 1)); fi
[ $rc -eq 0 ] && echo "mqtt5-brokers: all passed" || echo "mqtt5-brokers: $rc failure(s)"
exit $rc
