// Included in Window's public section. Only used by the private, single-slot probe.
// The pinned Strata checkpoint covers recurrences and tails, but not positional KV.
// Derive every offset and transfer size from the live window, never a disk length.
bool modai_image(std::FILE* file, bool load, int cells, std::string& err) {
    if (!ready() || !modai_solo || n_slots() || !ss_ || !ple_on_ || cells < 1 ||
        cells >= max_cells_ || cells >= 2048 || kq_.size() != size_t(G_NL / G_QI)) return false;
    strata::core::ConversationCheckpoint state;
    if (!checkpoint_save(state, err)) return false;  // drain pending folds or size the restore buffers
    auto io = [&](void* data, size_t size) {
        if (!size) return true;
        if (!data) return false;
        return load ? std::fread(data, 1, size, file) == size : std::fwrite(data, 1, size, file) == size;
    };
    uint32_t header[] = {0x4d4b5631, uint32_t(cells), uint32_t(kq_.size())};
    if (!io(header, sizeof header) || header[0] != 0x4d4b5631 || header[1] != uint32_t(cells)
        || header[2] != kq_.size()) return false;
    for (auto* vec : {&state.gdn, &state.ple, &state.tails, &state.dead, &state.block_pos})
        if (!io(vec->data(), vec->size())) return false;
    if (!io(ss_->ple_prev, sizeof ss_->ple_prev) ||
        !io(ple_hist_.data(), ple_hist_.size() * sizeof(float))) return false;
    for (int id : ss_->ple_prev) if (id < -1 || id >= n_vocab_) return false;
    auto prefix = [&](const mtl::Buffer& b, size_t size) {
        return size <= b.bytes && io(b.ptr, size);
    };
    // Position-major QSA keys, values, per-cell scales and completed pooled rows.
    const size_t kv = size_t(cells) * G_QKV * G_QD;
    const size_t scales = size_t(cells) * G_QKV * 4 * sizeof(uint16_t);
    for (size_t j = 0; j < kq_.size(); ++j) {
        if (!prefix(kq_[j], kv) || !prefix(vq_[j], kv) || !prefix(ksc_[j], scales)
            || !prefix(vsc_[j], scales) || !prefix(pooled_[j], size_t(cells / 4) * G_ID * sizeof(float)))
            return false;
    }
    if (!load) return std::fflush(file) == 0;
    if (std::fgetc(file) != EOF || std::ferror(file)) return false;
    return checkpoint_restore(state, err);
}
