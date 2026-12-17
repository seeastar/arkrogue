// Standalone C++ verification of the embedded Lua 5.4 sandbox and instruction hook.
extern "C" {
#include "lauxlib.h"
#include "lua.h"
#include "lualib.h"
}

#include <cstring>
#include <iostream>
#include <string>

namespace {
void LimitHook(lua_State* L, lua_Debug*) {
    luaL_error(L, "instruction_limit_exceeded");
}

lua_State* OpenSandbox() {
    lua_State* L = luaL_newstate();
    luaL_requiref(L, "_G", luaopen_base, 1);
    lua_pop(L, 1);
    luaL_requiref(L, LUA_MATHLIBNAME, luaopen_math, 1);
    lua_pop(L, 1);
    luaL_requiref(L, LUA_STRLIBNAME, luaopen_string, 1);
    lua_pop(L, 1);
    luaL_requiref(L, LUA_TABLIBNAME, luaopen_table, 1);
    lua_pop(L, 1);
    luaL_requiref(L, LUA_COLIBNAME, luaopen_coroutine, 1);
    lua_pop(L, 1);
    luaL_requiref(L, LUA_UTF8LIBNAME, luaopen_utf8, 1);
    lua_pop(L, 1);
    for (const char* forbidden : {"dofile", "loadfile", "load", "collectgarbage", "rawequal"}) {
        lua_pushnil(L);
        lua_setglobal(L, forbidden);
    }
    return L;
}

int Fail(const char* msg) {
    std::cerr << "Lua sandbox check failed: " << msg << "\n";
    return 1;
}
}  // namespace

int main() {
    lua_State* L = OpenSandbox();
    if (!L) return Fail("cannot create Lua state");

    // 1. Verify dangerous globals are absent
    const char* check_globals =
        "assert(io == nil and os == nil and package == nil and debug == nil)\n"
        "assert(dofile == nil and loadfile == nil and load == nil)\n"
        "assert(math.floor(3.7) == 3 and type(coroutine.create) == 'function')\n";
    if (luaL_dostring(L, check_globals) != LUA_OK) {
        std::string err = lua_tostring(L, -1);
        lua_close(L);
        return Fail(err.c_str());
    }

    // 2. Verify infinite loop is interrupted by instruction limit hook
    lua_sethook(L, LimitHook, LUA_MASKCOUNT, 5000);
    const int status = luaL_dostring(L, "while true do end");
    lua_sethook(L, nullptr, 0, 0);
    if (status == LUA_OK) {
        lua_close(L);
        return Fail("infinite loop was not interrupted");
    }
    const char* err = lua_tostring(L, -1);
    if (!err || std::strstr(err, "instruction_limit_exceeded") == nullptr) {
        lua_close(L);
        return Fail("unexpected error for infinite loop");
    }
    lua_pop(L, 1);

    // 3. Verify syntax error is caught cleanly
    if (luaL_loadstring(L, "function broken( end") == LUA_OK) {
        lua_close(L);
        return Fail("syntax error was not detected");
    }
    lua_close(L);
    std::cout << "Native Lua 5.4 sandbox: OK\n";
    return 0;
}
