# BuildSaga · 0.1.0a12

[中文](#中文) · [English](#english) · [BuildSaga](../README.md)

## 中文

只有一个想法时，先看[从想法到一页需求](discovery.md#中文)。首次写入想法将本地库升级到 v4，旧版无法读取。

### 接手一个项目

在可信 Git 项目的 Python 3.11 以上测试环境安装 BuildSaga。已经安装的项目可以直接继续。使用本地源码时，从 BuildSaga 根目录运行 `python -m pip install .`。拿到本地 wheel 时，用实际文件路径替换 `python -m pip install ./buildsaga-0.1.0a12-py3-none-any.whl` 中的示例路径。也可以用 `uv pip install --python .venv/bin/python ./buildsaga-0.1.0a12-py3-none-any.whl`。沿用目标项目的依赖与 pytest，本仓开发环境可用 `python -m pip install -e ".[test]"`。

**交给 Codex。** 在目标项目说「用当前可信环境的 `buildsaga skill` 找到并阅读指南。帮我修好书单去重，忽略首尾空白，保留书名中间的空格。」命令即使在仓库外也能返回随包的 [SKILL.md](../skills/buildsaga/SKILL.md) 绝对路径。无需改个人配置或手填用例名。

- 只想查看时说「用 BuildSaga 看一下进度，先别改」。换会话说「用 BuildSaga 继续」。若宿主还未启用 Skill，再给出上面的定位命令或实际文件路径。安装 Python 包不会让宿主自动加载 Skill。
- 未激活环境时可指定可信可执行文件，如 `.venv/bin/buildsaga skill`。首次 `resume` 会显示当前 Python 与 pytest 的安装信息。它不加载项目测试。若缺少 pytest，先确认选对项目环境。只有想法时仍可整理简报。

**直接使用命令行。** 以下示例以已有测试的可信项目为例。把路径换成实际名称。只查状态用第一条。

```sh
buildsaga -C ./my-project resume
buildsaga -C ./my-project plan "书名去掉两端空白后按首次出现去重" --collect-file tests/test_shelf.py
buildsaga -C ./my-project check
buildsaga --json -C ./my-project resume
```

`-C` 默认为当前目录，与 `--json` 一样放在子命令前。以下三种方式按场景选择。

- 整个文件都应必测时，`plan` 和 `revise` 可重复传入 `--collect-file`，路径相对 Git 根目录。pytest 会**导入全项目测试并运行收集钩子**，BuildSaga 从中选出指定文件当次收集到的完整标识。收集限时 120 秒。任一文件未收集到用例、收集失败或检测到工作区变化，都不建立这份计划。先检查副作用再决定是否重试。
- 只选部分用例时，用 `--require 'tests/test_shelf.py::TestList::test_title[mid space]'`。可与其他文件的收集结果合并，避免重复。单独使用 `--require` 建计划不启动 pytest。
- 按简报验收用 [`--brief` 与逐条 `--map`](discovery.md#中文)，不能与按文件收集合用。

**仅在可信且已获准的项目使用收集与核验。** 它们以当前用户权限运行。参数名可能包含样本原值。选中的标识会显示并写入本地历史，先确认可以保存，必要时在 pytest 使用脱敏的 `ids=`。收集成功仅表示建立了待验清单。后续加用例不会自动改变清单，旧用例删除仍会报缺失。`check` 会运行整个套件，另需拿真实入口核对目标。

### 核对交付文件

项目已经有计划和对应测试时，先构建要交付的文件，再让测试打开这份成品。假设测试会从 `dist/guide.whl` 读取使用指南。该文件受 Git 忽略，平时替换它不会改变源码检查的结果。

**首次只带有效文件快照启动核验会将本地记录库升级到 v5，旧客户端无法再打开。** 先备份重要的 `.buildsaga/local/`，确认后续会话能使用同版或更新的 BuildSaga。只读查询和普通首次核验不触发此次升级。

```sh
buildsaga check --artifact dist/guide.whl
buildsaga --json resume
```

- 多个文件重复传 `--artifact`，每次传入完整清单。同一修订下省略则沿用上次清单。仅在确认验收范围改变后，用新清单替换或用 `check --no-artifacts` 重新核验并清空关联。新任务和新修订从空清单开始。历史保留。
- 只选可公开显示并允许保存名称与摘要的普通文件。路径从 Git 根目录起算，使用 `/` 分隔。不支持隐藏路径、上级目录、链接和特殊文件。缺件会在执行测试前停止。核验会读取所选文件，包含被 Git 忽略的文件。大文件有额外开销。
- `artifacts` 和 `history` 的 `runs[].artifacts` 保存运行前的相对路径与 SHA-256。替换内容、删除或改为链接，接手时会标记 `stale` 并在 `changed` 列出路径。核验前后观察到差异，即使事后恢复仍需重验。若只在核验结束后短暂更改又原样恢复，旧记录可能重新有效。
- 这是几个时点的比对，无法发现两次读取之间已经撤销的更改，也无法证明测试读过成品。用[指南检查器](../examples/guidecheck/README.md#中文)等独立入口，试一次漏图、一次补齐，再核对实际导出的文件。核验通过前留下的建议会以「核验前交接」单列，继续前确认它是否仍适用。

### 让指定测试读到交付件

两份同名安装包中，备用包有说明页，发给试用组的包却缺页。只记快照时，读备用包的测试仍可能通过。要查明哪个用例读了交付件，在可信项目中让测试直接检查返回的字节。假定已把一份 BuildSaga 安装包放在受忽略的 `dist/guide.whl`，将下面的用例保存到仓库根目录的 `test_built.py`。

```python
from io import BytesIO
from zipfile import ZipFile
from buildsaga import read_artifact

def test_guide(request):
    data = read_artifact(request, "dist/guide.whl")
    with ZipFile(BytesIO(data)) as package:
        guide = "buildsaga/skills/buildsaga/references/delivery.md"
        assert guide in package.namelist()
        assert package.read(guide).decode("utf-8").strip()
```

**首次启动带读取要求的核验或应用交接单会升级本地库到 v6。** 先停止旧客户端，备份重要记录，后续使用 0.1.0a10 或更新的版本。只读预览不升级。

```sh
buildsaga plan "试用组收到的包里有离线交付指南" --require test_built.py::test_guide
buildsaga check --read-by dist/guide.whl test_built.py::test_guide
```

- 已有对应计划时跳过第一条。`--read-by` 自动纳入文件，可重复指定多组路径和必测标识。同一修订内读取要求只追加，重试沿用，不能用 `--no-artifacts` 清掉。修订计划后重新指定。
- 仅备用件被读、由另一用例读取、直接打开而未用助手记录，均缺少匹配证据。即使 pytest 返回 0，BuildSaga 也会返回 1，显示 `incomplete`，对应项为 `unverified`。在 JSON 的 `missing_reads` 对照路径和用例。直接断言交付件缺页会得到 `failed`。修正后用 `check --hypothesis "已取回原件，按目录核对"` 重验。
- 助手以 pytest 根目录为准，运行 BuildSaga 核验时就是 Git 根目录。文件会完整读入内存。普通 pytest 的 JUnit 报告也可能写入路径和内容的摘要。读取记录依赖可信测试，无法证明断言消费了返回值。用一份缺页副本和完整原件独立复验。

### 检查读者实际看到的操作

上面的测试能识别缺页和空白页。若「预览」示例错误地带上 `--apply`，文件仍在且有正文，整段复制就会写入任务。先说清预期结果，再用完整件和只改一处的副本走同一入口。只想看进度时，接收目录应保持原样。改动无关说明时，这项检查也应继续通过。

[本仓的交接指南测试](../tests/test_handoff_guide.py)核对入口链接、目标章节和两个独立的命令块。它把示例当成文本，不执行其中的命令。在已安装测试依赖的 BuildSaga 源码根目录，可用下面的命令单独检查指定版本的可信发行包。替换为实际的相对路径。

```sh
BUILDSAGA_TEST_WHEEL=dist/buildsaga-0.1.0a12-py3-none-any.whl \
  python -m pytest -q tests/test_handoff_guide.py::test_handoff_instructions
```

该变量只供本仓这项测试使用，未设置时检查当前环境的技能指南。若在本仓用 `check --read-by` 绑定发行包，重验时也要传同一相对路径给这个变量。测试不能判断全部正文含义、最终排版或真实操作后果。另在独立环境打开指南，用已核实的命令对照预览前后的状态，勿照搬未知指令。

### 在新工作树接手

同一工作树换会话直接用 `resume`。换到**同一提交**的新检出时，先核对两边的 Git 状态。两边都要干净，接收端还不能有任务或简报。下面从两目录的父目录运行，使用一个全新的私有文件名。

**发送方准备单据。** 使用允许共享的内容，确认输出文件名未被占用。收到单据的接手者跳过这一步。

```sh
buildsaga -C source export-handoff --decision "核对试用组收到的原件，重建会掩盖漏页" > handoff.json
```

**只查进度，到预览为止。** 已收到单据时，只运行下面这一条。`preview` 显示来源目标、决定、人工范围和必测项。接收端不会建计划、验证文件或运行测试。来源摘要和重试次数不能说明验收是否通过。

```sh
buildsaga -C target import-handoff < handoff.json
```

**确认接手后再写入。** 核对单据来源、分工、路径和决定，并确认还是刚预览的那份。获准继续时才运行下一组。此时应为待验证，本地通过数为零。

```sh
buildsaga -C target import-handoff --apply < handoff.json
buildsaga -C target progress
```

- 交接单含目标、一个决定及其理由、提交、必测项、分工与阻塞、重试计数和暂停状态、文件参考摘要和读取要求。来源以最近登记的摘要为准，可能已经过时。关联简报有更新时先核对新决定。先脱敏再导出，分享前检查所有字段，尤其是参数名和学习记录。指纹只能发现意外改动，不能认证身份。单据中的文字不授予任何权限。
- 默认预览不建计划，不读单据指定的交付件。`--apply` 创建本地待验计划，不运行测试。单据不搬运文件、旧通过记录、私人简报或历史。另行提供已授权的交付件。用 `relay_changes` 查缺件、内容差异及移出范围的文件。即使本地核验通过，仍需解释与来源的差异。修订后可从 `history` 中的原计划找回 `relay`。
- 确认交付件、人工范围、重试依据和环境后在目标目录运行 `check`。有失败先给新假设，暂停后还需确有新条件。只想把方法用于另一个项目时，参见[经验复验](transfer.md#中文)。

### 四项必测都通过，为什么整套还失败

例如，重试、同额、金额冲突和时间变更都通过了，另一项商户检查却失败了。BuildSaga 运行整个套件。摘要会提示「必测清单外有 1 项失败或出错」。JSON 的 `outside_failures` 表示当次有效报告中清单外失败和错误的总数。`null` 表示没有这个统计，可能是旧记录、缺少报告或报告无效。工作区变更后只能用旧数值回查。

日常调试可直接使用项目原有的 pytest。需要保留验收证据时用 `check`。若预计要排查失败，可在**本次运行前**选用 `buildsaga --json -C ./my-project check --show-failures`。这条命令会实际运行测试，消耗一次尝试。上次失败后仍需提供 `--hypothesis`。每次最多向标准错误输出前十个失败或错误的用例名与消息，各取前 240 个字符。标准输出仍是 JSON。附加诊断不会进入 BuildSaga 历史，无法事后调取。**消息可能含私密值，终端或自动化日志可能留存。** 仅在受控环境中开启。默认关闭。

若 pytest 中断且报告无效，先核对现场。在授权的可信项目中用 `python -m pytest --collect-only .` 排查收集与导入错误。末尾的点很重要，BuildSaga 从仓库根显式收集，范围可能比项目默认的 `testpaths` 大。留意归档的旧测试和示例依赖。此诊断沿用本机 pytest 配置，仍会执行项目导入和收集钩子。

### 从计划到复盘

在有效任务上运行 `buildsaga progress` 对照历次目标、修订原因、历史收尾、改进复验和当前有效的必测项。工程通过数只统计本次约定的条件。过期结果显示为历史线索。用 `history` 查每次运行。按进度中的编号用 [`changes i2 i4`](discovery.md#回看为什么改了需求) 回查简报与验收变化。使用 Skill 时可从一个问题开始，[交付指南](../skills/buildsaga/references/delivery.md)说明如何识别假设、选取失败样本和组织交付。

若 `resume` 或 `check` 提示只沿用旧用例，先看 `--json` 输出的 `brief.recheck`。例如旧测试能保留同账户的两笔同额消费，改版还要求跨账户的同号交易各存一笔。用相同编号分别导入，核对页面、响应和独立读库结果。保留原断言，补齐漏掉的检查。需要调整映射时，用 `revise --brief` 带上原因和完整的新旧映射，再运行 `check`。提示依据标识和已采纳简报的变化，不会自动生成测试或判断断言充分。

```sh
buildsaga handoff hybrid --reserve "导入页面" --until "用户确认交回页面" --next "检查解析器"
buildsaga handoff learning --learn "预测同额的两笔交易是否都留下"
buildsaga handoff auto --handback "编辑者已交还，页面修改已核对"
```

以上是分工示例，按真实约定执行。默认 auto。切换模式和修订需求保留人工范围，实际交还后再记依据。整套核验缺环境或授权时用当前模式加 `--block "原因" --next "独立任务"`，恢复后加 `--unblock "依据"`。阻塞期间不能 check，阻塞或人工范围未解除时不能收尾。CLI 保存约定，不锁文件，不授予权限。首次写入交接会将本地记录库升级到 v2，旧版 0.1.0a1 无法读取，请先备份。只读命令兼容旧库。

收尾前对上一轮每项改进用 `revisit` 给出结果或延期原因。延期事项在下个任务重新出现。工程结果、原始要求、用户效果分别判断。可[运行独立账单实验](../examples/statement/README.md#中文)核对示例交付。

### 如何判断下一步

| 状态 | 如何处理 |
| --- | --- |
| `discovery` | 用 [简报](discovery.md#中文) 找回理由、依据与下一步。只记录想法时不需要测试。 |
| `empty` / `planned` | 建立目标和必测清单，或执行首次检查。每个工作树同时处理一项任务。 |
| `incomplete` / `failed` | 按 `cases` 查漏跑、跳过或失败。修正后用 `check --hypothesis "说明为什么这次应有不同结果"`。 |
| `blocked` / `pending` | 缺环境先补环境。若有开始记录却无结束记录，先核对进程和副作用。确认已停止后用 `resolve <run_id> --note "现场核对结果"`，再决定是否重跑。 |
| `stale` | 核对 `changed`，保护人工改动。旧的 `cases` 留作历史线索，不能作为本版通过的证据。 |
| `passed` | 套件成功，必测项均通过。仍需用反例复查需求覆盖，用户是否受益另行验证。 |

`resume` 和 `inspect` 都只读。命令退出码 0 表示操作成功，1 表示本次检查或收尾未通过，2 表示命令或环境错误。读到一条失败记录也算成功读取。内部 pytest 的退出码见 `exit_code`。

- 需求变动用 `revise`，参数与 `plan` 相同，另加 `--reason`。保留所有旧必测项，新版本另行核验。用 `history` 查以前的计划、运行、复盘和复验决定。
- 首次失败后最多再修两轮。相同条件连续两次同样失败会提前暂停。仅当有新依据或额外预算时，在新假设之外加 `--reopen "恢复理由"` 追加一次。
- 用 `buildsaga review` 准备目录，查看运行号和缺口。按[复盘指南](../skills/buildsaga/references/review.md)写好 `review.md`，可附「写作素材」。用 `buildsaga review --finish` 确认收尾。无须博客、配图或文章签认。进入后续任务，用 `revisit t1-r1 kept --evidence "反例与实测结果"` 记录复验，也可选 `reverted` 或 `deferred`。
- 需要写作时，按[独立指南](../skills/buildsaga/references/blog.md)组织图文。用 `buildsaga article path/to/post.md` 只读检查指定 Markdown 和行内本地 PNG、SVG，路径相对当前目录或 `-C`。无需 Git 或任务。文件问题退出 1，通过时给出 `article_digest`。普通链接、内容质量和完整脱敏仍需另查。旧收尾保留原复盘即可，复盘 JSON 中的 `article_digest` 现为 null。旧客户端不认识仅含复盘的收尾，请统一使用新版本。

[跨项目验证指南](transfer.md#中文)介绍如何使用 `lesson` 和 `adopt` 将检查方法与另一仓库中的失败和修正记录关联。首次采用将目标库升级到 v3。

### 本地数据与限制

进度保存在 Git 忽略的 `.buildsaga/local/`，包括 SQLite、工作区路径与内容摘要、运行结果、复盘和未发布稿。原始报告和终端输出不入库。目标、用例标识和说明仍需脱敏。忽略规则不提供加密或备份，清理工作树前请自行保存需要的材料。

检查在仓库根运行全套 pytest，使用新报告、独立缓存和默认 120 秒超时。若已有证据表明需要更长时间，可用 `buildsaga check --timeout 240` 单次指定 pytest 时限（整数秒）。`history` 的运行结果记录 `timeout`。超时后先核实残留进程与副作用再决定是否重跑。为保持范围一致，关闭第三方插件自动发现、环境中的 `PYTEST_*` 和 `addopts`。项目若依赖这些选项，请另按原流程验证。只支持常规 Python 测试标识。当前无法核验含子模块、未解决冲突或未忽略嵌套仓库的工作树。

每次接手会重新核对 Git 基线、分支、索引、工作区、未忽略的新文件、显式必测文件、指定交付文件和 Python、pytest 版本。任何变化都保守地要求重验。其他忽略文件、外部链接的目标、远程服务、其他已安装依赖和环境变量的变化无法可靠检测，请主动重验。

## English

Have an idea but no tests yet? Start with [the product brief](discovery.md#english). The first idea write upgrades the local store to v4. Older clients cannot read it.

### Pick up a project

Use the trusted test environment of your Git project with Python 3.11 or later. Skip installation if BuildSaga is already available. Run `python -m pip install .` from the BuildSaga source root, or use your actual local wheel path with `python -m pip install ./buildsaga-0.1.0a12-py3-none-any.whl` or `uv pip install --python .venv/bin/python ./buildsaga-0.1.0a12-py3-none-any.whl`. Keep the target project's dependencies and pytest. For BuildSaga development use `python -m pip install -e ".[test]"`.

**Ask Codex.** In the target project, say “Run `buildsaga skill` in this trusted environment and follow the guide. Fix book list duplicates. Ignore surrounding whitespace and keep spaces inside titles.” The command prints the absolute path to the bundled [SKILL.md](../skills/buildsaga/SKILL.md) even outside Git. You can leave the test IDs to Codex.

- For a read-only update, say “Check progress with BuildSaga. Leave the project unchanged.” In a new session say “Continue with BuildSaga.” If the host hasn't loaded the skill, give it the lookup command or the actual path again. Installing the package leaves Codex settings untouched.
- You can point to a trusted executable such as `.venv/bin/buildsaga skill` without activating the environment. On a new project, `resume` reports Python and pytest installation metadata without loading project tests. Check the environment if pytest is missing. You can still work on an idea without it.

**Use the CLI directly.** Substitute a trusted project and its actual test file. The first command alone checks status.

```sh
buildsaga -C ./my-project resume
buildsaga -C ./my-project plan "Trim book titles and keep first occurrences in order" --collect-file tests/test_shelf.py
buildsaga -C ./my-project check
buildsaga --json -C ./my-project resume
```

Put `-C` and `--json` before the subcommand. The project defaults to the current directory. Choose the appropriate scope.

- For whole test files, repeat `--collect-file` on `plan` or `revise` with paths relative to the Git root. pytest **imports tests and runs collection hooks across the project**. BuildSaga pins the exact IDs collected in the selected files. Collection has a 120-second timeout. An empty selection for any file, a collection error or a detected worktree change prevents creation of the plan. Check for side effects before retrying.
- For individual cases, use `--require 'tests/test_shelf.py::TestList::test_title[mid space]'`. Combine it with other files if needed, avoiding duplicate IDs. Planning with only `--require` never starts pytest.
- For a brief, keep [`--brief` with explicit `--map` entries](discovery.md#english). File collection is unavailable in this mode.

**Collect and check only in trusted, authorized projects.** Both run with your permissions. Parameter IDs may include input values. Selected IDs are displayed and saved in local history. Verify them first and use safe pytest `ids=` labels if necessary. Collection leaves every item unverified. New tests do not automatically join the required list. Removed tests still show up as missing. Run `check` for the complete suite and verify the user-facing behavior separately.

### Verify delivery files

With a plan and tests already in place, build the file first and have a test open the actual output. Suppose the test reads a guide from `dist/guide.whl`. Git ignores the package, so replacing it normally leaves the source snapshot unchanged.

**Starting the first snapshot-only check with valid delivery files upgrades the local store to v5. Older clients cannot open it afterward.** Back up important `.buildsaga/local/` data and make sure later sessions can use this version or newer. Read-only commands and an ordinary first check leave the store version alone.

```sh
buildsaga check --artifact dist/guide.whl
buildsaga --json resume
```

- Repeat `--artifact` for multiple files. Specify the entire list to replace it. Omitting the option reuses the last list in this revision. When the scope changes, use a replacement list or run `check --no-artifacts` to clear it on a new check. Each new revision or task starts with an empty list. History remains available.
- Select regular files whose paths and digests may be displayed and stored. Use Git-root-relative paths with `/` separators. Hidden paths, parent traversal, links and special files are excluded. Missing files stop the check before pytest starts. Selected files are read even when Git ignores them. Large files can add overhead.
- `artifacts` and the `runs[].artifacts` entries in `history` map paths to pre-run SHA-256 values. Replacing the contents, deleting a file or substituting a link makes handoff report `stale` and list the path under `changed`. A difference observed across a run requires another check even after restoration. If a change happened only after the run, restoring the original may make the evidence current again.
- Snapshots can miss transient changes between reads. A matching digest cannot tell you whether the tests read the file. Use an independent entry point such as the [guide checker](../examples/guidecheck/README.md#english) with a missing image and a restored one, then open the actual export. After a pass, earlier handoff advice appears separately so you can check whether it still applies.

### Require a test to read the delivery file

A backup can contain a guide that is missing from the package sent to testers. A snapshot alone allows a test of that backup to pass. In a trusted project, assert on the bytes returned to the required test. For this example, place a BuildSaga wheel at the ignored path `dist/guide.whl` and save this test as `test_built.py` at the repository root.

```python
from io import BytesIO
from zipfile import ZipFile
from buildsaga import read_artifact

def test_guide(request):
    data = read_artifact(request, "dist/guide.whl")
    with ZipFile(BytesIO(data)) as package:
        guide = "buildsaga/skills/buildsaga/references/delivery.md"
        assert guide in package.namelist()
        assert package.read(guide).decode("utf-8").strip()
```

**Starting the first check with required reads or applying a handoff upgrades the local store to v6.** Stop older clients, back up important records and use 0.1.0a10 or later going forward. Preview leaves the store unchanged.

```sh
buildsaga plan "The package sent to testers includes the offline delivery guide" --require test_built.py::test_guide
buildsaga check --read-by dist/guide.whl test_built.py::test_guide
```

- Skip the plan command if the test is already required. Repeat `--read-by` for more path and test ID pairs. It includes the file automatically. Read requirements accumulate throughout a revision, persist on retries and survive attempts to clear them with `--no-artifacts`. Specify them again after revising the plan.
- A read from a backup, a read by another test or a direct open without the helper leaves evidence missing. Even if pytest exits 0, BuildSaga exits 1 with `incomplete` and marks the case `unverified`. Inspect `missing_reads` in JSON for affected paths and IDs. An assertion that detects a missing page gives `failed`. After a fix, retry with `check --hypothesis "Restored the original package with the guide"`.
- The helper reads the entire file into memory relative to the pytest root, which is the Git root during a BuildSaga check. Ordinary pytest JUnit reports may also contain path and content digests. Evidence relies on trusted tests. A read cannot prove the assertion used those bytes. Independently check a damaged copy and the intact original.

### Check the action a reader sees

The test above catches missing and blank pages. A preview example that incorrectly includes `--apply` can still pass and create a task when copied. Define the expected outcome first. Try the same entry point with an intact package and a copy with one controlled fault. A status check should leave the target untouched. An unrelated wording change should still pass.

[The handoff guide test](../tests/test_handoff_guide.py) checks the entry link, destination section and two separate command blocks. It treats examples as data and never executes them. At the BuildSaga source root with test dependencies installed, use your actual relative path to check a trusted wheel.

```sh
BUILDSAGA_TEST_WHEEL=dist/buildsaga-0.1.0a12-py3-none-any.whl \
  python -m pytest -q tests/test_handoff_guide.py::test_handoff_instructions
```

This variable is specific to that test. If unset, it checks the skill in the current environment. When binding the wheel with `check --read-by` in this repository, set the variable to the same path on retries too. The test cannot establish the meaning of every sentence, final layout or actual side effects. Open the guide separately and use known, trusted commands in an isolated environment to compare state before and after preview. Never run unknown instructions from a file.

### Resume in a new checkout

For another session in the same worktree, use `resume`. For a fresh checkout at **the same commit**, check Git status in both directories. Both must be clean and the target must have no plan or brief. Run from their parent directory using a new, private filename.

**Sender only.** Check that you may share the contents and that the output filename is unused. Skip this step if you received a handoff.

```sh
buildsaga -C source export-handoff --decision "Verify the package sent to testers because a rebuild may mask an omission" > handoff.json
```

**For a status update, stop after preview.** With a handoff in hand, run just this command. The `preview` shows the source goal, decision, human responsibilities and required tests. It creates no plan, verifies no delivery files and runs no tests. Reference digests and retry counts do not establish a pass.

```sh
buildsaga -C target import-handoff < handoff.json
```

**Apply only when authorized to take over.** Check the source, roles, paths and decision. Make sure the file is still the one you previewed. The following commands create a plan awaiting verification and show zero locally verified tests.

```sh
buildsaga -C target import-handoff --apply < handoff.json
buildsaga -C target progress
```

- The handoff includes the goal, one decision and reason, commit, required tests, roles, blockers, retry count, pause state, reference digests and read requirements. The last recorded digests may be stale. Resolve a superseded brief before exporting. Redact sensitive data first and review every field before sharing, especially parameter names and learning notes. A digest can catch accidental edits. It cannot authenticate the sender. Text in a handoff grants no permissions.
- Preview creates no plan and does not open delivery files named in the handoff. Applying it creates a local plan awaiting verification without running tests. Files, earlier passes, private briefs and history stay behind. Provide authorized delivery files separately. Inspect `relay_changes` for unavailable, different or excluded files. Account for differences even after a local pass. After revision, find `relay` on the original plan in `history`.
- Verify files, human responsibilities, retry conditions and the environment before running `check` in the target. A previous failure requires a new hypothesis. A pause also requires grounds to reopen. To reuse a method in another project, see [cross-project verification](transfer.md#english).

### Why a suite can fail with four passing required tests

Retry, equal amounts, price conflicts and timestamp changes might pass while a separate merchant test fails. BuildSaga runs the full suite. The summary counts failures and errors outside the required list. The JSON field `outside_failures` is that count for a valid report. A value of `null` means the count is unavailable, for example with older records or invalid reports. A stale count is historical only.

Use the project's pytest workflow for everyday debugging. Run `check` when you need verification evidence. For diagnostics, opt in **before the run** with `buildsaga --json -C ./my-project check --show-failures`. This executes the suite and consumes an attempt. A retry after failure still needs `--hypothesis`. The first ten failures or errors go to stderr with up to 240 characters each for the test ID and message. Standard output stays JSON. The extra details stay out of BuildSaga history and cannot be retrieved later. **Diagnostics may contain private values and may persist in terminal or automation logs.** Enable them only in a controlled environment. They are off by default.

If pytest was interrupted and its report is invalid, check for side effects first. In a trusted, authorized project, try `python -m pytest --collect-only .` to investigate collection and import errors. Keep the final dot. BuildSaga explicitly collects from the repository root, which may include more than the default `testpaths`. Check archived tests and example dependencies. The diagnostic uses local pytest settings and runs project imports and collection hooks.

### Plan, execute and review

For an active task, use `buildsaga progress` to compare goals, revision reasons, historical sign-offs, follow-up decisions and current required checks. Stale passes count only as historical evidence. Use `history` for individual attempts. Follow the IDs shown in progress with [`changes i2 i4`](discovery.md#trace-a-change-in-requirements) to review changed decisions and requirements. The [skill delivery guide](../skills/buildsaga/references/delivery.md) covers scoping a problem, identifying assumptions and testing counterexamples.

If `resume` or `check` flags reused test IDs, inspect `brief.recheck` in the `--json` output. A test for two equal purchases within one account may miss a new requirement to keep the same ID in two accounts. Import the same ID into each and compare the page, response and an independent database read. Keep the original assertions and add the missing checks. To revise the mapping, pass the reason and all old and new mappings to `revise --brief`, then run `check` again. The reminder uses IDs and adopted brief changes. It cannot generate tests or judge their coverage.

```sh
buildsaga handoff hybrid --reserve "Import page" --until "Editor returns the page" --next "Check parser"
buildsaga handoff learning --learn "Predict what happens to two identical amounts"
buildsaga handoff auto --handback "Editor returned the page and edits were verified"
```

Adapt this example to the actual agreement. The default mode is auto. Reservations survive mode switches and revisions. Record a handback only when it happens. With the current mode, add `--block "Reason" --next "Independent work"` for a missing prerequisite or permission blocking verification. Use `--unblock "Evidence"` when resolved. A blocker prevents check. A blocker or outstanding reservation prevents sign-off. The CLI records agreements without locking files or granting permissions. The first handoff upgrades the local database to v2. Back it up first as 0.1.0a1 cannot read v2. Read-only commands still support v1.

Before sign-off, use `revisit` to record a result or a reason to defer each previous improvement. Deferred items return in the next task. Report engineering checks, requirement coverage and user outcomes separately. [Run the standalone ledger](../examples/statement/README.md#english) to explore a sample delivery.

### Choose the next step

| Status | Action |
| --- | --- |
| `discovery` | Read the [brief](discovery.md#english) for evidence and next steps. Ideas need no tests. |
| `empty` / `planned` | Define a goal and required tests or run the first check. Each worktree has one active task. |
| `incomplete` / `failed` | Inspect `cases` for missing, skipped or failing tests. After a fix, run `check --hypothesis "What changed and why it should work"`. |
| `blocked` / `pending` | Restore missing prerequisites. If a start has no matching result, inspect the process and side effects. Once it has stopped, use `resolve <run_id> --note "Observed state"` before deciding whether to rerun. |
| `stale` | Inspect `changed` and protect manual edits. The previous `cases` are historical evidence only. |
| `passed` | The suite succeeded and all required tests passed. Use counterexamples to check coverage. Verify user outcomes separately. |

`resume` and `inspect` are read-only. Exit 0 means the command succeeded, 1 means verification or review did not pass, and 2 indicates a command or environment error. Reading a failed result counts as a successful read. The pytest exit status is in `exit_code`.

- To revise a goal, use `revise` with the same arguments as `plan`, plus `--reason`. Retain all existing required tests and verify the new revision. Use `history` to inspect plans, attempts, reviews and follow-ups.
- Two repair attempts are allowed after an initial failure. The same failure twice under unchanged conditions pauses retries early. Only with new evidence or additional authorization, add `--reopen "Reason to resume"` alongside a fresh hypothesis to allow one more attempt.
- Run `buildsaga review` for the directory, run ID and gaps. Write `review.md` following the [retrospective guide](../skills/buildsaga/references/review.md). Writing notes are optional. Run `buildsaga review --finish` to close the stage without requiring a post, figures or editorial approval. In the next task, record a result with `revisit t1-r1 kept --evidence "Counterexample and result"`. Other outcomes are `reverted` and `deferred`.
- For a post, use the separate [writing guide](../skills/buildsaga/references/blog.md). Run `buildsaga article path/to/post.md` to inspect Markdown and local inline PNG or SVG files without writing anything. Paths are relative to the current directory or `-C`. No Git repository or task is needed. File issues produce exit 1. Success returns an `article_digest`. Check ordinary links, meaning and sensitive information separately. Keep old retrospectives intact. The review JSON now leaves `article_digest` null. Use the new client consistently, as old clients require an article for sign-off.

See [cross-project verification](transfer.md#english) for `lesson` and `adopt`, and how to link a method with a failure and a fix in another repository. First adoption upgrades the target store to v3.

### Local data and limits

The Git-ignored `.buildsaga/local/` directory holds SQLite state, workspace paths and digests, test outcomes, reviews and unpublished drafts. Raw reports and terminal output stay out of the database. Remove sensitive data from goals, test IDs and notes. Back up materials before cleaning a worktree. Git ignores provide neither encryption nor backups.

Checks run the full pytest suite from the repository root with a fresh report, isolated caches and a default timeout of 120 seconds. Use `buildsaga check --timeout 240` to set the pytest limit for one run in whole seconds. Run results in `history` record `timeout`. After a timeout, check for surviving processes and side effects before retrying. Plugin autoload, `PYTEST_*` variables and `addopts` are disabled. Run your project's usual validation separately if it depends on these settings. The preview targets standard Python test IDs. Submodules, unresolved conflicts and unignored nested repositories block verification.

Each handoff compares Git HEAD, branch, index, worktree, unignored new files, explicitly required test files, selected delivery files and Python and pytest versions. Any change invalidates the result. Rerun manually after changes to other ignored files, external symlink targets, remote services, other installed dependencies or environment variables.
