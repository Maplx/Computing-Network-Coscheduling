# 在 TSN testbed 上验证方法的实验计划（草案，2026-10-19）

依据：`Remote Runbook.md`（10-19 复核版）。目标：用 testbed 上真实的 task 集和拓扑作为输入，
用我们的方法算出 JLD 集合、计算 schedule、帧发送时刻和 GCL，部署到 testbed 上跑，
用日志算出每个 sink job 的实际 data age 和实际读到的 producer job，验证
(1) 输出的 JLD 集合在真实运行里被实现（rd ≥ Ψ），(2) 每条链的 data age ≤ L，
(3) FIFO 效应确实存在、check 的判断是对的。

---

## 1. 把 testbed 翻译成论文的输入

### 平台
- ECU = ES1 / ES2 / ES3；CU = 各节点独占的核（ES2: core 2,3；ES1: core 2,3,4；ES3: core 2,3,4）。
  每个 task 独占一个 CU ⇒ 计算侧没有 (S2) 冲突。想要有 CU 冲突，可以把两个节点 `taskset` 到同一个核。
- 交换机：8 台 DE-IP 链状；路由固定：
  ES2→ES1 经 .1→.3→.5→.7→.8→.6→.4→.2（8 跳），ES1→ES3 经 .2→.4→.6→.8（4 跳），
  ES3→ES1 经 .8→.6→.4→.2（4 跳），ES3→ES2 经 .8→.7→.5→.3→.1。
- 队列：`tsn-tag.service` 把所有流量打成 VLAN 1 / PCP 6 ⇒ **所有 flow 同一个队列**。
  ES2→ES1（predicted objects）和 ES3→ES1（odometry 反馈）在 .8→.6、.6→.4、.4→.2 三个出端口
  **同队列共用**，帧长还不一样（5.8 KB × 4 片 vs 几百字节）——这就是论文 Rule 2 的场景。
- 时钟：gPTP，offset 几十 ns，可以直接跨机比较时间戳。

### 应用（8 个 Autoware 节点）
| task | ECU/core | T (ms) | C (取 p99 exec + 余量) |
|---|---|---|---|
| tracker | ES2/2 | 100 | 日志里取 |
| prediction | ES2/3 | 100 | 日志里取 |
| cruise | ES1/2 | 100 | |
| smoother | ES1/3 | 100 | p99 ≈ 3.7 ms |
| validator | ES1/4 | 100 | |
| controller | ES3/2 | 30 | |
| gate | ES3/3 | 100 | |
| simulator | ES3/4 | 25 | |

H = 300 ms。边：
- 本地边：tracker→prediction (ES2)，cruise→smoother→validator (ES1)，controller→gate→simulator (ES3)。
- 远程边：prediction→cruise（5.8 KB，4 帧，8 跳），validator→controller（8.1 KB，6 帧，4 跳），
  simulator→controller / simulator→cruise 等反馈（odometry，小帧，25 ms）。
- c_e：每跳的传输时间取整条消息的线上时间（5.8 KB ≈ 48 µs，8.1 KB ≈ 66 µs）+ 每跳 store-and-forward；
  多片消息按"一帧、长度为总和"建模是保守的。DDS 软件开销（≈ 22 µs + 载荷相关）算进 producer 的 C 或第一跳前的固定延迟。
- 链和界：
  - E1 = tracker→prediction→cruise→smoother→validator→controller→gate→simulator（多速率 100…30…25）
  - E2 = simulator→controller（25→30，反馈环）
  - E3 = simulator→cruise（25→100）
  - L 先取让 θ 非平凡的值（例如 E1 150 ms，E2 60 ms，E3 150 ms），然后做一个 L 的扫描。

### 让 testbed 服从论文模型要做的改动（原则：改 testbed，不改模型；10-19 上机核实后更新）
实地核实（三台 ES，只读）：TSN 网卡 enp1s0 三台都是 **Intel I210**（igb，板载 I219 是另一块卡），
支持硬件 launch time；三台都已经有 `tsn-launchtime.service` 装的 mqprio（3 个 TC，skb prio 5→TC0、7→TC1、其余→TC2）
加两条 **ETF offload** 队列；gPTP 三台 active，offset 十几到几百 ns；MTU 1500；DE-IP 限制 cycle ≤ 16 ms、320 ns 粒度、
gate mask 按 class（可以每个队列单独开窗）；日志已有每个 job 的 planned/start/end 和带 cycle id 的到达记录。

1. **ECU 的发送时刻由 schedule 决定**（硬件支持已有）。现在节点一 publish 就发（DDS 不设 SO_TXTIME）。
   改法：root qdisc 换成 `taprio` 的 txtime-assist 模式（`flags 0x1`），子 qdisc 用现成的 ETF offload；
   tc filter 按目的主机 `skbedit priority` 把每条 flow 分到自己的 TC，taprio 的 per-TC 窗口 = 我们算出的发送时刻，
   由网卡 launch time 精确放行。运行时配置、可恢复；不需要改 Autoware。
2. **队列 q_e 由我们指定**。`tsn_tag.sh` 现在对所有 peer 都 `priority 6`；改成按 peer 给不同 PCP 即可，
   交换机 PCP→TC 是恒等映射（RESULTS 里已读出）。
3. **一个 producer job 一帧**：不改硬件，4 片按一个 c_e = 4 × 12 µs ≈ 48 µs 的长帧建模，每跳 store-and-forward 整段
   （真实是逐片流水，模型偏保守）。
4. **本地边 = 寄存器**。ROS 2 订阅 QoS override 成 keep-last 1。
5. **固定软件延迟作为常数进模型**：DDS 收/发各 ≈ 22 µs 并进 producer 的 C 和最后一跳的 c_e，交换机每跳 ≈ 1.5 µs 并进 c_e。
6. **GCL 周期 ≤ 16 ms 是 DE-IP 的硬件限制**。H 不必是 300 ms——那只是现在表里 100/30/25 的 lcm，周期由我们定。
   两种处理：(a) 实验 task 集的周期取成 H ≤ 16 ms；(b) 保留 100 ms 级周期，GCL 周期取 10 ms 或 5 ms
   （`gcl_window.py` 已要求 cycle 整除 100 ms，用的就是 10 ms 一窗），求解时加"帧在该端口的开始时刻 mod cycle 落在窗口内"。
   `tsn_merge.exact` 目前没有 (b) 的约束，要加；`gcl_window.py` 要扩成按 class、每周期多窗。

其余本来就一致：`tt_load` 按表释放 = time-triggered table；一核一节点 + `chrt -f` 同优先级 = 非抢占；
gPTP = 同步时钟；反馈边 = latest-available。另有 `tt_gate`（按 header stamp 选 "newest + jld_offset" 那个 job），
可用来强制或核对 consumer 读到的 producer job。

### 上机备忘（10-19）
- 从这台机器直连：`ssh ubuntu@100.73.13.77`（ES1；tailnet ssh 策略是 check，首次要在浏览器批准，或把策略改成 accept），
  `ssh root@100.82.143.113`（ES2）、`ssh root@100.101.106.88`（ES3）——root 公钥已装，直接进。
- ES1 上 `es.py` 要用 `/home/ubuntu/anaconda3/bin/python3`（系统 python3 没有 paramiko）；它在远端以 root 执行。
- ES1 的 `ttdev`、`ttnet`、`dds_talker`、`autoware_devel` 容器都在跑；ES3 上有别人的 weaviate/mongo，不碰。

---

## 2. 要先补的代码（离线部分）
- `tsn_merge.Instance` 已经能表达 task/flow/local；需要：
  - Generate（sink→source 的构造）接到 `Checker` 上，支持 8 任务链（现在只有两任务的原型）。
  - `exact()` 加：第一跳 = job 完成 + 固定延迟；可选的 5 ms gate 周期约束；输出每个端口每个队列的窗口。
  - 一个导出脚本：schedule → testbed 的 `tables/<name>.csv`（`host,role,table,jld_offset,extra`，
    `table` 列写成 `H:o1,o2,...`，H=300，offset 取我们算出的 job 开始时刻，按 (release 起) 取整到 ms；
    注意 host 名用 `cnc/es2/rs`）；以及 → `gcl_window.py window ...` 的命令行。
