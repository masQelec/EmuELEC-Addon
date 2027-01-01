/* AArch64-only local Galaxy adapter; use the current sandbox policy verbatim. */
#ifndef __aarch64__
#error The native NG adapter must be built for AArch64
#endif
#define R20_NG_PROFILE_B
#define main existing_seccomp_main
#include "seccomp-launch.c"
#undef main
#include <sys/vfs.h>
#include "native-cloud-gate.h"
#include "native-squashfs-policy.h"

#define LIB "/storage/.kodi/addons/script.emuelec.masqelec/native-runtime/lib"
#define SELF "/storage/.kodi/addons/script.emuelec.masqelec/runtime/native-galaxy-launch"
#define LANE_PREFIX "/run/masqelec-native-"

static bool lane_name(const char *path)
{
    size_t prefix = strlen(LANE_PREFIX);
    return !strncmp(path, LANE_PREFIX, prefix) && strlen(path) == prefix + 16
        && strspn(path + prefix, "0123456789abcdef") == 16;
}

static bool readonly_entry(const char *path, bool directory)
{
    return immutable(path, directory) && read_only(path);
}

/* Data-only policy for LOCAL or explicitly negotiated Cloud SquashFS.
   The provider owns integrity; verify kernel filesystem/flags here. */
static bool squashfs_data_entry(const char *path, bool directory, dev_t *device)
{
    struct stat info;
    struct statfs kind;
    struct statvfs flags;
    if (lstat(path, &info) || statfs(path, &kind) || statvfs(path, &flags)
        || !squashfs_data_policy((unsigned long)kind.f_type, flags.f_flag,
                                info.st_mode, directory))
        return false;
    *device = info.st_dev;
    return true;
}

static bool readonly_data(bool local, bool squashfs)
{
    dev_t data, embedded, marker;
    if (local || squashfs) {
        struct statfs one, two, three;
        if (statfs("gamedata", &one) || statfs("embedded", &two)
            || statfs("gamedata/.prepared", &three))
            return false;
        if (squashfs || (unsigned long)one.f_type == 0x73717368UL
            || (unsigned long)two.f_type == 0x73717368UL
            || (unsigned long)three.f_type == 0x73717368UL) {
            if (!squashfs_data_entry("gamedata", true, &data)
                || !squashfs_data_entry("embedded", true, &embedded)
                || !squashfs_data_entry("gamedata/.prepared", false, &marker)
                || data != embedded || data != marker)
                return false;
            fprintf(stderr, "SQUASHFS_R01_LOCAL_DATA_V1\n");
            return true;
        }
    }
    return readonly_entry("gamedata", true) && readonly_entry("embedded", true)
        && readonly_entry("gamedata/.prepared", false);
}

static bool noexec(const char *path)
{
    struct statvfs fs;
    return !statvfs(path, &fs) && (fs.f_flag & ST_NOEXEC);
}

static bool same_node(const char *a, const char *b)
{
    struct stat one, two;
    return !stat(a, &one) && !stat(b, &two) && one.st_dev == two.st_dev
        && one.st_ino == two.st_ino;
}

