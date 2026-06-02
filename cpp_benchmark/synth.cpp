// End-to-end "find the optimal DAG" harness using the upstream tool AS DESIGNED
// (Verucchi et al., GPLv2): MultiRateTaskset -> createDAGs() -> per-candidate
// getLatencyInfo() + scheduleDAG() -> pick the lowest-cost feasible DAG.
// Mirrors their main.cpp::taskset3 but reads the task set from a file so we can
// drive it with the SAME WATERS task set as our Python synthesize().
//
// Input file (written by synth_compare.py):
//   <numTasks> <numProcessors>
//   <period> <wcet> <bcet>                       x numTasks   (task id = line order)
//   <numEdges>
//   <fromTaskId> <toTaskId>                       x numEdges
//   <numChains>
//   <len> <maxAge> <maxReact> <id0> <id1> ...     x numChains  (len ids follow)
//
// Output: "key value" lines parsed by synth_compare.py.

#include <chrono>
#include <fstream>
#include <iostream>
#include <limits>
#include <memory>
#include <string>
#include <vector>

#include "DAG/DAG.h"
#include "Evaluation/LatencyInfo.h"
#include "Evaluation/Scheduling.h"
#include "MultiRate/MultiNode.h"
#include "MultiRate/MultiRateTaskset.h"

using Clock = std::chrono::high_resolution_clock;
static double ms_since(Clock::time_point t0)
{
    return std::chrono::duration<double, std::milli>(Clock::now() - t0).count();
}

struct Chain
{
    float max_age, max_react;
    std::vector<unsigned> ids;   // 0-based task ids in chain order
};

