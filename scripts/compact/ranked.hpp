#pragma once
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdint>
#include <iostream>
#include <numeric>
#include <stdexcept>
#include <string>
#include <vector>

// Only the highest scoring IDs leave this private process. The controller may
// choose a rank, never send arbitrary token IDs. A refusal discards the draft.
inline int modai_rank(const float* scores, int vocabulary) {
    constexpr int count = 1024;
    if (vocabulary != 248320) throw std::runtime_error("unexpected vocabulary");
    std::vector<int> order(vocabulary);
    std::iota(order.begin(), order.end(), 0);
    for (int i : order) if (!std::isfinite(scores[i])) throw std::runtime_error("nonfinite score");
    std::partial_sort(order.begin(), order.begin()+count, order.end(), [&](int i, int j) {
        return scores[i] == scores[j] ? i < j : scores[i] > scores[j];
    });
    std::printf("R");
    for (int i=0; i<count; ++i) std::printf(" %d", order[i]);
    std::printf("\n");
    std::fflush(stdout);
    int rank = -2;
    bool paused = false;
    while (rank == -2 || paused) {
        std::string line;
        if (!std::getline(std::cin, line) || line == "STOP") throw StreamStopped{};
        if (line == "PAUSE" && !paused) {
            paused = true;
            std::cout << "PAUSED" << std::endl;
        } else if (line == "RESUME" && paused) {
            paused = false;
        } else if (rank == -2 && line.rfind("PICK ", 0) == 0) {
            rank = std::stoi(line.substr(5));
            if (rank < -1 || rank >= count || line != "PICK " + std::to_string(rank))
                throw std::runtime_error("invalid grammar selection");
        } else throw std::runtime_error("unexpected grammar control");
    }
    return rank == -1 ? -1 : order[rank];
}
