import { api } from "./api.js";
import {
  buildSpec,
  createEmptyState,
  generateRandomSeed,
  isValidSeedValue,
  loadSpecIntoState,
  resolveSessionBannerUpdate,
} from "./state.js";
import { renderSessionBar } from "./components/session-bar.js";
import { initReplayPanel } from "./components/replay-panel.js";
import {
  renderStagePicker,
  renderTopicSwitcher,
  resolveEffectiveVariant,
  resolveMapDisplay,
} from "./components/stage-picker.js";
import { renderSquadBuilder, updateOperatorAttributesView } from "./components/squad-builder.js";
import { renderRelicsPanel } from "./components/relics-panel.js";
import { renderAdvancedPanel } from "./components/advanced-panel.js";
import { renderValidationPane } from "./components/validation-pane.js";
import { getTopicRenderer } from "./components/topics/index.js";
import { clear, el } from "./components/dom.js";

const PRESET_STORAGE_KEY = "arkrogue-ui-presets-v1";
const THEME_STORAGE_KEY = "arkrogue-color-scheme";

const appState = {
  envStatus: null,
  topics: [],
  topicDescriptor: null,
  catalogs: {
    stages: [],
    operators: [],
    squads: [],
    relics: [],
    extensions: {},
  },
  filters: {
    stage: "",
    operator: "",
    relic: "",
    scrap: "",
    charBuff: "",
  },
  openAccordions: new Set(),
  form: createEmptyState(""),
  operatorAttributes: [],
  stageDetail: null,
  stageDetailKey: null,
  stageLoading: false,
  validation: null,
  validating: false,
  strictMode: false,
  activePid: null,
  sessionState: null,
  serveBusy: false,
  actionBusy: false,
  startingBattle: false,
  pendingSessionNo: null,
};

let validateTimer = null;
let validateSeq = 0;
let attrTimer = null;
let attrRequestSeq = 0;
let topicSwitchSeq = 0;
let formInitializedFromImport = false;
let pollTimer = null;
let refreshReplays;

function setBanner(message, kind = "warn") {
  const banner = document.getElementById("globalBanner");
  if (!message) {
    banner.hidden = true;
    banner.textContent = "";
    return;
  }
  banner.hidden = false;
  banner.className = `banner-region${kind === "error" ? " is-error" : kind === "ok" ? " is-ok" : ""}`;
  banner.textContent = message;
}

function initThemeControl() {
  const meta = document.querySelector('meta[name="color-scheme"]');
  const select = document.getElementById("themeSelect");
  let saved = "system";
  try {
    const raw = localStorage.getItem(THEME_STORAGE_KEY);
    if (raw === "light" || raw === "dark") saved = raw;
  } catch (_) {}
  select.value = saved;

  const applyTheme = (mode) => {
    if (mode === "light" || mode === "dark") {
      meta.content = mode;
      try {
        localStorage.setItem(THEME_STORAGE_KEY, mode);
      } catch (_) {}
    } else {
      meta.content = "light dark";
      try {
        localStorage.removeItem(THEME_STORAGE_KEY);
      } catch (_) {}
    }
  };

  select.addEventListener("change", () => applyTheme(select.value));
  window.addEventListener("storage", (e) => {
    if (e.key !== THEME_STORAGE_KEY) return;
    const mode = e.newValue === "light" || e.newValue === "dark" ? e.newValue : "system";
    select.value = mode;
    meta.content = mode === "system" ? "light dark" : mode;
  });
}

function initDialogLightDismissFallback() {
  if ("closedBy" in HTMLDialogElement.prototype) return;
  const outside = (e, dialog) => {
    const r = dialog.getBoundingClientRect();
    return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
  };
  for (const dialog of document.querySelectorAll('dialog[closedby="any"]')) {
    let pressedOutside = false;
    dialog.addEventListener("pointerdown", (e) => {
      pressedOutside = outside(e, dialog);
    });
    dialog.addEventListener("pointerup", (e) => {
      if (pressedOutside && outside(e, dialog)) dialog.close();
    });
  }
}

function renderSessionRegion() {
  const envSummary = document.getElementById("envSummary");
  if (appState.envStatus) {
    const mat = appState.envStatus.material_version || "未初始化材料";
    const unity = appState.envStatus.unity_ready ? "Unity 就绪" : "Unity 未就绪";
    envSummary.textContent = `${mat} · ${unity} · ${appState.envStatus.state}`;
  }

  renderSessionBar(document.getElementById("sessionBar"), {
    envStatus: appState.envStatus,
    activePid: appState.activePid,
    sessionState: appState.sessionState,
    serveBusy: appState.serveBusy,
    actionBusy: appState.actionBusy,
    onOpenServeDialog: openServeDialog,
    onSelectPid: (pid) => {
      appState.activePid = pid;
      pollSessionStatus();
    },
    onSessionAction: handleSessionAction,
  });
}

function isVisibleInLayout(node) {
  if (!node) return false;
  if (node.closest("details:not([open])")) return false;
  return node.getClientRects().length > 0;
}

function highlightTarget(node) {
  if (!node) return;
  let focusable = null;
  if (node.matches("input, select, textarea, button")) {
    focusable = isVisibleInLayout(node) ? node : null;
  } else {
    const candidates = node.querySelectorAll(
      "input:not([disabled]), select:not([disabled]), textarea:not([disabled])"
    );
    for (const candidate of candidates) {
      if (isVisibleInLayout(candidate)) {
        focusable = candidate;
        break;
      }
    }
  }
  const target = focusable || node;
  target.scrollIntoView({ behavior: "smooth", block: "center" });
  if (focusable && typeof focusable.focus === "function") {
    try {
      focusable.focus({ preventScroll: true });
    } catch (_) {}
  }
  target.classList.remove("is-jump-highlight");
  void target.offsetWidth;
  target.classList.add("is-jump-highlight");
  setTimeout(() => target.classList.remove("is-jump-highlight"), 1300);
}

