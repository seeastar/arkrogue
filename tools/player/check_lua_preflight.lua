-- 使用圆石技艺研究编队。成功时只执行一次部署、一次撤退，再主动结束战斗。
function main()
    local id = "char_4152_morphs"
    local other = "char_1035_wisdel"
    local card = assert(api.card(id))
    local initial = api.can_deploy(card.card_uid, 5, 3)
    assert(initial.cost == api.cost() and initial.required_cost == card.cost)
    assert(initial.card_in_hand and initial.tile_buildable)
    assert(initial.reason == "insufficient_cost" and not initial.ok)
    assert(api.can_skill(id).reason == "unit_not_found")
    assert(api.can_deploy(id, -1, 3).reason == "invalid_tile")

    api.wait_cost(card.cost)
    local cost, limit, frame = api.cost(), api.remaining_deploy_limit(), api.frame()
    for i = 1, 3 do
        local ready = api.can_deploy(id, 5, 3)
        assert(ready.ok and ready.reason == "ok" and not ready.occupant_uid)
        assert(ready.cost == cost and ready.remaining_deploy_limit == limit)
        assert(api.frame() == frame and not api.unit(id))
    end
    local uid = assert(api.deploy(id, 5, 3, "down"))
    api.wait_frames(1)
    local blocked = api.can_deploy(other, 5, 3)
    assert(not blocked.ok and not blocked.tile_buildable)
    assert(blocked.occupant_uid == uid and blocked.occupant_id == id)

    local unit = assert(api.unit(uid))
    for i = 1, 3 do
        local skill = api.can_skill(uid)
        assert(skill.sp == unit.sp and skill.max_sp == unit.max_sp)
        assert(skill.skill_state == unit.skill_state)
        assert(skill.ok == (skill.can_trigger_skill or skill.can_retrigger_skill))
        assert(not skill.ok and skill.reason == "skill_not_ready")
    end
    assert(api.withdraw(uid))
    api.wait_frames(2)
    local cooldown = api.can_deploy(id, 5, 3)
    assert(not cooldown.ok and cooldown.reason == "card_not_ready")
    assert(cooldown.respawn_remaining_seconds > 0)
    api.abort("preflight_passed")
end