- 一个分析脚本：从 `logs/dag/<TAG>/` 的各节点 CSV（`planned_ns,start_ns,end_ns`）和 observer/harness 的到达记录
  （带 cycle id 的 arrivals）重建每个 consumer job **实际读到的 producer job**（rd：开始前最后到达的那条消息），
  沿链回溯得到 job chain，算 DA = end(sink) − start(source)，和 L、和论文的解析上界 d − r_γ 比较；同时核对 rd ≥ Ψ。
  这一步不依赖 Autoware 消息里有没有传 stamp，只用到达时刻和开始时刻。

---

## 3. 实验（按风险从低到高）

### E-A 复现基线（半天）
按 runbook 跑一次 `dag8_obs`，确认 jitter 3–7 µs、0 miss、到达时刻 25.4/41.1/55.3 ms。
同时从日志取每个节点的 exec p99 作为 C，取两条远程边的 NIC→NIC 延迟（新拓扑下重测，runbook 里的数字是旧拓扑的）。
用分析脚本在这个基线上算一遍 rd 和 DA：这就是"手排 schedule 的 data age"，后面做对照。

### E-B 我们的 schedule，gate 全开（1 天）
离线：Generate + Check + exact 得到 JLD 集合 Ψ 和 start times；导出 tables；gate 保持全开。
部署、跑 60 s、分析。验收：
- 每个 consumer job 的 rd ≥ Ψ（JLD 集合被实现）；
- 每条链每个 sink job 的 DA ≤ L；实测 DA 和解析上界 d − r_γ 的差距（上界有多松）；
- 0 data miss、jitter 正常。
做 L 的扫描（3–4 个值）：L 越小 Ψ 越强、offset 越靠后；记录每个 L 下 Generate 分支数、check 拒绝数、exact 时间。

### E-C FIFO 效应（1–2 天，要动 gate，先和另一位同学协调）
目的：证明 check 的 Rule 2 判断在真实硬件上成立。
- 找一个 check 判定为 "FIFO-only 不可调度" 的 JLD 集合：让 odometry（ES3→ES1，小帧）的 consumer 用一条紧的 JLD，
  并让 predicted objects（ES2→ES1，大帧）比它稍早到达 .8→.6 的队列。free-order 模型下小帧可以超车、JLD 可实现；
  TSN 下小帧排在大帧后面、晚 ≈ 4 × 12 µs × 跳数 到达。
- 让两帧"同时在队列里等"：用 `gcl_window.py` 在 .8→.6（以及 .6→.4、.4→.2）装 5 ms 周期的窗口，
  窗口在两帧到达之后才打开，这样 FIFO 顺序 = 到达顺序，效应可控且可复现。
- 对照：(i) 按 free-order 模型算出的 schedule（会被 check 拒绝）部署 → 预期 consumer 读到旧数据、DA 超界；
  (ii) 我们的 schedule（check 通过）部署 → 预期 OK。用 tcpdump 双端抓包核对两帧在每个端口的顺序。
- 结束后 `gcl_window.py allopen` 恢复，并把另一位同学的配置还回去（先 `tsntool st rdocl` 存档）。

### E-D 协同合成的 GCL（可选，E-C 之后）
用 5 ms 周期约束重新求解，让求解器给出每个端口的窗口相位，部署窗口 + tables，验证帧都落在窗口内、DA 仍 ≤ L。
这和 runbook §9 的"固定 GCL 只重排计算"正好是一组对比：同一工作负载变化下，固定 GCL 的代价（E2 的 +4.7 ms）vs 重新合成 GCL。

### E-E 计算侧冲突（可选）
把 smoother 和 validator `taskset` 到同一个核，让 (S2) 在 CU 上也起作用，重复 E-B。

---

## 4. 操作上的硬约束（来自 runbook）
- 一切从 ES1 跑；tables 必须推到 ES2/ES3 的 `/ws/tables/`；每次跑前做 §4.0 preflight 和 §4.4 的 RT 设置（会过期）。
- 交换机：一次只连一台、有停顿；动 gate 前先 dump；跑完恢复全开；和另一位同学协调。
- ES3 共享，不要碰别人的进程。
- 结果 CSV 只增不改，新实验新文件名；图表文字用英文。

## 4b. 已完成：E-B 第一次真机运行（2026-10-19，tag `TBJLD1`，gate 全开，帧在 job 完成时发送）
- 工具：`testbed_pipeline.py`（实例 + Generate + CP-SAT + 导出表）、`analyze_testbed.py`（从日志重建实际读到的
  producer job 和 data age）、`testbed_out/run_tb.sh`（runbook §4.3–4.5 一键：RT 设置 + 运行）。
- 实例：H = 100 ms；周期 dag/track/pred/cruise/vs/pv/gate 100、ctrl 50、sim 25；WCET 取日志 max 向上取整到 ms
  （1/2/1/2/5/2/3/1/1）；流 f_obj 19 µs×9 跳、f_pred 50×9、f_traj 69×5、f_odom 22×5（每跳含 2 µs 交换机处理），
  全部 PCP 6；DDS 发/收各 25 µs，收端再加 300 µs guard；链 E1 = dag→…→sim（L 150）、E2 = sim→ctrl（50）、
  E3 = sim→cruise（100）；**DA 判据用 ≤ L，θ = ⌈(d−L)/T_1⌉**（论文现在的 ⌊·⌋+1 对应 < L，待统一）。
- Generate：25 个节点、20 次 check、1 次拒绝（ctrl_1 要读 sim_2 与 E1 让 sim_2 读 gate_0 ← ctrl_1 成环）、
  1 个极小集合（13 条 JLD）。CP-SAT OPTIMAL，独立 verify 通过。表：track 2、pred 4、cruise 6、vs 8、pv 13、
  ctrl 16/51、gate 19、sim 0/25/50/75 ms。
- 真机 60 s：车辆行为与基线一致（开到 13 m、障碍前停）；release jitter p99 ≤ 8 µs（sim 第 0 周期启动时一次 45 ms，已剪）；
  **13 条 JLD 在全部周期里都被实现**（第三次运行 `TBJLD3` 在 ES2 上也加了 observer：e_tp 直接核对，
  f_obj 通过 tracker 输出携带的 harness stamp 核对，617/617）；
  **实测 DA：E1 min 25.2 / median 50.4 / max 100.6 ms（界 150；模型预测 26/51/76/101）、E2 max 22.7（界 50）、
  E3 max 8.1（界 100），0 违例**。ctrl 单次 exec 6.7 ms 超过假设的 3 ms WCET，但仍在 deadline 内，DA 界不受影响。
- 日志：ES1 `logs/dag/TBJLD1/`。

## 4c. 已完成：带 GCL 的运行（2026-10-19 下午，`TBJLD4`–`TBJLD7`）
- **失败的两次（TBJLD4/5，窄窗口 [t−400 µs, t+len+200 µs]，5 ms 周期）**：ES1↔ES3 的 DDS 流量在 10–30 s 后停掉、
  TBJLD4 里 pred 根本到不了 ES1。根因：**DE-IP 每个 class 队列只存 31 帧**（实测：向关闭的 gate 打 k 帧的 burst，
  收到的恰好是 min(k, 31)，1514 B 和 200 B 都一样；交换机的 `tx_errors` 就是 `ethtool -S` 的 `Q DROP`，增量 2792 =
  Σ max(0, k−31)）。主机没有出口整形：帧在 job 开始到结束之间任意时刻发出、多片报文、observer 的副本、DDS 控制报文，
  全在 gate 关闭期涌进队列 → 溢出 → DDS 重传雪崩。
