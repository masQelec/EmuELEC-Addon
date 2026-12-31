/* Data-only exception. Never use for the engine, runtime or the launch lane. */
#ifndef MASQELEC_NATIVE_SQUASHFS_POLICY_H
#define MASQELEC_NATIVE_SQUASHFS_POLICY_H
#include <stdbool.h>
#include <sys/stat.h>
#include <sys/statvfs.h>

static bool squashfs_data_policy(unsigned long type, unsigned long flags,
                                 mode_t mode, bool directory)
{
    const unsigned long required = ST_RDONLY | ST_NOSUID | ST_NODEV | ST_NOEXEC;
    return type == 0x73717368UL && (flags & required) == required
        && !(mode & (S_ISUID | S_ISGID))
        && (directory ? S_ISDIR(mode) : S_ISREG(mode));
}
#endif
