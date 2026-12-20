#pragma once
#include <iostream>
#include <poll.h>
#include <stdexcept>
#include <string>

struct StreamStopped {};
inline bool modai_solo = false;

// The local server owns stdin. Only STOP is valid during a single-slot GEN.
inline void check_stream_stop() {
    if (!modai_solo) return;
    pollfd control{0, POLLIN, 0};
    if (::poll(&control, 1, 0) > 0 || std::cin.rdbuf()->in_avail() > 0) {
        std::string line;
        if (!std::getline(std::cin, line) || line == "STOP") throw StreamStopped{};
        throw std::runtime_error("unsupported command during generation");
    }
}
