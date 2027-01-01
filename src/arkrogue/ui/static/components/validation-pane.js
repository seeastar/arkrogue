import { clear, el } from "./dom.js";
import { formatSessionState } from "./session-bar.js";
import { isValidSeedValue } from "../state.js";
import { resolveMapDisplay } from "./stage-picker.js";

function formatSpecPathLabel(path, topicDescriptor = null) {
  if (!path || typeof path !== "string") return "";
  const flagDefs = Array.isArray(topicDescriptor?.ui?.operator_flags)
    ? topicDescriptor.ui.operator_flags
    : [];
  for (const flag of flagDefs) {
    if (typeof flag.target !== "string") continue;
    const flagPath = flag.target.startsWith("root:")
      ? "/" + flag.target.slice(5)
      : flag.target.startsWith("topic:")
        ? "/topic/" + flag.target.slice(6)
        : null;
    if (flagPath && (path === flagPath || path.startsWith(flagPath + "/"))) {
      return "干员与练度";
    }
  }
  if (
    path.startsWith("/stage") ||
    path.startsWith("/box_layout") ||
    path.startsWith("/special_enemies") ||
    path.startsWith("/random_spawns") ||
    path === "/topic/is_hunting" ||
    path === "/topic/variant"
  ) {
    return "主题与关卡";
  }
  if (path.startsWith("/operators") || path.startsWith("/defaults")) {
    return "干员与练度";
  }
  if (path.startsWith("/squad") || path.startsWith("/relics")) {
    return "分队与藏品";
  }
  const fields = Array.isArray(topicDescriptor?.fields) ? topicDescriptor.fields : [];
  let bestField = null;
  for (const field of fields) {
    if (!field?.path || !field?.group) continue;
    if (path === field.path || path.startsWith(field.path + "/")) {
      if (!bestField || field.path.length > bestField.path.length) {
        bestField = field;
      }
    }
  }
  if (bestField) {
    return `高级配置 · ${bestField.group}`;
  }
  if (path.startsWith("/topic/exploration") || path.startsWith("/topic")) {
    return "高级配置 · 探索";
  }
  if (path.startsWith("/entry") || path === "/seed") return "高级配置 · 入场状态";
  return path;
}

function formatVariantBadge(variant) {
  if (!variant || variant === "original") return "";
  if (variant === "afterglow") return "DLC1 改版";
  if (variant === "unstable_constant") return "失恒常量";
  const dlcLetter = /^(dlc\d+)_([a-z])$/i.exec(variant);
  if (dlcLetter) return `${dlcLetter[1].toUpperCase()} 变体 ${dlcLetter[2].toUpperCase()}`;
  const dlcOnly = /^(dlc\d+)$/i.exec(variant);
  if (dlcOnly) return `${dlcOnly[1].toUpperCase()} 改版`;
  const altLetter = /^alt_([a-z])$/i.exec(variant);
  if (altLetter) return `变体 ${altLetter[1].toUpperCase()}`;
  return "变体";
}

function renderDiagnosticItems(items, cls, prefix, onJumpToPath, topicDescriptor) {
  return (items || []).map((item) => {
    const text = typeof item === "string" ? item : item.message || JSON.stringify(item);
    const path = typeof item === "object" && item.path ? item.path : null;
    const pathLabel = formatSpecPathLabel(path, topicDescriptor);
    if (path && onJumpToPath) {
      return el(
        "button",
        {
          type: "button",
          className: `diag-item ${cls} is-clickable`,
          title: `点击定位到「${pathLabel}」（${path}）`,
          onClick: () => onJumpToPath(path, text),
        },
        el("div", { text: `${prefix} ${text}` }),
        el(
          "div",
          { className: "diag-item-foot" },
          el("span", { className: "diag-path", text: pathLabel }),
          el("span", { className: "diag-jump-hint", text: "定位 →" })
        )
      );
    }
    return el(
      "div",
      { className: `diag-item ${cls}` },
      el("div", { text: `${prefix} ${text}` }),
      path ? el("div", { className: "diag-path", text: pathLabel, title: path }) : null
    );
  });
}

