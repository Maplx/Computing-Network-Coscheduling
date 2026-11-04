"""Per-process Cyclone DDS configs (fixed participant index => deterministic UDP port) and the per-host egress rules
that put every flow into its traffic class: VLAN PCP = the flow's queue (7 or 6) for the switches, and skb priority
7 (queue 7) / 3 (queue 6) for the host's taprio shaper (make_host_tas.py); discovery and, since 10-21, EVERY
other IP datagram to a peer (DDS heartbeats, ACKNACKs, rosout, parameter topics) -> PCP 5 = a class every gate
list keeps open, skb priority 0 = the always-open class of the host.  So the scheduled classes 6 and 7 carry only
the frames of the schedule.  (Before 10-21 the lab's default rule left all of that in PCP 6, sharing the gated
class-6 queues with the scheduled frames; runs TBBIG26/28 were made that way.)

usage: python make_cfg.py [tb_big_jld.json]
writes testbed_out/cfg/<host>/<role>.xml and testbed_out/tsn_q7_<host>.sh  (run as root: `bash tsn_q7_<host>.sh [del]`)
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from testbed_pipeline import PARTICIPANT_INDEX, Q7_CONSUMERS, ROLE, HOST, dds_port

IP = {"cnc": "192.168.0.10", "es2": "192.168.0.12", "rs": "192.168.0.11"}
# MaxMessageSize 1450 B: every UDP datagram fits one Ethernet frame, so Cyclone splits large samples into RTPS
# DATA_FRAG datagrams instead of letting IP fragment them.  tc flower cannot see the UDP ports of IP fragments
# (flow dissector), so with IP fragmentation only unfragmented datagrams would get PCP 7 (seen in run TBBIG8).
# Peers carry EXPLICIT discovery ports (7410 + 2*index of every participant on the other hosts): one SPDP ping per
# remote participant instead of probing 0..MaxAutoParticipantIndex ports per peer host.  With address-only peers the
# start-up burst was ~100 pings, more than the 31-frame class queue of a gated switch port, and ES2's participants
# never discovered ES1's (run TBBIG8/9).  SPDPInterval 5 s so that a lost ping is repeated soon.
XML = """<CycloneDDS xmlns="https://cdds.io/config"><Domain id="any">
  <General><Interfaces><NetworkInterface address="{ip}"/></Interfaces><AllowMulticast>false</AllowMulticast>
    <MaxMessageSize>1450B</MaxMessageSize><FragmentSize>1344B</FragmentSize></General>
  <Discovery><ParticipantIndex>{idx}</ParticipantIndex><MaxAutoParticipantIndex>32</MaxAutoParticipantIndex>
    <SPDPInterval>5s</SPDPInterval>
    <Peers>
{peers}
    </Peers></Discovery>
  <Internal><HeartbeatInterval>10ms</HeartbeatInterval><AckDelay>0ms</AckDelay><NackDelay>0ms</NackDelay></Internal>
