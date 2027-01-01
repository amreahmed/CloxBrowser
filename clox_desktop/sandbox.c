#define _GNU_SOURCE
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#if defined(__linux__) && defined(__x86_64__)
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <linux/audit.h>
#include <linux/filter.h>
#include <linux/seccomp.h>
#include <poll.h>
#include <pthread.h>
#include <signal.h>
#include <spawn.h>
#include <sys/mman.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/socket.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

// Only the renderer has a channel at descriptor zero. The browser passes
// generation IDs to Blood so a stale tab cannot address a reused descriptor.
static bool renderer;
typedef struct {
    uint64_t id;
    int fd;
    pid_t pid;
} Child;

enum { MAX_CHILDREN = 256, IO_TIMEOUT_MS = 2000 };
static Child children[MAX_CHILDREN];
static uint64_t serial;
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;

static bool limit(int resource, rlim_t maximum) {
    struct rlimit current;
    if (getrlimit(resource, &current)) return false;
    if (current.rlim_cur < maximum) maximum = current.rlim_cur;
    return setrlimit(resource, &(struct rlimit){maximum, maximum}) == 0;
}

// Filter all threads before the first byte of website data. Descriptor zero
// is the only open descriptor and no syscall can open, import or duplicate one.
#define ALLOW(name) \
    BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, SYS_##name, 0, 1), \
    BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_ALLOW)

bool clox_sandbox_secure(void) {
    struct ucred peer;
    socklen_t length = sizeof(peer);
    if (getsockopt(0, SOL_SOCKET, SO_PEERCRED, &peer, &length) ||
        prctl(PR_SET_PDEATHSIG, SIGKILL) || getppid() != peer.pid ||
        prctl(PR_SET_DUMPABLE, 0) || close_range(1, UINT_MAX, 0) ||
        !limit(RLIMIT_CORE, 0) || !limit(RLIMIT_AS, 256 * 1024 * 1024) ||
        !limit(RLIMIT_CPU, 30) || !limit(RLIMIT_NOFILE, 1) ||
        prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0)) return false;

    struct sock_filter rules[] = {
        BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, arch)),
        BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, AUDIT_ARCH_X86_64, 1, 0),
        BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_KILL_PROCESS),
        BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, nr)),
        ALLOW(read), ALLOW(write), ALLOW(brk), ALLOW(munmap), ALLOW(mremap),
        ALLOW(madvise), ALLOW(futex), ALLOW(clock_gettime), ALLOW(getrandom),
        ALLOW(rt_sigreturn), ALLOW(rt_sigprocmask), ALLOW(exit), ALLOW(exit_group),
        BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, SYS_mmap, 1, 0),
        BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, SYS_mprotect, 0, 3),
        BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, args[2])),
        BPF_JUMP(BPF_JMP | BPF_JSET | BPF_K, PROT_EXEC, 1, 0),
        BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_ALLOW),
        BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_KILL_PROCESS),
    };
    struct sock_fprog filter = {sizeof(rules) / sizeof(rules[0]), rules};
    if (syscall(SYS_seccomp, SECCOMP_SET_MODE_FILTER, SECCOMP_FILTER_FLAG_TSYNC, &filter))
        return false;
    renderer = true;
    return write(0, "R", 1) == 1;
}

static int64_t now_ms(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) return -1;
    return t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

// One deadline covers all short reads/writes, including a stalled child.
static bool transfer(int fd, void *bytes, size_t count, bool writing) {
    int64_t deadline = now_ms() + IO_TIMEOUT_MS;
    uint8_t *cursor = bytes;
    while (count) {
        ssize_t done;
        if (renderer) {
            // A parked renderer waits here until input arrives or its owner exits.
            done = writing ? write(0, cursor, count) : read(0, cursor, count);
        } else {
            int64_t current = now_ms();
            if (current < 0 || current >= deadline) return false;
            struct pollfd request = {fd, writing ? POLLOUT : POLLIN, 0};
            int ready = poll(&request, 1, (int)(deadline - current));
            if (ready < 0 && errno == EINTR) continue;
            if (ready <= 0 || !(request.revents & request.events)) return false;
            done = writing ? send(fd, cursor, count, MSG_DONTWAIT | MSG_NOSIGNAL)
                           : recv(fd, cursor, count, MSG_DONTWAIT);
        }
        if (done < 0 && (errno == EINTR || errno == EAGAIN)) continue;
        if (done <= 0) return false;
        cursor += done;
        count -= (size_t)done;
    }
    return true;
}

