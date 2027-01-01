import { clear, el } from "./dom.js";

function formatLevelVariantName(levelId, index) {
  if (!index) return "原版地图";
  const lower = String(levelId || "").toLowerCase();
  const dlcMatch = /\/(dlc\d+)\//.exec(lower) || /_(dlc\d+)$/.exec(lower);
  if (dlcMatch) {
    return `${dlcMatch[1].toUpperCase()} 改版图`;
  }
  return `改版地图 ${index}`;
}

export function resolveEffectiveVariant(stage, topic) {
  if (!stage) return 0;
  const manual = topic?.variant != null && topic.variant !== "";
  if (manual) return Number(topic.variant);
  const grade = Number(topic?.exploration?.grade ?? 0);
  const rules = Array.isArray(stage.auto_variant_rules) ? stage.auto_variant_rules : [];
  let resolved = 0;
  for (const rule of rules) {
    if (grade >= Number(rule.min_grade)) {
      resolved = Number(rule.variant) || 0;
    }
  }
  return resolved;
}

function autoVariantLabel(stage) {
  const rules = stage.auto_variant_rules || [];
  return rules.length === 1 && rules[0].min_grade === 0 &&
    rules[0].variant === stage.level_variants.length - 1
    ? "自动选择最新地图"
    : "按难度自动";
}

export function resolveMapDisplay(stage, topic, validation) {
  if (!stage) return null;
  const levels = stage.level_variants || [];
  const manual = topic?.variant != null && topic.variant !== "";
  const summary = validation?.summary;
  let variant = resolveEffectiveVariant(stage, topic);
  let levelId = levels[variant] || "";
  if (summary?.stage?.id === stage.stage_id && summary.stage.level_id) {
    levelId = summary.stage.level_id;
    if (typeof summary.variant === "number") variant = summary.variant;
  }
  const kindLabel = formatLevelVariantName(levelId, variant);
  const modeLabel = manual ? "手动指定" : autoVariantLabel(stage);
  return `${kindLabel}（${modeLabel}）`;
}

function variantDisplayInfo(group, altVariant) {
  const sample = group.entries.find((e) => e.variant === altVariant);
  const requiredRelics = Array.isArray(sample?.required_relics)
    ? sample.required_relics
    : sample?.required_relic
      ? [sample.required_relic]
      : [];
  const customLabel = sample?.variant_label || null;
  if (altVariant === "unstable_constant") {
    return {
      label: sample?.name || "失恒常量",
      hint: "5 层结局 BOSS 变体地图，勾选即切换。",
      requiredRelics: [],
    };
  }
  if (requiredRelics.length > 0) {
    const names = requiredRelics.map((r) => r.name || r.id).join("、");
    if (altVariant === "afterglow") {
      return {
        label: `DLC1 异化（需携带「${names}」）`,
        hint: `原版中由结局藏品「${names}」触发替换。`,
        requiredRelics,
      };
    }
    const baseLabel = customLabel || `${sample?.name || group.name} · 藏品变体`;
    return {
      label: `${baseLabel}（需携带「${names}」）`,
      hint: `原版中由结局藏品「${names}」触发替换。`,
      requiredRelics,
    };
  }
  if (customLabel) {
    return {
      label: customLabel,
      hint: `切换为该关的「${customLabel}」版本（${sample?.stage_id || altVariant}）。`,
      requiredRelics: [],
    };
  }
  if (altVariant === "afterglow") {
    return {
      label: "DLC1 改版图",
      hint: "DLC1 扩展新增的改版地图，可按需搭配结局藏品控制探险者隐藏装置。",
      requiredRelics: [],
    };
  }
  const dlcWithLetter = /^(dlc\d+)_([a-z])$/i.exec(altVariant);
  if (dlcWithLetter) {
    return {
      label: `${dlcWithLetter[1].toUpperCase()} 变体 ${dlcWithLetter[2].toUpperCase()}`,
      hint: `同关卡下的 ${dlcWithLetter[1].toUpperCase()} 变体配置（${sample?.stage_id || altVariant}）。`,
      requiredRelics: [],
    };
  }
  const dlcOnly = /^(dlc\d+)$/i.exec(altVariant);
  if (dlcOnly) {
    return {
      label: `${dlcOnly[1].toUpperCase()} 改版`,
      hint: `同关卡下的 ${dlcOnly[1].toUpperCase()} 改版配置（${sample?.stage_id || altVariant}）。`,
      requiredRelics: [],
    };
  }
  const altLetter = /^alt_([a-z])$/i.exec(altVariant);
  if (altLetter) {
    return {
      label: `变体 ${altLetter[1].toUpperCase()}`,
      hint: `同关卡下的另一变体配置（${sample?.stage_id || altVariant}）。`,
      requiredRelics: [],
    };
  }
  if (
    sample?.is_hunting &&
    !group.entries.some(
      (e) => (e.variant || "original") === "original" && e.is_hunting
    )
  ) {
    return {
      label: "追猎",
      hint: `切换为该关的追猎版本（${sample.stage_id || altVariant}）。`,
      requiredRelics: [],
    };
  }
  const suffixMatch = /_([a-z])$/i.exec(altVariant);
  if (suffixMatch) {
    const letter = suffixMatch[1].toUpperCase();
    return {
      label: `版本 ${letter}`,
      hint: `同事件名下的另一阶段/难度配置（${sample?.stage_id || altVariant}）。`,
      requiredRelics: [],
    };
  }
  const title =
    sample?.name && sample.name !== group.name
      ? sample.name
      : "变体地图";
  return {
    label: title,
    hint: `同关卡组下的另一张变体地图（${sample?.stage_id || altVariant}）。`,
    requiredRelics: [],
  };
}

function groupStages(stages) {
  const map = new Map();
  for (const s of stages || []) {
    const key = s.group_id || s.name || s.stage_id;
    if (!map.has(key)) {
      map.set(key, {
        key,
        name: s.name || s.stage_id,
        code: s.code || "",
        entries: [],
      });
    }
    map.get(key).entries.push(s);
  }
  return Array.from(map.values());
}

