import { clear, el } from "../dom.js";
import {
  getCurrentGradeMeta,
  setNestedValue,
  syncDifficultyDevelopmentsWithGrade,
} from "./helpers.js";

const RESCUE_CAR_RELIC_ID = "rogue_5_relic_explore_4";

function syncWrathWithGrade(extensions, form) {
  const current = form.topic?.wrath;
  if (!Array.isArray(current) || current.length === 0) return;
  const groups = extensions?.exploration?.wrath_groups || [];
  if (groups.length === 0) return;
  const gradeMeta = getCurrentGradeMeta(extensions, form);
  const gradeNum = Number(gradeMeta?.grade ?? form.topic?.exploration?.grade ?? 0);
  const phaseLevel = gradeNum >= 12 ? "3" : gradeNum >= 6 ? "2" : "1";

  const next = [];
  for (const id of current) {
    let replaced = id;
    for (const grp of groups) {
      if (grp.pacified && grp.pacified.id === id) {
        replaced = id;
        break;
      }
      let matched = null;
      for (const lvl of ["1", "2", "3"]) {
        const hit = (grp.levels?.[lvl] || []).find((row) => row.id === id);
        if (hit) {
          matched = hit;
          break;
        }
      }
      if (matched) {
        const candidates = grp.levels?.[phaseLevel] || [];
        if (candidates.length > 0) {
          const sameBranch = candidates.find(
            (c) => c.branch_label && c.branch_label === matched.branch_label
          );
          replaced = (sameBranch || candidates[0]).id;
        }
        break;
      }
    }
    if (!next.includes(replaced)) next.push(replaced);
  }
  form.topic.wrath = next;
}

