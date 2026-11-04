
p = "/ws/chain_node.sh"; s = open(p).read()
old = "ndt_scan_matcher.param.yaml $LOGARG \
"
if "particles_num" in s:
    print("already")
else:
    assert s.count(old) == 1, s.count(old)
    s = s.replace(old, "ndt_scan_matcher.param.yaml -p=initial_pose_estimation.particles_num:=50 \
   -p=initial_pose_estimation.n_startup_trials:=25 -p=score_estimation.converged_param_nearest_voxel_transformation_likelihood:=1.5 $LOGARG \
")
    open(p, "w").write(s); print("ndt role patched")