- **修正：窗口覆盖帧可能出现的整个区间** `[t_hop − (WCET_src + 150 µs), t_hop + len + 200 µs]`
  （`testbed_out/make_gcl.py`，`--cycle`、`--shift` 选项；`gcl_sched.py install|show|allopen`）。
  交换机原始状态是 **GatesEnabled: NO**（runbook 里"800 µs 周期的别人的表"已不存在），结束后用 `tsntool st disable`
  恢复，不是 all-open。
- **结果（分析脚本已改成逐边按实际读到的 job 回溯 E1；原来的 harness-stamp 捷径走的是轨迹输入而不是物体路径，
  cruise 读旧 pred 也看不出来）**：

  | 运行 | GCL | JLD 实现 | E1 max / 150 | E2 max / 50 | E3 max / 100 | 违例 |
  |---|---|---|---|---|---|---|
  | TBJLD3 | 全开 | 13/13 全 100 % | 98.4 ms | 18.4 | 7.5 | 0 |
  | TBJLD6 | 算出的窗口 | 13/13 全 100 % | 98.7 ms | 18.4 | 7.5 | 0 |
  | TBJLD7 | 同窗口平移 2.5 ms | f_pred(0→0) 0/358 | 198.5 ms | 18.4 | 7.5 | 715 |

- 相位扫描（ES1→ES3，宽窗口下）：发在关闭期的帧最多等 1.8 ms，其余 ≈ 直通；各交换机 gate 相位相对主机时间的偏差
  没有逐台测（单端口探测被取消），TBJLD6 跑通说明偏差小于窗口余量。

## 4d. 已完成：14 任务 / 16 流的实例（2026-10-19 晚，`TBBIG1`–`TBBIG5`）
- 要求（用户）：只用 Autoware 自带组件、保留 8 台交换机、流至少七八条、任务图必须无环。
  **无环的办法：仿真器当作车**——它发出的传感器数据（odometry、accel、steering、gear report）是源任务 `veh`，
  gate 发给它的指令是执行器输出，不算数据边。
- 新增 5 个真实组件（输入都是已有话题）：`olf` object_lanelet_filter（ES3 c3）、`sf` stop_filter（ES1 c2）、
  `sd` shift_decider（ES1 c4，10 Hz 定时器 ⇒ T=100）、`cv` control_validator（ES2 c4）、`pe` planning_evaluator（ES3 c4）。
  改动：harness 发 `/autoware/state` DRIVING、`--no-gear`（gear 由 sd 发）、`OBS_TOPICS` 环境变量加任意话题的
  generic 订阅（只记到达时刻）；sim 的里程计改名 `/tt/odom_raw` → sf → `/localization/kinematic_state`；
  tracker 输入 `/tt/objects_filtered`；`chain_node.sh` 新角色 olf/sf/sd/cv/pe（remap 必须写绝对名，`~/` 会被 shell 展开成
  `/root/`）。三台重编译（ES1 容器 colcon；ES2 `es_build.sh`；ES3 `rs_build.sh` + tarball）。
  冒烟 `TBBIG1/2`：新组件 exec p99（µs）olf 104、sf 140、sd 92、cv 299、pe 420 ⇒ WCET 各取 1 ms。
- 实例：14 任务、16 流（f_obj 2000 B、f_olf 2000、f_pred 5800、f_traj/f_traj_pe/f_traj_cv 8100、f_odom 750、
  f_accel 350、f_gear 60、f_ctrl 150、f_sd 60、f_sf_ctrl/f_sf_pe/f_sf_cv 750、f_ptraj 4500、f_pred_pe 5800）、7 条本地边、
  9 条链，L = 链上不同周期之和：E1 dag→olf→track→pred→cruise→vs→pv→ctrl→gate 150；E2 veh→sf→ctrl→gate 175；
  E3 veh→sf→cruise→…→gate 175；E4 veh→sd→gate 175；E5 ctrl→sd→gate 150；E6 pv→ctrl→cv 150；E7 veh→sf→pe 125；
  E8 pred→pe 100；E9 veh→cruise→…→gate 175。图 `testbed_out/dag_real_acyclic.png`。
- 流水线 `testbed_pipeline.py --big`（`make_instance_big/make_chains_big`，JSON 带 tasks/flows/chains，导出表带每个角色的
  环境变量）。两处修正：(1) Generate 遇到"前一条链已定的 entry 对后一条链不够强"原来静默死路，现在**抬高**该 entry
  （记 raised），完成后对非极小集合逐步**降低**到极小（记 lowered）；(2) 一个 job 有几条流时 send-at-finish 改成
  "完成后的 burst 窗口内"（等式对三条流不可行）。结果：121 节点、35 次 check、0 拒绝、2 个极小集合（14 条 JLD）；
  CP-SAT OPTIMAL、verify 通过。表：olf 2、track 4、pred 6、cruise 8、vs 10、pv 15、ctrl 18/50、gate 21、sim 0/25/50/75、
  sf 1/25/50/77、sd 54、cv 22、pe 8 ms。
- GCL：**10 ms 周期**（5 ms 时各端口窗口并集几乎全开），端口开放 14.5 %–82 %。
- 真机各 60 s（分析只取三台 observer 都已上线的周期，ES3 的 observer 比节点晚 ~15 s 入网）：

  | 运行 | GCL | JLD 实现 | 链 max DA (ms) / L | 违例 |
  |---|---|---|---|---|
  | TBBIG3 | 全开 | 14/14 全 100 % | E1 21.2/150，E2 21.2/175，E3 21.2/175，E4 71.2/175，E5 71.2/150，E6 7.4/150，E7 8.4/125，E8 2.4/100，E9 21.2/175 | 0 |
  | TBBIG4 | 算出的窗口 | 14/14 全 100 % | 与 TBBIG3 相同（差 < 0.1 ms） | 0 |
  | TBBIG5 | 同窗口平移 5 ms | f_pred 0/472，f_pred_pe 0/472，f_ptraj 3/472，其余 100 % | E1 max 421（18 次违例），E8 max 502（472/472 违例），E6 median 107 | 490 |

  模型预测的 DA（WCET 下）：E1 22、E2/E3 47、E4/E5 72、E6 8、E7 34、E8 3、E9 22 ms；实测更小的地方是实际执行比 WCET 短
  （sf_0 读到了 veh_0 而不是模型假设的 veh_{-1}）。
- **TBBIG4 的 Q DROP**：.1 p4 +25.7 k、.2 p4 +3.3 k（.1 p4 只开 14.5 %）。三台 observer 收到的报文数与 TBBIG3 完全相同，
  DA 不变，JLD 全部实现 ⇒ 丢的是 observer 的 DDS 控制/重传报文，不是应用数据。待改：observer 对 40 Hz 话题的可靠订阅
  制造了模型外的 class-6 流量。
- 文件：`testbed_out/tb_big_jld.{csv,json,log}`、`gcl_tb_big_wide{,_shift5000}.json`、`make_gcl.py`、`analyze_big.py`、
  `dag_real_acyclic.{png,py}`；ES1 `logs/dag/TBBIG1..5`，gate 存档 `logs/gcl/`。交换机已恢复 GatesEnabled: NO。
- **帧长实测（`TBBIG6`，ES1 上抓包 40 s，按方向/目的端口/周期相位聚类，取每条流报文的最大 UDP 长度）**：
  f_obj/f_olf 1588、f_pred/f_pred_pe 8636（原估 5800）、f_traj×3 14712（原 8100）、f_ptraj 4516、f_ctrl 168、f_odom 804、
  f_accel 452、f_gear 104、f_sd 988、f_sf×3 836。抓包还暴露一条漏建模的应用边 **f_ref：harness→pe 的参考轨迹 9268 B**
  （planning_evaluator 订阅 /tt/traj_ref），以及两条本地边 harness→cruise、veh→pe；都已加进 `make_instance_big`
  （17 流、9 本地边、26 边，仍无环）。harness 每周期还向 ES3 发 6 个约 100 B 的激励（operation mode、engage 等），
  是环境输入，不算数据边。
