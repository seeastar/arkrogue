import { el } from "../dom.js";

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
    const exploration = form.topic?.exploration;
    const current = exploration?.developments;
    const rows = extensions?.exploration?.developments;
    if (!Array.isArray(current) || !current.length || !Array.isArray(rows)) return;
    const grade = Number(exploration.grade ?? 0);
    const selected = new Set(current);
    for (const row of rows) {
      if (row?.enable_grade == null) continue;
      const front = Array.isArray(row.front) ? row.front : [];
      if (grade < Number(row.enable_grade)) selected.delete(row.id);
      else if (!front.length || front.some((id) => selected.has(id))) selected.add(row.id);
    }
    exploration.developments = [...selected];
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
      return el("div", { className: "form-stack", style: "grid-column: 1 / -1;" },
        el("span", { text: field.description }),
        el("div", { className: "chip-list" }, (sourceRows || [])
          .filter((row) => row.battle_effect || selected.includes(row.id))
          .map((row) => el("label", { className: "chip check-row", title: row.id },
            el("input", {
              type: "checkbox",
              checked: selected.includes(row.id),
              onChange: (event) => {
                form.topic.totem_effects = event.target.checked
                  ? [...selected, row.id]
                  : selected.filter((id) => id !== row.id);
                if (row.id === TEMP_EFFECT && !event.target.checked) delete form.topic.temporary_operators;
                onFormChange();
              },
            }),
            row.name
          ))
        )
      );
    }
    if (field.path !== "/topic/chaos") return undefined;
    const selected = currentValue || [];
    return el("div", { className: "form-stack", style: "grid-column: 1 / -1;" },
      el("span", { text: "坍缩范式（同源只能选择一个阶段）" }),
      el("div", { className: "chip-list" }, (sourceRows || []).map((row) =>
        el("label", { className: "chip check-row", title: row.description },
          el("input", {
            type: "checkbox",
            checked: selected.includes(row.id),
            onChange: (event) => {
              form.topic.chaos = selectChaos(sourceRows, selected, row, event.target.checked);
              onFormChange();
            },
          }),
          row.name
        )
      ))
    );
  },
};
