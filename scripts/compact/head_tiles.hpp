#pragma once
#include <cstddef>
#include <stdexcept>

// Output projection for the pinned 248320 x 2048 Q8_0 head. Preserve every
// vocabulary row and its exact byte position in the final logits buffer.
struct HeadTiles {
    static constexpr int width = 2048, rows = 248320, block = 4096;
    static constexpr size_t stride = (width / 32) * 34;
    static constexpr size_t scratch = stride * block;
    struct Tile { int rows; size_t input, bytes, output; };
    static Tile at(int row) {
        if (row < 0 || row >= rows || row % block) throw std::invalid_argument("bad output tile");
        const int n = rows-row < block ? rows-row : block;
        return {n, stride * row, stride * n, sizeof(float) * row};
    }
};
