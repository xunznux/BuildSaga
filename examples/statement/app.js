"use strict";

const $ = (id) => document.getElementById(id);
const form = document.querySelector("form");
let selected;
let busy = false;
const whole = new Intl.NumberFormat("zh-CN");

function amount(cents) {
  const absolute = BigInt(cents < 0 ? -cents : cents);
  const fraction = String(absolute % 100n).padStart(2, "0");
  return (cents < 0 ? "-" : "") + whole.format(absolute / 100n) + "." + fraction;
}

function message(id, text = "") {
  $(id).textContent = text;
  $(id).hidden = !text;
}

function setBusy(value) {
  busy = value;
  for (const element of form.elements) element.disabled = value;
  $("refresh").disabled = value;
  $("submit").disabled = value || !selected;
}

function selectFile(file) {
  if (!file) return;
  $("file").value = "";
  const valid = file.size > 0 && file.size <= 1024 * 1024;
  selected = valid ? file : null;
  $("result").hidden = $("issues").hidden = true;
  $("filename").textContent = file.name;
  $("hint").textContent = "点击更换文件";
  $("submit").textContent = "开始导入";
  $("submit").disabled = !valid;
  message("error", valid ? "" : "请选择非空且不超过 1 MiB 的 CSV 文件。");
}

$("file").onchange = (event) => selectFile(event.target.files[0]);
$("drop").ondragover = (event) => {
  event.preventDefault();
  if (!busy) $("drop").classList.add("active");
};
$("drop").ondragleave = () => $("drop").classList.remove("active");
$("drop").ondrop = (event) => {
  event.preventDefault();
  $("drop").classList.remove("active");
  if (!busy) selectFile(event.dataTransfer.files[0]);
};

$("sample").onclick = async () => {
  setBusy(true);
  try {
    const response = await fetch("/sample.csv");
    if (!response.ok) throw new Error();
    selectFile(new File([await response.blob()], "sample.csv"));
  } catch {
    message("error", "示例账单读取失败，请检查本地服务后重试。");
  } finally {
    setBusy(false);
  }
};

function display(entries) {
  const rows = entries.map(({id, time, merchant, cents}) => {
    const row = document.createElement("tr");
    row.dataset.id = id;
    for (const value of [id, time, merchant, amount(cents)]) {
      row.insertCell().textContent = value;
    }
    return row;
  });
  $("entries").replaceChildren(...rows);
  $("count").textContent = rows.length + " 笔";
  $("total").hidden = !rows.length;
  $("sum").textContent = "¥" + amount(entries.reduce((sum, row) => sum + BigInt(row.cents), 0n));
  message("empty", rows.length ? "" : "暂无交易，导入后可在这里核对每笔明细。");
  message("read-error");
}

async function readLedger() {
  $("result").hidden = $("issues").hidden = true;
  setBusy(true);
  try {
    const response = await fetch("/api/entries", {cache: "no-store"});
    if (!response.ok) throw new Error();
    display((await response.json()).entries);
  } catch {
    message("empty");
    message("read-error", "无法获取最新账目，请检查本地服务后刷新。");
  } finally {
    setBusy(false);
  }
}

function report({entries, inserted, skipped, conflicts}) {
  display(entries);
  $("inserted").textContent = inserted;
  $("skipped").textContent = skipped;
  $("conflicts").textContent = conflicts.length;
  $("result").classList.toggle("warning", conflicts.length > 0);
  $("result").hidden = false;
  $("issues").hidden = !conflicts.length;
  const list = $("issues").querySelector("ul");
  list.replaceChildren();
  for (const {line, id, existing, incoming} of conflicts) {
    const item = document.createElement("li");
    item.textContent = "第 " + line + " 行 · 编号 " + id;
    for (const [label, data] of [["原账", existing], ["文件", incoming]]) {
      const detail = document.createElement("div");
      detail.textContent = [label, data.time, data.merchant, amount(data.cents) + " 元"].join(" · ");
      item.append(detail);
    }
    list.append(item);
  }
}

form.onsubmit = async (event) => {
  event.preventDefault();
  if (!selected || busy) return;
  setBusy(true);
  message("error");
  $("result").hidden = $("issues").hidden = true;
  $("submit").textContent = "正在导入…";
  try {
    const response = await fetch("/api/import", {
      method: "POST",
      headers: {"Content-Type": "text/csv", "X-Statement": "1"},
      body: selected,
    });
    const data = await response.json();
    if (!response.ok) {
      message("error", data.error || "导入未完成，请检查文件。");
      $("submit").textContent = "重试导入";
      await readLedger();
      return;
    }
    report(data);
    $("submit").textContent = "再次导入";
  } catch {
    message("error", "无法确认导入结果。部分记录可能已写入，请核对账本后重试同一文件。");
    $("submit").textContent = "重试导入";
    await readLedger();
  } finally {
    setBusy(false);
  }
};

$("refresh").onclick = readLedger;
readLedger();