/* Create only private, same-filesystem directories, never follow a child link. */
static int private_child(int parent, const char *name)
{
    struct stat info, previous;
    if (fstat(parent, &previous) || (mkdirat(parent, name, 0700) && errno != EEXIST))
        return -1;
    int fd = openat(parent, name, O_DIRECTORY | O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
    if (fd < 0)
        return -1;
    if (fstat(fd, &info) || info.st_uid != getuid() || (info.st_mode & 07777) != 0700
        || info.st_dev != previous.st_dev) {
        close(fd);
        return -1;
    }
    return fd;
}

static bool prepare_state(const char *variant)
{
    int fd = open(DATA, O_DIRECTORY | O_RDONLY | O_CLOEXEC);
    struct stat info;
    if (fd < 0)
        return false;
    bool ok = !fstat(fd, &info) && info.st_uid == getuid() && (info.st_mode & 07777) == 0700;
    const char *const parts[] = {"native-ports", "super-mario-galaxy", variant};
    for (size_t i = 0; ok && i < sizeof(parts) / sizeof(*parts); ++i) {
        int next = private_child(fd, parts[i]);
        close(fd);
        fd = next;
        ok = fd >= 0;
    }
    if (ok) {
        int saves = private_child(fd, "saves");
        int shaders = private_child(fd, "shadercache");
        ok = saves >= 0 && shaders >= 0;
        if (saves >= 0) close(saves);
        if (shaders >= 0) close(shaders);
    }
    if (fd >= 0) close(fd);
    return ok;
}

/* USB state is provided in a private, preloaded RAM workspace. Never create
   or fall back to persistent internal state in this mode. */
static bool usb_state(const char *lane, char *saves, char *shader)
{
    char state[PATH_MAX];
    if (snprintf(state, sizeof(state), "%s/state", lane) >= (int)sizeof(state))
        return false;
    int fd = open(state, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    if (fd < 0)
        return false;
    struct stat info;
    struct statfs fs;
    bool ok = !fstat(fd, &info) && info.st_uid == getuid()
        && info.st_gid == getgid() && (info.st_mode & 07777) == 0700
        && !fstatfs(fd, &fs) && (unsigned long)fs.f_type == 0x01021994UL
        && !read_only(state) && noexec(state);
    int savefd = -1, shaderfd = -1;
    if (ok) {
        savefd = private_child(fd, "saves");
        shaderfd = private_child(fd, "shadercache");
        ok = savefd >= 0 && shaderfd >= 0;
    }
    if (savefd >= 0) close(savefd);
    if (shaderfd >= 0) close(shaderfd);
    close(fd);
    if (!ok || snprintf(saves, PATH_MAX, "%s/saves", state) >= PATH_MAX
        || snprintf(shader, PATH_MAX, "%s/shadercache", state) >= PATH_MAX)
        return false;
    return !read_only(saves) && !read_only(shader) && noexec(saves) && noexec(shader);
}

int main(int argc, char **argv)
{
    char self[PATH_MAX], revision[64], saves[PATH_MAX], shader[PATH_MAX], xdg[PATH_MAX + 32];
    ssize_t length = readlink("/proc/self/exe", self, sizeof(self) - 1);
    bool usb = argc == 3 && !strcmp(argv[2], "usb");
    bool squashfs = argc == 5 && !strcmp(argv[2], "cloud-squashfs");
    bool cloud = squashfs || (argc == 4 && !strcmp(argv[2], "cloud"));
    char projection[PATH_MAX];
    if (squashfs) {
        if (strlen(argv[4]) != 32 || strspn(argv[4], "0123456789abcdef") != 32
            || snprintf(projection, sizeof(projection), "/run/masqelec-j4-%s", argv[4]) >= (int)sizeof(projection))
            return refuse("Native port: invalid SquashFS reservation");
    }
    if ((argc != 2 && !usb && !cloud) || !lane_name(argv[1]) || length <= 0 ||
        (size_t)length == sizeof(self) - 1)
        return refuse("Native port: invalid launch request");
    self[length] = '\0';
    if (strcmp(self, SELF) || !unprivileged() || !close_extra_fds() || !unit_boundary()
        || !readonly_entry(SELF, false) || !readonly_entry(argv[1], true)
        || !readonly_entry(LIB, true) || !readonly_entry(LIB "/ld-linux-aarch64.so.1", false)
        || !readonly_entry(LIB "/libMali.so", false)
        || !same_node(LIB "/libMali.so", LIB "/libEGL.so.1")
        || !same_node(LIB "/libMali.so", LIB "/libGLESv2.so.2")
        || chdir(argv[1])
        || !readonly_entry("galaxy.aarch64", false) || noexec("galaxy.aarch64")
        || !readonly_data(!usb && !cloud, squashfs)
        || !noexec("gamedata") || !noexec("embedded"))
        return refuse("Native port: sandbox or projection not accredited");

    if (usb) {
        const char *const hidden_usb[] = {"/var/media", "/media"};
        for (size_t i = 0; i < sizeof(hidden_usb) / sizeof(*hidden_usb); ++i) {
            if (access(hidden_usb[i], R_OK) == 0 || (errno != EACCES && errno != ENOENT))
                return refuse("Native port: original USB is not isolated");
        }
    }
    struct statfs content_fs;
    if ((usb || cloud) && (statfs("galaxy.aarch64", &content_fs)
                || (unsigned long)content_fs.f_type != 0x01021994UL))
        return refuse("Native port: USB executable not staged in RAM");

    if (cloud) {
        /* No content file may be opened before the root mixed-session gate. */
        const char *const hidden[] = {"/run/masqelec-cloud-quiesce", "/storage/roms", "/var/media", "/media"};
        for (size_t i = 0; i < sizeof(hidden) / sizeof(*hidden); ++i) {
            if (access(hidden[i], R_OK) == 0 || (errno != EACCES && errno != ENOENT))
                return refuse("Native port: original Cloud/USB path not isolated");
        }
        if (squashfs && (access(projection, R_OK) == 0 || (errno != EACCES && errno != ENOENT)))
            return refuse("Native port: original SquashFS projection not isolated");
        if (!native_cloud_attach(argv[1]))
            return refuse("Native port: Cloud attach unconfirmed");
        fprintf(stderr, "R26_N23_NATIVE_ATTACH_V1\n");
        if (squashfs) fprintf(stderr, "R33_NATIVE_SQUASHFS_V1\n");
    }
    FILE *marker = fopen("gamedata/.prepared", "re");
    if (!marker)
        return refuse("Native port: no prepared revision");
    bool valid = fgets(revision, sizeof(revision), marker) && fgetc(marker) == EOF;
    fclose(marker);
    if (!valid)
        return refuse("Native port: invalid prepared revision");
    revision[strcspn(revision, "\r\n")] = '\0';
    const char *variant = !strcmp(revision, "RMGE01 revision 0, setup 1") ? "RMGE01-r0-s1" :
        !strcmp(revision, "RMGP01 revision 0, setup 1") ? "RMGP01-r0-s1" : NULL;
    if (!variant || (cloud && strcmp(variant, argv[3])))
        return refuse("Native port: incompatible data");
    if (usb) {
        if (!usb_state(argv[1], saves, shader))
            return refuse("Native port: USB RAM state not accredited");
    } else {
        if (!prepare_state(variant))
            return refuse("Native port: incompatible private storage");
        int a = snprintf(saves, sizeof(saves), DATA "/native-ports/super-mario-galaxy/%s/saves", variant);
        int b = snprintf(shader, sizeof(shader), DATA "/native-ports/super-mario-galaxy/%s/shadercache", variant);
        if (a < 0 || b < 0 || (size_t)a >= sizeof(saves) || (size_t)b >= sizeof(shader))
            return refuse("Native port: state path overflow");
    }
    if (!same_node("saves", saves) || !same_node("shadercache", shader)
        || read_only(saves) || read_only(shader))
        return refuse("Native port: writable state not isolated");
    if (cloud && (!noexec(saves) || !noexec(shader) || !native_cloud_spanish(saves)))
        return refuse("Native port: private Cloud state not accredited");
    if (cloud)
        fprintf(stderr, "R26_N23_INTERNAL_STATE_V1\n");
    char *args[] = { LIB "/ld-linux-aarch64.so.1", "--inhibit-cache", "--library-path", LIB,
        "./galaxy.aarch64", "gamedata", "embedded", saves, shader, NULL };
    if (snprintf(xdg, sizeof(xdg), "XDG_DATA_HOME=%s", saves) >= (int)sizeof(xdg))
        return refuse("Native port: state path overflow");
    /* A fixed supervisor-generated configuration, immutable in this unit.
       The firmware's ALSA configuration is never replaced. */
    char alsa[PATH_MAX + 32];
    struct stat audio_info;
    bool private_audio = !lstat("galaxy-alsa.conf", &audio_info);
    if (!private_audio && errno != ENOENT)
        return refuse("Native port: ALSA profile inaccessible");
    if (private_audio &&
        (!readonly_entry("galaxy-alsa.conf", false) || (audio_info.st_mode & 0222)
         || audio_info.st_nlink != 1 || audio_info.st_size <= 0 || audio_info.st_size > 4096
         || snprintf(alsa, sizeof(alsa), "ALSA_CONFIG_PATH=%s/galaxy-alsa.conf", argv[1]) >= (int)sizeof(alsa)))
        return refuse("Native port: ALSA profile not accredited");
    char controller[16432] = "SDL_GAMECONTROLLERCONFIG=";
    const size_t prefix = strlen(controller);
    struct stat controller_info;
    bool private_controller = !lstat("controller.map", &controller_info);
    if (!private_controller && errno != ENOENT)
        return refuse("Native port: controller map inaccessible");
    if (private_controller) {
        if (!readonly_entry("controller.map", false) || (controller_info.st_mode & 0222)
            || controller_info.st_nlink != 1 || controller_info.st_size <= 0
            || controller_info.st_size > 16384)
            return refuse("Native port: controller map not accredited");
        int fd = open("controller.map", O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
        if (fd < 0)
            return refuse("Native port: controller map open failed");
        size_t used = 0;
        while (used < (size_t)controller_info.st_size) {
            ssize_t n = read(fd, controller + prefix + used,
                             (size_t)controller_info.st_size - used);
            if (n <= 0) { close(fd); return refuse("Native port: controller map read failed"); }
            used += (size_t)n;
        }
        close(fd);
        for (size_t i = 0; i < used; ++i) {
            unsigned char c = controller[prefix + i];
            if (c != '\n' && (c < 32 || c > 126))
                return refuse("Native port: invalid controller map");
        }
        controller[prefix + used] = 0;
    }
    char *env[] = { "LC_ALL=C", "HOME=" RUN, "XDG_RUNTIME_DIR=" RUN,
        xdg, "DEVICE_ARCH=aarch64", "directory=storage/roms",
        "SDL_VIDEODRIVER=mali", "SDL_KODIELEC_UDEV_SCAN_ONLY=1",
        "SDL_VIDEO_GL_DRIVER=" LIB "/libGLESv2.so.2",
        "SDL_VIDEO_EGL_DRIVER=" LIB "/libEGL.so.1",
        "SDL_JOYSTICK_DISABLE_UDEV=1", "SDL_HIDAPI_JOYSTICK_DISABLE_UDEV=1",
        "SDL_JOYSTICK_HIDAPI=0", "SDL_AUDIODRIVER=alsa", NULL, NULL, NULL };
    size_t next = sizeof(env) / sizeof(*env) - 3;
    if (private_audio)
        env[next++] = alsa;
    if (private_controller)
        env[next++] = controller;
    fprintf(stderr, "R22 GALAXY_ALSA_CONFIG=%s\n", private_audio ? "private" : "firmware-default");
    /* Keep the validated CWD; pass accredited real writable paths. Never inherit
       preload, library search paths, shell commands or a foreign ABI filter. */
    if (load_filter(false) || !filtered())
        return refuse("Native port: ARM64 seccomp not accredited");
    fprintf(stderr, "R22 GALAXY_ENGINE_LAUNCH variant=%s\n", variant);
    execve(args[0], args, env);
    return refuse("Native port: private interpreter launch failed");
}