- **v2（实测帧长）重新合成**：JLD 集合不变（14 条）；帧变长让 E1 路径整体后移 1 ms：cruise 9、vs 11、pv 16、ctrl 19/50、
  gate 22、cv 23，sf 0/25/50/77；GCL 10 ms 周期，端口开放 15 %–75 %。旧表存为 `tb_big_jld_v1.{csv,json}`。
- **`TBBIG7`（v2 表 + v2 GCL，60 s，分析 398 个超周期）：14/14 JLD 每周期实现；9 条链 0 违例，max DA（ms）
  E1 22.2、E2 47.2、E3 47.2、E4 72.2、E5 72.2、E6 7.6、E7 33.4、E8 2.4、E9 22.2，与模型预测（23/48/48/73/73/8/34/3/23）
  相差 < 1 ms（sf_0 现在排在 0 ms，读到的是上一个 veh job，和模型一致）。每个 job 都在槽内；例外一次：veh 有一个 job
  晚了 19 ms 才开始（ES3 是共享机器），仍在 25 ms 周期内，分析窗口内的链未受影响。同核任务 0 次重叠。
  交换机已再次恢复 GatesEnabled: NO（`tools/disable_gates.py`）。这是汇报用的最终数据（`meeting_slides/10-21/`）。

## 4e. 已完成：两个流量类（PCP 7 / PCP 6，2026-10-19 晚，`TBBIG8`–`TBBIG11`）
- 用户要求：让流用两个队列，7 和 6。做法：
  - **队列按 consumer 任务定**（主机只能按目的端口分类，Cyclone 从临时端口发送）：控制任务 sf、sd、ctrl、gate 的输入
    走 PCP 7（f_traj、f_odom、f_gear、f_ctrl、f_sd、f_sf_ctrl，6 条），其余 11 条走 PCP 6。`make_instance_big` 里
    `Q7_CONSUMERS`，`Flow.queue`，JSON 带 queue。
  - **每个进程固定 Cyclone ParticipantIndex**（`PARTICIPANT_INDEX`，20–25，端口 = 7411 + 2·index；map loader 保持 auto），
    `make_cfg.py` 生成每进程 xml（`cfg/<host>/<role>.xml`，表的 extra 里 `CYCLONEDDS_URI=`），和每台主机的 tc 规则
    `tsn_q7_<host>.sh`（flower `dst_ip + udp dst_port` → `vlan push priority 7`，pref 1001…，默认 PCP 6 规则不动；`del` 撤销）。
  - **GCL 两个 class**：`make_gcl.py` 按 queue 分别算窗口（`ports[port] = {"6": [...], "7": [...]}`），`gcl_sched.py` 合成一条
    时间线，状态 0x3F/0x7F/0xBF/0xFF（class 0–5 常开）。没有 PCP 7 流经过的端口 class 7 全关。
- **踩的两个坑（都是真机才看得到的）**：
  1. `TBBIG8`：14.7 KB 的轨迹被 IP 分片，tc flower 看不到分片的 UDP 端口（flow dissector 不解析分片的端口，连首片也不解析），
     于是只有小报文拿到 PCP 7，大报文全落回 PCP 6、撞进为别的流开的窗口。**修法：Cyclone `MaxMessageSize 1450B` +
     `FragmentSize 1344B`，让 DDS 自己分片（DATA_FRAG），每个 UDP 报文都带端口、都能分类。**（顺带每帧 ≤ 1 个以太网帧。）
  2. `TBBIG9/10`：ES2 的节点始终发现不了 ES1 的参与者（ES1 观测到 pred/track/cv 为 0，`ros2 topic info` 从 ES1 看 pred 的
     publisher 数为 0），而纯 UDP 探测 ES2→ES1 在同样的 gate 下 6000/6000 全到。原因：peers 只写地址时 Cyclone 启动时向每个
     peer 主机探测 0..MaxAutoParticipantIndex(32) 个端口，三台 ≈ 100 个 SPDP 报文一次性涌出，撞上 ES2 出口 .1 p4（class 6 只开
     15 %）那 31 帧的队列，发现报文被丢；旧配置 Max=9 时只有 10 个探测所以没事。**修法：peers 写显式端口
     （每台主机每个参与者的发现端口 7410 + 2·index，含本机），一个参与者一个 ping；SPDPInterval 5 s。**
- **`TBBIG11`（两类 + 显式 peers + DDS 分片，60 s，472 个超周期）**：14/14 JLD 每周期实现；9 条链 0 违例，max DA（ms）
  E1 22.2、E2 47.2、E3 47.2、E4 72.2、E5 72.2、E6 7.3、E7 33.5、E8 2.5、E9 22.2（和单队列的 TBBIG7 一样）。线上核对：
  发往 ctrl、gate 端口的全部报文 PCP 7（6730/6794 个，最大 1440 B，没有 IP 分片），其余全部 PCP 6。
  .1 p4 的 Q DROP 仍在涨（observer 的 DDS 控制报文），应用报文无损。
- 结束时已恢复：17 个端口 GatesEnabled: NO，ES1/ES3 的 PCP 7 规则已删（`tsn_q7_*.sh del`）；进程 xml 和表留在主机上，
  下次直接用。

## 4f. 已完成：主机侧时间感知整形 + 卡顿根治 + 被动抓包测量（2026-10-19 深夜，`TBBIG12`–`TBBIG26`）
用户要求：（1）"主机这个肯定要做的"——schedule 里 ECU→交换机那一跳要在 testbed 上真正实现；（2）"彻底把这种卡顿出槽的情况杜绝"，
同时保持一核多任务（符合论文设定）；（3）不再做窗口全开/平移的对照运行。

### 主机侧整形（`testbed_out/make_host_tas.py` → `host_tas_<host>.sh on|off|show`）
- 每台主机 NIC 上一个 Linux `taprio`（软件门控，时钟 CLOCK_TAI，周期 100 ms，base time = 一个整秒 = tt_load 的超周期起点），
  三个 tc：class 7 → tc0（队列 0），class 6 → tc1（队列 1），其余 → tc2（队列 2–3，常开）。`make_cfg.py` 的 tc flower 规则同时
  `skbedit priority 7/3` 和 `vlan push priority 7/6`（class 6 用 skb 优先级 3，因为 Linux 把交互 TOS 映射到 6）。
- 窗口 = schedule 的第一跳时刻：`[s, s + len + 200 µs]`。早发的帧在本类队列里等到 s 再出；`DDS_TX` 从 25 改成 300 µs
  （第一跳 ≥ job 完成 + 300 µs，覆盖 DDS 发送开销和整形器），schedule 重新求解（起点基本不变）。
- **先试了硬件 launch time（taprio txtime-assist + I210 etf offload），放弃**：txtime-assist 给每个包（含 PTP）分配 launch time，
  etf 的 delta 过期会丢包（空闲核 C-state 唤醒 > 200 µs），且 etf offload 开关会复位网卡/PHC——ES1（grandmaster）的 ptp4l
  进入 FAULTY（"missing timestamp on transmitted peer delay response"）。软件 taprio 不碰 etf，PTP 正常。
- 安装/卸载都按 `tsn-gptp launchtime` 的顺序停/起 PTP（换 root qdisc 会删掉原来的 etf offload → 网卡复位 → PHC 偏 37 s）；
  先 ES1（GM）再 ES2/ES3，`tsn-gptp verify` 三台 PASS 后再跑。`off` = `tsn-gptp launchtime on`，恢复原来的 mqprio + etf。
