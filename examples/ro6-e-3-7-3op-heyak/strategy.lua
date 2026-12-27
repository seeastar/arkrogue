-- 固定帧操轴：复刻 14.3（种子 34567）win 0/1（0 永久损失、0 阵亡）
local AXIS = {
    { f = 2, kind = "deploy", id = "char_2027_wang", r = 2, c = 9, dir = "up", reason = "部署 char_2027_wang" },
    { f = 573, kind = "deploy", id = "char_4027_heyak", r = 1, c = 8, dir = "up", reason = "部署 char_4027_heyak" },
    { f = 947, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 8, dir = "left", reason = "望S2铺子 early_block (5,8)" },
    { f = 1143, kind = "deploy", id = "char_1052_kalts2", r = 3, c = 9, dir = "left", reason = "部署 char_1052_kalts2" },
    { f = 1261, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 8, dir = "left", reason = "望S2铺子 alt_line (5,8)" },
    { f = 1323, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 6, dir = "left", reason = "望S2铺子 alt_line (5,6)" },
    { f = 1385, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 9, dir = "left", reason = "望S2铺子 alt_line (5,9)" },
    { f = 1413, kind = "skill", id = "char_4027_heyak", reason = "char_4027_heyak 开启第1次技能" },
    { f = 1447, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 8, dir = "left", reason = "望S2铺子 alt_line (5,8)" },
    { f = 1743, kind = "skill", id = "char_1052_kalts2", reason = "char_1052_kalts2 开启第1次技能" },
    { f = 1789, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 8, dir = "left", reason = "望S2铺子 alt_line (5,8)" },
    { f = 1931, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 9, dir = "left", reason = "望S2铺子 alt_line (5,9)" },
    { f = 1993, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 8, dir = "left", reason = "望S2铺子 alt_line (5,8)" },
    { f = 2109, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 8, dir = "left", reason = "望S2铺子 alt_line (5,8)" },
    { f = 2171, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 5, dir = "left", reason = "望S2铺子 enemy_1080_sotidp_2_adj (5,5)" },
    { f = 2385, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 6, dir = "left", reason = "望S2铺子 alt_line (5,6)" },
    { f = 2770, kind = "deploy", id = "token_10068_kalts2_mtship", r = 1, c = 7, dir = "right", reason = "部署战术锚点" },
    { f = 2789, kind = "deploy", id = "char_4027_heyak", r = 1, c = 8, dir = "up", reason = "凯尔希S3再部署 char_4027_heyak" },
    { f = 2791, kind = "deploy", id = "char_2027_wang", r = 2, c = 9, dir = "up", reason = "char_2027_wang 重部署" },
    { f = 2817, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 8, dir = "left", reason = "望S2铺子 alt_line (5,8)" },
    { f = 2879, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 6, dir = "left", reason = "望S2铺子 alt_line (5,6)" },
    { f = 2941, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 8, dir = "left", reason = "望S2铺子 alt_line (5,8)" },
    { f = 3003, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 6, dir = "left", reason = "望S2铺子 alt_line (5,6)" },
    { f = 3065, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 9, dir = "left", reason = "望S2铺子 alt_line (5,9)" },
    { f = 3127, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 8, dir = "left", reason = "望S2铺子 alt_line (5,8)" },
    { f = 3183, kind = "skill", id = "char_4027_heyak", reason = "char_4027_heyak 开启第1次技能" },
    { f = 3351, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 8, dir = "left", reason = "望S2铺子 alt_line (5,8)" },
    { f = 3413, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 9, dir = "left", reason = "望S2铺子 alt_line (5,9)" },
    { f = 3485, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 8, dir = "left", reason = "望S2铺子 alt_line (5,8)" },
    { f = 3695, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 6, dir = "left", reason = "望S2铺子 burst_3600 (5,6)" },
    { f = 3757, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 9, dir = "left", reason = "望S2铺子 burst_3600 (5,9)" },
    { f = 4342, kind = "skill", id = "char_1052_kalts2", reason = "char_1052_kalts2 开启第1次技能" },
    { f = 4567, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 8, dir = "left", reason = "望S2铺子 burst_4550 (5,8)" },
    { f = 4629, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 9, dir = "left", reason = "望S2铺子 burst_4550 (5,9)" },
    { f = 4691, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 9, dir = "left", reason = "望S2铺子 burst_4550 (5,9)" },
    { f = 4929, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 6, dir = "left", reason = "望S2铺子 burst_4550 (5,6)" },
    { f = 4989, kind = "deploy", id = "token_10068_kalts2_mtship", r = 3, c = 9, dir = "left", reason = "部署战术锚点" },
    { f = 5008, kind = "deploy", id = "char_2027_wang", r = 2, c = 9, dir = "up", reason = "char_2027_wang 重部署" },
    { f = 5008, kind = "deploy", id = "char_4027_heyak", r = 1, c = 8, dir = "up", reason = "char_4027_heyak 重部署" },
    { f = 5009, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 6, dir = "left", reason = "望S2铺子 burst_4550 (5,6)" },
    { f = 5071, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 9, dir = "left", reason = "望S2铺子 burst_4550 (5,9)" },
    { f = 5133, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 9, dir = "left", reason = "望S2铺子 burst_4550 (5,9)" },
    { f = 5195, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 9, dir = "left", reason = "望S2铺子 burst_4550 (5,9)" },
    { f = 5257, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 8, dir = "left", reason = "望S2铺子 burst_late (5,8)" },
    { f = 5319, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 8, dir = "left", reason = "望S2铺子 burst_late (5,8)" },
    { f = 5381, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 8, dir = "left", reason = "望S2铺子 burst_late (5,8)" },
    { f = 5459, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 8, dir = "left", reason = "望S2铺子 burst_late (5,8)" },
    { f = 5463, kind = "skill", id = "char_4027_heyak", reason = "char_4027_heyak 开启第1次技能" },
    { f = 5693, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 8, dir = "left", reason = "望S2铺子 burst_late (5,8)" },
    { f = 5911, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 9, dir = "left", reason = "望S2铺子 burst_late (5,9)" },
    { f = 5973, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 8, dir = "left", reason = "望S2铺子 burst_late (5,8)" },
    { f = 6363, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 8, dir = "left", reason = "望S2铺子 burst_late (5,8)" },
    { f = 6425, kind = "deploy", id = "token_10064_wang_stone1", r = 5, c = 8, dir = "left", reason = "望S2铺子 burst_late (5,8)" },
}

