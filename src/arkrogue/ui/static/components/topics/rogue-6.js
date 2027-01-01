import { el } from "../dom.js";
import {
  getCurrentGradeMeta,
  makeSearchableList,
  setNestedValue,
} from "./helpers.js";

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

export const rogue6Renderer = {
  onGradeChange(extensions, form) {
    syncWeatherWithGrade(extensions, form);
  },

  validationWatchKey(validation) {
    const t = validation?.summary?.topic || {};
    return JSON.stringify({
      w: t.wind_available,
      b: t.blackflow_available,
      c: t.blackflow_candidates,
    });
  },

  renderField({
    field,
    currentValue,
    sourceRows,
    extensions,
    form,
    filters,
    onFormChange,
    stageDetail,
    validation,
  }) {
    const helpText = field.description || "";

    if (field.path === "/topic/wind_direction") {
      if (!isWeatherFieldEnabled(extensions, form, "/topic/wind_direction", validation)) {
        return null;
      }
      return undefined;
    }

    if (field.path === "/topic/blackflow_group") {
      if (!isWeatherFieldEnabled(extensions, form, "/topic/blackflow_group", validation)) {
        return null;
      }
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

    if (field.path === "/topic/exploration/zone_id" && sourceRows) {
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

    if (field.path === "/topic/exploration/in_weather") {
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
              pruneInactiveWeatherOverrides(extensions, form);
              onFormChange();
            },
          }),
          el("span", { text: field.label })
        ),
        helpText ? el("span", { className: "field-help", text: helpText }) : null
      );
    }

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

    return undefined;
  },
};
