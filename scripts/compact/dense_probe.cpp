// Compare logical dense reads and verify bytes against the same immutable file.
// No model server or generation. For the exact pinned conversion see README.md.
#include "dense_cache.hpp"
#include <cerrno>
#include <cstdio>
#include <fcntl.h>
#include <unistd.h>

using namespace modai_dense;

int main(int argc, char** argv) {
#ifndef __APPLE__
    std::fprintf(stderr, "This lab requires macOS.\n");
    return 1;
#else
    if (argc != 2) {
        std::fprintf(stderr, "Usage: dense_probe /path/to/Compact.gguf\n");
        return 2;
    }
    const int fd = open(argv[1], O_RDONLY);
    if (fd < 0 || fcntl(fd, F_NOCACHE, 1)) {
        std::perror("open Compact GGUF");
        return 3;
    }
    constexpr size_t first = 25559040;  // blk.0.attn_qkv.weight in the documented conversion
    auto read = [&](size_t pos, size_t bytes, void* dst) {
        for (size_t n=0; n<bytes;) {
            auto got = pread(fd, static_cast<char*>(dst)+n, bytes-n, pos+n);
            if (got<0 && errno==EINTR) continue;
            if (got<=0) throw std::runtime_error("incomplete read");
            n += size_t(got);
        }
    };
    try {
        char magic[4];
        read(0, 4, magic);
        if (std::memcmp(magic,"GGUF",4)) throw std::runtime_error("expected a GGUF file");
        std::vector<char> scratch(16*block), reference(block);
        for (size_t cap : {size_t(0), 4*block}) {
            Cache<Page> cache;
            cache.configure(cap);
            cache.lend(scratch.data(), scratch.size());
            Stats stats;
            for (int pass=1; pass<=5; ++pass) {
                size_t start=stats.read, saved=stats.saved;
                cache.begin();
                cache.resize(pass==5 ? 0 : cap, stats);
                cache.protect(block,stats);
                for (int i=0; i<4; ++i) {
                    size_t off=first+i*block;
                    std::memset(scratch.data(),0,block);
                    cache.fetch(off,block,scratch.data(),read,stats);
                    read(off,block,reference.data());
                    if (std::memcmp(scratch.data(),reference.data(),block))
                        throw std::runtime_error("dense cache bytes differ");
                }
                std::printf("cap=%zu pass=%d read=%zu saved=%zu reserved=%zu lost=%zu dropped=%zu failures=%zu\n",
                        cap,pass,stats.read-start,stats.saved-saved,cache.reserved(),stats.lost,stats.dropped,stats.failed);
            }
        }
    } catch (const std::exception& error) {
        std::fprintf(stderr,"%s\n",error.what());
        close(fd);
        return 4;
    }
    close(fd);
#endif
}
