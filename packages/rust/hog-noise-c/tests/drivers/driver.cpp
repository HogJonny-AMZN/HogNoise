// The C++ driver, the wrapper's test (the C interface's spec, S4 and S8.3): reads the case list tests/drivers.rs
// writes, runs each case through hog_noise.hpp alone, and writes each output as raw little-endian float32. Built as
// C++17 with the pointer overloads, and as C++20 with HOG_NOISE_DRIVER_SPANS and the span overloads for every call.
// Any status but Ok prints the case, the status and the message to stderr and exits 2; the span size check failing
// exits 3; a case list it cannot read exits 4.
#ifdef _MSC_VER
#define _CRT_SECURE_NO_WARNINGS
#endif

#include "hog_noise.hpp"

#ifdef HOG_NOISE_DRIVER_SPANS
#ifndef __cpp_lib_span
#error "HOG_NOISE_DRIVER_SPANS needs std::span: build with C++20"
#endif
#endif

#include <cerrno>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>

namespace {

const char* current = "(before the cases)";
float sentinel() {
    std::uint32_t bits = 0x7fc0deadu;
    float f = 0.0f;
    std::memcpy(&f, &bits, sizeof f);
    return f;
}

[[noreturn]] void bad_list(const char* what, const char* detail) {
    std::fprintf(stderr, "the case list, at %s: %s: %s\n", current, what, detail);
    std::exit(4);
}

void check(hog_noise::Status status, const hog_noise::Error& error, const char* call) {
    if (status != hog_noise::Status::Ok || error.status != status) {
        std::fprintf(stderr, "%s: %s: status %d: %s\n", current, call, static_cast<int>(status),
                     error.message.c_str());
        std::exit(2);
    }
}

std::int64_t parse_int(const char* word) {
    char* end = nullptr;
    errno = 0;
    long long v = std::strtoll(word, &end, 10);
    if (end == word || *end != '\0' || errno == ERANGE) {
        bad_list("not an integer", word);
    }
    return static_cast<std::int64_t>(v);
}

std::size_t parse_size(const char* word) {
    char* end = nullptr;
    errno = 0;
    unsigned long long v = std::strtoull(word, &end, 10);
    if (end == word || *end != '\0' || word[0] == '-' || errno == ERANGE) {
        bad_list("not a size", word);
    }
    return static_cast<std::size_t>(v);
}

// A float crosses as its f64's 16 lowercase hex digits, never as decimal text.
double parse_hex(const char* word) {
    char* end = nullptr;
    if (std::strlen(word) != 16) {
        bad_list("not 16 hex digits", word);
    }
    std::uint64_t bits = static_cast<std::uint64_t>(std::strtoull(word, &end, 16));
    if (*end != '\0') {
        bad_list("not 16 hex digits", word);
    }
    double v = 0.0;
    std::memcpy(&v, &bits, sizeof v);
    return v;
}

void write_floats(const char* path, const std::vector<float>& values) {
    std::FILE* f = std::fopen(path, "wb");
    if (f == nullptr || std::fwrite(values.data(), sizeof(float), values.size(), f) != values.size() ||
        std::fclose(f) != 0) {
        bad_list("cannot write", path);
    }
}

// The calls before the cases: the version, one point, the message after a success, and the empty objects, whose
// methods pass the null handle to C and whose destructors free it, so every name in S1 is used.
void before_the_cases() {
    const char* version = hog_noise::version();
    if (version == nullptr || version[0] == '\0') {
        bad_list("hog_noise::version", "empty");
    }
    hog_noise::Error error;
    hog_noise::Params params;
    if (!params) {
        bad_list("hog_noise::Params", "empty");
    }
    hog_noise::Sampler sampler = hog_noise::Sampler::create(params, &error);
    check(error.status, error, "Sampler::create");
    double value = 0.0;
    error.message = "stale";
    check(sampler.sample(0.5, 0.25, 0.125, value, &error), error, "Sampler::sample");
    if (!error.message.empty()) {
        bad_list("Sampler::sample", "a success left a message");
    }

    hog_noise::Params moved = std::move(params);
    hog_noise::Status status = params.set_int("seed", 1, &error);
    if (status != hog_noise::Status::NullArgument || error.message.find("is null") == std::string::npos) {
        bad_list("an empty Params", "set_int did not pass the null handle to C");
    }
    check(moved.set_str("noise_type", "OPEN_SIMPLEX2", &error), error, "Params::set_str");
    hog_noise::Params refused;
    check(refused.set_str("noise_type", "NO_SUCH_NOISE", &error), error, "Params::set_str");
    check(refused.set_float("frequency", 0.5, &error), error, "Params::set_float");
    hog_noise::Sampler empty = hog_noise::Sampler::create(refused, &error);
    if (empty || error.status == hog_noise::Status::Ok || error.message.empty()) {
        bad_list("Sampler::create", "a refused record did not give an empty sampler and a message");
    }
    status = empty.sample(0.0, 0.0, 0.0, value, &error);
    if (status != hog_noise::Status::NullArgument || error.status != status) {
        bad_list("an empty Sampler", "sample did not pass the null handle to C");
    }
    // `empty`, `refused` and `params` free null and live handles here
}

#ifdef HOG_NOISE_DRIVER_SPANS
// S4's check of the span overload's own size check: sizes 4, 4, 3 and 4 call nothing and write nothing.
void the_span_sizes_are_checked(const hog_noise::Sampler& sampler) {
    std::vector<float> xs(4, 0.5f), ys(4, 0.5f), zs(3, 0.5f), out(4, sentinel());
    hog_noise::Error error;
    hog_noise::Status status = sampler.sample_points(xs, ys, zs, out, &error);
    const char* want = "sample_points: sizes differ: xs 4, ys 4, zs 3, out 4";
    bool untouched = true;
    for (float v : out) {
        std::uint32_t bits = 0;
        std::memcpy(&bits, &v, sizeof bits);
        untouched = untouched && bits == 0x7fc0deadu;
    }
    if (status != hog_noise::Status::BadLength || error.status != status || error.message != want || !untouched) {
        std::fprintf(stderr, "the span size check: status %d, message \"%s\", expected BadLength and \"%s\"%s\n",
                     static_cast<int>(status), error.message.c_str(), want, untouched ? "" : ", and out written");
        std::exit(3);
    }
}
#endif

struct Case {
    std::vector<char> id, kind, out;
    std::size_t count = 0;
    hog_noise::Params params;
    std::vector<float> points;
    bool has_grid = false;
    std::int64_t start[3] = {0, 0, 0};
    std::size_t shape[3] = {0, 0, 0};
    double scales[3] = {0.0, 0.0, 0.0};
};

std::vector<char> text(const char* word) {
    return std::vector<char>(word, word + std::strlen(word) + 1);
}

bool is(const std::vector<char>& word, const char* what) {
    return std::strcmp(word.data(), what) == 0;
}

void run(Case& c) {
    const bool three = c.kind[std::strlen(c.kind.data()) - 1] != '2';
    const std::size_t n = c.count;
    const std::size_t dims = three ? 3 : 2;
    const bool grid = is(c.kind, "grid");
    const std::size_t width = (grid || std::strncmp(c.kind.data(), "points", 6) == 0) ? 1 : dims;
    if (c.points.empty() == !grid || c.has_grid != grid) {
        bad_list("a grid case takes a grid line, any other a points line", c.kind.data());
    }
    hog_noise::Error error;
    hog_noise::Sampler sampler = hog_noise::Sampler::create(c.params, &error);
    check(error.status, error, "Sampler::create");
    std::vector<float> out(n * width, sentinel());
    std::vector<float> noise(n, sentinel());
    const float* xs = c.points.data();
    const float* ys = grid ? nullptr : xs + n;
    const float* zs = (grid || !three) ? nullptr : xs + 2 * n;
    hog_noise::Status status = hog_noise::Status::Ok;
#ifdef HOG_NOISE_DRIVER_SPANS
    std::span<const float> x(xs, grid ? 0 : n), y(ys, grid ? 0 : n), z(zs, (grid || !three) ? 0 : n);
    if (is(c.kind, "points3")) {
        status = sampler.sample_points(x, y, z, out, &error);
    } else if (is(c.kind, "points2")) {
        status = sampler.sample_points_2d(x, y, out, &error);
    } else if (is(c.kind, "grad3")) {
        status = sampler.sample_points_with_gradient(x, y, z, noise, out, &error);
    } else if (is(c.kind, "grad2")) {
        status = sampler.sample_points_with_gradient_2d(x, y, noise, out, &error);
    } else if (grid) {
        status = sampler.sample_grid(c.start, c.shape, c.scales, out, &error);
    } else if (is(c.kind, "warp3")) {
        status = sampler.warp_points(x, y, z, out, &error);
    } else if (is(c.kind, "warp2")) {
        status = sampler.warp_points_2d(x, y, out, &error);
    } else {
        bad_list("an unknown kind", c.kind.data());
    }
#else
    if (is(c.kind, "points3")) {
        status = sampler.sample_points(xs, ys, zs, n, out.data(), &error);
    } else if (is(c.kind, "points2")) {
        status = sampler.sample_points_2d(xs, ys, n, out.data(), &error);
    } else if (is(c.kind, "grad3")) {
        status = sampler.sample_points_with_gradient(xs, ys, zs, n, noise.data(), out.data(), &error);
    } else if (is(c.kind, "grad2")) {
        status = sampler.sample_points_with_gradient_2d(xs, ys, n, noise.data(), out.data(), &error);
    } else if (grid) {
        status = sampler.sample_grid(c.start, c.shape, c.scales, out.data(), out.size(), &error);
    } else if (is(c.kind, "warp3")) {
        status = sampler.warp_points(xs, ys, zs, n, out.data(), &error);
    } else if (is(c.kind, "warp2")) {
        status = sampler.warp_points_2d(xs, ys, n, out.data(), &error);
    } else {
        bad_list("an unknown kind", c.kind.data());
    }
#endif
    check(status, error, c.kind.data());
    write_floats(c.out.data(), out);
}

constexpr int LINE_MAX_LEN = 8192;
constexpr std::size_t WORDS_MAX = 16;

std::size_t split(char* line, char** words) {
    std::size_t n = 0;
    char* w = std::strtok(line, " \r\n");
    while (w != nullptr && n < WORDS_MAX) {
        words[n++] = w;
        w = std::strtok(nullptr, " \r\n");
    }
    return n;
}

}  // namespace

