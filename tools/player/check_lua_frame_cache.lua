-- 圆石技艺四人编队，凛御银灰携带三技能。验证查询、操作和跨帧读取。
local checks = {}
when("window", function()
    checks[#checks + 1] = api.frame()
    return false
end, function() error("unexpected trigger") end, {
    min_frame = 30, max_frame = 40, poll_interval = 5,
})

function main()
    local id = "char_1045_svash2"
    local start = api.frame()
    local calls = 0
    assert(api.wait_until("poll", function()
        assert(api.frame() == start + calls * 5)
        calls = calls + 1
        return calls == 3
    end, { poll_interval = 5 }))
    api.wait_frame(46)
    assert(table.concat(checks, ",") == "30,35,40")

    api.wait_frame(94)
    local before = api.cost()
    assert(not api.unit(id) and api.can_deploy(id, 5, 8).ok)
    local uid = assert(api.deploy(id, 5, 8, "left"))
    assert(api.cost() < before and not api.can_deploy(id, 5, 8).ok)
    local saved = assert(api.unit(uid))
    assert(saved.id == id and not api.can_skill(uid).ok)
    api.wait_frames(1)
    assert(saved.hp == api.unit(uid).hp and saved.hp > 0)
    local fields = {}
    for key, value in pairs(saved) do fields[key] = value end
    assert(fields.instance_uid == uid and fields.row == 5 and fields.col == 8)
    assert(fields.skill_active == false and type(fields.attack_range_tiles) == "table")
    assert(fields.max_hp >= fields.hp and fields.sp == api.can_skill(uid).sp)

    assert(api.wait_until("ready", function() return api.can_skill(uid).ok end,
        { timeout_seconds = 20 }))
    assert(not api.unit(uid).skill_active)
    assert(api.skill(uid))
    local skill = api.can_skill(uid)
    assert(skill.skill_state == api.unit(uid).skill_state)
    assert(api.unit(uid).skill_active or not skill.ok)
    api.wait_frames(2)
    local departing = assert(api.unit(uid))
    assert(api.withdraw(uid))
    assert(not api.can_skill(uid).ok)
    api.wait_frames(2)
    assert(not api.unit(uid) and departing.atk == nil)
    api.abort("frame_cache_passed")
end
