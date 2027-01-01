#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>

// Diagnostic used only when the Windows loader stops before the first IPC byte.
int main(void) {
    HANDLE pipe = GetStdHandle(STD_INPUT_HANDLE);
    DWORD written;
    if (!WriteFile(pipe, "R", 1, &written, NULL)) return 1;
    const char *modules[] = {
        "advapi32.dll", "vcruntime140.dll", "vcruntime140_1.dll", "ucrtbase.dll",
        "user32.dll", "ole32.dll", "comctl32.dll", "oleacc.dll", "oleaut32.dll",
        "ws2_32.dll", "bcrypt.dll", "SDL3.dll"
    };
    for (size_t i = 0; i < ARRAYSIZE(modules); ++i) {
        char message[64] = {0};
        snprintf(message, sizeof(message), "loading %s", modules[i]);
        if (!WriteFile(pipe, message, sizeof(message), &written, NULL)) return 2;
        HMODULE module = LoadLibraryExA(modules[i], NULL,
                                      LOAD_LIBRARY_SEARCH_APPLICATION_DIR | LOAD_LIBRARY_SEARCH_SYSTEM32);
        if (!module) {
            DWORD error = GetLastError();
            snprintf(message, sizeof(message), "failed %s error %lu", modules[i], error);
            if (!WriteFile(pipe, message, sizeof(message), &written, NULL)) return 3;
        }
    }
    return 0;
}
