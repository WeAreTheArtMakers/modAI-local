#pragma once
#include "prefill.hpp"
#include <cstdlib>
#include <stdexcept>

// One instance per immutable Compact model window. The cache owns no weight
// memory: its layer sets occupy the unused tail of the original staging arena.
class ExpertCache {
    static constexpr int layers = 40, experts = 256, max_ways = 6;
    int tag[experts]{};
    unsigned score[layers][experts]{};
    int order[experts]{}, count[experts]{};
    int ways, layer = -1, unique = 0, prefix = 0, cursor = 0;
    int index(int k) const { return experts - 1 - layers * k - layer; }
    int key(int id) const { return 1 + layer * experts + id; }
public:
    static int configured() {
        auto raw = std::getenv("MODAI_COMPACT_WAYS");
        if (!raw) return 2;
        if (*raw < '0' || *raw > '6' || raw[1]) throw std::invalid_argument("MODAI_COMPACT_WAYS needs 0..6");
        return raw[0] - '0';
    }
    explicit ExpertCache(int n = configured()) : ways(n) {
        if (n < 0 || n > max_ways) throw std::invalid_argument("invalid expert cache width");
    }
    struct Entry { int id, slot; bool hit, retain; };
    int plan(int l, const int* ids, int n) {
        if (l < 0 || l >= layers || !ids || n <= 0 || n > PrefillPolicy::max_rows * 8)
            throw std::runtime_error("bad route size");
        layer = l;
        unique = prefix = cursor = 0;
        for (int i=0; i<experts; ++i) {
            count[i] = 0;
            score[layer][i] /= 2;
        }
        for (int i=0; i<n; ++i) {
            int id=ids[i];
            if (id < 0 || id >= experts) throw std::runtime_error("bad expert ID");
            if (!count[id]++) order[unique++] = id;
            score[layer][id] += 16;
        }
        // Higher-frequency rows get first claim on empty ways. A current
        // hit is protected even if it occurs late in the original route.
        for (int a=1; a<unique && ways; ++a) {
            int id=order[a], j=a;
            while (j && score[layer][order[j-1]] < score[layer][id]) {
                order[j]=order[j-1];
                --j;
            }
            order[j]=id;
        }
        return unique;
    }
    Entry next() {
        if (cursor >= unique) throw std::runtime_error("exhausted expert plan");
        const int id = order[cursor++];
        int victim=-1;
        unsigned lowest = score[layer][id];
        for (int k=0; k<ways; ++k) {
            int slot=index(k);
            if (slot < unique) break;  // reserve enough space for every miss
            if (tag[slot] == key(id)) return {id, slot, true, true};
            if (!tag[slot]) {
                victim=slot;
                lowest=0;
            } else {
                int old=(tag[slot]-1)%experts;
                if (!count[old] && score[layer][old] < lowest) {
                    lowest=score[layer][old];
                    victim=slot;
                }
            }
        }
        const int slot = victim >= 0 ? victim : prefix++;
        tag[slot]=0; // even a short or interrupted read invalidates the old row
        return {id,slot,false,victim>=0};
    }
    void filled(const Entry& entry) {
        if (entry.retain) tag[entry.slot]=key(entry.id);
    }
};
