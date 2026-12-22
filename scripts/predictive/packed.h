// Lossless, reader-local second tier for recurrent, aligned expert ranges.
// The file descriptors belong to this reader until all workers have joined.
#ifdef __APPLE__
#include <compression.h>
#include <zlib.h>
struct modai_packed {
    static constexpr size_t cap = 4u << 20, sample = 32768;
    struct block {
        int fd;
        size_t offset, size;
        uLong check;
        std::vector<uint8_t> data;
    };
    std::mutex lock;
    std::atomic<bool> enabled{std::getenv("MODAI_PACKED_EXPERTS") != nullptr};
    std::vector<block> entries;
    std::array<uint64_t, 2048> recent{};
    size_t probes = 0, lz = 0, deflate = 0, tried = 0, packed = 0;
    size_t live = 0, peak = 0, raw = 0, stored = 0, hits = 0, reused = 0;
    compression_algorithm codec = COMPRESSION_LZ4;
    void report() const {
        if (FILE * out = std::fopen("modai-pack.tmp","w")) {
            std::fprintf(out, "MPK1 %zu %zu %zu %d %zu %zu %zu %zu %zu %zu %zu\n",
                         probes, lz, deflate, !enabled ? 0 : probes < 8 ? 1 :
                         codec == COMPRESSION_LZ4 ? 2 : 3, tried, packed, raw, stored, peak, hits, reused);
            if (std::fclose(out) == 0) std::rename("modai-pack.tmp", "modai-pack");
        }
    }
    bool get(int fd, size_t offset, size_t size, uint8_t * dst) {
        if (!enabled || size < sample) return false;
        std::lock_guard<std::mutex> hold(lock);
        if (!enabled) return false;
        for (const auto & e : entries) {
            if (e.fd != fd || e.offset != offset || e.size != size) continue;
            if (compression_decode_buffer(dst, size, e.data.data(), e.data.size(), nullptr, codec) != size ||
                crc32(0, dst, size) != e.check) {
                enabled = false;
                report();
                return false; // fall back to the original aligned read
            }
            reused += size;
            if (++hits == 1 || hits % 16 == 0) report();
            return true;
        }
        return false;
    }
    void put(int fd, size_t offset, size_t size, const uint8_t * src) {
        if (!enabled || size < sample || size > (2u<<20)) return;
        std::lock_guard<std::mutex> hold(lock);
        if (!enabled) return;
        if (probes < 8) {
            std::array<uint8_t, sample> tmp;
            auto measure = [&](compression_algorithm alg) {
                size_t n = compression_encode_buffer(tmp.data(), sample,
                    src + (size-sample)/2, sample, nullptr, alg);
                return n ? n : sample;
            };
            lz += measure(COMPRESSION_LZ4);
            deflate += measure(COMPRESSION_ZLIB);
            if (++probes == 8) {
                // Prefer the faster codec. Require a 12.5% win on the probe.
                if (lz > 7*sample) codec = COMPRESSION_ZLIB;
                if (std::min(lz, deflate) > 7*sample) enabled = false;
                report();
            }
            return;
        }
        // Two touches before admission. Collisions can suppress an insertion
        // but cannot cause reuse, which requires a full range and CRC match.
        const uint64_t key = 1 + ((offset >> 9)*11400714819323198485ull ^ (uint64_t(fd)<<32) ^ size);
        auto & seen = recent[(key ^ (key >> 25)) % recent.size()];
        if (seen != key) { seen = key; return; }
        for (const auto & e : entries)
            if (e.fd == fd && e.offset == offset && e.size == size) return;
        ++tried;
        std::vector<uint8_t> bytes(size*7/8);
        const size_t n = compression_encode_buffer(bytes.data(), bytes.size(), src, size, nullptr, codec);
        if (n) {
            std::vector<uint8_t> copy(size);
            if (compression_decode_buffer(copy.data(), size, bytes.data(), n, nullptr, codec) != size ||
                std::memcmp(src, copy.data(), size) != 0) {
                enabled = false;
                report();
                return;
            }
            while (live + n > cap || entries.size() >= 32) {
                live -= entries.front().data.size();
                entries.erase(entries.begin());
            }
            entries.push_back({fd, offset, size, crc32(0, src, size),
                               std::vector<uint8_t>(bytes.begin(), bytes.begin()+n)});
            live += n;
            peak = std::max(peak, live);
            raw += size;
            stored += n;
            ++packed;
        }
        // Avoid burning CPU on a misleading prefix or on a cache with no reuse.
        if ((tried == 16 && !packed) || (tried >= 64 && hits*64 < tried)) {
            enabled = false;
            entries.clear();
        }
        if (tried == 1 || tried % 16 == 0 || !enabled) report();
    }
};
#endif
