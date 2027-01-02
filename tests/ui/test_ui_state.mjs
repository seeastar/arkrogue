import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import { rogue1Renderer } from "../../src/arkrogue/ui/static/components/topics/rogue-1.js";
import { parseDiceRollInput, rogue2Renderer } from "../../src/arkrogue/ui/static/components/topics/rogue-2.js";
import { rogue3Renderer, selectChaos } from "../../src/arkrogue/ui/static/components/topics/rogue-3.js";
import { rogue4Renderer } from "../../src/arkrogue/ui/static/components/topics/rogue-4.js";
import { rogue5Renderer } from "../../src/arkrogue/ui/static/components/topics/rogue-5.js";
import { rogue6Renderer } from "../../src/arkrogue/ui/static/components/topics/rogue-6.js";
import { renderAdvancedPanel } from "../../src/arkrogue/ui/static/components/advanced-panel.js";
import { renderRelicsPanel } from "../../src/arkrogue/ui/static/components/relics-panel.js";
import {
  boxTileChoice,
  formatEmergencyDiffLines,
  resolveEffectiveVariant,
  resolveMapDisplay,
} from "../../src/arkrogue/ui/static/components/stage-picker.js";
import {
  applyAutoFillZoneFromLayer,
  buildSpec,
  createEmptyState,
  loadSpecIntoState,
  resolveSessionBannerUpdate,
} from "../../src/arkrogue/ui/static/state.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

const ROGUE_6_DESCRIPTOR = {
  id: "rogue_6",
  ui: {
    experimental: false,
    entry_defaults: {
      hp: 8,
      max_hp: 8,
      shield: 0,
      gold: 8,
      remain_population: 6,
    },
    preserve_empty_arrays: [],
    operator_flags: [
      {
        key: "emergency",
        label: "应急干员",
        target: "root:emergency_operators",
      },
    ],
  },
};

const ROGUE_5_DESCRIPTOR = {
  id: "rogue_5",
  ui: {
    experimental: true,
    entry_defaults: null,
    preserve_empty_arrays: [
      "wrath",
      "extra_buffs",
      "enemy_hp_ratios",
      "exploration/developments",
      "candle/holders",
      "copper/active_effects",
    ],
    operator_flags: [
      {
        key: "candle_holder",
        label: "伺烛客",
        target: "topic:candle/holders",
      },
    ],
  },
};

test("rogue_4 preserves an imported over-limit roster and explicit fragment counts", () => {
  const operators = ["a", "b", "c", "d"].map((id) => ({ id }));
  for (const count of [undefined, 0, 5]) {
    const fragment = { carry_operators: operators.map((op) => op.id) };
    if (count !== undefined) fragment.count = count;
    const form = loadSpecIntoState({
      schema: "arkrogue-spec-v1", topic_id: "rogue_4", stage: "ro4_n_1_1",
      operators, topic: { fragment },
    }, ROGUE_4_DESCRIPTOR);
    const saved = () => buildSpec(form, ROGUE_4_DESCRIPTOR).topic.fragment;
    assert.deepEqual(saved().carry_operators, ["a", "b", "c", "d"]);
    form.operators[1].flags.fragment_carrier = false;
    assert.deepEqual(saved().carry_operators, ["a", "c", "d"]);
    assert.equal(saved().count, count);
  }
});

const ROGUE_4_DESCRIPTOR = {
  id: "rogue_4",
  ui: {
    experimental: true,
    entry_defaults: null,
    preserve_empty_arrays: [
      "disasters",
      "enemy_hp_ratios",
      "exploration/developments",
      "fragment/carry_operators",
      "fragment/active_buffs",
    ],
    operator_flags: [
      {
        key: "fragment_carrier",
        label: "负荷干员",
        target: "topic:fragment/carry_operators",
      },
    ],
  },
};

test("new squads use maximum defaults in each built-in topic", () => {
  const expected = {
    elite: "max", level: "max", skill_level: 7, mastery: 3, module: "max", trust: 200, potential: 6,
  };
  for (const descriptor of [ROGUE_3_DESCRIPTOR, ROGUE_4_DESCRIPTOR, ROGUE_5_DESCRIPTOR, ROGUE_6_DESCRIPTOR]) {
    const state = createEmptyState(descriptor.id, descriptor);
    assert.deepEqual(state.defaults, expected);
    assert.deepEqual(buildSpec(state, descriptor).defaults, expected);
  }
});

test("import keeps spec defaults for absent fields and respects explicit overrides", () => {
  const spec = { topic_id: "rogue_4", operators: ["char_test"] };
  const legacy = loadSpecIntoState(spec);
  assert.equal(legacy.defaults.module, null);
  assert.deepEqual(buildSpec(legacy).defaults, {
    elite: "max", level: "max", skill_level: 7, mastery: 0, trust: 200, potential: 1,
  });
  const partial = loadSpecIntoState({ ...spec, defaults: { potential: 4 } });
  assert.equal(partial.defaults.potential, 4);
  assert.equal(partial.defaults.mastery, 0);
  assert.equal(partial.defaults.module, null);
  const module = { id: "mod_test", level: 2 };
  const custom = loadSpecIntoState({ ...spec, defaults: { module, mastery: 2 } });
  assert.deepEqual(buildSpec(custom).defaults.module, module);
  assert.equal(custom.defaults.mastery, 2);
});

test("Sarkaz map preview uses the latest replacement unless explicitly overridden", () => {
  const stage = {
    stage_id: "ro4_n_1_1",
    level_variants: ["base", "base_r1", "base_r2"],
    auto_variant_rules: [{ min_grade: 0, variant: 2 }],
  };
  assert.equal(resolveEffectiveVariant(stage, {}), 2);
  assert.match(resolveMapDisplay(stage, {}), /改版地图 2（自动选择最新地图）/);
  assert.equal(resolveEffectiveVariant(stage, { variant: 0 }), 0);
  assert.equal(resolveEffectiveVariant(stage, { variant: 1 }), 1);
});

