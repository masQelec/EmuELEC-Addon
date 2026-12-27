"""Generate both syscall policies through real libseccomp (no sandbox changes)."""
import ctypes as C
from ctypes.util import find_library
from pathlib import Path
import re
import tempfile
import unittest


class Compare(C.Structure):
    _fields_ = [("arg", C.c_uint), ("op", C.c_int), ("datum_a", C.c_uint64),
                ("datum_b", C.c_uint64)]


class DualFilter(unittest.TestCase):
    def test_clone3_is_resolved_dynamically_in_production(self):
        source = (Path(__file__).resolve().parents[1] / "tools/src/seccomp-launch.c").read_text()
        self.assertNotIn("SCMP_SYS(clone3)", source)
        self.assertIn('seccomp_syscall_resolve_name("clone3")', source)
        self.assertIn('seccomp_syscall_resolve_name_arch(expected, "clone3")', source)
        self.assertIn('if (native < 0 || target < 0)', source)
        self.assertIn('seccomp_rule_add(filter, SCMP_ACT_ERRNO(ENOSYS), native, 0)', source)

    def test_both_architectures_have_the_deny_policy(self):
        library = find_library("seccomp")
        if not library:
            self.skipTest("libseccomp host library absent")
        lib = C.CDLL(library)
        def signature(name, restype, *args):
            fn = getattr(lib, name)
            fn.restype = restype
            fn.argtypes = args
            return fn
        ptr, uint, integer = C.c_void_p, C.c_uint, C.c_int
        init = signature("seccomp_init", ptr, uint)
        release = signature("seccomp_release", None, ptr)
        native = signature("seccomp_arch_native", uint)()
        add = signature("seccomp_arch_add", integer, ptr, uint)
        remove = signature("seccomp_arch_remove", integer, ptr, uint)
        attr = signature("seccomp_attr_set", integer, ptr, integer, uint)
        resolve_arch = signature("seccomp_syscall_resolve_name_arch", integer, uint, C.c_char_p)
        resolve = signature("seccomp_syscall_resolve_name", integer, C.c_char_p)
        rule = signature("seccomp_rule_add_array", integer, ptr, uint, integer, uint, C.POINTER(Compare))
        merge = signature("seccomp_merge", integer, ptr, ptr)
        export = signature("seccomp_export_pfc", integer, ptr, integer)
        source = (Path(__file__).resolve().parents[1] / "tools/src/seccomp-launch.c").read_text()
        names = re.findall(r'"([a-z0-9_]+)"', source.split("blocked[] = {", 1)[1].split("};", 1)[0])
        self.assertIn("mount", names)
        self.assertIn("ptrace", names)
        contexts = []
        try:
            for arch in (0x40000028, 0xC00000B7):  # ARM and AArch64
                ctx = init(0x7FFF0000)
                self.assertTrue(ctx)
                contexts.append(ctx)
                if native != arch:
                    self.assertEqual(add(ctx, arch), 0)
                    self.assertEqual(remove(ctx, native), 0)
                self.assertEqual(attr(ctx, 2, 0), 0)
                for name in names:
                    if resolve_arch(arch, name.encode()) >= 0:
                        self.assertEqual(rule(ctx, 0x50001, resolve(name.encode()), 0, None), 0, name)
                for flag in (0x20000, 0x4000000, 0x8000000, 0x10000000,
                             0x20000000, 0x40000000, 0x2000000):
                    comparison = Compare(0, 7, flag, flag)
                    self.assertEqual(rule(ctx, 0x50001, resolve(b"clone"), 1, C.byref(comparison)), 0)
                clone3 = resolve(b"clone3")
                self.assertGreaterEqual(clone3, 0)
                self.assertEqual(resolve_arch(arch, b"clone3"), 435)
                self.assertEqual(rule(ctx, 0x50026, clone3, 0, None), 0)
                for name in (b"socket", b"socketpair"):
                    comparison = Compare(0, 1, 1, 0)
                    self.assertEqual(rule(ctx, 0x50001, resolve(name), 1, C.byref(comparison)), 0)
            self.assertEqual(merge(*contexts), 0)
            contexts.pop()  # merged context consumed by libseccomp
            with tempfile.TemporaryFile() as output:
                self.assertEqual(export(contexts[0], output.fileno()), 0)
                output.seek(0)
                text = output.read().decode()
            parts = re.split(r"# filter for arch ", text)[1:]
            self.assertEqual(len(parts), 2)
            for part in parts:
                for name in ("mount", "ptrace", "clone", "clone3", "socket", "socketpair"):
                    self.assertRegex(part, r'filter for syscall "' + name + '"')
                self.assertRegex(part, r'(?s)filter for syscall "clone3" \(435\).*?action ERRNO\(38\);')
        finally:
            for context in contexts:
                release(context)
