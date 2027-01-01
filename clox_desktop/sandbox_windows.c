#define _WIN32_WINNT 0x0a00
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <objbase.h>
#include <sddl.h>
#include <stdbool.h>
#include <stdint.h>

#ifdef CLOX_SANDBOX_PROBE
#include <stdio.h>
#define LAUNCH_ERROR(stage) fprintf(stderr, "%s failed (Win32 %lu)\n", stage, GetLastError())
#else
#define LAUNCH_ERROR(stage) ((void)0)
#endif

// Each navigation gets a fresh low-privilege AppContainer SID. Register it
// for startup only, then remove its empty profile before sending web content.
typedef struct {
    uint64_t id;
    HANDLE channel, process, job;
} Child;

enum { MAX_CHILDREN = 256, IO_TIMEOUT_MS = 2000 };
static Child children[MAX_CHILDREN];
static uint64_t serial;
static SRWLOCK lock = SRWLOCK_INIT;
static HANDLE renderer;

// Test effective permissions. Windows Server 2025 rejects the
// TokenIsLessPrivilegedAppContainer query. Give Everyone both test rights,
// ordinary packages bit 1 and restricted packages bit 2. Only an LPAC
// receives bit 2 alone. This descriptor never grants access to a real object.
static bool low_privilege(HANDLE token) {
    PCWSTR rules = L"O:SYG:SYD:(A;;0x3;;;WD)(A;;0x1;;;S-1-15-2-1)(A;;0x2;;;S-1-15-2-2)";
    PSECURITY_DESCRIPTOR descriptor;
    if (!ConvertStringSecurityDescriptorToSecurityDescriptorW(rules, SDDL_REVISION_1, &descriptor, NULL))
        return false;
    HANDLE identity;
    BOOL allowed = FALSE;
    DWORD granted = 0;
    if (DuplicateToken(token, SecurityIdentification, &identity)) {
        GENERIC_MAPPING mapping = {0};
        PRIVILEGE_SET privileges;
        DWORD bytes = sizeof(privileges);
        if (!AccessCheck(descriptor, identity, MAXIMUM_ALLOWED, &mapping, &privileges,
                         &bytes, &granted, &allowed)) allowed = FALSE;
        CloseHandle(identity);
    }
    LocalFree(descriptor);
    return allowed && granted == 2;
}

static bool restricted(HANDLE process, PSID expected) {
    HANDLE token;
    if (!OpenProcessToken(process, TOKEN_QUERY | TOKEN_DUPLICATE, &token)) return false;
    DWORD contained = 0, size;
    TOKEN_GROUPS caps = {0};
    union {
        TOKEN_APPCONTAINER_INFORMATION info;
        BYTE bytes[sizeof(TOKEN_APPCONTAINER_INFORMATION) + SECURITY_MAX_SID_SIZE];
    } identity;
    bool low = low_privilege(token);
    bool valid = GetTokenInformation(token, TokenIsAppContainer, &contained, sizeof(contained), &size) &&
        contained && low && GetTokenInformation(token, TokenCapabilities, &caps, sizeof(caps), &size) &&
        caps.GroupCount == 0 &&
        GetTokenInformation(token, TokenAppContainerSid, &identity, sizeof(identity), &size) &&
        identity.info.TokenAppContainer && (!expected || EqualSid(identity.info.TokenAppContainer, expected));
#ifdef CLOX_SANDBOX_PROBE
    if (!valid && expected)
        fprintf(stderr, "Verify token failed (Win32 %lu, container %lu, LPAC %d, capabilities %lu)\n",
                GetLastError(), contained, low, caps.GroupCount);
#endif
    CloseHandle(token);
    return valid;
}

bool clox_sandbox_secure(void) {
    BOOL assigned = FALSE;
    HANDLE pipe = GetStdHandle(STD_INPUT_HANDLE);
    if (!restricted(GetCurrentProcess(), NULL) || GetFileType(pipe) != FILE_TYPE_PIPE ||
        !IsProcessInJob(GetCurrentProcess(), NULL, &assigned) || !assigned) return false;
    renderer = pipe;
    DWORD written;
    return WriteFile(pipe, "R", 1, &written, NULL) && written == 1;
}