test("rogue_6 round-trips full spec including duplicate emergency operators", () => {
  const input = {
    schema: "arkrogue-spec-v1",
    topic_id: "rogue_6",
    stage: "ro6_n_1_2",
    defaults: {
      elite: "max",
      level: "max",
      skill_level: 7,
      mastery: 0,
      trust: 200,
      potential: 1,
    },
    operators: [
      { id: "char_1035_wisdel", skill: 3 },
      { id: "char_1035_wisdel", skill: 2 },
    ],
    emergency_operators: ["char_1035_wisdel"],
    squad: "band_6",
    relics: ["relic_a", { id: "relic_b", layer: 3 }],
    topic: {
      exploration: {
        grade: 10,
        main_weather_id: "rogue_6_weather_1_2",
        in_weather: true,
        developments: ["dev_1", "dev_2"],
      },
      wind_direction: "RIGHT",
      blackflow_group: "group_a",
      scraps: {
        items: { scrap_1: 2 },
        limit: 6,
        value: 10,
        used_move_scrap: true,
      },
    },
    entry: { hp: 8, max_hp: 8, shield: 1, gold: 12, remain_population: 6 },
    seed: 42,
    box_layout: {
      stage_id: "ro6_n_1_2",
      boxes: [{ type: "trap_box", row: 1, col: 2 }],
    },
    random_spawns: {
      stage_id: "ro6_n_1_2",
      selections: { slot_1: "opt_a" },
    },
  };

  const form = loadSpecIntoState(input, ROGUE_6_DESCRIPTOR);
  assert.equal(form.operators[0].flags.emergency, true);
  assert.equal(form.operators[1].flags.emergency, false);

  const output = buildSpec(form, ROGUE_6_DESCRIPTOR);
  assert.deepEqual(output, input);
});

test("rogue_5 round-trips empty arrays, candle holders and blank entry defaults", () => {
  const empty = createEmptyState("rogue_5", ROGUE_5_DESCRIPTOR);
  assert.equal(empty.entry.hp, "");
  assert.equal(empty.entry.gold, "");

  const input = {
    schema: "arkrogue-spec-v1",
    topic_id: "rogue_5",
    stage: "ro5_n_1_1",
    defaults: {
      elite: "max",
      level: "max",
      skill_level: 7,
      mastery: 0,
      trust: 200,
      potential: 1,
    },
    operators: [{ id: "char_4195_radian", skill: 3 }],
    topic: {
      exploration: { grade: 12, developments: [] },
      wrath: [],
      copper: { active_effects: [{ id: "copper_1", layer: 2 }] },
      sky: { zone_type: "SP", sp_zone_node_type: "SKY" },
      variant: 1,
      candle: { holders: ["char_4195_radian"] },
    },
  };

  const form = loadSpecIntoState(input, ROGUE_5_DESCRIPTOR);
  assert.equal(form.entry.hp, "");
  assert.equal(form.operators[0].flags.candle_holder, true);

  const output = buildSpec(form, ROGUE_5_DESCRIPTOR);
  assert.deepEqual(output, input);
  assert.equal(output.entry, undefined);
});

test("rogue_4 descriptor round-trips cleanly without cross-topic leakage", () => {
  const r6Empty = createEmptyState("rogue_6", ROGUE_6_DESCRIPTOR);
  assert.equal(r6Empty.entry.hp, 8);

  const input = {
    schema: "arkrogue-spec-v1",
    topic_id: "rogue_4",
    stage: "ro4_n_1_1",
    operators: [{ id: "char_a" }, { id: "char_b" }],
    topic: {
      exploration: { grade: 9, normal_zone_visits: 3, developments: [] },
      disasters: [],
      fragment: {
        carry_operators: ["char_b"],
        is_weight_limit: true,
        count: 4,
        has_inspiration: true,
        active_buffs: [],
      },
    },
  };

  const form = loadSpecIntoState(input, ROGUE_4_DESCRIPTOR);
  assert.equal(form.entry.hp, "");
  assert.equal(form.entry.gold, "");
  assert.equal(form.operators[0].flags.fragment_carrier, false);
  assert.equal(form.operators[1].flags.fragment_carrier, true);

  const output = buildSpec(form, ROGUE_4_DESCRIPTOR);
  assert.deepEqual(output, {
    ...input,
    defaults: {
      elite: "max",
      level: "max",
      skill_level: 7,
      mastery: 0,
      trust: 200,
      potential: 1,
    },
  });
  assert.equal(output.emergency_operators, undefined);
  assert.equal(output.topic.candle, undefined);
  assert.equal(output.entry, undefined);
});

test("stage-picker renderStageDetails destructures topicDescriptor", () => {
  const pickerPath = path.resolve(
    __dirname,
    "../../src/arkrogue/ui/static/components/stage-picker.js"
  );
  const source = fs.readFileSync(pickerPath, "utf8");
  const match = source.match(
    /function\s+renderStageDetails\s*\([^)]*\)\s*\{[\s\S]*?const\s*\{([\s\S]*?)\}\s*=\s*ctx;/
  );
  assert.ok(match, "renderStageDetails should destructure ctx");
  assert.match(match[1], /\btopicDescriptor\b/);
});

test("rogue4Renderer.onGradeChange syncs disasters and difficulty development nodes", () => {
  const extensions = {
    exploration: {
      grades: Array.from({ length: 19 }, (_, grade) => ({
        grade,
        disaster_phase: grade >= 12 ? "鼎盛期" : grade >= 6 ? "扩张期" : "成型期",
      })),
      disaster_groups: [
        {
          group: "rogue_4_disaster_1",
          name: "天灾年代",
          levels: {
            1: { id: "rogue_4_disaster_1_a", level: 1, level_name: "成型期" },
            2: { id: "rogue_4_disaster_1_b", level: 2, level_name: "扩张期" },
            3: { id: "rogue_4_disaster_1_c", level: 3, level_name: "鼎盛期" },
          },
        },
      ],
      developments: [
        { id: "base_node", front: [], enable_grade: null },
        { id: "gate_3", front: ["base_node"], enable_grade: 3 },
        { id: "gate_6", front: ["base_node"], enable_grade: 6 },
        { id: "gate_9", front: ["base_node"], enable_grade: 9 },
      ],
    },
  };
  const form = {
    topic: {
      exploration: { grade: 0, developments: ["base_node"] },
      disasters: ["rogue_4_disaster_1_a"],
    },
  };

  form.topic.exploration.grade = 6;
  rogue4Renderer.onGradeChange(extensions, form);
  assert.deepEqual(form.topic.disasters, ["rogue_4_disaster_1_b"]);
  assert.deepEqual(form.topic.exploration.developments, [
    "base_node",
    "gate_3",
    "gate_6",
  ]);

  form.topic.exploration.grade = 12;
  rogue4Renderer.onGradeChange(extensions, form);
  assert.deepEqual(form.topic.disasters, ["rogue_4_disaster_1_c"]);
  assert.deepEqual(form.topic.exploration.developments, [
    "base_node",
    "gate_3",
    "gate_6",
    "gate_9",
  ]);

  form.topic.exploration.grade = 3;
  rogue4Renderer.onGradeChange(extensions, form);
  assert.deepEqual(form.topic.disasters, ["rogue_4_disaster_1_a"]);
  assert.deepEqual(form.topic.exploration.developments, ["base_node", "gate_3"]);
});

