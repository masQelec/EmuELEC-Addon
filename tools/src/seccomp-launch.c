#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <linux/capability.h>
#include <sched.h>
#include <seccomp.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/statvfs.h>
#include <sys/syscall.h>
#include <sys/sysmacros.h>
#include <sys/wait.h>
#include <unistd.h>

#define DATA "/var/lib/masqelec_retro"
#define RUN "/run/masqelec-retro-runtime"
#define DENY SCMP_ACT_ERRNO(EPERM)

static int refuse(const char *reason)
{
    fprintf(stderr, "seccomp-launch: %s\n", reason);
    return 125;
}

static bool unprivileged(void)
{
    struct __user_cap_header_struct header = { _LINUX_CAPABILITY_VERSION_3, 0 };
    struct __user_cap_data_struct caps[2] = {{0}};
    uid_t real, effective, saved;
    gid_t group, egid, sgid;
    if (getresuid(&real, &effective, &saved) || getresgid(&group, &egid, &sgid)
        || !real || real != effective || real != saved
        || !group || group != egid || group != sgid
        || syscall(SYS_capget, &header, caps))
        return false;
    return !(caps[0].effective | caps[0].permitted | caps[0].inheritable
             | caps[1].effective | caps[1].permitted | caps[1].inheritable);
}

static bool close_extra_fds(void)
{
    DIR *dir = opendir("/proc/self/fd");
    if (!dir)
        return false;
    int own = dirfd(dir);
    int error;
    do {
        errno = 0;
        struct dirent *entry = readdir(dir);
        error = errno;
        if (!entry)
            break;
        char *end;
        long fd = strtol(entry->d_name, &end, 10);
        if (!*end && fd > 2 && fd != own && fd <= INT_MAX
            && close((int)fd) && errno != EBADF) {
            error = errno;
            break;
        }
    } while (!error);
    return closedir(dir) == 0 && !error;
}

static int add_rules(scmp_filter_ctx filter, uint32_t expected)
{
    static const char *const blocked[] = {
        "mount", "umount", "umount2", "pivot_root", "chroot", "open_tree",
        "move_mount", "fsopen", "fsconfig", "fsmount", "fspick", "mount_setattr",
        "reboot", "kexec_load", "kexec_file_load", "swapon", "swapoff",
        "init_module", "finit_module", "delete_module", "create_module", "query_module",
        "get_kernel_syms", "iopl", "ioperm", "pciconfig_iobase", "pciconfig_read",
        "pciconfig_write", "modify_ldt", "vm86", "vm86old", "s390_pci_mmio_read",
        "s390_pci_mmio_write", "rtas", "subpage_prot", "switch_endian",
        "tuxcall", "uselib", "setns", "unshare", "ptrace", "process_vm_readv",
        "process_vm_writev", "pidfd_getfd", "open_by_handle_at", "bpf",
        "perf_event_open", "userfaultfd", "io_uring_setup", "io_uring_enter",
        "io_uring_register", "socketcall", "syslog", "acct", "vhangup",
        "clock_settime", "clock_settime64", "settimeofday", "adjtimex",
        "clock_adjtime", "clock_adjtime64", "sethostname", "setdomainname",
        "quotactl", "quotactl_fd", "nfsservctl", "add_key", "keyctl", "request_key",
    };
    int rc = seccomp_attr_set(filter, SCMP_FLTATR_ACT_BADARCH, SCMP_ACT_KILL_THREAD);
    for (size_t i = 0; rc == 0 && i < sizeof(blocked) / sizeof(*blocked); ++i) {
        int number = seccomp_syscall_resolve_name_arch(expected, blocked[i]);
        if (number >= 0)
            rc = seccomp_rule_add(filter, DENY, seccomp_syscall_resolve_name(blocked[i]), 0);
    }
    const unsigned long namespace_flags[] = {
        CLONE_NEWNS, CLONE_NEWUTS, CLONE_NEWIPC, CLONE_NEWUSER,
        CLONE_NEWPID, CLONE_NEWNET, CLONE_NEWCGROUP,
    };
    for (size_t i = 0; rc == 0 && i < sizeof(namespace_flags) / sizeof(*namespace_flags); ++i) {
        unsigned long flag = namespace_flags[i];
        rc = seccomp_rule_add(filter, DENY, SCMP_SYS(clone), 1,
                             SCMP_A0(SCMP_CMP_MASKED_EQ, flag, flag));
    }
    if (rc == 0) {
        /* Older firmware headers expose clone3 as a pseudo-syscall. Resolve
         * its native number through libseccomp before cross-ABI translation.
         * Refuse the filter if either ABI cannot represent the rule. */
        int native = seccomp_syscall_resolve_name("clone3");
        int target = seccomp_syscall_resolve_name_arch(expected, "clone3");
        if (native < 0 || target < 0)
            rc = -EINVAL;
        else
            rc = seccomp_rule_add(filter, SCMP_ACT_ERRNO(ENOSYS), native, 0);
    }
    if (rc == 0)
        rc = seccomp_rule_add(filter, DENY, SCMP_SYS(socket), 1, SCMP_A0(SCMP_CMP_NE, AF_UNIX, 0));
    if (rc == 0)
        rc = seccomp_rule_add(filter, DENY, SCMP_SYS(socketpair), 1, SCMP_A0(SCMP_CMP_NE, AF_UNIX, 0));
    return rc;
}