function buildLaunchCard(ctx) {
  const {
    validation,
    validating,
    strictMode,
    activePid,
    sessionState,
    startingBattle,
    pendingSessionNo,
    onToggleStrict,
    onStartBattle,
    onOpenJsonDialog,
    onExportJson,
    onTriggerImport,
    onOpenPresetsDialog,
  } = ctx;

  const isReady = activePid && sessionState?.state_name === "EnvironmentReady";
  const isRunning = activePid && sessionState?.state_name === "Running";
  const isWaitingStart =
    startingBattle ||
    (pendingSessionNo != null && sessionState?.state_name !== "Running");
  const canStart =
    Boolean(isReady) &&
    !isWaitingStart &&
    !validating &&
    Boolean(validation && !validation.rejected);

  let startLabel = "开始战斗";
  if (!activePid) {
    startLabel = "请先在顶部启动常驻窗口";
  } else if (isWaitingStart) {
    startLabel = "正在准备本场资源并开战…";
  } else if (isRunning) {
    startLabel = "当前战斗进行中";
  } else if (sessionState?.state_name && sessionState.state_name !== "EnvironmentReady") {
    startLabel = `等待窗口就绪（${formatSessionState(sessionState.state_name)}）`;
  } else if (validation?.rejected) {
    startLabel = "校验未通过，请先修正错误";
  }

  return el(
    "section",
    { className: "panel", "aria-label": "开战控制" },
    el("button", {
      type: "button",
      className: "btn btn-primary btn-lg",
      disabled: !canStart,
      text: startLabel,
      onClick: onStartBattle,
    }),
    el(
      "div",
      { className: "row-inline", style: "margin-top:10px;justify-content:space-between;" },
      el(
        "label",
        { className: "check-row" },
        el("input", {
          type: "checkbox",
          checked: strictMode,
          onChange: (e) => onToggleStrict(e.target.checked),
        }),
        el("span", { text: "严格模式（有警告时阻止开战）" })
      )
    ),
    el(
      "div",
      { className: "tool-row", style: "margin-top:10px;" },
      el("button", {
        type: "button",
        className: "btn btn-sm",
        text: "预览 / 粘贴 JSON",
        onClick: onOpenJsonDialog,
      }),
      el("button", {
        type: "button",
        className: "btn btn-sm",
        text: "本地预设",
        onClick: onOpenPresetsDialog,
      }),
      el("button", {
        type: "button",
        className: "btn btn-sm btn-ghost",
        text: "导入 JSON 文件",
        onClick: onTriggerImport,
      }),
      el("button", {
        type: "button",
        className: "btn btn-sm btn-ghost",
        text: "导出 JSON 文件",
        onClick: onExportJson,
      })
    )
  );
}

