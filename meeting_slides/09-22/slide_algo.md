# Slide — Constructing all minimal safe JLD$_G$ without enumeration

Figures: `slide_algo_flow.png` (the whole procedure as a flowchart, use this one); `slide_algo.png` (left = the procedure, right = the branch tree of the example);
`slide_algo_example.png` (the two branches drawn on the timeline) for the next slide.

## Slide text

Title: Constructing all minimal safe JLD$_G$ without enumeration

**Input.** For every consumer job, its allowed producer jobs (oldest → freshest); the bound L of every chain.
**State.** A partial JLD$_G$ + a demand table: "the source of this job must be ≥ …".
**Start.** Demands on sink jobs only, from L: source ≥ θ = ⌊(d(sink) − L) / T$_{source}$⌋ + 1.
**Order.** Tasks from sinks to sources; on each edge, consumer jobs oldest first.

**For each consumer job, compute its allowed choices S:**
1. no demand → S = { oldest legal producer } (not older than the previous job's precedence)
2. producer task is the chain source → S = { oldest producer ≥ demand } (none ⇒ dead end)
3. otherwise → S = every producer that (i) is not older than the previous job's precedence,
   (ii) can reach the demand, (iii) whose predecessor would not reach it on its own

**For each p ∈ S:** set the precedence of this job to p; move the job's demand onto p (p must now have source ≥ the same index;
if p already has a demand for the same source task, keep the fresher one); continue with the next job; afterwards undo both.
|S| > 1 is a branch. Every job assigned ⇒ one candidate.

**Final check per candidate.** Forward pass gives each sink's true source. Keep iff every demand holds
and every single precedence made one step staler breaks a demand.

**Output = exactly the set of minimal safe JLD$_G$** (proved; brute force on 268 instances: 0 mismatches).
**Cost.** One branch O(J·w·#chains), one check O(J·#chains), total O(K·J·w·#chains), K = #candidates.
Output-polynomial: no JLD$_G$ outside the candidates is ever visited. Chains sharing no edge: minimal sets multiply.

## 讲法

从上往下：输入是每个 consumer job 的候选 producer 列表和每条链的 L，别的都不用。状态是"填了一半的 JLD$_G$ + 一张 demand 表"。一开始只有 sink job 有 demand，由 L 算出。处理顺序从链尾往链头，这样轮到一个任务时它的 demand 已经齐了。

每个 consumer job 只做一件事：算出允许的选择集合 S。没 demand 的 job 永远只有一个选择（最旧的），producer 是 source 任务的也只有一个（最旧的能满足 demand 的），只有第 3 种情况会有多个选择，多的那些就是 branch。条件 (iii) 是剪枝：如果前一个 producer 白送就能达到 demand，那选更旧的那个就够了，这个分支不可能是极小元。

选定 p 后把 demand 交给 p，往下递归；回来撤销，试下一个。全部填完就是一个候选。最后逐个候选做一次精确检查：算出每个 sink 的真实 source，安全且往旧拧任何一格就不安全的留下。检查存在是因为第 3 种情况对前一个 job 的 source 用的是估计，偶尔会放进一个非极小的候选。

复杂度按候选数算，候选数 ≥ 极小元数，永远不碰候选之外的 JLD$_G$。

# Slide — The construction on the example

Figure: `slide_algo_example.png`

## Slide text

Title: The construction on A → B → C (periods 5 / 10 / 20, L = 18)

- Start: C0 needs source ≥ A1 (θ = ⌊(20 − 18)/5⌋ + 1 = 1). No other demand.
- Edge B → C, job C0, case 3, allowed producers [B0, B1]:
  - B0 passes (i)–(iii) → Branch 1: C0 after B0, B0 takes "source ≥ A1"
  - B1 passes too: its predecessor B0 on its own would stay at A0 < A1 → Branch 2: C0 after B1, B1 takes "source ≥ A1"
- Edge A → B (A is the source task, case 2 / case 1):
  - Branch 1: B0 has the demand → A1; B1 has none → oldest not older than B0's → A1
  - Branch 2: B0 has none → A0; B1 has the demand → A1
- Two candidates, both pass the final check → the two minimal safe JLD$_G$ (the red boxes two slides ago).
- 12 JLD$_G$ exist; only 2 were built.

## 讲法

左边分支一：demand 交给 B0，B0 只能拧到 A1，B1 没 demand 但不能比 B0 旧，也是 A1。右边分支二：demand 交给 B1，B0 没 demand 停在 A0。两个候选往旧拧任何一格都会让 C0 的 source 变成 A0，不安全，所以两个都是极小元。整个过程没有列举 12 个 JLD$_G$ 中的任何一个多余的。
