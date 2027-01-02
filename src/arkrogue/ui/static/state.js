export const SEED_MAX = 2147483646;

export function isValidSeedValue(value) {
  if (value === "" || value == null) return false;
  const num = Number(value);
  return Number.isInteger(num) && num >= 0 && num <= SEED_MAX;
}

export function generateRandomSeed() {
  if (globalThis.crypto && typeof globalThis.crypto.getRandomValues === "function") {
    const buf = new Uint32Array(1);
    globalThis.crypto.getRandomValues(buf);
    return buf[0] % (SEED_MAX + 1);
  }
  return Math.floor(Math.random() * (SEED_MAX + 1));
}

function getPath(obj, parts) {
  let cur = obj;
  for (const part of parts) {
    if (!cur || typeof cur !== "object") return undefined;
    cur = cur[part];
  }
  return cur;
}

function setPath(obj, parts, val) {
  if (!parts.length) return;
  let cur = obj;
  for (let i = 0; i < parts.length - 1; i++) {
    const key = parts[i];
    if (!cur[key] || typeof cur[key] !== "object" || Array.isArray(cur[key])) {
      cur[key] = {};
    }
    cur = cur[key];
  }
  cur[parts[parts.length - 1]] = val;
}

function deletePath(obj, parts) {
  if (!parts.length) return;
  let cur = obj;
  for (let i = 0; i < parts.length - 1; i++) {
    const key = parts[i];
    if (!cur || typeof cur !== "object") return;
    cur = cur[key];
  }
  if (cur && typeof cur === "object") {
    delete cur[parts[parts.length - 1]];
  }
}

function parseFlagTarget(target) {
  if (typeof target !== "string") return null;
  if (target.startsWith("root:")) {
    const parts = target.slice(5).split("/").filter(Boolean);
    return parts.length ? { scope: "root", parts } : null;
  }
  if (target.startsWith("topic:")) {
    const parts = target.slice(6).split("/").filter(Boolean);
    return parts.length ? { scope: "topic", parts } : null;
  }
  return null;
}

export function createEmptyState(topicId = "", descriptor = null) {
  const defaults = descriptor?.ui?.entry_defaults;
  const hasDefaults = defaults && typeof defaults === "object";
  return {
    topicId,
    stageId: "",
    defaults: {
      elite: "max",
      level: "max",
      skill_level: 7,
      mastery: 3,
      module: "max",
      trust: 200,
      potential: 6,
    },
    operators: [],
    emergencyCounts: {},
    squad: null,
    relics: [],
    topic: {},
    entry: {
      hp: hasDefaults ? (defaults.hp ?? "") : "",
      max_hp: hasDefaults ? (defaults.max_hp ?? "") : "",
      shield: hasDefaults ? (defaults.shield ?? "") : "",
      gold: hasDefaults ? (defaults.gold ?? "") : "",
      remain_population: hasDefaults ? (defaults.remain_population ?? "") : "",
      initial_cost: "",
      char_buffs: [],
      random_targets: [],
    },
    manualSeed: false,
    seed: "",
    boxLayout: [],
    boxLayoutStageId: null,
    specialEnemies: [],
    specialEnemiesStageId: null,
    specialEnemiesExplicit: false,
    randomSpawns: {},
    randomSpawnsStageId: null,
    randomSpawnsExplicit: false,
  };
}

function cleanObject(obj) {
  if (Array.isArray(obj)) {
    return obj.map(cleanObject);
  }
  if (obj && typeof obj === "object") {
    const out = {};
    for (const [k, v] of Object.entries(obj)) {
      if (v === undefined || v === null || v === "") continue;
      if (Array.isArray(v) && v.length === 0) continue;
      if (typeof v === "object" && !Array.isArray(v)) {
        const cleaned = cleanObject(v);
        if (Object.keys(cleaned).length === 0) continue;
        out[k] = cleaned;
      } else {
        out[k] = v;
      }
    }
    return out;
  }
  return obj;
}

