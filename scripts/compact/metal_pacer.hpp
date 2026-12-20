#pragma once
#include "adaptive.hpp"
#include "interrupt.hpp"
#include <chrono>
#include <mach/mach.h>
#include <thread>

class MetalPacer {
    using Clock = std::chrono::steady_clock;
    AdaptiveStream policy;
    Clock::time_point last = Clock::now();
    uint64_t swapouts = 0, bytes = 0;
    double elapsed = 0;
    bool sampled = false;
    const mach_port_t host = mach_host_self();
public:
    void after_read(Clock::time_point start, size_t count) {
        const double seconds = std::chrono::duration<double>(Clock::now() - start).count();
        bytes += count;
        elapsed += seconds;
        const double delay = count / (1048576.0 * policy.rate) - seconds;
        check_stream_stop();
        if (delay > 0) std::this_thread::sleep_for(std::chrono::duration<double>(delay));
    }
    void after_layer() {
        auto now = Clock::now();
        const double dt = std::chrono::duration<double>(now - last).count();
        if (sampled && dt < 0.4) return;
        vm_statistics64_data_t vm{};
        mach_msg_type_number_t n = HOST_VM_INFO64_COUNT;
        const double speed = elapsed > 0 ? bytes / (1048576.0 * elapsed) : 0;
        int available = -1;
        double swap = -1;
        if (host_statistics64(host, HOST_VM_INFO64, (host_info64_t)&vm, &n) == KERN_SUCCESS) {
            // This is a reclaimable-page estimate, separate from memory_pressure -Q.
            const uint64_t reclaim = uint64_t(vm.free_count) + vm.inactive_count;
            const uint64_t total = reclaim + vm.active_count + vm.wire_count + vm.compressor_page_count;
            if (total) available = int(100 * reclaim / total);
            if (sampled && vm.swapouts >= swapouts) swap = double(vm.swapouts - swapouts) / dt;
            swapouts = vm.swapouts;
        }
        if (sampled || available < 0) policy.observe(speed, available, swap);
        fprintf(stderr, "MODAI stream: rate=%d read=%.1f reclaim=%d swap=%.1f\n",
                policy.rate, speed, available, swap);
        if (swap >= 64 || available < 10) {
            // Cool down on the first paging burst, even below the abort threshold.
            for (int i = 0; i < 12; ++i) {
                check_stream_stop();
                std::this_thread::sleep_for(std::chrono::milliseconds(100));
            }
        }
        sampled = available >= 0;
        last = now;
        bytes = 0;
        elapsed = 0;
    }
};
