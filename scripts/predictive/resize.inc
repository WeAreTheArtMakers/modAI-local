// MODAI: change the size of the expert cache between two decode calls. The weights, the KV cache and
// the prompt stay. The old banks are freed first, so both sizes are never in memory together.
// The host writes the wanted size in MiB to "modai-cache" in the private directory of this server.
// The answer is the size in use, in "modai-cache-size".
void llama_context::modai_resize_cache() {
#if defined(__APPLE__)
    static const bool on = std::getenv("MODAI_LIVE_CACHE") != nullptr;
    if (!on || !moe_cache || cparams.ctx_type != LLAMA_CONTEXT_TYPE_DEFAULT || model.no_alloc()) {
        return;
    }
    FILE * f = std::fopen("modai-cache", "r");
    if (f == nullptr) {
        return;
    }
    int mib = 0;
    const bool ok = std::fscanf(f, "%d", &mib) == 1;
    std::fclose(f);
    std::remove("modai-cache");
    const size_t old  = cparams.moe_cache_size;
    const size_t want = (size_t) mib << 20;
    if (!ok || mib < 64 || mib > 65536 || want == old) {
        return;
    }
    const int64_t begin = ggml_time_us();
    sched_sync_family();
    synchronize();
    for (auto & res : gf_res_prev) {
        res->reset(); // their graphs point into the old banks
    }
    gf_res_prev_active = nullptr;
    gf_res_reserve->reset();
    ggml_backend_sched_reset(sched.get());
    size_t now = want;
    moe_cache.reset();
    for (;;) {
        try {
            moe_cache = std::make_unique<llama_moe_cache>(model, false, backend_ptrs, backend_buft, now, cparams.moe_cache_cpu_share);
            break;
        } catch (const std::exception & err) {
            LLAMA_LOG_WARN("MODAI: expert cache of %zu MiB failed: %s\n", now >> 20, err.what());
            if (now == old) {
                throw;
            }
            now = old;
        }
    }
    cparams.moe_cache_size = now;
    sched_need_reserve = true;
    LLAMA_LOG_INFO("MODAI: expert cache %zu -> %zu MiB in %.0f ms\n", old >> 20, now >> 20, (ggml_time_us() - begin)/1000.0);
    if (FILE * out = std::fopen("modai-cache-size.tmp", "w")) {
        std::fprintf(out, "%zu\n", now >> 20);
        if (std::fclose(out) == 0) {
            std::rename("modai-cache-size.tmp", "modai-cache-size");
        }
    }
#endif
}

