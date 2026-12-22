// MODAI optional host-side policy for llama.cpp b13513. MIT, Baran Güleşen.
#include <cmath>
#include "graph.h"

// Each top route learns four frequent followers on the next token of the same
// layer. No weight copies, additional slots, modified logits or model inputs.
struct modai_predictor {
    struct follower { int id = -1, count = 0; };
    using bucket = std::array<follower, 4>;
    std::vector<bucket> history;
    std::vector<int> previous;
    std::vector<unsigned char> likely;
    // A second, bounded sketch learns co-activation even when the leading
    // expert changes. Suggestions never change routing or cache slot count.
    std::vector<std::array<follower, 2>> peers;
    std::vector<int> suggested, scores, observed, correct;
    // Sixteen recent decode steps per layer, bounded across long sessions.
    std::vector<unsigned short> reuse;
    std::vector<int> missed;
    int experts = 0;
    // In offline replay, reproduce the previous release on exactly the same routes.
    bool legacy = false;
    bool graph_enabled = std::getenv("MODAI_MOE_GRAPH") != nullptr;
    modai_graph graph;
    void begin(int layer, const std::vector<int32_t> & ids, int tokens) {
        if (!graph_enabled || !experts) return;
        if (graph.nodes.empty()) graph.nodes.resize(history.size());
        const int guess = graph.predicted;
        graph.observe(layer*experts, ids, tokens);
#ifndef MODAI_OFFLINE_REPLAY
        if (guess < 0 || tokens != 1 || ids.size() > 16) return;
        static std::mutex guard;
        static long long guesses = 0, hits = 0;
        std::lock_guard<std::mutex> hold(guard);
        hits += std::find(ids.begin(), ids.end(), guess-layer*experts) != ids.end();
        if (++guesses % 32 && guesses != 1) return;
        if (FILE * f = std::fopen("modai-graph.tmp", "w")) {
            std::fprintf(f, "MPG1 %lld %lld\n", guesses, hits);
            if (std::fclose(f) == 0) std::rename("modai-graph.tmp", "modai-graph");
        }
#endif
    }
    bool locality = std::getenv("MODAI_MOE_LOCALITY") != nullptr;
    double eviction(int key, float frequency, int64_t age, int c) const {
        const double original = std::ldexp((double) age + (experts ? 1 : 0), -c) * factor(key);
        if (!experts || legacy || window(key / experts) == 1) return original;
        if (locality) {
            // Count actual selections over 16 passes through this layer. Give
            // the last four passes a second vote. Age still releases stale
            // experts, even after a burst. Never change the router's top-k.
            const unsigned mask = reuse[key];
            const int votes = __builtin_popcount(mask) + __builtin_popcount(mask & 15u);
            if (graph_enabled) {
                // Protect established routes across a full traversal even with
                // only a few spare slots. A prediction never reserves a slot.
                const double bonus = graph.trusted() == key ? 4.0 : 1.0;
                return (1.0 + age) / (bonus * (1.0 + votes * votes * std::max(1.0f, frequency)));
            }
            return (1.0 + age) / (1.0 + votes * votes * std::max(1.0f, frequency));
        }
        // Distinguish routes in the same log-frequency class. A short reuse burst
        // alone must not displace the recurrent experts of all other layers.
        return original * std::ldexp(1.0, c) / std::max(1.0f, frequency);
    }
    static bool enabled() {
        static const bool on = std::getenv("MODAI_MOE_PREDICT") != nullptr;
        return on;
    }
    void init(int layers, int width) {
        if (!enabled() || width <= 0 || layers <= 0 || size_t(layers)*width > 131072) return;
        experts = width;
        previous.assign(layers, -1);
        history.resize(size_t(layers)*width);
        likely.resize(history.size());
        peers.resize(history.size());
        reuse.resize(history.size());
        missed.assign(layers, 0);
        suggested.assign(layers, -1);
        scores.assign(layers, 0);
        observed.assign(layers, 0);
        correct.assign(layers, 0);
        report(0, 0, 0, 0, 0);
    }
    // Only aggregate counts go to the private directory of this server.
    static void report(int calls, int routed, int hits, int guesses, int matches) {
#ifdef MODAI_OFFLINE_REPLAY
        return;
#endif
        static std::mutex lock;
        static long long totals[5] = {};
        std::lock_guard<std::mutex> scope(lock);
        totals[0] += calls;
        totals[1] += routed;
        totals[2] += hits;
        totals[3] += guesses;
        totals[4] += matches;
        if (totals[0] % 64 && totals[0] != 1) return;
        if (FILE * f = std::fopen("modai-routes.tmp", "w")) {
            std::fprintf(f, "MPC1 %lld %lld %lld %lld %lld %lld\n",
                         totals[0], totals[1], totals[2], totals[3], totals[4], advised().load());
            if (std::fclose(f) == 0) std::rename("modai-routes.tmp", "modai-routes");
        }
    }
    void learn(int layer, const std::vector<int32_t> & selected, int hits, int tokens) {
        if (!experts || layer < 0 || layer >= (int)previous.size() || selected.empty()) return;
        for (int id : selected) if (id < 0 || id >= experts) return;
        const int base = layer * experts;
        int & anchor = previous[layer];
        if (tokens != 1) {
            std::fill_n(likely.begin() + base, experts, 0);
            std::fill_n(reuse.begin() + base, experts, 0);
            missed[layer] = 0;
            anchor = -1;
            suggested[layer] = -1;
            return;
        }
        // Expanded eviction search only pays off under frequent misses.
        missed[layer] = (7*missed[layer] + 100 - 100*hits/(int)selected.size())/8;
        for (int i=0; i<experts; ++i) reuse[base+i] <<= 1;
        for (int id : selected) reuse[base+id] |= 1;
        int guesses = 0, matches = 0;
        if (anchor >= 0) {
            auto & b = history[base + anchor];
            for (auto & v : b) {
                if (v.id < 0) continue;
                if (likely[base + v.id]) {
                    ++guesses;
                    matches += std::find(selected.begin(), selected.end(), v.id) != selected.end();
                    likely[base + v.id] = 0;
                }
                v.count = v.count * 7 / 8;
            }
            for (int id : selected) {
                auto it = std::find_if(b.begin(), b.end(), [=](follower v){return v.id == id;});
                if (it != b.end()) it->count += 8;
                else {
                    auto weak = std::min_element(b.begin(), b.end(),
                        [](follower a, follower z){return a.count < z.count;});
                    if (weak->count < 6) *weak = {id, 8};
                }
            }
        }
        if (guesses) {
            observed[layer] += guesses;
            correct[layer] += matches;
            if (observed[layer] >= 64) {
                observed[layer] /= 2;
                correct[layer] /= 2;
            }
        }
        // Include the last suggested co-activation in the rolling feedback.
        if (suggested[layer] >= 0) {
            scores[layer] = scores[layer] * 7 / 8 +
                (std::find(selected.begin(), selected.end(), suggested[layer]) != selected.end() ? 8 : -4);
            scores[layer] = std::max(-32, scores[layer]);
        }
        suggested[layer] = -1;
        int best = 15;
        if (selected.size() <= 16) for (int a : selected) {
            auto & pair = peers[base + a];
            for (auto & v : pair) {
                if (v.id < 0) continue;
                v.count = v.count * 7 / 8;
                if (std::find(selected.begin(), selected.end(), v.id) != selected.end())
                    v.count += 8;
                else if (v.count > best) {
                    best = v.count;
                    suggested[layer] = v.id;
                }
            }
            for (int b : selected) {
                if (a == b || pair[0].id == b || pair[1].id == b) continue;
                auto & weak = pair[pair[0].count > pair[1].count];
                if (weak.count < 6) weak = {b, 8};
            }
        }
        anchor = selected.front();
        for (auto v : history[base + anchor])
            if (v.count >= 15) likely[base + v.id] = 1;
        report(1, (int) selected.size(), hits, guesses, matches);
    }
    static std::atomic<long long> & advised() {
        static std::atomic<long long> hints{0};
        return hints;
    }
    int ahead(int layer, const int32_t * slots, int n_slots) const {
        if (!experts || layer < 0 || layer >= (int)previous.size() || !slots || previous[layer] < 0) return -1;
        int peer = suggested[layer];
        if (peer >= 0 && scores[layer] >= 12 && slots[peer] >= n_slots) return peer;
        if (observed[layer] >= 16 && 3 * correct[layer] < observed[layer]) return -1;
        int best = -1, threshold = 31;
        for (auto v : history[layer * experts + previous[layer]]) {
            if (v.count > threshold && slots[v.id] >= n_slots) {
                best = v.id;
                threshold = v.count;
            }
        }
        return best;
    }
    int window(int layer) const {
        return layer >= 0 && layer < (int)missed.size() && missed[layer] >= 45 ? 8 : 1;
    }
    double factor(int key) const {
        if (!experts || key < 0 || key >= (int)likely.size()) return 1.0;
        const int layer = key / experts;
        const unsigned recent = reuse[key];
        if (window(layer) > 1 && (recent & 7) && __builtin_popcount(recent) >= 4) {
            return (recent & 3) == 3 ? 0.0625 : 0.125;
        }
        if (scores[layer] >= 12 && suggested[layer] == key % experts) return 0.5;
        return likely[key] && (observed[layer] < 16 || 3*correct[layer] >= observed[layer]) ? 0.25 : 1.0;
    }
};
