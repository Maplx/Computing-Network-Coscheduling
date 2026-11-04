# 我们的任务在测试台上是怎么跑起来的（从头到尾）

写给自己看的说明：从"一张调度表"到"测试台上跑出一份报告"，中间每一步做了什么、文件在哪、名字是什么意思。
以 BIG3 为例，BIG2 完全一样，只是任务少。

---

## 0. 硬件和软件布局

```
ES2 (192.168.0.12)                                                      ES1 (192.168.0.10)
  |                                                                       |
 sw01 --- sw03 --- sw05 --- sw07 --- sw08 --- sw06 --- sw04 --- sw02
                                      |
                                    ES3 (192.168.0.11)
```

- 三台 Linux 主机 ES1 / ES2 / ES3，八台 TTTech DE-IP 交换机串成一条链。ES2 到 ES3 要过 5 台交换机，ES3 到 ES1 过 4 台，ES2 到 ES1 过全部 8 台。
- 每台主机有两块网卡：一块接校园网（我们用它 SSH 进去，ES1 走 Tailscale），一块 `enp1s0` 接 TSN 交换机（192.168.0.x，实验流量只走这块）。
- ROS 2 和 Autoware 装在每台主机的 Docker 容器 `ttdev` 里；容器用主机网络（`--net=host`），所以容器里的程序直接用 `enp1s0`。
- 代码仓库在 ES1 的 `/home/ubuntu/Documents/Kefan/experiments/distributed_tt`（容器里看到的是 `/exp/distributed_tt`）。ES2、ES3 的容器里有一份拷贝在 `/ws`（工具脚本、表、配置）。
- 时间：三台主机和八台交换机用 gPTP（802.1AS）对时，ES1 是时钟主（grandmaster），其他都跟它，误差几十纳秒。所有"计划时刻"都是 TAI 时间。

主机名在文件里的叫法：ES1 = `cnc`，ES2 = `es2`，ES3 = `rs`。

---

## 1. 从实例到调度表（在我的电脑上）

### 1.1 实例文件 `big3_instance.py`

写死了：
- 任务表 `TASKS`：名字、周期（ms）、WCET（ms）。
- 放置 `PLACEMENT`：每个任务在哪台主机的哪个核，例如 `"es2:c4": ["ndt", "obs_crop"]`。
- 数据边 `EDGES`：谁给谁发什么，消息多少字节。同一台主机上的边是本地边（不走网络），跨主机的边变成一条流（flow）。
- 链 `CHAINS`：要保证数据年龄的因果链，`L = α × 不同周期之和`。

### 1.2 生成调度

```
python big3_instance.py 300 300 --nocheck [--alpha=3] [--nojld]
```

1. Generate：按链的 L 推出每条边上"第 l 个消费者至少要读第 k 个生产者"的 JLD 集合（`--nocheck` 跳过慢的 Check）。
2. CP-SAT：给每个作业一个起点（毫秒网格）、给每条流在每条链路上一个发送时刻，约束是同核不重叠、同链路不重叠、生产者结束后再发、消费者在帧到达 + 保护时间之后再开始。
3. 输出 `tb_big3_nocheck.json`：`tasks`（周期、WCET、核）、`flows`（源、目的、路由、队列 6 或 7、字节数）、`jlds`、`sched_us`（每个作业和每一跳的时刻，微秒）、`chains`。

`--nojld` 是 10-24 加的退路：不要 JLD，让 CP-SAT 直接排周期作业和流，读关系由调度自然决定。目前 BIG3 用的就是它。

---

## 2. 把调度变成部署目录：`python tb3.py make <tag>`

`tag` 是部署的名字（big3a、big3b…）。每次 make 生成 `big3/deploy/<tag>/`，里面每个文件对应测试台上的一样东西：

