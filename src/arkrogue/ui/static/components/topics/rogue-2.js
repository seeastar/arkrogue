import { el } from "../dom.js";
import { setNestedValue } from "./helpers.js";

function migrateDevelopments(form) {
  const topic = form.topic;
  if (!Array.isArray(topic?.developments)) return;
  topic.exploration ??= {};
  if (topic.exploration.developments !== undefined) return;
  topic.exploration.developments = topic.developments;
  delete topic.developments;
}

function defaultSan(mode, grade) {
  if (mode === "casual") return 100;
  const g = Number(grade ?? 0);
  return Math.max(0, 100 - (g >= 6 ? 15 : 0) - (g >= 10 ? 15 : 0));
}

function sanRangeLabel(sanRanges, san) {
  const ordered = [...(sanRanges || [])].sort(
    (a, b) => Number(b?.sanMax ?? 0) - Number(a?.sanMax ?? 0)
  );
  for (const row of ordered) {
    if (row.sanMax === 100 && san >= 100) return row.description || "";
    if (row.sanMax === 99 && san >= 50 && san <= 99) return row.description || "";
    if (row.sanMax === 49 && san >= 1 && san <= 49) return row.description || "";
    if (row.sanMax === 0 && san <= 0) return row.description || "";
  }
  return "";
}

function toggleList(current, id, checked) {
  const next = (current || []).filter((item) => item !== id);
  return checked ? [...next, id] : next;
}

function diceFaceLimit(extensions, battleDiceId) {
  if (!battleDiceId) return 12;
  const rows = extensions?.exploration?.dice_battle_relics || [];
  const row = rows.find((item) => item.id === battleDiceId);
  const faces = Number(row?.face_count);
  return Number.isInteger(faces) && faces > 0 ? faces : 12;
}

export function parseDiceRollInput(rawText, maxFaces = 12) {
  const tokens = String(rawText ?? "")
    .split(/[\s,，]+/)
    .map((s) => s.trim())
    .filter(Boolean);
  const nums = [];
  const invalid = [];
  for (const token of tokens) {
    const n = Number(token);
    if (Number.isInteger(n) && n >= 1 && n <= maxFaces) {
      nums.push(n);
    } else {
      invalid.push(token);
    }
  }
  return { nums, invalid, maxFaces };
}

const diceDrafts = new WeakMap();