local function find_card_uid(id)
    for _, c in ipairs(api.cards() or {}) do
        if c.in_hand and c.ready_to_spawn and c.id == id then
            return c.card_uid
        end
    end
    return nil
end

function main()
    for i, st in ipairs(AXIS) do
        if api.frame() < st.f then
            api.wait_until("wait_f_" .. i, function()
                return api.frame() >= st.f
            end, { timeout_seconds = 320, poll_interval = 1 })
        end
        if st.kind == "deploy" then
            local ref = st.id
            if string.find(st.id, "token_") then
                local cid = find_card_uid(st.id)
                if not cid then
                    api.wait_until("wait_tok_" .. i, function()
                        cid = find_card_uid(st.id)
                        return cid ~= nil
                    end, { timeout_seconds = 10, poll_interval = 1 })
                end
                ref = cid or st.id
            end
            local chk = api.can_deploy(ref, st.r, st.c)
            if not (chk and chk.ok) then
                api.wait_until("wait_can_dep_" .. i, function()
                    if string.find(st.id, "token_") then
                        local cid = find_card_uid(st.id)
                        if cid then ref = cid end
                    end
                    local c2 = api.can_deploy(ref, st.r, st.c)
                    return c2 ~= nil and c2.ok
                end, { timeout_seconds = 10, poll_interval = 1 })
            end
            local uid, ec, em = api.deploy(ref, st.r, st.c, st.dir, { reason = st.reason })
            if not uid then
                api.log(string.format("FAIL #%d f=%d (want %d) deploy %s (%d,%d) err=%s %s", i, api.frame(), st.f, st.id, st.r, st.c, tostring(ec), tostring(em)))
            end
        elseif st.kind == "skill" then
            local chk = api.can_skill(st.id)
            if not (chk and chk.ok) then
                api.wait_until("wait_can_sk_" .. i, function()
                    local c2 = api.can_skill(st.id)
                    return c2 ~= nil and c2.ok
                end, { timeout_seconds = 10, poll_interval = 1 })
            end
            local ok, err = api.skill(st.id, { reason = st.reason })
            if not ok then
                api.log(string.format("FAIL #%d f=%d (want %d) skill %s err=%s", i, api.frame(), st.f, st.id, tostring(err)))
            end
        end
    end
    api.wait_until("battle_end", function()
        return api.remaining_enemies() <= 0
    end, { timeout_seconds = 320, poll_interval = 10 })
end
