# guidecheck

[中文](#中文) · [English](#english)

## 中文

发布 Python 包前，检查构建好的 wheel 中一份 UTF-8 Markdown 指南。命令只读归档，离线核对图片和相对链接指向的文件。即使源码和包里都有新图，指南里残留的旧图名也会被报告。

进入 `examples/guidecheck`，下文称它为项目根目录。用 Python 3.11 或更高版本安装。下面用 uv 和独立环境，已有可信环境且依赖齐全时可直接运行最后一行。将两个参数换成本机 wheel 文件和其中的指南路径。

```sh
uv venv .venv
uv pip install --python .venv/bin/python .
.venv/bin/python -m guidecheck dist/kitdemo-1.0-py3-none-any.whl kitdemo/docs/guide.md
```

- 退出 0 时无输出。只表示所查文件齐全。
- 退出 1 时每个缺件一行，按包内路径排序并去重。若指南引用 `../images/view.svg`，而图片缺失，输出为 `kitdemo/docs/guide.md -> kitdemo/images/view.svg`。修正引用或把文件加入包，再构建并重跑同一命令。
- 退出 2 时查看标准错误。检查参数、归档、指南路径和编码。

只用于可信的纯 Python wheel 的普通包目录。相对路径以指南所在目录为起点，按包内文件名精确匹配。忽略查询串和锚点，`setup%20page.md#start` 会检查 `setup page.md`。以 `/`、`/.`、`/..` 结尾或只有 `.`、`..` 的目录引用跳过。无尾斜杠的普通名称按文件处理。不执行包代码，不跟进下一份文档，不查网页、绝对路径、越出归档的路径、原始 HTML 或锚点是否有效。不模拟 `.data` 的安装重排，不处理源码分发包。

**导出报告。** 在命令末尾加 `--format csv > report.csv`，选择新的输出文件名。退出 0 时只有一行 `guide,missing`，退出 1 时每个缺件另占一行。退出 2 表示未完成检查，不能把空文件当成通过。重定向会覆盖同名文件。报告使用 UTF-8，路径按原值导出，导入表格时将两列按文本读取。

本地复验可按下方[示例](#demo)在空目录中合成一个 wheel，先漏图再补齐。运行完整测试可在项目根目录执行 `uv pip install --python .venv/bin/python '.[test]'` 和 `.venv/bin/python -m pytest -q`。

## English

Before publishing a Python package, check one UTF-8 Markdown guide in the built wheel. The command reads the archive offline and checks local image and link targets. It can catch a stale filename even when both the source and the wheel contain the renamed file.

Start in `examples/guidecheck`, the project root for these commands. Install with Python 3.11 or later. These commands use uv and a separate environment. With dependencies already installed in a trusted environment, run the last line using its interpreter. Replace both arguments with your wheel file and the guide's path inside it.

```sh
uv venv .venv
uv pip install --python .venv/bin/python .
.venv/bin/python -m guidecheck dist/kitdemo-1.0-py3-none-any.whl kitdemo/docs/guide.md
```

- Exit 0 is silent. All checked files exist.
- Exit 1 lists each missing target once, sorted by archive path. For a missing `../images/view.svg`, expect `kitdemo/docs/guide.md -> kitdemo/images/view.svg`. Correct the link or include the file, rebuild the wheel and rerun the command.
- Exit 2 reports an error on stderr. Check the arguments, archive, guide path and encoding.

Use trusted pure Python wheels with ordinary package directories. Paths resolve relative to the guide and must match archive names exactly. Query strings and fragments are ignored, so `setup%20page.md#start` checks `setup page.md`. Directory links ending in `/`, `/.`, or `/..` and bare `.` or `..` are skipped. Other plain names are treated as files. The command does not run package code, follow linked documents, inspect raw HTML, validate anchors or check external, absolute or out-of-archive paths. It does not simulate `.data` relocation or support source distributions.

**Export a report.** Append `--format csv > report.csv` with a fresh output name. Exit 0 gives just the header `guide,missing`. Exit 1 adds one row per missing target. Exit 2 means the check could not finish. An empty file is inconclusive. Redirection overwrites existing files. The CSV contains literal paths in UTF-8. Import both columns as text.

The [demo](#demo) builds a sample in a fresh directory, first omitting the image and then restoring it. To run the full suite from the project root, use `uv pip install --python .venv/bin/python '.[test]'` followed by `.venv/bin/python -m pytest -q`.

## Demo

在项目根目录运行。预期先看到缺图路径和退出码 1，再看到退出码 0。示例依赖 `wheel`，临时目录会自动清理。

Run from the project root. Expect the missing image path and exit code 1, then exit code 0. The example uses `wheel` and cleans up its temporary directory.

```sh
uv pip install --python .venv/bin/python '.[test]'
.venv/bin/python - <<'PY'
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from wheel.wheelfile import WheelFile

guide = "kitdemo/docs/guide.md"
with TemporaryDirectory() as work:
    wheel = Path(work) / "kitdemo-1.0-py3-none-any.whl"
    for include_image in (False, True):
        with WheelFile(str(wheel), "w") as package:
            package.writestr("kitdemo/__init__.py", "")
            package.writestr(guide, "![Preview](../images/view.svg)\n[Setup](setup%20page.md#start)")
            package.writestr("kitdemo/docs/setup page.md", "# Start")
            if include_image:
                package.writestr("kitdemo/images/view.svg", "<svg/>")
            package.writestr("kitdemo-1.0.dist-info/METADATA",
                             "Metadata-Version: 2.1\nName: kitdemo\nVersion: 1.0\n")
            package.writestr("kitdemo-1.0.dist-info/WHEEL",
                             "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
        result = subprocess.run([sys.executable, "-m", "guidecheck", wheel, guide], cwd=work)
        print("exit", result.returncode, flush=True)
PY
```