| 文件 | 是什么 | 谁用 |
|---|---|---|
| `tb.json` | 调度表（上面那个 JSON）加上每个角色的 DDS 编号 | 分析脚本 |
| `tb.csv` | **运行表**：每台主机要启动哪些进程、什么时候释放（见第 3 节） | `run_table.py` |
| `gcl.json` | 八台交换机 17 个端口的**门表**：每个端口每个 class 在 1 ms 周期里哪几段开 | `gcl_sched.py install` |
| `cfg/<host>/<role>.xml` | 每个进程一个 **DDS 配置**：固定编号、对端列表、消息分片大小 | 进程启动时 `CYCLONEDDS_URI` 指向它 |
| `tsn_q7_<host>.sh` | 每台主机的 **tc 规则**：按目的端口给包打 VLAN 优先级标签 | 部署时执行 |
| `host_tas_<host>.sh` | 每台主机的**软件门控**（taprio）：主机网卡在什么时刻放哪个 class 的包 | 部署时执行 |
| `manifest.json` | 以上文件的 md5、规则条数、核负载、链路负载 | 部署和运行前核对 |

四个生成器：`export_big3.py`（运行表）、`make_gcl.py`（门表）、`make_cfg.py`（DDS 配置 + tc 规则）、`make_host_tas.py`（主机门控）。

---

## 3. 运行表的一行 = 一个进程

`tb.csv` 一行长这样：

```
rs,dec_top,100:0,,"CYCLONEDDS_URI=file:///ws/cfg/dec_top.xml TT_EXTRA_ARGS=""-p=use_sim_time:=true"" TT_PRIO=80 RT=""taskset -c 2"""
```

- `rs`：在 ES3 上跑。
- `dec_top`：角色名，`chain_node.sh` 里有一段同名的启动项。
- `100:0`：**时间表**。超周期 100 ms，这个任务在每个超周期的第 0 ms 释放一次；周期 50 ms 的任务写 `100:10,60`。
- 最后一列是环境变量：用哪个 DDS 配置、给节点加的参数（仿真时间）、实时优先级 80、绑在哪个核。

启动器 `run_table.py <表> <主机> <秒数>` 读这张表，把本机的每一行变成一条命令：

```
chain_node.sh <角色> <时间表> <秒数>
```

### 3.1 `chain_node.sh`：角色 → 真实 Autoware 组件

每个角色一段 `case`，内容是：加载哪个共享库里的哪个组件类、参数文件、话题重映射。例如 `ndt)` 加载 `libndt_scan_matcher.so` 的 `NDTScanMatcher`，参数用 Autoware 自带的 yaml，输入输出话题改成 Autoware 原来的名字。BIG2 的角色在文件中部（`bpp`、`bvp`…），BIG3 的 38 个角色由 `big3/chain_node_big3.inc` 通过 `patch_chain_node3.py` 插进去。三台主机各有一份这个脚本（ES1 `tools/chain_node.sh`，ES2/ES3 容器里 `/ws/chain_node.sh`），改了要三份都更新。

### 3.2 `tt_load`：时间触发地跑一个组件

我们自己写的小程序（C++）：

```
tt_load <库.so> <类名> <时间表> <秒数> [参数...] [重映射...]
```

1. 把 Autoware 的组件当作插件加载进来（和 Autoware 自己的 component container 一样），但**不让它自由运行**。
2. 等到下一个整秒（TAI）作为超周期起点。
3. 每到时间表上的释放时刻，调用一次 `spin_some()`：组件此刻处理已经到达的输入、发布输出，然后睡到下一个释放时刻。订阅驱动的节点此刻没有新输入就不发布；定时器驱动的节点此刻定时器到期就发布。
4. 每次释放记一行 CSV（`TT_LOG`）：计划时刻、实际开始、实际结束。运行后这些 CSV 收到 `runs/<TAG>/`，是"作业有没有按表跑"的证据。

主线程 SCHED_FIFO 80，绑在表指定的核；DDS 的线程留普通优先级。

### 3.3 环境角色（不在调度里，但必须有）

