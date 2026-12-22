// Replay the same host planner as llama.cpp with no model or device context.
#include <algorithm>
#include <array>
#include <atomic>
#include <cassert>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <mutex>
#include <sstream>
#include <vector>
#define GGML_ASSERT(x) assert(x)
#define GGML_ABORT(x) abort()
#define MODAI_OFFLINE_REPLAY
#include "modai-policy.h"

struct group {
    moe_cache_lru planner;
    int layers = 0, width = 0, original = 0;
    std::vector<int32_t> mapping;
    void reset() {
        planner.reset_slots(planner.n_slots);
        std::fill(mapping.begin(), mapping.end(), planner.n_slots);
    }
};

int main(int argc, char ** argv) {
    if (argc != 2) return 2;
    std::string mode(argv[1]);
    const bool graph = mode == "641" || mode == "641-half" || mode == "641-double";
    const bool locality = graph || mode == "640" || mode == "640-half" || mode == "640-double";
    if (locality && mode.size() > 3) mode.erase(0, 4);
    if (!locality && mode != "638" && mode != "639" && mode != "half" && mode != "double") return 2;
    std::array<group, 8> groups;
    std::string line;
    int rows = 0, routes = 0, hits = 0, observed = 0, different = 0, slots = 0;
    long long bytes = 0;
    std::vector<moe_cache_lru::fill> fill, cpu;
    while (std::getline(std::cin, line)) {
        std::istringstream in(line);
        int id, layers, width, original, layer, tokens, actual;
        long long read;
        std::string mark;
        if (++rows > 8192 || line.size() > 512 ||
            !(in >> mark >> id >> layers >> width >> original >> layer >> tokens >> actual >> read) ||
            mark != "MTR1" || id < 1 || id > 8 || layers < 1 || layers > 256 || width < 1 ||
            width > 512 || original < 1 || original > 131072 || layer < -1 || layer >= layers ||
            read < bytes || tokens < 0 || tokens > 4096 || actual < 0) return 2;
        bytes = read;
        auto & g = groups[id-1];
        auto & p = g.planner;
        if (!g.layers) {
            g.layers = layers;
            g.width = width;
            g.original = original;
            int n = mode == "half" ? std::max(1, original/2) :
                    mode == "double" ? std::min(original*2, 262144) : original;
            slots += n;
            p.init(layers, width, n);
            p.policy.legacy = mode == "638";
            p.policy.locality = locality;
            p.policy.graph_enabled = graph;
            g.mapping.assign(layers*width, n);
            for (int i = 0; i < layers; ++i) p.slot_map[i] = g.mapping.data()+i*width;
        }
        if (g.layers != layers || g.width != width || g.original != original) return 2;
        std::vector<int32_t> ids;
        int e;
        while (in >> std::ws && !in.eof()) {
            if (!(in >> e) || e < 0 || e >= width || ids.size() >= 64 ||
                std::find(ids.begin(), ids.end(), e) != ids.end()) return 2;
            ids.push_back(e);
        }
        if (layer == -1) {
            if (tokens || actual || !ids.empty()) return 2;
            g.reset();
            continue;
        }
        if (!tokens || ids.empty() || size_t(actual) > ids.size() || int(ids.size()) > original) return 2;
        size_t h = 0;
        if (!p.plan(layer, ids.data(), ids.size(), tokens, 1, 0, [](size_t){ return size_t(0); }, fill, cpu, h))
            return 3; // reduced slot budget cannot hold this batch
        for (auto expert : ids) {
            int slot = p.slot_map[layer][expert];
            if (slot < 0 || slot >= p.n_slots || p.key_of[slot] != p.make_key(layer,expert)) return 4;
        }
        routes += int(ids.size());
        hits += int(h);
        observed += actual;
        different += int(h) != actual;
    }
    if (!routes) return 2;
    std::cout << rows << ' ' << routes << ' ' << observed << ' ' << hits << ' ' << different
              << ' ' << slots << ' ' << bytes << '\n';
}
