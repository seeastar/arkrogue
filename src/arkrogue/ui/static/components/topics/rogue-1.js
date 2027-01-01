import { el } from "../dom.js";
import { setNestedValue } from "./helpers.js";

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
        variations: "勾选本层遭遇的幻觉；战斗幻觉与「敏感」直接注入战斗效果，其余探索项仅提示。",
        fusions: "勾选正式调查 11 级起的幻觉融合；战斗融合直接注入战斗效果，标记「仅紧急」的条目仅在紧急作战生效。",
        capsules: "勾选正式调查 6 级起的猩红剧目；战斗剧目置顶显示，标记「仅紧急」的条目仅在紧急作战生效。",
      }[key];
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
          orderedRows.map((row) => {
            const isChecked = selected.includes(row.id);
            const isBattle = Boolean(row.battle_effect);
            const desc = row.description || "";
            const badge = badgeForRow(key, row);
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
                    if (
                      key === "capsules" &&
                      row.id === TEMP_OPERATOR_CAPSULE_ID &&
                      !event.target.checked
                    ) {
                      delete form.topic.temporary_operators;
                    }
                    onFormChange();
                  },
                }),
                el("span", { className: "effect-check-name", text: row.name }),
                ...(Array.isArray(badge) ? badge : badge ? [badge] : [])
              ),
              desc ? el("div", { className: "effect-check-desc", text: desc }) : null
            );
          })
        )
      );
    }

    return undefined;
  },
};
