"""Exercise the real Metal slot allocator without a model or Metal device."""
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


@pytest.mark.skipif(not shutil.which("c++"), reason="requires a C++ compiler")
def test_cache_matches_direct_routing(tmp_path):
    src = tmp_path / "routes.cpp"
    src.write_text(r"""
#include "expert_cache.hpp"
#include "head_tiles.hpp"
#include <assert.h>
int main() {
    for (int width=-1; width<=6; ++width) {
        ExpertCache c(width);
        int slots[256]={}, ids[1536], hits=0;
        unsigned seed=135;
        for (int turn=0; turn<4000; ++turn) {
            int layer=turn%40;
            int n=turn%79==0 ? 1536 : turn%91==0 ? 512 : turn%5==0 ? 192 : 8;
            bool want[256]={}, used[256]={};
            for (int i=0; i<n; ++i) {
                seed=seed*1664525u+1013904223u;
                ids[i]=n>=512 ? i%256 : i<3 ? 5 : seed>>24;
                want[ids[i]]=true;
            }
            unsigned spare=(turn%89==0) ? 0 : turn%4==0 ? 32 : 256;
            int unique=c.plan(layer,ids,n,[](int id){return 1024u*(1+id);},spare);
            for (int j=0; j<unique; ++j) {
                auto e=c.next();
                assert(e.id>=0 && e.id<256 && want[e.id]);
                want[e.id]=false;
                assert(e.slot>=0 && e.slot<256 && !used[e.slot]);
                if (width<0) assert(unsigned(e.slot)<unique+spare);
                used[e.slot]=true;
                int value=1+layer*256+e.id;
                if (e.hit) {
                    ++hits;
                    assert(slots[e.slot]==value);
                } else {
                    slots[e.slot]=value;
                    c.filled(e);
                }
            }
            for (bool missing:want) assert(!missing);
        }
        assert(width ? hits>0 : !hits);
    }
    PrefillPolicy policy;
    assert(policy.target==64);
    for (int j=0; j<3; ++j) policy.observe(20,0,1440);
    assert(policy.target==192 && policy.chunk(169,169)==169);
    policy.observe(14,0,740);
    assert(policy.target==128);
    policy.observe(13,1,1024);
    assert(policy.target==96);
    policy.observe(17,64,1900);
    assert(policy.target==64);
    for (int n=1; n<=2048; ++n) {
        int pos=0;
        while (pos<n) {
            policy.observe(19, pos%113==1 ? 900 : 0,1300);
            int group=policy.chunk(n-pos,128);
            assert(group>0 && group<=128 && group<=policy.target && pos+group<=n);
            pos+=group;
        }
        assert(pos==n);
    }
    policy.observe(-1,-1,2000);
    assert(policy.target==64 && !policy.chunk(25,193));
    size_t bytes=0, logits=0;
    for(int first=0; first<HeadTiles::rows; first+=HeadTiles::block) {
        auto t=HeadTiles::at(first);
        assert(t.input==bytes && t.output==logits && t.bytes<=HeadTiles::scratch && t.rows>0);
        bytes+=t.bytes; logits+=t.rows*sizeof(float);
    }
    assert(bytes==size_t(248320)*2176 && logits==248320*sizeof(float));
    try { HeadTiles::at(1); assert(false); } catch(const std::invalid_argument&) {}
    int old=1, hot[]={2,2,2};
    ExpertCache c(1);
    c.plan(0,&old,1);
    auto a=c.next();
    c.filled(a);
    c.plan(0,&old,1);
    assert(c.next().hit);
    c.plan(0,hot,3);
    auto b=c.next();
    assert(!b.hit && b.slot==a.slot);
    // Interrupted overwrite, no filled() call: neither tag is valid.
    c.plan(0,&old,1);
    assert(!c.next().hit);
    c.plan(0,hot,3);
    assert(!c.next().hit);
    try { c.plan(40,hot,3); assert(false); } catch(const std::runtime_error&) {}
    int invalid=256;
    try { c.plan(1,&invalid,1); assert(false); } catch(const std::runtime_error&) {}
}
""")
    flags = []
    if sys.platform == "darwin":
        sdk = subprocess.check_output(["xcrun", "--show-sdk-path"], text=True).strip()
        flags = ["-isystem", sdk + "/usr/include/c++/v1"]
    program = tmp_path / "routes"
    include = Path(__file__).resolve().parents[1] / "scripts" / "compact"
    subprocess.run(["c++", "-std=c++17", *flags, "-I", include, src, "-o", program], check=True, timeout=60)
    subprocess.run([program], check=True, timeout=20)