function pickGroupDefaultEntry(group) {
  return (
    group.entries.find(
      (e) =>
        (e.difficulty || "normal") === "normal" &&
        (e.variant || "original") === "original"
    ) || group.entries[0]
  );
}

function findSelectedGroup(groups, selectedStageId) {
  if (!selectedStageId) return null;
  return groups.find((g) => g.entries.some((e) => e.stage_id === selectedStageId)) || null;
}

export function renderTopicSwitcher(container, { topics, currentTopicId, onChangeTopic }) {
  clear(container);
  if (!topics || topics.length === 0) return;
  const select = el(
    "select",
    {
      className: "compact-select",
      "aria-label": "选择集成战略主题",
      onChange: (e) => onChangeTopic(e.target.value),
    },
    topics.map((t) =>
      el("option", {
        value: t.id,
        selected: t.id === currentTopicId,
        text: t.name,
      })
    )
  );
  container.append(select);
}

function renderStageList(ui, ctx) {
  const { stages, filterText, selectedStageId, onSelectStage } = ctx;
  const groups = groupStages(stages);
  const query = (filterText || "").trim().toLowerCase();
  const filtered = groups.filter((g) => {
    if (!query) return true;
    const ids = g.entries.map((e) => e.stage_id).join(" ");
    const hay = `${g.name} ${g.code} ${ids}`.toLowerCase();
    return hay.includes(query);
  });

  const selectedEntry = (stages || []).find((s) => s.stage_id === selectedStageId);

  clear(ui.statusRow);
  ui.statusRow.append(
    el("span", {
      className: "muted",
      text: `共 ${filtered.length} / ${groups.length} 关`,
    }),
    selectedEntry
      ? el("span", {
          className: "badge badge-info",
          text: `已选：${selectedEntry.name || selectedStageId}`,
          title: selectedStageId,
        })
      : el("span", { className: "muted", text: "请选择一个关卡" })
  );

  clear(ui.listBox);
  if (filtered.length === 0) {
    ui.listBox.append(el("div", { className: "empty-note", text: "无匹配关卡" }));
    return;
  }

  for (const group of filtered.slice(0, 160)) {
    const isSelected = group.entries.some((e) => e.stage_id === selectedStageId);
    const hasEmergency = group.entries.some((e) => e.difficulty === "emergency");
    const altVariants = [
      ...new Set(
        group.entries
          .map((e) => e.variant)
          .filter((v) => v && v !== "original")
      ),
    ];
    const tags = [];
    if (group.code) tags.push(group.code);
    if (hasEmergency) tags.push("含紧急");
    for (const v of altVariants) {
      const sample = group.entries.find((e) => e.variant === v);
      if (v === "afterglow") tags.push("含 DLC1 改版");
      else if (v === "unstable_constant") tags.push("含失恒常量");
      else if (
        sample?.is_hunting &&
        !group.entries.some(
          (e) => (e.variant || "original") === "original" && e.is_hunting
        )
      ) {
        tags.push("含追猎");
      } else {
        tags.push("含变体");
      }
    }

    ui.listBox.append(
      el(
        "button",
        {
          type: "button",
          className: `pick-item${isSelected ? " is-selected" : ""}`,
          "aria-selected": isSelected ? "true" : "false",
          title: group.entries.map((e) => e.stage_id).join(", "),
          onClick: () => {
            if (isSelected) return;
            const target = pickGroupDefaultEntry(group);
            if (target) onSelectStage(target.stage_id);
          },
        },
        el("span", { className: "pick-item-title", text: group.name }),
        el("span", {
          className: "pick-item-meta",
          text: tags.length ? tags.join(" · ") : group.entries[0]?.stage_id || "",
        })
      )
    );
  }
}

function buildExclusiveGroupNumbers(boxCandidates) {
  const groupKeys = [];
  for (const cand of boxCandidates) {
    if (cand.exclusive_group != null && !groupKeys.includes(cand.exclusive_group)) {
      groupKeys.push(cand.exclusive_group);
    }
  }
  groupKeys.sort();
  return new Map(groupKeys.map((key, idx) => [key, idx + 1]));
}

export function formatEmergencyDiffLines(emergencyDiff) {
  if (!emergencyDiff || typeof emergencyDiff !== "object") return [];
  const lines = [];
  if (emergencyDiff.elite_desc) {
    lines.push({ label: "附加条件", text: emergencyDiff.elite_desc, strong: true });
  }
  if (Array.isArray(emergencyDiff.rune_notes) && emergencyDiff.rune_notes.length > 0) {
    lines.push({
      label: "紧急词条",
      text: emergencyDiff.rune_notes.join("；"),
    });
  }
  if (emergencyDiff.terrain_changed) {
    lines.push({ label: "地形", text: "与普通作战存在地块布局差异" });
  }
  if (
    Array.isArray(emergencyDiff.enemies_added) &&
    emergencyDiff.enemies_added.length > 0
  ) {
    const items = emergencyDiff.enemies_added
      .map((e) => (e.count > 1 ? `${e.name || e.id} ×${e.count}` : e.name || e.id))
      .join("、");
    lines.push({ label: "新增出怪", text: items });
  }
  if (
    Array.isArray(emergencyDiff.enemies_removed) &&
    emergencyDiff.enemies_removed.length > 0
  ) {
    const items = emergencyDiff.enemies_removed
      .map((e) => (e.count > 1 ? `${e.name || e.id} ×${e.count}` : e.name || e.id))
      .join("、");
    lines.push({ label: "移除出怪", text: items });
  }
  if (
    Array.isArray(emergencyDiff.enemies_changed) &&
    emergencyDiff.enemies_changed.length > 0
  ) {
    const items = emergencyDiff.enemies_changed
      .map((e) =>
        e.from_level !== e.to_level
          ? `${e.name || e.id}（Lv.${e.from_level ?? "?"}→${e.to_level ?? "?"}）`
          : `${e.name || e.id}（属性/条件调整）`
      )
      .join("、");
    lines.push({ label: "调整敌人", text: items });
  }
  if (
    Array.isArray(emergencyDiff.spawn_counts_changed) &&
    emergencyDiff.spawn_counts_changed.length > 0
  ) {
    const items = emergencyDiff.spawn_counts_changed
      .map((e) => `${e.name || e.id}（${e.from_count}→${e.to_count}）`)
      .join("、");
    lines.push({ label: "出怪数量变化", text: items });
  }
  if (
    Array.isArray(emergencyDiff.devices_added) &&
    emergencyDiff.devices_added.length > 0
  ) {
    const items = emergencyDiff.devices_added
      .map((d) => (d.count > 1 ? `${d.name} ×${d.count}` : d.name))
      .join("、");
    lines.push({ label: "新增装置", text: items });
  }
  if (
    Array.isArray(emergencyDiff.devices_removed) &&
    emergencyDiff.devices_removed.length > 0
  ) {
    const items = emergencyDiff.devices_removed
      .map((d) => (d.count > 1 ? `${d.name} ×${d.count}` : d.name))
      .join("、");
    lines.push({ label: "移除装置", text: items });
  }
  return lines;
}

