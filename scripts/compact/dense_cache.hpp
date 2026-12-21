#pragma once

#ifdef __APPLE__
#include <mach/mach.h>
#include <mach/mach_vm.h>
#include <mach/vm_purgable.h>
#endif
#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <cstdio>
#include <string>
#include <map>
#include <memory>
#include <stdexcept>
#include <utility>
#include <vector>

// Only immutable dense weights from this one window are eligible. No PLE,
// routing, prompts, KV or generated output is retained.
namespace modai_dense {
constexpr size_t MiB = 1u << 20;
constexpr size_t block = 4 * MiB;

inline size_t ceiling(const char* raw) {
    if (!raw) return 0;  // opt in in the lab configuration
    if (!*raw || std::strlen(raw) > 4 || std::strspn(raw, "0123456789") != std::strlen(raw))
        throw std::invalid_argument("invalid MODAI_DENSE_CACHE_MIB");
    const auto n = std::strtoul(raw, nullptr, 10);
    if (n > 2048 || n % 4) throw std::invalid_argument("dense cache needs 0..2048 MiB in steps of 4");
    return n * MiB;
}

struct Budget {
    size_t bytes = 0;
    unsigned quiet = 0;
    int previous = -1;
    bool falling = false;
    void observe(int reclaim, double swap, uint64_t total, bool stale) {
        falling = false;
        if (stale || !total || reclaim < 13 || reclaim > 100 || !(swap >= 0 && swap < 64)) {
            bytes = quiet = 0;
            previous = -1;
            return;
        }
        // A low reclaim margin predicted paging better than a percentage
        // drop alone. Trim gradually, without blocking a cold start.
        falling = reclaim <= 15 && previous >= reclaim && swap == 0;
        previous = reclaim;
        // Reserve 12 percentage points of reclaimable memory. Use at most
        // half of the excess, never more than one sixteenth of managed RAM.
        const uint64_t room = (total / 200) * (reclaim - 12);
        const size_t cap = std::min(total / 16, room) / block * block;
        bytes = std::min(bytes, cap);
        if (swap > 0 || reclaim < 14) {
            quiet = 0;
            bytes = bytes / (2 * block) * block;
        } else if (falling && bytes > 16 * MiB) {
            quiet = 0;
            bytes = bytes * 3 / (4 * block) * block;
        } else if (++quiet == 3) {
            quiet = 0;
            bytes = std::min(cap, bytes + 64 * MiB);
        }
    }
};

#ifdef __APPLE__
// Outside the short CPU copy, macOS may discard these pages. Never bind
// them to Metal or trust the address alone as proof the bytes survived.
class Page {
    mach_vm_address_t address = 0;
    bool release() {
        int state = VM_PURGABLE_VOLATILE;
        return mach_vm_purgable_control(mach_task_self(), address, VM_PURGABLE_SET_STATE, &state) == KERN_SUCCESS;
    }
public:
    Page() = default;
    Page(const Page&) = delete;
    Page& operator=(const Page&) = delete;
    ~Page() { if (address) mach_vm_deallocate(mach_task_self(), address, block); }
    bool save(const void* src, size_t n) {
        if (n > block || address) return false;
        mach_vm_address_t fresh = 0;
        if (mach_vm_allocate(mach_task_self(), &fresh, block, VM_FLAGS_ANYWHERE | VM_FLAGS_PURGABLE)
                != KERN_SUCCESS) return false;
        address = fresh;
        std::memcpy(reinterpret_cast<void*>(address), src, n);
        return release();
    }
    bool load(void* dst, size_t n) {
        if (!address || n > block) return false;
        int state = VM_PURGABLE_NONVOLATILE;
        if (mach_vm_purgable_control(mach_task_self(), address, VM_PURGABLE_SET_STATE, &state)
                != KERN_SUCCESS || (state & VM_PURGABLE_STATE_MASK) != VM_PURGABLE_VOLATILE) return false;
        std::memcpy(dst, reinterpret_cast<const void*>(address), n);
        return release();
    }
};
#endif

struct Stats {
    size_t read = 0, saved = 0, hits = 0, lost = 0, dropped = 0, failed = 0, peak = 0;
};

// Stable admission avoids a cyclic LRU scan through 2 GB per token. Admit
// only blocks seen in a prior pass. Evict newest first when pressure rises.
template<class Storage>
class Cache {
    using Key = std::pair<size_t, size_t>;
    std::map<Key, uint64_t> seen;
    struct Slot {
        unsigned char* borrowed;
        std::unique_ptr<Storage> page;
    };
    std::map<Key, Slot> pages;
    std::vector<Key> order;
    // Compare demand in bytes per slot. A scan of small early matrices must
    // not displace recurring full blocks that fit in exactly the same space.
    bool adaptive = false;
    std::map<Key, unsigned> uses;
    std::map<Key, size_t> priority;
    uint64_t epoch = 0;
    uint64_t resume = 0;
    unsigned char* scratch = nullptr;
    size_t limit = 0, cap = 0, start = 0, slots = 0;
    void trim(size_t keep, Stats& st) {
        while (order.size() > keep) {
            pages.erase(order.back());
            order.pop_back();
            ++st.dropped;
        }
    }
public:
    void configure(size_t bytes) { cap = bytes / block; }
    // Reuse the unused tail of the staging allocation, never GPU-bound
    // input bytes. Revoke every alias before a wider segment overwrites it.
    void lend(void* buffer, size_t bytes) {
        if (!buffer || bytes < 4*block || epoch) throw std::invalid_argument("bad dense scratch");
        slots = std::min(cap, bytes / (4*block));
        start = bytes - slots * block;
        scratch = static_cast<unsigned char*>(buffer) + start;
    }
    void protect(size_t used, Stats& st) {
        if (slots && used > start) {
            trim(0, st);
            scratch = nullptr;
            slots = 0;
        }
    }
    size_t reserved() const { return pages.size() * block; }
    // Hints only change admission. Never issue a read at an offset from
    // history. A request must come from the current, checked engine graph.
    size_t seed(const char* raw) {
        if (!adaptive || epoch || !cap || !raw || std::strlen(raw) > 2048) return 0;
        std::map<Key, size_t> prior;
        while (*raw && prior.size() < std::min(cap, size_t(64))) {
            unsigned long long off = 0, n = 0;
            int used = 0;
            if (std::sscanf(raw, "%12llu:%8llu,%n", &off, &n, &used) != 2 || !used
                    || off >= (1ULL << 40) || n < MiB || n > block
                    || !prior.emplace(Key{off, n}, prior.size()).second) return 0;
            raw += used;
        }
        for (const auto& row : prior) {
            priority.emplace(row);
            seen.emplace(row.first, 0);
        }
        return prior.size();
    }
    void plan(bool enabled) {
        adaptive = enabled;
        if (adaptive && std::getenv("MODAI_RESIDENCY")) {
            const auto count = seed(std::getenv("MODAI_DENSE_HINTS"));
            std::fprintf(stderr, "MODAI residency: seeded=%zu\n", count);
        }
    }
    bool anticipate(size_t off, size_t bytes) const {
        Key key{off, bytes};
        return adaptive && limit && !pages.count(key) && seen.count(key);
    }
    bool uncached(size_t off, size_t n) const {
        return adaptive && cap && n >= MiB && n <= block && !pages.count(Key{off, n});
    }
    size_t room(size_t budget) const {
        const size_t allowed = std::min(cap * block, budget);
        return allowed > reserved() ? allowed - reserved() : 0;
    }
    void begin() {
        if (adaptive && !uses.empty()) {
            std::vector<std::pair<size_t,Key>> ranking;
            for (const auto& row : uses)
                ranking.emplace_back(row.first.second * row.second, row.first);
            std::sort(ranking.begin(), ranking.end(), [](const auto& a, const auto& b) {
                if (a.first != b.first) return a.first > b.first;
                return a.second < b.second;
            });
            priority.clear();
            for (size_t i=0; i<ranking.size(); ++i) priority[ranking[i].second] = i;
            if (std::getenv("MODAI_RESIDENCY")) {
                std::string hints;
                for (size_t i=0; i<std::min({ranking.size(), cap, size_t(64)}); ++i) {
                    const auto& key = ranking[i].second;
                    hints += std::to_string(key.first) + ":" + std::to_string(key.second) + ",";
                }
                std::fprintf(stderr, "MODAI residency: hot=%s\n", hints.c_str());
            }
            uses.clear();
        }
        ++epoch;
    }
    void resize(size_t budget, Stats& st) {
        limit = std::min(cap, budget / block);
        trim(limit, st);
        st.peak = std::max(st.peak, reserved());
    }
    template<class Reader>
    void fetch(size_t off, size_t n, void* dst, Reader read, Stats& st) {
        if (!n || n > block) throw std::invalid_argument("invalid dense block");
        const Key key{off, n};
        const bool eligible = cap && n >= MiB;
        if (adaptive && eligible && (uses.size() < 4096 || uses.count(key))) {
            auto& times = uses[key];
            if (times < 256) ++times;
        }
        if (eligible) {
            auto it = pages.find(key);
            if (it != pages.end()) {
                auto& slot = it->second;
                if (slot.borrowed) std::memcpy(dst, slot.borrowed, n);
                if (slot.borrowed || slot.page->load(dst, n)) {
                    ++st.hits;
                    st.saved += n;
                    return;
                }
                trim(slots, st);
                resume = epoch + 4;
                ++st.lost;
            }
        }
        read(off, n, dst); // throws on cancellation or short read
        st.read += n;
        if (!eligible) return;
        auto prior = seen.find(key);
        if (prior == seen.end()) {
            if (seen.size() < 4096) seen.emplace(key, epoch);
            return;
        }
        if (prior->second == epoch || pages.size() >= limit) return;
        if (adaptive && (!priority.count(key) || priority.at(key) >= limit)) return;
        Slot slot{};
        if (order.size() < slots) {
            slot.borrowed = scratch + order.size() * block;
            std::memcpy(slot.borrowed, dst, n);
        } else {
            if (epoch < resume) return;
            slot.page = std::make_unique<Storage>();
            if (!slot.page->save(dst, n)) {
                ++st.failed;
                resume = epoch + 4;
                return;
            }
        }
        order.push_back(key);
        pages.emplace(key, std::move(slot));
        st.peak = std::max(st.peak, reserved());
    }
};
} // namespace modai_dense
