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
        // The private pipe can pause between reads without losing the KV window.
        // EOF also releases a paused child if its owner exits.
        if (line == "PAUSE") {
            std::cout << "PAUSED" << std::endl;
            if (!std::getline(std::cin, line) || line != "RESUME") throw StreamStopped{};
            return;
        }
        throw std::runtime_error("unsupported command during generation");
    }
}
