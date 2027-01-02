import { clear, el } from "../dom.js";
import {
  getCurrentGradeMeta,
  setNestedValue,
  syncDifficultyDevelopmentsWithGrade,
} from "./helpers.js";

function disasterPhaseLevel(gradeNum) {
  if (gradeNum >= 12) return "3";
  if (gradeNum >= 6) return "2";
  return "1";
}

function weightOverloadSummary(gradeNum) {
  if (gradeNum < 5) {
    return `当前难度 ${gradeNum}（轻松档）：无战斗内属性惩罚（仅每步掉血）。`;
  }
  if (gradeNum <= 10) {
    return `当前难度 ${gradeNum}（标准档）：勾选后所有单位部署费用 +2。`;
  }
  if (gradeNum < 18) {
    return `当前难度 ${gradeNum}（沉重档）：勾选后所有单位部署费用 +3。`;
  }
  return `当前难度 ${gradeNum}（崩溃档）：勾选后部署费用 +3、攻击力 −20%、技力自然回复速度 −20%。`;
}

function syncDisastersWithGrade(extensions, form) {
  const current = form.topic?.disasters;
  if (!Array.isArray(current) || current.length === 0) return;
  const groups = extensions?.exploration?.disaster_groups || [];
  if (groups.length === 0) return;
  const gradeMeta = getCurrentGradeMeta(extensions, form);
  const gradeNum = Number(gradeMeta?.grade ?? form.topic?.exploration?.grade ?? 0);
  const phaseLevel = disasterPhaseLevel(gradeNum);

  const next = [];
  for (const id of current) {
    let replaced = id;
    for (const grp of groups) {
      const hit = ["1", "2", "3"].some((lvl) => grp.levels?.[lvl]?.id === id);
      if (hit) {
        const target = grp.levels?.[phaseLevel];
        if (target?.id) replaced = target.id;
        break;
      }
    }
    if (!next.includes(replaced)) next.push(replaced);
  }
  form.topic.disasters = next;
}

