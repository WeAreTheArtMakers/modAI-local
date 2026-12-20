#pragma once

// A larger row group amortizes the same selected experts over more tokens.
// The window samples between synchronous chunks. No token or route is dropped.
struct PrefillPolicy {
    static constexpr int max_rows = 192;
    int target = 64;
    int quiet = 0;
    void observe(int available, double swap, double mib_s) {
        if (available < 10 || !(swap >= 0 && swap < 64) || !(mib_s > 0)) {
            target = 64;
            quiet = 0;
        } else if (available < 13 || swap > 0 || mib_s < 256) {
            target = target > 96 ? 96 : 64;
            quiet = 0;
        } else if (++quiet >= 3) {
            target = available >= 15 && mib_s >= 700 ? max_rows : 128;
            quiet = 3;
        }
    }
    int chunk(int remaining, int capacity) const {
        if (remaining <= 0 || capacity < 64 || capacity > max_rows) return 0;
        const int limit = capacity < target ? capacity : target;
        if (remaining <= limit) return remaining;
        // Avoid a tiny final pass. Balance the tail without increasing passes.
        const int passes = (remaining - 1) / limit + 1;
        return (remaining - 1) / passes + 1;
    }
};
