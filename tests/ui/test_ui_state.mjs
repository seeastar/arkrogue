import assert from "node:assert/strict";
import test from "node:test";

import {
  buildSpec,
  createEmptyState,
  loadSpecIntoState,
  resolveSessionBannerUpdate,
} from "../../src/arkrogue/ui/static/state.js";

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

const MOCK_ROGUE_4_DESCRIPTOR = {
  id: "rogue_4",
  ui: {
    experimental: true,
    entry_defaults: null,
    preserve_empty_arrays: ["exploration/developments"],
    operator_flags: [
      {
        key: "fragment_carrier",
        label: "构想携带者",
        target: "topic:fragment/carry_operators",
      },
    ],
  },
};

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

test("custom topic descriptor round-trips cleanly without cross-topic leakage", () => {
  const r6Empty = createEmptyState("rogue_6", ROGUE_6_DESCRIPTOR);
  assert.equal(r6Empty.entry.hp, 8);

  const input = {
    schema: "arkrogue-spec-v1",
    topic_id: "rogue_4",
    stage: "ro4_n_1_1",
    operators: [{ id: "char_a" }, { id: "char_b" }],
    topic: {
      exploration: { developments: [] },
      fragment: { carry_operators: ["char_b"] },
    },
  };

  const form = loadSpecIntoState(input, MOCK_ROGUE_4_DESCRIPTOR);
  assert.equal(form.entry.hp, "");
  assert.equal(form.entry.gold, "");
  assert.equal(form.operators[0].flags.fragment_carrier, false);
  assert.equal(form.operators[1].flags.fragment_carrier, true);

  const output = buildSpec(form, MOCK_ROGUE_4_DESCRIPTOR);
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
