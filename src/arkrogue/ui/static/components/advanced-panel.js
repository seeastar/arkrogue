import { clear, el } from "./dom.js";
import {
  ENUM_LABELS,
  getCurrentGradeMeta,
  getNestedValue,
  lookupSchema,
  makeSearchableList,
  optionValueAndLabel,
  resolveCatalogSource,
  setNestedValue,
} from "./topics/helpers.js";
import { getTopicRenderer } from "./topics/index.js";

function renderTopicField(
  field,
  topicDescriptor,
  topicSchema,
  topicRenderer,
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
  const schema = lookupSchema(topicSchema, field.path) || {};
  const currentValue = getNestedValue(form.topic, field.path);
  const sourceRows = resolveCatalogSource(extensions, field.source);
  const helpText = field.description || "";

  if (field.path === "/topic/active_tool") {
    const tools = sourceRows || [];
    const selected = tools.find((item) => item.id === currentValue);
    return el(
      "label",
      { className: "field", style: "grid-column: 1 / -1;" },
      el("span", { text: field.label }),
      el("select", {
        onChange: (event) => {
          setNestedValue(form.topic, field.path, event.target.value);
          onFormChange();
        },
      }, [
        el("option", { value: "", selected: !currentValue, text: "不携带" }),
        ...tools.map((item) => el("option", {
          value: item.id,
          selected: item.id === currentValue,
          text: item.name + " ×" + item.count,
        })),
      ]),
      el("small", { text: tools.length ? selected?.description || helpText : "请运行 setup 更新战术道具目录。" })
    );
  }

  const custom = topicRenderer?.renderField?.({
    field,
    schema,
    currentValue,
    sourceRows,
    extensions,
    form,
    filters,
    onFormChange,
    stageDetail,
    validation,
  });
  if (custom !== undefined) {
    return custom;
  }

  // 难度等级（声明式文案 + 主题渲染器联动回调）
  if (field.path === "/topic/exploration/grade" && sourceRows) {
    const gradeRows = extensions?.exploration?.grade_details || sourceRows;
    const selectedGrade = getCurrentGradeMeta(extensions, form);
    const gradeTitle = topicDescriptor?.ui?.grade_label || field.label;
    const gradePrefix = topicDescriptor?.ui?.grade_prefix || "难度";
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
              topicRenderer?.onGradeChange?.(extensions, form);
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
                  : g.disaster_phase
                    ? ` · 年代：${g.disaster_phase}`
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
        ? (() => {
            const tags = [];
            if (selectedGrade.weather_phase) {
              tags.push(`实托邦阶段：${selectedGrade.weather_phase}`);
            } else if (selectedGrade.wrath_phase) {
              tags.push(`岁时阶段：${selectedGrade.wrath_phase}`);
            } else if (selectedGrade.disaster_phase) {
              tags.push(`年代阶段：${selectedGrade.disaster_phase}`);
            }
            if (selectedGrade.overweight_tier) {
              tags.push(`思维负担：${selectedGrade.overweight_tier}`);
            }
            if (selectedGrade.relic_dev_level) {
              tags.push(`多元奇物：${selectedGrade.relic_dev_level}`);
            }
            const tagText = tags.length > 0 ? `（${tags.join(" · ")}）` : "";
            const extraDesc =
              Array.isArray(selectedGrade.buff_desc) && selectedGrade.buff_desc.length > 0
                ? `｜${selectedGrade.buff_desc.join("；")}`
                : "";
            const body = selectedGrade.description
              ? `：${selectedGrade.description}${extraDesc}`
              : extraDesc
                ? `：${extraDesc.slice(1)}`
                : "：无额外特殊规则词条（具体敌方数值修正见右侧进场前状态确认）。";
            return el("div", {
              className: "info-note",
              text: `${gradePrefix} ${selectedGrade.grade}${tagText}${body}`,
            });
          })()
        : null
    );
  }

  // 数组多选（成长树支持一键全选）
  if (schema.type === "array" && sourceRows) {
    const selected = Array.isArray(currentValue) ? currentValue : [];
    const allowSelectAll = field.path === "/topic/exploration/developments";
    const currentGrade = Number(
      getCurrentGradeMeta(extensions, form)?.grade ?? form.topic?.exploration?.grade ?? 0
    );
    const allValues = sourceRows
      .filter(
        (row) =>
          !allowSelectAll ||
          row?.enable_grade == null ||
          currentGrade >= Number(row.enable_grade)
      )
      .map((row) => optionValueAndLabel(row)[0]);

    const header = el(
      "div",
      { className: "row-inline", style: "justify-content:space-between;" },
      el("span", {
        className: "muted",
        text: `${field.label}（已选 ${selected.length} / ${sourceRows.length}${
          allowSelectAll ? "；浅色项为仅探索节点，悬停查看详情" : ""
        }）`,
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

    return el(
      "div",
      { className: "form-stack", style: "grid-column: 1 / -1;" },
      header,
      el(
        "div",
        { className: "chip-list" },
        sourceRows.map((row) => {
          const [val, label] = optionValueAndLabel(row);
          const checked = selected.includes(val);
          const gateLocked =
            row?.enable_grade != null && currentGrade < Number(row.enable_grade);
          const exploreOnly = allowSelectAll && row?.battle_effect === false;
          const displayLabel =
            row?.enable_grade != null ? `${label}（难度≥${row.enable_grade}）` : label;
          const frontTip =
            Array.isArray(row.front_names) && row.front_names.length > 0
              ? `前置：${row.front_names.join(" / ")}`
              : "";
          const scopeTip = exploreOnly ? "仅探索（无单场战斗属性加成）" : "";
          const gateTip = gateLocked ? "当前难度未达门槛，战斗中不生效" : "";
          const tip =
            [row.description, scopeTip, frontTip, gateTip].filter(Boolean).join(" · ") ||
            displayLabel;
          return el(
            "label",
            {
              className: `chip check-row${exploreOnly ? " is-exploration-only" : ""}`,
              title: tip,
              style: gateLocked ? "opacity: 0.65;" : "",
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
            el("span", { text: displayLabel })
          );
        })
      )
    );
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
  const topicRenderer = getTopicRenderer(topicDescriptor?.id || form.topicId);

  const hiddenPaths = new Set(["/topic/is_hunting", "/topic/variant"]);
  for (const flag of topicDescriptor?.ui?.operator_flags || []) {
    if (typeof flag.target === "string" && flag.target.startsWith("topic:")) {
      hiddenPaths.add("/topic/" + flag.target.slice(6));
    }
  }

  // 按 topicDescriptor.fields 分组动态渲染主题扩展（所有主题统一管线）
  const fields = topicDescriptor?.fields || [];
  const topicSchema = topicDescriptor?.topic_schema || {};
  const grouped = new Map();
  for (const field of fields) {
    if (hiddenPaths.has(field.path)) {
      continue;
    }
    const group = field.group || "主题扩展";
    if (!grouped.has(group)) grouped.set(group, []);
    grouped.get(group).push(field);
  }

  for (const [groupName, groupFields] of grouped.entries()) {
    const grid = el("div", { className: "form-grid" });
    let renderedCount = 0;
    for (const field of groupFields) {
      const node = renderTopicField(
        field,
        topicDescriptor,
        topicSchema,
        topicRenderer,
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
        renderedCount += 1;
      }
    }
    if (renderedCount === 0) {
      continue;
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
  const autoEntryDefaults = topicDescriptor?.ui?.entry_defaults === null;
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
          placeholder:
            key === "initial_cost"
              ? "留空沿用原版"
              : autoEntryDefaults
                ? "按难度取值 " +
                  (catalogExtensions?.exploration?.grades?.[form.topic?.exploration?.grade ?? 0]?.entry?.[key] ?? "")
                : "",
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
