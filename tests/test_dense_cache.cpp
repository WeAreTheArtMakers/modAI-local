// Exercise the same admission, eviction and read path used by the Metal window.
#include "dense_cache.hpp"
#include "predictive.hpp"
#include <cassert>
#include <limits>
#include <string>
using namespace modai_dense;

struct ModelPage {
    static inline bool purged = false, refuse = false;
    std::vector<unsigned char> data;
    bool save(const void* from, size_t n) {
        if (refuse) return false;
        data.resize(n);
        std::memcpy(data.data(), from, n);
        return true;
    }
    bool load(void* to, size_t n) {
        if (purged) return false;
        assert(data.size() == n);
        std::memcpy(to, data.data(), n);
        return true;
    }
};

int main() {
    assert(ceiling(nullptr)==0 && ceiling("0")==0 && ceiling("512")==512*MiB);
    assert(ceiling("2048")==2048*MiB);
    for (const char* raw : {"", "3", "-4", " 4", "+4", "8.0", "2049", "2052", "10240", "4x"}) {
        try { ceiling(raw); assert(false); } catch (const std::invalid_argument&) {}
    }
    // A previous run can rank a page but cannot provide bytes or initiate reads.
    Cache<ModelPage> warm;
    Stats ws;
    warm.configure(block);
    warm.plan(true);
    assert(!warm.seed("0:999,") && !warm.seed("invalid"));
    assert(warm.seed("4096:4194304,")==1);
    warm.begin();
    warm.resize(block,ws);
    std::vector<unsigned char> dst(block);
    int fresh=0;
    auto load=[&](size_t off,size_t n,void* output) {
        assert(off==4096 && n==block);
        std::memset(output,++fresh,n);
    };
    assert(!fresh && !warm.reserved());
    warm.fetch(4096,block,dst.data(),load,ws);
    warm.fetch(4096,block,dst.data(),load,ws);
    assert(fresh==1 && ws.hits==1 && dst.back()==1);
    warm.resize(0,ws);
    warm.fetch(4096,block,dst.data(),load,ws);
    assert(fresh==2 && !warm.reserved() && dst.back()==2);
    // One bounded read. Never use partial bytes or the wrong range.
    StreamWindow ctl;
    ctl.observe(false, false);
    assert(ctl.limit==2*MiB);
    ctl.observe(true, true);
    assert(ctl.limit==MiB && !ctl.admit() && !ctl.admit() && !ctl.admit() && ctl.admit());
    for (int i=0; i<8; ++i) ctl.observe(true, false);
    assert(ctl.limit==block && ctl.grows==2 && ctl.shrinks==2);
    Lookahead ahead;
    auto source_file=std::tmpfile();
    assert(source_file);
    std::fill(dst.begin(),dst.end(),42);
    assert(std::fwrite(dst.data(),1,block,source_file)==block);
    std::fflush(source_file);
    auto fd=fileno(source_file);
    assert(!ahead.start(fd,block,1,block,block));
    assert(!ahead.start(fd,block,0,block,block-1));
    assert(!ahead.start(fd,block,0,block+1,2*block));
    assert(ahead.start(fd,block,0,block,block));
    assert(!ahead.start(fd,block,0,block,block));
    dst.back()=0;
    assert(!ahead.take_prefix(1,block,dst.data()) && !ahead.take_prefix(0,MiB,dst.data()));
    assert(ahead.take_prefix(0,block,dst.data())==block && dst.back()==42);
    assert(ahead.used==1 && ahead.served==block && !ahead.pending());
    assert(ahead.start(fd,block,0,block,block));
    ahead.discard();
    assert(!ahead.take_prefix(0,block,dst.data()) && ahead.discarded==1);
    // A truncated file must fall back to the normal checked path.
    ctl.observe(false, false);
    Lookahead partial(&ctl);
    assert(partial.start(fd,block,0,block,block));
    dst.back()=0;
    assert(!partial.take_prefix(0,2*MiB,dst.data()));
    auto prefix=partial.take_prefix(0,block,dst.data());
    assert(prefix==2*MiB && partial.served==prefix && partial.partial==1 && dst.back()==0);
    assert(pread(fd,dst.data()+prefix,block-prefix,prefix)==long(block-prefix));
    assert(dst.back()==42);
    assert(ahead.start(fd,2*block,block,block,block));
    assert(!ahead.take_prefix(block,block,dst.data()) && ahead.failed==1);
    std::fclose(source_file);
    Budget b;
    const auto total = uint64_t(16)<<30;
    auto sample=[&](int percent=20, double swap=0, bool stale=false) {
        b.observe(percent,swap,total,stale);
    };
    sample(); sample(); assert(!b.bytes);
    sample(); assert(b.bytes == 64*MiB);
    Budget forecast = b;
    forecast.observe(15,0,total,false);
    assert(forecast.falling && forecast.bytes==48*MiB);
    forecast.observe(16,0,total,false);
    assert(!forecast.falling && forecast.bytes==48*MiB);
    forecast.observe(18,64,total,false);
    assert(!forecast.bytes && forecast.previous==-1);
    for (int i=0;i<100;i++) sample();
    assert(b.bytes>512*MiB && b.bytes <= total/16 && b.bytes<=total/200*8);
    sample(14); assert(b.bytes<=total/200*2);
    size_t before=b.bytes; sample(14,1); assert(b.bytes && b.bytes<=before/2);
    sample(18,64); assert(!b.bytes);
    for (int i=0;i<6;i++) sample();
    sample(20,0,true); assert(!b.bytes && !b.quiet);
    for (int i=0;i<3;i++) sample();
    sample(-1,0); assert(!b.bytes);
    for (int i=0;i<3;i++) sample();
    sample(20,std::numeric_limits<double>::quiet_NaN()); assert(!b.bytes);
    Cache<ModelPage> c;
    c.configure(block);
    Stats st;
    c.resize(2*block,st);
    std::vector<unsigned char> out(block,0);
    int reads=0;
    auto read=[&](size_t off, size_t n, void* dest) {
        ++reads;
        std::memset(dest, int(1+off/block), n);
    };
    auto fetch=[&](size_t offset=0, size_t n=block) {
        out[0]=out[n-1]=0;
        c.fetch(offset,n,out.data(),read,st);
        assert(out[0]==1+offset/block && out[n-1]==out[0]);
    };
    c.begin(); fetch(); fetch(); assert(reads==2 && !c.reserved());
    c.begin(); fetch(); fetch(block); assert(c.reserved()==block);
    c.begin(); fetch(block); fetch(); fetch(0,MiB);
    assert(reads==6 && st.hits==1 && st.saved==block && st.peak==block);
    // A discarded block or a failed allocation must never supply a hit.
    ModelPage::purged=true; ModelPage::refuse=true;
    fetch(); assert(reads==7 && st.lost==1 && !c.reserved() && !st.failed);
    for (int i=0;i<4;i++) c.begin();
    fetch(); assert(reads==8 && st.failed==1);
    ModelPage::purged=false; ModelPage::refuse=false;
    for (int i=0;i<4;i++) c.begin();
    bool caught=false;
    try {
        c.fetch(0,block,out.data(),[](size_t,size_t,void*) {throw std::runtime_error("interrupted");},st);
    } catch (const std::runtime_error&) { caught=true; }
    assert(caught && !c.reserved());
    fetch(); assert(reads==9 && c.reserved()==block);
    c.resize(0,st); assert(st.dropped==2 && c.reserved()==0);
    fetch(); assert(reads==10);
    Cache<ModelPage> off;
    off.configure(0); off.resize(block,st);
    for (int i=0;i<3;i++) { off.begin(); off.fetch(0,block,out.data(),read,st); }
    assert(!off.reserved() && reads==13);
    Cache<ModelPage> staged;
    std::vector<unsigned char> scratch(block*4, 0);
    staged.configure(block*2);
    staged.lend(scratch.data(), scratch.size());
    staged.resize(2*block, st);
    for(int i=0;i<2;i++) {
        staged.begin();
        staged.protect(3*block, st);
        staged.fetch(0,block,scratch.data(),read,st);
        staged.fetch(block,block,scratch.data()+block,read,st);
    }
    assert(scratch[3*block]==1 && scratch[3*block-1]==0 && reads==17);
    ModelPage::purged=true;
    staged.fetch(block,block,scratch.data(),read,st);
    staged.fetch(0,block,scratch.data(),read,st);
    assert(reads==18 && scratch[0]==1 && staged.reserved()==block);
    staged.protect(3*block+1,st);
    assert(!staged.reserved());
    scratch[3*block]=99;
    staged.fetch(0,block,scratch.data(),read,st);
    assert(scratch[0]==1 && scratch[3*block]==99 && reads==19);
#ifdef __APPLE__
    // A real Mach page can be reclaimed at any time. A hit must be exact.
    Page page;
    std::vector<unsigned char> source(block);
    for (size_t i=0;i<block;i++) source[i]=i%251;
    assert(page.save(source.data(),block));
    if (page.load(out.data(),block)) assert(out==source);
#endif
}
