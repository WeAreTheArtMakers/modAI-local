#pragma once
#include "dense_cache.hpp"
#include <cerrno>
#include <future>
#include <unistd.h>

namespace modai_dense {
// A single immutable extent from the next dispatch group. Only the main
// thread touches the graph, the cache, Metal storage and the control pipe.
class Lookahead {
    using Bytes = std::unique_ptr<unsigned char[]>;
    std::future<Bytes> flight;
    size_t offset = 0, length = 0;
public:
    size_t issued = 0, used = 0, discarded = 0, failed = 0, served = 0;
    bool pending() const { return flight.valid(); }

    void discard() {
        if (!pending()) return;
        flight.wait();
        flight = {};
        ++discarded;
    }

    bool start(int fd, size_t extent, size_t off, size_t n, size_t room) {
        if (pending() || room < block || n < MiB || n > block || off > extent || n > extent-off
                || extent > INT64_MAX || fd < 0) return false;
        try {
            flight = std::async(std::launch::async, [fd,off,n]() -> Bytes {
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
        ++issued;
        return true;
    }

    bool take(size_t off, size_t n, void* dst) {
        if (!pending() || off != offset || n != length) return false;
        auto data = flight.get();
        if (!data) {
            ++failed;
            return false;
        }
        std::memcpy(dst, data.get(), n);
        ++used;
        served += n;
        return true;
    }
    // Destruction of the last async future joins before the file can close.
};
} // namespace modai_dense