export function buildSpec(form, descriptor = null) {
  const spec = {
    schema: "arkrogue-spec-v1",
    topic_id: form.topicId || descriptor?.id || "",
    stage: form.stageId || "",
    operators: form.operators.map((op) => {
      const item = { id: op.id };
      if (op.template) item.template = op.template;
      if (op.skill != null && op.skill !== "") item.skill = Number(op.skill);
      if (op.elite !== "" && op.elite != null) {
        item.elite = op.elite === "max" ? "max" : Number(op.elite);
      }
      if (op.level !== "" && op.level != null) {
        item.level = op.level === "max" ? "max" : Number(op.level);
      }
      if (op.skill_level !== "" && op.skill_level != null) {
        item.skill_level = Number(op.skill_level);
      }
      if (op.mastery !== "" && op.mastery != null) {
        item.mastery = Number(op.mastery);
      }
      if (op.moduleMode === "none") {
        item.module = null;
      } else if (op.moduleMode === "max") {
        item.module = "max";
      } else if (op.moduleMode === "custom" && op.moduleId) {
        item.module = { id: op.moduleId, level: Number(op.moduleLevel || 1) };
      }
      if (op.trust !== "" && op.trust != null) item.trust = Number(op.trust);
      if (op.potential !== "" && op.potential != null) {
        item.potential = Number(op.potential);
      }
      return item;
    }),
  };

  const defaults = {};
  if (form.defaults.elite !== "" && form.defaults.elite != null) {
    defaults.elite =
      form.defaults.elite === "max" ? "max" : Number(form.defaults.elite);
  }
  if (form.defaults.level !== "" && form.defaults.level != null) {
    defaults.level =
      form.defaults.level === "max" ? "max" : Number(form.defaults.level);
  }
  if (form.defaults.skill_level !== "" && form.defaults.skill_level != null) {
    defaults.skill_level = Number(form.defaults.skill_level);
  }
  if (form.defaults.mastery !== "" && form.defaults.mastery != null) {
    defaults.mastery = Number(form.defaults.mastery);
  }
  if (form.defaults.module === "max") {
    defaults.module = "max";
  } else if (form.defaults.module === 0) {
    defaults.module = 0;
  } else if (form.defaults.module && typeof form.defaults.module === "object") {
    defaults.module = { ...form.defaults.module };
  }
  if (form.defaults.trust !== "" && form.defaults.trust != null) {
    defaults.trust = Number(form.defaults.trust);
  }
  if (form.defaults.potential !== "" && form.defaults.potential != null) {
    defaults.potential = Number(form.defaults.potential);
  }
  if (Object.keys(defaults).length > 0) {
    spec.defaults = defaults;
  }

  if (form.squad) {
    spec.squad = form.squad;
  }

  if (form.relics.length > 0) {
    spec.relics = form.relics.map((relic) =>
      relic.layer != null && relic.layer !== ""
        ? { id: relic.id, layer: Number(relic.layer) }
        : relic.id
    );
  }

  const topicCopy = structuredClone(form.topic || {});
  const flagDefs = Array.isArray(descriptor?.ui?.operator_flags)
    ? descriptor.ui.operator_flags
    : [];
  for (const flag of flagDefs) {
    const parsed = parseFlagTarget(flag.target);
    if (!parsed) continue;
    const ids = [];
    for (const op of form.operators) {
      if (op.flags?.[flag.key]) ids.push(op.id);
    }
    if (parsed.scope === "root") {
      if (ids.length > 0) {
        setPath(spec, parsed.parts, ids);
      }
    } else if (parsed.scope === "topic") {
      if (ids.length > 0) {
        setPath(topicCopy, parsed.parts, ids);
      } else {
        deletePath(topicCopy, parsed.parts);
      }
    }
  }

  if (topicCopy.scraps) {
    const items = topicCopy.scraps.items || {};
    const nonEmptyItems = {};
    for (const [k, v] of Object.entries(items)) {
      const n = Number(v);
      if (Number.isInteger(n) && n >= 1) nonEmptyItems[k] = n;
    }
    const hasScraps =
      Object.keys(nonEmptyItems).length > 0 ||
      (topicCopy.scraps.limit !== "" && topicCopy.scraps.limit != null) ||
      (topicCopy.scraps.value !== "" && topicCopy.scraps.value != null) ||
      topicCopy.scraps.used_move_scrap === true;
    if (hasScraps) {
      topicCopy.scraps = {
        items: nonEmptyItems,
        limit: Number(topicCopy.scraps.limit || 0),
        value: Number(topicCopy.scraps.value || 0),
        ...(topicCopy.scraps.used_move_scrap ? { used_move_scrap: true } : {}),
      };
    } else {
      delete topicCopy.scraps;
    }
  }
  const cleanedTopic = cleanObject(topicCopy);
  const preservePaths = Array.isArray(descriptor?.ui?.preserve_empty_arrays)
    ? descriptor.ui.preserve_empty_arrays
    : [];
  for (const relPath of preservePaths) {
    const parts = String(relPath).split("/").filter(Boolean);
    if (!parts.length) continue;
    const rawVal = getPath(topicCopy, parts);
    if (Array.isArray(rawVal)) {
      setPath(cleanedTopic, parts, rawVal);
    }
  }
  if (Object.keys(cleanedTopic).length > 0) {
    spec.topic = cleanedTopic;
  }

  const entry = {};
  for (const key of ["hp", "max_hp", "shield", "gold", "remain_population", "initial_cost"]) {
    const val = form.entry[key];
    if (val !== "" && val != null && !Number.isNaN(Number(val))) {
      entry[key] = Number(val);
    }
  }
  const charBuffs = (form.entry.char_buffs || []).filter(
    (b) => b.id && Array.isArray(b.operators) && b.operators.length > 0
  );
  if (charBuffs.length > 0) entry.char_buffs = charBuffs;
  const randomTargets = (form.entry.random_targets || []).filter(
    (t) => t.relic_id && Array.isArray(t.operators) && t.operators.length > 0
  );
  if (randomTargets.length > 0) entry.random_targets = randomTargets;
  if (Object.keys(entry).length > 0) {
    spec.entry = entry;
  }

  if (form.manualSeed && isValidSeedValue(form.seed)) {
    spec.seed = Number(form.seed);
  }

  if (form.boxLayout.length > 0 || (form.boxLayoutStageId && form.boxLayoutStageId !== form.stageId)) {
    const boxStageId = form.boxLayoutStageId || form.stageId;
    if (boxStageId) {
      spec.box_layout = {
        stage_id: boxStageId,
        boxes: form.boxLayout.map((b) => ({
          type: b.type,
          row: Number(b.row),
          col: Number(b.col),
        })),
      };
    }
  }

  if (
    form.specialEnemies.length > 0 ||
    form.specialEnemiesExplicit ||
    (form.specialEnemiesStageId && form.specialEnemiesStageId !== form.stageId)
  ) {
    const specialStageId = form.specialEnemiesStageId || form.stageId;
    if (specialStageId) {
      spec.special_enemies = {
        stage_id: specialStageId,
        events: [...new Set(form.specialEnemies)],
      };
    }
  }

  const spawnSelections = {};
  for (const [slotId, optionId] of Object.entries(form.randomSpawns || {})) {
    if (slotId && optionId) {
      spawnSelections[slotId] = optionId;
    }
  }
  if (
    Object.keys(spawnSelections).length > 0 ||
    form.randomSpawnsExplicit ||
    (form.randomSpawnsStageId && form.randomSpawnsStageId !== form.stageId)
  ) {
    const spawnStageId = form.randomSpawnsStageId || form.stageId;
    if (spawnStageId) {
      spec.random_spawns = {
        stage_id: spawnStageId,
        selections: spawnSelections,
      };
    }
  }

  return spec;
}

