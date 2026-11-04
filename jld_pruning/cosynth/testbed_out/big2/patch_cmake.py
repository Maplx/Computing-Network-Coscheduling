#!/usr/bin/env python3
"""patch_cmake.py <CMakeLists.txt>: build dag_driver only where autoware_system_msgs exists (ES3's Autoware image
lacks it; the harness runs on ES1 only).  Idempotent."""
import re, sys

p = sys.argv[1]
s = open(p).read()
if "autoware_system_msgs_FOUND" in s:
    print("already patched")
    sys.exit(0)
m = re.search(r"add_executable\(dag_driver src/dag_driver\.cpp\)\n(ament_target_dependencies\(dag_driver[^\n]*\n)", s)
assert m, "dag_driver target not found"
block = ("find_package(autoware_system_msgs QUIET)\nif(autoware_system_msgs_FOUND)\n  " + m.group(0).replace("\n", "\n  ").rstrip()
         + "\n  install(TARGETS dag_driver DESTINATION lib/${PROJECT_NAME})\nelse()\n  message(WARNING \"autoware_system_msgs not found: dag_driver (harness) not built\")\nendif()\n")
s = s[:m.start()] + block + s[m.end():]
s = s.replace(" dag_driver DESTINATION lib/${PROJECT_NAME})", " DESTINATION lib/${PROJECT_NAME})", 1)
open(p, "w").write(s)
print("patched", p)