function buildPreBattleCard(validation, form, stages, topicDescriptor) {
  const summary = validation?.summary;
  const effects = Array.isArray(summary?.effects) ? summary.effects : [];
  const stageEntry = (stages || []).find((s) => s.stage_id === form.stageId);

  const modeTags = [];
  if (stageEntry?.difficulty === "emergency") modeTags.push("紧急");
  const variantTag = formatVariantBadge(stageEntry?.variant);
  if (variantTag) modeTags.push(variantTag);
  if (form.topic?.is_hunting) modeTags.push("追猎");

  const stageTitle = summary?.stage?.name
    ? `${summary.stage.name}${modeTags.length ? ` [${modeTags.join(" / ")}]` : ""}`
    : stageEntry?.name || "未选择关卡";

  const hasCustomEntry =
    form.entry.hp !== "" ||
    form.entry.max_hp !== "" ||
    form.entry.gold !== "" ||
    form.entry.remain_population !== "";
  const autoEntry = topicDescriptor?.ui?.entry_defaults === null;
  const entrySummary =
    autoEntry && !hasCustomEntry
      ? "按当前难度自动默认"
      : `生命 ${form.entry.hp !== "" ? form.entry.hp : "默认"}/${form.entry.max_hp !== "" ? form.entry.max_hp : "默认"} · 护盾 ${form.entry.shield || 0} · 源石锭 ${form.entry.gold !== "" ? form.entry.gold : "默认"} · 希望 ${form.entry.remain_population !== "" ? form.entry.remain_population : "默认"}`;
  const seedSummary = form.manualSeed
    ? isValidSeedValue(form.seed)
      ? `固定种子（${Number(form.seed)}）`
      : "固定种子（待填写）"
    : "随机种子（开战时自动生成）";

  const activeMapSummary =
    topicDescriptor?.ui?.supports_level_variants &&
    stageEntry?.level_variants?.length > 1
      ? resolveMapDisplay(stageEntry, form.topic, validation)
      : null;

  const kv = el(
    "dl",
    { className: "summary-kv" },
    el("dt", { text: "当前关卡" }),
    el("dd", { text: stageTitle }),
    ...(activeMapSummary
      ? [el("dt", { text: "实际地图" }), el("dd", { text: activeMapSummary })]
      : []),
    el("dt", { text: "参战队伍" }),
    el("dd", {
      text: `${form.operators.length} 名干员 · ${form.relics.length} 件藏品`,
    }),
    el("dt", { text: "入场资源" }),
    el("dd", { text: entrySummary }),
    el("dt", { text: "随机种子" }),
    el("dd", { text: seedSummary })
  );

  const effectList = el("div", { className: "effect-list" });
  if (!summary) {
    effectList.append(
      el("div", {
        className: "muted",
        text: "完成关卡与干员选择后，此处将按来源逐条列出所有生效加成。",
      })
    );
  } else if (effects.length === 0) {
    effectList.append(
      el("div", { className: "muted", text: "当前无额外加成来源（纯基础练度进场）。" })
    );
  } else {
    for (const eff of effects) {
      const inactive = eff.active === false;
      const metaParts = [];
      if (eff.layer != null) {
        metaParts.push(
          eff.counter_label ? `${eff.counter_label}：${eff.layer}` : `层数：${eff.layer}`
        );
      }
      if (Array.isArray(eff.targets) && eff.targets.length > 0) {
        metaParts.push(`受益干员：${eff.targets.join("、")}`);
      }
      if (eff.condition) {
        metaParts.push(eff.condition);
      }
      if (inactive) {
        metaParts.push("当前未生效");
      }

      const statusBadge =
        eff.effect_status && eff.effect_status !== "active" && eff.effect_status_label
          ? el("span", {
              className: `badge ${
                eff.effect_status === "exploration_or_settlement" ||
                eff.effect_status === "unimplemented"
                  ? ""
                  : "badge-warn"
              }`,
              text: eff.effect_status_label,
            })
          : null;

      effectList.append(
        el(
          "div",
          { className: `effect-item${inactive ? " is-inactive" : ""}` },
          el(
            "div",
            { className: "effect-head" },
            el("span", {
              className: `badge ${inactive ? "" : "badge-info"}`,
              text: eff.category || "加成",
            }),
            el("span", { className: "effect-name", text: eff.name || "" }),
            statusBadge
          ),
          eff.description
            ? el("div", { className: "effect-desc", text: eff.description })
            : null,
          eff.estimated_effect
            ? el("div", { className: "effect-estimate", text: eff.estimated_effect })
            : null,
          metaParts.length > 0
            ? el("div", { className: "effect-meta", text: metaParts.join(" · ") })
            : null
        )
      );
    }
  }

  const isExperimental = Boolean(
    summary?.experimental ??
      topicDescriptor?.ui?.experimental ??
      topicDescriptor?.experimental
  );
  return el(
    "section",
    { className: "panel", "aria-label": "进场前状态确认" },
    el(
      "div",
      { className: "panel-header" },
      el(
        "div",
        { className: "row-inline", style: "gap:8px;align-items:center;" },
        el("h2", { text: "进场前状态确认" }),
        isExperimental
          ? el("span", {
              className: "badge badge-warn",
              text: "实验性",
              title: "当前主题为实验性支持，规则由原表与资料重建",
            })
          : null
      ),
      el("span", { className: "muted", text: `${effects.length} 项加成来源` })
    ),
    kv,
    effectList
  );
}