export function loadSpecIntoState(rawSpec, descriptor = null) {
  if (!rawSpec || typeof rawSpec !== "object") {
    throw new Error("规格必须为 JSON 对象");
  }
  const topicId = rawSpec.topic_id || descriptor?.id || "";
  const state = createEmptyState(topicId, descriptor);
  if (typeof rawSpec.stage === "string") {
    state.stageId = rawSpec.stage;
  } else if (rawSpec.stage && typeof rawSpec.stage === "object") {
    state.stageId = rawSpec.stage.id || "";
  }

  // 导入时按规格补齐缺省练度，避免改变已有编队。
  const defaults = rawSpec.defaults ?? {};
  state.defaults = {
    elite: defaults.elite ?? "max",
    level: defaults.level ?? "max",
    skill_level: defaults.skill_level ?? 7,
    mastery: defaults.mastery ?? 0,
    module: defaults.module ?? null,
    trust: defaults.trust ?? 200,
    potential: defaults.potential ?? 1,
  };

  const flagDefs = Array.isArray(descriptor?.ui?.operator_flags)
    ? descriptor.ui.operator_flags
    : [];
  const flagBudgets = new Map();
  for (const flag of flagDefs) {
    const parsed = parseFlagTarget(flag.target);
    if (!parsed) continue;
    const rawList =
      parsed.scope === "root"
        ? getPath(rawSpec, parsed.parts)
        : getPath(rawSpec.topic, parsed.parts);
    const budget = new Map();
    if (Array.isArray(rawList)) {
      for (const id of rawList) {
        budget.set(id, (budget.get(id) || 0) + 1);
      }
    }
    flagBudgets.set(flag.key, budget);
  }

  state.operators = (rawSpec.operators || []).map((entry) => {
    const obj = typeof entry === "string" ? { id: entry } : { ...entry };
    const id = obj.id || "";
    const flags = {};
    for (const [key, budget] of flagBudgets.entries()) {
      const remaining = budget.get(id) || 0;
      flags[key] = remaining > 0;
      if (remaining > 0) budget.set(id, remaining - 1);
    }

    let moduleMode = "default";
    let moduleId = "";
    let moduleLevel = 1;
    if (obj.module === null || obj.module === 0) {
      moduleMode = "none";
    } else if (obj.module === "max") {
      moduleMode = "max";
    } else if (obj.module && typeof obj.module === "object") {
      moduleMode = "custom";
      moduleId = obj.module.id || "";
      moduleLevel = obj.module.level ?? 1;
    }

    return {
      uid: crypto.randomUUID ? crypto.randomUUID() : String(Math.random()),
      id,
      template: obj.template || "",
      skill: obj.skill ?? "",
      elite: obj.elite ?? "",
      level: obj.level ?? "",
      skill_level: obj.skill_level ?? "",
      mastery: obj.mastery ?? "",
      moduleMode,
      moduleId,
      moduleLevel,
      trust: obj.trust ?? "",
      potential: obj.potential ?? "",
      flags,
    };
  });

  if (typeof rawSpec.squad === "string") {
    state.squad = rawSpec.squad;
  } else if (rawSpec.squad && typeof rawSpec.squad === "object") {
    state.squad = rawSpec.squad.id || null;
  }

  state.relics = (rawSpec.relics || []).map((item) => {
    if (typeof item === "string") {
      return { id: item, layer: "" };
    }
    return { id: item.id || "", layer: item.layer ?? "" };
  });

  state.topic = rawSpec.topic ? structuredClone(rawSpec.topic) : {};

  if (rawSpec.entry && typeof rawSpec.entry === "object") {
    state.entry = {
      hp: rawSpec.entry.hp ?? state.entry.hp,
      max_hp: rawSpec.entry.max_hp ?? state.entry.max_hp,
      shield: rawSpec.entry.shield ?? state.entry.shield,
      gold: rawSpec.entry.gold ?? state.entry.gold,
      remain_population: rawSpec.entry.remain_population ?? state.entry.remain_population,
      initial_cost: rawSpec.entry.initial_cost ?? "",
      char_buffs: Array.isArray(rawSpec.entry.char_buffs)
        ? structuredClone(rawSpec.entry.char_buffs)
        : [],
      random_targets: Array.isArray(rawSpec.entry.random_targets)
        ? structuredClone(rawSpec.entry.random_targets)
        : [],
    };
  }

  if (rawSpec.seed != null && rawSpec.seed !== "") {
    state.manualSeed = true;
    state.seed = rawSpec.seed;
  } else {
    state.manualSeed = false;
    state.seed = "";
  }
  state.boxLayout =
    rawSpec.box_layout && Array.isArray(rawSpec.box_layout.boxes)
      ? structuredClone(rawSpec.box_layout.boxes)
      : [];
  state.boxLayoutStageId =
    rawSpec.box_layout && typeof rawSpec.box_layout.stage_id === "string"
      ? rawSpec.box_layout.stage_id
      : null;
  state.specialEnemies =
    rawSpec.special_enemies && Array.isArray(rawSpec.special_enemies.events)
      ? [...rawSpec.special_enemies.events]
      : [];
  state.specialEnemiesStageId =
    rawSpec.special_enemies && typeof rawSpec.special_enemies.stage_id === "string"
      ? rawSpec.special_enemies.stage_id
      : null;
  state.specialEnemiesExplicit = Boolean(
    rawSpec.special_enemies && Array.isArray(rawSpec.special_enemies.events)
  );
  state.randomSpawns =
    rawSpec.random_spawns &&
    rawSpec.random_spawns.selections &&
    typeof rawSpec.random_spawns.selections === "object"
      ? { ...rawSpec.random_spawns.selections }
      : {};
  state.randomSpawnsStageId =
    rawSpec.random_spawns && typeof rawSpec.random_spawns.stage_id === "string"
      ? rawSpec.random_spawns.stage_id
      : null;
  state.randomSpawnsExplicit = Boolean(
    rawSpec.random_spawns &&
      rawSpec.random_spawns.selections &&
      typeof rawSpec.random_spawns.selections === "object"
  );

  return state;
}

