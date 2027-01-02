import { el } from "../dom.js";
import {
  renderEffectCardGrid,
  syncDifficultyDevelopmentsWithGrade,
} from "./helpers.js";

const TEMP_EFFECT = "node_effect_R_E4_b";

export function selectChaos(rows, current, row, checked) {
  const family = new Set(rows.filter((item) => item.family === row.family).map((item) => item.id));
  const next = current.filter((id) => !family.has(id));
  return checked ? [...next, row.id] : next;
}

function migrateDevelopments(form) {
  const topic = form.topic;
  if (!Array.isArray(topic?.developments)) return;
  topic.exploration ??= {};
  if (topic.exploration.developments !== undefined) return;
  topic.exploration.developments = topic.developments;
  delete topic.developments;
}

export const rogue3Renderer = {
  onImport: migrateDevelopments,

  onGradeChange(extensions, form) {
    migrateDevelopments(form);
    syncDifficultyDevelopmentsWithGrade(extensions, form);
  },

  renderField({ field, currentValue, sourceRows, form, onFormChange }) {
    if (field.path === "/topic/temporary_operators") {
      if (!form.topic.totem_effects?.includes(TEMP_EFFECT) && !currentValue?.length) return null;
      return el("label", { className: "field" },
        el("span", { text: field.label }),
        el("input", {
          value: currentValue?.[0] || "",
          placeholder: "一名干员的名称或编号",
          onChange: (event) => {
            const name = event.target.value.trim();
            form.topic.temporary_operators = name ? [name] : [];
            onFormChange();
          },
        })
      );
    }
    if (field.path === "/topic/totem_effects") {
      const selected = currentValue || [];
      const rows = (sourceRows || []).filter(
        (row) => row.battle_effect || selected.includes(row.id)
      );
      return renderEffectCardGrid({
        title: field.label,
        subtitle: "选择本场生效的密文板效果；协语附加效果可与同色基础密文板同时勾选。",
        rows,
        selectedIds: selected,
        orderBattleFirst: true,
        badgeForRow: (row) => {
          const badges = [];
          if (row.kind === "synergy") {
            badges.push(el("span", { className: "badge badge-info", text: "协语" }));
          }
          if (row.battle_effect === false) {
            badges.push(el("span", { className: "badge badge-muted", text: "仅探索" }));
          }
          return badges;
        },
        onToggle: (row, checked) => {
          form.topic.totem_effects = checked
            ? [...selected, row.id]
            : selected.filter((id) => id !== row.id);
          if (row.id === TEMP_EFFECT && !checked) {
            delete form.topic.temporary_operators;
          }
          onFormChange();
        },
      });
    }
    if (field.path === "/topic/variations") {
      const selected = currentValue || [];
      return renderEffectCardGrid({
        title: field.label,
        subtitle: "勾选本层触发的冰原异变；战斗生效项置顶显示，标记「仅探索」的条目无战斗内数值效果。",
        rows: sourceRows || [],
        selectedIds: selected,
        orderBattleFirst: true,
        onToggle: (row, checked) => {
          form.topic.variations = checked
            ? [...new Set([...selected, row.id])]
            : selected.filter((id) => id !== row.id);
          onFormChange();
        },
      });
    }
    if (field.path !== "/topic/chaos") return undefined;
    const selected = currentValue || [];
    return renderEffectCardGrid({
      title: field.label,
      subtitle: "同源坍缩范式只能选择一个阶段；战斗生效项置顶显示，标记「仅探索」的条目无战斗内数值效果。",
      rows: sourceRows || [],
      selectedIds: selected,
      orderBattleFirst: true,
      onToggle: (row, checked) => {
        form.topic.chaos = selectChaos(sourceRows || [], selected, row, checked);
        onFormChange();
      },
    });
  },
};