static Child *lookup(uint64_t id) {
    for (size_t i = 0; i < MAX_CHILDREN; ++i)
        if (children[i].id == id) return &children[i];
    return NULL;
}

// Take a private reference across blocking I/O. Cancellation can still shut
// down the shared socket and wake the worker without waiting on this mutex.
static bool channel(uint64_t id, void *bytes, size_t count, bool writing) {
    if (!id) return renderer && transfer(0, bytes, count, writing);
    pthread_mutex_lock(&lock);
    Child *child = lookup(id);
    int fd = child ? fcntl(child->fd, F_DUPFD_CLOEXEC, 3) : -1;
    pthread_mutex_unlock(&lock);
    if (fd < 0) return false;
    bool ok = transfer(fd, bytes, count, writing);
    close(fd);
    return ok;
}

bool clox_sandbox_send(uint64_t id, const void *bytes, size_t count) {
    return channel(id, (void *)bytes, count, true);
}

bool clox_sandbox_receive(uint64_t id, void *bytes, size_t count) {
    return channel(id, bytes, count, false);
}

static void stop(Child *child) {
    shutdown(child->fd, SHUT_RDWR);
    close(child->fd);
    int status;
    pid_t ended;
    do ended = waitpid(child->pid, &status, WNOHANG); while (ended < 0 && errno == EINTR);
    if (!ended) {
        kill(child->pid, SIGKILL);
        while (waitpid(child->pid, &status, 0) < 0 && errno == EINTR) {}
    }
    child->id = 0;
}

uint64_t clox_sandbox_spawn(void) {
    int pair[2];
    if (socketpair(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0, pair)) return 0;
    // Spawn the installed image with a clean environment and only its IPC
    // socket. Set up the sandbox before the parent can send the first frame.
    char *args[] = {"clox-browser", "--clox-renderer", NULL};
    char *env[] = {"LANG=C.UTF-8", "LD_BIND_NOW=1", NULL};
    posix_spawn_file_actions_t actions;
    pid_t pid = 0;
    if (!posix_spawn_file_actions_init(&actions)) {
        if (!posix_spawn_file_actions_adddup2(&actions, pair[1], 0) &&
            !posix_spawn_file_actions_addclosefrom_np(&actions, 1)) {
            if (posix_spawn(&pid, "/proc/self/exe", &actions, NULL, args, env)) pid = 0;
        }
        posix_spawn_file_actions_destroy(&actions);
    }
    close(pair[1]);
    if (!pid) {
        close(pair[0]);
        return 0;
    }
    Child child = {.fd = pair[0], .pid = pid};
    char ready;
    if (transfer(child.fd, &ready, 1, false) && ready == 'R') {
        pthread_mutex_lock(&lock);
        Child *slot = lookup(0);
        if (slot && serial != UINT64_MAX) {
            child.id = ++serial;
            *slot = child;
        }
        pthread_mutex_unlock(&lock);
    }
    if (!child.id) stop(&child);
    return child.id;
}

bool clox_sandbox_alive(uint64_t id) {
    if (!id) return false;
    pthread_mutex_lock(&lock);
    Child *child = lookup(id);
    bool alive = false;
    if (child) {
        struct pollfd request = {child->fd, 0, 0};
        int ready;
        do ready = poll(&request, 1, 0); while (ready < 0 && errno == EINTR);
        alive = ready == 0;
        if (!alive) stop(child);
    }
    pthread_mutex_unlock(&lock);
    return alive;
}

void clox_sandbox_stop(uint64_t id) {
    if (!id) return;
    pthread_mutex_lock(&lock);
    Child *child = lookup(id);
    if (child) stop(child);
    pthread_mutex_unlock(&lock);
}

void clox_sandbox_stop_all(void) {
    pthread_mutex_lock(&lock);
    for (size_t i = 0; i < MAX_CHILDREN; ++i)
        if (children[i].id) stop(&children[i]);
    pthread_mutex_unlock(&lock);
}

#else
// Active remote pages require a verified OS sandbox.
uint64_t clox_sandbox_spawn(void) { return 0; }
bool clox_sandbox_secure(void) { return false; }
bool clox_sandbox_alive(uint64_t id) { return false; }
void clox_sandbox_stop(uint64_t id) {}
void clox_sandbox_stop_all(void) {}
bool clox_sandbox_send(uint64_t id, const void *bytes, size_t count) { return false; }
bool clox_sandbox_receive(uint64_t id, void *bytes, size_t count) { return false; }
#endif