function hasExplorationSchemaField(topicDescriptor, key) {
  const props = topicDescriptor?.topic_schema?.properties?.exploration?.properties;
  return Boolean(props && Object.prototype.hasOwnProperty.call(props, key));
}

export function applyAutoFillZoneFromLayer(form, stageEntry, topicDescriptor, extensions) {
  if (!topicDescriptor?.ui?.auto_fill_zone_from_layer) return;
  const layerFloor = Number(stageEntry?.layers?.[0]);
  if (
    !Number.isInteger(layerFloor) ||
    layerFloor < 1 ||
    layerFloor > 8 ||
    form.topic?.exploration?.zone_id
  ) {
    return;
  }
  const allowZoneId = hasExplorationSchemaField(topicDescriptor, "zone_id");
  const allowNormalVisits = hasExplorationSchemaField(
    topicDescriptor,
    "normal_zone_visits"
  );
  if (!allowZoneId && !allowNormalVisits) return;

  const zoneRow = allowZoneId
    ? (extensions?.exploration?.zones || []).find(
        (z) =>
          !z.is_sky &&
          !z.is_special &&
          z.region_kind !== "portal" &&
          z.floor === layerFloor
      )
    : null;

  if (!form.topic || typeof form.topic !== "object") form.topic = {};
  if (zoneRow) {
    form.topic.exploration ??= {};
    form.topic.exploration.zone_id = zoneRow.id;
    if (
      hasExplorationSchemaField(topicDescriptor, "region_kind") &&
      !form.topic.exploration.region_kind
    ) {
      form.topic.exploration.region_kind = zoneRow.region_kind || "normal";
    }
    if (
      hasExplorationSchemaField(topicDescriptor, "floor") &&
      form.topic.exploration.floor == null
    ) {
      form.topic.exploration.floor = layerFloor;
    }
    if (
      hasExplorationSchemaField(topicDescriptor, "zone_index") &&
      form.topic.exploration.zone_index == null
    ) {
      form.topic.exploration.zone_index = layerFloor - 1;
    }
  }
  if (allowNormalVisits && !form.topic.exploration?.normal_zone_visits) {
    form.topic.exploration ??= {};
    form.topic.exploration.normal_zone_visits = layerFloor;
  }
}