export function renderEmergencyDiffBox(emergencyDiff) {
  const lines = formatEmergencyDiffLines(emergencyDiff);
  if (lines.length === 0) return null;
  return el(
    "div",
    { className: "emergency-diff-box", style: "margin-top:8px;" },
    el("div", {
      className: "emergency-diff-title",
      text: "紧急作战差异（对比普通作战）",
    }),
    ...lines.map((line) =>
      el(
        "div",
        { className: line.strong ? "emergency-diff-lead" : "emergency-diff-row" },
        el("span", { className: "emergency-diff-label", text: `${line.label}：` }),
        el("span", { text: line.text })
      )
    )
  );
}

function renderVariantDiffBox(variantDiff) {
  if (!variantDiff || typeof variantDiff !== "object") return null;
  const rows = [];
  if (variantDiff.terrain_changed) {
    rows.push(el("div", { text: "地形：与原版地图存在地块布局差异" }));
  }
  if (Array.isArray(variantDiff.enemies_added) && variantDiff.enemies_added.length > 0) {
    const names = variantDiff.enemies_added.map((e) => e.name || e.id).join("、");
    rows.push(el("div", { text: `新增敌人：${names}` }));
  }
  if (Array.isArray(variantDiff.enemies_removed) && variantDiff.enemies_removed.length > 0) {
    const names = variantDiff.enemies_removed.map((e) => e.name || e.id).join("、");
    rows.push(el("div", { text: `移除敌人：${names}` }));
  }
  if (Array.isArray(variantDiff.enemies_changed) && variantDiff.enemies_changed.length > 0) {
    const items = variantDiff.enemies_changed
      .map((e) =>
        e.from_level !== e.to_level
          ? `${e.name || e.id}（Lv.${e.from_level ?? "?"}→${e.to_level ?? "?"}）`
          : `${e.name || e.id}（属性/条件调整）`
      )
      .join("、");
    rows.push(el("div", { text: `调整敌人：${items}` }));
  }
  if (
    Array.isArray(variantDiff.spawn_counts_changed) &&
    variantDiff.spawn_counts_changed.length > 0
  ) {
    const items = variantDiff.spawn_counts_changed
      .map((e) => `${e.name || e.id}（${e.from_count}→${e.to_count}）`)
      .join("、");
    rows.push(el("div", { text: `出怪数量变化：${items}` }));
  }
  if (Array.isArray(variantDiff.devices_added) && variantDiff.devices_added.length > 0) {
    const items = variantDiff.devices_added
      .map((d) => (d.count > 1 ? `${d.name} ×${d.count}` : d.name))
      .join("、");
    rows.push(el("div", { text: `新增装置：${items}` }));
  }
  if (Array.isArray(variantDiff.devices_removed) && variantDiff.devices_removed.length > 0) {
    const items = variantDiff.devices_removed
      .map((d) => (d.count > 1 ? `${d.name} ×${d.count}` : d.name))
      .join("、");
    rows.push(el("div", { text: `移除装置：${items}` }));
  }
  if (Array.isArray(variantDiff.hidden_groups_added) && variantDiff.hidden_groups_added.length > 0) {
    rows.push(
      el("div", { text: `新增隐藏组：${variantDiff.hidden_groups_added.join("、")}` })
    );
  }
  if (
    Array.isArray(variantDiff.hidden_groups_removed) &&
    variantDiff.hidden_groups_removed.length > 0
  ) {
    rows.push(
      el("div", { text: `移除隐藏组：${variantDiff.hidden_groups_removed.join("、")}` })
    );
  }
  if (rows.length === 0) return null;
  return el(
    "div",
    { className: "info-note", style: "margin-top:8px;" },
    el("div", { style: "font-weight:600;margin-bottom:4px;", text: "较原版地图变化" }),
    ...rows
  );
}

export function boxTileChoice(candidates, isSelected) {
  const index = candidates.findIndex(isSelected);
  const current = candidates[index];
  const next = candidates[index + 1];
  // 切换到最后一种后，再次点击当前宝箱即可取消选择。
  return { current, next };
}