test("resolveSessionBannerUpdate handles pending battle start and skip/finish", () => {
  assert.deepEqual(
    resolveSessionBannerUpdate(
      { state_name: "EnvironmentReady", session: 1 },
      { state_name: "Running", session: 2 },
      2
    ),
    { message: "第 2 场已开战，请在独立窗口中操作。", kind: "ok" }
  );

  assert.equal(
    resolveSessionBannerUpdate(
      { state_name: "EnvironmentReady", session: 1 },
      { state_name: "Preparing", session: 2 },
      2
    ),
    null
  );

  assert.deepEqual(
    resolveSessionBannerUpdate(
      { state_name: "EnvironmentReady", session: 1 },
      { state_name: "EnvironmentReady", session: 2, last_record_session: 2 },
      2
    ),
    {
      message: "第 2 场已结束，当前窗口已就绪，可直接提交下一场。",
      kind: "ok",
    }
  );

  assert.deepEqual(
    resolveSessionBannerUpdate(
      { state_name: "EnvironmentReady", session: 1 },
      { state_name: "Finished", session: 2 },
      2
    ),
    {
      message: "第 2 场正在结算清理，稍候即可提交下一场。",
      kind: "ok",
    }
  );
});

test("resolveSessionBannerUpdate handles manual window close and settlement transitions", () => {
  assert.deepEqual(
    resolveSessionBannerUpdate(
      { state_name: "Running", session: 2 },
      { state_name: "EnvironmentReady", session: 2 },
      null
    ),
    {
      message: "第 2 场已结束，当前窗口已就绪，可直接提交下一场。",
      kind: "ok",
    }
  );

  assert.deepEqual(
    resolveSessionBannerUpdate(
      { state_name: "Running" },
      { state_name: "EnvironmentReady" },
      null
    ),
    {
      message: "当前战斗已结束，常驻窗口已就绪，可直接提交下一场。",
      kind: "ok",
    }
  );

  assert.deepEqual(
    resolveSessionBannerUpdate(
      { state_name: "Running", session: 3 },
      { state_name: "Finished", session: 3 },
      null
    ),
    {
      message: "第 3 场正在结算清理，稍候即可提交下一场。",
      kind: "ok",
    }
  );

  assert.deepEqual(
    resolveSessionBannerUpdate(
      { state_name: "Finished", session: 3 },
      { state_name: "EnvironmentReady", session: 3 },
      null
    ),
    {
      message: "第 3 场已结束，当前窗口已就绪，可直接提交下一场。",
      kind: "ok",
    }
  );

  assert.equal(
    resolveSessionBannerUpdate(
      { state_name: "EnvironmentReady", session: 3 },
      { state_name: "EnvironmentReady", session: 3 },
      null
    ),
    null
  );
});

test("resolveSessionBannerUpdate handles resident process exit", () => {
  assert.deepEqual(
    resolveSessionBannerUpdate(
      { state_name: "Running", session: 2 },
      { state: "stopped" },
      null
    ),
    { message: "常驻战斗窗口已关闭。", kind: "warn" }
  );

  assert.deepEqual(
    resolveSessionBannerUpdate(
      { state_name: "Running", session: 2 },
      null,
      null
    ),
    { message: "常驻战斗窗口已关闭。", kind: "warn" }
  );

  assert.deepEqual(
    resolveSessionBannerUpdate(null, { state: "stopped" }, 1),
    { message: "常驻战斗窗口已关闭。", kind: "warn" }
  );

  assert.equal(
    resolveSessionBannerUpdate(null, { state: "stopped" }, null),
    null
  );
});

const ROGUE_2_DESCRIPTOR = {
  id: "rogue_2",
  ui: {
    entry_defaults: null,
    operator_flags: [],
    preserve_empty_arrays: ["exploration/developments", "squad_buffs", "variations", "dice_roll"],
  },
};

const ROGUE_3_DESCRIPTOR = {
  id: "rogue_3",
  ui: { entry_defaults: null, operator_flags: [], preserve_empty_arrays: ["chaos"] },
};

test("tactical tools round-trip as a single selection in each supported topic", () => {
  for (const descriptor of [ROGUE_2_DESCRIPTOR, ROGUE_3_DESCRIPTOR, ROGUE_4_DESCRIPTOR, ROGUE_5_DESCRIPTOR, ROGUE_6_DESCRIPTOR]) {
    const state = createEmptyState(descriptor.id, descriptor);
    const tool = descriptor.id + "_active_tool_2";
    state.topic.active_tool = tool;
    const restored = loadSpecIntoState(buildSpec(state, descriptor), descriptor);
    assert.equal(restored.topic.active_tool, tool);
    restored.topic.active_tool = descriptor.id + "_active_tool_6";
    assert.equal(buildSpec(restored, descriptor).topic.active_tool, descriptor.id + "_active_tool_6");
    delete restored.topic.active_tool;
    assert.equal(buildSpec(restored, descriptor).topic?.active_tool, undefined);
  }
});

test("rogue_3 keeps selections local and replaces only the same chaos family", () => {
  const rows = [{ id: "x", family: "x" }, { id: "y", family: "x" }];
  assert.deepEqual(selectChaos(rows, ["x", "other"], rows[1], true), ["other", "y"]);
  const descriptor = ROGUE_3_DESCRIPTOR;
  const topic = {
    exploration: { grade: 9, normal_zone_visits: 3, developments: ["parent"] },
    chaos: ["rogue_3_chaos_6"], variations: ["variation_1"],
    temporary_operators: ["玫兰莎"], totem_effects: ["node_effect_R_E4_b"],
    active_tool: "rogue_3_active_tool_1",
  };
  const form = loadSpecIntoState({
    schema: "arkrogue-spec-v1", topic_id: "rogue_3", stage: "ro3_n_1_1",
    operators: ["芬"], topic,
  }, descriptor);
  assert.deepEqual(buildSpec(form, descriptor).topic, topic);
  const ext = { exploration: { developments: [{ id: "gate", enable_grade: 9, front: ["parent"] }] } };
  rogue3Renderer.onGradeChange(ext, form);
  assert.deepEqual(form.topic.exploration.developments, ["parent", "gate"]);
  form.topic.exploration.grade = 6;
  rogue3Renderer.onGradeChange(ext, form);
  assert.deepEqual(form.topic.exploration.developments, ["parent"]);
  assert.equal(createEmptyState("rogue_4", ROGUE_4_DESCRIPTOR).topic.chaos, undefined);
});