- 实测出口时刻（探测帧，窗口 1300 µs 开）：ES1 1302–1303 µs；ES3 1303 或 +100 µs（空闲时 C-state，实验中有 pm_latency 盖住）。

### 卡顿根治（`TBBIG20`–`TBBIG26` 整段运行 0 出槽）
- `TBBIG21/22` 各出现一次 sf 晚启动 7.5 / 20 ms。用 `trace-cmd record -M 4e -e sched_switch -e sched_waking` 抓 ES1 任务核，
  `trace_window.py`/off-cpu 区间分析：**sf 主线程在一个 job 结束时以 D 状态（不可中断 I/O）切出 45 ms**——tt_load 的 job 日志是
  行缓冲（`setvbuf(_IOLBF)`），每个 job 结束都 `write()` 一行到 ext4 文件，被脏页/日志阻塞。
  **修法：`setvbuf(_IOFBF, 8 MB)`（mlockall 锁住），运行中不再有 write()，fclose 时一次写出。** 之后 `TBBIG23`–`26` trace 里 FIFO
  线程 D 状态切出 0 次，整段运行最大 start−planned ≤ 16 µs（veh 一次 297 µs，ES3 是共享机器）。
- 其它已到位的隔离：`confine_hk.sh`（systemd cpuset 把 user.slice/init.scope/所有服务限制在 housekeeping 核，ES1 `0,4`、ES2
  `0,1,5-9,13-15` 持久，ES3 `0,1` runtime）、workqueue cpumask、NIC 中断亲和、`mlockall`、warm-up、map 先加载、
  只有 job 线程 FIFO 80（DDS 线程普通优先级）、Cyclone `HeartbeatInterval 10ms`（ACK 在关闭的门上丢失时 writer 不再在 publish 里
  阻塞 100–200 ms）。C-state 不是原因（`pm_latency.py` 在运行期间已盖住）。
- 事件驱动的 Autoware 节点不是"每个 job 都发"：stop_filter 每收到一条 odometry 发一条，它 0 ms 的 job 没有新输入（每超周期 3 条，
  内容相同）；controller 由 30 ms 定时器发布，job 间隔 25/75 ms 时第二个 job 只有 2/3 的超周期发布（`f_ctrl(1→0)` 345/518）——
  `chain_node.sh` 加 `-p=ctrl_period:=0.02` 后 518/518。`analyze_cap.py` 的 expected 列按"该 job 有没有新输入"算（ctrl 例外，定时器）。

### 测量改成被动抓包（`run_tb_cap.sh` + `analyze_cap.py`，observer 节点全部去掉）
- 三台主机 `tcpdump -s 160 udp and dst host <self>`（内核时间戳，PTP 时钟）；解析 RTPS DATA/DATA_FRAG（GUID 前缀 + writer id + seq
  去重、分片重组），流按 (发送方, consumer 端口, 参与者, writer) 分组，按 consumer 端口 + 计划到达相位 + 大小 + 报文率全局贪心匹配到
  flow（rosout/parameter_events 等小流会被相位/率罚掉）；读取判定、链回溯、JLD 实现与 `analyze_big.py` 相同。
- 顺带发现 `f_sd`（gear command）真实大小 104 B（表里 988 B 是同进程 rosout 报文误匹配），已改；`--streams` 可列出所有流。
- 新增列：arrival − planned（中位/p99/max）。单帧流 +5…+75 µs；多报文消息（轨迹 14.7 KB、预测 8.6 KB）比模型早 0.2–0.6 ms
  （模型按整条消息逐跳存储转发，交换机按报文流水）；同类里别的流的窗口开着时，早发的帧会提前出去（f_ctrl 最早 −2.9 ms）——
  模型允许（更新鲜）。

### 交换机门相位会漂（`TBBIG23`、探测实验）
- `TBBIG22`（窗口收窄到 `--hostshaped`：`[t_hop − 150, t_hop + len + 200]`）一切正常；10 分钟后同样配置的 `TBBIG23` 里 ES3 发出的
  帧一致晚 +0.7/+1.1 ms，class 7 的 f_odom/f_gear 在第 181 个周期后全部丢失（队列溢出），f_accel 到运行末尾又准时。
- 探测（`gate_edge.py`：PCP 7 的探测帧不经主机门，按相位扫描）：交换机 class 7 的有效窗口相对主机时钟一会儿早 ~220 µs，一会儿晚
  ~340 µs，一次 60 个探测帧全部滞留 ~20 s 后一起放出；`deptp_tool --get-current-dataset` 报告 8 台交换机 offset-from-master
  都在 ±72 ns。门表本身（`gcl_sched.py show` 解码）与 JSON 一致。
- 规律：每次 PTP 扰动（GM 重启；ES3 的 ptp4l 每天 ~300 次 ANNOUNCE_RECEIPT_TIMEOUT → 短暂当 GM → 重新锁定，自 10-12 起就有，
  不是今天引入的）之后，交换机的门周期相对主机保持一个 0.7–3 ms 的偏移，直到重新安装 GCL。
- **对策**：`make_gcl.py --hostshaped --early=700 --late=700`（class 6 平均开 50 %、class 7 27 %），而且 GCL 在三台 PTP 稳定之后最后安装
  （`TBBIG25` 是 GCL 先装、PTP 后重启 → ES3 的帧 +3.1 ms；`TBBIG26` 先 PTP 后 GCL → 全部准时）。写进论文时作为平台限制说明。
- 接收侧：`GUARD` 300 → 1000 µs（`TBBIG24` 里 sf 第 3 个 job 一次 425 µs 的真实余量不够，518 次里读到了上一条）。

### 最终结果 `TBBIG26`（60 s，518 个超周期分析，整段运行 slot 检查）
- 表：olf 3, track 7, pred 10, cruise 13, vs 16, pv 22, ctrl 27/50, gate 31, veh 0/25/50/75, sf 0/25/50/78, sd 56, cv 33, pe 13
  （C：olf 2, track 3, pred 1, cruise 3, vs 6, pv 3, ctrl 4, gate 2, veh 1, sf 1, sd 1, cv 1, pe 1）；核：ES1 c1 pv,sd / c2 vs / c3 cruise,sf、
  ES2 c2 track / c3 pred,cv、ES3 c2 ctrl / c3 olf,gate / c4 veh,pe；harness 在 ES1 c6。
- 0 个 job 出槽（最大 start−planned 16 µs，p99 ≤ 7 µs），trace 里 0 次 D 状态；14/14 JLD 518/518；9 条链 4662 个 job chain 0 违例，
  max DA（ms）E1 31.2、E2 31.2、E3 56.2、E4 81.2、E5 81.2、E6 11.3、E7 38.4、E8 3.4、E9 31.2（模型预测 33/33/58/83/83/12/39/4/33）。
- 结束时已恢复：17 个端口 GatesEnabled: NO；三台 `host_tas_*.sh off`（原 mqprio + etf，PTP 重启后 verify PASS）；
  `tsn_q7_*.sh del`。cgroup 限制按设计保留（ES1/ES2 持久，ES3 runtime）。
- 文件：`testbed_out/make_host_tas.py`、`host_tas_{cnc,es2,rs}.sh`、`make_gcl.py`（`--hostshaped/--early/--late`）、
  `gcl_tb_big_hosttas.json`、`make_cfg.py`（skbedit）、`run_tb_cap.sh`、`analyze_cap.py`；ES1 上 `trace_window.py`、`gate_test.py`、
  `gate_edge.py`、`diag_sf.sh`；tt_load.cpp 的 setvbuf 补丁（scratchpad `tb/patch_logbuf*.py`，三台已重编）。

