#pragma once

// Strictly a throughput ceiling. Never change the router, experts, or precision.
struct AdaptiveStream {
    int rate = 192;  // MiB/s
    int stable = 0;
    double read_speed = 0;
    void observe(double speed, int available, double swap_pages_s) {
        if (!(speed > 0) || available < 0 || swap_pages_s < 0) {
            rate = 96;
            stable = 0;
            return;
        }
        read_speed = read_speed ? 0.75 * read_speed + 0.25 * speed : speed;
        if (available < 10 || swap_pages_s >= 64 || read_speed < rate) {
            rate = rate > 192 ? rate / 2 : 96;
            stable = 0;
        } else if (available >= 16 && swap_pages_s == 0 && read_speed >= 1.35 * rate) {
            if (++stable == 3) {
                rate = rate < 736 ? rate + 32 : 768;
                stable = 0;
            }
        } else {
            stable = 0;
        }
    }
};
