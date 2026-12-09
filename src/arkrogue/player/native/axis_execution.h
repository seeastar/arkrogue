#pragma once

#include "axis_clock.h"
#ifndef NOMINMAX
#define NOMINMAX
#endif
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>

namespace ark::axis_execution {

struct Mode { bool headless; int speed; };

inline Mode RequestedMode() noexcept {
    // Private per-child intent, not evidence. The normal launcher does not inherit
    // this key from the user's environment. Only runs with a measured Null renderer qualify.
    static const Mode mode = []() noexcept {
        wchar_t value[4]{};
        const auto n = GetEnvironmentVariableW(L"ARKROGUE_AXIS_HEADLESS_SPEED", value, 4);
        if (!n) return Mode{false, 1};
        return Mode{true, n == 1 && (value[0] == L'1' || value[0] == L'2') ? value[0] - L'0' : 0};
    }();
    return mode;
}

struct WindowEvidence { bool present = false, visible = false; };

inline BOOL CALLBACK CheckPlayerWindow(HWND window, LPARAM context) {
    DWORD pid = 0;
    GetWindowThreadProcessId(window, &pid);
    wchar_t name[64]{};
    if (pid == GetCurrentProcessId() && GetClassNameW(window, name, 64) &&
            lstrcmpW(name, L"UnityWndClass") == 0) {
        auto& evidence = *reinterpret_cast<WindowEvidence*>(context);
        evidence.present = true;
        if (IsWindowVisible(window) && !IsIconic(window)) evidence.visible = true;
    }
    return TRUE;
}

inline WindowEvidence ReadPlayerWindow() noexcept {
    WindowEvidence evidence;
    EnumThreadWindows(GetCurrentThreadId(), &CheckPlayerWindow, reinterpret_cast<LPARAM>(&evidence));
    return evidence;
}

}  // namespace ark::axis_execution
