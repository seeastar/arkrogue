import { clear, el } from "../dom.js";

export const ENUM_LABELS = {
  normal: "普通区域",
  portal: "特殊 / 传送区域",
  UP: "向上",
  RIGHT: "向右",
  DOWN: "向下",
  LEFT: "向左",
  NORMAL: "普通",
  SP: "岁兽残识",
  SKY: "岁兽残识",
  FAIL_R5_SKY: "岁兽残识失败",
};

export function lookupSchema(topicSchema, pointerPath) {
  const parts = pointerPath.replace(/^\/topic\/?/, "").split("/").filter(Boolean);
  let node = topicSchema;
  for (const part of parts) {
    if (!node || !node.properties || !node.properties[part]) return null;
    node = node.properties[part];
  }
  return node;
}

export function getNestedValue(obj, pointerPath) {
  const parts = pointerPath.replace(/^\/topic\/?/, "").split("/").filter(Boolean);
  let cur = obj;
  for (const part of parts) {
    if (!cur || typeof cur !== "object") return undefined;
    cur = cur[part];
  }
  return cur;
}

export function setNestedValue(obj, pointerPath, value) {
  const parts = pointerPath.replace(/^\/topic\/?/, "").split("/").filter(Boolean);
  if (parts.length === 0) return;
  let cur = obj;
  for (let i = 0; i < parts.length - 1; i++) {
    const key = parts[i];
    if (!cur[key] || typeof cur[key] !== "object") cur[key] = {};
    cur = cur[key];
  }
  const leaf = parts[parts.length - 1];
  if (value === undefined || value === "" || value === null) {
    delete cur[leaf];
  } else {
    cur[leaf] = value;
  }
}

export function resolveCatalogSource(extensions, source) {
  if (!source || !extensions) return null;
  const parts = source.split(".");
  let cur = extensions[parts[0]];
  for (let i = 1; i < parts.length; i++) {
    if (!cur || typeof cur !== "object") return null;
    cur = cur[parts[i]];
  }
  return Array.isArray(cur) ? cur : null;
}

export function optionValueAndLabel(row) {
  if (typeof row === "string" || typeof row === "number") {
    return [String(row), String(row)];
  }
  const value = row.grade ?? row.id ?? row.code ?? row.name ?? "";
  const title = row.name || row.title || row.label || String(value);
  return [String(value), title];
}

export function getCurrentGradeMeta(extensions, form) {
  const grades =
    extensions?.exploration?.grade_details ||
    extensions?.exploration?.grades ||
    [];
  const grade = form.topic?.exploration?.grade;
  if (grade == null || grade === "") return null;
  return grades.find((g) => Number(g.grade) === Number(grade)) || null;
}

export function makeSearchableList({ placeholder, items, filterText, onFilterText, renderItem }) {
  let composing = false;
  const input = el("input", {
    type: "search",
    value: filterText || "",
    placeholder,
    "aria-label": placeholder,
  });
  const list = el("div", { className: "pick-list", style: "max-height:150px;" });

  const paintList = (text) => {
    const q = (text || "").trim().toLowerCase();
    const matched = items.filter((item) => {
      if (!q) return true;
      return `${item.name || ""} ${item.description || ""} ${item.battle_trigger || ""} ${item.id || ""}`
        .toLowerCase()
        .includes(q);
    });
    clear(list);
    if (matched.length === 0) {
      list.append(el("div", { className: "empty-note", text: "无匹配项" }));
      return;
    }
    for (const row of matched.slice(0, 60)) {
      list.append(renderItem(row));
    }
  };

  input.addEventListener("compositionstart", () => {
    composing = true;
  });
  input.addEventListener("compositionend", () => {
    composing = false;
    onFilterText(input.value);
    paintList(input.value);
  });
  input.addEventListener("input", () => {
    if (!composing) {
      onFilterText(input.value);
      paintList(input.value);
    }
  });

  paintList(filterText || "");
  return el("div", { className: "form-stack" }, input, list);
}