function buildDiagCard(validation, validating, onJumpToPath, topicDescriptor) {
  let statusBadge = el("span", { className: "badge", text: "等待配置" });
  if (validating) {
    statusBadge = el("span", { className: "badge badge-warn", text: "校验中…" });
  } else if (validation) {
    if (validation.rejected) {
      statusBadge = el("span", { className: "badge badge-danger", text: "校验未通过" });
    } else if (validation.warnings?.length) {
      statusBadge = el("span", {
        className: "badge badge-warn",
        text: `通过（${validation.warnings.length} 条警告）`,
      });
    } else {
      statusBadge = el("span", { className: "badge badge-ok", text: "校验通过" });
    }
  }

  const diagList = el("div", { className: "diag-list" });
  if (validation) {
    diagList.append(
      ...renderDiagnosticItems(validation.errors, "is-error", "✕", onJumpToPath, topicDescriptor),
      ...renderDiagnosticItems(validation.warnings, "is-warn", "!", onJumpToPath, topicDescriptor),
      ...renderDiagnosticItems(validation.hints, "is-hint", "i", onJumpToPath, topicDescriptor)
    );
    if (diagList.childElementCount === 0) {
      diagList.append(el("div", { className: "muted", text: "无错误、警告或待补充提示。" }));
    }
  } else {
    diagList.append(el("div", { className: "muted", text: "选择关卡并添加至少 1 名干员后自动校验。" }));
  }

  return el(
    "section",
    { className: "panel", "aria-label": "战前校验诊断" },
    el(
      "div",
      { className: "panel-header" },
      el("h2", { text: "战前校验" }),
      statusBadge
    ),
    diagList
  );
}

function ensureSlots(container) {
  if (container._validationSlots) return container._validationSlots;
  const launchSlot = el("div");
  const preBattleSlot = el("div");
  const diagSlot = el("div");
  clear(container);
  container.append(launchSlot, preBattleSlot, diagSlot);
  container._validationSlots = { launchSlot, preBattleSlot, diagSlot };
  return container._validationSlots;
}

export function renderValidationPane(container, ctx, { launchOnly = false } = {}) {
  const slots = ensureSlots(container);

  clear(slots.launchSlot);
  slots.launchSlot.append(buildLaunchCard(ctx));

  if (launchOnly) {
    return;
  }

  const prevEffectScroll = slots.preBattleSlot.querySelector(".effect-list")?.scrollTop || 0;
  clear(slots.preBattleSlot);
  slots.preBattleSlot.append(
    buildPreBattleCard(ctx.validation, ctx.form, ctx.stages, ctx.topicDescriptor)
  );
  const nextEffectList = slots.preBattleSlot.querySelector(".effect-list");
  if (nextEffectList && prevEffectScroll > 0) {
    nextEffectList.scrollTop = prevEffectScroll;
  }

  const prevDiagScroll = slots.diagSlot.querySelector(".diag-list")?.scrollTop || 0;
  clear(slots.diagSlot);
  slots.diagSlot.append(
    buildDiagCard(ctx.validation, ctx.validating, ctx.onJumpToPath, ctx.topicDescriptor)
  );
  const nextDiagList = slots.diagSlot.querySelector(".diag-list");
  if (nextDiagList && prevDiagScroll > 0) {
    nextDiagList.scrollTop = prevDiagScroll;
  }
}
