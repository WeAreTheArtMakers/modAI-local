// Per-cache-group graph. The next observed layer may skip layers owned by
// another group. Only use earlier transitions, never the next router output.
struct modai_graph {
    struct edge { int key = -1; unsigned short mask = 0; };
    struct node {
        std::array<edge, 8> next;
        unsigned observations = 0;
    };
    std::vector<node> nodes;
    std::vector<int> last;
    int predicted = -1, confidence = 0;
    unsigned trials = 0, matches = 0;

    void boundary() {
        last.clear();
        predicted = -1;
        confidence = 0;
    }

    void observe(int base, const std::vector<int32_t> & selected, int tokens) {
        if (nodes.empty()) return;
        if (tokens != 1 || selected.empty() || selected.size() > 16) {
            boundary();
            return;
        }
        if (predicted >= 0) {
            if (trials == 64) { trials /= 2; matches /= 2; }
            ++trials;
            matches += std::find(selected.begin(), selected.end(), predicted-base) != selected.end();
        }
        for (int source : last) {
            auto & n = nodes[source];
            n.observations = std::min(16u, n.observations + 1);
            for (auto & e : n.next) e.mask <<= 1;
            for (int id : selected) {
                auto slot = n.next.begin();
                for (auto it = slot; it != n.next.end(); ++it) {
                    if (it->key == base + id) { slot = it; break; }
                    if (it->mask < slot->mask) slot = it;
                }
                if (slot->key == base + id) slot->mask |= 1;
                else if (slot->mask < 4096) *slot = {base + id, 1};
            }
        }
        boundary();
        for (int id : selected) {
            last.push_back(base + id);
            const auto & n = nodes[base+id];
            if (n.observations < 4) continue;
            for (const auto & e : n.next) {
                const int score = 100*__builtin_popcount(e.mask)/n.observations;
                if (score >= 50 && score > confidence) {
                    predicted = e.key;
                    confidence = score;
                }
            }
        }
    }
    // Stop protecting guesses after sustained poor accuracy. Continue observing
    // counterfactual outcomes so a new phase of the stream can recover.
    int trusted() const {
        return trials < 16 || 4*matches >= trials ? predicted : -1;
    }
};
