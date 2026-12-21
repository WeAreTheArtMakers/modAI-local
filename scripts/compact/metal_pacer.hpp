#pragma once
#include "adaptive.hpp"
#include "dense_cache.hpp"
#include "predictive.hpp"
#include "prefill.hpp"
#include "interrupt.hpp"
#include <chrono>
#include <mach/mach.h>
#include <thread>

class MetalPacer {
    using Clock = std::chrono::steady_clock;
    AdaptiveStream policy;
    modai_dense::Budget dense;
    PrefillPolicy prefill;
    Clock::time_point batch_start{};
    size_t batch_bytes = 0;
    // Pay pacing debt in small bursts rather than sleeping after every row.
    void drain() {
        if (!batch_bytes) return;
        const auto due = batch_start + std::chrono::duration<double>(batch_bytes / (1048576.0 * policy.rate));
        if (due > Clock::now()) std::this_thread::sleep_until(due);
        batch_bytes = 0;
        check_stream_stop();
    }
    Clock::time_point last = Clock::now();
    uint64_t swapouts = 0, bytes = 0;
    double elapsed = 0;
    bool sampled = false;
    const mach_port_t host = mach_host_self();
public:
    modai_dense::StreamWindow window;
    bool stable_io = false;
    bool allow_stream() const {
        return sampled && stable_io && policy.read_speed > 1.4 * policy.rate
            && dense_budget() >= 16 * modai_dense::MiB;
    }
    bool allow_hint() const {
        return sampled && policy.rate >= 256 && policy.read_speed >= 1.4 * policy.rate
            && dense_budget() >= 16 * modai_dense::MiB && policy.stable > 0;
    }
    size_t dense_budget() const {
        if (!sampled || Clock::now() - last > std::chrono::seconds(10)) return 0;
        return dense.bytes;
    }
    int target() const {
        if (!sampled || Clock::now() - last > std::chrono::seconds(10)) return 64;
        return prefill.target;
    }
    void cancel_batch() { batch_bytes = 0; }
    void after_read(Clock::time_point start, size_t count) {
        const double seconds = std::chrono::duration<double>(Clock::now() - start).count();
        bytes += count;
        elapsed += seconds;
        if (!batch_bytes) batch_start = start;
        batch_bytes += count;
        if (batch_bytes >= 4 * 1024 * 1024) drain();
    }
    void after_layer() {
        drain();
        auto now = Clock::now();
        const double dt = std::chrono::duration<double>(now - last).count();
        if (sampled && dt < 0.4) return;
        vm_statistics64_data_t vm{};
        mach_msg_type_number_t n = HOST_VM_INFO64_COUNT;
        const double speed = elapsed > 0 ? bytes / (1048576.0 * elapsed) : 0;
        int available = -1;
        uint64_t managed = 0;
        double swap = -1;
        if (host_statistics64(host, HOST_VM_INFO64, (host_info64_t)&vm, &n) == KERN_SUCCESS) {
            // This is a reclaimable-page estimate, separate from memory_pressure -Q.
            const uint64_t reclaim = uint64_t(vm.free_count) + vm.inactive_count;
            const uint64_t total = reclaim + vm.active_count + vm.wire_count + vm.compressor_page_count;
            if (total) available = int(100 * reclaim / total);
            managed = total * vm_page_size;
            if (sampled && vm.swapouts >= swapouts) swap = double(vm.swapouts - swapouts) / dt;
            swapouts = vm.swapouts;
        }
        if (sampled || available < 0) policy.observe(speed, available, swap);
        stable_io = sampled && available >= 16 && swap == 0 && dt <= 10
            && speed >= policy.rate;
        dense.observe(available, swap, managed, !sampled || dt > 10);
        if (dense.falling) stable_io = false;
        prefill.observe(dense.falling ? std::min(available, 12) : available, swap, speed);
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