function normalizeSpecPath(rawPath) {
  if (!rawPath || typeof rawPath !== "string") return "";
  let normalized = rawPath.trim();
  if (!normalized.startsWith("/")) {
    normalized = "/" + normalized.replace(/\./g, "/");
  }
  normalized = normalized.replace(/^\/roguelike\//, "/");
  return normalized;
}

function refinePathFromMessage(path, message) {
  if (!message) return path;
  if (path !== "/topic" && path !== "/entry" && path !== "/") return path;
  const topicHints = Array.isArray(appState.topicDescriptor?.ui?.error_path_hints)
    ? appState.topicDescriptor.ui.error_path_hints
    : [];
  const genericHints = [
    ["整体难度", "/topic/exploration/grade"],
    ["区域强化", "/topic/exploration/grade"],
    ["normal_zone_visits", "/topic/exploration/normal_zone_visits"],
    ["zone_into_visits", "/topic/exploration/zone_into_visits"],
    ["wind_direction", "/topic/wind_direction"],
    ["blackflow_group", "/topic/blackflow_group"],
    ["in_weather", "/topic/exploration/in_weather"],
    ["is_weather_source", "/topic/exploration/is_weather_source"],
    ["scraps", "/topic/scraps/items"],
    ["variations", "/topic/exploration/variations"],
    ["developments", "/topic/exploration/developments"],
    ["char_buffs", "/entry/char_buffs"],
    ["random_targets", "/entry/random_targets"],
    ["initial_cost", "/entry/initial_cost"],
  ];
  for (const [token, exactPath] of [...topicHints, ...genericHints]) {
    if (message.includes(token)) return exactPath;
  }
  return path;
}

function isOperatorFlagPath(path) {
  const flagDefs = Array.isArray(appState.topicDescriptor?.ui?.operator_flags)
    ? appState.topicDescriptor.ui.operator_flags
    : [];
  for (const flag of flagDefs) {
    if (typeof flag.target !== "string") continue;
    const targetPath = flag.target.startsWith("root:")
      ? "/" + flag.target.slice(5)
      : flag.target.startsWith("topic:")
        ? "/topic/" + flag.target.slice(6)
        : null;
    if (targetPath && (path === targetPath || path.startsWith(targetPath + "/"))) {
      return true;
    }
  }
  return false;
}

function jumpToSpecPath(rawPath, message = "") {
  const path = refinePathFromMessage(normalizeSpecPath(rawPath), message);
  if (!path) return;

  // 按需展开对应高级区折叠项
  const openAccordionByKey = (key) => {
    const details = document.querySelector(`details[data-accordion-key="${CSS.escape(key)}"]`);
    if (details) {
      details.open = true;
      appState.openAccordions.add(key);
    }
  };

  if (path.startsWith("/entry") || path === "/seed") {
    openAccordionByKey("entry");
  } else if (path.startsWith("/topic/")) {
    const fields = Array.isArray(appState.topicDescriptor?.fields)
      ? appState.topicDescriptor.fields
      : [];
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
      openAccordionByKey(`topic:${bestField.group}`);
    } else if (path.startsWith("/topic/exploration")) {
      openAccordionByKey("topic:探索");
    }
  }

  // 等待一帧确保展开的 <details> 完成布局后再滚动与聚焦
  requestAnimationFrame(() => {
    const parts = path.split("/").filter(Boolean);
    for (let len = parts.length; len >= 1; len--) {
      const candidate = "/" + parts.slice(0, len).join("/");
      const exact = document.querySelector(
        `[data-spec-path="${CSS.escape(candidate)}"]`
      );
      if (exact) {
        const parentDetails = exact.closest("details");
        if (parentDetails) {
          parentDetails.open = true;
          if (parentDetails.dataset.accordionKey) {
            appState.openAccordions.add(parentDetails.dataset.accordionKey);
          }
        }
        highlightTarget(exact);
        return;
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
      highlightTarget(document.getElementById("stagePicker")?.closest("section"));
      return;
    }
    if (
      path.startsWith("/operators") ||
      path.startsWith("/defaults") ||
      isOperatorFlagPath(path)
    ) {
      highlightTarget(document.getElementById("squadBuilder")?.closest("section"));
      return;
    }
    if (path.startsWith("/squad") || path.startsWith("/relics")) {
      highlightTarget(document.getElementById("relicsPanel")?.closest("section"));
      return;
    }
    highlightTarget(document.getElementById("advancedPanel")?.closest("section"));
  });
}

function renderValidationRegion({ launchOnly = false } = {}) {
  renderValidationPane(
    document.getElementById("validationPane"),
    {
      topicDescriptor: appState.topicDescriptor,
      validation: appState.validation,
      validating: appState.validating,
      strictMode: appState.strictMode,
      activePid: appState.activePid,
      sessionState: appState.sessionState,
      startingBattle: appState.startingBattle,
      pendingSessionNo: appState.pendingSessionNo,
      form: appState.form,
      stages: appState.catalogs.stages,
      onToggleStrict: (checked) => {
        appState.strictMode = checked;
        scheduleValidate(true);
      },
      onStartBattle: handleStartBattle,
      onOpenJsonDialog: openJsonDialog,
      onExportJson: handleExportJson,
      onTriggerImport: () => document.getElementById("importFileInput").click(),
      onOpenPresetsDialog: openPresetsDialog,
      onJumpToPath: jumpToSpecPath,
    },
    { launchOnly }
  );
}

function renderStageRegion() {
  renderTopicSwitcher(document.getElementById("topicSwitcher"), {
    topics: appState.topics,
    currentTopicId: appState.form.topicId,
    onChangeTopic: handleTopicChange,
  });

  renderStagePicker(document.getElementById("stagePicker"), {
    topicDescriptor: appState.topicDescriptor,
    stages: appState.catalogs.stages,
    relicsCatalog: appState.catalogs.relics,
    filterText: appState.filters.stage,
    selectedStageId: appState.form.stageId,
    stageDetail: appState.stageDetail,
    stageLoading: appState.stageLoading,
    validation: appState.validation,
    form: appState.form,
    onFilterChange: (text) => {
      appState.filters.stage = text;
    },
    onSelectStage: handleSelectStage,
    onVariant: (index) => handleSelectStage(appState.form.stageId, index),
    onAddRelicById: (relicId) => {
      if (!appState.form.relics.some((r) => r.id === relicId)) {
        appState.form.relics.push({ id: relicId, layer: "" });
      }
      renderStageRegion();
      renderRelicsRegion();
      renderAdvancedRegion();
      scheduleValidate(true);
    },
    onSelectExclusiveRelic: (relicId, exclusiveTokens) => {
      const tokenSet = new Set(exclusiveTokens || []);
      appState.form.relics = appState.form.relics.filter((r) => !tokenSet.has(r.id));
      if (relicId) {
        appState.form.relics.push({ id: relicId, layer: "" });
      }
      renderStageRegion();
      renderRelicsRegion();
      renderAdvancedRegion();
      scheduleValidate(true);
    },
    onFormChange: () => {
      renderStageRegion();
      scheduleValidate(false);
    },
  });
}

function renderSquadRegion() {
  document.getElementById("operatorCountBadge").textContent =
    `${appState.form.operators.length} 名参战干员`;

  renderSquadBuilder(document.getElementById("squadBuilder"), {
    topicDescriptor: appState.topicDescriptor,
    operatorsCatalog: appState.catalogs.operators,
    catalogExtensions: appState.catalogs.extensions,
    filterText: appState.filters.operator,
    form: appState.form,
    operatorAttributes: appState.operatorAttributes,
    onFilterChange: (text) => {
      appState.filters.operator = text;
    },
    onAddOperator: (op) => {
      appState.form.operators.push({
        uid: crypto.randomUUID ? crypto.randomUUID() : String(Math.random()),
        id: op.id,
        template: "",
        skill: op.skills?.[0]?.index ?? "",
        elite: "",
        level: "",
        skill_level: "",
        mastery: "",
        moduleMode: "default",
        moduleId: "",
        moduleLevel: 3,
        trust: "",
        potential: "",
        flags: {},
      });
      renderSquadRegion();
      renderAdvancedRegion();
      scheduleValidate(false);
      scheduleOperatorAttributes(false);
    },
    onFormChange: () => {
      renderSquadRegion();
      renderAdvancedRegion();
      scheduleValidate(false);
      scheduleOperatorAttributes(false);
    },
  });
}

function renderRelicsRegion() {
  document.getElementById("relicCountBadge").textContent =
    `${appState.form.relics.length} 件藏品`;

  renderRelicsPanel(document.getElementById("relicsPanel"), {
    squads: appState.catalogs.squads,
    relicsCatalog: appState.catalogs.relics,
    filterText: appState.filters.relic,
    form: appState.form,
    onFilterChange: (text) => {
      appState.filters.relic = text;
    },
    onFormChange: () => {
      renderStageRegion();
      renderRelicsRegion();
      renderAdvancedRegion();
      scheduleValidate(false);
    },
  });
}

function renderAdvancedRegion() {
  const subtitle = document.getElementById("advancedPanelSubtitle");
  if (subtitle) {
    subtitle.textContent =
      appState.topicDescriptor?.ui?.advanced_subtitle ||
      "探索、入场状态与随机种子";
  }
  renderAdvancedPanel(document.getElementById("advancedPanel"), {
    topicDescriptor: appState.topicDescriptor,
    stage: appState.catalogs.stages.find(row => row.stage_id === appState.form.stageId),
    onVariant: (index) => handleSelectStage(appState.form.stageId, index),
    catalogExtensions: appState.catalogs.extensions,
    operatorsCatalog: appState.catalogs.operators,
    relicsCatalog: appState.catalogs.relics,
    stageDetail: appState.stageDetail,
    validation: appState.validation,
    filters: appState.filters,
    form: appState.form,
    openAccordions: appState.openAccordions,
    onToggleAccordion: (key, isOpen) => {
      if (isOpen) {
        appState.openAccordions.add(key);
      } else {
        appState.openAccordions.delete(key);
      }
    },
    onFormChange: () => {
      if (refreshStageDetailIfNeeded()) {
        return;
      }
      renderStageRegion();
      renderAdvancedRegion();
      renderValidationRegion();
      scheduleValidate(false);
    },
  });
}

function renderEditorRegions() {
  renderStageRegion();
  renderSquadRegion();
  renderRelicsRegion();
  renderAdvancedRegion();
}

function renderAll() {
  renderSessionRegion();
  renderEditorRegions();
  renderValidationRegion();
}

function getClientValidationErrors(form) {
  const errors = [];
  if (form.manualSeed && !isValidSeedValue(form.seed)) {
    errors.push({
      path: "/seed",
      message: "已勾选「手动选择种子」，请填写 0 ~ 2147483646 之间的整数种子。",
    });
  }
  return errors;
}

function applyClientValidation(validation, form) {
  const clientErrors = getClientValidationErrors(form);
  if (clientErrors.length === 0) return validation;
  return {
    ...validation,
    valid: false,
    rejected: true,
    errors: [...(validation?.errors || []), ...clientErrors],
  };
}

function scheduleValidate(immediate = false) {
  clearTimeout(validateTimer);
  if (!appState.form.stageId || appState.form.operators.length === 0) {
    appState.validation = null;
    appState.validating = false;
    renderValidationRegion();
    return;
  }
  const run = async () => {
    const seq = ++validateSeq;
    const topicSeq = topicSwitchSeq;
    appState.validating = true;
    renderValidationRegion();
    const renderer = getTopicRenderer(appState.form.topicId);
    const prevKey = renderer?.validationWatchKey?.(appState.validation) ?? "";
    try {
      const spec = buildSpec(appState.form, appState.topicDescriptor);
      const result = await api.validateSpec(spec, {
        strict: appState.strictMode,
      });
      if (seq !== validateSeq || topicSeq !== topicSwitchSeq) return;
      appState.validation = applyClientValidation(result, appState.form);
    } catch (error) {
      if (seq !== validateSeq || topicSeq !== topicSwitchSeq) return;
      appState.validation = {
        valid: false,
        rejected: true,
        errors: [{ message: error.message }],
        warnings: [],
        hints: [],
      };
    } finally {
      if (seq !== validateSeq || topicSeq !== topicSwitchSeq) return;
      appState.validating = false;
      renderValidationRegion();
      if (appState.topicDescriptor?.ui?.supports_level_variants) {
        const hint = document.querySelector("[data-active-map-hint]");
        if (hint) {
          const stage = appState.catalogs.stages.find(
            (row) => row.stage_id === appState.form.stageId
          );
          const text = resolveMapDisplay(stage, appState.form.topic, appState.validation);
          hint.textContent = text ? `当前生效：${text}` : "";
        }
      }
      const nextKey = renderer?.validationWatchKey?.(appState.validation) ?? "";
      if (nextKey !== prevKey) {
        renderAdvancedRegion();
      }
    }
  };
  if (immediate) {
    run();
  } else {
    validateTimer = setTimeout(run, 300);
  }
}

function scheduleOperatorAttributes(immediate = false) {
  clearTimeout(attrTimer);
  if (
    appState.form.operators.length === 0 ||
    !appState.envStatus ||
    appState.envStatus.material_issue ||
    !appState.envStatus.unity_ready
  ) {
    appState.operatorAttributes = [];
    attrRequestSeq += 1;
    updateOperatorAttributesView(
      document.getElementById("squadBuilder"),
      appState.operatorAttributes
    );
    return;
  }
  const run = async () => {
    const seq = ++attrRequestSeq;
    try {
      const spec = buildSpec(appState.form, appState.topicDescriptor);
      const res = await api.previewOperatorAttributes({
        topic_id: appState.form.topicId,
        defaults: spec.defaults || {},
        operators: spec.operators,
      });
      if (seq !== attrRequestSeq) return;
      appState.operatorAttributes = res.operators || [];
    } catch (error) {
      if (seq !== attrRequestSeq) return;
      appState.operatorAttributes = appState.form.operators.map((op) => ({
        id: op.id,
        attributes: { issue: error.message },
      }));
    }
    updateOperatorAttributesView(
      document.getElementById("squadBuilder"),
      appState.operatorAttributes
    );
  };
  if (immediate) {
    run();
  } else {
    attrTimer = setTimeout(run, 180);
  }
}

function applyDefaultDevelopments(form, extensions) {
  const rows = extensions?.exploration?.developments;
  if (!Array.isArray(rows) || rows.length === 0) return;
  const gradeNum = Number(form.topic?.exploration?.grade ?? 0);
  const ids = [
    ...new Set(
      rows
        .filter((row) => {
          if (row && typeof row === "object" && row.enable_grade != null) {
            return gradeNum >= Number(row.enable_grade);
          }
          return true;
        })
        .map((row) =>
          typeof row === "string" || typeof row === "number"
            ? String(row)
            : String(row.id ?? row.code ?? row.name ?? "")
        )
        .filter(Boolean)
    ),
  ];
  if (ids.length === 0) return;
  if (!form.topic || typeof form.topic !== "object") form.topic = {};
  if (!form.topic.exploration || typeof form.topic.exploration !== "object") {
    form.topic.exploration = {};
  }
  form.topic.exploration.developments = ids;
}

function previewKey(form) {
  if (!form.stageId) return "";
  if (appState.topicDescriptor?.ui?.supports_level_variants) {
    const stageEntry = appState.catalogs.stages.find((row) => row.stage_id === form.stageId);
    const effective = resolveEffectiveVariant(stageEntry, form.topic);
    return effective > 0 ? `${form.stageId}@${effective}` : form.stageId;
  }
  return form.stageId;
}

let stageDetailSeq = 0;

function refreshStageDetailIfNeeded() {
  if (!appState.form.stageId) return false;
  const key = previewKey(appState.form);
  if (!key || key === appState.stageDetailKey) return false;
  const seq = ++stageDetailSeq;
  appState.stageDetailKey = key;
  appState.form.boxLayout = [];
  appState.form.boxLayoutStageId = null;
  appState.form.specialEnemies = [];
  appState.form.specialEnemiesStageId = null;
  appState.form.specialEnemiesExplicit = false;
  appState.form.randomSpawns = {};
  appState.form.randomSpawnsStageId = null;
  appState.form.randomSpawnsExplicit = false;
  appState.stageDetail = null;
  appState.stageLoading = true;
  renderStageRegion();
  renderAdvancedRegion();
  renderValidationRegion();
  api
    .getStageDetail(key, { topic: appState.form.topicId })
    .then((res) => {
      if (seq !== stageDetailSeq) return;
      appState.stageDetail = res.data;
    })
    .catch((error) => {
      if (seq !== stageDetailSeq) return;
      setBanner(`加载单关详情失败：${error.message}`, "error");
    })
    .finally(() => {
      if (seq !== stageDetailSeq) return;
      appState.stageLoading = false;
      renderStageRegion();
      renderAdvancedRegion();
      scheduleValidate(false);
    });
  return true;
}

async function handleSelectStage(stageId, variant = null) {
  const seq = ++stageDetailSeq;
  if (appState.topicDescriptor?.ui?.supports_level_variants) {
    if (variant == null) {
      delete appState.form.topic.variant;
    } else {
      appState.form.topic.variant = variant;
    }
  }
  if (appState.topicDescriptor?.ui?.auto_fill_zone_from_layer) {
    const stageEntry = appState.catalogs.stages.find((row) => row.stage_id === stageId);
    const layerFloor = Number(stageEntry?.layers?.[0]);
    if (
      Number.isInteger(layerFloor) &&
      layerFloor >= 1 &&
      layerFloor <= 8 &&
      !appState.form.topic?.exploration?.zone_id
    ) {
      const zoneRow = (appState.catalogs.extensions?.exploration?.zones || []).find(
        (z) =>
          !z.is_sky &&
          !z.is_special &&
          z.region_kind !== "portal" &&
          z.floor === layerFloor
      );
      if (!appState.form.topic.exploration) appState.form.topic.exploration = {};
      if (zoneRow) {
        appState.form.topic.exploration.zone_id = zoneRow.id;
      }
      if (!appState.form.topic.exploration.normal_zone_visits) {
        appState.form.topic.exploration.normal_zone_visits = layerFloor;
      }
    }
  }
  appState.form.stageId = stageId;
  appState.form.boxLayout = [];
  appState.form.boxLayoutStageId = null;
  appState.form.specialEnemies = [];
  appState.form.specialEnemiesStageId = null;
  appState.form.specialEnemiesExplicit = false;
  appState.form.randomSpawns = {};
  appState.form.randomSpawnsStageId = null;
  appState.form.randomSpawnsExplicit = false;
  delete appState.form.topic.is_hunting;
  delete appState.form.topic.blackflow_group;
  const detailKey = previewKey(appState.form);
  appState.stageDetailKey = detailKey;
  appState.stageDetail = null;
  appState.stageLoading = true;
  renderStageRegion();
  renderAdvancedRegion();
  try {
    const res = await api.getStageDetail(detailKey, { topic: appState.form.topicId });
    if (seq !== stageDetailSeq) return;
    appState.stageDetail = res.data;
  } catch (error) {
    if (seq !== stageDetailSeq) return;
    setBanner(`加载单关详情失败：${error.message}`, "error");
  } finally {
    if (seq !== stageDetailSeq) return;
    appState.stageLoading = false;
    renderStageRegion();
    renderAdvancedRegion();
    scheduleValidate(false);
  }
}

function resetAllFilters() {
  appState.filters.stage = "";
  appState.filters.operator = "";
  appState.filters.relic = "";
  appState.filters.scrap = "";
  appState.filters.charBuff = "";
  appState.filters.copper = "";
  appState.filters.fragmentBuffs = "";
}

async function fetchTopicSnapshot(topicId) {
  const [descriptor, stagesRes, operatorsRes, squadsRes, relicsRes] = await Promise.all([
    api.describeTopic(topicId),
    api.queryCatalog("stages", { topic: topicId }),
    api.queryCatalog("operators", { topic: topicId }),
    api.queryCatalog("squads", { topic: topicId }),
    api.queryCatalog("relics", { topic: topicId }),
  ]);
  const extensions = {};
  const extKinds = descriptor.catalog_extensions || [];
  await Promise.all(
    extKinds.map(async (kind) => {
      try {
        const ext = await api.queryCatalog(kind, { topic: topicId });
        extensions[kind] = ext.data;
      } catch (_) {}
    })
  );
  return {
    descriptor,
    catalogs: {
      stages: stagesRes.data || [],
      operators: operatorsRes.data || [],
      squads: squadsRes.data || [],
      relics: relicsRes.data || [],
      extensions,
    },
  };
}

function commitTopicSnapshot(snapshot) {
  appState.topicDescriptor = snapshot.descriptor;
  appState.catalogs = snapshot.catalogs;
}

async function handleTopicChange(topicId) {
  const seq = ++topicSwitchSeq;
  validateSeq += 1;
  clearTimeout(validateTimer);
  clearTimeout(attrTimer);
  stageDetailSeq += 1;
  attrRequestSeq += 1;
  try {
    const snapshot = await fetchTopicSnapshot(topicId);
    if (seq !== topicSwitchSeq) return;
    commitTopicSnapshot(snapshot);
    appState.form = createEmptyState(topicId, snapshot.descriptor);
    formInitializedFromImport = false;
    resetAllFilters();
    appState.openAccordions.clear();
    appState.operatorAttributes = [];
    appState.stageDetail = null;
    appState.stageDetailKey = null;
    appState.stageLoading = false;
    appState.validation = null;
    appState.validating = false;
    applyDefaultDevelopments(appState.form, appState.catalogs.extensions);
    setBanner("");
  } catch (error) {
    if (seq !== topicSwitchSeq) return;
    setBanner(`加载主题 ${topicId} 目录失败：${error.message}`, "error");
  }
  renderEditorRegions();
  renderValidationRegion();
}

async function refreshEnvironment() {
  let catalogsLoaded = false;
  try {
    const status = await api.getStatus();
    appState.envStatus = status;
    appState.topics = status.registered_topics || [];
    const sessions = status.sessions || [];
    if (sessions.length > 0) {
      if (!appState.activePid || !sessions.some((s) => s.pid === appState.activePid)) {
        appState.activePid = sessions[0].pid;
      }
    } else {
      appState.activePid = null;
      appState.sessionState = null;
      appState.pendingSessionNo = null;
    }

    if (status.material_issue) {
      setBanner(`本地材料未就绪：${status.material_issue}（请先在终端运行 arkrogue setup）`, "error");
    } else if (!status.unity_ready) {
      setBanner("Unity 运行时未就绪，请先运行 arkrogue setup。", "error");
    } else {
      setBanner("");
      const builtSet = new Set(status.built_topics || []);
      const defaultTopic =
        appState.topics.find((t) => builtSet.has(t.id))?.id ||
        appState.topics[0]?.id ||
        "";
      if (defaultTopic && (!appState.topicDescriptor || appState.topicDescriptor.id !== appState.form.topicId)) {
        const seq = ++topicSwitchSeq;
        const snapshot = await fetchTopicSnapshot(defaultTopic);
        if (seq === topicSwitchSeq) {
          const hadTopic = Boolean(appState.form.topicId);
          commitTopicSnapshot(snapshot);
          if (!formInitializedFromImport && !hadTopic) {
            appState.form = createEmptyState(defaultTopic, snapshot.descriptor);
          } else {
            appState.form.topicId = defaultTopic;
          }
          catalogsLoaded = true;
          if (
            !formInitializedFromImport &&
            appState.form.topic?.exploration?.developments === undefined
          ) {
            applyDefaultDevelopments(appState.form, appState.catalogs.extensions);
          }
        }
      }
    }
  } catch (error) {
    setBanner(`无法读取本地状态：${error.message}`, "error");
  }
  renderSessionRegion();
  renderValidationRegion();
  if (catalogsLoaded) {
    renderEditorRegions();
  }
  if (appState.form.operators.length > 0) {
    scheduleOperatorAttributes(true);
  }
  if (appState.activePid) {
    await pollSessionStatus();
  }
}

async function pollSessionStatus() {
  if (!appState.activePid) return;
  const prevSessionState = appState.sessionState;
  const prevPending = appState.pendingSessionNo;
  let bannerUpdate = null;
  try {
    const status = await api.getSessionStatus(appState.activePid);
    if (status?.state === "stopped") {
      bannerUpdate = resolveSessionBannerUpdate(
        prevSessionState,
        status,
        prevPending
      );
      appState.activePid = null;
      appState.sessionState = null;
      appState.pendingSessionNo = null;
      appState.startingBattle = false;
      try {
        const env = await api.getStatus();
        appState.envStatus = env;
        appState.activePid = env.sessions?.[0]?.pid || null;
      } catch (_) {}
    } else {
      appState.sessionState = status;
      if (status.state_name === "EnvironmentReady" &&
          prevSessionState?.state_name !== "EnvironmentReady" && status.last_record) {
        refreshReplays();
      }
      bannerUpdate = resolveSessionBannerUpdate(
        prevSessionState,
        status,
        prevPending
      );
      if (prevPending != null && bannerUpdate != null) {
        appState.pendingSessionNo = null;
        appState.startingBattle = false;
      }
    }
  } catch (_) {
    try {
      const env = await api.getStatus();
      appState.envStatus = env;
      const alive = (env.sessions || []).some((s) => s.pid === appState.activePid);
      if (!alive) {
        bannerUpdate = resolveSessionBannerUpdate(
          prevSessionState,
          null,
          prevPending
        );
        appState.activePid = env.sessions?.[0]?.pid || null;
        appState.sessionState = null;
        appState.pendingSessionNo = null;
        appState.startingBattle = false;
      }
    } catch (_) {}
  }
  if (bannerUpdate) {
    setBanner(bannerUpdate.message, bannerUpdate.kind);
  }
  renderSessionRegion();
  renderValidationRegion({ launchOnly: true });
}

function openServeDialog() {
  const dialog = document.getElementById("serveDialog");
  const select = document.getElementById("serveTopicSelect");
  clear(select);
  for (const topic of appState.topics) {
    select.append(
      el("option", {
        value: topic.id,
        selected: topic.id === appState.form.topicId,
        text: `${topic.name} (${topic.id})`,
      })
    );
  }
  dialog.returnValue = "";
  dialog.showModal();
}

async function handleServeSubmit() {
  const topicId = document.getElementById("serveTopicSelect").value;
  const reviewResult = document.getElementById("serveReviewResult").checked;
  const enableControl = document.getElementById("serveEnableControl").checked;
  const enableDiagnostics = document.getElementById("serveEnableDiagnostics").checked;

  appState.serveBusy = true;
  setBanner("正在启动独立常驻战斗窗口，首次加载可能需要数十秒…", "warn");
  renderSessionRegion();
  renderValidationRegion();
  try {
    const result = await api.startServe({
      topic_id: topicId,
      review_result: reviewResult,
      enable_control: enableControl,
      enable_diagnostics: enableDiagnostics,
    });
    appState.activePid = result.pid;
    setBanner(`常驻窗口已启动（PID ${result.pid}），正在等待窗口就绪…`, "ok");
    await refreshEnvironment();
  } catch (error) {
    setBanner(`启动常驻窗口失败：${error.message}`, "error");
  } finally {
    appState.serveBusy = false;
    renderSessionRegion();
    renderValidationRegion();
  }
}

async function handleStartBattle() {
  if (!appState.activePid) return;
  const clientErrors = getClientValidationErrors(appState.form);
  if (clientErrors.length > 0) {
    appState.validation = applyClientValidation(
      appState.validation || { valid: true, rejected: false, errors: [], warnings: [], hints: [] },
      appState.form
    );
    setBanner(clientErrors[0].message, "error");
    renderValidationRegion();
    return;
  }
  appState.startingBattle = true;
  setBanner("正在校验并向常驻窗口提交本场战斗…", "warn");
  renderValidationRegion();
  try {
    const spec = buildSpec(appState.form, appState.topicDescriptor);
    const isManualSeed = Boolean(appState.form.manualSeed);
    if (!isManualSeed) {
      spec.seed = generateRandomSeed();
    }
    const seedLabel = isManualSeed ? `固定种子 ${spec.seed}` : `随机种子 ${spec.seed}`;
    const res = await api.startBattle({
      spec,
      pid: appState.activePid,
      strict: appState.strictMode,
    });
    appState.validation = applyClientValidation(res.validation, appState.form);
    appState.pendingSessionNo = res.accepted?.session ?? null;
    setBanner(
      `已受理提交（场次 ${appState.pendingSessionNo ?? "?"}，${seedLabel}），正在准备关卡资源…`,
      "ok"
    );
    await pollSessionStatus();
  } catch (error) {
    appState.startingBattle = false;
    appState.pendingSessionNo = null;
    if (error.status === 422 && error.payload?.validation) {
      appState.validation = applyClientValidation(error.payload.validation, appState.form);
      setBanner("战前校验未通过，请查看右侧诊断详情。", "error");
    } else {
      setBanner(`提交开战失败：${error.message}`, "error");
    }
  } finally {
    if (appState.pendingSessionNo == null) {
      appState.startingBattle = false;
    }
    renderValidationRegion();
  }
}

async function handleSessionAction(action) {
  if (!appState.activePid) return;
  appState.actionBusy = true;
  renderSessionRegion();
  try {
    await api.sessionAction(action, { pid: appState.activePid });
    if (action === "end") {
      appState.pendingSessionNo = null;
      appState.startingBattle = false;
    }
    if (action === "quit") {
      appState.activePid = null;
      appState.sessionState = null;
      appState.pendingSessionNo = null;
      setBanner("已退出常驻战斗窗口。", "ok");
      await refreshEnvironment();
    } else {
      await pollSessionStatus();
    }
  } catch (error) {
    setBanner(`会话操作 ${action} 失败：${error.message}`, "error");
  } finally {
    appState.actionBusy = false;
    renderSessionRegion();
    renderValidationRegion();
  }
}

function openJsonDialog() {
  const dialog = document.getElementById("jsonDialog");
  const textarea = document.getElementById("jsonTextarea");
  const errorBox = document.getElementById("jsonDialogError");
  errorBox.hidden = true;
  textarea.value = JSON.stringify(buildSpec(appState.form, appState.topicDescriptor), null, 2);
  dialog.returnValue = "";
  dialog.showModal();
}

async function applySpecObject(raw) {
  if (!raw || typeof raw !== "object") {
    throw new Error("规格必须为 JSON 对象");
  }
  const seq = ++topicSwitchSeq;
  validateSeq += 1;
  const targetTopicId =
    raw.topic_id || appState.form.topicId || appState.topicDescriptor?.id || "";
  const topicChanged =
    Boolean(targetTopicId) && targetTopicId !== appState.topicDescriptor?.id;
  clearTimeout(validateTimer);
  clearTimeout(attrTimer);
  stageDetailSeq += 1;
  attrRequestSeq += 1;
  if (topicChanged) {
    const snapshot = await fetchTopicSnapshot(targetTopicId);
    if (seq !== topicSwitchSeq) return;
    commitTopicSnapshot(snapshot);
    resetAllFilters();
    appState.openAccordions.clear();
  }
  const next = loadSpecIntoState(raw, appState.topicDescriptor);
  getTopicRenderer(next.topicId)?.onImport?.(next);
  formInitializedFromImport = true;
  appState.form = next;
  appState.operatorAttributes = [];
  if (next.stageId) {
    const detailKey = previewKey(next);
    appState.stageDetailKey = detailKey;
    try {
      const res = await api.getStageDetail(detailKey, { topic: next.topicId });
      if (seq !== topicSwitchSeq) return;
      appState.stageDetail = res.data;
    } catch (_) {
      if (seq !== topicSwitchSeq) return;
      appState.stageDetail = null;
    }
  } else {
    appState.stageDetail = null;
    appState.stageDetailKey = null;
  }
  renderEditorRegions();
  scheduleValidate(true);
  scheduleOperatorAttributes(true);
}

function handleExportJson() {
  const spec = buildSpec(appState.form, appState.topicDescriptor);
  const blob = new Blob([JSON.stringify(spec, null, 2) + "\n"], {
    type: "application/json;charset=utf-8",
  });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${spec.stage || "arkrogue-spec"}.json`;
  a.click();
  URL.revokeObjectURL(url);
}

function loadPresets() {
  try {
    return JSON.parse(localStorage.getItem(PRESET_STORAGE_KEY) || "[]");
  } catch (_) {
    return [];
  }
}

function savePresets(list) {
  localStorage.setItem(PRESET_STORAGE_KEY, JSON.stringify(list));
}

function renderPresetList() {
  const container = document.getElementById("presetList");
  clear(container);
  const list = loadPresets();
  if (list.length === 0) {
    container.append(el("div", { className: "empty-note", text: "暂无本地预设。" }));
    return;
  }
  list.forEach((preset, idx) => {
    container.append(
      el(
        "div",
        { className: "preset-item" },
        el(
          "div",
          {},
          el("div", { style: "font-weight:600;", text: preset.name }),
          el("div", {
            className: "muted",
            text: `${preset.spec?.stage || "未选关卡"} · ${(preset.spec?.operators || []).length} 名干员`,
          })
        ),
        el(
          "div",
          { className: "row-inline" },
          el("button", {
            type: "button",
            className: "btn btn-sm btn-secondary",
            text: "载入",
            onClick: async () => {
              await applySpecObject(preset.spec);
              document.getElementById("presetsDialog").close();
              setBanner(`已载入预设「${preset.name}」`, "ok");
            },
          }),
          el("button", {
            type: "button",
            className: "btn btn-sm btn-ghost",
            text: "删除",
            onClick: () => {
              const next = loadPresets();
              next.splice(idx, 1);
              savePresets(next);
              renderPresetList();
            },
          })
        )
      )
    );
  });
}

function openPresetsDialog() {
  const dialog = document.getElementById("presetsDialog");
  renderPresetList();
  dialog.returnValue = "";
  dialog.showModal();
}

function bindStaticEvents() {
  document.getElementById("btnRefreshEnv").addEventListener("click", refreshEnvironment);

  const serveDialog = document.getElementById("serveDialog");
  serveDialog.addEventListener("close", () => {
    const val = serveDialog.returnValue;
    serveDialog.returnValue = "";
    if (val === "confirm") {
      handleServeSubmit();
    }
  });

  const jsonDialog = document.getElementById("jsonDialog");
  jsonDialog.addEventListener("close", () => {
    jsonDialog.returnValue = "";
  });

  document.getElementById("btnCopyJson").addEventListener("click", async () => {
    const text = document.getElementById("jsonTextarea").value;
    try {
      await navigator.clipboard.writeText(text);
      setBanner("已复制规格 JSON 到剪贴板。", "ok");
    } catch (_) {
      setBanner("复制失败，请手动选中文本框内容复制。", "warn");
    }
  });

  document.getElementById("btnApplyJson").addEventListener("click", async () => {
    const errorBox = document.getElementById("jsonDialogError");
    try {
      const parsed = JSON.parse(document.getElementById("jsonTextarea").value);
      await applySpecObject(parsed);
      errorBox.hidden = true;
      jsonDialog.close();
      setBanner("已从 JSON 更新表单配置。", "ok");
    } catch (error) {
      errorBox.hidden = false;
      errorBox.textContent = `解析失败：${error.message}`;
    }
  });

  document.getElementById("importFileInput").addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    try {
      const parsed = JSON.parse(await file.text());
      await applySpecObject(parsed);
      setBanner(`已导入配置 ${file.name}`, "ok");
    } catch (error) {
      setBanner(`导入 JSON 失败：${error.message}`, "error");
    }
  });

  const presetsDialog = document.getElementById("presetsDialog");
  presetsDialog.addEventListener("close", () => {
    presetsDialog.returnValue = "";
  });

  document.getElementById("btnSavePreset").addEventListener("click", () => {
    const input = document.getElementById("presetNameInput");
    const name = input.value.trim() || `${appState.form.stageId || "未命名配置"}`;
    const list = loadPresets();
    list.unshift({
      name,
      savedAt: Date.now(),
      spec: buildSpec(appState.form, appState.topicDescriptor),
    });
    savePresets(list.slice(0, 50));
    input.value = "";
    renderPresetList();
  });
}

function startPolling() {
  clearInterval(pollTimer);
  pollTimer = setInterval(() => {
    if (document.visibilityState !== "visible") return;
    if (appState.activePid && !appState.serveBusy && !appState.actionBusy) {
      pollSessionStatus();
    }
  }, 1500);
}

async function main() {
  initThemeControl();
  initDialogLightDismissFallback();
  bindStaticEvents();
  refreshReplays = initReplayPanel({
    loadSpec: applySpecObject,
    currentPid: () => appState.activePid,
    onAccepted: async (result) => {
      appState.pendingSessionNo = result.session ?? null;
      appState.startingBattle = appState.pendingSessionNo != null;
      setBanner("已提交回放，正在准备关卡资源…", "ok");
      await pollSessionStatus();
      if (result.warnings?.length) setBanner(result.warnings.join(" "));
    },
  });
  refreshReplays();
  renderAll();
  await refreshEnvironment();
  startPolling();
}

main();
