// MODAI optional host-side policy for llama.cpp b13513. MIT, Baran Güleşen.
// Each top route learns four frequent followers on the next token of the same
// layer. No weight copies, additional slots, modified logits or model inputs.
struct modai_predictor {
    struct follower { int id = -1, count = 0; };
    using bucket = std::array<follower, 4>;
    std::vector<bucket> history;
    std::vector<int> previous;
    std::vector<unsigned char> likely;
    int experts = 0;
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
        report(0, 0, 0, 0, 0);
    }
    // Only aggregate counts go to the private directory of this server.
    static void report(int calls, int routed, int hits, int guesses, int matches) {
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
        if (!experts || selected.empty()) return;
        const int base = layer * experts;
        int & anchor = previous[layer];
        if (tokens != 1) {
            std::fill_n(likely.begin() + base, experts, 0);
            anchor = -1;
            return;
        }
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
        if (!experts || previous[layer] < 0) return -1;
        int best = -1, threshold = 31;
        for (auto v : history[layer * experts + previous[layer]]) {
            if (v.count > threshold && slots[v.id] >= n_slots) {
                best = v.id;
                threshold = v.count;
            }
        }
        return best;
    }
    double factor(int key) const {
        return experts && likely[key] ? 0.25 : 1.0;
    }
};
