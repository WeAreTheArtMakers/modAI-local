    static bool direct_bank() {
#if defined(__APPLE__)
        static const bool on = std::getenv("MODAI_DIRECT_BANK") != nullptr;
        return on;
#else
        return false;
#endif
    }

    // The CPU address of an expert bank that the Metal device shares, or nullptr.
    // Private and mapped buffers, other devices and views without data keep the transfer.
    static uint8_t * shared_bank(const ggml_tensor * dst, size_t offs) {
#if defined(__APPLE__)
        if (!direct_bank() || dst->data == nullptr || dst->buffer == nullptr) {
            return nullptr;
        }
        const std::string name = ggml_backend_buft_name(ggml_backend_buffer_get_type(dst->buffer));
        if (name.rfind("MTL", 0) != 0 || name.find('_') != std::string::npos) {
            return nullptr;
        }
        static std::once_flag once;
        std::call_once(once, [] { LLAMA_LOG_INFO("MODAI: direct expert bank writes v2\n"); });
        return static_cast<uint8_t *>(dst->data) + offs;
#else
        GGML_UNUSED(dst);
        GGML_UNUSED(offs);
        return nullptr;
#endif
    }