test("rogue_3 handles old imports, missing fronts and clearing the grade", () => {
  const extensions = { exploration: { developments: [
    { id: "gate3", enable_grade: 3, front: null },
    { id: "gate6", enable_grade: 6, front: ["parent"] },
    { id: "gate9", enable_grade: 9, front: ["parent"] },
  ] } };
  for (const form of [{}, { topic: {} }, { topic: { exploration: {} } }]) {
    rogue3Renderer.onGradeChange(extensions, form);
  }
  const legacy = { topic: { developments: ["parent"] } };
  rogue3Renderer.onGradeChange(extensions, legacy);
  assert.deepEqual(legacy.topic, { exploration: { developments: ["parent"] } });
  const form = loadSpecIntoState({
    topic_id: "rogue_3", stage: "ro3_n_1_1", operators: ["芬"],
    topic: { developments: ["parent"] },
  }, ROGUE_3_DESCRIPTOR);
  rogue3Renderer.onImport(form);
  form.topic.exploration.grade = 9;
  rogue3Renderer.onGradeChange(extensions, form);
  assert.deepEqual(form.topic.exploration.developments, ["parent", "gate3", "gate6", "gate9"]);
  delete form.topic.exploration.grade;
  rogue3Renderer.onGradeChange(extensions, form);
  assert.deepEqual(buildSpec(form, ROGUE_3_DESCRIPTOR).topic, { exploration: { developments: ["parent"] } });
  const conflict = { topic: { developments: ["parent"], exploration: { developments: [] } } };
  rogue3Renderer.onImport(conflict);
  assert.deepEqual(conflict.topic.developments, ["parent"]);
  assert.deepEqual(conflict.topic.exploration.developments, []);
});

test("map tiles cycle through all mutually exclusive box types and back to empty", () => {
  const boxes = ["trap_108_smbox", "trap_109_smrbox", "trap_110_smbbox"]
    .map((type) => ({ type, row: 5, col: 5, exclusive_group: "0:0:g1" }));
  let selected;
  for (const expected of [...boxes, undefined]) {
    const { current, next } = boxTileChoice(boxes, (box) => box === selected);
    assert.equal(current, selected);
    assert.equal(next, expected);
    selected = next;
  }
  assert.equal(boxTileChoice([boxes[0]], () => true).next, undefined);
});

test("rogue_2 round-trips mode, san, dice, squad buffs, variations and migrates developments", () => {
  const topic = {
    mode: "normal",
    exploration: { grade: 10, normal_zone_visits: 2, developments: ["parent"] },
    san: 70,
    dice_roll: [4, 6],
    battle_dice: "rogue_2_dice_battle1",
    squad_buffs: ["rogue_2_virtue_5"],
    variations: ["rogue_2_variation_2"],
    active_tool: "rogue_2_active_tool_1",
  };
  const form = loadSpecIntoState({
    schema: "arkrogue-spec-v1", topic_id: "rogue_2", stage: "ro2_n_1_1",
    operators: ["芬"], topic,
  }, ROGUE_2_DESCRIPTOR);
  assert.deepEqual(buildSpec(form, ROGUE_2_DESCRIPTOR).topic, topic);

  form.topic.san = 95;
  rogue2Renderer.onGradeChange({}, form);
  assert.equal(form.topic.san, 95);

  assert.deepEqual(parseDiceRollInput("4, 6, 99, abc", 6), {
    nums: [4, 6],
    invalid: ["99", "abc"],
    maxFaces: 6,
  });

  const legacy = loadSpecIntoState({
    topic_id: "rogue_2", stage: "ro2_n_1_1", operators: ["芬"],
    topic: { developments: ["parent"] },
  }, ROGUE_2_DESCRIPTOR);
  rogue2Renderer.onImport(legacy);
  assert.deepEqual(buildSpec(legacy, ROGUE_2_DESCRIPTOR).topic, { exploration: { developments: ["parent"] } });
});

test("rogue_2 isolates dice_roll invalid draft state per form instance", () => {
  class FakeNode {
    constructor(tag) {
      this.tag = tag;
      this.attrs = {};
      this.children = [];
      this.listeners = {};
      this.className = "";
      this.textContent = "";
      this.dataset = {};
    }
    setAttribute(k, v) { this.attrs[k] = v; }
    addEventListener(type, fn) { this.listeners[type] = fn; }
    append(...nodes) { this.children.push(...nodes); }
  }
  const prevDoc = globalThis.document;
  const prevNode = globalThis.Node;
  globalThis.Node = FakeNode;
  globalThis.document = {
    createElement: (tag) => new FakeNode(tag),
    createTextNode: (text) => text,
  };
  try {
    const field = { path: "/topic/dice_roll", label: "骰子点数序列", description: "" };
    const extensions = {
      exploration: {
        dice_battle_relics: [{ id: "rogue_2_dice_battle1", face_count: 6 }],
      },
    };
    const formA = createEmptyState("rogue_2", ROGUE_2_DESCRIPTOR);
    formA.topic.battle_dice = "rogue_2_dice_battle1";
    const renderedA = rogue2Renderer.renderField({
      field,
      currentValue: undefined,
      sourceRows: null,
      extensions,
      form: formA,
      onFormChange: () => {},
    });
    const inputA = renderedA.children.find((c) => c.tag === "input");
    inputA.listeners.change({ target: { value: "4, 99" } });
    assert.deepEqual(formA.topic.dice_roll, [4]);

    // 同一表单重渲染保留非法草稿文本。
    const rerenderedA = rogue2Renderer.renderField({
      field,
      currentValue: formA.topic.dice_roll,
      sourceRows: null,
      extensions,
      form: formA,
      onFormChange: () => {},
    });
    assert.equal(rerenderedA.children.find((c) => c.tag === "input").attrs.value, "4, 99");
    assert.equal(rerenderedA.children.find((c) => c.tag === "small").className, "field-error");

    // 切换主题再切回新建的表单 B 不应残留 formA 的非法草稿。
    const formB = createEmptyState("rogue_2", ROGUE_2_DESCRIPTOR);
    const renderedB = rogue2Renderer.renderField({
      field,
      currentValue: undefined,
      sourceRows: null,
      extensions,
      form: formB,
      onFormChange: () => {},
    });
    assert.equal(renderedB.children.find((c) => c.tag === "input").attrs.value, "");
    assert.equal(renderedB.children.find((c) => c.tag === "small").className, "");
  } finally {
    globalThis.document = prevDoc;
    globalThis.Node = prevNode;
  }
});