// Only the broker owns an overlapped endpoint. The client inherits the
// already-connected pipe, so it needs no permission to open named pipes.
static bool transfer(HANDLE pipe, void *data, size_t count, bool writing) {
    ULONGLONG deadline = GetTickCount64() + IO_TIMEOUT_MS;
    BYTE *cursor = data;
    while (count) {
        OVERLAPPED async = {0};
        DWORD done = 0;
        if (count > MAXDWORD) return false;
        BOOL ok = writing ? WriteFile(pipe, cursor, (DWORD)count, &done, renderer ? NULL : &async)
                          : ReadFile(pipe, cursor, (DWORD)count, &done, renderer ? NULL : &async);
        if (!ok && !renderer && GetLastError() == ERROR_IO_PENDING) {
            ULONGLONG now = GetTickCount64();
            if (now >= deadline || !GetOverlappedResultEx(pipe, &async, &done, (DWORD)(deadline - now), FALSE)) {
                CancelIoEx(pipe, &async);
                GetOverlappedResult(pipe, &async, &done, TRUE);
                return false;
            }
            ok = TRUE;
        }
        if (!ok || !done || (!renderer && GetTickCount64() > deadline)) return false;
        cursor += done;
        count -= done;
    }
    return true;
}

static Child *lookup(uint64_t id) {
    for (size_t i = 0; i < MAX_CHILDREN; ++i)
        if (children[i].id == id) return &children[i];
    return NULL;
}

static bool channel(uint64_t id, void *bytes, size_t count, bool writing) {
    if (!id) return renderer && transfer(renderer, bytes, count, writing);
    HANDLE pipe = NULL;
    AcquireSRWLockShared(&lock);
    Child *child = lookup(id);
    HANDLE self = GetCurrentProcess();
    BOOL found = child && DuplicateHandle(self, child->channel, self, &pipe, 0, FALSE, DUPLICATE_SAME_ACCESS);
    ReleaseSRWLockShared(&lock);
    if (!found) return false;
    bool ok = transfer(pipe, bytes, count, writing);
    CloseHandle(pipe);
    return ok;
}

bool clox_sandbox_send(uint64_t id, const void *bytes, size_t count) {
    return channel(id, (void *)bytes, count, true);
}

bool clox_sandbox_receive(uint64_t id, void *bytes, size_t count) {
    return channel(id, bytes, count, false);
}

static bool set_limits(HANDLE job) {
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits = {0};
    limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_ACTIVE_PROCESS |
        JOB_OBJECT_LIMIT_PROCESS_MEMORY | JOB_OBJECT_LIMIT_PROCESS_TIME | JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    limits.BasicLimitInformation.ActiveProcessLimit = 1;
    limits.BasicLimitInformation.PerProcessUserTimeLimit.QuadPart = 30 * 10000000LL;
    limits.ProcessMemoryLimit = 256 * 1024 * 1024;
    JOBOBJECT_BASIC_UI_RESTRICTIONS ui = {JOB_OBJECT_UILIMIT_ALL};
    return SetInformationJobObject(job, JobObjectExtendedLimitInformation, &limits, sizeof(limits)) &&
        SetInformationJobObject(job, JobObjectBasicUIRestrictions, &ui, sizeof(ui));
}

// Windows rewrites profile and temporary paths for an AppContainer. Give it
// those paths while keeping the rest of the broker's environment private.
static bool renderer_environment(WCHAR *block, DWORD capacity) {
    static const PCWSTR names[] = {
        L"APPDATA", L"LOCALAPPDATA", L"SystemRoot", L"TEMP", L"TMP", L"USERPROFILE", L"windir"
    };
    DWORD used = 0;
    for (size_t i = 0; i < ARRAYSIZE(names); ++i) {
        DWORD length = lstrlenW(names[i]);
        if (capacity - used <= length + 2) return false;
        CopyMemory(block + used, names[i], length * sizeof(WCHAR));
        used += length;
        block[used++] = L'=';
        DWORD available = capacity - used - 1;
        DWORD count = GetEnvironmentVariableW(names[i], block + used, available);
        if (!count || count >= available) return false;
        used += count + 1;
    }
    block[used] = 0;
    return true;
}