## 4g. 复核：窄窗口成立；"门相位漂移"的另外两个真实原因（2026-10-19 深夜，`TBBIG27`–`TBBIG28`）
- **事故**：19:17–19:44 另一个 Claude 会话（同一台电脑、同一工作目录）在 testbed 上并行操作：重装了交换机门表（19:17、19:23、19:29）、
  改了 `testbed_pipeline.py`（`GUARD` 300→1000）并在 19:22 重新生成了 `tb_big_jld.{csv,json}`、`host_tas_*.sh`、`tsn_q7_*.sh`
  （新表：olf 3, track 7, pred 10, cruise 13, vs 16, pv 22, ctrl 27/50, gate 31, sf 0/25/50/78, sd 56, cv 33, pe 13，帧全部晚 1 ms），
  跑了 `TBBIG24`–`TBBIG26`，并写了 §4f 和 slides。本会话在 19:21 把它的 `TBBIG24` 当残留进程杀掉了（该次结果作废）。
  **规则：testbed 同一时间只能有一个会话操作；重新生成 schedule 之后，表、主机整形脚本、tc 规则和交换机 GCL 必须一起重新部署。**
- `TBBIG27`（本会话）：主机和表用的是新 schedule，交换机上还是本会话为旧 schedule 装的窄窗口 GCL → 错位 1 ms：f_sd/f_olf +0.9 ms、
  f_pred +7.5 ms（下一个窗口）、E8 全部违例。这就是 §4f 里"同样配置的 `TBBIG23` 之后帧一致晚 0.7–1.1 ms"的同类现象的一个真实来源
  （`TBBIG24` 也是：它的主机窗口是新表，交换机是旧表）。
- 探测实验的陷阱：主机空闲、没有 C-state 上限时，接收侧中断唤醒要 100–200 µs，而且对齐到定时器节拍，看起来像"帧被扣到某个固定相位
  再放出"（1.51 ms、2.6 ms…）；开了 `pm_latency`（实验里一直开着）之后所有探测帧都是直达（ES3→ES1 +29 µs、ES2→ES1 +57 µs、
  ES3→ES2 +55 µs）。§4f 里"有效窗口一会儿早 220 µs 一会儿晚 340 µs"的探测结果大部分是这个假象。
- 交换机本身核对过：`gcl_verify.py <gcl.json>`（读回 17 个端口的 oper 门表并解码成窗口，与 JSON 逐项比较）0 个差异；
  `deptp_tool --get-current-dataset` 8 台 offset-from-master 2–63 ns；ConfigChangeTime 全部对齐 10 ms 周期；门表无 pause/preempt/CBS。
  GM 重启会给 PHC 打一个 step（`init-phc` 记录过 1.4 ms），交换机的门时钟是否立即跟随未能直接测量，因此"PTP 稳定后最后装 GCL"
  这条操作规则保留。
- **`TBBIG28`**（本会话，新 schedule，`--hostshaped` 窄窗口 `[t_hop − 150, t_hop + len + 200]`，class 6/7 平均开 15 %，主机整形，
  C-state 上限，trace）：0 个 job 出槽（最大 start−planned 199 µs = ES3 上 veh 的一次，p99 ≤ 6 µs；trace 里 3 次 D 状态都在 t0 前的
  启动阶段）；14/14 JLD 518/518；9 条链 4662 个 job chain 0 违例，max DA 与 `TBBIG26` 相同到 0.1 ms；单帧流 arrival−planned
  中位 +12…+74 µs。结论：窗口不需要 ±700 µs，150/200 µs 的余量在部署一致、GCL 最后安装的前提下成立。
  结果文件：`testbed_out/runs/TBBIG28/`（各节点 job 日志 + `analysis.txt`）。
- 结束时再次恢复：17 端口 GatesEnabled: NO，三台 `host_tas_*.sh off` + `tsn_q7_*.sh del`，PTP verify 三台 PASS。
- slides（`meeting_slides/10-21`）：GCL 一页改为 150/200 µs 并注明 `TBBIG26` 用的 ±700；结果页加 `TBBIG28` 一行；"硬件教训"页改为
  上述三个原因。

## 4h. 维护流量移出调度类（2026-10-20，`TBBIG29`–`TBBIG30`）
- 起因：用户问"心跳/ACK 这些是不是都在别的 class"——不是。实验室默认 `tsn-tag.service` 把主机所有流量打成 PCP 6，我们的规则只把
  class-7 流改成 PCP 7、发现报文改成 PCP 5，所以 DDS 心跳、ACKNACK、rosout 等一直和 class-6 的应用帧共用交换机上的门控队列
  （`TBBIG26`/`TBBIG28` 就是这样跑的）。改法：`make_cfg.py` 在流规则（pref 1001…）和发现规则（1101…）之后给每个对端加一条兜底
  `flower dst_ip <peer> → vlan priority 5`（pref 1201…），skb priority 0；非 IP（ARP）仍走默认 PCP 6。`del` 一并删除。
- 部署按流水线：三台 `host_tas on`（ES1 先）→ 新 `tsn_q7_*.sh` → `tsn-gptp verify 45` 三台 PASS（ES2/ES3 刚重启 PTP 时窗口里还有 37 s
  的 step，等 50 s 再 verify 即 PASS）→ `pm_latency 400` → GCL 最后装 + `gcl_verify` 0 DIFF（17/17 GatesEnabled）。
- **`TBBIG29`（失败，原因不是规则）**：9/9 链 0 违例、518 周期，但 `f_odom(3→3)` 0/518（sf 的第 3 个 job 读到 veh 第 2 个 job），
  ES3 发出的所有流到达晚 +3.6 ms（f_odom/f_gear/f_accel med 3612/3649/3657 µs，f_ctrl +1623），ES1/ES2 发出的全部准时。
  诊断：ES3 主机整形器相位正确（探测：class-7 探测包离开 ES3 的时刻 1.302/26.303/31.302/51.303/54.302/76.302 ms = 计划窗口）；
  ES3→ES1 的 PCP 7 探测包到 ES1 时晚 0.8–2.9 ms 且 1/3 丢失（3273 发 2123 到）→ 交换机 s8→s6→s4→s2 这个方向的门相位不对，
  而 `gcl_verify` 读回的窗口与 JSON 完全一致——**门表内容对、周期相位错**，就是 §4f/§4g 记录过的"PTP 扰动后交换机门相位偏移"：
  这次的扰动是 ES3 `host_tas on` 重启 PTP 时当了 2 s GM（`ANNOUNCE_RECEIPT_TIMEOUT_EXPIRES → assuming the grand master role`），
  之后 GCL 虽然是"最后装"的，第一次安装仍没把相位对齐。**重装一次 GCL 后探测包到达延迟 50–180 µs、3270/3270 全到。**
  ⇒ 流水线补一条：GCL 装完后用探测包核对一次端到端相位（class-7 探测 ES3→ES1 到达 − 发出 < 200 µs），不对就重装。
- **`TBBIG30`（通过）**：14/14 JLD 518/518，9/9 链 0 违例，max DA（ms）31.19/31.18/56.18/81.18/81.18/11.29/38.40/3.40/31.18
  （与 `TBBIG28` 相同到 0.1 ms），单帧流 arrival−planned 中位 +6…+81 µs；1 个 job 出槽（ES3 的 veh 一次执行 1.32 ms > 1 ms 槽，
  `TBBIG29` 也有一次 1.27 ms，ES3 是共享机器；无 deadline miss）。结果：`testbed_out/runs/TBBIG29`、`TBBIG30`（job 日志 + `analysis.txt`）。
- **PCP 核对**（`TBBIG29` 运行中 ES1 上 30 s 的 VLAN 抓包，`pcp_count.py`，ES1 出口方向）：PCP 5 = HB/ACK 5698 + 发现/rosout 类 DATA
  1149 + 非 RTPS 58；PCP 6 = DATA 10157、HB/ACK 0；PCP 7 = DATA 7305、**HB/ACK 594**。剩下的 594 个是 ES1 的 class-7 writer（pv→ctrl）
  发给消费者数据端口 7453 的 HEARTBEAT：Cyclone 把心跳发到 reader 的用户数据端口，与 DATA 同端口，按端口的规则分不开；
  要彻底拿掉得按 RTPS 子消息 id 匹配（tc u32）或把这些 writer 改成 best-effort。影响：每 10 ms 一个 ~80 B 的帧进 class-7 队列，
  +200 µs 余量吃掉，TBBIG30 的到达统计与 TBBIG28 一致。