test("rogue_2 renders squad_buffs and variations with inline effect descriptions", () => {
  class FakeNode {
    constructor(tag) {
      this.tag = tag;
      this.attrs = {};
      this.children = [];
      this.listeners = {};
      this.className = "";
      this.textContent = "";
      this.dataset = {};
    }
    setAttribute(k, v) { this.attrs[k] = v; }
    addEventListener(type, fn) { this.listeners[type] = fn; }
    append(...nodes) { this.children.push(...nodes); }
  }
  const collectTexts = (node) => {
    if (node == null) return [];
    if (typeof node === "string") return [node];
    return [
      ...(node.textContent ? [node.textContent] : []),
      ...node.children.flatMap(collectTexts),
    ];
  };
  const prevDoc = globalThis.document;
  const prevNode = globalThis.Node;
  globalThis.Node = FakeNode;
  globalThis.document = {
    createElement: (tag) => new FakeNode(tag),
    createTextNode: (text) => text,
  };
  try {
    const form = createEmptyState("rogue_2", ROGUE_2_DESCRIPTOR);
    const rendered = rogue2Renderer.renderField({
      field: { path: "/topic/squad_buffs", label: "启示", description: "" },
      currentValue: ["rogue_2_virtue_1"],
      sourceRows: [
        {
          id: "rogue_2_virtue_1",
          name: "乌萨斯的怒号",
          description: "战斗开始后30秒内，所有敌人攻击力-30%，移动速度-30%",
          battle_effect: true,
        },
        {
          id: "rogue_2_virtue_3",
          name: "哥伦比亚的创想",
          description: "下次战斗结束时额外获得70点指挥等级经验（仅触发一次）",
          battle_effect: false,
        },
      ],
      extensions: {},
      form,
      onFormChange: () => {},
    });
    const texts = collectTexts(rendered);
    assert.ok(texts.includes("乌萨斯的怒号"));
    assert.ok(texts.includes("战斗开始后30秒内，所有敌人攻击力-30%，移动速度-30%"));
    assert.ok(texts.includes("仅探索"));
    assert.ok(texts.includes("下次战斗结束时额外获得70点指挥等级经验（仅触发一次）"));

    const extensions = {
      exploration: {
        san_ranges: [
          { sanMax: 100, description: "通明：无负面效果" },
          { sanMax: 99, description: "摇曳：部分事件变化" },
          { sanMax: 49, description: "暗淡：战斗压力上升" },
          { sanMax: 0, description: "寂灭：极端状态" },
        ],
        dice_battle_relics: [
          {
            id: "rogue_2_dice_battle1",
            name: "六面战斗骰子",
            face_count: 6,
            description: "部署后投掷骰子触发效果",
          },
        ],
      },
    };
    form.topic.exploration = { ...(form.topic.exploration || {}), grade: 10 };
    const sanDefault = rogue2Renderer.renderField({
      field: { path: "/topic/san", label: "灯火值", description: "灯火说明" },
      currentValue: undefined,
      sourceRows: [],
      extensions,
      form,
      onFormChange: () => {},
    });
    assert.ok(
      collectTexts(sanDefault).some((t) =>
        t.includes("当前生效：灯火 70（默认） · 摇曳：部分事件变化")
      )
    );

    const diceField = rogue2Renderer.renderField({
      field: { path: "/topic/battle_dice", label: "战斗骰子", description: "骰子说明" },
      currentValue: "rogue_2_dice_battle1",
      sourceRows: extensions.exploration.dice_battle_relics,
      extensions,
      form,
      onFormChange: () => {},
    });
    assert.ok(
      collectTexts(diceField).some((t) => t.includes("6 面 · 部署后投掷骰子触发效果"))
    );

    const rollWithoutDice = rogue2Renderer.renderField({
      field: { path: "/topic/dice_roll", label: "骰子点数序列", description: "" },
      currentValue: [3, 5],
      sourceRows: [],
      extensions,
      form,
      onFormChange: () => {},
    });
    assert.ok(
      collectTexts(rollWithoutDice).some((t) => t.includes("未选择战斗骰子"))
    );
  } finally {
    globalThis.document = prevDoc;
    globalThis.Node = prevNode;
  }
});

test("formatEmergencyDiffLines formats elite_desc, runes, spawns, and devices", () => {
  const lines = formatEmergencyDiffLines({
    elite_desc: "敌人的攻击力、防御力和生命值提升",
    rune_notes: ["全体敌人：生命 +30%，攻击 +20%"],
    enemies_added: [{ id: "e3", name: "精英怪", count: 2 }],
    enemies_removed: [{ id: "e2", name: "普通怪", count: 1 }],
    spawn_counts_changed: [{ id: "e1", name: "恐鱼", from_count: 2, to_count: 4 }],
    devices_added: [{ name: "紧急装置", count: 1 }],
  });
  assert.deepEqual(lines, [
    { label: "附加条件", text: "敌人的攻击力、防御力和生命值提升", strong: true },
    { label: "紧急词条", text: "全体敌人：生命 +30%，攻击 +20%" },
    { label: "新增出怪", text: "精英怪 ×2" },
    { label: "移除出怪", text: "普通怪" },
    { label: "出怪数量变化", text: "恐鱼（2→4）" },
    { label: "新增装置", text: "紧急装置" },
  ]);
  assert.deepEqual(formatEmergencyDiffLines(null), []);
});

const ROGUE_1_DESCRIPTOR = {
  id: "rogue_1",
  ui: {
    experimental: true,
    entry_defaults: null,
    preserve_empty_arrays: [
      "exploration/developments",
      "variations",
      "fusions",
      "capsules",
    ],
    operator_flags: [],
    supports_level_variants: false,
    auto_fill_zone_from_layer: true,
    supports_box_layout: true,
  },
};

test("rogue_1 round-trips mode, exploration, variations, fusions, capsules and migrates developments", () => {
  const topic = {
    mode: "normal",
    exploration: { grade: 15, zone_id: "zone_1", developments: ["outbuff_1"] },
    variations: ["variation_7"],
    fusions: ["variation_16"],
    capsules: ["rogue_1_capsule_6"],
    active_tool: "rogue_1_active_tool_1",
  };
  const form = loadSpecIntoState(
    {
      schema: "arkrogue-spec-v1",
      topic_id: "rogue_1",
      stage: "ro1_e_1_1",
      operators: ["芬"],
      topic,
    },
    ROGUE_1_DESCRIPTOR
  );
  assert.deepEqual(buildSpec(form, ROGUE_1_DESCRIPTOR).topic, topic);

  const legacy = loadSpecIntoState(
    {
      topic_id: "rogue_1",
      stage: "ro1_n_1_1",
      operators: ["芬"],
      topic: { developments: ["outbuff_1"] },
    },
    ROGUE_1_DESCRIPTOR
  );
  rogue1Renderer.onImport(legacy);
  assert.deepEqual(buildSpec(legacy, ROGUE_1_DESCRIPTOR).topic, {
    exploration: { developments: ["outbuff_1"] },
  });
});