export const rogue2Renderer = {
  onImport(form) {
    migrateDevelopments(form);
    if (form && typeof form === "object") diceDrafts.delete(form);
  },

  onGradeChange(extensions, form) {
    migrateDevelopments(form);
  },

  renderField({ field, currentValue, sourceRows, extensions, form, onFormChange }) {
    if (field.path === "/topic/mode") {
      const mode = currentValue || "normal";
      return el("label", { className: "field", title: field.description },
        el("span", { text: field.label }),
        el("select", {
          onChange: (event) => {
            const next = event.target.value;
            form.topic.mode = next;
            if (next === "casual") {
              form.topic.exploration ??= {};
              form.topic.exploration.grade = 0;
              delete form.topic.exploration.normal_zone_visits;
            }
            onFormChange();
          },
        }, [
          el("option", { value: "normal", selected: mode === "normal", text: "波涛迭起（0–18）" }),
          el("option", { value: "casual", selected: mode === "casual", text: "浪静风平（静音小队）" }),
        ])
      );
    }

    if (
      (field.path === "/topic/exploration/grade" ||
        field.path === "/topic/exploration/normal_zone_visits") &&
      (form.topic?.mode || "normal") === "casual"
    ) {
      const isGrade = field.path === "/topic/exploration/grade";
      return el("label", { className: "field", title: "浪静风平模式固定为 N0（静音小队）" },
        el("span", { text: field.label }),
        el("input", {
          type: "text",
          disabled: true,
          value: isGrade ? "不适用（固定 N0）" : "不适用",
        }),
        el("small", { text: "浪静风平模式固定按静音小队编译，不使用波涛迭起难度或普通区域次数。" })
      );
    }

    if (field.path === "/topic/exploration/zone_id" && Array.isArray(sourceRows)) {
      return el("label", { className: "field", title: field.description },
        el("span", { text: field.label }),
        el("select", {
          onChange: (event) => {
            const zoneId = event.target.value;
            if (!zoneId) {
              setNestedValue(form.topic, field.path, undefined);
            } else {
              setNestedValue(form.topic, field.path, zoneId);
              const chosen = sourceRows.find((r) => r.id === zoneId);
              if (
                chosen &&
                !chosen.is_portal &&
                chosen.floor != null &&
                (form.topic?.mode || "normal") !== "casual"
              ) {
                setNestedValue(form.topic, "/topic/exploration/normal_zone_visits", chosen.floor);
              }
            }
            onFormChange();
          },
        }, [
          el("option", { value: "", selected: !currentValue, text: "未指定" }),
          ...sourceRows.map((row) => el("option", {
            value: row.id,
            selected: currentValue === row.id,
            text: row.label || row.name,
          })),
        ])
      );
    }

    if (field.path === "/topic/san") {
      const mode = form.topic?.mode || "normal";
      const grade = form.topic?.exploration?.grade ?? 0;
      const fallback = defaultSan(mode, grade);
      const effectiveSan = currentValue == null ? fallback : Number(currentValue);
      const sanDesc = sanRangeLabel(extensions?.exploration?.san_ranges, effectiveSan);
      const sanHint = sanDesc
        ? `当前生效：灯火 ${effectiveSan}${currentValue == null ? "（默认）" : ""} · ${sanDesc}`
        : field.description;
      return el("label", { className: "field", title: field.description },
        el("span", { text: field.label }),
        el("input", {
          type: "number",
          min: "0",
          max: "100",
          value: currentValue == null ? "" : String(currentValue),
          placeholder: `默认 ${fallback}`,
          onChange: (event) => {
            const raw = event.target.value.trim();
            if (raw === "") {
              delete form.topic.san;
            } else {
              form.topic.san = Math.max(0, Math.min(100, Number(raw) || 0));
            }
            onFormChange();
          },
        }),
        el("small", { text: sanHint })
      );
    }

    if (field.path === "/topic/dice_roll") {
      const maxFaces = diceFaceLimit(extensions, form.topic?.battle_dice);
      const baseText = Array.isArray(currentValue) ? currentValue.join(",") : "";
      const draft = form && typeof form === "object" ? diceDrafts.get(form) : undefined;
      const textValue = draft ? draft.text : baseText;
      const check = parseDiceRollInput(textValue, maxFaces);
      const invalidList = draft ? draft.invalid : check.invalid;
      const missingBattleDice =
        invalidList.length === 0 && check.nums.length > 0 && !form.topic?.battle_dice;
      const helpText = invalidList.length > 0
        ? `无效或超界点数：${invalidList.join("、")}（当前允许 1–${maxFaces}，已保留输入待修正）`
        : missingBattleDice
          ? "未选择战斗骰子，预设点数不会在战斗中消耗（请先选择六/八/十二面战斗骰子）。"
          : `预设战斗骰子点数（1–${maxFaces}，用逗号分隔）。`;
      return el("label", { className: "field", title: helpText },
        el("span", { text: field.label }),
        el("input", {
          value: textValue,
          placeholder: `例如：${Math.min(4, maxFaces)},${Math.min(6, maxFaces)},2`,
          onChange: (event) => {
            const raw = event.target.value;
            const parsed = parseDiceRollInput(raw, maxFaces);
            if (form && typeof form === "object") {
              if (parsed.invalid.length > 0) {
                diceDrafts.set(form, { text: raw, invalid: parsed.invalid });
              } else {
                diceDrafts.delete(form);
              }
            }
            if (parsed.nums.length) form.topic.dice_roll = parsed.nums;
            else delete form.topic.dice_roll;
            onFormChange();
          },
        }),
        el("small", {
          className: invalidList.length > 0 ? "field-error" : "",
          text: helpText,
        })
      );
    }

    if (field.path === "/topic/battle_dice") {
      const rows = sourceRows || [];
      const selectedRow = rows.find((row) => row.id === currentValue);
      const diceHint = selectedRow
        ? [
            selectedRow.face_count ? `${selectedRow.face_count} 面` : "",
            selectedRow.description || "",
          ]
            .filter(Boolean)
            .join(" · ")
        : "";
      return el("label", { className: "field", title: field.description },
        el("span", { text: field.label }),
        el("select", {
          onChange: (event) => {
            const value = event.target.value;
            if (value) form.topic.battle_dice = value;
            else delete form.topic.battle_dice;
            if (form && typeof form === "object") diceDrafts.delete(form);
            onFormChange();
          },
        }, [
          el("option", { value: "", selected: !currentValue, text: "不携带" }),
          ...rows.map((row) => el("option", {
            value: row.id,
            selected: currentValue === row.id,
            text: row.name,
          })),
        ]),
        diceHint ? el("small", { text: diceHint }) : null
      );
    }

    if (field.path === "/topic/squad_buffs" || field.path === "/topic/variations") {
      const selected = currentValue || [];
      const key = field.path === "/topic/squad_buffs" ? "squad_buffs" : "variations";
      const rows = sourceRows || [];
      const subtitle =
        key === "squad_buffs"
          ? "勾选本场已激活的启示；经验与随机藏品项仅探索适用，不注入战斗效果。"
          : "勾选本层触发的大群的呼唤（回响）；标记「仅探索」的条目无战斗内数值效果。";
      return el(
        "div",
        { className: "form-stack", style: "grid-column: 1 / -1;" },
        el(
          "div",
          { className: "effect-section-header" },
          el("span", { className: "effect-section-title", text: field.label }),
          el("span", { className: "muted", text: subtitle })
        ),
        el(
          "div",
          { className: "effect-check-grid" },
          rows.map((row) => {
            const isChecked = selected.includes(row.id);
            const isBattle = Boolean(row.battle_effect);
            const desc = row.description || "";
            return el(
              "label",
              {
                className: `effect-check-card${isChecked ? " is-selected" : ""}${
                  isBattle ? "" : " is-exploration-only"
                }`,
                title: desc ? `${row.name}：${desc}` : row.name,
              },
              el(
                "div",
                { className: "effect-check-head" },
                el("input", {
                  type: "checkbox",
                  checked: isChecked,
                  onChange: (event) => {
                    form.topic[key] = toggleList(selected, row.id, event.target.checked);
                    onFormChange();
                  },
                }),
                el("span", { className: "effect-check-name", text: row.name }),
                isBattle
                  ? null
                  : el("span", { className: "badge badge-muted", text: "仅探索" })
              ),
              desc
                ? el("div", { className: "effect-check-desc", text: desc })
                : null
            );
          })
        )
      );
    }

    return undefined;
  },
};
