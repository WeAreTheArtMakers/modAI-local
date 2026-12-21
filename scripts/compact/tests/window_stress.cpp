// Standalone correctness replay. The pressure signal is synthetic.
// No model files or privileged operations are needed.
#include "predictive.hpp"
#include <cassert>
#include <cstdio>
#include <vector>

int main() {
    using namespace modai_dense;
    auto file = std::unique_ptr<FILE,decltype(&std::fclose)>(std::tmpfile(),std::fclose);
    assert(file);
    std::vector<unsigned char> bytes(2 * block), out(block);
    for (size_t i = 0; i < bytes.size(); ++i)
        bytes[i] = static_cast<unsigned char>((i * 137 + i / 977) % 251);
    assert(std::fwrite(bytes.data(), 1, bytes.size(), file.get()) == bytes.size());
    assert(std::fflush(file.get()) == 0);
    const int fd = fileno(file.get());
    StreamWindow window;
    Lookahead read(&window);
    size_t comparisons = 0, foreground = 0;
    for (size_t i = 0; i < 96; ++i) {
        // Simulate repeated quiet, paging and recovery phases.
        const size_t off = i % 2 * block;
        const size_t room = (i % 16 == 5) ? 0 : block;
        if (window.admit() && read.start(fd, bytes.size(), off, block, room)) {
            assert(room >= block);
            assert(!read.take_prefix(block - off, block, out.data()));
            if (i % 16 == 2 || i % 16 == 3) read.discard();
        }
        std::fill(out.begin(), out.end(), 0xFF);
        const size_t got = read.take_prefix(off, block, out.data());
        assert(got <= block);
        if (got < block) {
            const size_t remaining = block - got;
            assert(::pread(fd, out.data()+got, remaining, off+got) == ssize_t(remaining));
            foreground += remaining;
        }
        assert(std::memcmp(out.data(), bytes.data()+off, block) == 0);
        ++comparisons;
    }
    assert(read.served + foreground == comparisons * block);
    assert(!read.failed && read.discarded && read.partial && window.shrinks && window.grows);
    std::printf("checks=%zu bytes=%zu issued=%zu used=%zu discarded=%zu partial=%zu "
                "up=%zu down=%zu skipped=%zu errors=%zu\n", comparisons, comparisons * block,
                read.issued, read.used, read.discarded, read.partial, window.grows,
                window.shrinks, window.skipped, read.failed);
}
