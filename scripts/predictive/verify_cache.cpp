// Hardware-independent graph tests and Apple lossless staging checks.
#include <algorithm>
#include <array>
#include <atomic>
#include <cassert>
#include <cstdio>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include <vector>
#include "graph.h"
#include "packed.h"
#include "hierarchy.h"

int main() {
    modai_graph g;
    g.nodes.resize(24);
    for (int i = 0; i < 20; ++i) {
        g.observe(0, {0}, 1);
        g.observe(16, {3}, 1);
    }
    assert(g.trusted() == 0 && g.confidence == 100);
    g.observe(0, {0}, 1);
    assert(g.trusted() == 19);
    g.observe(0, {0}, 2);
    assert(g.trusted() == -1 && g.last.empty());
    g.trials = 32;
    g.matches = 0;
    g.observe(0, {0}, 1);
    assert(g.trusted() == -1);
#ifdef __APPLE__
    setenv("MODAI_PACKED_EXPERTS", "1", 1);
    modai_packed store;
    std::vector<uint8_t> input(65536, 42), copy(input.size());
    for (int i=0; i<10; ++i) store.put(3, 0, input.size(), input.data());
    assert(store.packed == 1 && store.live < input.size());
    assert(!store.get(4, 0, input.size(), copy.data()));
    assert(!store.get(3, 8, input.size(), copy.data()));
    assert(!store.get(3, 0, input.size()-1, copy.data()));
    assert(store.get(3, 0, input.size(), copy.data()) && input == copy);
    store.entries.front().check ^= 1;
    assert(!store.get(3, 0, input.size(), copy.data()) && !store.enabled);
    modai_packed noise;
    uint32_t seed = 641;
    for (auto & b : input) {
        seed ^= seed << 13;
        seed ^= seed >> 17;
        seed ^= seed << 5;
        b = uint8_t(seed);
    }
    for (int i=0; i<12; ++i) noise.put(3, 0, input.size(), input.data());
    assert(!noise.enabled && !noise.live && noise.probes == 8);
    modai_ranges host(2*input.size());
    modai_ranges::range key{3, 128, input.size()};
    for (int i=0; i<3; ++i) {
        assert(!host.get(key, copy.data()));
        host.put(key, input.data());
    }
    assert(host.get(key, copy.data()) && copy == input && host.avoided == input.size());
    assert(!host.get({4,128,key.size}, copy.data()));
    assert(!host.get({3,128,key.size-1}, copy.data()));
    assert(!host.get({3,129,key.size}, copy.data()));
    host.hot[0].bytes[0] ^= 1;
    assert(!host.get(key, copy.data()) && host.bad);
    modai_ranges pressure(input.size());
    for (int group=0; group<8; ++group) {
        key.offset = group*input.size();
        for (int i=0; i<8; ++i)
            if (!pressure.get(key, copy.data())) pressure.put(key,input.data());
        assert(pressure.peak <= pressure.capacity && pressure.hot.size() <= 1);
    }
#endif
}
