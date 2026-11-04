"""launch_walk.py <launch file> [arg=value ...]  : static expansion of a ROS 2 XML launch tree (includes resolved,
$(find-pkg-share) / $(var) substituted, <if>/<unless> evaluated where the value is known) listing every node /
composable node with its package, plugin or executable, name, and the condition it sits under.  .py includes are
grepped for package/plugin/executable.  Over-counts: a condition whose value is unknown is listed as '?'."""
import os, re, subprocess, sys, xml.etree.ElementTree as ET
share = {}
def find_pkg_share(p):
    if p not in share:
        share[p] = subprocess.run(["ros2", "pkg", "prefix", "--share", p], capture_output=True, text=True).stdout.strip() or f"<{p}>"
    return share[p]
def subst(s, env):
    if s is None: return s
    for _ in range(6):
        s2 = re.sub(r"\$\(find-pkg-share ([\w-]+)\)", lambda m: find_pkg_share(m.group(1)), s)
        s2 = re.sub(r"\$\(var ([\w-]+)\)", lambda m: str(env.get(m.group(1), "$(var %s)" % m.group(1))), s2)
        s2 = re.sub(r"\$\(env ([\w-]+)(?: ([^)]*))?\)", lambda m: os.environ.get(m.group(1), m.group(2) or ""), s2)
        if s2 == s: break
        s = s2
    return s
rows = []; seen = set()
def cond(el, env, inherited):
    c = inherited
    for k in ("if", "unless"):
        v = el.get(k)
        if v is None: continue
        v = subst(v, env)
        if v.lower() in ("true", "1"): val = True
        elif v.lower() in ("false", "0"): val = False
        else: val = None
        if k == "unless" and val is not None: val = not val
        if val is False: return False
        if val is None: c = (c if c is not True else "?") if c is not False else False
    return c
def walk(path, env, inherited=True, depth=0):
    if inherited is False: return
    if path.endswith(".py"):
        try: txt = open(path).read()
        except Exception: txt = ""
        for m in re.finditer(r"plugin\s*=\s*['\"]([\w:]+)['\"]", txt): rows.append((path, "py-composable", m.group(1), "", inherited))
        for m in re.finditer(r"executable\s*=\s*['\"]([\w]+)['\"]", txt): rows.append((path, "py-node", m.group(1), "", inherited))
        return
    try: root = ET.parse(path).getroot()
    except Exception as e:
        rows.append((path, "ERR", str(e)[:40], "", inherited)); return
    env = dict(env)
    def visit(el, env, inh):
        for ch in el:
            c = cond(ch, env, inh)
            if c is False: continue
            tag = ch.tag
            if tag == "arg":
                n = ch.get("name")
                if n not in env and ch.get("default") is not None: env[n] = subst(ch.get("default"), env)
            elif tag == "let":
                env[ch.get("name")] = subst(ch.get("value"), env)
            elif tag == "include":
                f = subst(ch.get("file"), env); sub = dict(env)
                for a in ch.findall("arg"):
                    if cond(a, env, True) is not False: sub[a.get("name")] = subst(a.get("value"), env)
                walk(f, sub, c, depth + 1)
            elif tag in ("node", "node_container"):
                rows.append((path, tag, ch.get("pkg", ""), subst(ch.get("exec", ""), env) + " " + subst(ch.get("name", ""), env), c))
                visit(ch, env, c)
            elif tag == "composable_node":
                rows.append((path, "composable", ch.get("pkg", ""), subst(ch.get("plugin", ""), env) + " " + subst(ch.get("name", ""), env), c))
            elif tag in ("group", "push-ros-namespace", "load_composable_node", "push_ros_namespace", "set_parameter", "set_env", "set_remap"):
                visit(ch, env, c)
    visit(root, env, inherited)
env = dict(a.split("=", 1) for a in sys.argv[2:])
walk(sys.argv[1], env)
for r in rows: print("\t".join(["?" if r[4] == "?" else "y", r[1], r[2], r[3].strip(), os.path.basename(r[0])]))