export const rogue4Renderer = {
  onGradeChange(extensions, form) {
    syncDisastersWithGrade(extensions, form);
    syncDifficultyDevelopmentsWithGrade(extensions, form);
  },

  renderField({
    field,
    currentValue,
    sourceRows,
    extensions,
    form,
    filters,
    onFormChange,
  }) {
    const helpText = field.description || "";

    if (field.path === "/topic/exploration/zone_id" && sourceRows) {
      const options = [];
      let portalOption = null;
      for (const row of sourceRows) {
        if (row.is_portal) {
          if (!portalOption) {
            portalOption = {
              id: row.id,
              label: "诡谲断章（特殊 / 传送区域）",
              is_portal: true,
              ids: new Set([row.id]),
            };
            options.push(portalOption);
          } else {
            portalOption.ids.add(row.id);
            if (row.id === "zone_portal_normal_1") {
              portalOption.id = row.id;
            }
          }
        } else {
          options.push({
            id: row.id,
            label: row.label || row.name,
            floor: row.floor,
            is_portal: false,
            ids: new Set([row.id]),
          });
        }
      }
      return el(
        "label",
        { className: "field", title: helpText },
        el("span", { text: field.label }),
        el(
          "select",
          {
            onChange: (e) => {
              const zoneId = e.target.value;
              if (!zoneId) {
                setNestedValue(form.topic, field.path, undefined);
              } else {
                setNestedValue(form.topic, field.path, zoneId);
                const chosen = options.find((r) => r.id === zoneId || r.ids.has(zoneId));
                if (chosen && !chosen.is_portal && chosen.floor != null) {
                  setNestedValue(
                    form.topic,
                    "/topic/exploration/normal_zone_visits",
                    chosen.floor
                  );
                }
              }
              onFormChange();
            },
          },
          [
            el("option", { value: "", selected: !currentValue, text: "未指定" }),
            ...options.map((opt) =>
              el("option", {
                value: opt.id,
                selected: Boolean(currentValue && opt.ids.has(currentValue)),
                text: opt.label,
              })
            ),
          ]
        ),
        helpText ? el("span", { className: "field-help", text: helpText }) : null
      );
    }

    if (field.path === "/topic/fragment/is_weight_limit") {
      const gradeMeta = getCurrentGradeMeta(extensions, form);
      const gradeNum = Number(gradeMeta?.grade ?? form.topic?.exploration?.grade ?? 0);
      const dynamicHelp = weightOverloadSummary(gradeNum);
      return el(
        "div",
        { className: "field", title: helpText },
        el(
          "label",
          { className: "check-row", style: "min-height:34px;" },
          el("input", {
            type: "checkbox",
            checked: Boolean(currentValue),
            onChange: (e) => {
              setNestedValue(form.topic, field.path, e.target.checked ? true : undefined);
              onFormChange();
            },
          }),
          el("span", { text: field.label })
        ),
        el("span", { className: "field-help", text: dynamicHelp })
      );
    }

    if (field.path === "/topic/disasters" && Array.isArray(sourceRows)) {
      const gradeMeta = getCurrentGradeMeta(extensions, form);
      const gradeNum = Number(gradeMeta?.grade ?? form.topic?.exploration?.grade ?? 0);
      const phaseLevel = disasterPhaseLevel(gradeNum);
      const phaseName =
        gradeMeta?.disaster_phase ||
        (phaseLevel === "3" ? "鼎盛期" : phaseLevel === "2" ? "扩张期" : "成型期");
      const selectedIds = Array.isArray(currentValue) ? currentValue : [];

      const findSelectedInGroup = (group) => {
        for (const lvl of ["1", "2", "3"]) {
          const row = group.levels?.[lvl];
          if (row && selectedIds.includes(row.id)) return row;
        }
        return null;
      };

      const setGroupSelection = (group, nextId) => {
        const groupIds = new Set();
        for (const lvl of ["1", "2", "3"]) {
          if (group.levels?.[lvl]?.id) groupIds.add(group.levels[lvl].id);
        }
        const next = selectedIds.filter((id) => !groupIds.has(id));
        if (nextId) next.push(nextId);
        setNestedValue(form.topic, field.path, next.length ? next : undefined);
        onFormChange();
      };

      return el(
        "div",
        { className: "form-stack", style: "grid-column: 1 / -1;" },
        el(
          "div",
          { className: "row-inline", style: "justify-content:space-between;" },
          el("span", {
            className: "muted",
            text: `年代（当前难度 ${gradeNum} 自动对应：${phaseName} · 已选 ${selectedIds.length} 组）`,
          }),
          selectedIds.length > 0
            ? el("button", {
                type: "button",
                className: "btn btn-sm btn-ghost",
                text: "清空年代",
                onClick: () => {
                  setNestedValue(form.topic, field.path, undefined);
                  onFormChange();
                },
              })
            : null
        ),
        el(
          "div",
          { className: "effect-check-grid" },
          [
            ...sourceRows.filter((g) => g.battle_effect !== false),
            ...sourceRows.filter((g) => g.battle_effect === false),
          ].map((group) => {
            const active = findSelectedInGroup(group);
            const exploreOnly = group.battle_effect === false;
            const defaultEntry =
              group.levels?.[phaseLevel] ||
              group.levels?.["1"] ||
              group.levels?.["2"] ||
              group.levels?.["3"];
            const activeDesc = active
              ? active.description
              : defaultEntry?.description || "";

            return el(
              "div",
              {
                className: `effect-check-card effect-check-card-interactive${
                  active ? " is-selected" : ""
                }${exploreOnly ? " is-exploration-only" : ""}`,
                title: activeDesc,
              },
              el(
                "div",
                { className: "effect-check-head effect-check-head-spread" },
                el(
                  "label",
                  { className: "check-row effect-check-toggle" },
                  el("input", {
                    type: "checkbox",
                    checked: Boolean(active),
                    onChange: (e) => {
                      if (e.target.checked && defaultEntry) {
                        setGroupSelection(group, defaultEntry.id);
                      } else {
                        setGroupSelection(group, null);
                      }
                    },
                  }),
                  el("span", { className: "effect-check-name", text: group.name }),
                  exploreOnly
                    ? el("span", { className: "badge badge-muted", text: "仅探索" })
                    : null,
                  active
                    ? el("span", {
                        className: "badge badge-warn",
                        text: active.level_name || phaseName,
                      })
                    : null
                ),
                active
                  ? el(
                      "select",
                      {
                        className: "compact-select",
                        "aria-label": `${group.name}阶段`,
                        onChange: (e) => setGroupSelection(group, e.target.value),
                      },
                      ["1", "2", "3"]
                        .map((lvl) => group.levels?.[lvl])
                        .filter(Boolean)
                        .map((cand) =>
                          el("option", {
                            value: cand.id,
                            selected: cand.id === active.id,
                            text: cand.level_name || cand.id,
                          })
                        )
                    )
                  : null
              ),
              activeDesc
                ? el("div", {
                    className: "effect-check-desc",
                    text: activeDesc,
                  })
                : null
            );
          })
        )
      );
    }

    if (field.path === "/topic/fragment/active_buffs" && Array.isArray(sourceRows)) {
      const activeIds = Array.isArray(currentValue) ? currentValue : [];
      const byId = new Map(sourceRows.map((row) => [row.id, row]));

      const updateIds = (next) => {
        setNestedValue(form.topic, field.path, next.length ? next : undefined);
        onFormChange();
      };

      const filterInput = el("input", {
        type: "search",
        placeholder: `搜索构想名称或效果（共 ${sourceRows.length} 种可消耗构想）`,
        value: filters.fragmentBuffs || "",
      });
      const battleOnlyToggle = el(
        "label",
        { className: "check-row filter-toggle-label" },
        el("input", {
          type: "checkbox",
          checked: Boolean(filters.fragmentBuffsBattleOnly),
          onChange: (e) => {
            filters.fragmentBuffsBattleOnly = e.target.checked;
            drawPick();
          },
        }),
        el("span", { text: "仅看战斗生效" })
      );
      const pickList = el("div", { className: "pick-list", style: "max-height:170px;" });

      const statusBadge = (row) => {
        const tag = row?.status_tag || (row?.battle_effect === false ? "仅结算" : null);
        if (!tag) return null;
        return el("span", {
          className: tag === "仅结算" || tag === "仅探索" ? "badge badge-muted" : "badge badge-warn",
          style: "margin-left:6px;",
          text: tag,
        });
      };

      const drawPick = () => {
        clear(pickList);
        const q = (filterInput.value || "").trim().toLowerCase();
        const battleOnly = Boolean(filters.fragmentBuffsBattleOnly);
        const matches = sourceRows.filter((row) => {
          if (battleOnly && row.battle_effect === false) return false;
          if (!q) return true;
          return `${row.name} ${row.desc} ${row.id}`.toLowerCase().includes(q);
        });
        const ordered = [
          ...matches.filter((r) => r.battle_effect !== false),
          ...matches.filter((r) => r.battle_effect === false),
        ];
        if (ordered.length === 0) {
          pickList.append(el("div", { className: "empty-note", text: "无匹配构想" }));
          return;
        }
        for (const row of ordered.slice(0, 60)) {
          const picked = activeIds.includes(row.id);
          const exploreOnly = row.battle_effect === false;
          pickList.append(
            el(
              "button",
              {
                type: "button",
                className:
                  "pick-item" +
                  (picked ? " is-selected" : "") +
                  (exploreOnly ? " is-exploration-only" : ""),
                "aria-selected": picked ? "true" : "false",
                title: row.desc || row.id,
                onClick: () => {
                  if (picked) {
                    updateIds(activeIds.filter((id) => id !== row.id));
                  } else {
                    updateIds([...activeIds, row.id]);
                  }
                },
              },
              el(
                "span",
                { className: "pick-item-title" },
                el("span", { text: `${picked ? "✓ " : "+ "}${row.name}` }),
                statusBadge(row)
              ),
              el("span", { className: "pick-item-meta", text: row.desc || row.id })
            )
          );
        }
      };

      let composing = false;
      filterInput.addEventListener("compositionstart", () => {
        composing = true;
      });
      filterInput.addEventListener("compositionend", () => {
        composing = false;
        filters.fragmentBuffs = filterInput.value;
        drawPick();
      });
      filterInput.addEventListener("blur", () => {
        composing = false;
      });
      filterInput.addEventListener("input", () => {
        if (!composing) {
          filters.fragmentBuffs = filterInput.value;
          drawPick();
        }
      });
      drawPick();

      const selectedWrap = el("div", { className: "form-stack", style: "gap:6px;" });
      activeIds.forEach((id) => {
        const meta = byId.get(id);
        const exploreOnly = meta?.battle_effect === false;
        selectedWrap.append(
          el(
            "div",
            {
              className: `sub-card${exploreOnly ? " is-exploration-only" : ""}`,
              style: "margin:0;padding:8px 10px;",
            },
            el(
              "div",
              {
                className: "row-inline",
                style: "justify-content:space-between;gap:8px;",
              },
              el(
                "span",
                {},
                el("strong", { text: meta ? meta.name : id, title: id }),
                statusBadge(meta)
              ),
              el("button", {
                type: "button",
                className: "btn btn-sm btn-ghost",
                text: "移除",
                onClick: () => updateIds(activeIds.filter((item) => item !== id)),
              })
            ),
            meta?.desc
              ? el("div", {
                  className: "field-help",
                  style: "margin-top:4px;",
                  text: meta.desc,
                })
              : null
          )
        );
      });

      return el(
        "div",
        { className: "form-stack", style: "grid-column: 1 / -1;" },
        el(
          "div",
          { className: "row-inline", style: "justify-content:space-between;" },
          el("span", {
            className: "muted",
            text: `已选消耗构想（${activeIds.length} 项，战斗项置顶，同场按已生效构想直接施加）`,
          }),
          activeIds.length > 0
            ? el("button", {
                type: "button",
                className: "btn btn-sm btn-ghost",
                text: "清空构想",
                onClick: () => updateIds([]),
              })
            : null
        ),
        el("div", { className: "filter-toggle-row" }, filterInput, battleOnlyToggle),
        pickList,
        selectedWrap
      );
    }

    return undefined;
  },
};
