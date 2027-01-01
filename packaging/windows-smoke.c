// Run from the staged Windows package in an isolated CI desktop.
// Only send window messages to the new child process. No global input hooks.
#define COBJMACROS
#define _WIN32_WINNT 0x0A00
#include <windows.h>
#include <oleacc.h>
#include <shellscalingapi.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>

static PROCESS_INFORMATION browser;
static HWND window;
static const WCHAR mixed[] = L"Nadia \u2014 \u0645\u0631\u062D\u0628\u0627 \U0001F6A2";
static const WCHAR *expected_text = L"Nadia";

static BOOL CALLBACK find_window(HWND candidate, LPARAM unused) {
    (void)unused;
    DWORD pid;
    WCHAR title[32];
    GetWindowThreadProcessId(candidate, &pid);
    if (pid != browser.dwProcessId || !IsWindowVisible(candidate)) return TRUE;
    if (!GetWindowTextW(candidate, title, 32) || wcscmp(title, L"Clox")) return TRUE;
    window = candidate;
    return FALSE;
}

static bool ready(void) {
    EnumWindows(find_window, 0);
    return window != NULL;
}

static bool wait_for(bool (*condition)(void), const char *label) {
    for (int i = 0; i < 200; ++i) {
        if (WaitForSingleObject(browser.hProcess, 0) != WAIT_TIMEOUT) break;
        if (condition()) {
            printf("Passed %s\n", label);
            return true;
        }
        Sleep(50);
    }
    fprintf(stderr, "Failed %s\n", label);
    return false;
}

static bool accessible(bool focused, LONG expected_role, const WCHAR *expected_name) {
    IAccessible *client = NULL;
    HRESULT hr = AccessibleObjectFromWindow(window, OBJID_CLIENT, &IID_IAccessible, (void **)&client);
    if (hr != S_OK) return false;
    VARIANT item = {0}, role = {0};
    BSTR name = NULL, selection = NULL, value = NULL;
    hr = focused ? IAccessible_get_accFocus(client, &item) : IAccessible_get_accSelection(client, &item);
    bool matches = hr == S_OK && item.vt == VT_I4 && item.lVal > 0 &&
        IAccessible_get_accRole(client, item, &role) == S_OK && role.vt == VT_I4 &&
        role.lVal == expected_role &&
        IAccessible_get_accName(client, item, &name) == S_OK && name &&
        !wcscmp(name, expected_name);
    if (matches && expected_role == ROLE_SYSTEM_TEXT) {
        matches = IAccessible_get_accValue(client, item, &value) == S_OK &&
                  value && !wcscmp(value, expected_text) &&
                  IAccessible_get_accDescription(client, item, &selection) == S_OK &&
                  selection && !wcscmp(selection, expected_text);
    }
    SysFreeString(name);
    SysFreeString(selection);
    SysFreeString(value);
    VariantClear(&item);
    VariantClear(&role);
    IAccessible_Release(client);
    return matches;
}

static bool selected_tab(void) { return accessible(false, ROLE_SYSTEM_PAGETAB, L"Ferry (17)"); }
static bool boarded(void) { return accessible(false, ROLE_SYSTEM_PAGETAB, L"Ferry (18)"); }
static bool focused_tab(void) { return accessible(true, ROLE_SYSTEM_PAGETAB, L"Ferry (17)"); }
static bool selected_text(void) { return accessible(true, ROLE_SYSTEM_TEXT, L"Passenger name"); }

static bool key(UINT vk, bool down) {
    DWORD owner;
    if (!GetWindowThreadProcessId(window, &owner) || owner != browser.dwProcessId) return false;
    LPARAM info = 1 | (MapVirtualKeyW(vk, MAPVK_VK_TO_VSC) << 16);
    if (!down) info |= 0xc0000000;
    DWORD_PTR result;
    return SendMessageTimeoutW(window, down ? WM_KEYDOWN : WM_KEYUP, vk, info,
                               SMTO_ABORTIFHUNG, 3000, &result) != 0;
}

static bool ctrl(UINT vk) {
    return key(VK_CONTROL, true) && key(vk, true) && key(vk, false) && key(VK_CONTROL, false);
}

static DWORD before_copy;
static bool copied(void) {
    if (GetClipboardSequenceNumber() == before_copy || !OpenClipboard(NULL)) return false;
    HANDLE data = GetClipboardData(CF_UNICODETEXT);
    const WCHAR *text = data ? GlobalLock(data) : NULL;
    bool matches = text && !wcscmp(text, expected_text);
    if (text) GlobalUnlock(data);
    CloseClipboard();
    return matches;
}

static bool copy_selection(void) {
    before_copy = GetClipboardSequenceNumber();
    return ctrl('C') && wait_for(copied, "Ctrl+C clipboard text");
}

static bool seed_clipboard(void) {
    // A non-null owner is required after EmptyClipboard. Keep keyboard focus on Clox.
    HWND owner = CreateWindowW(L"STATIC", L"", 0, 0, 0, 0, 0, HWND_MESSAGE, NULL, NULL, NULL);
    if (!owner) return false;
    HGLOBAL data = GlobalAlloc(GMEM_MOVEABLE, sizeof(mixed));
    void *buffer = data ? GlobalLock(data) : NULL;
    bool transferred = false;
    if (buffer) {
        CopyMemory(buffer, mixed, sizeof(mixed));
        GlobalUnlock(data);
        if (OpenClipboard(owner)) {
            transferred = EmptyClipboard() && SetClipboardData(CF_UNICODETEXT, data);
            CloseClipboard();
        }
    }
    if (data && !transferred) GlobalFree(data);
    DestroyWindow(owner);
    return transferred;
}

