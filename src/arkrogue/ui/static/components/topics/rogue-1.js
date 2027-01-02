import { el } from "../dom.js";
import { renderEffectCardGrid, setNestedValue } from "./helpers.js";

const TEMP_OPERATOR_CAPSULE_ID = "rogue_1_capsule_7";
const ELITE_ONLY_FUSIONS = new Set(["variation_17"]);

function migrateDevelopments(form) {
  const topic = form.topic;
  if (!Array.isArray(topic?.developments)) return;
  topic.exploration ??= {};
  if (topic.exploration.developments !== undefined) return;
  topic.exploration.developments = topic.developments;
  delete topic.developments;
}

function toggleList(current, id, checked) {
  const next = (current || []).filter((item) => item !== id);
  return checked ? [...next, id] : next;
}

function badgeForRow(key, row) {
  if (key === "capsules") {
    if (row.battle_scope === "non_battle") {
      return el("span", { className: "badge badge-muted", text: "非战斗" });
    }
    const badges = [];
    if (row.battle_scope === "elite_only") {
      badges.push(el("span", { className: "badge", text: "仅紧急" }));
    }
    if (!row.battle_effect) {
      badges.push(el("span", { className: "badge badge-muted", text: "仅提示" }));
    }
    return badges;
  }
  if (key === "fusions" && ELITE_ONLY_FUSIONS.has(row.id)) {
    return el("span", { className: "badge", text: "仅紧急" });
  }
  if (row.battle_effect) return null;
  if (row.variation_type === 3) {
    return el("span", { className: "badge badge-muted", text: "未接入" });
  }
  return el("span", { className: "badge badge-muted", text: "仅探索" });
}

export const rogue1Renderer = {
  onImport(form) {
    migrateDevelopments(form);
  },

  onGradeChange(extensions, form) {
    migrateDevelopments(form);
  },

  renderField({ field, currentValue, sourceRows, form, onFormChange }) {
    if (field.path === "/topic/mode") {
      const mode = currentValue || "normal";
      return el(
        "label",
        { className: "field", title: field.description },
        el("span", { text: field.label }),
        el(
          "select",
          {
            onChange: (event) => {
              const next = event.target.value;
              form.topic.mode = next;
              if (next === "casual") {
                form.topic.exploration ??= {};
                form.topic.exploration.grade = 0;
              }
              onFormChange();
            },
          },
          [
            el("option", { value: "normal", selected: mode === "normal", text: "正式调查（0–15）" }),
            el("option", { value: "casual", selected: mode === "casual", text: "古堡观光（静音小队）" }),
          ]
        )
      );
    }

    if (
      field.path === "/topic/exploration/grade" &&
      (form.topic?.mode || "normal") === "casual"
    ) {
      return el(
        "label",
        { className: "field", title: "古堡观光模式固定为 N0（静音小队）" },
        el("span", { text: field.label }),
        el("input", {
          type: "text",
          disabled: true,
          value: "不适用（固定 N0）",
        }),
        el("small", { text: "古堡观光模式固定按静音小队编译，不使用正式调查难度。" })
      );
    }

    if (field.path === "/topic/exploration/zone_id" && Array.isArray(sourceRows)) {
      return el(
        "label",
        { className: "field", title: field.description },
        el("span", { text: field.label }),
        el(
          "select",
          {
            onChange: (event) => {
              const zoneId = event.target.value;
              if (!zoneId) {
                setNestedValue(form.topic, field.path, undefined);
              } else {
                setNestedValue(form.topic, field.path, zoneId);
              }
              onFormChange();
            },
          },
          [
            el("option", { value: "", selected: !currentValue, text: "未指定" }),
            ...sourceRows.map((row) =>
              el("option", {
                value: row.id,
                selected: currentValue === row.id,
                text: row.label || row.name,
              })
            ),
          ]
        )
      );
    }

    if (field.path === "/topic/temporary_operators") {
      if (
        !form.topic?.capsules?.includes(TEMP_OPERATOR_CAPSULE_ID) &&
        !currentValue?.length
      ) {
        return null;
      }
      return el(
        "label",
        { className: "field", title: field.description },
        el("span", { text: field.label }),
        el("input", {
          value: currentValue?.[0] || "",
          placeholder: "一名临时干员的名称或编号",
          onChange: (event) => {
            const name = event.target.value.trim();
            form.topic.temporary_operators = name ? [name] : [];
            onFormChange();
          },
        })
      );
    }

    if (
      field.path === "/topic/variations" ||
      field.path === "/topic/fusions" ||
      field.path === "/topic/capsules"
    ) {
      const selected = currentValue || [];
      const key = field.path.split("/").pop();
      const rows = sourceRows || [];
      const orderedRows =
        key === "capsules"
          ? [
              ...rows.filter((r) => r.battle_scope !== "non_battle"),
              ...rows.filter((r) => r.battle_scope === "non_battle"),
            ]
          : rows;
      const subtitle = {
        variations: "勾选本层遭遇的幻觉；战斗幻觉置顶显示，其余探索项仅提示。",
        fusions: "勾选正式调查 11 级起的幻觉融合；战斗融合置顶显示，标记「仅紧急」的条目仅在紧急作战生效。",
        capsules: "勾选正式调查 6 级起的猩红剧目；战斗剧目置顶显示，标记「仅紧急」的条目仅在紧急作战生效。",
      }[key];
      return renderEffectCardGrid({
        title: field.label,
        subtitle,
        rows: orderedRows,
        selectedIds: selected,
        orderBattleFirst: key !== "capsules",
        isExplorationOnly: (row) => !row.battle_effect,
        badgeForRow: (row) => badgeForRow(key, row),
        onToggle: (row, checked) => {
          form.topic[key] = toggleList(selected, row.id, checked);
          if (
            key === "capsules" &&
            row.id === TEMP_OPERATOR_CAPSULE_ID &&
            !checked
          ) {
            delete form.topic.temporary_operators;
          }
          onFormChange();
        },
      });
    }

    return undefined;
  },
};
