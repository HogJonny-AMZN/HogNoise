// The C++ wrapper over hog_noise.h: HogNoise's C interface as owning, move-only objects and Status returns.
//
// C++17. Nothing here throws or catches, and nothing uses dynamic_cast or typeid, so it builds with exceptions and
// RTTI off. Every method that calls C returns the C call's status; when `error` is not null it gets the status and,
// on a failure, the message. A method on an empty Params or Sampler passes the null handle to C, which refuses it.
// Under C++20 (__cpp_lib_span) each point, gradient, warp and grid call has a std::span overload; one whose sizes
// disagree calls nothing and returns Status::BadLength with its own message.
//
// Part of packages/rust/hog-noise-c, under the MIT licence in its LICENSE.
#ifndef HOG_NOISE_HPP
#define HOG_NOISE_HPP

#include "hog_noise.h"

#include <cstddef>
#include <cstdint>
#include <string>
#include <utility>
#if __has_include(<version>)
#include <version>
#endif
#ifdef __cpp_lib_span
#include <span>
#endif

namespace hog_noise {

// A C call's result, one value per hog_noise_status.
enum class Status : int {
    Ok = HOG_NOISE_OK,
    Invalid = HOG_NOISE_INVALID,
    Unsupported = HOG_NOISE_UNSUPPORTED,
    NoGradient = HOG_NOISE_NO_GRADIENT,
    NullArgument = HOG_NOISE_NULL_ARGUMENT,
    BadLength = HOG_NOISE_BAD_LENGTH,
    Panic = HOG_NOISE_PANIC,
};

// A call's status and, on a failure, its message; the message is cleared on a success.
struct Error {
    Status status = Status::Ok;
    std::string message;
};

namespace detail {

inline Status finish(hog_noise_status status, Error* error) {
    const Status s = static_cast<Status>(status);
    if (error != nullptr) {
        error->status = s;
        if (s == Status::Ok) {
            error->message.clear();
        } else {
            error->message = hog_noise_last_error();
        }
    }
    return s;
}

#ifdef __cpp_lib_span
// A span overload's refusal: "<method>: sizes differ: xs 4, ys 4, zs 3, out 4", never C's last message.
inline Status sizes_differ(const char* method, const char* const* names, const std::size_t* sizes, int count,
                           Error* error) {
    if (error != nullptr) {
        std::string m = method;
        m += ": sizes differ: ";
        for (int i = 0; i < count; ++i) {
            if (i > 0) {
                m += ", ";
            }
            m += names[i];
            m += ' ';
            m += std::to_string(sizes[i]);
        }
        error->status = Status::BadLength;
        error->message = std::move(m);
    }
    return Status::BadLength;
}
#endif

}  // namespace detail

// A record of fields, by name, that a Sampler is made from. Move-only; frees its handle.
class Params {
   public:
    // Empty (operator bool false) only if hog_noise_params_new fails.
    Params() noexcept {
        hog_noise_params* p = nullptr;
        if (hog_noise_params_new(&p) == HOG_NOISE_OK) {
            handle_ = p;
        }
    }
    ~Params() { hog_noise_params_free(handle_); }
    Params(Params&& other) noexcept : handle_(std::exchange(other.handle_, nullptr)) {}
    Params& operator=(Params&& other) noexcept {
        if (this != &other) {
            hog_noise_params_free(handle_);
            handle_ = std::exchange(other.handle_, nullptr);
        }
        return *this;
    }
    Params(const Params&) = delete;
    Params& operator=(const Params&) = delete;

    explicit operator bool() const noexcept { return handle_ != nullptr; }

    // Named apart, so set_int("octaves", 3) never resolves to the float setter.
    Status set_int(const char* name, std::int64_t value, Error* error = nullptr) {
        return detail::finish(hog_noise_params_set_int(handle_, name, value), error);
    }
    Status set_float(const char* name, double value, Error* error = nullptr) {
        return detail::finish(hog_noise_params_set_float(handle_, name, value), error);
    }
    Status set_str(const char* name, const char* value, Error* error = nullptr) {
        return detail::finish(hog_noise_params_set_str(handle_, name, value), error);
    }

