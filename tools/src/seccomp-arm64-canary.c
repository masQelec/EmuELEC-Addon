/* No libc or dynamic interpreter: check inherited ARM64 seccomp on real NG. */
#if !defined(__aarch64__)
#error Expected AArch64
#endif
static long call(long nr, long a, long b, long c, long d)
{
    register long x0 __asm__("x0") = a;
    register long x1 __asm__("x1") = b;
    register long x2 __asm__("x2") = c;
    register long x3 __asm__("x3") = d;
    register long x8 __asm__("x8") = nr;
    __asm__ volatile("svc 0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x3), "r"(x8) : "memory");
    return x0;
}
void _start(void)
{
    int pair[2];
    long result = call(198, 2, 2, 0, 0); /* AF_INET/SOCK_DGRAM */
    if (result >= 0) call(57, result, 0, 0, 0);
    int ok = (result == -1 && call(167, 39, 0, 0, 0) == 1 &&
              call(167, 21, 0, 0, 0) == 2 &&
              call(199, 1, 1, 0, (long)pair) == 0);
    if (ok) {
        call(57, pair[0], 0, 0, 0);
        call(57, pair[1], 0, 0, 0);
        /* clone3 explicitly returns ENOSYS under the common policy. */
        ok = call(435, 0, 0, 0, 0) == -38;
    }
    call(93, ok ? 0 : 125, 0, 0, 0);
    __builtin_unreachable();
}
