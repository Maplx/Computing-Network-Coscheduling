#!/bin/bash
# Confine everything that is not our application to the housekeeping CPUs, persistently (systemd cpuset, cgroup v2):
# user.slice (desktop, ssh sessions), init.scope, and every active service except docker/containerd (the ttdev
# container lives in system.slice/docker-<id>.scope and must keep every CPU; our nodes pin themselves with taskset).
# Other docker containers are confined too (runtime only: scopes have no persistent drop-ins).
#   confine_hk.sh <housekeeping_cpulist> [--runtime]        run as root
HK=$1; MODE=${2:-}
[ -z "$HK" ] && { echo "usage: confine_hk.sh <cpulist> [--runtime]"; exit 1; }
n=0
for u in user.slice init.scope; do systemctl set-property $MODE $u AllowedCPUs=$HK && n=$((n+1)); done
for u in $(systemctl list-units --type=service --state=active --no-legend --plain | awk '{print $1}'); do
  case $u in docker.service|containerd.service|systemd-journald.service|dbus.service) continue;; esac
  systemctl set-property $MODE $u AllowedCPUs=$HK 2>/dev/null && n=$((n+1))
done
TT=$(docker inspect -f '{{.Id}}' ttdev 2>/dev/null)
for id in $(docker ps -q --no-trunc); do
  [ "$id" = "$TT" ] && continue
  systemctl set-property --runtime docker-$id.scope AllowedCPUs=$HK 2>/dev/null && n=$((n+1))
done
echo "confined $n units to CPUs $HK; user.slice now: $(cat /sys/fs/cgroup/user.slice/cpuset.cpus.effective)"