static bool launch(Child *child, PCWSTR image, HANDLE client, PSID sid) {
    WCHAR system[MAX_PATH], env[8192];
    WCHAR args[] = L"clox-browser --clox-renderer";
    DWORD length = GetSystemDirectoryW(system, MAX_PATH);
    if (!length || length >= MAX_PATH) return false;
    if (!renderer_environment(env, ARRAYSIZE(env))) {
        LAUNCH_ERROR("Build renderer environment");
        return false;
    }

    STARTUPINFOEXW startup = {0};
    startup.StartupInfo.cb = sizeof(startup);
    startup.StartupInfo.dwFlags = STARTF_USESTDHANDLES;
    startup.StartupInfo.hStdInput = startup.StartupInfo.hStdOutput = startup.StartupInfo.hStdError = client;
    SIZE_T size = 0;
    InitializeProcThreadAttributeList(NULL, 5, 0, &size);
    LPPROC_THREAD_ATTRIBUTE_LIST list = HeapAlloc(GetProcessHeap(), 0, size);
    if (!list) return false;
    startup.lpAttributeList = list;
    SECURITY_CAPABILITIES caps = {0};
    caps.AppContainerSid = sid;
    DWORD policy = PROCESS_CREATION_ALL_APPLICATION_PACKAGES_OPT_OUT;
    // The desktop image imports User32 for accessibility before main. Its UI
    // access is restricted by the job so the loader can initialize User32.
    DWORD64 mitigation = PROCESS_CREATION_MITIGATION_POLICY_PROHIBIT_DYNAMIC_CODE_ALWAYS_ON |
        PROCESS_CREATION_MITIGATION_POLICY_EXTENSION_POINT_DISABLE_ALWAYS_ON;
    PROCESS_INFORMATION process = {0};
    // A console host cannot start in this single-process job. Use the
    // inherited pipe for standard handles and detach from the console.
    DWORD flags = EXTENDED_STARTUPINFO_PRESENT | CREATE_SUSPENDED | CREATE_UNICODE_ENVIRONMENT | DETACHED_PROCESS;
    bool initialized = InitializeProcThreadAttributeList(list, 5, 0, &size);
    bool configured = initialized &&
        UpdateProcThreadAttribute(list, 0, PROC_THREAD_ATTRIBUTE_HANDLE_LIST, &client, sizeof(client), NULL, NULL) &&
        UpdateProcThreadAttribute(list, 0, PROC_THREAD_ATTRIBUTE_JOB_LIST, &child->job, sizeof(HANDLE), NULL, NULL) &&
        UpdateProcThreadAttribute(list, 0, PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES, &caps, sizeof(caps), NULL, NULL) &&
        UpdateProcThreadAttribute(list, 0, PROC_THREAD_ATTRIBUTE_ALL_APPLICATION_PACKAGES_POLICY,
                                  &policy, sizeof(policy), NULL, NULL) &&
        UpdateProcThreadAttribute(list, 0, PROC_THREAD_ATTRIBUTE_MITIGATION_POLICY,
                                  &mitigation, sizeof(mitigation), NULL, NULL);
    bool started = configured &&
        CreateProcessW(image, args, NULL, NULL, TRUE, flags, env, system, &startup.StartupInfo, &process);
    if (!started) LAUNCH_ERROR(configured ? "Create suspended AppContainer process" : "Configure process attributes");
    if (initialized) DeleteProcThreadAttributeList(list);
    HeapFree(GetProcessHeap(), 0, list);
    if (!started) return false;

    // Verify the effective restrictions while the initial thread is suspended.
    child->process = process.hProcess;
    BOOL assigned = FALSE;
    bool active = IsProcessInJob(child->process, child->job, &assigned) && assigned &&
        restricted(child->process, sid) && ResumeThread(process.hThread) == 1;
    if (!active) {
        LAUNCH_ERROR("Verify and resume renderer");
        TerminateProcess(child->process, 1);
    }
    CloseHandle(process.hThread);
    return active;
}

static void stop(Child *child) {
    if (child->job) CloseHandle(child->job);
    if (child->channel) CloseHandle(child->channel);
    if (child->process) CloseHandle(child->process);
    child->id = 0;
}