test("applyAutoFillZoneFromLayer respects topic_schema exploration fields", () => {
  const extensions = {
    exploration: {
      zones: [
        { id: "zone_1", floor: 1, is_special: false, region_kind: "normal" },
        { id: "zone_2", floor: 2, is_special: false, region_kind: "normal" },
      ],
    },
  };
  const stageEntry = { stage_id: "ro1_n_2_1", layers: [2] };

  // rogue_1: 仅有 zone_id，无 normal_zone_visits
  const r1Descriptor = {
    ...ROGUE_1_DESCRIPTOR,
    topic_schema: {
      properties: {
        exploration: {
          properties: { grade: {}, zone_id: {}, developments: {} },
        },
      },
    },
  };
  const r1Form = createEmptyState("rogue_1", r1Descriptor);
  applyAutoFillZoneFromLayer(r1Form, stageEntry, r1Descriptor, extensions);
  assert.deepEqual(r1Form.topic.exploration, { zone_id: "zone_2" });

  // rogue_2: 同时支持 zone_id 和 normal_zone_visits
  const r2Descriptor = {
    id: "rogue_2",
    ui: { auto_fill_zone_from_layer: true },
    topic_schema: {
      properties: {
        exploration: {
          properties: { grade: {}, zone_id: {}, normal_zone_visits: {} },
        },
      },
    },
  };
  const r2Form = createEmptyState("rogue_2", r2Descriptor);
  applyAutoFillZoneFromLayer(r2Form, stageEntry, r2Descriptor, extensions);
  assert.deepEqual(r2Form.topic.exploration, {
    zone_id: "zone_2",
    normal_zone_visits: 2,
  });

  // rogue_3: 仅有 normal_zone_visits，无 zone_id
  const r3Descriptor = {
    id: "rogue_3",
    ui: { auto_fill_zone_from_layer: true },
    topic_schema: {
      properties: {
        exploration: {
          properties: { grade: {}, normal_zone_visits: {} },
        },
      },
    },
  };
  const r3Form = createEmptyState("rogue_3", r3Descriptor);
  applyAutoFillZoneFromLayer(r3Form, stageEntry, r3Descriptor, extensions);
  assert.deepEqual(r3Form.topic.exploration, { normal_zone_visits: 2 });

  // rogue_6: 同时支持 zone_id、region_kind、floor、zone_index、normal_zone_visits
  const r6Descriptor = {
    id: "rogue_6",
    ui: { auto_fill_zone_from_layer: true },
    topic_schema: {
      properties: {
        exploration: {
          properties: {
            grade: {},
            zone_id: {},
            region_kind: {},
            floor: {},
            zone_index: {},
            normal_zone_visits: {},
          },
        },
      },
    },
  };
  const r6Form = createEmptyState("rogue_6", r6Descriptor);
  applyAutoFillZoneFromLayer(r6Form, stageEntry, r6Descriptor, extensions);
  assert.deepEqual(r6Form.topic.exploration, {
    zone_id: "zone_2",
    region_kind: "normal",
    floor: 2,
    zone_index: 1,
    normal_zone_visits: 2,
  });
});

function withFakeDom(fn) {
  class FakeNode {
    constructor(tag) {
      this.tag = tag;
      this.attrs = {};
      this.children = [];
      this.listeners = {};
      this.className = "";
      this.textContent = "";
      this.dataset = {};
      this.value = "";
      this.checked = false;
    }
    setAttribute(k, v) {
      this.attrs[k] = v;
    }
    addEventListener(type, handler) {
      this.listeners[type] = handler;
    }
    append(...nodes) {
      this.children.push(...nodes);
    }
    replaceChildren(...nodes) {
      this.children = [...nodes];
    }
  }
  const collectTexts = (node) => {
    if (node == null) return [];
    if (typeof node === "string") return [node];
    return [
      ...(node.textContent ? [node.textContent] : []),
      ...node.children.flatMap(collectTexts),
    ];
  };
  const findAll = (node, predicate) => {
    if (!node || typeof node !== "object") return [];
    const hits = predicate(node) ? [node] : [];
    return [...hits, ...(node.children || []).flatMap((c) => findAll(c, predicate))];
  };
  const prevDoc = globalThis.document;
  const prevNode = globalThis.Node;
  globalThis.Node = FakeNode;
  globalThis.document = {
    activeElement: null,
    createElement: (tag) => new FakeNode(tag),
    createTextNode: (text) => text,
  };
  try {
    return fn({ FakeNode, collectTexts, findAll });
  } finally {
    globalThis.document = prevDoc;
    globalThis.Node = prevNode;
  }
}

test("rogue_6 renders utopia descriptions with single-select and exploration badges", () => {
  withFakeDom(({ collectTexts, findAll }) => {
    const form = createEmptyState("rogue_6", ROGUE_6_DESCRIPTOR);
    form.topic.exploration = { region_kind: "normal", grade: 3, developments: ["base"] };
    const variations = [
      { id: "variation_5", name: "“全知者盲区”", description: "每次移动后刷新节点", battle_effect: false },
      { id: "variation_1", name: "“巨人摇篮”", description: "我方攻击力提升", battle_effect: true },
    ];
    const rendered = rogue6Renderer.renderField({
      field: { path: "/topic/exploration/variations", label: "乌托邦", description: "" },
      currentValue: [],
      sourceRows: variations,
      extensions: {},
      form,
      filters: {},
      onFormChange: () => {},
    });
    const texts = collectTexts(rendered);
    assert.ok(texts.includes("我方攻击力提升"));
    assert.ok(texts.includes("每次移动后刷新节点"));
    assert.ok(texts.includes("仅探索"));
    assert.ok(texts.some((t) => t.includes("乌托邦仅在黑潭")));

    const cards = findAll(rendered, (n) => String(n.className || "").includes("effect-check-card"));
    assert.equal(cards.length, 2);
    // 战斗项置顶
    assert.ok(collectTexts(cards[0]).includes("“巨人摇篮”"));
    assert.ok(collectTexts(cards[1]).includes("“全知者盲区”"));

    // 单选互斥：勾选第二项应替换第一项
    const inputs = findAll(rendered, (n) => n.tag === "input");
    inputs[0].listeners.change({ target: { checked: true } });
    assert.deepEqual(form.topic.exploration.variations, ["variation_1"]);
    inputs[1].listeners.change({ target: { checked: true } });
    assert.deepEqual(form.topic.exploration.variations, ["variation_5"]);

    // 保密等级同步难度门槛节点
    const ext = {
      exploration: {
        grades: Array.from({ length: 10 }, (_, g) => ({ grade: g })),
        developments: [
          { id: "base", front: [] },
          { id: "gate3", front: ["base"], enable_grade: 3 },
          { id: "gate6", front: ["base"], enable_grade: 6 },
        ],
      },
    };
    form.topic.exploration.grade = 6;
    rogue6Renderer.onGradeChange(ext, form);
    assert.deepEqual(form.topic.exploration.developments, ["base", "gate3", "gate6"]);
  });
});