    const hog_noise_params* get() const noexcept { return handle_; }

   private:
    hog_noise_params* handle_ = nullptr;
};

// A configured noise. Move-only; frees its handle; safe to read from many threads at once.
class Sampler {
   public:
    // Empty (operator bool false) on a refusal, with the reason in `error`.
    static Sampler create(const Params& params, Error* error = nullptr) {
        hog_noise_sampler* s = nullptr;
        detail::finish(hog_noise_sampler_new(params.get(), &s), error);
        return Sampler(s);
    }
    ~Sampler() { hog_noise_sampler_free(handle_); }
    Sampler(Sampler&& other) noexcept : handle_(std::exchange(other.handle_, nullptr)) {}
    Sampler& operator=(Sampler&& other) noexcept {
        if (this != &other) {
            hog_noise_sampler_free(handle_);
            handle_ = std::exchange(other.handle_, nullptr);
        }
        return *this;
    }
    Sampler(const Sampler&) = delete;
    Sampler& operator=(const Sampler&) = delete;

    explicit operator bool() const noexcept { return handle_ != nullptr; }

    Status sample(double x, double y, double z, double& out, Error* error = nullptr) const {
        return detail::finish(hog_noise_sample(handle_, x, y, z, &out), error);
    }
    Status sample_points(const float* xs, const float* ys, const float* zs, std::size_t n, float* out,
                         Error* error = nullptr) const {
        return detail::finish(hog_noise_sample_points(handle_, xs, ys, zs, n, out), error);
    }
    Status sample_points_2d(const float* xs, const float* ys, std::size_t n, float* out,
                            Error* error = nullptr) const {
        return detail::finish(hog_noise_sample_points_2d(handle_, xs, ys, n, out), error);
    }
    Status sample_points_with_gradient(const float* xs, const float* ys, const float* zs, std::size_t n, float* out,
                                       float* out_gradient, Error* error = nullptr) const {
        return detail::finish(hog_noise_sample_points_with_gradient(handle_, xs, ys, zs, n, out, out_gradient),
                              error);
    }
    Status sample_points_with_gradient_2d(const float* xs, const float* ys, std::size_t n, float* out,
                                          float* out_gradient, Error* error = nullptr) const {
        return detail::finish(hog_noise_sample_points_with_gradient_2d(handle_, xs, ys, n, out, out_gradient), error);
    }
    Status sample_grid(const std::int64_t (&start)[3], const std::size_t (&shape)[3], const double (&scales)[3],
                       float* out, std::size_t out_len, Error* error = nullptr) const {
        return detail::finish(hog_noise_sample_grid(handle_, start, shape, scales, out, out_len), error);
    }
    Status warp_points(const float* xs, const float* ys, const float* zs, std::size_t n, float* out,
                       Error* error = nullptr) const {
        return detail::finish(hog_noise_warp_points(handle_, xs, ys, zs, n, out), error);
    }
    Status warp_points_2d(const float* xs, const float* ys, std::size_t n, float* out, Error* error = nullptr) const {
        return detail::finish(hog_noise_warp_points_2d(handle_, xs, ys, n, out), error);
    }

#ifdef __cpp_lib_span
    // `out` holds one value per point.
    Status sample_points(std::span<const float> xs, std::span<const float> ys, std::span<const float> zs,
                         std::span<float> out, Error* error = nullptr) const {
        const std::size_t n = xs.size();
        if (ys.size() != n || zs.size() != n || out.size() != n) {
            const char* const names[] = {"xs", "ys", "zs", "out"};
            const std::size_t sizes[] = {xs.size(), ys.size(), zs.size(), out.size()};
            return detail::sizes_differ("sample_points", names, sizes, 4, error);
        }
        return sample_points(xs.data(), ys.data(), zs.data(), n, out.data(), error);
    }
    Status sample_points_2d(std::span<const float> xs, std::span<const float> ys, std::span<float> out,
                            Error* error = nullptr) const {
        const std::size_t n = xs.size();
        if (ys.size() != n || out.size() != n) {
            const char* const names[] = {"xs", "ys", "out"};
            const std::size_t sizes[] = {xs.size(), ys.size(), out.size()};
            return detail::sizes_differ("sample_points_2d", names, sizes, 3, error);
        }
        return sample_points_2d(xs.data(), ys.data(), n, out.data(), error);
    }
    // `out` holds one value per point, `out_gradient` three.
    Status sample_points_with_gradient(std::span<const float> xs, std::span<const float> ys,
                                       std::span<const float> zs, std::span<float> out,
                                       std::span<float> out_gradient, Error* error = nullptr) const {
        const std::size_t n = xs.size();
        if (ys.size() != n || zs.size() != n || out.size() != n || out_gradient.size() / 3 != n ||
            out_gradient.size() % 3 != 0) {
            const char* const names[] = {"xs", "ys", "zs", "out", "out_gradient"};
            const std::size_t sizes[] = {xs.size(), ys.size(), zs.size(), out.size(), out_gradient.size()};
            return detail::sizes_differ("sample_points_with_gradient", names, sizes, 5, error);
        }
        return sample_points_with_gradient(xs.data(), ys.data(), zs.data(), n, out.data(), out_gradient.data(),
                                           error);
    }
    // `out` holds one value per point, `out_gradient` two.
    Status sample_points_with_gradient_2d(std::span<const float> xs, std::span<const float> ys,
                                          std::span<float> out, std::span<float> out_gradient,
                                          Error* error = nullptr) const {
        const std::size_t n = xs.size();
        if (ys.size() != n || out.size() != n || out_gradient.size() / 2 != n || out_gradient.size() % 2 != 0) {
            const char* const names[] = {"xs", "ys", "out", "out_gradient"};
            const std::size_t sizes[] = {xs.size(), ys.size(), out.size(), out_gradient.size()};
            return detail::sizes_differ("sample_points_with_gradient_2d", names, sizes, 4, error);
        }
        return sample_points_with_gradient_2d(xs.data(), ys.data(), n, out.data(), out_gradient.data(), error);
    }
    // `out` holds the shape's product of values; C checks that, as it does for the pointer overload.
    Status sample_grid(const std::int64_t (&start)[3], const std::size_t (&shape)[3], const double (&scales)[3],
                       std::span<float> out, Error* error = nullptr) const {
        return sample_grid(start, shape, scales, out.data(), out.size(), error);
    }
    // `out` holds three values per point.
    Status warp_points(std::span<const float> xs, std::span<const float> ys, std::span<const float> zs,
                       std::span<float> out, Error* error = nullptr) const {
        const std::size_t n = xs.size();
        if (ys.size() != n || zs.size() != n || out.size() / 3 != n || out.size() % 3 != 0) {
            const char* const names[] = {"xs", "ys", "zs", "out"};
            const std::size_t sizes[] = {xs.size(), ys.size(), zs.size(), out.size()};
            return detail::sizes_differ("warp_points", names, sizes, 4, error);
        }
        return warp_points(xs.data(), ys.data(), zs.data(), n, out.data(), error);
    }
    // `out` holds two values per point.
    Status warp_points_2d(std::span<const float> xs, std::span<const float> ys, std::span<float> out,
                          Error* error = nullptr) const {
        const std::size_t n = xs.size();
        if (ys.size() != n || out.size() / 2 != n || out.size() % 2 != 0) {
            const char* const names[] = {"xs", "ys", "out"};
            const std::size_t sizes[] = {xs.size(), ys.size(), out.size()};
            return detail::sizes_differ("warp_points_2d", names, sizes, 3, error);
        }
        return warp_points_2d(xs.data(), ys.data(), n, out.data(), error);
    }
#endif

   private:
    explicit Sampler(hog_noise_sampler* handle) noexcept : handle_(handle) {}
    hog_noise_sampler* handle_ = nullptr;
};

// The crate's version, as "MAJOR.MINOR.PATCH".
inline const char* version() noexcept { return hog_noise_version(); }

}  // namespace hog_noise

#endif  // HOG_NOISE_HPP
