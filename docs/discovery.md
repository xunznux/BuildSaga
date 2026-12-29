# BuildSaga · 从想法到一页需求 / From an idea to a product brief

[中文](#中文) · [English](#english) · [BuildSaga](../README.md)

## 中文

### 先说说困扰

在 Codex 中引用 [BuildSaga Skill](../skills/buildsaga/SKILL.md)，直接说出想法、能投入的时间或最近遇到的困难。

> 每次给客户交照片，我都担心漏交。只有周末能做这件事。先帮我判断什么值得试。

Codex 会用现有资料和获准访问的来源核对问题、替代做法和反例，给出一页建议。你可以只看建议。还没有仓库也可以先在对话里完成这一步。有明确需求时，可直接[建立工程计划](usage.md#中文)。

**示例建议**　先拿两场拍摄的文件清单试一次。两场都拍了第 001 张，只交第一场时，工具应指出缺少第二场。先不读取照片、不上传。如果实际交付会统一改名，先确认对应关系。如果已有导出工具能可靠提示漏交，可以暂缓开发。

建议里会说明使用者、现有做法、尚未证实的假设、首版范围、暂缓项和观察效果的方式。每条可验收的要求都要说明操作、预期和能揭穿错误实现的反例。

### 运行一个例子

在仓库根目录用 Git、Python 3.11 以上和 [uv](https://docs.astral.sh/uv/) 运行。这个演示读取[预先写好的简报](../examples/photo-brief.json)，在临时 Git 工程中用合成文件名跑两次测试，结束后清理。

```sh
uv run --locked --extra test python examples/discovery.py
```

第一版只比文件主名，错误地认为没有漏交。修正后保留相对目录，结果为 `['B/001']`。全交和未交两组都通过时，仍需检查只交其中一场。加 `--json` 可核对原始想法、简报、计划和两次结果。重放只证明示例行为，实际节约多少时间还需用户试用。

### 回看为什么改了需求

同一张照片要交网页版和归档版。旧方案只查原名，网页版到了就会显示齐全。先暂停按序号猜名字，拿到独立约定的完整输出清单后，再增加一条验收要求。用下面的命令在临时工程重放整个过程。

```sh
uv run --locked --extra test python examples/discovery.py --revision
```

[导出手册](https://docs.darktable.org/usermanual/5.8/en/module-reference/utility-modules/shared/export/)说明一个选片可以有多个输出。演示使用预写的资料摘要和合成清单，离线运行，不访问导出软件。约定名称唯一且完整，只交 `A/001.JPG` 时，R1、R2 仍通过，R3 失败。改按预期名称逐个核对，缺少的归档版为 `archive/1001.JPG`。缺少可靠清单时应先问清对应关系。名称齐全也不能证明内容正确或客户已签收。

在自己的工作树里，按实际编号运行以下只读命令。演示结束会清理临时项目，加 `--json` 可一次看到 `revision.changes` 和前后结果。

```sh
buildsaga progress
buildsaga changes i2 i4
buildsaga --json changes i2
```

- `changes` 比较同一想法的两版。省略末版时取该想法的最新版本。逐版列出决定、理由、下一步和依据变化，再对照首尾范围和验收要求。可从 `brief i2` 查起点的完整依据。中间版本的完整要求用对应编号回查。
- 按要求编号比较操作、预期和反例。未列出只表示该版没有写。依据按完整内容比较，改写视为移出和列入，曾在本次范围出现的同一条依据可重新列入。程序不判断来源真假或因果。
- `progress` 分开显示已纳入计划的修订和最新提案。总数旁列出生效的简报版本。
- 同一任务先后采纳多版简报时，`resume`、`check` 和 `progress` 会逐条回看要求最近一次新增或修改。如果当前映射全部来自那次变更前的工程必测项，`brief.recheck` 会列出版本、要求编号、操作、预期和反例。只改理由不会清除此提示。
- `brief.comparison.reused` 只描述最近一对已采纳简报。即使那里为空，更早变更的要求仍可能需要复核。同名用例可能已有新断言，新增标识也可能只测旧行为。提示不改变核验结果。

### 接续一个想法

Skill 负责撰写和判断，命令行负责记录和核对。CLI 不会自行联网或生成调研结论。以下是 [安装后](usage.md#中文) 的可选操作。持久保存需要本地 Git 工作树，写简报时无需 pytest 或测试文件。**首次写入想法会升级本地记录库至 v4，旧客户端无法打开。** 先备份重要的 `.buildsaga/local/`。旧客户端有未完核验时，需等结果写回，或先核对中断现场再处理。只读操作不会升级。简报保存在 Git 忽略的本地 SQLite 中，历史记录可读，未加密。只写脱敏内容。

以下假设在全新工作树中按顺序得到 `i1` 和 `i2`，使用时换成实际编号。示例将安装好的命令从 BuildSaga 源码目录指向一个已有的空 Git 工程。

```sh
buildsaga -C ../photo-project idea '交片前我总担心漏掉照片'
buildsaga -C ../photo-project brief --save i1 < examples/photo-brief.json
buildsaga -C ../photo-project brief
buildsaga --json -C ../photo-project brief i1
```

- `idea` 先记录方向。用 `brief` 看最近一次写入的 Markdown，`brief i1` 看指定版本，`history` 查全部想法及关联。另一个想法有更新不影响当前想法的版本。
- 每次保存都要基于该想法最新版，提交**完整的新简报**。旧版保留。继续调查用 `explore`，暂缓用 `hold`，小试用 `pilot`。每种决定都要填理由和下一步。暂缓时写明重启条件。
- 输入是最多 64 KiB 的 UTF-8 JSON。最简例子为 `{"decision":"hold","reason":"导出工具已能提示漏交","next":"遇到真实漏报时重新评估"}`。小试的完整字段见[示例](../examples/photo-brief.json)。依据可留空，也可逐条记录来源、日期、样本范围和发现，区分观察、反馈、购买行为、模拟与推断。程序仅检查格式，来源与结论仍需审阅。

### 把要求接到测试

只有同一想法最新的 `pilot` 可以作为新计划的简报基线。获准开发后，用目标工程的实际 pytest 标识替换下面的示例。每条要求至少映射一次，允许共享测试。计划不会自动生成或运行测试。

```sh
buildsaga -C ../photo-project plan --brief i2 \
  --map R1=test_photo.py::test_all_or_none \
  --map R2=test_photo.py::test_same_name
buildsaga -C ../photo-project progress
```

使用 `check` 时仍会跑全套 pytest。核对每项要求关联的用例和总体状态，另查断言是否充分。工作区变化时旧检查标为过期。保存新简报不会替换当前开发计划。用 `revise --brief i3 --reason '变更依据'` 加完整映射接入同一想法的新修订，保留旧必测项。普通工程修订仍可沿用已有基线。需要多个实验时每个工作树一次推进一项任务。

## English

### Start with a problem

Point Codex to the [BuildSaga skill](../skills/buildsaga/SKILL.md). Describe an interest, a time constraint or something that went wrong.

> When I deliver photos, I worry about missing a shot. I only have weekends. Help me decide what to try first.

Codex can compare available evidence, alternatives and counterexamples, then write a short recommendation. You can start in chat before creating a repository. If the requirement is already clear, go straight to [engineering planning](usage.md#english).

**An example recommendation**　Try two shoots that both contain shot 001. Deliver just the first one and check whether the tool names the missing shoot. Use file lists only, with no image access or uploads. Check the matching rule first if files are renamed. If existing export software already finds missing shots reliably, put the project on hold.

A brief captures the audience, current workaround, assumptions, first useful outcome, exclusions and how to measure the effect. Each requirement pairs an action and expected outcome with a counterexample that would expose a faulty implementation.

### Run the example

From the repository root, use Git, Python 3.11 or later and [uv](https://docs.astral.sh/uv/). The demo loads a [prepared brief in Chinese](../examples/photo-brief.json) and checks synthetic filenames twice in a disposable Git project.

```sh
uv run --locked --extra test python examples/discovery.py --json
```

Matching only the stem initially reports no missing files. Keeping the relative directory gives `['B/001']`. Checking all or none alone misses this partial delivery bug. The output includes the idea, brief, plan ID and both runs. Real time savings require user trials.

### Resume an idea

The skill handles analysis and writing. The CLI stores decisions and checks their structure. It does not fetch evidence or generate research. After [installation](usage.md#english), you can also work directly in a local Git worktree. Saving a brief requires no tests or pytest installation. **The first idea write upgrades local state to v4. Older clients cannot open it.** Back up important `.buildsaga/local/` records first. Finish or reconcile any pending checks with the old client before upgrading. Reads leave the schema unchanged. Briefs and their history live in a Git-ignored, unencrypted SQLite database. Remove sensitive data before saving.

Run the installed CLI from the BuildSaga source directory, pointing to an existing empty Git project. Replace the sample revision IDs with the ones returned.

```sh
buildsaga -C ../photo-project idea 'I worry about missing a shot when delivering photos'
buildsaga -C ../photo-project brief --save i1 < examples/photo-brief.json
buildsaga -C ../photo-project brief
buildsaga --json -C ../photo-project brief i1
```

- `idea` records a starting point. Use `brief` for the most recent Markdown write, `brief i1` for a particular revision and `history` for ideas and plan links. Ideas have independent revision chains.
- Save a complete new snapshot against the latest revision of that idea. Earlier snapshots remain available. Choose `explore`, `hold` or `pilot`. Give a reason and next action. On hold, describe what would reopen the decision.
- Input is UTF-8 JSON up to 64 KiB. A minimal example is `{"decision":"hold","reason":"Export already checks completeness","next":"Reassess after a missed delivery"}`. The [example](../examples/photo-brief.json) shows the pilot fields. Optional evidence items use `kind` (observation, feedback, purchase, simulation or inference), `source`, `date` (YYYY-MM-DD), `scope` and `finding`. Review the source and conclusion separately.

### Connect requirements to tests

Only the latest `pilot` for an idea can become a new plan baseline. When development is authorized, supply actual pytest IDs from the target project. Map every requirement at least once. Requirements can share tests. Planning does not create or execute tests.

```sh
buildsaga -C ../photo-project plan --brief i2 \
  --map R1=test_photo.py::test_all_or_none \
  --map R2=test_photo.py::test_same_name
buildsaga -C ../photo-project progress
```

`check` still runs the full suite. Review the mapped results, overall status and assertion quality separately. Workspace edits mark old results stale. New brief revisions leave the current plan intact. To follow a newer revision of the same idea, use `revise --brief i3 --reason 'What changed'` with the full mapping and keep earlier required tests. Ordinary engineering revisions preserve the original baseline. Each worktree supports one active engineering task.

### Trace a change in requirements

One shot needs both a web copy and an archive copy. The old rule finds the web copy and stops. Pause automatic matching until an independent list specifies both expected names. Replay the change in a temporary project.

```sh
uv run --locked --extra test python examples/discovery.py --revision --json
```

The [export manual](https://docs.darktable.org/usermanual/5.8/en/module-reference/utility-modules/shared/export/) documents multiple outputs for one selection. The example replays a prepared observation offline using unique, complete expected names and synthetic lists. With only `A/001.JPG` present, R1 and R2 still pass while R3 fails. Checking each expected output identifies the missing `archive/1001.JPG`. Confirm the mapping first if no reliable list exists. Names alone cannot establish correct content or receipt.

Inspect `revision.changes` and the before/after checks in the output. The demo removes its worktree. In your own project, use your actual IDs with these read-only commands.

```sh
buildsaga progress
buildsaga changes i2 i4
buildsaga --json changes i2
```

- Compare two revisions of one idea in chronological order. Omit the end ID for the latest revision of that idea. Follow decisions, reasons, next steps and evidence changes through each revision, then compare scope and requirements at the endpoints. Use `brief i2` for starting evidence and `brief` with an intermediate ID for its full requirements.
- Requirements match by ID and compare action, expectation and counterexample. Omission means only that a revision leaves the item out. Evidence matches all fields. Rewording removes and adds an entry. Identical records can reappear within the range. The tool cannot establish truth or causality.
- `progress` separates adopted changes from pending proposals. The pass count identifies the effective brief.
- When a task adopts successive briefs, `resume`, `check` and `progress` look back to the last addition or change of each requirement. If every test ID currently mapped to it was already required immediately before that change, `brief.recheck` lists the two revisions, requirement ID, action, expected outcome and counterexample. Revising only the rationale keeps the reminder.
- `brief.comparison.reused` describes only the latest pair of adopted briefs. Even with that list empty, earlier changes may still need review. A stable ID can cover new behavior and a new ID can still exercise old assertions. The reminder does not change the check result.
