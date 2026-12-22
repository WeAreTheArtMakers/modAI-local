#if defined(__APPLE__)
        // At most one page range per single-token layer. The host can ignore
        // this hint. It cannot install a slot or change the experts selected.
        if (reader && g.host && n_tokens == 1 && g.lru.policy.experts && !l.experts.empty()
                && !std::getenv("MODAI_IO_DEMAND_ONLY")) {
            const auto & graph = g.lru.policy.graph;
            int id = -1;
            const ggml_tensor * w = l.experts[0];
            if (!g.lru.policy.graph_enabled) {
                id = g.lru.policy.ahead(pil, g.lru.slot_map[pil], g.lru.n_slots);
            } else if (graph.trusted() >= 0 && graph.confidence >= 75 &&
                       graph.trials >= 16 && 2*graph.matches >= graph.trials) {
                const int target = g.lru.key_layer(graph.predicted);
                const int expert = g.lru.key_expert(graph.predicted);
                if (target < (int)layers.size() && layers[target].ig == l.ig &&
                    !layers[target].experts.empty() && g.lru.slot_map[target] &&
                    g.lru.slot_map[target][expert] >= g.n_slots) {
                    id = expert;
                    w = layers[target].experts[0];
                }
            }
            if (id >= 0 && id < w->ne[2] && w->data && !pins.has(w)) {
                const auto * src = static_cast<const uint8_t *>(w->data) + id * w->nb[2];
                const size_t n = std::min<size_t>(65536, w->nb[2]);
                if (const auto * f = reader->find(src, n)) {
                    struct radvisory hint = { static_cast<off_t>(src - f->addr), static_cast<int>(n) };
                    if (fcntl(f->fd, F_RDADVISE, &hint) == 0) modai_predictor::advised()++;
                }
            }
        }
#endif