function renderMiniMap(
  mapPreview,
  boxCandidates,
  groupNumbers,
  isBoxSelected,
  toggleBox,
  highlightPositions = null
) {
  if (!mapPreview || !Array.isArray(mapPreview.grid) || mapPreview.rows <= 0) {
    return null;
  }
  const { rows, cols, grid } = mapPreview;
  const candByPos = new Map();
  for (const cand of boxCandidates || []) {
    const posKey = `${cand.row},${cand.col}`;
    if (!candByPos.has(posKey)) candByPos.set(posKey, []);
    candByPos.get(posKey).push(cand);
  }
  const hasSpawnHighlights = Boolean(highlightPositions && highlightPositions.size > 0);
  const hasHoleTiles = grid.some((line) => String(line || "").includes("H"));

  const mapGrid = el("div", {
    className: "mini-map-grid",
    style: `grid-template-columns: repeat(${cols}, 24px);`,
    "aria-label": "地图位置预览",
  });

  // mapData.map 按屏幕从上到下存储（grid[0] 为顶行），逻辑坐标 row=0 在底行
  for (let displayRow = 0; displayRow < rows; displayRow++) {
    const logicalRow = rows - 1 - displayRow;
    const line = grid[displayRow] || "";
    for (let c = 0; c < cols; c++) {
      const code = line[c] || "X";
      const posKey = `${logicalRow},${c}`;
      const isSpawn = Boolean(hasSpawnHighlights && highlightPositions.has(posKey));
      const cands = candByPos.get(posKey);
      if (cands && cands.length > 0) {
        const { current, next } = boxTileChoice(cands, isBoxSelected);
        const primary = current || next;
        const selected = Boolean(current);
        const action = next ? "点击选择" + (next.type_name || next.type) : "点击取消";
        const groupNo =
          primary.exclusive_group != null
            ? groupNumbers.get(primary.exclusive_group)
            : null;
        const label = groupNo != null ? String(groupNo) : "箱";
        mapGrid.append(
          el("button", {
            type: "button",
            className: `map-tile map-tile-${code} is-box${selected ? " is-box-selected" : ""}${isSpawn ? " is-spawn-highlight" : ""}`,
            title: `${primary.type_name || primary.type} (${logicalRow}, ${c})${groupNo != null ? ` · 互斥组 ${groupNo}` : ""} — ${action}`,
            text: label,
            onClick: () => toggleBox(next || current),
          })
        );
      } else {
        const tileText = code === "S" ? "红" : code === "E" ? "蓝" : isSpawn ? "出" : "";
        mapGrid.append(
          el("span", {
            className: `map-tile map-tile-${code}${isSpawn ? " is-spawn-highlight" : ""}`,
            title: `(${logicalRow}, ${c})${isSpawn ? " · 已选随机出怪点" : ""}`,
            text: tileText,
          })
        );
      }
    }
  }

  const legend = el(
    "div",
    { className: "map-legend" },
    el(
      "span",
      { className: "map-legend-item" },
      el("span", { className: "map-legend-swatch map-tile-S" }),
      "红门"
    ),
    el(
      "span",
      { className: "map-legend-item" },
      el("span", { className: "map-legend-swatch map-tile-E" }),
      "蓝门"
    ),
    el(
      "span",
      { className: "map-legend-item" },
      el("span", { className: "map-legend-swatch map-tile-R" }),
      "地面"
    ),
    el(
      "span",
      { className: "map-legend-item" },
      el("span", { className: "map-legend-swatch map-tile-W" }),
      "高台"
    ),
    ...(hasHoleTiles
      ? [
          el(
            "span",
            { className: "map-legend-item" },
            el("span", { className: "map-legend-swatch map-tile-H" }),
            "地穴"
          ),
        ]
      : []),
    ...(boxCandidates && boxCandidates.length > 0
      ? [
          el(
            "span",
            { className: "map-legend-item" },
            el("span", { className: "map-legend-swatch is-box" }),
            "可选宝箱（点击依次切换类型，再次点击最后一种可取消）"
          ),
          el(
            "span",
            { className: "map-legend-item" },
            el("span", { className: "map-legend-swatch is-box is-box-selected" }),
            "已选宝箱"
          ),
        ]
      : []),
    ...(hasSpawnHighlights
      ? [
          el(
            "span",
            { className: "map-legend-item" },
            el("span", { className: "map-legend-swatch map-tile-S is-spawn-highlight" }),
            "已选随机出怪点"
          ),
        ]
      : [])
  );

  return el("div", { className: "mini-map-wrap" }, mapGrid, legend);
}

