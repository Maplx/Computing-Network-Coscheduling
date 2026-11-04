"""Count VLAN-tagged packets per PCP and RTPS message kind from `tcpdump -e -nn -tt -x -r x.pcap vlan` text:
is every DATA/DATA_FRAG in class 6/7 and everything else (HEARTBEAT, ACKNACK, INFO_*, discovery) in class 5?
usage: python pcp_count.py pcp.txt"""
import re, sys, collections

SUB = {0x15: "DATA", 0x16: "DATA_FRAG", 0x07: "HEARTBEAT", 0x06: "ACKNACK", 0x12: "HEARTBEAT_FRAG", 0x13: "NACK_FRAG",
       0x09: "INFO_TS", 0x0e: "INFO_DST", 0x0c: "INFO_SRC", 0x0d: "INFO_REPLY", 0x0f: "INFO_REPLY_IP4", 0x14: "GAP", 0x01: "PAD"}


def kinds(hexbytes):
    """RTPS submessage ids of one UDP payload (hexbytes = bytes after the link header: IP + UDP + payload)."""
    if len(hexbytes) < 28 + 20:
        return []
    ihl = (hexbytes[0] & 0x0F) * 4
    p = ihl + 8                                  # UDP payload
    if hexbytes[p:p + 4] != b"RTPS":
        return []
    p += 20
    out = []
    while p + 4 <= len(hexbytes):
        sid, flags = hexbytes[p], hexbytes[p + 1]
        little = flags & 1
        ln = int.from_bytes(hexbytes[p + 2:p + 4], "little" if little else "big")
        out.append(SUB.get(sid, f"0x{sid:02x}"))
        if ln == 0:
            break
        p += 4 + ln
    return out


def main(path):
    cnt = collections.Counter()
    pcp, buf = None, []
    seen = 0

    def flush():
        nonlocal buf, pcp
        if pcp is not None and buf:
            raw = bytes.fromhex("".join(buf))
            ks = kinds(raw)
            data = any(k in ("DATA", "DATA_FRAG") for k in ks)
            label = "DATA" if data else ("HB/ACK" if any(k in ("HEARTBEAT", "ACKNACK", "HEARTBEAT_FRAG", "NACK_FRAG", "GAP") for k in ks)
                                         else ("INFO-only" if ks else "non-RTPS"))
            cnt[(pcp, label)] += 1
        buf = []

    for line in open(path, errors="replace"):
        if line.startswith("\t0x") or line.startswith("        0x"):
            buf.append(line.split(":", 1)[1].replace(" ", "").strip())
            continue
        flush()
        m = re.search(r"vlan 1, p (\d)", line)
        pcp = int(m.group(1)) if m else None
        if m:
            seen += 1
    flush()
    print(f"{path}: {seen} VLAN-tagged packets (capture truncated at 160 B: only the first submessages are seen)")
    for (p, label), n in sorted(cnt.items()):
        print(f"  PCP {p}  {label:10s} {n}")


if __name__ == "__main__":
    main(sys.argv[1])
