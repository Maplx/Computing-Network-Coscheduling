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
// GROUP MODE (BIG3 10-25, DAG scale-down): several components in ONE process with intra-process communication, run as
// ONE task:  tt_load --group <table> <run_s> [--log=csv] -- <lib.so> <class> [--name=n] [args...] -- <lib.so> <class> ...
// Each component keeps its own params files / -p / remaps ("--name=n" = "-r __node:=n").  All nodes share one executor;
// a release runs spin_all, so a message published by component 1 inside the job is consumed by component 2 in the same
// job (the pipeline completes within one release, no DDS hop, no copy).  TT_INTRA=0 disables intra-process comms.
#include <algorithm>
#include <chrono>
#include <cinttypes>
#include <cstdio>
#include <cstdlib>
#include <deque>
#include <memory>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>
#include <sys/mman.h>
#include <pthread.h>
#include <sched.h>
#include <unistd.h>
#include "class_loader/class_loader.hpp"
#include "rclcpp/rclcpp.hpp"
#include "rcl_interfaces/msg/parameter_event.hpp"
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
  struct Comp {std::string lib, cls; std::vector<std::string> args;};
  std::vector<Comp> comps;
  std::string table_spec, logpath;
  int64_t run_s = 0;
  bool group = argc >= 2 && std::string(argv[1]) == "--group";
  if (group) {
    if (argc < 6) {std::fprintf(stderr, "usage: tt_load --group <H:o1,...> <run_s> [--log=csv] -- <lib.so> <class-substr> [--name=n] [args...] -- ...\n"); return 1;}
    table_spec = argv[2]; run_s = std::stoll(argv[3]);
    int i = 4;
    for (; i < argc && std::string(argv[i]) != "--"; ++i) {std::string a = argv[i]; if (a.rfind("--log=", 0) == 0) logpath = a.substr(6);}
    while (i < argc) {
      if (std::string(argv[i]) == "--") {++i; if (i + 1 >= argc) break; comps.push_back({argv[i], argv[i + 1], {}}); i += 2; continue;}
      comps.back().args.push_back(argv[i]); ++i;
    }
    if (comps.empty()) {std::fprintf(stderr, "group mode: no components\n"); return 1;}
  } else {
    if (argc < 5) {std::fprintf(stderr, "usage: tt_load <lib.so> <class-substr> <H:o1,o2,...> <run_s> [--params-file=f] [-p=k:=v] [--log=csv] [remap...]\n"); return 1;}
    table_spec = argv[3]; run_s = std::stoll(argv[4]);
    comps.push_back({argv[1], argv[2], {}});
    for (int i = 5; i < argc; ++i) comps.back().args.push_back(argv[i]);
  }
  Table table = parse_table(table_spec);
  if (table.offsets_ms.empty()) {std::fprintf(stderr, "table has no release offsets\n"); return 1;}
  const bool intra = group && !(std::getenv("TT_INTRA") && std::string(std::getenv("TT_INTRA")) == "0");
  std::vector<std::shared_ptr<class_loader::ClassLoader>> loaders;      // one per distinct library (kept alive)
  std::vector<rclcpp_components::NodeInstanceWrapper> wrappers;        // kept alive for the whole run
  std::vector<rclcpp::node_interfaces::NodeBaseInterface::SharedPtr> bases;
  for (auto & c : comps) {
    std::shared_ptr<class_loader::ClassLoader> loader;
    for (auto & l : loaders) if (l->getLibraryPath() == c.lib) loader = l;
    if (!loader) {loader = std::make_shared<class_loader::ClassLoader>(c.lib); loaders.push_back(loader);}
    auto classes = loader->getAvailableClasses<rclcpp_components::NodeFactory>();
    std::string chosen;
    for (auto & k : classes) {if (k.find(c.cls) != std::string::npos) {chosen = k; break;}}
    if (chosen.empty()) {std::fprintf(stderr, "class %s not found in %s; available:\n", c.cls.c_str(), c.lib.c_str()); for (auto & k : classes) std::fprintf(stderr, "  %s\n", k.c_str()); return 1;}
    auto factory = loader->createInstance<rclcpp_components::NodeFactory>(chosen);
    rclcpp::NodeOptions opts;
    std::vector<std::string> args = {"--ros-args"};
    for (auto & a : c.args) {
      if (a.rfind("--params-file=", 0) == 0) {args.push_back("--params-file"); args.push_back(a.substr(14));}
      else if (a.rfind("-p=", 0) == 0) {args.push_back("-p"); args.push_back(a.substr(3));}
      else if (a.rfind("--log=", 0) == 0) {logpath = a.substr(6);}
      else if (a.rfind("--name=", 0) == 0) {args.push_back("-r"); args.push_back("__node:=" + a.substr(7));}
      else if (a == "--nointra") {}
      else {args.push_back("-r"); args.push_back(a);}
    }
    opts.arguments(args);
    bool use_intra = intra;
    for (auto & a : c.args) if (a == "--nointra") use_intra = false;      // explicit per-component opt-out
    if (use_intra) opts.use_intra_process_comms(true);
    try {
      wrappers.push_back(factory->create_node_instance(opts));
    } catch (const std::invalid_argument & e) {
      // rclcpp Humble refuses intra-process comms on a transient-local subscription (map / route readers such as
      // det_cmap, olf, pred, the planners): this component then runs without it (its edges go through DDS as before)
      if (!use_intra) throw;
      std::fprintf(stderr, "component %s: %s -> created WITHOUT intra-process comms\n", c.cls.c_str(), e.what());
      opts.use_intra_process_comms(false); use_intra = false;
      wrappers.push_back(factory->create_node_instance(opts));
    }
    bases.push_back(wrappers.back().get_node_base_interface());
    std::printf("loaded %s\n  node: %s%s\n", chosen.c_str(), bases.back()->get_fully_qualified_name(), use_intra ? " (intra-process)" : "");
  }
  auto base = bases.front(); (void) base;
  auto helper = std::make_shared<rclcpp::Node>("tt_load_inspector");
  {
    // 10-25 (BIG3 plan 7.1 G): every node of this process shares one DDS participant; print its GUID prefix (first 12 bytes
    // of any of its endpoint GIDs) so that analyze_cap can attribute capture streams to this role without the GID dump
    // (whose discovery missed the group roles in TBBIG3G_9/10).  rcl_interfaces is a dependency of rclcpp already.
    // (rmw_cyclonedds' publisher GID is its instance handle, not the GUID -- TBBIG3G_11; the graph's endpoint GID IS the
    // GUID, as `ros2 topic info -v` shows it -> publish on a per-process topic and look the endpoint up in the graph)
    std::string topic = "/tt/pgid_" + std::to_string(::getpid());
    auto gp = helper->create_publisher<rcl_interfaces::msg::ParameterEvent>(topic, 1);
    bool shown = false;
    for (int i = 0; i < 40 && !shown; ++i) {
      auto infos = helper->get_publishers_info_by_topic(topic);
      if (!infos.empty()) {
        const auto & g = infos[0].endpoint_gid();
        std::printf("participant prefix: ");
        for (int b = 0; b < 12; ++b) std::printf("%02x", g[b]);
        std::printf("\n");
        shown = true;
      } else {
        rclcpp::sleep_for(50ms);
      }
    }
    if (!shown) std::printf("participant prefix: unknown\n");
  }
  rclcpp::sleep_for(500ms);
  auto graph = helper->get_node_graph_interface();
  for (auto & b : bases) {
    std::string name = b->get_name(), ns = b->get_namespace();
    if (group) std::printf("  [%s]\n", b->get_fully_qualified_name());
    for (auto & kv : graph->get_subscriber_names_and_types_by_node(name, ns))
      std::printf("  SUB %s [%s]\n", kv.first.c_str(), kv.second.empty() ? "?" : kv.second[0].c_str());
    for (auto & kv : graph->get_publisher_names_and_types_by_node(name, ns))
      std::printf("  PUB %s [%s]\n", kv.first.c_str(), kv.second.empty() ? "?" : kv.second[0].c_str());
  }
  std::printf("  table: hyperperiod %" PRId64 " ms, releases at", table.hyper_ms);
  for (auto o : table.offsets_ms) std::printf(" %" PRId64, o);
  std::printf(" ms\n"); std::fflush(stdout);
  FILE * log = nullptr;
  if (!logpath.empty()) {log = std::fopen(logpath.c_str(), "a"); if (log) {std::setvbuf(log, nullptr, _IOFBF, 8 << 20);} /* 8 MB, fully buffered: no write() during the run (a line-buffered write() blocked 45 ms in D state in run TBBIG22); written by fclose at the end */ if (log) std::fprintf(log, "hyper_idx,release_idx,planned_ns,start_ns,end_ns,late_us,exec_us\n");}

  // real time for THIS thread only (TT_PRIO, default 80); DDS helper threads keep the normal policy
  {const char * pr = std::getenv("TT_PRIO"); int prio = pr ? std::atoi(pr) : 80;
   if (prio > 0) {sched_param sp{}; sp.sched_priority = prio;
     if (pthread_setschedparam(pthread_self(), SCHED_FIFO, &sp) != 0) std::perror("pthread_setschedparam");}}
  // compute core for THIS thread only (TT_JOB_CPU, BIG2 10-21): the process is started on the middleware core
  // (taskset), the job thread moves to the compute core, the DDS threads stay where they were created.  Without
  // this a reliable write of a 30 KB sample blocked ~10 ms per job: the reader's DDS threads, normal priority on
  // the same core, could not run under the FIFO jobs (run TBBIG2_7)
  {const char * jc = std::getenv("TT_JOB_CPU");
   if (jc) {cpu_set_t cs; CPU_ZERO(&cs); CPU_SET(std::atoi(jc), &cs);
     if (pthread_setaffinity_np(pthread_self(), sizeof(cs), &cs) != 0) std::perror("pthread_setaffinity_np");
     else std::fprintf(stderr, "job thread pinned to cpu %s\n", jc);}}
  rclcpp::executors::SingleThreadedExecutor ex;
  // TT_CLIENT_THREAD=1 (BIG3 10-25): nodes that wait for a service reply INSIDE a callback (NDT and its map loader: the
  // align service and the map update call the differential-map service and wait on the future) deadlock when the reply
  // can only be processed by the same, single job thread.  Callback groups that contain a service client go to a
  // background executor with its own thread (it only delivers replies); every other group (sensor inputs, timers, the
  // node's own services) stays on the time-triggered job thread, so the node's work still runs only at its releases.
  rclcpp::executors::SingleThreadedExecutor bg;
  int n_bg = 0;
  if (std::getenv("TT_CLIENT_THREAD")) {
    int n_job = 0;
    for (auto & b : bases) {
      // Humble: collect the node's groups first (adding while iterating would re-enter the node's group mutex)
      std::vector<rclcpp::CallbackGroup::SharedPtr> groups;
      b->for_each_callback_group([&groups](rclcpp::CallbackGroup::SharedPtr g) {groups.push_back(g);});
      for (auto & g : groups) {
        if (!g || !g->automatically_add_to_executor_with_node()) continue;   // e.g. a TF listener's own group
        bool has_client = (bool) g->find_client_ptrs_if([](const rclcpp::ClientBase::SharedPtr &) {return true;});
        if (has_client) {bg.add_callback_group(g, b); ++n_bg;}
        else {ex.add_callback_group(g, b); ++n_job;}
      }
    }
    std::thread([&bg]() {bg.spin();}).detach();
    std::fprintf(stderr, "TT_CLIENT_THREAD: %d group(s) with service clients on a background thread, %d on the job thread\n", n_bg, n_job);
  } else {
    for (auto & b : bases) ex.add_node(b);
  }
  // TT_SPIN_ALL_MS (BIG3 10-24): spin_some() takes ONE message per subscription per release, so an input that arrives
  // faster than the node's releases queues up and is consumed with a growing lag (vehicle twist 30 Hz into a 20-Hz
  // converter: 3.5 s behind -> the gyro odometer dropped it as "timeout").  With TT_SPIN_ALL_MS=<budget> a release
  // drains everything that is pending (rclcpp spin_all, re-collecting until no work is ready or the budget is spent).
  const char * sa = std::getenv("TT_SPIN_ALL_MS");
  const int64_t spin_all_ns = sa ? (int64_t)(std::atof(sa) * 1e6) : 0;
  // TT_LATEST_ONLY=<topic>[,<topic>...] (10-25): at every release, of these subscriptions only the NEWEST queued message is
  // handed to its callback; older ones are taken and dropped.  The schedule model reads the latest value (register
  // semantics); a 9.6-Hz bag against 10-Hz releases left two scans queued every ~2.6 s (the beat), and the lidar group
  // then decoded both -- its p99 job time was twice the median (BIG3 plan 7.1).  Typed, non-loaned subscriptions only.
  std::vector<rclcpp::SubscriptionBase::SharedPtr> latest_subs;
  int64_t latest_dropped = 0;
  if (const char * lo = std::getenv("TT_LATEST_ONLY")) {
    std::set<std::string> want;
    std::stringstream ss(lo);
    std::string tok;
    while (std::getline(ss, tok, ',')) if (!tok.empty()) want.insert(tok);
    for (auto & b : bases)
      b->for_each_callback_group([&](rclcpp::CallbackGroup::SharedPtr g) {
        g->find_subscription_ptrs_if([&](const rclcpp::SubscriptionBase::SharedPtr & s) {
          if (want.count(s->get_topic_name()) && !s->is_serialized() && !s->can_loan_messages()) latest_subs.push_back(s);
          return false;});});
    for (auto & s : latest_subs) std::printf("latest-only input: %s\n", s->get_topic_name());
  }
  // TT_ONE_PER_RELEASE=<topic>[,...] (BIG3 10-28, TBBIG3IW3_1): the recorded top-lidar scans jitter by +-30 ms (gaps 65..250 ms),
  // so "latest only" finds NO scan at 3.4 % of the releases and drops one at the next (two queued) -- every chain through
  // g_grid +100 ms in those cycles.  Here every queued message is taken out of the reader at the release and parked in a
  // FIFO; exactly ONE (the oldest) is handed to its callback per release, the others wait for the next release.  The
  // long-run rates match (bag at 1.040688 = 10.000 Hz), so the FIFO holds at most 2 and nothing is dropped (offline
  // replay of the bag stamps: 0.0x % empty releases instead of 3.4 %).  Typed, non-loaned subscriptions only.
  std::vector<rclcpp::SubscriptionBase::SharedPtr> fifo_subs;
  std::vector<std::deque<std::pair<std::shared_ptr<void>, rclcpp::MessageInfo>>> fifo_q;
  int64_t fifo_max = 0;
  const int64_t fifo_cap = std::getenv("TT_FIFO_MAX") ? std::atoll(std::getenv("TT_FIFO_MAX")) : 4;
  if (const char * op = std::getenv("TT_ONE_PER_RELEASE")) {
    std::set<std::string> want;
    std::stringstream ss(op);
    std::string tok;
    while (std::getline(ss, tok, ',')) if (!tok.empty()) want.insert(tok);
    for (auto & b : bases)
      b->for_each_callback_group([&](rclcpp::CallbackGroup::SharedPtr g) {
        g->find_subscription_ptrs_if([&](const rclcpp::SubscriptionBase::SharedPtr & s) {
          if (want.count(s->get_topic_name()) && !s->is_serialized() && !s->can_loan_messages()) fifo_subs.push_back(s);
          return false;});});
    fifo_q.resize(fifo_subs.size());
    for (auto & s : fifo_subs) std::printf("one-per-release input: %s\n", s->get_topic_name());
  }
  auto take_latest = [&]() {
    for (auto & s : latest_subs) {
      std::shared_ptr<void> msg = s->create_message(), last;
      rclcpp::MessageInfo info, last_info;
      int64_t taken = 0;
      while (s->take_type_erased(msg.get(), info)) {
        if (last) s->return_message(last);
        last = msg; last_info = info; msg = s->create_message(); ++taken;
      }
      s->return_message(msg);
      if (last) {s->handle_message(last, last_info); s->return_message(last); latest_dropped += taken - 1;}
    }
    for (size_t i = 0; i < fifo_subs.size(); ++i) {
      auto & s = fifo_subs[i]; auto & q = fifo_q[i];
      std::shared_ptr<void> msg = s->create_message();
      rclcpp::MessageInfo info;
      while (s->take_type_erased(msg.get(), info)) {q.emplace_back(msg, info); msg = s->create_message();}
      s->return_message(msg);
      fifo_max = std::max<int64_t>(fifo_max, (int64_t) q.size());
      // TT_FIFO_MAX (default 4): an input FASTER than the releases (left / right lidar at 10.38 Hz against 10 Hz) would grow
      // the FIFO without bound -- beyond the cap the OLDEST messages are dropped (the queue then never runs empty)
      while ((int64_t) q.size() > fifo_cap) {s->return_message(q.front().first); q.pop_front(); ++latest_dropped;}
      if (!q.empty()) {auto m = q.front(); q.pop_front(); s->handle_message(m.first, m.second); s->return_message(m.first);}
    }
  };
  // TT_FIRE_WITHIN_MS=<ms> (BIG3 10-28, TBBIG3IW_1): the planners' 100-ms timers run on SIM time (use_sim_time; /clock from
  // the bag, ~98 Hz), so at a release the latest /clock sample can lag the timer's due instant by a few ms and the timer is
  // "not ready" -- the job then does nothing (g_plan: 31 empty 0.3-ms jobs in 239 cycles, 2 per 13 cycles, no trajectory).
  // A time-triggered release IS the activation: every timer whose next due instant lies within TT_FIRE_WITHIN_MS of now is
  // fired by the release (call() advances its due time, execute_callback() runs it); then spin_all runs the chain as usual.
  // Only timers of the job thread's callback groups; long-period timers (diagnostics, 1 Hz) are not within the window.
  std::vector<rclcpp::TimerBase::SharedPtr> fire_timers;
  const char * fw = std::getenv("TT_FIRE_WITHIN_MS");
  const int64_t fire_within_ns = fw ? (int64_t)(std::atof(fw) * 1e6) : 0;
  if (fire_within_ns > 0) {
    for (auto & b : bases)
      b->for_each_callback_group([&](rclcpp::CallbackGroup::SharedPtr g) {
        if (!g || !g->automatically_add_to_executor_with_node()) return;
        if (g->find_client_ptrs_if([](const rclcpp::ClientBase::SharedPtr &) {return true;}) && std::getenv("TT_CLIENT_THREAD")) return;
        g->find_timer_ptrs_if([&](const rclcpp::TimerBase::SharedPtr & t) {fire_timers.push_back(t); return false;});});
    std::printf("TT_FIRE_WITHIN_MS=%s: %zu timer(s) fired by the release when due within the window\n", fw, fire_timers.size());
  }
  // TT_RELEASE_TIMERS=<period ms> (BIG3 10-28, TBBIG3IW4_1): timers of that period (+-10 %) are driven by the RELEASE instead of
  // the sim clock -- executed once per release, then reset() so that the sim clock (4 % faster than the releases at bag rate
  // 1.04) can neither fire them twice in one job (catch-up) nor skip a release (the jump in rclcpp's catch-up left 10 of 227
  // g_plan jobs empty).  A time-triggered release IS the activation of a periodic planner.
  std::vector<rclcpp::TimerBase::SharedPtr> release_timers;
  if (const char * rt = std::getenv("TT_RELEASE_TIMERS")) {
    const int64_t want_ns = (int64_t)(std::atof(rt) * 1e6);
    for (auto & b : bases)
      b->for_each_callback_group([&](rclcpp::CallbackGroup::SharedPtr g) {
        if (!g || !g->automatically_add_to_executor_with_node()) return;
        g->find_timer_ptrs_if([&](const rclcpp::TimerBase::SharedPtr & t) {
          t->reset();
          const int64_t p = t->time_until_trigger().count();      // right after reset() = the timer's period
          if (p > want_ns * 9 / 10 && p < want_ns * 11 / 10) release_timers.push_back(t);
          return false;});});
    std::printf("TT_RELEASE_TIMERS=%s: %zu timer(s) driven by the release\n", rt, release_timers.size());
  }
  int64_t fired_early = 0;
  auto fire_due = [&]() {
    for (auto & t : release_timers) {
      if (t->is_canceled()) continue;
      t->execute_callback(); t->reset(); ++fired_early;         // exactly one run per release; not due again during this job
    }
    for (auto & t : fire_timers) {
      if (t->is_canceled() || t->is_ready()) continue;          // ready ones run in spin_all anyway
      if (t->time_until_trigger() <= std::chrono::nanoseconds(fire_within_ns)) {t->call(); t->execute_callback(); ++fired_early;}
    }
  };
  auto spin_release = [&]() {
    take_latest();
    fire_due();
    if (spin_all_ns > 0) ex.spin_all(std::chrono::nanoseconds(spin_all_ns)); else ex.spin_some();};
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
      spin_release();
      int64_t end = now_ns();
      int64_t late = (start - planned) / 1000, exec = (end - start) / 1000;
      worst_late = std::max(worst_late, late); worst_exec = std::max(worst_exec, exec); ++n;
      if (log) std::fprintf(log, "%" PRId64 ",%zu,%" PRId64 ",%" PRId64 ",%" PRId64 ",%" PRId64 ",%" PRId64 "\n", k, j, planned, start, end, late, exec);
    }
    if (done) break;
  }
  if (log) std::fclose(log);
  std::printf("tt_load SUMMARY releases=%" PRId64 " worst_late_us=%" PRId64 " worst_exec_us=%" PRId64 " latest_only_dropped=%" PRId64
              " timers_fired_by_release=%" PRId64 " fifo_max_queued=%" PRId64 "\n", n, worst_late, worst_exec, latest_dropped, fired_early, fifo_max);
  rclcpp::shutdown(); return 0;
}
