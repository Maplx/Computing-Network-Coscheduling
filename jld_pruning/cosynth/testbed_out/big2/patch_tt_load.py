#!/usr/bin/env python3
"""patch_tt_load.py <tt_load.cpp>: add TT_JOB_CPU (job thread pinned to the compute core; the process is started on the
middleware core with taskset, so the DDS threads stay there).  Idempotent."""
import sys

p = sys.argv[1]
s = open(p).read()
anchor = "  rclcpp::executors::SingleThreadedExecutor ex; ex.add_node(base);"
add = """  // compute core for THIS thread only (TT_JOB_CPU, BIG2 10-21): the process is started on the middleware core
  // (taskset), the job thread moves to the compute core, the DDS threads stay where they were created.  Without
  // this a reliable write of a 30 KB sample blocked ~10 ms per job: the reader's DDS threads, normal priority on
  // the same core, could not run under the FIFO jobs (run TBBIG2_7)
  {const char * jc = std::getenv("TT_JOB_CPU");
   if (jc) {cpu_set_t cs; CPU_ZERO(&cs); CPU_SET(std::atoi(jc), &cs);
     if (pthread_setaffinity_np(pthread_self(), sizeof(cs), &cs) != 0) std::perror("pthread_setaffinity_np");
     else std::fprintf(stderr, "job thread pinned to cpu %s\\n", jc);}}
"""
if "TT_JOB_CPU" in s:
    print("already patched")
    sys.exit(0)
assert anchor in s, "anchor not found"
s = s.replace(anchor, add + anchor, 1)
open(p, "w").write(s)
print("patched", p)