static int load_filter(bool simulate_failure)
{
#if defined(__arm__)
    const uint32_t expected = SCMP_ARCH_ARM;
#elif defined(__aarch64__)
    const uint32_t expected = SCMP_ARCH_AARCH64;
#elif defined(__x86_64__) && !defined(__ILP32__)
    const uint32_t expected = SCMP_ARCH_X86_64; /* Host laboratory only. */
#else
#error Unsupported launcher ABI
#endif
    if (seccomp_arch_native() != expected)
        return -EINVAL;
    if (prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0))
        return -errno;
    scmp_filter_ctx filter = seccomp_init(SCMP_ACT_ALLOW);
    if (!filter)
        return -ENOMEM;
    int rc = add_rules(filter, expected);
#if defined(__arm__) && defined(MASQELEC_NG_DUAL_ABI)
    /* The ARM32 filter is inherited across execve. Build an independent
     * AArch64 filter with the same deny policy and merge before loading.
     * Never add an unfiltered architecture to an existing context. */
    scmp_filter_ctx arm64 = NULL;
    if (rc == 0) {
        arm64 = seccomp_init(SCMP_ACT_ALLOW);
        if (!arm64) rc = -ENOMEM;
    }
    if (rc == 0) rc = seccomp_arch_add(arm64, SCMP_ARCH_AARCH64);
    if (rc == 0) rc = seccomp_arch_remove(arm64, SCMP_ARCH_ARM);
    if (rc == 0) rc = add_rules(arm64, SCMP_ARCH_AARCH64);
    if (rc == 0) {
        rc = seccomp_merge(filter, arm64);
        if (rc == 0) arm64 = NULL; /* merge consumes the source context */
    }
    if (arm64) seccomp_release(arm64);
#endif
    if (rc == 0)
        rc = seccomp_load(simulate_failure ? NULL : filter);
    seccomp_release(filter);
    return rc;
}

static bool filtered(void)
{
    if (prctl(PR_GET_NO_NEW_PRIVS, 0, 0, 0, 0) != 1
        || prctl(PR_GET_SECCOMP, 0, 0, 0, 0) != 2)
        return false;
    int fd = socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC, 0);
    if (fd >= 0) {
        close(fd);
        return false;
    }
    if (errno != EPERM)
        return false;
    int unix_pair[2];
    if (socketpair(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0, unix_pair))
        return false;
    close(unix_pair[0]);
    close(unix_pair[1]);
    void *page = mmap(NULL, 4096, PROT_READ | PROT_WRITE,
                      MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (page == MAP_FAILED)
        return false;
    bool executable = mprotect(page, 4096, PROT_READ | PROT_EXEC) == 0;
    return munmap(page, 4096) == 0 && executable;
}

static bool immutable(const char *path, bool directory)
{
    struct stat info;
    return !lstat(path, &info) && info.st_uid == 0
        && !(info.st_mode & (S_ISUID | S_ISGID | S_IWGRP | S_IWOTH))
        && (directory ? S_ISDIR(info.st_mode) : S_ISREG(info.st_mode));
}

static bool read_only(const char *path)
{
    struct statvfs fs;
    return !statvfs(path, &fs) && (fs.f_flag & ST_RDONLY);
}