- `bag`（ES3）：`ros2 bag play` 循环播放 300 s 的 rosbag，提供雷达包、IMU、GNSS、车辆状态、`/clock`。
- `env3`（ES2）：用 Autoware 自己的 launch 起 vehicle + map + sensing + localization，40 s 后把和调度重复的节点杀掉，留下坐标变换（TF）、地图加载器、GNSS 位姿、定位初始化。
- `maps`（ES1、ES3）：lanelet 地图加载器，给规划和控制用。
- `wait3`（ES1）：什么都不做，只是让启动器在前台等满运行时长（BIG2 里这个位置是 harness）。

---

## 4. 网络这一侧：包是怎么被分到门里的

### 4.1 每个进程一个固定编号（参与者索引）

DDS 里每个进程有一个编号 i，它收消息的 UDP 端口是 `7411 + 2i`。我们给每个调度角色固定一个 i（`testbed_pipeline.PARTICIPANT_INDEX`），这样"发给某个消费者的包"= "目的端口是某个固定值的包"，网卡才能按端口识别。`cfg/<host>/<role>.xml` 里写死这个编号，还列出所有对端的端口（关掉组播，用单播发现）。Cyclone 允许的编号范围 0–119；环境程序自动占 0 号往后，所以 ES2 的调度角色用 60–97。

### 4.2 tc 规则：按目的端口贴标签

`tsn_q7_<host>.sh` 在网卡出口上装规则：目的是某个消费者端口的包，打 VLAN 优先级（PCP）= 这条流的队列号（7 或 6），同时给主机门控打内部优先级；心跳、确认、发现、以及所有其他发给对端的包都打 PCP 5。交换机只看 PCP：7 和 6 走被门控的队列，5 走常开队列。

### 4.3 主机门控（taprio）

`host_tas_<host>.sh on` 在主机网卡上装一张 100 ms 的表：只在调度表说"这条流此刻该发"的时间窗里放对应 class 的包，窗外的包在网卡里等。这保证帧到交换机的时间和门表一致，不会在关着的门前排队（交换机每个 class 队列只放 31 帧，溢出就丢）。

### 4.4 交换机门表（GCL）

`gcl.json` 里每个端口每个 class 一串开窗 `[a, b]`（微秒，周期 1 ms）。`gcl_sched.py install` 通过 SSH 写进八台交换机（`tsntool st wrcl` + `configure`）。1 ms 周期是为了绕开交换机每 256 s 一次的门冻结（冻结 0.4 s 正好 400 个周期，相位不变）。比周期长的消息（3 MB 点云）那个端口的 class 整周期常开。

### 4.5 DDS 大消息

点云相关角色的配置把 `MaxMessageSize` 从 1450 B 改成 65500 B：DDS 不再自己切成几千片，而是交给操作系统做 IP 分片。后续分片没有端口号，落到 PCP 5 的常开队列。

---

## 5. 部署：`python tb3.py deploy <tag>`

按顺序做、每步核对、任一步失败就停：

1. 本机只有一个 claude 进程；ES1 上没有残留的运行脚本和 tt_load。
2. 把 `tb.csv`、`tb.json`、`gcl.json`、各主机的 cfg/规则/门控脚本拷到三台主机（ES2/ES3 再 `docker cp` 进容器的 `/ws/tables`、`/ws/cfg`），三处 md5 必须一致。
3. 三台主机：`host_tas on`（会重启 PTP，先 ES1 后其他）、删旧规则、装新规则，核对 qdisc 是 taprio、规则条数等于 manifest。
4. 开 C-state 上限（`pm_latency.py`，防止核睡太深醒不过来），等 50 s，三台 `tsn-gptp verify` 都要 PASS。
5. **最后**装交换机门表（PTP 稳定之后装，否则交换机的门相位会偏），读回核对 17 个端口 GatesEnabled 且窗口零差异。
6. 探测帧核对相位（BIG3 暂时跳过，因为它靠 veh→sf 那条流定位）。

---

## 6. 运行：`python tb3.py run <tag> <秒数> <TAG>`