static bool start_child(Child *child, PCWSTR image, PCWSTR pipe, PSID sid) {
    child->job = CreateJobObjectW(NULL, NULL);
    if (!child->job || !set_limits(child->job)) return false;
    HANDLE server = CreateNamedPipeW(pipe, PIPE_ACCESS_DUPLEX | FILE_FLAG_OVERLAPPED |
        FILE_FLAG_FIRST_PIPE_INSTANCE, PIPE_TYPE_BYTE | PIPE_WAIT | PIPE_REJECT_REMOTE_CLIENTS,
        1, 65536, 65536, 0, NULL);
    if (server == INVALID_HANDLE_VALUE) return false;
    child->channel = server;
    SECURITY_ATTRIBUTES inherit = {sizeof(inherit), NULL, TRUE};
    HANDLE client = CreateFileW(pipe, GENERIC_READ | GENERIC_WRITE, 0, &inherit,
        OPEN_EXISTING, SECURITY_SQOS_PRESENT | SECURITY_ANONYMOUS, NULL);
    if (client == INVALID_HANDLE_VALUE) return false;
    bool active = launch(child, image, client, sid);
    CloseHandle(client);
    if (!active) return false;
    char ready;
    if (transfer(server, &ready, 1, false) && ready == 'R') return true;
#ifdef CLOX_SANDBOX_PROBE
    DWORD code;
    if (GetExitCodeProcess(child->process, &code))
        fprintf(stderr, "Renderer handshake failed (exit status 0x%08lx)\n", code);
#endif
    return false;
}

static bool start_in_container(Child *child, PCWSTR image, PCWSTR pipe, PCWSTR name) {
    typedef HRESULT (WINAPI *CreateContainer)(PCWSTR, PCWSTR, PCWSTR, PSID_AND_ATTRIBUTES, DWORD, PSID *);
    typedef HRESULT (WINAPI *DeleteContainer)(PCWSTR);
    HMODULE library = LoadLibraryExW(L"userenv.dll", NULL, LOAD_LIBRARY_SEARCH_SYSTEM32);
    if (!library) return false;
    CreateContainer create = (CreateContainer)GetProcAddress(library, "CreateAppContainerProfile");
    DeleteContainer remove_profile = (DeleteContainer)GetProcAddress(library, "DeleteAppContainerProfile");
    PSID sid = NULL;
    bool active = false;
    if (create && remove_profile) {
        HRESULT result = create(name, L"Clox Web", L"Clox renderer", NULL, 0, &sid);
        if (SUCCEEDED(result)) {
            active = start_child(child, image, pipe, sid);
            FreeSid(sid);
            result = remove_profile(name);
            if (FAILED(result)) active = false;
        }
#ifdef CLOX_SANDBOX_PROBE
        if (FAILED(result)) fprintf(stderr, "AppContainer profile failed (HRESULT 0x%08lx)\n", result);
#endif
    }
    FreeLibrary(library);
    return active;
}

static uint64_t spawn_image(PCWSTR image) {
    GUID guid;
    WCHAR pipe[80] = L"\\\\.\\pipe\\Clox-";
    WCHAR *name = pipe + lstrlenW(pipe);
    if (FAILED(CoCreateGuid(&guid)) || !StringFromGUID2(&guid, name, 39)) return 0;
    // Remove braces to form a valid, per-navigation AppContainer name.
    name[0] = L'C';
    name[37] = 0;
    Child child = {0};
    if (start_in_container(&child, image, pipe, name)) {
        AcquireSRWLockExclusive(&lock);
        Child *slot = lookup(0);
        if (slot && serial != UINT64_MAX) {
            child.id = ++serial;
            *slot = child;
        }
        ReleaseSRWLockExclusive(&lock);
    }
    if (!child.id) stop(&child);
    return child.id;
}

uint64_t clox_sandbox_spawn(void) {
    WCHAR image[32768];
    DWORD length = GetModuleFileNameW(NULL, image, ARRAYSIZE(image));
    if (!length || length >= ARRAYSIZE(image)) return 0;
    return spawn_image(image);
}

bool clox_sandbox_alive(uint64_t id) {
    if (!id) return false;
    AcquireSRWLockExclusive(&lock);
    Child *child = lookup(id);
    bool alive = child && WaitForSingleObject(child->process, 0) == WAIT_TIMEOUT;
    if (child && !alive) stop(child);
    ReleaseSRWLockExclusive(&lock);
    return alive;
}

void clox_sandbox_stop(uint64_t id) {
    if (!id) return;
    AcquireSRWLockExclusive(&lock);
    Child *child = lookup(id);
    if (child) stop(child);
    ReleaseSRWLockExclusive(&lock);
}

void clox_sandbox_stop_all(void) {
    AcquireSRWLockExclusive(&lock);
    for (size_t i = 0; i < MAX_CHILDREN; ++i)
        if (children[i].id) stop(&children[i]);
    ReleaseSRWLockExclusive(&lock);
}
