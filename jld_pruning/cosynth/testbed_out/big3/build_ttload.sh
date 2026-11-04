#!/bin/bash
# build_ttload.sh  (inside ttdev on ES2 / ES3; ES1 uses /exp/distributed_tt/ws)  -- 10-25
# Rebuild tt_load from /tmp/tt_load.cpp (docker cp'd there) with colcon, keeping the previous binary as tt_load.bak_<date>.
# Never es_build.sh / rs_build.sh (they overwrite the patched chain_node.sh).
set -e
WS=${WS:-/ws}
PKG=$(grep -o '<name>[^<]*' $WS/src/dist_pkg/package.xml | head -1 | cut -c7-)
BIN=$WS/install/$PKG/lib/$PKG/tt_load
[ -f $BIN ] && cp -n $BIN $BIN.bak_$(date +%m%d) || true
cp /tmp/tt_load.cpp $WS/src/dist_pkg/src/tt_load.cpp
source /opt/ros/humble/setup.bash; source /opt/autoware/setup.bash 2>/dev/null || true
cd $WS && colcon build --packages-select $PKG --cmake-args -DCMAKE_BUILD_TYPE=Release 2>&1 | tail -5
ls -la $BIN
$BIN 2>&1 | head -2 || true
