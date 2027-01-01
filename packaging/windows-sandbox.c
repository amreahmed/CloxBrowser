// Native Windows CI passes the staged browser executable. Use the same
// private launcher as the desktop, with the test harness as the IPC peer.
#define CLOX_SANDBOX_PROBE
#include "../clox_desktop/sandbox_windows.c"
#include <stdlib.h>
#include <string.h>

static bool send_frame(uint64_t id, const char *text) {
    unsigned long length = (unsigned long)strlen(text);
    unsigned long header = _byteswap_ulong(length);
    return clox_sandbox_send(id, &header, sizeof(header)) && clox_sandbox_send(id, text, length);
}

static bool receive_frame(uint64_t id, const char *expected) {
    char body[65536];
    unsigned long header;
    if (!clox_sandbox_receive(id, &header, sizeof(header))) return false;
    unsigned long length = _byteswap_ulong(header);
    if (length >= sizeof(body) || !clox_sandbox_receive(id, body, length)) return false;
    body[length] = 0;
    return strstr(body, expected) != NULL;
}

static bool confined(Child *child) {
    PROCESS_MITIGATION_DYNAMIC_CODE_POLICY code = {0};
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits;
    JOBOBJECT_BASIC_UI_RESTRICTIONS ui;
    return restricted(child->process, NULL) &&
        GetProcessMitigationPolicy(child->process, ProcessDynamicCodePolicy, &code, sizeof(code)) &&
        code.ProhibitDynamicCode &&
        QueryInformationJobObject(child->job, JobObjectExtendedLimitInformation, &limits, sizeof(limits), NULL) &&
        limits.BasicLimitInformation.ActiveProcessLimit == 1 &&
        limits.ProcessMemoryLimit == 256 * 1024 * 1024 &&
        QueryInformationJobObject(child->job, JobObjectBasicUIRestrictions, &ui, sizeof(ui), NULL) &&
        ui.UIRestrictionsClass == JOB_OBJECT_UILIMIT_ALL;
}

int wmain(int argc, WCHAR **argv) {
    if (argc == 3 && !lstrcmpW(argv[2], L"--startup")) {
        uint64_t probe = spawn_image(argv[1]);
        if (!probe) return 1;
        char name[64];
        while (clox_sandbox_receive(probe, name, sizeof(name)))
            fprintf(stderr, "Startup: %.64s\n", name);
        DWORD code;
        Child *app = lookup(probe);
        if (WaitForSingleObject(app->process, 3000) == WAIT_OBJECT_0 && GetExitCodeProcess(app->process, &code))
            fprintf(stderr, "Startup probe status 0x%08lx\n", code);
        clox_sandbox_stop(probe);
        return 0;
    }
    if (argc != 2 || clox_sandbox_secure()) return 1;
    uint64_t id = spawn_image(argv[1]);
    if (!id) {
        fputs("AppContainer launch failed. Check restricted package read and execute access.\n", stderr);
        return 1;
    }
    Child *child = lookup(id);
    if (!confined(child)) {
        fputs("Missing AppContainer, mitigation or job restriction.\n", stderr);
        return 1;
    }
    if (!send_frame(id, "{\"secure\":false,\"policy\":{}}") ||
        !send_frame(id, "<p>Test</p><script>document.title='WinRenderer';"
                        "setTimeout(() => { document.title='Timer'; }, 100);</script>") ||
        !receive_frame(id, "[]") ||
        !send_frame(id, "{\"storage\":{\"local\":[],\"session\":[]},\"bodies\":[]}") ||
        !receive_frame(id, "\"WinRenderer\"") || !clox_sandbox_alive(id)) {
        fputs("Active Blood renderer did not respond under AppContainer.\n", stderr);
        return 1;
    }
    HANDLE exited;
    HANDLE self = GetCurrentProcess();
    if (!DuplicateHandle(self, child->process, self, &exited, SYNCHRONIZE, FALSE, 0)) return 1;
    clox_sandbox_stop(id);
    bool stopped = WaitForSingleObject(exited, 3000) == WAIT_OBJECT_0;
    CloseHandle(exited);
    if (!stopped || clox_sandbox_alive(id) || send_frame(id, "reader")) return 1;
    puts("Passed AppContainer confinement, active renderer IPC and lifecycle checks.");
    return 0;
}