function renderStageDetails(ui, ctx) {
  clear(ui.detailBox);
  const {
    topicDescriptor,
    stages,
    relicsCatalog,
    selectedStageId,
    stageDetail,
    stageLoading,
    validation,
    form,
    onSelectStage,
    onVariant,
    onAddRelicById,
    onSelectExclusiveRelic,
    onFormChange,
  } = ctx;
  if (!selectedStageId) return;

  const groups = groupStages(stages);
  const group = findSelectedGroup(groups, selectedStageId);
  const currentEntry = (stages || []).find((s) => s.stage_id === selectedStageId);

  // 模式勾选栏（紧急 / Afterglow / 变体 / 追猎）
  const modeChecks = [];
  const bindingNotices = [];
  if (group && currentEntry) {
    const curDiff = currentEntry.difficulty || "normal";
    const curVariant = currentEntry.variant || "original";

    const hasEmergency = group.entries.some((e) => e.difficulty === "emergency");
    const hasNormal = group.entries.some((e) => (e.difficulty || "normal") === "normal");
    if (hasEmergency && hasNormal) {
      modeChecks.push(
        el(
          "label",
          { className: "check-row" },
          el("input", {
            type: "checkbox",
            checked: curDiff === "emergency",
            onChange: (e) => {
              const targetDiff = e.target.checked ? "emergency" : "normal";
              const match =
                group.entries.find(
                  (row) =>
                    (row.difficulty || "normal") === targetDiff &&
                    (row.variant || "original") === curVariant
                ) ||
                group.entries.find((row) => (row.difficulty || "normal") === targetDiff);
              if (match && match.stage_id !== selectedStageId) {
                onSelectStage(match.stage_id);
              }
            },
          }),
          el("span", { text: "紧急作战" })
        )
      );
    }

    const altVariants = [
      ...new Set(
        group.entries
          .map((e) => e.variant)
          .filter((v) => v && v !== "original")
      ),
    ];
    for (const altVariant of altVariants) {
      const info = variantDisplayInfo(group, altVariant);
      modeChecks.push(
        el(
          "label",
          { className: "check-row", title: info.hint },
          el("input", {
            type: "checkbox",
            checked: curVariant === altVariant,
            onChange: (e) => {
              const targetVariant = e.target.checked ? altVariant : "original";
              const match =
                group.entries.find(
                  (row) =>
                    (row.variant || "original") === targetVariant &&
                    (row.difficulty || "normal") === curDiff
                ) ||
                group.entries.find((row) => (row.variant || "original") === targetVariant);
              if (match && match.stage_id !== selectedStageId) {
                onSelectStage(match.stage_id);
              }
            },
          }),
          el("span", { text: info.label })
        )
      );

      if (info.requiredRelics && info.requiredRelics.length > 0) {
        const missing = info.requiredRelics.filter(
          (req) =>
            !form.relics.some((r) => r.id === req.id || r.id === (req.name || req.id))
        );
        const allNames = info.requiredRelics.map((r) => r.name || r.id).join("、");
        if (curVariant === altVariant && missing.length > 0) {
          const missingNames = missing.map((r) => r.name || r.id).join("、");
          bindingNotices.push(
            el(
              "div",
              {
                className: "diag-item is-warn row-inline",
                style: "justify-content:space-between;margin-top:8px;",
              },
              el("span", {
                text: `已选「${info.label}」，但尚未携带「${missingNames}」，请同时携带「${allNames}」以匹配原版加强条件。`,
              }),
              el("button", {
                type: "button",
                className: "btn btn-sm btn-secondary",
                text: `+ 一键添加「${missingNames}」`,
                onClick: () => {
                  if (onAddRelicById) {
                    for (const req of missing) onAddRelicById(req.id);
                  }
                },
              })
            )
          );
        } else if (curVariant !== altVariant && missing.length === 0) {
          const match =
            group.entries.find(
              (row) =>
                (row.variant || "original") === altVariant &&
                (row.difficulty || "normal") === curDiff
            ) ||
            group.entries.find((row) => (row.variant || "original") === altVariant);
          bindingNotices.push(
            el(
              "div",
              {
                className: "info-note row-inline",
                style: "justify-content:space-between;margin-top:8px;",
              },
              el("span", {
                text: `你已同时携带「${allNames}」，原版将进入加强变体地图。`,
              }),
              match
                ? el("button", {
                    type: "button",
                    className: "btn btn-sm btn-ghost",
                    text: "切换到加强态预览",
                    onClick: () => onSelectStage(match.stage_id),
                  })
                : null
            )
          );
        }
      }
    }
  }

  const exclusiveGroups = Array.isArray(stageDetail?.hints?.exclusive_relic_groups)
    ? stageDetail.hints.exclusive_relic_groups
    : [];
  const explorerRelics = stageDetail?.hints?.explorer_relics || [];
  const normalizedExclusiveGroups =
    exclusiveGroups.length > 0
      ? exclusiveGroups
      : explorerRelics.length > 0
        ? [
            {
              id: "explorer_relics",
              title: "探险者结局藏品",
              note: "该 DLC1 改版图包含探险者隐藏装置，默认不开启；以下结局藏品可三选一切换（不强制携带即可开战）：",
              options: explorerRelics,
            },
          ]
        : [];
  for (const group of normalizedExclusiveGroups) {
    const groupOptions = Array.isArray(group?.options) ? group.options : [];
    if (groupOptions.length === 0) continue;
    const heldSet = new Set(form.relics.map((r) => r.id));
    const exclusiveTokens = groupOptions.flatMap((r) => [r.id, r.name].filter(Boolean));
    const anyHeld = groupOptions.some((r) => heldSet.has(r.id) || heldSet.has(r.name));
    const selectExclusive = (targetId) => {
      if (onSelectExclusiveRelic) {
        onSelectExclusiveRelic(targetId, exclusiveTokens);
      } else if (targetId && onAddRelicById) {
        onAddRelicById(targetId);
      }
    };
    const rows = groupOptions.map((relic) => {
      const held = heldSet.has(relic.id) || heldSet.has(relic.name);
      return el(
        "div",
        {
          className: "row-inline",
          style: "justify-content:space-between;align-items:flex-start;gap:8px;margin-top:6px;",
        },
        el(
          "div",
          { style: "flex:1;min-width:0;" },
          el("strong", { text: `「${relic.name}」` }),
          el("span", { text: `：${relic.effect}` }),
          relic.usage
            ? el("div", {
                className: "field-hint",
                style: "margin-top:2px;",
                text: `原版效果：${relic.usage}`,
              })
            : null
        ),
        held
          ? el("button", {
              type: "button",
              className: "btn btn-sm btn-primary",
              text: "已携带 · 取消",
              onClick: () => selectExclusive(null),
            })
          : el("button", {
              type: "button",
              className: "btn btn-sm btn-secondary",
              text: anyHeld ? `切换为「${relic.name}」` : `选择「${relic.name}」`,
              onClick: () => selectExclusive(relic.id),
            })
      );
    });
    bindingNotices.push(
      el(
        "div",
        {
          className: "info-note",
          style: "margin-top:8px;",
        },
        group.title
          ? el("div", { style: "font-weight:600;", text: group.title })
          : null,
        group.note ? el("div", { text: group.note }) : null,
        ...rows
      )
    );
  }

  const endingHints = stageDetail?.hints?.ending_relic_hints;
  if (
    endingHints &&
    ((endingHints.recommended && endingHints.recommended.length > 0) ||
      (endingHints.optional && endingHints.optional.length > 0))
  ) {
    const heldSet = new Set(form.relics.map((r) => r.id));
    const renderHintRows = (items) =>
      (items || []).map((relic) => {
        const held = heldSet.has(relic.id);
        return el(
          "div",
          {
            className: "row-inline",
            style: "justify-content:space-between;margin-top:6px;gap:8px;",
          },
          el("span", {
            text: `「${relic.name}」：${relic.reason || relic.usage || ""}`,
            title: relic.usage || "",
          }),
          held
            ? el("span", { className: "badge badge-ok", text: "已携带" })
            : el("button", {
                type: "button",
                className: "btn btn-sm btn-secondary",
                text: `+ 添加「${relic.name}」`,
                onClick: () => {
                  if (onAddRelicById) onAddRelicById(relic.id);
                },
              })
        );
      });
    const sections = [];
    if (endingHints.recommended && endingHints.recommended.length > 0) {
      sections.push(
        el("div", {
          style: "font-weight:600;",
          text: "原版结局必经藏品（建议携带以还原实战条件，不强制拦截）：",
        }),
        ...renderHintRows(endingHints.recommended)
      );
    }
    if (endingHints.optional && endingHints.optional.length > 0) {
      sections.push(
        el("div", {
          style: sections.length > 0 ? "font-weight:600;margin-top:10px;" : "font-weight:600;",
          text: "可选关联藏品（机制削弱 / 主动加难）：",
        }),
        ...renderHintRows(endingHints.optional)
      );
    }
    bindingNotices.push(
      el(
        "div",
        {
          className: "info-note",
          style: "margin-top:8px;",
        },
        ...sections
      )
    );
  }

  if (stageDetail?.hints?.has_hunting_variant) {
    modeChecks.push(
      el(
        "label",
        { className: "check-row", dataset: { specPath: "/topic/is_hunting" } },
        el("input", {
          type: "checkbox",
          checked: Boolean(form.topic.is_hunting),
          onChange: (e) => {
            form.topic.is_hunting = e.target.checked;
            onFormChange();
          },
        }),
        el("span", { text: "追猎" })
      )
    );
  }

  if (topicDescriptor?.ui?.supports_level_variants && currentEntry?.level_variants?.length > 1) {
    const currentVariant = form.topic?.variant == null ? "auto" : String(form.topic.variant);
    const activeMapText = resolveMapDisplay(currentEntry, form.topic, validation);
    modeChecks.push(
      el(
        "label",
        { className: "row-inline", style: "gap:8px;", dataset: { specPath: "/topic/variant" } },
        el("span", { className: "muted", text: "地图版本" }),
        el(
          "select",
          {
            className: "compact-select",
            onChange: (e) => {
              if (onVariant) {
                onVariant(e.target.value === "auto" ? null : Number(e.target.value));
              }
            },
          },
          [
            ["auto", autoVariantLabel(currentEntry), "按当前主题的规则自动选择地图"],
            ...currentEntry.level_variants.map((level, i) => [
              String(i),
              formatLevelVariantName(level, i),
              level,
            ]),
          ].map(([val, text, title]) =>
            el("option", { value: val, text, title, selected: val === currentVariant })
          )
        ),
        activeMapText
          ? el("span", {
              className: "muted",
              style: "font-size:12px;",
              dataset: { activeMapHint: "1" },
              text: `当前生效：${activeMapText}`,
            })
          : null
      )
    );
  }

  const emergencyDiffBox = renderEmergencyDiffBox(stageDetail?.emergency_diff);
  if (emergencyDiffBox) {
    bindingNotices.unshift(emergencyDiffBox);
  }

  if (modeChecks.length > 0 || bindingNotices.length > 0) {
    ui.detailBox.append(
      el(
        "div",
        { className: "sub-card" },
        el("div", { className: "sub-card-title", text: "本关模式" }),
        el("div", { className: "row-inline", style: "gap:16px;" }, ...modeChecks),
        ...bindingNotices
      )
    );
  }

  if (stageLoading) {
    ui.detailBox.append(
      el("div", {
        className: "sub-card muted",
        text: "正在加载单关详情（地图宝箱与随机特殊敌人）…",
      })
    );
    return;
  }
  if (!stageDetail) return;

  const boxCandidates = stageDetail.box_candidates || [];
  const specialEvents = (stageDetail.events || []).filter((ev) => Boolean(ev.special));
  const randomSpawnGroups = stageDetail.random_spawn_groups || [];
  const randomSpawnMap = form.randomSpawns && typeof form.randomSpawns === "object"
    ? form.randomSpawns
    : {};
  const selectedSpawnPositions = new Set();
  for (const slot of randomSpawnGroups) {
    const chosenId = randomSpawnMap[slot.id];
    if (!chosenId) continue;
    const opt = (slot.options || []).find((row) => row.id === chosenId);
    for (const pos of opt?.positions || []) {
      selectedSpawnPositions.add(`${pos.row},${pos.col}`);
    }
  }

  const hasInteractiveOptions =
    boxCandidates.length > 0 || specialEvents.length > 0 || randomSpawnGroups.length > 0;
  const variantDiffBox = renderVariantDiffBox(stageDetail.variant_diff);

  if (!hasInteractiveOptions) {
    const previewCard = el(
      "div",
      { className: "sub-card" },
      el("div", { className: "sub-card-title", text: "地图预览" })
    );
    const plainMap = renderMiniMap(
      stageDetail.map_preview,
      [],
      new Map(),
      () => false,
      () => {},
      null
    );
    if (plainMap) {
      previewCard.append(plainMap);
    }
    if (variantDiffBox) {
      previewCard.append(variantDiffBox);
    }
    previewCard.append(
      el("div", {
        className: "muted",
        style: plainMap || variantDiffBox ? "margin-top:8px;" : "",
        text: "本关无可选地图宝箱、随机特殊敌人或随机出怪槽位。",
      })
    );
    ui.detailBox.append(previewCard);
    return;
  }

  const card = el(
    "div",
    { className: "sub-card" },
    el("div", { className: "sub-card-title", text: "地图宝箱、特殊敌人与随机出怪" })
  );
  if (variantDiffBox) {
    card.append(variantDiffBox);
  }

  if (boxCandidates.length > 0) {
    const isBoxSelected = (cand) =>
      form.boxLayout.some(
        (b) => b.type === cand.type && Number(b.row) === cand.row && Number(b.col) === cand.col
      );

    const toggleBox = (cand) => {
      if (isBoxSelected(cand)) {
        form.boxLayout = form.boxLayout.filter(
          (b) =>
            !(b.type === cand.type && Number(b.row) === cand.row && Number(b.col) === cand.col)
        );
      } else {
        const groupMap = new Map(
          boxCandidates.map((c) => [`${c.type}:${c.row}:${c.col}`, c.exclusive_group ?? null])
        );
        const targetGroup = cand.exclusive_group ?? null;
        form.boxLayout = form.boxLayout.filter((b) => {
          if (Number(b.row) === cand.row && Number(b.col) === cand.col) return false;
          if (targetGroup !== null) {
            const existingGroup = groupMap.get(`${b.type}:${b.row}:${b.col}`) ?? null;
            if (existingGroup === targetGroup) return false;
          }
          return true;
        });
        form.boxLayout.push({ type: cand.type, row: cand.row, col: cand.col });
      }
      onFormChange();
    };

    const boxHeader = el(
      "div",
      { className: "row-inline", style: "justify-content:space-between;margin-top:4px;" },
      el("span", {
        className: "muted",
        text: `地图宝箱（已选 ${form.boxLayout.length} / ${boxCandidates.length}，同格或同互斥组自动替换）`,
      }),
      form.boxLayout.length > 0
        ? el("button", {
            type: "button",
            className: "btn btn-sm btn-ghost",
            text: "清空宝箱",
            onClick: () => {
              form.boxLayout = [];
              onFormChange();
            },
          })
        : null
    );

    const groupNumbers = buildExclusiveGroupNumbers(boxCandidates);
    const miniMap = renderMiniMap(
      stageDetail.map_preview,
      boxCandidates,
      groupNumbers,
      isBoxSelected,
      toggleBox,
      selectedSpawnPositions
    );

    // 按互斥组规整分行展示
    const groupedBoxes = new Map();
    const freeBoxes = [];
    for (const cand of boxCandidates) {
      if (cand.exclusive_group != null) {
        if (!groupedBoxes.has(cand.exclusive_group)) {
          groupedBoxes.set(cand.exclusive_group, []);
        }
        groupedBoxes.get(cand.exclusive_group).push(cand);
      } else {
        freeBoxes.push(cand);
      }
    }

    const sortBoxes = (rows) =>
      [...rows].sort(
        (a, b) =>
          (a.type_name || a.type).localeCompare(b.type_name || b.type, "zh-CN") ||
          a.row - b.row ||
          a.col - b.col
      );

    const renderBoxRow = (title, rows) =>
      el(
        "div",
        { className: "box-group-row" },
        el("div", { className: "box-group-label", text: title }),
        el(
          "div",
          { className: "chip-list", style: "margin-top:4px;" },
          sortBoxes(rows).map((cand) =>
            el(
              "label",
              { className: "chip check-row" },
              el("input", {
                type: "checkbox",
                checked: isBoxSelected(cand),
                onChange: () => toggleBox(cand),
              }),
              el("span", {
                text: `${cand.type_name || cand.type} (${cand.row}, ${cand.col})`,
              })
            )
          )
        )
      );

    const boxGroupsWrap = el("div", { className: "form-stack", style: "margin-top:8px;" });
    for (const [groupKey, groupNo] of groupNumbers.entries()) {
      boxGroupsWrap.append(
        renderBoxRow(`互斥组 ${groupNo}（至多选 1 个）`, groupedBoxes.get(groupKey) || [])
      );
    }
    if (freeBoxes.length > 0) {
      boxGroupsWrap.append(renderBoxRow("可自由多选", freeBoxes));
    }

    card.append(
      el("div", { dataset: { specPath: "/box_layout" } }, boxHeader, miniMap, boxGroupsWrap)
    );
  }

  if (boxCandidates.length === 0 && stageDetail.map_preview) {
    const topMiniMap = renderMiniMap(
      stageDetail.map_preview,
      [],
      new Map(),
      () => false,
      () => {},
      selectedSpawnPositions
    );
    if (topMiniMap) {
      card.append(el("div", { style: "margin-top:4px;" }, topMiniMap));
    }
  }

  if (specialEvents.length > 0) {
    const allIds = specialEvents.map((ev) => ev.id);
    const evHeader = el(
      "div",
      { className: "row-inline", style: "justify-content:space-between;margin-top:12px;" },
      el("span", {
        className: "muted",
        text: `随机特殊敌人事件（已选 ${form.specialEnemies.length} / ${specialEvents.length}）`,
      }),
      el(
        "div",
        { className: "row-inline" },
        el("button", {
          type: "button",
          className: "btn btn-sm btn-ghost",
          text: "全选",
          onClick: () => {
            form.specialEnemies = [...new Set(allIds)];
            onFormChange();
          },
        }),
        el("button", {
          type: "button",
          className: "btn btn-sm btn-ghost",
          text: "清空",
          onClick: () => {
            form.specialEnemies = [];
            onFormChange();
          },
        })
      )
    );

    const checks = el(
      "div",
      { className: "chip-list" },
      specialEvents.map((ev) => {
        const eventId = ev.id;
        const label = ev.enemy_name || ev.enemy_id || eventId;
        const active = form.specialEnemies.includes(eventId);
        return el(
          "label",
          { className: "chip check-row", title: `事件编号：${eventId}` },
          el("input", {
            type: "checkbox",
            checked: active,
            onChange: (e) => {
              if (e.target.checked) {
                if (!form.specialEnemies.includes(eventId)) {
                  form.specialEnemies.push(eventId);
                }
              } else {
                form.specialEnemies = form.specialEnemies.filter((k) => k !== eventId);
              }
              onFormChange();
            },
          }),
          el("span", { text: label })
        );
      })
    );

    card.append(
      el("div", { dataset: { specPath: "/special_enemies" } }, evHeader, checks)
    );
  }

  if (randomSpawnGroups.length > 0) {
    const selectedCount = randomSpawnGroups.filter((s) => Boolean(randomSpawnMap[s.id])).length;
    const isDuelStage =
      currentEntry?.category === "duel" || stageDetail?.stage?.category === "duel";

    const byWave = new Map();
    for (const slot of randomSpawnGroups) {
      const waveIdx = Number.isInteger(slot.wave) ? slot.wave : 0;
      if (!byWave.has(waveIdx)) byWave.set(waveIdx, []);
      byWave.get(waveIdx).push(slot);
    }

    const waveBlocks = [];
    for (const [waveIdx, rawWaveSlots] of byWave.entries()) {
      const waveSlots = isDuelStage
        ? [...rawWaveSlots].sort((a, b) => {
            const colA = a.positions?.[0]?.col ?? 999;
            const colB = b.positions?.[0]?.col ?? 999;
            return colA - colB;
          })
        : rawWaveSlots;

      const duelWaveTitles = [
        `第 1 轮 · 首次进关（${waveSlots.length} 组）`,
        `第 2 轮 · 第 1 次刷新后（${waveSlots.length} 组）`,
        `第 3 轮 · 第 2 次刷新后（${waveSlots.length} 组，仅拥有额外刷新次数时出现）`,
      ];
      const waveHeading = isDuelStage
        ? duelWaveTitles[waveIdx] || `第 ${waveIdx + 1} 轮（${waveSlots.length} 组）`
        : byWave.size > 1
          ? `第 ${waveIdx + 1} 波`
          : null;

      const duelPosNames = waveSlots.length === 3 ? ["左位", "中位", "右位"] : null;
      const gridStyle = isDuelStage
        ? "margin-top:6px;grid-template-columns:repeat(3,minmax(0,1fr));"
        : "margin-top:6px;";

      const grid = el(
        "div",
        { className: "form-grid random-spawn-grid", style: gridStyle },
        waveSlots.map((slot, idx) => {
          const currentOption = randomSpawnMap[slot.id] || "";
          let displayLabel = slot.label;
          if (isDuelStage) {
            const posTag = duelPosNames ? duelPosNames[idx] : `第 ${idx + 1} 组`;
            const coords = (slot.positions || [])
              .map((p) => `(${p.row},${p.col})`)
              .join("/");
            displayLabel = coords ? `${posTag} ${coords}` : posTag;
          }
          return el(
            "label",
            { className: "field", title: `${slot.label}（原始组：${slot.id}）` },
            el("span", { text: displayLabel }),
            el(
              "select",
              {
                onChange: (e) => {
                  if (!form.randomSpawns || typeof form.randomSpawns !== "object") {
                    form.randomSpawns = {};
                  }
                  const val = e.target.value;
                  if (!val) {
                    delete form.randomSpawns[slot.id];
                  } else {
                    form.randomSpawns[slot.id] = val;
                  }
                  onFormChange();
                },
              },
              [
                el("option", {
                  value: "",
                  selected: !currentOption,
                  text: "默认（按种子随机）",
                }),
                ...(slot.options || []).map((opt) =>
                  el("option", {
                    value: opt.id,
                    selected: currentOption === opt.id,
                    text: opt.label,
                  })
                ),
              ]
            )
          );
        })
      );

      waveBlocks.push(
        el(
          "div",
          {
            style:
              waveBlocks.length > 0
                ? "margin-top:10px;padding-top:8px;border-top:1px dashed var(--border,#d8dee9);"
                : "margin-top:8px;",
          },
          waveHeading
            ? el("div", {
                className: "field-hint",
                style: "font-weight:600;margin-bottom:2px;",
                text: waveHeading,
              })
            : null,
          grid
        )
      );
    }

    const spawnGrid = el("div", {}, ...waveBlocks);

    const resetBtn =
      selectedCount > 0
        ? el("button", {
            type: "button",
            className: "btn btn-sm btn-ghost",
            text: "全部恢复随机",
            onClick: () => {
              form.randomSpawns = {};
              onFormChange();
            },
          })
        : null;

    const detailsWrap = el(
      "details",
      {
        open: selectedCount > 0,
        style: "margin-top:10px;",
        dataset: { specPath: "/random_spawns" },
      },
      el("summary", {
        style: "cursor:pointer;font-weight:600;",
        text: `随机出怪选择（可选 · 已指定 ${selectedCount} / ${randomSpawnGroups.length} 组）`,
      }),
      el(
        "div",
        { style: "margin-top:8px;" },
        resetBtn
          ? el("div", { className: "row-inline", style: "justify-content:flex-end;" }, resetBtn)
          : null,
        spawnGrid
      )
    );
    card.append(detailsWrap);
  }

  ui.detailBox.append(card);
}

