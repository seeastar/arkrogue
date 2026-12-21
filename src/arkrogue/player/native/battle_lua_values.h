#pragma once

#include "battle_state_view.h"
#include "configuration.h"

extern "C" {
#include "lua.h"
#include "lauxlib.h"
}

namespace ark {
// Lua 的 pcall 可以捕获错误，首次中止的原因与快照仍须保留。
template<class Snapshot>
int AbortTick(lua_State* L, std::optional<std::string>& reason, Snapshot snapshot) {
    if (!reason) {
        std::size_t length = 0;
        const char* text = luaL_checklstring(L, 1, &length);
        reason.emplace(text, length);
        snapshot();
    }
    return luaL_error(L, "battle aborted");
}

inline void PushParameter(lua_State* L, const LuaParameter& param) {
    const auto& value = param.value;
    if (auto* object = std::get_if<LuaParameter::Object>(&value)) {
        lua_newtable(L);
        for (auto& [key, child] : *object) {
            lua_pushlstring(L, key.data(), key.size());
            PushParameter(L, child);
            lua_rawset(L, -3);
        }
    } else if (auto* array = std::get_if<LuaParameter::Array>(&value)) {
        lua_newtable(L);
        lua_Integer index = 1;
        for (auto& child : *array) {
            PushParameter(L, child);
            lua_rawseti(L, -2, index++);
        }
    } else if (auto* text = std::get_if<std::string>(&value)) {
        lua_pushlstring(L, text->data(), text->size());
    } else if (auto* integer = std::get_if<std::int64_t>(&value)) {
        lua_pushinteger(L, *integer);
    } else if (auto* number = std::get_if<double>(&value)) {
        lua_pushnumber(L, *number);
    } else if (auto* flag = std::get_if<bool>(&value)) {
        lua_pushboolean(L, *flag);
    } else {
        lua_pushnil(L);
    }
}

inline void PushTile(lua_State* L, const BattleStateView::TileState& tile) {
    lua_newtable(L);
    lua_pushinteger(L, tile.row);
    lua_setfield(L, -2, "row");
    lua_pushinteger(L, tile.col);
    lua_setfield(L, -2, "col");
    lua_pushstring(L, tile.key.c_str());
    lua_setfield(L, -2, "tile_key");
    lua_pushstring(L, tile.buildable.c_str());
    lua_setfield(L, -2, "buildable_type");
    lua_pushboolean(L, tile.deployable);
    lua_setfield(L, -2, "deployable_now");
    if (tile.occupant) {
        lua_pushinteger(L, *tile.occupant);
        lua_setfield(L, -2, "occupant_uid");
    }
    lua_newtable(L);
    lua_Integer index = 1;
    for (auto& effect : tile.effects) {
        lua_pushstring(L, effect.c_str());
        lua_rawseti(L, -2, index++);
    }
    lua_setfield(L, -2, "effects");
}
}  // namespace ark
