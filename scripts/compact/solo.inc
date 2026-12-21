// One experimental Qwen4 Metal session. Accept only local, greedy GEN traffic.
if (argc > 2 && std::string(argv[2]) == "--modai-solo") {
    using namespace strata::metal_engine;
    using Clock = std::chrono::steady_clock;
    if (!ss.ple.table || nv <= 248046) return 10;
    modai_solo = true;
    const bool ranked = std::getenv("MODAI_RANKED") != nullptr;
    if (ranked) std::printf("window_probe: prefix-v1\nwindow_probe: reset-v1\n");
    std::printf(ranked ? "READY 2048 ranked1\n" : "READY 2048 stop\n");
    std::fflush(stdout);
    std::string command;
    int live = 0;
    const char* inherited = std::getenv("MODAI_IMAGE_FD");
    const int image = inherited ? std::atoi(inherited) : -1;
    while (std::getline(std::cin, command)) {
        if (command == "QUIT") break;
        if (ranked && command == "RESET") {
            window_reset(&ss);
            ss.ple_prev[0] = ss.ple_prev[1] = -1;
            live = 0;
            std::printf("RESET OK\n");
            std::fflush(stdout);
            continue;
        }
        // A pressure sample can race the final token.
        if (command == "STOP" || command == "PAUSE" || command == "RESUME") continue;
        std::istringstream fields(command);
        std::string verb, field;
        int limit;
        if (!(fields >> verb >> limit) || limit <= 0) return 11;
        if (verb == "RESTORE") {
            window_reset(&ss);
            if (!modai_image(w, image, true, limit, err) || !modai_image(w, image, false, limit, err)) return 16;
            live = limit;
            std::printf("RESTORED %d\n", live);
            std::fflush(stdout);
            continue;
        }
        const bool seed = verb == "SEED", probe = verb == "PROBE";
        const bool resume = verb == "NEXT" || probe, durable = verb == "NEXT" || verb == "SAVE";
        if ((seed || probe) && (image < 3 || !ranked)) return 11;
        if (durable ? image < 3 : (!seed && !probe && verb != "GEN")) return 11;
        bool guide = false;
        while (fields >> field && field.find('=') != std::string::npos) {
            if (field == "guide=1") guide = true;
        }
        if (guide && (!ranked || !durable)) return 19;
        std::istringstream tokens(field);
        std::vector<int64_t> ids;
        while (std::getline(tokens, field, ',')) {
            if (field.empty() || field.find_first_not_of("0123456789") != std::string::npos
                || field.size() > 8 || std::stoll(field) >= nv) return 12;
            ids.push_back(std::stoll(field));
        }
        if (ids.size() < 2 || ids.size() > 2048 || limit > 2048 - int(ids.size())) return 13;
        const auto begin = Clock::now();
        const int offset = int(ids.size()) - 1;
        if (resume) {
            if (live != offset || ss.ple_prev[1] != ids[offset - 1] ||
                (offset > 1 && ss.ple_prev[0] != ids[offset - 2])) return 17;
        } else {
            window_reset(&ss);
            ss.ple_prev[0] = ss.ple_prev[1] = -1;
        }
        live = 0;
        try {
            if (!resume && !prompt_run(ids.data(), offset, 0, nullptr, nullptr, err)) {
                std::fprintf(stderr, "prefill failed: %s\n", err.c_str());
                return 14;
            }
            // Save before any generated token. Both paths must decode live.
            if (seed && !modai_image(w, image, false, offset, err)) return 18;
            const auto decoding = Clock::now();
            int32_t token = int32_t(ids.back()), next = 0;
            int produced = 0;
            bool eos = false, blocked = false;
            std::vector<float> scores(guide ? nv : 0);
            while (produced < limit) {
                if (!window_run(w, 1, &token, offset + produced, true, &next, err)
                    || !window_commit(w, 1, err) || next < 0 || next >= nv) {
                    std::fprintf(stderr, "decode failed: %s\n", err.c_str());
                    return 15;
                }
                if (guide) {
                    if (!window_copy_logits(w, 0, scores.data())) return 20;
                    next = modai_rank(scores.data(), int(nv));
                    if (next < 0) { blocked = true; break; }
                }
                std::printf("T %d\n", next);
                std::fflush(stdout);
                ++produced;
                // The upstream detokenizer must see the actual stop ID.
                if (next == 248044 || next == 248046) { eos = true; break; }
                token = next;
            }
            if (durable && !eos && !blocked) {
                live = offset + produced;  // the most recent output is the next input, not yet in KV
                if (!modai_image(w, image, false, live, err)) return 18;
            }
            std::printf("DONE %d %zu %.2f %.2f %s\n", produced, ids.size(),
                        resume ? 0.0 : std::chrono::duration<double, std::milli>(decoding - begin).count(),
                        std::chrono::duration<double, std::milli>(Clock::now() - decoding).count(),
                        blocked ? "blocked" : eos ? "stop" : durable ? "saved" : "length");
        } catch (const StreamStopped&) {
            std::printf("DONE 0 %zu %.2f 0 stopped\n", ids.size(),
                        std::chrono::duration<double, std::milli>(Clock::now() - begin).count());
            std::fprintf(stderr, "MODAI stream: cancelled by local server\n");
        }
        std::fflush(stdout);
    }
    return 0;
}
