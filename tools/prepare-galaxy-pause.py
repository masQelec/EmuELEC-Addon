#!/usr/bin/env python3
"""Apply the package-owned pause adapter and make its GX path allocation-free.

The pinned input is the unmodified native_home_menu.cpp; no game source or
assets are downloaded. Refuse unexpected code rather than silently patching it.
"""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile


def stream_geometry(source):
    # Keep the exported vector API for upstream diagnostics/tests. The live
    # renderer instead visits the very same rectangles into bounded storage.
    pattern = r"(?m)^(?P<signature>[^\n]*\bhome_menu_geometry\(\)\s*\{)"
    match = re.search(pattern, source)
    if not match:
        raise ValueError("Unexpected home_menu_geometry declaration")
    start = match.start()
    finish = source.index("\n}", match.end()) + 2
    body = source[match.end():finish-2]
    decl = re.search(r"std::vector<[^;\n]+>\s+result\s*;", body)
    if not decl:
        raise ValueError("Unexpected geometry vector")
    body = body[:decl.start()] + body[decl.end():]
    # The vector emission lambda is the first bounded rectangle helper.
    pattern = r"(?s)\s*(?:const\s+)?auto rectangle\s*=\s*\[&\]\([^\n]*\)\s*\{.*?\n\s*\};"
    body, count = re.subn(pattern, "", body, count=1)
    if count != 1 or "result.push_back" in body:
        raise ValueError("Unexpected rectangle helper")
    body = body.replace("return result;", "return;")
    body = re.sub(r"return\s*\{\s*\}\s*;", "return;", body)
    if re.search(r"\bresult\b", body):
        raise ValueError("Unexpected geometry allocation")
    visitor = """using PauseRectangle = void(*)(void*,float,float,float,float,std::array<u8,3>);
static void visit_home_menu(void* context, PauseRectangle emit){
    auto rectangle=[&](float x,float y,float w,float h,std::array<u8,3> c){emit(context,x,y,w,h,c);};
""" + body + "\n}"
    # This function is inside galaxy::platform, same as the original.
    wrapper = match["signature"] + "\n    " + decl.group() + """
    using Result=decltype(result);
    visit_home_menu(&result, [](void* context,float x,float y,float width,float height,std::array<u8,3> color){
        auto& result=*static_cast<Result*>(context);
        for(auto point:std::array<std::array<float,2>,6>{{{x,y},{x+width,y},{x+width,y+height},{x,y},{x+width,y+height},{x,y+height}}})
            result.push_back({point[0],point[1],color[0],color[1],color[2],255});
    });
    return result;
}"""
    source = source[:start] + visitor + "\n" + wrapper + source[finish:]
    # Snapshot once before GX state setup: no heap allocation and no risk of
    # a changed menu state between counting and drawing.
    start = source.index("void RSO::HBMDraw(")
    draw = source[start:]
    pattern = r"(?:const\s+)?auto\s+vertices\s*=\s*(?:galaxy::platform::)?home_menu_geometry\(\)\s*;"
    draw, n = re.subn(pattern, """struct PauseRect {float x,y,w,h;std::array<u8,3> rgb;};
    struct PauseBuffer { unsigned count; std::array<PauseRect,4096> rects; };
    static PauseBuffer buffer{};
    buffer.count=0;
    galaxy::platform::visit_home_menu(&buffer, [](void* context,float x,float y,float w,float h,std::array<u8,3> rgb){
        auto& b=*static_cast<PauseBuffer*>(context);
        if(b.count<b.rects.size())b.rects[b.count]={x,y,w,h,rgb};
        ++b.count;
    });
    const unsigned vertex_count=buffer.count*6;
    if(buffer.count>buffer.rects.size())return;""", draw, count=1)
    if n != 1:
        raise ValueError("Unexpected HBMDraw geometry acquisition")
    draw = draw.replace("vertices.empty()", "vertex_count==0").replace("vertices.size()", "vertex_count")
    draw = draw.replace("GXBegin(GX_TRIANGLES,GX_VTXFMT4,static_cast<u16>(vertex_count));",
                        "if(!vertex_count||vertex_count>65532u)return;\n    GXBegin(GX_TRIANGLES,GX_VTXFMT4,static_cast<u16>(vertex_count));")
    pattern = r"for\s*\(\s*const auto&\s+v\s*:\s*vertices\s*\)\s*\{\s*GXPosition2f32\(v.x,v.y\);\s*GXColor4u8\(v.r,v.g,v.b,v.a\);\s*\}"
    draw, n = re.subn(pattern, """for(unsigned i=0;i<buffer.count;++i){
        const auto& r=buffer.rects[i];
        const float x=r.x,y=r.y,w=r.w,h=r.h;
        for(auto point:std::array<std::array<float,2>,6>{{{x,y},{x+w,y},{x+w,y+h},{x,y},{x+w,y+h},{x,y+h}}}){
            GXPosition2f32(point[0],point[1]);GXColor4u8(r.rgb[0],r.rgb[1],r.rgb[2],255);
        }
    }""", draw, count=1)
    if n != 1 or re.search(r"\bvertices\b", draw) or "vertex_count>65532u" not in draw:
        raise ValueError("Unexpected HBMDraw GX submission")
    return source[:start]+draw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pristine", type=Path, help="original upstream source tree")
    parser.add_argument("output", type=Path, help="new native_home_menu.cpp")
    args = parser.parse_args()
    file = Path("src/platform/native_home_menu.cpp")
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        target = root / file
        target.parent.mkdir(parents=True)
        target.write_bytes((args.pristine / file).read_bytes())
        patch = Path(__file__).resolve().parent / "src/galaxy-menu-r23.patch"
        with patch.open("rb") as stream:
            subprocess.run(["patch", "--batch", "--forward", "--fuzz=0", "-p1"], stdin=stream, cwd=root, check=True)
        result = stream_geometry(target.read_text())
        with args.output.open("x", encoding="utf-8") as out:
            out.write(result)


if __name__ == "__main__":
    main()