export const rogue5Renderer = {
  onGradeChange(extensions, form) {
    syncWrathWithGrade(extensions, form);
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

    if (field.path === "/topic/sky") {
      const zoneId = form.topic?.exploration?.zone_id || "";
      const isSky =
        form.topic?.sky?.zone_type === "SP" ||
        form.topic?.sky?.sp_zone_node_type === "SKY" ||
        zoneId.startsWith("zone_sky_");
      return el(
        "label",
        { className: "field", title: helpText },
        el("span", { text: field.label }),
        el(
          "select",
          {
            onChange: (e) => {
              const mode = e.target.value;
              if (mode === "sky") {
                form.topic.sky = {
                  zone_type: "SP",
                  sp_zone_node_type: "SKY",
                  fail_protect: true,
                  battle_fail_display: "FAIL_R5_SKY",
                };
                if (!zoneId || !zoneId.startsWith("zone_sky_")) {
                  const skyZone = (extensions?.exploration?.zones || []).find((z) => z.is_sky);
                  if (skyZone) {
                    setNestedValue(form.topic, "/topic/exploration/zone_id", skyZone.id);
                  }
                }
              } else {
                delete form.topic.sky;
                if (zoneId.startsWith("zone_sky_")) {
                  setNestedValue(form.topic, "/topic/exploration/zone_id", undefined);
                }
              }
              onFormChange();
            },
          },
          [
            el("option", { value: "normal", selected: !isSky, text: "普通区域" }),
            el("option", { value: "sky", selected: isSky, text: "岁兽残识（默认开启失败保护）" }),
          ]
        ),
        helpText ? el("span", { className: "field-help", text: helpText }) : null
      );
    }

    if (field.path === "/topic/exploration/zone_id" && sourceRows) {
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
                const chosen = sourceRows.find((r) => r.id === zoneId);
                if (chosen?.is_sky) {
                  form.topic.sky = {
                    zone_type: "SP",
                    sp_zone_node_type: "SKY",
                    fail_protect: true,
                    battle_fail_display: "FAIL_R5_SKY",
                  };
                } else {
                  delete form.topic.sky;
                  if (chosen?.floor != null) {
                    setNestedValue(
                      form.topic,
                      "/topic/exploration/normal_zone_visits",
                      chosen.floor
                    );
                  }
                }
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
        ),
        helpText ? el("span", { className: "field-help", text: helpText }) : null
      );
    }

    if (field.path === "/topic/temporary_operators") {
      const zoneId = form.topic?.exploration?.zone_id || "";
      const isSky =
        form.topic?.sky?.zone_type === "SP" ||
        form.topic?.sky?.sp_zone_node_type === "SKY" ||
        zoneId.startsWith("zone_sky_");
      const hasRescueCar = (form.relics || []).some(
        (r) => r.id === RESCUE_CAR_RELIC_ID
      );
      const existing = Array.isArray(currentValue) ? currentValue : [];
      if ((!hasRescueCar || !isSky) && existing.length === 0) {
        return null;
      }
      const first = existing[0];
      const displayVal =
        typeof first === "string"
          ? first
          : first && typeof first === "object"
            ? first.id || ""
            : "";
      return el(
        "label",
        { className: "field", title: helpText },
        el("span", { text: field.label }),
        el("input", {
          value: displayVal,
          placeholder: "一名临时支援干员的名称或编号",
          onChange: (event) => {
            const name = event.target.value.trim();
            if (name) {
              form.topic.temporary_operators = [name];
            } else {
              delete form.topic.temporary_operators;
            }
            onFormChange();
          },
        }),
        helpText ? el("span", { className: "field-help", text: helpText }) : null
      );
    }

    if (field.path === "/topic/wrath" && Array.isArray(sourceRows)) {
      const gradeMeta = getCurrentGradeMeta(extensions, form);
      const gradeNum = Number(gradeMeta?.grade ?? form.topic?.exploration?.grade ?? 0);
      const phaseLevel = gradeNum >= 12 ? "3" : gradeNum >= 6 ? "2" : "1";
      const phaseName =
        gradeMeta?.wrath_phase || (phaseLevel === "3" ? "入髓" : phaseLevel === "2" ? "真切" : "朦胧");
      const selectedIds = Array.isArray(currentValue) ? currentValue : [];

      const findSelectedInGroup = (group) => {
        if (group.pacified && selectedIds.includes(group.pacified.id)) {
          return { id: group.pacified.id, pacified: true, row: group.pacified };
        }
        for (const lvl of ["1", "2", "3"]) {
          for (const row of group.levels?.[lvl] || []) {
            if (selectedIds.includes(row.id)) {
              return { id: row.id, pacified: false, row };
            }
          }
        }
        return null;
      };

      const setGroupSelection = (group, nextId) => {
        const groupIds = new Set();
        if (group.pacified) groupIds.add(group.pacified.id);
        for (const lvl of ["1", "2", "3"]) {
          for (const row of group.levels?.[lvl] || []) {
            groupIds.add(row.id);
          }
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
            text: `岁时（当前难度 ${gradeNum} 自动对应：${phaseName} · 已选 ${selectedIds.length} 组）`,
          }),
          selectedIds.length > 0
            ? el("button", {
                type: "button",
                className: "btn btn-sm btn-ghost",
                text: "清空岁时",
                onClick: () => {
                  setNestedValue(form.topic, field.path, undefined);
                  onFormChange();
                },
              })
            : null
        ),
        el(
          "div",
          { className: "form-stack", style: "gap:6px;" },
          [
            ...sourceRows.filter((g) => g.battle_effect !== false || g.pacified_battle_effect !== false),
            ...sourceRows.filter((g) => g.battle_effect === false && g.pacified_battle_effect === false),
          ].map((group) => {
            const active = findSelectedInGroup(group);
            const phaseCandidates =
              group.levels?.[phaseLevel]?.length
                ? group.levels[phaseLevel]
                : group.levels?.["1"] || group.levels?.["2"] || group.levels?.["3"] || [];
            const defaultEntry = phaseCandidates[0] || group.pacified;
            const activeDesc = active
              ? active.row.description
              : defaultEntry?.description || "";
            const hasBranches = !active?.pacified && phaseCandidates.length > 1;
            const currentBattleEffect = active
              ? active.row.battle_effect !== false
              : group.battle_effect !== false;
            const exploreOnly = !currentBattleEffect;
            const exploreBadgeText =
              !active && group.battle_effect === false && group.pacified_battle_effect !== false
                ? "未醒觉仅探索"
                : "仅探索";

            return el(
              "div",
              {
                className: `sub-card${exploreOnly ? " is-exploration-only" : ""}`,
                style: "margin:0;padding:8px 10px;",
                title: activeDesc,
              },
              el(
                "div",
                { className: "row-inline", style: "justify-content:space-between;flex-wrap:wrap;gap:8px;" },
                el(
                  "label",
                  { className: "check-row", style: "font-weight:600;" },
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
                  el("span", { text: group.name }),
                  exploreOnly
                    ? el("span", { className: "badge badge-muted", text: exploreBadgeText })
                    : null,
                  active
                    ? el("span", {
                        className: active.pacified ? "badge badge-ok" : "badge badge-warn",
                        text: active.pacified ? "醒觉" : active.row.level_name || phaseName,
                      })
                    : null
                ),
                active
                  ? el(
                      "div",
                      { className: "row-inline", style: "gap:10px;" },
                      hasBranches
                        ? el(
                            "select",
                            {
                              className: "compact-select",
                              "aria-label": `${group.name}目标分支`,
                              onChange: (e) => setGroupSelection(group, e.target.value),
                            },
                            phaseCandidates.map((cand) =>
                              el("option", {
                                value: cand.id,
                                selected: cand.id === active.id,
                                text: cand.branch_label || cand.description || cand.id,
                              })
                            )
                          )
                        : null,
                      group.pacified
                        ? el(
                            "label",
                            { className: "check-row", style: "font-size:12px;" },
                            el("input", {
                              type: "checkbox",
                              checked: active.pacified,
                              onChange: (e) => {
                                if (e.target.checked) {
                                  setGroupSelection(group, group.pacified.id);
                                } else if (defaultEntry) {
                                  setGroupSelection(group, defaultEntry.id);
                                }
                              },
                            }),
                            el("span", { text: "已醒觉" })
                          )
                        : null
                    )
                  : null
              ),
              activeDesc
                ? el("div", {
                    className: "field-help",
                    style: "margin-top:4px;",
                    text: activeDesc,
                  })
                : null
            );
          })
        )
      );
    }

    if (field.path === "/topic/copper/active_effects" && Array.isArray(sourceRows)) {
      const gilds = extensions?.exploration?.gilds || [];
      const gildById = new Map(gilds.map((g) => [g.id, g]));
      const activeItems = Array.isArray(currentValue) ? currentValue : [];
      const copperIdToMeta = new Map();
      for (const grp of sourceRows) {
        if (grp.base_id) {
          copperIdToMeta.set(grp.base_id, { group: grp, gildId: "" });
        }
        for (const [gildId, cid] of Object.entries(grp.variants_by_gild || {})) {
          copperIdToMeta.set(cid, { group: grp, gildId });
        }
      }

      const updateItems = (next) => {
        setNestedValue(form.topic, field.path, next.length ? next : undefined);
        onFormChange();
      };

      const battleCount = sourceRows.filter((g) => g.battle_effect !== false).length;
      const exploreCount = sourceRows.length - battleCount;
      const filterInput = el("input", {
        type: "search",
        placeholder: `搜索通宝中文名或效果（共 ${sourceRows.length} 种，战斗有效 ${battleCount} / 仅探索 ${exploreCount}）`,
        value: filters.copper || "",
      });
      const battleOnlyToggle = el(
        "label",
        { className: "check-row filter-toggle-label" },
        el("input", {
          type: "checkbox",
          checked: Boolean(filters.copperBattleOnly),
          onChange: (e) => {
            filters.copperBattleOnly = e.target.checked;
            drawPick();
          },
        }),
        el("span", { text: "仅看战斗生效" })
      );
      const pickList = el("div", { className: "pick-list", style: "max-height:190px;" });

      const drawPick = () => {
        clear(pickList);
        const q = (filterInput.value || "").trim().toLowerCase();
        const battleOnly = Boolean(filters.copperBattleOnly);
        const matches = sourceRows.filter((grp) => {
          if (battleOnly && grp.battle_effect === false) return false;
          if (!q) return true;
          return `${grp.name} ${grp.usage} ${grp.group_id}`.toLowerCase().includes(q);
        });
        const ordered = [
          ...matches.filter((g) => g.battle_effect !== false),
          ...matches.filter((g) => g.battle_effect === false),
        ];
        if (ordered.length === 0) {
          pickList.append(el("div", { className: "empty-note", text: "无匹配通宝" }));
          return;
        }
        for (const grp of ordered.slice(0, 80)) {
          const firstGildId = Object.keys(grp.variants_by_gild || {})[0] || "";
          const defaultCid = grp.base_id || (firstGildId ? grp.variants_by_gild[firstGildId] : "");
          if (!defaultCid) continue;
          const exploreOnly = grp.battle_effect === false;
          pickList.append(
            el(
              "button",
              {
                type: "button",
                className: `pick-item${exploreOnly ? " is-exploration-only" : ""}`,
                title: grp.description || grp.usage || grp.group_id,
                onClick: () => updateItems([...activeItems, { id: defaultCid, layer: 1 }]),
              },
              el(
                "span",
                { className: "pick-item-title" },
                el("span", { text: `+ ${grp.name}` }),
                exploreOnly
                  ? el("span", {
                      className: "badge badge-muted",
                      style: "margin-left:6px;",
                      text: "仅探索",
                    })
                  : null
              ),
              el("span", { className: "pick-item-meta", text: grp.usage || "支持附加品相效果" })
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
        filters.copper = filterInput.value;
        drawPick();
      });
      filterInput.addEventListener("blur", () => {
        composing = false;
      });
      filterInput.addEventListener("input", () => {
        if (!composing) {
          filters.copper = filterInput.value;
          drawPick();
        }
      });
      drawPick();

      const selectedWrap = el("div", { className: "form-stack", style: "gap:6px;" });
      activeItems.forEach((item, idx) => {
        const meta = copperIdToMeta.get(item.id);
        const grp = meta?.group;
        const curGildId = meta?.gildId || "";
        const exploreOnly = grp?.battle_effect === false;
        const gildOptions = [];
        if (grp?.base_id) {
          gildOptions.push(["", "无品相", "仅生效通宝本体效果"]);
        }
        if (grp?.variants_by_gild) {
          for (const gildId of Object.keys(grp.variants_by_gild)) {
            const g = gildById.get(gildId);
            const gLabel = g
              ? `${g.name}${g.battle_effect === false ? "（仅探索）" : ""}`
              : gildId;
            gildOptions.push([gildId, gLabel, g?.description || ""]);
          }
        }
        const curGildMeta = curGildId ? gildById.get(curGildId) : null;
        selectedWrap.append(
          el(
            "div",
            {
              className: `sub-card${exploreOnly ? " is-exploration-only" : ""}`,
              style: "margin:0;padding:8px 10px;",
            },
            el(
              "div",
              { className: "row-inline", style: "justify-content:space-between;flex-wrap:wrap;gap:8px;" },
              el(
                "div",
                {},
                el("strong", { text: grp ? grp.name : item.id, title: item.id }),
                exploreOnly
                  ? el("span", {
                      className: "badge badge-muted",
                      style: "margin-left:6px;",
                      text: "仅探索",
                    })
                  : null,
                curGildMeta
                  ? el("span", {
                      className: curGildMeta.battle_effect === false ? "badge badge-muted" : "badge badge-info",
                      style: "margin-left:6px;",
                      text:
                        curGildMeta.battle_effect === false
                          ? `${curGildMeta.name}·仅探索`
                          : curGildMeta.name,
                      title: curGildMeta.description,
                    })
                  : null
              ),
              el(
                "div",
                { className: "row-inline", style: "gap:8px;" },
                gildOptions.length > 0
                  ? el(
                      "select",
                      {
                        className: "compact-select",
                        "aria-label": "通宝品相",
                        onChange: (e) => {
                          const targetGild = e.target.value;
                          const nextId = targetGild
                            ? grp.variants_by_gild[targetGild]
                            : grp.base_id;
                          if (nextId) {
                            const next = activeItems.map((row, i) =>
                              i === idx ? { ...row, id: nextId } : row
                            );
                            updateItems(next);
                          }
                        },
                      },
                      gildOptions.map(([gid, label, tip]) =>
                        el("option", { value: gid, text: label, title: tip, selected: gid === curGildId })
                      )
                    )
                  : null,
                el(
                  "label",
                  { className: "row-inline", style: "gap:4px;font-size:12px;" },
                  el("span", { className: "muted", text: "层数" }),
                  el("input", {
                    type: "number",
                    min: 1,
                    style: "width:64px;",
                    value: item.layer ?? 1,
                    onChange: (e) => {
                      const n = Math.max(1, Number(e.target.value) || 1);
                      const next = activeItems.map((row, i) =>
                        i === idx ? { ...row, layer: n } : row
                      );
                      updateItems(next);
                    },
                  })
                ),
                el("button", {
                  type: "button",
                  className: "btn btn-sm btn-ghost",
                  text: "移除",
                  onClick: () => updateItems(activeItems.filter((_, i) => i !== idx)),
                })
              )
            ),
            grp?.usage || curGildMeta?.description
              ? el("div", {
                  className: "field-help",
                  style: "margin-top:4px;",
                  text: [grp?.usage, curGildMeta ? `${curGildMeta.name}：${curGildMeta.description}` : ""]
                    .filter(Boolean)
                    .join(" · "),
                })
              : null
          )
        );
      });

      return el(
        "div",
        { className: "form-stack", style: "grid-column: 1 / -1;" },
        el("span", {
          className: "muted",
          text: `已选生效通宝（${activeItems.length} 枚；战斗有效通宝置顶，品相均为探索/结算效果）`,
        }),
        el("div", { className: "filter-toggle-row" }, filterInput, battleOnlyToggle),
        pickList,
        selectedWrap
      );
    }

    return undefined;
  },
};
