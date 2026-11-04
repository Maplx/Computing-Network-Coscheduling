// Generic table-gated loader for ANY Autoware component.
//   tt_load <lib.so> <class-substring> <table> <run_s> [--params-file=<yaml>] [-p=name:=value] [--log=<csv>] [remap ...]
// <table> = "H:o1,o2,..."  hyperperiod H ms and the release offsets (ms) inside one hyperperiod, e.g.
//           "100:40"           run at 40 ms of every 100 ms cycle
//           "300:40,160,280"   hyperperiod 300 ms, three releases (= 40, 60, 80 ms of consecutive 100 ms cycles)
//           "300:0,30,60,90,120,150,180,210,240,270"   a 30 ms task inside a 300 ms hyperperiod
//           "200:40"           run only once per 200 ms (the node skips every second 100 ms cycle)
//           a bare number "40" means "100:40".
// The hyperperiod start t0 is a multiple of H on the system clock (PTP/NTP-aligned), so every node on every
// host shares one time axis. The component is loaded like a component container does (class_loader +
// NodeFactory), its callbacks run only when this loop calls spin_some() at a release instant.
// --log=<csv> appends one line per release: hyper_idx,release_idx,planned_ns,start_ns,end_ns,late_us,exec_us
#include <algorithm>
#include <chrono>
#include <cinttypes>
#include <cstdio>
#include <cstdlib>
#include <memory>
#include <string>
#include <thread>
#include <vector>
#include <sys/mman.h>
#include <pthread.h>
#include <sched.h>
#include "class_loader/class_loader.hpp"
#include "rclcpp/rclcpp.hpp"
#include "rclcpp_components/node_factory.hpp"
using namespace std::chrono_literals;
using sysclk = std::chrono::system_clock;

static int64_t now_ns() {return std::chrono::duration_cast<std::chrono::nanoseconds>(sysclk::now().time_since_epoch()).count();}

struct Table {int64_t hyper_ms = 100; std::vector<int64_t> offsets_ms;};
static Table parse_table(const std::string & spec)
{
  Table t; std::string list = spec; size_t colon = spec.find(':');
  if (colon != std::string::npos) {t.hyper_ms = std::stoll(spec.substr(0, colon)); list = spec.substr(colon + 1);}
  size_t pos = 0;
  while (pos <= list.size()) {
    size_t nx = list.find(',', pos); std::string tok = list.substr(pos, nx == std::string::npos ? std::string::npos : nx - pos);
    if (!tok.empty() && tok != "-") t.offsets_ms.push_back(std::stoll(tok));
    if (nx == std::string::npos) break; pos = nx + 1;
  }
  std::sort(t.offsets_ms.begin(), t.offsets_ms.end());
  return t;
}