static bool device_policy(void)
{
    FILE *groups = fopen("/proc/self/cgroup", "re");
    if (!groups)
        return false;
    char line[PATH_MAX], path[PATH_MAX] = "";
    while (fgets(line, sizeof(line), groups)) {
        char *marker = strstr(line, ":devices:/");
        if (marker) {
            char *group = marker + sizeof(":devices:") - 1;
            group[strcspn(group, "\n")] = '\0';
            int size = snprintf(path, sizeof(path), "/sys/fs/cgroup/devices%s/devices.list", group);
            if (size < 0 || (size_t)size >= sizeof(path))
                path[0] = '\0';
            break;
        }
    }
    fclose(groups);
    // Unverified cgroup v2 device-BPF policy does not qualify.
    FILE *devices = *path ? fopen(path, "re") : NULL;
    if (!devices)
        return false;
    struct stat mali, drm, fb;
    bool has_mali = !stat("/dev/mali0", &mali) && S_ISCHR(mali.st_mode);
    bool has_drm = !stat("/dev/dri/card0", &drm) && S_ISCHR(drm.st_mode);
    bool has_fb = !stat("/dev/fb0", &fb) && S_ISCHR(fb.st_mode);
    bool graphics = false, allowed = true;
    while (allowed && fgets(line, sizeof(line), devices)) {
        char type, id[32], permissions[8];
        if (sscanf(line, " %c %31s %7s", &type, id, permissions) != 3) {
            allowed = false;
            break;
        }
        // systemd's closed policy includes the inert InaccessiblePaths nodes.
        if ((type == 'c' || type == 'b') && !strcmp(id, "0:0"))
            continue;
        if (type != 'c') {
            allowed = false;
            break;
        }
        unsigned major_no, minor_no;
        if (sscanf(id, "%u:%u", &major_no, &minor_no) == 2) {
            dev_t number = makedev(major_no, minor_no);
            bool graphic = (has_mali && number == mali.st_rdev)
                           || (has_drm && number == drm.st_rdev);
            bool display = has_fb && number == fb.st_rdev;
#ifdef R20_NG_PROFILE_B
            display |= major_no == 29 && minor_no >= 1 && minor_no <= 3;
#endif
            graphics |= graphic && strchr(permissions, 'w');
            allowed = graphic || display
                      || (major_no == 1 && (minor_no == 3 || minor_no == 5 ||
                                            minor_no == 7 || minor_no == 8 || minor_no == 9))
                      || (major_no == 5 && (minor_no == 0 || minor_no == 2))
                      || major_no == 136 || major_no == 116
                      || (major_no == 13 && !strchr(permissions, 'w'));
        } else {
            allowed = !strcmp(id, "116:*")
                      || !strcmp(id, "136:*")
                      || (!strcmp(id, "13:*") && !strchr(permissions, 'w'));
        }
    }
    bool complete = !ferror(devices);
    fclose(devices);
    return allowed && complete && graphics;
}

static bool unit_boundary(void)
{
    if (!read_only("/usr") || !read_only("/storage") || !read_only("/run")
        || read_only(DATA) || read_only(RUN)
        || access(DATA, W_OK) || access(RUN, W_OK))
        return false;
    const char *const hidden[] = { "/flash", "/storage/.update",
        "/storage/.kodi/userdata", "/run/systemd/private", "/run/dbus/system_bus_socket" };
    for (size_t i = 0; i < sizeof(hidden) / sizeof(*hidden); ++i) {
        if (access(hidden[i], R_OK) == 0 || (errno != EACCES && errno != ENOENT))
            return false;
    }
    for (int cap = 0; ; ++cap) {
        int value = prctl(PR_CAPBSET_READ, cap, 0, 0, 0);
        if (value == 1 || (value < 0 && errno != EINVAL))
            return false;
        if (value < 0)
            return cap > 0 && device_policy();
    }
}

static bool print_namespaces(void)
{
    char mount[64], network[64];
    ssize_t a = readlink("/proc/self/ns/mnt", mount, sizeof(mount) - 1);
    ssize_t b = readlink("/proc/self/ns/net", network, sizeof(network) - 1);
    if (a < 0 || b < 0 || (size_t)a >= sizeof(mount) - 1 || (size_t)b >= sizeof(network) - 1)
        return false;
    mount[a] = '\0';
    network[b] = '\0';
    printf("mnt=%s net=%s\n", mount, network);
    return fflush(stdout) == 0;
}

