# BuildSaga · 造物志

[中文](#中文) · [English](#english)

> **From an idea to a product. From every project to lasting knowledge.**
>
> 从一个想法到一个产品，让每一次创造都成为下一次创造的积累。

## 中文

[快速体验](#快速体验) · [产品能力](#产品能力) · [技术流程](#技术流程) · [首版产品方案](docs/product.md#中文)

**BuildSaga 是为独立开发者设计的 AI 研发助手。** 我们希望它能帮你把一个模糊的想法做成真正有人用的产品，也能把开发过程中的取舍、失败和发现，变成下一个项目用得上的经验。

**0.1.0a11 本地预览版**可以[从一句想法整理首版需求](docs/discovery.md#中文)，支持[项目接手、分工与进度核对](docs/usage.md#中文)，还可[把检查方法带到另一个项目](docs/transfer.md#中文)。需求改版后，接手时就能看到哪些要求只关联了旧用例，以及要用什么反例复查。交付时可[记录实际验收的文件](docs/usage.md#核对交付文件)。可[指定哪项测试必须读取交付件](docs/usage.md#让指定测试读到交付件)，防止只验到同名备用包。换到[同一提交的新工作树](docs/usage.md#在新工作树接手)时，可只读预览目标、决定和分工。确认接手后，再建立计划并在新目录验收。下文的远期体验仍是设计目标，真实用户收益有待检验。

我喜欢这个名字的原因是，它能够同时容纳我们想做的三件事。

- **Build**：把想法变成真正可以使用的产品。
- **Saga**：记录整个产品的设计、演进、决策与成长历程。
- **造物志**：既有创造产品的含义，也有沉淀知识、记录经验的含义。

### 快速体验

**已有项目，直接说目标。** [安装到可信的项目测试环境](docs/usage.md#接手一个项目)后，告诉 Codex「用当前环境的 `buildsaga skill` 找到指南并按它接手。修好书单里带空格的重复书名，保留书名中间的空格。」它会核对已有改动、选择检查并验证实际结果。换会话说「用 BuildSaga 继续」。安装包自带指南，不会修改个人配置。

**先试一个想法。** 在 Codex 里引用 [BuildSaga Skill](skills/buildsaga/SKILL.md)，告诉它「交片前我总担心漏掉照片。先帮我判断值得做什么」。Codex 负责查证和撰写简报，可以建议先查证、暂缓或小试。命令行在本地保存每版决定，并把具体要求接到工程检查。

需要 Git 和 Python 3.11 以上版本。在仓库根目录用 [uv](https://docs.astral.sh/uv/) 运行，也可以在独立环境中用 `python -m pip install -e ".[test]"` 安装后用 `python examples/discovery.py` 或 `python examples/handoff.py`。

```sh
uv run --locked --extra test python examples/discovery.py
uv run --locked --extra test python examples/handoff.py
```

摄影演示读取[预写的示例简报](examples/photo-brief.json)，用合成清单找出两场拍摄中漏交的第二张同名照片。无须提供真实照片。加上 [`--revision`](docs/discovery.md#回看为什么改了需求)，可以追踪一次暂缓和恢复，看看为什么原来的两项检查都通过了，仍会少交归档版。

账单演示会在临时仓库里重试一张账单。第二条检查被跳过时，pytest 返回 0，BuildSaga 仍会指出缺口。再模拟一次人工编辑，换进程接手、补齐样本、复现漏账、修复后重验。演示结束会自动清理临时仓库。

**从空项目做成的小工具。** 为了发现打包时漏掉的图片和文档，两次独立的 AI 会话从一句困扰开始，留下失败样本并接手修复。[试用指南检查器](examples/guidecheck/README.md#中文)可以在本地复现漏图、补齐和导出报告。它单独安装。

想试交付成果，可以用 Python 3.11 以上版本执行 `python examples/statement/server.py`，打开[本地账本](http://127.0.0.1:8765/)，在「日常」和「旅行」[各导入两次示例账单](examples/statement/README.md#中文)。每个账户应各有三笔，合计各 118.20 元。仅使用合成数据。

运行 `uv run --locked --extra test python examples/transfer.py`。同一张入库单上有两行茶叶，前一次只记入 5 件货物，改正后记全 10 件。[查看迁移实验](docs/transfer.md#中文)

[在自己的项目里使用](docs/usage.md#中文) · [查看演示代码](examples/handoff.py)

### 产品能力

下面是我们设想的完整体验。[首版](docs/product.md#中文)先做到能在本地复现和交付，自动部署留待后续。

你可以带着明确的需求开始，也可以只说说自己的兴趣、能投入的时间，或一件反复困扰你的小事。

> 「每个月对账都要花掉我一整个晚上。能不能做个工具帮我？」

**先弄清楚时间花在了哪里。** BuildSaga 会帮你寻找有相似困扰的人，了解他们现在的做法。假设大家都提到，账单导入一旦中断，重试后就得花几个小时逐笔排查重复记录。这就给了第一版一个明确的目标。如果现有工具已经能解决问题，你也可以就此停下。

**做出能让用户试用的第一版。** 你和 BuildSaga 约定，导入中断后可以放心重试。同一笔交易只记一次，两笔金额相同的真实消费都要保留。BuildSaga 会围绕这个约定设计操作步骤、完成开发、检查结果，并在你授权后上线。

**随时接着做。** 哪怕隔了一个月再回来，你也能查到当初为什么先做账单导入、暂缓月度图表，哪些情况已经试过，还有哪些问题没解决。如果需求变了，你也能看到变化的原因。

**看看用户是否真的省了时间。** 重新导入后账目准确，说明功能符合约定。用户下次对账用了多久、还需不需要逐笔检查，要等他们实际用过才知道。没有反馈时，这个问题会保留为「待验证」。

**每个阶段都回头看一次。** BuildSaga 会先停下来，对照最初的目标和实际结果，检查当初的决定是否还合适。有效的做法留下，走偏的地方及时改，下一阶段再检查改动有没有用。

**把这次发现讲给不同的读者。** 除了内部复盘，你还会得到一份中文博客草稿。想了解产品怎样运作，可以读[项目图解](docs/product.md#项目图解)，跟着一张账单看为什么重试后还得拿原单核对。想弄清检查为什么会漏掉问题，可以直接读[技术讲解](docs/product.md#技术讲解)，试着拿掉一笔交易，看看哪些检查能发现它。

**把这次经验带到下一次创造。** 下次做库存管理时，BuildSaga 可以提醒你试一试，入库单导入到一半中断了，重试会不会多算或漏算一批货？

#### 你想参与多少，由你决定

- **自主模式（Auto）**　你定目标和授权范围，AI 负责推进，遇到需要你判断的事情再停下来。
- **协作模式（Hybrid）**　你挑选想亲手完成的部分，和 AI 分工，互相检查结果。
- **学习模式（Learning）**　你选一个想学会的环节，AI 讲解不同做法，陪你练习和复盘。

同一个项目里，你可以随时切换模式，也可以只对某个功能切换。

### 技术流程

下面以账单导入为例，展示一条候选技术流程。工具用于说明各环节如何配合，最终选型仍需通过实际项目验证。

| 研发环节 | 候选工具与方法 | 在账单导入中怎么用 |
| --- | --- | --- |
| 发现需求 | 公开信息检索、调研 Skill | 对照用户反馈、替代方案和反例，标明来源与待验证的假设。 |
| 设计产品 | Markdown 需求文档、Mermaid 流程图 | 画出导入、中断和重试路径，写下哪些交易应当保留。 |
| 设计方案 | 架构决策记录（ADR）、Git | 比较按交易编号或交易特征识别重复记录的风险，保留取舍和变更历史。 |
| 规划与执行 | 任务清单、执行脚本、重试上限 | 把导入、重试和结果核对拆成可验收的任务。反复失败时停止重试，保留失败现场。 |
| 开发与审查 | Codex、Git worktree、独立审查 | 在隔离的工作区实现重试逻辑，分别审查需求覆盖和代码质量。 |
| 中断与恢复 | `AGENTS.md`、任务记录、`git diff` | 新会话读取协作规则，核对代码改动和上次测试结果，从尚未通过的用例继续。 |
| 测试与验收 | 单元测试、集成测试、Playwright | 模拟写入一半时中断，再从界面重试，逐笔检查是否重复或遗漏。 |
| 交付与回访 | Docker Compose、CI/CD、健康检查、用户回访 | 复现运行环境，获授权后部署，核实线上版本，再比较用户使用工具前后的对账耗时。 |
| 复盘与复用 | 回归测试、Markdown 博客草稿、可复用脚本 | 项目图解展示导入与核对怎样配合。技术讲解用架构图、流程图、数据流转图和示例图解释漏检原因，提取库存项目能复用的检查方法。 |

[返回中文开头](#中文) · [English](#english)

---

## English

[Quick start](#quick-start) · [Product overview](#product-overview) · [Technical workflow](#technical-workflow) · [First release proposal](docs/product.md#english)

**BuildSaga is an AI assistant for independent developers.** Our goal is to help you turn a rough idea into a product people use and carry what you learn from each decision, setback, and discovery into your next project.

The **0.1.0a11 local preview** supports [turning an idea into a product brief](docs/discovery.md#english), [handoff and progress tracking](docs/usage.md#english), and [testing a lesson in another project](docs/transfer.md#english). After a brief changes, handoff highlights requirements mapped only to old test IDs and shows the counterexamples to try. You can [record the files you verified](docs/usage.md#verify-delivery-files). [Require a specific test to read the delivery file](docs/usage.md#require-a-test-to-read-the-delivery-file) to catch checks of a backup. When you [switch to a fresh checkout at the same commit](docs/usage.md#resume-in-a-new-checkout), preview the goal, decision and roles without creating a task. Apply the handoff when ready and verify again locally. The longer-term experience below remains a proposal. User outcomes are still open questions.

I like the name because it captures three things we want to do.

- **Build** means turning an idea into a product people can use.
- **Saga** tells the story of how the product took shape, the decisions behind it, and how it grew.
- **造物志** (*Zàowùzhì*) brings together the act of making something and keeping a record of what we learned along the way.

### Quick start

**Already have a project?** [Install in its trusted test environment](docs/usage.md#pick-up-a-project) and tell Codex “Use `buildsaga skill` in this environment to find and follow the guide. Fix duplicate book titles caused by surrounding spaces. Keep spaces inside titles.” Codex can inspect edits, select checks and verify the result. In a new session, say “Continue with BuildSaga.” The package includes the guide and leaves personal settings untouched.

**Start with an idea.** Point Codex to the [BuildSaga skill](skills/buildsaga/SKILL.md) and say “I worry about missing a photo when I deliver a shoot. What is worth trying first?” Codex checks available evidence, writes the brief and recommends researching further, pausing or running a small experiment. The CLI saves revisions locally and links requirements to engineering checks.

Use Git and Python 3.11 or later. Run the demo from the repository root with [uv](https://docs.astral.sh/uv/). Alternatively, run `python -m pip install -e ".[test]"` in a virtual environment, then `python examples/discovery.py` or `python examples/handoff.py`.

```sh
uv run --locked --extra test python examples/discovery.py
uv run --locked --extra test python examples/handoff.py
```

The photo demo loads a [prepared brief](examples/photo-brief.json) and finds a missing delivery when two shoots share a filename. It uses synthetic lists and reads no photos. Add [`--revision`](docs/discovery.md#trace-a-change-in-requirements) to follow a pause and restart, and see why two passing checks missed an archive copy.

The ledger demo retries a statement import in a temporary repository. When a required test skips, pytest exits with 0 and BuildSaga flags the gap. A fresh process then detects a manual edit. Restoring the sample exposes a missing payment. The demo fixes the bug, reruns the checks, and cleans up the temporary repository.

**A tool built from an empty project.** Two independent AI sessions took a packaging problem from an initial idea through a failing example and a fix. [Try the guide checker](examples/guidecheck/README.md#english) to find a missing image, restore it and export a report. It installs separately.

To try the ledger, run `python examples/statement/server.py` with Python 3.11 or later. Open the [local ledger](http://127.0.0.1:8765/) and [import the sample twice](examples/statement/README.md#english) in both Daily and Travel. Expect three entries totaling ¥118.20 in each account. Use synthetic data only.

Run `uv run --locked --extra test python examples/transfer.py`. A receipt with two tea lines exposes a missing entry. The corrected version records all 10 units instead of 5. [Explore the transfer experiment](docs/transfer.md#english)

[Use it in your project](docs/usage.md#english) · [Demo source](examples/handoff.py)

### Product overview

This is the longer-term vision. The [first release](docs/product.md#english) focuses on reproducible local delivery. Automated deployment comes later.

You can start with a specific request, tell BuildSaga what interests you and how much time you have, or describe a problem you keep running into.

> “I lose an entire evening every month reconciling my accounts. Could we build something to help?”

**Find out where the time goes.** BuildSaga would help you find people with the same problem and see how they handle it today. Suppose most of that evening goes into checking for duplicate transactions after an interrupted import. That gives the first release a clear focus. If an existing tool already solves the problem, you can stop there.

**Put a first version in people’s hands.** You and BuildSaga agree on what a safe retry means. Each transaction should appear once, and two genuine purchases for the same amount should both appear on the statement. BuildSaga would design the steps, build the feature, check the result, and deploy it with your approval.

**Pick up where you left off.** Come back a month later and you can see why you prioritized imports over monthly charts, what you tried, and what remains unresolved. If a requirement changed, you can trace the reason.

**Check whether people actually save time.** Accurate records after a retry show that the feature works as agreed. How long does reconciliation take now? Do people still check every entry? Those questions stay open until someone uses the product and reports back.

**Pause at the end of each stage.** BuildSaga would compare the results with your original goal and revisit earlier decisions. Keep what worked, correct what went off course, and check the effects in the next stage.

**Share what you learned.** Alongside the private retrospective, you’d get a blog draft in Chinese. The [illustrated project overview](docs/product.md#illustrated-project-overview) follows a statement through a retry and explains why you still need the original to check the result. Readers who want to investigate a missing payment can go straight to the [technical deep dive](docs/product.md#technical-deep-dive), remove a transaction and see which checks catch it.

**Bring the lesson to the next project.** Later, while building an inventory tool, you could revisit the same failure. If an import stops halfway through, could retrying count a shipment twice or lose it entirely?

#### Choose how involved you want to be

- **Auto** lets you set the goal and limits. The AI handles the work and pauses when a decision needs your judgment.
- **Hybrid** lets you take on the parts you care about and review the results together with the AI.
- **Learning** lets you choose a skill to master. The AI explains different approaches, guides your practice, and helps you review what you learned.

You can switch modes at any time, even for a single feature.

### Technical workflow

Here’s one possible workflow for the statement importer. The tools illustrate how the stages could fit together. We’ll evaluate them on a real project before choosing a stack.

| Stage | Candidate tools and methods | Example for the statement importer |
| --- | --- | --- |
| Discovery | Public web search, research skills | Compare user reports, existing solutions, and counterexamples. Record sources and assumptions to verify. |
| Product design | Markdown requirements, Mermaid diagrams | Map the import, interruption, and retry paths. Specify which transactions the importer must keep. |
| Technical design | Architecture decision records (ADRs), Git | Compare the risks of matching on transaction IDs or transaction details. Keep the rationale and change history. |
| Planning and execution | Task lists, scripts, retry limits | Give importing, retrying, and reconciling records separate acceptance criteria. Stop repeated failures and save the evidence. |
| Development and review | Codex, Git worktrees, independent review | Implement retries in an isolated workspace. Review requirement coverage and code quality separately. |
| Session recovery | `AGENTS.md`, task records, `git diff` | Read project instructions, check changes against the last test run, and resume with the outstanding cases. |
| Testing and acceptance | Unit and integration tests, Playwright | Interrupt a write halfway through, retry through the UI, and check each record for duplicates or omissions. |
| Delivery and follow-up | Docker Compose, CI/CD, health checks, user interviews | Reproduce the environment, deploy with approval, verify the live version, and compare reconciliation times before and after adoption. |
| Retrospective and reuse | Regression tests, blog drafts in Markdown, reusable scripts | Show how importing and reconciliation work together in the overview. Use architecture diagrams, flowcharts, data flow diagrams, and illustrated examples in the deep dive to explain the missed transaction and identify a check the inventory project can reuse. |

[Back to English](#english) · [中文](#中文)
