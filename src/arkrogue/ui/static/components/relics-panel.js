import { clear, el } from "./dom.js";

function relicHintTags(relicMeta) {
  const inputs = relicMeta?.inputs || {};
  const tags = [];
  if (inputs.counter) tags.push(`可调层数·${inputs.counter}`);
  if (inputs.binding) tags.push("绑定干员增益");
  if (inputs.random_target) tags.push("可指定随机目标");
  if (inputs.zone_into_buff) tags.push("需填入区次数");
  if (inputs.inventory) tags.push("关联零件库存");
  return tags;
}

function renderRelicPickList(ui, ctx) {
  const { relicsCatalog, filterText, battleOnly, form, onFormChange } = ctx;
  const query = (filterText || "").trim().toLowerCase();
  const filtered = (relicsCatalog || []).filter((r) => {
    if (battleOnly && r.battle_effect === false) return false;
    if (!query) return true;
    return `${r.name} ${r.description || ""} ${r.id}`.toLowerCase().includes(query);
  });
  const ordered = [
    ...filtered.filter((r) => r.battle_effect !== false),
    ...filtered.filter((r) => r.battle_effect === false),
  ];

  clear(ui.pickList);
  if (ordered.length === 0) {
    ui.pickList.append(el("div", { className: "empty-note", text: "无匹配藏品" }));
    return;
  }
  const selectedCounts = new Map();
  for (const item of form.relics || []) {
    selectedCounts.set(item.id, (selectedCounts.get(item.id) || 0) + 1);
  }
  for (const relic of ordered.slice(0, 80)) {
    const tags = relicHintTags(relic);
    const count = selectedCounts.get(relic.id) || 0;
    const exploreOnly = relic.battle_effect === false;
    ui.pickList.append(
      el(
        "button",
        {
          type: "button",
          className: `pick-item${count > 0 ? " is-selected" : ""}${
            exploreOnly ? " is-exploration-only" : ""
          }`,
          title: `${relic.name} (${relic.id})${relic.description ? `\n${relic.description}` : ""}`,
          onClick: () => {
            form.relics.push({ id: relic.id, layer: "" });
            onFormChange();
          },
        },
        el(
          "span",
          { className: "pick-item-title" },
          el("span", {
            text: count > 0 ? `+ ${relic.name}（已选 ×${count}）` : `+ ${relic.name}`,
          }),
          exploreOnly
            ? el("span", {
                className: "badge badge-muted",
                style: "margin-left:6px;",
                text: "仅探索",
              })
            : null
        ),
        relic.description
          ? el("span", { className: "pick-item-desc", text: relic.description })
          : null,
        tags.length
          ? el("span", { className: "pick-item-meta", text: tags.join(" · ") })
          : null
      )
    );
  }
}

function formatSquadOptionLabel(squad, nameCounts) {
  const count = nameCounts.get(squad.name) || 0;
  if (count <= 1) return squad.name;
  const levelMap = { 0: "初始", 1: "一阶", 2: "二阶", 3: "三阶" };
  const levelTag =
    squad.band_level != null && levelMap[squad.band_level]
      ? `（${levelMap[squad.band_level]}）`
      : "";
  const desc = String(squad.description || "").replace(/\s+/g, " ").trim();
  const brief = desc.length > 34 ? `${desc.slice(0, 34)}…` : desc;
  return brief ? `${squad.name}${levelTag} — ${brief}` : `${squad.name}${levelTag} (${squad.id})`;
}