function getValidSessionNo(state) {
  return typeof state?.session === "number" && state.session > 0
    ? state.session
    : null;
}

export function resolveSessionBannerUpdate(
  prevState,
  nextState,
  pendingSessionNo = null
) {
  if (nextState == null || nextState.state === "stopped") {
    if (prevState != null || pendingSessionNo != null) {
      return { message: "常驻战斗窗口已关闭。", kind: "warn" };
    }
    return null;
  }

  if (pendingSessionNo != null) {
    const pending = pendingSessionNo;
    const reachedSession =
      typeof nextState.session === "number" && nextState.session >= pending;
    const recorded =
      typeof nextState.last_record_session === "number" &&
      nextState.last_record_session >= pending;
    if (nextState.session === pending && nextState.state_name === "Running") {
      return {
        message: `第 ${nextState.session} 场已开战，请在独立窗口中操作。`,
        kind: "ok",
      };
    }
    if (
      recorded ||
      (reachedSession &&
        (nextState.state_name === "EnvironmentReady" ||
          nextState.state_name === "Finished")) ||
      (typeof nextState.session === "number" && nextState.session > pending)
    ) {
      return {
        message:
          nextState.state_name === "EnvironmentReady"
            ? `第 ${pending} 场已结束，当前窗口已就绪，可直接提交下一场。`
            : `第 ${pending} 场正在结算清理，稍候即可提交下一场。`,
        kind: "ok",
      };
    }
    return null;
  }

  const prevName = prevState?.state_name;
  const nextName = nextState.state_name;
  const sessionNo = getValidSessionNo(prevState) ?? getValidSessionNo(nextState);

  if (
    (prevName === "Running" || prevName === "Finished") &&
    nextName === "EnvironmentReady"
  ) {
    return {
      message:
        sessionNo != null
          ? `第 ${sessionNo} 场已结束，当前窗口已就绪，可直接提交下一场。`
          : "当前战斗已结束，常驻窗口已就绪，可直接提交下一场。",
      kind: "ok",
    };
  }

  if (prevName === "Running" && nextName === "Finished") {
    return {
      message:
        sessionNo != null
          ? `第 ${sessionNo} 场正在结算清理，稍候即可提交下一场。`
          : "当前战斗正在结算清理，稍候即可提交下一场。",
      kind: "ok",
    };
  }

  return null;
}
