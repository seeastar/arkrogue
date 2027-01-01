import { api } from "../api.js";
import { el } from "./dom.js";

function download(filename, content, type) {
  const url = URL.createObjectURL(new Blob([content], { type }));
  el("a", { href: url, download: filename }).click();
  URL.revokeObjectURL(url);
}

// 只识别本工具生成的标题、段落与表格，导入内容始终作为文本插入。
function renderMarkdown(markdown) {
  const article = el("article", { className: "replay-guide" });
  const clean = text => text.replace(/\*\*|`/g, "").trim()
    .replaceAll("&lt;", "<").replaceAll("&gt;", ">").replaceAll("&amp;", "&");
  let table;
  for (const line of markdown.split(/\r?\n/)) {
    if (line.startsWith("|") && line.endsWith("|")) {
      if (/^\|[- |:]+\|$/.test(line)) continue;
      const tag = table ? "td" : "th";
      if (!table) {
        table = el("table");
        article.append(el("div", { className: "replay-table" }, table));
      }
      const cells = line.slice(1, -1).split("|");
      table.append(el("tr", {}, cells.map(cell => el(tag, { text: clean(cell) }))));
      continue;
    }
    table = null;
    if (!line.trim() || line.startsWith("> [!")) continue;
    const tag = line.startsWith("#") ? "h2" : line.startsWith(">") ? "blockquote" : "p";
    const nested = line.startsWith("  - ");
    article.append(el(tag, {
      className: nested ? "replay-detail" : "",
      text: clean(line.replace(/^(?:[#>]+|-) /, "")),
    }));
  }
  return article;
}

function describe(record) {
  const { source, created_utc } = record;
  const win = source.outcome === "win";
  const seconds = Math.round(source.play_time_seconds);
  const duration = source.play_time_seconds == null ? "时长未知"
    : Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
  return el("div", {},
    el("div", { className: "row-inline" },
      el("strong", { text: record.name || source.stage_name }),
      el("span", { className: win ? "badge badge-ok" : "badge badge-danger", text: win ? "胜利" : "失败" }),
      source.same_timestamp_pairs > 0 && el("span", {
        className: "badge badge-warn", text: source.same_timestamp_pairs + " 对操作同时间戳",
      })
    ),
    el("div", {
      className: "muted",
      text: [source.topic_name || source.topic_id, source.stage_name || source.stage_id,
        source.action_count + " 步", duration, new Date(created_utc).toLocaleString()].join(" · "),
    })
  );
}

export function initReplayPanel({ currentPid, loadSpec, onAccepted }) {
  const byId = id => document.getElementById(id);
  const dialog = byId("replayDialog");
  const library = byId("replayLibrary");
  const preview = byId("replayPreview");
  const imported = byId("importedReplay");
  const status = byId("replayStatus");
  let busy = false;
  let requestId = 0;

  function notify(message, error = false) {
    status.textContent = message;
    status.hidden = !message;
    status.className = error ? "inline-error" : "muted";
    if (message) status.scrollIntoView({ block: "nearest" });
  }

  function run(task) {
    return async () => {
      if (busy) return;
      busy = true;
      dialog.setAttribute("aria-busy", "true");
      notify("");
      try {
        await task();
      } catch (error) {
        notify(error.message, true);
      } finally {
        busy = false;
        dialog.removeAttribute("aria-busy");
      }
    };
  }

  function button(text, task, style = "ghost") {
    return el("button", {
      type: "button", text, className: "btn btn-sm btn-" + style, onClick: run(task),
    });
  }

  function showLibrary() {
    preview.hidden = true;
    preview.replaceChildren();
    library.hidden = false;
    dialog.scrollTop = 0;
    notify("");
  }

  function showGuide({ markdown, filename }) {
    library.hidden = true;
    preview.hidden = false;
    preview.replaceChildren(
      el("div", { className: "row-inline" },
        button("返回列表", showLibrary),
        button("复制 Markdown", async () => {
          await navigator.clipboard.writeText(markdown);
          notify("已复制操作轴。");
        }, "secondary"),
        button("导出 .axis.md", () => download(filename, markdown, "text/markdown"), "primary")
      ),
      renderMarkdown(markdown)
    );
    dialog.scrollTop = 0;
  }

  async function change(action, data, message) {
    await api.replayAction(action, data);
    notify(message);
    await refresh();
  }

  function row(record, bucket, inspection) {
    const ref = bucket ? { bucket, id: record.id } : { bundle: record };
    const saved = bucket === "saved";
    const actions = el("div", { className: "row-inline" },
      button(bucket ? "开始回放" : "立即回放", async () => {
        const pid = currentPid();
        if (!pid) throw new Error("请先启动与该回放主题匹配的常驻窗口。");
        notify("正在提交回放…");
        const result = await api.replayAction("start", { ...ref, pid });
        dialog.close();
        await onAccepted(result);
      }, "primary"),
      button("查看操作轴", async () => showGuide(inspection || await api.getReplay(ref, true)), "secondary"),
      button(saved ? "重命名" : bucket ? "存为永久" : "存入永久库", async () => {
        const name = window.prompt("回放名称", record.name || record.source.stage_name);
        if (name === null) return;
        if (saved && !name.trim()) throw new Error("请填写回放名称。");
        await change(saved ? "rename" : "save", { ...ref, name: name.trim() || null },
          saved ? "已重命名。" : "已存入永久库。");
      }),
      button("载入配置", async () => {
        const bundle = bucket ? (await api.getReplay(ref)).bundle : record;
        if (!bundle.spec) throw new Error("此回放只保留了冻结输入，无法还原表单。");
        await loadSpec(bundle.spec);
        dialog.close();
      })
    );
    if (bucket) {
      actions.append(
        button("导出", async () => {
          const { bundle, filename } = await api.getReplay(ref);
          download(filename, JSON.stringify(bundle) + "\n", "application/json");
        }),
        button("删除", async () => {
          if (window.confirm("确定删除回放「" + record.name + "」？")) {
            await change("delete", ref, "已删除回放。");
          }
        }, "danger")
      );
    }
    return el("div", { className: "replay-item" }, describe(record),
      inspection?.warnings?.map(text => el("div", { className: "replay-notice", text })),
      actions
    );
  }

  async function refresh() {
    const id = ++requestId;
    try {
      const result = await api.listReplays();
      if (id !== requestId) return;
      byId("replayCount").textContent = String(result.auto.length + result.saved.length);
      byId("saveLatest").disabled = !result.auto.length;
      for (const bucket of ["auto", "saved"]) {
        const rows = result[bucket].map(record => row(record, bucket));
        if (!rows.length) rows.push(el("div", { className: "empty-note", text: "暂无记录" }));
        byId(bucket + "Replays").replaceChildren(...rows);
      }
    } catch (error) {
      if (dialog.open && id === requestId) notify(error.message, true);
    }
  }

  byId("btnReplays").onclick = () => {
    showLibrary();
    dialog.showModal();
    refresh();
  };
  byId("closeReplays").onclick = () => dialog.close();
  byId("saveLatest").onclick = run(() => change("save", {}, "已将最近一场存入永久库。"));
  const input = byId("replayFile");
  byId("importReplay").onclick = () => {
    if (!busy) input.click();
  };
  input.onchange = run(async () => {
    const file = input.files[0];
    input.value = "";
    if (!file) return;
    imported.hidden = true;
    imported.replaceChildren();
    notify("正在用本机材料校验回放…");
    const bundle = JSON.parse(await file.text());
    const inspection = await api.replayAction("inspect", { bundle });
    bundle.guide ??= inspection.guide;
    imported.append(el("h2", { text: "导入预览" }), row(bundle, null, inspection));
    imported.hidden = false;
    notify("校验通过。需要保留时，请存入永久库。");
  });
  return refresh;
}