</Domain></CycloneDDS>
"""
# Internal: a reliable writer whose ACK was lost at a closed gate waits for the next heartbeat before it resends;
# with the default 100 ms heartbeat the sending thread blocked for 100-200 ms inside publish (runs TBBIG17/18)
AUTO_INDICES = {"cnc": [0, 1], "es2": [0, 1], "rs": [0, 1]}  # the two map loaders per host keep "auto" (cnc too since BIG2: single map publisher on cnc)
BIG3_BIG = {"dec_top", "dec_left", "dec_right", "cbs_top", "cbm_top", "dc_top", "rof_top", "cbs_left", "cbm_left", "dc_left", "rof_left",
            "cbs_right", "cbm_right", "dc_right", "rof_right", "concat", "loc_crop", "loc_vox", "loc_rand", "obs_crop", "ground", "occ_raw",
            "occ_obs", "occ_grid", "occ_out", "det_vox", "det_cmap", "cluster", "valid", "shape", "dofr", "ndt",
            # 10-25 (DAG scale-down): merged groups that send / receive MB-sized clouds (g_plan receives occ_out's 1-MB cloud)
            "g_lidar_top", "g_lidar_left", "g_lidar_right", "g_grid", "g_loc", "g_lidarpre_top", "g_lidarpost_left", "g_lidarpost_right"}
# 10-25 (plan 7.1 G): groups that RECEIVE clouds but send only small samples (objects, trajectories) get the large receive
# buffer but NOT the 65-KB datagrams: as BIG3_BIG members their 8-KB flows (g_det -> g_plan, g_plan -> ctrl) were IP-
# fragmented and therefore left unclassified (class 5, not on the schedule); with 1450-B datagrams every frame carries ports
BIG3_RECV = {"g_det", "g_plan"}
DIAG_INDEX = 30                                                # throw-away index for `ros2 topic info` checks

here = os.path.dirname(os.path.abspath(__file__))
src = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "tb_big_jld.json")
here = os.environ.get("TB_OUT", here)        # output dir (BIG2 artefacts go to big2/out/, the 14-task ones stay here)
os.makedirs(here, exist_ok=True)
pj = json.load(open(src))


def peers_for(host, local_only=False):
    """every participant of every host, the own host included (multicast is off: same-host discovery also needs a ping).
    10-22: the map loaders (auto indices) are LOCAL-ONLY: a role never pings a remote host's loaders and a loader
    (local_only=True) pings only its own host.  Run TBBIG2_23 showed the ES3 and ES2 loaders delivering the 4.5 MB
    lanelet map to the ES1 planners ~80 s into the run through the class-6 windows (their data ports are scheduled
    consumer ports), with an 18k frames/s ACK storm back; the gate phase shifted in the middle of that transfer."""
    out = []
    for h in IP:
        if local_only and h != host:
            continue
        idx_set = set(PARTICIPANT_INDEX[h].values()) | {DIAG_INDEX}
        if h == host:
            idx_set |= set(AUTO_INDICES[h])
        if os.environ.get("BIG3") and h == "es2":
            # BIG3 (10-24): the Autoware environment launch on ES2 (TF, map, clock, pose init, ~45 processes) takes AUTOMATIC
            # indices 0..~59; pinging those ports explicitly made discovery start-order independent (big3h) but 240 peers x
            # 80 participants every 5 s is a lot of SPDP; since multicast SPDP (big3i+) the env is found without it.  Opt-in.
            idx_set |= set(range(0, 16))     # the slim env (big3_env.sh v2) is < 16 processes
        for idx in sorted(idx_set):
            out.append(f'      <Peer address="{IP[h]}:{7410 + 2 * idx}"/>')
    return "\n".join(out)


for host, roles in PARTICIPANT_INDEX.items():
    d = os.path.join(here, "cfg", host)
    os.makedirs(d, exist_ok=True)
    # the two map-loader processes keep an automatic index (0, 1) but get the same explicit peers and 5 s SPDP:
    # with the old host-wide config their map reached the planning evaluator 12 s after the schedule had started
    for role, idx in list(roles.items()) + [("diag", DIAG_INDEX), ("maps", "auto")]:
        xml = XML.format(ip=IP[host], idx=idx, peers=peers_for(host, local_only=(role == "maps")))
        if os.environ.get("BIG3"):   # 10-24: discovery by multicast SPDP (data stays unicast) -> no dependence on peer lists / start order
            xml = xml.replace("<AllowMulticast>false</AllowMulticast>", "<AllowMulticast>spdp</AllowMulticast>")
            # 83 participants on ES2 x their reliable pairs (every node publishes AND subscribes /parameter_events: N^2 pairs)
            # at a 10-ms heartbeat = ~400k loopback datagrams/s measured in Q13; back to the 100-ms default for BIG3
            xml = xml.replace("<HeartbeatInterval>10ms</HeartbeatInterval>", "<HeartbeatInterval>100ms</HeartbeatInterval>")
            # 10-25: participant lease 10 s -> 1 h.  TBBIG3_20 discovery trace: a peer's periodic SPDP reached loc_vox only every
            # ~2 min, so every lease expired 10 s after learning, the proxy and its ~25 endpoints were deleted and re-learned
            # (421 participant re-discoveries in 12 min, 2.5 M gc trace lines); the churn delayed endpoint matching by minutes
            # (sf -> mission planner: participant at +38 s, odometry writer at +471 s).  With 1 h nothing is forgotten in a run.
            xml = xml.replace("<SPDPInterval>", "<LeaseDuration>3600 s</LeaseDuration><SPDPInterval>", 1)
        if os.environ.get("BIG3") and role in BIG3_BIG:   # MB-sized point clouds: IP fragmentation (46 datagrams per 3 MB cloud
            xml = xml.replace("<MaxMessageSize>1450B</MaxMessageSize><FragmentSize>1344B</FragmentSize>",   # instead of 2,300 RTPS frags);
                              "<MaxMessageSize>65500B</MaxMessageSize><FragmentSize>65000B</FragmentSize>")  # non-first fragments -> class 5
            # a 6.5 MB cloud arrives as a burst of 100 x 65 KB datagrams: the default 212 KB socket buffer dropped most of them
            # (TBBIG3_4: millions of UDP "receive buffer errors" on ES2/ES3); kernel rmem_max/wmem_max raised to 64 MB by sysctl
            xml = xml.replace("<Internal>", "<Internal><SocketReceiveBufferSize min=\"16MB\"/><SocketSendBufferSize min=\"16MB\"/>")
            # 10-25 (TBBIG3_35/36): a reliable writer blocks in write() while more than WhcHigh (default 500 kB) is unacknowledged;
            # one 1-MB obstacle cloud already exceeds it, so occ_out waited for the ES1 readers' ACKs inside its job (~80-ms jobs;
            # 31 ms in the last seconds of TBBIG3_30, after ES1's readers had stopped).  8 MB: one cloud in flight never blocks.
            whc = os.environ.get("BIG3_WHC_HIGH", "8MB")
            if whc:
                xml = xml.replace("<Internal>", f"<Internal><Watermarks><WhcHigh>{whc}</WhcHigh></Watermarks>", 1)
        if os.environ.get("BIG3") and role in BIG3_RECV and role not in BIG3_BIG:
            xml = xml.replace("<Internal>", "<Internal><SocketReceiveBufferSize min=\"16MB\"/>", 1)
        open(os.path.join(d, f"{role}.xml"), "w", newline="\n").write(xml)
    print(host, {r: dds_port(host, r) for r in roles})
    if os.environ.get("BIG3") and host == "es2":
        # env3 (the Autoware environment launch, ~45 processes): automatic indices, own host address-only (the processes find
        # each other and the scheduled ES2 nodes by pinging 0..MaxAuto), plus the explicit fixed ports of ES1 / ES3 so that
        # TF, map and clock reach the other hosts' scheduled nodes (10-24: the ES3 crop box never saw base_link->velodyne_top)
        others = "\n".join(f'      <Peer address="{IP[h]}:{7410 + 2 * i}"/>' for h in IP if h != host for i in sorted(set(PARTICIPANT_INDEX[h].values())))
        env_xml = XML.format(ip=IP[host], idx="auto", peers=f'      <Peer address="{IP[host]}"/>\n' + others)
        env_xml = env_xml.replace("<MaxAutoParticipantIndex>32</MaxAutoParticipantIndex>", "<MaxAutoParticipantIndex>300</MaxAutoParticipantIndex>")
        env_xml = env_xml.replace("<MaxMessageSize>1450B</MaxMessageSize><FragmentSize>1344B</FragmentSize>", "<MaxMessageSize>65500B</MaxMessageSize><FragmentSize>65000B</FragmentSize>")
        env_xml = env_xml.replace("<Internal>", "<Internal><SocketReceiveBufferSize min=\"16MB\"/><SocketSendBufferSize min=\"16MB\"/>")
        env_xml = env_xml.replace("<AllowMulticast>false</AllowMulticast>", "<AllowMulticast>spdp</AllowMulticast>")
        env_xml = env_xml.replace("<HeartbeatInterval>10ms</HeartbeatInterval>", "<HeartbeatInterval>100ms</HeartbeatInterval>")
        env_xml = env_xml.replace("<SPDPInterval>", "<LeaseDuration>3600 s</LeaseDuration><SPDPInterval>", 1)
        open(os.path.join(d, "env3.xml"), "w", newline="\n").write(env_xml)

# egress rules: one per (consumer host, consumer port) that receives a flow from this host; the queue is a property
# of the consumer task, so every flow to one port has the same class
SKB_PRIO = {7: 7, 6: 3}      # skb priority -> taprio traffic class (7 -> tc0 = NIC queue 0, 3 -> tc1 = queue 1);
                             # 6 is avoided because Linux maps interactive TOS (ssh) to skb priority 6
rules = {h: set() for h in IP}
# 10-26 (BIG3 plan section 8): CLASSIFY_FRAGMENTED (default on) classifies the IP-fragmenting senders' flows as well: the
# datagram is MARKED in netfilter (mangle POSTROUTING, chain TSN_MARK) before the kernel fragments it, every fragment
# inherits the mark (ip_fragment copies skb->mark; ES3 test: 4312 / 4312 fragments of two 3-MB bursts hit the fw filter),
# and a tc fw filter maps the mark to skb priority + PCP.  CLASSIFY_FRAGMENTED=0 restores the class-5 clouds below.
CLASSIFY_FRAGMENTED = os.environ.get("CLASSIFY_FRAGMENTED", "1") == "1"
for f in pj["flows"].values():
    q = f.get("queue", 6)
    if os.environ.get("BIG3") and f["src"] in BIG3_BIG and not CLASSIFY_FRAGMENTED:      # IP-fragmenting sender (point clouds); 8-10 KB object/trajectory flows stay classified
        # BIG3 (10-24): multi-datagram messages (point clouds) are NOT classified: only the first IP fragment of each 65 KB
        # datagram carries the UDP port, and gating that one fragment in the host shaper / switch class 6 while the other
        # 43 ride the open class 5 left the receiver with nothing to reassemble (TBBIG3_5: 6 of 1500 left clouds arrived).
        # They go to class 5 (always open) like the control traffic; the scheduled classes keep the small flows only.
        continue
    src_host = HOST[pj["tasks"][f["src"]]["cu"].split(":")[0]]
    dst_host = HOST[pj["tasks"][f["dst"]]["cu"].split(":")[0]]
    rules[src_host].add((IP[dst_host], dds_port(dst_host, ROLE[f["dst"]]), f["dst"], q))
# observer traffic (measurement only) goes to class 5, which every gate list keeps open: it must neither be dropped
# by a closed gate (a lost observer copy looks like a stale read in the analysis) nor load the scheduled classes
OBS_ROLE = {"cnc": "dag", "es2": "obs", "rs": "obs"}
obs_rules = {h: sorted((IP[o], dds_port(o, OBS_ROLE[o]), f"observer@{o}") for o in IP if o != h) for h in IP}
# discovery (SPDP/SEDP) goes to the DISCOVERY port 7410 + 2*index of every remote participant: class 5 as well, so
# that no discovery frame ever sits in a scheduled class (lost discovery pings cost us run TBBIG9)
# 10-25 (BIG3 plan section 7, step A): OFF by default.  These rules give exactly the class of the per-peer catch-all that
# follows them (PCP 5, no skbedit), but every one is its own flower instance (own pref): a frame that matches none of them
# (every non-first IP fragment of a point cloud) is dissected and hashed once per rule.  perf on ES3 (3-MB test burst):
# 76 % of the sender's CPU in fl_classify / fl_mask_lookup / rhashtable_jhash2 / __skb_flow_dissect, 26.6 us per frame
# against 12.3 us on the wire -> the clouds left the host at half line rate.  DISCOVERY_RULES=1 restores them.
DISCOVERY_RULES = os.environ.get("DISCOVERY_RULES") == "1"
for h in (IP if DISCOVERY_RULES else ()):
    for o in IP:
        if o == h:
            continue
        for idx in sorted(set(PARTICIPANT_INDEX[o].values()) | set(AUTO_INDICES[o]) | {DIAG_INDEX}):
            obs_rules[h].append((IP[o], 7410 + 2 * idx, f"discovery@{o}"))
    obs_rules[h].sort()
for host, rs in rules.items():
    lines = ["#!/bin/bash", "# traffic classes of this host (generated by make_cfg.py): every flow -> VLAN 1 / PCP = its queue and",
             "# skb priority 7 (queue 7) / 3 (queue 6) for the host shaper, by consumer port (pref 1001..); discovery",
             "# -> PCP 5 (pref 1101..); every other IP datagram to a peer (heartbeats, ACKs, rosout, ...) -> PCP 5 too",
             "# (pref 1201..), skb priority 0; only non-IP traffic (ARP) is left to the default PCP 6 rule",
             "NIC=enp1s0", 'if [ "$1" = del ]; then',
             "  iptables -t mangle -D POSTROUTING -o $NIC -j TSN_MARK 2>/dev/null; iptables -t mangle -F TSN_MARK 2>/dev/null; iptables -t mangle -X TSN_MARK 2>/dev/null",
             "  for p in $(seq 901 999) $(seq 1001 1099) $(seq 1101 1199) $(seq 1200 1299) $(seq 10001 12000) 15006 15007 $(seq 20001 20300) $(seq 30001 30300) $(seq 31001 31010) 31050; do tc filter del dev $NIC egress pref $p 2>/dev/null; done",
             "  echo removed; exit 0; fi"]
    # RTPS control submessages to a scheduled consumer port (Cyclone sends HEARTBEAT / ACKNACK / GAP to the reader's
    # DATA port) go to the always-open class 5 BEFORE the flow rule: matched by the first submessage id byte of the
    # datagram (IP 20 + UDP 8 + RTPS header 20 = offset 48).  10-21, run TBBIG2_11: ~300 heartbeats/s per reader port
    # in class 7 overflowed the switch's 31-frame class queue behind closed gates and the odometry DATA was dropped
    # with them for 3 s (309k Q DROP on the switch after ES3).  INFO_DST (0x0e) prefixes directed control messages;
    # a retransmitted DATA behind an INFO_DST would also take class 5, which only delivers it sooner.
    # 10-21 evening, run TBBIG2_14: a datagram starting with INFO_DST (0x0e, 16 bytes) may carry DATA (Cyclone sent every
    # odometry sample directed in that run) - classing all INFO_DST datagrams as control diverted the data itself to the
    # open class.  So INFO_DST counts as control only when the SECOND submessage (offset 64) is a control kind.
    RTPS_CTRL = {0x07: "HEARTBEAT", 0x06: "ACKNACK", 0x08: "GAP", 0x13: "HEARTBEAT_FRAG", 0x12: "NACK_FRAG"}
    pref = 10001          # BIG3 (10-23): wide pref ranges, the old 901../1001../1101.. ones overflowed with 165 consumer ports
    for i, (ip, port, cons, q) in enumerate(sorted(rs)):
        for sid, nm in RTPS_CTRL.items():
            base = (f"tc filter add dev $NIC egress protocol ip pref {{p}} u32 match ip dst {ip} match ip protocol 17 0xff "
                    f"match ip dport {port} 0xffff ")
            lines.append(base.format(p=pref) + f"match u8 {sid:#04x} 0xff at 48 "
                         f"action skbedit priority 0 pipe action vlan push id 1 priority 5   # {nm} -> {cons}: class 5")
            pref += 1
            lines.append(base.format(p=pref) + f"match u8 0x0e 0xff at 48 match u8 {sid:#04x} 0xff at 64 "
                         f"action skbedit priority 0 pipe action vlan push id 1 priority 5   # INFO_DST+{nm} -> {cons}: class 5")
            pref += 1
    if CLASSIFY_FRAGMENTED and rs:
        # 10-26: mark every flow datagram in netfilter before IP fragmentation (all fragments inherit the mark) and classify
        # by mark (fw, pref 15006 / 15007: after the RTPS control rules above, before the per-port flower rules below,
        # which stay as a fallback for an unmarked datagram)
        lines += ["iptables -t mangle -N TSN_MARK 2>/dev/null || iptables -t mangle -F TSN_MARK",
                  "iptables -t mangle -C POSTROUTING -o $NIC -j TSN_MARK 2>/dev/null || iptables -t mangle -A POSTROUTING -o $NIC -j TSN_MARK"]
        for ip, port, cons, q in sorted(rs):
            lines.append(f"iptables -t mangle -A TSN_MARK -d {ip} -p udp --dport {port} -j MARK --set-mark {q}   # -> {cons} (class {q})")
        for q in sorted({q for *_, q in rs}, reverse=True):
            lines.append(f"tc filter add dev $NIC egress protocol ip pref {15000 + q} handle {q} fw "
                         f"action skbedit priority {SKB_PRIO[q]} pipe action vlan push id 1 priority {q}   # mark {q} -> class {q}")
    for i, (ip, port, cons, q) in enumerate(sorted(rs)):
        lines.append(f"tc filter add dev $NIC egress protocol ip pref {20001 + i} flower dst_ip {ip} ip_proto udp dst_port {port} "
                     f"action skbedit priority {SKB_PRIO[q]} pipe action vlan push id 1 priority {q}   # -> {cons} (class {q})")
    for i, (ip, port, cons) in enumerate(obs_rules[host]):
        lines.append(f"tc filter add dev $NIC egress protocol ip pref {30001 + i} flower dst_ip {ip} ip_proto udp dst_port {port} "
                     f"action vlan push id 1 priority 5   # -> {cons}")
    if os.environ.get("BIG3"):   # multicast SPDP (239.255.0.1 and any other multicast) -> class 5, always open
        lines.append(f"tc filter add dev $NIC egress protocol ip pref 31050 flower dst_ip 224.0.0.0/4 action vlan push id 1 priority 5   # multicast discovery")
    # catch-all per peer (after the flow and discovery rules): all remaining IP traffic to that peer -> class 5
    for i, o in enumerate(sorted(h for h in IP if h != host)):
        lines.append(f"tc filter add dev $NIC egress protocol ip pref {31001 + i} flower dst_ip {IP[o]} "
                     f"action vlan push id 1 priority 5   # everything else to {o} (heartbeats, ACKs, rosout, ...)")
    lines.append('echo "flow rules: $(tc filter show dev $NIC egress | grep -c skbedit)  PCP-5 rules: $(tc filter show dev $NIC egress | grep -c "priority 5")'
                 '  mark rules: $(iptables -t mangle -S TSN_MARK 2>/dev/null | grep -c set-xmark)"')
    open(os.path.join(here, f"tsn_q7_{host}.sh"), "w", newline="\n").write("\n".join(lines) + "\n")
    print(host, "flow rules:", sorted(rs), " PCP-5 (discovery):", obs_rules[host])
