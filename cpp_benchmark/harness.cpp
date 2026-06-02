// Benchmark harness for the upstream C++ matrix DAG analysis
// (github.com/mive93/multi-rate-DAG, GPLv2). Reuses their *actual* DAG class
// (Eigen-backed boolean/max-plus matrices) and times the matrix-heavy ops on a
// DAG exported by our Python WATERS benchmark, so the C++ matrix backend and
// our Python graph backend run on the IDENTICAL DAG.
//
// Ops timed (their code, DAG.cpp):
//   cycle   : DAG::isCyclic()            -- state propagation  T^k
//   reach   : DAG::createMats()          -- transitive closure (T|I)^ceil(log2 n)
//   longest : DAG::checkLongestChain()   -- maxProduct longest WCET path
//   reduce  : createMats()+transitiveReduction()  (closure + T - T*T*Aᵀ)
//
// Input file format (produced by compare.py):
//   <n> <period>
//   <id> <wcet> <bcet> <offset> <deadline>      x n   (ids 0..n-1; 0=S, 1=E)
//   <m>
//   <from> <to>                                  x m
//
// Output: "key value" lines parsed by compare.py.

#include <algorithm>
#include <chrono>
#include <fstream>
#include <functional>
#include <iostream>
#include <memory>
#include <string>
#include <vector>

#include "DAG/DAG.h"
#include "DAG/Edge.h"
#include "DAG/Node.h"

using Clock = std::chrono::high_resolution_clock;

static double ms_since(Clock::time_point t0)
{
    return std::chrono::duration<double, std::milli>(Clock::now() - t0).count();
}

struct DagData
{
    int n = 0;
    double period = 0;
    std::vector<double> wcet, bcet, offset, deadline;
    std::vector<std::pair<int, int>> edges;
};

static DagData read_dag(const std::string& path)
{
    std::ifstream in(path);
    DagData d;
    in >> d.n >> d.period;
    d.wcet.resize(d.n); d.bcet.resize(d.n);
    d.offset.resize(d.n); d.deadline.resize(d.n);
    for (int i = 0; i < d.n; ++i)
    {
        int id;
        in >> id >> d.wcet[id] >> d.bcet[id] >> d.offset[id] >> d.deadline[id];
    }
    int m;
    in >> m;
    d.edges.reserve(m);
    for (int i = 0; i < m; ++i)
    {
        int a, b;
        in >> a >> b;
        d.edges.emplace_back(a, b);
    }
    return d;
}

// Build the upstream DAG with uniqueId == file id (0=start, 1=end, 2..=jobs).
static DAG build_dag(const DagData& dd)
{
    DAG d(static_cast<unsigned>(dd.period));
    auto start = d.getStart();   // uniqueId 0
    auto end = d.getEnd();       // default uniqueId 10000 -> remap to 1
    end->uniqueId = 1;

    std::vector<std::shared_ptr<Node>> by_id(dd.n);
    by_id[0] = start;
    by_id[1] = end;
    start->wcet = dd.wcet[0]; start->bcet = dd.bcet[0];
    start->offset = dd.offset[0]; start->deadline = dd.deadline[0];
    end->wcet = dd.wcet[1]; end->bcet = dd.bcet[1];
    end->offset = dd.offset[1]; end->deadline = dd.deadline[1];

    std::vector<std::shared_ptr<Node>> jobs;
    for (int k = 2; k < dd.n; ++k)
    {
        auto nd = std::make_shared<Node>();
        nd->wcet = dd.wcet[k]; nd->bcet = dd.bcet[k];
        nd->offset = dd.offset[k]; nd->deadline = dd.deadline[k];
        nd->uniqueId = k; nd->groupId = 1;
        by_id[k] = nd;
        jobs.push_back(nd);
    }
    d.addNodes(jobs);

    std::vector<Edge> edges;
    edges.reserve(dd.edges.size());
    for (const auto& e : dd.edges)
        edges.emplace_back(by_id[e.first], by_id[e.second]);
    d.addEdges(edges);
    return d;
}

static double best(int reps, const std::function<void()>& fn)
{
    double b = 1e300;
    for (int r = 0; r < reps; ++r)
    {
        auto t0 = Clock::now();
        fn();
        b = std::min(b, ms_since(t0));
    }
    return b;
}

int main(int argc, char** argv)
{
    if (argc < 2)
    {
        std::cerr << "usage: bench <dagfile>\n";
        return 1;
    }
    DagData dd = read_dag(argv[1]);
    int n = dd.n;
    int reps = std::max(3, std::min(300, 5000000 / (n * n + 1)));

    DAG d = build_dag(dd);

    // cycle: isCyclic() rebuilds the matrix internally each call
    bool cyc = false;
    double t_cycle = best(reps, [&] { cyc = d.isCyclic(); });

    // reach: full transitive closure
    double t_reach = best(reps, [&] { d.createMats(); });

    // longest: needs dagMatrix_ (createMats already ran)
    d.createMats();
    bool lok = true;
    double t_longest = best(reps, [&] { lok = d.checkLongestChain(); });

    // reduce: closure + transitive reduction (mutating -> fresh DAG each rep)
    int reduced_edges = 0;
    double t_reduce = best(reps, [&] {
        DAG c = build_dag(dd);
        c.createMats();
        c.transitiveReduction();
        reduced_edges = static_cast<int>(c.getNumEdges());
    });

    std::cout << "n " << n << "\n";
    std::cout << "e " << dd.edges.size() << "\n";
    std::cout << "reps " << reps << "\n";
    std::cout << "cycle " << t_cycle << "\n";
    std::cout << "reach " << t_reach << "\n";
    std::cout << "longest " << t_longest << "\n";
    std::cout << "reduce " << t_reduce << "\n";
    std::cout << "reduced_edges " << reduced_edges << "\n";
    std::cout << "is_cyclic " << (cyc ? 1 : 0) << "\n";
    std::cout << "longest_ok " << (lok ? 1 : 0) << "\n";
    return 0;
}