test("rogue_5 distinguishes battle vs exploration coppers, wrath, and writes temporary_operators as array", () => {
  withFakeDom(({ collectTexts, findAll }) => {
    const form = createEmptyState("rogue_5", ROGUE_5_DESCRIPTOR);
    form.relics = [{ id: "rogue_5_relic_explore_4", layer: "" }];
    form.topic.sky = { zone_type: "SP", sp_zone_node_type: "SKY" };

    const tempField = rogue5Renderer.renderField({
      field: { path: "/topic/temporary_operators", label: "残识支援干员", description: "" },
      currentValue: undefined,
      sourceRows: null,
      extensions: {},
      form,
      filters: {},
      onFormChange: () => {},
    });
    assert.ok(tempField);
    const tempInput = findAll(tempField, (n) => n.tag === "input")[0];
    tempInput.listeners.change({ target: { value: "维什戴尔" } });
    assert.deepEqual(form.topic.temporary_operators, ["维什戴尔"]);
    tempInput.listeners.change({ target: { value: "" } });
    assert.equal(form.topic.temporary_operators, undefined);

    const filters = { copper: "", copperBattleOnly: false };
    const coppers = [
      {
        group_id: "rogue_5_copper_E_23",
        name: "衡-钱盒底板",
        usage: "加入钱盒时，源石锭+2",
        base_id: "rogue_5_copper_E_23_a",
        variants_by_gild: { rogue_5_gild_1: "rogue_5_copper_E_23_b" },
        battle_effect: false,
      },
      {
        group_id: "rogue_5_copper_B_02",
        name: "厉-西廉贞",
        usage: "精英及领袖敌人生命值、攻击力+10%",
        base_id: "rogue_5_copper_B_02_a",
        variants_by_gild: { rogue_5_gild_1: "rogue_5_copper_B_02_b" },
        battle_effect: true,
      },
    ];
    const extensions = {
      exploration: {
        gilds: [{ id: "rogue_5_gild_1", name: "锈色", description: "经过节点源石锭+1", battle_effect: false }],
      },
    };
    const rendered = rogue5Renderer.renderField({
      field: { path: "/topic/copper/active_effects", label: "通宝与品相", description: "" },
      currentValue: [{ id: "rogue_5_copper_B_02_b", layer: 1 }],
      sourceRows: coppers,
      extensions,
      form,
      filters,
      onFormChange: () => {},
    });
    const isPickBtn = (n) => n.tag === "button" && String(n.className || "").split(" ").includes("pick-item");
    const pickButtons = findAll(rendered, isPickBtn);
    assert.equal(pickButtons.length, 2);
    assert.ok(collectTexts(pickButtons[0]).some((t) => t.includes("厉-西廉贞")));
    assert.ok(collectTexts(pickButtons[1]).includes("仅探索"));
    assert.ok(collectTexts(rendered).some((t) => t.includes("锈色（仅探索）")));

    // 开启“仅看战斗生效”过滤
    const toggle = findAll(rendered, (n) => n.tag === "input" && n.attrs.type === "checkbox")[0];
    toggle.listeners.change({ target: { checked: true } });
    const filteredButtons = findAll(rendered, isPickBtn);
    assert.equal(filteredButtons.length, 1);
    assert.ok(collectTexts(filteredButtons[0]).some((t) => t.includes("厉-西廉贞")));
  });
});

test("rogue_3 and rogue_4 render inline effect descriptions and exploration badges", () => {
  withFakeDom(({ collectTexts, findAll }) => {
    const r3Form = createEmptyState("rogue_3", ROGUE_3_DESCRIPTOR);
    const chaosNode = rogue3Renderer.renderField({
      field: { path: "/topic/chaos", label: "坍缩范式", description: "" },
      currentValue: [],
      sourceRows: [
        { id: "rogue_3_chaos_1", name: "去量化", description: "非战斗节点消耗增加", family: "rogue_3_chaos_1", battle_effect: false },
        { id: "rogue_3_chaos_6", name: "气压异常", description: "部署费用回复降低20%", family: "rogue_3_chaos_6", battle_effect: true },
      ],
      form: r3Form,
      onFormChange: () => {},
    });
    const chaosCards = findAll(chaosNode, (n) => String(n.className || "").includes("effect-check-card"));
    assert.ok(collectTexts(chaosCards[0]).includes("部署费用回复降低20%"));
    assert.ok(collectTexts(chaosCards[1]).includes("仅探索"));

    const r4Form = createEmptyState("rogue_4", ROGUE_4_DESCRIPTOR);
    const disasterNode = rogue4Renderer.renderField({
      field: { path: "/topic/disasters", label: "年代", description: "" },
      currentValue: [],
      sourceRows: [
        {
          group: "rogue_4_disaster_7",
          name: "哲学年代",
          battle_effect: false,
          levels: { 1: { id: "rogue_4_disaster_7_a", level: 1, level_name: "成型期", description: "仅探索" } },
        },
        {
          group: "rogue_4_disaster_6",
          name: "拥挤年代",
          battle_effect: true,
          levels: { 1: { id: "rogue_4_disaster_6_a", level: 1, level_name: "成型期", description: "可部署人数-1" } },
        },
      ],
      extensions: {},
      form: r4Form,
      filters: {},
      onFormChange: () => {},
    });
    const disasterGrid = findAll(disasterNode, (n) =>
      String(n.className || "").split(" ").includes("effect-check-grid")
    );
    assert.equal(disasterGrid.length, 1);
    const disasterCards = findAll(disasterNode, (n) =>
      String(n.className || "").includes("effect-check-card")
    );
    assert.ok(collectTexts(disasterCards[0]).includes("拥挤年代"));
    assert.ok(collectTexts(disasterCards[1]).includes("哲学年代"));
    assert.ok(collectTexts(disasterCards[1]).includes("仅探索"));
  });
});

test("rogue_4 merges duplicate portal zones into one option while preserving imported ids", () => {
  withFakeDom(({ findAll }) => {
    const form = createEmptyState("rogue_4", ROGUE_4_DESCRIPTOR);
    form.topic.exploration = { zone_id: "zone_portal_end_3" };
    const zones = [
      { id: "zone_1", name: "熔魂之始", label: "第 1 层 · 熔魂之始", floor: 1, is_portal: false },
      { id: "zone_2", name: "锻铁根须", label: "第 2 层 · 锻铁根须", floor: 2, is_portal: false },
      { id: "zone_portal_end_1", name: "诡谲断章", label: "诡谲断章 · 结局 1", floor: null, is_portal: true },
      { id: "zone_portal_end_3", name: "无终安息", label: "无终安息 · 结局 3", floor: null, is_portal: true },
      { id: "zone_portal_normal_1", name: "诡谲断章", label: "诡谲断章 · 常规 1", floor: null, is_portal: true },
      { id: "zone_portal_normal_2", name: "诡谲断章", label: "诡谲断章 · 常规 2", floor: null, is_portal: true },
    ];
    const rendered = rogue4Renderer.renderField({
      field: { path: "/topic/exploration/zone_id", label: "当前区域", description: "" },
      currentValue: "zone_portal_end_3",
      sourceRows: zones,
      extensions: {},
      form,
      filters: {},
      onFormChange: () => {},
    });
    const options = findAll(rendered, (n) => n.tag === "option");
    // 未指定 + 2 个普通层 + 1 个合并后的诡谲断章
    assert.equal(options.length, 4);
    const portalOpt = options[3];
    assert.equal(portalOpt.attrs.value, "zone_portal_normal_1");
    assert.equal(portalOpt.attrs.selected, "");
    assert.equal(portalOpt.textContent, "诡谲断章（特殊 / 传送区域）");

    const select = findAll(rendered, (n) => n.tag === "select")[0];
    select.listeners.change({ target: { value: "zone_2" } });
    assert.equal(form.topic.exploration.zone_id, "zone_2");
    assert.equal(form.topic.exploration.normal_zone_visits, 2);

    select.listeners.change({ target: { value: "zone_portal_normal_1" } });
    assert.equal(form.topic.exploration.zone_id, "zone_portal_normal_1");
  });
});

