#pragma once
#include <cstdio>
#include <stdexcept>

// Only --requests may opt into capture. The private Auto Mode protocol never
// accepts a destination or exports hidden activations.
namespace modai_trace {
inline FILE* sink = nullptr;
inline void emit(const void* data, size_t offset, size_t half_offset, int n) {
    if (!sink) return;
    if (n != 2048 || (offset && offset != half_offset))
        throw std::runtime_error("unexpected projection input");
    const unsigned width = offset ? 2 : 4;
    if (std::fwrite(&width, sizeof(width), 1, sink) != 1 ||
        std::fwrite(static_cast<const char*>(data)+offset, width, n, sink) != size_t(n) ||
        std::fflush(sink))
        throw std::runtime_error("incomplete projection capture");
}
}