int main(int argc, char** argv) {
    static char line[LINE_MAX_LEN];
    char* words[WORDS_MAX];
    std::uint32_t one = 1;
    unsigned char first = 0;
    std::memcpy(&first, &one, 1);
    if (first != 1) {
        bad_list("this driver writes little-endian float32", "a big-endian host");
    }
    if (argc != 2) {
        std::fprintf(stderr, "usage: %s <case list>\n", argv[0]);
        return 4;
    }
    before_the_cases();
#ifdef HOG_NOISE_DRIVER_SPANS
    {
        hog_noise::Params params;
        hog_noise::Sampler sampler = hog_noise::Sampler::create(params);
        the_span_sizes_are_checked(sampler);
    }
#endif
    std::FILE* list = std::fopen(argv[1], "r");
    if (list == nullptr) {
        bad_list("cannot open", argv[1]);
    }
    Case c;
    bool open = false;
    while (std::fgets(line, LINE_MAX_LEN, list) != nullptr) {
        std::size_t n = split(line, words);
        if (n == 0) {
            continue;
        }
        // Every line but `case` belongs to an open case, and a case ends before the next begins
        if ((std::strcmp(words[0], "case") == 0) == open) {
            bad_list(open ? "a case before the last one's end" : "a line outside a case", words[0]);
        }
        hog_noise::Error error;
        if (std::strcmp(words[0], "case") == 0 && n == 5) {
            c = Case();
            c.id = text(words[1]);
            open = true;
            c.kind = text(words[2]);
            c.count = parse_size(words[3]);
            c.out = text(words[4]);
            current = c.id.data();
            if (!c.params) {
                bad_list("hog_noise::Params", "empty");
            }
        } else if (std::strcmp(words[0], "field") == 0 && n == 4) {
            if (std::strcmp(words[2], "int") == 0) {
                check(c.params.set_int(words[1], parse_int(words[3]), &error), error, "Params::set_int");
            } else if (std::strcmp(words[2], "float") == 0) {
                check(c.params.set_float(words[1], parse_hex(words[3]), &error), error, "Params::set_float");
            } else if (std::strcmp(words[2], "str") == 0) {
                check(c.params.set_str(words[1], words[3], &error), error, "Params::set_str");
            } else {
                bad_list("an unknown field type", words[2]);
            }
        } else if (std::strcmp(words[0], "points") == 0 && n == 2) {
            const bool three = c.kind[std::strlen(c.kind.data()) - 1] != '2';
            c.points.assign((three ? 3 : 2) * c.count, 0.0f);
            std::FILE* f = std::fopen(words[1], "rb");
            if (f == nullptr || std::fread(c.points.data(), sizeof(float), c.points.size(), f) != c.points.size() ||
                std::fclose(f) != 0) {
                bad_list("cannot read", words[1]);
            }
        } else if (std::strcmp(words[0], "grid") == 0 && n == 10) {
            for (int a = 0; a < 3; a++) {
                c.start[a] = parse_int(words[1 + a]);
                c.shape[a] = parse_size(words[4 + a]);
                c.scales[a] = parse_hex(words[7 + a]);
            }
            c.has_grid = true;
        } else if (std::strcmp(words[0], "end") == 0 && n == 1) {
            run(c);
            c = Case();
            open = false;
            current = "(between the cases)";
        } else {
            bad_list("an unknown line", words[0]);
        }
    }
    if (open) {
        bad_list("cut off inside a case", c.id.data());
    }
    if (std::ferror(list) || std::fclose(list) != 0) {
        bad_list("cannot read", argv[1]);
    }
    return 0;
}
