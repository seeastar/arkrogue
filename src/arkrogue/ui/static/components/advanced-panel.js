import { clear, el } from "./dom.js";

const ENUM_LABELS = {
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

function lookupSchema(topicSchema, pointerPath) {
  const parts = pointerPath.replace(/^\/topic\/?/, "").split("/").filter(Boolean);
  let node = topicSchema;
  for (const part of parts) {
    if (!node || !node.properties || !node.properties[part]) return null;
    node = node.properties[part];
  }
  return node;
}

function getNestedValue(obj, pointerPath) {
  const parts = pointerPath.replace(/^\/topic\/?/, "").split("/").filter(Boolean);
  let cur = obj;
  for (const part of parts) {
    if (!cur || typeof cur !== "object") return undefined;
    cur = cur[part];
  }
  return cur;
}

function setNestedValue(obj, pointerPath, value) {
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

function resolveCatalogSource(extensions, source) {
  if (!source || !extensions) return null;
  const parts = source.split(".");
  let cur = extensions[parts[0]];
  for (let i = 1; i < parts.length; i++) {
    if (!cur || typeof cur !== "object") return null;
    cur = cur[parts[i]];
  }
  return Array.isArray(cur) ? cur : null;
}

function optionValueAndLabel(row) {
  if (typeof row === "string" || typeof row === "number") {
    return [String(row), String(row)];
  }
  const value = row.grade ?? row.id ?? row.code ?? row.name ?? "";
  const title = row.name || row.title || row.label || String(value);
  return [String(value), title];
}

function getCurrentGradeMeta(extensions, form) {
  const grades =
    extensions?.exploration?.grade_details ||
    extensions?.exploration?.grades ||
    [];
  const grade = form.topic?.exploration?.grade;
  if (grade == null || grade === "") return null;
  return grades.find((g) => Number(g.grade) === Number(grade)) || null;
}

function groupMainWeathers(rows) {
  const byType = new Map();
  for (const row of rows || []) {
    const key = row.type || row.name;
    if (!byType.has(key)) {
      byType.set(key, { type: key, name: row.name, items: [] });
    }
    byType.get(key).items.push(row);
  }
  return Array.from(byType.values());
}

function pickWeatherForPhase(group, phase) {
  if (!group) return null;
  if (phase && phase !== "无") {
    const exact = group.items.find((item) => item.phase === phase);
    if (exact) return exact;
  }
  return group.items[0] || null;
}

function currentWeatherMeta(extensions, form) {
  const exploration = form.topic?.exploration;
  if (!exploration?.in_weather || typeof exploration.main_weather_id !== "string") {
    return null;
  }
  const rows = extensions?.exploration?.main_weathers || [];
  return rows.find((row) => row.id === exploration.main_weather_id) || null;
}

function isWeatherFieldEnabled(extensions, form, fieldPath, validation = null) {
  const topicSummary = validation?.summary?.topic;
  if (topicSummary && typeof topicSummary === "object") {
    if (fieldPath === "/topic/wind_direction" && typeof topicSummary.wind_available === "boolean") {
      return topicSummary.wind_available;
    }
    if (
      fieldPath === "/topic/blackflow_group" &&
      typeof topicSummary.blackflow_available === "boolean"
    ) {
      return topicSummary.blackflow_available;
    }
  }
  const weather = currentWeatherMeta(extensions, form);
  return Boolean(
    weather && Array.isArray(weather.enables_fields) && weather.enables_fields.includes(fieldPath)
  );
}

function pruneInactiveWeatherOverrides(extensions, form) {
  if (!form.topic || typeof form.topic !== "object") return;
  if (!isWeatherFieldEnabled(extensions, form, "/topic/blackflow_group")) {
    delete form.topic.blackflow_group;
  }
  if (!isWeatherFieldEnabled(extensions, form, "/topic/wind_direction")) {
    delete form.topic.wind_direction;
  }
}

function syncWeatherWithGrade(extensions, form) {
  const gradeMeta = getCurrentGradeMeta(extensions, form);
  const phase = gradeMeta?.weather_phase;
  const currentId = form.topic?.exploration?.main_weather_id;
  if (!currentId) {
    pruneInactiveWeatherOverrides(extensions, form);
    return;
  }
  if (phase === "无") {
    delete form.topic.exploration.main_weather_id;
    delete form.topic.exploration.in_weather;
    delete form.topic.exploration.is_weather_source;
    pruneInactiveWeatherOverrides(extensions, form);
    return;
  }
  if (phase) {
    const rows = extensions?.exploration?.main_weathers || [];
    const currentRow = rows.find((r) => r.id === currentId);
    if (currentRow) {
      const target = rows.find(
        (r) =>
          (r.type || r.name) === (currentRow.type || currentRow.name) &&
          r.phase === phase
      );
      if (target) {
        form.topic.exploration.main_weather_id = target.id;
      }
    }
  }
  pruneInactiveWeatherOverrides(extensions, form);
}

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

function makeSearchableList({ placeholder, items, filterText, onFilterText, renderItem }) {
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

function renderTopicField(
  field,
  topicSchema,
  extensions,
  form,
  filters,
  onFormChange,
  stageDetail,
  validation
) {
  if (field.path === "/topic/is_hunting") {
    return null;
  }
  if (
    field.path === "/topic/wind_direction" &&
    !isWeatherFieldEnabled(extensions, form, "/topic/wind_direction", validation)
  ) {
    return null;
  }
  if (field.path === "/topic/blackflow_group") {
    if (!isWeatherFieldEnabled(extensions, form, "/topic/blackflow_group", validation)) {
      return null;
    }
    const currentValue = getNestedValue(form.topic, field.path);
    const helpText = field.description || "";
    const validatedCandidates = validation?.summary?.topic?.blackflow_candidates;
    const hasValidated = Array.isArray(validatedCandidates);
    const hasStageGroups = hasValidated || Array.isArray(stageDetail?.blackflow_groups);
    const groups = hasValidated
      ? validatedCandidates
      : Array.isArray(stageDetail?.blackflow_groups)
        ? stageDetail.blackflow_groups
        : [];

    if (hasStageGroups && groups.length > 0) {
      const hasCurrent =
        currentValue != null &&
        currentValue !== "" &&
        groups.some((row) => row.group === currentValue);
      return el(
        "label",
        { className: "field", title: helpText },
        el("span", { text: field.label }),
        el(
          "select",
          {
            onChange: (e) => {
              setNestedValue(form.topic, field.path, e.target.value || undefined);
              onFormChange();
            },
          },
          [
            el("option", {
              value: "",
              selected: !currentValue,
              text: "未指定（不开启额外猎犬组）",
            }),
            ...(currentValue && !hasCurrent
              ? [
                  el("option", {
                    value: String(currentValue),
                    selected: true,
                    text: `${currentValue}（当前关卡不可用）`,
                  }),
                ]
              : []),
            ...groups.map((row, idx) =>
              el("option", {
                value: row.group,
                title: row.group,
                selected: currentValue === row.group,
                text: `第 ${idx + 1} 组（新增黑流猎犬 ${row.hound_count} 只）`,
              })
            ),
          ]
        ),
        helpText ? el("span", { className: "field-help", text: helpText }) : null
      );
    }

    if (hasStageGroups && groups.length === 0 && !currentValue) {
      return el(
        "div",
        { className: "field", title: helpText },
        el("span", { text: field.label }),
        el("div", {
          className: "info-note",
          text: "当前关卡无可用黑流猎犬候选隐藏组，不启用额外隐藏组。",
        })
      );
    }

    return el(
      "label",
      { className: "field", title: helpText },
      el("span", { text: field.label }),
      el("input", {
        type: "text",
        placeholder: "留空不开启额外猎犬组",
        value: currentValue ?? "",
        onChange: (e) => {
          setNestedValue(form.topic, field.path, e.target.value.trim() || undefined);
          onFormChange();
        },
      }),
      helpText ? el("span", { className: "field-help", text: helpText }) : null
    );
  }
  const schema = lookupSchema(topicSchema, field.path) || {};
  const currentValue = getNestedValue(form.topic, field.path);
  const sourceRows = resolveCatalogSource(extensions, field.source);
  const helpText = field.description || "";

  // 界园作战区域类型：极简二选一（普通区域 / 岁兽残识，残识默认开启失败保护与残识结算）
  if (field.path === "/topic/sky" && form.topicId === "rogue_5") {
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

  // 区域选择：合并重复区域项，自动同步区域类型并在普通区域预填楼层 / 普通区域次数
  if (field.path === "/topic/exploration/zone_id" && sourceRows) {
    if (form.topicId === "rogue_5") {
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
    const options = [];
    const seenNormalNames = new Map();
    let portalOption = null;
    for (const row of sourceRows) {
      if (row.region_kind === "portal") {
        if (!portalOption) {
          portalOption = {
            id: row.id,
            label: `${row.name}（黑潭）`,
            region_kind: "portal",
            ids: new Set([row.id]),
          };
          options.push(portalOption);
        } else {
          portalOption.ids.add(row.id);
        }
      } else if (!seenNormalNames.has(row.name)) {
        const entry = {
          id: row.id,
          label: row.name,
          region_kind: row.region_kind || "normal",
          ids: new Set([row.id]),
        };
        seenNormalNames.set(row.name, entry);
        options.push(entry);
      } else {
        seenNormalNames.get(row.name).ids.add(row.id);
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
              onFormChange();
              return;
            }
            setNestedValue(form.topic, field.path, zoneId);
            const zoneRow = sourceRows.find((z) => z.id === zoneId);
            if (zoneRow?.region_kind) {
              setNestedValue(form.topic, "/topic/exploration/region_kind", zoneRow.region_kind);
              if (zoneRow.region_kind === "normal") {
                const m = /^zone_(\d+)/.exec(zoneId) || /(\d+)/.exec(zoneId);
                const inferredFloor = m ? Number(m[1]) : null;
                if (inferredFloor && inferredFloor >= 1) {
                  setNestedValue(form.topic, "/topic/exploration/floor", inferredFloor);
                  setNestedValue(form.topic, "/topic/exploration/zone_index", inferredFloor - 1);
                  setNestedValue(
                    form.topic,
                    "/topic/exploration/normal_zone_visits",
                    inferredFloor
                  );
                }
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

  // 难度等级（黑流树海：保密等级 + 实托邦联动；界园：请君入园 + 岁时联动）
  if (field.path === "/topic/exploration/grade" && sourceRows) {
    const gradeRows = extensions?.exploration?.grade_details || sourceRows;
    const isSui = form.topicId === "rogue_5";
    const selectedGrade = getCurrentGradeMeta(extensions, form);
    const gradeTitle = isSui ? "请君入园（难度）" : "保密等级（难度）";
    const gradePrefix = isSui ? "难度" : "保密等级";
    return el(
      "div",
      { className: "form-stack", style: "grid-column: 1 / -1;" },
      el(
        "label",
        { className: "field", style: "max-width:340px;" },
        el("span", { text: gradeTitle }),
        el(
          "select",
          {
            onChange: (e) => {
              const raw = e.target.value;
              setNestedValue(
                form.topic,
                field.path,
                raw === "" ? undefined : Number(raw)
              );
              if (isSui) {
                syncWrathWithGrade(extensions, form);
              } else {
                syncWeatherWithGrade(extensions, form);
              }
              onFormChange();
            },
          },
          [
            el("option", { value: "", selected: currentValue == null, text: "未指定（默认）" }),
            ...gradeRows.map((g) => {
              const phaseTag = g.weather_phase
                ? ` · 实托邦：${g.weather_phase}`
                : g.wrath_phase
                  ? ` · 岁时：${g.wrath_phase}`
                  : "";
              return el("option", {
                value: String(g.grade),
                selected: currentValue != null && Number(currentValue) === Number(g.grade),
                text: `${gradePrefix} ${g.grade}${phaseTag}`,
              });
            }),
          ]
        )
      ),
      selectedGrade
        ? el("div", {
            className: "info-note",
            text: `${gradePrefix} ${selectedGrade.grade}${
              selectedGrade.weather_phase
                ? `（实托邦阶段：${selectedGrade.weather_phase}）`
                : selectedGrade.wrath_phase
                  ? `（岁时阶段：${selectedGrade.wrath_phase}）`
                  : ""
            }${selectedGrade.description ? `：${selectedGrade.description}` : "：无额外特殊规则词条（具体敌方数值修正见右侧进场前状态确认）。"}`,
          })
        : null
    );
  }

  // 界园岁时：按 12 组聚合，随请君入园难度自动匹配朦胧/真切/入髓，支持勾选已醒觉与职业分支
  if (field.path === "/topic/wrath" && Array.isArray(sourceRows)) {
    const gradeMeta = getCurrentGradeMeta(extensions, form);
    const gradeNum = Number(gradeMeta?.grade ?? form.topic?.exploration?.grade ?? 0);
    const phaseLevel = gradeNum >= 12 ? "3" : gradeNum >= 6 ? "2" : "1";
    const phaseName = gradeMeta?.wrath_phase || (phaseLevel === "3" ? "入髓" : phaseLevel === "2" ? "真切" : "朦胧");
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
        sourceRows.map((group) => {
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

          return el(
            "div",
            {
              className: "sub-card",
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

  // 界园通宝与品相：两步解耦（先选通宝本体，再单独配置品相与层数）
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

    const filterInput = el("input", {
      type: "search",
      placeholder: "搜索通宝中文名或效果（共 " + sourceRows.length + " 种通宝本体）",
      value: filters.copper || "",
    });
    const pickList = el("div", { className: "pick-list", style: "max-height:170px;" });

    const drawPick = () => {
      clear(pickList);
      const q = (filterInput.value || "").trim().toLowerCase();
      const matches = sourceRows.filter((grp) => {
        if (!q) return true;
        return `${grp.name} ${grp.usage} ${grp.group_id}`.toLowerCase().includes(q);
      });
      if (matches.length === 0) {
        pickList.append(el("div", { className: "empty-note", text: "无匹配通宝" }));
        return;
      }
      for (const grp of matches.slice(0, 60)) {
        const firstGildId = Object.keys(grp.variants_by_gild || {})[0] || "";
        const defaultCid = grp.base_id || (firstGildId ? grp.variants_by_gild[firstGildId] : "");
        if (!defaultCid) continue;
        pickList.append(
          el(
            "button",
            {
              type: "button",
              className: "pick-item",
              title: grp.description || grp.usage || grp.group_id,
              onClick: () => updateItems([...activeItems, { id: defaultCid, layer: 1 }]),
            },
            el("span", { className: "pick-item-title", text: `+ ${grp.name}` }),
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
      const gildOptions = [];
      if (grp?.base_id) {
        gildOptions.push(["", "无品相", "仅生效通宝本体效果"]);
      }
      if (grp?.variants_by_gild) {
        for (const gildId of Object.keys(grp.variants_by_gild)) {
          const g = gildById.get(gildId);
          gildOptions.push([gildId, g?.name || gildId, g?.description || ""]);
        }
      }
      const curGildMeta = curGildId ? gildById.get(curGildId) : null;
      selectedWrap.append(
        el(
          "div",
          { className: "sub-card", style: "margin:0;padding:8px 10px;" },
          el(
            "div",
            { className: "row-inline", style: "justify-content:space-between;flex-wrap:wrap;gap:8px;" },
            el(
              "div",
              {},
              el("strong", { text: grp ? grp.name : item.id, title: item.id }),
              curGildMeta
                ? el("span", {
                    className: "badge badge-info",
                    style: "margin-left:6px;",
                    text: curGildMeta.name,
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
        text: `已选生效通宝（${activeItems.length} 枚，先选通宝本体再配置品相）`,
      }),
      filterInput,
      pickList,
      selectedWrap
    );
  }

  // 实托邦理念：按理念去重，与保密等级阶段联动
  if (field.path === "/topic/exploration/main_weather_id" && sourceRows) {
    const gradeMeta = getCurrentGradeMeta(extensions, form);
    const phase = gradeMeta?.weather_phase || null;
    const disabled = phase === "无";
    const groups = groupMainWeathers(sourceRows);
    const currentRow = sourceRows.find((r) => r.id === currentValue) || null;
    const currentType = currentRow ? currentRow.type || currentRow.name : "";

    return el(
      "div",
      { className: "form-stack", style: "grid-column: 1 / -1;" },
      el(
        "label",
        { className: "field", style: "max-width:320px;" },
        el("span", {
          text: `实托邦理念${phase && phase !== "无" ? `（当前难度自动对应：${phase}）` : ""}`,
        }),
        el(
          "select",
          {
            disabled,
            onChange: (e) => {
              const chosenType = e.target.value;
              if (!chosenType) {
                setNestedValue(form.topic, field.path, undefined);
              } else {
                const group = groups.find((g) => g.type === chosenType);
                const match = pickWeatherForPhase(group, phase);
                setNestedValue(form.topic, field.path, match ? match.id : undefined);
              }
              pruneInactiveWeatherOverrides(extensions, form);
              onFormChange();
            },
          },
          [
            el("option", {
              value: "",
              selected: !currentType,
              text: disabled ? "当前保密等级未开启实托邦理念" : "未指定",
            }),
            ...groups.map((g) =>
              el("option", {
                value: g.type,
                selected: currentType === g.type,
                text: g.name,
              })
            ),
          ]
        )
      ),
      currentRow?.description
        ? el("div", {
            className: "info-note",
            text: `${currentRow.name}${currentRow.phase ? `（${currentRow.phase}）` : ""}：${currentRow.description}`,
          })
        : null
    );
  }

  // 实托邦方针：带中文效果说明
  if (field.path === "/topic/exploration/sub_weather_id" && sourceRows) {
    const currentRow = sourceRows.find((r) => r.id === currentValue) || null;
    return el(
      "div",
      { className: "form-stack", style: "grid-column: 1 / -1;" },
      el(
        "label",
        { className: "field", style: "max-width:320px;" },
        el("span", { text: "实托邦方针" }),
        el(
          "select",
          {
            onChange: (e) => {
              setNestedValue(form.topic, field.path, e.target.value || undefined);
              onFormChange();
            },
          },
          [
            el("option", { value: "", selected: !currentValue, text: "未指定" }),
            ...sourceRows.map((row) =>
              el("option", {
                value: row.id,
                selected: currentValue === row.id,
                text: row.name,
              })
            ),
          ]
        )
      ),
      currentRow?.description
        ? el("div", { className: "info-note", text: `${currentRow.name}：${currentRow.description}` })
        : null
    );
  }

  // 零件库存：带 IME 中文检索 + 效果提示
  if (field.path === "/topic/scraps/items") {
    const items = currentValue && typeof currentValue === "object" ? currentValue : {};
    const wrap = el("div", { className: "form-stack", style: "grid-column: 1 / -1;" });
    wrap.append(el("span", { className: "muted", text: "零件与数量（支持按名称或效果检索）" }));

    if (sourceRows && sourceRows.length > 0) {
      wrap.append(
        makeSearchableList({
          placeholder: "搜索零件名称或效果，点击添加到库存（如 白模鸟 / 恋心草）",
          items: sourceRows,
          filterText: filters.scrap,
          onFilterText: (text) => {
            filters.scrap = text;
          },
          renderItem: (row) =>
            el(
              "button",
              {
                type: "button",
                className: "pick-item",
                title: `${row.name} (${row.id})`,
                onClick: () => {
                  const next = { ...items, [row.id]: (Number(items[row.id]) || 0) + 1 };
                  setNestedValue(form.topic, field.path, next);
                  onFormChange();
                },
              },
              el("span", { className: "pick-item-title", text: `+ ${row.name}` }),
              row.battle_trigger || row.description
                ? el("span", {
                    className: "pick-item-desc",
                    text: row.battle_trigger || row.description,
                  })
                : null
            ),
        })
      );
    }

    const chips = el("div", { className: "chip-list" });
    for (const [scrapId, count] of Object.entries(items)) {
      const match = (sourceRows || []).find((r) => (r.id || r) === scrapId);
      chips.append(
        el(
          "div",
          {
            className: "chip",
            title: match?.battle_trigger || match?.description || scrapId,
          },
          el("span", { text: match?.name || scrapId }),
          el("input", {
            type: "number",
            min: 1,
            max: 99,
            value: count,
            onChange: (e) => {
              const next = { ...items, [scrapId]: Math.max(1, Number(e.target.value || 1)) };
              setNestedValue(form.topic, field.path, next);
              onFormChange();
            },
          }),
          el("button", {
            type: "button",
            className: "btn-icon",
            text: "✕",
            onClick: () => {
              const next = { ...items };
              delete next[scrapId];
              setNestedValue(form.topic, field.path, Object.keys(next).length ? next : undefined);
              onFormChange();
            },
          })
        )
      );
    }
    if (chips.childElementCount === 0) {
      chips.append(el("span", { className: "muted", text: "尚未添加零件。" }));
    }
    wrap.append(chips);
    return wrap;
  }

  // 数组多选（生命游戏支持一键全选，乌托邦不支持全选）
  if (schema.type === "array" && sourceRows) {
    const selected = Array.isArray(currentValue) ? currentValue : [];
    const allowSelectAll = field.path === "/topic/exploration/developments";
    const allValues = sourceRows.map((row) => optionValueAndLabel(row)[0]);

    const header = el(
      "div",
      { className: "row-inline", style: "justify-content:space-between;" },
      el("span", {
        className: "muted",
        text: `${field.label}（已选 ${selected.length} / ${sourceRows.length}）`,
      }),
      allowSelectAll
        ? el(
            "div",
            { className: "row-inline" },
            el("button", {
              type: "button",
              className: "btn btn-sm btn-ghost",
              text: "全选",
              onClick: () => {
                setNestedValue(form.topic, field.path, [...new Set(allValues)]);
                onFormChange();
              },
            }),
            el("button", {
              type: "button",
              className: "btn btn-sm btn-ghost",
              text: "清空",
              onClick: () => {
                setNestedValue(form.topic, field.path, undefined);
                onFormChange();
              },
            })
          )
        : null
    );

    const wrap = el(
      "div",
      { className: "form-stack", style: "grid-column: 1 / -1;" },
      header,
      el(
        "div",
        { className: "chip-list" },
        sourceRows.map((row) => {
          const [val, label] = optionValueAndLabel(row);
          const checked = selected.includes(val);
          const frontTip =
            Array.isArray(row.front_names) && row.front_names.length > 0
              ? `前置：${row.front_names.join(" / ")}`
              : "";
          const tip = [row.description, frontTip].filter(Boolean).join(" · ") || label;
          return el(
            "label",
            {
              className: "chip check-row",
              title: tip,
            },
            el("input", {
              type: "checkbox",
              checked,
              onChange: (e) => {
                const next = e.target.checked
                  ? [...new Set([...selected, val])]
                  : selected.filter((v) => v !== val);
                setNestedValue(form.topic, field.path, next.length ? next : undefined);
                onFormChange();
              },
            }),
            el("span", { text: label })
          );
        })
      )
    );
    return wrap;
  }

  // 布尔开关
  if (schema.type === "boolean") {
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
            if (field.path === "/topic/exploration/in_weather") {
              pruneInactiveWeatherOverrides(extensions, form);
            }
            onFormChange();
          },
        }),
        el("span", { text: field.label })
      ),
      helpText ? el("span", { className: "field-help", text: helpText }) : null
    );
  }

  // 枚举或目录单选下拉
  if (Array.isArray(schema.enum) || sourceRows) {
    const options = Array.isArray(schema.enum)
      ? schema.enum.map((v) => [String(v), ENUM_LABELS[v] || String(v)])
      : sourceRows.map(optionValueAndLabel);
    const isInt = schema.type === "integer";
    return el(
      "label",
      { className: "field", title: helpText },
      el("span", { text: field.label }),
      el(
        "select",
        {
          onChange: (e) => {
            const raw = e.target.value;
            if (raw === "") {
              setNestedValue(form.topic, field.path, undefined);
            } else {
              setNestedValue(form.topic, field.path, isInt ? Number(raw) : raw);
            }
            onFormChange();
          },
        },
        [
          el("option", { value: "", selected: currentValue == null, text: "未指定" }),
          ...options.map(([val, label]) =>
            el("option", {
              value: val,
              selected: currentValue != null && String(currentValue) === val,
              text: label,
            })
          ),
        ]
      ),
      helpText ? el("span", { className: "field-help", text: helpText }) : null
    );
  }

  // 整数输入
  if (schema.type === "integer") {
    return el(
      "label",
      { className: "field", title: helpText },
      el("span", { text: field.label }),
      el("input", {
        type: "number",
        min: schema.minimum,
        max: schema.maximum,
        placeholder: "默认",
        value: currentValue ?? "",
        onChange: (e) => {
          const raw = e.target.value;
          setNestedValue(form.topic, field.path, raw === "" ? undefined : Number(raw));
          onFormChange();
        },
      }),
      helpText ? el("span", { className: "field-help", text: helpText }) : null
    );
  }

  // 默认文本输入
  return el(
    "label",
    { className: "field", title: helpText },
    el("span", { text: field.label }),
    el("input", {
      type: "text",
      placeholder: "默认",
      value: currentValue ?? "",
      onChange: (e) => {
        setNestedValue(form.topic, field.path, e.target.value.trim() || undefined);
        onFormChange();
      },
    }),
    helpText ? el("span", { className: "field-help", text: helpText }) : null
  );
}

function makeDetails(key, title, bodyChildren, openAccordions, onToggleAccordion) {
  const details = el(
    "details",
    { open: openAccordions.has(key), dataset: { accordionKey: key } },
    el("summary", { text: title }),
    el("div", { className: "accordion-body" }, ...bodyChildren)
  );
  details.addEventListener("toggle", () => {
    onToggleAccordion(key, details.open);
  });
  return details;
}

function renderOperatorCheckboxes(form, operatorsCatalog, selectedIds, onToggle) {
  const uniqueOps = [];
  const seen = new Set();
  for (const op of form.operators) {
    if (seen.has(op.id)) continue;
    seen.add(op.id);
    const meta = (operatorsCatalog || []).find((row) => row.id === op.id || row.name === op.id);
    uniqueOps.push({ id: op.id, name: meta ? meta.name : op.id });
  }
  if (uniqueOps.length === 0) {
    return el("span", { className: "muted", text: "请先在上方添加参战干员后再勾选受益者。" });
  }
  return el(
    "div",
    { className: "chip-list", style: "margin-top:4px;" },
    uniqueOps.map((op) =>
      el(
        "label",
        { className: "chip check-row" },
        el("input", {
          type: "checkbox",
          checked: selectedIds.includes(op.id) || selectedIds.includes(op.name),
          onChange: (e) => onToggle(op.id, e.target.checked),
        }),
        el("span", { text: op.name })
      )
    )
  );
}

export function renderAdvancedPanel(container, ctx) {
  clear(container);
  const {
    topicDescriptor,
    catalogExtensions,
    operatorsCatalog,
    relicsCatalog,
    stageDetail,
    validation,
    filters,
    form,
    openAccordions,
    onToggleAccordion,
    onFormChange,
  } = ctx;

  const accordion = el("div", { className: "accordion" });

  // 按 topicDescriptor.fields 分组动态渲染主题扩展（所有主题统一管线）
  const fields = topicDescriptor?.fields || [];
  const topicSchema = topicDescriptor?.topic_schema || {};
  const grouped = new Map();
  for (const field of fields) {
    if (
      field.path === "/topic/is_hunting" ||
      field.path === "/topic/variant" ||
      field.path === "/topic/candle/holders"
    ) {
      continue;
    }
    const group = field.group || "主题扩展";
    if (!grouped.has(group)) grouped.set(group, []);
    grouped.get(group).push(field);
  }

  for (const [groupName, groupFields] of grouped.entries()) {
    const grid = el("div", { className: "form-grid" });
    for (const field of groupFields) {
      const node = renderTopicField(
        field,
        topicSchema,
        catalogExtensions,
        form,
        filters,
        onFormChange,
        stageDetail,
        validation
      );
      if (node) {
        node.dataset.specPath = field.path;
        grid.append(node);
      }
    }
    accordion.append(
      makeDetails(
        `topic:${groupName}`,
        `主题参数 · ${groupName}`,
        [grid],
        openAccordions,
        onToggleAccordion
      )
    );
  }

  // 入场状态与随机种子（精简标签确保底部严格对齐）
  const entryGrid = el(
    "div",
    { className: "form-grid" },
    ...[
      ["hp", "当前生命", 1, ""],
      ["max_hp", "生命上限", 1, ""],
      ["shield", "临时生命（护盾）", 0, ""],
      ["gold", "源石锭", 0, ""],
      ["remain_population", "剩余希望", 0, ""],
      [
        "initial_cost",
        "覆盖基础初始费（可选）",
        0,
        "平时留空即可（沿用关卡原版初始费）；仅自定义开局基础费测试时填写。",
      ],
    ].map(([key, label, min, help]) =>
      el(
        "label",
        { className: "field", title: help, dataset: { specPath: `/entry/${key}` } },
        el("span", { text: label }),
        el("input", {
          type: "number",
          min,
          placeholder: key === "initial_cost" ? "留空沿用原版"
            : topicDescriptor?.id === "rogue_5" ? "按难度取值 " + (catalogExtensions?.exploration?.grades?.[form.topic.exploration?.grade ?? 0]?.entry?.[key] ?? "") : "",
          value: form.entry[key] ?? "",
          onChange: (e) => {
            form.entry[key] = e.target.value === "" ? "" : Number(e.target.value);
            onFormChange();
          },
        }),
        help ? el("span", { className: "field-help", text: help }) : null
      )
    ),
    el(
      "div",
      {
        className: "field field-seed",
        title: "留空默认每次开战自动随机生成；勾选「手动选择种子」后按固定种子进场。",
        dataset: { specPath: "/seed" },
      },
      el("span", { text: form.manualSeed ? "随机种子（必填）" : "随机种子" }),
      el(
        "div",
        { className: "seed-input-row" },
        el("input", {
          type: "number",
          min: 0,
          max: 2147483646,
          step: 1,
          disabled: !form.manualSeed,
          required: Boolean(form.manualSeed),
          placeholder: form.manualSeed ? "请输入固定种子（必填）" : "留空默认随机生成",
          value: form.manualSeed ? (form.seed ?? "") : "",
          onChange: (e) => {
            form.seed = e.target.value === "" ? "" : Number(e.target.value);
            onFormChange();
          },
        }),
        el(
          "label",
          { className: "check-row seed-manual-toggle" },
          el("input", {
            type: "checkbox",
            checked: Boolean(form.manualSeed),
            onChange: (e) => {
              form.manualSeed = e.target.checked;
              if (!form.manualSeed) {
                form.seed = "";
              }
              onFormChange();
            },
          }),
          el("span", { text: "手动选择种子" })
        )
      ),
      el("span", {
        className: "field-help",
        text: form.manualSeed
          ? "已启用固定种子，请填写 0 ~ 2147483646 之间的整数。"
          : "未勾选时留空，每次开战自动随机生成。",
      })
    )
  );

  // 既有干员增益：可检索选择 + 勾选当前参战干员
  const charBuffCatalog = catalogExtensions?.exploration?.char_buffs || [];
  const buffsWrap = el(
    "div",
    { className: "sub-card", dataset: { specPath: "/entry/char_buffs" } },
    el("div", { className: "sub-card-title", text: "既有干员增益（战前已绑定的干员强化）" }),
    charBuffCatalog.length > 0
      ? makeSearchableList({
          placeholder: "搜索增益名称或效果，点击添加",
          items: charBuffCatalog,
          filterText: filters.charBuff,
          onFilterText: (text) => {
            filters.charBuff = text;
          },
          renderItem: (row) =>
            el(
              "button",
              {
                type: "button",
                className: "pick-item",
                title: row.id,
                onClick: () => {
                  if (!form.entry.char_buffs.some((b) => b.id === row.id)) {
                    form.entry.char_buffs.push({ id: row.id, operators: [] });
                    onFormChange();
                  }
                },
              },
              el("span", { className: "pick-item-title", text: `+ ${row.name}` }),
              row.description
                ? el("span", { className: "pick-item-desc", text: row.description })
                : null
            ),
        })
      : el("div", { className: "muted", text: "当前主题未提供既有干员增益目录。" }),
    el(
      "div",
      { className: "form-stack", style: "margin-top:10px;" },
      ...(form.entry.char_buffs || []).map((item, idx) => {
        const meta = charBuffCatalog.find((b) => b.id === item.id || b.name === item.id);
        return el(
          "div",
          { className: "operator-card" },
          el(
            "div",
            { className: "operator-card-head", style: "margin-bottom:4px;" },
            el("span", { className: "effect-name", text: meta ? meta.name : item.id }),
            el("button", {
              type: "button",
              className: "btn btn-sm btn-ghost",
              text: "移除",
              onClick: () => {
                form.entry.char_buffs.splice(idx, 1);
                onFormChange();
              },
            })
          ),
          meta?.description
            ? el("div", { className: "muted", text: meta.description })
            : null,
          renderOperatorCheckboxes(form, operatorsCatalog, item.operators || [], (opId, checked) => {
            const cur = item.operators || [];
            item.operators = checked
              ? [...new Set([...cur, opId])]
              : cur.filter((id) => id !== opId);
            onFormChange();
          })
        );
      })
    )
  );

  // 藏品随机目标：从已携带的随机目标藏品中选择 + 勾选参战干员
  const heldRandomRelics = form.relics
    .map((r) => (relicsCatalog || []).find((m) => m.id === r.id || m.name === r.id))
    .filter((m) => m && m.inputs?.random_target);
  const uniqueRandomRelics = Array.from(
    new Map(heldRandomRelics.map((m) => [m.id, m])).values()
  );

  const randomTargetsWrap = el(
    "div",
    { className: "sub-card", dataset: { specPath: "/entry/random_targets" } },
    el("div", { className: "sub-card-title", text: "藏品随机目标（指定随机效果命中的干员）" }),
    uniqueRandomRelics.length === 0
      ? el("div", {
          className: "muted",
          text: "当前携带的藏品中没有需要指定随机目标的条目。",
        })
      : el(
          "div",
          { className: "chip-list" },
          uniqueRandomRelics.map((relic) => {
            const exists = (form.entry.random_targets || []).some(
              (t) => t.relic_id === relic.id
            );
            return el("button", {
              type: "button",
              className: `btn btn-sm ${exists ? "btn-secondary" : ""}`,
              disabled: exists,
              text: exists ? `已配置：${relic.name}` : `+ 指定「${relic.name}」目标`,
              onClick: () => {
                form.entry.random_targets.push({ relic_id: relic.id, operators: [] });
                onFormChange();
              },
            });
          })
        ),
    el(
      "div",
      { className: "form-stack", style: "margin-top:10px;" },
      ...(form.entry.random_targets || []).map((item, idx) => {
        const meta = (relicsCatalog || []).find(
          (r) => r.id === item.relic_id || r.name === item.relic_id
        );
        return el(
          "div",
          { className: "operator-card" },
          el(
            "div",
            { className: "operator-card-head", style: "margin-bottom:4px;" },
            el("span", { className: "effect-name", text: meta ? meta.name : item.relic_id }),
            el("button", {
              type: "button",
              className: "btn btn-sm btn-ghost",
              text: "移除",
              onClick: () => {
                form.entry.random_targets.splice(idx, 1);
                onFormChange();
              },
            })
          ),
          meta?.description
            ? el("div", { className: "muted", text: meta.description })
            : null,
          renderOperatorCheckboxes(form, operatorsCatalog, item.operators || [], (opId, checked) => {
            const cur = item.operators || [];
            item.operators = checked
              ? [...new Set([...cur, opId])]
              : cur.filter((id) => id !== opId);
            onFormChange();
          })
        );
      })
    )
  );

  accordion.append(
    makeDetails(
      "entry",
      "入场状态与干员绑定",
      [entryGrid, buffsWrap, randomTargetsWrap],
      openAccordions,
      onToggleAccordion
    )
  );

  container.append(accordion);
}
