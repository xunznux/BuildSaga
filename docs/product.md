# BuildSaga · 首版产品方案

[中文](#中文) · [English](#english) · [BuildSaga](../README.md)

## 中文

**把一个想法交给 AI，几天后回来，只说一句「继续」。** 在已启用 BuildSaga 的项目中，你应该能看到它已经做成了什么、怎么证实的、接下来会做什么。等到第二个项目，你还应该能指出，上一次的哪个教训帮你避免了哪一次错误。

**0.1.0a11 本地预览版**可以[从一句想法整理首版需求](discovery.md#中文)，支持[项目接手、分工与进度核对](usage.md#中文)，还可[把检查方法带到另一个项目](transfer.md#中文)。需求改版后，接手时就能看到哪些要求只关联了旧用例，以及要用什么反例复查。交付时可[记录实际验收的文件](usage.md#核对交付文件)。可[指定哪项测试必须读取交付件](usage.md#让指定测试读到交付件)，防止只验到同名备用包。换到[同一提交的新工作树](usage.md#在新工作树接手)时，可只读预览目标、决定和分工。确认接手后，再建立计划并在新目录验收。下文的远期体验仍是设计目标，真实用户收益有待检验。

### 谁会先用它

首版面向用 Codex 独立做产品的人。你可能只有周末能开发，可能把编码全部交给 AI，也可能只想亲手做其中一部分。BuildSaga 会在你正在使用的项目里工作。你不需要维护另一块任务看板、反复解释背景，或在不同角色之间搬运文档。

| 你从哪里开始 | BuildSaga 先做什么 | 你会得到什么 |
| --- | --- | --- |
| 「我对摄影感兴趣，每周有四小时，能做点什么？」 | 找到一小组有出处的问题，比较现有做法、反例和解决成本。 | 一个值得试的小实验，或暂时不做的理由和重评条件。 |
| 「每个月对账太费时间了。」 | 找出时间花在哪一步，明确第一版做到什么就停。 | 一条用户能亲手验证的要求和暂缓清单。 |
| 「这个项目已有导入功能，帮我修复重复记账。」 | 阅读已有要求、工作区改动和测试，先复现问题。 | 沿用原项目约定的改动范围，无需重新立项。 |
| 「继续上次的工作。」 | 先核对上次记录之后发生了什么，再继续未完成的部分。 | 仍然有效的结果、变化、阻塞原因和下一步。 |

### 一次交付是什么样的

以一个假设的账单工具为例。用户是否愿意用它，还需要另行验证。

**第一天，约定做什么。** 假设对账最费时间的是导入中断后逐笔排查重复记录。先做安全重试，月报和分类以后再说。

> **你**　导入到一半断了，重新导入时别多记账。
>
> **BuildSaga**　我会准备三笔交易，在只写入第一笔后中断。重试两次，每个交易编号应该恰好出现一次。先在本地做出能试用的版本。

**第二天，需求变了。** 你补充说，同一家店同一分钟可能有两笔同额消费。BuildSaga 保留原约定，把新例子加进验收条件，再看已有结果还证明了什么。

> **你**　我把导入界面改了。继续，别覆盖我的改动。
>
> **BuildSaga**　我会保留你的界面改动。上次验证了重试不会增加重复记录，但没试过同额的两笔交易。我会先补上这个例子，再从你改过的界面完整试一次。

**交付时，分开报告三个结果。** 下表是所有本地用例通过后应看到的示例。你可以追问每条已验证的结论，查看输入、观察结果和验证时间。

| 你关心的问题 | 示例结论 | 依据和边界 |
| --- | --- | --- |
| 能在哪里使用？ | 可在本地运行，尚未上线 | 在干净环境按说明启动，从界面完成导入。 |
| 满足约定了吗？ | 重试与同额消费两项通过 | 交易 A 和 B 编号不同，同店、同一分钟、同额。C 作对照。中断后重试两次，三笔记录各出现一次，逐笔与原始内容相符。 |
| 对账真的更快了吗？ | 待验证 | 需要比较真实使用者处理相近账单的耗时与错误。示例数据回答不了这个问题。 |

### 每个阶段结束，先决定下一步还值不值得做

从调研有了结论、产品方案定稿，到一个功能可以试用，每次取得独立成果，BuildSaga 都会暂停向前推进。它会对照最初目标、现有产品和规划，回看过去的决定，再选择继续、返工或暂缓。决定放弃一条路线也值得复盘。

> **BuildSaga**　我回看了最初的两条自动检查。把 C 从结果里拿掉，「编号不重复」和「同额的 A、B 都在」依然通过。人工逐笔核对能发现这种遗漏。我会保留原检查，把逐笔核对也加进自动测试，再用缺 C 和完整的两份样本复验。

每次收尾留一份**内部复盘**。记录本次运行的证据、纠偏、要保留的做法和下次复验的条件。有写作价值的发现，可附在「写作素材」里。多个阶段的材料可以合写一篇，也可以只留在本地供下次研发使用。

下一阶段开始时会接回这些改进，结束时报告效果。如果新做法增加了负担却没有改善结果，可以撤销。还没碰到合适的验证场景，就保留为待验证。

### 一篇技术博客要让读者看懂什么

当一项发现能帮某类读者做出具体判断，有实现或实验支撑，也能讲出与旧文不同的内容时，再按[技术博客指南](../skills/buildsaga/references/blog.md)独立成文。全景导览提供[项目图解](#项目图解)和[技术讲解](#技术讲解)两个互链入口。讲一个机制可以沿一次状态变化深挖，写决策复盘可以从一组与预期相反的数据开始。

#### 项目图解

以 BuildSaga 自身为例。换一位助手只说「继续」，它怎样知道昨天哪些结果还算数？图里画清开发者约定验收目标，助手把目标和检查项交给本地工具，工具留下实际结果。改过文件后，新助手拿到的是变化清单和上次结果。它得先看你改了什么，再判断怎样复验。读者可以从这里跳到[变化如何影响验收](#技术讲解)。

#### 技术讲解

同一个问题可以沿 `resume` 追踪。工具从本地记录库取出当前计划和最近一次运行，再比较工作区。昨天已通过的用例仍可查，现场变化时状态为 `stale`，进度里本次有效通过数归零。画出「上次保存的结果」和「今天读到的状态」两条数据路径，给出改变其中一个文件前后的实测值。回到[原来的交接步骤](#项目图解)，读者就知道为什么只看那份旧报告不够。

用架构图解释职责和边界，用时序图追一次交接，用实测图展示不同选择的代价。选能回答读者疑问的图，附可核对的版本、关键代码和最短操作。区分设计、模拟与实测。

### 下一个项目，检验学到了什么

> **你**　我要做库存导入，上次的经验能用吗？
>
> **BuildSaga**　可以复用「中断后重试，同时检查重复和遗漏」这个实验。这里一张入库单可能有多行，按单号去重会漏算货物。我会先用同一张单的两行货物试出差别，再决定怎么改。

只有这条检查在库存项目里抓到了错误，或实际保护了已有行为，才记录一次有证据的复用。引用旧文章只能说明找到了经验。

### 工作中的选择

- **Auto** 负责在现有授权内推进。连续失败且没有新线索时，保留现场和原因，先做不受影响的工作。关闭会话后不承诺后台运行。
- **Hybrid** 可以把导入界面留给你，AI 负责导入逻辑和测试。双方约定交接条件，等你交回界面再做联合验证。
- **Learning** 可以只用在去重规则上。你先预测两笔同额消费会发生什么，再比较不同方法、动手实践。功能通过和你能独立解释原理分别记录。

你可以随时改变某个环节的分工。切换模式时保留已完成的工作和未解决的问题。付费、上线、公开发布等操作遵守已有授权范围。

### 首版怎么做

首版采用一个 Codex Skill 作为对话入口，配合一个小型本地程序。AI 负责调研、设计、编程和解释。本地程序记录任务进度、核对测试结果，发现不一致时告诉你哪些结论需要重验。已有项目优先沿用原来的需求文档和测试工具。

| 阶段 | 可亲手验证的成果 | 通过条件 |
| --- | --- | --- |
| 1 · 中断后接着做 | 从一条明确需求开始，在已有项目里完成一个本地改动。 | 新会话没有聊天历史，仍能保留人工改动。代码或要求变化后，指出哪些验证过期，沿用可确认未受影响的结果。 |
| 2 · 从问题到本地产品 | 从模糊问题出发，走完选题、设计、开发、需求变化和本地交付。 | 用真实界面、服务和数据库重放账单案例。故意漏跑、跳过或让关键测试失败，都不能报告全部通过。 |
| 3 · 把经验用到别处 | 在独立库存项目中试用前面阶段留下的检查方法。 | 先用错误实现触发失败，修复后通过，并明确哪些原有业务规则不能照搬。 |

**每个阶段都要验收复盘。** 能追溯决定和运行证据，下一阶段能找回待复验的改进。重复收尾保留人工修改。没有文章也可以开始新任务。

**有选题时独立验稿。** 先让陌生读者复述产品解决的问题，指出哪条结论值得带走。再核实实现、取舍、反例和图文对应，检查手机与桌面的可读性。工程结果、复盘和文章分开报告，发布另行决定。

三个阶段合起来才是首版目标。首版在本地工作区里一次推进一项任务，支持有明确范围的公开资料调研和可复现的本地交付。多平台持续采集、全天候执行、生产环境自动部署和团队控制台留待后续验证。

### 怎样判断值得继续

用相同的起点、任务、隐藏验收用例和预算，对比直接使用 Codex、组合现有工具、使用 BuildSaga 三种做法。优先看漏掉了什么、是否误报完成、能否恢复，再比较人工介入、返工、耗时和模型用量。如果已有工具的组合做得一样好且更省事，就缩小 BuildSaga 自己维护的部分。

[返回中文](#中文) · [English](#english)

---

## English

**Give AI an idea, come back a few days later, and say “continue.”** With BuildSaga enabled in the project, you should be able to see what works, how it was checked, and what happens next. On the next project, you should be able to point to a specific mistake you avoided because of something you learned on the last one.

The **0.1.0a11 local preview** supports [turning an idea into a product brief](discovery.md#english), [handoff and progress tracking](usage.md#english), and [testing a lesson in another project](transfer.md#english). After a brief changes, handoff highlights requirements mapped only to old test IDs and shows the counterexamples to try. You can [record the files you verified](usage.md#verify-delivery-files). [Require a specific test to read the delivery file](usage.md#require-a-test-to-read-the-delivery-file) to catch checks of a backup. When you [switch to a fresh checkout at the same commit](usage.md#resume-in-a-new-checkout), preview the goal, decision and roles without creating a task. Apply the handoff when ready and verify again locally. The longer-term experience below remains a proposal. User outcomes are still open questions.

### Who it’s for

The first release is for people building products on their own with Codex. You might only have weekends to work, delegate all the coding, or build one part yourself. BuildSaga would work in your project so you can pick up where you left off without maintaining a separate board or carrying documents between roles.

| Where you start | What BuildSaga does first | What you get |
| --- | --- | --- |
| “I like photography and have four hours a week. What could I make?” | Find a few documented problems. Compare workarounds, counterexamples, and costs. | A small experiment, or a reason to wait and a condition for revisiting it. |
| “Reconciling my accounts takes forever.” | Find the most time-consuming step and decide where the first release should stop. | A requirement you can try yourself and a list of things to defer. |
| “Fix duplicates in my existing importer.” | Read the current requirements, changes, and tests. Reproduce the problem first. | A focused change that follows the project’s conventions. |
| “Continue.” | Compare the last saved state with what changed in the meantime. | Results that still hold, changes, blockers, and the next action. |

### What a delivery looks like

Imagine a statement importer. The requests below are hypothetical. Whether people would use it remains an open question.

**Day one. Agree on a result.** Suppose people spend most of their time checking for duplicates after interrupted imports. Start with safe retries. Leave charts and categories for later.

> **You**  If an import stops halfway through, I want to retry without counting a transaction twice.
>
> **BuildSaga**  I’ll use three transactions and interrupt the import after the first write. After two retries, each ID should appear exactly once. I’ll start with a version you can try locally.

**Day two. The requirement changes.** Two purchases can happen at the same store, in the same minute, for the same amount. BuildSaga keeps the original requirement, adds the example, and checks what the earlier results still establish.

> **You**  I changed the import screen. Continue without overwriting my edits.
>
> **BuildSaga**  I’ll keep your changes. The last run checked for duplicates but never tried two purchases for the same amount. I’ll add that case and retry through your updated screen.

**At delivery, answer three questions separately.** This is an example of what you would see after all local checks passed. You can ask for the inputs, observations, and time behind each verified result.

| Question | Example answer | Evidence and limits |
| --- | --- | --- |
| Where can I use it? | Runs locally. No live deployment. | Start from a clean environment and import through the interface. |
| Does it do what we agreed? | Both retry and equal-amount cases passed. | A and B have different IDs but the same store, minute, and amount. C is a control. After an interruption and two retries, each record appears once and matches its original details. |
| Is reconciliation faster? | Awaiting evidence. | Compare real users’ time and errors on similar statements. Sample data can’t establish this. |

### Pause before deciding what comes next

Whenever a stage yields a result, from a research finding or design decision to a working feature, BuildSaga would pause. It would compare the current product with the original goal and plan, revisit earlier decisions, and decide whether to continue, rework, or defer. Abandoning an approach also deserves a review.

> **BuildSaga**　I revisited our first two automated checks. With C removed, the IDs were still unique, and A and B were both present. Comparing each record by hand would catch the omission. I’ll keep both checks, automate the full comparison, and rerun it with C missing and with all three records present.

Each stage leaves a **private retrospective** with evidence, decisions, corrections and a follow-up. Add optional writing notes when a finding merits further attention. Findings from several stages may support a single article or stay private for the next project.

The next stage picks up these changes at the start and reports their effects at the end. A change that adds work without improving results can be rolled back. If the right test hasn’t come up yet, the result stays open.

### What readers should learn from a technical post

Use the [writing guide](../skills/buildsaga/references/blog.md) when a finding can help a reader make a decision, adds something new and has evidence behind it. A project tour connects an [illustrated project overview](#illustrated-project-overview) to a [technical deep dive](#technical-deep-dive). A mechanism study might follow one state change. A retrospective might lead with an unexpected measurement.

#### Illustrated project overview

Take BuildSaga itself. When you say “continue” to a new assistant, how can it tell whether yesterday’s results still count? Show how the developer sets a goal, the assistant records it with required checks and the local tool keeps the results. After an edit, the next assistant gets both a list of changes and the earlier results. It needs to inspect those changes before deciding what to verify. Follow [the effect of an edit](#technical-deep-dive) into the implementation.

#### Technical deep dive

Follow the same handoff through `resume`. It reads the current plan and latest run from local storage and compares the workspace with the recorded snapshot. Yesterday’s passing cases remain visible. When the snapshot changes, the status becomes `stale` and progress counts zero currently verified cases. Trace the stored results and the current status separately. Compare actual output before and after a single edit. Return to [the handoff](#illustrated-project-overview) to see why the old report alone is insufficient.

Choose diagrams for the question at hand. An architecture diagram can show boundaries, a sequence diagram can trace a handoff and measured comparisons can show costs. Include the version, decisive code and a short way to reproduce the result. Distinguish plans, simulations and observations.

### Test the lesson on the next project

> **You**  Can we use what we learned for an inventory importer?
>
> **BuildSaga**  We can interrupt an import and check for both duplicates and missing rows. One receipt can have several lines, so deduplicating by receipt ID would lose stock. I’ll try two lines on one receipt before deciding what to change.

Count reuse only when the check catches a bug or demonstrably protects existing behavior in the inventory project. A reference to an old article shows that someone found it.

### Choose your role

- **Auto** works within existing permissions. When repeated failures yield no new information, it preserves the evidence and continues independent work. Background execution after you close the session isn’t guaranteed.
- **Hybrid** lets you own the import screen while AI builds and tests the importer. Agree on the handoff and verify the parts together once the screen is ready.
- **Learning** can apply just to duplicate detection. Predict what happens to two equal purchases, compare approaches, and try one. Passing tests and explaining the reasoning yourself are separate outcomes.

Switch roles for individual tasks without losing completed work or open questions. Spending money, deploying, and publishing stay within the permissions already granted.

### First release

A single Codex skill guides research, design, coding, and explanation. A small local program tracks progress, checks test reports, and identifies results that need to be verified again. Existing requirements and test tools take priority.

| Stage | What you can try | Acceptance condition |
| --- | --- | --- |
| 1 · Resume work | Make a local change in an existing project from one clear requirement. | A fresh session preserves your edits, flags stale checks after code or requirements change, and keeps results it can show are unaffected. |
| 2 · Deliver locally | Take a rough problem through discovery, design, implementation, a change of requirements, and delivery. | Replay the statement example through a real interface, service, and database. Missing, skipped, or failing required tests must prevent an all-clear. |
| 3 · Apply a lesson elsewhere | Try a check from an earlier stage in a separate inventory project. | Demonstrate a failure on a deliberately faulty implementation, pass after the fix, and identify which business rules cannot transfer. |

**Review every stage.** Trace the decision to the run and recover pending improvements in the next stage. Preserve human edits across repeated reviews. A new task can start without an article.

**Review articles separately.** Ask newcomers to explain what the product solves and what they would take away. Verify the implementation, trade-offs, counterexamples, diagrams and readability on phones and desktops. Report engineering, retrospective and editorial results separately. Publication is a separate decision.

All three stages make up the first release. Start with one active task at a time in a local workspace, focused public research, and reproducible local delivery. Continuous data collection, unattended background work, automated production deployments, and a team dashboard can wait.

### How we’ll decide whether to continue

Compare Codex alone, a combination of existing tools, and BuildSaga using the same starting point, tasks, hidden acceptance tests, and budget. Check omissions, false completion reports, and recovery first. Then compare human intervention, rework, time, and model usage. If existing tools work just as well with less effort, we’ll reduce the parts BuildSaga maintains.

[Back to English](#english) · [中文](#中文)
