"""Loop asset and actual patched selection/control-flow regressions."""
from array import array
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from package import FRONTEND_PATCHES, ES_SPANISH_EXTRA

ROOT = Path(__file__).resolve().parents[1]
NAME = "frontend-r34-fix1-loop.patch"
PATCH = ROOT / "tools/src" / NAME
ASSETS = ROOT / "addon/resources/retro-music"


class R34Fix1(unittest.TestCase):
    def test_patch_and_packaging_contract(self):
        patch = PATCH.read_text()
        self.assertEqual(FRONTEND_PATCHES[-1], NAME)
        self.assertIn(("BACKGROUND SONG", "CANCIÓN DE FONDO"), ES_SPANISH_EXTRA)
        self.assertIn('fixedLoop ? -1 : 1', patch)
        self.assertIn('Mix_HookMusicFinished(fixedLoop ? nullptr', patch)
        self.assertIn('initialBackgroundSong', patch)
        self.assertIn('nextBackgroundSong()', patch)
        self.assertIn('masqelec.backgroundSong', (ROOT / 'tools/repackage-r29.py').read_text())
        self.assertIn('mStringMap["masqelec.backgroundSong"]', patch)

    def test_mastered_loops(self):
        manifest = json.loads((ASSETS / "manifest.json").read_text())
        self.assertEqual(manifest["schema"], 2)
        self.assertEqual(manifest["default"], "8bit/Pixel Sunrise.ogg")
        self.assertEqual(len(manifest["tracks"]), 9)
        for name, row in manifest["tracks"].items():
            with self.subTest(name=name):
                self.assertEqual(len(row["source_sha256"]), 64)
                self.assertEqual(row["overlap_samples"], 12348)
                self.assertEqual(row["rate"], 44100)
                self.assertGreater(row["samples"], 8*44100)
                self.assertLess(row["seam_step"], row["normal_step_p99"])
                self.assertGreater(row["seam_min_rms"], .01)
                self.assertTrue(.5 < row["seam_rms_ratio"] < 2)

    @unittest.skipUnless(shutil.which("ffmpeg"), "optional decoded waveform check")
    def test_decoded_audio_has_no_silence_at_seam(self):
        tracks = json.loads((ASSETS / "manifest.json").read_text())["tracks"]
        for name, row in tracks.items():
            with self.subTest(name=name):
                decoded = subprocess.check_output([
                    "ffmpeg", "-v", "error", "-nostdin", "-i", str(ASSETS / name),
                    "-f", "f32le", "-ac", "2", "-ar", "44100", "-"])
                y = array("f")
                y.frombytes(decoded)
                if sys.byteorder != "little":
                    y.byteswap()
                self.assertEqual(len(y), row["samples"] * 2)
                seam = max(abs(y[0]-y[-2]), abs(y[1]-y[-1]))
                self.assertAlmostEqual(seam, row["seam_step"], places=5)
                n = 4410
                rms = lambda values: math.sqrt(sum(v*v for v in values)/len(values))
                self.assertGreater(min(rms(y[:n]), rms(y[-n:])), .01)
                self.assertLess(seam, row["normal_step_p99"])

    @unittest.skipUnless(shutil.which("g++"), "host C++ test compiler unavailable")
    def test_persistent_selection_actual_patch_logic(self):
        # Compile the actual new C++ methods from the patch with mocked external
        # settings/storage/mixer, not a Python reimplementation of the policy.
        p = PATCH.read_text().split("diff --git a/es-core/src/AudioManager.cpp",1)[1]
        p = p.split("diff --git a/es-core/src/AudioManager.h",1)[0]
        new = "\n".join(line[1:] for line in p.splitlines()
                        if line.startswith((" ", "+")) and not line.startswith("+++"))
        methods = new[new.index("// Default and bundled assets"):new.index(
            "    if (Settings::getInstance()->getBool(\"audio.useFavoriteMusic\"))\n    {",
            new.index("void AudioManager::playRandomMusic"))] + "}"
        change = new[new.index("void AudioManager::changePlaylist"):new.index(
            "\tif (theme == nullptr)", new.index("void AudioManager::changePlaylist"))] + "}"
        stub = r'''
#include <algorithm>
#include <cassert>
#include <cstdlib>
#include <memory>
#include <set>
#include <string>
#include <utility>
#include <vector>
using namespace std;
using Song = pair<string,string>;
static const string factory = "/bundled/8bit/Pixel Sunrise.ogg";
static set<string> files{factory, "/bundled/b.ogg", "/music/c.ogg"};
static int scans = 0, loads = 0, saves = 0, titles = 0;
static bool playing = false;
static vector<Song> fav;
struct Settings {
    string track; bool filter=false, enabled=true;
    static Settings* getInstance() { static Settings s; return &s; }
    static bool BackgroundMusic() { return getInstance()->enabled; }
    string getString(const string&) { return track; }
    bool getBool(const string&) { return filter; }
    void setString(const string&,const string& s) { track=s; }
    void setBool(const string&,bool s) { filter=s; }
    void saveFile() { ++saves; }
};
namespace Utils { namespace FileSystem {
    bool isRegularFile(const string& s) {return files.count(s);}
    bool isAudio(const string& s) {return files.count(s);}
    string getStem(const string& s) {return s;}
}}
struct Paths {
    static string getUserMusicPath(){return "/music";}
    static string getMusicPath(){return "/music";}
    static string getUserEmulationStationPath(){return "/es";}
};
struct FavoriteMusicManager {
    static string getFavoriteMusicFilePath(){return "/favorites";}
    static vector<Song> loadFavoriteSongs(const string&){return fav;}
};
struct ThemeData {};
int Mix_PlayingMusic(){return playing;}
struct AudioManager {
    int *mCurrentMusic=nullptr, object=1;
    string mCurrentMusicPath, mPlayingSystemThemeSong;
    void playMusic(string p){++loads; mCurrentMusic=&object; playing=true; mCurrentMusicPath=p;}
    void playSong(string){++titles;}
    void getMusicIn(const string& root, vector<string>& out) {
        ++scans; for (const auto& f:files) if(f.find(root+"/")==0) out.push_back(f);
    }
    vector<Song> backgroundSongChoices(bool);
    string backgroundSongSelection();
    void selectBackgroundSong(const string&);
    void nextBackgroundSong();
    void playRandomMusic(bool=true);
    void changePlaylist(const shared_ptr<ThemeData>&,bool=false);
};
'''
        main = r'''
int main(){
    setenv("MASQELEC_KODIELEC_MODE","1",1);
    setenv("MASQELEC_RETRO_MUSIC","/bundled",1);
    auto s=Settings::getInstance();
    AudioManager a;
    a.playRandomMusic();
    assert(a.mCurrentMusicPath==factory && loads==1 && scans==0);
    for(int i=0;i<100;++i) a.changePlaylist(make_shared<ThemeData>());
    a.changePlaylist(nullptr,true);
    assert(loads==1 && scans==0 && titles==1);
    a.selectBackgroundSong("/music/c.ogg");
    assert(s->track=="/music/c.ogg" && saves==1 && loads==2);
    a.changePlaylist(nullptr,true);
    assert(loads==2 && scans==0);
    AudioManager restarted;
    restarted.playRandomMusic();
    assert(restarted.mCurrentMusicPath==s->track && loads==3);
    files.erase("/music/c.ogg");
    restarted.changePlaylist(nullptr,true);
    assert(restarted.mCurrentMusicPath==factory && loads==4);
    s->filter=true;
    fav={{"/bundled/b.ogg","B"}};
    restarted.playRandomMusic();
    assert(restarted.mCurrentMusicPath=="/bundled/b.ogg");
    restarted.selectBackgroundSong(factory);
    assert(!s->filter && s->track==factory);
    restarted.nextBackgroundSong();
    assert(s->track=="/bundled/b.ogg");
    int count=loads;
    s->enabled=false;
    restarted.playRandomMusic();
    restarted.changePlaylist(nullptr,true);
    assert(loads==count);
}
'''
        with TemporaryDirectory() as work:
            source = Path(work) / "probe.cpp"
            output = Path(work) / "probe"
            source.write_text(stub + methods + "\n" + change + "\n" + main)
            subprocess.run(["g++", "-std=c++14", str(source), "-o", str(output)],
                           check=True, capture_output=True)
            subprocess.run([str(output)], check=True)