export function renderStagePicker(container, ctx) {
  let ui = container._stageUi;
  if (!ui) {
    let composing = false;
    const searchInput = el("input", {
      type: "search",
      placeholder: "搜索关卡名称或编号，如 猎犬病原 / ro6_n_1_2",
      "aria-label": "搜索关卡",
      dataset: { specPath: "/stage" },
    });
    const statusRow = el("div", {
      className: "row-inline",
      style: "margin-bottom:6px;justify-content:space-between;",
    });
    const listBox = el("div", {
      className: "pick-list",
      role: "listbox",
      "aria-label": "关卡列表",
    });
    const detailBox = el("div");

    ui = { searchInput, statusRow, listBox, detailBox, latestCtx: ctx };
    container._stageUi = ui;

    const applyFilter = () => {
      ui.latestCtx.onFilterChange(searchInput.value);
      renderStageList(ui, { ...ui.latestCtx, filterText: searchInput.value });
    };
    searchInput.addEventListener("compositionstart", () => {
      composing = true;
    });
    searchInput.addEventListener("compositionend", () => {
      composing = false;
      applyFilter();
    });
    searchInput.addEventListener("blur", () => {
      composing = false;
    });
    searchInput.addEventListener("input", () => {
      if (!composing) applyFilter();
    });

    clear(container);
    container.append(
      el("div", { className: "search-row" }, searchInput),
      statusRow,
      listBox,
      detailBox
    );
  }

  ui.latestCtx = ctx;
  if (document.activeElement !== ui.searchInput && ui.searchInput.value !== (ctx.filterText || "")) {
    ui.searchInput.value = ctx.filterText || "";
  }
  renderStageList(ui, ctx);
  renderStageDetails(ui, ctx);
}