test("rogue_5 renders wrath in compact grid and advanced panel skips empty groups", () => {
  withFakeDom(({ FakeNode, collectTexts, findAll }) => {
    const form = createEmptyState("rogue_5", ROGUE_5_DESCRIPTOR);
    const wrathNode = rogue5Renderer.renderField({
      field: { path: "/topic/wrath", label: "岁时", description: "" },
      currentValue: [],
      sourceRows: [
        {
          group: "rogue_5_wrath_3",
          name: "仅探索岁时",
          battle_effect: false,
          pacified_battle_effect: false,
          levels: { 1: [{ id: "w3_1", level: 1, level_name: "朦胧", description: "探索效果", battle_effect: false }] },
        },
        {
          group: "rogue_5_wrath_1",
          name: "战斗岁时",
          battle_effect: true,
          pacified_battle_effect: true,
          levels: { 1: [{ id: "w1_1", level: 1, level_name: "朦胧", description: "战斗效果", battle_effect: true }] },
        },
      ],
      extensions: {},
      form,
      filters: {},
      onFormChange: () => {},
    });
    assert.equal(
      findAll(wrathNode, (n) => String(n.className || "").split(" ").includes("effect-check-grid")).length,
      1
    );
    const cards = findAll(wrathNode, (n) => String(n.className || "").includes("effect-check-card"));
    assert.equal(cards.length, 2);
    assert.ok(collectTexts(cards[0]).includes("战斗岁时"));
    assert.ok(collectTexts(cards[1]).includes("仅探索"));

    // 当一个分组内所有字段均条件隐藏返回 null 时，advancedPanel 不应生成空折叠面板
    const container = new FakeNode("div");
    const descriptor = {
      ...ROGUE_5_DESCRIPTOR,
      fields: [
        { path: "/topic/exploration/grade", label: "请君入园", group: "探索与成长", source: "exploration.grades", description: "" },
        { path: "/topic/temporary_operators", label: "残识支援干员", group: "空分组测试", source: null, description: "" },
      ],
      topic_schema: {
        properties: {
          exploration: { properties: { grade: { type: "integer" } } },
          temporary_operators: { type: "array" },
        },
      },
    };
    renderAdvancedPanel(container, {
      topicDescriptor: descriptor,
      catalogExtensions: { exploration: { grades: [{ grade: 0 }] } },
      operatorsCatalog: [],
      relicsCatalog: [],
      stageDetail: null,
      validation: null,
      filters: {},
      form,
      openAccordions: new Set(),
      onToggleAccordion: () => {},
      onFormChange: () => {},
    });
    const summaries = findAll(container, (n) => n.tag === "summary").map((n) => n.textContent);
    assert.ok(summaries.includes("主题参数 · 探索与成长"));
    assert.ok(!summaries.includes("主题参数 · 空分组测试"));
  });
});

test("rogue_6 blackflow_group guides user to pick a stage when stageId is empty", () => {
  withFakeDom(({ collectTexts, findAll }) => {
    const form = createEmptyState("rogue_6", ROGUE_6_DESCRIPTOR);
    form.topic.exploration = { main_weather_id: "rogue_6_weather_1_a", in_weather: true };
    const extensions = {
      exploration: {
        main_weathers: [
          { id: "rogue_6_weather_1_a", name: "黑流地脉", enables_fields: ["/topic/blackflow_group"] },
        ],
      },
    };
    const rendered = rogue6Renderer.renderField({
      field: { path: "/topic/blackflow_group", label: "黑流地脉出怪组", description: "" },
      currentValue: undefined,
      sourceRows: null,
      extensions,
      form,
      filters: {},
      onFormChange: () => {},
      stageDetail: null,
      validation: null,
    });
    const input = findAll(rendered, (n) => n.tag === "input")[0];
    assert.ok(String(input.placeholder || input.attrs.placeholder || "").includes("请先选择关卡"));
    assert.ok(collectTexts(rendered).some((t) => t.includes("选关后此处将切换为")));
  });
});

test("relics-panel orders battle relics first and supports battle-only filter", () => {
  withFakeDom(({ FakeNode, collectTexts, findAll }) => {
    const container = new FakeNode("div");
    const form = createEmptyState("rogue_6", ROGUE_6_DESCRIPTOR);
    const relicsCatalog = [
      { id: "r_exp", name: "探索藏品", description: "获得源石锭+5", battle_effect: false, inputs: {} },
      { id: "r_bat", name: "战斗藏品", description: "我方攻击力+20%", battle_effect: true, inputs: {} },
    ];
    let battleOnly = false;
    renderRelicsPanel(container, {
      squads: [],
      relicsCatalog,
      filterText: "",
      battleOnly,
      form,
      onFilterChange: () => {},
      onBattleOnlyChange: (v) => {
        battleOnly = v;
      },
      onFormChange: () => {},
    });
    const isPickBtn = (n) => n.tag === "button" && String(n.className || "").split(" ").includes("pick-item");
    const initialItems = findAll(container, isPickBtn);
    assert.equal(initialItems.length, 2);
    assert.ok(collectTexts(initialItems[0]).some((t) => t.includes("战斗藏品")));
    assert.ok(collectTexts(initialItems[1]).includes("仅探索"));

    renderRelicsPanel(container, {
      squads: [],
      relicsCatalog,
      filterText: "",
      battleOnly: true,
      form,
      onFilterChange: () => {},
      onBattleOnlyChange: () => {},
      onFormChange: () => {},
    });
    const filteredItems = findAll(container, isPickBtn);
    assert.equal(filteredItems.length, 1);
    assert.ok(collectTexts(filteredItems[0]).some((t) => t.includes("战斗藏品")));
  });
});
