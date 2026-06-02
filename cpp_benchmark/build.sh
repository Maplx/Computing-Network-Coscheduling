#!/usr/bin/env bash
# Fetch dependencies and build bench.exe (the upstream C++ matrix harness).
# Requires: git, a C++14 compiler (g++ tested with MinGW-W64 8.1).
set -e
cd "$(dirname "$0")"

# 1) upstream C++ implementation (Verucchi et al., GPLv2) and Eigen headers
[ -d upstream ] || git clone --depth 1 https://github.com/mive93/multi-rate-DAG upstream
[ -d eigen3 ]   || git clone --depth 1 https://gitlab.com/libeigen/eigen.git eigen3

# 2) compile harness + the full upstream source (minus their main.cpp), -O2.
#    `-include compat.h` shims two SSE intrinsics missing on MinGW g++ < 9.
g++ -O2 -DNDEBUG -std=c++14 -Wno-int-in-bool-context -include compat.h \
    -I"upstream/src" -I"." \
    harness.cpp \
    upstream/src/DAG/DAG.cpp upstream/src/DAG/Edge.cpp upstream/src/DAG/MaxProduct.cpp \
    upstream/src/MultiRate/MultiNode.cpp upstream/src/MultiRate/MultiEdge.cpp \
    upstream/src/MultiRate/MultiRateTaskset.cpp upstream/src/MultiRate/DummyNodes.cpp \
    upstream/src/Evaluation/Evaluation.cpp upstream/src/Evaluation/Scheduling.cpp \
    upstream/src/VariableTaskSet/VariableTaskSet.cpp upstream/src/VariableTaskSet/VariableMultiEdge.cpp \
    -o bench.exe

echo "built bench.exe"

# 3) end-to-end "find optimal DAG" harness (synth.cpp), same upstream sources.
g++ -O2 -DNDEBUG -std=c++14 -Wno-int-in-bool-context -include compat.h \
    -I"upstream/src" -I"." \
    synth.cpp \
    upstream/src/DAG/DAG.cpp upstream/src/DAG/Edge.cpp upstream/src/DAG/MaxProduct.cpp \
    upstream/src/MultiRate/MultiNode.cpp upstream/src/MultiRate/MultiEdge.cpp \
    upstream/src/MultiRate/MultiRateTaskset.cpp upstream/src/MultiRate/DummyNodes.cpp \
    upstream/src/Evaluation/Evaluation.cpp upstream/src/Evaluation/Scheduling.cpp \
    upstream/src/VariableTaskSet/VariableTaskSet.cpp upstream/src/VariableTaskSet/VariableMultiEdge.cpp \
    -o synth.exe

echo "built synth.exe"
