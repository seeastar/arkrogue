import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import { rogue4Renderer } from "../../src/arkrogue/ui/static/components/topics/rogue-4.js";
import { resolveEffectiveVariant, resolveMapDisplay } from "../../src/arkrogue/ui/static/components/stage-picker.js";
import {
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
  for (const descriptor of [ROGUE_4_DESCRIPTOR, ROGUE_5_DESCRIPTOR, ROGUE_6_DESCRIPTOR]) {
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

test("tactical tools round-trip as a single selection in each supported topic", () => {
  for (const descriptor of [ROGUE_4_DESCRIPTOR, ROGUE_5_DESCRIPTOR, ROGUE_6_DESCRIPTOR]) {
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
