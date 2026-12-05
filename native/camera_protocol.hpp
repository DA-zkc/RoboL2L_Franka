#pragma once
#include <cstdio>
#include <fcntl.h>
#include <memory>
#include <stdexcept>
#include <unistd.h>

// SDK console logging can write to fd 1 from a background thread, including
// between the packet header and its payload. Give only the packet writer the
// original pipe and send all ordinary stdout writes to stderr before SDK init.
class CameraProtocol {
    struct CloseFile { void operator()(FILE* f) const { std::fclose(f); } };
    std::unique_ptr<FILE, CloseFile> stream_;
public:
    explicit CameraProtocol(bool streaming) {
        if (!streaming) return;
        const int fd = fcntl(STDOUT_FILENO, F_DUPFD_CLOEXEC, 3);
        if (fd < 0) throw std::runtime_error("camera_protocol_pipe_failed");
        stream_.reset(fdopen(fd, "wb"));
        if (!stream_) { close(fd); throw std::runtime_error("camera_protocol_pipe_failed"); }
        if (dup2(STDERR_FILENO, STDOUT_FILENO) < 0)
            throw std::runtime_error("camera_protocol_redirect_failed");
    }
    bool packet(const void* meta, size_t m, const void* jpeg, size_t j, const void* depth, size_t d) {
        FILE* f = stream_.get();
        return std::fprintf(f, "%zu %zu %zu\n", m, j, d) > 0 &&
               std::fwrite(meta, 1, m, f) == m && std::fwrite(jpeg, 1, j, f) == j &&
               std::fwrite(depth, 1, d, f) == d && std::fflush(f) == 0;
    }
};
