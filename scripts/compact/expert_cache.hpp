#pragma once
#include "prefill.hpp"
#include <cstdlib>
#include <algorithm>
#include <stdexcept>

// One instance per immutable Compact model window. The cache owns no weight
// memory: its layer sets occupy the unused tail of the original staging arena.
class ExpertCache {
    static constexpr int layers = 40, experts = 256, max_ways = 6;
    int tag[experts]{};
    unsigned score[layers][experts]{};
    int order[experts]{}, count[experts]{};
    int ways, layer = -1, unique = 0, prefix = 0, cursor = 0;
    // All routed rows fit one stride. Spare slots compete across layers by
    // avoided bytes; never allocate another buffer or evict a live route.
    bool reserved[experts]{};
    unsigned kb[layers][experts]{};
    int hit_slot[experts]{};
    int active = experts;
    unsigned value(int t) const {
        if (!t) return 0;
        const int l=(t-1)/experts, id=(t-1)%experts;
        return score[l][id]*kb[l][id];
    }
    int index(int k) const { return experts - 1 - layers * k - layer; }
    int key(int id) const { return 1 + layer * experts + id; }
public:
    static int configured() {
        auto raw = std::getenv("MODAI_COMPACT_WAYS");
        if (!raw) return -1;
        if (*raw < '0' || *raw > '6' || raw[1]) throw std::invalid_argument("MODAI_COMPACT_WAYS needs 0..6");
        return raw[0] - '0';
    }
    explicit ExpertCache(int n = configured()) : ways(n) {
        if (n < -1 || n > max_ways) throw std::invalid_argument("invalid expert cache width");
    }
    struct Entry { int id, slot; bool hit, retain; };
    int plan(int l, const int* ids, int n) {
        return plan(l,ids,n,[](int){return 1024u;});
    }
    template<typename Bytes>
    int plan(int l, const int* ids, int n, Bytes bytes, size_t spare = 256) {
        if (l < 0 || l >= layers || !ids || n <= 0 || n > PrefillPolicy::max_rows * 8)
            throw std::runtime_error("bad route size");
        layer = l;
        unique = prefix = cursor = 0;
        for (int i=0; i<experts; ++i) {
            count[i] = 0;
            reserved[i]=false;
            hit_slot[i]=-1;
            score[layer][i] /= 2;
        }
        for (int i=0; i<n; ++i) {
            int id=ids[i];
            if (id < 0 || id >= experts) throw std::runtime_error("bad expert ID");
            if (!count[id]++) {
                order[unique++] = id;
                kb[layer][id] = 1 + std::min<size_t>(4095, bytes(id)/1024);
            }
            score[layer][id] += 16;
        }
        if (ways < 0) {
            // Never page in a dormant slot just to reuse its previous contents.
            // The dense governor grants spare capacity only after quiet samples.
            const int room = std::min<size_t>(experts, spare);
            active = std::min(experts, unique + room);
            std::fill(tag+active,tag+experts,0);
            for (int s=0; s<active; ++s) {
                int t=tag[s]-1;
                if (t>=0 && t/experts==layer && count[t%experts]) {
                    hit_slot[t%experts]=s;
                    reserved[s]=true;
                }
            }
            std::stable_sort(order,order+unique,[&](int a,int b){return value(key(a))>value(key(b));});
            return unique;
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
        if (ways < 0) {
            if (hit_slot[id]>=0) return {id,hit_slot[id],true,true};
            int slot=-1;
            for (int s=0; s<active; ++s) {
                if (reserved[s]) continue;
                if (slot<0 || value(tag[s])<value(tag[slot])) slot=s;
                if (!tag[s]) break;
            }
            if (slot<0) throw std::runtime_error("no free expert slot");
            reserved[slot]=true;
            tag[slot]=0;
            return {id,slot,false,true};
        }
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
