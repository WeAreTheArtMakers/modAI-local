// A cold range goes straight to pread. Only recurrent aligned ranges missed
// by the device cache can occupy this worker's bounded unified-memory tier.
#ifdef __APPLE__
struct modai_ranges {
    struct range {
        int fd;
        size_t offset, size;
        bool operator==(const range & other) const {
            return fd == other.fd && offset == other.offset && size == other.size;
        }
    };
    struct entry {
        range key;
        uLong crc;
        std::vector<uint8_t> bytes;
    };
    std::mutex lock;
    const size_t capacity;
    std::vector<entry> hot;
    std::array<uint8_t, 16384> counts{};
    size_t requests = 0, hits = 0, avoided = 0, live = 0, peak = 0, inputs = 0, admissions = 0;
    bool bad = false;

    explicit modai_ranges(size_t cap) : capacity(cap) {}
    static size_t index(range r) {
        uint64_t h = (r.offset >> 9) ^ (uint64_t(r.fd) << 32) ^ r.size;
        return (h * 11400714819323198485ull) >> 50;
    }
    void report() const {
        if (FILE * out = std::fopen("modai-tier.tmp","w")) {
            std::fprintf(out, "MHT1 %zu %zu %zu %zu %zu %zu %zu %d\n",
                capacity, peak, requests, inputs, admissions, hits, avoided, int(bad));
            if (std::fclose(out) == 0) std::rename("modai-tier.tmp", "modai-tier");
        }
    }
    bool get(range key, uint8_t * dst) {
        if (!capacity || !key.size || key.size > capacity) return false;
        std::lock_guard<std::mutex> hold(lock);
        if (bad) return false;
        inputs += key.size;
        if (++requests % 16384 == 0) for (auto & n : counts) n >>= 1;
        auto & freq = counts[index(key)];
        if (freq < 255) ++freq;
        for (const auto & block : hot) {
            if (!(block.key == key)) continue;
            if (crc32(0, block.bytes.data(), key.size) != block.crc) {
                bad = true;
                report();
                return false;
            }
            std::memcpy(dst, block.bytes.data(), key.size);
            avoided += key.size;
            ++hits;
            if (hits == 1 || hits % 16 == 0) report();
            return true;
        }
        if (requests == 1 || requests % 1024 == 0) report();
        return false;
    }
    void put(range key, const uint8_t * data) {
        if (!capacity || !key.size || key.size > capacity) return;
        std::lock_guard<std::mutex> hold(lock);
        // Hash collisions can affect admission, never the identity of a hit.
        const int freq = counts[index(key)];
        if (bad || freq < 3) return;
        for (const auto & e : hot) if (e.key == key) return;
        while (live + key.size > capacity || hot.size() >= 24) {
            auto victim = std::min_element(hot.begin(), hot.end(), [&](const entry & l, const entry & r) {
                return counts[index(l.key)] < counts[index(r.key)];
            });
            if (freq <= counts[index(victim->key)]) return;
            live -= victim->key.size;
            hot.erase(victim);
        }
        hot.push_back({key, crc32(0, data, key.size), std::vector<uint8_t>(data, data + key.size)});
        live += key.size;
        peak = std::max(peak, live);
        ++admissions;
    }
};
#endif