function renderSquadAndSelectedRelics(ui, ctx) {
  const { squads, relicsCatalog, form, onFormChange } = ctx;

  clear(ui.squadBox);
  const nameCounts = new Map();
  for (const s of squads || []) {
    nameCounts.set(s.name, (nameCounts.get(s.name) || 0) + 1);
  }
  const selectedSquad = (squads || []).find((s) => s.id === form.squad);
  ui.squadBox.append(
    el(
      "div",
      { className: "form-stack", style: "margin-bottom:14px;" },
      el(
        "label",
        { className: "field", dataset: { specPath: "/squad" } },
        el("span", { text: "所选分队" }),
        el(
          "select",
          {
            onChange: (e) => {
              form.squad = e.target.value || null;
              onFormChange();
            },
          },
          [
            el("option", { value: "", selected: !form.squad, text: "不携带分队" }),
            ...(squads || []).map((s) =>
              el("option", {
                value: s.id,
                selected: form.squad === s.id,
                title: s.description || s.id,
                text: formatSquadOptionLabel(s, nameCounts),
              })
            ),
          ]
        )
      ),
      selectedSquad?.description
        ? el("div", { className: "info-note", text: selectedSquad.description })
        : null
    )
  );

  clear(ui.selectedChips);
  if (form.relics.length === 0) {
    ui.selectedChips.append(el("div", { className: "muted", text: "尚未携带藏品。" }));
    return;
  }
  form.relics.forEach((item, idx) => {
    const meta = (relicsCatalog || []).find((r) => r.id === item.id || r.name === item.id);
    const counterDesc = meta?.inputs?.counter || null;
    const layerMax = meta?.inputs?.layer_max ?? null;
    const showLayerInput = Boolean(counterDesc) || (item.layer !== "" && item.layer != null);
    const layerTitle = counterDesc
      ? layerMax != null
        ? `${counterDesc}（0–${layerMax}，留空默认 1）`
        : `${counterDesc}（留空默认 1）`
      : "藏品层数（留空默认 1）";
    const tags = relicHintTags(meta);
    const exploreOnly = meta?.battle_effect === false;

    ui.selectedChips.append(
      el(
        "div",
        {
          className: `chip${exploreOnly ? " is-exploration-only" : ""}`,
          dataset: { specPath: `/relics/${idx}` },
          title: meta?.description
            ? `${meta.name}：${meta.description}`
            : item.id,
        },
        el("span", { text: meta ? meta.name : item.id }),
        exploreOnly
          ? el("span", { className: "badge badge-muted", text: "仅探索" })
          : null,
        tags.length
          ? el("span", { className: "badge badge-info", text: tags.join(" · ") })
          : null,
        showLayerInput
          ? el("input", {
              type: "number",
              min: 0,
              ...(layerMax != null ? { max: layerMax } : {}),
              placeholder: layerMax != null ? `0–${layerMax}` : "层数",
              dataset: { specPath: `/relics/${idx}/layer` },
              title: layerTitle,
              value: item.layer ?? "",
              onChange: (e) => {
                item.layer = e.target.value === "" ? "" : Number(e.target.value);
                onFormChange();
              },
            })
          : null,
        el("button", {
          type: "button",
          className: "btn-icon",
          "aria-label": `移除 ${meta ? meta.name : item.id}`,
          text: "✕",
          onClick: () => {
            form.relics.splice(idx, 1);
            onFormChange();
          },
        })
      )
    );
  });
}

export function renderRelicsPanel(container, ctx) {
  let ui = container._relicsUi;
  if (!ui) {
    let composing = false;
    const squadBox = el("div");
    const searchInput = el("input", {
      type: "search",
      placeholder: "按名称或效果关键词搜索藏品，点击添加（战斗生效置顶）",
      "aria-label": "搜索藏品",
    });
    const battleOnlyCheckbox = el("input", {
      type: "checkbox",
      checked: Boolean(ctx.battleOnly),
    });
    const battleOnlyLabel = el(
      "label",
      { className: "check-row filter-toggle-label" },
      battleOnlyCheckbox,
      el("span", { text: "仅看战斗生效" })
    );
    const pickList = el("div", { className: "pick-list", style: "max-height:190px;" });
    const selectedChips = el("div", { className: "chip-list" });

    ui = { squadBox, searchInput, battleOnlyCheckbox, pickList, selectedChips, latestCtx: ctx };
    container._relicsUi = ui;

    const applyFilter = () => {
      ui.latestCtx.onFilterChange(searchInput.value);
      renderRelicPickList(ui, {
        ...ui.latestCtx,
        filterText: searchInput.value,
        battleOnly: battleOnlyCheckbox.checked,
      });
    };
    battleOnlyCheckbox.addEventListener("change", () => {
      ui.latestCtx.onBattleOnlyChange?.(battleOnlyCheckbox.checked);
      renderRelicPickList(ui, {
        ...ui.latestCtx,
        filterText: searchInput.value,
        battleOnly: battleOnlyCheckbox.checked,
      });
    });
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
      squadBox,
      el("div", { className: "search-row filter-toggle-row" }, searchInput, battleOnlyLabel),
      pickList,
      selectedChips
    );
  }

  ui.latestCtx = ctx;
  if (document.activeElement !== ui.searchInput && ui.searchInput.value !== (ctx.filterText || "")) {
    ui.searchInput.value = ctx.filterText || "";
  }
  ui.battleOnlyCheckbox.checked = Boolean(ctx.battleOnly);
  renderSquadAndSelectedRelics(ui, ctx);
  renderRelicPickList(ui, ctx);
}