int main(int argc, char** argv)
{
    if (argc < 2) { std::cerr << "usage: synth <tasksetfile> [--per-candidate] [--no-double]\n"; return 1; }
    std::ifstream in(argv[1]);
    // Default: pass the chain straight to getLatencyInfo ({A,B,...}); this
    // matches our find_reactions and the paper. --double opts into the
    // taskset3 "doubled start" quirk ({A,A,B,...}) for comparison only.
    bool perCand = false, doubleStart = false, ageOnly = false, dumpBest = false;
    for (int i = 2; i < argc; ++i)
    {
        std::string a = argv[i];
        if (a == "--per-candidate") perCand = true;
        else if (a == "--double") doubleStart = true;
        else if (a == "--age-only") ageOnly = true;   // select best by data age alone
        else if (a == "--dump-best") dumpBest = true;  // print best DAG's arrangement edges
    }

    int nt, nproc;
    in >> nt >> nproc;
    std::vector<int> period(nt);
    std::vector<float> wcet(nt), bcet(nt);
    for (int i = 0; i < nt; ++i) in >> period[i] >> wcet[i] >> bcet[i];

    int ne; in >> ne;
    std::vector<std::pair<int, int>> edges(ne);
    for (int i = 0; i < ne; ++i) in >> edges[i].first >> edges[i].second;

    int np; in >> np;                       // same-period precedence edges
    std::vector<std::pair<int, int>> precs(np);
    for (int i = 0; i < np; ++i) in >> precs[i].first >> precs[i].second;

    int nc; in >> nc;
    std::vector<Chain> chains(nc);
    for (int c = 0; c < nc; ++c)
    {
        int len; in >> len >> chains[c].max_age >> chains[c].max_react;
        chains[c].ids.resize(len);
        for (int j = 0; j < len; ++j) in >> chains[c].ids[j];
    }

    // ---- build the task set with the upstream API ----
    auto t_build0 = Clock::now();
    MultiRateTaskset ts;
    std::vector<std::shared_ptr<MultiNode>> mn(nt);
    for (int i = 0; i < nt; ++i)
    {
        mn[i] = ts.addTask(static_cast<unsigned>(period[i]), wcet[i], "R" + std::to_string(i));
        mn[i]->bcet = bcet[i];
    }
    for (const auto& e : edges)
        ts.addDataEdge(mn[e.first], mn[e.second], 0);
    for (const auto& p : precs)
        ts.addPrecedenceEdge(mn[p.first], mn[p.second]);
    double t_build = ms_since(t_build0);

    // ---- generation: createBaselineDAG + createDAGs (their 4-stage) ----
    auto t_gen0 = Clock::now();
    ts.createBaselineDAG();
    const std::vector<DAG>& dags = ts.createDAGs();
    double t_gen = ms_since(t_gen0);

    // ---- evaluation + selection: per candidate, latency + schedulability ----
    auto t_eval0 = Clock::now();
    double best_cost = std::numeric_limits<double>::max();
    int best_idx = -1, feasible = 0, schedulable = 0;
    double best_age = 0, best_react = 0;

    for (size_t k = 0; k < dags.size(); ++k)
    {
        const DAG& dag = dags[k];
        bool sched = scheduling::scheduleDAG(dag, static_cast<unsigned>(nproc));
        if (sched) ++schedulable;

        double cost = 0, sum_age = 0, sum_react = 0;
        bool ok = sched;
        for (const auto& ch : chains)
        {
            if (ch.ids.size() < 2)             // single-task chain: no inter-task latency
                continue;
            std::vector<unsigned> dc;
            dc.reserve(ch.ids.size() + 1);
            if (doubleStart)
                dc.push_back(ch.ids.front());      // taskset3 "doubled start" quirk
            for (unsigned id : ch.ids) dc.push_back(id);
            LatencyInfo li = dag.getLatencyInfo(dc);
            cost += li.maxLatency + li.reactionTime;   // default cost = age + reaction
            sum_age += li.maxLatency; sum_react += li.reactionTime;
            if (li.maxLatency > ch.max_age + 1e-6 || li.reactionTime > ch.max_react + 1e-6)
                ok = false;
        }
        if (ageOnly) cost = sum_age;            // select purely by data age
        if (ok && cost < best_cost)
        {
            best_cost = cost; best_idx = static_cast<int>(k);
            best_age = sum_age; best_react = sum_react;
        }
        if (perCand)
            std::cout << "cand " << k << " " << sum_age << " " << sum_react
                      << " " << (sched ? 1 : 0) << "\n";
    }
    double t_eval = ms_since(t_eval0);

    std::cout << "dags " << dags.size() << "\n";
    std::cout << "schedulable " << schedulable << "\n";
    std::cout << "feasible " << (best_idx >= 0 ? 1 : 0) << "\n";
    std::cout << "build_ms " << t_build << "\n";
    std::cout << "gen_ms " << t_gen << "\n";
    std::cout << "eval_ms " << t_eval << "\n";
    std::cout << "total_ms " << (t_build + t_gen + t_eval) << "\n";
    std::cout << "best_cost " << (best_idx >= 0 ? best_cost : -1) << "\n";
    std::cout << "best_age " << best_age << "\n";
    std::cout << "best_react " << best_react << "\n";

    // ---- structural dump: the chosen arrangement's cross-task job edges ----
    // Reconstruct the pre-reduction, dummy-free data edges of the winning DAG
    // from its permutation (LOCAL upstream patch records dagPerms_). Printed as
    // "BESTEDGE <fromShortName> <toShortName>" where shortName = "<taskId>_<inst>"
    // and taskId is 1-based in the upstream (id 0 = start).
    if (dumpBest && best_idx >= 0)
    {
        std::vector<MultiEdge> me = ts.getEdges();        // mutable copy (translateToEdges is non-const)
        const std::vector<int>& perm = ts.getDagPerms().at(best_idx);
        for (size_t n = 0; n < me.size(); ++n)
        {
            auto choices = me[n].translateToEdges();
            const std::vector<Edge>& chosen = choices.at(perm[n]);
            for (const Edge& e : chosen)
                if (e.from->groupId != e.to->groupId)     // cross-task only
                    std::cout << "BESTEDGE " << e.from->shortName
                              << " " << e.to->shortName << "\n";
        }
    }
    return 0;
}
