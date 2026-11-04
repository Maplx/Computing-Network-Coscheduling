#!/bin/bash
# big2_preflight.sh <gcl.json> <expected flow rules cnc,es2,rs>   (run on ES1)
# Refuses (exit 1) unless the WHOLE deployment is in place: switch gates enabled with the JSON's windows, taprio
# host shapers on all three hosts, the expected number of flow rules per host, and PTP PASS on all three.
# Added 10-21 after runs TBBIG2_9/10 were made on a restored (ungated) testbed without anyone noticing.
set -u
G=$1; EXP=${2:-8,0,6}
cd /home/ubuntu/Documents/Kefan/experiments/distributed_tt
export PATH=/home/ubuntu/anaconda3/bin:$PATH
ES2=62cr5k3.engr.uconn.edu; ES3=137.99.253.167
ok=1
echo "== 1 switch gates"
V=$(/home/ubuntu/anaconda3/bin/python3 /home/ubuntu/gcl_verify.py $G 2>&1)
yes=$(echo "$V" | grep -c "GatesEnabled: *YES"); no=$(echo "$V" | grep -c "GatesEnabled: *NO"); bad=$(echo "$V" | grep -c "DIFF\|MISMATCH")
echo "   enabled $yes, disabled $no, window diffs $bad"
[ "$no" = 0 ] && [ "$yes" -gt 0 ] && [ "$bad" = 0 ] || ok=0
echo "== 2 host shapers (taprio) and 3 flow rules"
IFS=, read e1 e2 e3 <<< "$EXP"
q=$(tc qdisc show dev enp1s0 | head -1 | awk '{print $2}'); r=$(sudo -n tc filter show dev enp1s0 egress | grep -c skbedit)
echo "   cnc: qdisc $q, flow rules $r (expected $e1)"; { [ "$q" = taprio ] && [ "$r" = "$e1" ]; } || ok=0
for h in $ES2:es2:$e2 $ES3:rs:$e3; do ip=${h%%:*}; rest=${h#*:}; name=${rest%%:*}; exp=${rest##*:}
  out=$(ES_HOST=$ip python3 tools/es.py "echo Q=\$(tc qdisc show dev enp1s0 | head -1 | awk '{print \$2}') R=\$(tc filter show dev enp1s0 egress | grep -c skbedit)" 2>/dev/null)
  qq=$(echo "$out" | grep -o "Q=[a-z]*" | cut -d= -f2); rr=$(echo "$out" | grep -o "R=[0-9]*" | cut -d= -f2)
  echo "   $name: qdisc $qq, flow rules $rr (expected $exp)"; { [ "$qq" = taprio ] && [ "$rr" = "$exp" ]; } || ok=0
done
echo "== 4 PTP"
p1=$(sudo -n tsn-gptp verify 20 2>&1 | tail -1); echo "   cnc: $p1"; echo "$p1" | grep -q PASS || ok=0
for h in $ES2:es2 $ES3:rs; do ip=${h%%:*}; name=${h##*:}
  pp=$(ES_HOST=$ip python3 tools/es.py "tsn-gptp verify 20 2>&1 | tail -1" 2>/dev/null | tail -1); echo "   $name: $pp"; echo "$pp" | grep -q PASS || ok=0
done
echo "== 5 other sessions / leftovers (3 hosts; zombies '[tt_load] <defunct>' are not counted)"
n=$(pgrep -fc "^bash /home/ubuntu/run_tb|^bash tools/run_dag|^bash tools/big2_local|^python.* tools/gcl_sched"); l=$(docker exec ttdev bash -c 'pgrep -a tt_load | grep -vc "^[0-9]* tt_load$"')
echo "   cnc: run scripts $n, live tt_load $l"; [ "$n" = 0 ] && [ "$l" = 0 ] || ok=0
for h in $ES2:es2 $ES3:rs; do ip=${h%%:*}; name=${h##*:}
  ll=$(ES_HOST=$ip python3 tools/es.py "docker exec ttdev pgrep -a tt_load | awk 'NF>2' | wc -l" 2>/dev/null | grep -o "^[0-9]*$" | tail -1)   # a live node has arguments, a zombie prints 'pid tt_load'
  echo "   $name: live tt_load ${ll:-?}"; [ "${ll:-1}" = 0 ] || ok=0
done
echo "== 6 C-state cap (pm_latency.py alive; it holds /dev/cpu_dma_latency only for its argument's seconds - expired 2 min before run TBBIG2_15)"
c1=$(pgrep -fc "^/usr/bin/python3 .*pm_latency.py"); echo "   cnc: $c1"; [ "$c1" -ge 1 ] || ok=0
for h in $ES2:es2 $ES3:rs; do ip=${h%%:*}; name=${h##*:}
  cc=$(ES_HOST=$ip python3 tools/es.py "pgrep -fc '^python3 /home/pwh24004/pm_latency.py'" 2>/dev/null | grep -o "^[0-9]*$" | tail -1)
  echo "   $name: ${cc:-?}"; [ "${cc:-0}" -ge 1 ] || ok=0
done
if [ $ok = 1 ]; then echo "PREFLIGHT OK"; else echo "PREFLIGHT FAILED - do not run"; exit 1; fi
