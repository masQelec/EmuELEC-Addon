"""The live GX submission must not allocate even when operator new fails."""
import importlib.util
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from native_pause_skin import geometry, NAME
from pause_menu_assets import assets

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("prepare_galaxy_pause", ROOT/"tools/prepare-galaxy-pause.py")
adapter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapter)


class Streaming(unittest.TestCase):
    @unittest.skipUnless(shutil.which("g++"), "C++ compiler unavailable")
    def test_draw_has_no_game_heap_allocation(self):
        lines = (ROOT/"tools/src/galaxy-menu-r23.patch").read_text().splitlines()
        start = next(i for i, line in enumerate(lines) if line.startswith("+    // R26 native pause:"))
        end = next(i for i in range(start,len(lines)) if lines[i].startswith("     auto text="))
        reader = "\n".join(line[1:] for line in lines[start:end] if line.startswith("+"))
        source = """
#include <array>
#include <vector>
#include <cstdio>
#include <cstring>
#include <cstdlib>
#include <new>
using u8=unsigned char;
using u16=unsigned short;
static bool deny=false;
void* operator new(std::size_t n){if(deny)throw std::bad_alloc();if(auto p=std::malloc(n))return p;throw std::bad_alloc();}
void operator delete(void* p) noexcept{std::free(p);}
void operator delete(void* p,std::size_t) noexcept{std::free(p);}
namespace galaxy::platform {
struct { unsigned focus; bool confirming; } menu{};
struct Vertex {float x,y; u8 r,g,b,a;};
std::vector<Vertex> home_menu_geometry(){
    std::vector<Vertex> result;
    auto rectangle=[&](float x,float y,float width,float height,std::array<u8,3> color){
        for(auto point:std::array<std::array<float,2>,6>{{{x,y},{x+width,y},{x+width,y+height},{x,y},{x+width,y+height},{x,y+height}}})result.push_back({point[0],point[1],color[0],color[1],color[2],255});
    };
""" + reader + """
    rectangle(-1,-1,2,2,{0,0,0});
    return result;
}
}
static unsigned actual, expected;
enum {GX_TRIANGLES,GX_VTXFMT4};
void GXBegin(int,int,u16 n){expected=n;actual=0;}
void GXPosition2f32(float,float){++actual;}
void GXColor4u8(u8,u8,u8,u8){}
void GXEnd(){if(actual!=expected||actual==0)std::abort();}
struct RSO { static void HBMDraw(); };
void RSO::HBMDraw(){
    const auto vertices=galaxy::platform::home_menu_geometry();
    if(vertices.empty())return;
    GXBegin(GX_TRIANGLES,GX_VTXFMT4,static_cast<u16>(vertices.size()));
    for(const auto& v:vertices){GXPosition2f32(v.x,v.y);GXColor4u8(v.r,v.g,v.b,v.a);}GXEnd();
}
"""
        source = adapter.stream_geometry(source) + """
int main(){
    deny=true;
    for(unsigned i=0;i<5;++i){
        galaxy::platform::menu.focus=i<3?i:i-2;
        galaxy::platform::menu.confirming=i>=3;
        RSO::HBMDraw();
    }
    deny=false;
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            (folder/"test.cpp").write_text(source)
            subprocess.run(["g++","-std=c++17","-Wall","-Wextra","-Werror","test.cpp","-o","test"],cwd=folder,check=True)
            for _, atlas in assets():
                (folder/NAME).write_bytes(geometry(atlas))
                subprocess.run(["./test"],cwd=folder,check=True)
            (folder/NAME).unlink()
            subprocess.run(["./test"],cwd=folder,check=True)