int main(int argc, char **argv)
{
    char self[PATH_MAX], script[PATH_MAX];
    if (argc < 2 || argc > 3 || !unprivileged())
        return refuse("identidad o argumentos no autorizados");
    char *env[] = { "PATH=/usr/bin:/bin", "LC_ALL=C",
                    "MASQELEC_DATA=" DATA, "RUNTIME_DIRECTORY=" RUN, NULL, NULL };
    bool unit_probe = !strcmp(argv[1], "--unit-probe");
    bool probe = !strcmp(argv[1], "--probe");
    bool fail = !strcmp(argv[1], "--probe-fail");
    bool verify = !strcmp(argv[1], "--verify");
    bool catalog = !strcmp(argv[1], "--frontend");
    bool diagnostic = !strcmp(argv[1], "--frontend-diagnostic");
    bool runtime = catalog || diagnostic;
    if (argc != (catalog ? 3 : 2) || (!probe && !fail && !verify && !runtime && !unit_probe))
        return refuse("acción no autorizada");
    if (catalog) {
        const char *source = getenv("MASQELEC_R15_SOURCE");
        if (!source || strcmp(source, argv[2]))
            return refuse("fuente distinta de la admisión");
        if (!strcmp(source, "LOCAL"))
            env[4] = "MASQELEC_R15_SOURCE=LOCAL";
        else if (!strcmp(source, "USB"))
            env[4] = "MASQELEC_R15_SOURCE=USB";
        else
            return refuse("fuente no autorizada");
    }

    ssize_t length = readlink("/proc/self/exe", self, sizeof(self) - 1);
    if (length <= 0 || (size_t)length == sizeof(self) - 1 || !close_extra_fds())
        return refuse("ruta del lanzador o descriptores no verificables");
    self[length] = '\0';
    if (runtime) {
        const char *directory = "/storage/.kodi/addons/script.emuelec.masqelec/runtime";
        int size = snprintf(script, sizeof(script), "%s/frontend.sh", directory);
        if (!unit_boundary() || size < 0 || (size_t)size >= sizeof(script)
            || strcmp(self, "/storage/.kodi/addons/script.emuelec.masqelec/runtime/seccomp-launch")
            || !immutable(directory, true) || !immutable(self, false) || !immutable(script, false))
            return refuse("ruta del runtime no autorizada");
    }

    if (unit_probe && (!unit_boundary() || !print_namespaces()))
        return refuse("límites de la unidad no verificados");

    if (!verify) {
        int rc = load_filter(fail);
        if (rc || fail) {
            fprintf(stderr, "seccomp-launch: carga rechazada (%d)\n", rc);
            return 125;
        }
    }
    if (!filtered())
        return refuse("filtro efectivo no verificado");
#if defined(__arm__) && defined(MASQELEC_NG_DUAL_ABI)
    if (unit_probe) {
        const char *canary = "/storage/.kodi/addons/script.emuelec.masqelec/runtime/seccomp-arm64-canary";
        if (!immutable(canary, false))
            return refuse("ARM64 canary unavailable");
        pid_t arm64 = fork();
        if (arm64 < 0)
            return refuse("ARM64 canary fork failed");
        if (arm64 == 0) {
            char *args[] = { (char *)canary, NULL };
            execve(canary, args, env);
            _exit(125);
        }
        int result;
        pid_t waited;
        do { waited = waitpid(arm64, &result, 0); } while (waited < 0 && errno == EINTR);
        if (waited != arm64 || !WIFEXITED(result) || WEXITSTATUS(result) != 0)
            return refuse("ARM64 inherited filter rejected");
        puts("MASQELEC_NG_DUAL_ABI=PASS");
        fflush(stdout);
    }
#endif
    if (runtime) {
        char *frontend[] = { "/bin/sh", script, catalog ? argv[2] : "--diagnostic", NULL };
        execve(frontend[0], frontend, env);
        return refuse("exec frontend falló");
    }
    if (verify) {
        printf("PASS herencia execve y fork: ABI=%08x NNP=1 SECCOMP=2 AF_INET=EPERM AF_UNIX=OK RW-to-RX=OK\n",
               seccomp_arch_native());
        return 0;
    }
    pid_t child = fork();
    if (child == 0) {
        if (!filtered())
            _exit(125);
        char *check[] = { self, "--verify", NULL };
        execve(self, check, env);
        _exit(125);
    }
    int status;
    pid_t reaped;
    if (child < 0)
        return refuse("fork de la sonda falló");
    do {
        reaped = waitpid(child, &status, 0);
    } while (reaped < 0 && errno == EINTR);
    return reaped == child && WIFEXITED(status) ? WEXITSTATUS(status) : 125;
}
