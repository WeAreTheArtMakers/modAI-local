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
#include <assert.h>
int main() {
    for (int width=0; width<=6; ++width) {
        ExpertCache c(width);
        int slots[256]={}, ids[512], hits=0;
        unsigned seed=135;
        for (int turn=0; turn<4000; ++turn) {
            int layer=turn%40;
            int n=turn%91==0 ? 512 : turn%5==0 ? 192 : 8;
            bool want[256]={}, used[256]={};
            for (int i=0; i<n; ++i) {
                seed=seed*1664525u+1013904223u;
                ids[i]=n==512 ? i%256 : i<3 ? 5 : seed>>24;
                want[ids[i]]=true;
            }
            int unique=c.plan(layer,ids,n);
            for (int j=0; j<unique; ++j) {
                auto e=c.next();
                assert(e.id>=0 && e.id<256 && want[e.id]);
                want[e.id]=false;
                assert(e.slot>=0 && e.slot<256 && !used[e.slot]);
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