`TAG` 是这次运行的名字，惯例 `TBBIG3_<序号>`，每次递增；`runs/<TAG>/report.txt` 存在就拒绝覆盖。步骤：

1. 预检 `big2_preflight.sh`：门表装着且和 JSON 一致、三台 taprio 在、规则条数对、PTP 三台 PASS、没有别的运行脚本和残留节点、C-state 上限在。任何一项不对就 INVALID。
2. 重装一次门表（重新锚定交换机的门周期）。
3. 开始抓包：三台主机各自 `tcpdump` 抓到达本机 TSN 地址的所有 UDP 包（内核时间戳，和 PTP 同步）。
4. `run_tb.sh` → `run_dag_exp.sh`：杀残留、隔离核、起 C-state 上限，然后在三台主机的容器里跑 `run_table.py`（ES2/ES3 后台，ES1 前台等满秒数）。
5. 时间到：杀掉所有 tt_load，停抓包，把三台的作业 CSV、进程日志、抓包文本收到 ES1 `logs/dag/<TAG>/`，再拉回我电脑的 `runs/<TAG>/`。
6. 分析（第 7 节），写 `report.txt`，最后一行 VALID / INVALID 和原因。

跑的时候**不要 SSH 进交换机**（管理流量走被门控的队列，会干扰），也不要同时开第二个 Claude 会话动测试台。

---

## 7. 分析：报告里每一段是怎么来的

- **slot check**：每个作业的实际开始是否落在计划时刻附近（来自 tt_load 的 CSV）。
- **flows**：在接收方的抓包里，按"发送方 IP + 消费者端口 + 发送者写者 ID"把包分成流，和调度表里的每条流匹配（消费者端口由角色的固定编号算出，大小和相位再核一遍）；报告每条流收到多少帧、到达时刻比计划早晚多少。
- **JLD realization**：对每条 JLD（第 l 个消费者读第 k 个生产者），用 RTPS 序号看消费者作业开始前最新到达的是哪个生产者作业，统计满足的周期比例，≥ 98 % 算实现。
- **chains**：每个 sink 作业往回追到源作业，算实测数据年龄，和 L 比，数违规。
- **traffic classes**：VLAN 标签统计，看 PCP 6/7 里有没有不该有的心跳/确认。
- VALID 的条件：无崩溃、所有流 ≥ 90 % 帧、所有 JLD 实现、部署运行中没变。BIG2 还要求车跑完一圈；BIG3 没有车，这一项会一直报 INVALID，要改。

---

## 8. 收尾：`python tb3.py restore <tag>`

关交换机门（GatesEnabled NO）、关主机 taprio（恢复 mqprio + etf）、删 tc 规则、PTP 三台再验一次。跑完一轮实验再做；连续做多次运行时测试台保持部署状态。

---

## 9. 文件地图

```
testbed_out/
  big3_instance.py          实例 + Generate + CP-SAT  → tb_big3_*.json
  testbed_pipeline.py(上级) 模型、路由、参与者索引、调度求解器、运行表导出
  make_gcl.py / make_cfg.py / make_host_tas.py
  big2/tb.py                deploy / run / restore 的实现（BIG3 复用）
  big3/
    tb3.py                  make（BIG3 自己的）+ 转发 deploy/run/restore
    export_big3.py          运行表
    chain_node_big3.inc     38 个新角色的启动项；patch_chain_node3.py 插进 chain_node.sh
    big3_env.sh             ES2 环境启动
    deploy/<tag>/           每次部署的全部产物
    runs/<TAG>/             每次运行的 report.txt、analysis.txt、作业 CSV、进程日志
    BIG3_PLAN.md            计划和发现
ES1: tools/chain_node.sh, tools/run_table.py, tools/gcl_sched.py, tools/big2_preflight.sh,
     /home/ubuntu/run_tb_cap.sh, run_tb.sh, analyze_cap.py, gcl_verify.py
ES2/ES3 容器: /ws/chain_node.sh, /ws/run_table.py, /ws/tables, /ws/cfg, /ws/logs, /ws/big3_env.sh
```
