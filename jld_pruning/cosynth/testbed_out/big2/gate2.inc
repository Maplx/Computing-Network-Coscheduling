 gate2) exec $RT $L/tt_load /opt/autoware/lib/libvehicle_cmd_gate_node.so VehicleCmdGate $2 $3 \
   --params-file=$GP --params-file=$VI -p=check_external_emergency_heartbeat:=false -p=use_start_request:=false $LOGARG \
   /input/auto/control_cmd:=/tt/control_cmd /input/gate_mode:=/tt/gate_mode /input/engage:=/tt/engage \
   /input/operation_mode:=/system/operation_mode/state /input/mrm_state:=/tt/mrm_state \
   /input/steering:=/vehicle/status/steering_status /input/auto/gear_cmd:=/control/command/gear_cmd \
   /input/auto/turn_indicators_cmd:=/tt/turn_cmd /input/auto/hazard_lights_cmd:=/tt/hazard_cmd \
   /output/control_cmd:=/tt/gate_cmd ;;
