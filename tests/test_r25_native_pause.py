"""The real C++ adapter and privileged staging agree on a bounded data ABI."""
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest

from native_pause_skin import (MAGIC, NAME, RECT, geometry, key, publish, stage,
                               validate)
from pause_theme import FALLBACK, LABEL_W, LABEL_H, LABELS, Palette, SKIN_BYTES, SKIN_MAGIC

ROOT = Path(__file__).resolve().parents[1]
SECRET = "a"*64


def atlas():
    data = bytearray(LABEL_W*LABEL_H*len(LABELS))
    for label in range(len(LABELS)):
        base = label*LABEL_W*LABEL_H
        for y in range(5, 25):
            data[base+y*LABEL_W:base+y*LABEL_W+10+label] = b"\xff"*(10+label)
    return bytes(data)


class NativePause(unittest.TestCase):
    def test_geometry_and_hostile_dimensions(self):
        palette = Palette(0x112233, 0x445566, 0xffffff, 0xffffff, 0xffffff)
        data = geometry(atlas(), palette)
        validate(data)
        self.assertIn(RECT.pack(126, 110, 388, 52, 0x44, 0x55, 0x66), data)
        for bad in (data[:-1], data+b"x", b"nope", MAGIC+struct.pack("<I", 10001),
                    data[:12]+RECT.pack(640, 0, 1, 1, 0, 0, 0)+data[23:]):
            with self.assertRaises(ValueError):
                validate(bad)

    def test_artwork_and_icon_budget(self):
        skin = SKIN_MAGIC + b"\1" + bytes([90, 100, 110, 255])*((SKIN_BYTES-9)//4)
        data = geometry(atlas(), FALLBACK, skin)
        validate(data)
        self.assertIn(RECT.pack(80, 30, 480, 5, 90, 100, 110), data)
        self.assertIn(RECT.pack(142, 124, 24, 1, 90, 100, 110), data)

    def test_private_transfer_cleanup_and_reject_links(self):
        with tempfile.TemporaryDirectory() as work:
            runtime, lane = Path(work)/"runtime", Path(work)/"lane"
            runtime.mkdir(mode=0o700)
            lane.mkdir()
            identity = (os.getuid(), os.getgid())
            data = geometry(atlas())
            with publish(runtime, SECRET, data):
                stage(runtime, SECRET, lane, identity)
                self.assertEqual((lane/NAME).read_bytes(), data)
                self.assertEqual((lane/NAME).stat().st_mode & 0o777, 0o444)
                (lane/NAME).unlink()
                (runtime/key(SECRET)).chmod(0o644)
                with self.assertRaises(PermissionError):
                    stage(runtime, SECRET, lane, identity)
            self.assertFalse((runtime/key(SECRET)).exists())
            (runtime/key(SECRET)).symlink_to("/dev/zero")
            with self.assertRaises(OSError):
                stage(runtime, SECRET, lane, identity)

    @unittest.skipUnless(shutil.which("g++"), "C++ compiler unavailable")
    def test_real_native_reader(self):
        patch = (ROOT/"tools/src/galaxy-menu-r23.patch").read_text().splitlines()
        start = next(i for i, line in enumerate(patch) if line.startswith("+    // R25 native pause:"))
        end = next(i for i in range(start, len(patch)) if patch[i].startswith("     auto text="))
        code = "\n".join(line[1:] for line in patch[start:end] if line.startswith("+"))
        source = """
#include <array>
#include <cstdio>
#include <cstring>
#include <vector>
#include <cstdlib>
using u8=unsigned char;
struct { unsigned focus; bool confirming; } menu;
std::vector<int> draw(){
    std::vector<int> result;
    auto rectangle=[&](float,float,float,float,std::array<u8,3>){
        for(int i=0;i<6;++i)result.push_back(1);
    };
""" + code + """
    return result;
}
int main(int argc,char** argv){
    if(argc!=4)return 10;
    menu.focus=std::atoi(argv[1]); menu.confirming=std::atoi(argv[2]);
    const auto result=draw();
    return result.size()==static_cast<unsigned>(std::atoi(argv[3]))?0:1;
}
"""
        data = geometry(atlas())
        counts = []
        offset = len(MAGIC)
        for _ in range(5):
            n, = struct.unpack_from("<I",data,offset)
            counts.append(n*6)
            offset += 4+n*RECT.size
        with tempfile.TemporaryDirectory() as work:
            path = Path(work)
            (path/"reader.cpp").write_text(source)
            subprocess.run(["g++","-std=c++17","-Wall","-Wextra","-Werror",
                            "reader.cpp","-o","reader"], cwd=path, check=True)
            (path/NAME).write_bytes(data)
            for i,(focus,confirm) in enumerate(((0,0),(1,0),(2,0),(1,1),(2,1))):
                subprocess.run(["./reader",str(focus),str(confirm),str(counts[i])],
                               cwd=path, check=True)
            for corrupt in (data[:-1], data+b"x", MAGIC+struct.pack("<I",10001),
                            data[:12]+RECT.pack(640,0,1,1,0,0,0)+data[23:]):
                (path/NAME).write_bytes(corrupt)
                subprocess.run(["./reader","0","0","0"],cwd=path,check=True)
            (path/NAME).unlink()
            subprocess.run(["./reader","0","0","0"],cwd=path,check=True)