- 结束时恢复：17 端口 GatesEnabled: NO，三台 `host_tas_*.sh off` + `tsn_q7_*.sh del`，PTP verify。

## 4i. BIG2：planning simulator 的全部周期数据通路，25 个任务，2 个核（2026-10-21，`TBBIG2_1`–`TBBIG2_9`）
- 目标（用户）：把 planning simulator 里所有在数据通路上干活的节点组成一个 DAG，核更少、最忙的核 ≥ 40 %，每个任务严格周期
  （每个 job 发一次），用我们的方法出 schedule，用 RTPS 序列号追 producer job。文件：`testbed_out/BIG2_PLAN.md`（清单、
  接线、状态）、`testbed_out/big2_instance.py`（实例 + Generate + CP-SAT + 导出表）、`testbed_out/big2/`（chain_node 条目、
  env 辅助、本机 bring-up、统计、`out/` 部署产物、`runs/TBBIG2_9/` 日志）。
- 实例：25 个 Autoware 任务（10-19 的 14 个 + bpp、bvp、ebs、popt、mvp、ss、evls、soc、ldc、aeb、omtm），20 条流、28 条本地边、
  12 条链（L = 相异周期之和）。放置 2cores：ES1 cpu1 = 13 个规划任务 57 %，ES3 cpu2 = 感知+控制+车 25 %，harness ES1 cpu6。
  WCET 取本机跑圈测量的稳态最大值（bpp 8.8、bvp 2.2、ebs 4.7、popt 7.2、mvp 11.6 ms，其余 ≤ 1 ms）。Generate 90 个节点 0 s，
  CP-SAT OPTIMAL 2 s，34 条 JLD（`--one-to-one`）。
- 场景改到地图坐标系（bpp 需要 ego 和 route 在 lanelet 上）：原来 ego 坐标系的路线在 sample map 里找回（lanelet 9235…9205），
  `map/route_map.csv` + `map/poses.json`；仿真器 `INITIAL_POSE_TOPIC`，mission_planner 给 route，transition manager engage，
  到终点后 env 把车放回起点（没有回程 lanelet，最长前向路径 128 m）。bvp 用 4 个模块（7 个默认模块每 job 50–95 ms，10 Hz 下
  不可调度）。
- 一路踩过的坑（都已修）：`tsn_merge.Checker.copy()` 丢了子类 → "不查"的生成其实在跑完整 Rule 1（每核 29 s）；三个地图
  loader 让 bpp 在第二次 setMap 后崩（只留 cnc 一个 + `AUTO_INDICES["cnc"]`，否则 cnc 的 loader 不在任何 peer 表里、
  mission_planner 一直"not ready"）；`--no-mode` 不能用（harness 不发 AUTONOMOUS 时 transition manager 10 s 超时、gate 把
  车停住）；跨机第一包 `/initialpose` 会丢（每 2 s 重发到有 odometry）；**共享计算核 + reliable DDS 的优先级反转**：bvp 写
  30 KB path 每个 job 固定堵 10.85 ms（bpp +3、mvp +2），因为 reader 进程的 DDS 线程（普通优先级、同核）在 FIFO job 下跑不了
  —— 本机单独一核时 bvp 1.4 ms。修法：`tt_load` 只把 job 线程钉到计算核（`TT_JOB_CPU`），进程（中间件线程）启动在同核的
  空闲超线程（ES1 cpu5、ES3 cpu3）。run 7（不分）bvp 均值 9.9 ms → run 9（分）1.6 ms。
- 门相位：今天漂了两次（ES1 掉线后 class 7 +1 ms / class 6 +3 ms；重装 GCL 后 +130–330 µs），ES3 重编译后一次时钟偏 ~49 ms
  （前后 PTP verify 都 PASS）→ **每次跑前用探测包核相位**（ES3 `phase_sweep.py 7 192.168.0.10 7457 1.32 76.32 25` + ES1
  tcpdump，提前 3 s 开抓）。
- **`TBBIG2_9`（通过，13:30，120 s，分析 1098 个周期）**：车 engage 并连续跑了 3 圈；40 s 之后 5 个 job 出槽（start−planned
  ≤ 1.4 ms）；20/20 条物理流 n = 期望（40 Hz 4392/4392，10 Hz 1098/1098），arrival−planned 中位 36–86 µs（ES3 发的 class 7）、
  235 µs（pv→ctrl 14 KB）、~1.0 ms（ES3 发的 class 6 等下一个窗沿）、ctrl→sd +3.1 ms；链（实测中位 / 按 WCET 的预测 / L，ms）
  E1 82.2/84/150、E2 32.2/34/175、E3 82.2/84/175、E4 7.2/9/125、E5 14.2/16/150、E6 10.2/11/150、E7 17.4/18/125、E8 59.4/60/100、
  E9 57.2/59/175、E11 27.1/28/125、E12 7.2/9/125，0 违例（仅放回起点的 3 个周期 182 ms）；E10 不可测（建模的 sf→aeb 流不存在，
  AEB 本地读仿真器的 VelocityReport，实例已改成 veh→aeb，部署未重生成）。JLD 实现 34/34 条边 ≥ 1091/1098 周期。**序列号归因
  每条流 0 个空洞**（每个 job 发一次，对比 TBBIG28 的 sf 3/1554）。执行时间（40 s 后最大 / WCET）bpp 7.1/9、bvp 2.3/3、
  ebs 5.1/5、popt 7.4/8、mvp 8.7/12。
- 结束恢复：8/8 端口 GatesEnabled NO，三台 mqprio+etf 还原、tc 规则删除、无残留进程，PTP verify 三台 PASS。

## 4j. BIG2（续，同一天的第二个进程写的记录）：`TBBIG2_10`–`TBBIG2_12`，预检脚本，DDS 控制报文改类，两进程事故
- 背景：13:26 VS Code 插件重启留下旧的 claude.exe 仍在运行；它跑了 §4i 的 `TBBIG2_9`（13:30，门控完整，分核配置），13:36 按流程把
  测试床恢复并写了 §4i；新进程不知情，继续跑了第 9/10 次（因此无门控），14:05 发现并杀掉旧进程。§4i 的 `TBBIG2_9` 结果有效（其抓包
  和 job 日志已复制到 `testbed_out/big2/runs/TBBIG2_9/`，analysis 已由本地重算）。以下是第二个进程补充的事实。
- 实例：`testbed_out/big2_instance.py 2cores --nocheck --one-to-one`（`BIG2_PLAN.md`）：25 任务 / 20 流 / 28 本地边 / 12 条链，
  ES1 cpu1 57 %（13 个规划任务 + sf、sd），ES3 cpu2 25 %（感知 + 控制 + 车），harness ES1 cpu6。新节点 WCET 实测（行驶中，
  `big2_logstats.py` maxTail）：bpp 8.8、bvp 2.2（4 个模块；默认 7 个模块 50–95 ms 不可调度）、ebs 4.7、popt 7.2、mvp 11.6、监控节点 ≤ 1 ms。
  Generate 90 节点 0 s + CP-SAT 3 s；**离线完整 Check（86 节点、36 次检查、2 次拒绝、540 s）给出同一个 34-JLD 集**（`tb_big2_2cores_1to1.json`）。
  根因：`tsn_merge.Checker.copy()` 之前复制成基类，"nocheck" 实际在跑完整 Rule 1（每节点 29 s）。