static HMONITOR destination;
static UINT destination_dpi;
static RECT bounds;

static BOOL CALLBACK next_monitor(HMONITOR monitor, HDC dc, LPRECT rect, LPARAM original_dpi) {
    (void)dc;
    UINT x, y;
    if (FAILED(GetDpiForMonitor(monitor, MDT_EFFECTIVE_DPI, &x, &y))) return FALSE;
    if (!destination && x != (UINT)original_dpi) {
        destination = monitor;
        destination_dpi = x;
        bounds = *rect;
    }
    return TRUE;
}

static bool migrated(void) {
    return MonitorFromWindow(window, MONITOR_DEFAULTTONULL) == destination &&
           GetDpiForWindow(window) == destination_dpi && selected_text();
}

static bool check_migration(UINT initial_dpi) {
    if (!EnumDisplayMonitors(NULL, NULL, next_monitor, initial_dpi)) return false;
    if (!destination) {
        puts("Skipped monitor migration (no second display with a different DPI)");
        return true;
    }
    printf("Moving from %u to %u DPI\n", initial_dpi, destination_dpi);
    if (!SetWindowPos(window, NULL, bounds.left, bounds.top, 0, 0, SWP_NOSIZE | SWP_NOZORDER)) return false;
    return wait_for(migrated, "destination DPI and retained selection") &&
           key(VK_F6, true) && key(VK_F6, false) && wait_for(focused_tab, "MSAA focus after migration");
}

static bool check_window(bool online) {
    if (!wait_for(ready, "Clox window") || !wait_for(selected_tab, "MSAA selected tab")) return false;
    UINT dpi = GetDpiForWindow(window);
    RECT client, frame;
    if (!dpi || !GetClientRect(window, &client) || !GetWindowRect(window, &frame)) return false;
    printf("Client %ld x %ld at %u DPI\n", client.right, client.bottom, dpi);
    if (client.right != MulDiv(960, dpi, 96) || client.bottom != MulDiv(720, dpi, 96)) return false;
    if (!SetWindowPos(window, NULL, 0, 0, frame.right - frame.left - 128,
                      frame.bottom - frame.top - 96, SWP_NOMOVE | SWP_NOZORDER)) return false;
    RECT resized;
    if (!GetClientRect(window, &resized) || resized.right != client.right - 128 ||
        resized.bottom != client.bottom - 96) return false;
    if (!key(VK_TAB, true) || !key(VK_TAB, false) ||
        !wait_for(selected_text, "MSAA focused field, name and selection after resize")) return false;
    if (!copy_selection() || !wait_for(seed_clipboard, "Unicode clipboard input")) return false;
    expected_text = mixed;
    if (!ctrl('V') || !ctrl('A') ||
        !wait_for(selected_text, "Ctrl+V and Ctrl+A mixed Unicode field value and selection") ||
        !copy_selection()) return false;
    if (online) {
        // Only the active site's click handler advances the count and changes the title.
        if (!key(VK_TAB, true) || !key(VK_TAB, false) ||
            !key(VK_RETURN, true) || !key(VK_RETURN, false) ||
            !wait_for(boarded, "online script updated the selected tab")) return false;
    } else if (!check_migration(dpi)) return false;
    PostMessageW(window, WM_CLOSE, 0, 0);
    DWORD code;
    return WaitForSingleObject(browser.hProcess, 5000) == WAIT_OBJECT_0 &&
           GetExitCodeProcess(browser.hProcess, &code) && code == 0;
}

int main(int argc, char **argv) {
    WCHAR command[128] = L"clox-browser.exe fixtures\\manifest.html";
    if (argc > 2) return 1;
    if (argc == 2) {
        char *end;
        unsigned long port = strtoul(argv[1], &end, 10);
        if (*end || !port || port > 65535) return 1;
        if (swprintf_s(command, ARRAYSIZE(command),
                       L"clox-browser.exe --private http://127.0.0.1:%lu/manifest.html", port) < 0) return 1;
    }
    SetThreadDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    if (FAILED(CoInitialize(NULL))) return 1;
    STARTUPINFOW startup = {0};
    startup.cb = sizeof(startup);
    SetEnvironmentVariableW(L"CLOX_ACCESSIBILITY", L"1");
    if (!CreateProcessW(L".\\clox-browser.exe", command, NULL, NULL, FALSE, 0,
                        NULL, NULL, &startup, &browser)) {
        fprintf(stderr, "Cannot launch Clox, error %lu\n", GetLastError());
        CoUninitialize();
        return 1;
    }
    bool ok = check_window(argc == 2);
    if (WaitForSingleObject(browser.hProcess, 0) == WAIT_TIMEOUT) TerminateProcess(browser.hProcess, 1);
    CloseHandle(browser.hThread);
    CloseHandle(browser.hProcess);
    CoUninitialize();
    return ok ? 0 : 1;
}
