#pragma once
#include "dense_cache.hpp"
#include <cerrno>
#include <future>
#include <chrono>
#include <unistd.h>

namespace modai_dense {
// One controller per worker. Never infer pressure from a rate-change counter.
struct StreamWindow {
    size_t limit = block;
    unsigned wins = 0, losses = 0, rest = 0;
    size_t grows = 0, shrinks = 0, skipped = 0;
    bool admit() {
        if (!rest) return true;
        --rest; ++skipped;
        return false;
    }
    void observe(bool consumed, bool late) {
        if (!consumed || late) {
            wins = 0;
            if (limit > MiB) { limit /= 2; ++shrinks; }
            if (++losses >= 2) { rest = 3; losses = 0; }
        } else {
            losses = 0;
            if (++wins == 4) {
                wins = 0;
                if (limit < block) { limit *= 2; ++grows; }
            }
        }
    }
};
// A single immutable extent from the next dispatch group. Only the main
// thread touches the graph, the cache, Metal storage and the control pipe.
class Lookahead {
    using Bytes = std::unique_ptr<unsigned char[]>;
    std::future<Bytes> flight;
    StreamWindow* policy;
    size_t prefix = 0;
    using Clock = std::chrono::steady_clock;
    size_t offset = 0, length = 0;
public:
    explicit Lookahead(StreamWindow* window = nullptr): policy(window) {}
    size_t staged = 0, waited_us = 0, partial = 0;
    size_t issued = 0, used = 0, discarded = 0, failed = 0, served = 0;
    bool pending() const { return flight.valid(); }

    void discard() {
        if (!pending()) return;
        if (!flight.get()) ++failed;
        if (policy) policy->observe(false, false);

        ++discarded;
    }

    bool start(int fd, size_t extent, size_t off, size_t n, size_t room) {
        if (pending() || room < block || n < MiB || n > block || off > extent || n > extent-off
                || extent > INT64_MAX || fd < 0) return false;
        prefix = policy ? std::min(n, policy->limit) : n;
        try {
            flight = std::async(std::launch::async, [fd,off,n=prefix]() -> Bytes {
                Bytes data(new (std::nothrow) unsigned char[n]);
                if (!data) return {};
                for (size_t done = 0; done < n;) {
                    const auto got = ::pread(fd, data.get()+done, n-done, off_t(off+done));
                    if (got < 0 && errno == EINTR) continue;
                    if (got <= 0) return {};
                    done += size_t(got);
                }
                return data;
            });
        } catch (const std::exception&) {
            ++failed;
            return false;
        }
        offset = off;
        length = n;
        staged += prefix;
        ++issued;
        return true;
    }

    // Match the full live extent even when only a prefix was staged.
    // The caller must read the suffix before any binding to Metal.
    size_t take_prefix(size_t off, size_t n, void* dst) {
        if (!pending() || off != offset || n != length) return 0;
        const auto start = Clock::now();
        auto data = flight.get();
        const auto delay = std::chrono::duration_cast<std::chrono::microseconds>(Clock::now()-start).count();
        waited_us += delay;
        if (policy) policy->observe(bool(data), delay >= 2000);
        if (!data) {
            ++failed;
            return 0;
        }
        std::memcpy(dst, data.get(), prefix);
        if (prefix < length) ++partial;
        ++used;
        served += prefix;
        return prefix;
    }
    // Destruction of the last async future joins before the file can close.
};
} // namespace modai_dense
