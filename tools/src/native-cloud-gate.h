/* Native mixed launch barrier. Compiled into the adapter, not Galaxy. */
#ifndef MASQELEC_NATIVE_CLOUD_GATE_H
#define MASQELEC_NATIVE_CLOUD_GATE_H
#include <sys/socket.h>
#include <sys/un.h>
#include <sys/time.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <unistd.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>

static bool native_cloud_attach(const char *lane)
{
    struct sockaddr_un endpoint = { .sun_family = AF_UNIX };
    int size = snprintf(endpoint.sun_path, sizeof(endpoint.sun_path), "%s/attachment", lane);
    if (size <= 0 || (size_t)size >= sizeof(endpoint.sun_path))
        return false;
    int fd = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (fd < 0)
        return false;
    struct timeval limit = { .tv_sec = 30, .tv_usec = 0 };
    struct ucred owner;
    socklen_t length = sizeof(owner);
    char answer = 0;
    bool ok = !setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &limit, sizeof(limit))
        && !setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &limit, sizeof(limit))
        && !connect(fd, (struct sockaddr *)&endpoint, sizeof(endpoint))
        && !getsockopt(fd, SOL_SOCKET, SO_PEERCRED, &owner, &length)
        && length == sizeof(owner) && owner.uid == 0
        && send(fd, "V", 1, MSG_NOSIGNAL) == 1
        && recv(fd, &answer, 1, 0) == 1 && answer == 'R';
    close(fd);
    return ok;
}

/* Same seed as the native USB path: preserve explicit existing choices.
   Run after the adapter creates the same private LOCAL state as its owner. */
static bool native_cloud_spanish(const char *saves)
{
    int dir = open(saves, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    if (dir < 0)
        return false;
    int fd = openat(dir, "settings.txt", O_RDWR | O_APPEND | O_CREAT |
                    O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC, 0600);
    if (fd < 0) { close(dir); return false; }
    struct stat info;
    bool ok = !fstat(fd, &info) && S_ISREG(info.st_mode) && info.st_nlink == 1
        && info.st_uid == getuid() && !(info.st_mode & 0022) && info.st_size >= 0;
    char data[65537];
    size_t used = 0;
    if (ok && info.st_size <= 65536) {
        while (used < sizeof(data)) {
            ssize_t n = read(fd, data + used, sizeof(data) - used);
            if (n < 0 && errno == EINTR) continue;
            if (n < 0) { ok = false; break; }
            if (!n) break;
            used += (size_t)n;
        }
        bool existing = false;
        for (size_t i = 0; ok && i + 9 <= used; ++i)
            if ((!i || data[i-1] == '\n' || data[i-1] == '\r') && !memcmp(data + i, "language=", 9))
                existing = true;
        if (ok && used <= 65536 && !existing) {
            const char *line = used && data[used-1] != '\n' ? "\nlanguage=1\n" : "language=1\n";
            size_t remaining = strlen(line);
            while (remaining) {
                ssize_t n = write(fd, line, remaining);
                if (n < 0 && errno == EINTR) continue;
                if (n <= 0) { ok = false; break; }
                line += n;
                remaining -= (size_t)n;
            }
            ok = ok && !fsync(fd) && !fsync(dir);
        }
    }
    close(fd);
    close(dir);
    return ok;
}
#endif