int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  // keep every page of this process resident: a page fault on a swapped-out page stalled all nodes of a host
  // for 120 ms when a large process started (run TBBIG11, 2026-10-19)
  if (mlockall(MCL_CURRENT | MCL_FUTURE) != 0) std::perror("mlockall");
  if (argc < 5) {std::fprintf(stderr, "usage: tt_load <lib.so> <class-substr> <H:o1,o2,...> <run_s> [--params-file=f] [-p=k:=v] [--log=csv] [remap...]\n"); return 1;}
  std::string lib = argv[1], want = argv[2];
  Table table = parse_table(argv[3]);
  int64_t run_s = std::stoll(argv[4]);
  if (table.offsets_ms.empty()) {std::fprintf(stderr, "table has no release offsets\n"); return 1;}
  class_loader::ClassLoader loader(lib);
  auto classes = loader.getAvailableClasses<rclcpp_components::NodeFactory>();
  std::string chosen;
  for (auto & c : classes) {if (c.find(want) != std::string::npos) {chosen = c; break;}}
  if (chosen.empty()) {std::fprintf(stderr, "class not found; available:\n"); for (auto & c : classes) std::fprintf(stderr, "  %s\n", c.c_str()); return 1;}
  auto factory = loader.createInstance<rclcpp_components::NodeFactory>(chosen);
  rclcpp::NodeOptions opts;
  std::vector<std::string> args = {"--ros-args"};
  std::string logpath;
  for (int i = 5; i < argc; ++i) {
    std::string a = argv[i];
    if (a.rfind("--params-file=", 0) == 0) {args.push_back("--params-file"); args.push_back(a.substr(14));}
    else if (a.rfind("-p=", 0) == 0) {args.push_back("-p"); args.push_back(a.substr(3));}
    else if (a.rfind("--log=", 0) == 0) {logpath = a.substr(6);}
    else {args.push_back("-r"); args.push_back(a);}
  }
  opts.arguments(args);
  auto wrapper = factory->create_node_instance(opts);
  auto base = wrapper.get_node_base_interface();
  std::printf("loaded %s\n  node: %s\n", chosen.c_str(), base->get_fully_qualified_name());
  auto helper = std::make_shared<rclcpp::Node>("tt_load_inspector");
  rclcpp::sleep_for(500ms);
  std::string name = base->get_name(), ns = base->get_namespace();
  auto graph = helper->get_node_graph_interface();
  for (auto & kv : graph->get_subscriber_names_and_types_by_node(name, ns))
    std::printf("  SUB %s [%s]\n", kv.first.c_str(), kv.second.empty() ? "?" : kv.second[0].c_str());
  for (auto & kv : graph->get_publisher_names_and_types_by_node(name, ns))
    std::printf("  PUB %s [%s]\n", kv.first.c_str(), kv.second.empty() ? "?" : kv.second[0].c_str());
  std::printf("  table: hyperperiod %" PRId64 " ms, releases at", table.hyper_ms);
  for (auto o : table.offsets_ms) std::printf(" %" PRId64, o);
  std::printf(" ms\n"); std::fflush(stdout);
  FILE * log = nullptr;
  if (!logpath.empty()) {log = std::fopen(logpath.c_str(), "a"); if (log) {std::setvbuf(log, nullptr, _IOFBF, 8 << 20);} /* 8 MB, fully buffered: no write() during the run (a line-buffered write() blocked 45 ms in D state in run TBBIG22); written by fclose at the end */ if (log) std::fprintf(log, "hyper_idx,release_idx,planned_ns,start_ns,end_ns,late_us,exec_us\n");}

  // real time for THIS thread only (TT_PRIO, default 80); DDS helper threads keep the normal policy
  {const char * pr = std::getenv("TT_PRIO"); int prio = pr ? std::atoi(pr) : 80;
   if (prio > 0) {sched_param sp{}; sp.sched_priority = prio;
     if (pthread_setschedparam(pthread_self(), SCHED_FIFO, &sp) != 0) std::perror("pthread_setschedparam");}}
  rclcpp::executors::SingleThreadedExecutor ex; ex.add_node(base);
  const int64_t H = table.hyper_ms * 1000000LL;
  // warm-up: spin for TT_WARMUP_S seconds (default 4) so that the map, transient-local stimuli and discovery are
  // processed outside the schedule (a 13 ms map callback inside the first job overran its slot in run TBBIG16)
  const char * wu = std::getenv("TT_WARMUP_S");
  int64_t warm_ns = (int64_t)((wu ? std::atof(wu) : 4.0) * 1e9);
  int64_t t0 = ((now_ns() + warm_ns) / H + 3) * H;           // hyperperiod start on the shared time axis
  while (rclcpp::ok() && now_ns() < t0 - 20000000LL) {ex.spin_some(); std::this_thread::sleep_for(5ms);}
  std::printf("warm-up done, schedule starts at %" PRId64 "\n", t0); std::fflush(stdout);
  int64_t t_end = now_ns() + run_s * 1000000000LL;
  int64_t worst_late = 0, worst_exec = 0, n = 0;
  for (int64_t k = 0; rclcpp::ok(); ++k) {
    bool done = false;
    for (size_t j = 0; j < table.offsets_ms.size(); ++j) {
      int64_t planned = t0 + k * H + table.offsets_ms[j] * 1000000LL;
      if (planned > t_end) {done = true; break;}
      std::this_thread::sleep_until(sysclk::time_point(std::chrono::nanoseconds(planned)));
      int64_t start = now_ns();
      ex.spin_some();
      int64_t end = now_ns();
      int64_t late = (start - planned) / 1000, exec = (end - start) / 1000;
      worst_late = std::max(worst_late, late); worst_exec = std::max(worst_exec, exec); ++n;
      if (log) std::fprintf(log, "%" PRId64 ",%zu,%" PRId64 ",%" PRId64 ",%" PRId64 ",%" PRId64 ",%" PRId64 "\n", k, j, planned, start, end, late, exec);
    }
    if (done) break;
  }
  if (log) std::fclose(log);
  std::printf("tt_load SUMMARY releases=%" PRId64 " worst_late_us=%" PRId64 " worst_exec_us=%" PRId64 "\n", n, worst_late, worst_exec);
  rclcpp::shutdown(); return 0;
}