- 场景搬进地图坐标系（bpp 需要 ego 在 lanelet 上）：原路线 = 样例地图 lanelet 9235…9205（`map/route_map.csv`、`map/poses.json`），
  仿真器 `INITIAL_POSE_TOPIC`，路线由 mission_planner 服务下达，引擎 engage 走 omtm 的 `change_operation_mode`（tier4_system_msgs），
  到终点（< 12 m 停车 2 s）自动放回起点循环（每圈 ~41 s）。harness 继续发布 AUTONOMOUS（`--no-mode` 会让 omtm 的 transition 10 s 超时把车停住，B8/B9 对照）。
- 12 次运行里 11 次失败各一个部署细节：7 模块 bvp 过载；三个 map loader 把 bpp 搞崩（`validateNonEmpty`）；cnc 的 map loader 不在 peer 表里
  （`AUTO_INDICES["cnc"]`）；初始位姿第一条样本丢失（改为每 2 s 重发直到有里程计）；交换机门相位在 PTP 扰动后漂 1–3 ms（重装 GCL，探测 <300 µs）；
  **bvp 每个 job 恒定 10.85 ms = dummy 输入戳"now"触发 10 ms 的 TF 查询超时**（改成过去 50 ms 的戳；之前试的"job 线程/中间件线程分核"虽然把
  job 时间修好但帧的发出时刻变随机，已撤回）；**13:26 VS Code 插件重启留下的旧进程在 13:36 按流程把测试床恢复了**（第 9/10 次因此是无门控运行；
  新增 `tools/big2_preflight.sh`：门表 / taprio / 规则数 / PTP / 残留进程五项不过不开跑）；**DDS 控制报文（HEARTBEAT/ACKNACK 等，与 DATA 同端口）
  在 class 7 里把 31 帧队列撑爆**（`TBBIG2_11`：ES3→ES1 里程计断 3.7 s，交换机 309k Q DROP）→ `make_cfg.py` 新增 u32 规则按 RTPS 子消息 id
  （偏移 48）把控制报文送进 class 5；抓包核对 class 7/6 只剩 DATA。
- **`TBBIG2_12`（14:20，预检全过，完整部署）**：车连续跑 3 圈；40 s 后 4/27k 个 job 出槽（圈起点重规划）；所有流匹配，1078 个周期；
  11 条可测链 6 次违例（全在圈起点），中位 DA：E1 82.2/150、E2 32.2/175、E3 107.2/175、E4 7.2/125、E5 14.2/150、E6 10.2/150、
  E7 17.4/125、E8 59.4/100、E9 57.2/175、E11 27.1/125、E12 7.2/125 ms（E10 的 sf→aeb 流在实例里建错，aeb 读的是仿真器本地的
  VelocityReport，实例已改为 veh→aeb，未重新部署）。残留：ES3→ES1 的 class-7 里程计帧在抓包里从 +95 s 起消失（class-6 副本正常、
  车仍在跑、ctrl→sd 同类帧正常）——抓包伪影还是真丢待查（带 VLAN 标签抓一次即可）；sf 每 4 个 job 只发 2–3 次（veh 第 1/3 个 job 的帧晚 2 ms）。
  结果：`testbed_out/big2/runs/TBBIG2_12/`（analysis、slot、pcp_count、job 日志）。

## 5. 产出
- 一张表：L 扫描下每条链的 实测 max DA / 解析上界 / L，以及 rd ≥ Ψ 的核对结果。
- 一张图：E-C 里两帧在共用端口上的到达与发送顺序（free-order 预测 vs TSN 实测），以及对应 consumer 的 DA。
- 离线数据：Generate 的分支数、check 拒绝数和时间、exact 时间，对应到论文 evaluation 的列。

## 4k. BIG2 晚场（2026-10-21 15:00–19:50，runs 15–22）：门相位在运行中跳变；交换机不接受 AdminBaseTime
- **结果层面**：每次完整运行 12/12 链在 L 内、车连续跑圈、节点 0 崩溃；但 34 个 JLD 每次有 1–4 个未实现（run 19 除外，该次另有 ES1→ES3 class-6 丢帧，原因是我加的交换机 PTP 轮询 SSH 流量走默认 PCP 6 规则挤了门控队列，已去掉）。
- **现象（逐帧 log `big2/runs/TBBIG2_22/frames.csv`、图 `frame_errors.png`、单边单超周期图 `edge_veh_sf_hp.png`）**：ES3→ES1 的帧离开 ES3 准时（tcpdump 的时间戳在 qdisc 之后 = NIC 交付时刻；ES3 内核跟踪 `trace_hold.sh/.py` 证明主机整形器按窗口放行，≤1.1 ms），到 ES1 的误差按帧发出相位 mod 10 ms 分组：同一 (流, job) 每周期一样（p1≈p99）。全部观测用"四个交换机端口的 class 7/6 开门段整体平移一个常数"解释到 50 µs（run 15 +2.85、run 17 −1.23、18:55 空闲 +2.65、run 22 −1.4 ms）。
- **run 22（决定性）**：开跑前重装 GCL 后，绕过主机整形器的全相位探测（`gate_map()`：tc pref 1190 dst port 7999 → PCP 7，socket 优先级 0；用 7457 端口或 SO_PRIORITY 7 的探测会被主机整形器扣 ≤22 ms，无效）与门表完全一致；节点启动后 50 s 仍一致；**车辆数据开始发送的那一秒（18:42:39）门整体提前 1.4 ms，之后 170 s 不变**。运行中三台主机 PTP 无事件；交换机 deptp offset-from-master 始终 ±50 ns（run 19 轮询）。
- **第二个触发源**：ES1 的 ptp4l 每小时数次 "rogue peer delay response" → MASTER→FAULTY 16 s（fault_reset_interval 默认）→ ES3/交换机 announce 超时、轮流自封 GM、"temporal vortex" 时钟跳变 → ES1 回来再跳。之前记录的 ES3 "每天 ~300 次 announce 超时" 即此。18:22:43 一次，使 run 20 预检 PTP FAIL（流程现在等 60 s 重查，最多 3 次）。
- **根因线索（交换机侧，只读+单端口试验）**：`tsntool st show` 显示 **AdminBaseTime=0、OperBaseTime=0、ConfigChangeError=37..42（每次装表 +1）**，dmesg 每次 `bridge-0: AdminBaseTime in the past!`；用 tsntool 四种格式（S.NNNNNNNNN / S / S.mmm / ns）和直接写 sysfs `/sys/class/net/sw0pX/ieee8021ST/AdminBaseTime`（rc=0）**都读回 0**；AdminCycleTime 可写。即 **edgx-pfm 驱动（5.15.24-tttech）不存储基准时间，每次 ConfigChange 都走"基准在过去"的错误路径，把周期锚在 ConfigChangeTime=CurrentTime 的下一个 10 ms 边界**。我们无法给门一个 PTP 锚定的起点；之后的相位跳变在交换机内部，外部不可见。
- **仍未定**：门引擎在"流量开始"或"PTP 事件"时为何重定相位；是否只有第一跳 (.8 sw0p4) 在执行门控（可用单端口 ALLOPEN 试验分辨，未做）。
- **对策评估**：GUARD 1→4 ms（`BIG2_GUARD`，big2b 已生成未部署）对任何平移都有界（class 7 最长关门段 3.6 ms）；开跑前重装+核对开门图只管开跑前；ES1 `fault_reset_interval ASAP` 只去掉 PTP 触发源；加宽门窗口不可取。用户要求根治 → 需要厂家/固件层面回答 AdminBaseTime 与门引擎时基问题。
- **流程**：`big2/tb.py` make/deploy/run/restore（预检 6 项、GCL 重装+`gate_map`、运行中探测/ES3 出站抓包/内核跟踪、逐 job 晚到、JLD 实现率 ≥98 % 判定、TAG 不覆盖、`TB_IGNORE_PIDS`）。**testbed 于 19:50 仍为 DEPLOYED（big2a）**，未恢复。
